"""De l'envie de raconter au retour d'une personne, en passant par le transport."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace as NS

import pytest

from mika.app.composition import arbitration
from mika.contracts import expression as ex
from mika.contracts import goals as gc
from mika.contracts import memory as mc
from mika.contracts import social as soc
from mika.faculties.agency.commitments import review
from mika.faculties.expression.faculty import ExpressionParams
from mika.faculties.goals.faculty import Goal, GoalsState, Run, _accepted, _set, _uttered, view
from mika.faculties.goals.work import _same_reminder
from mika.faculties.identity import IdentityParams
from mika.faculties.memory import faculty as memory
from mika.faculties.memory.consolidation import _her_lines
from mika.faculties.memory.conversation import Conversation, Line
from mika.kernel.arbitration import Candidate, pool
from mika.kernel.events import Content, Origin
from mika.kernel.state import FrozenDict
from mika.ports.llm import LLMResponse
from mika.runtime.pipeline import EpisodeRequest
from mika.sim.clock import run_virtual
from mika.vocab.episodes import Kind, goal_target
from tests.fixtures.mika import at_paris, befriend, boot, build, connect

PERSON = "user_2"


@pytest.mark.parametrize("said,mentioned,accepted", [
    ("Les plumes des chouettes sont étonnantes.", True, True),
    ("Le battement de leurs ailes est silencieux.", True, True),
    ("Ça a dû te secouer, je reste là.", False, True),
    ("Les plumes des chouettes sont étonnantes.", True, False),
])
def test_a_detour_is_allowed_but_only_a_real_mention_counts(tmp_path, said, mentioned, accepted):
    class Transport:
        async def deliver(self, message):
            return accepted

    kernel, clock, _, _ = build(tmp_path, lambda req: LLMResponse(said), start=at_paris(2026, 10, 6, 14, 0),
                                ports={"delivery": Transport()})

    async def scenario():
        await boot(kernel)
        mind = kernel.mind
        try:
            await kernel.set_params("identity", IdentityParams(owners=(PERSON,)))
            await kernel.set_params("expression", ExpressionParams(murmur_chance=0, murmur_charged_chance=0))
            await befriend(kernel, PERSON, soc.CLOSE)
            await connect(kernel, PERSON, "Alice")
            info = dict(kind=gc.EXPLORATION, authority=gc.SELF, origin=gc.FROM_INTEREST, source="interest:oiseau",
                        title=Content.of("Le plumage des chouettes"), sensitivity=0)
            meta = dict(emitter="goals", correlation="lecture", origin=Origin.GENESIS)
            gid = (await mind.append([gc.GOAL_OPENED.draft(**info)], **meta)).seqs[0]
            result = Content.of("Le battement des ailes est silencieux.")
            await mind.append([gc.GOAL_CLOSED.draft(goal=gid, **info, status=gc.ACHIEVED, result=result,
                                                    notable=0.9)], **meta)
            tag = goal_target(gid)
            args = FrozenDict({"subject": tag, "share": soc.FULL})
            row, = pool([("goals", Candidate(Kind.INITIATIVE, PERSON, gc.DISCOVERY, 4, args))],
                        arbitration(), lambda view: [])
            report = await kernel.lanes.submit(EpisodeRequest(kind=Kind.INITIATIVE, target=PERSON, reason=gc.DISCOVERY,
                                                              subject=tag, selected=row))
            assert report.utterance_seq
            await kernel.effects.drain()
            await asyncio.sleep(1)
            ev = mind.decode(mind.store.get_events([report.utterance_seq])[0])
            assert tag in ev.data.provenance and ev.data.annotation(ex.ADDRESSED) == (tag if mentioned else "")
            receipts = mind.store.latest([ex.HANDED_OVER.name], 1)
            assert bool(receipts) is accepted
            if receipts:
                receipt = mind.decode(receipts[0]).data
                assert receipt.utterance == ev.seq and receipt.subject == (tag if mentioned else "")
            g = mind.frame().state("goals").goals[gid]
            assert g.shared is (mentioned and accepted) and g.spoken == (ev.seq if mentioned else 0)
            assert view(g, ev.at).pending_delivery is (mentioned and not accepted)
            line = Line(ev.seq, ev.at, "Mika", said)
            recalled = _her_lines(mind.store, Conversation("private", (), (line,)))
            assert bool(recalled.lines[0].scopes) is mentioned
        finally:
            await kernel.stop()

    run_virtual(clock, scenario)


def test_an_unseen_result_cannot_validate_a_share():
    args = {"subject": "goal:8", "reason": gc.DISCOVERY, "args": {"share": soc.MENTION}}
    frame = NS(episode=NS(attrs=args, target=PERSON),
               get=lambda key: ("title", "result") if key == gc.SHARE_REFS(8) else NS(name="Alice"))
    texts = {"title": "Le plumage des chouettes", "result": "Le vol est silencieux."}
    for shown in ((), ("goal:8",)):
        proof = review(frame, "C'est silencieux.", shown, lambda refs: {r: texts[r] for r in refs})
        assert proof == {ex.ADDRESSED: ""}


def test_promises_and_reminders_wait_for_their_exact_transport_receipt():
    pending = mc.PendingPromise(7, PERSON, 100, 1)
    promises = memory.MemoryState(promises=FrozenDict({7: pending}), keeping=FrozenDict({"c": (7, 1)}))
    goals = _set(GoalsState(running=FrozenDict({"c": Run(8, "remind")})),
                 Goal(8, gc.REMINDER, gc.USER, "title", 1, owner=PERSON))

    def utterance(proof, shown):
        d = NS(visible=True, target=None, kind=Kind.INITIATIVE, provenance=(shown,),
               annotation={ex.ADDRESSED: proof}.get)
        return NS(seq=17, data=d, correlation="c", at=100)

    promises = memory._uttered(promises, utterance("promise:7", mc.provenance_of(7)), None)
    goals = _uttered(goals, utterance("goal:8", "goal:8"), None)
    assert promises.forwarding[7] == goals.goals[8].spoken == 17
    assert not promises.kept and not goals.goals[8].delivered
    projected = view(goals.goals[8], 100)
    assert projected.pending_delivery and not projected.delivered
    assert not _same_reminder(goals.goals[8], 200).predicate(NS(now=100, get=lambda _: (projected,)))
    for subject in ("goal:8", "promise:7"):
        late = ex.HANDED_OVER.draft(utterance=10, subject=subject)
        assert _accepted(goals, late, None) == goals and memory._accepted(promises, late, None) == promises
        matching = ex.HANDED_OVER.draft(utterance=17, subject=subject)
        assert _accepted(goals, matching, None).goals[8].delivered == (subject == "goal:8")
        updated = memory._accepted(promises, matching, None)
        assert bool(updated.kept) == (subject == "promise:7")
        assert memory._accepted(updated, matching, None) == updated
