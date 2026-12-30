"""Les fils des moments (ADR 0079) : un moment de la vie de quelqu'un garde son identité quand il est reporté, quand
la personne le redit elle-même, quand il revient chaque année, et quand une situation finie recommence.

Avant, chaque nouvelle notation était un autre moment (son ``seq``) : ce qu'elle en avait dit (« bonne chance pour
demain ») était rangé sous l'ancien numéro — redit par la personne le même soir, l'encouragement repartait ; un
suivi jugé sur l'ancien numéro, remplacé entre-temps, se perdait ; « il est de nouveau malade » ouvrait une situation
sans rien savoir de la précédente. Chaque cible échoue sur l'arbre d'avant ; les contrôles montrent qu'un moment
vraiment déplacé garde son propre encouragement.

Une situation qui dure se suit tant qu'on en parle (ADR 0364), pas depuis son début : « mon père est en chimio
depuis deux mois », dit aujourd'hui, se suit à partir d'aujourd'hui.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.app.composition import arbitration
from mika.contracts import expression as ex
from mika.contracts import memory as memory_c
from mika.contracts import others as others_c
from mika.contracts import runtime as rt
from mika.contracts import social as social_c
from mika.faculties.memory import kept, shown
from mika.faculties.memory.conversation import Conversation, render
from mika.faculties.memory.extraction import Extraction, XEvenement
from mika.faculties.memory.faculty import (
    MemoryState,
    _followed,
    _guided,
    _life_recalled,
    _noted,
    moment_thread,
)
from mika.faculties.memory.life import Follow, _told_about, open_moment, still_followed
from mika.faculties.memory.life_archive import for_people, recall_life
from mika.faculties.memory.params import MemoryParams
from mika.faculties.memory.speakers import People
from mika.faculties.needs import NeedsParams
from mika.faculties.others.initiative import _cheer, _follow_up
from mika.faculties.transcript import Thread
from mika.kernel.arbitration import pool
from mika.kernel.clock import DAY, HOUR, US
from mika.kernel.events import Content, Origin, VoiceProvenance
from mika.kernel.guards import check, combine
from mika.ports.llm import LLMResponse, ToolCall
from mika.sim.clock import run_virtual
from tests.fixtures.mika import at_paris, befriend, boot, build, said
from tests.unit.test_knowledge_coherence import ALICE, FRAME, Frame, Store, alice_says, drafts

MONDAY = at_paris(2026, 10, 5, 8, 45)
SAM = "ext_1"
CX = NS(params=None, facts=NS(get=lambda _ref: None))


def _event(draft, seq, at):
    return NS(type=draft.type, data=draft.data, seq=seq, at=at)


def _note(text, when, person="user_2", **kw):
    return memory_c.EVENT_NOTED.draft(text=Content(ref=f"{text}.ref", text=text), when=when, about=(person,),
                                      told_by=(person,), heard_by=(person,), **kw)


# ── Le fil d'un moment ──────────────────────────────────────────────────────


def test_a_rescheduled_moment_keeps_its_thread():
    s = _noted(MemoryState(), _event(_note("son entretien chez Ubisoft", 30 * DAY), 1, DAY), CX)
    s = _noted(s, _event(_note("son entretien chez Ubisoft", 33 * DAY, replaces=1), 7, 2 * DAY), CX)
    s = _noted(s, _event(_note("son entretien chez Ubisoft", 34 * DAY, replaces=7), 9, 3 * DAY), CX)
    assert list(s.events) == [9] and s.events[9].thread == 1  # reporté deux fois : le même moment
    assert moment_thread(s, None, 7) == 1 and moment_thread(s, None, 9) == 1 and moment_thread(s, None, 4) == 4


def test_a_follow_on_a_replaced_moment_lands_on_its_head():
    """« Alors, cet entretien ? » jugé pendant que la personne le redisait elle-même (le même jour) : le suivi
    tombe sur le moment tel qu'il est noté maintenant, pas dans le vide."""
    s = _noted(MemoryState(), _event(_note("son entretien", 30 * DAY), 1, DAY), CX)
    s = _noted(s, _event(_note("son entretien", 30 * DAY, replaces=1), 5, 2 * DAY), CX)
    s = _followed(s, _event(memory_c.MOMENT_FOLLOWED.draft(event=1, thread=1, occurrence=30 * DAY), 6,
                            31 * DAY), CX)
    assert s.events[5].followed_at == 31 * DAY
    # un suivi d'une autre date (le moment a été déplacé depuis) ne compte pas pour la nouvelle
    s = _noted(s, _event(_note("son entretien", 40 * DAY, replaces=5), 8, 32 * DAY), CX)
    s = _followed(s, _event(memory_c.MOMENT_FOLLOWED.draft(event=1, thread=1, occurrence=30 * DAY), 9,
                            33 * DAY), CX)
    assert s.events[8].followed_at == 0


