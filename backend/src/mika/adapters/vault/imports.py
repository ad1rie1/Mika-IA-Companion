"""Lire ce qu'un autre gestionnaire de mots de passe exporte, en mémoire seulement : le fichier n'est jamais gardé,
et ce qui en sort (``ports.vault.ImportBatch``) ne va qu'à l'aperçu puis à l'import (``VaultStore.preview_import``,
``apply_import``).

- **KeePass** (``.kdbx``, avec son mot de passe) par ``pykeepass``, une dépendance facultative (l'extra ``keepass``) :
  sans elle, l'import le dit (``KeePassMissing``). Les groupes deviennent des groupes (``Internet/Banque``) ; la
  corbeille n'est pas lue ; les champs en plus gardent leur protection (protégé : scellé).
- **Bitwarden**, l'export JSON non chiffré : les dossiers deviennent des groupes ; un identifiant et une note
  sécurisée sont lus, une carte bancaire ou une identité laissées (comptées dans ``skipped``) ; un champ caché est
  scellé.
- **Un CSV**, dont la forme se reconnaît à son en-tête : Chrome (et Edge, qui écrit le même), Firefox, Bitwarden,
  KeePassXC, 1Password.

Seuls les sites ``http``, ``https`` ou sans schéma sont gardés (une application Android, ``androidapp://``, ne
l'est pas) ; un site illisible est laissé, l'entrée reste.
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from mika.ports.vault import (
    BITWARDEN,
    BITWARDEN_CSV,
    CHROME,
    FIREFOX,
    KEEPASS,
    KEEPASSXC,
    LOGIN,
    NOTE,
    ONEPASSWORD,
    SITES_MAX,
    ExtraDraft,
    ImportBatch,
    ImportedEntry,
    VaultError,
    site_of,
)

try:  # l'extra « keepass » (backend/pyproject.toml) : sans lui, un .kdbx ne se lit pas, et l'import le dit
    import pykeepass
    from pykeepass.exceptions import CredentialsError, HeaderChecksumError, PayloadChecksumError
except ImportError:  # pragma: no cover - dépend de l'installation
    pykeepass = None

#: le début de tout fichier KeePass 2 (``.kdbx``)
KDBX_SIGNATURE = bytes((0x03, 0xD9, 0xA2, 0x9A))
#: un fichier lu au plus (octets)
FILE_MAX = 20 * 1024 * 1024
#: les noms que KeePass et KeePassXC donnent à la racine
ROOTS = {"root", "racine", "base de données", "database", "passwords", "mots de passe", "keepass"}


class KeePassMissing(VaultError):
    """``pykeepass`` n'est pas installé : un ``.kdbx`` ne se lit pas."""

    def __init__(self) -> None:
        super().__init__("lire un fichier KeePass demande le paquet pykeepass, absent de ce serveur "
                         "(pip install -e \".[keepass]\")")


# ── ce qui se partage entre les sources ─────────────────────────────────────


def _sites(values: Iterable[str]) -> tuple[str, ...]:
    """Les sites d'une entrée lue : ``http``, ``https`` ou sans schéma, lisibles, sans doublon."""
    out: list[str] = []
    for raw in values:
        raw = (raw or "").strip()
        if not raw:
            continue
        try:
            scheme = urlsplit(raw).scheme.lower() if "://" in raw else ""
        except ValueError:  # « https://[… » : un site illisible est laissé, l'entrée vient sans lui
            continue
        if scheme not in ("", "http", "https"):
            continue
        try:
            site = site_of(raw)
        except VaultError:
            continue
        if site not in out:
            out.append(site)
    return tuple(out[:SITES_MAX])


def _name(title: str, sites: tuple[str, ...], login: str) -> str:
    """Le nom d'une entrée lue : son titre, sinon son premier site (sans ``www.``), sinon son identifiant."""
    title = (title or "").strip()
    if title:
        return title
    if sites:
        return sites[0].removeprefix("*.").removeprefix("www.")
    return login.strip() or "Sans nom"


def _group(parts: Iterable[str]) -> str:
    """Un groupe en un chemin (``Internet/Banque``), sans la racine."""
    names = [p.strip() for p in parts if p and p.strip()]
    if names and names[0].lower() in ROOTS:
        names = names[1:]
    return "/".join(names)


def _us(when: datetime | None) -> int:
    """Un instant en µs (UTC) ; 0 : inconnu. Un instant sans fuseau est lu en UTC."""
    if when is None:
        return 0
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0, int(when.timestamp() * 1_000_000))


