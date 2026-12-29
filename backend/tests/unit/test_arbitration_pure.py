"""Preuve M0 — arbitrage pur : cumul, ANY, veto, aucun déclenchement sans intensité."""

from __future__ import annotations

import random

from mika.app.composition import arbitration
from mika.contracts import agency, forge, goals, needs, others, social
from mika.kernel.arbitration import Anyone, Candidate, Modulation, pool, sigmoid, thin
from mika.kernel.guards import Guard
from mika.kernel.registry import ArbitrationPolicy
from mika.kernel.state import FrozenDict

POLICY = ArbitrationPolicy(thresholds={"INITIATIVE": 1.0}, max_rates={"INITIATIVE": 1 / 600})


def no_mod(view):
    return []


def test_guards_alone_never_trigger_an_initiative_but_still_carry_a_general_desire():
    guard = Guard("se raviser", predicate=lambda _: True)
    carriers = [("agency", Candidate("INITIATIVE", "alice", agency.SECOND_THOUGHTS, 0, guards=(guard,))),
                ("social", Candidate("INITIATIVE", "alice", social.PRESENT_PERSON, 0, resources=frozenset({"floor"})))]
    for parts in (carriers, carriers[:1], carriers[1:]):
        assert not pool(parts, arbitration(), no_mod)
    for owner, motive in (("needs", Candidate("INITIATIVE", Anyone.ANY, needs.NEED_SOCIAL, 1)),
                          ("others", Candidate("INITIATIVE", "alice", others.FOLLOW_UP, 4))):
        row, = pool([*carriers, (owner, motive)], arbitration(), no_mod)
        assert row.hazard > 0 and row.guards == (guard,) and row.resources == {"floor"}


def test_only_the_selected_subject_contributes_to_the_initiative():
    due = Candidate("INITIATIVE", "alice", goals.REMIND, 4, FrozenDict({"subject": "goal:1"}),
                    resources=frozenset({"floor"}), deadline=90)
    moment = Candidate("INITIATIVE", "alice", others.FOLLOW_UP, 12, FrozenDict({"subject": "event:2"}),
                       resources=frozenset({"other"}), deadline=10, guards=(Guard("dépassé", predicate=lambda _: False),),
                       awaited=True)
    offers = [("goals", due), ("others", moment), ("forge", Candidate("INITIATIVE", "alice", forge.APP_ALERT, 9)),
              ("needs", Candidate("INITIATIVE", Anyone.ANY, "envie", 1))]
    for proposals in (offers, offers[::-1]):
        views = []
        row, = pool(proposals, arbitration(), lambda view: views.append(view) or [])
        assert set(views[0].reasons) == {"envie", goals.REMIND}
        assert views[0].strongest == 4 and row.evidence == 5
        assert row.args == due.args and row.resources == due.resources
        assert row.deadline == 90 and not row.guards and not row.awaited


def test_one_reflection_on_a_confidence_can_go_with_the_check_in_in_either_order():
    concern = Candidate("INITIATIVE", "alice", others.CHECK_IN, 6)
    earlier = Candidate("INITIATIVE", "alice", goals.SHARE, 2, FrozenDict({"subject": "goal:1"}),
                        accompanies=others.CHECK_IN)
    unrelated = Candidate("INITIATIVE", "alice", goals.SHARE, 3, FrozenDict({"subject": "goal:3"}))
    for evidence in (4, 8):
        reflection = Candidate("INITIATIVE", "alice", goals.SHARE, evidence, FrozenDict({"subject": "goal:2"}),
                               accompanies=others.CHECK_IN)
        offers = [("goals", earlier), ("goals", reflection), ("others", concern), ("goals", unrelated)]
        for proposals in (offers, offers[::-1]):
            row, = pool(proposals, arbitration(), no_mod)
            assert row.args == reflection.args and row.evidence == 6 + evidence
            assert len(row.parts) == 2 and ("others", others.CHECK_IN, 6) in row.parts
    separate, = pool([("others", concern), ("goals", unrelated)], arbitration(), no_mod)
    assert separate.evidence == 6 and not separate.args


def ceiling(rows):
    """Une borne de l'intensité totale qui ne dépend pas des intensités (σ ≤ 1) : le plafond de chaque ligne sans
    veto. Elle reste positive quand toutes les intensités sont nulles, ce que le tirage doit alors refuser."""
    return sum(POLICY.max_rates.get(r.kind, 0.0) for r in rows if not r.vetoes)


