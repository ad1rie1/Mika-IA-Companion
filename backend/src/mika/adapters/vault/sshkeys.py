"""Les clés SSH du coffre (ADR 0332) : en générer une, en lire une importée, en tirer la clé publique et l'empreinte.

- **Générer** : une Ed25519 (par défaut), ou une RSA de 4096 bits pour une très vieille machine, au format OpenSSH.
  Sans phrase de passe par défaut : elle est scellée par la clé du serveur comme toute valeur du coffre, et une phrase
  de passe tenue par le même serveur n'y ajoute presque rien ; qui en veut une la donne, la clé est chiffrée avec, et
  la phrase est scellée à côté (elle demande ``bcrypt``, l'extra ``ssh``, comme l'import).
- **Importer** : le texte d'un fichier de clé privée (OpenSSH, ou PEM : PKCS#8, RSA, EC), avec sa phrase de passe s'il
  en a une. Ed25519, RSA (2048 bits au moins) et ECDSA sont reçues ; DSA, non. La clé est gardée telle qu'elle a été
  donnée, sa phrase de passe à côté (scellée elle aussi) : rien n'est réécrit. Une clé OpenSSH chiffrée demande le
  paquet ``bcrypt`` (l'extra ``ssh``) : sans lui, l'import le dit. Le coût de son ouverture est lu dans son en-tête
  avant de l'ouvrir (``check_cost`` : tours de bcrypt, itérations de PBKDF2, coût de scrypt) : au-delà des plafonds,
  elle est refusée — c'est celui qui l'importe qui le choisit, et l'ouvrir figerait le serveur.
- **La clé publique** s'écrit comme une ligne d'``authorized_keys`` (``ssh-ed25519 AAAA… commentaire``) ; **l'empreinte**
  comme ``ssh-keygen -l`` la montre (``SHA256:…``, base64 sans ``=``).

Ce module ne garde rien : il rend des textes, que le magasin scelle (``store.py``).
"""

from __future__ import annotations

import base64
import hashlib
import re
from dataclasses import dataclass, field

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa

from mika.ports.vault import VaultError

#: une clé importée fait au plus (caractères)
KEY_TEXT_MAX = 16_000
#: une clé RSA plus courte est refusée (bits)
RSA_MIN_BITS = 2048
#: un commentaire de clé publique : sur une ligne, borné
COMMENT_MAX = 100
#: ce qu'on génère : une Ed25519 ; une RSA (``RSA_BITS``), pour une très vieille machine
ED25519, RSA = "ed25519", "rsa"
KINDS = (ED25519, RSA)
RSA_BITS = 4096
_COMMENT = re.compile(r"[^\x00-\x1f\x7f]*")
#: ce qu'une clé chiffrée peut demander au plus pour s'ouvrir : des tours de bcrypt (``ssh-keygen -a``, 16 par défaut),
#: des itérations de PBKDF2 (une clé PKCS#8), le coût de scrypt (N·r·p)
BCRYPT_ROUNDS_MAX = 1_024
PBKDF2_MAX = 1_000_000
SCRYPT_MAX = 1 << 20
_SCRYPT_OID = bytes.fromhex("06092b06010401da470b")  # 1.3.6.1.4.1.11591.4.11


@dataclass(frozen=True, slots=True)
class SshKey:
    """Une clé lue ou générée : son texte privé (``private`` : jamais dans un ``repr``), son algorithme
    (``ssh-ed25519``), sa clé publique en ligne d'``authorized_keys``, son empreinte, et si elle est chiffrée par une
    phrase de passe."""

    private: str = field(repr=False)
    algorithm: str
    public_key: str
    fingerprint: str
    encrypted: bool = False


def _comment(comment: str) -> str:
    comment = " ".join((comment or "").split())[:COMMENT_MAX]
    if not _COMMENT.fullmatch(comment):
        raise VaultError("commentaire de clé illisible")
    return comment


def fingerprint_of(public_key: str) -> str:
    """L'empreinte d'une clé publique OpenSSH (``type base64 [commentaire]``), comme ``ssh-keygen -l`` :
    ``SHA256:`` et le base64 de son condensé, sans ``=``."""
    parts = (public_key or "").split()
    if len(parts) < 2:
        raise VaultError("clé publique illisible")
    try:
        blob = base64.b64decode(parts[1], validate=True)
    except ValueError as exc:
        raise VaultError("clé publique illisible") from exc
    return "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")


