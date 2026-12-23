"""La physique de l'affect, en forme close.

**L'humeur** se lit en trois couches, toutes linéaires :

- le *repos* (``rest``) : un oscillateur jumeau, sans impulsion, qui suit le
  repos commun (son humeur de fond teintée par le moment de la journée). Le
  repos commun saute aux débuts de phase : le jumeau saute avec, si bien que
  ce qu'elle ressent (l'écart au jumeau) ne voit jamais l'horloge — rien
  d'inventé à 18 h ;
- l'*émotion du moment* (``gap``) : ce que les impulsions ont déplacé, un
  oscillateur libre qui revient à zéro en une vingtaine de minutes ;
- le *fond* (``fond``) : la moyenne glissante, sur quelques heures d'éveil, de
  l'émotion du moment — une après-midi triste colore la soirée. Il ne bouge
  pas pendant qu'elle dort ; le réveil l'allège. Un grand événement (``Imprint``)
  y laisse des jours durant une part de ce qu'il lui a fait, qui s'efface
  exponentiellement (ADR 0393).

**Une posture** par personne a la même forme (jumeau + émotion du moment) ;
son repos propre est le repos commun plus une part de l'**ancre** : ce que la
relation a installé, mesuré depuis son repos *moyen sur 24 h* (jamais depuis
l'heure qu'il est), qui guérit exponentiellement — lentement si elle est
chaleureuse, d'autant plus lentement qu'une hostilité s'est répétée. Un
**attachement** (``bond``), plus lent encore, naît des déclarations
chaleureuses et empathiques ; il ne devient jamais négatif. L'**amour** (``love``, ADR 0363) est à part : il ne
naît que de ce qu'elle se dit amoureuse envers la personne, ne baisse pas d'une dispute, s'éteint lentement.

Une impulsion vise un point du **rayon** qui va du repos vers l'ancre de
l'émotion (``lerp(repos, ancre, intensité)``) : depuis un repos déjà positif,
« un peu contente » monte, « un peu triste » descend. Lire une position ne
dépend jamais du moment ni du pas de la lecture.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from zoneinfo import ZoneInfo

from mika.faculties.affect.params import AffectParams
from mika.kernel.dynamics import Oscillator, Vec3, propagate, propagate_toward
from mika.vocab import affect as A
from mika.vocab import circadian
from mika.vocab.affect import Declared, Emotion

#: Au-delà de tant de constantes de temps, le jumeau est sur son repos.
SETTLED_TAUS = 40.0
#: En deçà de cette norme, une ancre est guérie (effacée).
HEALED_NORM = 1e-4
RECENT_IMPULSES = 8
#: Ce qu'elle garde des dernières impulsions de son humeur (pour en dire la cause).
MARKS = 8
#: Les grands événements qui la marquent encore, au plus.
IMPRINTS = 4

#: Ce qu'elle déclare envers quelqu'un et qui l'attache à lui : de la chaleur…
WARM = frozenset({Emotion.HAPPY, Emotion.EXCITED, Emotion.LOVE, Emotion.IN_LOVE, Emotion.PROUD, Emotion.GRATEFUL,
                  Emotion.PLAYFUL, Emotion.AMUSED, Emotion.HOPEFUL, Emotion.RELIEVED})
#: … ou de l'empathie : être triste *avec* quelqu'un rapproche, et se fond vers
#: un point tendre plutôt que vers sa propre ancre.
EMPATHIC = frozenset({Emotion.SAD, Emotion.LONELY, Emotion.ANXIOUS, Emotion.SCARED, Emotion.MELANCHOLIC,
                      Emotion.NOSTALGIC})
#: L'hostilité : un déplaisir dominant (la colère, le dégoût, la frustration).
HOSTILE = frozenset(e for e, (pl, _a, d) in A.ANCHORS.items() if pl < 0 < d)
#: Une facette hostile au moins aussi forte, dans une réplique à des mots qui la blessent, compte comme une hostilité
#: répétée (sa guérison s'allonge), même quand ce n'est pas la plus forte.
HOSTILE_FACET = 0.3

#: Ce vers quoi elle va d'abord quand on la blesse (``Temperament.reaction``, ADR 0100) : la famille de facettes qui
#: pèse plus, la première étant là au moins pour une part de ce qu'elle a déclaré. Se refermer (``withdrawal``) n'est
#: pas une émotion : c'est un retrait (``Stance.withdrawn_until``).
REACTION_FAMILIES: Mapping[str, tuple[Emotion, ...]] = {
    "anger": (Emotion.ANGRY, Emotion.FRUSTRATED, Emotion.DISGUSTED),
    "sadness": (Emotion.SAD, Emotion.MELANCHOLIC, Emotion.LONELY),
    "fear": (Emotion.SCARED, Emotion.ANXIOUS),
}
WITHDRAWAL, FEAR = "withdrawal", "fear"
#: Ce qu'on la surprend à ressentir quand on la touche (un compliment, un merci) : sa tendresse.
TENDER = frozenset({Emotion.LOVE, Emotion.IN_LOVE, Emotion.GRATEFUL, Emotion.EMBARRASSED, Emotion.HAPPY,
                    Emotion.PROUD})
#: Ce que montre son visage quand on la prend en flagrant délit de tendresse (``Temperament.defense``) : (émotion
#: montrée, part de l'intensité déclarée) — ``None`` : sa tendresse elle-même. Ce qu'elle ressent ne change pas.
DEFENSE_FACE: Mapping[str, tuple[tuple[Emotion | None, float], ...]] = {
    "deny": ((None, 0.25),),  # rien ne passe, ou presque
    "attack": ((Emotion.FRUSTRATED, 0.8), (Emotion.EMBARRASSED, 0.5)),  # elle pique, rouge
    "laugh": ((Emotion.AMUSED, 0.9), (None, 0.3)),
    "silence": ((Emotion.EMBARRASSED, 0.5),),  # elle détourne les yeux
    "admit": ((None, 1.2),),  # elle le montre franchement
}


@dataclass(frozen=True, slots=True)
class Osc:
    position: Vec3
    velocity: Vec3
    at: int


@dataclass(frozen=True, slots=True)
class Mark:
    """Une impulsion de son humeur, pour pouvoir en dire la cause."""

    at: int
    emotion: str
    cause: str  # un code (``vocab.causes`` : ``talk``, ``came_back``, ``dream``…), jamais un texte libre
    person: str = ""  # la personne d'un échange (``talk``)


@dataclass(frozen=True, slots=True)
class Imprint:
    """Un grand événement qui la marque encore (ADR 0393) : un souvenir vécu, et ce qu'il laisse à son humeur."""

    at: int
    item: int  # le souvenir
    vector: Vec3  # ce qu'il laisse, à ``at``, mesuré depuis son repos moyen
    emotion: str
    people: tuple[str, ...] = ()
    talk: str = ""  # la relecture d'où il vient : d'une même conversation, un seul la marque


