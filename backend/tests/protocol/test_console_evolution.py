"""Le suivi personnel, ses sources et ses liens depuis l'admin."""

from __future__ import annotations

from datetime import timedelta

import pytest
import time_machine

from mika.contracts import memory as mc
from mika.contracts import projects as pc
from mika.contracts import self_ as c
from mika.faculties.identity import IdentityParams
from mika.faculties.projects.faculty import OBJECTIVE_ADDED
from mika.faculties.self import SelfParams
from mika.faculties.self.inner import keeper_of
from mika.kernel.clock import as_datetime
from mika.kernel.events import Content, VoiceProvenance
from mika.vocab.knowledge import lineage_of
from mika.vocab.lineage import merged
from tests.protocol.test_console_diagnostics import stop
from tests.protocol.test_console_workflows import append
from tests.protocol.test_drawn_pages import drawn
from tests.protocol.test_web import bootstrap, world  # noqa: F401

VOICE = VoiceProvenance(call_id="atelier", persona_hash="v", role="narrative", model="essai")
AIM = "Décrire le trajet de mon regard"
ORIGINAL = "La porte grince dans la cour."
SECRET = "L’ébauche reste ici."
STORY = "Je reconnais les lieux à leurs traces."
WHY = "Je voudrais en parler ensemble."
TRIAL = "Je laisse plus de temps après une question."
FINDING = "La dernière phrase me ramène au seuil."
PAGE = "/admin/vie/devenir"


def life(client, kernel):
    bootstrap(client)
    stop(client, kernel)
    client.portal.call(kernel.set_params, "identity", IdentityParams(owners=("alice",)))
    frame = kernel.mind.frame()
    who = keeper_of(frame)
    assert who == "alice"
    about = (who,)
    ids = append(client, kernel, [mc.REMEMBERED.draft(text=Content.of(text), about=about, told_by=about,
                 heard_by=about, sensitivity=2, importance=0.8) for text in ("Une cour.", "Un atelier.")], "memory").seqs
    lineage = merged(*(lineage_of(i, about, 2, heard_by=about, told_by=about) for i in ids))
    append(client, kernel, [c.INNER_NARRATED.draft(
        text=Content.of(STORY), keeper=who, about=about, sources=ids, lineage=lineage, voice=VOICE,
        aspiration=c.Aspiration(day=1, days=8, sources=ids, revisits=0), aim=Content.of(AIM),
        question=Content.of("Le trajet change-t-il ?"), sketch=Content.of(SECRET),
        trial=Content.of(TRIAL), observations=tuple((i, frame.now) for i in ids), trial_reactions=ids, trial_shift=-0.3,
        motivation=c.Motivation(need="social", pull=0.8, restraint=0.4, days=4, sources=ids),
        feeling=Content.of(WHY))], "self")
    return ids


def compare(client, kernel, *, rewrite=False):
    a, = kernel.mind.frame().state("self").inner.aspirations
    attempt, = append(client, kernel, [c.EXPERIMENT_STARTED.draft(
        aspiration=a.id, question_ref=a.question)], "self").seqs
    result, = append(client, kernel, [c.COMPARED.draft(
        aspiration=a.id, attempt=attempt, question_ref=a.question, author=VOICE, voice=VOICE, about=a.about,
        original_ref=a.kept.ref if rewrite else "", first=None if rewrite else Content.of(ORIGINAL),
        second=Content.of("Autre version confidentielle."), passages=((0, 7), (0, 6)),
        keep="b" if rewrite else "a", finding=Content.of(FINDING), assessment=Content.of("Je préfère la fin."),
        question=Content.of("Quel effet dans un autre ordre ?"))], "self").seqs
    return result


