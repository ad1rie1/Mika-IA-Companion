"""Vocabulaire affectif : les 30 émotions, l'espace PAD, ce qu'elle déclare ressentir.

Une émotion est un point de l'espace Plaisir–Activation–Dominance (chaque axe
dans [−1, 1]). Le nom discret ne sert qu'aux entrées et sorties (la balise que
le modèle écrit, les trames du visage, la prose du prompt) ; l'état vit dans
l'espace continu.

Deux lectures d'une position, qui ne répondent pas à la même question :

- ``label`` nomme la position **absolue** (le visage montre la teinte du jour) ;
- ``felt`` nomme l'**écart au repos** : au repos elle ne ressent « rien de
  particulier », et un petit pas vers la tristesse se lit « triste » même si
  le repos, positif, est deux fois plus long que le pas.

La balise elle-même, et le texte prêt à livrer (didascalies, gestes et jetons de voix retirés), sont dans
``vocab.tag``, qui lit ce module.
"""

from __future__ import annotations

import enum
import math
import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import Any

from mika.kernel.dynamics import Vec3
from mika.kernel.inspect import Swatch
from mika.kernel.text import fold as text_fold
from mika.vocab.phrasebook import phrase, voice_file
from mika.vocab.words import elided

ORIGIN: Vec3 = (0.0, 0.0, 0.0)


class Emotion(enum.StrEnum):
    NEUTRAL = "neutral"
    # positives
    HAPPY = "happy"
    EXCITED = "excited"
    LOVE = "love"  # tendre : la tendresse, l'affection (ADR 0363)
    IN_LOVE = "in_love"  # amoureuse, au sens amoureux (ADR 0363)
    PROUD = "proud"
    GRATEFUL = "grateful"
    PLAYFUL = "playful"
    AMUSED = "amused"
    HOPEFUL = "hopeful"
    RELIEVED = "relieved"
    # négatives
    SAD = "sad"
    ANGRY = "angry"
    SCARED = "scared"
    DISGUSTED = "disgusted"
    FRUSTRATED = "frustrated"
    LONELY = "lonely"
    ANXIOUS = "anxious"
    BORED = "bored"
    JEALOUS = "jealous"
    # complexes
    SURPRISED = "surprised"
    THINKING = "thinking"
    CONFUSED = "confused"
    EMBARRASSED = "embarrassed"
    NOSTALGIC = "nostalgic"
    DREAMY = "dreamy"
    DETERMINED = "determined"
    MISCHIEVOUS = "mischievous"
    CURIOUS = "curious"
    MELANCHOLIC = "melancholic"


def emotion_of(name: str | None) -> Emotion | None:
    """Le nom canonique, ou ``None`` s'il n'est pas l'une des 30."""
    if not name:
        return None
    try:
        return Emotion(name.strip().lower())
    except ValueError:
        return None


ANCHORS: Mapping[Emotion, Vec3] = MappingProxyType({
    Emotion.NEUTRAL: (0.0, 0.0, 0.0),
    Emotion.HAPPY: (0.8, 0.3, 0.3),
    Emotion.EXCITED: (0.7, 0.9, 0.5),
    Emotion.LOVE: (0.9, 0.4, 0.2),
    # amoureuse (ADR 0363) : le plaisir de la tendresse, le cœur qui bat plus vite (plus d'agitation), et l'on
    # s'expose (moins de dominance). Une fois sa déclaration passée, ce qu'il en reste se lit « tendre », sa plus
    # proche voisine ; aucune position ne se lit « amoureuse » (``DECLARED_ONLY``).
    Emotion.IN_LOVE: (0.9, 0.5, -0.2),
    Emotion.PROUD: (0.7, 0.3, 0.8),
    Emotion.GRATEFUL: (0.7, 0.1, 0.0),
    Emotion.PLAYFUL: (0.7, 0.6, 0.5),
    Emotion.AMUSED: (0.7, 0.4, 0.3),
    Emotion.HOPEFUL: (0.6, 0.2, 0.2),
    Emotion.RELIEVED: (0.5, -0.3, 0.2),
    Emotion.SAD: (-0.7, -0.3, -0.5),
    Emotion.ANGRY: (-0.6, 0.8, 0.6),
    Emotion.SCARED: (-0.7, 0.7, -0.7),
    Emotion.DISGUSTED: (-0.7, 0.3, 0.4),
    Emotion.FRUSTRATED: (-0.5, 0.6, 0.2),
    Emotion.LONELY: (-0.7, -0.4, -0.5),
    Emotion.ANXIOUS: (-0.5, 0.6, -0.5),
    Emotion.BORED: (-0.3, -0.6, -0.2),
    Emotion.JEALOUS: (-0.5, 0.5, -0.2),
    Emotion.SURPRISED: (0.1, 0.8, -0.1),
    Emotion.THINKING: (0.1, 0.1, 0.2),
    Emotion.CONFUSED: (-0.2, 0.3, -0.4),
    Emotion.EMBARRASSED: (-0.3, 0.4, -0.5),
    Emotion.NOSTALGIC: (0.2, -0.2, -0.1),
    Emotion.DREAMY: (0.4, -0.3, -0.2),
    Emotion.DETERMINED: (0.4, 0.5, 0.7),
    Emotion.MISCHIEVOUS: (0.5, 0.5, 0.6),
    Emotion.CURIOUS: (0.4, 0.5, 0.2),
    Emotion.MELANCHOLIC: (-0.5, -0.5, -0.3),
})


