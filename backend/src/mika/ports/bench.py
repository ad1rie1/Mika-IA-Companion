"""Le port de l'établi (ADR 0335) : un dossier en cage par personne, sans git, où elle ouvre ce qu'on lui envoie.

- Un établi se désigne par la clé de sa personne ; son dossier, par un numéro qu'on en tire (``bench_number``) : rien
  de la clé n'atteint le disque.
- Ses chemins, ses bornes et sa cage sont ceux de l'atelier (``ports/workshop.py``) : un chemin qui sort est refusé
  (``OutsideWorkshop``), un établi plein refuse d'écrire (``WorkshopFull``), une commande rend un ``RunResult``.
- Une pièce posée arrive sous ``recus/`` (``put``), sous un nom qui ne remplace jamais un fichier déjà là, avec les
  sujets de qui l'a envoyée. Ce qu'une commande avec le réseau a rendu reste sous ``reseau/`` (``output_path``).
- Un exécutable reçu (``executable_kind`` : reconnu à son contenu, pas à son extension — un ``.bin`` à côté d'un
  ``.gltf`` est un tampon de modèle 3D) se pose, et ne se lance jamais : rien de l'établi ne s'exécute comme programme,
  et un interpréteur qui le nomme est refusé (``RUNNERS``).
- Une commande travaille dans l'établi : rien d'autre n'y touche tant qu'elle tourne (``busy``, ``BenchBusy``).
  ``fingerprint`` résume ce qu'il contient : un accord épingle l'établi qu'on a vu.
- ``touch`` dit qu'on s'en sert (l'instant vient du moteur) ; ``sweep`` vide entier un établi dont on ne s'est pas
  servi depuis ``idle_us`` ; ``forget`` efface l'établi d'une personne oubliée, et tout établi où une pièce venue
  d'elle a été posée (ce qu'on en a tiré part avec). Rien de tout cela ne va au journal.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import Protocol

from mika.ports.workshop import RunResult

#: au plus, une pièce posée sur l'établi
MAX_PLACED_BYTES = 100 * 1024 * 1024
#: au plus, ce qu'occupe un établi
BENCH_BYTES = 1024 ** 3
#: là où une pièce posée arrive, et là où une commande avec le réseau laisse ce qu'elle a rendu
RECEIVED_DIR, NETWORK_DIR = "recus", "reseau"
#: au plus, le nom d'une pièce posée, en octets (un nom de fichier en a 255 au plus, et « (n) » s'y ajoute)
NAME_MAX = 200


#: les programmes qui lancent ce qu'on leur nomme : ils ne reçoivent jamais un exécutable posé
RUNNERS = frozenset({"sh", "bash", "python", "python3", "node", "npm", "npx", "pytest", "uv", "pip", "pip3", "make",
                     "awk", "sed", "blender"})
#: ce qu'on lit d'une pièce pour savoir si c'est un exécutable
HEAD_BYTES = 4096
#: les extensions qui disent un exécutable, un paquet à installer ou un script, quel que soit le contenu
_PACKAGES = frozenset({"msi", "msix", "appx", "apk", "aab", "xapk", "ipa", "jar", "war", "deb", "rpm", "appimage", "dmg",
                       "pkg", "snap", "flatpak"})
_WINDOWS = frozenset({"exe", "com", "dll", "scr", "sys", "cpl", "msc", "bat", "cmd", "ps1", "psm1", "vbs", "vbe",
                      "wsf", "wsh", "hta", "jse", "reg", "lnk"})
_SCRIPTS = frozenset({"sh", "bash", "zsh", "ksh", "csh", "command", "run", "py", "pyw", "pl", "rb", "php", "js",
                      "mjs", "cjs", "lua", "tcl"})
_MACHO = (b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe")


def executable_kind(name: str, head: bytes) -> str:
    """Ce qu'est une pièce s'il s'agit d'un exécutable — ``elf``, ``pe``, ``macho``, ``java``, ``script``,
    ``package``, ``windows`` —, ou ``""``. Le contenu d'abord (``head`` : ses premiers octets), l'extension ensuite ;
    un ``.bin`` n'est un exécutable que si son contenu le dit."""
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if head.startswith(b"\x7fELF"):
        return "elf"
    if head.startswith(b"MZ"):
        at = int.from_bytes(head[0x3C:0x40], "little") if len(head) >= 0x40 else -1
        if (0 <= at <= len(head) - 4 and head[at:at + 4] == b"PE\0\0") or ext in _WINDOWS:
            return "pe"
    if head[:4] in _MACHO:
        return "macho"
    if head.startswith(b"\xca\xfe\xba\xbe"):
        return "java" if ext in ("class", "jar") else "macho"
    if head.startswith(b"#!"):
        return "script"
    if head.startswith(b"!<arch>\ndebian") or head.startswith(b"\xed\xab\xee\xdb") or ext in _PACKAGES:
        return "package"
    if ext in _WINDOWS:
        return "windows"
    if ext in _SCRIPTS:
        return "script"
    return ""


