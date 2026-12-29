"""Ce qui la pousse ou la retient, et ce qu’elle choisit de confier en conversation libre (ADR 0416–0417)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from mika.contracts import agency as agency_c
from mika.contracts import attention as attention_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import needs as needs_c
from mika.contracts import self_ as c
from mika.contracts import social as social_c
from mika.faculties.self.faculty import SELF, SelfState
from mika.kernel.arbitration import Modulation, RowView
from mika.kernel.faculty import Zone
from mika.kernel.frame import Audience, Frame
from mika.kernel.language import quoted
from mika.kernel.prompt import Fragment, SectionBody, neutral
from mika.vocab.episodes import Kind
from mika.vocab.people import is_identifiable
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity

_NEEDS = {needs_c.NEED_SOCIAL: needs_c.SOCIAL, social_c.CHAT: needs_c.SOCIAL,
          needs_c.NEED_EXPRESSION: needs_c.EXPRESSION}
_READS = (identity_c.PERSON, identity_c.PRESUMED, identity_c.SPEAKS_AS_OWNER, attention_c.AWAITING, needs_c.MATTER)


@SELF.fact(c.MOTIVATIONS_FOR)
def _active(s: SelfState, cx, person: str) -> tuple[c.MotivationRef, ...]:
    return tuple(v for v in s.inner.motivations if person == s.inner.keeper and v.remaining(cx.now))


def _free(s: SelfState, frame: Frame, target: str, reasons: Sequence[str], subject: str | None,
          audience: Audience) -> set[str]:
    """Les besoins généraux accompagnent aussi les sujets imposés. Seule une conversation libre les suit ici."""
    motives = set(reasons) - agency_c.CARRIERS
    person = s.inner.keeper
    if (subject or not motives or not motives <= _NEEDS.keys() or not person or audience.person != person
            or frame.get(identity_c.PERSON(target)) != person or not frame.get(identity_c.SPEAKS_AS_OWNER(target))
            or frame.get(attention_c.AWAITING(person)).initiatives):
        return set()
    # Une situation peut aussi venir de la suggestion de « needs », sans sujet explicite dans la ligne.
    matter = frame.get(needs_c.MATTER(target))
    if matter is not None and matter.kind == needs_c.MOMENT_MATTER:
        return set()
    return {_NEEDS[reason] for reason in motives}


def _relevant(s: SelfState, frame: Frame, needs: set[str], audience: Audience) -> tuple[c.MotivationRef, ...]:
    if not needs:
        return ()
    person = s.inner.keeper
    resolve, presumed = identity_c.resolvers(frame.get)
    return tuple(v for v in s.inner.motivations if v.motive.need in needs and v.remaining(frame.now)
                 and v.allowed(person, audience, resolve, presumed))


@SELF.modulate(kinds=[Kind.INITIATIVE], reads=[*_READS, identity_c.IDENTITY, identity_c.DISCLOSURE])
def _inclination(s: SelfState, frame: Frame, row: RowView) -> Modulation:
    if not s.inner.motivations or row.awaited or row.evidence <= 0 or not is_identifiable(row.target):
        return Modulation()
    channel = frame.get(identity_c.IDENTITY(row.target)).channel
    rights = frame.get(identity_c.DISCLOSURE((row.target, channel, False)))
    person = frame.get(identity_c.PERSON(row.target))
    audience = Audience(persons=(row.target,), person=person, channel=channel, public=False, private_ok=rights.own_file,
                        level=rights.level, witness_level=rights.witness_level, untied_level=rights.untied_level)
    needs = _free(s, frame, row.target, row.reasons, row.subject, audience)
    wishes = _relevant(s, frame, needs, audience)
    if not wishes:
        return Modulation()
    # Compagnie et expression peuvent venir du même vécu. Un seul élan et une seule réserve pèsent à la fois.
    pull = max(v.motive.pull * v.remaining(frame.now) for v in wishes)
    restraint = max(v.motive.restraint * v.remaining(frame.now) for v in wishes)
    return Modulation(shift=(pull - restraint) * min(1.0, row.evidence))


def _private_initiative(s: SelfState, frame: Frame) -> bool:
    ep, aud = frame.episode, frame.audience
    return bool(ep and ep.kind == Kind.INITIATIVE and ep.target and aud and aud.owner and not aud.public
                and not aud.room and aud.private_ok and aud.person == s.inner.keeper
                and not any(ep.attrs.get(k) for k in ("room", "mode", "strand")))


def _conversation(s: SelfState, frame: Frame) -> set[str]:
    ep = frame.episode
    if not ep or not ep.target or not frame.audience or not _private_initiative(s, frame):
        return set()
    reasons = ep.attrs.get("reasons") or (ep.attrs.get("reason") or "").split(",")
    subject = ep.attrs.get("subject") or (ep.attrs.get("args") or {}).get("subject")
    return _free(s, frame, ep.target, reasons, subject, frame.audience)


@SELF.enricher("motivations", episodes=[Kind.INITIATIVE], deadline_ms=300, reads=_READS)
async def _feelings(s: SelfState, frame: Frame, ports: Mapping[str, Any]) -> tuple[tuple[int, int, str], ...]:
    store = ports.get("store")
    if not s.inner.motivations or store is None or not frame.audience:
        return ()
    wishes = _relevant(s, frame, _conversation(s, frame), frame.audience)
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
async def _opening(s: SelfState, frame: Frame, ports: Mapping[str, Any]) -> tuple[int, str] | None:
    """L'aspiration n'a pas de besoin assigné. Seule l'occasion de converser doit rester libre."""
    audience, store = frame.audience, ports.get("store")
    if not s.inner.aspirations or not audience or store is None or not _conversation(s, frame):
        return None
    resolve, presumed = identity_c.resolvers(frame.get)
    for a in s.inner.aspirations:
        if a.active(frame.now) and a.allowed(s.inner.keeper, audience, resolve, presumed):
            if text := store.content([a.opening]).get(a.opening):
                return a.id, text
    return None


@SELF.section("aspirations", zone=Zone.VOLATILE, episodes=[Kind.INITIATIVE], trim_rank=29,
              title=phrase("self.inner.aim_title"))
def _possibility(s: SelfState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    opening = enrich.get("aspirations")
    if not opening or not _private_initiative(s, frame):
        return None
    revision, words = opening
    if not any(a.id == revision and a.opening and a.active(frame.now) for a in s.inner.aspirations):
        return None
    text = phrase("self.inner.possibility", text=quoted(neutral(words)))
    sources = (memory_c.provenance_of(revision, c.ASPIRATION_PROVENANCE),)
    return SectionBody(text, level=int(Sensitivity.PERSONAL), provenance=sources, fragments=(Fragment(text, sources),))
