"""Les moments des proches de ceux qui lui parlent (ADR 0360) : « ma mère se fait opérer jeudi » fait partie de la vie
de qui le raconte. La relecture range ce moment sous le proche et sous la conteuse (sonde réelle du 2026-12-08,
trois fois sur trois) ; ce que les attentions et « CE QUI SE PASSE DANS SA VIE » en font est ce qu'elles font d'un
moment de la conteuse elle-même. Le moment de quelqu'un de plus loin, rangé sous lui seul, ne lui revient pas."""
from __future__ import annotations

import pytest

from mika.contracts import memory as memory_c
from mika.contracts import others as others_c
from mika.contracts import social as social_c
from mika.kernel.events import Content, Origin
from tests.fixtures.memory import section
from tests.fixtures.mika import at_paris, befriend
from tests.unit.test_life_of_others import LIFE, Script, chat, run, started, until

MUM = "name:197c8a8b57e03b87:maman"
COLLEAGUE = "name:197c8a8b57e03b87:bastien"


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
