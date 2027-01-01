"""Arbitrage de l'initiative : des preuves cumulées, un déclenchement à taux.

Chaque faculté apporte des preuves (log-odds) pour « tel type d'épisode, vers
telle cible », pour une raison déclarée dans son contrat. Les preuves sont
cumulées par (type, cible) après sélection éventuelle du sujet. Deux raisons
faibles peuvent franchir ensemble un seuil qu'aucune ne franchit seule.
Une preuve « ANY » soutient les cibles de son type qui ne la comptent pas
déjà. Les modulations sont additives ou des vetos : leur ordre
n'a pas d'importance.

Le déclenchement est un processus de Poisson d'intensité
``λ = λ_max(type) · σ(score)`` : le prochain instant est tiré par
amincissement, si bien que le comportement ne dépend pas de la cadence à
laquelle on évalue, et que la gigue vient d'elle-même.

Une ligne **attendue** (un candidat ``awaited`` : quelqu'un a demandé ce
travail et en attend le résultat, ADR 0306) prend le taux des lignes attendues
(``awaited_rate``, de l'ordre de la seconde) au lieu de celui de son type.
"""

from __future__ import annotations

import enum
import math
import random
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from mika.kernel.builtin import RowRecord
from mika.kernel.guards import Guard
from mika.kernel.registry import ArbitrationPolicy
from mika.kernel.state import FrozenDict


class Anyone(enum.StrEnum):
    NONE = "none"  # épisode sans cible (murmure)
    ANY = "any"  # soutient toutes les cibles de ce type


@dataclass(frozen=True, slots=True)
class Candidate:
    kind: str
    target: str
    reason: str
    evidence: float
    args: FrozenDict[str, Any] = field(default_factory=FrozenDict)
    resources: frozenset[str] = frozenset()
    deadline: int | None = None
    guards: tuple[Guard, ...] = ()
    #: quelqu'un attend ce qu'il produira (ADR 0306) : sa ligne part au taux des lignes attendues
    awaited: bool = False
    #: soutiens généraux déjà intégrés à sa preuve, à ne pas additionner une seconde fois
    includes_any: frozenset[str] = frozenset()
    #: un sujet concret peut être la matière d'un motif sans sujet, par exemple une prise de nouvelles
    accompanies: str = ""
    #: Ce sujet peut laisser la place aux seuls soutiens s'ils avaient déjà de quoi partir sans lui.
    optional_subject: bool = False
    #: À force égale, ce qui distingue des propositions du même motif sans accroître leur taux.
    tie_break: tuple[float, ...] = ()


@dataclass(frozen=True, slots=True)
class Comparison:
    """Préférence sans la source, et de quoi la vérifier si elle a changé le choix."""
    baseline: float
    source: tuple[int, int]
    guard: Guard


@dataclass(frozen=True, slots=True)
class Modulation:
    shift: float = 0.0
    veto: str | None = None
    #: Pour départager les sujets de même rang uniquement. Jamais ajouté au score de départ.
    preference: float = 0.0
    comparison: Comparison | None = None


@dataclass(frozen=True, slots=True)
class RowView:
    """Ce qu'un modulateur voit : la ligne cumulée, avant décalages — et sa
    raison la plus forte prise seule, hors soutiens « ANY » (ce qui réveille
    quelqu'un est une raison forte, pas une somme d'envies)."""

    kind: str
    target: str
    evidence: float
    reasons: tuple[str, ...]
    strongest: float = 0.0
    #: quelqu'un attend ce que la ligne produira (ADR 0306) : ce n'est pas une envie à elle
    awaited: bool = False
    #: Le même sujet que recevra l'épisode si cette ligne est retenue.
    subject: str | None = None
    competing: bool = False


@dataclass(frozen=True, slots=True)
class Row:
    kind: str
    target: str
    parts: tuple[tuple[str, str, float], ...]
    shift: float
    vetoes: tuple[tuple[str, str], ...]
    score: float
    hazard: float
    resources: frozenset[str] = frozenset()
    guards: tuple[Guard, ...] = ()
    args: FrozenDict[str, Any] = field(default_factory=FrozenDict)
    deadline: int | None = None
    threshold: float = 0.0
    aging: float = 0.0
    #: décalage par propriétaire de modulateur (triés) ; leur somme est ``shift``
    shifts: tuple[tuple[str, float], ...] = ()
    #: quelqu'un l'attend (ADR 0306) : son taux est ``awaited_rate``
    awaited: bool = False

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.target}"

    @property
    def evidence(self) -> float:
        return sum(p[2] for p in self.parts)

    def record(self) -> RowRecord:
        return RowRecord(
            kind=self.kind, target=self.target, parts=self.parts, shift=round(self.shift, 6),
            vetoes=self.vetoes, score=round(self.score, 6), hazard=self.hazard,
            threshold=round(self.threshold, 6), aging=round(self.aging, 6),
            shifts=tuple((owner, round(v, 6)) for owner, v in self.shifts), awaited=self.awaited,
        )


