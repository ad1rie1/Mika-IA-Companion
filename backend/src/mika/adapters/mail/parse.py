"""Lire un mail brut : en-têtes utiles, texte brut (même d'un mail HTML, sans
scripts ni styles), pièces jointes (nom, type, taille — jamais leur contenu),
envoi de masse reconnu.

``parse_parts`` rend aussi ses pièces avec leurs octets (``Part``), que le
cache garde (ADR 0172) : chaque pièce jointe, à son rang (celui du lien de
téléchargement), et chaque image intégrée que le HTML désigne par ``cid:``.
Elles ne vont qu'au cache, jamais au modèle.

Ce que tient un vrai mail (ADR 0339) :

- **le corps** est fait de toutes ses parties texte en ligne, dans l'ordre (Apple Mail coupe le texte autour d'une
  photo) ; d'une alternative, on lit la version voulue (le texte, ou le HTML pour la liseuse) ;
- **une pièce jointe** est toute feuille qui n'est ni ce corps, ni une autre version de ce corps, ni une image que
  le HTML désigne par ``cid:`` : un message joint, une invitation, un PDF sans nom reçoivent un nom de repli. Une
  petite image désignée par ``cid:`` (la signature d'Outlook, ``image001.png``) n'est qu'intégrée, sauf si on l'a
  jointe (``attachment``) ; une lourde (une photo collée dans le corps) est aussi une pièce jointe ;
- **une partie texte se décode seule** : son jeu de caractères s'il est connu, sinon l'UTF-8 strict, sinon le
  Windows-1252 ; un HTML qui ne le déclare pas en en-tête le dit dans sa balise ``meta`` ;
- **un en-tête illisible** ne rend illisible que lui ; les destinataires (À, Cc, Répondre à) ne se coupent jamais
  au caractère (au plus, au nombre d'adresses entières) ;
- **la date** vient de l'en-tête ``Date`` ; absente, avant 1990, ou au-delà de l'arrivée sur le serveur
  (``arrived``, l'INTERNALDATE) avec une marge, c'est l'arrivée qui compte.

Le texte d'un mail HTML se lit en **une passe linéaire** sur une source bornée
(``ports.preprocess.html_text``) : un mail de 5 Mo bâti pour faire revenir une
expression régulière en arrière ne fige plus rien. Un mail sans Message-ID
reçoit un identifiant tiré de son contenu (le même mail rangé dans deux
dossiers garde le même)."""

from __future__ import annotations

import codecs
import email.header
import email.utils
import hashlib
import html
import re
from collections.abc import Iterator
from dataclasses import dataclass
from email import policy
from email.parser import BytesParser
from typing import Any
from urllib.parse import unquote

from mika.ports.mail import Attachment, File, Mail, address_text
from mika.ports.preprocess import html_text

BODY_MAX = 20_000
HTML_MAX = 200_000
HEADER_MAX = 300
#: les destinataires d'un en-tête gardés au plus (au-delà, les suivants ne sont pas gardés : jamais une adresse coupée)
ADDRESSES_MAX = 200
#: un en-tête de destinataires plus long que ceci se réécrit, adresse par adresse
ADDRESS_TEXT_MAX = 20_000
#: ce qu'on lit d'un en-tête de destinataires démesuré (coupé à la dernière virgule avant)
_ADDRESS_INPUT_MAX = 400_000
#: la date d'un en-tête plus tardive que l'arrivée de plus que ceci (µs) est fausse
DATE_AHEAD = 2 * 86_400 * 1_000_000
#: une date d'en-tête plus ancienne que ceci (µs, le 1er janvier 1990) est fausse
DATE_FLOOR = 631_152_000 * 1_000_000
#: ce qu'on lit du début d'un HTML pour y trouver son jeu de caractères
_META_WINDOW = 4096
_META_CHARSET = re.compile(rb"<meta[^>]{0,300}?charset\s*=\s*[\"']?\s*([A-Za-z0-9_.:\-]{1,40})", re.I)
#: une image intégrée que le HTML désigne reste aussi une pièce jointe à partir de ce poids (octets) : une photo
#: collée dans le corps (iPhone, Gmail) se regarde, se transfère, se pose sur l'établi ; un logo de signature, non
INLINE_PIECE_MIN = 64 * 1024
#: un ``cid:`` dans un HTML (jusqu'au premier guillemet, blanc, chevron ou parenthèse)
_CID_REF = re.compile(r"cid:([^\"'\s<>()]{1,500})", re.I)
#: des jeux déclarés qui ne disent rien du contenu
_UNKNOWN_CHARSETS = frozenset({"unknown-8bit", "x-unknown", "unknown", "x-user-defined", "8bit", "default"})
_TEXT_BODY = ("text/plain", "text/html")
#: le nom donné à une pièce qui n'en a pas, selon son type
_FALLBACK_NAMES = {"message/rfc822": "message.eml", "text/calendar": "invitation.ics",
                   "application/ics": "invitation.ics"}
