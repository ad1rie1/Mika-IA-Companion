"""Relire un téléphone sans se répéter (ADR 0386) : elle relit une conversation par morceaux, et voit à chaque
morceau ce que cette conversation lui a déjà appris — jamais ce que l'un lui a confié sans l'autre."""

from __future__ import annotations

from mika.contracts import memory as mc
from mika.faculties.memory.conversation import Conversation, Line, Speaker
from mika.faculties.memory.shown import kept_memories, known_beliefs, may_show
from mika.faculties.memory.speakers import People
from mika.kernel.clock import MINUTE
from mika.kernel.events import Content, Origin
from mika.ports.vectors import VectorItem
from mika.vocab.phrasebook import phrase
from tests.unit.test_knowledge_coherence import Frame, Store, index
from tests.unit.test_phone import Model, journal, live, message, sleep

LEA, MAX, ADRIEN = "phone:aa:léa", "phone:bb:max", "user_1"
SPEAKERS = (Speaker("P1", LEA, "Léa"), Speaker("P2", ADRIEN, "Adrien"))
PHONE = Conversation("relayed:user_1:t1", SPEAKERS, (Line(500, Frame.now, "Léa [P1]", "le colis est arrivé !", LEA),),
                     room="relayed:t1", relayed=ADRIEN, heading="…")


def _memory(text: str, *, told: tuple[str, ...], heard: tuple[str, ...], sensitivity: int = 2, **extra):
    return mc.REMEMBERED.draft(text=Content.of(text), about=(LEA,), told_by=told, heard_by=heard,
                               sensitivity=sensitivity, **extra)


# ── ce qui peut se montrer ───────────────────────────────────────────────


def test_a_phone_shows_what_both_know_and_never_what_one_confided_alone():
    def shown(tellers: set[str], heard: set[str] = frozenset()) -> bool:
        return may_show(PHONE, anodyne=False, tellers=tellers, heard=heard)

    assert shown({LEA, ADRIEN}, {LEA, ADRIEN})  # un message de Léa, qu'Adrien lui montre
    assert shown({ADRIEN}, {LEA, ADRIEN})  # un message d'Adrien à Léa
    assert not shown({ADRIEN}, {ADRIEN})  # Adrien le lui a dit en tête-à-tête
    assert not shown({LEA}, {LEA})  # Léa le lui a dit elle-même : Adrien n'en sait rien
    assert not shown({MAX, ADRIEN}, {MAX, ADRIEN})  # une autre conversation du même téléphone
    assert may_show(PHONE, anodyne=True, tellers={MAX})  # l'anodin, toujours


def test_a_private_thread_and_a_room_keep_their_rules():
    private = Conversation("private:user_1", SPEAKERS[1:], ())
    room = Conversation("room:salon", SPEAKERS, (), room="salon")
    assert may_show(private, anodyne=False, tellers={ADRIEN})
    assert not may_show(private, anodyne=False, tellers={LEA, ADRIEN})
    assert not may_show(room, anodyne=False, tellers={LEA, ADRIEN}, heard={LEA, ADRIEN})


async def test_the_memories_shown_are_those_of_this_conversation():
    db = Store()
    both = (LEA, ADRIEN)
    db.put(_memory("J'ai lu que Léa attend un colis de Lyon", told=both, heard=both), 1)
    db.put(_memory("Adrien m'a dit que Léa l'inquiète", told=(ADRIEN,), heard=(ADRIEN,)), 2)
    db.put(_memory("J'ai lu que Léa déménage", told=both, heard=both), 3)
    db.put(_memory("J'ai repensé à Léa", told=both, heard=both, internal_only=True), 4)
    vectors = await index(db, [VectorItem(1, mc.EPISODE_MEMORY, "J'ai lu que Léa attend un colis de Lyon", (LEA,))])
    found = await kept_memories(db, vectors, PHONE)
    assert [i for i, _ in found] == [1, 3]  # le plus proche d'abord, puis les derniers
    assert [i for i, _ in await kept_memories(db, None, PHONE)] == [3, 1]  # sans index : les derniers
    own = Conversation("private:user_1", SPEAKERS[1:], PHONE.lines)
    assert await kept_memories(db, vectors, own) == []  # ses propres conversations ne changent pas
    db.conn.close()


async def test_a_belief_confided_alone_stays_out_of_the_phone():
    db = Store()
    texts = {1: "Léa attend un colis", 2: "Léa boude Adrien pour le colis"}
    db.put(mc.BELIEVED.draft(text=Content.of(texts[1]), about=(LEA,), told_by=(LEA, ADRIEN), heard_by=(LEA, ADRIEN),
                             sensitivity=2), 1)
    db.put(mc.BELIEVED.draft(text=Content.of(texts[2]), about=(LEA,), told_by=(ADRIEN,), heard_by=(ADRIEN,),
                             sensitivity=2), 2)
    vectors = await index(db, [VectorItem(i, mc.BELIEF, t, (LEA,)) for i, t in texts.items()])
    people = People.of(SPEAKERS, {}, "Mika", scope=PHONE.key)
    assert [i for i, _ in await known_beliefs(db, vectors, PHONE, people, {})] == [1]
    db.conn.close()


# ── d'un morceau à l'autre ───────────────────────────────────────────────


def parcel(prompt: str) -> dict:
    """Le premier morceau donne un souvenir, une croyance et un moment ; le suivant, rien."""
    if "Il est arrivé" in prompt:
        return {}
    seq = int(prompt.split("[#", 1)[1].split("]", 1)[0])
    common = {"personnes": ["P1"], "messages": [seq], "sensibilite": "personnel"}
    return {"souvenirs": [{"texte": "J'ai lu que Léa attend un colis de Lyon", "importance": 2, **common}],
            "croyances": [{"texte": "Léa a commandé un vélo", "origine": "observé", **common}]}


def test_the_next_piece_of_a_conversation_shows_what_the_first_one_left(tmp_path):
    async def scenario(kernel, desk, phone, model):
        await desk.inbox("user_1", {"messages": [message(1, "J'attends mon colis de Lyon, mon vélo !")]})
        await sleep(30 * MINUTE)
        [first] = journal(kernel, mc.REMEMBERED)
        lea = first.data.about[0]
        await kernel.mind.append([mc.REMEMBERED.draft(
            text=Content.of("Adrien m'a dit que Léa l'agace (CANARI)"), about=(lea,), told_by=("user_1",),
            heard_by=("user_1",), sensitivity=2)], emitter="memory", correlation="genese", origin=Origin.GENESIS)
        await desk.inbox("user_1", {"messages": [message(2, "Il est arrivé !", at_us=kernel.mind.clock.now())]})
        await sleep(30 * MINUTE)
        return first, [r.messages[-1].content for r in model.calls if r.role == "extract"]

    first, (before, after) = live(tmp_path, scenario, model=Model(parcel))
    header = phrase("memory.extraction.render.memories")
    assert header not in before
    assert header in after and f"[#{first.seq}] J'ai lu que Léa attend un colis de Lyon" in after
    assert "Léa a commandé un vélo" in after and "CANARI" not in after