# ── Une situation qui revient ───────────────────────────────────────────────


async def test_a_situation_coming_back_reopens_its_thread():
    db = Store()
    db.put(memory_c.EVENT_NOTED.draft(text=Content.of("Le chat Moustache est malade"), when=FRAME.now - 20 * DAY,
                                      ongoing=True, about=("user_2",), told_by=("user_2",), heard_by=("user_2",)), 1)
    db.put(memory_c.SITUATION_ENDED.draft(event=1), 2, FRAME.now - 10 * DAY)
    ex = _extraction("Le chat Moustache est malade")
    noted = [d for d in await drafts(db, ex, (alice_says("Moustache est de nouveau malade"),))
             if d.type.name == memory_c.EVENT_NOTED.name]
    assert len(noted) == 1 and noted[0].data.ongoing and noted[0].data.replaces is None
    assert noted[0].data.recurs == 1  # la même situation, de nouveau
    db.conn.close()


async def test_a_situation_ended_long_ago_starts_a_new_thread():
    db = Store()
    db.put(memory_c.EVENT_NOTED.draft(text=Content.of("Le chat Moustache est malade"), when=FRAME.now - 400 * DAY,
                                      ongoing=True, about=("user_2",), told_by=("user_2",), heard_by=("user_2",)), 1)
    db.put(memory_c.SITUATION_ENDED.draft(event=1), 2, FRAME.now - 300 * DAY)
    noted = [d for d in await drafts(db, _extraction("Le chat Moustache est malade"),
                                     (alice_says("Moustache est malade"),))
             if d.type.name == memory_c.EVENT_NOTED.name]
    assert len(noted) == 1 and noted[0].data.recurs is None  # trop loin : une autre histoire
    db.conn.close()


async def test_a_relapse_the_reread_designates_reopens_its_thread():
    """« Il recommence à plus manger » : la relecture voit les situations finies depuis peu et désigne celle qui
    revient, même dite avec d'autres mots (sonde réelle du 2026-10-09 : sans elles, la rechute du chat de Carol n'était
    qu'un souvenir, et Mika ne suivait plus rien). Une situation finie il y a longtemps ne se montre pas."""
    db = Store()
    for seq, text, began, ended in ((1, "Moustache, le chat d'Alice, est malade", 3, 1),
                                    (3, "Alice cherche un appartement", 400, 300)):
        db.put(memory_c.EVENT_NOTED.draft(text=Content.of(text), when=FRAME.now - began * DAY, ongoing=True,
                                          about=("user_2",), told_by=("user_2",), heard_by=("user_2",)), seq)
        db.put(memory_c.SITUATION_ENDED.draft(event=seq), seq + 1, FRAME.now - ended * DAY)
    conv = Conversation("private:user_2", ALICE, (alice_says("oh non, il recommence à plus rien avaler"),))
    ended, gone = shown._ended_situations(FRAME, db, MemoryState(), conv, MemoryParams(), {"user_2": "Alice"})
    assert [i for i, _w, _t in ended] == [1]  # pas celle finie il y a dix mois
    assert "[#1] (Alice) du " in render(conv, now=FRAME.local(), beliefs=[], promises=[], ended=ended)
    ex = Extraction(evenements=[XEvenement(texte="Rechute de son matou", quand="2026-10-08", en_cours=True,
                                           personnes=["P1"], messages=[10000], remplace=1)])
    out = await kept._drafts(ex, FRAME, MemoryState(), db, conv, People.of(ALICE, {}, "Mika", scope=conv.key),
                             [], [], None, MemoryParams(), "audit", moments=gone)
    (noted,) = [d for d in out if d.type.name == memory_c.EVENT_NOTED.name]
    assert noted.data.recurs == 1 and noted.data.ongoing and noted.data.replaces is None  # la même, de nouveau
    db.conn.close()


# ── Une situation se suit tant qu'on en parle (ADR 0364) ────────────────────


def _situation(began, told, *, followed=0, renoted=0):
    """Une situation commencée à ``began`` et dite à ``told`` ; reprise en mots à ``followed`` ; redite (la relecture
    la renote, même date) à ``renoted``."""
    s = _noted(MemoryState(), _event(_note("son père est en chimio", began, ongoing=True), 1, told), CX)
    if followed:
        s = _followed(s, _event(memory_c.MOMENT_FOLLOWED.draft(event=1, thread=1, occurrence=began), 2, followed),
                      CX)
    if renoted:
        s = _noted(s, _event(_note("son père est en chimio", began, ongoing=True, replaces=1), 3, renoted), CX)
    (ev,) = s.events.values()
    return ev


