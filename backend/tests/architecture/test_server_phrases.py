"""Toute phrase écrite dans le code, qu'un client montre ou que le modèle lit, a sa traduction (ADR 0381).

Le code écrit en français ; ``mika/lang/<langue>/*.json`` donne l'autre langue, la phrase française pour clé. Une phrase
oubliée ne casse rien : elle sort en français, au milieu d'un écran ou d'un prompt anglais. C'est donc ici qu'elle se
voit. ``phrases.py`` dit comment les phrases sont relevées."""

from __future__ import annotations

import ast
import json
import re
from collections import Counter
from collections.abc import Iterator
from importlib.resources import files
from pathlib import Path

import pytest

from mika.kernel.language import FRENCH, LANGUAGES
from mika.kernel.translate import HOLE, Translator, catalogue
from tests.architecture import phrases
from tests.fixtures.mika import build

OTHERS = [x for x in LANGUAGES if x != FRENCH]
#: les formulaires de la console que l'API par personne rend aussi (un projet se règle dans le client)
FORMS = ("projects.projet_confier", "projects.modifier", "projects.tickets_regler", "projects.depot_distant",
         "projects.outils")
#: un code, une liste de codes (« band|cover|plain ») ou une commande du shell : ni le modèle ni un client n'y lit une
#: phrase
_CODE = re.compile(r"[a-z0-9_.|:]+|(?:rm|dd|iptables|nft|git) .+|DROP DATABASE|(?:views|interface) \{0\}\.\{1\}|[a-z]+=\S+(?: [a-z]+=\S+)*|[KMGT]?B|HTTP \{0\}|(?:machine|entree)-\{0\}|\{0\} \(code \{1\}\)|\{0\} mesure=\{1\}|view_\{0\}|services\[\{0\}\]|liens/\{0\}(?:/\{1\})?")
#: ce que seul un développeur, un journal technique ou la console lit, et les états qu'une clé de l'API rend en code
INTERNAL = re.compile(
    r".* : chaque .* a sa part, dite une fois, .*|move_many : .*|upsert : .*|insert_ignore : .*|"
    r"widget inconnu : .*|key_pattern sans .*|noun sans .*|la base « \{0\} » est déjà déclarée|"
    r"nom de table invalide : .*|chemin JSON invalide : .*|\{0\}\.\{1\} : valeur trop longue .*|"
    r"une route « \{0\} » dit par où elle passe|offre inconnue : .*|un nom de point : .*|point inconnu : .*|"
    r"\{target, entry, prefix\}|le domaine « .* »|__inchangé__|Mika/2 \(.*\)|acceptée|expirée|ratée|"
    r"⟦masqué⟧")


@pytest.fixture(scope="module", autouse=True)
def _memory() -> Iterator[None]:
    yield
    phrases.forget()


@pytest.fixture(scope="module")
def said(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    """Chaque phrase relevée, et où elle est dite."""
    kernel = build(tmp_path_factory.mktemp("phrases"), lambda _req: "")[0]
    found = {x.text: sorted(x.places)[0] for x in phrases.collect().values()}
    return phrases.declared(kernel.registry, FORMS) | found


@pytest.mark.parametrize("language", OTHERS)
def test_every_phrase_of_the_server_is_translated(said: dict[str, str], language: str) -> None:
    known = catalogue(language)
    missing = [f"{where} : {text}" for text, where in said.items()
               if text not in known and not _CODE.fullmatch(text) and not INTERNAL.fullmatch(text)]
    assert not missing, f"{len(missing)} phrases à traduire dans mika/lang/{language} :\n" + "\n".join(missing[:40])


def test_a_tool_answers_in_the_language_of_the_installation() -> None:
    """Un refus (``ok=False``) et le compte rendu d'une capacité se traduisent dans le moteur ; ce qu'un outil rend
    quand tout va bien, non : sa phrase passe par ``localized``, ou vient de sa voix."""
    assert not phrases.raw_answers()


@pytest.mark.parametrize("language", OTHERS)
def test_no_translation_outlives_its_phrase(said: dict[str, str], language: str) -> None:
    gone = [k for k in catalogue(language) if k not in said]
    assert not gone, f"{len(gone)} traductions d'une phrase que le code ne dit plus :\n" + "\n".join(gone[:40])


@pytest.mark.parametrize("language", OTHERS)
def test_a_phrase_is_translated_once(language: str) -> None:
    """Une phrase dans deux fichiers du catalogue : le second l'emporterait sans bruit."""
    seen: Counter[str] = Counter()
    folder = Path(str(files("mika"))) / "lang" / language
    for file in folder.glob("*.json"):
        seen.update(list(json.loads(file.read_text(encoding="utf-8"))))
    assert not [k for k, n in seen.items() if n > 1]


@pytest.mark.parametrize("language", OTHERS)
def test_a_translation_invents_no_hole(language: str) -> None:
    def holes(text: str) -> set[str]:
        return {m.group(1) for m in HOLE.finditer(text)}

    assert not {k: v for k, v in catalogue(language).items() if holes(v) - holes(k)}


@pytest.mark.parametrize("language", OTHERS)
def test_a_translation_uses_the_marks_of_its_language(language: str) -> None:
    assert not [v for v in catalogue(language).values() if "«" in v or "»" in v]


@pytest.mark.parametrize("language", OTHERS)
def test_a_composed_phrase_finds_its_own_translation(language: str) -> None:
    """Deux phrases proches (« Partagé avec {0}. », « Partagé avec {0} ({1}). ») ne se prennent pas l'une pour l'autre."""
    words = Translator(catalogue(language))
    wrong = {}
    for french, target in words.catalogue.items():
        names = list(dict.fromkeys(m.group(1) for m in HOLE.finditer(french)))
        if not names or not all(n.isdigit() for n in names):
            continue  # des trous nommés : la phrase se traduit avant d'être remplie (``template``)
        values = {n: f"{7 + i}" for i, n in enumerate(names)}
        made = HOLE.sub(lambda m, v=values: v[m.group(1)], french)
        if words.text(made) != words.fill(target, values):
            wrong[french] = words.text(made)
    assert not wrong


#: ce que le code appelle pour dire une phrase dans la langue de l'installation
HELPERS = frozenset({"localized", "spoken", "either", "quoted", "numbered", "counted", "size_text", "figure", "phrase",
                     "phrases", "family", "words", "theirs"})


def _masked(tree: ast.Module) -> list[tuple[int, str]]:
    """Les appels d'une aide dont une variable de la même fonction porte le nom."""
    imported = {a.asname or a.name for n in tree.body if isinstance(n, ast.ImportFrom) for a in n.names} & HELPERS
    out = []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        mine = {a.arg for a in ast.walk(fn.args) if isinstance(a, ast.arg)} \
            | {n.id for n in ast.walk(fn) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        out += [(n.lineno, n.func.id) for n in ast.walk(fn)
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in mine & imported]
    return out


def test_no_variable_hides_a_helper() -> None:
    """``quoted = …`` puis ``quoted(nom)`` dans la même fonction : le texte lève, et sa section quitte le prompt sans
    que rien d'autre qu'un journal le dise (la séance d'un but, le 2026-12-17)."""
    hidden = {}
    for file in sorted(phrases.SRC.rglob("*.py")):
        found = _masked(ast.parse(file.read_text(encoding="utf-8")))
        if found:
            hidden[file.relative_to(phrases.SRC).as_posix()] = found
    assert not hidden
    assert _masked(ast.parse("from x import quoted\ndef f(n):\n    quoted = 1\n    return quoted(n)\n")) == [(4, "quoted")]
