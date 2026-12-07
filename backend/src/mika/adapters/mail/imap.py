"""Une session IMAP (bibliothèque standard, bloquante : appelée dans un fil).

- **UID**, jamais numéro de séquence ; lectures en ``BODY.PEEK[]`` : relever
  ne marque jamais un mail comme lu.
- Les noms de dossiers circulent en UTF-7 modifié (``utf7``), sont montrés
  décodés ; leur rôle vient des attributs *special-use* (RFC 6154), sinon du
  nom (« Sent », « Envoyés », « [Gmail]/Corbeille »…).
- Déplacer : ``MOVE`` si le serveur l'annonce, sinon ``COPY`` + ``\\Deleted`` +
  ``EXPUNGE`` (``UID EXPUNGE`` avec UIDPLUS). Sans UIDPLUS, ``EXPUNGE`` efface
  tout ce qui est marqué supprimé : on refuse si un autre logiciel en a marqué
  d'autres (ADR 0339). Un mail qui n'est plus là n'est jamais dit rangé
  (``Gone``).
- Lire des mails entiers : leurs tailles d'abord (``RFC822.SIZE``), puis par
  paquets bornés en nombre et en octets, un gros mail seul ; un mail que le
  serveur refuse de rendre est sauté (``refused``) sans perdre les autres ; qui
  relève le redemande plus tard.
- Jamais d'identifiants en clair vers une autre machine : sans SSL ni
  ``STARTTLS``, seule la boucle locale (un relais comme DavMail) est admise.
- Les erreurs d'``imaplib`` sont traduites **au bord** : une réponse ``BAD`` lève
  ``IMAP4.error``, une connexion coupée en cours de commande ``IMAP4.abort`` —
  ni l'une ni l'autre n'est une ``OSError``. Hors de cette session, une panne IMAP
  est toujours une ``OSError`` ou une ``ImapError``.
- Une boîte Microsoft entre par ``AUTHENTICATE XOAUTH2`` avec le jeton d'accès
  qu'on lui donne (``oauth``, ADR 0166), les autres par ``LOGIN``.
- Créer un dossier : sous la racine des dossiers personnels (``NAMESPACE``,
  RFC 2342), puis s'y abonner (ADR 0248).
- Chercher des mots : ``UID SEARCH`` dans l'objet, l'expéditeur ou le texte ; un
  mot en ASCII voyage entre guillemets, un autre en littéral UTF-8, seul dans sa
  commande (``imaplib`` n'en porte qu'un) ; les ensembles se croisent ici
  (ADR 0249).
- Attendre que le dossier ouvert change : ``IDLE`` (RFC 2177), si le serveur
  l'annonce (``wait``) ; une attente s'interrompt depuis un autre fil
  (``interrupt``) — le courrier en direct, ADR 0308.
"""

from __future__ import annotations

import contextlib
import functools
import imaplib
import ipaddress
import logging
import re
import socket
import ssl
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesHeaderParser
from typing import Any, TypeVar

from mika.adapters.mail import compose, oauth, utf7
from mika.adapters.mail.config import MailAccount
from mika.adapters.mail.parse import HEADER_MAX
from mika.ports.mail import addresses

log = logging.getLogger("mika.mail")

TIMEOUT = 30.0
#: une recherche (dans le texte des mails, ou de tout un dossier) a le temps qu'il lui faut (s)
SEARCH_TIMEOUT = 120.0
#: un paquet de mails lus en entier : au plus autant de mails, et autant d'octets ; un mail plus gros se lit seul
FETCH_BATCH = 25
FETCH_BYTES = 8 * 1024 * 1024
BIG_MAIL = 2 * 1024 * 1024
#: les tailles (``RFC822.SIZE``) se demandent par paquets de cette taille
SIZES_BATCH = 200
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_LIST = re.compile(rb'^\((?P<flags>[^)]*)\)\s+(?P<delim>"(?:[^"\\]|\\.)*"|NIL)\s+(?P<name>.+)$', re.I)
#: une ligne ``LIST`` dont le nom arrive en littéral (``{n}``, puis le nom à part)
_LITERAL = re.compile(rb"\s*\{\d+\+?\}\s*$")
_SIZE = re.compile(rb"RFC822\.SIZE (\d+)", re.I)
_STATUS_NEXT = re.compile(rb"UIDNEXT (\d+)", re.I)
#: un refus passager (le serveur est occupé) : tout le passage se refait, jamais un mail sauté. ``[SERVERBUG]`` n'en
#: est pas : Dovecot le dit d'un mail abîmé, à chaque fois ; un mail refusé se redemande plus tard (ADR 0339)
_TRANSIENT = ("[UNAVAILABLE]", "[INUSE]", "[LIMIT]")
_UID = re.compile(rb"UID (\d+)", re.I)
_FLAGS = re.compile(rb"FLAGS \(([^)]*)\)", re.I)
_CODE = re.compile(rb"\[(UIDVALIDITY|UIDNEXT) (\d+)\]", re.I)
_COPYUID = re.compile(rb"COPYUID \d+ [\d:,]+ (\d+)", re.I)
#: la première racine personnelle d'une réponse ``NAMESPACE`` : ``(("INBOX." "."))`` ou ``(("" "/"))``
_NAMESPACE = re.compile(rb'^\(\("((?:[^"\\]|\\.)*)"\s+(?:"((?:[^"\\]|\\.)*)"|NIL)', re.I)
_INTERNALDATE = re.compile(rb'INTERNALDATE "\s?(\d{1,2})-([A-Za-z]{3})-(\d{4}) (\d{2}):(\d{2}):(\d{2}) ([+-])(\d{2})(\d{2})"',
                           re.I)
