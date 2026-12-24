"""Le port de la base du bastion (ADR 0331–0334) : les machines de chacun, ce qui s'y passe, ce qu'on y entretient.

« Journaliser l'esprit, pas le monde » : le bastion vit dans sa base (``bastion``), hors du journal, et ses
enregistrements d'écran sous le dossier de données (``bastion/``). Aucun secret n'y entre : un compte renvoie à une
entrée du coffre par son numéro (ADR 0332), une commande s'y range masquée, avec ses références au coffre et jamais
leurs valeurs.

- **Une machine** (``Machine``) est à une personne qui a un compte (``owner`` : sa clé, sans ``personne:``) : un nom,
  une clé pour le code (``key`` : ``nas``, unique chez son propriétaire), un hôte et un port, à quoi elle sert (une
  description pour Mika), des étiquettes, ses routes permises (``serveur``, ``rebond:<machine>`` :
  ``ports/ssh.py::route_name``), le niveau de Mika (``LEVELS``), et l'ouverture du réseau local qu'un opérateur lui a
  donnée (``local_open``, ADR 0331).
- **Ses comptes** (``Account``) : un identifiant sur la machine et l'entrée du coffre qui en tient le secret (un mot de
  passe, une clé SSH) ; « réservé aux personnes » (``people_only``) : Mika ne s'en sert jamais (ADR 0333).
- **Ses clés d'hôte** (``HostKey``) : à confirmer (vue la première fois), confirmée, changée (vue à la place d'une
  confirmée), remplacée. Une seule confirmée à la fois ; c'est une personne qui confirme, jamais elle.
- **Ses partages** (``MachineShare``) : Se connecter, Administrer, entre personnes qui ont un compte ; un partage peut
  s'en tenir à un compte. Administrer ne donne ni les sessions des autres ni la décision sur un accord de Mika.
- **Ses commandes sensibles** (``SensitiveRule``) : ce que le propriétaire ajoute à la liste par défaut
  (``contracts/bastion.py::DEFAULT_SENSITIVE``) ou en retire, sur sa machine.
- **Les sessions** (``Session``) : qui (une personne, ou elle), quelle machine, quel compte, par quelle route, d'où
  (``ORIGINS``), le début, la fin, les codes de sortie, l'enregistrement de l'écran. **Les commandes** (``Command``) :
  les siennes (écrites, avec leur code de sortie, leur sortie masquée, leur durée) et celles qu'on repère sur un écran.
- **Les procédures** (``Procedure``) : des suites de commandes nommées, proposées (par elle ou une personne) puis
  validées par une personne ; une commande changée se revalide. Une heure fixe facultative (``daily_at``). Pas de
  veille, pas d'alerte (ADR 0333).
- **Garder** : les sessions et les commandes un an, les écrans 90 jours (``purge`` : la durée vient de l'appelant) ;
  la place que tout cela prend (``Footprint``).
  **Oublier une personne** : ses machines partent avec tout ce qu'elles portent ; ses sessions et ses gestes sur les
  machines des autres restent, sous « une personne oubliée » (``FORGOTTEN``).
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol, TypeVar

from mika.kernel.language import quoted
from mika.kernel.text import unaccented
from mika.kernel.translate import localized
from mika.ports.ssh import ROUTE_JUMP, ROUTE_RELAY, ROUTE_SERVER, route_of
from mika.vocab.access import ALONE, PERSON, SELF

T = TypeVar("T")

# ── les niveaux de Mika sur une machine (ADR 0333) ──────────────────────────

#: rien (elle ignore que la machine existe) ; la connaître (le nom, à quoi elle sert, ses procédures, l'historique des
#: sessions : elle en parle, ne s'y connecte pas) ; une carte par commande ; seule. Les codes sont ceux du coffre ;
#: « seule » est celui de tout le moteur (``vocab.access.ALONE``)
INVISIBLE, KNOWS, ASK = "invisible", "connait", "accord"
LEVELS = ((INVISIBLE, "Invisible"), (KNOWS, "La connaît"), (ASK, "Sur ton accord"), (ALONE, "Seule"))
LEVEL_WORDS = dict(LEVELS)
LEVEL_RANK = {INVISIBLE: 0, KNOWS: 1, ASK: 2, ALONE: 3}
Level = Literal["invisible", "connait", "accord", "seule"]

# ── les partages ────────────────────────────────────────────────────────────

#: s'y connecter (sans jamais voir le secret) ; en plus, régler la machine (pas les sessions des autres, pas les
#: accords de Mika)
CONNECT, ADMIN = "connecter", "administrer"
SHARES = ((CONNECT, "Se connecter"), (ADMIN, "Administrer"))
SHARE_RANK = {"": 0, CONNECT: 1, ADMIN: 2}

# ── d'où vient une session ──────────────────────────────────────────────────

#: le terminal du client web ; le chat ; le mode pro ; une procédure ; un rebond sur la session ouverte de quelqu'un ;
#: un agent à qui ses outils sont prêtés (ADR 0394), gardé avec le nom de son point : ``agent:claude-code``
TERMINAL, CHAT, PRO, PROCEDURE, ON_SESSION, AGENT = "terminal", "chat", "pro", "procedure", "rebond", "agent"
ORIGINS = ((TERMINAL, "Terminal web"), (CHAT, "Chat"), (PRO, "Mode pro"), (PROCEDURE, "Procédure"),
           (ON_SESSION, "Rebond sur une session ouverte"), (AGENT, "Agent à qui ses outils sont prêtés"))
ORIGIN_WORDS = dict(ORIGINS)
#: ce que la base garde au plus d'une origine (``adapters/bastion/models.py::WORD``) : un nom plus long y est coupé
ORIGIN_MAX = 24


def agent_origin(point: str) -> str:
    """L'origine d'une session ouverte pour un agent : ``agent:<son point de prêt>``."""
    whole = f"{AGENT}:{point}"
    return whole if len(whole) <= ORIGIN_MAX else whole[:ORIGIN_MAX - 1] + "…"


def agent_of(origin: str) -> str:
    """Le point de prêt d'une origine ; vide : pas un agent."""
    kind, _, point = origin.partition(":")
    return point if kind == AGENT else ""


def origin_kind(origin: str) -> str:
    """La sorte d'une origine (``ORIGINS``), sans le nom de l'agent ; vide : inconnue."""
    kind = AGENT if agent_of(origin) else origin
    return kind if kind in ORIGIN_WORDS else ""


def origin_words(origin: str) -> str:
    """D'où vient une session, en mots : « Chat », « Agent claude-code »."""
    point = agent_of(origin)
    if point:
        return f"Agent {quoted(point)}"
    return localized(ORIGIN_WORDS.get(origin, origin))


