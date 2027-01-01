"""Le suivi personnel, ses sources et ses liens depuis l'admin."""

from __future__ import annotations

from datetime import timedelta

import pytest
import time_machine

from mika.contracts import goals as gc
from mika.contracts import memory as mc
from mika.contracts import projects as pc
from mika.contracts import self_ as c
from mika.faculties.identity import IdentityParams
from mika.faculties.projects.faculty import OBJECTIVE_ADDED
from mika.faculties.self import SelfParams
from mika.faculties.self.inner import keeper_of
from mika.kernel.clock import DAY, as_datetime
from mika.kernel.events import Content, VoiceProvenance
from mika.vocab.knowledge import lineage_of
from mika.vocab.lineage import merged
from tests.protocol.test_console_diagnostics import stop
from tests.protocol.test_console_workflows import append
from tests.protocol.test_drawn_pages import drawn
from tests.protocol.test_web import bootstrap, csrf, world  # noqa: F401

VOICE = VoiceProvenance(call_id="atelier", persona_hash="v", role="narrative", model="essai")
AIM = "Décrire le trajet de mon regard"
ORIGINAL = "La porte grince dans la cour."
SECRET = "L’ébauche reste ici."
STORY = "Je reconnais les lieux à leurs traces."
WHY = "Je voudrais en parler ensemble."
TRIAL = "Je laisse plus de temps après une question."
FINDING = "La dernière phrase me ramène au seuil."
OBSERVATION = "Les deux débuts placent la porte à des distances différentes."
HYPOTHESIS = "Ce détour pourrait rendre le retour plus sensible."
LIMIT = "Il me manque une écoute à voix haute."
PAGE = "/admin/vie/devenir"


def life(client, kernel, *, days=8):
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
        aspiration=c.Aspiration(day=1, days=days, sources=ids, revisits=0), aim=Content.of(AIM),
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
        anchors=a.anchors, original_ref=a.kept.ref if rewrite else "", first=None if rewrite else Content.of(ORIGINAL),
        second=Content.of("Autre version confidentielle."), passages=((0, 7), (0, 6)),
        observation=Content.of(OBSERVATION), hypothesis=Content.of(HYPOTHESIS), limitation=Content.of(LIMIT),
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
                                       FINDING, OBSERVATION, HYPOTHESIS, LIMIT, "À relire", "2 à intégrer au récit"))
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
        assert not any(t in after for t in (AIM, FINDING, WHY, ORIGINAL, SECRET, OBSERVATION, HYPOTHESIS, LIMIT))


@pytest.mark.parametrize("medium,title,left,right", [
    ("drawing", "Dessin", "dot(1,2,3)", "dot(1,2,4)"),
    ("calculation", "Calcul", "print(2+3)", "print(2*3)"),
])
def test_private_programs_only_show_the_method_and_version(world, medium, title, left, right):  # noqa: F811
    from mika.faculties.self import studio

    client, live, _ = world
    kernel = live.kernel
    with time_machine.travel(as_datetime(kernel.mind.clock.now())) as clock:
        life(client, kernel)
        clock.shift(timedelta(days=1, minutes=2))
        a, = kernel.mind.frame().state("self").inner.aspirations
        attempt, = append(client, kernel, [c.EXPERIMENT_STARTED.draft(
            aspiration=a.id, question_ref=a.question)], "self").seqs
        x, y = studio.render(left).text, studio.render(right).text
        i = 2 if medium == "drawing" else 0
        span = studio.evidence(x, y, x.splitlines()[i], y.splitlines()[i])
        append(client, kernel, [c.COMPARED.draft(
            aspiration=a.id, attempt=attempt, question_ref=a.question, author=VOICE, voice=VOICE, about=a.about,
            anchors=a.anchors, medium=medium, first_program=Content.of(left), second_program=Content.of(right),
            first=Content.of(x), second=Content.of(y), passages=span, keep="a", finding=Content.of(FINDING),
            assessment=Content.of("Le premier me plaît davantage."))], "self")
        page = drawn(client, PAGE)
        assert f"{title} gardé · version 1" in page and f"<strong>{title}</strong>" in page
        assert all(t not in page for t in (left, right, x.splitlines()[i], y.splitlines()[i], "Écrit gardé"))