_EXTENSIONS = {"application/pdf": ".pdf", "text/plain": ".txt", "text/html": ".html", "text/csv": ".csv",
               "image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp",
               "image/heic": ".heic", "application/zip": ".zip", "application/msword": ".doc",
               "application/vnd.ms-excel": ".xls", "application/json": ".json", "application/xml": ".xml",
               "text/xml": ".xml", "audio/mpeg": ".mp3", "video/mp4": ".mp4", "text/rfc822-headers": ".txt",
               "message/delivery-status": ".txt", "application/pkcs7-signature": ".p7s",
               "application/pgp-signature": ".asc",
               "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
               "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx"}
_NOREPLY = ("noreply", "no-reply", "ne-pas-repondre", "nepasrepondre", "donotreply", "do-not-reply",
            "mailer-daemon")


@dataclass(frozen=True, slots=True)
class Part:
    """Une pièce d'un mail avec ses octets : une pièce jointe (``position`` : son rang parmi elles) ou une image
    intégrée (``position`` -1) ; ``content_id`` : son Content-ID nu, en minuscules (vide s'il n'en a pas) ;
    ``data`` à ``None`` : illisible."""

    position: int
    name: str
    mime: str
    content_id: str
    data: bytes | None


def strip_html(raw: str) -> str:
    """Le texte d'un corps HTML, en temps linéaire sur une source bornée."""
    return html_text(raw)


# ── les en-têtes, chacun pour soi ──

def _raw_header(msg: Any, name: str) -> str:
    """Un en-tête tel qu'il est écrit, décodé au mieux (RFC 2047) : le repli quand sa lecture stricte échoue."""
    try:
        for key, value in msg.raw_items():
            if key.lower() == name.lower():
                raw = str(value).encode("utf-8", "surrogateescape").decode("utf-8", "replace")
                try:
                    return str(email.header.make_header(email.header.decode_header(raw)))
                except Exception:  # un encodage RFC 2047 cassé : le texte brut
                    return raw
    except Exception:  # une liste d'en-têtes illisible : rien
        return ""
    return ""


def _header_text(msg: Any, name: str) -> str:
    """Un en-tête entier, sur une ligne ; un en-tête que la lecture stricte refuse se relit tel qu'écrit."""
    try:
        value = msg.get(name, "")
        text = str(value or "")
    except Exception:  # un en-tête mal formé (AttributeError, HeaderParseError…) : il seul se relit en brut
        text = _raw_header(msg, name)
    return " ".join(text.split())


def _header(msg: Any, name: str) -> str:
    return _header_text(msg, name)[:HEADER_MAX]


def _address_header(msg: Any, name: str) -> str:
    """Un en-tête de destinataires, jamais coupé au caractère : tel quel s'il est raisonnable, sinon réécrit adresse
    par adresse (les ``ADDRESSES_MAX`` premières, entières)."""
    text = _header_text(msg, name)
    if len(text) > _ADDRESS_INPUT_MAX:
        text = text[:text.rfind(",", 0, _ADDRESS_INPUT_MAX) if "," in text[:_ADDRESS_INPUT_MAX] else 0]
    if not text:
        return ""
    try:
        pairs = email.utils.getaddresses([text])
    except Exception:  # une liste illisible : gardée telle quelle si elle est courte
        return text if len(text) <= ADDRESS_TEXT_MAX else ""
    if len(text) <= ADDRESS_TEXT_MAX and len(pairs) <= ADDRESSES_MAX:
        return text
    return ", ".join([address_text(n, a) for n, a in pairs if "@" in a][:ADDRESSES_MAX])


def _from(msg: Any) -> tuple[str, str]:
    """L'expéditeur, tel qu'écrit (réécrit s'il est démesuré), et son adresse, lue de l'en-tête entier."""
    text = _header_text(msg, "From")
    try:
        name, address = email.utils.parseaddr(text)
    except Exception:  # un expéditeur illisible : son texte seul
        name, address = "", ""
    if len(text) <= 200:
        return text, address.lower()
    return (address_text(name[:120], address) if address else text[:200]), address.lower()


