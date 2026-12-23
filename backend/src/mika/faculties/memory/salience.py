"""Ce qui revient, et ce qui peut se dire — fonctions pures.

**Durer.** Un souvenir s'estompe à la lecture, jamais par balayage : son
poids vaut ``importance × ½^(âge / demi-vie)``, l'âge comptant depuis la
dernière fois qu'il a été touché (renforcé, ou rappelé : s'en servir fait
durer). La demi-vie croît avec l'importance, et avec les rappels (l'effet
d'espacement). Sous un seuil, il **dort** : il ne revient plus de lui-même,
mais une recherche délibérée — ou un indice fort — le retrouve ; un moment
marquant ne s'endort jamais tout à fait. Une croyance perd sa confiance
beaucoup plus lentement — sauf ce qu'elle raconte d'elle-même, qui s'efface
en quelques jours (ses goûts, ses avis, sa vie, eux, tiennent). Un souvenir
vécu avec quelqu'un à qui elle tient s'endort moins vite.

**Se dire.** Chaque élément sait qui il concerne (``about``), qui le lui a
confié (``told_by``) et qui l'a entendu (``heard_by``). Pour l'interlocuteur :

- ce qui ne concerne personne (sa vie, le monde) se dit partout s'il est
  anodin, sinon jusqu'au niveau de l'audience ;
- ce qu'il lui a confié lui-même, ou ce qui ne concerne que lui, sort s'il
  est anodin ou si sa fiche est ouverte (jamais en public) ;
- un secret (« dis-le à personne ») ne sort **que** devant qui l'a confié ;
- le reste concerne d'autres — tout confident autre que lui est un « autre » :
  ce que Bob a confié sur Alice n'est pas « à Alice » — et se dit jusqu'au
  niveau de l'audience, le niveau « témoin » s'il était là quand ça s'est dit,
  le niveau « lié » s'il a un lien avec chacune des personnes concernées
  (``Audience.ties``, ADR 0058) ;
  au-delà de l'anodin, une étiquette nomme qui l'a confié pour qu'elle arbitre.

Ce qui ne peut pas se dire ici n'est pas pour autant inconnu : elle peut
savoir qu'elle sait (``unsaid_line``), sans un mot du contenu.

**Une ligne lue.** Ce module porte aussi ``Item``, la forme lue d'une ligne
de ``memory_items`` (``Item.of``, sur les colonnes de ``tables.ITEM_COLUMNS``) :
le rappel et ses sections, le verdict (``hearing.py``), les mots d'une ligne
(``lines.py``), le délicat, la nuit, la relecture de ce qu'elle a lu, le récit
sans nom et la console la lisent d'ici.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from mika.contracts import memory as c
from mika.faculties.memory.params import MemoryParams
from mika.faculties.memory.tables import Testimony, keys_of
from mika.kernel.clock import DAY
from mika.kernel.language import quoted
from mika.vocab.affect import emotion_of, facets, facets_valence, valence
from mika.vocab.knowledge import caution
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Verdict
from mika.vocab.privacy import admissible as admissible  # le verdict vit dans ``vocab.privacy`` : réexporté
from mika.vocab.words import elided, fold, stems


@dataclass(frozen=True, slots=True)
class Item:
    id: int
    kind: str
    text: str
    about: tuple[str, ...]
    sensitivity: int
    importance: float
    confidence: float | None
    origin: str | None
    source: str | None
    emotion: str | None
    born_at: int
    touched_at: int
    recalled_at: int
    recalls: int
    status: str
    recipient: str | None = None
    due: int | None = None
    told_by: tuple[str, ...] = ()
    heard_by: tuple[str, ...] = ()
    secret: bool = False
    informants: tuple[str, ...] = ()
    about_self: bool = False
    shown_at: int = 0
    #: ce qu'elle a dit d'elle qui la définit (un goût, un avis, un fait de sa vie) : ça tient
    durable_self: bool = False
    #: ce qui n'appartient qu'à elle et à la personne : un surnom, une blague à elles (ADR 0055)
    between_us: bool = False
    knowledge_kind: str = "claim"
    holder: str | None = None
    constraints: tuple[c.Disclosure, ...] = ()
    internal_only: bool = False
    #: une croyance : chaque façon dont elle l'a apprise (ADR 0080) — vide pour un souvenir
    testimonies: tuple[Testimony, ...] = ()
    #: ce qui l'a remplacée (0 : rien) ; depuis et jusqu'à quand c'est vrai (ADR 0081)
    superseded_by: int = 0
    as_of: int = 0
    valid_until: int | None = None
    #: ce que la personne concernée en ressent, ce qu'elle-même en ressent (``emotion`` : sa facette la plus forte) —
    #: des émotions et leur intensité, la plus forte d'abord (ADR 0083)
    felt: tuple[tuple[str, float], ...] = ()
    empathy: tuple[tuple[str, float], ...] = ()
    #: une période (un moment) ou ce qui est attendu (une prévision : ``due`` son début), et à quel point (ADR 0084)
    until: int | None = None
    precision: str = ""
    likelihood: float | None = None
    #: la même chose, racontée sans qu'on puisse reconnaître la personne (ADR 0091) ; vide : jamais sans nom
    veiled: str = ""
    #: le témoignage d'où vient ``felt`` (une croyance) : ce que la personne en ressent ne se dit que là où il
    #: s'entend (0 : aucun)
    felt_from: int = 0
    #: les messages d'où il vient (leur ``seq``, celui des tours du fil : ``memory_items.sources``), dans l'ordre ;
    #: une redite les complète. Ce que le fil montre encore ne se redit pas (ADR 0263)
    sources: tuple[int, ...] = ()
    #: d'où vient son secret (ADR 0385)
    secret_from: str = ""

    @classmethod
    def of(cls, row: dict[str, Any]) -> Item:
        return cls(
            id=int(row["id"]), kind=row["kind"], text=row["text"], about=keys_of(row["about"]),
            sensitivity=int(row["sensitivity"]), importance=float(row["importance"]),
            confidence=None if row["confidence"] is None else float(row["confidence"]), origin=row["origin"],
            source=row["source"], emotion=row["emotion"], born_at=int(row["born_at"]),
            touched_at=int(row["touched_at"]), recalled_at=int(row["recalled_at"] or 0), recalls=int(row["recalls"]),
            status=row["status"], recipient=row.get("recipient"), due=row.get("due"),
            told_by=keys_of(row.get("told_by")), heard_by=keys_of(row.get("heard_by")), secret=bool(row.get("secret")),
            informants=keys_of(row.get("informants")), about_self=bool(row.get("about_self")),
            shown_at=int(row.get("shown_at") or 0), durable_self=int(row.get("about_self") or 0) >= 2,
            between_us=bool(row.get("between_us")),
            knowledge_kind=str(row.get("knowledge_kind") or "claim"), holder=row.get("holder"),
            constraints=tuple(c.Disclosure.model_validate(v) for v in json.loads(row.get("constraints") or "[]")),
            internal_only=bool(row.get("internal_only")), superseded_by=int(row.get("superseded_by") or 0),
            as_of=int(row.get("as_of") or row["born_at"]),
            valid_until=None if row.get("valid_until") is None else int(row["valid_until"]),
            felt=facets(json.loads(row.get("felt") or "[]")), empathy=facets(json.loads(row.get("empathy") or "[]")),
            until=row.get("until"), precision=str(row.get("precision") or ""), likelihood=row.get("likelihood"),
            veiled=str(row.get("veiled") or ""), felt_from=int(row.get("felt_from") or 0),
            sources=tuple(sorted(int(seq) for seq in json.loads(row.get("sources") or "[]"))),
            secret_from=str(row.get("secret_from") or ""),
        )


#: les deux importances sur lesquelles se règle la durée d'une croyance : anodine, notable (``extraction.IMPORTANCE``)
MINOR, NOTABLE = 0.2, 0.45


def belief_half_life(importance: float, p: MemoryParams) -> float:
    """En combien de jours la confiance d'une croyance que rien ne confirme diminue de moitié (ADR 0387) : ce qui
    est anodin s'efface vite, ce qui compte dure. Une droite, de la demi-vie d'une croyance anodine à celle d'une
    croyance notable, qui continue au-delà ; jamais moins que l'anodine."""
    low = min(p.minor_belief_half_life_days, p.belief_half_life_days)
    slope = (p.belief_half_life_days - low) / (NOTABLE - MINOR)
    return low + slope * max(0.0, importance - MINOR)