@dataclass(frozen=True, slots=True)
class Mood:
    rest: Osc
    gap: Vec3 = A.ORIGIN
    gap_velocity: Vec3 = A.ORIGIN
    fond: Vec3 = A.ORIGIN  # non borné ; lu borné (``fond_of``)
    asleep: bool = False
    marks: tuple[Mark, ...] = ()
    asleep_at: int = 0  # quand elle s'est endormie (pour ce que le sommeil a déjà allégé)
    roused_at: int = 0  # tirée du sommeil par un message cette nuit-là (0 : sa nuit n'a pas été coupée)
    relieved: float = 0.0  # la part de l'allègement de cette nuit déjà donnée (une nuit coupée)
    imprints: tuple[Imprint, ...] = ()  # les grands événements qui la marquent encore, dans l'ordre

    @property
    def at(self) -> int:
        return self.rest.at


@dataclass(frozen=True, slots=True)
class Stance:
    rest: Osc  # le jumeau sans impulsion, sur le repos propre de la personne
    gap: Vec3 = A.ORIGIN
    gap_velocity: Vec3 = A.ORIGIN
    #: ce que la relation a installé, mesuré depuis son repos moyen ; valable à ``rest.at``
    anchor: Vec3 | None = None
    bond: float = 0.0  # valable à ``rest.at``
    love: float = 0.0  # l'amour (ADR 0363), valable à ``rest.at``
    #: l'instant où l'amour a passé ``love_said`` (0 : elle n'est pas amoureuse) ; remis à zéro quand il retombe
    in_love_since: int = 0
    love_day: int = 0  # le dernier jour (ordinal local) où un élan a nourri l'amour
    love_today: int = 0  # les élans qui l'ont nourri ce jour-là (``LOVE_SAME_DAY``)
    hostile: int = 0  # déclarations hostiles fondues (allongent la guérison)
    days: int = 0  # jours distincts où elle lui a déclaré quelque chose
    last_day: int = 0  # le dernier de ces jours (ordinal local)
    wary_until: int = 0  # méfiance plancher jusqu'à cet instant
    folded_at: int = 0
    declared: str | None = None  # ``Declared.encode()``
    declared_at: int = 0
    declared_reply: bool = True
    recent: tuple[tuple[int, str], ...] = field(default_factory=tuple)
    #: la dernière fois que cette personne s'est excusée (et que ça a compté)
    apologized_at: int = 0
    #: blessée par elle, elle s'est refermée jusqu'à cet instant (``Temperament.reaction`` : se refermer)
    withdrawn_until: int = 0
    #: la réplique où on l'a prise en flagrant délit de tendresse (un compliment, un merci) : son visage se défend
    defended_at: int = 0

    @property
    def at(self) -> int:
        return self.rest.at

    @property
    def position(self) -> Vec3:
        return A.add(self.rest.position, self.gap)


@dataclass(frozen=True, slots=True)
class Clockwork:
    """Ce que la physique doit savoir du temps : fuseau et rythme."""

    tz: ZoneInfo
    rhythm: circadian.Profile


# ── Repos ─────────────────────────────────────────────────────────────────


def common_home(t: int, p: AffectParams, cw: Clockwork) -> Vec3:
    """Le repos commun à l'instant : son humeur de fond, la teinte de la phase."""
    phase = circadian.phase_at(t, cw.tz, cw.rhythm)
    base = A.add(A.to_pad(p.background, p.background_weight), circadian.tint(phase, cw.rhythm))
    return A.add(base, (p.rest_valence, 0.0, 0.0)) if p.rest_valence else base


def reference(p: AffectParams, cw: Clockwork) -> Vec3:
    """Son repos **moyen sur 24 h** (chaque teinte pesée par la durée de sa
    phase) : ce dont on mesure une ancre, une chaleur, une rancune. Lues contre
    le repos de l'instant, elles variaient avec l'heure."""
    starts = cw.rhythm.starts
    total = 24 * 60
    tint = A.ORIGIN
    for i, (phase, start) in enumerate(starts):
        nxt = starts[(i + 1) % len(starts)][1]
        minutes = (nxt - start) % total or total
        tint = A.add(tint, A.scale(circadian.tint(phase, cw.rhythm), minutes / total))
    base = A.add(A.to_pad(p.background, p.background_weight), tint)
    return A.add(base, (p.rest_valence, 0.0, 0.0)) if p.rest_valence else base


def _segments(t0: int, t1: int, cw: Clockwork) -> list[tuple[int, int]]:
    cuts = [t0, *circadian.boundaries(t0, t1, cw.tz, cw.rhythm), t1]
    return [(a, b) for a, b in zip(cuts, cuts[1:], strict=False) if b > a]


