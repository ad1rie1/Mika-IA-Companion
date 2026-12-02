"""Ce qu'elle fait d'une entrée du coffre ici (ADR 0329, 0316), sur le moteur commun (``vocab.access``) : son type de
ligne est au contrat (``contracts.vault.VaultRule``), son calcul ici.

- **Deux portes.** D'abord à qui l'entrée sert (``reach``) : à son propriétaire, ou à une personne qui l'a en
  partage, reconnus, en tête-à-tête — à personne d'autre, quoi que dise une ligne. Ensuite son tableau (``table_of``) :
  ses lignes fines, celles du tableau réglé de l'entrée (``entree:<id>``), sinon de sa catégorie (``categorie:<id>``) —
  jamais celles de sa catégorie pour une entrée réglée à part —, lues de haut en bas ; la ligne par défaut est **le
  niveau rangé dans la base** (``ports.vault.effective_level`` : celui de l'entrée, sinon de sa catégorie ; hors
  catégorie, invisible). Le tableau réglé ne garde que ses lignes, **chacune ramenée au plus à ce niveau** au moment
  du calcul : une ligne réglée avant que le propriétaire baisse son niveau (ou rende l'entrée invisible) ne le dépasse
  jamais ensuite. L'écran ne règle que les quatre niveaux, qui sont la ligne par défaut.
- **Serré** (``vault_allowance``) par la ligne du canal (« un outil qui lit » pour la connaître, « un outil qui agit »
  pour s'en servir) et par le plafond de qui est en face : rien dans un salon, rien devant une inconnue, rien sans
  personne hors du travail. Ce qu'elle en connaît vient du dehors (des noms, des sites tapés par quelqu'un) : à
  plusieurs, rien.
- **Les niveaux** se lisent comme deux colonnes : la connaître (``KNOWS`` et au-dessus) et s'en servir — sur un accord
  (``ASK`` : une carte) ou seule (``ALONE``). Ce qui reste, redit comme un niveau.

Une propriétaire (une opératrice) n'est désignée par le moteur que par « toi » : son nom (``personne:<clé>``) la
désigne aussi dans une ligne (``as_seen``), comme pour un agenda.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from mika.contracts import identity as identity_c
from mika.contracts.vault import RIGHTS_SORT, VaultRule, category_resource, entry_resource
from mika.kernel.frame import Audience
from mika.ports.vault import ALONE, ASK, INVISIBLE, KNOWS, LEVEL_RANK, Category, Entry, effective_level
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
from mika.vocab.privacy import ChannelTrust
from mika.vocab.rights import Rights, decided_by

#: comment une entrée sert ici : à son propriétaire, ou par un partage (son niveau : ``utiliser``, ``modifier``)
OWNED = "proprietaire"
#: elle travaille seule : personne n'écoute (une app de la Forge qui tourne seule, lot C)
WORKING = Audience(persons=(), channel="internal", public=False, trust=ChannelTrust.INTERNAL.value, owner=True)
#: un niveau, en deux colonnes : la connaître, et s'en servir (``vocab.access.POLICIES``)
COLUMNS = {INVISIBLE: (False, NO), KNOWS: (True, NO), ASK: (True, CARD), ALONE: (True, ALONE)}


def person_in_front(audience: Any, kind: str) -> str:
    """La clé de qui est en face, reconnu, en tête-à-tête (une de ses propriétaires aussi) ; vide sinon — une
    inconnue, un salon, elle seule."""
    person = getattr(audience, "person", "") or ""
    return person if person and situation(audience, kind) in (ACCOUNT, AT_OWNER) else ""


def has_account(frame: Any, person: str) -> bool:
    """Cette personne (sa clé) a-t-elle un compte — une de ses adresses authentifiée (un compte, une session) ? Une
    entrée ne passe qu'entre personnes qui ont un compte (ADR 0329) : sans lui, rien ne s'ouvre à sa session."""
    if frame is None or not person:
        return False
    handles = tuple(frame.get(identity_c.HANDLES(person)) or ()) or (person,)
    return any(getattr(frame.get(identity_c.IDENTITY(h)), "authenticated", False) for h in handles)


def reach(store: Any, entry: Entry, person: str) -> str:
    """Par où cette entrée sert à cette personne (sa clé) : ``OWNED``, le niveau de son partage, ou vide (elle
    n'existe pas pour elle)."""
    if not person:
        return ""
    if entry.owner == person:
        return OWNED
    return str(store.shared_level(entry.id, person) or "")


def table_of(rights: Rights, entry: Entry, category: Category | None) -> Table[VaultRule]:
    """Le tableau de cette entrée : les lignes réglées de l'entrée, sinon de sa catégorie, chacune au plus le niveau
    rangé ; la ligne par défaut, ce niveau rangé dans la base."""
    tables = rights.sort(RIGHTS_SORT)
    stored = tables.get(entry_resource(entry.id))
    # une entrée réglée à part (son niveau à elle) a son tableau à elle : les lignes de sa catégorie ne valent plus pour
    # elle (la maquette de la console, question 6 : sinon une entrée réglée « Le connaît » serait servie seule par une
    # ligne de sa catégorie)
    if stored is None and entry.category and entry.level is None:
        stored = tables.get(category_resource(entry.category))
    default = VaultRule(level=effective_level(entry.level, category.level if category is not None else None))
    # le plafond du propriétaire tient ici, au calcul, et pas seulement à l'enregistrement d'un tableau (ADR 0329) :
    # son niveau baissé (sur l'entrée, sur sa catégorie, en la déplaçant, « Rendre invisible ») ramène chaque ligne
    lines = tuple(capped(line, default.level) for line in stored.lines) if stored is not None else ()
    return Table[VaultRule](lines=lines, default=default)


def capped(line: VaultRule, level: str) -> VaultRule:
    """Une ligne au plus ``level`` (le niveau que son propriétaire a rangé) : au-dessus, ramenée à lui."""
    if LEVEL_RANK.get(line.level, 0) <= LEVEL_RANK.get(level, 0):
        return line
    return line.model_copy(update={"level": level})


def as_seen(lines: Iterable[VaultRule], audience: Any, kind: str) -> tuple[VaultRule, ...]:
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
class VaultAllowance:
    """Ce qu'elle fait d'une entrée ici, une fois les portes passées : son niveau (``LEVELS``), et les lignes qui ont
    décidé (``why``)."""

    level: str
    why: str
    resource: Verdict[Any]
    canal: Verdict[CanalRule]
    canal_key: str
    ceiling: Ceiling

    @property
    def knows(self) -> bool:
        return self.level != INVISIBLE


def level_of(knows: bool, use: str) -> str:
    """Deux colonnes, redites comme un niveau."""
    if not knows:
        return INVISIBLE
    if use == ALONE:
        return ALONE
    return ASK if use in (CARD, OWNER_OK) else KNOWS


def vault_allowance(lines: Iterable[VaultRule], default: VaultRule, audience: Any, kind: str, rights: Rights, *,
                    close: Callable[[str], bool] | None = None) -> VaultAllowance | None:
    """Ce qu'une entrée laisse à qui est en face, à ce moment : sa ligne (le niveau), serrée par celle du canal et par
    le plafond ; à plusieurs ou devant une inconnue, rien. ``None`` hors de toute situation."""
    cap = ceiling(audience, kind)
    where = situation(audience, kind)
    through = canal_verdict(rights.canals or Canals(), audience, kind, close=close)
    got = verdict(tuple(lines), default, audience, kind, close=close)
    if cap is None or through is None or got is None:
        return None
    canal_line, key = through
    knows, use = COLUMNS.get(got.line.level, (False, NO))
    if where not in (ACCOUNT, AT_OWNER, WORK):  # un salon, une inconnue : le coffre n'existe pas
        cap = Ceiling(read=NO, act=NO, keep="rien", steer=cap.steer, files=False, why=cap.why or where or "")
    via = canal_line.line
    sees = knows and via.read != NO and cap.read != NO
    acts = tighten(tighten(use, via.act, POLICY_RANK), cap.act, POLICY_RANK) if sees else NO
    narrowed = (knows and via.read == NO) or POLICY_RANK[via.act] < POLICY_RANK[use]
    capped = (knows and cap.read == NO) or POLICY_RANK[cap.act] < POLICY_RANK[tighten(use, via.act, POLICY_RANK)]
    return VaultAllowance(level_of(sees, acts), decided_by(key, got, canal_line, narrowed, cap, capped), got,
                          canal_line, key, cap)


def level_here(rights: Rights, entry: Entry, category: Category | None, audience: Any, kind: str, *,
               close: Callable[[str], bool] | None = None) -> VaultAllowance | None:
    """Ce que son tableau laisse d'une entrée devant cette audience (sans la première porte : qui l'appelle sait déjà
    qu'elle sert ici). ``None`` hors de toute situation."""
    table = table_of(rights, entry, category)
    return vault_allowance(as_seen(table.lines, audience, kind), table.default, audience, kind, rights, close=close)


def at_work(rights: Rights, entry: Entry, category: Category | None, *,
            close: Callable[[str], bool] | None = None) -> str:
    """Son niveau sur une entrée quand elle travaille seule (une app de la Forge qui tourne sans personne en face) :
    la ligne « elle seule », sinon le niveau rangé ; ``INVISIBLE`` hors de toute situation."""
    got = level_here(rights, entry, category, WORKING, "", close=close)
    return got.level if got is not None else INVISIBLE


@dataclass(frozen=True, slots=True)
class Here:
    """Une entrée qui sert ici : l'entrée, sa catégorie, par où elle sert (``reach``), ce que son tableau laisse."""

    entry: Entry
    category: Category | None
    reach: str
    allowance: VaultAllowance

    @property
    def level(self) -> str:
        return self.allowance.level

    @property
    def owned(self) -> bool:
        return self.reach == OWNED


def here(store: Any, rights: Rights, entry: Entry, category: Category | None, audience: Any, kind: str, *,
         close: Callable[[str], bool] | None = None) -> Here | None:
    """Ce qu'elle fait de cette entrée devant qui est en face ; ``None`` : elle n'existe pas ici (ni à la personne,
    ni partagée avec elle, ou invisible — par son niveau, une ligne, le canal ou le plafond)."""
    if situation(audience, kind) == ROOM:
        return None
    got = reach(store, entry, person_in_front(audience, kind))
    if not got:
        return None
    allowed = level_here(rights, entry, category, audience, kind, close=close)
    if allowed is None or not allowed.knows:
        return None
    return Here(entry, category, got, allowed)


def offered(audience: Any, kind: str, frame: Any) -> bool:
    """Ses outils du coffre servent à qui est reconnu, en tête-à-tête (son coffre, ce qu'on lui partage) — jamais dans
    un salon, jamais une inconnue ; sans ce qu'elle vit (une console qui juge sans lui), personne."""
    return frame is not None and bool(person_in_front(audience, kind))


__all__ = ["COLUMNS", "OWNED", "WORKING", "Here", "VaultAllowance", "as_seen", "at_work", "capped", "has_account",
           "here", "level_here", "level_of", "offered", "person_in_front", "reach", "table_of", "vault_allowance"]
