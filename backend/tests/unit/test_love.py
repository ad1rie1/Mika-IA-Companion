"""Amoureuse (ADR 0363) : une trentième émotion qui ne se devine jamais d'une position, l'amour envers chacun, ce que
son tempérament en règle, et rien de tout cela ne sort vers un client.

- « amoureuse » ne nomme ni une humeur ni une posture d'après la géométrie : seulement déclarée, récemment ; les
  lectures des positions habituelles ne changent pas, et « tendre » reste « love » ;
- l'amour ne naît que de sa facette amoureuse, jamais en répondant à des mots qui la blessent ; des jours le font,
  pas une soirée ; une dispute ne l'entame pas ; sans nouvel élan il s'éteint lentement ; au-delà du seuil elle est
  amoureuse, depuis l'instant où il l'a passé — remis à zéro s'il retombe ;
- sa fidélité : aimer déjà quelqu'un freine l'amour envers une autre, et, fidèle, une seule à la fois ; « Tombe
  amoureuse de » : personne, sa propriétaire, n'importe qui — fermé depuis, l'amour né ne compte plus ;
- amoureuse, le prompt le dit (à la place de « tu tiens à »), sa chaleur monte, sa rancune s'amortit, la personne
  compte davantage (``social.WEIGHT``) — dès le seuil ;
- l'amour d'un autre, un mail, une contagion la rendent tendre, jamais amoureuse : seule sa propre balise le dit ;
- un client ne lit jamais ``in_love`` : il sort ``love``.
"""

from __future__ import annotations

import itertools
import json
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.adapters.web import protocol
from mika.contracts import affect as affect_c
from mika.contracts.entry import HistoryRow
from mika.faculties.affect import (
    AffectState,
    _feel,
    _lingering,
    _love_room,
    mood_reading,
    prose,
    stance_reading,
    unnamed,
    unpushed,
)
from mika.faculties.affect import physics as ph
from mika.faculties.affect.params import DEFAULT, derive
from mika.faculties.expression.style import style
from mika.faculties.social.faculty import SocialParams, _weight
from mika.kernel.clock import DAY, MINUTE
from mika.kernel.state import FrozenDict
from mika.ports.delivery import Delivery, EmotionView
from mika.vocab import affect as A
from mika.vocab import circadian
from mika.vocab import temperament as T
from mika.vocab.affect import Declared, Emotion
from mika.vocab.phrasebook import phrase
from tests.fixtures.mika import PARIS, at_paris

T0 = at_paris(2026, 9, 28, 15, 0)
LOVE_TAG = Declared(Emotion.IN_LOVE, 0.8)
#: contente et gênée : une position ordinaire qui tombe dans le cône d'« amoureuse »
HAPPY_AND_SHY = (0.59, 0.58, -0.05)
ALICE = "« Alice »"  # son nom, tel que la prose le cite


def _cw() -> ph.Clockwork:
    return ph.Clockwork(PARIS, circadian.DEFAULT)


# ── la géométrie ne la nomme jamais ───────────────────────────────────────


def test_no_position_alone_reads_in_love_and_the_usual_readings_stay():
    """Les lectures d'une position (``label``, ``felt``, ``blend``) ne nomment jamais « amoureuse » ; sans la garde,
    une position ordinaire y tomberait. Les positions habituelles se lisent comme avant : chaque ancre se lit
    elle-même, et l'ancre d'« amoureuse » se lit « tendre »."""
    assert A.label(HAPPY_AND_SHY)[0] is Emotion.CURIOUS
    assert A.label(HAPPY_AND_SHY, skip=frozenset())[0] is Emotion.IN_LOVE  # la garde compte
    assert A.label(A.ANCHORS[Emotion.IN_LOVE])[0] is Emotion.LOVE
    home = (0.1, 0.0, 0.05)
    assert A.felt((0.7, 0.4, -0.1), home)[0] is Emotion.LOVE and A.felt(HAPPY_AND_SHY, home)[0] is Emotion.CURIOUS
    assert [e for e, _w in A.blend((0.9, 0.5, -0.2))] == [Emotion.LOVE, Emotion.SURPRISED]
    for e in Emotion:
        if e not in (Emotion.NEUTRAL, Emotion.IN_LOVE):
            assert A.label(A.ANCHORS[e])[0] is e, e
    grid = [x / 4 for x in range(-4, 5)]
    for position in itertools.product(grid, grid, grid):
        assert A.label(position)[0] is not Emotion.IN_LOVE
        for rest in (A.ORIGIN, home, (0.3, 0.2, 0.1)):
            assert A.felt(position, rest)[0] is not Emotion.IN_LOVE
            assert Emotion.IN_LOVE not in {e for e, _w in A.blend(position, home=rest)}


