"""Ses centres d'intérêt (ADR 0089), partagés entre qui les fait vivre (``self``) et qui les lit (``goals`` pour ce
qu'elle va explorer, ``rss`` pour ce qu'elle remarque dans ses flux) — pur.

Un intérêt est de sa persona (une ligne écrite par l'opératrice : il s'endort, il ne disparaît jamais) ou vécu (né de
ce qu'elle a lu, exploré, de ce dont on lui a parlé : il naît, s'avive, s'endort et s'en va). Sa vivacité dit son
niveau — vif, présent, endormi — et ce qu'il pèse : dans ce qu'elle choisit d'explorer, dans ce qu'elle remarque.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlsplit

from mika.kernel.clock import DAY
from mika.kernel.codec import h64
from mika.kernel.language import english
from mika.vocab.words import STOPWORDS, fold, stems

PERSONA, LIVED = "persona", "lived"
INTEREST_SOURCE = "interest:"
VIVID, PRESENT, ASLEEP = "vivid", "present", "asleep"
#: ce que pèse un intérêt dans ce qu'elle choisit d'explorer, selon son niveau
EXPLORE_WEIGHT = {VIVID: 2.0, PRESENT: 1.0, ASLEEP: 0.25}
#: ce que pèsent ses mots dans ce qu'elle remarque de ses flux, selon son niveau
NOTICE_WEIGHT = {VIVID: 1.0, PRESENT: 1.0, ASLEEP: 0.5}

#: des mots de ses centres d'intérêt qui ne disent pas de quoi il s'agit (sa persona les rédige en phrases)
STOP = frozenset({"surtout", "mais", "sans", "avec", "pour", "dans", "tout", "tous", "toute", "toutes", "elle",
                  "joue", "grosse", "petite", "beaucoup", "assume", "resultats", "variables", "amateur", "etre",
                  "cette", "plus", "moins", "comme", "leur", "leurs", "notre", "votre", "seul", "sujet", "devient",
                  "google", "hardcore", "consommatrice"})
_WORD = re.compile(r"[a-z]{4,}")


def topic_key(key: str, born: int) -> int:
    """Un intérêt précis. Le retirer et le recréer, même à l’identique, change sa clé."""
    return h64("interest", key, born)


def document_key(url: str) -> int:
    """Un article, même ouvert depuis le Web ou lu par morceaux. Ne conserve pas son adresse."""
    try:
        parts = urlsplit(url.strip())
        host, port = parts.hostname, parts.port
    except ValueError:
        return 0
    if not host or parts.scheme not in {"https", "http"}:
        return 0
    if port == (443 if parts.scheme == "https" else 80):
        port = None
    # Les paramètres de contenu (numéro de page, identifiant…) distinguent deux articles.
    query = tuple((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                  if not k.lower().startswith("utm_") and k.lower() not in {"fbclid", "gclid"})
    return h64("document", host, port, parts.path or "/", query)


def reading_key(source: str, ref: str, document: int = 0) -> int:
    """Les anciennes lectures et celles sans lien gardent leur identifiant de source."""
    return document or h64(source, ref)


@dataclass(frozen=True, slots=True)
class Exploration:
    """Une étape vérifiable du cheminement. Les textes restent dans le journal effaçable."""

    goal: int
    at: int
    day: str
    result_ref: str
    direction: str
    readings: tuple[tuple[int, int], ...]
    question_ref: str = ""
    hypothesis_ref: str = ""
    taste_ref: str = ""
    taste_day: str = ""
    confirmed: bool = False
    change: str = ""
    repeated_question: bool = False
    #: Empreintes des documents à l'origine du goût, même après la sortie de l'étape de l'historique.
    taste_documents: tuple[int, ...] = ()

    reflection_ref: str = ""
    hope_ref: str = ""
    lesson_ref: str = ""
    retract_lesson: bool = False
    horizon_days: int | None = None
    pull: float | None = None
    #: Lectures du retrait ultérieur, distinctes des preuves du premier bilan.
    withdrawal_readings: tuple[tuple[int, int], ...] = ()

    @property
    def horizon(self) -> int:
        """Sans durée explicite, conserve les délais des anciens bilans."""
        return (self.horizon_days or {"pause": 14, "drop": 60}.get(self.direction, 21)) * DAY

    def weight(self, now: int) -> float:
        """Son envie infléchit le tirage existant puis revient progressivement au poids ordinaire."""
        age = now - self.at
        if self.direction in {"pause", "drop"} and age < self.horizon:
            return 0.0
        if not self.open_question(now):
            return 1.0
        if self.pull is None:  # rejouer les anciens bilans à l'identique
            return 1.0 if self.repeated_question else 2.0
        return 1.0 + (self.pull - 1.0) * (1.0 - age / self.horizon)

    def past_hope(self, now: int) -> bool:
        """Seul l'essai immédiatement suivant pourra encore examiner cette attente."""
        return (self.direction == "pursue" and bool(self.question_ref and self.hope_ref and self.result_ref)
                and now >= self.at + self.horizon)

    def tested_by(self, now: int, readings: tuple[tuple[int, int], ...], known: tuple[int, ...],
                  *, revisit: bool = False) -> bool:
        """La revisite d'une attente passée exige le même contrôle de la nouveauté du document."""
        return (bool(self.hope_ref) and (self.open_question(now) or (revisit and self.past_hope(now)))
                and any(key and key not in known for _, key in readings))

    def open_question(self, now: int) -> bool:
        return self.direction == "pursue" and bool(self.question_ref) and 0 <= now - self.at < self.horizon


