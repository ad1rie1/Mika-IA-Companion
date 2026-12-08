"""Les moments des proches de ceux qui lui parlent (ADR 0360) : « ma mère se fait opérer jeudi » fait partie de la vie
de qui le raconte. La relecture range ce moment sous le proche et sous la conteuse (sonde réelle du 2026-12-08,
trois fois sur trois) ; ce que les attentions et « CE QUI SE PASSE DANS SA VIE » en font est ce qu'elles font d'un
moment de la conteuse elle-même. Le moment de quelqu'un de plus loin, rangé sous lui seul, ne lui revient pas."""
from __future__ import annotations

import asyncio

import pytest

from mika.contracts import memory as memory_c
from mika.contracts import needs as needs_c
from mika.contracts import others as others_c
from mika.contracts import social as social_c
from mika.faculties.memory import timespan
from mika.faculties.memory.conversation import Line, Speaker
from mika.faculties.memory.extraction import Extraction, XEvenement
from mika.kernel.clock import MINUTE, US
from mika.kernel.events import Content, Origin
from mika.sim.clock import run_virtual
from tests.fixtures.memory import section
from tests.fixtures.mika import at_paris, befriend, boot, build, connect
from tests.unit.test_knowledge_coherence import FRAME, Store, drafts
from tests.unit.test_life_of_others import LIFE, Script, chat, run, started, until

MUM = "name:197c8a8b57e03b87:maman"
SON = "name:197c8a8b57e03b87:theo"
COLLEAGUE = "name:197c8a8b57e03b87:bastien"
MATTER = "CE DONT TU POURRAIS PARLER"


async def noted(kernel, text, when, about, told_by="ext_1", *, all_day=False, **kw):
    """Ce que la relecture a noté : le moment, sous ceux qu'elle dit concernés, raconté par ``told_by``."""
    commit = await kernel.mind.append([memory_c.EVENT_NOTED.draft(
        text=Content.of(text, level=2), when=when, about=about, all_day=all_day, sensitivity=2,
        told_by=(told_by,), heard_by=(told_by,), **kw)],
        emitter="memory", correlation=f"genese:{text}", origin=Origin.GENESIS)
    return commit.seqs[-1]


@pytest.mark.parametrize("about", [("ext_1", MUM), (COLLEAGUE,)], ids=["sa-mere", "son-collegue"])
def test_the_eve_of_her_mothers_operation_she_cheers_her_friend(tmp_path, about):
    """Lundi, Sam raconte que sa mère se fait opérer jeudi à 9 h. Mercredi soir, un mot pour Sam — le moment est le
    sujet, son texte dans « CE QUI SE PASSE DANS SA VIE ». Contre-exemple : l'entretien d'un collègue, rangé sous
    lui seul, ne lui fait rien écrire à Sam."""
    script = Script(initiative="Je pense fort à ta mère pour demain [EMOTION:happy:0.4]")
    text = "l'opération du genou de la mère de Sam" if about[0] == "ext_1" else \
        "l'entretien d'embauche de Bastien, le collègue de Sam"

    async def scenario(kernel):
        await befriend(kernel, "ext_1", social_c.FRIEND)
        await chat(kernel, "ext_1", ["salut !", "bonne soirée !"], channel="external")
        await noted(kernel, text, at_paris(2026, 10, 1, 9, 0), about, importance=0.7)
        await until(kernel, at_paris(2026, 10, 1, 8, 0))
        return started(kernel, others_c.CHEER)

    cheers = run(tmp_path, scenario, script, start=at_paris(2026, 9, 28, 18, 0))
    if about == (COLLEAGUE,):
        assert cheers == []
        return
    assert len(cheers) == 1, cheers
    assert cheers[0].data.subject.startswith("moment:")
    assert at_paris(2026, 9, 30, 18, 0) <= cheers[0].at <= at_paris(2026, 9, 30, 22, 0), "la veille au soir"
    assert "mère de Sam" in section(script.prompts("initiative", "ext_1")[-1], LIFE)