# ── Arithmétique ──────────────────────────────────────────────────────────


def add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def scale(v: Vec3, k: float) -> Vec3:
    return (v[0] * k, v[1] * k, v[2] * k)


def dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def norm(v: Vec3) -> float:
    return math.sqrt(dot(v, v))


def distance(a: Vec3, b: Vec3) -> float:
    return norm(sub(a, b))


def clamp(v: Vec3, limit: float = 1.0) -> Vec3:
    return (max(-limit, min(limit, v[0])), max(-limit, min(limit, v[1])), max(-limit, min(limit, v[2])))


def lerp(a: Vec3, b: Vec3, t: float) -> Vec3:
    """``a`` rapproché de ``b`` d'une part ``t`` du chemin."""
    return add(scale(a, 1.0 - t), scale(b, t))


def cap_norm(v: Vec3, limit: float) -> Vec3:
    n = norm(v)
    return v if n <= limit else scale(v, limit / n)


MAX_ANCHOR_NORM = max(norm(a) for a in ANCHORS.values())
#: Les émotions qui ont un objet (ADR 0155) : on est jalouse de quelqu'un, amoureuse de quelqu'un, reconnaissante envers
#: quelqu'un. Déclarées ou ressenties envers une personne, elles disent vrai ; lues dans une humeur générale qu'aucune
#: n'a poussée, elles ne sont qu'un voisinage de l'espace : « frustrée, gênée et triste » y tombe à 0,23 de
#: « jalouse » (banc du profil, 2026-10-28 : « ton humeur est légèrement jalouse. Ça vient de l'humeur de quelqu'un »).
OBJECT_BOUND = frozenset({Emotion.JEALOUS, Emotion.LOVE, Emotion.IN_LOVE, Emotion.GRATEFUL})
#: Ce qu'aucune position ne nomme (ADR 0363) : « amoureuse » ne se dit que déclarée, jamais devinée d'un voisinage
#: de l'espace — « contente et gênée » tombe dans son cône. ``label``, ``felt`` et ``blend`` l'écartent d'office ;
#: une lecture qui sait qu'elle vient de la déclarer passe un ``skip`` qui ne l'écarte plus.
DECLARED_ONLY = frozenset({Emotion.IN_LOVE})
#: Ce qu'un modèle peut dire qu'une chose lui fait hors de ses balises (le tri d'un mail, d'un message, un regard par
#: la caméra) : son vocabulaire sans « rien » ni ce qui ne se dit que déclaré — un mail ne la rend pas amoureuse.
FELT_NAMES: tuple[str, ...] = tuple(e.value for e in Emotion if e is not Emotion.NEUTRAL and e not in DECLARED_ONLY)
#: Plancher des lectures d'intensité : la plus courte des ancres négatives
#: (``bored``). Sans lui, une humeur ordinaire dans le cône d'une émotion à
#: ancre courte (``thinking``, ``nostalgic``) lirait 1,0.
INTENSITY_FLOOR = norm(ANCHORS[Emotion.BORED])


def to_pad(emotion: Emotion, intensity: float = 1.0) -> Vec3:
    """Le point PAD d'une émotion à une intensité (0 = origine, 1 = ancre)."""
    return scale(ANCHORS[emotion], max(0.0, min(1.0, intensity)))


def valence(emotion: Emotion) -> float:
    return ANCHORS[emotion][0]