def _follow(oscillator: Oscillator, osc: Osc, t: int, p: AffectParams, cw: Clockwork, settled_after_s: float,
            offset: Vec3 = A.ORIGIN, rate: float = 0.0) -> Osc:
    """Le jumeau propagé jusqu'à ``t`` : vers le repos commun de chaque segment
    de phase, plus un décalage ``offset`` (valable à ``osc.at``) qui décroît à
    ``rate`` — l'ancre qui guérit. Exact, quel que soit le pas."""
    if t <= osc.at:
        return osc

    def shift(at: int) -> Vec3:
        return A.scale(offset, math.exp(-rate * (at - osc.at) / 1e6)) if rate else offset

    if (t - osc.at) / 1e6 > settled_after_s:
        return Osc(A.add(common_home(t, p, cw), shift(t)), A.ORIGIN, t)
    pos, vel = osc.position, osc.velocity
    for a, b in _segments(osc.at, t, cw):
        pos, vel = propagate_toward(oscillator, pos, vel, common_home(a, p, cw), shift(a), rate, (b - a) / 1e6)
    return Osc(pos, vel, t)


# ── L'émotion du moment et le fond ────────────────────────────────────────


def _lowpass(osc: Oscillator, e0: Vec3, v0: Vec3, e1: Vec3, v1: Vec3, f0: Vec3, tau_s: float, weight: float,
             dt_s: float) -> Vec3:
    """Le fond après ``dt_s`` : ``f' = (weight·e − f)/tau`` où ``e`` est l'émotion
    du moment, un oscillateur libre. Forme close (exponentielle d'une matrice
    triangulaire par blocs) : ``f(t) = e^{λt}·f0 + b·(A−λI)⁻¹·[(e,v)(t) − e^{λt}(e,v)(0)]``."""
    lam = -1.0 / tau_s
    m, c, k = osc.mass, osc.damping, osc.stiffness
    det = lam * lam + lam * c / m + k / m
    if abs(det) < 1e-18:  # résonance improbable : un fond à peine plus lent l'évite
        return _lowpass(osc, e0, v0, e1, v1, f0, tau_s * 1.001, weight, dt_s)
    decay = math.exp(lam * dt_s)
    gain = weight / (tau_s * det)
    return tuple(  # type: ignore[return-value]
        decay * f + gain * ((-c / m - lam) * (x1 - decay * x0) - (w1 - decay * w0))
        for f, x0, w0, x1, w1 in zip(f0, e0, v0, e1, v1, strict=True))


def imprint_at(i: Imprint, t: int, p: AffectParams) -> Vec3:
    """Ce qu'un grand événement laisse encore à l'instant : il s'efface de moitié en ``lasting_half_life_us``."""
    return A.scale(i.vector, 0.5 ** (max(0, t - i.at) / max(1, p.lasting_half_life_us)))


def lasting(m: Mood, p: AffectParams) -> Vec3:
    """Ce que les grands événements laissent encore à son humeur (à ``m.at``), ensemble : une joie et une peine se
    mêlent, deux joies n'en font pas une plus grande que la plus forte."""
    parts = [imprint_at(i, m.at, p) for i in m.imprints]
    if not parts:
        return A.ORIGIN
    total = (sum(v[0] for v in parts), sum(v[1] for v in parts), sum(v[2] for v in parts))
    return A.cap_norm(total, max(A.norm(v) for v in parts))


def fond_of(m: Mood, p: AffectParams) -> Vec3:
    """Le fond tel qu'il colore son humeur : celui de la journée, borné, et au moins ce qu'un grand événement y
    laisse (ADR 0393) — jamais les deux empilés : le jour même, la journée en est déjà pleine."""
    fond = A.cap_norm(m.fond, p.fond_max)
    left = lasting(m, p)
    weight = A.norm(left)
    if weight < 1e-9:
        return fond
    unit = A.scale(left, 1.0 / weight)
    missing = weight - max(0.0, A.dot(fond, unit))
    return A.add(fond, A.scale(unit, missing)) if missing > 0 else fond


def imprint(m: Mood, new: Imprint, p: AffectParams) -> Mood:
    """Un grand événement de plus. D'une même conversation, le plus fort seulement (la relecture en tire parfois
    plusieurs souvenirs) ; ceux qui ne se sentent plus s'oublient."""
    same = [i for i in m.imprints if new.talk and i.talk == new.talk]
    if any(A.norm(i.vector) >= A.norm(new.vector) for i in same):
        return m
    kept = tuple(i for i in m.imprints if i not in same and A.norm(imprint_at(i, new.at, p)) >= p.fond_said)
    return replace(m, imprints=(*kept, new)[-IMPRINTS:])


def advance_mood(m: Mood | None, t: int, p: AffectParams, cw: Clockwork) -> Mood:
    if m is None:
        return Mood(Osc(common_home(t, p, cw), A.ORIGIN, t))
    if t <= m.at:
        return m
    oscillator = p.mood.oscillator()
    rest = _follow(oscillator, m.rest, t, p, cw, SETTLED_TAUS * p.mood.tau_s)
    dt = (t - m.at) / 1e6
    gap, vel = propagate(oscillator, m.gap, m.gap_velocity, A.ORIGIN, dt)
    fond = m.fond if m.asleep else _lowpass(oscillator, m.gap, m.gap_velocity, gap, vel, m.fond,
                                            p.fond_tau_us / 1e6, p.fond_weight, dt)
    return replace(m, rest=rest, gap=gap, gap_velocity=vel, fond=fond)


def mood_position(m: Mood, p: AffectParams) -> Vec3:
    return A.add(A.add(m.rest.position, m.gap), fond_of(m, p))