#: qui : une personne (sa clé), elle (``vocab.access.SELF``) ; une personne oubliée (ADR 0334)
HER = SELF
FORGOTTEN = "~oubliee"

# ── les clés d'hôte ─────────────────────────────────────────────────────────

#: vue une première fois, pas encore confirmée ; la confiance ; vue à la place d'une confirmée (la connexion est
#: refusée en attendant) ; une ancienne confirmée, remplacée par une nouvelle
PENDING, CONFIRMED, CHANGED, REPLACED = "a_confirmer", "confirmee", "changee", "remplacee"
HOST_KEY_STATES = (PENDING, CONFIRMED, CHANGED, REPLACED)
HOST_KEY_WORDS = {PENDING: "à confirmer", CONFIRMED: "confirmée", CHANGED: "changée", REPLACED: "remplacée"}

# ── les commandes et les procédures ─────────────────────────────────────────

#: une commande qu'elle a écrite (sur son canal : son code de sortie, sa sortie) ; une commande repérée sur l'écran
#: d'un terminal (ce que le shell renvoie, jamais les frappes)
WRITTEN, SPOTTED = "ecrite", "reperee"
SOURCES = (WRITTEN, SPOTTED)
#: une procédure proposée (à valider), validée
PROPOSED, VALIDATED = "proposee", "validee"
PROCEDURE_STATES = (PROPOSED, VALIDATED)
#: comment une commande de Mika a été accordée : une carte acceptée ; une procédure validée ; les 30 min accordées
#: sur la machine (``contracts/bastion.py::GRANT_CHOICE``) ; « Tout accepter » de la session d'une personne, pour ce
#: qu'elle tape dans son shell (ADR 0343) — vide : sans accord (son niveau « Seule »)
GRANT_CARD, GRANT_PROCEDURE, GRANT_THIRTY, GRANT_TRUST = "carte", "procedure", "trente", "confiance"
GRANTS = (GRANT_CARD, GRANT_PROCEDURE, GRANT_THIRTY, GRANT_TRUST)

# ── garder ──────────────────────────────────────────────────────────────────

#: les fins de session que le serveur écrit lui-même (``Session.reason``) ; toute autre est le mot d'une personne, ou un
#: code de refus
ENDINGS = frozenset({
    "terminal fermé", "fin du shell", "serveur arrêté", "compte déconnecté", "jeton révoqué", "machine supprimée",
    "accès retiré", "réseau local refermé", "fermée par un opérateur", "fermée par son propriétaire", "plus tenue",
})

DAY_US = 24 * 3600 * 1_000_000
#: les sessions et les commandes : un an ; les écrans : 90 jours (ADR 0334)
SESSIONS_KEEP_US = 365 * DAY_US
SCREENS_KEEP_US = 90 * DAY_US

# ── les bornes ──────────────────────────────────────────────────────────────

KEY_MAX = 60
KEY_PATTERN = re.compile(r"[a-z0-9][a-z0-9_-]{0,59}")
NAME_MAX = 200
HOST_MAX = 253
PURPOSE_MAX = 2_000
TAGS_MAX, TAG_MAX = 20, 40
ROUTES_MAX = 10
#: un identifiant sur une machine
USER_MAX = 64
NOTE_MAX = 400
#: une commande telle qu'elle est gardée (ses références, jamais leurs valeurs)
COMMAND_MAX = 20_000
#: la sortie d'une commande gardée, masquée (le début et la fin)
OUTPUT_KEEP = 64_000
STEPS_MAX = 50
PATTERN_MAX = 200
#: une raison de fin, une raison de proposer
REASON_MAX = 400


class BastionError(ValueError):
    """Un refus du bastion, en mots : une machine inconnue, une clé déjà prise, un hôte illisible, une route qui n'existe
    pas, elle qui voudrait confirmer une clé d'hôte ou valider une procédure."""


# ── ce que le port rend ─────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Machine:
    """Une machine déclarée. ``routes`` : ses routes permises (``serveur``, ``rebond:<numéro d'une machine>``) ;
    ``level`` : le niveau de Mika, la ligne par défaut de son tableau de droits (``contracts/bastion.py``) ;
    ``local_open`` : un opérateur (``local_by``, ``local_at``) l'a ouverte au réseau local pour son propriétaire ;
    ``banner``, ``address`` : ce qu'elle a dit d'elle-même à sa dernière connexion, sa clé d'hôte confirmée (sa
    bannière SSH, l'adresse jointe par la route serveur) — rien n'est lancé pour le savoir (ADR 0333) ; son système
    s'en déduit (``system_of``)."""

    id: int
    owner: str
    key: str
    name: str
    host: str
    port: int = 22
    purpose: str = ""
    tags: tuple[str, ...] = ()
    routes: tuple[str, ...] = (ROUTE_SERVER,)
    level: str = INVISIBLE
    local_open: bool = False
    local_by: str = ""
    local_at: int = 0
    created: int = 0
    updated: int = 0
    banner: str = ""
    address: str = ""


@dataclass(frozen=True, slots=True)
class Account:
    """Un compte d'une machine : l'identifiant sur elle, l'entrée du coffre qui en tient le secret (son numéro,
    ``ports/vault.py``), « réservé aux personnes », une note ; ``used`` : sa dernière session (µs, 0 : jamais)."""

    id: int
    machine: int
    user: str
    entry: int
    people_only: bool = False
    note: str = ""
    created: int = 0
    used: int = 0


@dataclass(frozen=True, slots=True)
class HostKey:
    """Une clé d'hôte vue sur une machine : son algorithme, son empreinte, où elle en est (``HOST_KEY_STATES``), quand
    on l'a vue la première et la dernière fois, et qui l'a confirmée ou remise à confirmer, quand."""

    id: int
    machine: int
    algorithm: str
    fingerprint: str
    state: str
    seen: int = 0
    last_seen: int = 0
    decided_by: str = ""
    decided_at: int = 0


@dataclass(frozen=True, slots=True)
class MachineShare:
    """Une machine partagée à une personne qui a un compte, à un niveau (``SHARES``) ; ``account`` : le seul compte dont
    elle se sert (0 : ceux qui ne sont pas réservés)."""

    id: int
    machine: int
    owner: str
    person: str
    level: str
    account: int = 0
    created: int = 0
    actor: str = ""


