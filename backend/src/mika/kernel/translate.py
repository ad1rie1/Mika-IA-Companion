"""Les mots du serveur, dans la langue de l'installation (ADR 0381).

Ce que Mika lit et dit vient de sa voix, qui a un fichier par langue. Les textes du code, eux (un refus, une erreur, un
libellé), s'écrivent en français et se traduisent quand ``MIKA_LANGUAGE`` demande une autre langue : ``Translator``
retrouve la phrase dans un catalogue (``mika/lang/<langue>/*.json``, la phrase française vers l'anglaise, comme celui du
client web). Deux endroits l'appellent : là où la phrase se fait, quand le modèle la lira (``localized``), et à la sortie vers
un client (``Translator.render``), pour tout le reste. Une phrase composée s'y cherche par sa forme (« Partagé avec {0}. ») ; ses valeurs passent
dans la phrase traduite. Plusieurs phrases mises bout à bout se cherchent une à une. Une phrase absente du catalogue
sort telle quelle : un texte se lit toujours, et ``tests/architecture/test_server_phrases.py`` l'aurait dit.

Dans une phrase traduite, un trou ``{0}`` se règle :

- ``{0#box|boxes}`` : au singulier ou au pluriel, selon le nombre ;
- ``{1?ies|y}`` : selon que la valeur est là ou vide (un accord que le français avait mis à part) ;
- ``{0:words}`` : la valeur est elle-même une phrase du serveur, traduite à son tour (``{0:list}`` : plusieurs) ;
- ``{0:date}`` : une date écrite en français (« jeudi 17 décembre à 9 h 30 ») ;
- ``{0:refs}`` : des numéros, chacun avec sa raison (« n° 3 « Vitrine » (mis en pause), n° 5 »).

Seuls les mots du serveur passent par là (``mika.kernel.words``) : ce qu'une personne a écrit sort tel quel."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from functools import lru_cache
from importlib.resources import files
from typing import Any, TypeVar

from mika.kernel.language import FRENCH, configured
from mika.kernel.words import SERVER_KEYS, Theirs, TheirsDict, TheirsList, Words

T = TypeVar("T")

#: un trou : son nom, et comment le dire
HOLE = re.compile(r"\{(\w+)(?:([#?])([^|{}]*)\|([^{}]*)|:(\w+))?\}")
#: une phrase faite surtout de trous se confondrait avec n'importe quoi : elle porte au moins tant de lettres à elle
LETTERS_MIN = 2
#: en dessous, la phrase est courte (« {0} au plus ») : des phrases mises bout à bout se cherchent d'abord une à une
VAGUE = 12
#: les phrases composées gardées traduites (une même erreur, un même libellé reviennent à chaque lecture)
KEPT = 4096
#: au-delà, un texte n'est pas une phrase du serveur (un corps de mail, un fichier)
TEXT_MAX = 8000
DEPTH_MAX = 4
#: des phrases mises bout à bout : les erreurs d'un champ (« … ; … »), ou deux phrases qui se suivent
_PIECES = (re.compile(r"( ; )"), re.compile(r"(?<=[.!?…])( )(?=[A-ZÀÂÇÉÈÊÎÔ«])"))
#: une raison entre parenthèses, un titre entre guillemets
_REASON, _TITLE = re.compile(r"\(([^()]*)\)"), re.compile(r"«[ \u00a0\u202f]?(.*?)[ \u00a0\u202f]?»")
_PREFIX = 4

_DAYS = dict(zip("lundi mardi mercredi jeudi vendredi samedi dimanche".split(),
                 "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split(), strict=True))
_DAYS |= {k[:3]: v[:3] for k, v in _DAYS.items()}
_MONTHS = dict(zip("janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split(),
                   "January February March April May June July August September October November December".split(),
                   strict=True))
_WORDS = _DAYS | _MONTHS | {"aujourd'hui": "today", "demain": "tomorrow", "hier": "yesterday", "midi": "noon",
                            "minuit": "midnight", "matin": "morning", "soir": "evening", "après-midi": "afternoon"}
_WORD = re.compile(r"(?<![\w-])(?:" + "|".join(sorted(map(re.escape, _WORDS), key=len, reverse=True)) + r")(?![\w-])",
                   re.IGNORECASE)
_HOUR = re.compile(r"\b(\d{1,2})[  ]?h(?:[  ]?(\d{2}))?\b")


def english_date(french: str) -> str:
    """Une date que le serveur a écrite en français, en anglais : les jours, les mois, « 9 h 30 », « à », « le »."""
    said = _HOUR.sub(lambda m: f"{int(m.group(1)):02d}:{m.group(2) or '00'}", french)
    said = re.sub(r"\b1er\b", "1", said)
    said = _WORD.sub(lambda m: _WORDS[m.group(0).lower()], said)
    said = re.sub(r"^(?:le|ce) ", "", said)
    said = re.sub(r"(?<=\S) (?:à|vers) (?=\d|noon|midnight)", " at ", said)
    said = re.sub(r"\bau(?= \d| [A-Z])", "to", re.sub(r"\bdu (?=\d|[A-Z])", "", said))
    return said


def _letters(text: str) -> int:
    return sum(c.isalpha() for c in text)


class _Pattern:
    """Une phrase composée : ce qui la reconnaît en français, et ce qu'elle devient."""

    def __init__(self, french: str, target: str) -> None:
        self.target = target
        names: list[str] = []
        out, at = [], 0
        for hole in HOLE.finditer(french):
            out.append(re.escape(french[at:hole.start()]))
            name = hole.group(1)
            # le même trou deux fois : la même valeur deux fois
            out.append(f"(?P=h{name})" if name in names else f"(?P<h{name}>.*?)")
            names.append(name)
            at = hole.end()
        out.append(re.escape(french[at:]))
        own = HOLE.sub("", french)
        self.weight = _letters(own)
        #: à lettres égales, celle qui a ses guillemets ou sa ponctuation est la plus précise (« : « {0} » » avant « : {0} »)
        self.rank = (self.weight, len(own))
        # une phrase courte (« {0} ou {1} ») ne se reconnaît que sur une ligne : sur un texte entier, elle serait partout
        self.regex = re.compile("".join(out), re.DOTALL if self.weight >= VAGUE else 0)
        first = HOLE.search(french)
        self.prefix = french[:first.start()] if first is not None else french


