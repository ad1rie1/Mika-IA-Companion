"""Ce qui la pousse ou la retient, et ce qu’elle choisit de confier en conversation libre (ADR 0416–0418)."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from mika.contracts import agency as agency_c
from mika.contracts import attention as attention_c
from mika.contracts import goals as goals_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import needs as needs_c
from mika.contracts import self_ as c
from mika.contracts import social as social_c
from mika.faculties.self.company import private_owner
from mika.faculties.self.faculty import SELF, SelfState
from mika.kernel.arbitration import Comparison, Modulation, RowView
from mika.kernel.facts import FactView
from mika.kernel.faculty import Zone
from mika.kernel.frame import Audience, Frame
from mika.kernel.guards import Guard
from mika.kernel.language import quoted
from mika.kernel.prompt import Fragment, SectionBody, neutral
from mika.vocab.episodes import Kind, goal_of
from mika.vocab.people import is_identifiable
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity

_READS = (identity_c.PERSON, identity_c.PRESUMED, identity_c.SPEAKS_AS_OWNER, attention_c.AWAITING,
          needs_c.MATTER, needs_c.TALK_DRIVE)


@SELF.fact(c.MOTIVATIONS_FOR)
def _active(s: SelfState, cx, person: str) -> tuple[c.MotivationRef, ...]:
    return tuple(v for v in s.inner.motivations if person == s.inner.keeper and v.remaining(cx.now))


def _free(s: SelfState, frame: Frame, target: str, reasons: Sequence[str], subject: str | None,
          audience: Audience, *, discoveries: bool = True) -> set[str]:
    """Les besoins libres et ceux déjà inclus dans une découverte personnelle. Aucun sujet imposé."""
    discovery = goals_c.DISCOVERY in reasons
    if (discovery and not discoveries) or not agency_c.voluntary_talk(reasons, subject):
        return set()
    person = s.inner.keeper
    if (not person or audience.person != person
            or frame.get(identity_c.PERSON(target)) != person or not frame.get(identity_c.SPEAKS_AS_OWNER(target))
            or frame.get(attention_c.AWAITING(person)).initiatives):
        return set()
    needs = {agency_c.TALK_NEEDS[r] for r in reasons if r in agency_c.TALK_NEEDS}
    if discovery:
        drive = frame.get(needs_c.TALK_DRIVE)
        if drive.social > 0:
            needs.add(needs_c.SOCIAL)
        if drive.expression > 0:
            needs.add(needs_c.EXPRESSION)
        return needs
    # Une situation peut venir de la suggestion de « needs », sans sujet explicite dans la ligne.
    matter = frame.get(needs_c.MATTER(target))
    return set() if matter is not None and matter.kind == needs_c.MOMENT_MATTER else needs


def _relevant(s: SelfState, frame: Frame, needs: set[str], audience: Audience) -> tuple[c.MotivationRef, ...]:
    if not needs:
        return ()
    person = s.inner.keeper
    resolve, presumed = identity_c.resolvers(frame.get)
    return tuple(v for v in s.inner.motivations if v.motive.need in needs and v.remaining(frame.now)
                 and v.allowed(person, audience, resolve, presumed))


def _audience(s: SelfState, get: Callable, target: str) -> Audience | None:
    person = get(identity_c.PERSON(target))
    if not person or person != s.inner.keeper or not get(identity_c.SPEAKS_AS_OWNER(target)):
        return None
    channel = get(identity_c.IDENTITY(target)).channel
    rights = get(identity_c.DISCLOSURE((target, channel, False)))
    if not rights.own_file or rights.level < Sensitivity.PERSONAL:
        return None
    return Audience(persons=(target,), person=person, channel=channel, public=False, private_ok=True,
                    level=rights.level, witness_level=rights.witness_level, untied_level=rights.untied_level)


def _balance(wishes: Sequence[c.MotivationRef], now: int, *influences: float) -> float:
    pull = max([0.0, *influences, *(v.motive.pull * v.remaining(now) for v in wishes)])
    restraint = max([0.0, *(-v for v in influences), *(v.motive.restraint * v.remaining(now) for v in wishes)])
    return pull - restraint


@SELF.fact(c.PREFERENCES, reads=[identity_c.PERSON, identity_c.PRESUMED, identity_c.SPEAKS_AS_OWNER,
                                identity_c.IDENTITY, identity_c.DISCLOSURE, attention_c.AWAITING])
def _preferences(s: SelfState, cx, target: str) -> tuple[tuple[str, float], ...]:
    """La suggestion ne dépend pas encore du sujet retenu. Les mêmes droits que pour l'initiative s'appliquent."""
    if not s.inner.motivations or not is_identifiable(target):
        return ()
    aud = _audience(s, cx.facts.get, target)
    if not aud or cx.facts.get(attention_c.AWAITING(aud.person)).initiatives:
        return ()
    resolve, presumed = identity_c.resolvers(cx.facts.get)
    return tuple((v.motive.need, _balance((v,), cx.now)) for v in s.inner.motivations
                 if v.remaining(cx.now) and v.allowed(s.inner.keeper, aud, resolve, presumed))


@dataclass(frozen=True, slots=True)
class _StillCompared:
    target: str
    seq: int

    def __call__(self, view: FactView) -> bool:
        # Ce fait varie aussi avec les buts et la mémoire. L'empreinte globale des liens
        # raterait une correction et retiendrait à tort un changement chez une autre personne.
        current = view.get(social_c.COMPARISON(self.target))
        return current is not None and current.seq == self.seq


@SELF.modulate(kinds=[Kind.INITIATIVE],
               reads=[*_READS, identity_c.IDENTITY, identity_c.DISCLOSURE, memory_c.TRIED, memory_c.PACE_FOR,
                      social_c.COMPARISON])
def _inclination(s: SelfState, frame: Frame, row: RowView) -> Modulation:
    """Un seul arbitrage du vécu, même si un souvenir a nourri plusieurs envies et un essai."""
    inner = s.inner
    if (row.awaited or not is_identifiable(row.target)
            or (agency_c.OWED | agency_c.INFORMS).intersection(row.reasons)):
        return Modulation()
    # La demande de l'interlocuteur n'ouvre aucun accès au récit intime de Mika.
    voluntary = agency_c.spontaneous(row.reasons, row.subject)
    asked = frame.get(memory_c.PACE_FOR(row.target)) if voluntary else None
    if asked and asked.pace.pause:
        return Modulation(veto=agency_c.QUIET_REQUESTED)
    if row.evidence <= 0:
        return Modulation()
    pace = asked.shift_at(frame.now) if asked else 0.0
    scale = min(1.0, row.evidence)
    if agency_c.GREETS.intersection(row.reasons):
        return Modulation(shift=pace * scale)
    audience = _audience(s, frame.get, row.target) if inner.trials or inner.motivations else None
    person = inner.keeper
    trial = 0.0
    if audience and inner.trials and not frame.get(attention_c.AWAITING(person)).initiatives:
        matched = frame.get(memory_c.TRIED((person, tuple(row.reasons), row.subject)))
        resolve, presumed = identity_c.resolvers(frame.get)
        # Un essai récent, même neutre, remplace le précédent sur le même sujet.
        trial = next((t.shift for t in inner.trials if t.id in matched and t.allowed(person, audience, resolve, presumed)), 0.0)
    needs = _free(s, frame, row.target, row.reasons, row.subject, audience) if audience and inner.motivations else set()
    wishes = _relevant(s, frame, needs, audience) if audience else ()
    # Pour le sujet, seule compte l'envie correspondant à sa matière. Pour le moment, toutes les
    # envies présentes ont voix au chapitre. Les deux calculs ne s'additionnent jamais.
    related = wishes
    if wishes:
        if goals_c.DISCOVERY in row.reasons:
            need = needs_c.EXPRESSION
        else:
            matter = frame.get(needs_c.MATTER(row.target))
            need = matter.need if matter and matter.need else needs_c.SOCIAL
        related = tuple(v for v in wishes if v.motive.need == need)
    shift = _balance(wishes, frame.now, trial, pace) * scale
    preference = _balance(related, frame.now, trial) * scale
    if row.competing and agency_c.voluntary_talk(row.reasons, row.subject):
        key = social_c.COMPARISON(row.target)
        if reading := frame.get(key):
            topic = goal_of(row.subject) or 0
            reaction, value = next(((r, v) for g, r, v in reading.links if g == topic), (0, 0.0))
            # Une même réaction peut nourrir un essai, un souhait et leur complicité.
            # L'élan et la réserve les plus forts restent seuls de chaque côté.
            revised = _balance(related, frame.now, trial, value) * scale
            if revised != preference:
                guard = Guard("sujets et histoire encore actuels", predicate=_StillCompared(row.target, reading.seq))
                proof = Comparison(preference, (reading.seq, reaction), guard)
                return Modulation(shift=shift, preference=revised, comparison=proof)
    return Modulation(shift=shift, preference=preference)


def _private_initiative(s: SelfState, frame: Frame) -> bool:
    return bool(frame.episode and frame.episode.kind == Kind.INITIATIVE and private_owner(frame, s.inner.keeper))


def _conversation(s: SelfState, frame: Frame, *, discoveries: bool = False) -> set[str]:
    ep = frame.episode
    if not ep or not ep.target or not frame.audience or not _private_initiative(s, frame):
        return set()
    reasons, subject = agency_c.reasons_and_subject(ep.attrs)
    return _free(s, frame, ep.target, reasons, subject, frame.audience, discoveries=discoveries)


@SELF.enricher("motivations", episodes=[Kind.INITIATIVE], deadline_ms=300, reads=_READS)
async def _feelings(s: SelfState, frame: Frame, ports: Mapping[str, Any]) -> tuple[tuple[int, int, str], ...]:
    store = ports.get("store")
    if not s.inner.motivations or store is None or not frame.audience:
        return ()
    wishes = _relevant(s, frame, _conversation(s, frame, discoveries=True), frame.audience)
    if not wishes:
        return ()
    texts = store.content([v.ref for v in wishes])
    if not all(texts.get(v.ref) for v in wishes):
        return ()
    return tuple((v.id, v.at, texts[v.ref]) for v in wishes)


@SELF.section("motivations", zone=Zone.VOLATILE, episodes=[Kind.INITIATIVE], trim_rank=28,
              title=phrase("self.inner.wish_title"))
def _choice(s: SelfState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    feelings = enrich.get("motivations")
    if not feelings or not _private_initiative(s, frame):
        return None
    # Si elle hésite, que le budget ne garde pas seulement ce qui la pousse.
    lines = [phrase("self.inner.wish_line", age=memory_c.age_words(at, frame.now), text=quoted(neutral(text)))
             for _, at, text in feelings]
    text = "\n".join([*lines, phrase("self.inner.wish_choice")])
    sources = tuple(memory_c.provenance_of(i, c.MOTIVATION_PROVENANCE) for i, _, _ in feelings)
    return SectionBody(text, level=int(Sensitivity.PERSONAL), provenance=sources, fragments=(Fragment(text, sources),))


@SELF.enricher("aspirations", episodes=[Kind.INITIATIVE], deadline_ms=300, reads=_READS)
async def _opening(s: SelfState, frame: Frame, ports: Mapping[str, Any]) -> tuple[tuple[int, str], ...]:
    """La voix peut comparer toutes les ouvertures admissibles, sans lire les travaux privés."""
    audience, store = frame.audience, ports.get("store")
    if not s.inner.aspirations or not audience or store is None or not _conversation(s, frame):
        return ()
    resolve, presumed = identity_c.resolvers(frame.get)
    last_in = frame.get(attention_c.AWAITING(s.inner.keeper)).last_in
    available = [a for a in s.inner.aspirations if a.active(frame.now)
                 and a.can_offer(last_in)
                 and a.allowed(s.inner.keeper, audience, resolve, presumed)]
    texts = store.content([a.opening for a in available]) if available else {}
    return tuple((a.id, texts[a.opening]) for a in sorted(available, key=lambda a: a.id) if texts.get(a.opening))


@SELF.section("aspirations", zone=Zone.VOLATILE, episodes=[Kind.INITIATIVE], trim_rank=29,
              title=phrase("self.inner.aim_title"))
def _possibility(s: SelfState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    opening = enrich.get("aspirations")
    if not opening or not _private_initiative(s, frame):
        return None
    active = {a.id for a in s.inner.aspirations if a.opening and a.active(frame.now)}
    parts = tuple(Fragment(phrase("self.inner.possibility", text=quoted(neutral(words))),
                           (memory_c.provenance_of(revision, c.ASPIRATION_PROVENANCE),))
                  for revision, words in opening if revision in active)
    if not parts:
        return None
    return SectionBody("\n".join(f.text for f in parts), level=int(Sensitivity.PERSONAL),
                       provenance=tuple(f.provenance[0] for f in parts), fragments=parts)