@dataclass(frozen=True, slots=True)
class SensitiveRule:
    """Une commande sensible ajoutée sur une machine (``pattern`` : une commande, un chemin), ou une de la liste par
    défaut qui y est retirée (``removed`` : ``pattern`` est alors sa clé)."""

    id: int
    machine: int
    pattern: str
    removed: bool = False
    why: str = ""
    created: int = 0
    actor: str = ""


@dataclass(frozen=True, slots=True)
class Session:
    """Une session sur une machine : qui (une personne, ``elle``, ``FORGOTTEN``), le compte (son numéro, et
    l'identifiant tel qu'il était), la route prise, d'où (``ORIGINS`` ; ``via_session`` : la session sur laquelle
    elle a rebondi), le début, la fin (0 : ouverte), les codes de sortie, l'enregistrement de l'écran (son chemin sous
    ``bastion/`` ; vide : aucun, ou parti après 90 jours), qui l'a fermée et pourquoi ; ``person`` : une session de
    Mika, pour qui elle agit (vide : elle seule, ou une personne pour elle-même) — elle la relit avec les siennes."""

    id: int
    machine: int
    who: str
    account: int
    user: str
    route: str
    origin: str
    started: int
    via_session: int = 0
    ended: int = 0
    exits: tuple[int, ...] = ()
    recording: str = ""
    closed_by: str = ""
    reason: str = ""
    person: str = ""


@dataclass(frozen=True, slots=True)
class Command:
    """Une commande d'une session : la sienne (``WRITTEN`` : telle qu'elle l'a écrite, avec ses références au coffre,
    son code de sortie, sa durée, sa sortie masquée et bornée) ou une repérée sur l'écran (``SPOTTED``). ``sensitive``
    : les règles qui l'ont dite sensible ; ``granted_by`` : qui l'a accordée ; ``grant`` : comment (``GRANTS`` : une
    carte, une procédure validée, les 30 min accordées ; vide : sans accord)."""

    id: int
    session: int
    machine: int
    who: str
    at: int
    text: str
    source: str = WRITTEN
    exit_status: int | None = None
    duration_us: int = 0
    output: str = ""
    sensitive: tuple[str, ...] = ()
    granted_by: str = ""
    grant: str = ""


@dataclass(frozen=True, slots=True)
class Procedure:
    """Une procédure d'une machine : son nom, ses commandes (``steps``), le compte qu'elle prend, où elle en est
    (``PROCEDURE_STATES``), qui l'a proposée, qui l'a validée et quand, son heure fixe (``daily_at`` : minutes après
    minuit ; ``None`` : à la demande), pourquoi elle est proposée."""

    id: int
    machine: int
    name: str
    steps: tuple[str, ...]
    account: int = 0
    state: str = PROPOSED
    proposed_by: str = ""
    validated_by: str = ""
    validated_at: int = 0
    daily_at: int | None = None
    why: str = ""
    created: int = 0
    updated: int = 0


@dataclass(frozen=True, slots=True)
class Purged:
    """Ce qu'une purge a retiré : des sessions, des commandes, des écrans."""

    sessions: int = 0
    commands: int = 0
    screens: int = 0


@dataclass(frozen=True, slots=True)
class Footprint:
    """La place que prend le bastion (de toutes les machines, ou de celles d'une personne) : ses sessions gardées, ses
    commandes, ses écrans enregistrés ; ``screens_bytes`` : ce que pèsent ces écrans sous ``bastion/`` ;
    ``rows_bytes`` : à peu près ce que pèsent ses sessions et ses commandes dans la base (leur texte et leurs
    sorties)."""

    sessions: int = 0
    commands: int = 0
    screens: int = 0
    screens_bytes: int = 0
    rows_bytes: int = 0


# ── ce qu'on lui donne ──────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class MachineDraft:
    """Une machine à déclarer. ``key`` vide : tirée du nom, rendue unique chez son propriétaire."""

    name: str
    host: str
    port: int = 22
    key: str = ""
    purpose: str = ""
    tags: tuple[str, ...] = ()
    routes: tuple[str, ...] = (ROUTE_SERVER,)
    level: str = INVISIBLE


@dataclass(frozen=True, slots=True)
class MachineChange:
    """Ce qui change d'une machine ; ``None`` : rien. ``key`` vide : tirée à nouveau du nom."""

    name: str | None = None
    key: str | None = None
    host: str | None = None
    port: int | None = None
    purpose: str | None = None
    tags: tuple[str, ...] | None = None
    routes: tuple[str, ...] | None = None
    level: str | None = None


@dataclass(frozen=True, slots=True)
class SessionDraft:
    """Une session qui s'ouvre. ``recorded`` : son écran s'enregistre (un terminal) — le chemin est donné par la
    base ; ``person`` : une session de Mika, pour qui elle agit."""

    machine: int
    who: str
    account: int
    user: str
    route: str
    origin: str
    via_session: int = 0
    recorded: bool = False
    person: str = ""


@dataclass(frozen=True, slots=True)
class CommandDraft:
    """Une commande à ranger dans sa session, déjà masquée par l'appelant (``text``, ``output``)."""

    session: int
    who: str
    text: str
    source: str = WRITTEN
    exit_status: int | None = None
    duration_us: int = 0
    output: str = ""
    sensitive: tuple[str, ...] = ()
    granted_by: str = ""
    grant: str = ""


@dataclass(frozen=True, slots=True)
class ProcedureDraft:
    """Une procédure proposée sur une machine."""

    name: str
    steps: tuple[str, ...]
    account: int = 0
    daily_at: int | None = None
    why: str = ""


@dataclass(frozen=True, slots=True)
class ProcedureChange:
    """Ce qui change d'une procédure ; ``None`` : rien. Des commandes changées la ramènent à « proposée ».
    ``daily_at`` : ``-1`` la remet à la demande."""

    name: str | None = None
    steps: tuple[str, ...] | None = None
    account: int | None = None
    daily_at: int | None = None
    why: str | None = None


# ── des règles pures ────────────────────────────────────────────────────────


def person_key(who: str) -> str:
    """La clé d'une personne telle que la base la range : sans ``personne:``."""
    return who.strip().removeprefix(PERSON)


def slug_of(name: str) -> str:
    """Une clé pour le code tirée d'un nom (« NAS de la maison » → ``nas-de-la-maison``) ; vide sans lettre ni
    chiffre."""
    words = re.findall(r"[a-z0-9]+", unaccented(name).lower())
    return "-".join(words)[:KEY_MAX].strip("-")


def valid_key(key: str) -> bool:
    return bool(KEY_PATTERN.fullmatch(key))


_LABEL = re.compile(r"[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?")