def test_the_new_reason_links_to_its_assessment_and_disappears_with_the_source(world):  # noqa: F811
    client, live, _ = world
    kernel = live.kernel
    with time_machine.travel(as_datetime(kernel.mind.clock.now())) as clock:
        ids = life(client, kernel)
        clock.shift(timedelta(days=1, minutes=2))
        result = compare(client, kernel)
        a, = kernel.mind.frame().state("self").inner.aspirations
        reason = "Je veux pouvoir revenir à cette impression en changeant le point de départ."
        review = c.Maturation(aspiration=a.id, assessment=result, budget=2)
        seq, = append(client, kernel, [c.INNER_NARRATED.draft(
            text=Content.of(STORY), keeper="alice", about=a.about, sources=ids, lineage=a.lineage, voice=VOICE,
            maturation=review, comparisons_seen=(result,), support=Content.of(reason))], "self").seqs
        before = kernel.mind.frame().state("self").inner
        assert before.aspirations[0].comparison.matured_at == seq
        client.portal.call(kernel.mind.rebuild, ["memory", "self"])
        assert kernel.mind.frame().state("self").inner == before
        page = drawn(client, PAGE)
        assert reason in page and "Ce qui compte pour elle" in page and SECRET not in page
        timeline = frise(client)
        assert "Motif précisé" in timeline and f'href="#essai-{result}">Bilan relu' in timeline
        assert reason not in timeline

        clock.shift(timedelta(days=1, minutes=2))
        second = compare(client, kernel, rewrite=True)
        changed = "Je cherche maintenant à faire sentir la distance entre deux gestes."
        append(client, kernel, [c.INNER_NARRATED.draft(
            text=Content.of(STORY), keeper="alice", about=a.about, sources=ids, lineage=a.lineage, voice=VOICE,
            maturation=c.Maturation(aspiration=a.id, assessment=second, budget=2),
            comparisons_seen=(second,), support=Content.of(changed))], "self")
        timeline = frise(client)
        assert timeline.count("Motif précisé") == 2
        assert all(f'href="#essai-{i}">Bilan relu' in timeline for i in (result, second))
        page = drawn(client, PAGE)
        assert changed in page and reason not in page
        append(client, kernel, [mc.RETRACTED.draft(item=ids[0])], "memory")
        page = drawn(client, PAGE)
        assert reason not in page and changed not in page and "Motif précisé" not in page


def test_a_discovery_shows_its_origin_and_both_sides_of_the_choice(world):  # noqa: F811
    client, live, _ = world
    kernel = live.kernel
    with time_machine.travel(as_datetime(kernel.mind.clock.now())) as clock:
        ids = life(client, kernel)
        clock.shift(timedelta(days=1, minutes=2))
        result = compare(client, kernel)
        a, = kernel.mind.frame().state("self").inner.aspirations
        review = c.Maturation(aspiration=a.id, assessment=result, budget=2)
        aim = "Écrire un carnet des seuils."
        reason = "Je me demande ce qui me donne envie de franchir une porte."
        append(client, kernel, [c.INNER_NARRATED.draft(
            text=Content.of(STORY), keeper="alice", about=a.about, sources=ids, lineage=a.lineage, voice=VOICE,
            aspiration=c.Aspiration(day=2, days=8, sources=(), revisits=0, discovery=review),
            comparisons_seen=(result,), aim=Content.of(aim), support=Content.of(reason),
            question=Content.of("Le son compte-t-il davantage que la lumière ?"))], "self")
        page = drawn(client, PAGE)
        origin = f"Découverte personnelle · bilan nº {result}"
        assert all(t in page for t in (origin, aim, reason, "Solde des transferts +1", "Solde des transferts -1"))
        assert SECRET not in page and ORIGINAL not in page
        timeline = frise(client)
        assert "Aspiration née d’un essai" in timeline and f'href="#essai-{result}">Bilan relu' in timeline
        append(client, kernel, [mc.RETRACTED.draft(item=ids[0])], "memory")
        after = drawn(client, PAGE)
        assert all(t not in after for t in (origin, aim, reason, "Aspiration née d’un essai"))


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


def frise(client, query=""):
    return drawn(client, PAGE + query).split('id="devenir-frise"', 1)[1].split('id="devenir-sait"', 1)[0]