class BenchBusy(ValueError):
    """Une commande travaille dans l'établi (ou il se vide) : rien d'autre n'y touche avant qu'elle ait fini."""


def bench_number(person: str) -> int:
    """Le numéro du dossier d'une personne : tiré de sa clé, sans rien en garder de lisible."""
    return int(hashlib.sha256(person.strip().encode("utf-8")).hexdigest()[:12], 16)


def output_path(request: str) -> str:
    """Là où une commande avec le réseau, demandée par cet appel, laisse ce qu'elle a rendu."""
    return f"{NETWORK_DIR}/{hashlib.sha256(request.encode('utf-8')).hexdigest()[:10]}.txt"


def placed_name(name: str) -> str:
    """Le nom sous lequel une pièce se pose : le dernier segment, sans caractère de contrôle ni point de tête, borné ;
    « piece » s'il ne reste rien."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    clean = "".join(ch for ch in base if ch.isprintable()).strip().lstrip(".").strip()
    if len(clean.encode("utf-8")) > NAME_MAX:
        stem, dot, ext = clean.rpartition(".")
        if not dot or len(ext.encode("utf-8")) > 16:
            stem, dot, ext = clean, "", ""
        room = NAME_MAX - len((dot + ext).encode("utf-8"))
        clean = stem.encode("utf-8")[:room].decode("utf-8", "ignore").rstrip() + dot + ext
    return clean or "piece"


class BenchPort(Protocol):
    def exists(self, person: str) -> bool: ...

    async def tree(self, person: str, path: str = ".") -> list[str]: ...

    async def read(self, person: str, path: str) -> str: ...

    async def write(self, person: str, path: str, content: str) -> str: ...

    async def put(self, person: str, name: str, data: bytes, *, subjects: Sequence[str] = ()) -> str:
        """Pose une pièce sous ``recus/`` et rend son chemin ; un nom déjà pris en prend un autre (« nom (2).ext »).
        ``subjects`` : qui l'a envoyée (l'oubli de l'un vide l'établi)."""
        ...

    async def run(self, person: str, argv: Sequence[str], *, timeout_s: float | None = None,
                  network: bool = False) -> RunResult: ...

    def busy(self, person: str) -> bool:
        """Une commande travaille-t-elle dans son établi (ou se vide-t-il) ?"""
        ...

    async def fingerprint(self, person: str) -> str:
        """Le résumé de ce que contient l'établi (chemins, tailles, dates, liens) : il change avec le moindre
        fichier."""
        ...

    def touch(self, person: str, now: int) -> None:
        """On s'en sert à cet instant (µs)."""
        ...

    async def sweep(self, now: int, idle_us: int) -> int:
        """Vide les établis dont on ne s'est pas servi depuis ``idle_us`` ; rend combien."""
        ...

    async def forget(self, subject: str) -> int:
        """L'oubli d'une personne (``Kernel.forget``) : son établi part, et ceux où une pièce venue d'elle a été posée ;
        rend combien."""
        ...