def _date(msg: Any, arrived: int) -> int:
    """L'instant du mail (µs) : celui de son en-tête ``Date``, sauf absent ou absurde (avant 1990, ou plus tard que
    son arrivée sur le serveur, avec une marge) — alors son arrivée, si on la connaît."""
    stated = 0
    try:
        stated = int(email.utils.parsedate_to_datetime(_header_text(msg, "Date")).timestamp() * 1_000_000)
    except Exception:  # une date illisible (ou hors des bornes de Python) : pas de date écrite
        stated = 0
    if stated < DATE_FLOOR:
        stated = 0
    if arrived > 0 and (not stated or stated > arrived + DATE_AHEAD):
        return arrived
    return stated


# ── les parties ──

def _safe(read: Any, default: Any) -> Any:
    try:
        return read()
    except Exception:  # un en-tête de partie illisible : la valeur par défaut
        return default


def _type(part: Any) -> str:
    return str(_safe(part.get_content_type, "application/octet-stream") or "application/octet-stream").lower()


def _name(part: Any) -> str:
    return " ".join(str(_safe(part.get_filename, "") or "").split())


def _disposition(part: Any) -> str:
    return str(_safe(part.get_content_disposition, "") or "").lower()


def _cid(part: Any) -> str:
    return content_id(_header_text(part, "Content-ID"))


def content_id(header: str) -> str:
    """Un Content-ID tel que ``cid:`` le désigne : sans chevrons ni espaces, en minuscules."""
    return header.strip().strip("<>").strip().lower()


def _codec(name: str) -> str:
    """Le codec de ce jeu de caractères déclaré, s'il est connu (``x-mac-roman``, ``cp-850`` compris) ; sinon vide."""
    name = (name or "").strip().strip("\"'").lower()
    if not name or name in _UNKNOWN_CHARSETS:
        return ""
    candidates = [name, name.removeprefix("x-"), name.replace("-", "").replace("_", ""),
                  name.removeprefix("x-").replace("-", "").replace("_", "")]
    for candidate in candidates:
        try:
            info = codecs.lookup(candidate)
        except (LookupError, ValueError):
            continue
        try:
            b"".decode(info.name)  # un codec qui n'est pas un jeu de texte (base64, rot13) lève ici
        except LookupError:
            continue
        return info.name
    return ""


def _decode(data: bytes, declared: str, *, sniff: bool = False) -> str:
    """Des octets de texte : le jeu déclaré s'il est connu (puis celui de la balise ``meta`` d'un HTML), sinon l'UTF-8
    strict, sinon le Windows-1252 (un octet inconnu devient « � ») ; jamais une exception. Un « us-ascii » qui porte
    des octets de 8 bits ment : l'UTF-8 strict, puis le Windows-1252."""
    codec = _codec(declared)
    if not codec and sniff:
        found = _META_CHARSET.search(data[:_META_WINDOW])
        codec = _codec(found.group(1).decode("ascii", "replace")) if found else ""
    for attempt in ([codec] if codec else []) + ["utf-8"]:
        try:
            return data.decode(attempt)
        except (UnicodeDecodeError, LookupError):
            continue
    if codec and codec not in ("utf-8", "ascii"):
        return data.decode(codec, "replace")
    return data.decode("cp1252", "replace")


def _text(part: Any) -> str:
    """Le texte d'une partie texte, décodé par elle-même (``_decode``)."""
    data = _safe(lambda: part.get_payload(decode=True), b"")
    if not isinstance(data, bytes | bytearray):
        return ""
    declared = str(_safe(part.get_content_charset, "") or "")
    return _decode(bytes(data), declared, sniff=_type(part) == "text/html")


def _is_body_text(part: Any, top: bool) -> bool:
    """Une partie texte qui fait le corps : du texte ou du HTML, en ligne, sans nom (le message lui-même, ou une
    version d'une alternative, même nommés, ne sont pas des pièces s'ils ne sont pas déclarés joints)."""
    return (_type(part) in _TEXT_BODY and _disposition(part) != "attachment"
            and (top or not _name(part)))


def _children(part: Any) -> list[Any]:
    return list(_safe(lambda: list(part.iter_parts()), []))


def _is_container(part: Any) -> bool:
    return _type(part).startswith("multipart/") and bool(_safe(part.is_multipart, False))