def rate_of(policy: ArbitrationPolicy, kind: str, awaited: bool = False) -> float:
    """Le taux maximal d'une ligne : celui des lignes attendues (ADR 0306), sinon celui de son type."""
    return policy.awaited_rate if awaited else policy.max_rates.get(kind, 0.0)


def sigmoid(x: float) -> float:
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


def _options(proposals: list[tuple[str, Candidate]], ranks: Mapping[str, int] | None
             ) -> list[list[tuple[str, Candidate]]]:
    """Un choix par sujet de tête avec ses seuls soutiens. Le premier départage les égalités."""
    if ranks is None:
        return [proposals]
    competing = [(source, c) for source, c in proposals if c.args.get("subject") or c.reason in ranks]
    if not competing:
        return [proposals]

    def rank(pair: tuple[str, Candidate]) -> tuple[int, float, tuple[float, ...], str, str, str]:
        owner, c = pair
        return ranks.get(c.reason, 0), c.evidence, c.tie_break, str(c.args.get("subject") or ""), c.reason, owner

    competing.sort(key=rank, reverse=True)
    top = rank(competing[0])[0]
    common = [(source, c) for source, c in proposals if not c.args.get("subject") and c.reason not in ranks]
    options = []
    paired: list[Candidate] = []
    for pair in competing:
        _, chosen = pair
        if rank(pair)[0] != top:
            break
        if any(chosen is c for c in paired):
            continue
        if chosen.args.get("subject"):
            companion = next((c for _, c in competing if chosen.accompanies == c.reason
                              and not c.args.get("subject")), None)
        else:
            companion = next((c for _, c in competing if c.accompanies == chosen.reason
                              and c.args.get("subject")), None)
        if companion:
            paired.append(companion)
        options.append([(owner, c) for owner, c in proposals
                        if c is chosen or c is companion or not (c.args.get("subject") or c.reason in ranks)])
    if common and all(c.optional_subject for _, c in competing):
        options.append(common)
    return options


def pool(
    proposals: Sequence[tuple[str, Candidate]],
    policy: ArbitrationPolicy,
    modulate: Callable[[RowView], Sequence[tuple[str, Modulation]]],
    ages_s: Mapping[str, float] | None = None,
) -> list[Row]:
    """Cumule les preuves en lignes, applique modulations, vieillissement, seuils."""
    ages_s = ages_s or {}
    grouped: dict[tuple[str, str], list[tuple[str, Candidate]]] = defaultdict(list)
    any_parts: dict[str, list[tuple[str, str, float]]] = defaultdict(list)
    for source, c in proposals:
        if c.target == Anyone.ANY:
            any_parts[c.kind].append((source, c.reason, c.evidence))
            continue
        grouped[(c.kind, c.target)].append((source, c))

    rows: list[Row] = []
    support: dict[tuple[str, str], float] = {}
    for (kind, target), offers in sorted(grouped.items()):
        best = baseline = None
        options = _options(offers, policy.focus.get(kind))
        for option in options:
            added = []
            ps = [(source, c.reason, c.evidence) for source, c in option]
            if target != Anyone.NONE and kind in any_parts:
                included = {reason for _, c in option for reason in c.includes_any}
                added = [part for part in any_parts[kind] if part[1] not in included or part[2] < 0]
                ps.extend(added)
            # Après les soutiens ANY : une envie sans cible peut emprunter les gardes d'une adresse présente.
            # Sans motif, la sigmoïde donnerait encore une chance de partir à une garde seule.
            carriers = policy.carriers.get(kind)
            if carriers and all(reason in carriers for _, reason, _ in ps):
                continue
            cands = [c for _, c in option]
            evidence = sum(p[2] for p in ps)
            strongest = max((c.evidence for c in cands), default=0.0)
            awaited = any(c.awaited for c in cands)
            # Un épisode porte sur un seul sujet. Le modulateur et l'appel doivent voir le même.
            subjects = [c for c in cands if c.args.get("subject")]
            chosen = max(subjects, key=lambda c: (c.evidence, str(c.args["subject"]))) if subjects else None
            view = RowView(kind, target, evidence, tuple(sorted({p[1] for p in ps})), strongest, awaited,
                           str(chosen.args["subject"]) if chosen else None, len(options) > 1)
            effects = modulate(view)
            # Une seule ligne au tirage, même quand plusieurs sujets auraient pu l'occuper.
            # Un veto ne doit pas servir de détour vers un sujet de rang inférieur.
            fit = evidence + sum(m.preference for _, m in effects)
            if len(options) > 1:
                plain = evidence + sum(m.comparison.baseline if m.comparison else m.preference for _, m in effects)
                if baseline is None or plain > baseline[0]:
                    baseline = (plain, view, effects)
            if best is None or fit > best[0]:
                best = (fit, ps, cands, chosen, view, effects, added)
        if best is None:
            continue
        _, ps, cands, chosen, view, effects, added = best
        evidence, awaited = view.evidence, view.awaited
        support[kind, target] = sum(part[2] for part in added)
        shift = 0.0
        by_owner: dict[str, float] = {}
        vetoes: list[tuple[str, str]] = []
        for source, m in effects:
            shift += m.shift
            if m.shift:
                by_owner[source] = by_owner.get(source, 0.0) + m.shift
            if m.veto:
                vetoes.append((source, m.veto))
        key = f"{kind}:{target}"
        aging = policy.aging_per_hour.get(kind, 0.0) * ages_s.get(key, 0.0) / 3600.0
        threshold = policy.thresholds.get(kind, 0.0)
        score = evidence + shift + aging - threshold
        rate = rate_of(policy, kind, awaited)
        hazard = 0.0 if vetoes else rate * sigmoid(score)
        resources: frozenset[str] = frozenset().union(*(c.resources for c in cands)) if cands else frozenset()
        guards = tuple(g for c in cands for g in c.guards)
        args: dict[str, Any] = {}
        for c in cands:
            if c is chosen or not c.args.get("subject"):
                args.update(c.args.to_dict())
        # La réserve qui a fait céder l'ancien premier compte aussi. À choix identique,
        # aucune attribution ni dépendance envers les autres sujets.
        if baseline and baseline[1].subject != view.subject:
            changes = {m.comparison.source: m.comparison.guard
                       for group, direction in ((effects, 1), (baseline[2], -1)) for _, m in group
                       if m.comparison and direction * (m.preference - m.comparison.baseline) > 0}
            if changes:
                guards += tuple(dict.fromkeys(changes.values()))
                args["choice_sources"] = tuple(changes)
        deadlines = [c.deadline for c in cands if c.deadline is not None]
        rows.append(
            Row(kind, target, tuple(sorted(ps)), shift, tuple(sorted(vetoes)), score, hazard,
                resources, guards, FrozenDict(args), min(deadlines) if deadlines else None,
                threshold=threshold, aging=aging, shifts=tuple(sorted(by_owner.items())), awaited=awaited)
        )
    rows = _share_any(rows, support, policy)
    rows.sort(key=lambda r: (-r.hazard, r.key))
    return rows


