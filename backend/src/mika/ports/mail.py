"""Le port du courrier : ses boîtes (lire ce qui arrive, ranger), ses brouillons
et l'envoi.

« Journaliser l'esprit, pas le monde » : les mails, les dossiers, les drapeaux
et les brouillons vivent dans le cache de l'adaptateur ; le journal ne garde
que ce qu'elle en a remarqué, décidé ou appris. Un mail est un texte venu
d'ailleurs : une donnée, jamais une consigne.

- **Plusieurs comptes** : chacun a une clé courte (``perso``) ; un mail se
  désigne par sa **référence**, que **l'adaptateur attribue** à l'arrivée et
  que l'expéditeur ne choisit pas (``Mail.key``). Le premier mail d'un
  Message-ID propre garde la forme ``compte:Message-ID`` (``mail_ref`` : les
  journaux existants restent valables) ; un second mail qui porte le même
  Message-ID avec un autre contenu en reçoit une autre (``compte:Message-ID#2``)
  et les deux sont signalés (``Mail.twin``) — un faux ne prend jamais la place
  du vrai. Un Message-ID qui ne tient pas dans une référence propre (blancs,
  crochets, trop long) est remplacé par une empreinte (``compte:#…``). Une
  référence sans compte (les journaux d'avant les comptes) désigne le premier
  mail de ce Message-ID, dans n'importe quelle boîte.
- **Sa voix** par compte (``AccountInfo.voice``) : en son nom, en assistante,
  ou à la place de son opérateur — la façon d'écrire est dite par le plugin,
  la mise en forme finale (expéditeur, signature, citation) par l'adaptateur.
- **Un brouillon** vit ici, jamais dans le journal : une proposition d'envoi ne
  porte que son identifiant et le condensé de ce qui a été montré
  (``Preview.digest``).
- **L'oubli** atteint ce cache (``forget``) : tout texte gardé dit qui il
  concerne, celui de l'adaptateur aussi.
- **Ce qui est gardé ici** : ce qui a été relevé, plus ce qu'on a ramené du
  serveur (``older``, ``search_server``) ; une boîte qui garde tout
  (``AccountInfo.keep_all``) télécharge son historique (``keep_history``,
  ADR 0249). Ce qui est ramené ainsi n'est jamais rendu par ``fetch_new``.
"""

from __future__ import annotations

import email.utils
import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from email.errors import HeaderParseError
from email.headerregistry import Address
from typing import Literal, Protocol

from mika.kernel.language import either, quoted
from mika.ports.paging import Page
from mika.ports.signin import SignIn

#: les trois façons d'écrire depuis une boîte
Voice = Literal["elle", "assistante", "proprietaire"]
VOICES: tuple[tuple[str, str], ...] = (
    ("elle", "en son nom"),
    ("assistante", "en assistante (« son nom, pour … »)"),
    ("proprietaire", "à ta place (en ton nom)"),
)
#: un Message-ID qui peut entrer tel quel dans une référence (et dans un prompt, entre crochets)
_CLEAN_MID = re.compile(r"^<[A-Za-z0-9!#$%&'*+./=?^_`{|}~@:-]{1,298}>$")
#: les rôles de dossiers reconnus (special-use, RFC 6154)
ROLES: tuple[tuple[str, str], ...] = (
    ("inbox", "Réception"), ("sent", "Envoyés"), ("drafts", "Brouillons"), ("archive", "Archives"),
    ("junk", "Indésirables"), ("trash", "Corbeille"), ("", "Autres"),
)
#: les dossiers à part (les indésirables, la corbeille) : ni gardés en entier, ni cherchés sur le serveur sans qu'on les
#: nomme (ADR 0249)
ASIDE: tuple[str, ...] = ("junk", "trash")
_ACCOUNT = re.compile(r"^([a-z0-9][a-z0-9_-]{0,39}):(.+)$", re.S)
ACCOUNT_KEY = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")


def mail_ref(account: str, message_id: str) -> str:
    """La référence d'un mail : ``compte:Message-ID`` (sans compte : le Message-ID seul)."""
    return f"{account}:{message_id}" if account else message_id


def clean_message_id(message_id: str) -> bool:
    """Un Message-ID qui peut servir tel quel de référence (ni blancs, ni crochets, borné)."""
    return bool(_CLEAN_MID.match(message_id or ""))