def arousal(emotion: Emotion) -> float:
    return ANCHORS[emotion][1]


# ── Lectures ──────────────────────────────────────────────────────────────


def label(position: Vec3, *, skip: frozenset[Emotion] = DECLARED_ONLY) -> tuple[Emotion, float]:
    """L'ancre la plus proche en direction, et la norme rapportée à la plus
    longue ancre (lecture absolue : ce que montre le visage). Jamais ce que ``skip`` écarte (d'office :
    ``DECLARED_ONLY``)."""
    mag = norm(position)
    if mag < 1e-6:
        return Emotion.NEUTRAL, 0.0
    best, best_score = Emotion.NEUTRAL, -2.0
    for emotion, anchor in ANCHORS.items():
        if emotion in skip:
            continue
        n = norm(anchor)
        if n < 1e-6:
            continue
        score = dot(position, anchor) / (mag * n)
        if score > best_score:
            best, best_score = emotion, score
    return best, min(1.0, mag / MAX_ANCHOR_NORM)


def felt(position: Vec3, home: Vec3, *, floor: float | None = None,
         skip: frozenset[Emotion] = DECLARED_ONLY) -> tuple[Emotion, float]:
    """Ce que dit l'écart au repos : l'émotion vers laquelle il pointe, et la
    part du chemin parcourue vers elle.

    La direction se compare aux **rayons** ``ancre − repos``, pas aux ancres :
    une impulsion déplace la position depuis le repos vers une ancre, donc
    l'écart est colinéaire à ce rayon. Le neutre n'est jamais candidat, ni
    ce que ``skip`` écarte (d'office ``DECLARED_ONLY`` ; ``OBJECT_BOUND`` pour une humeur générale).
    """
    gap = sub(position, home)
    mag = norm(gap)
    if mag < 1e-6:
        return Emotion.NEUTRAL, 0.0
    best, best_score, best_len = Emotion.NEUTRAL, -2.0, 1.0
    for emotion, anchor in ANCHORS.items():
        if emotion is Emotion.NEUTRAL or emotion in skip:
            continue
        ray = sub(anchor, home)
        length = norm(ray)
        if length < 1e-6:
            continue
        score = dot(gap, ray) / (mag * length)
        if score > best_score:
            best, best_score, best_len = emotion, score, length
    ref = max(best_len, INTENSITY_FLOOR if floor is None else floor)
    return best, min(1.0, mag / ref)


def overflow(position: Vec3, home: Vec3 | None = None) -> float:
    """L'intensité que lisent les portes (débordement, détresse).

    Avec un repos : l'écart au repos (``felt``). Sans : la norme rapportée à
    l'ancre la plus proche, bornée par le plancher — l'échelle même de la
    balise (``to_pad(sad, 0.8)`` lit 0,8).
    """
    if home is not None:
        return felt(position, home)[1]
    mag = norm(position)
    if mag < 1e-6:
        return 0.0
    emotion, _ = label(position)
    return min(1.0, mag / max(norm(ANCHORS[emotion]), INTENSITY_FLOOR))