def test_in_love_is_its_own_word_and_tender_stays_love():
    """« amoureuse » est une émotion à part ; « love » se dit « tendre » (tendresse). Les mots du modèle s'y
    rangent : « amoureux », « smitten » ; « affection », « tender » — et « amour » seul, qui dit aussi l'affection
    (« amusement, amour, joie » devant une amie enceinte), reste de la tendresse : il ne nourrit pas l'amour."""
    assert len(Emotion) == 30 and Emotion.IN_LOVE.value == "in_love"
    assert phrase("affect.mood.in_love") == "amoureuse" and phrase("affect.noun.in_love") == "élan amoureux"
    assert phrase("affect.mood.love") == "tendre" and phrase("affect.noun.love") == "tendresse"
    for word, e in (("amoureux", Emotion.IN_LOVE), ("smitten", Emotion.IN_LOVE), ("in love", Emotion.IN_LOVE),
                    ("affection", Emotion.LOVE), ("tender", Emotion.LOVE), ("tendresse", Emotion.LOVE),
                    ("amour", Emotion.LOVE), ("élan amoureux", Emotion.IN_LOVE)):
        assert A.emotion_named(word) is e, word
    assert Emotion.IN_LOVE in A.OBJECT_BOUND and Emotion.IN_LOVE in ph.WARM
    said = style()  # la consigne de ses balises dit la différence
    assert "in_love, seulement si tu es amoureuse" in said and "love, c'est la tendresse" in said


def test_a_posture_says_in_love_only_when_she_just_declared_it():
    """Sa posture envers quelqu'un ne se dit « amoureuse » que si elle le lui a déclaré dans la fenêtre d'une
    posture ancrée — sinon la même position se lit autrement."""
    p, cw = DEFAULT, _cw()
    st = ph.new_stance(T0, p, cw)
    st = replace(st, gap=A.sub(HAPPY_AND_SHY, st.rest.position), recent=((T0, "in_love"),))
    assert unnamed(st, T0 + MINUTE, p) == frozenset()
    assert unnamed(st, T0 + p.anchored_window_us + MINUTE, p) == A.DECLARED_ONLY
    silent = replace(st, recent=())
    assert unnamed(silent, T0, p) == A.DECLARED_ONLY
    s = AffectState(stances=FrozenDict({"user_1": silent}))
    assert stance_reading(s, "user_1", T0, p, cw).felt is not Emotion.IN_LOVE
    said = AffectState(stances=FrozenDict({"user_1": st}))
    assert stance_reading(said, "user_1", T0, p, cw).felt is Emotion.IN_LOVE


def test_in_love_is_never_a_background_mood():
    with pytest.raises(ValueError):
        T.Temperament(background=Emotion.IN_LOVE)
    assert "in_love" not in dict(T._MOODS) and Emotion.LOVE.value in dict(T._MOODS)


# ── l'amour envers chacun ─────────────────────────────────────────────────