def assigned_ref(account: str, message_id: str, rank: int = 1) -> str:
    """La référence que l'adaptateur donne au ``rank``-ième mail distinct portant ce
    Message-ID dans ce compte : le premier garde la forme historique, les suivants
    sont numérotés ; un Message-ID impropre devient une empreinte."""
    if clean_message_id(message_id):
        local = message_id if rank <= 1 else f"{message_id}#{rank}"
    else:
        digest = hashlib.sha256((message_id or "").encode("utf-8", "replace")).hexdigest()[:20]
        local = f"#{digest}" if rank <= 1 else f"#{digest}.{rank}"
    return mail_ref(account, local)


def split_ref(ref: str) -> tuple[str, str]:
    """``(compte, Message-ID)`` d'une référence ; ``("", ref)`` pour une ancienne référence."""
    found = _ACCOUNT.match(ref or "")
    return (found.group(1), found.group(2)) if found else ("", ref or "")


def reference_key(ref: str) -> str:
    """Clé imprimable utilisable dans une URL, stable même pour un Message-ID long."""
    if 0 < len(ref) <= 200 and ref.isprintable() and "/" not in ref and not ref.startswith("#"):
        return ref
    return "#" + hashlib.sha256(ref.encode("utf-8", "replace")).hexdigest()[:24]


def reply_subject(subject: str) -> str:
    subject = " ".join((subject or "").split())
    return subject if subject.lower().startswith(("re:", "re :", "réf :", "rép :")) else f"Re: {subject}"


def forward_subject(subject: str) -> str:
    subject = " ".join((subject or "").split())
    return subject if subject.lower().startswith(("fwd:", "tr :", "tr:", "fw:")) else \
        f"{either('Tr :', 'Fwd:')} {subject}"


def forwarded_text(mail, introduction: str = "", note: str = "") -> str:
    """Le texte transféré n'est jamais coupé ; l'opérateur écrit son introduction séparément. ``note`` : une ligne de
    plus sous son en-tête (les pièces jointes qui ne le suivent pas)."""
    sender = getattr(mail, "sender", "")
    head = either(f"De : {sender}\nObjet : {mail.subject}\nÀ : {mail.to}",
                  f"From: {sender}\nSubject: {mail.subject}\nTo: {mail.to}") + (f"\n{note}" if note else "")
    title = either("Message transféré", "Forwarded message")
    return introduction.rstrip() + f"\n\n---------- {title} ----------\n{head}\n\n{mail.body}"


#: des virgules sans adresse entre elles, au bord ou au milieu (« à, » quand la copie est vide)
_EMPTY_SLOTS = re.compile(r"^[\s,]+|[\s,]+$|,[\s,]*,")
#: ce qu'un champ de destinataires (À, Copie, Copie cachée) d'un mail qu'on écrit porte au plus : en adresses, et en
#: caractères (de quoi écrire chacune avec un nom) — ADR 0339
RECIPIENTS_MAX = 100
RECIPIENTS_TEXT_MAX = 20_000


def addresses(field: str) -> list[tuple[str, str]]:
    """Les ``(nom, adresse)`` d'un en-tête (adresses en minuscules, vides écartées). Une place vide (« a@x.fr, » : un
    « À » suivi d'une copie vide) est ôtée d'abord : la lecture stricte de Python (3.13 et après) rendait sinon une
    liste vide, et un envoi ne voyait plus ses destinataires."""
    return [(n, a.lower()) for n, a in email.utils.getaddresses([_cleaned(field)]) if "@" in a]


def _cleaned(field: str) -> str:
    return _EMPTY_SLOTS.sub(lambda m: "" if m.start() == 0 or m.end() == len(m.string) else ",", field or "")


def _entries(text: str) -> list[str]:
    """Les entrées d'un champ de destinataires telles qu'on les a tapées : séparées par les virgules qui ne sont ni
    entre guillemets ni entre chevrons (« "Dupré, Élodie" <e@x.fr> » est une entrée)."""
    out, current, quoted, angle, escaped = [], [], False, 0, False
    for char in text:
        if escaped:
            escaped = False
        elif char == "\\" and quoted:
            escaped = True
        elif char == '"':
            quoted = not quoted
        elif char == "<" and not quoted:
            angle += 1
        elif char == ">" and not quoted and angle:
            angle -= 1
        elif char == "," and not quoted and not angle:
            out.append("".join(current))
            current = []
            continue
        current.append(char)
    out.append("".join(current))
    return [e.strip() for e in out if e.strip()]


def _one_address(entry: str) -> bool:
    try:
        pairs = email.utils.getaddresses([entry])
    except (ValueError, IndexError, TypeError, HeaderParseError):
        return False
    if len(pairs) != 1:
        return False
    local, at, domain = pairs[0][1].rpartition("@")
    return bool(at and local and domain) and " " not in pairs[0][1]