def blend(
    position: Vec3,
    top_k: int = 2,
    *,
    similarity_floor: float = 0.35,
    residual_floor: float = 0.15,
    home: Vec3 | None = None,
    skip: frozenset[Emotion] = DECLARED_ONLY,
) -> list[tuple[Emotion, float]]:
    """Décomposition d'une position en émotions, par poursuite du résidu.

    La table des ancres est dense (``happy``/``hopeful`` à 0,999 de cosinus) :
    classer par cosinus ferait de la deuxième entrée un quasi-synonyme de la
    première, et toute position pure paraîtrait ambivalente. On mesure plutôt
    ce que la dominante **n'explique pas** : le poids d'une seconde entrée est
    nul sur une position pure et ne monte que si la position s'en écarte.
    Avec ``home``, la décomposition porte sur l'écart au repos ; ``skip``
    écarte des émotions candidates (comme ``felt``).
    """
    if top_k <= 0:
        return []
    vec = sub(position, home) if home is not None else position
    mag = norm(vec)
    if mag < 1e-6:
        return []
    intensity = min(1.0, mag / MAX_ANCHOR_NORM) if home is None else felt(position, home, skip=skip)[1]

    candidates: list[tuple[Emotion, Vec3, float, float]] = []
    for emotion, anchor in ANCHORS.items():
        if emotion is Emotion.NEUTRAL or emotion in skip:
            continue
        direction = sub(anchor, home) if home is not None else anchor
        n = norm(direction)
        if n < 1e-6:
            continue
        unit = scale(direction, 1.0 / n)
        cos = dot(vec, unit) / mag
        if cos < similarity_floor:
            continue
        # Un rayon court (``thinking`` depuis un repos positif) attirerait
        # tout résidu sombre : sa part est amortie par sa longueur.
        damp = 1.0 if home is None else min(1.0, n / INTENSITY_FLOOR)
        candidates.append((emotion, unit, cos, damp))
    if not candidates:
        return []
    candidates.sort(key=lambda c: (-c[2], c[0].value))
    primary, primary_unit, _, _ = candidates.pop(0)
    primary_coeff = dot(vec, primary_unit)
    out: list[tuple[Emotion, float]] = [(primary, round(intensity, 3))]
    if primary_coeff <= 1e-6:
        return out
    residual = sub(vec, scale(primary_unit, primary_coeff))
    previous = intensity
    while candidates and len(out) < top_k:
        best_i, best_coeff, best_score = -1, 0.0, 0.0
        for i, (_, unit, _, damp) in enumerate(candidates):
            coeff = dot(residual, unit)
            if coeff * damp > best_score:
                best_i, best_coeff, best_score = i, coeff, coeff * damp
        if best_i < 0:
            break
        ratio = best_score / primary_coeff
        if ratio < residual_floor:
            break
        emotion, unit, _, _ = candidates.pop(best_i)
        weight = min(previous, ratio * intensity)
        out.append((emotion, round(weight, 3)))
        residual = sub(residual, scale(unit, best_coeff))
        previous = weight
    return out


def is_ambivalent(parts: list[tuple[Emotion, float]], ratio: float = 0.4) -> bool:
    return len(parts) >= 2 and parts[1][1] >= ratio * parts[0][1]


# ── Ce qu'elle déclare ressentir ──────────────────────────────────────────

#: Sans intensité, une balise vaut « net » sur l'échelle donnée au modèle
#: (0,2 une nuance · 0,5 net · 0,8 fort et rare).
DEFAULT_TAG_INTENSITY = 0.5


@dataclass(frozen=True, slots=True)
class Declared:
    """Ce qu'elle a déclaré ressentir : sa facette la plus forte (``emotion``, ``intensity``) et, quand elle en a dit
    plusieurs (« triste 0,6, anxieuse 0,3 », ADR 0093), toutes, la plus forte d'abord (``facets``)."""

    emotion: Emotion
    intensity: float
    facets: tuple[tuple[str, float], ...] = ()

    @classmethod
    def of(cls, felt: tuple[tuple[str, float], ...]) -> Declared | None:
        """D'après des facettes rangées (``facets``) ; rien sans facette."""
        if not felt:
            return None
        return cls(Emotion(felt[0][0]), felt[0][1], tuple(felt) if len(felt) > 1 else ())

    @property
    def all(self) -> tuple[tuple[str, float], ...]:
        """Toutes ses facettes — la seule, quand elle n'en a dit qu'une."""
        return self.facets or ((self.emotion.value, self.intensity),)

    def encode(self) -> str:
        return ",".join(f"{e}:{x:.3f}" for e, x in self.all)

    @classmethod
    def decode(cls, raw: str | None) -> Declared | None:
        """``sad:0.600`` (une facette, et le journal d'avant) ou ``sad:0.600,anxious:0.300``."""
        if not raw:
            return None
        found: list[tuple[str, float]] = []
        for part in raw.split(","):
            name, _, value = part.partition(":")
            emotion = emotion_of(name)
            if emotion is None:
                return None
            try:
                intensity = float(value) if value else DEFAULT_TAG_INTENSITY
            except ValueError:
                return None
            if not math.isfinite(intensity):
                return None
            found.append((emotion.value, max(0.0, min(1.0, intensity))))
        first = Emotion(found[0][0])
        return cls(first, found[0][1], tuple(found) if len(found) > 1 else ())


def emotion_key(text: str) -> str:
    """La clé d'un nom d'émotion, bâtie sur le repli commun (``kernel.text.fold`` : minuscules sans accents, les
    ligatures dépliées) : espaces, tirets et apostrophes en ``_`` (« très-écœurée » → ``tres_ecoeuree``)."""
    return re.sub(r"[\s\-'’]+", "_", text_fold(text.strip())).strip("_")