def _marked(m: Mood, mark: Mark) -> tuple[Mark, ...]:
    return (*m.marks, mark)[-MARKS:]


def push_mood(m: Mood, target: Vec3, gain: float, p: AffectParams, mark: Mark) -> Mood:
    """Une impulsion sur son humeur : une part de la distance vers ``target``."""
    base = A.add(m.rest.position, fond_of(m, p))
    moved = ratchet(A.add(base, m.gap), target, gain)
    return replace(m, gap=A.sub(moved, base), marks=_marked(m, mark))


def blend(base: Vec3, felt: tuple[tuple[str, float], ...]) -> Vec3:
    """Le point que visent plusieurs facettes (ADR 0093) : sur le rayon de chacune (de ``base`` vers son ancre, à son
    intensité), pondéré par ces intensités. Une seule facette : son point, comme une balise d'avant."""
    known = [(Emotion(e), max(0.0, min(1.0, x))) for e, x in felt if e in Emotion.__members__.values()]
    total = sum(x for _e, x in known)
    if total <= 0:
        return base
    points = [(A.lerp(base, A.ANCHORS[e], x), x) for e, x in known]
    return tuple(sum(pt[i] * x for pt, x in points) / total for i in range(3))  # type: ignore[return-value]


def mood_target_of(m: Mood, declared: Declared, p: AffectParams) -> Vec3:
    """Ce que vise ce qu'elle a déclaré, toutes facettes comprises."""
    return blend(A.add(m.rest.position, fond_of(m, p)), declared.all)


def night_us(cw: Clockwork) -> int:
    """La longueur de sa nuit (de la phase « nuit » au matin) : ce qu'il faut dormir pour tout l'allègement."""
    minutes = (cw.rhythm.start_of(circadian.Phase.MORNING) - cw.rhythm.start_of(circadian.Phase.NIGHT)) % (24 * 60)
    return max(1, minutes) * 60 * 1_000_000


def fall_asleep(m: Mood, at: int, cw: Clockwork) -> Mood:
    """Elle s'endort ; rendormie la nuit même où un message l'a tirée du sommeil, sa nuit reste une nuit coupée."""
    if m.roused_at and at - m.roused_at < night_us(cw):
        return replace(m, asleep=True, asleep_at=at)
    return replace(m, asleep=True, asleep_at=at, roused_at=0, relieved=0.0)


def slept_share(m: Mood, at: int, cw: Clockwork) -> float:
    """La part de sa nuit qu'elle vient de dormir (0 à 1)."""
    return max(0.0, min(1.0, (at - m.asleep_at) / night_us(cw))) if m.asleep_at else 1.0


def wake(m: Mood, p: AffectParams, share: float = 1.0) -> Mood:
    """Le sommeil allège le fond ; ce qui en reste colore le réveil. ``share`` : la part d'une nuit dormie (une nuit
    coupée par un message allège en deux fois, jamais davantage qu'une nuit entière)."""
    keep = (1.0 - p.sleep_relief) ** max(0.0, min(1.0, share))
    return replace(m, asleep=False, fond=A.scale(m.fond, keep))


def roused(m: Mood, at: int, p: AffectParams, cw: Clockwork) -> Mood:
    """Un message la tire du sommeil (ou elle parle en dormant) : elle est éveillée — son fond bouge de nouveau, et
    ce qu'elle a déjà dormi l'a allégé d'autant."""
    if not m.asleep:
        return m
    share = min(slept_share(m, at, cw), 1.0 - m.relieved)
    return replace(wake(m, p, share), roused_at=at, relieved=m.relieved + share)


def woke(m: Mood, at: int, p: AffectParams, cw: Clockwork, carry: tuple[Vec3, Mark] | None = None) -> Mood:
    """Le réveil du matin : tout l'allègement d'une nuit ; après une nuit coupée, la part qu'elle vient de dormir.
    Puis ce qui dure encore (``carry`` : ce que le fond en reprend, et sa trace — ADR 0375) reprend sa place."""
    if not m.asleep:
        out = replace(m, roused_at=0, relieved=0.0)
    else:
        share = min(slept_share(m, at, cw), 1.0 - m.relieved) if m.roused_at else 1.0
        out = replace(wake(m, p, share), roused_at=0, relieved=0.0)
    return out if carry is None else weighed_down(out, *carry)


def weighed_down(m: Mood, carry: Vec3, mark: Mark) -> Mood:
    """Ce qui dure encore reprend sa place dans le fond : au moins ``carry`` dans sa direction, jamais deux fois (un
    fond qui le portait déjà ne s'alourdit pas). Sa trace dit d'où ça vient."""
    weight = A.norm(carry)
    if weight < 1e-9:
        return m
    unit = A.scale(carry, 1.0 / weight)
    missing = weight - A.dot(m.fond, unit)
    fond = A.add(m.fond, A.scale(unit, missing)) if missing > 0 else m.fond
    return replace(m, fond=fond, marks=_marked(m, mark))


# ── Les postures ──────────────────────────────────────────────────────────


def heal_rate(anchor: Vec3 | None, hostile: int, p: AffectParams) -> float:
    """Le taux de guérison d'une ancre (par seconde) : la chaleur dure, une
    hostilité répétée aussi, plafonnée."""
    if anchor is None:
        return 0.0
    base = p.anchor_half_life_us
    if anchor[0] >= 0:
        half = base * p.warm_heal_factor
    elif anchor[2] > 0:
        half = min(float(p.hostile_heal_max_us), base * (1.0 + hostile / p.hostile_heal_steps))
    else:
        half = base
    return math.log(2.0) / (max(1.0, half) / 1e6)