class Translator:
    """Le rendu d'une langue. Sans catalogue (le français), tout sort tel quel."""

    def __init__(self, catalogue: Mapping[str, str] | None = None, *, date: Callable[[str], str] = english_date) -> None:
        self.date = date
        self.catalogue = dict(catalogue or {})
        self.exact = {k: v for k, v in self.catalogue.items() if not HOLE.search(k)}
        self._near: dict[str, list[_Pattern]] = {}
        self._loose: list[_Pattern] = []
        patterns = [_Pattern(k, v) for k, v in (catalogue or {}).items() if HOLE.search(k)]
        # la phrase la plus précise d'abord : « Partagé avec {0} ({1}). » avant « Partagé avec {0}. »
        for p in sorted(patterns, key=lambda p: p.rank, reverse=True):
            if p.weight < LETTERS_MIN:
                raise ValueError(f"phrase trop vague pour se reconnaître : {p.regex.pattern!r}")
            self._near.setdefault(p.prefix[:_PREFIX], []).append(p) if len(p.prefix) >= _PREFIX else self._loose.append(p)
        self._text = lru_cache(maxsize=KEPT)(self._translate)

    @property
    def silent(self) -> bool:
        """Rien à traduire : la langue du moteur."""
        return not self.exact and not self._near and not self._loose

    def text(self, french: str) -> str:
        """Une phrase du serveur, traduite ; telle quelle si le catalogue ne la connaît pas."""
        return self._text(french, 0) if french and len(french) <= TEXT_MAX else french

    def _translate(self, french: str, depth: int) -> str:
        known = self.exact.get(french)
        if known is not None:
            return known
        near = self._near.get(french[:_PREFIX], ())
        best: tuple[_Pattern, re.Match[str]] | None = None
        for group in (near, self._loose):
            for p in group:
                if best is not None and p.rank <= best[0].rank:
                    break
                found = p.regex.fullmatch(french)
                if found is not None:
                    best = (p, found)
                    break
        if depth < DEPTH_MAX and (best is None or best[0].weight < VAGUE):
            pieces = self._pieces(french, depth)
            if best is None or pieces != french:
                return pieces
        if best is None or depth >= DEPTH_MAX:
            return french
        return self.fill(best[0].target, {k[1:]: v for k, v in best[1].groupdict().items()}, depth)

    def fill(self, target: str, values: Mapping[str, str], depth: int = 0) -> str:
        """Une phrase traduite, ses trous remplis."""
        return HOLE.sub(lambda m: self._hole(m, values, depth), target)

    def template(self, french: str) -> str:
        """Une phrase à trous nommés (« la branche {branch} »), traduite avant d'être remplie ; telle quelle si le
        catalogue ne la connaît pas."""
        target = self.catalogue.get(french)
        return french if target is None else Template(target, self)

    def _pieces(self, french: str, depth: int) -> str:
        """Plusieurs phrases du catalogue mises bout à bout, une à une ; telles quelles si aucune n'est connue."""
        for cut in _PIECES:
            parts = cut.split(french)
            if len(parts) > 1:
                said = [x if i % 2 else self._text(x, depth + 1) for i, x in enumerate(parts)]
                if said != parts:
                    return "".join("; " if x == " ; " else x for x in said)
        return french

    def _refs(self, value: str, depth: int) -> str:
        said = _REASON.sub(lambda m: f"({self._text(m.group(1), depth + 1)})", value)
        return _TITLE.sub("“\\1”", said).replace("n° ", "no. ").replace(" ; ", "; ")

    def _hole(self, m: re.Match[str], values: Mapping[str, str], depth: int) -> str:
        name, sort, one, other, how = m.groups()
        value = values.get(name)
        if value is None:  # un trou que la phrase française n'a pas : la garde le refuse
            return m.group(0)
        if sort == "#":
            number = value.replace(" ", "").replace(" ", "").replace(" ", "").replace(",", ".")
            return one if number in ("1", "1.0", "un", "une") else other
        if sort == "?":
            return one if value else other
        if how == "words":
            return self._text(value, depth + 1)
        if how == "list":
            return ", ".join(self._text(x, depth + 1) for x in value.split(", "))
        if how == "date":
            return self.date(value)
        if how == "refs":
            return self._refs(value, depth)
        return value

    def render(self, value: Any, key: str = "") -> Any:
        """Une réponse ou une trame, ses mots traduits : ceux que leur clé désigne (``SERVER_KEYS``), ceux que
        ``words(…)`` marque. Le reste sort tel quel ; ``value`` n'est pas touchée (une copie est rendue)."""
        if isinstance(value, (Theirs, TheirsDict, TheirsList)):
            return value
        if isinstance(value, str):
            return self.text(value) if isinstance(value, Words) or SERVER_KEYS.fullmatch(key) else value
        if isinstance(value, dict):
            # des messages par champ, des mots par colonne : sous une clé du serveur, les textes d'une table le sont aussi
            inside = key if SERVER_KEYS.fullmatch(key) else ""
            return {k: self.render(v, inside if inside and isinstance(v, str) else str(k)) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.render(v) for v in value]
        return value