def emotion_named(name: str | None) -> Emotion | None:
    """Une émotion d'après un nom écrit par un modèle : le nom canonique, un
    adjectif ou un nom français (« triste », « colère »), un synonyme anglais,
    un intensif devant (``very_happy``, « un peu triste ») ; ``None`` sinon."""
    if not name:
        return None
    key = emotion_key(name)
    synonyms = _synonyms()
    found = synonyms.get(key)
    if found is not None or not key:
        return found
    for prefix in _INTENSIFIERS:
        if key.startswith(prefix + "_"):
            return synonyms.get(key[len(prefix) + 1:])
    return None


def tag_intensity(raw: str | None, percent: bool = False) -> float:
    """``0.6``, ``0,6``, ``60%``, ``6`` (sur 10), ``60`` (sur 100) → 0,6."""
    if not raw:
        return DEFAULT_TAG_INTENSITY
    try:
        value = float(raw.replace(",", "."))
    except ValueError:
        return DEFAULT_TAG_INTENSITY
    if not math.isfinite(value):
        return DEFAULT_TAG_INTENSITY
    if percent:
        value /= 100.0
    elif value > 1.0:
        value = value / 10.0 if value <= 10.0 else value / 100.0
    return max(0.0, min(1.0, value))


def felt_schema() -> dict[str, dict[str, Any]]:
    """Les deux champs JSON d'une émotion dite par un modèle hors de ses balises (le tri d'un mail, d'un message, un
    regard par la caméra), pour le schéma de sa réponse (``ports.llm.json_object``) : « emotion », un nom de son
    vocabulaire ou « » (rien) ; « intensite », un nombre. ``named_feeling`` les relit."""
    return {"emotion": {"type": "string", "enum": ["", *FELT_NAMES]},
            "intensite": {"type": "number"}}


def named_feeling(name: object, intensity: object) -> tuple[str, float]:
    """Ce qu'une chose lui fait, dit par un modèle hors de ses balises (le tri d'un mail, d'un message, ADR 0147) :
    l'émotion d'après tout nom qu'``emotion_named`` comprend, l'intensité lue comme celle d'une balise — ou
    ``("", 0.0)``. Un nom inconnu, ``neutral`` (rien), une intensité absente, illisible ou nulle ne comptent pas :
    aucun nombre n'est inventé. Ce qui ne se dit que déclaré s'y lit comme il sort (``OUTWARD``) : « amoureuse »
    d'un mail, c'est de la tendresse (ADR 0363)."""
    found = emotion_named(name) if isinstance(name, str) else None
    found = OUTWARD.get(found, found) if found is not None else None
    if found is None or found is Emotion.NEUTRAL or isinstance(intensity, bool) \
            or not isinstance(intensity, (int, float, str)):
        return "", 0.0
    raw = str(intensity).strip()
    try:
        value = float(raw.replace(",", "."))
    except ValueError:
        return "", 0.0
    if not math.isfinite(value) or value <= 0:
        return "", 0.0
    return found.value, tag_intensity(raw)


#: Une facette d'un ressenti (ADR 0083) : une émotion (son nom canonique) et son intensité, de 0 à 1. Un ressenti en a
#: plusieurs (« colère 0,8, dégoût 0,4 ») : la plus forte d'abord.
Facet = tuple[str, float]
#: au plus tant de facettes ; sous ce seuil, une facette ne compte pas ; un mot seul, sans intensité, vaut ceci
FACETS_MAX = 3
FACET_FLOOR = 0.1
FACET_DEFAULT = 0.7
_FACET_SPLIT = re.compile(r"[,;/|+]|\bet\b|\band\b", re.IGNORECASE)
_FACET_VALUE = re.compile(r"^(?P<word>.*?)[\s:=(]+(?P<value>\d+(?:[.,]\d+)?)\s*(?P<pct>%)?\)?$")


