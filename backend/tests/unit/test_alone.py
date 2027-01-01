"""Seule et désœuvrée, un souvenir lui revient (lot H du chantier « émotions, conscience, mémoire », ADR 0098).

Avant : aucun souvenir ne lui revenait de lui-même (ses rêves seuls puisaient dans sa mémoire, la nuit). L'ennui et
la solitude se ressentaient, et c'était tout. Désormais, borné et sans appel au modèle, *un souvenir qui revient* : un
peu ancien, à sa date anniversaire d'abord, sinon l'un de ceux qui comptent — une pensée à elle (``reminiscence``),
qui se ressent et peut se raconter à qui il concerne, jamais une raison d'écrire à elle seule ; sa filiation le suit.
Il dit de quand il date, et la nuit n'en écrit pas une copie (ADR 0364) : sans son âge, « personne ne m'a parlé depuis
ce matin », revenu neuf jours après, se lisait comme vrai aujourd'hui — puis se recopiait chaque nuit.

S'occuper d'elle-même dans sa chambre (dessiner, feuilleter un livre) est parti avec le monde (ADR 0319) : il reste
que le vide de la solitude se compte depuis que personne ne lui a parlé.
"""

from __future__ import annotations

import json
from types import SimpleNamespace as NS

from sqlalchemy import insert

from mika.contracts import attention as attention_c
from mika.contracts import body as body_c
from mika.contracts import memory as memory_c
from mika.contracts import transcript as transcript_c
from mika.faculties.attention.faculty import AttentionParams, AttentionState, Thought
from mika.faculties.attention.prompt import FELT_ONLY
from mika.faculties.attention.watch import Digest, reminisce_due, reminiscence
from mika.faculties.needs import WITH_THEM
from mika.kernel.clock import DAY, HOUR, MINUTE
from mika.vocab import causes
from mika.vocab.affect import Emotion
from tests.fixtures.mika import PARIS, at_paris
from tests.fixtures.sqldb import SqlDB

NOW = at_paris(2026, 10, 12, 15, 0)
P = AttentionParams()


def row(item: int, text: str, born_at: int, *, importance: float = 0.5, emotion: str = "happy",
        about: tuple[str, ...] = (), secret: bool = False, sources: tuple[int, ...] = ()) -> tuple:
    values = {"id": item, "kind": memory_c.EPISODE_MEMORY, "text": text, "about": json.dumps(list(about)),
              "sensitivity": 2 if about else 1, "importance": importance, "confidence": None, "origin": "",
              "source": None, "emotion": emotion, "born_at": born_at, "touched_at": born_at, "status": "active",
              "recipient": None, "due": None, "sources": json.dumps(list(sources)), "told_by": json.dumps(list(about)),
              "heard_by": "[]", "secret": int(secret), "about_self": 0, "between_us": 0, "knowledge_kind": "claim",
              "holder": None, "constraints": "[]", "internal_only": 0, "secret_from": ""}
    return tuple(values[c] for c in memory_c.KNOWN_COLUMNS)


class Store(SqlDB):
    """Ce qu'elle sait, dans une table qui porte le nom et les colonnes de la vue (``memory_c.KNOWLEDGE``) : la
    requête de ``reminiscence`` s'y lit telle quelle. ``talked`` : les messages du fil ; ``events`` : ce que le
    journal dit des autres sources."""

    def __init__(self, rows, talked=(), events=()):
        super().__init__()
        self.events = list(events)
        self.create(memory_c.KNOWLEDGE)
        thread = transcript_c.thread_table()
        self.create(thread)
        if talked:
            self.execute(insert(thread), [{"id": i, "at": NOW - 40 * DAY, "role": "user", "person": "user_1",
                                           "text": "…"} for i in talked])
        if rows:
            self.execute(insert(memory_c.KNOWLEDGE), [dict(zip(memory_c.KNOWN_COLUMNS, r, strict=True)) for r in rows])


    def get_events(self, seqs):
        return [e for e in self.events if e.seq in set(seqs)]


def frame(*, idle_since=NOW - 2 * HOUR, now=NOW):
    from datetime import datetime

    facts = {"needs.needs": NS(idle_since=idle_since)}
    return NS(now=now, get=lambda key: facts[key.name],
              local=lambda t=None: datetime.fromtimestamp((now if t is None else t) / 1e6, PARIS))