def machine_host(text: str) -> str:
    """L'hôte d'une machine tel qu'on le range : une adresse IP écrite d'une seule façon (sans crochets ni zone), ou un
    nom en ASCII et en minuscules, sans point final. ``BastionError`` s'il est illisible (un schéma, un port, un
    ``@``, des blancs)."""
    raw = (text or "").strip()
    bare = raw[1:-1] if raw.startswith("[") and raw.endswith("]") else raw
    if not bare or len(bare) > HOST_MAX or any(c in bare for c in "@/\\% \t\r\n?#"):
        raise BastionError(f"hôte illisible : « {raw[:80]} »")
    try:
        return ipaddress.ip_address(bare).compressed
    except ValueError:
        pass
    name = bare.rstrip(".").lower()
    try:
        name = name.encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise BastionError(f"hôte illisible : « {raw[:80]} »") from None
    if not name or not all(_LABEL.fullmatch(label) for label in name.split(".")):
        raise BastionError(f"hôte illisible : « {raw[:80]} »")
    return name


def machine_routes(routes: Sequence[str], *, itself: int = 0) -> tuple[str, ...]:
    """Les routes permises d'une machine telles qu'on les range : ``serveur``, ``rebond:<numéro>`` (une autre machine
    que ``itself``) ou ``relais:<numéro>`` (ADR 0392), sans doublon, au moins une."""
    out: list[str] = []
    for text in routes:
        found = route_of((text or "").strip())
        if found is None:
            raise BastionError(f"route inconnue : « {str(text)[:40]} »")
        kind, via = found
        if kind == ROUTE_JUMP and (not via.isdigit() or int(via) <= 0 or int(via) == itself):
            raise BastionError("un rebond passe par une autre machine, par son numéro")
        if kind == ROUTE_RELAY and (not via.isdigit() or int(via) <= 0):
            raise BastionError("une route par un relais le dit par son numéro")
        if text.strip() not in out:
            out.append(text.strip())
    if not out:
        raise BastionError("une machine a au moins une route")
    if len(out) > ROUTES_MAX:
        raise BastionError(f"trop de routes ({len(out)}, au plus {ROUTES_MAX})")
    return tuple(out)


def jump_of(route: str) -> int:
    """Le numéro de la machine de rebond d'une route ``rebond:<numéro>`` ; 0 pour une autre."""
    found = route_of(route)
    return int(found[1]) if found and found[0] == ROUTE_JUMP and found[1].isdigit() else 0


#: la version d'OpenSSH de chaque Ubuntu LTS (sa bannière ne dit que « Ubuntu »)
_UBUNTU = {"7.2p2": "16.04", "7.6p1": "18.04", "8.2p1": "20.04", "8.9p1": "22.04", "9.6p1": "24.04"}
_BANNER = re.compile(r"SSH-[\d.]+-(?P<soft>\S+)(?:\s+(?P<rest>.*))?")
_SOFTWARE = {"OpenSSH": "OpenSSH", "dropbear": "Dropbear", "AsyncSSH": "AsyncSSH"}


def system_of(banner: str) -> str:
    """Le système d'une machine tel que sa bannière SSH le laisse voir — rien n'est lancé pour le savoir (ADR 0333) :
    « Debian 12 » (``OpenSSH_9.2p1 Debian-2+deb12u3``), « Ubuntu 24.04 » (d'après la version d'OpenSSH d'une LTS),
    « Raspberry Pi OS », « FreeBSD », « Windows » ; sinon son serveur SSH (« OpenSSH 9.9 », « Dropbear 2022.83 ») :
    Fedora, Arch ou Alpine n'y disent pas leur nom. Vide sans bannière lisible."""
    found = _BANNER.fullmatch((banner or "").strip())
    if found is None:
        return ""
    soft, rest = found["soft"], found["rest"] or ""
    name, _, version = soft.partition("_")
    if name == "OpenSSH" and version.startswith("for_Windows"):
        return "Windows"
    if "FreeBSD" in rest:
        return "FreeBSD"
    if rest.startswith("Raspbian"):
        return "Raspberry Pi OS"
    if rest.startswith("Debian"):
        release = re.search(r"deb(\d+)u", rest)
        return f"Debian {release[1]}" if release else "Debian"
    if rest.startswith("Ubuntu"):
        lts = _UBUNTU.get(version)
        return f"Ubuntu {lts}" if lts else "Ubuntu"
    label = _SOFTWARE.get(name, name)
    return f"{label} {version}"[:60] if version else label[:60]


# ── le magasin ──────────────────────────────────────────────────────────────