def _fold(st: ph.Stance, declared: Declared, at: int, p=DEFAULT, *, hurt=False, room=1.0, cap=1.0) -> ph.Stance:
    return ph.fold(st, declared, at, at // DAY, ph.reference(p, _cw()), p, hurt=hurt, love_room=room, love_cap=cap)


def test_love_grows_only_from_its_facet_and_never_when_hurt():
    """L'amour naît de sa seule facette amoureuse (la plus forte ou non), de ``love_step × intensité × ce qui reste
    à gagner`` ; la tendresse attache sans rendre amoureuse ; blessée, rien ne naît."""
    p = DEFAULT
    st = ph.new_stance(T0, p, _cw())
    tender = _fold(st, Declared(Emotion.LOVE, 0.9), T0)
    assert tender.love == 0.0 and tender.bond > 0
    once = _fold(st, LOVE_TAG, T0)
    assert once.love == pytest.approx(p.love_step * 0.8)
    mixed = _fold(st, Declared(Emotion.EMBARRASSED, 0.7, (("embarrassed", 0.7), ("in_love", 0.4))), T0)
    assert mixed.love == pytest.approx(p.love_step * 0.4)
    assert _fold(st, LOVE_TAG, T0, hurt=True).love == 0.0
    assert _fold(st, LOVE_TAG, T0, room=0.0).love == 0.0
    assert _fold(replace(st, love=0.6), LOVE_TAG, T0).love == pytest.approx(0.6 + p.love_step * 0.8 * 0.4)


def test_she_falls_in_love_at_the_threshold_and_knows_since_when():
    """Au-delà de ``love_said`` elle est amoureuse, depuis l'instant où l'amour l'a passé ; une dispute ne l'entame
    pas ; sans nouvel élan, il s'éteint à sa demi-vie et, sous le seuil, « depuis » retombe à zéro."""
    p = DEFAULT.model_copy(update={"love_step": 0.2})
    cw = _cw()
    st, at = ph.new_stance(T0, p, cw), T0
    while st.love < p.love_said:
        at += DAY
        st = _fold(ph.advance_stance(st, at, p, cw), LOVE_TAG, at, p)
    fell = at
    assert st.in_love_since == fell
    for _ in range(5):  # elle l'aime davantage : elle l'est depuis le même instant
        at += DAY
        st = _fold(ph.advance_stance(st, at, p, cw), LOVE_TAG, at, p)
    assert st.love > 0.6 and st.in_love_since == fell
    for _ in range(3):  # une dispute
        at += MINUTE
        st = _fold(ph.advance_stance(st, at, p, cw), Declared(Emotion.ANGRY, 0.9), at, p)
    assert st.love == pytest.approx(ph.love_at(st.love, 0, p)) and st.love >= p.love_said
    assert st.in_love_since == fell
    later = ph.advance_stance(st, at + p.love_half_life_us, p, cw)
    assert later.love == pytest.approx(st.love / 2, rel=1e-6)
    assert later.in_love_since == 0  # retombé sous le seuil
    again = ph.advance_stance(st, at + DAY, p, cw)
    assert again.in_love_since == fell


def test_in_love_warms_her_and_softens_a_grudge():
    """Amoureuse, sa chaleur envers la personne monte et sa rancune s'amortit — d'un coup, dès le seuil : tomber
    amoureuse se sent ; sous le seuil, rien ne change."""
    p, ref = DEFAULT, ph.reference(DEFAULT, _cw())
    cold = A.sub(A.ANCHORS[Emotion.ANGRY], ref)
    assert ph.regard_of(None, 0.0, ref, p, love=p.love_said - 0.01) == ph.regard_of(None, 0.0, ref, p)
    assert ph.in_love_share(p.love_said, p) == pytest.approx(p.love_said) and p.love_said > 0
    assert ph.regard_of(None, 0.0, ref, p, love=p.love_said) == pytest.approx(p.love_regard * p.love_said)
    assert ph.regard_of(None, 0.0, ref, p, love=1.0) == pytest.approx(p.love_regard)
    grudge = ph.hostility_of(cold, 0.0, 0, T0, ref, p)
    assert grudge > 0
    assert ph.hostility_of(cold, 0.0, 0, T0, ref, p, love=1.0) == pytest.approx(grudge * (1 - p.love_damping))
    assert ph.hostility_of(cold, 0.0, 0, T0, ref, p, love=0.3) == grudge


def test_the_prompt_says_she_is_in_love_instead_of_attached():
    """« Tu es amoureuse de … » remplace « tu tiens à … » ; sous le seuil, l'attachement se dit comme avant."""
    p = DEFAULT
    base = affect_c.StanceReading("user_1", A.ORIGIN, A.ORIGIN, Emotion.NEUTRAL, 0.0, None, None, True, False,
                                  bond=0.9)
    attached = prose.fond(base, p, "Alice")
    assert attached == phrase("affect.stance.attached", who=ALICE)
    in_love = prose.fond(replace(base, love=0.7, in_love=True, in_love_since=T0), p, "Alice")
    assert in_love == phrase("affect.stance.in_love", who=ALICE) and "tiens" not in in_love
    hostile_anchor = A.ANCHORS[Emotion.ANGRY]
    quarrel = replace(base, anchor=hostile_anchor, love=0.7, in_love=True)
    said = prose.fond(quarrel, p, "Alice")
    assert said.endswith(phrase("affect.stance.but_in_love", who=ALICE)) and "tiens" not in said


def test_love_for_says_toward_whom_love_can_arise():
    assert affect_c.may_love(T.LOVE_ANYONE, False) and affect_c.may_love(T.LOVE_ANYONE, True)
    assert affect_c.may_love(T.LOVE_OWNER, True) and not affect_c.may_love(T.LOVE_OWNER, False)
    assert not affect_c.may_love(T.LOVE_NOBODY, True)
    assert DEFAULT.love_for == T.LOVE_OWNER == T.Temperament().love_for
    for key, _label in T.LOVES_FOR:
        assert derive(T.Temperament(love_for=key)).love_for == key
        assert phrase(f"self.temperament.trait.love_for.{key}")
    with pytest.raises(ValueError):
        T.Temperament(love_for="tout le monde")


def test_romance_and_fidelity_drive_the_love():
    """Son cœur d'artichaut règle la vitesse à laquelle l'amour naît ; sa fidélité, combien d'autres il laisse
    naître et combien de temps il dure."""
    low, mid, high = (derive(T.Temperament(romance=x, fidelity=x)) for x in (T.LOWEST, 0.5, T.HIGHEST))
    assert low.love_step < mid.love_step < high.love_step
    assert low.love_exclusivity < mid.love_exclusivity < high.love_exclusivity
    assert low.love_half_life_us < mid.love_half_life_us < high.love_half_life_us
    assert mid.love_step == DEFAULT.love_step and mid.love_half_life_us == DEFAULT.love_half_life_us
    fast = {k for k in T.PROFILES if T.apply_profile(T.Temperament(), k).romance >= 0.8}
    rare = {k for k in T.PROFILES if T.apply_profile(T.Temperament(), k).romance <= 0.1}
    assert {"yandere", "dependante"} <= fast and rare == {"psychopathe", "sociopathe"}
    assert T.apply_profile(T.Temperament(), "kuudere").fidelity > 0.5 > T.apply_profile(T.Temperament(),
                                                                                         "kuudere").romance


def test_days_make_love_not_an_evening():
    """Chaque élan d'un même jour compte moitié moins que le précédent : une soirée de soixante réponses amoureuses
    ne vaut guère plus de deux élans ; les mêmes élans un par jour comptent chacun."""
    p, cw = DEFAULT, _cw()
    evening = day_by_day = ph.new_stance(T0, p, cw)
    for i in range(60):
        evening = _fold(evening, LOVE_TAG, T0 + i * MINUTE)
    assert evening.love < 2 * p.love_step * 0.8 and evening.love_today == 60
    for i in range(60):
        at = T0 + i * DAY
        day_by_day = _fold(ph.advance_stance(day_by_day, at, p, cw), LOVE_TAG, at)
    assert day_by_day.love > 10 * evening.love


def _cx(p, owners=(), handles=()):
    """Ce que lit ``_love_room`` : qui est sa propriétaire, les adresses de chacun."""
    def get(key):
        if key.name == "identity.is_owner":
            return key.arg in owners
        if key.name == "identity.handles":
            return handles
        return None

    return NS(params=p, facts=NS(get=get))


def test_faithful_she_loves_one_person_at_a_time():
    """Fidèle (exclusivité au-delà du milieu), un second amour reste juste sous le seuil tant qu'elle en aime une
    autre ; au milieu, il ralentit sans être bridé ; un amour que son tempérament ferme ne compte pas."""
    faithful = derive(T.Temperament(fidelity=0.7, love_for=T.LOVE_ANYONE))
    middle = derive(T.Temperament(love_for=T.LOVE_ANYONE))
    loves_adrien = AffectState(stances=FrozenDict({"user_1": replace(ph.new_stance(T0, faithful, _cw()), love=0.8)}))
    room, cap = _love_room(loves_adrien, "user_2", "user_2", T0, faithful, _cx(faithful))
    assert room == pytest.approx(1 - faithful.love_exclusivity * 0.8) and cap < faithful.love_said
    slower, unbridled = _love_room(loves_adrien, "user_2", "user_2", T0, middle, _cx(middle))
    assert slower == pytest.approx(1 - middle.love_exclusivity * 0.8) and unbridled == 1.0
    owner_only = faithful.model_copy(update={"love_for": T.LOVE_OWNER})
    assert _love_room(loves_adrien, "user_2", "user_2", T0, owner_only,
                      _cx(owner_only, owners={"user_2"})) == (1.0, 1.0)
    st = replace(ph.new_stance(T0, faithful, _cw()), love=cap - 0.001)
    held = _fold(st, LOVE_TAG, T0, faithful, room=1.0, cap=cap)
    assert held.love == pytest.approx(cap) and held.in_love_since == 0
    above = replace(st, love=0.7)  # né avant que sa fidélité ne compte : il reste, sans grandir
    assert _fold(above, LOVE_TAG, T0, faithful, cap=cap).love == pytest.approx(0.7)


def test_a_love_her_temperament_closes_no_longer_counts():
    """« Tombe amoureuse de » ferme l'amour envers une personne qu'elle aimait : il ne compte plus — ni amoureuse, ni
    chaleur, ni prompt — sans s'effacer ; rouvert, il est là."""
    p, cw = DEFAULT, _cw()
    s = AffectState(stances=FrozenDict({"user_1": replace(ph.new_stance(T0, p, cw), love=0.8, in_love_since=T0)}))
    open_ = stance_reading(s, "user_1", T0 + DAY, p, cw)
    closed = stance_reading(s, "user_1", T0 + DAY, p, cw, loving=False)
    assert open_.in_love and open_.love > 0.7 and open_.in_love_since == T0
    assert not closed.in_love and closed.love == 0.0 and closed.in_love_since == 0
    assert closed.regard < open_.regard
    assert "amoureuse" not in prose.fond(closed, p, "Alice")


def _feel_cx(p=DEFAULT):
    return NS(params=p, tz=PARIS, facts=NS(get=lambda key: circadian.DEFAULT if key.name == "body.rhythm" else None))


def test_someone_elses_love_makes_her_tender_never_in_love():
    """L'amour d'un autre (une contagion), un mail, un appareil qui disent « amoureuse » la rendent tendre : son
    humeur n'est jamais « amoureuse » sans sa propre balise (banc de la relecture : « ton humeur générale est à peine
    amoureuse. Ça vient de l'humeur de quelqu'un »)."""
    p, cw = DEFAULT, _cw()
    s = AffectState()
    for i in range(6):
        s = _feel(s, (A.Appraisal(Emotion.IN_LOVE, 0.9, reason="contagion", relational=True),),
                  NS(at=T0 + i * MINUTE), _feel_cx())
    assert {m.emotion for m in s.mood.marks} == {"love"}
    now = T0 + 6 * MINUTE
    reading = mood_reading(s, now, p, cw)
    assert Emotion.IN_LOVE not in (reading.felt, reading.fond_emotion)
    contagion = replace(s.mood, marks=(ph.Mark(now, "in_love", "contagion"),))
    assert Emotion.IN_LOVE in unpushed(contagion, now, p)
    assert _lingering(contagion, A.sub(A.ANCHORS[Emotion.IN_LOVE], ph.reference(p, cw)), now, p, cw) \
        is not Emotion.IN_LOVE
    hers = replace(s.mood, marks=(ph.Mark(now, "in_love", "talk", "user_1"),))
    assert Emotion.IN_LOVE not in unpushed(hers, now, p)
    assert A.named_feeling("in_love", 0.6) == ("love", 0.6)
    assert "in_love" not in A.FELT_NAMES and "in_love" not in A.felt_schema()["emotion"]["enum"]


def test_love_installs_tenderness_not_gratitude():
    """Des élans amoureux tirent l'ancre comme ils sortent : elle se relit « tendre », jamais « reconnaissante »."""
    p, cw = DEFAULT, _cw()
    ref = ph.reference(p, cw)
    st = ph.new_stance(T0, p, cw)
    for i in range(10):
        at = T0 + i * DAY
        st = _fold(ph.advance_stance(st, at, p, cw), Declared.of((("in_love", 0.9), ("love", 0.4))), at)
    assert A.felt(A.add(ref, st.anchor), ref)[0] is Emotion.LOVE


# ── ce que compte qui elle aime ───────────────────────────────────────────


def test_whom_she_loves_counts_more():
    """``social.WEIGHT`` monte avec ce qu'elle a d'amoureuse, par-dessus ce que compte sa propriétaire."""
    def weight(owner: bool, share: float) -> float:
        table = {"identity.is_owner": owner, "affect.in_love": share}
        cx = NS(params=SocialParams(), facts=NS(get=lambda key: table[key.name]))
        return _weight(None, cx, "user_1")

    p = SocialParams()
    assert weight(False, 0.0) == 1.0 and weight(True, 0.0) == p.owner_weight
    assert weight(True, 1.0) == pytest.approx(p.owner_weight * (1 + p.love_weight))
    assert weight(False, 0.5) == pytest.approx(1 + p.love_weight * 0.5)


# ── rien ne sort vers un client ───────────────────────────────────────────


def test_outward_turns_in_love_into_love_and_nothing_else():
    assert A.outward(Emotion.IN_LOVE) == A.outward("in_love") == "love"
    assert all(A.outward(e) == e.value for e in Emotion if e is not Emotion.IN_LOVE)
    assert A.outward("inconnu") == "inconnu"  # ce qui n'est pas une émotion passe tel quel


def test_no_frame_for_a_client_says_in_love():
    """Les trames du chat (``speech``, ``silence``, ``emotion_update``, l'historique) disent « love » là où elle est
    amoureuse — son mélange et son état compris, sans doublon."""
    face = affect_c.Face(Emotion.IN_LOVE, 0.7, ((Emotion.IN_LOVE, 0.6), (Emotion.LOVE, 0.3)), (Emotion.IN_LOVE, 0.5),
                         (Emotion.IN_LOVE, 0.2))
    raw = {"person": {"emotion": "in_love", "intensity": 0.5}, "global": {"emotion": "in_love", "intensity": 0.2},
           "message": {"emotion": "in_love", "intensity": 0.7,
                       "blend": [{"emotion": "in_love", "weight": 0.6}, {"emotion": "love", "weight": 0.3}]}}
    view = EmotionView("in_love", 0.7, (("in_love", 0.6), ("love", 0.3)), raw, True)
    d = Delivery("k", "user_1", "web", None, text="coucou", emotion=view, message_id=3)
    row = HistoryRow(id=3, at=1_000_000, role="assistant", text="coucou", source="reply", emotion="in_love",
                     emotion_intensity=0.6, attachments="")
    frames = [protocol.speech(d), protocol.emotion_update("user_1", face),
              protocol.silence("user_1", face, user_message_id=2, client_msg_id="m2"), protocol.history_item(row)]
    for frame in frames:
        assert "in_love" not in json.dumps(frame), frame
    speech = frames[0]
    assert speech["emotion"] == "love" and speech["emotion_blend"] == [{"emotion": "love", "weight": 0.6}]
    assert speech["emotion_state"]["message"]["blend"] == [{"emotion": "love", "weight": 0.6}]
    assert frames[3]["emotion"] == "love"