def _body_parts(part: Any, prefer: str, top: bool = False) -> list[Any]:
    """Les parties qui font le corps, dans l'ordre, la version ``prefer`` (``plain`` ou ``html``) choisie dans chaque
    alternative. Un message joint n'en fait jamais partie."""
    if not _is_container(part):
        return [part] if _is_body_text(part, top) else []
    kind = _type(part)
    kids = _children(part)
    if kind == "multipart/alternative":
        # une version de l'alternative fait le corps même nommée (``text/html; name=…``) : elle n'est pas jointe
        options = [found for found in (_body_parts(kid, prefer, top=True) for kid in kids) if found]
        wanted = f"text/{prefer}"
        ranked = reversed(options) if prefer == "html" else iter(options)
        for found in ranked:
            if any(_type(p) == wanted for p in found):
                return found
        return options[-1] if prefer == "html" and options else (options[0] if options else [])
    if kind == "multipart/related":
        return _body_parts(kids[0], prefer, top) if kids else []
    out: list[Any] = []
    for kid in kids:
        out.extend(_body_parts(kid, prefer))
    return out


def _leaves(part: Any, alternative: bool = False) -> Iterator[tuple[Any, bool]]:
    """Les feuilles du mail, dans l'ordre, et si chacune est dans une alternative (un message joint est une feuille :
    on n'y descend pas)."""
    if _is_container(part):
        inside = alternative or _type(part) == "multipart/alternative"
        for kid in _children(part):
            yield from _leaves(kid, inside)
    else:
        yield part, alternative


def cid_refs(rich: str) -> frozenset[str]:
    """Les Content-ID que ce HTML désigne par ``cid:``, comme ``content_id`` les écrit."""
    return frozenset(content_id(unquote(found)) for found in _CID_REF.findall(rich or ""))


@dataclass(frozen=True, slots=True)
class _Read:
    """Un mail lu une fois : son corps texte, son HTML, ses pièces (dans leur ordre) et ses images intégrées seules."""

    body: str
    rich: str
    has_html: bool
    pieces: tuple[Any, ...]
    inline: tuple[Any, ...]


def _fallback_name(mime: str) -> str:
    return _FALLBACK_NAMES.get(mime) or "piece-jointe" + _EXTENSIONS.get(mime, "")


def _piece_name(part: Any) -> str:
    return _name(part)[:200] or _fallback_name(_type(part))


def _read(msg: Any) -> _Read:
    plain = _body_parts(msg, "plain", top=True)
    rich_parts = _body_parts(msg, "html", top=True)
    texts = []
    for part in plain:
        content = _text(part)
        texts.append(strip_html(content) if _type(part) == "text/html" else content)
    has_html = any(_type(p) == "text/html" for p in rich_parts)
    rich = ""
    if has_html:
        rich = "\n".join(_text(p) if _type(p) == "text/html" else f"<pre>{html.escape(_text(p))}</pre>"
                         for p in rich_parts)
    body_ids = {id(p) for p in (*plain, *rich_parts)}
    referenced = cid_refs(rich)
    pieces, inline = [], []
    for leaf, alternative in _leaves(msg):
        if id(leaf) in body_ids:
            continue
        kind = _type(leaf)
        attached = _disposition(leaf) == "attachment"
        if not attached and ((kind in _TEXT_BODY and (alternative or not _name(leaf))) or (
                alternative and not _name(leaf) and kind.startswith("text/") and kind not in _FALLBACK_NAMES)):
            continue  # une autre version du corps (l'alternative non choisie, le HTML d'AMP, celui d'une montre)
        cid = _cid(leaf)
        if kind.startswith("image/") and cid and not attached and cid in referenced \
                and len(_safe(lambda leaf=leaf: _payload(leaf), b"")) < INLINE_PIECE_MIN:
            inline.append(leaf)
            continue
        pieces.append(leaf)  # une pièce qui a un Content-ID s'affiche aussi dans le HTML (le cache la sert par lui)
    return _Read("\n\n".join(t.strip("\n") for t in texts if t.strip()), rich, has_html, _one_invitation(pieces),
                 tuple(inline))


def _one_invitation(pieces: list[Any]) -> tuple[Any, ...]:
    """Une invitation d'Outlook vient deux fois, la version de l'alternative et ``invite.ics`` : même contenu, une
    seule pièce — la nommée, à sa place."""
    seen: dict[bytes, int] = {}
    drop: set[int] = set()
    for i, part in enumerate(pieces):
        if _type(part) not in ("text/calendar", "application/ics"):
            continue
        same = b"\n".join(line.strip() for line in _safe(lambda part=part: _payload(part), b"").splitlines()).strip()
        if not same:
            continue
        if same not in seen:
            seen[same] = i
        elif _name(part) and not _name(pieces[seen[same]]):
            drop.add(seen[same])
            seen[same] = i
        else:
            drop.add(i)
    return tuple(part for i, part in enumerate(pieces) if i not in drop)