def _iso(text: str) -> int:
    """Une date ISO 8601 (``2025-03-14T10:00:00Z``) en µs ; 0 si elle ne se lit pas."""
    try:
        return _us(datetime.fromisoformat(text.strip().replace("Z", "+00:00"))) if text.strip() else 0
    except ValueError:
        return 0


def _flag(value: Any) -> bool:
    return str(value).strip().lower() in ("1", "true", "yes", "oui", "x")


# ── KeePass ─────────────────────────────────────────────────────────────────


#: ce qu'un ``.kdbx`` peut demander pour dériver sa clé : au-delà, refusé avant de l'ouvrir — sinon un fichier de
#: quelques kilo-octets ferait calculer au serveur un Argon2 de plusieurs gigaoctets (relecture du lot G, M6).
#: Largement au-dessus de ce que KeePass et KeePassXC posent d'eux-mêmes (64 Mo, une poignée de passes, ou quelques
#: millions de tours AES)
ARGON2_MEMORY_MAX = 256 * 1024 * 1024
ARGON2_ITERATIONS_MAX = 100
ARGON2_PARALLELISM_MAX = 16
AES_ROUNDS_MAX = 30_000_000
_KDBX4_KDF, _KDBX3_ROUNDS, _KDBX_END = 11, 6, 0


def _variants(raw: bytes) -> dict[str, int]:
    """Les nombres d'un dictionnaire de variantes (KDBX 4) : ``R``, ``I``, ``M``, ``P``…"""
    out: dict[str, int] = {}
    at = 2  # sa version
    while at < len(raw):
        kind = raw[at]
        at += 1
        if kind == 0:
            break
        size = int.from_bytes(raw[at:at + 4], "little")
        key = raw[at + 4:at + 4 + size].decode("utf-8", "replace")
        at += 4 + size
        size = int.from_bytes(raw[at:at + 4], "little")
        value = raw[at + 4:at + 4 + size]
        at += 4 + size
        if kind in (0x04, 0x05, 0x0C, 0x0D):  # UInt32, UInt64, Int32, Int64
            out[key] = int.from_bytes(value, "little")
    return out


def kdf_costs(data: bytes) -> dict[str, int]:
    """Ce que l'en-tête d'un ``.kdbx`` demande pour dériver sa clé (sans l'ouvrir) : ``M`` (octets), ``I`` (passes),
    ``P`` (fils) d'Argon2 ; ``R`` (tours d'AES). ``VaultError`` si l'en-tête ne se lit pas."""
    if len(data) < 12 or not data.startswith(KDBX_SIGNATURE):
        raise VaultError("fichier KeePass illisible")
    major = int.from_bytes(data[10:12], "little")
    at, wide = 12, major >= 4
    while at < len(data):
        field = data[at]
        width = 4 if wide else 2
        size = int.from_bytes(data[at + 1:at + 1 + width], "little")
        value = data[at + 1 + width:at + 1 + width + size]
        at += 1 + width + size
        if field == _KDBX_END:
            return {}
        if wide and field == _KDBX4_KDF:
            return _variants(value)
        if not wide and field == _KDBX3_ROUNDS:
            return {"R": int.from_bytes(value, "little")}
    raise VaultError("fichier KeePass illisible")


def _bounded(data: bytes) -> None:
    """Refuse, avant de l'ouvrir, un ``.kdbx`` qui ferait trop travailler le serveur pour dériver sa clé."""
    costs = kdf_costs(data)
    if costs.get("M", 0) > ARGON2_MEMORY_MAX or costs.get("I", 0) > ARGON2_ITERATIONS_MAX \
            or costs.get("P", 0) > ARGON2_PARALLELISM_MAX or costs.get("R", 0) > AES_ROUNDS_MAX:
        raise VaultError("ce fichier KeePass demande trop de calcul pour s'ouvrir sur ce serveur (ses réglages de "
                         "chiffrement) : baisse-les dans KeePass, ou exporte en CSV")