def test_two_weak_reasons_pool_over_the_threshold():
    alone = pool([("social", Candidate("INITIATIVE", "alice", "salut", 0.6))], POLICY, no_mod)
    both = pool(
        [("social", Candidate("INITIATIVE", "alice", "salut", 0.6)),
         ("needs", Candidate("INITIATIVE", "alice", "ennui", 0.6))],
        POLICY, no_mod,
    )
    assert alone[0].score < 0 < both[0].score
    assert both[0].hazard > alone[0].hazard


def test_any_supports_every_targeted_row_of_its_kind():
    rows = pool(
        [("needs", Candidate("INITIATIVE", Anyone.ANY, "envie_de_parler", 0.8)),
         ("social", Candidate("INITIATIVE", "alice", "manque", 0.3)),
         ("social", Candidate("INITIATIVE", "bob", "manque", 0.3))],
        POLICY, no_mod,
    )
    assert {r.target for r in rows} == {"alice", "bob"}
    assert all(abs(r.evidence - 1.1) < 1e-9 for r in rows)


def test_a_motive_already_counted_in_a_discovery_still_supports_the_other_person():
    policy = arbitration()
    topic = Candidate("INITIATIVE", "alice", goals.SHARE, 5, includes_any=frozenset({needs.NEED_SOCIAL}))
    chat = Candidate("INITIATIVE", "bob", "salut", 1)
    urge = Candidate("INITIATIVE", Anyone.ANY, needs.NEED_SOCIAL, 3)
    proposals = [("goals", topic), ("social", chat), ("needs", urge)]
    rows = {r.target: r for r in pool(proposals, policy, no_mod)}
    assert rows["alice"].evidence == 5 and rows["bob"].evidence == 4
    assert rows["alice"].hazard == pool([("goals", topic)], policy, no_mod)[0].hazard
    assert rows["bob"].hazard == pool(proposals[1:], policy, no_mod)[0].hazard
    # Un engagement prend la place de la trouvaille. Il n'avait pas déjà intégré l'envie.
    due = Candidate("INITIATIVE", "alice", goals.REMIND, 4)
    first, = pool([("goals", due), ("goals", topic), ("needs", urge)], policy, no_mod)
    assert first.evidence == 7


def test_veto_wins_and_shifts_add():
    def mod(view):
        return [("body", Modulation(veto="nuit")), ("agency", Modulation(shift=-0.5))]

    rows = pool([("social", Candidate("INITIATIVE", "alice", "manque", 3.0))], POLICY, mod)
    assert rows[0].hazard == 0.0 and rows[0].vetoes == (("body", "nuit"),)
    assert abs(rows[0].shift + 0.5) < 1e-12


def test_thin_never_fires_without_intensity_and_respects_proportions():
    rows = pool([("social", Candidate("INITIATIVE", "alice", "manque", -50.0))], POLICY, no_mod)
    bound = ceiling(rows)
    rng = random.Random(1)
    assert all(thin(rows, bound, rng)[0] is None for _ in range(1000))

    rows = pool(
        [("social", Candidate("INITIATIVE", "alice", "manque", 5.0)),
         ("social", Candidate("INITIATIVE", "bob", "manque", 1.0))],
        POLICY, no_mod,
    )
    bound = ceiling(rows)
    picks = [thin(rows, bound, rng)[0] for _ in range(20000)]
    fired = [p.target for p in picks if p is not None]
    share_alice = fired.count("alice") / len(fired)
    expected = sigmoid(4.0) / (sigmoid(4.0) + sigmoid(0.0))
    assert abs(share_alice - expected) < 0.02


def test_one_subject_per_row_the_strongest_keeps_its_arguments():
    """Deux candidats qui portent chacun un sujet (un rappel de but, le récit d'un projet) sur la même
    adresse : la ligne cumule leurs preuves, mais l'épisode ne porte que sur le plus fort — l'autre
    reviendra, au lieu de voir son sujet écrasé par celui d'un autre."""
    from mika.kernel.state import FrozenDict

    rows = pool(
        [("goals", Candidate("INITIATIVE", "alice", "goal_reminder", 0.6,
                             args=FrozenDict({"brief:goals": "rappel", "subject": "goal:12"}))),
         ("projects", Candidate("INITIATIVE", "alice", "project_share", 0.9,
                                args=FrozenDict({"brief:projects": "récit", "subject": "objective:3:1",
                                                 "share": "full"}))),
         ("social", Candidate("INITIATIVE", "alice", "manque", 0.2, args=FrozenDict({"brief:social": "manque"})))],
        POLICY, no_mod,
    )
    args = rows[0].args
    assert args["subject"] == "objective:3:1" and args["share"] == "full"
    assert "brief:goals" not in args and args["brief:projects"] == "récit"
    assert args["brief:social"] == "manque"  # un candidat sans sujet ne gêne personne
    assert {p[1] for p in rows[0].parts} == {"goal_reminder", "project_share", "manque"}