def monday(kernel):
    day = kernel.mind.frame().local().date()
    return (day - timedelta(days=day.weekday())).isoformat()


@pytest.mark.parametrize("seen", [False, True])
def test_three_weeks_of_one_aspiration_only_credit_the_assessments_she_saw(world, seen):  # noqa: F811
    client, live, _ = world
    kernel = live.kernel
    with time_machine.travel(as_datetime(kernel.mind.clock.now())) as clock:
        ids = life(client, kernel, days=60)
        first = monday(kernel)
        clock.shift(timedelta(days=8))
        result = compare(client, kernel)
        middle = monday(kernel)
        clock.shift(timedelta(days=8))
        previous, = kernel.mind.frame().state("self").inner.aspirations
        new = "Revenir sur les lieux à l’heure où ils se vident"
        current, = append(client, kernel, [c.INNER_NARRATED.draft(
            text=Content.of(STORY), keeper="alice", about=previous.about, sources=ids, lineage=previous.lineage,
            voice=VOICE, aspiration=c.Aspiration(day=17, days=45, sources=ids, revisits=previous.id),
            aim=Content.of(new), comparisons_seen=(result,) if seen else ())], "self").seqs
        # Le scénario traverse la fin de la session de l’opérateur.
        login = client.post("/auth/login", json={"username": "adrien", "password": "un-mot-de-passe-long"},
                            headers=csrf(client))
        assert login.status_code == 200
        page = frise(client)
        assert page.count('class="ev-week"') == 8
        assert page.index("Aspiration reprise") < page.index("Deux écrits") < page.index("Nouvelle aspiration")
        assert new in page and AIM in page and f'href="#aspiration-{current}"' in page
        assert (f'href="#essai-{result}">Bilan relu' in page) is seen
        assert not any(t in page for t in (ORIGINAL, SECRET, STORY, WHY))
        week = frise(client, f"?semaine={middle}&axe=atelier")
        assert 'aria-current="date"' in week and "Deux écrits" in week and "Aspiration reprise" not in week
        assert f'href="?axe=atelier&semaine={first}#devenir-frise"' in week
        assert f'href="#essai-{result}"' in week and 'href="?axe=atelier#devenir-frise"' in week
        assert "Nouvelle aspiration" in frise(client, f"?semaine={first}&axe=atelier")
        assert "Aucun repère" in frise(client, "?axe=projets")
        append(client, kernel, [mc.RETRACTED.draft(item=ids[0])], "memory")
        assert all(t not in drawn(client, PAGE) for t in (AIM, new, "Bilan relu", ORIGINAL, SECRET))


def test_timeline_counts_before_pagination_and_keeps_only_live_personal_projects(world):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    kernel = live.kernel
    stop(client, kernel)
    projects = append(client, kernel, [
        pc.PROJECT_CREATED.draft(title=Content.of(f"Carnet {i:02}"), authority=pc.SELF, mode=pc.PLAIN)
        for i in range(12)], "projects").seqs
    append(client, kernel, [pc.PROJECT_CREATED.draft(title=Content.of("Sur commande"), authority=pc.USER,
                                                      mode=pc.PERSONA),
                            pc.PROJECT_ARCHIVED.draft(project=projects[0])], "projects")
    query = f"?axe=projets&semaine={monday(kernel)}"
    page = frise(client, query)
    assert "11 repères" in page and page.count('class="ev-event"') == 10
    assert "Carnet 11" in page and "Sur commande" not in page
    assert "page_frise=2#devenir-frise" in page and f'/fiche/project/{projects[-1]}' in page
    end = frise(client, query + "&page_frise=2")
    assert "11 repères" in end and end.count('class="ev-event"') == 1
    assert "Carnet 01" in end and "Carnet 00" not in end
    assert "11 repères" in frise(client, "?axe=inconnu&semaine=jamais&page_frise=-9")


