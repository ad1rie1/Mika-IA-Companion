"""Ce qu'elle peut faire sur une machine ici (ADR 0333, 0316), sur le moteur commun (``vocab.access``) : son type de
ligne est au contrat (``contracts.bastion.BastionRule``), son calcul ici.

- **Deux portes.** D'abord à qui la machine sert (``reach``) : à son propriétaire, ou à une personne qui l'a en
  partage (Se connecter, Administrer), reconnus, en tête-à-tête — à personne d'autre, quoi que dise une ligne.
  Ensuite son tableau (``table_of``) : les lignes du tableau réglé de la machine (``machine:<id>``), lues de haut en
  bas ; la ligne par défaut est **le niveau rangé sur la machine**. Chaque ligne réglée est ramenée au plus à ce
  niveau au moment du calcul : un niveau baissé par son propriétaire tient aussitôt.
- **Serré** (``bastion_allowance``) par la ligne du canal (« un outil qui lit » pour la connaître, « un outil qui
  agit » pour s'y connecter) et par le plafond de qui est en face : rien dans un salon, rien devant une inconnue.
- **Les niveaux** se lisent comme deux colonnes : la connaître (``KNOWS`` et au-dessus : le nom, à quoi elle sert,
  ses procédures, l'historique) et y agir — sur un accord (``ASK`` : une carte par acte) ou seule (``ALONE``).
- **Ses comptes** (``accounts_for``) : jamais un compte « réservé aux personnes » ; à qui a un partage limité à un
  compte, ce compte seul.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from mika.contracts import identity as identity_c
from mika.contracts.bastion import RIGHTS_SORT, BastionRule, machine_resource
from mika.kernel.frame import Audience
from mika.ports.bastion import ALONE, ASK, INVISIBLE, KNOWS, LEVEL_RANK, Account, Machine
from mika.ports.relays import Relay
from mika.vocab.access import (
    ACCOUNT,
    AT_OWNER,
    CARD,
    NO,
    OWNER,
    OWNER_OK,
    PERSON,
    POLICY_RANK,
    ROOM,
    WORK,
    Ceiling,
    Table,
    Verdict,
    ceiling,
    situation,
    tighten,
    verdict,
)
from mika.vocab.canals import CanalRule, Canals, canal_verdict
from mika.vocab.episodes import Kind
from mika.vocab.privacy import ChannelTrust
from mika.vocab.rights import Rights, decided_by

#: comment une machine sert ici : à son propriétaire, ou par un partage (``ports/bastion.py::SHARES``)
OWNED = "proprietaire"
#: elle travaille seule : personne n'écoute (une procédure à son heure)
WORKING = Audience(persons=(), channel="internal", public=False, trust=ChannelTrust.INTERNAL.value, owner=True)
#: un niveau, en deux colonnes : la connaître, et y agir (``vocab.access.POLICIES``)
COLUMNS = {INVISIBLE: (False, NO), KNOWS: (True, NO), ASK: (True, CARD), ALONE: (True, ALONE)}


def person_in_front(audience: Any, kind: str) -> str:
    """La clé de qui est en face, reconnu, en tête-à-tête (une de ses propriétaires aussi) ; vide sinon — une
    inconnue, un salon, elle seule."""
    person = getattr(audience, "person", "") or ""
    return person if person and situation(audience, kind) in (ACCOUNT, AT_OWNER) else ""


def reach(store: Any, machine: Machine, person: str) -> str:
    """Par où cette machine sert à cette personne (sa clé) : ``OWNED``, le niveau de son partage, ou vide."""
    if not person:
        return ""
    if machine.owner == person:
        return OWNED
    return str(store.shared_level(machine.id, person) or "")


def capped(line: BastionRule, level: str) -> BastionRule:
    """Une ligne au plus ``level`` (le niveau que son propriétaire a rangé) : au-dessus, ramenée à lui."""
    if LEVEL_RANK.get(line.level, 0) <= LEVEL_RANK.get(level, 0):
        return line
    return line.model_copy(update={"level": level})


def table_of(rights: Rights, machine: Machine) -> Table[BastionRule]:
    """Le tableau de cette machine : ses lignes réglées, chacune au plus le niveau rangé ; la ligne par défaut, ce
    niveau."""
    stored = rights.sort(RIGHTS_SORT).get(machine_resource(machine.id))
    default = BastionRule(level=machine.level if machine.level in LEVEL_RANK else INVISIBLE)
    lines = tuple(capped(line, default.level) for line in stored.lines) if stored is not None else ()
    return Table[BastionRule](lines=lines, default=default)


def as_seen(lines: Iterable[BastionRule], audience: Any, kind: str) -> tuple[BastionRule, ...]:
    """Les lignes telles que le moteur les lit : une propriétaire en face n'y est désignée que par « toi » ; son nom
    (``personne:<clé>``) la désigne aussi."""
    lines = tuple(lines)
    person = getattr(audience, "person", "") or ""
    if not person or situation(audience, kind) != AT_OWNER:
        return lines
    me = PERSON + person
    return tuple(line.model_copy(update={"who": tuple(dict.fromkeys(OWNER if w == me else w for w in line.who))})
                 if me in line.who else line for line in lines)


@dataclass(frozen=True, slots=True)
class BastionAllowance:
    """Ce qu'elle peut faire d'une machine ici, une fois les portes passées : son niveau (``LEVELS``), et les lignes
    qui ont décidé (``why``)."""

    level: str
    why: str
    resource: Verdict[Any]
    canal: Verdict[CanalRule]
    canal_key: str
    ceiling: Ceiling

    @property
    def knows(self) -> bool:
        return self.level != INVISIBLE

    @property
    def acts(self) -> bool:
        return self.level in (ASK, ALONE)


def level_of(knows: bool, use: str) -> str:
    """Deux colonnes, redites comme un niveau."""
    if not knows:
        return INVISIBLE
    if use == ALONE:
        return ALONE
    return ASK if use in (CARD, OWNER_OK) else KNOWS


def bastion_allowance(lines: Iterable[BastionRule], default: BastionRule, audience: Any, kind: str, rights: Rights,
                      *, close: Callable[[str], bool] | None = None) -> BastionAllowance | None:
    """Ce qu'une machine laisse à qui est en face, à ce moment : sa ligne (le niveau), serrée par celle du canal et par
    le plafond ; à plusieurs ou devant une inconnue, rien. ``None`` hors de toute situation."""
    cap = ceiling(audience, kind)
    where = situation(audience, kind)
    through = canal_verdict(rights.canals or Canals(), audience, kind, close=close)
    got = verdict(tuple(lines), default, audience, kind, close=close)
    if cap is None or through is None or got is None:
        return None
    canal_line, key = through
    knows, use = COLUMNS.get(got.line.level, (False, NO))
    if where not in (ACCOUNT, AT_OWNER, WORK):  # un salon, une inconnue : les machines n'existent pas
        cap = Ceiling(read=NO, act=NO, keep="rien", steer=cap.steer, files=False, why=cap.why or where or "")
    via = canal_line.line
    sees = knows and via.read != NO and cap.read != NO
    acts = tighten(tighten(use, via.act, POLICY_RANK), cap.act, POLICY_RANK) if sees else NO
    narrowed = (knows and via.read == NO) or POLICY_RANK[via.act] < POLICY_RANK[use]
    capped_ = (knows and cap.read == NO) or POLICY_RANK[cap.act] < POLICY_RANK[tighten(use, via.act, POLICY_RANK)]
    return BastionAllowance(level_of(sees, acts), decided_by(key, got, canal_line, narrowed, cap, capped_), got,
                            canal_line, key, cap)


def level_here(rights: Rights, machine: Machine, audience: Any, kind: str, *,
               close: Callable[[str], bool] | None = None) -> BastionAllowance | None:
    """Ce que son tableau laisse d'une machine devant cette audience (sans la première porte). ``None`` hors de
    toute situation."""
    table = table_of(rights, machine)
    return bastion_allowance(as_seen(table.lines, audience, kind), table.default, audience, kind, rights, close=close)


def at_work(rights: Rights, machine: Machine, *, close: Callable[[str], bool] | None = None) -> str:
    """Son niveau sur une machine quand elle travaille seule (une procédure à son heure) : la ligne « elle seule »,
    sinon le niveau rangé ; ``INVISIBLE`` hors de toute situation."""
    got = level_here(rights, machine, WORKING, "", close=close)
    return got.level if got is not None else INVISIBLE


def facing(frame: Any, person: str) -> Audience:
    """La personne pour qui elle agit, en tête-à-tête, reconnue, comme sur un écran du web : l'audience devant
    laquelle un acte se relit au moment de partir (son niveau sur la machine, sur une entrée du coffre)."""
    return Audience(persons=(person,), channel="web", public=False, trust=ChannelTrust.AUTHENTICATED.value,
                    person=person, owner=bool(frame.get(identity_c.IS_OWNER(person))))


def level_now(store: Any, rights: Rights, machine: Machine, person: str, frame: Any, *, alone: bool,
              close: Callable[[str], bool] | None = None) -> str:
    """Son niveau sur une machine au moment d'agir : elle seule (``alone`` : une procédure à son heure), la ligne
    « elle seule » de son tableau ; sinon devant la personne pour qui elle agit (``facing``), si la machine lui sert
    encore (``reach``). Ses lignes fines comptent, et un niveau baissé depuis la carte aussi."""
    if alone:
        return at_work(rights, machine, close=close)
    if not reach(store, machine, person):
        return INVISIBLE
    got = level_here(rights, machine, facing(frame, person), Kind.REPLY, close=close)
    return got.level if got is not None else INVISIBLE


@dataclass(frozen=True, slots=True)
class Here:
    """Une machine qui sert ici : la machine, par où elle sert (``reach``), ce que son tableau laisse."""

    machine: Machine
    reach: str
    allowance: BastionAllowance

    @property
    def level(self) -> str:
        return self.allowance.level

    @property
    def owned(self) -> bool:
        return self.reach == OWNED


def here(store: Any, rights: Rights, machine: Machine, audience: Any, kind: str, *,
         close: Callable[[str], bool] | None = None) -> Here | None:
    """Ce qu'elle peut faire de cette machine devant qui est en face ; ``None`` : elle n'existe pas ici (ni à la
    personne, ni partagée avec elle, ou invisible — par son niveau, une ligne, le canal ou le plafond)."""
    if situation(audience, kind) == ROOM:
        return None
    got = reach(store, machine, person_in_front(audience, kind))
    if not got:
        return None
    allowed = level_here(rights, machine, audience, kind, close=close)
    if allowed is None or not allowed.knows:
        return None
    return Here(machine, got, allowed)


def relay_here(rights: Rights, relay: Relay, audience: Any, kind: str, *,
               close: Callable[[str], bool] | None = None) -> BastionAllowance | None:
    """Ce qu'elle peut mesurer par ce relais devant qui est en face (ADR 0392) : à son propriétaire seul, reconnu, en
    tête-à-tête ; son niveau, serré comme celui d'une machine par le canal et le plafond. ``None`` : il n'existe pas
    ici."""
    if situation(audience, kind) == ROOM or person_in_front(audience, kind) != relay.owner:
        return None
    level = relay.level if relay.level in LEVEL_RANK else INVISIBLE
    allowed = bastion_allowance((), BastionRule(level=level), audience, kind, rights, close=close)
    return allowed if allowed is not None and allowed.knows else None


def relay_now(rights: Rights, relay: Relay, person: str, frame: Any, *,
              close: Callable[[str], bool] | None = None) -> str:
    """Son niveau sur un relais au moment d'agir pour cette personne."""
    got = relay_here(rights, relay, facing(frame, person), Kind.REPLY, close=close)
    return got.level if got is not None else INVISIBLE


def accounts_for(store: Any, machine: Machine, person: str) -> list[Account]:
    """Les comptes dont elle peut se servir sur cette machine pour cette personne : jamais un compte « réservé aux
    personnes » ; à qui a un partage limité à un compte, ce compte seul."""
    mine = [a for a in store.accounts(machine.id) if not a.people_only]
    if person and person != machine.owner:
        limited = {s.account for s in store.shares(machine=machine.id, person=person) if s.account}
        if limited:
            mine = [a for a in mine if a.id in limited]
    return mine


def offered(audience: Any, kind: str, frame: Any) -> bool:
    """Ses outils du bastion servent à qui est reconnu, en tête-à-tête (ses machines, celles qu'on lui partage) —
    jamais dans un salon, jamais une inconnue ; sans ce qu'elle vit (une console qui juge sans lui), personne."""
    return frame is not None and bool(person_in_front(audience, kind))


__all__ = ["COLUMNS", "OWNED", "WORKING", "BastionAllowance", "Here", "accounts_for", "as_seen", "at_work",
           "bastion_allowance", "capped", "facing", "here", "level_here", "level_now", "level_of", "offered",
           "person_in_front", "reach", "relay_here", "relay_now", "table_of"]