def facets(raw: Any) -> tuple[Facet, ...]:
    """Un ressenti à plusieurs facettes, d'après ce qu'un modèle en écrit : ``{"colère": 0.8, "dégoût": 0.4}``, une
    liste (de mots, de paires, d'objets ``{"emotion", "intensite"}``), « colère:0.8, dégoût:0.4 », ou un mot seul
    (``FACET_DEFAULT``). Rangé parmi les 30 émotions (``emotion_named``) — le calme et un mot inconnu sont laissés —,
    l'intensité bornée à [0, 1], une émotion redite garde sa plus forte, la plus forte d'abord (à égalité, l'ordre
    écrit), ``FACETS_MAX`` au plus. Le jugement est celui du modèle : rien ici ne devine une émotion dans un texte."""
    pairs: list[tuple[Any, Any]] = []

    def take(item: Any, value: Any = None) -> None:
        if isinstance(item, Mapping):
            word = item.get("emotion") or item.get("émotion") or item.get("nom") or item.get("name")
            value = next((item[k] for k in ("intensite", "intensité", "intensity", "valeur", "value") if k in item),
                         None)
            if word is not None:
                pairs.append((word, value))
        elif isinstance(item, (list, tuple)) and len(item) == 2 and not isinstance(item[0], (list, tuple, Mapping)):
            pairs.append((item[0], item[1]))
        elif isinstance(item, str):
            for part in _FACET_SPLIT.split(item) if value is None else (item,):
                part = part.strip()
                got = _FACET_VALUE.match(part) if value is None else None
                if got:
                    pairs.append((got["word"], got["value"] + (got["pct"] or "")))
                elif part:
                    pairs.append((part, value))

    if isinstance(raw, Mapping) and not any(k in raw for k in ("emotion", "émotion", "nom", "name")):
        for word, value in raw.items():
            take(str(word), value if value is not None else FACET_DEFAULT)
    elif isinstance(raw, (list, tuple)):
        for item in raw:
            take(item)
    elif raw is not None:
        take(raw)
    found: dict[str, float] = {}
    for word, value in pairs:
        emotion = emotion_named(str(word)) if word is not None else None
        if emotion is None or emotion is Emotion.NEUTRAL:
            continue
        if value is None or value == "":
            x = FACET_DEFAULT
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            x = max(0.0, min(1.0, float(value))) if math.isfinite(value) else FACET_DEFAULT
            x = x if float(value) <= 1.0 else tag_intensity(str(value))
        else:
            x = tag_intensity(str(value).strip().rstrip("%"), percent=str(value).strip().endswith("%"))
        if x >= FACET_FLOOR:
            found[emotion.value] = max(found.get(emotion.value, 0.0), round(x, 2))
    ranked = sorted(found.items(), key=lambda kv: -kv[1])  # stable : à égalité, l'ordre écrit
    return tuple(ranked[:FACETS_MAX])


def dominant(felt: tuple[Facet, ...]) -> str | None:
    """La facette la plus forte d'un ressenti (son nom), ou rien."""
    return felt[0][0] if felt else None


def felt_pad(felt: tuple[Facet, ...]) -> tuple[float, float]:
    """Ce qu'un ressenti pèse et agite, d'après ses facettes et leurs intensités (ADR 0093) : (valence dans [-1, 1],
    agitation dans [0, 1] — 0,3 au calme). « Triste 0,8 » pèse plus que « triste 0,2 »."""
    known = [(Emotion(e), x) for e, x in felt if e in Emotion.__members__.values()]
    v = sum(x * valence(e) for e, x in known)
    a = sum(x * arousal(e) for e, x in known)
    return round(max(-1.0, min(1.0, v)), 3), round(max(0.0, min(1.0, 0.3 + 0.7 * a)), 3)


def facets_valence(felt: tuple[Facet, ...]) -> float:
    """La tonalité d'un ressenti : la valence de ses facettes, pondérée par leur intensité (0 : aucune facette)."""
    total = sum(x for _e, x in felt)
    if total <= 0:
        return 0.0
    return sum(x * valence(Emotion(e)) for e, x in felt if e in Emotion.__members__.values()) / total


# ── Français ──────────────────────────────────────────────────────────────


class _Words(Mapping[Emotion, str]):
    """Les mots d'une émotion, lus dans sa voix (``persona/voix.yaml``) au moment de l'usage : une table par
    émotion, comme un dictionnaire (``FR[Emotion.SAD]``, ``FR["sad"]``, ``FR.get(e, défaut)``)."""

    __slots__ = ("_word",)

    def __init__(self, word: Callable[[Emotion], str]) -> None:
        self._word = word

    def __getitem__(self, emotion: object) -> str:
        try:
            e = Emotion(emotion)
        except ValueError:
            raise KeyError(emotion) from None
        return self._word(e)

    def __iter__(self) -> Iterator[Emotion]:
        return iter(Emotion)

    def __len__(self) -> int:
        return len(Emotion)


