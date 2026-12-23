"""Le zip d'un relais (ADR 0392) : le programme d'un système, sa configuration (l'adresse du serveur, la clé, le nom du
relais, à qui il est) et trois lignes pour s'en servir. On le décompresse sur la machine de l'autre réseau, on lance le
programme : il lit ``mika-relaie.json`` à côté de lui et se branche, sans rien demander.

- **Il porte la clé** : il ne se fabrique qu'au moment où elle est tirée (à la création, ou une neuve : l'ancienne ne
  vaut plus), et rien n'en reste ici. Qui l'a en main a le relais.
- **Les programmes** sont ceux que ``services/mika-relaie/construire.sh`` pose dans ``dist/``, dans le dépôt où tourne
  le serveur. Pas construits : le zip se refuse, avant qu'un relais soit déclaré.
- **L'adresse** est celle par où la machine joindra le serveur : en https, ou en http dans le réseau local (le programme
  refuse le reste, sa clé passerait en clair).
"""

from __future__ import annotations

import io
import json
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from mika.app.domains.bastion.console.reads import is_local
from mika.kernel.translate import localized
from mika.ports.bastion import BastionError
from mika.ports.relays import Relay

#: les programmes construits, dans le dépôt à côté du serveur (``backend/src/mika/app/domains/bastion`` → sa racine)
DIST = Path(__file__).resolve().parents[6] / "services" / "mika-relaie" / "dist"
#: le dossier que le zip crée ; la configuration que le programme lit à côté de lui (``main.go::besideName``)
FOLDER, CONFIG = "mika-relaie", "mika-relaie.json"
SERVER_MAX = 300


@dataclass(frozen=True, slots=True)
class System:
    """Un système : comment il se dit, le programme construit pour lui, comment il s'appelle dans le zip."""

    label: str
    built: str
    program: str = "mika-relaie"


SYSTEMS = {
    "windows": System("Windows", "mika-relaie-windows-amd64.exe", "mika-relaie.exe"),
    "linux": System("Linux (PC, serveur)", "mika-relaie-linux-amd64"),
    "linux-arm64": System("Linux ARM 64 bits (Raspberry Pi)", "mika-relaie-linux-arm64"),
    "linux-arm": System("Linux ARM 32 bits", "mika-relaie-linux-arm"),
    "mac": System("Mac (puce Apple)", "mika-relaie-darwin-arm64"),
    "mac-intel": System("Mac (Intel)", "mika-relaie-darwin-amd64"),
}
WINDOWS = "windows"


def available(dist: Path | None = None) -> tuple[str, ...]:
    """Les systèmes dont le programme est construit à côté de ce serveur."""
    return tuple(k for k, s in SYSTEMS.items() if ((dist or DIST) / s.built).is_file())


def server_address(text: str) -> str:
    """L'adresse du serveur telle qu'elle ira dans le zip (son schéma, son nom, son port) ; ``BastionError`` si le
    programme la refuserait."""
    raw = text.strip()[:SERVER_MAX]
    try:
        url = urlsplit(raw if "://" in raw else f"https://{raw}")
        host, port = url.hostname or "", url.port
    except ValueError:
        host, port, url = "", None, urlsplit("")
    if not host or url.scheme not in ("http", "https") or url.username or any(c.isspace() for c in host):
        raise BastionError("l'adresse du serveur se lit « https://… »")
    if url.scheme == "http" and not is_local(host):
        raise BastionError("en http hors du réseau local, la clé passerait en clair : prends l'adresse en https")
    shown = f"[{host}]" if ":" in host else host
    return f"{url.scheme}://{shown}" + (f":{port}" if port else "")


def ready(system: str, server: str, dist: Path | None = None) -> str:
    """À vérifier avant de déclarer un relais ou de changer sa clé : le programme de ce système est là, l'adresse est
    bonne (rendue telle qu'elle partira). ``BastionError`` sinon."""
    if system not in SYSTEMS:
        raise BastionError("système inconnu : " + ", ".join(SYSTEMS))
    if system not in available(dist):
        raise BastionError(f"le programme pour {SYSTEMS[system].label} n'est pas construit sur ce serveur "
                           "(services/mika-relaie/construire.sh)")
    return server_address(server)


def filename(relay: Relay, system: str) -> str:
    return f"{FOLDER}-{relay.key}-{system}.zip"


def packed(relay: Relay, plug: str, *, system: str, server: str, owner: str, her: str,
           dist: Path | None = None) -> bytes:
    """Le zip de ce relais pour ce système. ``plug`` : sa clé de branchement ; ``owner`` : le nom de la personne à qui
    il est ; ``her`` : son nom à elle, celui de sa persona."""
    address, chosen = ready(system, server, dist), SYSTEMS[system]
    config = {"serveur": address, "cle": plug, "relais": relay.name, "pour": owner}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        _put(z, chosen.program, ((dist or DIST) / chosen.built).read_bytes(), 0o755)
        _put(z, CONFIG, (json.dumps(config, ensure_ascii=False, indent=2) + "\n").encode(), 0o600)
        # le Bloc-notes d'un vieux Windows ne lit que ses fins de ligne à lui, et l'UTF-8 qu'avec sa marque
        end, mark = ("\r\n", "utf-8-sig") if system == WINDOWS else ("\n", "utf-8")
        _put(z, localized("LISEZ-MOI.txt"), end.join([*_readme(relay, system, owner, her), ""]).encode(mark), 0o644)
    return out.getvalue()


def _put(z: zipfile.ZipFile, name: str, data: bytes, mode: int) -> None:
    info = zipfile.ZipInfo(f"{FOLDER}/{name}", time.localtime()[:6])
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3  # Unix : ses droits (le programme s'exécute, sa configuration n'est lue que de son compte)
    info.external_attr = (0o100000 | mode) << 16
    z.writestr(info, data)


def _readme(relay: Relay, system: str, owner: str, her: str) -> list[str]:
    program = SYSTEMS[system].program
    if system == WINDOWS:
        steps = [localized("1. Décompresse tout le dossier, puis double-clique sur mika-relaie.exe."),
                 localized("2. Si Windows le bloque : « Informations complémentaires », puis « Exécuter quand même ».")]
    else:
        steps = [localized(f"1. Décompresse tout le dossier, ouvre un terminal dedans et lance ./{program}")]
        if system.startswith("mac"):
            steps.append(localized("2. Si le Mac le bloque : « xattr -d com.apple.quarantine mika-relaie », puis relance."))
    return [
        f"{relay.name} — {owner}", "",
        localized(f"Ce programme prête le réseau de cette machine à {her} : elle y joint des machines en SSH, y pinge et "
                  "y scanne. Il n'ouvre aucun port, n'exécute aucune commande et ne lit aucun autre fichier."), "",
        *steps, "",
        localized("Laisse-le ouvert : fermé, le relais est débranché. Il se rebranche seul après une coupure."),
        localized("Garde ce dossier pour toi : mika-relaie.json contient la clé du relais. Une clé par machine."),
    ]


__all__ = ["CONFIG", "DIST", "FOLDER", "SYSTEMS", "WINDOWS", "System", "available", "filename", "packed", "ready",
           "server_address"]