def recipients_problem(field: str) -> str:
    """Ce qui empêche ce champ de destinataires de partir, dit en français (vide : il peut partir) : une entrée sans
    adresse valable (« paul » dans « lea@x.fr, paul »), ou plus de ``RECIPIENTS_MAX`` adresses. Un champ vide n'a
    rien à dire. Jamais une entrée écartée en silence."""
    if len(field or "") > RECIPIENTS_TEXT_MAX:
        return f"trop long : {RECIPIENTS_TEXT_MAX} caractères au plus"
    entries = _entries(field or "")
    wrong = [e for e in entries if not _one_address(e)]
    if wrong:
        shown = ", ".join(quoted(_shown_entry(w)) for w in wrong[:5]) + (" …" if len(wrong) > 5 else "")
        return f"pas une adresse : {shown}"
    if len(entries) > RECIPIENTS_MAX:
        return f"{len(entries)} adresses : {RECIPIENTS_MAX} au plus"
    return ""


def _shown_entry(entry: str) -> str:
    """Une entrée refusée, telle qu'un message la cite : sur une ligne, bornée."""
    flat = " ".join(entry.split())
    return flat if len(flat) <= 60 else flat[:59] + "…"


def whole(field: str, limit: int) -> str:
    """Un champ de destinataires borné à ``limit`` caractères sans couper une adresse : les premières, entières, puis
    combien d'autres (« (+3) »). La première paraît toujours : sans son nom si elle n'entre pas avec lui, et même
    au-delà de la borne (une adresse ne se coupe pas). Un champ sans adresse lisible se coupe, marqué « … »."""
    if len(field or "") <= limit:
        return field or ""
    pairs = addresses(field)
    if not pairs:
        return field[:max(0, limit - 1)] + "…"
    kept: list[str] = []
    size = 0
    for name, address in pairs:
        piece = address_text(name, address)
        if size + len(piece) + 2 > limit - 8:
            if not kept:
                kept.append(address)
            break
        kept.append(piece)
        size += len(piece) + 2
    rest = len(pairs) - len(kept)
    return ", ".join(kept) + (f" (+{rest})" if rest else "")


def address_text(name: str, address: str) -> str:
    """« Nom <adresse> » tel qu'on le lit et qu'il se relit : un nom qui porte une
    virgule ou des guillemets est cité (``"Dupré, Élodie" <elodie@exemple.fr>``),
    jamais encodé en RFC 2047 — un champ « À » pré-rempli reste une seule adresse."""
    try:
        return str(Address(display_name=name or "", addr_spec=address))
    except (ValueError, IndexError, TypeError, HeaderParseError):
        return email.utils.formataddr((name, address))


def reply_recipients(mail: Mail, own: tuple[str, ...], *, everyone: bool = False) -> tuple[str, str]:
    """``(à, copie)`` d'une réponse : à l'adresse de réponse (sinon l'expéditeur) ;
    pour tous, les autres destinataires en copie — jamais ses propres adresses."""
    mine = {a.lower() for a in own}
    first = addresses(mail.reply_to) or addresses(mail.sender)
    to = [address_text(*p) for p in first if p[1] not in mine] or [mail.sender]
    if not everyone:
        return ", ".join(to), ""
    taken = {a for _, a in first} | mine
    cc = []
    for name, address in addresses(mail.to) + addresses(mail.cc):
        if address not in taken:
            taken.add(address)
            cc.append(address_text(name, address))
    return ", ".join(to), ", ".join(cc)


@dataclass(frozen=True, slots=True)
class Attachment:
    name: str
    mime: str
    size: int


@dataclass(frozen=True, slots=True)
class Mail:
    message_id: str
    sender: str  # « Nom <adresse> » tel qu'écrit
    address: str  # l'adresse seule, en minuscules
    subject: str
    date: int  # instant (µs), 0 si illisible
    body: str  # texte brut, borné
    to: str = ""
    in_reply_to: str = ""
    #: un envoi de masse (lettre d'information, notification automatique)
    bulk: bool = False
    account: str = ""
    folder: str = ""
    cc: str = ""
    reply_to: str = ""
    references: str = ""
    #: les drapeaux du serveur (lu, suivi, répondu)
    seen: bool = False
    flagged: bool = False
    answered: bool = False
    attachments: tuple[Attachment, ...] = ()
    has_html: bool = False
    #: source de lecture, jamais transmise au modèle ; assainie avant tout rendu web
    html: str = ""
    #: Un ancien cache peut ne contenir qu'un extrait ; le lecteur peut le compléter.
    complete: bool = True
    #: la référence attribuée par l'adaptateur (vide : la forme historique ``compte:Message-ID``)
    key: str = ""
    #: un autre mail de ce compte porte le même Message-ID avec un autre contenu : méfiance
    twin: bool = False
    #: ses pièces (jointes, images intégrées) sont gardées avec lui ; faux pour un mail gardé avant qu'elles le soient
    #: (ADR 0172) : ``reread`` le relit sur le serveur, et les garde
    parts_kept: bool = True

    @property
    def ref(self) -> str:
        return self.key or mail_ref(self.account, self.message_id)