def test_a_secret_replacement_hides_the_former_words_in_both_views(world):  # noqa: F811
    client, live, _ = world
    kernel = live.kernel
    life(client, kernel)
    args = dict(about_self=True, durable=True, knowledge_kind="opinion", sensitivity=0)
    old, private = append(client, kernel, [
        mc.BELIEVED.draft(text=Content.of("Je préfère le silence."), **args),
        mc.BELIEVED.draft(text=Content.of("Mes mots confidentiels."), secret=True, **args)], "memory").seqs
    append(client, kernel, [
        mc.BELIEVED.draft(text=Content.of("Je préfère chanter."), replaces=old, **args),
        mc.BELIEVED.draft(text=Content.of("Mon autre secret."), secret=True, replaces=private, **args)], "memory")
    page = frise(client, "?axe=interieur")
    assert "Je préfère chanter." in page and "Je préfère le silence." in page
    assert "Avis révisé" in page and 'href="#devenir-avis"' in page
    whole = drawn(client, PAGE)
    assert "Mes mots confidentiels." not in whole and "Mon autre secret." not in whole


@pytest.mark.parametrize("case", ["unproven", "legacy", "file", "mismatch"])
def test_one_trial_links_only_its_own_project_and_verified_outcome(world, case):  # noqa: F811
    client, live, _ = world
    kernel = live.kernel
    frame = kernel.mind.frame
    with time_machine.travel(as_datetime(kernel.mind.clock.now())) as clock:
        ids = life(client, kernel, days=30)
        clock.shift(timedelta(days=2))
        a, = frame().get(c.ASPIRATIONS_FOR("alice"))
        topic = frame().get(c.INTERESTS)[0]
        attempt, = append(client, kernel, [c.EXPERIMENT_STARTED.draft(
            aspiration=a.id, question_ref=a.question)], "self").seqs
        inquiry, = append(client, kernel, [c.INQUIRED.draft(
            aspiration=a.id, question_ref=a.question, attempt=attempt, expectation=Content.of(SECRET),
            topic=topic.topic, about=a.about, days=15, voice=VOICE, project_trial=True)], "self").seqs
        assert "Projet envisagé" in drawn(client, PAGE)
        title = Content.of("Le trajet de la lumière")
        goal, = append(client, kernel, [gc.GOAL_OPENED.draft(kind=gc.EXPLORATION, authority=gc.SELF,
            title=title, bundles=("goals", "projects"), origin=gc.FROM_INTEREST, source=topic.source,
            sensitivity=0, project_trial=True)], "goals").seqs
        first, second = append(client, kernel, [pc.PROJECT_CREATED.draft(
            title=title, authority=pc.SELF, source=f"goal:{i}", local_trial=True,
            sensitivity=0, bundles=("projects", "workshop")) for i in (goal - 1, goal)], "projects").seqs
        page = drawn(client, PAGE)
        assert "En projet" in page and f"Voir le projet nº {second}" in page and f"Voir le projet nº {first}" not in page
        result = Content.of("Le soleil est visible au seuil.", level=2)
        proven = case != "unproven"
        commit = "a" * 40 if proven else ""
        version = "b" * 40 if case == "mismatch" else commit if case == "file" else ""
        for pid in (first, second):
            append(client, kernel, [OBJECTIVE_ADDED.draft(project=pid, objective=1, text=title, author="self")], "projects")
            _, closing = append(client, kernel, [
                pc.RUN_REPORTED.draft(project=pid, objective=1, verdict=pc.DONE, summary=result,
                                      proven=proven, proof="commit" if proven else "", commit=commit),
                pc.OBJECTIVE_CLOSED.draft(project=pid, objective=1, status=pc.DONE, title=title, result=result,
                                          authority=pc.SELF, sensitivity=0, trial_commit=version)], "projects").seqs
            current, = frame().get(c.ASPIRATIONS_FOR("alice"))
            if pid == first:
                assert not current.inquiry.outcome
        assert current.inquiry.outcome.closing == closing
        assert bool(frame().get(pc.TRIAL_RESULT((second, 1)))) == proven
        if not proven or case == "mismatch":
            assert "Le résultat du projet attend son bilan" not in drawn(client, PAGE)
            return
        assert "Le résultat du projet attend son bilan" in drawn(client, PAGE)
        review, = append(client, kernel, [c.EXPERIMENT_STARTED.draft(
            aspiration=a.id, question_ref=a.question, resume=inquiry)], "self").seqs
        seq, = append(client, kernel, [c.PROJECT_REVIEWED.draft(
            aspiration=a.id, question_ref=a.question, attempt=review, author=VOICE, voice=VOICE, about=a.about,
            inquiry=inquiry, goal=goal, project=second, objective=1, closing=closing, status=pc.DONE,
            passage=(0, 20), assessment=Content.of(FINDING), artifact=int(case == "file"),
            files_seen=int(case == "file"), memories_seen=ids if case == "file" else ())], "self").seqs
        append(client, kernel, [c.INNER_NARRATED.draft(
            text=Content.of(STORY), keeper="alice", about=a.about, sources=ids, lineage=a.lineage, voice=VOICE,
            aspiration=c.Aspiration(day=1, days=30, sources=ids, revisits=a.id, project_review=seq),
            aim=Content.of("Suivre la lumière"), comparisons_seen=(seq,))], "self")
        page = drawn(client, PAGE)
        assert "Cap revu après un projet" in page and f' href="#essai-{seq}"' in page
        assert "Objectif réalisé" in page and FINDING in page and f"Voir le projet nº {second}" in page
        assert ("Objectif réalisé · fichier nº 1" in page) == (case == "file")
        assert SECRET not in page and result.text not in page
        append(client, kernel, [mc.RETRACTED.draft(item=ids[0])], "memory")
        page = drawn(client, PAGE)
        assert FINDING not in page and f"Voir le projet nº {second}" not in page


