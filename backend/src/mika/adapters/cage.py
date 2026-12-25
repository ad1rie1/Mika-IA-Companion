"""La cage bubblewrap commune (ADR 0020 §8, 0039 §1, 0064 §10) : ce que voit un programme qu'on ne laisse pas
toucher à la machine — l'atelier d'un projet, un serveur MCP lancé ici.

- *Le système en lecture* : ``/usr``, ``/bin``, ``/sbin``, ``/lib``, ``/lib64`` (liens gardés), ``/proc``,
  ``/dev``, un ``/tmp`` éphémère, quelques fichiers de ``/etc`` (et, avec le réseau, ceux des certificats).
- *Le réseau à part* (``isolated``) : pasta, IPv4 seulement, aucun port relayé, une passerelle qui n'est pas l'hôte,
  un résolveur qui n'existe nulle part ailleurs, et des routes « unreachable » vers tout ce qui n'est pas Internet
  (le réseau local, l'hôte, les métadonnées d'un nuage) — posées avant d'entrer dans la cage, qui n'a plus aucune
  capacité pour les retirer.
- *Un dossier de plus, en lecture seule* (``read_only``, ADR 0260) : la vue de l'atelier d'un projet lu, montée dans
  l'atelier du lecteur ; le dépôt d'un projet lu, pour le git qui pose cette vue. Le programme le lit, il ne peut pas
  y écrire.
- *Le verrou d'exécution* (``exec_lock``, ADR 0335) : dans la cage, avant la commande, un lanceur pose une règle
  Landlock du noyau — seuls les programmes du système s'exécutent ; rien de ce que le dossier contient (un binaire
  reçu, un script avec son ``#!``) ne se lance comme programme, même rendu exécutable. Un interpréteur du système le
  lit encore (``python3 lire.py``). Sans Landlock, rien ne se lance (``landlock_abi``).

Ce module ne lance rien : il construit des lignes de commande. Sans bubblewrap, rien ne se lance (pas de repli).
"""

from __future__ import annotations

import ctypes
import ipaddress
import os
import re
import subprocess
from collections.abc import Sequence
from pathlib import Path

SYSTEM_DIRS = ("/usr", "/bin", "/sbin", "/lib", "/lib64")
SYSTEM_FILES = ("/etc/passwd", "/etc/group", "/etc/nsswitch.conf", "/etc/ld.so.cache", "/etc/localtime")
NETWORK_FILES = ("/etc/hosts", "/etc/ssl", "/etc/pki", "/etc/ca-certificates")
#: le réseau à part : une adresse, une passerelle et un résolveur qui n'existent nulle part (TEST-NET-1, RFC 5737)
NET_ADDRESS, NET_GATEWAY, NET_DNS = "192.0.2.2", "192.0.2.1", "192.0.2.3"
#: ce que le réseau à part ne joint jamais : le réseau local, l'opérateur, les métadonnées d'un nuage, le réservé
#: (la boucle locale de la cage est la sienne : rien de l'hôte n'y est relayé)
UNREACHABLE = ("0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "169.254.0.0/16", "172.16.0.0/12", "192.0.0.0/24",
               "192.168.0.0/16", "198.18.0.0/15", "198.51.100.0/24", "203.0.113.0/24", "224.0.0.0/4",
               "240.0.0.0/4")
RESOLVER = f"nameserver {NET_DNS}\noptions timeout:3 attempts:2\n"


def system(network: str, *, files: Sequence[str] = SYSTEM_FILES, tmp_bytes: int = 0) -> list[str]:
    """Les montages du système, en lecture (``network`` non vide : aussi les fichiers du réseau) ; ``files`` : ce qu'elle
    voit de ``/etc`` ; ``tmp_bytes`` : la taille de son ``/tmp``, en mémoire (0 : la moitié de celle de la machine)."""
    args: list[str] = []
    for d in SYSTEM_DIRS:
        p = Path(d)
        if p.is_symlink():
            args += ["--symlink", os.readlink(p), d]
        elif p.is_dir():
            args += ["--ro-bind", d, d]
    args += ["--proc", "/proc", "--dev", "/dev", *(["--size", str(tmp_bytes)] if tmp_bytes else []), "--tmpfs", "/tmp"]
    for f in (*files, *(NETWORK_FILES if network else ())):
        if Path(f).exists():
            args += ["--ro-bind", f, f]
    return args