def test_a_situation_is_followed_from_the_day_it_was_told_not_the_day_it_began():
    """« Mon père est en chimio depuis deux mois », dit hier : la fenêtre partait du début — fermée avant d'avoir
    été ouverte, elle ne lui en reparlait jamais (audit du 2026-12-08). Elle part du jour où on le lui a dit."""
    p = MemoryParams()
    now = 100 * DAY
    span = round(p.situation_days * DAY)
    ev = _situation(now - 60 * DAY, now - DAY)
    assert ev.noted_at == ev.spoken_at == now - DAY
    assert still_followed(ev, now, p) and open_moment(ev, now, p)
    # elle se tait tant de jours après la dernière fois qu'il en a été question…
    assert still_followed(ev, now - DAY + span, p) and not still_followed(ev, now + span, p)
    assert not open_moment(ev, now + span, p)
    # … sans être finie : ce que la personne en redit la fait suivre de nouveau
    assert not ev.ended_at and open_moment(ev, now + span, p, theirs=True)
    # un journal d'avant (noté sans date) : son début, comme avant
    assert not still_followed(replace(ev, noted_at=0), now, p)


def test_speaking_of_a_situation_again_keeps_it_followed():
    p = MemoryParams()
    now = 100 * DAY
    late = now + round(p.situation_days * DAY)
    # reprise en mots par l'une ou l'autre dix jours après : le délai repart de là
    assert still_followed(_situation(now - 60 * DAY, now - DAY, followed=now + 10 * DAY), late, p)
    # redite et renotée par la relecture : notée de nouveau, donc dite de nouveau
    assert still_followed(_situation(now - 60 * DAY, now - DAY, renoted=now + 10 * DAY), late, p)
    # une situation pas encore commencée ne se suit pas
    assert not still_followed(_situation(now + DAY, now - DAY), now, p)


async def test_a_situation_told_again_in_other_words_is_followed_again():
    """« Papa a eu sa troisième séance » : la relecture reconnaît la situation déjà notée (aucun mot commun avec
    « son père est en chimio » pour que le message la reprenne à lui seul) — rien de neuf à noter, mais il vient
    d'en être question. Contrôles : une situation finie, ou un moment d'un jour, ne se « suivent » pas ainsi."""
    db = Store()
    db.put(memory_c.EVENT_NOTED.draft(text=Content.of("Le chat Moustache est malade"), when=FRAME.now - 40 * DAY,
                                      ongoing=True, about=("user_2",), told_by=("user_2",), heard_by=("user_2",)), 1,
           FRAME.now - 30 * DAY)
    out = await drafts(db, _extraction("Le chat Moustache est malade"), (alice_says("Moustache ne va pas mieux"),))
    assert not [d for d in out if d.type.name == memory_c.EVENT_NOTED.name]  # déjà noté
    (again,) = [d for d in out if d.type.name == memory_c.MOMENT_FOLLOWED.name]
    assert (again.data.event, again.data.by, again.data.thread) == (1, "user_2", 1)
    assert again.data.occurrence == FRAME.now - 40 * DAY
    # sans message cité, rien ne dit qu'on en a reparlé (la relecture l'a lue dans ce qu'elle sait déjà)
    uncited = Extraction(evenements=[XEvenement(texte="Le chat Moustache est malade", quand="2026-10-08",
                                                en_cours=True, personnes=["P1"])])
    assert not [d for d in await drafts(db, uncited, (alice_says("salut !"),))
                if d.type.name == memory_c.MOMENT_FOLLOWED.name]
    db.put(memory_c.SITUATION_ENDED.draft(event=1), 2, FRAME.now - DAY)
    out = await drafts(db, _extraction("Le chat Moustache est malade"), (alice_says("Moustache ne va pas mieux"),))
    assert not [d for d in out if d.type.name == memory_c.MOMENT_FOLLOWED.name]
    db.conn.close()


def _extraction(text):
    return Extraction(evenements=[XEvenement(texte=text, quand="2026-10-08", en_cours=True, personnes=["P1"],
                                             messages=[10000])])


def test_a_recurrence_is_said_as_such():
    s = _noted(MemoryState(), _event(_note("son chat Moustache est malade", 10 * DAY, ongoing=True), 1, 10 * DAY),
               CX)
    s = _noted(s, _event(_note("son chat Moustache est malade", 40 * DAY, ongoing=True, recurs=1), 4, 40 * DAY),
               CX)
    assert s.events[4].thread == 1 and s.events[4].recurs == 1 and 1 not in s.events


# ── Ce qu'elle en a dit : une fois par fil (de bout en bout) ────────────────


