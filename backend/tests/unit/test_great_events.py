"""Un grand événement la marque plusieurs jours (ADR 0393), par ses intentions.

- ce que la relecture d'une conversation juge marquant, et dont elle dit ce qu'il lui a fait, colore ses jours suivants,
  de moins en moins ; elle sait d'où ça vient ;
- un échange ordinaire, un mensonge, une émotion que personne n'a dite n'en laissent rien ;
- ça ne s'empile pas, et ça suit le souvenir : démenti, il ne la marque plus.
"""

from __future__ import annotations

import asyncio

import pytest

from mika.contracts import affect as affect_c
from mika.contracts import memory as memory_c
from mika.contracts import social as social_c
from mika.faculties.affect import physics as ph
from mika.faculties.affect import prose
from mika.faculties.affect.params import DEFAULT, derive
from mika.kernel.builtin import SUBJECT_FORGOTTEN
from mika.kernel.clock import DAY, HOUR, MINUTE, US
from mika.kernel.events import Content, Origin
from mika.ports.llm import LLMResponse
from mika.sim.clock import run_virtual
from mika.vocab import affect as A
from mika.vocab import causes, circadian
from mika.vocab.temperament import Temperament
from tests.fixtures.mika import PARIS, at_paris, befriend, boot, build

CW = ph.Clockwork(PARIS, circadian.DEFAULT)
EVENING = at_paris(2026, 9, 1, 20, 0)


def remembered(**kw):
    """« On me fabrique un corps » : un souvenir vécu, marquant, et ce qu'il lui a fait."""
    values = {"about": ("user_1",), "told_by": ("user_1",), "heard_by": ("user_1",), "sensitivity": 2,
              "importance": 0.95, "emotion": "excited", "empathy": (("excited", 0.9), ("grateful", 0.6)),
              "sources": (1,), "call_id": "memory.consolidate:a", "lived": True, **kw}
    return memory_c.REMEMBERED.draft(text=Content.of("Adrien me fabrique une marionnette à moi", level=2), **values)


def after(tmp_path, *moments, hours=(1, 38, 62, 24 * 9)):
    """Un soir, ces souvenirs (ou d'autres événements, faits de leurs numéros) ; puis son humeur, tant d'heures après."""
    kernel, clock, _, _ = build(tmp_path, lambda req: LLMResponse("{}"), start=EVENING)

    async def main():
        await boot(kernel)
        try:
            await befriend(kernel, "user_1", social_c.CLOSE)
            seqs: list[int] = []
            for make in moments:
                draft = make(seqs) if callable(make) else make
                emitter = "kernel" if draft.type is SUBJECT_FORGOTTEN else "memory"
                got = await kernel.mind.append([draft], emitter=emitter, correlation="relecture", origin=Origin.PROCESS)
                seqs.extend(got.seqs)
                await asyncio.sleep(MINUTE / US)
            out = []
            for h in hours:
                await asyncio.sleep((EVENING + h * HOUR - kernel.mind.clock.now()) / US)
                out.append(kernel.mind.frame().get(affect_c.MOOD))
            return out, kernel.mind.root.slices["affect"].mood
        finally:
            await kernel.stop()

    return run_virtual(clock, main)


def test_something_great_colours_her_for_days_and_she_knows_why(tmp_path):
    (soon, next_day, third_day, week), _ = after(tmp_path, remembered())
    sizes = [A.norm(m.fond) for m in (soon, next_day, third_day, week)]
    assert sizes[0] > sizes[1] > sizes[2] >= DEFAULT.fond_said and sizes[3] < DEFAULT.fond_said, sizes
    for m in (soon, next_day, third_day):
        assert m.fond[0] > 0 and m.fond_cause == causes.MARKED, m
        assert "ces jours-ci" in prose.mood(m, DEFAULT), prose.mood(m, DEFAULT)
    assert "ensemble" in prose.mood(soon, DEFAULT, current="user_1")  # devant qui l'a vécu avec elle
    assert "user_1" not in prose.mood(soon, DEFAULT, current="user_2")
    assert prose.mood(week, DEFAULT).endswith("comme d'habitude."), prose.mood(week, DEFAULT)
    # le fond colore, il ne pousse pas à parler (ADR 0032)
    assert next_day.overflow < 0.05 and third_day.overflow < 0.05


