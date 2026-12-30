"""Elle sait ce qu'elle a déjà raconté, et à qui (ADR 0367).

Le registre de ce qu'elle a répété (``memory_told``) notait tout ce qu'on lui *montrait* pour parler à quelqu'un :
la règle de qui ferme une porte. Le rappel ne le lisait pas, et elle resservait la même histoire à la même personne.
Il garde maintenant, à part, la dernière fois que sa réponse a vraiment repris le fond d'un élément (``said_at``), et
le rappel le lui dit : un fait vrai, ou rien.
"""

from __future__ import annotations

from sqlalchemy import select

from mika.contracts import expression as ex
from mika.contracts import memory as mc
from mika.contracts import runtime as rt
from mika.faculties.memory import tables as tb
from mika.faculties.memory.faculty import MemoryState
from mika.faculties.memory.params import MemoryParams
from mika.faculties.memory.projections import Chunks, Told, retold, used
from mika.faculties.memory.recall import Recall, Recalled, _exchanges_for, told_here
from mika.faculties.memory.recall_sections import _body, _self_said_section
from mika.faculties.transcript import Thread
from mika.kernel.clock import DAY
from mika.kernel.events import Content, VoiceProvenance
from mika.kernel.frame import Audience
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Verdict
from tests.fixtures.memory import event
from tests.unit.test_knowledge_coherence import FRAME, SALON, Frame, Store
from tests.unit.test_self_said import item

ALICE, BOB = "user_2", "user_3"  # Alice est en face (``Frame``) ; Bob est ailleurs
SKI = "Léa s'est cassé la jambe au ski à Chamonix cet hiver"
TOLD_IT = "Tu sais que Léa s'est cassé la jambe à Chamonix ?"
RAMEN = "J'adore les ramens bien épicés"


def says(target: str, text: str, *provenance: str, tracked: bool = False) -> object:
    """Une réponse visible à ``target``, dont le prompt montrait ``provenance``."""
    return rt.UTTERANCE.draft(kind="REPLY", text=Content.of(text), target=target, visible=True,
                              voice=VoiceProvenance(call_id="t", persona_hash="h", role="reply", model="m"),
                              provenance=provenance, tracked=tracked)


def told_rows(db: Store) -> list[tuple]:
    t = tb.told()
    return db.query(select(t.c.item, t.c.handle, t.c.at, t.c.said_at).order_by(t.c.item, t.c.handle))


def ski(db: Store, seq: int = 5) -> None:
    """Ce que Bob lui a raconté de Léa : Alice n'était pas là."""
    db.put(mc.REMEMBERED.draft(text=Content.of(SKI), about=("user_4",), told_by=(BOB,), heard_by=(BOB,)), seq,
           FRAME.now - 9 * DAY)


def recalled(db: Store, seq: int) -> Recalled:
    it = item(db, seq)
    return Recalled(it, Verdict(True), it.text)


# ── le registre ───────────────────────────────────────────────────────────


def test_telling_takes_more_than_an_allusion():
    """Se servir d'un souvenir (deux mots communs) le renforce ; l'avoir raconté demande d'en reprendre le fond."""
    allusion = "Léa retourne à Chamonix cet hiver, non ?"
    assert used(SKI, allusion) and not retold("Léa s'est cassé la jambe au ski à Chamonix cet hiver, pendant ses "
                                               "vacances avec sa cousine Margaux", allusion)
    assert retold(SKI, TOLD_IT)
    assert retold(RAMEN, "moi j'adore les ramens") and not retold(RAMEN, "j'adore ça")
    assert not retold("", "n'importe quoi") and not retold(SKI, "")


async def test_a_past_exchange_found_by_date_still_needs_an_accepted_quotable_reply():
    db = Store()
    at = FRAME.now - DAY
    question = rt.PERCEPTION_RECEIVED.draft(handle=ALICE, text=Content.of("Que devient Léa après le ski ?"),
                                             channel="web")
    Thread().apply(db, [event(question, 48, at)], "")
    for seq, provenance in ((49, ("veiled:5",)), (50, ())):
        reply = says(ALICE, TOLD_IT, *provenance, tracked=True)
        line = event(reply, seq, at)
        line.data = line.data.model_copy(update={"reply_to": 48})
        Thread().apply(db, [line], "")
        Chunks().apply(db, [line], "")
    for receipt in (None, 49, 50):
        if receipt:
            Thread().apply(db, [event(ex.HANDED_OVER.draft(utterance=receipt), receipt + 10, at)], "")
        exchanges = await _exchanges_for(FRAME, db, None, "On a dit quoi hier ?", "",
                                         Audience(person=ALICE, private_ok=False), MemoryParams())
        assert [x.id for x in exchanges] == ([50] if receipt == 50 else [])