class Script:
    def __init__(self):
        self.calls = []

    def __call__(self, req):
        self.calls.append(req)
        if req.role == "extract":
            return LLMResponse("", tool_calls=(ToolCall("x", "record_memories", {}),), stop="tool_use")
        if req.role in ("profile", "compact"):
            return LLMResponse("{}")
        if req.role == "murmur":
            return LLMResponse("tiens, et si je lui écrivais")
        if req.role in ("narrative", "journal", "dream"):
            return LLMResponse("Une journée.")
        if req.role == "initiative":
            return LLMResponse("Bonne chance pour demain ! [EMOTION:happy:0.5]")
        return LLMResponse("d'accord [EMOTION:happy:0.4]")


async def _until(kernel, t):
    now = kernel.mind.clock.now()
    if t > now:
        await asyncio.sleep((t - now) / US)


async def _append(kernel, draft):
    commit = await kernel.mind.append([draft], emitter="memory", correlation=f"genese:{draft.data.when}",
                                      origin=Origin.GENESIS)
    return commit.seqs[-1]


def _cheers(kernel):
    return [kernel.mind.decode(e) for e in kernel.mind.store.read() if e.type == rt.EPISODE_STARTED.name
            and others_c.CHEER in kernel.mind.decode(e).data.reason.split(",")]


def _run(tmp_path, scenario):
    kernel, clock, _llm, _out = build(tmp_path, Script(), start=MONDAY)

    async def main():
        await boot(kernel)
        await kernel.set_params("needs", NeedsParams(social_floor=1.0, expression_floor=1.0))
        try:
            return await scenario(kernel)
        finally:
            await kernel.stop()

    return run_virtual(clock, main)


async def _meet(kernel):
    await befriend(kernel, SAM, social_c.FRIEND)
    for text in ("salut !", "bonne soirée !"):
        p = await kernel.perceive(said(SAM, text, channel="external", display_name="Sam"))
        if p.reply is not None:
            await p.reply
        await asyncio.sleep(60)


def _offered(kernel):
    frame = kernel.mind.frame()
    return [c for c in _cheer(frame.state("others"), frame) if c.target and c.args.get("subject")]


@pytest.mark.parametrize("values", [
    {"secret": True}, {"told_by": ()}, {"told_by": (SAM, "ext_2")}, {"followed_at": MONDAY},
    {"ended_at": MONDAY, "ongoing": True}, {"outcome": memory_c.CANCELLED}, {"outcome": memory_c.MOVED},
    {"outcome": memory_c.HAPPENED}, {"wait_for_news": True},
])
def test_she_only_initiates_on_open_first_hand_topics(values):
    event = memory_c.LifeEvent(1, (SAM,), MONDAY, False, 2, (SAM,), "r")
    assert memory_c.can_raise(event, SAM)
    assert not memory_c.can_raise(replace(event, **values), SAM)


@pytest.mark.parametrize("change", ["followed", "postponed", memory_c.CANCELLED, memory_c.HAPPENED])
def test_a_pending_question_tracks_only_the_selected_occurrence(tmp_path, change):
    async def scenario(kernel):
        await _meet(kernel)
        first = await _append(kernel, _note("son rendez-vous au garage", MONDAY + 3 * HOUR, SAM, importance=0.3))
        when = MONDAY + 2 * HOUR
        second = await _append(kernel, _note("son entretien chez Ubisoft", when, SAM))
        now = MONDAY + 7 * HOUR
        basis = kernel.mind.frame(now=now)
        offers = _follow_up(basis.state("others"), basis)
        assert {c.args["subject"] for c in offers} == {f"moment:{first}", f"moment:{second}"}
        question, = pool([("others", c) for c in offers], arbitration(), lambda _: [])
        assert question.args["subject"] == f"moment:{second}"
        guard = combine(*question.guards)

        def valid(at=now):
            return check(guard, holder="test", basis_view=basis.view, head_view=kernel.mind.view(now=at)) is None

        assert valid() and not valid(now + 2 * DAY)
        await kernel.mind.append([memory_c.MOMENT_FOLLOWED.draft(event=first, by=SAM)], emitter="memory",
                                 correlation="examen", origin=Origin.GENESIS)
        assert valid(), "les nouvelles du garage ne règlent pas l'entretien"
        if change == "postponed":
            await _append(kernel, _note("son entretien chez Ubisoft", when + DAY, SAM, replaces=second))
        else:
            draft = memory_c.MOMENT_FOLLOWED.draft(event=second, by=SAM) if change == "followed" else \
                memory_c.RESOLVED.draft(event=second, outcome=change, by=SAM)
            await kernel.mind.append([draft], emitter="memory", correlation="entretien", origin=Origin.GENESIS)
        assert not valid(), "l'initiative déjà préparée est périmée"
        current = kernel.mind.frame(now=now)
        assert not _follow_up(current.state("others"), current)
        if change == "postponed":
            tomorrow = current.at(now + DAY)
            moved, = _follow_up(tomorrow.state("others"), tomorrow)
            assert moved.args["subject"] == question.args["subject"]

    _run(tmp_path, scenario)