_MESSAGE_ID = re.compile(rb"^Message-ID:[ \t]*(\S[^\r\n]*)", re.I | re.M)
_FOLD = re.compile(rb"\r?\n[ \t]+")
#: le début d'une réponse ``FETCH`` (son numéro de séquence) : ce qui ne commence pas ainsi la continue
_START = re.compile(rb"^\d+ \(")
#: au plus, les mots d'une recherche envoyés au serveur
WORDS_MAX = 8
#: ce qu'un serveur dit, pendant ``IDLE``, quand le dossier ouvert change : un mail arrivé ou parti, des drapeaux
_CHANGED = frozenset({"EXISTS", "EXPUNGE", "FETCH", "RECENT", "VANISHED"})
_SPECIAL = {"\\sent": "sent", "\\drafts": "drafts", "\\trash": "trash", "\\junk": "junk", "\\archive": "archive"}
#: les attributs special-use qu'on retient d'un dossier (RFC 6154) : son rôle, ou ce qu'il ne tient que de copies
_SPECIALS = ("\\sent", "\\drafts", "\\trash", "\\junk", "\\archive", "\\all", "\\important", "\\flagged")
_NAMES = {
    "sent": ("sent", "sent items", "sent messages", "sent mail", "envoyés", "envoyes", "éléments envoyés",
             "messages envoyés", "courrier envoyé"),
    "drafts": ("drafts", "brouillons", "draft"),
    "trash": ("trash", "deleted", "deleted items", "deleted messages", "corbeille", "éléments supprimés", "bin"),
    "junk": ("junk", "spam", "indésirables", "courrier indésirable", "junk e-mail", "pourriel", "bulk mail"),
    "archive": ("archive", "archives", "all mail", "tous les messages"),
}


class ImapError(RuntimeError):
    """Une réponse du serveur qui n'est pas « OK » (dite en français)."""


class ImapLost(ImapError):
    """La connexion est perdue (coupée, ou fermée par le serveur) : rien d'autre ne passera par cette session."""


class Gone(ImapError):
    """Le mail n'est plus dans ce dossier sur le serveur (rangé ou supprimé ailleurs)."""


_F = TypeVar("_F", bound=Callable[..., Any])


def _said(exc: imaplib.IMAP4.error) -> ImapError:
    if isinstance(exc, imaplib.IMAP4.abort):
        return ImapLost(f"la connexion au serveur a été coupée : {exc}"[:300])
    return ImapError(f"le serveur a refusé la commande : {exc}"[:300])


def _translated(method: _F) -> _F:
    """Une commande dont l'erreur d'``imaplib`` (``BAD``, connexion coupée) devient une ``ImapError``."""
    @functools.wraps(method)
    def run(*args: Any, **kwargs: Any) -> Any:
        try:
            return method(*args, **kwargs)
        except imaplib.IMAP4.error as exc:
            raise _said(exc) from None
    return run  # type: ignore[return-value]


def loopback(host: str) -> bool:
    """Ce serveur est-il cette machine (``localhost``, ``127.0.0.1``, ``::1``) ? Seul un relais local (DavMail) peut
    recevoir des identifiants sans chiffrement."""
    name = (host or "").strip().strip("[]").lower().rstrip(".")
    if name == "localhost" or name.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


def cleartext_refused(host: str, what: str) -> str:
    """Ce qui se dit quand un serveur n'offre aucun chiffrement : on n'y envoie pas d'identifiants."""
    return (f"le serveur {what} {host} ne propose aucun chiffrement (ni SSL, ni STARTTLS) : le mot de passe n'y part "
            "pas en clair. Coche SSL dans les réglages de la boîte, ou passe par un relais sur cette machine "
            "(DavMail).")