def test_the_register_keeps_when_she_really_told_it_apart_from_when_it_was_shown():
    db = Store()
    ski(db)
    # montré pour parler à Alice, sans qu'elle en dise un mot : la porte se ferme (``at``), rien n'est raconté
    Told().apply(db, [event(says(ALICE, "Ça va, et toi ?", "memory:5"), 50, DAY)], "")
    assert told_rows(db) == [(5, ALICE, DAY, 0)]
    # elle le raconte
    Told().apply(db, [event(says(ALICE, TOLD_IT, "memory:5"), 51, 2 * DAY)], "")
    assert told_rows(db) == [(5, ALICE, 2 * DAY, 2 * DAY)]
    # remontré plus tard sans le redire : la date du récit reste
    Told().apply(db, [event(says(ALICE, "Bonne nuit !", "memory:5"), 52, 3 * DAY)], "")
    assert told_rows(db) == [(5, ALICE, 3 * DAY, 2 * DAY)]
    # à Bob, elle ne l'a jamais raconté : sa ligne est à part
    Told().apply(db, [event(says(BOB, "Salut Bob", "memory:5"), 53, 4 * DAY)], "")
    assert told_rows(db) == [(5, ALICE, 3 * DAY, 2 * DAY), (5, BOB, 4 * DAY, 0)]


def test_tracked_tellings_close_the_door_immediately_but_only_the_exact_receipt_counts_once():
    db = Store()
    ski(db)
    register = Told()
    register.apply(db, [event(says(ALICE, TOLD_IT, "memory:5", tracked=True), 50, DAY),
                        event(says(BOB, TOLD_IT, "memory:5", tracked=True), 51, DAY),
                        event(says(ALICE, "D'accord.", "memory:5", tracked=True), 52, 2 * DAY),
                        event(ex.HANDED_OVER.draft(utterance=52), 53, 2 * DAY)], "")
    assert told_rows(db) == [(5, ALICE, 2 * DAY, 0), (5, BOB, DAY, 0)]
    register.forget(db, BOB, "")
    register.apply(db, [event(ex.HANDED_OVER.draft(utterance=seq), i + 54, i * DAY)
                        for i, seq in enumerate((50, 51, 50), 3)], "")
    assert told_rows(db) == [(5, ALICE, 2 * DAY, 3 * DAY)]
    assert not db.query(select(tb.pending_tellings()))


def test_a_confirmation_after_a_merge_reaches_the_kept_memory_live_and_in_replay():
    history = [event(says(ALICE, TOLD_IT, "memory:6", tracked=True), 51, DAY),
               event(mc.JOINED.draft(night="2026-10-08", pairs=((5, 6),)), 60, 2 * DAY),
               event(ex.HANDED_OVER.draft(utterance=51), 61, 3 * DAY),
               event(says(ALICE, "D'accord.", "memory:5", tracked=True), 62, 4 * DAY)]
    for batches in ([history], [[e] for e in history]):
        db = Store()
        ski(db, 5)
        ski(db, 6)
        for batch in batches:
            Told().apply(db, batch, "")
        assert (5, ALICE, 4 * DAY, 3 * DAY) in told_rows(db)
        assert not db.query(select(tb.pending_tellings()))


def test_what_she_told_of_a_joined_belief_follows_the_one_kept():
    db = Store()
    ski(db, 5)
    ski(db, 6)
    Told().apply(db, [event(says(ALICE, TOLD_IT, "memory:6"), 51, 2 * DAY)], "")
    Told().apply(db, [event(mc.JOINED.draft(night="2026-10-08", pairs=((5, 6),)), 60, 3 * DAY)], "")
    assert (5, ALICE, 2 * DAY, 2 * DAY) in told_rows(db)


def test_a_rebuild_replays_what_she_told_and_its_join_in_one_batch():
    """Une reconstruction applique des centaines d'événements d'un coup : la jointure n'y perd pas les récits du même
    lot, et ce qui la suit s'écrit après elle."""
    history = [event(says(ALICE, TOLD_IT, "memory:6"), 51, 2 * DAY),
               event(mc.JOINED.draft(night="2026-10-08", pairs=((5, 6),)), 60, 3 * DAY),
               event(says(ALICE, "Bonne nuit !", "memory:5"), 61, 4 * DAY)]
    live, rebuilt = Store(), Store()
    for db in (live, rebuilt):
        ski(db, 5)
        ski(db, 6)
    for one in history:
        Told().apply(live, [one], "")
    Told().apply(rebuilt, history, "")
    assert told_rows(rebuilt) == told_rows(live)
    assert (5, ALICE, 4 * DAY, 2 * DAY) in told_rows(rebuilt)