def test_after_her_mothers_operation_she_asks_how_it_went(tmp_path):
    """Jeudi 9 h, l'opération de la mère de Sam ; Sam n'a rien écrit depuis : dans l'après-midi, l'envie de savoir
    comment ça s'est passé — envers Sam, une fois."""
    script = Script(initiative="Alors, ta mère ? [EMOTION:happy:0.3]")

    async def scenario(kernel):
        await befriend(kernel, "ext_1", social_c.FRIEND)
        await chat(kernel, "ext_1", ["salut !", "bonne soirée !"], channel="external")
        await noted(kernel, "l'opération du genou de la mère de Sam", at_paris(2026, 10, 1, 9, 0), ("ext_1", MUM),
                    importance=0.7)
        await until(kernel, at_paris(2026, 10, 2, 9, 0))
        return started(kernel, others_c.FOLLOW_UP)

    follow_ups = run(tmp_path, scenario, script, start=at_paris(2026, 9, 28, 18, 0))
    assert len(follow_ups) == 1, follow_ups
    assert at_paris(2026, 10, 1, 9, 0) < follow_ups[0].at < at_paris(2026, 10, 2, 0, 0)


def test_the_day_her_father_died_comes_back_as_a_hard_day(tmp_path):
    """« Demain, ça fera un an que mon père est parti » : rangé sous Sam (le père n'a pas de clé), une date lourde
    qui revient chaque année. Le jour venu, envers une proche, l'envie de lui écrire — et ce jour-là compte comme
    un jour difficile (``memory.HARD_TIMES``)."""
    script = Script(initiative="Je pense à toi aujourd'hui [EMOTION:sad:0.4]")
    box = {}

    async def scenario(kernel):
        await befriend(kernel, "ext_1", social_c.CLOSE)
        await chat(kernel, "ext_1", ["salut !", "bonne soirée !"], channel="external")
        await noted(kernel, "l'anniversaire de la mort du père de Sam", at_paris(2026, 10, 1, 0, 0), ("ext_1",),
                    all_day=True, importance=0.95, yearly=True)
        await until(kernel, at_paris(2026, 10, 1, 16, 0))
        box["hard"] = kernel.mind.frame().get(memory_c.HARD_TIMES("ext_1"))
        return started(kernel, others_c.REMEMBRANCE)

    remembered = run(tmp_path, scenario, script, start=at_paris(2026, 9, 28, 18, 0))
    assert len(remembered) == 1, remembered
    assert box["hard"] > 0


@pytest.mark.parametrize("close", [True, False], ids=["son-fils", "le-sien"])
def test_her_sons_birthday_is_something_to_celebrate_in_her_life(tmp_path, close):
    """Le jour de l'anniversaire de Théo, le fils de Sam : un mot pour Sam, et la consigne dit « quelque chose à
    fêter dans sa vie » — pas « un jour qui se fête pour » Sam, qui lui ferait souhaiter son anniversaire à Sam.
    Contrôle : l'anniversaire de Sam lui-même garde la consigne d'avant."""
    script = Script(initiative="Bon anniversaire à Théo ! [EMOTION:happy:0.6]")
    about, text = (("ext_1", SON), "l'anniversaire de Théo, le fils de Sam") if close else \
        (("ext_1",), "l'anniversaire de Sam")

    async def scenario(kernel):
        await befriend(kernel, "ext_1", social_c.FRIEND)
        await chat(kernel, "ext_1", ["salut !", "bonne soirée !"], channel="external")
        await noted(kernel, text, at_paris(2026, 10, 1, 0, 0), about, all_day=True, importance=0.8, festive=True,
                    yearly=True)
        await until(kernel, at_paris(2026, 10, 1, 21, 0))
        return started(kernel, others_c.CELEBRATE)

    assert len(run(tmp_path, scenario, script, start=at_paris(2026, 9, 28, 18, 0))) == 1
    briefs = script.prompts("initiative", "ext_1")
    assert any("quelque chose à fêter dans la vie de" in b for b in briefs) == close
    assert any("un jour qui se fête pour" in b for b in briefs) != close