@pytest.mark.parametrize("exit_by", ["expiry", "owner", "withdraw"])
def test_only_active_and_sourced_work_reaches_the_dashboard(world, exit_by):  # noqa: F811
    client, live, _ = world
    kernel = live.kernel
    with time_machine.travel(as_datetime(kernel.mind.clock.now())) as clock:
        ids = life(client, kernel)
        initial = drawn(client, PAGE)
        assert all(t in initial for t in (AIM, TRIAL, WHY, "Planifié"))
        assert SECRET not in initial and "80 %" in initial.replace("\u202f", " ").replace("\xa0", " ")
        clock.shift(timedelta(days=1, minutes=2))
        first = compare(client, kernel)
        clock.shift(timedelta(days=1, minutes=2))
        second = compare(client, kernel, rewrite=True)
        page = drawn(client, PAGE)
        assert all(t in page for t in (AIM, "Budget atteint", "Réécriture · v1 → v2", "Écrit gardé · version 2",
                                       FINDING, "À relire", "2 à intégrer au récit"))
        normalized = page.replace("\u202f", " ").replace("\xa0", " ")
        assert "Au départ · 80 % d’élan · 40 % de retenue" in normalized and "20 %" in normalized
        assert all(t not in page for t in (SECRET, ORIGINAL, "Autre version confidentielle."))
        assert page.index(f'href="#essai-{second}"') < page.index(f'href="#essai-{first}"')
        assert 'id="essai-' + str(second) + '"' in page
        if exit_by == "withdraw":
            append(client, kernel, [mc.RETRACTED.draft(item=ids[0])], "memory")
            assert STORY not in drawn(client, "/admin/vie/soi")
        elif exit_by == "owner":
            client.portal.call(kernel.set_params, "identity", IdentityParams(owners=()))
            assert keeper_of(kernel.mind.frame()) != "alice"
            assert STORY not in drawn(client, "/admin/vie/soi")
        else:
            clock.shift(timedelta(days=7))
        after = drawn(client, PAGE)
        assert not any(t in after for t in (AIM, FINDING, WHY, ORIGINAL, SECRET))


def test_a_reserved_attempt_is_neither_a_result_nor_a_promise(world):  # noqa: F811
    client, live, _ = world
    kernel = live.kernel
    with time_machine.travel(as_datetime(kernel.mind.clock.now())) as clock:
        life(client, kernel)
        clock.shift(timedelta(days=2))
        a, = kernel.mind.frame().state("self").inner.aspirations
        append(client, kernel, [c.EXPERIMENT_STARTED.draft(aspiration=a.id, question_ref=a.question)], "self")
        page = drawn(client, PAGE)
        assert "Essai réservé" in page and "1 / 2 essais" in page and 'class="ev-entry"' not in page
        client.portal.call(kernel.set_params, "self", SelfParams(experiment_budget=0))
        assert "L’atelier est désactivé." in drawn(client, PAGE)


def test_personal_projects_follow_authority_not_mode_and_only_finite_goals_are_counted(world):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    kernel = live.kernel
    stop(client, kernel)
    first, _ = append(client, kernel, [
        pc.PROJECT_CREATED.draft(title=Content.of("Mon atlas"), authority=pc.SELF, mode=pc.PLAIN),
        pc.PROJECT_CREATED.draft(title=Content.of("Projet confié"), authority=pc.USER, mode=pc.PERSONA)
    ], "projects").seqs
    append(client, kernel, [OBJECTIVE_ADDED.draft(project=first, objective=i, text=Content.of(f"Étape {i}"), kind=k)
                            for i, k in enumerate((pc.ONCE, pc.ONCE, pc.CONSTANT, pc.ONCE), 1)], "projects")
    append(client, kernel, [pc.OBJECTIVE_CLOSED.draft(project=first, objective=i, title=Content.of(f"Étape {i}"),
                            status=status) for i, status in enumerate((pc.DONE, pc.BLOCKED), 1)], "projects")
    personal = drawn(client, "/admin/projets/tous?pour=elle")
    assert "Mon atlas" in personal and "Projet confié" not in personal and "33 %" in personal
    assert all(t in personal for t in ("1 bloqué", "1 terminé", "1 ouvert", 'href="/admin/vie/devenir"'))
    other = drawn(client, "/admin/projets/tous?pour=confies")
    assert "Mon atlas" not in other and "Projet confié" in other and "Étape 2" not in other
    assert "Aucun objectif ponctuel" in other