def read_keepass(data: bytes, password: str) -> ImportBatch:
    """Un fichier KeePass (``.kdbx``), ouvert par son mot de passe — si ce que son en-tête demande pour dériver sa clé
    reste dans les bornes (``_bounded``)."""
    if pykeepass is None:
        raise KeePassMissing()
    _bounded(data)
    try:
        kp = pykeepass.PyKeePass(io.BytesIO(data), password=password or None)
    except CredentialsError as exc:
        raise VaultError("mot de passe du fichier KeePass refusé") from exc
    except (HeaderChecksumError, PayloadChecksumError, ValueError, OSError) as exc:
        raise VaultError("fichier KeePass illisible") from exc
    except Exception as exc:  # les erreurs de lecture de construct, que pykeepass laisse passer
        raise VaultError("fichier KeePass illisible") from exc
    try:
        bin_uuid = kp.recyclebin_group.uuid if kp.recyclebin_group is not None else None
    except (AttributeError, TypeError, ValueError):
        bin_uuid = None
    out: list[ImportedEntry] = []
    skipped = 0
    for entry in kp.entries:
        group = entry.group
        trashed = False
        while group is not None:
            if bin_uuid is not None and group.uuid == bin_uuid:
                trashed = True
                break
            group = group.parentgroup
        if trashed:
            skipped += 1
            continue
        login = entry.username or ""
        sites = _sites([entry.url or ""])
        extra = tuple(ExtraDraft(name=str(k)[:100], value=str(v or ""), sealed=bool(entry.is_custom_property_protected(k)))
                      for k, v in (entry.custom_properties or {}).items() if k and k != "otp")
        out.append(ImportedEntry(group=_group(entry.group.path if entry.group is not None else []),
                                 name=_name(entry.title or "", sites, login), kind=LOGIN, login=login,
                                 secret=entry.password or "", sites=sites, notes=entry.notes or "",
                                 totp=entry.otp or "", fields=extra, changed=_us(entry.mtime)))
    return ImportBatch(KEEPASS, tuple(out), skipped)


# ── Bitwarden ───────────────────────────────────────────────────────────────

#: les sortes d'élément de Bitwarden : un identifiant, une note sécurisée (une carte, une identité : laissées)
_BW_LOGIN, _BW_NOTE = 1, 2
#: les sortes de champ : texte, caché, case à cocher (un champ lié n'a pas de valeur)
_BW_TEXT, _BW_HIDDEN, _BW_BOOLEAN = 0, 1, 2


def read_bitwarden(text: str) -> ImportBatch:
    """L'export JSON non chiffré de Bitwarden."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise VaultError("JSON illisible") from exc
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise VaultError("ce JSON n'est pas un export Bitwarden")
    if data.get("encrypted"):
        raise VaultError("cet export Bitwarden est chiffré : exporte-le en JSON non chiffré")
    folders = {f.get("id"): str(f.get("name") or "") for f in data.get("folders") or [] if isinstance(f, dict)}
    out: list[ImportedEntry] = []
    skipped = 0
    for item in data["items"]:
        if not isinstance(item, dict) or item.get("type") not in (_BW_LOGIN, _BW_NOTE):
            skipped += 1
            continue
        group = _group(folders.get(item.get("folderId"), "").split("/"))
        fields = tuple(ExtraDraft(name=str(f.get("name") or "")[:100] or "Champ", value=str(f.get("value") or ""),
                                  sealed=f.get("type") == _BW_HIDDEN)
                       for f in item.get("fields") or []
                       if isinstance(f, dict) and f.get("type") in (_BW_TEXT, _BW_HIDDEN, _BW_BOOLEAN))
        if item.get("type") == _BW_NOTE:
            out.append(ImportedEntry(group=group, name=_name(str(item.get("name") or ""), (), ""), kind=NOTE,
                                     secret=str(item.get("notes") or ""), fields=fields,
                                     favorite=bool(item.get("favorite")),
                                     changed=_iso(str(item.get("revisionDate") or ""))))
            continue
        login = item.get("login") or {}
        sites = _sites(str(u.get("uri") or "") for u in login.get("uris") or [] if isinstance(u, dict))
        username = str(login.get("username") or "")
        out.append(ImportedEntry(group=group, name=_name(str(item.get("name") or ""), sites, username), kind=LOGIN,
                                 login=username, secret=str(login.get("password") or ""), sites=sites,
                                 notes=str(item.get("notes") or ""), totp=str(login.get("totp") or ""),
                                 fields=fields, favorite=bool(item.get("favorite")),
                                 changed=_iso(str(login.get("passwordRevisionDate") or item.get("revisionDate") or ""))))
    return ImportBatch(BITWARDEN, tuple(out), skipped)


# ── les CSV ─────────────────────────────────────────────────────────────────


def _form(header: Iterable[str]) -> str:
    """La source d'un CSV, d'après son en-tête (vide : inconnue)."""
    cols = {h.strip().lower() for h in header}
    if {"login_uri", "login_username", "login_password"} <= cols:
        return BITWARDEN_CSV
    if {"group", "title", "username", "password"} <= cols:
        return KEEPASSXC
    if {"url", "username", "password", "httprealm"} <= cols or {"url", "username", "password", "guid"} <= cols:
        return FIREFOX
    if {"name", "url", "username", "password"} <= cols:
        return CHROME
    if {"title", "username", "password"} <= cols and ({"url"} <= cols or {"website"} <= cols):
        return ONEPASSWORD
    return ""


def _row(row: Mapping[str, Any], *names: str) -> str:
    for n in names:
        value = row.get(n)
        if value:
            return str(value)
    return ""


def _bitwarden_fields(text: str) -> tuple[ExtraDraft, ...]:
    """Les champs d'une ligne du CSV de Bitwarden : « nom: valeur », un par ligne."""
    out = []
    for line in text.splitlines():
        name, sep, value = line.partition(": ")
        if sep and name.strip():
            out.append(ExtraDraft(name=name.strip()[:100], value=value))
    return tuple(out)


