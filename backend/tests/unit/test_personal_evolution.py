"""Ce qu'elle creuse, ce qui lui plaît et ce qu'elle ne sait pas encore (ADR 0406)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace as NS

import pytest
from pydantic import TypeAdapter

from mika.contracts import goals as goals_c
from mika.contracts import mcp as mcp_c
from mika.contracts import rss as rss_c
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.faculties.goals import GoalsParams, GoalsState
from mika.faculties.goals.evolution import outcome
from mika.faculties.goals.faculty import Goal, Run, _read_for_herself
from mika.faculties.goals.prompt import _continuation, _texts
from mika.faculties.goals.tend import Seed
from mika.faculties.goals.tools import ReportArgs, report_step
from mika.faculties.self import SelfState
from mika.faculties.self.inspect import _passions
from mika.faculties.self.interests import _explored, _forgotten, _interests, _persona_interests
from mika.faculties.self.interests import _read as read_article
from mika.faculties.self.lines import journey, passion_lines
from mika.faculties.self.model import _passions as conversation_interests
from mika.kernel.builtin import SUBJECT_FORGOTTEN
from mika.kernel.clock import DAY, HOUR, US
from mika.kernel.events import Content, Origin
from mika.kernel.frame import Audience, EpisodeRef
from mika.kernel.state import FrozenDict
from mika.plugins import mcp as mcp_plugin
from mika.plugins import rss as rss_plugin
from mika.plugins.rss import interest_words
from mika.sim.clock import run_virtual
from mika.sim.outside import FakeFeeds
from mika.vocab.episodes import PRO, Kind, goal_target
from mika.vocab.interests import reading_key
from tests.fixtures.mika import DOC, boot, build, connect, disconnect, said
from tests.unit.test_goals import run, when
from tests.unit.test_interests import DRAWING, T0, cx, event, persona
from tests.unit.test_projects import _context, llm_call
from tests.unit.test_senses import entry
from tests.unit.test_senses import run as with_feeds
from tests.unit.test_senses_audience import tool_ctx

QUESTION = "Quelle encre garde un trait fin sur papier recyclé ?"
GUESS = "Le papier lisse devrait moins absorber."
TASTE = "Je préfère le trait fin à la plume."
SOURCE = f"interest:{DRAWING}"
HOPE = "Distinguer ce qui vient du support de ce qui vient de la plume."
LESSON = "Comparer deux papiers m’a fait remarquer une autre variable, la fluidité."
REFLECTION = "Je compare surtout des plumes. Est-ce le support qui me trompe ?"


def _read(state, goal, days, *, direction="pursue", change="", previous=None, **kw):
    history = state.interests[DRAWING].path
    before = history[-1].goal if history else 0
    data = dict(goal=goal, source=SOURCE, kind=goals_c.EXPLORATION, status=goals_c.ACHIEVED,
                authority=goals_c.SELF, origin=goals_c.FROM_INTEREST, sensitivity=0,
                previous_goal=before if previous is None else previous, direction=direction, readings=((goal, goal),),
                title=Content(ref=f"{goal}.title"), result=Content(ref=f"{goal}.result"),
                question=Content(ref=f"{goal}.question"), hypothesis=Content(ref=f"{goal}.hypothesis"),
                taste_change=change, preference=Content(ref=f"{goal}.preference") if change == "try" else None)
    at = T0 + days * DAY
    return _explored(state, event(goals_c.GOAL_CLOSED, at, goal, **{**data, **kw}), cx(at))


def test_two_weeks_of_readings_can_confirm_revise_and_withdraw_a_taste():
    s = _read(persona(DRAWING), 10, 0, change="try")
    s = _read(s, 11, 0, change="confirm")
    assert not s.interests[DRAWING].path[-1].confirmed
    same = _read(s, 12, 3, change="confirm", readings=((12, 10),))
    assert not same.interests[DRAWING].path[-1].confirmed
    s = _read(s, 12, 3, change="confirm", direction="settle")
    known = s.interests[DRAWING].path[-1]
    assert known.confirmed and known.taste_ref == "10.preference"
    assert not known.question_ref and not known.hypothesis_ref
    adapter = TypeAdapter(SelfState)
    restored = adapter.validate_python(adapter.dump_python(s, mode="json", warnings="error"))
    assert restored == s
    changed = _read(restored, 13, 7, change="try")
    assert changed.interests[DRAWING].path[-1].change == "revise"
    assert not changed.interests[DRAWING].path[-1].confirmed
    confirmed = _read(changed, 14, 11, change="confirm")
    assert confirmed.interests[DRAWING].path[-1].taste_ref == "13.preference"
    assert confirmed.interests[DRAWING].path[-1].confirmed
    end = _read(confirmed, 15, 14, direction="drop", change="withdraw")
    assert not end.interests[DRAWING].path[-1].taste_ref
    assert not end.interests[DRAWING].path[-1].taste_documents
    assert not end.interests[DRAWING].path[-1].confirmed
    assert end == _read(_read(_read(s, 13, 7, change="try"), 14, 11, change="confirm"),
                        15, 14, direction="drop", change="withdraw")
    assert len(_read(end, 16, 80).interests[DRAWING].path) == 6


def test_an_old_article_cannot_confirm_its_own_taste_after_six_more_sessions():
    s = _read(persona(DRAWING), 10, 0, change="try", readings=((10, 101), (11, 102)))
    for n in range(1, 7):
        s = _read(s, 12 + n, n * 3)
    assert all(step.goal != 10 for step in s.interests[DRAWING].path)
    repeated = _read(s, 20, 21, change="confirm", readings=((20, 101), (21, 102)))
    assert not repeated.interests[DRAWING].path[-1].confirmed
    revised = _read(repeated, 22, 24, change="try", readings=((22, 103),))
    assert revised.interests[DRAWING].path[-1].taste_documents == (103,)
    fresh = _read(revised, 25, 27, change="confirm", readings=((25, 105),))
    assert fresh.interests[DRAWING].path[-1].confirmed


@pytest.mark.parametrize("changes", [
    {"reason": goals_c.MUSED}, {"owner": "user_1"}, {"about": ("user_1",)}, {"sensitivity": 2},
    {"status": goals_c.STUCK}, {"result": None}, {"question": None}, {"previous": 77}, {"readings": ()},
    {"origin": goals_c.FROM_PROMISE}, {"authority": goals_c.USER},
])
def test_a_private_imagined_or_stale_exploration_cannot_change_her_tastes(changes):
    s = _read(persona(DRAWING), 10, 0, change="try", **changes)
    assert not s.interests[DRAWING].path


def test_a_pause_or_dropped_question_changes_what_she_will_explore_within_the_existing_budget():
    def pick(direction, day):
        state = _read(persona(DRAWING), 10, 0, direction=direction)
        now = T0 + day * DAY
        views = _interests(state, cx(now))
        frame = NS(now=now, get=lambda _: views, local=lambda: datetime(2026, 9, 1))
        return Seed()._interest(GoalsState(explored=FrozenDict({SOURCE: T0})), frame, GoalsParams())

    assert pick("pursue", 1) is None
    assert pick("pursue", 4).latest.weight(T0 + 4 * DAY) == 2
    assert pick("pursue", 22).latest.weight(T0 + 22 * DAY) == 1
    assert pick("pause", 7) is None and pick("pause", 15)
    assert pick("drop", 30) is None and pick("drop", 61)


def test_forgetting_a_person_removes_the_entire_path_they_inspired():
    s = persona(DRAWING)
    i = replace(s.interests[DRAWING], about=("user_1",))
    s = replace(s, interests=s.interests.set(DRAWING, i))
    s = _read(s, 10, 0, change="try", about=i.about)
    assert s.interests[DRAWING].path
    gone = _forgotten(s, NS(type=SUBJECT_FORGOTTEN, data=NS(subject="user_1")), cx())
    assert not gone.interests and not gone.leads


def test_a_reading_requested_by_someone_cannot_seed_a_personal_interest():
    s = persona(DRAWING)
    requested = event(rss_c.READ, T0, 7, source="rss:dessin", ref="plume", depth="article",
                      title=Content(ref="7.title"), asked_by="user_1")
    assert read_article(s, requested, cx()) == s


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", [Kind.WORK, Kind.WAKE, Kind.STEP])
async def test_user_work_does_not_create_personal_leads_even_when_she_works_alone(kind):
    s = persona(DRAWING)
    feeds, events = FakeFeeds(), []
    feeds.publish(entry(1, DRAWING, T0), article="Un article pour le dossier de travail")
    ctx = tool_ctx(kind, ports={"feeds": feeds}, emitted=events)
    ctx.frame.episode = replace(ctx.frame.episode, target=goal_target(42),
                                attrs=FrozenDict({"args": FrozenDict({"bundles": "rss"})}))
    await rss_plugin.rss_read(rss_plugin.ReadArgs(entry="e1"), ctx)
    assert len(events) == 1
    data = events[0].data.model_copy(update={"title": Content(ref="4.title")})
    context = cx()
    goal = NS(id=42, authority=goals_c.SELF, kind=goals_c.EXPLORATION, owner="user_2",
              sensitivity=1, origin=goals_c.FROM_PROMISE)
    context.facts.get = lambda _: (goal,)
    assert read_article(s, NS(seq=4, at=T0, data=data), context) == s
    done = event(goals_c.GOAL_CLOSED, T0, 5, goal=42, authority=goals_c.SELF, kind=goals_c.EXPLORATION,
                 title=Content(ref="5.title"), status=goals_c.ACHIEVED, source="promise:1", owner="user_2",
                 sensitivity=1, origin=goals_c.FROM_PROMISE, result=Content(ref="5.result"))
    assert _explored(s, done, context) == s
    if kind == Kind.STEP:
        goal.origin, goal.owner, goal.sensitivity = goals_c.FROM_SIGNAL, None, 0
        assert len(read_article(s, NS(seq=4, at=T0, data=data), context).leads) == 1


def test_rereading_a_source_does_not_leave_an_older_or_newer_copy_for_the_night():
    def page(s, seq, source="rss:dessin"):
        e = event(rss_c.READ, T0, seq, source=source, ref="plume", depth="article", title=Content(ref=f"{seq}.title"))
        return read_article(s, e, cx())

    pending = page(page(persona(DRAWING), 7), 8)
    assert [lead.seq for lead in pending.leads] == [7]
    saved = _read(pending, 5, 0, readings=((8, reading_key("rss:dessin", "plume")),))
    assert not saved.leads and page(saved, 12) == saved
    assert [lead.seq for lead in page(saved, 13, "rss:écriture").leads] == [13]


def test_a_recorded_observation_is_not_another_lead_and_a_stale_one_does_not_feed_it():
    s = _read(persona(DRAWING), 10, 0, change="try")
    assert not s.leads
    assert _read(s, 10, 1, change="confirm") == s
    assert _read(s, 11, 3, previous=0) == s
    removed = _persona_interests(s, event(c.PERSONA_REVISED, T0, 15, persona=c.PersonaDoc()), cx())
    back = _persona_interests(removed, event(c.PERSONA_REVISED, T0, 16, persona=c.PersonaDoc(interests=(DRAWING,))), cx())
    assert _read(back, 14, 4, change="try") == back


@pytest.mark.parametrize("direction, days", [("pause", 14), ("drop", 60)])
def test_a_resting_interest_is_not_promoted_by_her_old_passions_or_feeds(direction, days):
    s = _read(_read(persona(DRAWING), 10, 0), 11, 1, direction=direction)
    for day, promoted in [(2, False), (days, False), (days + 1, True)]:
        views = _interests(s, cx(T0 + day * DAY))
        frame = NS(get=lambda _: views)
        assert ("dessin" in interest_words(frame, None)[0]) == promoted
        if not promoted:
            assert not passion_lines(views, {})


@pytest.mark.asyncio
async def test_only_confirmed_tastes_can_accompany_a_still_open_question_in_private():
    s = _read(persona(DRAWING), 10, 0, change="try")
    confirmed = _read(s, 22, 4, change="confirm")
    ep = EpisodeRef("reply", Kind.REPLY, "user_1", attrs=FrozenDict({"reply_to": 42}))
    private = Audience(public=False, private_ok=True, person="user_1")
    data = {"10.preference": TASTE, "22.question": QUESTION, "22.hypothesis": GUESS}
    store = NS(content=lambda refs: {r: data[r] for r in refs if r in data},
               query_mind=lambda _: [("Et le dessin, tu aimes toujours ça ?",)])

    async def heard(state, audience=private, episode=ep):
        frame = NS(now=T0 + 5 * DAY, episode=episode, audience=audience, get=lambda _: _interests(state, cx(T0 + 5 * DAY)))
        return "\n".join(await conversation_interests(state, frame, {"store": store}))

    assert TASTE not in await heard(s)
    said = await heard(confirmed)
    assert TASTE in said and QUESTION in said and GUESS not in said
    store.query_mind = lambda _: [("Le dessin et toi, vous en êtes où ?",)]
    assert await heard(confirmed) == said
    assert said.count(DRAWING) == 1
    assert TASTE not in await heard(confirmed, replace(private, room="café"))
    assert TASTE not in await heard(confirmed, replace(private, private_ok=False))
    assert TASTE not in await heard(confirmed, episode=replace(ep, kind=Kind.INITIATIVE))
    assert TASTE not in await heard(_read(confirmed, 23, 5, direction="pause"))
    from_friend = replace(confirmed.interests[DRAWING], about=("user_2",))
    assert TASTE not in await heard(replace(confirmed, interests=confirmed.interests.set(DRAWING, from_friend)))
    store.query_mind = lambda _: [("Côté programmation, un goût se dessine pour toi ?",)]
    assert TASTE not in await heard(confirmed)
    store.query_mind = lambda _: [("Tu as vu la météo ?",)]
    assert TASTE not in await heard(confirmed)
    view, = _interests(confirmed, cx(T0 + 25 * DAY))
    later = "\n".join(_continuation(view, NS(now=T0 + 25 * DAY), data))
    assert QUESTION not in later and GUESS not in later and TASTE in later


def test_only_distinct_articles_and_web_pages_read_in_her_own_step_count():
    goal = Goal(8, goals_c.EXPLORATION, goals_c.SELF, "t", T0, source=SOURCE, bundles=("rss", "mcp.web"),
                origin=goals_c.FROM_INTEREST, sensitivity=0)
    state = GoalsState(goals=FrozenDict({8: goal}), running=FrozenDict({"mine": Run(8, "step")}))

    def consult(s, seq, *, at=T0, ref="read:abc", source="mcp:web", correlation="mine", **kw):
        data = dict(source=source, ref=ref, depth="page", title=Content(ref="title"), excerpt=Content(ref="body"))
        e = event(rss_c.READ if source.startswith("rss:") else mcp_c.CONSULTED, at, seq, **{**data, **kw})
        e.correlation = correlation
        return _read_for_herself(s, e, cx())

    assert consult(state, 11, correlation="elsewhere") is state
    assert consult(state, 12, asked_by="user_1") is state
    assert consult(state, 13, source="mcp:mail") is state
    assert consult(state, 14, ref="search:abc") is state
    assert consult(state, 15, source="rss:dessin", depth="headline") is state
    assert consult(state, 16, excerpt=None) is state
    page = consult(state, 17)
    assert consult(page, 18) is page
    reread = consult(page, 19, at=T0 + DAY)
    assert reread.goals[8].worked_at == T0 + DAY and reread.goals[8].readings == page.goals[8].readings
    assert [seq for seq, _ in page.goals[8].readings] == [17]
    for seq in range(19, 28):
        page = consult(page, seq, source="rss:dessin", depth="article", ref=f"article-{seq}")
    assert [seq for seq, _ in page.goals[8].readings] == list(range(20, 28))


@pytest.mark.asyncio
@pytest.mark.parametrize("body", ["", "  \n "])
async def test_an_unavailable_article_with_only_a_feed_summary_cannot_count_as_read(body):
    feeds, events = FakeFeeds(), []
    feeds.publish(entry(1, DRAWING, T0, summary="Le résumé du flux"), article=body)
    ctx = tool_ctx(Kind.STEP, ports={"feeds": feeds}, emitted=events)
    result = await rss_plugin.rss_read(rss_plugin.ReadArgs(entry="e1"), ctx)
    assert result.proof is False and "Le résumé du flux" in result.content
    assert len(events) == 1 and events[0].data.depth == "headline"
    data = events[0].data.model_copy(update={"title": Content(ref="4.title")})
    assert not read_article(persona(DRAWING), NS(seq=4, at=T0, data=data), cx()).leads


def test_different_passages_and_a_feed_link_to_one_page_are_one_source(tmp_path):
    async def scenario(kernel, llm):
        opened = goals_c.GOAL_OPENED.draft(kind=goals_c.EXPLORATION, authority=goals_c.SELF,
            title=Content.of(DRAWING), bundles=("goals", "rss", "mcp.web"), source=SOURCE,
            sensitivity=0, desire=0.8, max_steps=3, origin=goals_c.FROM_INTEREST)

        async def record(draft, emitter):
            receipt = await kernel.mind.append([draft], emitter=emitter, correlation="reading", origin=Origin.GENESIS)
            return receipt.seqs[-1]

        gid = await record(opened, "goals")
        await record(rt.EPISODE_STARTED.draft(kind=Kind.STEP, target=goal_target(gid)), "runtime")

        async def web(server, remote, args):
            return NS(ok=True, files=(), text=f"Passage en page {args.get('start', 0)}.")

        feeds, events = FakeFeeds(), []
        item = entry(1, DRAWING, T0)
        feeds.publish(item, article="Le dessin au pinceau et à la plume")
        ctx = tool_ctx(Kind.STEP, ports={"mcp": NS(call=web), "feeds": feeds}, emitted=events)
        ctx.frame.episode = replace(ctx.frame.episode, target=goal_target(gid))
        await rss_plugin.rss_read(rss_plugin.ReadArgs(entry=item.id), ctx)
        first = await record(events.pop(), "rss")
        assert kernel.mind.frame().state("goals").goals[gid].readings
        tool = NS(nature="lecture", remote="read", server="web")

        async def passage(url, **args):
            request = mcp_plugin.ExternalArgs(url=url, **args)
            await mcp_plugin._call(tool, request, ctx, "public")
            return await record(events.pop(), "mcp")

        await passage(item.link, start=0)
        await passage(item.link + "?utm_source=flux#figure", start=500, max_chars=800)
        another = await passage(item.link + "?page=2")
        await passage(item.link + "?page=2#fin", find="encre")
        readings = kernel.mind.frame().state("goals").goals[gid].readings
        assert [seq for seq, _ in readings] == [first, another]

    run(tmp_path, scenario, start=T0)


def test_optional_notes_are_private_by_default_and_cannot_name_someone():
    goal = Goal(8, goals_c.EXPLORATION, goals_c.SELF, "t", T0, source=SOURCE, bundles=("rss",),
                origin=goals_c.FROM_INTEREST, sensitivity=0, readings=((11, 112),))
    known = {"social.circle": ("user_1",), "identity.identity": NS(name="Adrien"),
             "self.interests": _interests(persona(DRAWING), cx())}
    ctx = NS(frame=NS(get=lambda k: known[k.name]))
    args = ReportArgs(verdict="done", summary="article", evolution=dict(direction="pursue", question=QUESTION))
    assert not outcome(goal, ctx, args.evolution, args.summary)
    allowed = args.evolution.model_copy(update={"shareable": True})
    assert not outcome(replace(goal, readings=()), ctx, allowed, "article")
    assert outcome(goal, ctx, allowed, args.summary)["question"].text == QUESTION
    assert not outcome(goal, ctx, allowed, "Adrien peint à la plume")
    assert not outcome(goal, ctx, allowed.model_copy(update={"question": "Et Adrien ?"}), "article")
    for text in ("Que pense Adrien de mon approche ?", "Et Ad\u200brien ?", "J’ai peint avec mes pinceaux."):
        assert not outcome(goal, ctx, allowed.model_copy(update={"reflection": text}), "article")
    assert not outcome(replace(goal, bundles=("goals",)), ctx, allowed, "article")
    assert not outcome(replace(goal, sensitivity=2), ctx, allowed, "article")
    assert ReportArgs(verdict="done", summary="ok", evolution={"direction": "jamais"}).evolution is None
    assert ReportArgs(verdict="done", summary="ok", evolution={"direction": "settle", "shareable": "yes"}).evolution is None


def test_the_same_history_can_lead_to_different_choices_even_with_the_same_question():
    def next_step(state, days, **choice):
        now = T0 + days * DAY
        views = _interests(state, cx(now))
        last = views[0].latest
        data = {last.result_ref: "La plume sur papier lisse.", last.question_ref: QUESTION}
        facts = {"social.circle": (), "self.interests": views}
        ctx = NS(frame=NS(get=lambda k: facts[k.name]), ports={"store": NS(content=lambda refs: data)})
        g = Goal(20 + days, goals_c.EXPLORATION, goals_c.SELF, "t", now, source=SOURCE, bundles=("rss",),
                 origin=goals_c.FROM_INTEREST, sensitivity=0, readings=((100 + days, 110 + days),))
        notes = ReportArgs(verdict="done", summary=f"Trait {days}", evolution=dict(
            previous_goal=last.goal, question=QUESTION, hypothesis=GUESS, shareable=True, **choice))
        return outcome(g, ctx, notes.evolution, notes.summary)

    first = _read(persona(DRAWING), 10, 0)
    second = _read(first, 24, 4, repeated_question=True)  # y compris en reprenant un ancien journal
    same = next_step(second, 8, direction="pursue", reflection=REFLECTION, pull=1.6, horizon_days=10)
    assert same["direction"] == "pursue" and same["question"].text == QUESTION
    assert same["reflection"].text == REFLECTION and same["pull"] == 1.6 and same["horizon_days"] == 10
    assert next_step(second, 8, direction="pursue")["pull"] == 1
    for direction in ("settle", "pause", "drop"):
        end = next_step(second, 8, direction=direction, horizon_days=3, pull=2)
        assert end["direction"] == direction and not end["question"] and not end["hypothesis"]
        assert end["pull"] is None and end["horizon_days"] == (None if direction == "settle" else 3)


@pytest.mark.parametrize("pull", [0.25, 1, 1.8, 2])
def test_her_motivation_fades_toward_neutral_over_her_chosen_horizon(pull):
    state = _read(persona(DRAWING), 10, 0, pull=pull, horizon_days=10)
    assert _interests(state, cx(T0))[0].follow == pull
    assert _interests(state, cx(T0 + 5 * DAY))[0].follow == pytest.approx((1 + pull) / 2)
    last = _interests(state, cx(T0))[0].latest
    assert last.open_question(T0 + 10 * DAY - 1) and not last.open_question(T0 + 10 * DAY)
    assert last.weight(T0 + 10 * DAY) == 1
    for direction in ("pause", "drop"):
        resting = _read(state, 20, 2, direction=direction, horizon_days=4)
        assert _interests(resting, cx(T0 + 6 * DAY - 1))[0].follow == 0
        assert _interests(resting, cx(T0 + 6 * DAY))[0].follow == 1


@pytest.mark.parametrize(("pull", "days"), [(True, True), (2.1, 91), (0, 0), (float("nan"), 1.5), ("1", "3")])
def test_a_malformed_estimate_cannot_force_a_decision_or_cancel_a_valid_report(pull, days):
    args = ReportArgs(verdict="done", summary="lu", evolution=dict(
        direction="pursue", question=QUESTION, shareable=True, pull=pull, horizon_days=days, reflection="x" * 241))
    assert args.evolution.question == QUESTION and args.evolution.reflection == ""
    assert args.evolution.pull is None and args.evolution.horizon_days is None


def test_she_can_compare_attempts_without_reopening_a_closed_thread():
    state = persona(DRAWING)
    now = T0 + 5 * DAY
    for goal in range(10, 14):
        state = _read(state, goal, goal - 10)
    view, = _interests(state, cx(now))
    assert [s.goal for s in view.earlier] == [11, 12]
    texts = {"11.question": QUESTION, "11.result": "Encres aqueuses", "12.question": "Quel papier pour ce trait ?",
             "12.result": "Le grain absorbe tout", "12.hypothesis": "Ancienne supposition", "13.question": QUESTION}
    prompt = "\n".join(_continuation(view, NS(now=now), texts))
    assert "Encres aqueuses" in prompt and "Le grain absorbe tout" in prompt and "Quel papier" in prompt
    assert "Ancienne supposition" not in prompt and "autre moyen" not in prompt
    resumed = _read(_read(state, 14, 4, direction="settle"), 15, 5)
    assert not _interests(resumed, cx(now))[0].earlier


@pytest.mark.parametrize("invented", ["Pour comparer mes pots de menthe, il faudra peser chaque pot.",
                                        "J’ai arrosé cette plante.", "I watered the plants in my garden.",
                                        "J’ai vu un croquis de marché.", "I saw a sketch of a market."])
def test_a_reading_cannot_give_her_a_physical_experiment(invented):
    facts = {"social.circle": (), "self.interests": _interests(persona(DRAWING), cx())}
    ctx = NS(frame=NS(get=lambda k: facts[k.name]))
    g = Goal(15, goals_c.EXPLORATION, goals_c.SELF, "t", T0, source=SOURCE, bundles=("rss",),
             origin=goals_c.FROM_INTEREST, sensitivity=0, readings=((16, 113),))
    report = ReportArgs(verdict="done", summary="La classe a pesé ses pots.", evolution={
        "direction": "pursue", "question": QUESTION, "shareable": True})
    assert outcome(g, ctx, report.evolution, report.summary)
    assert outcome(g, ctx, report.evolution, "J'ai lu la description d'un dessin.")
    assert not outcome(g, ctx, report.evolution, invented)
    assert not outcome(g, ctx, report.evolution.model_copy(update={"hypothesis": invented}), report.summary)
    assert not outcome(g, ctx, None, invented)


async def test_only_a_relevant_private_question_can_reopen_curiosity():
    first = _read(persona(DRAWING), 10, 0, change="try")
    data = {"10.preference": TASTE, "10.question": QUESTION, "10.hypothesis": GUESS}
    private = Audience(public=False, private_ok=True, person="user_1")
    now = T0 + DAY

    async def shown(message, *, audience=private, kind=Kind.REPLY, at=now, state=first):
        ep = EpisodeRef("id", kind, "user_1", attrs=FrozenDict({"reply_to": 42}))
        frame = NS(now=at, episode=ep, audience=audience, get=lambda _: _interests(state, cx(at)))
        store = NS(content=lambda refs: {k: data[k] for k in refs if k in data}, query_mind=lambda _: [(message,)])
        return "\n".join(await conversation_interests(state, frame, {"store": store}))

    msg = "Côté dessin, il y a un truc qui t’intrigue ?"
    answer = await shown(msg)
    assert QUESTION in answer and TASTE not in answer and GUESS not in answer
    other_question = "Comment une dernière phrase change-t-elle une fin ?"
    data["11.question"] = other_question
    drawing = first.interests[DRAWING]
    second = replace(drawing, key="La lecture", line="La lecture",
                     path=(replace(drawing.path[-1], goal=11, question_ref="11.question"),))
    both = replace(first, interests=first.interests.set(second.key, second))
    direct = await shown("Côté dessin, qu’est-ce qui t’intrigue dans tes lectures ?", state=both)
    assert QUESTION in direct and other_question not in direct
    for message in ("Côté dessin, tu en es où de tes lectures ?", "Qu’est-ce qui t’intrigue en dessin et en lecture ?"):
        topics = await shown(message, state=both)
        assert QUESTION in topics and other_question in topics and TASTE not in topics and GUESS not in topics
        for personal in (replace(second, about=("user_1",)), replace(second, origin="lived")):
            linked = replace(first, interests=first.interests.set(second.key, personal))
            ambiguous = await shown(message, state=linked)
            assert QUESTION not in ambiguous and other_question not in ambiguous
        assert QUESTION not in await shown(message, state=both, audience=replace(private, room="café"))
    assert await shown("Et toi, tu en es où côté dessin ?") == answer
    for other in ("Ça va ?", "Le dessin de ma fille est prêt.", "Ce dessin m’intrigue."):
        assert QUESTION not in await shown(other)
    for audience in (replace(private, room="café"), replace(private, private_ok=False), replace(private, public=True)):
        assert QUESTION not in await shown(msg, audience=audience)
    assert QUESTION not in await shown(msg, kind=Kind.INITIATIVE)
    assert QUESTION not in await shown(msg, at=now + 21 * DAY)

    # Un détail de sa persona ou un mot propre au parcours peut retrouver le fil, sans divulguer la réflexion.
    detailed = replace(drawing, line="Le dessin — gravure, esquisses")
    state = replace(first, interests=first.interests.set(DRAWING, detailed))
    assert QUESTION in await shown("Côté gravure, où en es-tu ?", state=state)
    data["10.result"] = "La lisibilité du code permet de tracer cette courbe."
    by_topic = "Côté code, où en es-tu en ce moment ?"
    assert QUESTION in await shown(by_topic)
    assert data["10.result"] not in await shown(by_topic)
    assert QUESTION not in await shown("Tu connais le code de la porte ?")
    assert QUESTION not in await shown(by_topic, audience=replace(private, room="café"))
    assert QUESTION not in await shown(by_topic, at=now + 21 * DAY)
    private_path = replace(first, interests=first.interests.set(DRAWING, replace(drawing, about=("user_2",))))
    assert QUESTION not in await shown(by_topic, state=private_path)
    assert QUESTION not in await shown(by_topic, state=both)  # même résultat lié aux deux parcours
    friend = replace(first.interests[DRAWING], about=("user_2",))
    other = replace(first, interests=first.interests.set(DRAWING, friend))
    assert QUESTION not in await shown(msg, state=other)
    data.pop("10.question")
    assert QUESTION not in await shown(msg)


def test_public_story_uses_the_movement_of_an_interest_without_the_personal_notes():
    one = _read(persona(DRAWING), 10, 0, change="try")
    assert not journey(one, 0)
    two = _read(one, 11, 3, change="confirm")
    assert journey(two, 0) == [(T0 + 3 * DAY, "confirmed", DRAWING)]
    assert not journey(two, T0 + 3 * DAY)
    linked = replace(two.interests[DRAWING], about=("user_2",))
    assert not journey(replace(two, interests=two.interests.set(DRAWING, linked)), 0)
    withdrawn = _read(two, 12, 6, change="withdraw")
    assert journey(withdrawn, T0 + 3 * DAY)[0][1] == "reconsidered"
    # Écrire le journal en retard ne doit pas raconter la suite du lendemain.
    assert journey(withdrawn, T0 + 2 * DAY, until=T0 + 4 * DAY) == [(T0 + 3 * DAY, "confirmed", DRAWING)]
    assert not journey(withdrawn, T0, until=T0 + 3 * DAY)


def test_a_contradictory_confirmation_or_repeated_preference_cannot_change_her_taste():
    s = _read(persona(DRAWING), 10, 0, change="try")
    views = _interests(s, cx(T0 + 4 * DAY))
    known = {"social.circle": (), "self.interests": views}
    ctx = NS(frame=NS(get=lambda k: known[k.name]), ports={"store": NS(content=lambda refs: {
        "10.result": "Du papier à grain.", "10.preference": TASTE})})
    goal = Goal(15, goals_c.EXPLORATION, goals_c.SELF, "t", T0 + 4 * DAY, source=SOURCE, bundles=("rss",),
                origin=goals_c.FROM_INTEREST, sensitivity=0, readings=((16, 113),))
    notes = ReportArgs(verdict="done", summary="Un second article.", evolution=dict(
        direction="settle", previous_goal=10, taste_change="confirm", shareable=True,
        preference="Je déteste le trait fin à la plume."))
    assert not outcome(goal, ctx, notes.evolution, notes.summary)
    repeat = notes.evolution.model_copy(update={"taste_change": "try", "preference": TASTE})
    saved = outcome(goal, ctx, repeat, notes.summary)
    assert saved["taste_change"] == "" and saved["preference"] is None
    assert not outcome(replace(goal, id=8), ctx, repeat, notes.summary)
    assert not outcome(replace(goal, id=1), ctx, repeat, notes.summary)


def test_learning_requires_an_open_expectation_and_a_new_source_and_can_be_retracted():
    state = _read(persona(DRAWING), 10, 0, hope=Content(ref="hope"), horizon_days=3)
    lesson = Content(ref="lesson")
    for start, day, key in [(state, 3, 11), (state, 1, 10), (persona(DRAWING), 1, 11)]:
        ignored = _read(start, 11, day, lesson=lesson, readings=((12, key),))
        assert not _interests(ignored, cx(T0 + day * DAY))[0].review
    state = _read(state, 11, 1, lesson=lesson)
    state = _read(state, 12, 2, hope=Content(ref="next"))
    now = T0 + 2 * DAY
    view, = _interests(state, cx(now))
    assert view.review == state.interests[DRAWING].path[:2]
    data = {"hope": HOPE, "10.result": "Premier essai", "11.result": "Autre essai", "lesson": LESSON}
    assert LESSON in str(_continuation(view, NS(now=now), data))
    for ref in data:
        assert LESSON not in str(_continuation(view, NS(now=now), {**data, ref: ""}))
    revised = _read(state, 13, 3, lesson=Content(ref="new"))
    assert _interests(revised, cx(now + DAY))[0].review[-1].lesson_ref == "new"
    withdrawn = _read(revised, 14, 4, retract_lesson=True)
    assert not _interests(_read(withdrawn, 15, 5), cx(now + 3 * DAY))[0].review
    for goal in range(13, 17):
        state = _read(state, goal, goal - 10)
    assert not _interests(state, cx(T0 + 6 * DAY))[0].review


def test_a_malformed_or_ungrounded_lesson_keeps_the_rest_of_the_decision():
    now = T0 + DAY
    state = _read(persona(DRAWING), 10, 0, hope=Content(ref="hope"))
    facts = {"social.circle": (), "self.interests": _interests(state, cx(now))}
    contents = {"10.result": "Le premier essai.", "10.question": QUESTION, "hope": HOPE}
    ctx = NS(frame=NS(now=now, get=lambda k: facts[k.name]), ports={"store": NS(content=lambda refs: contents)})
    g = Goal(20, goals_c.EXPLORATION, goals_c.SELF, "t", now, source=SOURCE, bundles=("rss",),
             origin=goals_c.FROM_INTEREST, sensitivity=0, readings=((20, 20),))
    for note in (None, "x" * 201, "J'ai peint une aquarelle.", LESSON):
        choice = ReportArgs(verdict="done", summary="Une nouvelle source.", evolution=dict(previous_goal=10,
            direction="pause", shareable=True, lesson=note, hope=HOPE, retract_lesson="true"))
        saved = outcome(g, ctx, choice.evolution, choice.summary)
        assert saved["direction"] == "pause" and not saved["hope"] and not saved["retract_lesson"]
        assert bool(saved["lesson"]) == (note == LESSON)
    assert not outcome(replace(g, readings=((20, 10),)), ctx, choice.evolution, choice.summary)["lesson"]
    del contents["hope"]
    assert not outcome(g, ctx, choice.evolution, choice.summary)["lesson"]


def test_a_proven_reading_survives_the_journal_and_guides_the_next_exploration(tmp_path):
    async def scenario(kernel, llm):
        doc = DOC.model_copy(update={"interests": (DRAWING,)})
        await kernel.mind.append([c.PERSONA_REVISED.draft(persona=doc)], emitter="self", correlation="persona",
                                 origin=Origin.GENESIS)

        async def open_goal():
            draft = goals_c.GOAL_OPENED.draft(kind=goals_c.EXPLORATION, authority=goals_c.SELF,
                title=Content.of(DRAWING), bundles=("goals", "rss"), max_steps=3, source=SOURCE,
                sensitivity=0, desire=0.8, origin=goals_c.FROM_INTEREST)
            seq = (await kernel.mind.append([draft], emitter="goals", correlation="reading",
                                            origin=Origin.GENESIS)).seqs[-1]
            target = goal_target(seq)
            corr = f"étape-{seq}"
            await kernel.mind.append([rt.EPISODE_STARTED.draft(kind=Kind.STEP, target=target)],
                                     emitter="runtime", correlation=corr, origin=Origin.GENESIS)
            await kernel.mind.append([rss_c.READ.draft(source="rss:dessin", ref=f"article-{seq}", depth="article",
                title=Content.of("Le trait"), excerpt=Content.of("Encre et papier"))],
                emitter="rss", correlation=corr, origin=Origin.GENESIS)
            return _context(kernel, "report_step", Kind.STEP, target, Audience(owner=True))

        misread = await open_goal()
        misread.calls = (("rss_read", True),)
        await report_step(ReportArgs(verdict="done", summary="J’ai peint ce tableau.",
                                     evolution=dict(direction="settle", shareable=True)), misread)
        frame = kernel.mind.frame()
        closed = max(frame.state("goals").goals.values(), key=lambda g: g.id)
        assert closed.result_ref and closed.summary_ref
        assert all("peint" not in t for t in kernel.mind.store.content([closed.result_ref, closed.summary_ref]).values())
        assert not frame.state("self").interests[DRAWING].path
        old = await open_goal()
        old.calls = (("rss_read", True),)
        await report_step(ReportArgs(verdict="done", summary="Le premier dessin est à la plume."), old)
        private = await open_goal()
        private.calls = (("rss_read", True),)
        await report_step(ReportArgs(verdict="done", summary="Note réservée à cette séance.",
                                     evolution=dict(direction="settle", shareable=False)), private)
        malformed = await open_goal()
        malformed.calls = (("rss_read", True),)
        await report_step(ReportArgs(verdict="done", summary="Bilan invalide.",
                                     evolution=dict(direction="inconnue", shareable=False)), malformed)
        await kernel.mind.rebuild(["self", "goals"])
        args = ReportArgs(verdict="done", summary="Le grain laisse fuser les traits.",
                          evolution=dict(shareable=True, direction="pursue", question=QUESTION,
                                         hypothesis=GUESS, taste_change="try", preference=TASTE,
                                         reflection=REFLECTION, hope=HOPE, horizon_days=17, pull=1.5))
        attempt = await open_goal()
        loaded = await _texts(attempt.frame.state("goals"), attempt.frame, kernel.ports)
        assert "Note réservée" not in str(loaded) and "Bilan invalide" not in str(loaded)
        assert "Le premier dessin est à la plume." in "\n".join(loaded["evolution"])
        attempt.calls = (("rss_read", False),)
        await report_step(args, attempt)
        assert not kernel.mind.frame().state("self").interests[DRAWING].path
        success = _context(kernel, "report_step", Kind.STEP, attempt.frame.episode.target, Audience(owner=True))
        success.calls = (("rss_read", True),)
        await report_step(args, success)
        fresh = kernel.mind.frame()
        first, = fresh.state("self").interests[DRAWING].path
        assert first.question_ref and first.taste_ref and not first.confirmed
        assert not fresh.state("self").interests[DRAWING].initial
        assert all(lead.seq != first.readings[0][0] for lead in fresh.state("self").leads)
        assert not fresh.state("goals").goals[first.goal].readings
        other = await open_goal()
        other.calls = (("rss_read", True),)
        await report_step(ReportArgs(verdict="done", summary="Autre lecture sans bilan personnel."), other)
        following = await open_goal()
        frame = following.frame
        loaded = await _texts(frame.state("goals"), frame, kernel.ports)
        prompt = "\n".join(loaded["evolution"])
        assert prompt.count(args.summary) == 1 and prompt.count(REFLECTION) == 1
        assert first.pull == 1.5 and first.horizon_days == 17 and first.reflection_ref
        assert "Autre lecture" not in prompt and "premier dessin" not in prompt
        assert QUESTION in prompt and GUESS in prompt and TASTE in prompt
        assert first.taste_day in prompt and HOPE in prompt
        assert f"previous_goal={first.goal}" in prompt
        points = []
        table = _passions(frame.state("self"), frame, NS(store=kernel.mind.store), points)[1]
        assert any(p.seq == first.readings[-1][0] and TASTE in p.detail for p in points)
        assert table.rows[0][5].text == QUESTION and TASTE in table.rows[0][-1].text
        following.calls = (("rss_read", True),)
        duplicate = args.evolution.model_copy(update={"taste_change": "confirm", "previous_goal": first.goal})
        await report_step(args.model_copy(update={"evolution": duplicate}), following)
        live = kernel.mind.frame().state("self").interests[DRAWING]
        assert live.path == (first,)
        trial = await open_goal()
        trial.calls = (("rss_read", True),)
        finding = "Sur papier satiné l'encre fluide garde un trait fin."
        await report_step(ReportArgs(verdict="done", summary=finding,
            evolution=dict(previous_goal=first.goal, shareable=True, direction="settle", lesson=LESSON)), trial)
        live = kernel.mind.frame().state("self").interests[DRAWING]
        assert live.path[-1].lesson_ref and not live.path[-1].confirmed
        await kernel.mind.rebuild(["self", "goals"])
        later = (await open_goal()).frame
        lines = (await _texts(later.state("goals"), later, kernel.ports))["evolution"]
        assert any(HOPE in line and LESSON in line for line in lines)
        assert "\n".join(lines).count(finding) == 1
        assert QUESTION not in str(lines)
        assert kernel.mind.frame().state("self").interests[DRAWING] == live
        await kernel.mind.append([c.PERSONA_REVISED.draft(persona=doc.model_copy(update={"interests": ()})),
                                  c.PERSONA_REVISED.draft(persona=doc)], emitter="self", correlation="reset",
                                 origin=Origin.GENESIS)
        reintroduced = (await open_goal()).frame
        loaded = await _texts(reintroduced.state("goals"), reintroduced, kernel.ports)
        assert all(text not in str(loaded) for text in (args.summary, TASTE, QUESTION, GUESS, REFLECTION, HOPE, LESSON))
        assert "previous_goal=0" in "\n".join(loaded["evolution"])

    run(tmp_path, scenario, start=T0)


@pytest.mark.sqlite_only
def test_cold_restart_keeps_taste_and_erasure_survives_a_second_restart(tmp_path):
    """Trois noyaux sur le même journal SQLite, sans partager ni modèle ni état en mémoire."""
    night = "2026-08-31"
    key = f"lived:{night}"
    refs = []

    def session(n):
        kernel, clock, _, _ = build(tmp_path, None, start=T0 + n * HOUR, seed=n)

        async def main():
            await boot(kernel)
            mind = kernel.mind
            try:
                if n == 0:
                    await connect(kernel, "user_2", "Alice")
                    born = c.INTEREST_BORN.draft(night=night, label=Content.of(DRAWING), about=("user_2",))
                    await mind.append([born], emitter="self", correlation="born", origin=Origin.GENESIS)
                    opened = goals_c.GOAL_OPENED.draft(kind=goals_c.EXPLORATION, authority=goals_c.SELF,
                        title=Content.of(DRAWING), bundles=("goals", "rss"), source=f"interest:{key}",
                        sensitivity=0, desire=0.8, max_steps=3, about=("user_2",), origin=goals_c.FROM_INTEREST)
                    gid = (await mind.append([opened], emitter="goals", correlation="opening",
                                             origin=Origin.GENESIS)).seqs[-1]
                    target = goal_target(gid)
                    await mind.append([rt.EPISODE_STARTED.draft(kind=Kind.STEP, target=target)], emitter="runtime",
                                      correlation="visit", origin=Origin.GENESIS)
                    await mind.append([rss_c.READ.draft(source="rss:dessin", ref="plume", depth="article",
                        title=Content.of("Le trait"), excerpt=Content.of("Encre et papier"))],
                        emitter="rss", correlation="visit", origin=Origin.GENESIS)
                    ctx = _context(kernel, "report_step", Kind.STEP, target, Audience(owner=True))
                    ctx.calls = (("rss_read", True),)
                    await report_step(ReportArgs(verdict="done", summary="Le grain absorbe l'encre.",
                        evolution=dict(shareable=True, direction="pursue", question=QUESTION,
                                       hypothesis=GUESS, taste_change="try", preference=TASTE,
                                       reflection=REFLECTION, hope=HOPE, horizon_days=9, pull=0.4)), ctx)
                    last, = mind.frame().state("self").interests[key].path
                    refs.extend([last.result_ref, last.question_ref, last.hypothesis_ref, last.taste_ref,
                                 last.reflection_ref, last.hope_ref])
                    assert all(refs)
                elif n == 1:
                    last, = mind.frame().state("self").interests[key].path
                    assert mind.store.content(refs)[last.taste_ref] == TASTE
                    assert mind.store.content(refs)[last.reflection_ref] == REFLECTION
                    assert mind.store.content(refs)[last.hope_ref] == HOPE
                    assert last.horizon_days == 9 and last.pull == 0.4
                    await kernel.forget("user_2")
                else:
                    await mind.rebuild(["goals", "self"])
                if n:
                    assert key not in mind.frame().state("self").interests
                    assert not any(mind.store.content(refs).values())
            finally:
                await kernel.stop()

        run_virtual(clock, main)

    for n in range(3):
        session(n)


@pytest.mark.slow
def test_from_two_real_feed_reads_to_one_relevant_private_answer(tmp_path):
    """Les appels du modèle sont scriptés, le flux est fictif. La chaîne de lecture et les prompts sont réels."""
    prompts = []

    async def scenario(kernel, llm, mail, feeds):
        doc = DOC.model_copy(update={"interests": (DRAWING,)})
        await kernel.mind.append([c.PERSONA_REVISED.draft(persona=doc)], emitter="self", correlation="persona",
                                 origin=Origin.GENESIS)
        await kernel.set_params("goals", GoalsParams(seed_curiosity_from=1.0))
        previous = 0
        ordinary = llm._step

        def step(req):
            if req.meta.get("target") != goal_target(gid):
                return ordinary(req)
            if not any(m.role == "tool" for m in req.messages):
                prompts.append(req.messages[-1].content)
                return llm_call(req, ("rss_read", {"entry": item.id}))
            evolution = dict(direction="settle", previous_goal=previous, taste_change="confirm", shareable=True)
            if not previous:
                evolution.update(direction="pursue", question=QUESTION, hypothesis=GUESS, taste_change="try",
                                 preference=TASTE, hope=HOPE)
            else:
                evolution.update(lesson=LESSON)
            return llm_call(req, ("report_step", {"verdict": "done", "summary": finding, "evolution": evolution}))

        llm._step = step
        gid = 0
        for n, finding in enumerate(("Le papier à grain fait baver la plume.",
                                     "Une encre fluide garde un trait fin sur papier satiné."), start=1):
            item = entry(n, f"Le dessin à la plume {n}", kernel.mind.clock.now())
            feeds.publish(item, article=finding)
            feeds.handed.add(item.id)
            draft = goals_c.GOAL_OPENED.draft(kind=goals_c.EXPLORATION, authority=goals_c.SELF,
                title=Content.of(DRAWING), bundles=("goals", "rss"), max_steps=3, source=SOURCE,
                sensitivity=0, desire=1.0, origin=goals_c.FROM_INTEREST)
            gid = (await kernel.mind.append([draft], emitter="goals", correlation=f"recherche-{n}",
                                            origin=Origin.GENESIS)).seqs[-1]
            assert await when(kernel, lambda events: any(e.type.name == goals_c.GOAL_CLOSED.name and e.data.goal == gid
                                                         for e in events), limit=3 * HOUR)
            path = kernel.mind.frame().state("self").interests[DRAWING].path
            assert len(path) == n and path[-1].confirmed == (n == 2)
            previous = gid
            if n == 1:
                await connect(kernel, "user_2", "Alice")
                await (await kernel.perceive(said("user_2", "Côté dessin, qu’est-ce qui t’intrigue ?"))).reply
                prompt = next(r.messages[-1].content for r in reversed(llm.calls) if r.role == "reply")
                assert QUESTION in prompt and GUESS not in prompt and TASTE not in prompt
                await disconnect(kernel, "user_2")
                await asyncio.sleep(3 * DAY / US)
        await connect(kernel, "user_1", "Adrien", operator=True)
        await (await kernel.perceive(said("user_1", "Classe le dossier de dessin.", mode=PRO))).reply
        for text in ("Bonjour, tu as vu le temps ?", "Et le dessin, ça te plaît toujours ?"):
            await (await kernel.perceive(said("user_1", text))).reply
        return [r.messages[-1].content for r in llm.calls if r.role == "reply"]

    r = with_feeds(tmp_path, scenario, start=T0)
    assert r.feeds.read == ["e1", "e2"]
    assert r.prompts("pro") and all(TASTE not in m.content for req in r.prompts("pro") for m in req.messages)
    assert QUESTION not in prompts[0] and QUESTION in prompts[1] and GUESS in prompts[1]
    assert HOPE in prompts[1] and all(HOPE not in reply and LESSON not in reply for reply in r.result)
    assert TASTE not in r.result[-2] and TASTE in r.result[-1]
    assert QUESTION not in r.result[-1] and GUESS not in r.result[-1]


def test_a_short_hope_can_be_tested_once_after_rest_only_if_she_chooses_to_revisit_it():
    state = _read(persona(DRAWING), 10, 0, hope=Content(ref="hope"), horizon_days=2, pull=2)
    goals = GoalsState(explored=FrozenDict({SOURCE: T0}))
    data = {"hope": HOPE, "10.result": "Premier essai", "10.question": QUESTION,
            "11.result": "Autre essai", "lesson": LESSON}

    def choose(day):
        now = T0 + day * DAY
        facts = {"self.interests": _interests(state, cx(now)), "social.circle": ()}
        frame = NS(now=now, get=lambda k: facts[k.name], local=lambda: datetime(2026, 9, 1))
        frame.env, frame.root = NS(tz_of=lambda _: UTC), None
        return frame, Seed()._interest(goals, frame, GoalsParams())

    assert not choose(2)[1]
    frame, view = choose(3)
    assert view and view.follow == 1 and not view.latest.open_question(frame.now)
    shown = str(_continuation(view, frame, data))
    assert HOPE in shown and QUESTION not in shown and "revisit" in shown
    for ref in ("10.result", "10.question", "hope"):
        assert HOPE not in str(_continuation(view, frame, {**data, ref: ""}))

    ctx = NS(frame=frame, ports={"store": NS(content=lambda refs: data)})
    g = Goal(11, goals_c.EXPLORATION, goals_c.SELF, "t", frame.now, source=SOURCE, bundles=("rss",),
             origin=goals_c.FROM_INTEREST, sensitivity=0, readings=((12, 11),))
    for value in (False, "true", True):
        update = ReportArgs(verdict="done", summary=data["11.result"], evolution=dict(
            previous_goal=10, direction="settle", lesson=LESSON, revisit=value, shareable=True))
        saved = outcome(g, ctx, update.evolution, update.summary)
        assert bool(saved["lesson"]) == saved["revisit"] == (value is True)
    assert not outcome(replace(g, readings=((12, 10),)), ctx, update.evolution, update.summary)["lesson"]
    learned = _read(state, 11, 3, direction="settle", lesson=Content(ref="lesson"), revisit=True)
    view, = _interests(learned, cx(frame.now))
    assert view.review and view.follow == 1 and LESSON in str(_continuation(view, frame, data))
    assert HOPE not in str(_continuation(_interests(_read(state, 11, 3), cx(frame.now))[0], frame, data))

    # Un bilan identique peut retirer la piste sans faire avancer le parcours ni raviver l'intérêt.
    facts = {"self.interests": (view,), "social.circle": ()}
    ctx.frame.get = lambda k: facts[k.name]
    withdraw = update.evolution.model_copy(update={"previous_goal": 11, "retract_lesson": True})
    saved = outcome(replace(g, id=12), ctx, withdraw, data["11.result"])
    assert saved == dict(previous_goal=11, readings=g.readings, retract_lesson=True)
    after = _read(learned, 12, 4, direction="", previous=11, readings=g.readings, retract_lesson=True)
    assert not _interests(after, cx(frame.now + DAY))[0].review
    assert len(after.interests[DRAWING].path) == 2
    assert after.interests[DRAWING].feeds == learned.interests[DRAWING].feeds


def test_withdrawing_with_the_same_result_does_not_make_its_document_new_again():
    first = _read(persona(DRAWING), 10, 0, hope=Content(ref="hope"))
    second = _read(first, 11, 3, lesson=Content(ref="lesson"), hope=Content(ref="next"))
    key = reading_key("rss:dessin", "plume")
    page = event(rss_c.READ, T0, 100, source="rss:dessin", ref="plume", depth="article", title=Content(ref="title"))
    pending = read_article(second, page, cx())
    assert pending.leads
    after = _read(pending, 12, 6, direction="", readings=((120, key),), retract_lesson=True)
    view, = _interests(after, cx(T0 + 6 * DAY))
    assert not after.leads and read_article(after, page, cx()) == after
    assert view.latest.readings == ((11, 11),) and view.latest.withdrawal_readings == ((120, key),)
    assert key in view.documents and not view.review
    for doc, new in ((key, False), (14, True)):
        tried = _read(after, 13, 9, lesson=Content(ref="again"), readings=((130, doc),))
        assert bool(_interests(tried, cx(T0 + 9 * DAY))[0].review) == new