def _public(key: object, comment: str) -> tuple[str, str, str]:
    """(algorithme, ligne publique, empreinte) d'une clé privée de ``cryptography``."""
    if isinstance(key, rsa.RSAPrivateKey) and key.key_size < RSA_MIN_BITS:
        raise VaultError(f"clé RSA trop courte ({key.key_size} bits, au moins {RSA_MIN_BITS})")
    if not isinstance(key, (ed25519.Ed25519PrivateKey, rsa.RSAPrivateKey, ec.EllipticCurvePrivateKey)):
        raise VaultError("sorte de clé refusée : Ed25519, RSA ou ECDSA")
    try:
        line = key.public_key().public_bytes(serialization.Encoding.OpenSSH,
                                             serialization.PublicFormat.OpenSSH).decode("ascii")
    except (ValueError, UnsupportedAlgorithm) as exc:  # une courbe qu'OpenSSH ne connaît pas
        raise VaultError("sorte de clé refusée : Ed25519, RSA ou ECDSA") from exc
    comment = _comment(comment)
    public = f"{line} {comment}" if comment else line
    return line.split()[0], public, fingerprint_of(line)


def generate(comment: str = "", *, kind: str = ED25519, passphrase: str = "") -> SshKey:
    """Une clé neuve (``KINDS`` : Ed25519, ou RSA de 4096 bits — quelques dixièmes de seconde, à appeler hors de la
    boucle), au format OpenSSH ; chiffrée par ``passphrase`` s'il y en a une. ``VaultError`` : une sorte inconnue, ou
    ``bcrypt`` absent pour une phrase de passe."""
    if kind not in KINDS:
        raise VaultError("sorte de clé inconnue : Ed25519 ou RSA")
    key: ed25519.Ed25519PrivateKey | rsa.RSAPrivateKey = (
        ed25519.Ed25519PrivateKey.generate() if kind == ED25519
        else rsa.generate_private_key(public_exponent=65537, key_size=RSA_BITS))
    cipher = (serialization.BestAvailableEncryption(passphrase.encode("utf-8")) if passphrase
              else serialization.NoEncryption())
    try:
        private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH,
                                    cipher).decode("ascii")
    except UnsupportedAlgorithm as exc:
        raise VaultError("une clé chiffrée par une phrase de passe demande le paquet bcrypt, absent de ce serveur "
                         "(pip install -e \".[ssh]\")") from exc
    algorithm, public, fingerprint = _public(key, comment)
    return SshKey(private, algorithm, public, fingerprint, bool(passphrase))


def commented(key: SshKey, comment: str) -> SshKey:
    """La même clé, sa ligne publique sous un autre commentaire."""
    line = " ".join(key.public_key.split()[:2])
    comment = _comment(comment)
    return SshKey(key.private, key.algorithm, f"{line} {comment}" if comment else line, key.fingerprint, key.encrypted)


def _encrypted(text: str) -> bool:
    if "ENCRYPTED" in text.split("\n", 1)[0] or "Proc-Type: 4,ENCRYPTED" in text:
        return True
    if "BEGIN OPENSSH PRIVATE KEY" not in text:
        return False
    body = "".join(line.strip() for line in text.splitlines() if line and not line.startswith("-----"))
    try:
        raw = base64.b64decode(body)
    except ValueError:
        return False
    # l'en-tête du format : « openssh-key-v1\0 », puis le nom de son chiffrement (``none`` : en clair)
    head = b"openssh-key-v1\x00"
    if not raw.startswith(head) or len(raw) < len(head) + 4:
        return False
    size = int.from_bytes(raw[len(head):len(head) + 4], "big")
    return raw[len(head) + 4:len(head) + 4 + size] != b"none"


def _body(text: str) -> bytes:
    body = "".join(line.strip() for line in text.splitlines()
                   if line and not line.startswith("-----") and ":" not in line)
    try:
        return base64.b64decode(body)
    except ValueError:
        return b""


def _openssh_rounds(raw: bytes) -> int:
    """Les tours de bcrypt d'une clé OpenSSH chiffrée (``openssh-key-v1`` : son chiffrement, sa dérivation, ses
    options — un sel et un nombre de tours) ; 0 si elle n'en a pas."""
    head = b"openssh-key-v1\x00"
    if not raw.startswith(head):
        return 0
    at, fields = len(head), []
    for _ in range(3):  # ciphername, kdfname, kdfoptions
        if at + 4 > len(raw):
            return 0
        size = int.from_bytes(raw[at:at + 4], "big")
        fields.append(raw[at + 4:at + 4 + size])
        at += 4 + size
    options = fields[2]
    if fields[1] != b"bcrypt" or len(options) < 4:
        return 0
    salt = int.from_bytes(options[:4], "big")
    return int.from_bytes(options[4 + salt:8 + salt], "big") if len(options) >= 8 + salt else 0


