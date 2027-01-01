"""Ce qu'``others`` met dans le prompt : ce qu'elle perçoit de l'état de la personne à qui elle répond (la section
``their_state``), en privé — ce qui tranche ces derniers temps avec son ton habituel, et des réponses réduites à
quelques mots (``curt_run``, sur ses derniers messages : l'enrichisseur ``their_last_words``).

Ce qu'elle a senti de chacun se tient dans ``faculty.py`` (le fait ``others.mind``) ; ce module le lit.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import others as c
from mika.contracts import transcript as transcript_c
from mika.faculties.others.faculty import OTHERS, OthersState, heard_of, hearsay_open, params
from mika.faculties.others.initiative import capitalized
from mika.kernel.clock import MINUTE
from mika.kernel.faculty import Zone
from mika.kernel.frame import Frame
from mika.kernel.language import quoted
from mika.kernel.prompt import SectionBody, cited
from mika.vocab.episodes import CONVERSATIONAL, Kind
from mika.vocab.people import is_identifiable
from mika.vocab.phrasebook import phrase

#: les messages de la personne relus pour sentir qu'elle ne répond plus que par quelques mots
CURT_RUN = 3
#: … dans cette conversation (au-delà, une autre conversation a commencé)
CURT_SPAN_US = 30 * MINUTE


@OTHERS.enricher("their_last_words", episodes=[Kind.REPLY], deadline_ms=300)
async def _their_last_words(s: OthersState, frame: Frame, ports: Any) -> tuple[str, ...] | None:
    """Ses derniers messages dans cette conversation (de la même adresse, au même endroit), du plus ancien au plus
    récent, jusqu'au message auquel elle répond."""
    store, ep = ports.get("store"), frame.episode
    reply_to = ep.attrs.get("reply_to") if ep is not None else None
    if store is None or ep is None or not ep.target or reply_to is None:
        return None
    room = ep.attrs.get("room")
    t = transcript_c.thread_table()
    rows = store.query_mind(select(t.c.text).where(
        t.c.person == ep.target, t.c.role == "user", t.c.id <= reply_to, t.c.at >= frame.now - CURT_SPAN_US,
        t.c.room == room if room else t.c.room.is_(None)).order_by(t.c.id.desc()).limit(CURT_RUN))
    return tuple(str(r[0] or "") for r in reversed(rows))


def curt_run(words: tuple[str, ...]) -> bool:
    """Elle répond à peine, dans la conversation en cours : ses ``CURT_RUN`` derniers messages (l'enrichisseur
    ``their_last_words``), tous brefs (``c.few_words`` : « ouais », « bof », « je sais pas ») — elle ne dit plus
    grand-chose. Un bonjour ou une question parmi eux suffit à dire le contraire. L'échange passé d'où naît une pensée
    a sa propre fenêtre sur la même règle (``attention/watch.py::mostly_curt``)."""
    return len(words) >= CURT_RUN and all(c.few_words(w) for w in words[-CURT_RUN:])


@OTHERS.enricher("sent_question", episodes=[Kind.REPLY], deadline_ms=300,
                 reads=[identity_c.PERSON, identity_c.THREAD])
async def _sent_question(s: OthersState, frame: Frame, ports: Any) -> tuple[str, str] | None:
    """Une seule parole, au reçu confirmé, sur le fil privé que cet épisode peut relire."""
    ep, aud, store = frame.episode, frame.audience, ports.get("store")
    if (not s.awaiting or not ep or not ep.target or not store or not aud or not aud.private_ok
            or aud.room or ep.attrs.get("room") or ep.attrs.get("strand") or ep.attrs.get("mode")):
        return None
    invite = s.awaiting.get(frame.get(identity_c.PERSON(ep.target)))
    if not invite or not invite.asked or not invite.turn or invite.turn != ep.attrs.get("reply_to"):
        return None
    t = transcript_c.thread_table()
    rows = store.query_mind(select(t.c.text).where(
        *transcript_c.thread_where(t, handles=identity_c.thread_handles(frame, ep.target)),
        t.c.id == invite.seq, t.c.role == "assistant", t.c.kind == Kind.INITIATIVE,
        t.c.mode.is_(None), t.c.restricted.is_not(True)))
    if not rows or not rows[0][0]:
        return None
    return invite.mark, str(rows[0][0])