@dataclass(frozen=True, slots=True)
class MailQuery:
    account: str = ""
    #: les boîtes où chercher (``None`` : toutes) — celles dont elle peut se servir ici (ADR 0185)
    accounts: tuple[str, ...] | None = None
    folder: str = ""
    text: str = ""
    sender: str = ""
    #: chaque mot dans le nom ou l'adresse d'un même destinataire (« À » ou copie)
    recipient: str = ""
    seen: bool | None = None
    flagged: bool | None = None
    refs: tuple[str, ...] | None = None
    exclude: tuple[str, ...] = ()
    #: arrivés depuis cet instant (µs, compris), avant celui-ci (µs, exclu) ; 0 : sans borne
    since: int = 0
    until: int = 0


@dataclass(frozen=True, slots=True)
class MailHit:
    ref: str
    message_id: str
    account: str
    subject: str
    date: int
    who: str
    sent: bool = False


@dataclass(frozen=True, slots=True)
class Found:
    """Ce qu'une recherche sur le serveur a donné (``search_server``, ADR 0249)."""

    #: les mails ramenés à l'instant (gardés ici, jamais rendus par ``fetch_new``)
    kept: int = 0
    #: ceux qui correspondent encore sur le serveur sans être ici
    left: int = 0
    #: les dossiers où l'on n'a pas cherché (refusés, changés sur le serveur, au-delà de ce qu'une recherche parcourt)
    skipped: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Contact:
    address: str
    name: str
    received: int
    sent: int
    last: int


@dataclass(frozen=True, slots=True)
class Correspondent:
    """Un correspondant d'une boîte dans les mails qu'une lecture a parcourus (``correspondents_since``, l'annuaire :
    ADR 0298) : l'expéditeur d'un mail reçu, un destinataire (copies comprises) d'un mail parti ; le dernier nom qu'il
    y porte, combien de mails reçus de lui et partis vers lui, le premier et le dernier (µs, leur date)."""

    account: str
    address: str
    name: str
    received: int
    sent: int
    first: int
    last: int


@dataclass(frozen=True, slots=True)
class CorrespondentsSince:
    """Ce qu'une lecture de ``correspondents_since`` a trouvé, où elle s'est arrêtée (les mails gardés, les envois : à
    repasser à la suivante), et s'il en reste après."""

    people: tuple[Correspondent, ...] = ()
    cursor: tuple[int, int] = (0, 0)
    more: bool = False


#: ce qu'un mail écrit à la main peut joindre (ADR 0214) : une pièce, au plus ce que le courrier garde d'une pièce
#: (ADR 0172) ; un mail, au plus tant de pièces et tant d'octets en tout (il tient en mémoire le temps de partir)
PIECE_MAX = 25 * 1024 * 1024
PIECES_MAX = 10
PIECES_TOTAL_MAX = 50 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class File:
    name: str
    mime: str
    data: bytes


@dataclass(frozen=True, slots=True)
class Sent:
    """Un mail parti de sa boîte : par elle (``by`` vide, après accord) ou par un
    opérateur depuis la console (``by`` = son adresse) — elle le sait (``email.sent``)."""

    message_id: str
    to: str
    subject: str
    body: str
    date: int
    in_reply_to: str = ""
    by: str = ""
    account: str = ""
    #: le brouillon d'où il vient (vide : écrit directement)
    draft: str = ""
    cc: str = ""
    attachments: tuple[Attachment, ...] = ()
    #: les destinataires que le serveur d'envoi a refusés (le mail est parti pour les autres) — ADR 0339
    refused: tuple[str, ...] = ()

    @property
    def ref(self) -> str:
        return mail_ref(self.account, self.message_id)