def _integers(der: bytes, depth: int = 0) -> list[int]:
    """Les entiers d'un morceau DER, dans l'ordre, en descendant dans ses suites (au plus quelques niveaux)."""
    out: list[int] = []
    at = 0
    while at + 2 <= len(der) and depth < 8:
        tag, size, at = der[at], der[at + 1], at + 2
        if size & 0x80:
            n = size & 0x7F
            size, at = int.from_bytes(der[at:at + n], "big"), at + n
        value, at = der[at:at + size], at + size
        if tag == 0x02:
            out.append(int.from_bytes(value, "big"))
        elif tag in (0x30, 0x31, 0xA0):
            out += _integers(value, depth + 1)
    return out


def check_cost(text: str) -> None:
    """Refuse une clé chiffrée dont l'ouverture coûterait plus que les plafonds (``BCRYPT_ROUNDS_MAX``, ``PBKDF2_MAX``,
    ``SCRYPT_MAX``), sans l'ouvrir : ``VaultError``. Une clé en clair, ou chiffrée à l'ancienne (PEM ``Proc-Type``),
    passe."""
    if "BEGIN OPENSSH PRIVATE KEY" in text:
        if _openssh_rounds(_body(text)) > BCRYPT_ROUNDS_MAX:
            raise VaultError(f"cette clé demande trop de tours pour s'ouvrir (au plus {BCRYPT_ROUNDS_MAX})")
    elif "BEGIN ENCRYPTED PRIVATE KEY" in text:
        der = _body(text)
        params = der[:min(len(der), 512)]  # l'algorithme vient en tête, avant la clé chiffrée
        numbers = _integers(params)
        if _SCRYPT_OID in params:
            cost = 1
            for n in numbers[:3]:
                cost *= max(1, n)
            if cost > SCRYPT_MAX:
                raise VaultError("cette clé demande trop de calcul pour s'ouvrir (scrypt)")
        elif any(n > PBKDF2_MAX for n in numbers):
            raise VaultError(f"cette clé demande trop d'itérations pour s'ouvrir (au plus {PBKDF2_MAX})")


def load(text: str, passphrase: str = "", comment: str = "") -> SshKey:
    """Une clé privée importée (le texte de son fichier), lue avec sa phrase de passe s'il en faut une.
    ``VaultError`` : illisible, d'une sorte refusée, une phrase de passe fausse ou qui manque."""
    text = (text or "").strip().replace("\r\n", "\n")
    if not text:
        raise VaultError("clé privée vide")
    if len(text) > KEY_TEXT_MAX:
        raise VaultError(f"clé privée trop longue (au plus {KEY_TEXT_MAX} caractères)")
    if "PRIVATE KEY" not in text.split("\n", 1)[0]:
        raise VaultError("ce n'est pas une clé privée (le texte d'un fichier comme id_ed25519)")
    encrypted = _encrypted(text)
    if encrypted:
        check_cost(text)
    secret = passphrase.encode("utf-8") if passphrase else None
    if encrypted and not secret:
        raise VaultError("cette clé est chiffrée : sa phrase de passe est demandée")
    data = text.encode("ascii", "replace") + b"\n"
    try:
        if "BEGIN OPENSSH PRIVATE KEY" in text:
            key = serialization.load_ssh_private_key(data, secret if encrypted else None)
        else:
            key = serialization.load_pem_private_key(data, secret if encrypted else None)
    except UnsupportedAlgorithm as exc:
        if encrypted and "OPENSSH" in text:
            raise VaultError("une clé OpenSSH chiffrée demande le paquet bcrypt, absent de ce serveur "
                             "(pip install -e \".[ssh]\")") from exc
        raise VaultError("sorte de clé refusée : Ed25519, RSA ou ECDSA") from exc
    except (ValueError, TypeError) as exc:
        if encrypted:
            raise VaultError("la phrase de passe de cette clé est fausse") from exc
        raise VaultError("clé privée illisible") from exc
    algorithm, public, fingerprint = _public(key, comment)
    return SshKey(text + "\n", algorithm, public, fingerprint, encrypted)


__all__ = ["BCRYPT_ROUNDS_MAX", "COMMENT_MAX", "ED25519", "KEY_TEXT_MAX", "KINDS", "PBKDF2_MAX", "RSA", "RSA_BITS",
           "RSA_MIN_BITS", "SCRYPT_MAX", "SshKey", "check_cost", "commented", "fingerprint_of", "generate", "load"]