def read_csv(text: str) -> ImportBatch:
    """Un CSV de Chrome, d'Edge, de Firefox, de Bitwarden, de KeePassXC ou de 1Password."""
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise VaultError("CSV vide")
    source = _form(reader.fieldnames)
    if not source:
        raise VaultError("ce CSV ne ressemble à aucun export connu (Chrome, Edge, Firefox, Bitwarden, KeePassXC, "
                         "1Password)")
    out: list[ImportedEntry] = []
    skipped = 0
    for raw in reader:
        row = {str(k).strip().lower(): (v or "") for k, v in raw.items() if k is not None}
        if source == BITWARDEN_CSV:
            kind = NOTE if row.get("type", "").strip().lower() == "note" else LOGIN
            if row.get("type", "").strip().lower() not in ("", "login", "note"):
                skipped += 1
                continue
            sites = _sites(row.get("login_uri", "").split(","))
            login = row.get("login_username", "")
            out.append(ImportedEntry(
                group=_group(row.get("folder", "").split("/")), name=_name(row.get("name", ""), sites, login),
                kind=kind, login=login,
                secret=row.get("notes", "") if kind == NOTE else row.get("login_password", ""),
                sites=sites, notes="" if kind == NOTE else row.get("notes", ""), totp=row.get("login_totp", ""),
                fields=_bitwarden_fields(row.get("fields", "")), favorite=_flag(row.get("favorite", ""))))
            continue
        if source == KEEPASSXC:
            sites = _sites([row.get("url", "")])
            login = row.get("username", "")
            out.append(ImportedEntry(
                group=_group(row.get("group", "").split("/")), name=_name(row.get("title", ""), sites, login),
                login=login, secret=row.get("password", ""), sites=sites, notes=row.get("notes", ""),
                totp=row.get("totp", ""), changed=_iso(row.get("last modified", ""))))
            continue
        if source == ONEPASSWORD:
            sites = _sites(_row(row, "url", "website", "urls").split(","))
            login = row.get("username", "")
            tags = [t.strip() for t in row.get("tags", "").replace(";", ",").split(",") if t.strip()]
            out.append(ImportedEntry(
                group=tags[0] if tags else "", name=_name(row.get("title", ""), sites, login), login=login,
                secret=row.get("password", ""), sites=sites, notes=row.get("notes", ""),
                totp=_row(row, "otpauth", "one-time password", "otp"), favorite=_flag(row.get("favorite", ""))))
            continue
        sites = _sites([row.get("url", "")])
        login = row.get("username", "")
        name = row.get("name", "") if source == CHROME else ""
        if not (login or row.get("password", "")) and not sites:
            skipped += 1
            continue
        changed = row.get("timepasswordchanged", "").strip()
        out.append(ImportedEntry(group="", name=_name(name, sites, login), login=login,
                                 secret=row.get("password", ""), sites=sites,
                                 notes=_row(row, "note", "notes"),
                                 changed=int(changed) * 1000 if changed.isdigit() else 0))
    return ImportBatch(source, tuple(out), skipped)


# ── un fichier, quelle que soit sa forme ────────────────────────────────────


def read(data: bytes, *, password: str = "") -> ImportBatch:
    """Un fichier exporté, reconnu à son contenu : KeePass (``password`` : le sien), le JSON de Bitwarden, un CSV.
    ``VaultError`` en mots s'il ne se lit pas."""
    if len(data) > FILE_MAX:
        raise VaultError("fichier trop gros pour un export de mots de passe")
    if data.startswith(KDBX_SIGNATURE):
        return read_keepass(data, password)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise VaultError("fichier illisible : ni KeePass, ni du texte en UTF-8") from exc
    if text.lstrip().startswith("{"):
        return read_bitwarden(text)
    return read_csv(text)


__all__ = ["AES_ROUNDS_MAX", "ARGON2_ITERATIONS_MAX", "ARGON2_MEMORY_MAX", "ARGON2_PARALLELISM_MAX", "FILE_MAX",
           "KDBX_SIGNATURE", "KeePassMissing", "kdf_costs", "read", "read_bitwarden", "read_csv", "read_keepass"]