def heal(anchor: Vec3 | None, hostile: int, dt_us: int, p: AffectParams) -> Vec3 | None:
    """L'ancre après ``dt_us`` : elle décroît vers le repos moyen, en ligne droite
    (sa direction ne change jamais), et s'efface une fois guérie."""
    if anchor is None or dt_us <= 0:
        return anchor
    healed = A.scale(anchor, math.exp(-heal_rate(anchor, hostile, p) * dt_us / 1e6))
    return None if A.norm(healed) < HEALED_NORM else healed


def bond_at(bond: float, dt_us: int, p: AffectParams) -> float:
    if bond <= 0 or dt_us <= 0:
        return max(0.0, bond)
    return bond * math.exp(-math.log(2.0) * dt_us / max(1, p.bond_half_life_us))


def love_at(love: float, dt_us: int, p: AffectParams) -> float:
    """L'amour après ``dt_us`` sans nouvel élan : il s'éteint lentement (``love_half_life_us``)."""
    if love <= 0 or dt_us <= 0:
        return max(0.0, love)
    return love * math.exp(-math.log(2.0) * dt_us / max(1, p.love_half_life_us))


def in_love_share(love: float, p: AffectParams) -> float:
    """Ce qu'elle a d'amoureuse : 0 en deçà de ``love_said`` (elle ne l'est pas), l'amour lui-même au-delà — tomber
    amoureuse se sent d'un coup. Ce que l'amour fait à sa chaleur, à sa rancune et à ce que la personne compte."""
    if love < p.love_said:
        return 0.0
    return max(0.0, min(1.0, love))


#: Ce que compte chaque nouvel élan amoureux d'un même jour, rapporté au précédent (ADR 0363) : des élans de jours
#: distincts font l'amour, pas une soirée — une soirée entière ne vaut guère plus de deux élans.
LOVE_SAME_DAY = 0.5


def in_love_facet(declared: Declared) -> float:
    """La facette amoureuse de ce qu'elle a déclaré (0 : aucune), la plus forte ou non (ADR 0363)."""
    return max((x for e, x in declared.all if e == Emotion.IN_LOVE.value), default=0.0)


def new_stance(t: int, p: AffectParams, cw: Clockwork) -> Stance:
    """Une posture neuve commence au repos, pas à l'origine."""
    return Stance(Osc(common_home(t, p, cw), A.ORIGIN, t))


def advance_stance(st: Stance, t: int, p: AffectParams, cw: Clockwork) -> Stance:
    if t <= st.at:
        return st
    oscillator = p.person.oscillator()
    dt_us = t - st.at
    anchor = heal(st.anchor, st.hostile, dt_us, p)
    offset = A.ORIGIN if st.anchor is None else A.scale(st.anchor, p.anchor_weight)
    rest = _follow(oscillator, st.rest, t, p, cw, SETTLED_TAUS * p.person.tau_s, offset,
                   heal_rate(st.anchor, st.hostile, p))
    gap, vel = propagate(oscillator, st.gap, st.gap_velocity, A.ORIGIN, dt_us / 1e6)
    love = love_at(st.love, dt_us, p)
    return replace(st, rest=rest, gap=gap, gap_velocity=vel, anchor=anchor, bond=bond_at(st.bond, dt_us, p),
                   love=love, in_love_since=st.in_love_since if love >= p.love_said else 0,
                   hostile=st.hostile if anchor is not None else 0)


def forgive(st: Stance, share: float, at: int) -> Stance:
    """Des excuses : ce que la relation a installé de déplaisant perd cette part (l'ancre, et la répétition qui
    en allongeait la guérison), la colère du moment s'apaise d'autant. Ce qui était chaleureux n'en a pas besoin ;
    la méfiance plancher envers un inconnu hostile reste (elle a sa propre échéance)."""
    keep = 1.0 - max(0.0, min(1.0, share))
    anchor = st.anchor
    hostile = st.hostile
    if anchor is not None and anchor[0] < 0:
        anchor = A.scale(anchor, keep)
        anchor = None if A.norm(anchor) < HEALED_NORM else anchor
        hostile = round(hostile * keep)
    gap, velocity = st.gap, st.gap_velocity
    if gap[0] < 0:
        gap, velocity = A.scale(gap, keep), A.scale(velocity, keep)
    return replace(st, anchor=anchor, hostile=hostile, gap=gap, gap_velocity=velocity, apologized_at=at)


def push_stance(st: Stance, target: Vec3, gain: float) -> Stance:
    moved = ratchet(st.position, target, gain)
    return replace(st, gap=A.sub(moved, st.rest.position))


def stance_target_of(st: Stance, declared: Declared) -> Vec3:
    """Ce que vise ce qu'elle a déclaré envers la personne, toutes facettes comprises."""
    return blend(st.rest.position, declared.all)


def fold_alpha(st: Stance, p: AffectParams) -> float:
    """Ce qu'une déclaration fond dans l'ancre : moins, à mesure que leur
    histoire s'allonge (un mois d'amitié ne se défait pas en sept phrases)."""
    return p.anchor_alpha / (1.0 + st.days / p.anchor_history_days)


def fold_point(declared: Declared, current: Vec3, ref: Vec3, p: AffectParams, hurt: bool = False) -> Vec3:
    """Le point vers lequel une déclaration tire l'ancre (``current``, en
    absolu) : sur le rayon repos moyen → émotion. L'empathie (être triste
    *avec* quelqu'un) la tire vers la tendresse depuis là où en est la
    relation : consoler rapproche, jamais ne refroidit. Blessée par la personne (``hurt`` : le modèle a lu des mots
    qui blessent, ou une déception — ADR 0107), sa peine n'est pas de l'empathie : la relation se refroidit de ce qu'elle a ressenti, toutes ses
    facettes ensemble — triste autant que fâchée (constat G4 de l'audit du 2026-10-11)."""
    if hurt:
        return blend(ref, declared.all)
    if declared.emotion in EMPATHIC:
        return A.lerp(current, A.ANCHORS[Emotion.LOVE], p.empathy_tenderness * declared.intensity)
    # ce qui ne se nomme que déclaré tire l'ancre comme il sort (ADR 0363) : des élans amoureux installent de la
    # tendresse, que l'ancre relue ne prenne pas pour de la reconnaissance
    return A.lerp(ref, A.ANCHORS[A.OUTWARD.get(declared.emotion, declared.emotion)], declared.intensity)