@dataclass(frozen=True, slots=True)
class InterestView:
    """Un de ses centres d'intérêt, tel que les autres facultés le lisent (``self.interests``). ``line`` : la ligne
    de sa persona ; un intérêt vécu n'a que ses références (``label_ref``, ``detail_ref`` : son sujet et ce qu'il
    est, dits par elle — l'oubli d'une personne d'où il est né les efface)."""

    key: str
    origin: str
    level: str
    line: str = ""
    label_ref: str = ""
    detail_ref: str = ""
    about: tuple[str, ...] = ()
    born_at: int = 0
    latest: Exploration | None = None
    #: Le dernier résultat avant son premier bilan personnel. Un bilan prend définitivement le relais.
    initial: tuple[int, str] | None = None
    #: Poids de la suite à cet instant. À zéro elle laisse le sujet reposer, même s'il est encore vif.
    follow: float = 1.0
    born_seq: int = 0
    earlier: tuple[Exploration, ...] = ()
    #: L'attente et l'essai qui l'a mise à l'épreuve, tant que les deux restent dans le parcours.
    review: tuple[Exploration, Exploration] | None = None
    documents: tuple[int, ...] = ()

    @property
    def topic(self) -> int:
        return topic_key(self.key, self.born_seq)

    @property
    def source(self) -> str:
        return f"{INTEREST_SOURCE}{self.key}"

    @property
    def previous(self) -> tuple[int, str] | None:
        return (self.latest.at, self.latest.result_ref) if self.latest else self.initial


def subject_of(interest: str) -> str:
    """Un centre d'intérêt en quelques mots (la persona les rédige en phrases)."""
    head = re.split(r" \(| — | - |, ", interest.strip(), maxsplit=1)[0].strip()
    return head[:80] or interest[:80]


def topic_words(texts: Iterable[str]) -> frozenset[str]:
    """Les mots qui disent de quoi il s'agit (sans les mots vides), repliés."""
    found = {w for text in texts for w in _WORD.findall(fold(text))}
    return frozenset(w for w in found if w not in STOP and not (english() and w in STOPWORDS))


def matches(title: str, summary: str, words: Iterable[str]) -> frozenset[str]:
    """Ceux de ces mots qu'un article contient (son titre et le début de son chapeau)."""
    return frozenset(set(_WORD.findall(fold(f"{title} {summary[:500]}"))) & set(words))


def pertinence(title: str, summary: str, words: Mapping[str, float] | Iterable[str]) -> float:
    """Ce qu'un article lui dit : rien sans un de ses mots, davantage avec plusieurs — chacun de ce qu'il pèse (un
    intérêt endormi la touche moins)."""
    weights = words if isinstance(words, Mapping) else dict.fromkeys(words, 1.0)
    found = matches(title, summary, weights)
    if not found:
        return 0.1
    return round(min(1.0, 0.35 + 0.25 * sum(weights[w] for w in found)), 3)


CURIOSITY = stems("intrigue curiosité curieuse curieux intéresse passionne accroche recherches découvertes "
                   "creuses explores apprends penches demandes curious interest interests exploring "
                   "curiosity researching learning wondering intrigued")

_QUESTION_CONTEXT = re.compile(
    r"\b(?:(?:dans|parmi|au fil de) tes lectures|(?:in|from|among) your readings?"
    r"|(?:pr[ée]f[ée]rences?|penchants?|go[uû]ts?|envies?|tendances?) (?:qui )?se dessine(?:nt)?)\b", re.I)


def asked_subject(message: str) -> str:
    """Le sujet explicite, sans confondre « dans tes lectures » ou « un goût se dessine » avec un autre intérêt."""
    return _QUESTION_CONTEXT.sub(" ", message)


def same_topic(a: str, b: str) -> bool:
    """Deux sujets parlent-ils de la même chose ? Un mot de sens en commun (à la racine près)."""
    return bool(stems(" ".join(topic_words([a])), min_len=4) & stems(" ".join(topic_words([b])), min_len=4))