def test_a_first_hand_restatement_does_not_cheer_twice(tmp_path):
    """Elle l'a encouragé la veille au soir ; il redit lui-même son entretien du lendemain, à la même heure : c'est
    le même moment — pas un second « bonne chance »."""
    thursday = at_paris(2026, 10, 8, 14, 0)

    async def scenario(kernel):
        await _meet(kernel)
        first = await _append(kernel, _note("son entretien chez Ubisoft", thursday, SAM, importance=0.7))
        await _until(kernel, at_paris(2026, 10, 7, 21, 30))
        cheered = len(_cheers(kernel))
        await _append(kernel, _note("son entretien chez Ubisoft", thursday, SAM, importance=0.7, replaces=first))
        return cheered, _offered(kernel)

    cheered, offered = _run(tmp_path, scenario)
    assert cheered == 1  # la veille au soir, une fois
    assert offered == []  # redit le même soir : déjà encouragé


def test_a_rescheduled_moment_gets_one_cheer_for_its_new_date(tmp_path):
    """Contrôle : déplacé à lundi, le même moment a droit à son encouragement de la nouvelle veille."""
    thursday, monday = at_paris(2026, 10, 8, 14, 0), at_paris(2026, 10, 12, 14, 0)

    async def scenario(kernel):
        await _meet(kernel)
        first = await _append(kernel, _note("son entretien chez Ubisoft", thursday, SAM, importance=0.7))
        await _until(kernel, at_paris(2026, 10, 7, 21, 30))
        await _append(kernel, _note("son entretien chez Ubisoft", monday, SAM, importance=0.7, replaces=first))
        await _until(kernel, at_paris(2026, 10, 11, 23, 0))
        return [c.at for c in _cheers(kernel)]

    cheers = _run(tmp_path, scenario)
    assert len(cheers) == 2  # la veille de jeudi, puis la veille de lundi
    assert at_paris(2026, 10, 11, 0, 0) <= cheers[1] <= at_paris(2026, 10, 11, 23, 0)


def test_the_archive_keeps_the_thread():
    db = Store()
    db.put(_note("son entretien", FRAME.now + DAY), 1)
    db.put(_note("son entretien", FRAME.now + 3 * DAY, replaces=1), 5)
    (raw,) = db.query(f"SELECT payload FROM {memory_c.LIFE_TABLE}")
    assert '"thread": 1' in raw[0]
    db.conn.close()


# ── Ce que la relecture de sa vie recharge ; une adresse reliée depuis (audit du 2026-10-12) ─────────────────


def test_her_life_reloaded_at_a_message_is_only_what_she_keeps_in_mind():
    """À chaque message, sa vie se relisait dans l'archive : tous les moments de la personne, même passés depuis
    longtemps. Le moment noté suivant (de n'importe qui) les chassait de la tranche, le message suivant les y remettait
    — recopiés dans le journal à chaque fois. Seul revient ce que la tranche garde : à venir, en cours, passé depuis
    peu ; et ce qui est revenu y reste."""
    db = Store()
    db.put(_note("son déménagement", FRAME.now - 20 * DAY), 1, FRAME.now - 25 * DAY)
    db.put(_note("son entretien chez Ubisoft", FRAME.now + 2 * DAY), 2, FRAME.now - DAY)
    db.put(_note("son chat Moustache est malade", FRAME.now - 20 * DAY, ongoing=True), 3, FRAME.now - 20 * DAY)
    message = NS(seq=10, at=FRAME.now, data=NS(handle="user_2"))
    (reloaded,) = recall_life(MemoryState(), FRAME, message, {"store": db})
    assert sorted(item.id for item in reloaded.data.items) == [2, 3]  # le déménagement d'il y a vingt jours, non
    s = _life_recalled(MemoryState(), _event(reloaded, 11, FRAME.now), CX)
    s = _noted(s, _event(_note("son dîner", FRAME.now + 3 * DAY, person="user_3"), 12, FRAME.now), CX)
    assert {2, 3} <= set(s.events)  # le moment suivant n'en chasse rien
    assert recall_life(s, FRAME, message, {"store": db}) == []  # rien ne revient dans le journal au message suivant
    db.conn.close()


WEB = "web_ab12cd"


class _Linked(Frame):
    """Un cadre où l'adresse ``web_…`` a été reliée à Alice depuis qu'un moment y a été noté."""

    head = 10001

    def get(self, key):
        if key.name == "identity.person" and key.arg == WEB:
            return "user_2"
        if key.name == "transcript.head":
            return self.head
        return super().get(key)