def fold(st: Stance, declared: Declared, at: int, day: int, ref: Vec3, p: AffectParams, hurt: bool = False,
         love_room: float = 0.0, love_cap: float = 1.0) -> Stance:
    """Une déclaration envers une personne identifiable : l'ancre s'en
    rapproche, l'attachement en naît s'il y a de la chaleur ou de l'empathie — jamais de mots qui la blessent
    (``hurt``) : ni tendresse ni attachement, et une facette hostile nette compte comme une hostilité. L'amour
    (ADR 0363) naît de sa seule facette amoureuse, jamais blessée, dans la place que lui laisse ``love_room`` (0 :
    aucune — envers qui elle ne peut pas tomber amoureuse ; moins quand elle en aime déjà une autre), chaque élan
    d'un même jour comptant moins que le précédent (``LOVE_SAME_DAY``), sans dépasser ``love_cap`` (fidèle, juste
    sous le seuil tant qu'elle en aime une autre) — ce qu'il avait déjà atteint reste."""
    days, last_day = (st.days + 1, day) if day != st.last_day else (st.days, st.last_day)
    st = replace(st, days=days, last_day=last_day)
    current = ref if st.anchor is None else A.add(ref, st.anchor)
    point = fold_point(declared, current, ref, p, hurt)
    absolute = A.cap_norm(A.lerp(current, point, fold_alpha(st, p)), p.anchor_max)
    anchor = A.sub(absolute, ref)
    bond = st.bond
    if not hurt and (declared.emotion in WARM or declared.emotion in EMPATHIC):
        bond = min(1.0, bond + p.bond_step * declared.intensity * (1.0 - bond))
    love, since = st.love, st.in_love_since if st.love >= p.love_said else 0
    love_day, love_today = st.love_day, st.love_today
    room = max(0.0, min(1.0, love_room))
    facet = in_love_facet(declared)
    if not hurt and room > 0 and facet > 0:
        love_today = love_today + 1 if love_day == day else 1
        love_day = day
        grown = love + p.love_step * facet * (1.0 - love) * room * LOVE_SAME_DAY ** (love_today - 1)
        love = min(1.0, max(love, min(love_cap, grown)))
        if love >= p.love_said and not since:
            since = at  # elle vient de tomber amoureuse
    hostile_now = declared.emotion in HOSTILE or (
        hurt and any(Emotion(e) in HOSTILE and x >= HOSTILE_FACET for e, x in declared.all))
    hostile = st.hostile + (1 if hostile_now else 0)
    return replace(st, anchor=None if A.norm(anchor) < HEALED_NORM else anchor, bond=bond, love=love,
                   in_love_since=since, love_day=love_day, love_today=love_today, hostile=hostile, folded_at=at)


def regard_of(anchor: Vec3 | None, bond: float, ref: Vec3, p: AffectParams, love: float = 0.0) -> float:
    """Ce que la relation a installé, signé, dans [−1, 1] : la part du chemin du
    plaisir moyen vers le plaisir maximal (ou minimal), plus l'attachement, plus ce qu'elle a d'amoureuse."""
    part = 0.0
    if anchor is not None:
        delta = anchor[0]
        span = (1.0 - ref[0]) if delta >= 0 else (1.0 + ref[0])
        part = delta / max(1e-6, span)
    return max(-1.0, min(1.0, part + p.bond_regard * bond + p.love_regard * in_love_share(love, p)))


def raw_hostility(anchor: Vec3 | None, ref: Vec3, p: AffectParams) -> float:
    """Un déplaisir installé **et** dominant, sans l'amortissement de l'attachement."""
    if anchor is None:
        return 0.0
    displeasure = max(0.0, -anchor[0]) / max(1e-6, 1.0 + ref[0])
    dominance = max(0.0, min(1.0, anchor[2] / p.hostility_dominance))
    return max(0.0, min(1.0, displeasure * dominance))


def hostility_of(anchor: Vec3 | None, bond: float, wary_until: int, now: int, ref: Vec3, p: AffectParams,
                 love: float = 0.0) -> float:
    """La rancune : amortie par l'attachement et par ce qu'elle a d'amoureuse, jamais sous la méfiance plancher
    qu'une inconnue très hostile laisse quelques jours."""
    value = raw_hostility(anchor, ref, p) * (1.0 - p.bond_damping * max(0.0, min(1.0, bond))) \
        * (1.0 - p.love_damping * in_love_share(love, p))
    if now < wary_until:
        value = max(value, p.wary_floor)
    return max(0.0, min(1.0, value))


def relation_at(st: Stance, now: int, p: AffectParams) -> tuple[Vec3 | None, float]:
    """L'ancre et l'attachement à l'instant (sans propager les oscillateurs)."""
    dt = max(0, now - st.at)
    return heal(st.anchor, st.hostile, dt, p), bond_at(st.bond, dt, p)


