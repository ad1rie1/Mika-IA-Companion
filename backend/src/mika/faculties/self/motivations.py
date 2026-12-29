"""Ce qui lui donne envie de converser et ce qui la retient, dans une relation (ADR 0416)."""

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


def _relevant(s: SelfState, frame: Frame, target: str, reasons: Sequence[str], subject: str | None,
              audience: Audience) -> tuple[c.MotivationRef, ...]:
    """Les besoins généraux accompagnent aussi les sujets imposés. Seule une conversation libre les suit ici."""
    motives = set(reasons) - agency_c.CARRIERS
    person = s.inner.keeper
    if (subject or not motives or not motives <= _NEEDS.keys() or not person or audience.person != person
            or frame.get(identity_c.PERSON(target)) != person or not frame.get(identity_c.SPEAKS_AS_OWNER(target))
            or frame.get(attention_c.AWAITING(person)).initiatives):
        return ()
    # Une situation peut aussi venir de la suggestion de « needs », sans sujet explicite dans la ligne.
    matter = frame.get(needs_c.MATTER(target))
    if matter is not None and matter.kind == needs_c.MOMENT_MATTER:
        return ()
    needs = {_NEEDS[reason] for reason in motives}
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
    wishes = _relevant(s, frame, row.target, row.reasons, row.subject, audience)
    if not wishes:
        return Modulation()
    # Compagnie et expression peuvent venir du même vécu. Un seul élan et une seule réserve pèsent à la fois.
    pull = max(v.motive.pull * v.remaining(frame.now) for v in wishes)
    restraint = max(v.motive.restraint * v.remaining(frame.now) for v in wishes)
    return Modulation(shift=(pull - restraint) * min(1.0, row.evidence))


@SELF.enricher("motivations", episodes=[Kind.INITIATIVE], deadline_ms=300, reads=_READS)
async def _feelings(s: SelfState, frame: Frame, ports: Mapping[str, Any]) -> tuple[tuple[int, int, str], ...]:
    ep, audience, store = frame.episode, frame.audience, ports.get("store")
    if (not s.inner.motivations or not ep or ep.kind != Kind.INITIATIVE or not ep.target or not audience
            or not audience.owner or store is None or any(ep.attrs.get(k) for k in ("room", "mode", "strand"))):
        return ()
    reasons = ep.attrs.get("reasons") or (ep.attrs.get("reason") or "").split(",")
    wishes = _relevant(s, frame, ep.target, reasons, ep.attrs.get("subject"), audience)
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
    ep, aud = frame.episode, frame.audience
    if (not feelings or not ep or ep.kind != Kind.INITIATIVE or not aud or not aud.owner or aud.public or aud.room
            or not aud.private_ok or aud.person != s.inner.keeper):
        return None
    # Si elle hésite, que le budget ne garde pas seulement ce qui la pousse.
    lines = [phrase("self.inner.wish_line", age=memory_c.age_words(at, frame.now), text=quoted(neutral(text)))
             for _, at, text in feelings]
    text = "\n".join([*lines, phrase("self.inner.wish_choice")])
    sources = tuple(memory_c.provenance_of(i, c.MOTIVATION_PROVENANCE) for i, _, _ in feelings)
    return SectionBody(text, level=int(Sensitivity.PERSONAL), provenance=sources, fragments=(Fragment(text, sources),))
