"""Ce qui naît de ses souvenirs en garde les sources : un portrait ne valide pas le contraire de ce qu'on lui a dit,
une réflexion hérite de la permission de sa confidence, deux témoignages identiques partagent une ligne et gardent
leurs deux sources."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace as NS

from mika.contracts import attention as ac
from mika.contracts import memory as mc
from mika.faculties.memory.faculty import MemoryState, _digested, _rethought
from mika.faculties.memory.night import Reflect
from mika.faculties.memory.recall import Recalled, _add_recalled
from mika.faculties.memory.salience import Item, Verdict
from mika.faculties.social.profile import grounded
from mika.kernel.clock import DAY
from mika.kernel.events import Content, Origin
from mika.sim.clock import run_virtual
from tests.fixtures.memory import Script
from tests.fixtures.mika import boot, build, connect, said


def test_profiles_do_not_validate_opposite_relationship_status():
    assert grounded("Alice est célibataire.", ["alice est mariee."]) == ""
    assert grounded("Alice est mariée.", ["alice est mariee."]) == "Alice est mariée."
    assert grounded("Alice est mariée.", ["alice n'est pas mariee."]) == ""


# ── la nuit, une pensée renforce le souvenir d'où elle vient (ADR 0388) ───


async def rethink(kernel, thought: int, process: Reflect | None = None) -> list:
    """La nuit, cette pensée-là pesait encore : ce que ``memory.reflect`` en écrit."""
    saved: list = []

    async def emit(*drafts):
        saved.extend(drafts)

    await (process or Reflect()).run(NS(frame=kernel.mind.frame(), state=MemoryState(reflections=(thought,)),
                                        ports={"store": kernel.mind.store}, emit=emit))
    return saved


async def put(kernel, draft, emitter: str = "memory") -> int:
    return (await kernel.mind.append([draft], emitter=emitter, origin=Origin.GENESIS, correlation="genese")).seqs[0]


def lived(text: str, **more):
    return mc.REMEMBERED.draft(text=Content.of(text), about=("user_2",), told_by=("user_2",), heard_by=("user_2",), **more)


def thinking(text: str, **more):
    return ac.THOUGHT_BORN.draft(text=Content.of(text), about=("user_2",), emotion="sad", intensity=.8,
                                 **{"origin": ac.CONCERN, **more})


def nights(tmp_path, scenario):
    kernel, clock, _, _ = build(tmp_path, Script())

    async def main():
        await boot(kernel)
        await connect(kernel, "user_2", "Alice")
        out = await scenario(kernel)
        await kernel.stop()
        return out

    return run_virtual(clock, main)


def test_a_night_thought_strengthens_the_memory_it_comes_from_and_writes_no_copy(tmp_path):
    async def scenario(kernel):
        memory = await put(kernel, lived("J'ai consolé Alice : son chat est mort", importance=0.5))
        before = kernel.mind.store.query_mind("SELECT touched_at, importance FROM memory_items")[0]
        thought = await put(kernel, thinking("Alice a perdu son chat", source=memory), "attention")
        (draft,) = await rethink(kernel, thought)
        await kernel.mind.append([draft], emitter="memory", origin=Origin.PROCESS, correlation="nuit")
        rows = kernel.mind.store.query_mind("SELECT id, touched_at, importance, secret, sensitivity FROM memory_items")
        return memory, thought, draft, before, rows

    memory, thought, draft, before, rows = nights(tmp_path, scenario)
    assert (draft.type.name, draft.data.item, draft.data.thoughts) == (mc.REINFORCED.name, memory, (thought,))
    [(item, touched, importance, secret, sensitivity)] = rows  # un seul souvenir, sans copie
    assert item == memory and touched >= before[0] and importance > before[1]
    assert (secret, sensitivity) == (0, 1)  # à qui il peut se dire n'a pas bougé


def test_a_thought_of_an_exchange_finds_the_memory_kept_from_the_same_message(tmp_path):
    """La pensée cite le message d'Alice, ou une croyance qui en vient ; la relecture en a gardé un souvenir."""
    async def scenario(kernel):
        heard = await kernel.perceive(said("user_2", "mon chat est mort ce matin"))
        await put(kernel, lived("Alice m'a parlé de son travail", sources=(1,)))
        memory = await put(kernel, lived("J'ai consolé Alice : son chat est mort", sources=(heard.seq,)))
        belief = await put(kernel, mc.BELIEVED.draft(text=Content.of("Le chat d'Alice est mort"), about=("user_2",),
                                                     told_by=("user_2",), sources=(heard.seq,)))
        straight = await put(kernel, thinking("Alice est triste", source=heard.seq), "attention")
        through = await put(kernel, thinking("Le chat d'Alice est mort", source=belief), "attention")
        return memory, [[d.data.item for d in await rethink(kernel, t)] for t in (straight, through)]

    memory, found = nights(tmp_path, scenario)
    assert found == [[memory], [memory]]  # jamais la croyance : y repenser ne la rend pas plus vraie


def test_a_thought_that_comes_from_no_memory_leaves_nothing(tmp_path):
    async def scenario(kernel):
        heard = await kernel.perceive(said("user_2", "coucou"))
        alone = await put(kernel, thinking("Personne ne m'a parlé ce soir", origin=ac.ALONE), "attention")
        unkept = await put(kernel, thinking("Alice est passée", source=heard.seq), "attention")
        process = Reflect()
        out = [await rethink(kernel, t, process) for t in (alone, unkept)]
        waiting = process.next_due(MemoryState(reflections=(alone, unkept)), kernel.mind.frame(), None)
        return out, waiting

    assert nights(tmp_path, scenario) == ([[], []], None)  # suivies une fois, sans y revenir


def test_a_night_keeps_only_its_own_strong_thoughts_until_they_reach_their_memory():
    def digested(*items):
        return NS(data=NS(night="2026-10-11", items=tuple(NS(thought=t, reflective=r) for t, r in items)))

    state = _digested(MemoryState(reflections=(3,)), digested((7, True), (8, False), (9, True)), NS(params=None))
    assert state.reflections == (7, 9)
    assert _rethought(state, NS(data=NS(thoughts=(7,))), None).reflections == (9,)
    assert _rethought(state, NS(data=NS(thoughts=())), None) is state  # on le lui a redit : rien à voir


def test_identical_visible_claims_share_a_line_but_keep_both_sources():
    values = dict(id=1, kind=mc.BELIEF, text='Le concert est samedi.', about=('user_2',), sensitivity=0,
                  importance=.5, confidence=.7, origin='told', source=None, emotion=None,
                  born_at=DAY, touched_at=DAY, recalled_at=0, recalls=0, status='active')
    first = Item(**values, told_by=('user_3',))
    second = replace(first, id=2, told_by=('user_4',))
    bucket = []
    for item in (first, second):
        _add_recalled(bucket, Recalled(item, Verdict(True), item.text), 5)
    assert len(bucket) == 1 and bucket[0].evidence == (1, 2)