def test_a_deferred_idea_is_visible_without_an_experiment_and_follows_its_owner(world):  # noqa: F811
    client, live, _ = world
    kernel = live.kernel
    with time_machine.travel(as_datetime(kernel.mind.clock.now())) as clock:
        ids = life(client, kernel)
        clock.shift(timedelta(days=1, minutes=2))
        a, = kernel.mind.frame().state("self").inner.aspirations
        attempt, = append(client, kernel, [c.EXPERIMENT_STARTED.draft(
            aspiration=a.id, question_ref=a.question)], "self").seqs
        append(client, kernel, [c.EXPERIMENT_DEFERRED.draft(
            aspiration=a.id, question_ref=a.question, attempt=attempt, voice=VOICE, about=a.about,
            hypothesis=Content.of(HYPOTHESIS), limitation=Content.of(LIMIT))], "self")
        before = kernel.mind.frame().state("self").inner
        assert before.aspirations[0].deferred and not before.aspirations[0].experiences
        client.portal.call(kernel.mind.rebuild, ["memory", "self"])
        assert kernel.mind.frame().state("self").inner == before
        page = drawn(client, PAGE)
        assert all(t in page for t in ("Essai différé", "Au moment de différer", HYPOTHESIS, LIMIT))
        assert SECRET not in page and "Son constat sur les pièces" not in page
        append(client, kernel, [mc.RETRACTED.draft(item=ids[0])], "memory")
        page = drawn(client, PAGE)
        assert HYPOTHESIS not in page and LIMIT not in page


def test_a_withheld_proposal_has_no_project_or_assessment_and_cannot_turn_into_a_pass(world):  # noqa: F811
    client, live, _ = world
    kernel = live.kernel
    with time_machine.travel(as_datetime(kernel.mind.clock.now())) as clock:
        ids = life(client, kernel)
        clock.shift(timedelta(days=1, minutes=2))
        a, = kernel.mind.frame().state("self").inner.aspirations
        attempt, = append(client, kernel, [c.EXPERIMENT_STARTED.draft(
            aspiration=a.id, question_ref=a.question)], "self").seqs
        mark = c.OBJECTIVE_WITHHELD.draft(aspiration=a.id, question_ref=a.question, attempt=attempt)
        append(client, kernel, [mark], "self")
        append(client, kernel, [c.EXPERIMENT_DEFERRED.draft(
            aspiration=a.id, question_ref=a.question, attempt=attempt, voice=VOICE, about=a.about)], "self")
        client.portal.call(kernel.mind.rebuild, ["memory", "self"])
        work, = kernel.mind.frame().state("self").inner.aspirations
        assert work.withheld and not work.deferred and not work.inquiry and not work.comparison
        assert work.attempts == 1 and work.question == a.question
        page = drawn(client, PAGE)
        assert "Objectif non transmis" in page and "Essai différé" not in page
        append(client, kernel, [mc.RETRACTED.draft(item=ids[0])], "memory")
        assert "Objectif non transmis" not in drawn(client, PAGE)