@OTHERS.section("reply_link", zone=Zone.VOLATILE, episodes=[Kind.REPLY], trim_rank=39,
                title=phrase("others.answer.title"))
def _reply_link(s: OthersState, frame: Frame, enrich: Any) -> SectionBody | None:
    sent = enrich.get("sent_question")
    if not sent:
        return None
    mark, text = sent
    return SectionBody(phrase("others.answer.review") + "\n" + cited(text, 600), provenance=(mark,))


@OTHERS.section("heard_of", zone=Zone.VOLATILE, episodes=[Kind.REPLY], trim_rank=39,
                title=phrase("others.heard.title"),
                reads=[identity_c.PERSON, identity_c.IDENTITY, memory_c.HEARD_OF])
def _heard_of(s: OthersState, frame: Frame, enrich: Any) -> SectionBody | None:
    """La personne lui écrit alors qu'elle avait envie d'avoir de ses nouvelles (un tiers lui avait appris quelque
    chose de dur, ADR 0362) : un fait, en privé, sans raison ni conduite — jamais dans une initiative ni un salon."""
    ep, aud = frame.episode, frame.audience
    if ep is None or not ep.target or not is_identifiable(ep.target) or aud is None or not aud.private_ok \
            or aud.room or ep.attrs.get("room"):
        return None
    person = frame.get(identity_c.PERSON(ep.target))
    if hearsay_open(s, heard_of(frame.get, person), params(frame.env.params_of("others", frame.root))) is None:
        return None
    name = frame.get(identity_c.IDENTITY(person)).name
    return SectionBody(phrase("others.heard.line", who=quoted(name) if name else phrase("others.state.someone")))


@OTHERS.section("their_state", zone=Zone.VOLATILE, episodes=CONVERSATIONAL, trim_rank=40,
                title=phrase("others.state.title"), reads=[identity_c.PERSON, identity_c.IDENTITY, c.MIND])
def _their_state(s: OthersState, frame: Frame, enrich: Any) -> SectionBody | None:
    """En privé, ce qui tranche ces derniers temps avec le ton habituel de la personne (ce qu'elle a senti de ses
    messages d'avant), et des réponses réduites à quelques mots. Le message auquel elle répond, c'est le modèle qui le
    lit (ADR 0093). Jamais un nombre."""
    ep, aud = frame.episode, frame.audience
    if ep is None or not ep.target or not is_identifiable(ep.target):
        return None
    p = params(frame.env.params_of("others", frame.root))
    person = frame.get(identity_c.PERSON(ep.target))
    r = frame.get(c.MIND(person))
    lines: list[str] = []
    if aud is not None and aud.private_ok and r.confidence >= 1.0:
        name = frame.get(identity_c.IDENTITY(person)).name
        who = quoted(name) if name else phrase("others.state.someone")
        if r.usual_valence >= p.notable_deviation:
            lines.append(phrase("others.state.usual_light", who=who))
        elif r.usual_valence <= -p.notable_deviation:
            lines.append(phrase("others.state.usual_heavy", who=who))
        if r.deviation <= -p.notable_deviation:
            lines.append(phrase("others.state.darker", who=who))
        elif r.deviation >= p.notable_deviation:
            lines.append(phrase("others.state.lighter", who=capitalized(who)))
        if r.current_arousal - r.usual_arousal >= p.notable_deviation:
            lines.append(phrase("others.state.livelier"))
    if ep.kind == Kind.REPLY and curt_run(enrich.get("their_last_words") or ()):
        # sonde réelle du 2026-10-03 : à « ouais », « bof », « je sais pas », « laisse tomber », de longs messages
        # pleins de questions et d'idées pour se changer les idées
        name = frame.get(identity_c.IDENTITY(person)).name
        lines.append(phrase("others.state.curt", who=quoted(name) if name else phrase("others.state.someone")))
    if not lines:
        return None
    lines.append(phrase("others.state.hint"))
    return SectionBody("\n".join(lines))