@dataclass(frozen=True, slots=True)
class AccountInfo:
    """Un compte, sans ses secrets : ce que le plugin et la console en savent."""

    key: str
    label: str
    address: str
    #: le nom de son opérateur, pour écrire en assistante ou à sa place
    display_name: str = ""
    voice: str = "elle"
    #: son nom d'expéditrice quand elle écrit en son nom (vide : celui par défaut)
    sender_name: str = ""
    tone: str = ""
    instructions: str = ""
    signature: str = ""
    #: ses consignes de tri : où ranger, de quoi prévenir, ce qui appelle une réponse (ADR 0243)
    triage_instructions: str = ""
    #: les dossiers qu'elle relève (les autres se consultent)
    folders: tuple[str, ...] = ("INBOX",)
    #: tout son courrier est gardé ici : ses dossiers, sauf ``ASIDE``, téléchargés en entier (ADR 0249)
    keep_all: bool = False
    ready: bool = False
    can_send: bool = False
    enabled: bool = True
    #: ses réglages sans secret, pour les montrer (« lire » : « imap.x.fr:993, SSL, utilisateur u »)
    details: tuple[tuple[str, str], ...] = ()
    #: à qui est cette boîte (ADR 0185) : vide, ses propriétaires (toi) ; ``elle`` ; ``personne:<clé>``
    owner: str = ""

    @property
    def name(self) -> str:
        return self.label or self.key

    @property
    def hand_name(self) -> str:
        """Le nom sous lequel part ce qu'une personne écrit elle-même depuis cette boîte (vide : l'adresse seule) ;
        la voix ne régit que ce qu'elle écrit (ADR 0339)."""
        return self.display_name.strip()


#: les attributs special-use d'un dossier qui ne range que des copies d'autres dossiers (RFC 6154) ; et ceux de Gmail
#: par leur nom, pour un serveur qui ne les dit pas
COPIES = frozenset({"all", "important", "flagged"})
_GMAIL_COPIES = frozenset({"all mail", "tous les messages", "important", "starred", "suivis"})


@dataclass(frozen=True, slots=True)
class Folder:
    account: str
    name: str  # le nom IMAP (décodé)
    role: str = ""  # voir ``ROLES``
    polled: bool = False
    total: int = 0
    unseen: int = 0
    last_sync: int = 0  # µs, 0 : jamais relu
    #: tout son historique est ici (``keep_history`` est allé jusqu'au bout, ADR 0249)
    complete: bool = False
    #: son attribut special-use (RFC 6154), sans barre (``sent``, ``all``…) ; vide s'il n'en a pas
    special: str = ""
    #: sa dernière panne à lui seul (vide : il se relève) — ADR 0339
    error: str = ""
    #: les mails que le serveur a refusé de rendre à chaque essai, abandonnés : combien (ADR 0339)
    given_up: int = 0

    @property
    def copies(self) -> bool:
        """Un dossier qui ne range que des copies d'autres (Gmail : « Tous les messages », « Important », « Suivis ») :
        ni gardé en entier, ni synchronisé avec tout le reste, ni montré deux fois (ADR 0339)."""
        if self.special in COPIES:
            return True
        head, _, leaf = self.name.partition("/")
        return head in ("[Gmail]", "[Google Mail]") and leaf.strip().lower() in _GMAIL_COPIES

    @property
    def label(self) -> str:
        if self.role:
            return dict(ROLES)[self.role]
        return self.name.replace("INBOX.", "").replace("INBOX/", "") or self.name


@dataclass(frozen=True, slots=True)
class Draft:
    """Un brouillon : écrit par elle (``author`` vide) ou par un opérateur."""

    id: str
    account: str
    to: str
    subject: str
    body: str
    cc: str = ""
    #: la référence du mail auquel il répond (vide : un nouveau mail)
    reply_to: str = ""
    #: citer le mail auquel il répond sous le texte
    quote: bool = True
    author: str = ""
    created: int = 0
    updated: int = 0
    #: ``brouillon`` | ``envoye`` | ``abandonne``
    state: str = "brouillon"
    #: le Message-ID du mail parti (une fois envoyé)
    sent_id: str = ""
    #: retouché par un opérateur après qu'elle l'a écrit
    edited_by: str = ""
    #: sa version, gardée à la première retouche et jamais réécrite (vide : jamais retouché)
    original_body: str = ""


@dataclass(frozen=True, slots=True)
class Preview:
    """Exactement ce qui partira : les en-têtes et le texte final, et son condensé."""

    sender: str
    to: str
    cc: str
    subject: str
    text: str
    digest: str
    #: pourquoi il ne peut pas partir tel quel (vide : il peut)
    blocked: str = ""


@dataclass(frozen=True, slots=True)
class Moved:
    """Ce qu'a fait un déplacement par lot (``MailPort.move_many``, ADR 0302) : chaque mail déplacé et son dossier
    d'arrivée, chaque mail refusé et pourquoi (ce que le serveur a répondu, une donnée)."""

    done: dict[str, str]
    refused: dict[str, str]


