"""Ce qu'un tiers lui apprend de dur sur quelqu'un qui lui parle (ADR 0362) : Nora lui confie que Théo va mal. Le
lendemain, elle a envie de prendre de ses nouvelles — sans dire pourquoi, ni qui, ni qu'il y a quelque chose. D'une
amie à elle liée à Théo, elle lui écrit d'elle-même ; d'une simple connaissance, l'envie ne se montre que si Théo
lui écrit. Ce que la mémoire en garde se résout à la lecture : un nom relié après coup compte, un élément démenti ou
l'oubli de la conteuse l'emportent."""
from __future__ import annotations

import pytest

from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import others as others_c
from mika.contracts import social as social_c
from mika.kernel.clock import DAY, HOUR
from mika.kernel.events import Content, Origin
from mika.sim.clock import run_virtual
from tests.fixtures.mika import at_paris, befriend, boot, build
from tests.unit.test_life_of_others import Script, chat, events, run, started, until

THEO, NORA, LEA = "ext_1", "ext_2", "ext_3"
THEO_NAME = "name:197c8a8b57e03b87:theo"
SAD = (("sad", 0.8),)
WISH = "Tu as envie de prendre des nouvelles de"
HEARD = "CE QUE TU AVAIS EN TÊTE"
MONDAY_EVENING = at_paris(2026, 9, 28, 20, 0)


async def told(kernel, *, about=(THEO,), told_by=(NORA,), felt=SAD, importance=0.8, secret=True, **kw):
    """Ce que la relecture a retenu de ce que Nora lui a dit de Théo (une croyance)."""
    commit = await kernel.mind.append([memory_c.BELIEVED.draft(
        text=Content.of("Théo s'est fait larguer par sa copine, il va très mal", level=3), about=about,
        sensitivity=3, importance=importance, told_by=told_by, heard_by=told_by, secret=secret, felt=felt, **kw)],
        emitter="memory", correlation="genese:on-dit", origin=Origin.GENESIS)
    return commit.seqs[-1]


async def friends(kernel, *, tied=True):
    """Nora et Théo sont des amis à elle ; Nora a dit (pas en secret) que Théo est son meilleur ami."""
    await befriend(kernel, THEO, social_c.FRIEND)
    await befriend(kernel, NORA, social_c.FRIEND if tied else social_c.ACQUAINTANCE)
    await chat(kernel, THEO, ["salut !", "bonne soirée !"], channel="external")
    await chat(kernel, NORA, ["coucou"], channel="external")
    if tied:
        await kernel.mind.append([memory_c.BELIEVED.draft(
            text=Content.of("Théo est le meilleur ami de Nora", level=1), about=(NORA, THEO), sensitivity=1,
            importance=0.5, told_by=(NORA,), heard_by=(NORA,),
            relations=(memory_c.Relation(subject=NORA, other=THEO, kind="friend", status="active"),))],
            emitter="memory", correlation="genese:lien", origin=Origin.GENESIS)


def heard_now(tmp_path, scenario):
    """Ce que le fait ``memory.HEARD_OF`` dit après ``scenario(kernel)`` (sans modèle)."""
    kernel, clock, _llm, _out = build(tmp_path, Script(), start=MONDAY_EVENING)

    async def main():
        await boot(kernel)
        try:
            await scenario(kernel)
            return kernel.mind.frame().get(memory_c.HEARD_OF)
        finally:
            await kernel.stop()

    return run_virtual(clock, main)


# ── Ce que la mémoire en garde ─────────────────────────────────────────────


def test_what_nora_tells_her_of_theo_is_kept_for_him_and_says_nothing_of_what(tmp_path):
    """La marque : Théo, quand, et qui l'a dit — pas un mot de ce qui a été dit."""

    async def scenario(kernel):
        await chat(kernel, THEO, ["salut"], channel="external")
        await told(kernel)

    heard = heard_now(tmp_path, scenario)
    assert [h.person for h in heard] == [THEO]
    assert [told_by for _at, told_by in heard[0].marks] == [(NORA,)]
    assert "larguer" not in repr(heard) and "copine" not in repr(heard)