def test_what_she_feels_about_her_mothers_operation_is_said_and_something_to_talk_about(tmp_path):
    """Sam a raconté que sa mère se fait opérer mercredi, et son inquiétude. Le moment concerne deux personnes, mais
    c'est Sam qui l'a raconté : « CE QUI SE PASSE DANS SA VIE » dit ce que Sam en ressent (avant, rien : on ne
    savait pas de qui). Et c'est un sujet de conversation avec Sam (``needs.MATTER``), que montre une envie de lui
    écrire, en tête-à-tête. Contre-exemple : l'entretien d'un collègue de Sam n'en est pas un."""
    script = Script(initiative="Coucou ! [EMOTION:happy:0.5]")
    kernel, clock, _llm, _out = build(tmp_path, script, start=at_paris(2026, 9, 28, 9, 0))

    async def main():
        await boot(kernel)
        try:
            await befriend(kernel, "user_1", social_c.FRIEND)
            await connect(kernel, "user_1", "Sam")
            await noted(kernel, "l'entretien d'embauche de Bastien, le collègue de Sam", at_paris(2026, 9, 30, 9, 0),
                        (COLLEAGUE,), told_by="user_1", importance=0.7)
            colleague = kernel.mind.frame().get(needs_c.MATTER("user_1"))
            await noted(kernel, "l'opération du genou de la mère de Sam", at_paris(2026, 9, 30, 9, 0),
                        ("user_1", MUM), told_by="user_1", importance=0.7, felt=(("anxious", 0.7),))
            matter = kernel.mind.frame().get(needs_c.MATTER("user_1"))
            for _ in range(6 * 10):
                await asyncio.sleep(10 * MINUTE / US)
                if any(MATTER in b for b in script.prompts("initiative", "user_1")):
                    break
            return colleague, matter
        finally:
            await kernel.stop()

    colleague, matter = run_virtual(clock, main)
    assert colleague is None
    assert matter is not None and matter.kind == needs_c.MOMENT_MATTER and set(matter.about) == {"user_1", MUM}
    wanted = [b for b in script.prompts("initiative", "user_1") if MATTER in b]
    assert wanted, "une envie de lui écrire, avec de quoi parler"
    assert "mère de Sam" in section(wanted[0], MATTER)
    assert "Sam le vit avec" in section(wanted[0], LIFE)


async def test_a_shared_moment_told_by_each_of_them_is_kept_for_each():
    """Bob avait raconté l'anniversaire de mariage d'Alice et Bob, samedi ; Alice le raconte à son tour. C'est aussi
    le sien, de sa bouche : chacun garde le sien, et ses attentions avec lui. Avant, le second se perdait comme
    « déjà noté » — sous un moment que seul Bob avait raconté, aucune attention n'allait vers Alice. Contrôle : Bob
    qui le redit, c'est bien le même."""
    db = Store()
    saturday = timespan.parse("2026-10-10", FRAME.env.tz_of(None)).point  # le jour que la relecture lira
    db.put(memory_c.EVENT_NOTED.draft(text=Content.of("l'anniversaire de mariage d'Alice et Bob"), when=saturday,
                                      all_day=True, about=("user_3", "user_2"), told_by=("user_3",),
                                      heard_by=("user_3",), festive=True), 1)
    ex = Extraction(evenements=[XEvenement(texte="notre anniversaire de mariage", quand="2026-10-10",
                                           personnes=["P1"], messages=[10000], a_feter=True)])

    async def told_by(person, name):
        line = Line(10000, FRAME.now, name, "samedi c'est notre anniversaire de mariage", person)
        return [d.data for d in await drafts(db, ex, (line,), speakers=(Speaker("P1", person, name),),
                                             key=f"private:{person}") if d.type.name == memory_c.EVENT_NOTED.name]

    alice = await told_by("user_2", "Alice")
    assert len(alice) == 1 and alice[0].told_by == ("user_2",) and alice[0].replaces is None
    assert await told_by("user_3", "Bob") == []  # contrôle : redit par Bob, déjà noté
    db.conn.close()