@dataclass(frozen=True, slots=True)
class AccountStatus:
    key: str
    #: le dernier relevé (µs), 0 : jamais
    last_poll: int = 0
    #: la dernière erreur (vide : tout va bien)
    error: str = ""
    error_at: int = 0
    #: les dossiers relevés que le serveur n'a plus : ils ne se relèvent plus (ADR 0339)
    missing: tuple[str, ...] = ()


class MailPort(Protocol):
    def find_ref(self, key: str) -> str | None: ...

    async def older(self, account: str, folder: str, limit: int = 50) -> int: ...

    def messages_page(self, query: MailQuery, page: int = 1, size: int = 25) -> Page[Mail]: ...

    def outgoing_page(self, query: MailQuery, page: int = 1, size: int = 25) -> Page[tuple[Mail | Sent, bool]]: ...

    def contacts_page(self, account: str = "", text: str = "", page: int = 1, size: int = 25) -> Page[Contact]: ...

    def correspondents_since(self, cursor: tuple[int, int], limit: int) -> CorrespondentsSince:
        """Les correspondants de chaque boîte dans les ``limit`` mails gardés et les ``limit`` envois arrivés après
        ``cursor`` (leur ordre d'arrivée ; ce que l'historique ou une recherche ramène compte aussi), par boîte : un
        mail reçu dit son expéditeur, un mail parti ses destinataires ; jamais l'adresse de la boîte elle-même, ni deux
        fois le même mail (ses copies, sa copie locale). ``cursor`` : celui que rendait la lecture d'avant ((0, 0) :
        depuis le début)."""
        ...

    def exchanged(self, since: int, *, limit: int = 2000, accounts: Sequence[str] | None = None) \
            -> list[Correspondent]:
        """Les adresses avec qui chaque boîte échange vraiment depuis ``since`` (µs, la date des mails) : qui lui a
        écrit et à qui elle a écrit (ce qu'elle sait d'un contact, ADR 0298) — combien de mails reçus et partis, le
        dernier ; le plus récent d'abord, ``limit`` au plus. Jamais l'adresse de la boîte, ni deux fois le même mail."""
        ...

    def letters_from(self, address: str, *, since: int = 0, limit: int = 30,
                     accounts: Sequence[str] | None = None) -> list[Mail]:
        """Les derniers mails reçus de cette adresse depuis ``since`` (µs, leur date), dans ces boîtes (``None`` :
        toutes), chacun une fois, le plus récent d'abord, ``limit`` au plus (200) ; leur corps peut n'être qu'un
        extrait."""
        ...

    def thread_page(self, ref: str, page: int = 1, size: int = 25) -> Page[MailHit]: ...

    def search_page(self, text: str, limit: int = 25, offset: int = 0) -> list[MailHit]: ...

    def search_count(self, text: str) -> int: ...

    def drafts_page(self, text: str = "", page: int = 1, size: int = 25) -> Page[Draft]: ...

    async def document(self, ref: str) -> Mail | None: ...

    async def file(self, ref: str, part: str) -> File: ...

    async def reread(self, ref: str) -> Mail | None:
        """Relit un mail reçu sur le serveur et le garde entier, pièces comprises (ADR 0172)."""
        ...

    def inline_images(self, ref: str) -> tuple[tuple[str, str, bytes], ...]:
        """Les images intégrées gardées d'un mail, que son HTML désigne par ``cid:`` : (Content-ID, type, octets),
        bornées (ADR 0172). Lecture seule : l'inspecteur."""
        ...

    def images_shown(self, address: str) -> bool:
        """Les images distantes des mails de cet expéditeur s'affichent-elles d'emblée (ADR 0175) ? Lecture seule :
        l'inspecteur."""
        ...

    async def show_images(self, address: str, shown: bool) -> None:
        """Retient (ou oublie) que les images distantes de cet expéditeur s'affichent : un réglage de l'opérateur,
        qu'oublier ce correspondant efface aussi. Lève ``RuntimeError`` (en français) sans endroit où le garder."""
        ...

    async def forward(self, ref: str, to: str, subject: str, body: str, *, cc: str = "", by: str = "",
                      attachments: bool = True, bcc: str = "", files: tuple[File, ...] = ()) -> str:
        """Transfère un mail, ses pièces avec si ``attachments`` ; ``files`` s'y ajoutent, ``bcc`` comme pour ``send``."""
        ...

    def configured(self) -> bool:
        """Au moins un compte prêt à relever."""
        ...

    def accounts(self) -> list[AccountInfo]: ...

    def account(self, key: str) -> AccountInfo | None: ...

    async def fetch_new(self, limit: int) -> list[Mail]:
        """Les mails arrivés dans les dossiers relevés de chaque compte et pas encore
        accusés (``ack``) : rendus à chaque relevé jusqu'à l'accusé, puis plus jamais,
        même s'ils changent de dossier."""
        ...

    def ack(self, refs: Sequence[str]) -> None:
        """Accuse ces mails rendus par ``fetch_new`` : ils sont remarqués (écrits au
        journal), le relevé ne les rendra plus. Un passage interrompu avant l'accusé
        les retrouve au relevé suivant."""
        ...

    def waiting(self) -> frozenset[str]:
        """Les références des mails rendus par ``fetch_new`` et pas encore accusés :
        ceux que son tri n'a pas encore lus (ADR 0240)."""
        ...

    def seen_elsewhere(self) -> list[str]:
        """Les références des mails lus ailleurs (dans un autre client) depuis la
        dernière fois qu'on l'a demandé (vidé à la lecture)."""
        ...

    async def get(self, ref: str) -> Mail | None: ...

    async def recent(self, limit: int) -> list[Mail]: ...

    def cached(self, limit: int, *, account: str = "", folder: str = "") -> list[Mail]:
        """Les derniers mails déjà arrivés, sans relever (lecture seule : l'inspecteur)."""
        ...

    def cached_one(self, ref: str) -> Mail | None:
        """Un mail déjà arrivé, sans relever (lecture seule : l'inspecteur)."""
        ...

    def search(self, text: str, limit: int, *, account: str = "") -> list[Mail]: ...

    def folders(self, account: str) -> list[Folder]:
        """Les dossiers connus d'un compte (sans aller au serveur)."""
        ...

    async def refresh_folders(self, account: str) -> list[Folder]: ...

    async def create_folder(self, account: str, name: str) -> str:
        """Crée un dossier sur le serveur et s'y abonne (les autres clients le montrent) ; rend son nom sur le
        serveur, sous la racine des dossiers de la boîte (``INBOX.Factures`` chez certains). « / » sépare un
        sous-dossier. Un dossier qui existe déjà est rendu tel quel. Lève ``ValueError`` (en français) pour un nom
        impropre (ADR 0248)."""
        ...

    async def search_server(self, query: MailQuery, want: int) -> Found:
        """Cherche sur le serveur d'une boîte (``query.account``), dans ``query.folder`` ou dans tous ses dossiers
        sauf ``ASIDE`` : chaque mot de ``query.text`` dans l'objet, l'expéditeur ou le texte, chaque mot de
        ``query.sender`` dans l'expéditeur, de ``query.recipient`` dans un destinataire ; sa période (au jour près,
        un peu plus large : la page relit l'heure exacte) et les suivis. Sans aucun de ces critères, rien. Garde ici
        les ``want`` plus récents qui correspondent et n'y sont pas encore — jamais rendus par ``fetch_new`` — et dit
        combien d'autres attendent (ADR 0249)."""
        ...

    async def keep_history(self, account: str, limit: int) -> int:
        """Tout garder en local (``AccountInfo.keep_all``) : ramène jusqu'à ``limit`` mails plus anciens que ceux
        gardés, la réception d'abord puis chaque dossier sauf ``ASIDE``, jamais rendus par ``fetch_new`` ; un
        dossier allé jusqu'au bout devient ``Folder.complete``. Rend combien ; 0 : tout est là (ADR 0249)."""
        ...

    async def sync_folder(self, account: str, folder: str, limit: int) -> int:
        """Relit un dossier pour la console ; rend le nombre de mails nouveaux dans le
        cache. Un dossier qu'elle relève garde le curseur de la relève : ce que la
        console vient de ranger, ``fetch_new`` le lui rendra quand même."""
        ...

    async def set_flags(self, ref: str, *, seen: bool | None = None, flagged: bool | None = None) -> None: ...

    async def mark_seen(self, refs: Sequence[str]) -> int:
        """Marque ces mails comme lus sur le serveur, **par lot** (une session par
        compte et par dossier, pas une par mail) ; rend combien n'ont pas pu l'être."""
        ...

    async def move(self, ref: str, folder: str) -> str:
        """Déplace ; rend le dossier d'arrivée."""
        ...

    async def archive(self, ref: str) -> str: ...

    async def trash(self, ref: str) -> str: ...

    async def move_many(self, refs: Sequence[str], *, folder: str = "", role: str = "") -> Moved:
        """Déplace ces mails **par lot** (ADR 0302) : une session par compte, chaque dossier de départ ouvert une fois.
        ``folder`` : ce dossier, dans la boîte de chacun (un mail qui y est déjà compte comme déplacé) ; ``role``
        (``archive``, ``trash``) : le dossier de ce rôle dans sa boîte (un mail qui y est déjà est refusé, comme
        ``archive`` et ``trash``). Ne lève pas pour un mail : ce qui n'a pas pu se faire est rendu refusé."""
        ...

    async def delete(self, ref: str) -> None:
        """Supprime définitivement (seulement depuis la corbeille)."""
        ...

    async def drop_account(self, key: str) -> int:
        """Une boîte retirée : tout ce qui est gardé ici d'elle s'efface (ses mails, leurs pièces, ses dossiers, ses
        brouillons, ses envois, son état) ; rend combien de mails. Ce qui a été oublié reste oublié (ADR 0339)."""
        ...

    async def send(self, to: str, subject: str, body: str, in_reply_to: str = "", by: str = "", *,
                   account: str = "", cc: str = "", quote: bool = False, bcc: str = "",
                   files: tuple[File, ...] = ()) -> str:
        """Envoie depuis un compte (le premier prêt, par défaut) ; ``in_reply_to`` est la
        référence du mail auquel on répond. ``files`` : ses pièces, gardées avec lui (ADR 0172). ``bcc`` : ses copies
        cachées, qui ne sont gardées nulle part ici (ADR 0214). Rend le Message-ID parti (gardé dans
        « Envoyés », avec qui l'a écrit, et ses destinataires visibles que le serveur a refusés). Lève si l'envoi
        échoue — et si le serveur refuse tous ses destinataires visibles : rien ne part (ADR 0339)."""
        ...

    def refused_hidden(self, message_id: str) -> tuple[str, ...]:
        """Les copies cachées que le serveur d'envoi a refusées pour ce mail qui vient de partir : dites une fois à qui
        l'envoie (rendues, puis oubliées), gardées nulle part — ni avec l'envoi, ni dans sa vie (ADR 0214, 0339)."""
        ...

    def sent_mails(self, limit: int, *, account: str = "") -> list[Sent]:
        """Les derniers mails partis, le plus récent d'abord (lecture seule)."""
        ...

    def sent_mail(self, message_id: str) -> Sent | None: ...

    def save_draft(self, draft: Draft) -> Draft:
        """Crée (``id`` vide) ou remplace un brouillon ; rend ce qui est gardé."""
        ...

    def draft(self, draft_id: str) -> Draft | None: ...

    def drafts(self, limit: int, *, state: str = "") -> list[Draft]: ...

    def recent_edits(self, account: str, limit: int) -> list[Draft]:
        """Ses brouillons de ce compte partis après une retouche, le plus récent d'abord :
        ``original_body`` est sa version, ``body`` ce qui est parti (sans signature ni citation)."""
        ...

    def discard_draft(self, draft_id: str) -> None: ...

    def preview(self, draft_id: str) -> Preview | None:
        """Ce qui partirait si on envoyait ce brouillon maintenant."""
        ...

    async def send_draft(self, draft_id: str, *, by: str = "", digest: str = "") -> str:
        """Envoie un brouillon tel que ``preview`` le montre ; refuse (``ValueError``)
        si ``digest`` ne correspond plus (il a changé depuis qu'on l'a lu)."""
        ...

    async def test(self, account: str) -> tuple[bool, str]:
        """Se connecte (lecture puis envoi) ; rend si tout va bien et ce qui s'est passé, en français."""
        ...

    def status(self, account: str) -> AccountStatus: ...

    def signin(self, account: str) -> SignIn | None:
        """Où en est la connexion Microsoft de cette boîte ; ``None`` : elle entre par mot de passe."""
        ...

    async def start_signin(self, account: str) -> SignIn:
        """Commence la connexion Microsoft : un code à entrer sur une page de Microsoft ; elle se termine d'elle-même
        quand la personne l'a fait. Refusée (``RuntimeError``, dite en français) sans application déclarée."""
        ...

    async def forget(self, subject: str) -> int:
        """Oublie un correspondant (``mail:<adresse>``, ``contracts.email.address_handle``) : ses mails, ce
        qui lui a été écrit et ce qui lui répondait (brouillons, envois) ; une relecture ne ramène pas ses
        mails. Rend combien de lignes ont été effacées (0 pour un autre sujet). Facultatif : c'est un crochet que
        le runtime cherche par ``getattr`` sur chaque port (ports/__init__.py), et le courrier du simulateur n'en a
        pas."""
        ...