def test_a_year_ago_today_comes_back_first():
    rows = [row(1, "J'ai dessiné un chat pour Alice.", NOW - 30 * DAY, importance=0.9),
            row(2, "Premier concert de jazz avec Alice, une soirée magique.", NOW - 365 * DAY, importance=0.4,
                about=("alice",))]
    d = reminiscence(AttentionState(), frame(), Store(rows), P)
    assert d.data.origin == attention_c.REMINISCENCE and d.data.source == 2
    assert d.data.text.text.startswith("Il y a un an jour pour jour")
    assert d.data.emotion == "happy"  # son émotion d'alors, jamais devinée
    assert d.data.lineage is not None and d.data.about == ("alice",)  # sa filiation la suit


def test_what_she_lived_with_someone_comes_back_not_what_she_only_read():
    """ADR 0384 : d'abord ce qu'elle a vécu avec quelqu'un — une conversation, ou une pensée d'elle repensée la nuit —,
    même moins important. Jamais la copie d'un titre de sa veille, ni un message lu dans un téléphone ; ce dont le
    journal ne dit pas la source ne revient qu'à défaut."""
    def born(seq, origin):
        return NS(seq=seq, type=attention_c.THOUGHT_BORN.name, data=json.dumps({"origin": origin}))

    talk = row(1, "On a ri d'un rien avec Sam.", NOW - 40 * DAY, importance=0.2, sources=(10,))
    worry = row(2, "Après y avoir repensé, Sam allait mal.", NOW - 40 * DAY, importance=0.2, sources=(20,))
    headline = row(3, "Après y avoir repensé : une faille critique.", NOW - 365 * DAY, importance=0.9, sources=(30,))
    phone = row(4, "J'ai lu que Léa déménage.", NOW - 40 * DAY, importance=0.9, sources=(40,))
    before = row(5, "Mon premier dessin.", NOW - 40 * DAY, importance=0.9)
    events = [born(20, attention_c.CONCERN), born(30, attention_c.SIGNAL),
              NS(seq=40, type="phone.message", data="{}")]

    def back(*rows, state=None):
        d = reminiscence(state or AttentionState(), frame(), Store(rows, talked=(10,), events=events), P)
        return d and d.data.source

    assert back(talk, headline, phone, before) == 1  # pas même à la date anniversaire du titre
    assert back(worry, headline, phone, before) == 2
    assert back(headline, phone, before) == 5
    assert back(headline, phone) is None


def test_otherwise_one_that_counts_and_never_one_just_back_nor_too_fresh():
    rows = [row(1, "Une longue discussion sur la cuisine.", NOW - 40 * DAY, importance=0.9),
            row(3, "Hier, une recette ratée.", NOW - DAY, importance=1.0)]  # trop frais : pas un souvenir qui remonte
    d = reminiscence(AttentionState(), frame(), Store(rows), P)
    assert d.data.source == 1 and d.data.text.text.startswith("Un souvenir me revient")
    # il dit de quand il date : sans son âge, un vieux « personne ne m'a parlé depuis ce matin » se lit au présent
    assert "C'était il y a 6 semaines : Une longue discussion sur la cuisine." in d.data.text.text
    back = AttentionState(reminisced=((NOW - 2 * DAY, 1),))
    assert reminiscence(back, frame(), Store(rows), P) is None  # il vient de revenir
    no_feeling = reminiscence(AttentionState(), frame(), Store([row(4, "Une balade.", NOW - 9 * DAY, emotion="")]),
                              P)
    assert no_feeling.data.emotion == Emotion.THINKING.value


async def test_a_memory_that_came_back_on_its_own_is_not_strengthened_by_the_night():
    """Un souvenir revenu de lui-même s'apaise la nuit comme une autre pensée, sans se renforcer : il reviendrait de
    plus en plus (ADR 0364, 0388). Contrôle : une inquiétude aussi vive, elle, renforce le sien."""

    def thought(item, origin):
        return Thought(id=item, text_ref=f"{item}.text", emotion="sad", intensity=0.9, touched_at=NOW - 10 * HOUR,
                       born_at=NOW - 10 * HOUR, origin=origin)

    facts = {body_c.ASLEEP_SINCE.name: NOW - 4 * HOUR,
             attention_c.THOUGHTS.name: (thought(1, attention_c.REMINISCENCE), thought(2, attention_c.CONCERN))}
    night = NS(now=NOW, root=None, get=lambda key: facts[key.name],
               env=NS(tz_of=lambda root: PARIS, params_of=lambda *_: None))
    emitted = []

    async def emit(*drafts):
        emitted.extend(drafts)

    await Digest().run(NS(frame=night, state=AttentionState(), emit=emit))
    (digested,) = emitted
    assert {i.thought: i.reflective for i in digested.data.items} == {1: False, 2: True}
    assert all(i.after < i.before for i in digested.data.items)  # apaisées toutes les deux