@pytest.mark.parametrize("case", [
    "de-sa-bouche", "dans-l-histoire", "deux-personnes", "pas-douloureux", "sans-ressenti", "peu-important",
    "une-prevision", "il-y-a-longtemps", "un-telephone", "son-avis",
])
def test_what_is_not_hearsay_of_something_hard(tmp_path, case):
    """Rien quand Théo l'a dit lui-même ; quand la conteuse est dans l'histoire (sa propre rupture) ; quand l'élément
    concerne deux personnes qui lui parlent (Léa, qui l'a quitté, n'a pas l'envie) ; quand ce n'est pas douloureux
    pour lui, ou que la relecture n'en a rien jugé ; peu important ; une prévision ; un fait ancien ; ce qu'un
    téléphone a montré ; son avis à elle."""
    kw = {
        "de-sa-bouche": {"told_by": (THEO,)},
        "dans-l-histoire": {"about": (THEO, NORA)},
        "deux-personnes": {"about": (THEO, LEA)},
        "pas-douloureux": {"felt": (("joy", 0.8),)},
        "sans-ressenti": {"felt": ()},
        "peu-important": {"importance": 0.4},
        "une-prevision": {"knowledge_kind": "prediction"},
        "il-y-a-longtemps": {"as_of": MONDAY_EVENING - 3 * 365 * DAY},
        "un-telephone": {"told_by": ("phone:0612345678",)},
        "son-avis": {"origin": memory_c.OWN_PRELIMINARY, "knowledge_kind": "opinion", "told_by": (NORA,)},
    }[case]

    async def scenario(kernel):
        await befriend(kernel, LEA, social_c.FRIEND)
        await chat(kernel, LEA, ["coucou"], channel="external")
        await chat(kernel, THEO, ["salut"], channel="external")
        await told(kernel, **kw)

    assert heard_now(tmp_path, scenario) == ()


def test_a_name_linked_afterwards_counts_and_a_retraction_or_forgetting_nora_takes_it_away(tmp_path):
    """Nora parle de « Théo » : tant que ce nom n'est relié à personne, rien ; relié au compte de Théo, l'envie est
    là (résolue à la lecture). Démentie par l'opératrice, elle s'en va ; une autre, oubliée avec Nora."""
    seen = {}

    async def scenario(kernel):
        await chat(kernel, THEO, ["salut"], channel="external")
        first = await told(kernel, about=(THEO_NAME,))
        seen["unlinked"] = kernel.mind.frame().get(memory_c.HEARD_OF)
        await kernel.mind.append([identity_c.NAME_BOUND.draft(name=THEO_NAME, person=THEO)],
                                 emitter=identity_c.OWNER, correlation="liaison")
        seen["linked"] = kernel.mind.frame().get(memory_c.HEARD_OF)
        await kernel.mind.append([memory_c.RETRACTED.draft(item=first)], emitter="memory", correlation="dementi")
        seen["retracted"] = kernel.mind.frame().get(memory_c.HEARD_OF)
        await told(kernel)
        seen["again"] = kernel.mind.frame().get(memory_c.HEARD_OF)
        await kernel.forget(NORA)

    seen["forgotten"] = heard_now(tmp_path, scenario)
    assert seen["unlinked"] == ()
    assert [h.person for h in seen["linked"]] == [THEO]
    assert [told_by for _at, told_by in seen["linked"][0].marks] == [(NORA,)]
    assert seen["retracted"] == ()
    assert [h.person for h in seen["again"]] == [THEO]
    assert seen["forgotten"] == ()


# ── Ce qu'elle en fait ─────────────────────────────────────────────────────


