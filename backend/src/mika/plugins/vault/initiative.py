"""Ce qu'elle a à faire passer (ADR 0329, sa décision du 2026-12-02) : une entrée que son propriétaire a accepté de
confier à quelqu'un qui ne l'avait pas — une carte de 24 h, ou un partage durable. Elle écrit elle-même à cette
personne.

- **Une initiative due** (``contracts.vault.CARD_REASON``, classée dans ``agency.OWED``) : ce qu'on lui a demandé de
  faire, accordé ; l'arbitre la juge comme les autres. Elle part vers l'adresse où la personne est maintenant
  (connectée, sinon joignable), sinon sa clé.
- **Sa parole emporte la carte** : le candidat apporte la note ``vault`` (``attach``, que l'énoncé prend s'il est dit,
  ``runtime/pipeline.py``) ; ce plugin ne lui fait dire aucun texte — elle le compose, d'après la consigne (``brief``)
  et la section « CE QUE TU AS À FAIRE PASSER » (le nom de l'entrée, de la part de qui, jusqu'à quand). Dite
  (``Pass.told``), plus rien à faire.
- **Une carte échue avant qu'elle ait parlé** : l'initiative tombe (plus proposée ; une initiative en route est
  supplantée par sa garde). Un partage durable n'échoit pas : au-delà de ``TOO_LATE``, elle ne le dit plus.

Rien ici ne porte une valeur : un nom d'entrée (un contenu, que l'oubli atteint), une personne, une échéance.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from mika.contracts import identity as identity_c
from mika.contracts import presence as presence_c
from mika.contracts import vault as vault_c
from mika.kernel.arbitration import Candidate
from mika.kernel.clock import DAY, HOUR
from mika.kernel.faculty import Zone
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard, floor
from mika.kernel.prompt import SectionBody
from mika.kernel.state import FrozenDict
from mika.plugins.vault import VAULT, Pass, VaultState
from mika.ports.preprocess import inert
from mika.vocab.episodes import Kind
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity

#: ce que pèse l'initiative (comme dire ce qu'un service a rendu après un accord)
EVIDENCE = 12.0
#: un partage durable qu'elle n'a pas dit au-delà de ce délai ne se dit plus (une carte, elle, échoit)
TOO_LATE = DAY
#: au plus tant d'entrées dans la section
SHOWN_MAX = 3
SECTION = "vault_cards"


def _name(frame: Frame, person: str) -> str:
    view = frame.get(identity_c.IDENTITY(person)) if person else None
    return str(getattr(view, "name", "") or person)


def _due(p: Pass, now: int) -> bool:
    """Une entrée qu'elle doit encore faire passer : accordée, pas dite, la carte encore valable (un partage : pas
    trop tard)."""
    if not p.owed or p.told:
        return False
    return p.expires > now if p.card else now - p.at <= TOO_LATE


def _address(frame: Frame, p: Pass) -> str:
    """Où l'écrire : là où la personne est maintenant (connectée, sinon joignable), sinon sa clé."""
    handles = frame.get(identity_c.HANDLES(p.person)) or (p.person,)
    return identity_c.reach_now(frame, p.person, handles=handles) or p.person


def _still(key: int, expires: int) -> Guard:
    """L'épisode ne vaut que tant que ce n'est pas dit, et que la carte vaut (échue : l'initiative tombe)."""
    def check(view: Any, k: int = key, until: int = expires) -> bool:
        return view.get(vault_c.UNTOLD(k)) is True and (not until or view.now < until)

    return Guard("coffre, carte due", predicate=check)


@VAULT.propose(kinds=[Kind.INITIATIVE], reasons={vault_c.CARD_REASON: (0.0, 17.0)},
               reads=[vault_c.UNTOLD, identity_c.HANDLES, identity_c.REACHABLE, presence_c.PRESENT,
                      identity_c.IDENTITY])
def _owed(s: VaultState, frame: Frame) -> list[Candidate]:
    out = []
    for p in sorted(s.passes.values(), key=lambda p: (p.at, p.key)):
        if not _due(p, frame.now):
            continue
        address = _address(frame, p)
        brief = phrase("vault.brief.card", owner=_name(frame, p.owner))
        out.append(Candidate(
            Kind.INITIATIVE, address, vault_c.CARD_REASON, EVIDENCE, resources=frozenset({floor(address)}),
            guards=(_still(p.key, p.expires if p.card else 0),),
            args=FrozenDict({"brief:vault": brief, "subject": f"coffre:{p.key}",
                             "attach": (vault_c.note_ref(vault_c.NOTE_PASS, p.key),)})))
    return out


def _for_them(s: VaultState, frame: Frame) -> list[Pass]:
    """Ce qu'elle doit faire passer à la personne de cet épisode."""
    ep = frame.episode
    if ep is None or not ep.target:
        return []
    person = frame.get(identity_c.PERSON(ep.target)) or ep.target
    return [p for p in sorted(s.passes.values(), key=lambda p: p.at)
            if p.person == person and _due(p, frame.now)][-SHOWN_MAX:]


@VAULT.enricher(SECTION, episodes=[Kind.INITIATIVE], deadline_ms=300)
async def _names(s: VaultState, frame: Frame, ports: Mapping[str, Any]) -> dict[str, str] | None:
    store = ports.get("store")
    refs = [p.name_ref for p in _for_them(s, frame) if p.name_ref]
    return store.content(refs) if store is not None and refs else None


@VAULT.section(SECTION, zone=Zone.VOLATILE, episodes=[Kind.INITIATIVE], trim_rank=5,
               title=phrase("vault.section.title"), reads=[identity_c.PERSON, identity_c.IDENTITY])
def _section(s: VaultState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    """Ce qu'elle a à faire passer à la personne à qui elle écrit : le nom de l'entrée (un contenu : oublié, rien), de
    la part de qui, jusqu'à quand. Jamais une valeur : elle n'en a aucune."""
    names = enrich.get(SECTION) or {}
    lines = []
    for p in _for_them(s, frame):
        name = names.get(p.name_ref) if p.name_ref else None
        if not name:
            continue
        hours = max(1, -(-(p.expires - frame.now) // HOUR))
        until = phrase("vault.section.until", hours=hours) if p.card else phrase("vault.section.shared")
        lines.append("- " + phrase("vault.section.line", name=inert(name, 120), owner=_name(frame, p.owner),
                                   until=until))
    if not lines:
        return None
    return SectionBody(phrase("vault.section.head") + "\n" + "\n".join(lines), level=int(Sensitivity.PERSONAL),
                       witness=True)


__all__ = ["EVIDENCE", "SECTION", "TOO_LATE"]