class BastionPort(Protocol):
    """La base du bastion (``bastion.db``). Les clés de personne s'écrivent sans ``personne:`` (``person_key``) ; qui
    agit (``who``, ``actor``, ``by``) : une personne, ou elle (``HER``)."""

    def owners(self) -> list[str]:
        """Les personnes qui ont une machine, par leur clé."""
        ...

    # ses machines
    def machines(self, *, owner: str | None = None) -> list[Machine]:
        """Les machines (d'une personne : ``owner``), par nom."""
        ...

    def machine(self, machine_id: int) -> Machine | None: ...

    def by_key(self, owner: str, key: str) -> Machine | None: ...

    def add_machine(self, owner: str, draft: MachineDraft) -> Machine:
        """Une machine déclarée (``BastionError`` : un nom vide, une clé prise, un hôte illisible, une route vers une
        machine inconnue)."""
        ...

    def edit_machine(self, machine_id: int, change: MachineChange) -> Machine:
        """Ce qui la décrit, changé ; une autre adresse ou un autre port remet ses clés d'hôte à confirmer et referme
        son ouverture au réseau local (ADR 0331)."""
        ...

    def drop_machine(self, machine_id: int) -> int:
        """Une machine retirée, avec ses comptes, ses clés d'hôte, ses partages, ses commandes sensibles, ses
        procédures, ses sessions, leurs commandes et leurs écrans ; une route de rebond par elle part des autres.
        Rend combien de lignes sont parties."""
        ...

    def open_local(self, machine_id: int, operator: str, opened: bool = True) -> Machine:
        """Le réseau local ouvert (ou refermé) à une machine pour son propriétaire, par un opérateur (ADR 0331) : sa
        route serveur peut joindre une adresse privée ou locale."""
        ...

    # ses comptes
    def accounts(self, machine_id: int) -> list[Account]: ...

    def account(self, account_id: int) -> Account | None: ...

    def add_account(self, machine_id: int, user: str, entry: int, *, people_only: bool = False,
                    note: str = "") -> Account:
        """Un compte de plus (``BastionError`` : un identifiant vide, déjà là sur cette machine)."""
        ...

    def edit_account(self, account_id: int, *, user: str | None = None, entry: int | None = None,
                     people_only: bool | None = None, note: str | None = None) -> Account:
        """Un autre identifiant ou une autre entrée ramène ses procédures validées à « proposée » (ADR 0333)."""
        ...

    def drop_account(self, account_id: int) -> int:
        """Un compte retiré ; un partage qui s'en tenait à lui part aussi."""
        ...

    def accounts_using(self, entry: int) -> list[Account]:
        """Les comptes qui prennent leur secret dans cette entrée du coffre (son historique dit l'usage)."""
        ...

    # ses clés d'hôte
    def host_keys(self, machine_id: int) -> list[HostKey]:
        """Ses clés d'hôte vues, la plus récente d'abord."""
        ...

    def expected_host_key(self, machine_id: int) -> str:
        """L'empreinte de sa clé confirmée ; vide : aucune (la connexion sera refusée, la clé vue à confirmer)."""
        ...

    def saw_host_key(self, machine_id: int, algorithm: str, fingerprint: str, *, banner: str = "",
                     address: str = "") -> HostKey:
        """Ce qu'une connexion a vu : la confirmée (sa dernière vue avance, et la machine garde la bannière et
        l'adresse qu'elle a dites, s'il y en a), sinon une clé à confirmer — « changée » s'il y en avait une
        confirmée ; ce qu'a dit une machine dont la clé n'est pas confirmée ne se garde pas."""
        ...

    def confirm_host_key(self, machine_id: int, fingerprint: str, by: str) -> HostKey:
        """Le propriétaire de la machine confirme une clé vue ; l'ancienne confirmée est remplacée. Une autre personne,
        ou elle (``HER``), ne confirme jamais : ``BastionError`` (ADR 0331)."""
        ...

    def reset_host_key(self, machine_id: int, by: str) -> bool:
        """La clé confirmée remise à confirmer (un opérateur, le propriétaire) : les connexions sont refusées tant
        qu'une personne ne l'a pas confirmée de nouveau."""
        ...

    # ses partages
    def shares(self, *, machine: int | None = None, person: str | None = None) -> list[MachineShare]: ...

    def share(self, machine_id: int, person: str, level: str, actor: str, *, account: int = 0) -> MachineShare:
        """Une machine partagée à une personne (le niveau change s'il y était) ; ``BastionError`` pour son
        propriétaire, ou un compte d'une autre machine."""
        ...

    def unshare(self, share_id: int) -> bool: ...

    def shared_level(self, machine_id: int, person: str) -> str:
        """Ce qu'une personne a sur une machine par un partage ; vide : rien."""
        ...

    # ses commandes sensibles
    def sensitive_rules(self, machine_id: int) -> list[SensitiveRule]: ...

    def add_sensitive(self, machine_id: int, pattern: str, actor: str, *, why: str = "",
                      removed: bool = False) -> SensitiveRule:
        """Une commande sensible ajoutée sur la machine, ou (``removed``) une de la liste de départ du serveur qui y
        est retirée — une commande par défaut par sa clé, un motif ajouté par l'opérateur par lui-même ; l'API le
        vérifie contre la liste réglée (le même motif s'il y était déjà)."""
        ...

    def drop_sensitive(self, rule_id: int) -> bool: ...

    # les sessions et leurs commandes
    def open_session(self, draft: SessionDraft) -> Session:
        """Une session qui s'ouvre ; enregistrée, son chemin d'écran est le sien (``recording``)."""
        ...

    def close_session(self, session_id: int, *, exits: Sequence[int] = (), closed_by: str = "",
                      reason: str = "") -> Session: ...

    def session(self, session_id: int) -> Session | None: ...

    def recording_path(self, session_id: int) -> Path | None:
        """Le fichier de l'écran d'une session (sous le dossier ``bastion/``) ; ``None`` : aucun, ou déjà parti."""
        ...

    def sessions(self, *, machine: int | None = None, who: str | None = None, opened: bool | None = None,
                 limit: int = 50, offset: int = 0, seen_by: str | None = None) -> list[Session]:
        """Les sessions, la plus récente d'abord ; ``opened`` : seulement celles encore ouvertes (``True``) ou
        fermées (``False``) ; ``seen_by`` : celles qu'une personne relit sans être propriétaire de la machine — les
        siennes, et celles que Mika a ouvertes pour elle (ADR 0334)."""
        ...

    def add_command(self, draft: CommandDraft) -> Command: ...

    def finish_command(self, command_id: int, *, exit_status: int | None, duration_us: int,
                       output: str = "") -> Command:
        """Une commande écrite qui a fini : son code, sa durée, sa sortie (masquée par l'appelant)."""
        ...

    def commands(self, *, session: int | None = None, machine: int | None = None, who: str | None = None,
                 text: str = "", limit: int = 50, offset: int = 0, seen_by: str | None = None) -> list[Command]:
        """Les commandes, la plus récente d'abord ; ``text`` : celles qui le contiennent (la recherche porte sur les
        commandes, pas sur le texte des écrans, ADR 0334) ; ``seen_by`` : celles des sessions que cette personne
        relit (``sessions``)."""
        ...

    # ses procédures
    def procedures(self, machine_id: int) -> list[Procedure]: ...

    def procedure(self, procedure_id: int) -> Procedure | None: ...

    def add_procedure(self, machine_id: int, draft: ProcedureDraft, by: str) -> Procedure:
        """Une procédure proposée (par elle ou une personne) ; à valider."""
        ...

    def edit_procedure(self, procedure_id: int, change: ProcedureChange, by: str) -> Procedure: ...

    def validate_procedure(self, procedure_id: int, by: str, *, account: int | None = None) -> Procedure:
        """Une personne valide la procédure telle qu'elle est, sur le compte qu'elle a lu (``account``, qu'elle garde
        dès lors) ; elle (``HER``) ne valide jamais."""
        ...

    def withdraw_procedure(self, procedure_id: int, by: str) -> Procedure:
        """Sa validation retirée (un opérateur, le propriétaire) : elle redevient proposée."""
        ...

    def drop_procedure(self, procedure_id: int) -> bool: ...

    # garder, oublier
    def purge(self, *, sessions_keep_us: int = SESSIONS_KEEP_US, screens_keep_us: int = SCREENS_KEEP_US,
              at: int | None = None) -> Purged:
        """Les sessions fermées plus vieilles que ``sessions_keep_us`` partent avec leurs commandes et leur écran ; les
        écrans plus vieux que ``screens_keep_us``, seuls."""
        ...

    def footprint(self, *, owner: str | None = None) -> Footprint:
        """La place prise : par toutes les machines, ou par celles de ``owner``."""
        ...

    def drop_person(self, person: str) -> int:
        """Ses machines partent avec tout ce qu'elles portent, et les partages qu'on lui avait faits."""
        ...

    async def forget(self, subject: str) -> int:
        """L'oubli d'une personne (``Kernel.forget``) : ``drop_person`` ; sur les machines des autres, ses sessions,
        ses commandes et ses gestes restent sous ``FORGOTTEN``. Rien d'elle : 0."""
        ...