def test_a_join_keeps_the_last_telling_and_the_name_of_either():
    """Elle avait montré l'une à Alice sans nommer personne, et raconté l'autre en nommant Léa : après la jointure,
    Alice sait de qui il s'agit, et elle le lui a déjà raconté."""
    db = Store()
    ski(db, 5)
    ski(db, 6)
    Told().apply(db, [event(says(ALICE, "Ça va, et toi ?", "veiled:5"), 50, 4 * DAY)], "")
    Told().apply(db, [event(says(ALICE, TOLD_IT, "memory:6"), 51, 2 * DAY)], "")
    Told().apply(db, [event(mc.JOINED.draft(night="2026-10-08", pairs=((5, 6),)), 60, 5 * DAY)], "")
    assert (5, ALICE, 4 * DAY, 2 * DAY) in told_rows(db)
    t = tb.told()
    assert db.query(select(t.c.veiled).where(t.c.item == 5, t.c.handle == ALICE)) == [(0,)]


# ── ce que le rappel lui en dit ───────────────────────────────────────────


def test_she_knows_what_she_already_told_the_one_in_front_of_her():
    db = Store()
    ski(db)
    recall = Recall(memories=[recalled(db, 5)])
    assert told_here(FRAME, db, recall) == {}  # jamais raconté à Alice : rien, pas même « pas encore »
    Told().apply(db, [event(says(ALICE, "Ça va, et toi ?", "memory:5"), 50, FRAME.now - 5 * DAY)], "")
    assert told_here(FRAME, db, recall) == {}  # seulement montré
    Told().apply(db, [event(says(ALICE, TOLD_IT, "memory:5"), 51, FRAME.now - 3 * DAY)], "")
    recall.told = told_here(FRAME, db, recall)
    assert recall.told == {5: FRAME.now - 3 * DAY}
    body = _body(recall, FRAME, witness=False)
    assert phrase("memory.recall.told_them", age=mc.age_words(FRAME.now - 3 * DAY, FRAME.now)) in body.content
    assert "il y a 3 jours" in body.content.splitlines()[-1]


def test_what_she_told_bob_is_not_told_to_alice():
    db = Store()
    ski(db)
    Told().apply(db, [event(says(BOB, TOLD_IT, "memory:5"), 51, FRAME.now - 3 * DAY)], "")
    recall = Recall(memories=[recalled(db, 5)])
    assert told_here(FRAME, db, recall) == {}
    assert phrase("memory.recall.told_them", age="").strip() not in _body(recall, FRAME, witness=False).content


def test_what_the_person_said_herself_is_never_told_to_her():
    """Ce qu'Alice lui a dit, ou ce qui s'est dit devant elle : elle le sait, ce n'est pas « raconté »."""
    db = Store()
    db.put(mc.REMEMBERED.draft(text=Content.of(SKI), about=("user_4",), told_by=(ALICE,), heard_by=(ALICE,)), 5,
           FRAME.now - 9 * DAY)
    Told().apply(db, [event(says(ALICE, TOLD_IT, "memory:5"), 51, FRAME.now - 3 * DAY)], "")
    assert told_here(FRAME, db, Recall(memories=[recalled(db, 5)])) == {}


def test_in_a_room_nothing_says_to_whom():
    db = Store()
    ski(db)
    Told().apply(db, [event(says(ALICE, TOLD_IT, "memory:5"), 51, FRAME.now - 3 * DAY)], "")
    assert told_here(Frame(audience=SALON), db, Recall(memories=[recalled(db, 5)])) == {}
    assert told_here(Frame(room="salon"), db, Recall(memories=[recalled(db, 5)])) == {}


def test_what_she_said_of_herself_says_whether_this_person_heard_it():
    db = Store()
    # dit devant Alice : elle l'a entendu ce jour-là
    db.put(mc.BELIEVED.draft(text=Content.of(RAMEN), about_self=True, durable=True, heard_by=(ALICE,)), 7,
           FRAME.now - 6 * DAY)
    # dit devant Bob seulement
    db.put(mc.BELIEVED.draft(text=Content.of("Je déteste le fenouil cuit"), about_self=True, durable=True,
                             heard_by=(BOB,)), 8, FRAME.now - 6 * DAY)
    recall = Recall(self_said=[item(db, 7), item(db, 8)])
    recall.told = told_here(FRAME, db, recall)
    assert recall.told == {7: FRAME.now - 6 * DAY}
    first, second = _self_said_section(MemoryState(), FRAME, {"recall": recall}).content.splitlines()
    age = mc.age_words(FRAME.now - 6 * DAY, FRAME.now)
    assert first == phrase("memory.self_said.line_them", text=RAMEN, age=age)
    assert second == phrase("memory.self_said.line", text="Je déteste le fenouil cuit", age=age)
    # elle le redit à Alice plus tard : la dernière fois compte
    Told().apply(db, [event(says(ALICE, "Moi je déteste le fenouil cuit, tu sais", "memory:8"), 60,
                            FRAME.now - DAY)], "")
    assert told_here(FRAME, db, recall) == {7: FRAME.now - 6 * DAY, 8: FRAME.now - DAY}