def dark(st: Stance, now: int, p: AffectParams, loving: bool = True) -> Vec3 | None:
    """Ce que cette relation a installé de sombre, à l'instant (ADR 0375) : son ancre guérie jusque-là quand elle est
    un déplaisir (une colère, une blessure — jamais une peine partagée, qui installe de la tendresse), amortie comme
    la rancune par l'attachement et par ce qu'elle a d'amoureuse. ``None`` : rien de sombre."""
    anchor, bond = relation_at(st, now, p)
    if anchor is None or anchor[0] >= 0:
        return None
    love = love_at(st.love, max(0, now - st.at), p) if loving else 0.0
    damping = (1.0 - p.bond_damping * max(0.0, min(1.0, bond))) * (1.0 - p.love_damping * in_love_share(love, p))
    return A.scale(anchor, damping)


def carried(parts: Sequence[tuple[Vec3, float, str]], p: AffectParams) -> tuple[Vec3, str] | None:
    """Ce qui lui pèse encore le plus au réveil (ADR 0375) : parmi ce que ses relations ont installé de sombre
    — ``(ancre, ce que la personne compte, sa clé)`` —, le plus lourd, s'il pèse assez (``carry_from`` : une petite
    colère s'éteint dans la nuit). Rend ce que le fond en reprend, et de qui : une part de ce qui dépasse ce seuil,
    dans le sens de l'ancre, jamais au-delà du plafond du fond — elle s'éteint donc avec la rancune, sans à-coup."""
    if not parts or p.carry_weight <= 0:
        return None
    anchor, counts, key = max(parts, key=lambda x: (A.norm(x[0]) * x[1], x[2]))
    size = A.norm(anchor)
    beyond = size * counts - p.carry_from
    if beyond <= 0:
        return None
    return A.scale(anchor, min(p.fond_max, beyond * p.carry_weight) / size), key


def love_joined(stances: Sequence[Stance], now: int, p: AffectParams) -> float:
    """L'amour envers une personne à l'instant, toutes ses adresses réunies : le plus fort (comme l'attachement)."""
    return max((love_at(st.love, max(0, now - st.at), p) for st in stances), default=0.0)


# ── Une personne, plusieurs adresses ──────────────────────────────────────


def joined_anchor(parts: Sequence[tuple[Vec3 | None, int]]) -> Vec3 | None:
    """Ce que la relation a installé sous chacune de ses adresses, réuni au poids des jours où elle lui a déclaré
    quelque chose par chacune (une adresse d'un jour pèse peu à côté d'un an de conversations)."""
    weighted = [(anchor, max(1, days)) for anchor, days in parts if anchor is not None]
    if not weighted:
        return None
    total = sum(w for _a, w in weighted)
    return (sum(a[0] * w for a, w in weighted) / total, sum(a[1] * w for a, w in weighted) / total,
            sum(a[2] * w for a, w in weighted) / total)


def joined(stances: Sequence[Stance]) -> Stance:
    """Une même personne parlée sous plusieurs adresses (reliées depuis à elle) : une seule posture — une adresse
    reliée n'emporte pas ce qu'elle avait vécu avec elle. Toutes avancées au même instant. Le moment (la position, sa
    dernière balise) est celui de l'adresse à qui elle a déclaré quelque chose en dernier ; ce que la relation a
    installé se réunit : l'ancre au poids des jours, l'attachement et l'amour les plus forts, la méfiance qui dure
    le plus, les excuses les plus récentes."""
    if len(stances) == 1:
        return stances[0]
    latest = max(stances, key=lambda st: (st.declared_at, st.folded_at, st.days))
    recent = tuple(sorted({x for st in stances for x in st.recent}))[-RECENT_IMPULSES:]
    return replace(latest, anchor=joined_anchor([(st.anchor, st.days) for st in stances]),
                   bond=max(st.bond for st in stances), love=max(st.love for st in stances),
                   in_love_since=min((st.in_love_since for st in stances if st.in_love_since), default=0),
                   hostile=sum(st.hostile for st in stances),
                   days=sum(st.days for st in stances), last_day=max(st.last_day for st in stances),
                   wary_until=max(st.wary_until for st in stances),
                   apologized_at=max(st.apologized_at for st in stances), recent=recent,
                   withdrawn_until=max(st.withdrawn_until for st in stances))


def relation_joined(stances: Sequence[Stance], now: int, p: AffectParams) -> tuple[Vec3 | None, float, int]:
    """L'ancre, l'attachement et la méfiance plancher d'une personne à l'instant, toutes ses adresses réunies
    (``joined``, sans propager les oscillateurs)."""
    if len(stances) == 1:  # le cas ordinaire : une seule adresse
        anchor, bond = relation_at(stances[0], now, p)
        return anchor, bond, stances[0].wary_until
    at = [relation_at(st, now, p) for st in stances]
    anchor = joined_anchor([(a, st.days) for (a, _b), st in zip(at, stances, strict=True)])
    return anchor, max(b for _a, b in at), max(st.wary_until for st in stances)


# ── Impulsions ────────────────────────────────────────────────────────────


def ratchet(position: Vec3, target: Vec3, gain: float) -> Vec3:
    """Une impulsion parcourt une part de la distance restante vers sa cible :
    jamais au-delà (bornée par construction), et deux impulsions de même
    signe s'additionnent en se rapprochant."""
    g = max(0.0, min(1.0, gain))
    return A.clamp(A.add(position, A.scale(A.sub(target, position), g)), 1.2)


def resonant_gain(target: Vec3, p: AffectParams) -> float:
    base = p.person_gain
    anchor = A.ANCHORS[p.background]
    na, nt = A.norm(anchor), A.norm(target)
    if p.resonance <= 0 or base <= 0 or na < 1e-9 or nt < 1e-9:
        return base
    cos = A.dot(anchor, target) / (na * nt)
    return base if cos <= 0 else min(1.0, base * (1.0 + p.resonance * cos))


def mood_gain(intensity: float, p: AffectParams) -> float:
    base = p.mood_gain
    if base <= 0:
        return 0.0
    force = max(0.0, min(1.0, intensity))
    return min(p.mood_gain_cap, base * p.mood_gain_max_factor, base * (p.mood_gain_floor + p.mood_gain_slope * force))