async def test_a_delayed_delivery_follows_the_moment_once_even_after_the_cursor_passed_the_draft():
    frame, db, follow = _Linked(), Store(), Follow()
    subject = "son rendez-vous au garage"
    state = _noted(MemoryState(), _event(_note(subject, FRAME.now - HOUR), 1, FRAME.now - DAY), CX)
    db.texts[f"{subject}.ref"] = subject
    emitted = []

    async def emit(*drafts, **_kw):
        emitted.extend(drafts)

    ctx = NS(frame=frame, state=state, ports={"store": db}, emit=emit)
    draft = rt.UTTERANCE.draft(kind="INITIATIVE", text=Content.of("Ton rendez-vous au garage est fini ?"),
                               target="user_2", tracked=True,
                               voice=VoiceProvenance(call_id="t", persona_hash="h", role="initiative", model="m"))
    protected = draft.data.model_copy(update={"provenance": ("veiled:3",)})
    Thread().apply(db, [_event(draft, 71, FRAME.now), NS(type=draft.type, data=protected, seq=72, at=FRAME.now),
                        _event(ex.HANDED_OVER.draft(utterance=72), 73, FRAME.now)], "")
    await follow.run(ctx)
    assert not emitted
    for seq in (10002, 10003):
        frame.head = seq
        Thread().apply(db, [_event(ex.HANDED_OVER.draft(utterance=71), seq, FRAME.now)], "")
        assert follow.next_due(state, frame, None) == frame.now
        await follow.run(ctx)
        assert [d.data.action for d in emitted] == [71]
        assert follow.next_due(state, frame, None) is None
    db.conn.close()


@pytest.mark.parametrize("message, expected", [
    ("Mon rendez-vous s'est terminé.", []),
    ("Mon rendez-vous au garage est fini.", [2]),
    ("J'ai fini avec le dentiste et le garage.", [1, 2]),
])
async def test_two_appointments_are_followed_separately(message, expected):
    frame = _Linked()
    s = MemoryState()
    db = Store()
    for i, subject in enumerate(("son rendez-vous chez le dentiste", "son rendez-vous au garage"), 1):
        s = _noted(s, _event(_note(subject, FRAME.now - i * HOUR), i, FRAME.now - DAY), CX)
        db.texts[f"{subject}.ref"] = subject
    told = NS(seq=20, at=FRAME.now, data=NS(handle="user_2", addressed=True, text=Content.of(message)))
    assert [d.data.event for d in _told_about(s, frame, told, {"store": db})] == expected

    db.execute("INSERT INTO thread(id,at,role,person,text,room) VALUES(?,?,?,?,?,?)",
               (10001, FRAME.now, "assistant", "user_2", message.replace("Mon", "Ton"), None))
    emitted = []

    async def emit(*drafts, **_kw):
        emitted.extend(drafts)

    await Follow().run(NS(frame=frame, state=s, ports={"store": db}, emit=emit))
    assert sorted(d.data.event for d in emitted) == expected
    db.conn.close()


@pytest.mark.parametrize("message, expected", [
    ("Je prends le train ce matin, j’arrive à Lyon à 10 h.", [2]),
    ("Demain, je reprends le train pour Lyon à 10 h.", []),
    ("Demain mon train. Hier mon train était à l'heure.", [1]),
    ("Ce matin, c'est un autre train pour Lyon, rien à voir avec celui d'hier.", []),
    ("Hier, je suis bien arrivée en train à Lyon.", [1]),
    ("Mon train du 2026-10-07 est arrivé.", [1]),
    ("My train to Lyon arrived yesterday.", [1]),
    ("How was the train today?", [2]),
    ("Mon train pour Lyon.", []),
])
async def test_repeated_trips_need_the_right_day_for_both_speakers(message, expected):
    frame, db, state = _Linked(), Store(), MemoryState()
    topic = "Son arrivée en train à Lyon"
    db.texts[f"{topic}.ref"] = topic
    for i, ago in enumerate((DAY + 2 * HOUR, 2 * HOUR), 1):
        state = _noted(state, _event(_note(topic, frame.now - ago, all_day=False), i, frame.now - 2 * DAY), CX)
    told = NS(seq=20, at=frame.now, data=NS(handle="user_2", addressed=True, text=Content.of(message)))
    assert [d.data.event for d in _told_about(state, frame, told, {"store": db})] == expected
    db.execute("INSERT INTO thread(id,at,role,person,text) VALUES(?,?,?,?,?)",
               (10001, frame.now, "assistant", "user_2", message))
    emitted = []

    async def emit(*records, **kw):
        emitted.extend(d.data.event for d in records)

    await Follow().run(NS(frame=frame, state=state, ports={"store": db}, emit=emit))
    assert sorted(emitted) == expected
    db.conn.close()