def test_memories_come_back_rarely_and_only_when_nothing_happens():
    assert reminisce_due(AttentionState(), frame(idle_since=NOW - 10 * MINUTE), P) > NOW  # on lui parle
    assert reminisce_due(AttentionState(), frame(), P) <= NOW
    two = AttentionState(reminisced=((NOW - 5 * HOUR, 1), (NOW - 9 * HOUR, 2)))
    assert reminisce_due(two, frame(), P) > NOW  # deux aujourd'hui
    one = AttentionState(reminisced=((NOW - HOUR, 1),))
    assert reminisce_due(one, frame(), P) == NOW - HOUR + P.reminisce_spacing_us
    assert reminisce_due(AttentionState(), frame(), P, tried_at=NOW - MINUTE) > NOW  # rien n'est venu : on attend
    assert reminisce_due(AttentionState(), frame(), AttentionParams(reminisce_per_day=0)) is None


def test_a_memory_is_felt_and_shared_with_whom_it_concerns_never_a_reason_to_write():
    assert attention_c.REMINISCENCE in FELT_ONLY and attention_c.REMINISCENCE in WITH_THEM
    from mika.faculties.affect.prose import cause_line

    assert cause_line(attention_c.REMINISCENCE)  # « Ça vient d'un souvenir qui t'est revenu. »
    assert causes.said_as(attention_c.REMINISCENCE) == attention_c.REMINISCENCE


# ── Le vide ───────────────────────────────────────────────────────────────


def test_loneliness_counts_from_the_last_time_someone_spoke_to_her():
    from mika.faculties.needs import NeedsState, empty_since

    s = NeedsState(idle_since=NOW - 10 * MINUTE, lonely_since=NOW - 5 * HOUR)
    assert empty_since(s, False) == NOW - 10 * MINUTE  # l'ennui : depuis que rien ne s'est passé
    assert empty_since(s, True) == NOW - 5 * HOUR  # la solitude : personne depuis cinq heures
    assert empty_since(NeedsState(idle_since=NOW - HOUR), True) == NOW - HOUR  # sans repère, le dernier événement


def test_curiosity_grows_before_the_first_conversation_without_inventing_loneliness():
    from mika.faculties.needs import NeedsParams, NeedsState
    from mika.faculties.needs.faculty import _back, reading

    p = NeedsParams(absence_paused=True)
    state = _back(NeedsState(), NS(at=NOW, data=NS(last_at=0)), NS(params=p))
    start = reading(state, NOW, p)
    later = reading(state, NOW + HOUR, p)
    assert later.curiosity > start.curiosity
    assert (later.social, later.expression) == (start.social, start.expression)
    assert not later.heard_at and not later.idle_since
    restart = NS(at=NOW + DAY, data=NS(last_at=NOW + HOUR))
    resumed = _back(state, restart, NS(params=p))
    assert reading(resumed, restart.at, p) == later


def test_six_hours_offline_leave_both_clocks_where_they_were():
    from mika.faculties.needs import NeedsParams, NeedsState, empty_since
    from mika.faculties.needs.faculty import _back

    wake = NS(at=NOW + 6 * HOUR, data=NS(last_at=NOW))
    for since in (0, NOW - 2 * HOUR):
        state = NeedsState(idle_since=NOW - 10 * MINUTE, lonely_since=since)
        resumed = _back(state, wake, NS(params=NeedsParams(absence_paused=True)))
        for lonely in (True, False):
            assert wake.at - empty_since(resumed, lonely) == NOW - empty_since(state, lonely)
        assert _back(state, wake, NS(params=NeedsParams(absence_paused=False))) == state