# ── ses mains : ce que fait le serveur pour elle (lot B) ────────────────────

#: pourquoi un acte n'est pas parti, ou s'est arrêté (``Outcome.refused``) : un code, que son plugin dit en mots — la
#: machine, le compte ou la session partis ; une clé d'hôte inconnue ou changée (une personne la confirme) ; la route
#: refusée, la machine injoignable, le compte refusé ; une référence au coffre que son niveau ne permet pas ; le
#: client SSH absent ; un fichier illisible ; « Couper Mika », ou la session de la personne fermée ; une autre panne
GONE, NO_ACCOUNT, HOST_KEY_UNKNOWN, HOST_KEY_CHANGED = "partie", "compte", "cle_inconnue", "cle_changee"
ROUTE_REFUSED, UNREACHABLE, AUTH_FAILED, REFERENCE_REFUSED = "route", "injoignable", "authentification", "reference"
NO_SSH, FILE_FAILED, CUT, FAILED = "ssh_absent", "fichier", "coupee", "panne"
#: son niveau sur la machine ne le permet plus (baissé entre la demande et l'acte, un accord de 30 min échu)
NOT_ALLOWED = "niveau"
#: l'identifiant du compte, lu dans son entrée du coffre (ADR 0342), manque, est illisible, est déjà celui d'un autre
#: compte de la machine, ou vient de changer sans que personne l'ait revu (elle ne part pas dessus)
NO_LOGIN = "identifiant"
#: ce qu'elle devait taper dans le shell d'une personne (ADR 0343) : l'invite ne s'est pas libérée à temps, ou sa
#: ligne n'est pas revenue telle quelle à l'écran (effacée) ; la personne l'a retiré avant qu'elle le tape ; il lui
#: faut une carte (« Tout accepter » éteint, ou une règle sensible touchée, pendant qu'elle attendait)
BUSY, CANCELLED, NEEDS_CARD = "invite_occupee", "retiree", "carte_requise"
#: le relais par où l'acte passait (ADR 0392) n'est pas branché ; une mesure n'a pas pu finir : le relais en fait déjà
#: trop, ou le délai l'a arrêtée (ce qui avait répondu reste)
RELAY_AWAY, RELAY_BUSY, TOO_LONG = "relais_absent", "relais_occupe", "delai"
#: un échange par un relais (ADR 0395) : le certificat de l'appareil n'est pas reconnu, ou pas celui attendu ; il ne
#: parle pas TLS, ou pas HTTP ; l'adresse jointe n'est pas de ce réseau (sans carte, elle n'y va pas)
CERTIFICATE, NO_TLS, NOT_HTTP, OUTSIDE = "certificat", "tls", "pas_http", "hors_reseau"
REFUSALS = (GONE, NO_ACCOUNT, HOST_KEY_UNKNOWN, HOST_KEY_CHANGED, ROUTE_REFUSED, UNREACHABLE, AUTH_FAILED,
            REFERENCE_REFUSED, NO_SSH, FILE_FAILED, CUT, FAILED, NOT_ALLOWED, NO_LOGIN, BUSY, CANCELLED, NEEDS_CARD,
            RELAY_AWAY, RELAY_BUSY, TOO_LONG, CERTIFICATE, NO_TLS, NOT_HTTP, OUTSIDE)


class SessionCut(BastionError):
    """La session d'une personne n'est plus là pour elle : fermée, jamais tenue, ou « Couper Mika »."""


@dataclass(frozen=True, slots=True)
class Reference:
    """Une référence au coffre jugée pour la personne pour qui elle agit : l'entrée (0 : introuvable), à qui elle est,
    son nom, et son niveau ici (``LEVELS``)."""

    key: str
    entry: int = 0
    owner: str = ""
    name: str = ""
    level: str = INVISIBLE


@dataclass(frozen=True, slots=True)
class Order:
    """Un acte à faire sur une machine, tel que son plugin l'a jugé et que la carte (s'il y en avait une) l'a montré :
    la machine, quoi (``contracts/bastion.py::OPS``), le compte, pour qui (``person`` : sa clé ; vide, elle seule), d'où
    (``ORIGINS``). ``command``, ``stdin``, ``content`` portent ses références au coffre (``⟦coffre:<clé>⟧``), jamais
    leurs valeurs ; ``refs`` : (clé, entrée) jugées ; ``granted_by`` : qui l'a accordé, ``grant`` : comment
    (``GRANTS``) ; ``approved`` : un accord exprès (une carte, une procédure validée ; jamais « 30 min ») — une
    référence « Sur ton accord » ne part qu'ainsi, et une commande sensible non plus. ``via_session`` : la session ouverte
    d'une personne où elle rebondit, ou dont elle tape dans le shell (``OP_TYPE``) ; ``jump`` : la machine par où elle
    rebondit d'elle-même (0 : aucune) ; ``relay`` : le relais par où passe sa première connexion (ADR 0392 ; 0 : la route
    serveur) ; ``proposal`` : la demande qui l'a fait partir (0 : aucune) ;
    ``recheck`` : ce qui se relit juste avant d'écrire dans le shell d'une personne (``OP_TYPE`` : vide, elle tape ;
    sinon le code du refus). Un fichier lu (``OP_READ``) l'est par lignes : de ``offset``, ``limit`` lignes (0 :
    ``vocab.textedit.READ_LINES``), en lignes entières dans ``room`` caractères (0 : ce que garde une sortie,
    ``OUTPUT_KEEP``). Un fichier retouché (``OP_WRITE`` avec ``edits`` : (fragment exact, ce qui le remplace,
    partout), dans l'ordre) est relu, retouché tout ou rien, puis récrit ; ``content`` est alors vide."""

    machine: int
    op: str
    account: int
    origin: str
    person: str = ""
    command: str = ""
    stdin: str = ""
    path: str = ""
    content: str = ""
    procedure: int = 0
    steps: tuple[str, ...] = ()
    via_session: int = 0
    jump: int = 0
    relay: int = 0
    refs: tuple[tuple[str, int], ...] = ()
    sensitive: tuple[str, ...] = ()
    granted_by: str = ""
    grant: str = ""
    approved: bool = False
    timeout_s: float = 120.0
    background: bool = False
    proposal: int = 0
    recheck: Callable[[], str] | None = None
    offset: int = 1
    limit: int = 0
    room: int = 0
    edits: tuple[tuple[str, str, bool], ...] = ()