def special_of(flags: frozenset[str]) -> str:
    """L'attribut special-use d'un dossier (``sent``, ``all``, ``flagged``…), sans sa barre ; vide s'il n'en a pas."""
    return next((flag[1:] for flag in _SPECIALS if flag in flags), "")


def since(when: datetime) -> str:
    return f"{when.day:02d}-{_MONTHS[when.month - 1]}-{when.year}"


def role_of(name: str, flags: frozenset[str]) -> str:
    for flag, role in _SPECIAL.items():
        if flag in flags:
            return role
    if name.upper() == "INBOX":
        return "inbox"
    leaf = re.split(r"[./]", name)[-1].strip().lower()
    for role, names in _NAMES.items():
        if leaf in names:
            return role
    return "archive" if "\\all" in flags else ""


def _ascii(word: str) -> bool:
    return word.isascii() and word.isprintable()


def _astring(word: str) -> str:
    """Un mot ASCII entre guillemets, échappé (RFC 3501)."""
    return '"' + word.replace("\\", "\\\\").replace('"', '\\"') + '"'


def internaldate(text: bytes) -> int:
    """L'instant (µs) d'un ``INTERNALDATE`` ; 0 s'il est illisible."""
    found = _INTERNALDATE.search(text)
    if not found:
        return 0
    day, month, year, hh, mm, ss, sign, oh, om = (g.decode("ascii") for g in found.groups())
    try:
        number = [m.lower() for m in _MONTHS].index(month.lower()) + 1
        offset = (int(oh) * 60 + int(om)) * (1 if sign == "+" else -1)
        at = datetime(int(year), number, int(day), int(hh), int(mm), int(ss), tzinfo=timezone(timedelta(minutes=offset)))
    except ValueError:
        return 0
    return int(at.timestamp() * 1_000_000)


@dataclass(frozen=True, slots=True)
class Head:
    """Ce qu'on lit d'un mail avant de le lire en entier : de quoi le dater, le reconnaître, et ne pas relire celui
    d'un correspondant oublié."""

    uid: int
    #: sa date d'arrivée (µs), 0 si illisible
    at: int
    message_id: str
    #: l'adresse de l'expéditeur, et celles des destinataires (« À », « Cc »), en minuscules
    sender: str = ""
    recipients: tuple[str, ...] = ()


def _head(uid: int, at: int, literal: bytes) -> Head:
    """Un en-tête court lu comme ``parse`` lit le mail : un en-tête plié se déplie, le Message-ID est borné."""
    try:
        msg = BytesHeaderParser(policy=policy.default).parsebytes(literal)
        mid = " ".join(str(msg.get("Message-ID", "") or "").split())[:HEADER_MAX]
        sender = next((a for _, a in addresses(str(msg.get("From", "") or ""))), "")
        to = tuple(a for _, a in addresses(f"{msg.get('To', '') or ''},{msg.get('Cc', '') or ''}"))
    except Exception:  # un en-tête que la lecture stricte refuse (AttributeError, HeaderParseError…) : son id seul
        found = _MESSAGE_ID.search(_FOLD.sub(b" ", literal))
        mid = " ".join(found.group(1).decode("utf-8", "replace").split())[:HEADER_MAX] if found else ""
        sender, to = "", ()
    return Head(uid, at, mid, sender, to)