def _share_any(rows: list[Row], any_evidence: Mapping[tuple[str, str], float], policy: ArbitrationPolicy) -> list[Row]:
    """Une envie « ANY » (parler à quelqu'un, n'importe qui) est **une** envie,
    pas une par présent : sans cela, huit personnes connectées multipliaient
    par huit son taux d'initiative. Ce qu'elle ajoute à l'intensité est donc
    partagé entre les lignes de son type : au total, pas plus que ce qu'elle
    ajoute à la ligne qu'elle soulève le plus — chacune en garde une part au
    prorata de ce qu'elle lui ajoutait (le choix de la cible reste au prorata).
    Une envie négative (une retenue) freine chaque ligne, elle n'a pas à être
    partagée."""
    extra: dict[int, float] = {}
    own: dict[int, float] = {}
    for i, r in enumerate(rows):
        ev = any_evidence.get((r.kind, r.target), 0.0)
        if r.target == Anyone.NONE or not ev or r.vetoes or r.hazard <= 0.0:
            continue
        base = rate_of(policy, r.kind, r.awaited) * sigmoid(r.score - ev)
        if r.hazard > base:
            own[i], extra[i] = base, r.hazard - base
    by_kind: dict[str, list[int]] = defaultdict(list)
    for i in extra:
        by_kind[rows[i].kind].append(i)
    out = list(rows)
    for idx in by_kind.values():
        total, most = sum(extra[i] for i in idx), max(extra[i] for i in idx)
        if total <= most:
            continue
        factor = most / total
        for i in idx:
            out[i] = replace(rows[i], hazard=own[i] + extra[i] * factor)
    return out


def local_bound(rows: Sequence[Row], headroom: float = 2.0) -> float:
    """Une borne de l'intensité totale valable jusqu'à la prochaine
    réévaluation : ``headroom`` fois l'intensité actuelle. L'intensité ne
    change qu'avec un événement (réévaluation immédiate) ou avec le temps
    (réévaluation périodique) ; entre deux, la marge couvre sa dérive."""
    return headroom * sum(r.hazard for r in rows)


def next_arrival_us(rng: random.Random, bound_per_s: float) -> int | None:
    if bound_per_s <= 0:
        return None
    return max(1, round(rng.expovariate(bound_per_s) * 1_000_000))


def thin(rows: Sequence[Row], bound_per_s: float, rng: random.Random) -> tuple[Row | None, float]:
    """Accepte l'occurrence avec la probabilité Σλ/borne, puis choisit une ligne
    proportionnellement à son intensité. Rend (ligne ou None, tirage)."""
    total = sum(r.hazard for r in rows)
    u = rng.random()
    if bound_per_s <= 0 or u * bound_per_s >= total:
        return None, u
    pick = rng.random() * total
    acc = 0.0
    for r in rows:
        acc += r.hazard
        if pick < acc:
            return r, u
    return rows[-1], u