#: L'adjectif qui suit « tu te sens » (au féminin : c'est elle) — ``affect.mood`` dans sa voix.
FR: Mapping[Emotion, str] = _Words(lambda e: phrase(f"affect.mood.{e.value}"))


#: Le nom de l'émotion, pour dire ce qu'il y a « en dessous » : « un peu de
#: colère », « un peu de soulagement » (voir ``partitive``) — ``affect.noun`` dans sa voix.
NOUN: Mapping[Emotion, str] = _Words(lambda e: phrase(f"affect.noun.{e.value}"))


def partitive(emotion: Emotion) -> str:
    """« de colère », « d'amusement » : ce qui suit « un peu »."""
    return elided(NOUN[emotion], "de")


#: Les noms qu'écrivent les modèles, rabattus sur les 30 (clés : ``emotion_key``).
_ALIASES: Mapping[Emotion, tuple[str, ...]] = MappingProxyType({
    Emotion.NEUTRAL: ("neutre", "calme", "calm", "neutral", "rien", "none"),
    Emotion.HAPPY: ("content", "heureuse", "heureux", "joyeuse", "joyeux", "joie", "bonheur", "ravie", "ravi",
                    "joy", "joyful", "glad", "cheerful", "pleased", "happiness", "contentement"),
    Emotion.EXCITED: ("excite", "excitation", "enthousiaste", "enthousiasme", "surexcitee", "excitement",
                      "enthusiastic", "thrilled"),
    # tendre (ADR 0363) : « amour » seul y reste — il dit autant l'affection (« amusement, amour, joie » devant une
    # amie enceinte) ; seul un mot sans ambiguïté (« amoureuse », « amoureux », « in_love ») nourrit l'amour
    Emotion.LOVE: ("affection", "affectueuse", "affectueux", "tendresse", "amour", "loving", "affectionate", "tender",
                   "warm", "warmth", "caring", "fondness"),
    Emotion.IN_LOVE: ("amoureux", "eprise", "epris", "in love", "in-love", "inlove", "amorous", "smitten",
                      "infatuated"),
    Emotion.PROUD: ("fier", "fierte", "pride"),
    Emotion.GRATEFUL: ("reconnaissant", "reconnaissance", "gratitude", "thankful", "touchee", "touche", "touched"),
    Emotion.PLAYFUL: ("joueur", "espiegle", "taquine", "taquin", "enjouee", "enjoue", "fun", "silly"),
    Emotion.AMUSED: ("amuse", "amusement", "funny", "entertained", "rieuse"),
    Emotion.HOPEFUL: ("espoir", "pleine_d_espoir", "plein_d_espoir", "optimiste", "hope", "optimistic"),
    Emotion.RELIEVED: ("soulage", "soulagement", "relief", "apaisee", "apaise", "serene", "sereine"),
    Emotion.SAD: ("tristesse", "chagrin", "peinee", "peine", "sadness", "unhappy", "down", "upset", "sorrow"),
    Emotion.ANGRY: ("colere", "en_colere", "fachee", "fache", "enervee", "enerve", "furieuse", "furieux", "anger",
                    "mad", "furious", "rage"),
    Emotion.SCARED: ("effraye", "peur", "apeuree", "terrifiee", "fear", "afraid", "frightened", "terrified"),
    Emotion.DISGUSTED: ("degoute", "degout", "ecoeuree", "disgust", "grossed_out"),
    Emotion.FRUSTRATED: ("frustre", "frustration", "agacee", "agace", "irritee", "irrite", "annoyed", "irritated",
                         "agacement"),
    Emotion.LONELY: ("seul", "solitude", "isolee", "alone", "loneliness"),
    Emotion.ANXIOUS: ("anxieux", "anxiete", "inquiete", "inquiet", "inquietude", "stressee", "stresse", "angoissee",
                      "nerveuse", "anxiety", "worried", "nervous", "stressed", "worry"),
    Emotion.BORED: ("las", "ennui", "ennuyee", "ennuye", "blasee", "boredom", "fatiguee", "tired", "weary"),
    Emotion.JEALOUS: ("jaloux", "jalousie", "envieuse", "jealousy", "envious"),
    Emotion.SURPRISED: ("surpris", "surprise", "etonnee", "etonne", "stupefaite", "surprised", "shocked",
                        "astonished", "amazed"),
    Emotion.THINKING: ("pensif", "reflechie", "songeuse", "songeur", "reflexion", "thoughtful", "pensive",
                       "reflective", "contemplative"),
    Emotion.CONFUSED: ("confus", "confusion", "perdue", "perplexe", "puzzled", "confusion"),
    Emotion.EMBARRASSED: ("genee", "gene", "embarrassee", "embarrasse", "timide", "gene", "embarrassment", "shy",
                          "awkward"),
    Emotion.NOSTALGIC: ("nostalgie", "nostalgia"),
    Emotion.DREAMY: ("reveur", "reverie", "dreaming", "rever"),
    Emotion.DETERMINED: ("determine", "determination", "motivee", "motive", "resolue", "motivated", "resolute"),
    Emotion.MISCHIEVOUS: ("malicieux", "malice", "coquine", "coquin", "espiegle_malicieuse", "cheeky", "teasing",
                          "mischief", "sly"),
    Emotion.CURIOUS: ("curieux", "curiosite", "intriguee", "intrigue", "curiosity", "intrigued", "interested"),
    Emotion.MELANCHOLIC: ("melancolie", "melancolique", "melancholy", "morose", "cafardeuse", "blue"),
})