# ── Le tempérament sur ce qu'elle déclare (ADR 0100) ────────────────────


def weighed(declared: Declared, weights: Mapping[Emotion, float]) -> Declared:
    """Ses facettes, chacune pesée selon son tempérament (la jalousie : ``jealous_weight``), bornées au plein ;
    inchangées quand aucun poids ne s'écarte de 1."""
    if all(weights.get(Emotion(e), 1.0) == 1.0 for e, _x in declared.all):
        return declared
    felt = [(e, round(min(1.0, x * weights.get(Emotion(e), 1.0)), 3)) for e, x in declared.all]
    return Declared.of(tuple(sorted(felt, key=lambda f: -f[1]))) or declared


def reacting(declared: Declared, reaction: str, weight: float, share: float) -> Declared:
    """Blessée (le modèle a lu des mots qui la blessent) : ce vers quoi elle va d'abord. Les facettes de cette
    famille pèsent ``weight`` fois plus ; la première de la famille est là au moins pour ``share`` de sa facette la
    plus forte — une colérique qui s'est dite triste a aussi de la colère. Ce qu'elle a déclaré reste : on ajoute, on
    n'efface rien. Se refermer, ou rien de particulier : inchangé."""
    family = REACTION_FAMILIES.get(reaction)
    if not family:
        return declared
    felt = dict(declared.all)
    for e in family:
        if e.value in felt:
            felt[e.value] = round(min(1.0, felt[e.value] * weight), 3)
    head = family[0].value
    felt[head] = max(felt.get(head, 0.0), round(min(1.0, share * declared.intensity), 3))
    return Declared.of(tuple(sorted(felt.items(), key=lambda f: -f[1]))) or declared


def tender(declared: Declared, floor: float) -> bool:
    """A-t-elle laissé voir sa tendresse (une facette tendre au moins aussi forte que ``floor``) ?"""
    return any(Emotion(e) in TENDER and x >= floor for e, x in declared.all)


def defended(declared: Declared, defense: str) -> list[tuple[Emotion, float]]:
    """Ce que montre son visage quand on la prend en flagrant délit de tendresse : sa défense (``DEFENSE_FACE``) sur
    sa facette tendre la plus forte ; ``[]`` sans défense ou sans tendresse."""
    shape = DEFENSE_FACE.get(defense)
    soft = next(((Emotion(e), x) for e, x in declared.all if Emotion(e) in TENDER), None)
    if not shape or soft is None:
        return []
    out: list[tuple[Emotion, float]] = []
    for emotion, part in shape:
        shown = soft[0] if emotion is None else emotion
        if all(e is not shown for e, _w in out):
            out.append((shown, round(min(1.0, soft[1] * part), 2)))
    return out


# ── Lectures ──────────────────────────────────────────────────────────────


def fresh(st: Stance, now: int, p: AffectParams) -> Declared | None:
    """Ce qu'elle a déclaré envers la personne, en décroissance au rythme de
    sa posture ; ``None`` une fois sous le plancher (plus de fenêtre dure). Ses facettes décroissent ensemble : celles
    qui passent sous le plancher s'effacent (une seule restante : la balise d'avant)."""
    declared = Declared.decode(st.declared)
    if declared is None or now < st.declared_at:
        return declared
    keep = math.exp(-(now - st.declared_at) / 1e6 / p.person.tau_s)
    decayed = declared.intensity * keep
    if decayed < p.declared_floor:
        return None
    facets = tuple((e, x * keep) for e, x in declared.facets if x * keep >= p.declared_floor)
    return Declared(declared.emotion, decayed, facets if len(facets) > 1 else ())


def anchored(st: Stance, now: int, p: AffectParams) -> bool:
    """Plusieurs tours de suite dans le même sens, et un écart net au repos."""
    gap = st.gap
    if A.norm(gap) < p.anchored_min_norm:
        return False
    agreeing = 0
    for at, name in st.recent:
        emotion = A.emotion_of(name)
        if emotion is None or emotion is Emotion.NEUTRAL or now - at > p.anchored_window_us:
            continue
        if A.dot(A.sub(A.ANCHORS[emotion], st.rest.position), gap) > 0:
            agreeing += 1
    return agreeing >= p.anchored_min_impulses


def face(person_pos: Vec3, mood_pos: Vec3, background: Emotion, declared: Declared | None = None
         ) -> tuple[Emotion, float, list[tuple[Emotion, float]], tuple[Emotion, float], tuple[Emotion, float]]:
    """Ce que montre le visage : la balise de sa dernière réplique tant qu'elle
    dure (en décroissance) — sa seconde facette dessous quand elle en a dit deux (son ambivalence, ADR 0093) —,
    sinon 60 % la posture, 40 % son humeur."""
    blended = A.add(A.scale(person_pos, 0.6), A.scale(mood_pos, 0.4))
    label, intensity = A.label(blended)
    parts = A.blend(blended, top_k=2)
    if intensity < 0.05:
        label, intensity = background, 0.1
        parts = parts or [(background, 0.1)]
    pl, pi = A.label(person_pos)
    ml, mi = A.label(mood_pos)
    person_part = (pl if pi > 0.05 else background, round(pi, 2))
    mood_part = (ml if mi > 0.05 else background, round(mi, 2))
    if declared is not None:
        shown = round(declared.intensity, 2)
        under = [(Emotion(e), round(x, 2)) for e, x in declared.facets[1:2]] or \
            [(e, w) for e, w in parts if e is not declared.emotion][:1]
        return declared.emotion, shown, [(declared.emotion, shown), *under], (declared.emotion, shown), mood_part
    return label, round(intensity, 2), parts, person_part, mood_part
