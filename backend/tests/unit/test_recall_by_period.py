"""Une période se rappelle (ADR 0371).

Les mots de temps n'étaient compris que pour la semaine en cours (« hier soir », « lundi matin »), et ne ramenaient
que des échanges. « La semaine dernière », « le mois dernier », « octobre dernier », « il y a deux mois » désignent
maintenant une période : ce qu'elle a vécu ou appris à ce moment-là lui revient, ses échanges de ce temps-là aussi,
et sa recherche délibérée (``memory_search``) prend une période.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace as NS

import pytest

from mika.app import composition
from mika.contracts import memory as mc
from mika.faculties.memory.faculty import MemoryState
from mika.faculties.memory.recall import _recall, born_within, wide
from mika.faculties.memory.tools import SearchArgs, memory_search
from mika.kernel.clock import DAY, HOUR, US
from mika.kernel.events import Content
from mika.kernel.faculty import ToolResult
from mika.ports.vectors import VectorItem
from mika.sim.clock import run_virtual
from mika.sim.lane import PARIS, at_paris
from mika.vocab.days import window_of
from mika.vocab.phrasebook import phrase
from tests.fixtures.memory import SIX, Script, chat, section
from tests.fixtures.mika import DOC, boot, build, connect
from tests.unit.test_knowledge_coherence import FRAME, Frame, Store, ask, index

NOW = at_paris(2026, 12, 9, 15, 0)  # le mercredi 9 décembre


def paris(year: int, month: int, day: int) -> int:
    return at_paris(year, month, day, 0, 0)


# ── les mots d'une période ────────────────────────────────────────────────


@pytest.mark.parametrize(("text", "start", "end"), [
    ("tu te souviens de ce qu'on s'est dit la semaine dernière ?", paris(2026, 11, 30), paris(2026, 12, 7)),
    ("la semaine passée j'étais crevé", paris(2026, 11, 30), paris(2026, 12, 7)),
    ("c'était bien le week-end dernier", paris(2026, 12, 5), paris(2026, 12, 7)),
    ("le mois dernier tu m'avais dit un truc", paris(2026, 11, 1), paris(2026, 12, 1)),
    ("l'an dernier, à Noël", paris(2025, 1, 1), paris(2026, 1, 1)),
    ("l'année dernière", paris(2025, 1, 1), paris(2026, 1, 1)),
    ("en octobre dernier", paris(2026, 10, 1), paris(2026, 11, 1)),
    ("décembre dernier", paris(2025, 12, 1), paris(2026, 1, 1)),  # jamais le mois en cours
    ("il y a 3 jours", paris(2026, 12, 6), paris(2026, 12, 7)),
    ("il y a deux semaines", paris(2026, 11, 22), paris(2026, 11, 29)),  # à peu près : trois jours de marge
    ("y a quinze jours je crois", paris(2026, 11, 24), paris(2026, 11, 25)),
    ("il y a un an", paris(2025, 10, 9), paris(2026, 2, 9)),
])
def test_a_past_period_said_in_words_is_found_in_time(text, start, end):
    assert window_of(text, NOW, PARIS) == (start, end)


@pytest.mark.parametrize("text", [
    "on part en mai", "la semaine prochaine", "le mois prochain", "il y a longtemps", "la dernière fois",
    "il y a 2 h", "octobre", "mon dernier mois de congé", "en 2025",
])
def test_what_does_not_say_a_past_period_is_not_one(text):
    """Un mois nommé seul (« en mai ») ne dit pas s'il est passé : la conversation ne le prend pas pour une période."""
    assert window_of(text, NOW, PARIS) is None


@pytest.mark.parametrize(("text", "start", "end"), [
    ("octobre", paris(2026, 10, 1), paris(2026, 11, 1)),
    ("en mai", paris(2026, 5, 1), paris(2026, 6, 1)),
    ("décembre", paris(2026, 12, 1), NOW),  # le mois en cours, jusqu'à maintenant
    ("mars 2025", paris(2025, 3, 1), paris(2025, 4, 1)),
    ("2025", paris(2025, 1, 1), paris(2026, 1, 1)),
    ("la semaine dernière", paris(2026, 11, 30), paris(2026, 12, 7)),
    ("hier", paris(2026, 12, 8), paris(2026, 12, 9)),
])
def test_asked_for_a_period_a_named_month_or_year_counts(text, start, end):
    assert window_of(text, NOW, PARIS, named=True) == (start, end)


def test_a_period_is_wider_than_a_moment():
    assert wide(window_of("la semaine dernière", NOW, PARIS)) and wide(window_of("le week-end dernier", NOW, PARIS))
    assert not wide(window_of("hier soir", NOW, PARIS)) and not wide(window_of("lundi dernier", NOW, PARIS))
    assert not wide(window_of("il y a 3 jours", NOW, PARIS))
    assert window_of("juin dernier", at_paris(2026, 6, 3, 9, 0), PARIS)[0] == paris(2025, 6, 1)
    assert window_of("le mois prochain et le mois dernier", NOW, PARIS) == (paris(2026, 11, 1), paris(2026, 12, 1))


# ── ce qui lui revient ────────────────────────────────────────────────────

KITTEN = "Alice a adopté un chaton roux nommé Biscotte"
KITCHEN = "Alice a repeint sa cuisine en vert amande"
READING = "J'ai lu un long article sur les calmars géants"
LAST_WEEK = FRAME.now - 6 * DAY  # le vendredi 2 octobre ; « maintenant » : le jeudi 8
IN_AUGUST = FRAME.now - 40 * DAY  # le 29 août


