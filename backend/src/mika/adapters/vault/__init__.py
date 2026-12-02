"""Le coffre (ADR 0329) : sa base et son magasin (``store`` : le port ``vault``, ``ports/vault.py``), ses entités
(``models``), le code 2FA (``totp``, RFC 6238), le générateur (``generator``), la force d'une valeur (``strength``),
les lecteurs d'import (``imports`` : KeePass, Bitwarden, les CSV des navigateurs et des gestionnaires), et ses
listes en fichiers de données (``lists``, ``data/``).

Le sceau lui est donné (``ports.vault.Sealer``) : le serveur lui passe la porte des réglages, la même clé que leurs
secrets ; l'adaptateur n'importe rien d'``app``.
"""

from __future__ import annotations

from mika.adapters.vault.generator import generate
from mika.adapters.vault.imports import KeePassMissing, read
from mika.adapters.vault.store import NOTES, PARTS, SECRET, TOTP, VaultStore

__all__ = ["NOTES", "PARTS", "SECRET", "TOTP", "KeePassMissing", "VaultStore", "generate", "read"]