@pytest.mark.parametrize("kw", [
    {"importance": 0.7}, {"empathy": ()}, {"lie": True}, {"lived": False}, {"empathy": (("excited", 0.1),)},
], ids=["important seulement", "sans émotion dite", "un mensonge", "lu ailleurs", "à peine touchée"])
def test_an_ordinary_moment_leaves_nothing(tmp_path, kw):
    _, mood = after(tmp_path, remembered(**kw), hours=(1,))
    assert mood is None or mood.imprints == ()


def test_one_conversation_marks_her_once(tmp_path):
    """La relecture en tire parfois deux souvenirs marquants : le plus fort seulement."""
    small = remembered(empathy=(("happy", 0.5),), emotion="happy")
    _, mood = after(tmp_path, small, remembered(), small, hours=(1,))
    assert [i.emotion for i in mood.imprints] == ["excited"]
    _, mood = after(tmp_path / "autre", remembered(), remembered(call_id="memory.consolidate:b"), hours=(1,))
    assert len(mood.imprints) == 2


def test_it_follows_the_memory(tmp_path):
    gone, _ = after(tmp_path / "dementi", remembered(), lambda n: memory_c.RETRACTED.draft(item=n[0]), hours=(2,))
    assert gone[0].fond_cause != causes.MARKED
    forgotten, _ = after(tmp_path / "oubli", remembered(), lambda n: SUBJECT_FORGOTTEN.draft(subject="user_1"), hours=(2,))
    assert forgotten[0].fond_cause != causes.MARKED
    # devenu un secret, il la marque toujours : ce qu'elle ressent n'en dit rien
    hushed, _ = after(tmp_path / "secret", remembered(),
                      lambda n: memory_c.ATTESTED.draft(item=n[0], secret=True, told_by=("user_1",)), hours=(2,))
    assert hushed[0].fond_cause == causes.MARKED


# ── la physique ──


def _mood(*imprints, fond=A.ORIGIN, at=EVENING):
    return ph.Mood(ph.Osc(ph.common_home(at, DEFAULT, CW), A.ORIGIN, at), fond=fond, imprints=imprints)


def _left(size: float, *, at=EVENING, sign=1.0, emotion="happy"):
    return ph.Imprint(at, 1, (sign * size, 0.0, 0.0), emotion)


def test_it_does_not_pile_up_on_the_day_that_carries_it():
    """Le soir même, la journée en est déjà pleine : le fond en garde au moins autant, jamais les deux."""
    assert ph.fond_of(_mood(_left(0.2)), DEFAULT) == pytest.approx((0.2, 0.0, 0.0))
    assert ph.fond_of(_mood(_left(0.2), fond=(0.15, 0.0, 0.0)), DEFAULT) == pytest.approx((0.2, 0.0, 0.0))
    # deux joies ne font pas plus que la plus forte ; une joie et une peine se mêlent
    assert ph.lasting(_mood(_left(0.2), _left(0.15)), DEFAULT) == pytest.approx((0.2, 0.0, 0.0))
    assert ph.lasting(_mood(_left(0.2), _left(0.15, sign=-1.0)), DEFAULT) == pytest.approx((0.05, 0.0, 0.0))
    # une journée triste reste triste, un peu moins
    assert ph.fond_of(_mood(_left(0.1), fond=(-0.2, 0.0, 0.0)), DEFAULT)[0] == pytest.approx(-0.1)


def test_it_fades_by_half_and_longer_for_someone_slow_to_recover():
    half = DEFAULT.lasting_half_life_us
    assert A.norm(ph.imprint_at(_left(0.2), EVENING + half, DEFAULT)) == pytest.approx(0.1)
    slow, quick = (derive(Temperament(resilience=r)).lasting_half_life_us for r in (0.1, 0.9))
    assert slow > half > quick >= DAY
    # ce qui ne se sent plus s'oublie quand un autre arrive
    old = _mood(_left(0.2, at=EVENING - 30 * DAY))
    assert ph.imprint(old, _left(0.2), DEFAULT).imprints == (_left(0.2),)


def test_she_is_never_said_in_love_because_of_it(tmp_path):
    """« Amoureuse » ne se dit que d'elle-même (ADR 0363) : ce que la relecture en dit la rend tendre."""
    (m,), mood = after(tmp_path, remembered(empathy=(("in_love", 0.9),), emotion="in_love"), hours=(1,))
    assert mood.imprints[0].emotion == "love" and m.fond_emotion is A.Emotion.LOVE and m.felt is not A.Emotion.IN_LOVE
