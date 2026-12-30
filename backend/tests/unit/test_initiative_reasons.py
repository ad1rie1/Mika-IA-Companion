"""Écrire pour une raison, selon les besoins et la matière (ADR 0047, HUM-10) ; ce qu'on ne remet pas à plus tard
(restes de l'ADR 0044), par ses intentions.

- une initiative dit sa raison la plus forte, et au plus une seconde (« et aussi ») — jamais trois consignes côte à
  côte ; ce qui est dû ou prévient ne se tait jamais au profit d'une autre ;
- la force et les envies orientent la matière, et une matière dite ne resert pas ;
- elle ne se ravise pas de tenir parole ni de prévenir (le murmure peut y penser, jamais « pas maintenant ») ;
- prévenir d'un mail important ne subit pas l'allongement de sa période réfractaire par les initiatives restées
  sans réponse, ni de s'être ravisée de lui écrire pour autre chose — la période de base, si.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from mika.app import composition
from mika.contracts import agency as agency_c
from mika.contracts import attention as attention_c
from mika.contracts import email as email_c
from mika.contracts import expression as expression_c
from mika.contracts import goals as goals_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import needs as needs_c
from mika.contracts import rss as rss_c
from mika.contracts import runtime as rt
from mika.contracts import social as social_c
from mika.faculties.agency import brief, crossed_motive, restraint
from mika.faculties.agency.commitments import review
from mika.faculties.expression import murmur
from mika.faculties.needs.faculty import Done, NeedsState, Told
from mika.faculties.needs.matter import _matter_section, matter
from mika.faculties.needs.params import NeedsParams
from mika.kernel.clock import DAY, HOUR, MINUTE, US
from mika.kernel.events import Content, Origin, VoiceProvenance
from mika.kernel.frame import Audience, EpisodeRef, Frame
from mika.kernel.state import FrozenDict
from mika.plugins.rss import RssParams, RssState, Seen, _to_show
from mika.ports.llm import LLMResponse
from mika.sim.clock import run_virtual
from mika.vocab.episodes import Kind
from tests.fixtures.mika import DOC, at_paris, befriend, build, connect

MONDAY_10H = at_paris(2026, 9, 28, 10, 0)


def script(req):
    if req.role in ("extract", "profile", "compact"):
        return LLMResponse("{}")
    return LLMResponse("hmm")


def run(tmp_path, scenario, *, overrides=None, start=MONDAY_10H):
    kernel, clock, llm, _ = build(tmp_path, script, start=start)

    async def main():
        await kernel.start(configure=lambda k: composition.configure(k, DOC, overrides))
        try:
            return await scenario(kernel)
        finally:
            await kernel.stop()

    return run_virtual(clock, main)


def voice():
    return VoiceProvenance(call_id="x", persona_hash="", role="initiative", model="m")


# ── Une raison, au plus deux ──────────────────────────────────────────────


def _brief(frame: Frame, target: str, parts, args) -> str:
    reasons = tuple(sorted({r for _s, r, _e in parts}))
    ep = EpisodeRef("e", Kind.INITIATIVE, target, attrs=FrozenDict({"reasons": reasons, "args": FrozenDict(args)}))
    framed = Frame(frame.root, frame.now, frame.env, frame.audience, ep)
    return brief(framed, SimpleNamespace(selected=SimpleNamespace(parts=tuple(parts))))


def test_when_both_needs_are_present_the_brief_keeps_both(tmp_path):
    async def scenario(kernel):
        await befriend(kernel, "ext_1", social_c.FRIEND)
        parts = [("needs", needs_c.NEED_EXPRESSION, 3.0), ("needs", needs_c.NEED_SOCIAL, 1.0)]
        return _brief(kernel.mind.frame(), "ext_1", parts, {})

    text = run(tmp_path, scenario)
    assert "sa compagnie" in text and "partager quelque chose de toi" in text
    assert "est-ce le bon moment" in text and "[SILENCE]" in text


def test_an_initiative_says_its_strongest_reason_and_at_most_a_second(tmp_path):
    comfort, share = "Tu ne vas pas très bien : tu as envie de lui parler.", "Tu as fini quelque chose : raconte-le."
    remind, mail = "C'est l'heure de son rappel.", "Un mail important vient d'arriver pour elle."

    async def scenario(kernel):
        await befriend(kernel, "ext_1", social_c.FRIEND)
        frame = kernel.mind.frame()
        many = _brief(frame, "ext_1", [("social", social_c.COMFORT, 10.0), ("goals", goals_c.SHARE, 9.0),
                                      ("needs", needs_c.NEED_SOCIAL, 3.0), ("affect", "mood_overflow", 2.0)],
                      {"brief:social": comfort, "brief:goals": share})
        owed = _brief(frame, "ext_1", [("goals", goals_c.REMIND, 12.0), ("email", email_c.MENTION, 8.0),
                                      ("social", social_c.RECONTACT, 10.5)],
                      {"brief:goals": remind, "brief:email": mail, "brief:social": comfort})
        lone = _brief(frame, "ext_1", [("social", social_c.COMFORT, 10.0), ("needs", needs_c.NEED_SOCIAL, 2.0)],
                      {"brief:social": comfort})
        return many, owed, lone

    many, owed, lone = run(tmp_path, scenario)
    assert f"- {comfort}" in many and "- Et aussi : tu as fini" in many  # la plus forte, puis une seconde
    assert "déborde" not in many and "envie de compagnie" not in many  # pas trois consignes côte à côte
    assert remind in owed and "Et aussi : un mail important" in owed  # ce qui est dû ou prévient se dit toujours
    assert "est-ce le bon moment" not in owed
    assert comfort not in owed
    assert comfort in lone and "Et aussi" not in lone  # une envie bien plus faible ne s'ajoute pas


# ── De quoi parler selon ses envies ──────────────────────────────────


async def _her_finished_exploration(kernel):
    title = Content.of("Fouiller un peu du côté du café", level=0)
    await kernel.mind.append([
        goals_c.GOAL_OPENED.draft(kind=goals_c.EXPLORATION, authority=goals_c.SELF, title=title, sensitivity=0,
                                  bundles=("goals", "rss"), source="interest:Le café", origin=goals_c.FROM_INTEREST),
        goals_c.STEP_REPORTED.draft(goal=1, verdict=goals_c.DONE, summary=Content.of("lu", level=0), proven=True,
                                    tools=("rss_read",)),
        goals_c.GOAL_CLOSED.draft(goal=1, status=goals_c.ACHIEVED, kind=goals_c.EXPLORATION, authority=goals_c.SELF,
                                  title=title, sensitivity=0)], emitter="goals", correlation="but", origin=Origin.GENESIS)


async def _believed(kernel, text: str, importance: float, n: int):
    await kernel.mind.append([memory_c.BELIEVED.draft(text=Content.of(text, level=1), about=("ext_1",), sensitivity=1,
                                                      source="ext_1", importance=importance)],
                             emitter="memory", correlation=f"croyance{n}", origin=Origin.GENESIS)


def test_decision_is_read_the_same_way_by_the_brief_memory_and_personal_motivations():
    selection = {"reasons": (goals_c.DISCOVERY, social_c.CHAT), "args": {"subject": "goal:7"}}
    event = {"reason": "discovery,chat", "subject": "goal:7"}
    choice = agency_c.reasons_and_subject(selection)
    assert agency_c.reasons_and_subject(event) == choice
    assert agency_c.voluntary_talk(*choice)
    assert not agency_c.voluntary_talk(choice[0], None)
    assert not agency_c.voluntary_talk((*choice[0], goals_c.REMIND), choice[1])
    assert not agency_c.voluntary_talk((social_c.CHAT,), choice[1])


def test_crossed_messages_only_name_an_unambiguous_reason():
    both = [needs_c.NEED_EXPRESSION, needs_c.NEED_SOCIAL]
    assert crossed_motive(both) is crossed_motive(reversed(both)) is None
    assert crossed_motive([social_c.CHAT, social_c.RECONTACT, *both]) is None
    assert crossed_motive([*both, social_c.CHAT]) == crossed_motive([social_c.CHAT])
    assert crossed_motive([goals_c.DISCOVERY, *both]) == "pour lui raconter une découverte"


def test_an_article_supports_either_drive_once_and_does_not_create_one(monkeypatch):
    p = RssParams()
    monkeypatch.setattr("mika.plugins.rss._address", lambda *_: "ext_1")
    titles = tuple(rss_c.Headline(str(i), "rss", relevance, DAY, "ref")
                   for i, relevance in enumerate((0.2, 0.75, 0.4)))
    seen = FrozenDict({"ext_1": Seen(1, "rss", 0.2, DAY, "ref")})
    state = RssState(thought_of=FrozenDict({h.entry: seen for h in titles}))

    def proposals(social, expression, now=DAY):
        values = {needs_c.TALK_DRIVE: needs_c.TalkDrive(social, expression, 9),
                  identity_c.HANDLES("ext_1"): ("ext_1",), rss_c.FOR_PERSON("ext_1"): titles}
        frame = SimpleNamespace(now=now, root=None, env=SimpleNamespace(params_of=lambda *_: p), get=values.__getitem__)
        return _to_show(state, frame)

    assert not proposals(0, 0) and not proposals(6, 3, DAY + p.fresh_for_us + 1)
    for drives in ((0, 3), (6, 0), (6, 3)):
        candidate, = proposals(*drives)
        assert candidate.reason == rss_c.FOR_FRIEND and candidate.evidence == 0.75 * p.friend_evidence


def test_matter_can_tilt_either_way_with_the_same_memories():
    def chosen(social, expression, strength=0.6):
        told = Told("elle", MONDAY_10H, importance=strength)
        state = NeedsState(told=FrozenDict({"ext_1": (told,)}), done=(Done("moi", MONDAY_10H, importance=0.6),))
        return matter(state, "ext_1", MONDAY_10H, NeedsParams(), (), (), (),
                      drive=needs_c.TalkDrive(social, expression, 9)).ref

    assert chosen(5, 1) == "elle"
    assert chosen(1, 3) == "moi"
    assert chosen(5, 1, 0.1) == "moi"
    assert chosen(2, 3, 0.95) == "elle"


def test_an_important_interview_outweighs_an_ordinary_finished_thing(tmp_path):
    async def scenario(kernel):
        await befriend(kernel, "ext_1", social_c.FRIEND)
        await _her_finished_exploration(kernel)
        mine = kernel.mind.frame().get(needs_c.MATTER("ext_1"))
        await kernel.mind.append([memory_c.EVENT_NOTED.draft(
            text=Content.of("son entretien chez Ubisoft", level=2), when=kernel.mind.clock.now() + DAY,
            about=("ext_1",), told_by=("ext_1",), importance=0.9)], emitter="memory", correlation="moment", origin=Origin.GENESIS)
        theirs = kernel.mind.frame().get(needs_c.MATTER("ext_1"))
        return mine, theirs

    mine, theirs = run(tmp_path, scenario)
    assert mine is not None and mine.kind == needs_c.DONE_MATTER  # contre-exemple : rien sur elle, son projet
    assert theirs is not None and theirs.kind == needs_c.MOMENT_MATTER


def test_what_a_third_told_of_her_life_is_never_a_matter_with_her(tmp_path):
    async def scenario(kernel):
        await befriend(kernel, "ext_1", social_c.FRIEND)
        await kernel.mind.append([memory_c.EVENT_NOTED.draft(
            text=Content.of("son départ au Japon", level=2), when=kernel.mind.clock.now() + DAY, about=("ext_1",),
            told_by=("ext_2",))], emitter="memory", correlation="moment", origin=Origin.GENESIS)
        return kernel.mind.frame().get(needs_c.MATTER("ext_1"))

    assert run(tmp_path, scenario) is None  # le lui dire trahirait qui le lui a raconté


def test_what_she_told_counts_by_its_weight_and_a_matter_said_is_not_said_again(tmp_path):
    async def scenario(kernel):
        await befriend(kernel, "ext_1", social_c.FRIEND)
        await _believed(kernel, "Son chat Moustache est malade", 0.9, 1)
        await asyncio.sleep(HOUR / US)
        await _believed(kernel, "Elle a mangé des pâtes ce midi", 0.2, 2)
        first = kernel.mind.frame().get(needs_c.MATTER("ext_1"))
        texts = kernel.mind.store.content([first.ref])
        await kernel.mind.append([rt.EPISODE_STARTED.draft(kind="INITIATIVE", target="ext_1", reason="need_social")],
                                 emitter="runtime", correlation="ep1", origin=Origin.KERNEL)
        await kernel.mind.append([rt.UTTERANCE.draft(kind="INITIATIVE", text=Content.of("et Moustache ?"),
                                                     target="ext_1", voice=voice(),
                                                     provenance=(f"matter:{first.ref}",))],
                                 emitter="runtime", correlation="ep1", origin=Origin.KERNEL)
        then = kernel.mind.frame().get(needs_c.MATTER("ext_1"))
        return texts[first.ref], then.ref if then is not None else None, first.ref

    first_text, then_ref, first_ref = run(tmp_path, scenario)
    assert "Moustache" in first_text  # le plus important, pas le plus récent
    assert then_ref != first_ref  # dite une fois, elle ne resert pas


def test_regret_and_memory_wait_for_the_same_accepted_words(tmp_path):
    async def scenario(kernel):
        await befriend(kernel, "ext_1", social_c.FRIEND)
        mind = kernel.mind
        message = rt.UTTERANCE.draft(kind=Kind.REPLY, target="ext_1", tracked=True, voice=voice(),
                                     text=Content.of("Je ne savais rien."),
                                     annotations=((expression_c.LIE_ANNOTATION, "0:18"),
                                                  (expression_c.EMOTION_ANNOTATION, "angry:0.99")))
        sent = await mind.append([message], emitter="runtime", correlation="test", origin=Origin.KERNEL)
        seq = sent.seqs[-1]

        def reactions():
            return {p.origin for p in mind.frame().state("attention").pending if p.source == seq}

        assert not reactions() and seq not in mind.frame().state("memory").lies
        await mind.append([expression_c.HANDED_OVER.draft(utterance=seq)], emitter="expression",
                          correlation="reçu", origin=Origin.KERNEL)
        assert reactions() == {attention_c.LIE, attention_c.REMORSE}
        assert mind.frame().state("memory").lies == (seq,)

    run(tmp_path, scenario)


@pytest.mark.parametrize("moment", [True, False])
def test_a_suggestion_on_their_life_waits_until_she_really_speaks_of_it(tmp_path, moment):
    async def scenario(kernel):
        await befriend(kernel, "ext_1", social_c.FRIEND)
        if moment:
            await kernel.mind.append([memory_c.EVENT_NOTED.draft(
                text=Content.of("son chat Moustache est malade", level=1), when=MONDAY_10H - DAY,
                ongoing=True, about=("ext_1",), told_by=("ext_1",))],
                emitter="memory", correlation="moment", origin=Origin.GENESIS)
        else:
            await _believed(kernel, "Son chat Moustache est malade", 0.9, 1)
        mind = kernel.mind
        aud = Audience(persons=("ext_1",), public=False, level=2, witness_level=2, private_ok=True)
        reasons = (needs_c.NEED_SOCIAL,)
        ep = EpisodeRef("test", Kind.INITIATIVE, "ext_1", attrs=FrozenDict({"reasons": reasons}))
        frame = mind.frame(episode=ep, audience=aud)
        item = frame.get(needs_c.MATTER("ext_1"))
        enrich = {"matter": mind.store.content([item.ref])}
        body = _matter_section(frame.state("needs"), frame, enrich)
        assert body is not None and "Moustache" in body.content
        focused = EpisodeRef("focus", Kind.INITIATIVE, "ext_1",
                             attrs=FrozenDict({"reasons": reasons, "args": FrozenDict({"subject": "moment:123"})}))
        assert _matter_section(frame.state("needs"), frame.with_episode(focused, aud), enrich) is None

        async def compose(text, correlation, visible=True):
            notes = review(frame, text, body.provenance, mind.store.content, {}) or {}
            commit = await mind.append([rt.UTTERANCE.draft(kind=Kind.INITIATIVE, text=Content.of(text),
                                                           target="ext_1", voice=voice(), visible=visible,
                                                           annotations=tuple(notes.items()), tracked=True,
                                                           provenance=body.provenance)],
                                       emitter="runtime", correlation=correlation, origin=Origin.KERNEL)
            assert mind.frame().get(needs_c.MATTER("ext_1")) == item
            return commit.seqs[-1]

        async def accept(seq):
            await mind.append([expression_c.HANDED_OVER.draft(utterance=seq)], emitter="expression",
                              correlation=f"reçu-{seq}", origin=Origin.KERNEL)
            return mind.frame().get(needs_c.MATTER("ext_1"))

        assert await accept(await compose("J'ai lu ton mail.", "mail")) == item
        assert await accept(await compose("Comment va Moustache ?", "brouillon", visible=False)) == item
        seq = await compose("Comment va Moustache ?", "envoyé")
        assert await accept(seq) is None
        await mind.rebuild(["needs", "attention"])
        used = mind.frame().state("needs").used
        assert item.ref in used
        if moment:
            assert item.key in used

    run(tmp_path, scenario)


# ── Tenir parole, prévenir : ni « pas maintenant », ni la rancune d'être ignorée ──


def test_she_never_thinks_better_of_keeping_her_word_or_warning_someone(tmp_path):
    async def scenario(kernel):
        await befriend(kernel, "user_1", social_c.FRIEND)
        await connect(kernel, "user_1", "Adrien")
        await asyncio.sleep(2 * HOUR / US)  # aucun murmure récent
        frame = kernel.mind.frame()

        def prelude(reason):
            return murmur(frame, SimpleNamespace(reason=reason, target="user_1", trigger=f"t:{reason}",
                                                 selected=None))
        return prelude(goals_c.REMIND), prelude(email_c.MENTION), prelude(needs_c.NEED_SOCIAL)

    always_adrift = {"expression": {"murmur_chance": 1.0, "murmur_charged_chance": 1.0, "murmur_adrift": 1.0}}
    remind, mention, chat = run(tmp_path, scenario, overrides=always_adrift)
    assert chat is not None and chat.instead  # contre-exemple : bavarder, elle peut s'en raviser
    assert remind is not None and not remind.instead  # tenir parole : elle y pense, et elle le fait
    assert mention is not None and not mention.instead  # prévenir : de même


async def _ignored_initiative(kernel, n: int, handle: str):
    """Une initiative dite (comptée au budget), restée sans réponse."""
    eid = f"ep-ignoree-{n}"
    await kernel.mind.append([rt.EPISODE_STARTED.draft(kind="INITIATIVE", target=handle, reason="need_social")],
                             emitter="runtime", correlation=eid, origin=Origin.KERNEL)
    await kernel.mind.append([rt.UTTERANCE.draft(kind="INITIATIVE", text=Content.of("coucou ?"), target=handle,
                                                 channel="web", voice=voice())],
                             emitter="runtime", correlation=eid, origin=Origin.KERNEL)
    await kernel.mind.append([rt.EPISODE_ENDED.draft(kind="INITIATIVE", outcome="done", target=handle)],
                             emitter="runtime", correlation=eid, origin=Origin.KERNEL)


def test_warning_of_an_urgent_mail_does_not_wait_out_being_ignored(tmp_path):
    """Deux initiatives (à d'autres) restées sans réponse allongent sa période réfractaire (×2,5 chacune) : envers
    l'ordinaire, c'est voulu ; prévenir sa propriétaire d'un mail urgent n'a pas à attendre deux heures de plus
    (sonde du 2026-10-02). La période de base reste (pas trois annonces en trois messages d'affilée)."""
    async def scenario(kernel):
        await befriend(kernel, "user_1", social_c.CLOSE)
        await _ignored_initiative(kernel, 1, "user_2")
        await asyncio.sleep(40 * MINUTE / US)
        await _ignored_initiative(kernel, 2, "user_3")
        await asyncio.sleep(45 * MINUTE / US)
        frame = kernel.mind.frame()
        ignored = frame.get(attention_c.IGNORED)
        ordinary = restraint(frame, "user_1", (needs_c.NEED_SOCIAL,))
        warns = restraint(frame, "user_1", (email_c.MENTION,))
        # elle s'est ravisée de lui écrire pour bavarder
        await kernel.mind.append([rt.EPISODE_STARTED.draft(kind="MURMUR", target=None,
                                                           reason=f"{expression_c.MURMUR_ADRIFT}:user_1")],
                                 emitter="runtime", correlation="murmure", origin=Origin.KERNEL)
        await kernel.mind.append([rt.UTTERANCE.draft(kind="MURMUR", text=Content.of("bof, pas maintenant"),
                                                     voice=voice())],
                                 emitter="runtime", correlation="murmure", origin=Origin.KERNEL)
        frame = kernel.mind.frame()
        return (ignored, ordinary, warns, restraint(frame, "user_1", (needs_c.NEED_SOCIAL,)),
                restraint(frame, "user_1", (email_c.MENTION,)))

    ignored, ordinary, warns, chat_after, warn_after = run(tmp_path, scenario)
    assert ignored == 2  # le décor : deux initiatives ignorées d'affilée
    assert ordinary.veto is None and warns.veto is None
    assert warns.shift < -0.5  # la période de base pèse encore un peu…
    assert warns.shift > ordinary.shift + 2.0  # … mais bien moins que l'allongement par les ignorées
    assert chat_after.veto == agency_c.CHANGED_MIND  # contre-exemple : bavarder attend
    assert warn_after.veto is None  # prévenir, non


def test_revising_an_inclination_changes_the_suggestion_without_inventing_a_need():
    state = NeedsState(told=FrozenDict({"ext_1": (Told("elle", MONDAY_10H, importance=0.6),)}),
                       done=(Done("moi", MONDAY_10H, importance=0.6),))

    def chosen(bias, expression=2):
        return matter(state, "ext_1", MONDAY_10H, NeedsParams(), (), (), (),
                      drive=needs_c.TalkDrive(2, expression, 9),
                      preferences=((needs_c.EXPRESSION, bias),)).ref

    assert chosen(0.7) == "moi"
    assert chosen(-0.7) == chosen(0.7, 0) == "elle"