def remaining(item: Item, now: int, p: MemoryParams, bond: float = 0.0) -> float:
    """La part qu'il en reste à l'instant ``now``, de 1 (comme au premier jour) vers 0 : ce que le temps a usé depuis
    la dernière fois qu'il a été touché, sans son importance ni sa confiance de départ — sa netteté (ADR 0370)."""
    age = max(0.0, (now - item.touched_at) / DAY)
    if item.kind == c.BELIEF:
        if item.about_self:
            half = p.self_durable_half_life_days if item.durable_self else p.self_half_life_days
        else:
            half = belief_half_life(item.importance, p)
        return 0.5 ** (age / half)
    half_life = (p.base_half_life_days + p.importance_half_life_days * item.importance) * (1 + 0.25 * min(item.recalls, 4))
    half_life *= 1.0 + p.bond_memory_gain * max(0.0, min(1.0, bond))
    return 0.5 ** (age / half_life)


def salience(item: Item, now: int, p: MemoryParams, bond: float = 0.0) -> float:
    """Ce qu'il en reste à l'instant ``now`` (souvenir) ; pour une croyance,
    sa confiance effective. ``bond`` : ce qui l'attache aux personnes du
    souvenir (0 à 1) — vécu avec quelqu'un à qui elle tient, il dure plus."""
    left = remaining(item, now, p, bond)
    if item.kind == c.BELIEF:
        return (0.5 if item.confidence is None else item.confidence) * left
    value = item.importance * left
    if item.importance >= p.landmark_importance:
        value = max(value, p.landmark_floor)  # un moment marquant ne s'endort jamais tout à fait
    return value