def test_affinity_without_portrait_shows_dates_and_use_but_no_private_evidence(world):  # noqa: F811
    client, live, _ = world
    kernel = live.kernel
    with time_machine.travel(as_datetime(kernel.mind.clock.now())) as clock:
        ids = life(client, kernel, days=42)
        mind = kernel.mind
        client.portal.call(kernel.set_params, "self", SelfParams(experiment_budget=3, narrative_lookback_us=2 * DAY))
        clock.shift(timedelta(days=1, minutes=2))
        one = compare(client, kernel)
        clock.shift(timedelta(days=3))
        a, = mind.frame().state("self").inner.aspirations
        attempt, = append(client, kernel, [c.EXPERIMENT_STARTED.draft(
            aspiration=a.id, question_ref=a.question)], "self").seqs
        feeling = "Le résultat plus petit me donne une impression de calme."
        two, = append(client, kernel, [c.COMPARED.draft(
            aspiration=a.id, attempt=attempt, question_ref=a.question, author=VOICE, voice=VOICE, about=a.about,
            anchors=a.anchors, medium="calculation", first_program=Content.of("print(23)"), second_program=Content.of("print(57)"),
            first=Content.of("n00|23"), second=Content.of("n00|57"), passages=((0, 6), (0, 6)),
            observation=Content.of("Je réduis le nombre de points dans la première variante."),
            finding=Content.of(feeling), assessment=Content.of("Je reprendrai plus tard."),
            question=Content.of("Et si je changeais l’échelle ?"))], "self").seqs
        note = "Quand je varie les dimensions, je me demande si je préfère la retenue."
        gesture = "Je fais varier la distance entre deux repères pour laisser deviner ce qui les relie."
        revision, = append(client, kernel, [c.LOOKED_BACK.draft(
            keeper="alice", through=two, results=(one, two), about=a.about, citations=(), lineage=a.lineage,
            past=None, present=None, influence=None, wish=None, voice=VOICE,
            affinity=Content.of(note), affinity_sources=(one, two), style=Content.of(gesture))], "self").seqs
        page = drawn(client, PAGE)
        assert len(mind.frame().state("self").inner.life.affinities) == 1
        assert all(t in page for t in (note, "Affinité créative", "À confronter à un prochain choix"))
        card = page.split('id="ev-affinity-title"', 1)[1].split("</section>", 1)[0]
        assert all(t in card for t in ("Deux écrits", "Calcul", "Sa manière de créer", gesture))
        assert all(t not in card for t in (FINDING, feeling, ORIGINAL, "n00|23", "print(23)"))
        clock.shift(timedelta(days=2))
        a, = mind.frame().state("self").inner.aspirations
        attempt, = append(client, kernel, [c.EXPERIMENT_STARTED.draft(
            aspiration=a.id, question_ref=a.question)], "self").seqs
        three, = append(client, kernel, [c.COMPARED.draft(
            aspiration=a.id, attempt=attempt, question_ref=a.question, author=VOICE, voice=VOICE, about=a.about,
            anchors=a.anchors, first=Content.of("Le matin."), second=Content.of("Le soir."),
            passages=((0, 9), (0, 8)), finding=Content.of("Les deux instants me semblent si différents."),
            assessment=Content.of("Je garde cette piste."), affinity_seen=revision)], "self").seqs
        other = "Je préfère parfois faire entendre deux voix différentes."
        append(client, kernel, [c.LOOKED_BACK.draft(
            keeper="alice", through=three, results=(one, two, three), about=a.about, citations=(), lineage=a.lineage,
            past=None, present=None, influence=None, wish=None, voice=VOICE, retired=0,
            affinity=Content.of(other), affinity_sources=(two, three))], "self")
        page = drawn(client, PAGE)
        assert page.count('id="ev-affinity-title"') == 1 and page.count('id="ev-affinity-title-2"') == 1
        assert all(t in page for t in (other, note, gesture, "Relue avant un choix", "À confronter à un prochain choix"))
        append(client, kernel, [mc.RETRACTED.draft(item=ids[0])], "memory")
        assert all(t not in drawn(client, PAGE) for t in (note, gesture, other))