def few(prlimit: str | None, processes: int) -> list[str]:
    """Le début de la commande qui borne les processus (et les fils), comptés dans l'espace de la cage, pas parmi ceux
    de l'hôte : à poser après ``--``. Rien sans ``prlimit`` du système."""
    if not prlimit or not Path(prlimit).resolve().is_relative_to("/usr"):
        return []
    return [prlimit, f"--nproc={processes}:{processes}", "--"]


def read_only(source: Path, at: Path) -> list[str]:
    """Le montage d'un dossier de plus, en lecture seule : ``source`` (hors de la cage) se lit à ``at`` (dans la
    cage). Bubblewrap ne monte que sur un dossier, et crée celui qui manque — pour de bon, sur le disque, quand
    ``at`` est dans un dossier lié en écriture : qui appelle le pose donc lui-même, et vérifie que ce n'est pas un
    lien."""
    return ["--ro-bind", str(source), str(at)]


#: les dossiers des cages (``forge/``, ``ateliers/``, ``mcp/``) : à l'utilisateur de Mika seul — des bases d'apps, des
#: dépôts, des données personnelles
HOME_MODE = 0o700


def head(bwrap: str, network: str) -> list[str]:
    """Le début d'une cage : tout délié, aucune capacité, aucun espace d'utilisateur imbriqué (``--disable-userns`` :
    ce qui tient la cage ne se refait pas dedans — il exige ``--unshare-user`` dit explicitement, ``--unshare-all``
    ne fait qu'essayer) ; ``network`` non vide : le réseau de l'espace où elle entre (celui de pasta pour
    ``isolated``, où l'on est « root » : la cage reprend son utilisateur)."""
    args = [bwrap, "--die-with-parent", "--new-session", "--unshare-all", "--unshare-user", "--disable-userns",
            "--cap-drop", "ALL"]
    if network:
        args.append("--share-net")
    if network == "isolated":
        args += ["--uid", str(os.getuid()), "--gid", str(os.getgid())]
    return args


def resolver(directory: Path) -> Path:
    """Le résolveur que voit le réseau à part (celui que relaie pasta), jamais celui de l'hôte."""
    directory.mkdir(parents=True, exist_ok=True)
    conf = directory / "resolv.conf"
    if not conf.exists() or conf.read_text(encoding="utf-8") != RESOLVER:
        conf.write_text(RESOLVER, encoding="utf-8")
    return conf


def isolated(inner: list[str], *, pasta: str, ip: str, sh: str,
             addresses: list[ipaddress.IPv4Address]) -> list[str]:
    """``inner`` (la cage) dans un réseau à part (voir l'en-tête du module)."""
    routes = list(UNREACHABLE)
    nets = [ipaddress.ip_network(r) for r in UNREACHABLE]
    for addr in addresses:
        if not any(addr in n for n in nets):
            routes.append(f"{addr}/32")
    script = "; ".join(f"{ip} route add unreachable {r} || exit 97" for r in dict.fromkeys(routes))
    return [pasta, "--config-net", "--quiet", "-4", "-a", NET_ADDRESS, "-n", "24", "-g", NET_GATEWAY,
            "--no-map-gw", "--dns-forward", NET_DNS, "-t", "none", "-u", "none", "-T", "none", "-U", "none",
            "--", sh, "-c", script + '; exec "$0" "$@"', *inner]


def private_root(root: Path) -> Path:
    """Le dossier racine d'une cage, créé au besoin et à son propriétaire seul (``HOME_MODE``, posé à chaque fois :
    un dossier né sous l'umask d'avant le devient aussi)."""
    root.mkdir(parents=True, exist_ok=True)
    os.chmod(root, HOME_MODE)
    return root