#: ce qu'il reste d'un souvenir en deçà de quoi il commence à dater, puis en deçà de quoi ses détails lui échappent ;
#: la confiance en deçà de laquelle elle n'est pas (ou plus) sûre d'une croyance (ADR 0370). Des seuils de lecture,
#: pas des réglages : ce qui se règle, ce sont les demi-vies
FADING, FAINT, UNSURE = 0.5, 0.2, 0.5

#: ce qu'il reste, en un mot : les clés de ``memory.recall.faded`` dans sa voix
FADING_KEY, FAINT_KEY, UNSURE_KEY, STALE_KEY = "fading", "faint", "unsure", "stale"


def sharpness(item: Item, now: int, p: MemoryParams, bond: float = 0.0) -> str:
    """Ce qu'il reste de ce qui lui revient, en un mot (ADR 0370) ; « » tant que c'est net.

    Un souvenir commence à dater (``fading``), puis ses détails lui échappent (``faint``) — jamais un moment marquant,
    qui date sans se brouiller. Une croyance dont elle n'a jamais été sûre le dit (``unsure``) ; une croyance que le
    temps a usée sans que rien la confirme aussi (``stale``). Rien pour ce qu'elle dit d'elle, pour ses avis (ils se
    disent déjà comme tels), ni pour une prévision (sa vraisemblance le dit)."""
    if item.kind == c.BELIEF:
        if item.confidence is None or item.about_self or item.origin in c.OWN or item.knowledge_kind == "prediction":
            return ""
        if item.confidence < UNSURE:
            return UNSURE_KEY
        return STALE_KEY if item.confidence * remaining(item, now, p) < UNSURE else ""
    left = remaining(item, now, p, bond)
    if left >= FADING:
        return ""
    return FADING_KEY if left >= FAINT or item.importance >= p.landmark_importance else FAINT_KEY


def dormant(item: Item, now: int, p: MemoryParams, bond: float = 0.0) -> bool:
    if item.kind == c.BELIEF:
        return salience(item, now, p) < p.min_belief_confidence
    return salience(item, now, p, bond) < p.dormant


#: l'étiquette qui lui dit d'arbitrer une ligne : la même pour tous ceux qui disent sa mémoire (``vocab.knowledge``)
tag = caution


def unsaid(verdict: Verdict, about: Sequence[str], told_by: Sequence[str], interlocutor: str | None) -> tuple[str, ...]:
    """Ce qui ne se dit pas ici, mais qu'elle peut savoir savoir : les
    personnes à nommer dans une ligne vague. Seulement ce qu'une personne a
    confié sur elle-même (sinon la ligne trahirait un confident), et jamais
    devant la personne concernée (ce serait lui dire qu'on a parlé d'elle)."""
    if verdict.ok or not verdict.others or interlocutor is None or interlocutor in about:
        return ()
    subjects = tuple(a for a in about if not a.startswith("name:"))
    if not subjects or (told_by and not set(told_by) <= set(about)):
        return ()
    return subjects


def touched(query: str, text: str) -> tuple[str, ...]:
    """Les mots de la question qui touchent ce qu'on lui a confié (des radicaux pleins en commun) — les mots de
    la personne qui demande, jamais ceux du souvenir : les lui rendre ne dit rien qu'elle n'ait dit."""
    common = stems(query) & stems(text)
    out: list[str] = []
    for raw in re.findall(r"\w+", query.lower()):
        if len(raw) >= 4 and fold(raw)[:6] in common and raw not in out:
            out.append(raw)
    return tuple(out[:3])