@pytest.mark.parametrize("text, expected", [
    ("Tu es bien arrivée à Lyon ?", [2]),
    ("Ton arrivée à Lyon hier, ça s'est bien passé ?", [1]),
    ("Ton entretien, ça s'est bien passé ?", []),
])
async def test_a_spoken_checkin_answers_the_requested_occurrence_only(text, expected):
    frame, db, state = _Linked(), Store(), MemoryState()
    topic = "Son arrivée à Lyon en train"
    for i, ago in enumerate((DAY + 2 * HOUR, 2 * HOUR), 1):
        state = _noted(state, db.put(_note(topic, frame.now - ago, guidance_source=9 if i == 2 else 0),
                                     i, frame.now - ago - HOUR), CX)
    db.execute("INSERT INTO thread(id,at,role,person,text) VALUES(?,?,?,?,?)",
               (10001, frame.now, "assistant", "user_2", text))
    emitted = []

    async def emit(*records, **kw):
        emitted.extend(d.data.event for d in records)

    await Follow().run(NS(frame=frame, state=state, ports={"store": db}, emit=emit))
    assert emitted == expected
    db.conn.close()


async def test_the_requested_followup_does_not_replace_the_event_it_is_about():
    db = Store()
    text = "Demande-moi après mon arrivée à Lyon."
    event = XEvenement(texte="Son arrivée à Lyon en train", quand="2026-10-09T10:00", personnes=["P1"],
                       messages=[10000], suivi=dict(initiative="demander", message=10000, extrait=text))
    ex = Extraction(evenements=[event], promesses=[dict(texte="Demander si elle est arrivée à Lyon", envers="P1",
                                                       messages=[10000], echeance="2026-10-09")])
    records = await drafts(db, ex, (alice_says(text),))
    noted, = [d.data for d in records if d.type == memory_c.EVENT_NOTED]
    assert noted.guidance_source == 10000 and not noted.wait_for_news
    assert any(d.type == memory_c.PROMISE_NOTICED for d in records)
    db.conn.close()


async def test_consolidation_keeps_yesterday_unless_a_postponement_was_identified():
    db = Store()
    topic = "Son arrivée en train à Lyon"
    first = _note(topic, FRAME.now - DAY)
    db.put(first, 1)
    state = _noted(MemoryState(), _event(first, 1, FRAME.now - 2 * DAY), CX)
    visible = shown.Shown([], [], [], [], [], [(1, "Alice", topic)], {}, {}, {1: state.events[1]}, {})
    conv = Conversation("private:user_2", ALICE, (alice_says("Mon train sera là demain."),))
    for old in (None, 1):
        event = XEvenement(texte=topic, quand="2026-10-09", personnes=["P1"], messages=[10000], remplace=old)
        records = await kept.kept_from(Extraction(evenements=[event]), FRAME, state, db, conv,
                                       People.of(ALICE, {}, "Mika"), visible, None, MemoryParams(), "check")
        noted, = [d.data for d in records if d.type == memory_c.EVENT_NOTED]
        assert noted.replaces == old
        assert [d.data.outcome for d in records if d.type == memory_c.RESOLVED] == ([memory_c.MOVED] if old else [])
    db.conn.close()


async def test_later_guidance_survives_replay_but_not_a_move():
    db = Store()
    at = FRAME.now + HOUR
    first = _note("Son arrivée à Lyon", at)
    state = _noted(MemoryState(), db.put(first, 1, FRAME.now), CX)
    visible = shown.Shown([], [], [], [(1, "Alice", "Arrivée")], [], [], {1: state.events[1]}, {}, {}, {})
    who = People.of(ALICE, {}, "Mika")

    async def read(seq, text, wish, **kw):
        line = alice_says(text, seq)
        conv = Conversation("private:user_2", ALICE, (line,))
        note = dict(initiative=wish, message=seq, extrait=text, numero=1)
        ex = Extraction(suivis=[{**note, **kw}])
        return [d for d in await kept.kept_from(ex, FRAME, state, db, conv, who, visible, None, MemoryParams(), "id")
                if d.type == memory_c.MOMENT_GUIDED]

    assert not await read(10, "Je te dirai.", "attendre", numero=2)
    assert not await read(10, "Je te dirai.", "attendre", extrait="N'insiste pas.")
    assert not await read(10, "Je te dirai.", "attendre", message=9)
    wait, = await read(10, "Je te dirai.", "attendre")
    ask, = await read(12, "Demande-moi finalement.", "demander")
    for n, (record, blocked) in enumerate(((wait, True), (ask, False), (wait, False)), 20):
        state = _guided(state, _event(record, n, FRAME.now), CX)
        db.put(record, n, FRAME.now)
        archived, = for_people(db, ("user_2",))
        assert archived == state.events[1]
        assert archived.wait_for_news == blocked and memory_c.can_raise(archived, "user_2") != blocked
        assert not archived.followed_at and not archived.outcome
    assert state.events[1].guidance_source == 12
    for n, when in enumerate((at, at + DAY), 2):
        update = _note("Son arrivée à Lyon", when, replaces=n - 1)
        state = _noted(state, db.put(update, n, FRAME.now), CX)
        archived, = for_people(db, ("user_2",))
        assert archived == state.events[n]
        assert archived.guidance_source == (12 if n == 2 else 0)
    assert _guided(state, _event(wait, 24, FRAME.now), CX) == state
    db.conn.close()


