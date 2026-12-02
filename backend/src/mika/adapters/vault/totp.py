"""Les codes 2FA (TOTP, RFC 6238), sans dépendance : une graine, un algorithme (SHA1, SHA256, SHA512), 6 ou 8 chiffres,
une période. Le temps vient de l'appelant (en secondes) : le magasin passe son horloge.

Une graine se donne par une adresse ``otpauth://totp/…`` (ce que montre un QR code) ou par sa clé en base32 (ce
qu'un site affiche « si vous ne pouvez pas scanner ») ; elle se range scellée sous sa forme d'adresse (``uri``), qui
garde l'algorithme, les chiffres, la période, l'émetteur et le compte.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, quote, unquote, urlsplit

from mika.ports.vault import TotpCode, VaultError

ALGORITHMS = {"SHA1": hashlib.sha1, "SHA256": hashlib.sha256, "SHA512": hashlib.sha512}
DIGITS = (6, 8)
PERIOD = 30
#: une période au plus (secondes)
PERIOD_MAX = 3600
#: une graine d'au moins 5 octets (8 caractères en base32) : en dessous, ce n'est pas une clé
SECRET_MIN = 5
SCHEME = "otpauth"


@dataclass(frozen=True, slots=True)
class TotpSpec:
    """Une graine TOTP et ses réglages ; la graine n'est jamais dans un ``repr``."""

    secret: bytes = field(repr=False)
    algorithm: str = "SHA1"
    digits: int = 6
    period: int = PERIOD
    issuer: str = ""
    account: str = ""


def _base32(text: str) -> bytes:
    """Une clé en base32, telle qu'on la colle : blancs et tirets ignorés, casse indifférente, ``=`` facultatifs."""
    clean = re.sub(r"[\s-]", "", text).upper().rstrip("=")
    if not clean or not re.fullmatch(r"[A-Z2-7]+", clean):
        raise VaultError("clé 2FA illisible : du base32 est attendu (des lettres et les chiffres 2 à 7)")
    try:
        secret = base64.b32decode(clean + "=" * (-len(clean) % 8))
    except binascii.Error as exc:
        raise VaultError("clé 2FA illisible") from exc
    if len(secret) < SECRET_MIN:
        raise VaultError("clé 2FA trop courte")
    return secret


def _checked(secret: bytes, algorithm: str, digits: int, period: int, issuer: str = "", account: str = "") -> TotpSpec:
    algorithm = algorithm.upper().replace("-", "")
    if algorithm not in ALGORITHMS:
        raise VaultError(f"algorithme 2FA inconnu : « {algorithm[:20]} » (SHA1, SHA256 ou SHA512)")
    if digits not in DIGITS:
        raise VaultError("un code 2FA a 6 ou 8 chiffres")
    if not 1 <= period <= PERIOD_MAX:
        raise VaultError("période 2FA hors des bornes")
    return TotpSpec(secret, algorithm, digits, period, issuer.strip()[:200], account.strip()[:200])


def _number(values: dict[str, list[str]], name: str, default: int) -> int:
    raw = (values.get(name) or [""])[0].strip()
    if not raw:
        return default
    if not raw.isdigit():
        raise VaultError(f"réglage 2FA illisible : {name}")
    return int(raw)


def parse_uri(uri: str) -> TotpSpec:
    """Une adresse ``otpauth://totp/Émetteur:compte?secret=…&issuer=…&algorithm=…&digits=…&period=…``. Un compteur
    (``hotp``) n'est pas pris : seul le code qui suit l'heure l'est."""
    try:
        parts = urlsplit(uri.strip())
    except ValueError:  # « otpauth://[x » : illisible, dit comme tel (jamais un 500, jamais un import entier perdu)
        raise VaultError("adresse 2FA illisible") from None
    if parts.scheme.lower() != SCHEME:
        raise VaultError("adresse 2FA illisible : otpauth:// attendu")
    if parts.netloc.lower() != "totp":
        raise VaultError("seuls les codes qui suivent l'heure (TOTP) sont pris")
    values = parse_qs(parts.query)
    secret = (values.get("secret") or [""])[0]
    if not secret:
        raise VaultError("adresse 2FA sans clé")
    label = unquote(parts.path.lstrip("/"))
    issuer, _, account = label.rpartition(":")
    issuer = (values.get("issuer") or [issuer])[0]
    return _checked(_base32(secret), (values.get("algorithm") or ["SHA1"])[0], _number(values, "digits", 6),
                    _number(values, "period", PERIOD), issuer, account.strip())


def parse(text: str) -> TotpSpec:
    """Une graine telle qu'on la donne : une adresse ``otpauth://``, ou une clé en base32 (SHA1, 6 chiffres, 30 s)."""
    text = text.strip()
    if text.lower().startswith(SCHEME + ":"):
        return parse_uri(text)
    return _checked(_base32(text), "SHA1", 6, PERIOD)


def uri(spec: TotpSpec) -> str:
    """La forme rangée d'une graine : son adresse ``otpauth://``, qui dit tout."""
    secret = base64.b32encode(spec.secret).decode("ascii").rstrip("=")
    label = quote(f"{spec.issuer}:{spec.account}" if spec.issuer else spec.account, safe="")
    query = f"secret={secret}&algorithm={spec.algorithm}&digits={spec.digits}&period={spec.period}"
    if spec.issuer:
        query += f"&issuer={quote(spec.issuer, safe='')}"
    return f"{SCHEME}://totp/{label}?{query}"


def code(spec: TotpSpec, at_s: int) -> str:
    """Le code de l'instant ``at_s`` (secondes depuis 1970, UTC), RFC 6238 : le compteur est ``at_s // période``."""
    counter = max(0, at_s) // spec.period
    mac = hmac.new(spec.secret, counter.to_bytes(8, "big"), ALGORITHMS[spec.algorithm]).digest()
    offset = mac[-1] & 0x0F
    value = int.from_bytes(mac[offset:offset + 4], "big") & 0x7FFFFFFF
    return str(value % 10 ** spec.digits).zfill(spec.digits)


def now_code(spec: TotpSpec, at_s: int) -> TotpCode:
    """Le code de l'instant, et les secondes qui lui restent."""
    return TotpCode(code(spec, at_s), spec.period - max(0, at_s) % spec.period, spec.period)


__all__ = ["ALGORITHMS", "DIGITS", "PERIOD", "TotpSpec", "code", "now_code", "parse", "parse_uri", "uri"]