def unsaid_line(person: str, names: dict[str, str], *, heavy: bool, close: bool,
                asked: tuple[str, ...] = (), tone: int = -1) -> str:
    """Une ligne qui ne dit rien du contenu. Devant un ami, elle peut sentir
    ce que ça pèse pour la personne — une peine (``tone`` négatif), une joie
    qu'elle garde encore (positif), ou seulement que ça compte (0) : ce que la
    personne en ressent, jugé par la relecture (ADR 0083) ; une grossesse gardée
    pour soi n'est pas « un moment difficile ». Devant les autres, seulement que
    c'est privé. Quand la question en cours y touche, elle le sait, avec les mots
    de la question (sinon le modèle ne fait pas le lien, et ment : « non, il ne
    m'a rien dit »)."""
    who = names.get(person, person)
    if heavy and close:
        if tone > 0:
            return phrase("memory.unsaid.joyful", who=who)
        if tone < 0:
            return phrase("memory.unsaid.heavy", who=who)
        return phrase("memory.unsaid.weighty", who=who)
    known = {fold(n) for n in names.values() if n}
    asked = tuple(w for w in asked if fold(w) not in known)  # un prénom n'est pas un sujet
    if asked:
        words = ", ".join(quoted(w) for w in asked)
        return phrase("memory.unsaid.asked", who=who, words=words)
    return phrase("memory.unsaid.private", who=who)


def unsaid_public_line(person: str, names: dict[str, str], when: str = "") -> str:
    """Devant un salon : ce que la personne lui a dit en privé ne se raconte pas, mais elle ne fait pas comme si
    elle ne savait rien — sinon le modèle invente qu'il ne l'a pas vue (sonde réelle du 2026-10-03, dans un salon :
    « je l'ai pas vu non plus depuis le week-end », alors qu'elle lui avait parlé la veille). Ni le
    contenu, ni « moment difficile » : le salon n'a pas à deviner ce qui pèse."""
    who = names.get(person, person)
    if when:
        # quand elles se sont parlé n'est pas ce qu'elle lui a dit : sans ce repère, même avec la consigne, un modèle
        # répondait encore « j'ai pas eu de nouvelles non plus » (sonde du 2026-10-03)
        return phrase("memory.unsaid.public_when", when=when, who=who, that_who=elided(who, "que"))
    return phrase("memory.unsaid.public", who=who, that_who=elided(who, "que"))


#: une tonalité au-delà (en deçà) de laquelle une émotion ou un ressenti est positif (négatif) ; entre les deux,
#: neutre. La même pour toute la mémoire : ``cues`` la lit pour dire qu'un moment fait mal
SIGN = 0.15


def _sign(v: float) -> int:
    return 1 if v > SIGN else -1 if v < -SIGN else 0


def valence_sign(emotion: str | None) -> int:
    e = emotion_of(emotion)
    if e is None:
        return 0
    return _sign(valence(e))


def facets_sign(felt: tuple[tuple[str, float], ...]) -> int:
    """La tonalité d'un ressenti à plusieurs facettes (ADR 0083) : sa valence pondérée par les intensités."""
    return _sign(facets_valence(felt))


def rank(item: Item, similarity: float, now: int, p: MemoryParams, *, interlocutor: str | None,
         mood_valence: float, bond: float = 0.0) -> float:
    """Pertinence × ce qu'il en reste × ce qui le rapproche de maintenant."""
    if item.kind == c.BELIEF:
        weight = 0.5 + 0.5 * item.importance * min(1.0, salience(item, now, p) / 0.7)
    else:
        weight = 0.5 + min(1.0, salience(item, now, p, bond))
    if interlocutor is not None and interlocutor in item.about:
        weight *= p.person_boost
    sign = valence_sign(item.emotion)
    if sign and mood_valence:
        aligned = (sign > 0) == (mood_valence > 0)
        if aligned:
            # la congruence d'humeur, bornée ; deux fois moindre quand l'humeur est sombre
            weight *= 1.0 + (0.1 if mood_valence > 0 else 0.05) * min(1.0, abs(mood_valence) * 2)
    last = max(item.shown_at, item.recalled_at)
    if last and now - last < p.repetition_us:
        weight *= p.repetition_penalty
    return similarity * weight