@lru_cache(maxsize=4)
def _synonyms_of(voice: Path) -> Mapping[str, Emotion]:
    """Les noms qu'elle reconnaît, pour une voix : ses adjectifs et ses noms (``FR``, ``NOUN``) et les alias."""
    table: dict[str, Emotion] = {}
    for emotion in Emotion:
        table[emotion.value] = emotion
        table.setdefault(emotion_key(FR[emotion]), emotion)
        table.setdefault(emotion_key(NOUN[emotion]), emotion)
    for emotion, words in _ALIASES.items():
        for word in words:
            table.setdefault(emotion_key(word), emotion)
    return MappingProxyType(table)


def _synonyms() -> Mapping[str, Emotion]:
    return _synonyms_of(voice_file())

#: Ce qu'un modèle écrit parfois devant le nom (``very_happy``, « un peu triste »).
_INTENSIFIERS = ("very", "really", "super", "so", "slightly", "a_bit", "a_little", "quite", "tres", "un_peu",
                 "plutot", "assez", "legerement", "vraiment", "trop", "hyper", "un_brin", "un_poil", "bien")


def intensity_word(x: float) -> str:
    """L'intensité en mots, jamais un nombre (« assez », « à peine ») — ``affect.intensity`` dans sa voix."""
    if x >= 0.8:
        return phrase("affect.intensity.very")
    if x >= 0.5:
        return phrase("affect.intensity.quite")
    if x >= 0.3:
        return phrase("affect.intensity.slightly")
    return phrase("affect.intensity.barely")


@dataclass(frozen=True, slots=True)
class Appraisal:
    """Ce qu'un événement lui fait ressentir, déclaré par le propriétaire de
    l'événement (un but atteint : de la fierté ; une attente comblée : du
    soulagement). ``toward`` : une personne (sa posture envers elle) ; sinon
    elle-même (son humeur)."""

    emotion: Emotion
    intensity: float
    toward: str | None = None
    reason: str = ""
    #: né d'une relation (une pensée sur ce que quelqu'un a dit) : suit la
    #: contagion du tempérament, comme ce que vit une relation
    relational: bool = False


#: Ce que montrent les clients (ADR 0363) : l'amour se lit à la console seule ; vers le web, Android, une app de la
#: Forge, son visage amoureux reste « tendre ».
OUTWARD: Mapping[Emotion, Emotion] = MappingProxyType({Emotion.IN_LOVE: Emotion.LOVE})


def outward(name: Emotion | str) -> str:
    """Le nom d'une émotion tel qu'il part vers un client (une trame de ``/ws``, une notification, une vue d'app) :
    ``in_love`` sort en ``love`` (``OUTWARD``) ; tout autre nom, tel quel. La seule porte de sortie d'un nom
    d'émotion ; elle s'appelle aux bords, jamais dans ce qu'elle ressent."""
    e = name if isinstance(name, Emotion) else emotion_of(name)
    if e is None:
        return str(name)
    return OUTWARD.get(e, e).value


def emotion_cell(emotion: Emotion | str | None, intensity: float | None = None) -> Swatch | str:
    """Une émotion pour la console : sa pastille de couleur, son nom en français,
    son intensité (« — » si elle est inconnue)."""
    e = emotion if isinstance(emotion, Emotion) else emotion_of(emotion)
    if e is None:
        return "—"
    return Swatch(FR[e], "emotion", e.value, intensity)