async def test_a_first_hand_instruction_requires_an_actual_private_message():
    db = Store()
    text = "Je te donnerai des nouvelles moi-même."
    for message, room, relayed, expected in [(10000, None, "", True), (9999, None, "", False),
                                            (10000, "café", "", False), (10000, None, "user_2", False)]:
        event = XEvenement(texte="Son arrivée en train à Lyon", quand="2026-10-09", personnes=["P1"],
                            messages=[10000], suivi=dict(initiative="attendre", message=message, extrait=text))
        conv = Conversation("private:user_2", ALICE, (alice_says(text),), room=room, relayed=relayed)
        result = await kept._drafts(Extraction(evenements=[event]), FRAME, MemoryState(), db, conv,
                                    People.of(ALICE, {}, "Mika"), [], [], None, MemoryParams(), "id")
        noted, = [d.data for d in result if d.type == memory_c.EVENT_NOTED]
        assert noted.wait_for_news == expected
    db.conn.close()


async def test_an_instruction_on_an_open_situation_can_change_without_ending_it():
    db = Store()
    state = _noted(MemoryState(), db.put(_note("Son déménagement", FRAME.now - DAY, ongoing=True),
                                          1, FRAME.now - DAY), CX)
    visible = shown.Shown([], [], [(1, "Alice", "Son déménagement")], [], [], [], {}, {}, {}, {})
    text = "Laisse-moi revenir vers toi pour le déménagement."
    conv = Conversation("private:user_2", ALICE, (alice_says(text),))
    ex = Extraction(suivis=[dict(numero=1, message=10000, extrait=text, initiative="attendre")])
    for seen, expected in ((replace(visible, situations=[]), False), (visible, True)):
        records = await kept.kept_from(ex, FRAME, state, db, conv, People.of(ALICE, {}, "Mika"), seen,
                                       None, MemoryParams(), "id")
        instructions = [r for r in records if r.type == memory_c.MOMENT_GUIDED]
        assert bool(instructions) == expected
        assert all(r.type != memory_c.SITUATION_ENDED for r in records)
    event = _guided(state, _event(instructions[0], 10001, FRAME.now), CX).events[1]
    assert event.wait_for_news and event.ongoing and not event.ended_at
    db.conn.close()


def test_a_malformed_instruction_does_not_destroy_a_valid_event():
    event = XEvenement(texte="Son entretien à la librairie", quand="2026-10-12", suivi={"initiative": "peut-être"})
    assert event.suivi is None


async def test_a_moment_noted_under_an_address_linked_since_is_taken_up_by_the_person():
    """Un moment noté quand Alice écrivait sans compte (``web_…``) ; l'adresse a été reliée à elle depuis. Quand elle
    raconte comment ça s'est passé, ou que Mika le lui demande, le moment est repris — la relecture comparait la
    personne aux clés notées alors, sans les résoudre, et lui redemandait « alors, cet entretien ? » (audit du
    2026-10-12)."""
    frame = _Linked()
    s = _noted(MemoryState(), _event(_note("son entretien chez Ubisoft", FRAME.now - DAY, person=WEB), 1,
                                     FRAME.now - 3 * DAY), CX)
    texts = NS(content=lambda refs: {r: "son entretien chez Ubisoft" for r in refs})
    told = NS(seq=20, at=FRAME.now, data=NS(handle="user_2", addressed=True,
                                            text=Content(ref="m", text="l'entretien s'est super bien passé !")))
    assert [d.data.event for d in _told_about(s, frame, told, {"store": texts})] == [1]  # elle le raconte
    db = Store()
    db.execute("INSERT INTO thread(id,at,role,person,text,room) VALUES(?,?,?,?,?,?)",
               (10001, FRAME.now, "assistant", "user_2", "alors, cet entretien chez Ubisoft ?", None))
    db.texts["son entretien chez Ubisoft.ref"] = "son entretien chez Ubisoft"
    emitted = []

    async def emit(*drafts, **_kw):
        emitted.extend(drafts)

    await Follow().run(NS(frame=frame, state=s, ports={"store": db}, emit=emit))
    assert [d.data.event for d in emitted] == [1]  # elle le lui demande
    db.conn.close()