def _attachment_data(part: Any) -> bytes:
    if part.is_multipart():
        if part.get_content_type() == "message/rfc822":
            return b"\r\n".join(child.as_bytes(policy=policy.SMTP) for child in part.iter_parts())
        return part.as_bytes(policy=policy.SMTP)
    data = part.get_payload(decode=True)
    return bytes(data) if isinstance(data, bytes | bytearray) else b""


def _payload(part: Any) -> bytes:
    data = part.get_payload(decode=True)
    return bytes(data) if isinstance(data, bytes | bytearray) else b""


def _part(position: int, name: str, part: Any, read: Any) -> Part:
    try:
        data = read(part)
    except Exception:  # une pièce illisible : sa ligne reste, sans octets
        data = None
    return Part(position, name, _type(part), _cid(part), data)


def _parts(read: _Read) -> tuple[Part, ...]:
    """Ses pièces jointes, à leur rang, puis ses images intégrées : ce que le cache garde."""
    attached = [_part(i, _piece_name(part), part, _attachment_data) for i, part in enumerate(read.pieces)]
    inline = [_part(-1, "", part, _payload) for part in read.inline]
    return (*attached, *inline)


def parts_of(msg: Any) -> tuple[Part, ...]:
    """Ses pièces jointes, à leur rang, puis ses images intégrées : ce que le cache garde."""
    return _parts(_read(msg))


def _attachments(read: _Read) -> tuple[Attachment, ...]:
    out = []
    for part in read.pieces:
        try:
            size = len(_attachment_data(part))
        except Exception:  # une pièce illisible : sa taille est inconnue
            size = 0
        out.append(Attachment(_piece_name(part), _type(part)[:100], size))
    return tuple(out)


def parse(raw: bytes, uid: str = "", *, account: str = "", folder: str = "", complete: bool = False,
          arrived: int = 0) -> Mail:
    """Le mail ; ``arrived`` : son arrivée sur le serveur (µs, l'INTERNALDATE), le repli de sa date."""
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    return _mail(msg, _read(msg), raw, complete, account=account, folder=folder, arrived=arrived)


def parse_parts(raw: bytes, uid: str = "", *, account: str = "", folder: str = "", complete: bool = False,
                arrived: int = 0) -> tuple[Mail, tuple[Part, ...]]:
    """Le mail (comme ``parse``) et ses pièces, avec leurs octets, en une seule lecture."""
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    read = _read(msg)
    return _mail(msg, read, raw, complete, account=account, folder=folder, arrived=arrived), _parts(read)


def _mail(msg: Any, read: _Read, raw: bytes, complete: bool, *, account: str = "", folder: str = "",
          arrived: int = 0) -> Mail:
    sender, address = _from(msg)
    body, rich = read.body.strip(), read.rich
    auto = _header(msg, "Auto-Submitted").lower()
    bulk = bool(_header(msg, "List-Unsubscribe")) or _header(msg, "Precedence").lower() in ("bulk", "list", "junk") \
        or (auto not in ("", "no")) or address.split("@")[0].startswith(_NOREPLY)
    message_id = _header(msg, "Message-ID") or f"<sans-id-{hashlib.sha256(raw).hexdigest()[:20]}@mika>"
    return Mail(
        message_id=message_id, sender=sender, address=address, subject=_header(msg, "Subject") or "(sans objet)",
        date=_date(msg, arrived), body=body if complete else body[:BODY_MAX], to=_address_header(msg, "To"),
        in_reply_to=_header(msg, "In-Reply-To"), bulk=bulk, account=account, folder=folder,
        cc=_address_header(msg, "Cc"), reply_to=_address_header(msg, "Reply-To"),
        references=_header_text(msg, "References")[:2000], attachments=_attachments(read),
        has_html=read.has_html, html=rich if complete else rich[:HTML_MAX],
        complete=complete or len(body) <= BODY_MAX and len(rich) <= HTML_MAX)


def attachment_files(raw: bytes) -> tuple[File, ...]:
    """Ses pièces jointes avec leurs octets, dans l'ordre de ``Mail.attachments``."""
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    return tuple(File(_piece_name(part), _type(part), _attachment_data(part)) for part in _read(msg).pieces)