@pytest.mark.parametrize("tied", [True, False], ids=["une-amie-commune", "une-connaissance"])
def test_the_day_after_nora_confides_she_checks_in_on_theo_without_a_word_of_why(tmp_path, tied):
    """Lundi soir, Nora lui confie en secret que Théo va très mal. Le lendemain après-midi — pas le soir même —, elle
    prend de ses nouvelles, une fois ; la consigne ne dit ni ce qui se passe, ni qui le lui a dit. Pas de murmure.
    L'envie est entière quand Nora est une amie à elle qui a dit que Théo est son meilleur ami ; d'une simple
    connaissance, la moitié (elle y pense moins, et écrit plus rarement d'elle-même)."""
    script = Script(initiative="Coucou Théo, comment tu vas ? [EMOTION:happy:0.4]")
    box = {}

    async def scenario(kernel):
        await friends(kernel, tied=tied)
        await until(kernel, MONDAY_EVENING)
        await told(kernel)
        await until(kernel, at_paris(2026, 10, 1, 12, 0))
        got = started(kernel, others_c.CHECK_IN_HEARD)
        if got:
            chosen = next(e for e in events(kernel, "kernel.selected") if e.seq == got[0].data.selected)
            box["evidence"] = [v for row in chosen.data.rows for _owner, why, v in row.parts
                               if why == others_c.CHECK_IN_HEARD]
        return got

    reached = run(tmp_path, scenario, script, start=at_paris(2026, 9, 28, 18, 0))
    assert len(reached) == 1, reached
    assert reached[0].at >= MONDAY_EVENING + 18 * HOUR, "le lendemain, pas le soir même"
    assert box["evidence"] == [9.5 if tied else 4.75]
    brief = script.prompts("initiative", THEO)[-1]
    assert WISH in brief
    assert "Nora" not in brief and "larguer" not in brief and "copine" not in brief
    assert not [r for r in script.calls if r.role == "murmur"]


def test_when_he_writes_first_it_shows_once_and_she_does_not_check_in_after(tmp_path):
    """Théo lui écrit le lendemain matin, avant qu'elle ne pense à lui écrire : sa première réponse sait qu'elle
    avait envie d'avoir de ses nouvelles (un fait, sans raison ni conduite) ; la suivante, plus. Et puisqu'ils se
    sont parlé, pas d'initiative ensuite."""
    script = Script(reply=lambda m: "ça va et toi ? [EMOTION:happy:0.4]")

    async def scenario(kernel):
        await friends(kernel)
        await until(kernel, MONDAY_EVENING)
        await told(kernel)
        await until(kernel, at_paris(2026, 9, 29, 9, 0))
        await chat(kernel, THEO, ["salut, quoi de neuf ?", "moi ça va, la routine"], channel="external",
                   display_name="Théo")
        await until(kernel, at_paris(2026, 10, 1, 12, 0))
        return started(kernel, others_c.CHECK_IN_HEARD)

    assert run(tmp_path, scenario, script, start=at_paris(2026, 9, 28, 18, 0)) == []
    first = [p for p in script.prompts("reply", THEO) if p.rstrip().endswith("quoi de neuf ?")]
    second = [p for p in script.prompts("reply", THEO) if p.rstrip().endswith("la routine")]
    assert HEARD in first[-1] and "Tu avais envie d'avoir des nouvelles de « " in first[-1]
    assert HEARD not in second[-1]
    line = first[-1].split(HEARD, 1)[1].split("---", 1)[0]
    assert "Nora" not in line and "larguer" not in line


def test_he_wrote_first_in_a_room_so_the_line_waits_for_a_private_word(tmp_path):
    """Dans un salon, rien ; en privé ensuite, la ligne. Et puisqu'il a écrit depuis, pas d'initiative."""
    script = Script(reply=lambda m: "coucou [EMOTION:happy:0.4]")

    async def scenario(kernel):
        await friends(kernel)
        await until(kernel, MONDAY_EVENING)
        await told(kernel)
        await until(kernel, at_paris(2026, 9, 29, 10, 0))
        await chat(kernel, THEO, ["salut tout le monde, Mika ?"], channel="external", room="salon", public=True)
        await chat(kernel, THEO, ["re, en privé"], channel="external")
        await until(kernel, at_paris(2026, 9, 30, 20, 0))
        return started(kernel, others_c.CHECK_IN_HEARD)

    assert run(tmp_path, scenario, script, start=at_paris(2026, 9, 28, 18, 0)) == []
    room = [p for p in script.prompts("reply", THEO) if p.rstrip().endswith("Mika ?")]
    private = [p for p in script.prompts("reply", THEO) if p.rstrip().endswith("re, en privé")]
    assert room and all(HEARD not in p for p in room)
    assert private and HEARD in private[-1]