@dataclass(frozen=True, slots=True)
class Outcome:
    """Ce qu'un acte a donné : la session ouverte pour lui (0 : aucune), ses commandes rangées, le dernier code de
    sortie ; ``refused`` (``REFUSALS``) et ``detail`` (en mots, sans secret : l'empreinte d'une clé d'hôte vue, ce
    qu'a dit la machine) s'il n'est pas allé au bout ; ``background`` : la commande tourne encore, sa sortie se lira
    plus tard. Une commande tapée dans le shell d'une personne, partie puis coupée (ADR 0343) : ``ok`` et ``CUT``."""

    ok: bool
    session: int = 0
    commands: tuple[int, ...] = ()
    exit_status: int | None = None
    refused: str = ""
    detail: str = ""
    background: bool = False


class BastionHands(Protocol):
    """Ce que le serveur fait pour elle sur une machine (``app/domains/bastion/hands.py``) : juger ses références au
    coffre (le plugin ne lit pas le coffre, la couche ``app`` si), et agir — se connecter, ouvrir le secret du compte
    et les références au dernier moment, lancer, masquer, ranger dans la base, refermer."""

    def references(self, frame: Any, person: str, keys: Sequence[str], audience: Any,
                   kind: str) -> dict[str, Reference]:
        """Chaque clé, cherchée dans les entrées qui servent à ``person`` (les siennes, celles qu'on lui partage), et
        son niveau devant ``audience`` (``None`` : elle travaille seule)."""
        ...

    async def act(self, frame: Any, order: Order) -> Outcome:
        """L'acte, de bout en bout ; rien ne lève : un refus ou une panne est un ``Outcome`` sans ``ok``."""
        ...

    def masker(self, machine: Machine | None, persons: Sequence[str] = ()) -> Callable[[str], str]:
        """Ce que le modèle lira d'un texte venu de cette machine (``contracts/bastion.py::for_model`` ; ``None`` : d'un
        appareil qui n'est pas déclaré, joint par un relais), relu
        maintenant avec le coffre : les secrets de ses comptes, les valeurs du coffre de son propriétaire et de ces
        personnes (leurs anciennes versions comprises). Le masque posé à l'écriture ne suffit pas : une valeur gardée
        au coffre après coup, ou tapée par une personne, l'est ainsi à la lecture."""
        ...


# ── les sessions ouvertes des personnes, où elle peut rebondir (lot B ; le terminal les tient, lot C) ─────────


@dataclass(frozen=True, slots=True)
class Held:
    """Une session d'une personne tenue ouverte (un terminal) : sa ligne dans la base (machine, qui, compte, route),
    depuis quand (µs), « Couper Mika » (``cut``, par qui), et « Tout accepter » (``trust`` : ce qu'elle tape dans ce
    shell part sans carte, sauf une commande sensible ; faux à chaque ouverture, ADR 0343)."""

    session: int
    machine: int
    who: str
    account: int
    user: str
    route: str
    since: int = 0
    cut: bool = False
    cut_by: str = ""
    trust: bool = False


#: ce qu'elle attend au plus qu'une invite se libère pour y taper (s, ADR 0343) ; au-delà, rien n'est tapé (``BUSY``)
TYPE_WAIT_S = 120.0
#: ce qu'elle lit au plus d'un écran (lignes)
SCREEN_LINES_MAX = 200


@dataclass(frozen=True, slots=True)
class Screen:
    """L'écran d'un terminal tel qu'elle le lit (ADR 0343) : ses dernières lignes telles qu'elles s'affichent, déjà
    masquées, sans séquences d'échappement ; ``alt`` : un programme plein écran l'occupe (rien ne s'y lit) ;
    ``lines`` : combien de lignes rendues."""

    text: str
    alt: bool = False
    lines: int = 0


@dataclass(frozen=True, slots=True)
class Typed:
    """Ce qu'a donné une commande qu'elle a tapée dans le shell d'une personne (ADR 0343) : la commande rangée dans la
    session de la personne (0 : rien n'est tapé), ce que l'écran a montré entre son invite et la suivante (masqué,
    borné), ``running`` : l'invite n'est pas revenue dans le délai (la commande tourne encore) ; ``lost`` : partie,
    puis la session coupée ou fermée (elle tourne peut-être, sa suite ne se lira pas) ; ou un refus, rien n'est parti
    (``REFUSALS`` : ``CUT``, ``BUSY``, ``CANCELLED``, ou ce que la relecture d'avant l'Entrée refuse)."""

    command: int = 0
    output: str = ""
    running: bool = False
    refused: str = ""
    lost: bool = False


@dataclass(frozen=True, slots=True)
class PanelLine:
    """Une ligne du panneau « Mika » d'un terminal : une commande qu'elle lance en rebond sur la session ``session`` de
    la personne (``mine`` : sa session à elle ; ``machine`` : où elle tourne, la même ou une plus loin), telle
    qu'elle l'a écrite (ses références, jamais leurs valeurs), et comment elle a été accordée (``grant``,
    ``GRANTS``) ; à la fin, son code et sa sortie masquée."""

    session: int
    mine: int
    machine: int
    command: int
    text: str
    done: bool = False
    exit_status: int | None = None
    output: str = ""
    grant: str = ""