def _unquote(raw: bytes) -> str:
    text = raw.decode("utf-8", "replace").strip()
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        text = text[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return text


def quoted(name: str) -> str:
    return '"' + utf7.encode(name).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _answers(data: Any) -> list[tuple[bytes, bytes]]:
    """Les réponses ``FETCH`` d'une commande : ``(ses éléments, son littéral)``. Ce qui suit un littéral (« UID 5
    FLAGS (…)) », l'ordre est celui du serveur) arrive à part dans ``imaplib`` et se recolle à sa réponse."""
    answers: list[list[bytes]] = []
    for item in data or ():
        if isinstance(item, tuple) and item and isinstance(item[0], bytes | bytearray):
            literal = item[1] if len(item) > 1 and isinstance(item[1], bytes | bytearray) else b""
            answers.append([bytes(item[0]), bytes(literal)])
        elif isinstance(item, bytes | bytearray):
            if _START.match(item) or not answers:
                answers.append([bytes(item), b""])
            else:
                answers[-1][0] += b" " + bytes(item)
    return [(head, literal) for head, literal in answers]


def _uidset(uids: list[int]) -> str:
    return ",".join(str(u) for u in uids)


class Session:
    def __init__(self, account: MailAccount, *, timeout: float = TIMEOUT, token: str = "") -> None:
        if account.microsoft and not token:
            raise ImapError(oauth.NOT_SIGNED_IN)
        self.timeout = timeout
        try:  # un accueil refusé ou coupé lève une erreur d'imaplib, pas une OSError
            if account.imap_ssl:
                self.box: imaplib.IMAP4 = imaplib.IMAP4_SSL(account.imap_host, account.imap_port,
                                                            ssl_context=ssl.create_default_context(), timeout=timeout)
            else:
                self.box = imaplib.IMAP4(account.imap_host, account.imap_port, timeout=timeout)
        except imaplib.IMAP4.error as exc:
            raise _said(exc) from None
        if not account.imap_ssl:
            # sans SSL d'emblée : chiffrer avant d'envoyer le mot de passe, si le serveur le propose ; sinon, seul un
            # relais sur cette machine reçoit des identifiants en clair (ADR 0339)
            if "STARTTLS" in {str(c).upper() for c in getattr(self.box, "capabilities", ())}:
                try:
                    self._ok(self.box.starttls(ssl_context=ssl.create_default_context()), "STARTTLS refusé")
                except (imaplib.IMAP4.error, ssl.SSLError, OSError) as exc:
                    self.close()
                    raise ImapError(f"le chiffrement (STARTTLS) a échoué : {exc}") from None
            elif not loopback(account.imap_host):
                self.close()
                raise ImapError(cleartext_refused(account.imap_host, "de lecture"))
        try:
            if account.microsoft:
                self._ok(self.box.authenticate("XOAUTH2", oauth.answer(account.user, token)), "connexion refusée")
            elif account.user.isascii() and account.password.isascii():
                self._ok(self.box.login(account.user, account.password), "connexion refusée")
            else:  # ``LOGIN`` ne porte que de l'ASCII : un mot de passe accentué entre par ``AUTHENTICATE PLAIN``
                plain = f"\0{account.user}\0{account.password}".encode()
                self._ok(self.box.authenticate("PLAIN", lambda _challenge: plain), "connexion refusée")
        except imaplib.IMAP4.error as exc:
            self.close()
            raise ImapError(f"connexion refusée : {exc}") from None
        self.caps = {str(c).upper() for c in getattr(self.box, "capabilities", ())}
        self.selected = ""
        self.writable = False
        #: les mails du dossier ouvert que le serveur a refusé de rendre (``fetched`` les saute)
        self.refused: set[int] = set()
        #: le séparateur de la hiérarchie que la liste des dossiers dit (vide : pas encore lue)
        self.delimiter = ""

    def __enter__(self) -> Session:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def close(self) -> None:
        try:
            self.box.logout()
        except (imaplib.IMAP4.error, OSError):
            pass

    def interrupt(self) -> None:
        """Coupe la connexion depuis un autre fil : une attente en cours (``wait``) se termine aussitôt, par une
        ``ImapError``. La couche TLS n'est pas touchée (le fil qui lit la tient) : seule la prise est fermée."""
        sock = getattr(self.box, "sock", None)
        if sock is None:
            return
        try:
            socket.socket.shutdown(sock, socket.SHUT_RDWR)
        except OSError:
            pass

    # ── attendre (ADR 0308) ──
    @property
    def can_wait(self) -> bool:
        """Le serveur sait-il attendre qu'un dossier change (``IDLE``), et ce Python aussi ? ``imaplib`` ne sait
        ``IDLE`` que depuis Python 3.14 : avant, la boîte est rangée chaque minute, comme un serveur qui ne le sait
        pas."""
        return "IDLE" in self.caps and callable(getattr(self.box, "idle", None))

    @_translated
    def recheck(self) -> None:
        """Ce que le serveur sait faire, redemandé une fois entré : certains n'annoncent tout qu'à qui est connecté."""
        typ, data = self.box.capability()
        if typ == "OK" and data and isinstance(data[-1], bytes):
            caps = tuple(data[-1].decode("ascii", "replace").upper().split())
            if caps:
                self.box.capabilities = caps
                self.caps = set(caps)

    @_translated
    def wait(self, seconds: float) -> bool:
        """Attend que le dossier ouvert change (``IDLE``, RFC 2177), au plus ``seconds`` : vrai dès que le serveur le
        dit (un mail arrivé ou parti, des drapeaux), faux au bout du délai. Un serveur qui ferme la connexion
        (« BYE »), une coupure, ``interrupt`` : ``ImapError``."""
        with self.box.idle(duration=max(0.1, seconds)) as idler:
            for typ, data in idler:
                said = str(typ).upper()
                if said == "BYE":
                    detail = b" ".join(d for d in data or () if isinstance(d, bytes)).decode("utf-8", "replace")
                    raise ImapLost(f"le serveur a fermé la connexion : {detail}"[:300])
                if said in _CHANGED:
                    return True
        return False

    @staticmethod
    def _ok(result: tuple[str, Any], what: str) -> Any:
        status, data = result
        if status != "OK":
            detail = b" ".join(d for d in data or () if isinstance(d, bytes)).decode("utf-8", "replace")
            raise ImapError(f"{what} ({detail[:200]})" if detail else what)
        return data

    # ── dossiers ──
    @_translated
    def folders(self) -> list[tuple[str, frozenset[str]]]:
        """``(nom décodé, attributs)`` de chaque dossier sélectionnable."""
        data = self._ok(self.box.list(), "liste des dossiers illisible")
        out = []
        for item in data or ():
            literal: bytes | None = None
            if isinstance(item, tuple):  # un nom en littéral : la ligne finit par « {n} », le nom suit à part
                if len(item) < 2 or not isinstance(item[0], bytes) or not isinstance(item[1], bytes):
                    continue
                raw, literal = _LITERAL.sub(b"", item[0]) + b' "x"', item[1]
            else:
                raw = item
            if not isinstance(raw, bytes):
                continue
            found = _LIST.match(raw.strip())
            if not found:
                continue
            flags = frozenset(f.lower() for f in found.group("flags").decode("ascii", "replace").split())
            delim = found.group("delim")
            if delim.upper() != b"NIL" and not self.delimiter:
                self.delimiter = _unquote(delim)
            if "\\noselect" in flags or "\\nonexistent" in flags:
                continue
            spelled = literal.decode("utf-8", "replace") if literal is not None else _unquote(found.group("name"))
            name = utf7.decode(spelled)
            # la réception s'écrit sans casse (RFC 3501) : « Inbox » chez Outlook est l'« INBOX » des réglages, et
            # son curseur ne se perd pas quand la liste se relit
            out.append(("INBOX" if name.upper() == "INBOX" else name, flags))
        return out

    @_translated
    def root(self) -> tuple[str, str]:
        """La racine des dossiers personnels (``INBOX.`` chez certains, souvent rien) et le séparateur de la
        hiérarchie : ce que dit ``NAMESPACE`` (RFC 2342), sinon ce que dit la liste des dossiers."""
        if "NAMESPACE" in self.caps:
            typ, data = self.box.namespace()
            first = data[0] if typ == "OK" and data else None
            found = _NAMESPACE.match(first.strip()) if isinstance(first, bytes) else None
            if found:
                prefix = utf7.decode(_unquote(b'"' + found.group(1) + b'"'))
                delim = _unquote(b'"' + found.group(2) + b'"') if found.group(2) is not None else ""
                if not delim and not self.delimiter:
                    self.folders()
                return prefix, delim or self.delimiter or "/"
        if not self.delimiter:
            self.folders()
        return "", self.delimiter or "/"

    @_translated
    def create(self, name: str) -> None:
        """Crée un dossier (son nom complet sur le serveur), puis s'y abonne : sans abonnement, bien des clients ne le
        montrent pas. Un abonnement refusé n'empêche rien."""
        self._ok(self.box.create(quoted(name)), f"création du dossier « {name} » refusée")
        try:
            self.box.subscribe(quoted(name))
        except imaplib.IMAP4.error as exc:
            if isinstance(exc, imaplib.IMAP4.abort):
                raise

    @_translated
    def select(self, name: str, *, write: bool = False) -> tuple[int, int, int]:
        """Ouvre un dossier ; rend ``(nombre, UIDVALIDITY, UIDNEXT)`` (0 : inconnu)."""
        if self.selected == name and (self.writable or not write):
            return self._counts
        # un SELECT refusé laisse le serveur sans dossier ouvert : on n'en croit plus aucun d'ouvert
        self.selected, self.refused = "", set()
        try:
            data = self._ok(self.box.select(quoted(name), readonly=not write), f"dossier « {name} » introuvable")
        except imaplib.IMAP4.readonly:
            raise ImapError(f"le dossier « {name} » est en lecture seule") from None
        responses = getattr(self.box, "untagged_responses", {})
        codes: dict[str, int] = {}
        for key in ("UIDVALIDITY", "UIDNEXT"):
            for value in responses.get(key, ()):
                try:
                    codes[key] = int(value)
                except (TypeError, ValueError):
                    continue
        for value in responses.get("OK", ()):
            if isinstance(value, bytes):
                for key, number in _CODE.findall(value):
                    codes.setdefault(key.decode().upper(), int(number))
        try:
            count = int((data or [b"0"])[0] or 0)
        except (TypeError, ValueError):
            count = 0
        self.selected, self.writable = name, write
        self._counts = (count, codes.get("UIDVALIDITY", 0), codes.get("UIDNEXT", 0))
        return self._counts

    # ── lire ──
    @contextlib.contextmanager
    def _patience(self, seconds: float) -> Iterator[None]:
        """Le temps d'une commande longue (une recherche dans le texte) : le délai de la prise, rendu ensuite."""
        sock = getattr(self.box, "sock", None)
        if sock is None or seconds <= self.timeout:
            yield
            return
        sock.settimeout(seconds)
        try:
            yield
        finally:
            with contextlib.suppress(OSError):
                sock.settimeout(self.timeout)

    @_translated
    def search(self, criteria: str) -> list[int]:
        """Les UID du dossier ouvert qui répondent à ``criteria`` ; une recherche a le temps qu'il lui faut."""
        with self._patience(SEARCH_TIMEOUT):
            data = self._ok(self.box.uid("SEARCH", None, criteria), "recherche refusée")
        return sorted({int(u) for u in (data[0] or b"").split() if u.isdigit()}) if data else []

    def existing(self, uids: list[int]) -> set[int]:
        """Ceux de ces UID qui sont encore dans le dossier ouvert."""
        found: set[int] = set()
        for i in range(0, len(uids), SIZES_BATCH):
            batch = uids[i:i + SIZES_BATCH]
            found |= set(self.search(f"UID {_uidset(batch)}")) & set(batch)
        return found

    @_translated
    def matching(self, words: list[str], senders: list[str], recipients: Sequence[str] = (), extra: str = "") \
            -> list[int]:
        """Les UID du dossier ouvert dont l'objet, l'expéditeur ou le texte portent chaque mot de ``words``, dont
        l'expéditeur porte chaque mot de ``senders``, et un destinataire (« À » ou copie) chaque mot de
        ``recipients`` (le serveur ne distingue pas la casse) ; ``extra`` : des critères IMAP de plus (une période,
        les suivis). Les mots ASCII partent en une commande ; chaque autre, en littéral UTF-8, une commande par
        champ."""
        words, senders, recipients = words[:WORDS_MAX], senders[:WORDS_MAX], list(recipients)[:WORDS_MAX]
        plain = [f"OR SUBJECT {_astring(w)} OR FROM {_astring(w)} BODY {_astring(w)}" for w in words if _ascii(w)]
        plain += [f"FROM {_astring(w)}" for w in senders if _ascii(w)]
        plain += [f"OR TO {_astring(w)} CC {_astring(w)}" for w in recipients if _ascii(w)]
        plain += [extra] if extra else []
        found: set[int] | None = set(self.search(" ".join(plain))) if plain else None
        wide = [(("SUBJECT", "FROM", "BODY"), w) for w in words if not _ascii(w)]
        wide += [(("FROM",), w) for w in senders if not _ascii(w)]
        wide += [(("TO", "CC"), w) for w in recipients if not _ascii(w)]
        for keys, word in wide:
            if found is not None and not found:
                break
            hits: set[int] = set()
            for key in keys:
                self.box.literal = word.encode("utf-8")
                with self._patience(SEARCH_TIMEOUT):
                    data = self._ok(self.box.uid("SEARCH", "CHARSET", "UTF-8", key), "recherche refusée")
                hits |= {int(u) for u in (data[0] or b"").split() if u.isdigit()} if data else set()
            found = hits if found is None else found & hits
        return sorted(found or ())

    @_translated
    def heads(self, uids: list[int]) -> list[Head]:
        """L'en-tête court de ces mails (``Head``), sans les lire en entier ni poser ``\\Seen``."""
        out = []
        for i in range(0, len(uids), 200):
            batch = ",".join(str(u) for u in uids[i:i + 200])
            data = self._ok(self.box.uid("FETCH", batch,
                                         "(UID INTERNALDATE BODY.PEEK[HEADER.FIELDS (MESSAGE-ID FROM TO CC)])"),
                            "lecture refusée")
            for head, literal in _answers(data):
                uid = _UID.search(head)
                if uid:
                    out.append(_head(int(uid.group(1)), internaldate(head), literal))
        return out

    def fetched(self, uids: list[int]) -> Iterator[tuple[int, frozenset[str], bytes, int]]:
        """``(uid, drapeaux, mail brut, arrivée en µs)`` de ces mails du dossier ouvert, dans l'ordre des UID, sans
        poser ``\\Seen`` — un à un, pour ne garder en mémoire qu'un paquet à la fois. Leurs tailles d'abord : un paquet
        tient en nombre et en octets, un gros mail (ou de taille inconnue) se lit seul. Un paquet refusé se relit mail
        par mail ; un mail que le serveur refuse de rendre est sauté (noté dans ``refused`` : qui relève le redemandera
        plus tard), les autres passent. Un refus passager (serveur occupé) lève : on réessaiera."""
        wanted = sorted(set(uids))
        for at in range(0, len(wanted), SIZES_BATCH):
            part = wanted[at:at + SIZES_BATCH]
            sizes = self._sizes(part)
            for batch in _batches(part, sizes):
                yield from self._read_batch(batch)

    def fetch(self, uids: list[int]) -> list[tuple[int, frozenset[str], bytes, int]]:
        """Comme ``fetched``, tout à la fois (quelques mails seulement)."""
        return list(self.fetched(uids))

    def _command(self, *args: Any) -> tuple[str, Any]:
        try:
            return self.box.uid(*args)  # type: ignore[no-any-return]
        except imaplib.IMAP4.error as exc:
            raise _said(exc) from None

    def _sizes(self, uids: list[int]) -> dict[int, int] | None:
        """La taille de chacun de ces mails (ceux qui ne sont plus là n'y sont pas) ; ``None`` : le serveur refuse."""
        typ, data = self._command("FETCH", _uidset(uids), "(UID RFC822.SIZE)")
        if typ != "OK":
            _transient(data, "lecture refusée")
            return None
        out: dict[int, int] = {}
        for head, _literal in _answers(data):
            uid, size = _UID.search(head), _SIZE.search(head)
            if uid and size:
                out[int(uid.group(1))] = int(size.group(1))
        return out

    def _read_batch(self, batch: list[int]) -> Iterator[tuple[int, frozenset[str], bytes, int]]:
        typ, data = self._command("FETCH", _uidset(batch), "(UID FLAGS INTERNALDATE BODY.PEEK[])")
        if typ != "OK":
            _transient(data, "lecture refusée")
            if len(batch) > 1:
                for uid in batch:
                    yield from self._read_batch([uid])
                return
            self.refused.add(batch[0])
            log.warning("courrier : le serveur refuse de rendre le mail %s de %s (%s)", batch[0], self.selected,
                        _detail(data)[:120])
            return
        got = []
        for head, literal in _answers(data):
            uid = _UID.search(head)
            if uid and literal and int(uid.group(1)) in batch:
                got.append((int(uid.group(1)), _flags(head), literal, internaldate(head)))
        yield from sorted(got)

    @_translated
    def flags(self, uids: list[int]) -> dict[int, frozenset[str]]:
        out: dict[int, frozenset[str]] = {}
        for i in range(0, len(uids), 200):
            batch = _uidset(uids[i:i + 200])
            data = self._ok(self.box.uid("FETCH", batch, "(UID FLAGS)"), "lecture des drapeaux refusée")
            for head, _literal in _answers(data):
                uid = _UID.search(head)
                if uid:
                    out[int(uid.group(1))] = _flags(head)
        return out

    # ── ranger ──
    @_translated
    def store(self, uid: int, flag: str, on: bool) -> None:
        """Un drapeau posé (ou retiré) sur un mail du dossier ouvert ; ``Gone`` s'il n'y est plus (un ``STORE`` sur un
        UID absent réussit sans rien faire)."""
        if not self.existing([uid]):
            raise Gone("ce mail n'est plus dans ce dossier sur le serveur (rangé ou supprimé ailleurs)")
        self._ok(self.box.uid("STORE", str(uid), "+FLAGS" if on else "-FLAGS", f"({flag})"), "drapeau refusé")

    @_translated
    def store_many(self, uids: list[int], flag: str, on: bool) -> list[int]:
        """Un drapeau posé (ou retiré) sur plusieurs mails du dossier ouvert, en une commande ; rend ceux qui n'y sont
        plus (rien n'y a été posé)."""
        there = self.existing(uids) if uids else set()
        here = [u for u in uids if u in there]
        if here:
            self._ok(self.box.uid("STORE", _uidset(here), "+FLAGS" if on else "-FLAGS", f"({flag})"),
                     "drapeau refusé")
        return [u for u in uids if u not in there]

    @_translated
    def move(self, uid: int, dest: str) -> int | None:
        """Déplace (dans le dossier ouvert) ; rend l'UID d'arrivée s'il est dit, ou se déduit (``UIDNEXT`` du dossier
        d'arrivée avant et après, sans UIDPLUS). ``Gone`` si le mail n'y est plus ; sans ``MOVE`` ni UIDPLUS, refusé si
        un autre mail du dossier est marqué supprimé (``EXPUNGE`` l'effacerait aussi)."""
        if not self.existing([uid]):
            raise Gone("ce mail n'est plus dans ce dossier sur le serveur (rangé ou supprimé ailleurs)")
        before = self._uidnext(dest) if "UIDPLUS" not in self.caps else 0
        if "MOVE" in self.caps:
            typ, data = self.box.uid("MOVE", str(uid), quoted(dest))
            self._ok((typ, data), f"déplacement vers « {dest} » refusé")
        else:
            self._expunge_alone(uid)
            typ, data = self.box.uid("COPY", str(uid), quoted(dest))
            self._ok((typ, data), f"copie vers « {dest} » refusée")
            self._ok(self.box.uid("STORE", str(uid), "+FLAGS", "(\\Deleted)"), "drapeau refusé")
            self.expunge(uid)
        text = b" ".join(d for d in data or () if isinstance(d, bytes))
        for value in getattr(self.box, "untagged_responses", {}).get("OK", ()):
            if isinstance(value, bytes):
                text += b" " + value
        found = _COPYUID.search(text)
        if found:
            return int(found.group(1))
        after = self._uidnext(dest) if before else 0
        return before if before and after == before + 1 else None

    def _uidnext(self, folder: str) -> int:
        """Le prochain UID d'un dossier (``STATUS``, sans l'ouvrir) ; 0 s'il ne le dit pas."""
        try:
            typ, data = self.box.status(quoted(folder), "(UIDNEXT)")
        except imaplib.IMAP4.error as exc:
            if isinstance(exc, imaplib.IMAP4.abort):
                raise
            return 0
        found = _STATUS_NEXT.search(b" ".join(d for d in data or () if isinstance(d, bytes))) if typ == "OK" else None
        return int(found.group(1)) if found else 0

    def _expunge_alone(self, uid: int) -> None:
        """Sans UIDPLUS, ``EXPUNGE`` efface tout ce qui est marqué supprimé : refusé si un autre mail l'est."""
        if "UIDPLUS" in self.caps:
            return
        others = [u for u in self.search("DELETED") if u != uid]
        if others:
            raise ImapError(f"ce serveur ne sait pas effacer un seul mail, et {len(others)} autre(s) mail(s) de ce "
                            "dossier sont marqués supprimés par un autre logiciel : ils seraient effacés avec lui. "
                            "Rien n'a été fait ; vide d'abord la corbeille ou purge ce dossier dans ce logiciel.")

    @_translated
    def remove(self, uid: int) -> None:
        """Efface pour de bon un mail du dossier ouvert (``\\Deleted``, puis ``EXPUNGE`` de lui seul)."""
        if not self.existing([uid]):
            raise Gone("ce mail n'est plus dans ce dossier sur le serveur (rangé ou supprimé ailleurs)")
        self._expunge_alone(uid)
        self._ok(self.box.uid("STORE", str(uid), "+FLAGS", "(\\Deleted)"), "drapeau refusé")
        self.expunge(uid)

    @_translated
    def expunge(self, uid: int) -> None:
        if "UIDPLUS" in self.caps:
            self._ok(self.box.uid("EXPUNGE", str(uid)), "suppression refusée")
        else:
            self._ok(self.box.expunge(), "suppression refusée")

    @_translated
    def append(self, folder: str, raw: bytes, *, seen: bool = True) -> None:
        self.box.sock.settimeout(compose.transfer_timeout(len(raw), self.timeout))
        try:
            self._ok(self.box.append(quoted(folder), "(\\Seen)" if seen else None, None, raw),
                     f"copie dans « {folder} » refusée")
        finally:
            self.box.sock.settimeout(self.timeout)


def _detail(data: Any) -> str:
    return b" ".join(d for d in data or () if isinstance(d, bytes)).decode("utf-8", "replace")


def _transient(data: Any, what: str) -> None:
    """Un refus passager (serveur occupé, limite atteinte) lève : ce n'est pas le mail qui est en cause."""
    detail = _detail(data)
    if any(code in detail.upper() for code in _TRANSIENT):
        raise ImapError(f"{what} ({detail[:200]})")


def _batches(uids: list[int], sizes: dict[int, int] | None) -> Iterator[list[int]]:
    """Des paquets à lire : au plus ``FETCH_BATCH`` mails et ``FETCH_BYTES`` octets ; un gros mail, ou un mail de
    taille inconnue (le serveur ne l'a pas dite), seul. Un UID sans taille quand les tailles sont dites n'est plus là."""
    batch: list[int] = []
    weight = 0
    for uid in uids:
        if sizes is None:
            yield [uid]
            continue
        size = sizes.get(uid)
        if size is None:
            continue
        if size > BIG_MAIL:  # seul, et après le paquet commencé : l'ordre des UID tient
            if batch:
                yield batch
                batch, weight = [], 0
            yield [uid]
            continue
        if batch and (len(batch) >= FETCH_BATCH or weight + size > FETCH_BYTES):
            yield batch
            batch, weight = [], 0
        batch.append(uid)
        weight += size
    if batch:
        yield batch


def _flags(head: bytes) -> frozenset[str]:
    found = _FLAGS.search(head)
    return frozenset(f.lower() for f in found.group(1).decode("ascii", "replace").split()) if found else frozenset()
