"""À la suite de sa réponse, une initiative peut encore retrouver les sources de celle-ci (ADR 0441)."""

import asyncio

from mika.contracts import expression as ex
from mika.contracts import memory as mc
from mika.contracts import runtime as rt
from mika.faculties.memory import recall
from mika.faculties.memory.params import MemoryParams
from mika.kernel.clock import DAY, US
from mika.kernel.events import Content, Origin, VoiceProvenance
from mika.kernel.frame import Audience, EpisodeRef
from mika.kernel.state import FrozenDict
from mika.ports.llm import LLMResponse
from mika.sim.clock import run_virtual
from mika.vocab.episodes import Kind
from tests.fixtures.mika import at_paris, boot, build, connect


def test_a_recent_private_reply_is_a_pointer_never_a_permission_or_a_loop(tmp_path):
    who, other = "user_2", "user_3"
    kernel, clock, _, _ = build(tmp_path, lambda _: LLMResponse("[SILENCE]"), start=at_paris(2026, 10, 6, 10))
    mind = kernel.mind

    async def shown(target=who, room=None):
        ep = EpisodeRef("test", Kind.INITIATIVE, target)
        aud = Audience(private_ok=not room, public=bool(room), person=target, room=room)
        frame = mind.frame(episode=ep, audience=aud)
        found = await recall._recall(frame.state("memory"), frame, kernel.ports)
        return [r.item.id for r in found.memories]

    async def scenario():
        await boot(kernel)
        try:
            await kernel.set_params("memory", MemoryParams(person_recall_days=1, max_person_items=1))
            for person, name in ((who, "Alice"), (other, "Inès")):
                await connect(kernel, person, name)
            drafts = [mc.REMEMBERED.draft(text=Content.of(text), importance=0.8, sensitivity=2,
                                          about=(p,), heard_by=(p,), told_by=(p,), secret=secret)
                      for p, text, secret in ((who, "La roue avance par à-coups.", False),
                                              (who, "Elle garde un carnet secret.", True),
                                              (other, "Elle a choisi un livre.", False))]
            ids = (await mind.append(drafts, emitter="memory", correlation="souvenirs", origin=Origin.GENESIS)).seqs
            await asyncio.sleep(2 * DAY / US)
            assert not await shown()

            async def speak(kind=Kind.REPLY, text="La roue avance par à-coups, le carnet secret et le livre choisi.", **kw):
                draft = rt.UTTERANCE.draft(kind=kind, text=Content.of(text), target=who,
                                           tracked=True, provenance=tuple(mc.provenance_of(i) for i in ids),
                                           voice=VoiceProvenance(call_id="v", role="reply", model="m", persona_hash=""),
                                           channel="web", **kw)
                seq, = (await mind.append([draft], emitter="runtime", correlation="réponse", origin=Origin.KERNEL)).seqs
                assert not await shown()
                await mind.append([ex.HANDED_OVER.draft(utterance=seq)], emitter="expression",
                                  correlation="remise", origin=Origin.GENESIS)
                return seq

            await speak(text="Je suis contente de te revoir.")
            assert not await shown()
            await speak(floor=3)
            assert not await shown()
            reply = await speak()
            assert await shown() == [ids[0]]
            assert not await shown(other) and not await shown(room="salon")

            def follow_up(seq):
                aud = Audience(private_ok=True, public=False, person=who)
                ep = EpisodeRef("test", Kind.REPLY, who, attrs=FrozenDict({"reply_to": seq + 2}))
                frame = mind.frame(episode=ep, audience=aud)
                assert recall._previous_sources(frame, mind.store, 0) == set(ids)
                assert not recall._previous_sources(frame, mind.store, frame.now + DAY)

            follow_up(reply)
            initiative = await speak(Kind.INITIATIVE)
            assert not await shown()
            follow_up(initiative)
            await asyncio.sleep(3600)
            await speak(text="Je suis contente de te revoir.")
            assert not await shown()
            await speak(text="Je repensais aux roues.")
            assert await shown() == [ids[0]]
            await asyncio.sleep(DAY / US)
            await speak(text="Ces roues m’intriguent toujours.")
            assert not await shown()
            await speak()
            assert await shown() == [ids[0]]
            await mind.append([mc.RETRACTED.draft(item=ids[0])], emitter="memory",
                              correlation="retrait", origin=Origin.GENESIS)
            assert not await shown()
        finally:
            await kernel.stop()

    run_virtual(clock, scenario)