def host_addresses(ip: str) -> list[ipaddress.IPv4Address]:
    """Les adresses IPv4 de la machine elle-même (celles que le réseau à part rend injoignables : pasta ne parle
    qu'IPv4) ; au mieux : sans réponse, la liste est vide."""
    return [a for a in all_host_addresses(ip) if isinstance(a, ipaddress.IPv4Address)]


def all_host_addresses(ip: str) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    """Toutes les adresses de la machine elle-même, v4 et v6 (l'adresse publique d'un serveur joindrait ses propres
    services) ; au mieux : sans réponse, la liste est vide."""
    try:
        r = subprocess.run([str(ip), "-o", "addr", "show"], capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        return []
    return parse_addresses(r.stdout)


def parse_addresses(listing: str) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    """Les adresses d'une sortie de ``ip -o addr show`` (``inet a.b.c.d/n``, ``inet6 x::y/n``) ; une adresse
    illisible est écartée."""
    out: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    for m in re.finditer(r"\binet6? ([0-9A-Fa-f.:]+)", listing):
        try:
            out.append(ipaddress.ip_address(m.group(1)))
        except ValueError:
            continue
    return out


#: les appels système de Landlock (les mêmes numéros sur toutes les architectures récentes)
_LANDLOCK_CREATE, _LANDLOCK_ADD_RULE, _LANDLOCK_RESTRICT = 444, 445, 446
#: le lanceur du verrou : ``python3 -I -S -c EXEC_LOCK <dossiers permis…> -- <commande…>``. Il ne fait confiance à
#: rien du dossier courant (``-I`` : ni son ``sys.path``, ni l'environnement), et s'arrête plutôt que de lancer sans
#: verrou.
EXEC_LOCK = r"""
import ctypes, os, struct, sys
libc = ctypes.CDLL(None, use_errno=True)
libc.syscall.restype = ctypes.c_long
EXECUTE = 1
cut = sys.argv.index("--")
dirs, argv = sys.argv[1:cut], sys.argv[cut + 1:]
ruleset = ctypes.create_string_buffer(struct.pack("=Q", EXECUTE), 8)  # handled_access_fs
fd = libc.syscall(444, ruleset, ctypes.c_size_t(8), ctypes.c_uint32(0))
if fd < 0:
    sys.exit("verrou d'exécution impossible (Landlock)")
for d in dirs:
    try:
        parent = os.open(d, os.O_PATH | os.O_CLOEXEC)
    except OSError:
        continue
    rule = ctypes.create_string_buffer(struct.pack("=Qi", EXECUTE, parent), 12)  # allowed_access, parent_fd (packed)
    if libc.syscall(445, ctypes.c_int(fd), ctypes.c_int(1), rule, ctypes.c_uint32(0)) != 0:
        sys.exit("verrou d'exécution impossible (Landlock)")
    os.close(parent)
if libc.prctl(38, 1, 0, 0, 0) != 0 or libc.syscall(446, ctypes.c_int(fd), ctypes.c_uint32(0)) != 0:
    sys.exit("verrou d'exécution impossible (Landlock)")
os.close(fd)
os.execv(argv[0], argv)
"""


def landlock_abi() -> int:
    """La version de Landlock qu'offre le noyau (0 : aucune, le verrou d'exécution ne peut pas se poser)."""
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        libc.syscall.restype = ctypes.c_long
        got = libc.syscall(_LANDLOCK_CREATE, None, ctypes.c_size_t(0), ctypes.c_uint32(1))  # …_VERSION
    except (OSError, AttributeError):
        return 0
    return max(int(got), 0)


def exec_lock(python: str) -> list[str]:
    """Le début de la commande qui pose le verrou d'exécution : seuls les dossiers du système (``SYSTEM_DIRS``)
    gardent le droit d'exécuter ; la commande suit, après ``--``."""
    return [python, "-I", "-S", "-c", EXEC_LOCK, *SYSTEM_DIRS, "--"]