class Template(str):
    """Une phrase à trous déjà traduite : ``format`` la remplit, comme elle remplirait la française, mais avec ses
    accords (« {n#file|files} »)."""

    __slots__ = ("_words",)

    def __new__(cls, text: str, words: Translator) -> Template:
        made = super().__new__(cls, text)
        made._words = words
        return made

    def format(self, /, **values: object) -> str:  # type: ignore[override]
        return self._words.fill(self, {k: str(v) for k, v in values.items()})


def spoken(table: T) -> T:
    """Une table de phrases écrites dans le code, ou une seule, dans la langue de l'installation : ``CANNOT = spoken({…})``.
    Elle se lit et se remplit (``.format(…)``) comme avant."""
    language = configured()
    if language == FRENCH:
        return table
    words = translator(language)
    if isinstance(table, str):
        return words.template(table)
    return {k: spoken(v) for k, v in table.items()} if isinstance(table, Mapping) else \
        tuple(spoken(v) for v in table)


def localized(text: str) -> str:
    """Une phrase écrite dans le code et que le modèle lira (un refus, le résultat d'un outil), dans la langue de
    l'installation : ``localized(f"aucun mail de {name}")``. Seulement autour de ce que le code a écrit, jamais d'un texte
    venu d'une personne, qui ne se traduit pas. En français, rien ne change."""
    language = configured()
    return text if language == FRENCH else translator(language).text(text)


@lru_cache(maxsize=4)
def translator(language: str) -> Translator:
    """Le rendu de cette langue, son catalogue lu une fois."""
    return Translator(catalogue(language))


def catalogue(language: str) -> dict[str, str]:
    """Les phrases de cette langue (``mika/lang/<langue>/*.json``) ; aucune pour le français, la langue du moteur."""
    folder = files("mika") / "lang" / language
    out: dict[str, str] = {}
    if not folder.is_dir():
        return out
    for file in sorted(folder.iterdir(), key=lambda f: f.name):
        if file.name.endswith(".json"):
            out |= json.loads(file.read_text(encoding="utf-8"))
    return out