class OpenSessions(Protocol):
    """Le registre des sessions ouvertes (un état d'exécution, en mémoire : ``app/domains/bastion/sessions.py``).
    Le terminal y inscrit chaque session qu'il ouvre et l'en retire à sa fermeture (lot C) ; elle y emprunte la
    connexion d'une personne pour ouvrir son propre canal, à côté du shell (ADR 0333)."""

    def hold(self, session: Session, connection: Any, *,
             panel: Callable[[PanelLine], None] | None = None, marker: Callable[[str], None] | None = None,
             since: int = 0, screen: Callable[[int], Screen] | None = None,
             typist: Callable[..., Awaitable[Typed]] | None = None) -> Held:
        """Une session ouverte, sa connexion (``ports/ssh.py::SshConnection``), où dire ce qu'elle y fait (le
        panneau « Mika »), et où le marquer dans l'enregistrement de son écran (``marker`` : un repère,
        ``Recorder.marker``) — ni l'un ni l'autre ne doit bloquer ni lever. ``screen(lignes)`` : son écran tel
        qu'elle le lit ; ``typist(commande, délai_s, proposal=, grant=, granted_by=, sensitive=)`` : la taper dans
        son shell, à une invite libre (ADR 0343)."""
        ...

    def release(self, session_id: int) -> bool:
        """La session se ferme : ce qu'elle y faisait est interrompu (``SessionCut``), plus rien ne s'y emprunte."""
        ...

    def cut(self, session_id: int, by: str, *, on: bool = True) -> Held | None:
        """« Couper Mika » (``on``) : ce qu'elle y faisait est interrompu, elle n'y rebondit plus ; ``on=False`` le
        lui rend. Couper ou rendre éteint « Tout accepter » (``trust`` : de nouveau « Un par un »)."""
        ...

    def held(self, *, machine: int | None = None, who: str | None = None) -> list[Held]:
        """Les sessions tenues (sur une machine, d'une personne), les plus anciennes d'abord."""
        ...

    def get(self, session_id: int) -> Held | None: ...

    def trust(self, session_id: int, on: bool) -> Held | None:
        """« Tout accepter » de cette session (ADR 0343) : ce qu'elle tape dans ce shell part sans carte (``on``), ou
        sur une carte à chaque commande."""
        ...

    def screen(self, session_id: int, lines: int) -> Screen | None:
        """Les dernières lignes de son écran, telles qu'elle les lit (le terminal dit qu'elle l'a lu) ; ``None`` : la
        session n'est plus tenue, elle est coupée, ou son terminal ne montre pas son écran."""
        ...

    async def type(self, session_id: int, command: str, timeout_s: float, *, proposal: int = 0, grant: str = "",
                   granted_by: str = "", sensitive: Sequence[str] = (),
                   check: Callable[[], str] | None = None) -> Typed:
        """Taper ``command`` dans le shell de la session, à une invite libre (au plus ``TYPE_WAIT_S``), son écho relu
        avant l'Entrée, puis lire ce que l'écran montre jusqu'à l'invite suivante (au plus ``timeout_s``) ; la commande
        se range dans la session de la personne, à son nom à elle. ``check`` se relit juste avant d'écrire (vide : elle
        tape ; sinon le refus, rien n'est tapé). Interrompu par « Couper Mika » ou la fermeture (``CUT``, ou ``lost``
        si elle était partie), comme ``lend`` ; jamais de levée."""
        ...

    async def lend(self, session_id: int, work: Callable[[Any], Awaitable[T]]) -> T:
        """``work(connexion)`` sur la connexion d'une session tenue, ni coupée ni fermée — interrompu si elle l'est
        en route ; ``SessionCut`` sinon."""
        ...

    def tell(self, line: PanelLine) -> None:
        """Une ligne pour le panneau « Mika » de la session (rien s'il n'en a pas)."""
        ...

    def mark(self, session_id: int, label: str) -> None:
        """Un repère dans l'enregistrement de l'écran de la session (une commande qu'elle y lance en rebond, déjà
        masquée : ``adapters/ssh/recorder.py::rebound_marker``) ; rien s'il n'en a pas."""
        ...


class BastionTerminals(Protocol):
    """Le registre des terminaux ouverts (``app/domains/bastion/api/terminal.py::Terminals``) : ce que le propriétaire
    d'une machine, un opérateur depuis la console (ADR 0334), un compte révoqué ou l'arrêt du serveur ferment."""

    def sessions(self) -> list[int]:
        """Les sessions que tient un terminal ouvert."""
        ...

    async def close(self, session: int, *, by: str = "", reason: str = "") -> bool:
        """Fermer le terminal de cette session, au nom de ``by`` (``False`` : aucun ne la tient)."""
        ...

    async def close_machine(self, machine: int, *, by: str = "", reason: str = "") -> int:
        """Les terminaux sur cette machine, ou qui y rebondissent : combien se sont fermés."""
        ...


__all__ = ["ADMIN", "AGENT", "ALONE", "ASK", "AUTH_FAILED", "BUSY", "CANCELLED", "CERTIFICATE", "CHANGED", "CHAT", "COMMAND_MAX",
           "CONFIRMED", "CONNECT", "CUT", "ENDINGS", "DAY_US", "FAILED", "FILE_FAILED", "FORGOTTEN", "GONE", "GRANTS",
           "GRANT_CARD", "GRANT_PROCEDURE", "GRANT_THIRTY", "GRANT_TRUST", "HER", "HOST_KEY_CHANGED",
           "HOST_KEY_STATES", "HOST_KEY_UNKNOWN", "HOST_KEY_WORDS", "HOST_MAX", "INVISIBLE", "KEY_MAX",
           "KEY_PATTERN", "KNOWS", "LEVELS", "LEVEL_RANK", "LEVEL_WORDS", "NAME_MAX", "NEEDS_CARD",
           "NOTE_MAX", "NOT_ALLOWED", "NOT_HTTP", "NO_ACCOUNT", "NO_LOGIN", "NO_SSH", "NO_TLS", "ON_SESSION", "ORIGINS",
           "ORIGIN_MAX", "ORIGIN_WORDS", "OUTPUT_KEEP", "OUTSIDE", "PATTERN_MAX", "PENDING", "PRO", "PROCEDURE", "PROCEDURE_STATES",
           "PROPOSED", "PURPOSE_MAX", "REASON_MAX", "REFERENCE_REFUSED", "REFUSALS", "REPLACED", "ROUTES_MAX",
           "ROUTE_REFUSED", "SCREENS_KEEP_US", "SCREEN_LINES_MAX", "SESSIONS_KEEP_US", "SHARES", "SHARE_RANK",
           "SOURCES", "SPOTTED", "STEPS_MAX", "TAGS_MAX", "TAG_MAX", "TERMINAL", "TYPE_WAIT_S", "UNREACHABLE",
           "USER_MAX", "VALIDATED", "WRITTEN", "Account", "BastionError", "BastionHands", "BastionPort",
           "BastionTerminals", "Command", "CommandDraft", "Footprint", "Held", "HostKey", "Level", "Machine",
           "MachineChange", "MachineDraft", "MachineShare", "OpenSessions", "Order", "Outcome", "PanelLine",
           "Procedure", "ProcedureChange", "ProcedureDraft", "Purged", "Reference", "Screen", "SensitiveRule",
           "Session", "SessionCut", "SessionDraft", "Typed", "agent_of", "agent_origin", "jump_of", "machine_host",
           "machine_routes", "origin_kind", "origin_words", "person_key", "slug_of", "system_of", "valid_key"]