def lived(db: Store) -> list[VectorItem]:
    """Ce qu'Alice lui a raconté la semaine dernière et en août, et ce qu'elle a lu seule la semaine dernière."""
    alice = {"about": ("user_2",), "told_by": ("user_2",), "heard_by": ("user_2",)}
    db.put(mc.REMEMBERED.draft(text=Content.of(KITTEN), **alice), 1, LAST_WEEK)
    db.put(mc.REMEMBERED.draft(text=Content.of(KITCHEN), **alice), 2, IN_AUGUST)
    db.put(mc.REMEMBERED.draft(text=Content.of(READING)), 3, LAST_WEEK + HOUR)
    return [VectorItem(1, mc.EPISODE_MEMORY, KITTEN, ("user_2",)), VectorItem(2, mc.EPISODE_MEMORY, KITCHEN, ("user_2",)),
            VectorItem(3, mc.EPISODE_MEMORY, READING, ())]


async def recalled(question: str) -> list[int]:
    db = Store()
    items = lived(db)
    ask(db, question)
    recall = await _recall(MemoryState(), Frame(), {"store": db, "vectors": await index(db, items)})
    return [r.item.id for r in recall.memories]


async def test_what_she_lived_in_a_period_comes_back_by_time_alone():
    """« La semaine dernière » ne porte aucun mot du souvenir. Ce qui touche qui lui parle passe devant ce qu'elle a
    vécu seule ; ce qui date d'août ne vient pas."""
    assert await recalled("tu te rappelles notre discussion de la semaine dernière ?") == [1, 3]
    # contre-exemples : sans période, rien ne revient de ces mots-là ; un moment (« hier ») n'est pas une période
    assert await recalled("tu te rappelles notre discussion ?") == []
    assert await recalled("tu te rappelles notre discussion d'hier ?") == []


async def test_another_period_brings_what_was_born_then():
    assert await recalled("tu te rappelles notre discussion d'il y a deux semaines ?") == []  # fin septembre : rien
    assert await recalled("tu te rappelles notre discussion d'août dernier ?") == [2]
    assert await recalled("tu te rappelles notre discussion d'il y a un mois ?") == [2]  # à peu près : fin août y est


def test_what_was_born_in_a_period_is_read_by_importance():
    db = Store()
    lived(db)
    week = (FRAME.now - 8 * DAY, FRAME.now - 2 * DAY)
    assert {it.id for it in born_within(db, week)} == {1, 3}
    assert [it.id for it in born_within(db, week, limit=1)] == [3]  # à importance égale, le plus récent
    assert born_within(db, (FRAME.now - 400 * DAY, FRAME.now - 300 * DAY)) == []


# ── sa recherche délibérée ────────────────────────────────────────────────


async def searched(**args: object) -> str | ToolResult:
    db = Store()
    vectors = await index(db, lived(db))
    return await memory_search(SearchArgs(**args), NS(ports={"store": db, "vectors": vectors}, frame=FRAME))


async def test_she_can_search_a_period():
    week = await searched(query="ce qu'Alice m'a raconté", quand="la semaine dernière")
    assert KITTEN in week and READING in week and KITCHEN not in week
    # ce qui touche la question d'abord, puis le plus important : la période sans un mot du souvenir trouve quand même
    assert week.index(READING) > week.index(KITTEN) or "Alice" not in READING
    assert KITCHEN in await searched(query="quoi de neuf", quand="août") and KITTEN not in await searched(
        query="quoi de neuf", quand="août")
    assert await searched(query="Alice", quand="mars 2025") == phrase("memory.tools.search.nothing")
    # sans période, comme avant : par le sujet, dans toute sa mémoire
    assert KITCHEN in await searched(query="Alice a repeint sa cuisine")


async def test_a_period_she_cannot_read_is_refused_not_ignored():
    refused = await searched(query="Alice", quand="à la saint-glinglin")
    assert isinstance(refused, ToolResult) and not refused.ok and "saint-glinglin" in refused.content


# ── dans une vraie conversation ───────────────────────────────────────────


def test_last_weeks_exchanges_come_back_and_not_the_ones_before(tmp_path):
    """Trois semaines de fil : « la semaine dernière » rend ce qui s'est dit la semaine d'avant, pas ce qui date de
    trois semaines ; « il y a trois semaines », l'inverse."""
    script = Script()
    kernel, clock, _, _out = build(tmp_path, script, start=at_paris(2026, 10, 5, 8, 30))  # un lundi

    async def main():
        await boot(kernel)
        await composition.configure(kernel, DOC, {"transcript": {"window": 2}})
        await connect(kernel, "user_2", "Adrien")
        await chat(kernel, "user_2", ["CANARI-P0 j'ai repeint ma cuisine en vert amande", *SIX[1:3]], gap_s=60)
        await asyncio.sleep((at_paris(2026, 10, 20, 20, 0) - clock.now()) / US)
        await chat(kernel, "user_2", ["CANARI-P1 j'ai adopté un chaton roux nommé Biscotte", *SIX[3:5]], gap_s=60)
        await asyncio.sleep((at_paris(2026, 10, 28, 15, 0) - clock.now()) / US)
        await chat(kernel, "user_2", ["tu te souviens de ce qu'on s'est dit la semaine dernière ?"])
        last_week = section(script.replies("user_2")[-1], "VOS ÉCHANGES PASSÉS")
        await chat(kernel, "user_2", ["et de ce que je t'avais raconté il y a trois semaines ?"])
        before = section(script.replies("user_2")[-1], "VOS ÉCHANGES PASSÉS")
        await kernel.stop()
        return last_week, before

    last_week, before = run_virtual(clock, main)
    assert "CANARI-P1" in last_week and "CANARI-P0" not in last_week, last_week
    assert "CANARI-P0" in before and "CANARI-P1" not in before, before
