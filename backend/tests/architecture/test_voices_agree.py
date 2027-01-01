"""Sa voix et sa persona, une par langue (ADR 0381) : les mêmes clés, rien d'inventé, rien d'oublié.

``persona/voix.yaml`` fait foi : une phrase ajoutée, renommée ou retirée là l'est aussi dans ``persona/voix.en.yaml``.
Sans cela, une installation en anglais lèverait une ``VoiceError`` au milieu d'une réponse, ou mêlerait deux langues dans
un même prompt."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from mika.kernel.language import FRENCH, LANGUAGES
from mika.vocab.phrasebook import holes, read_file

PERSONA = Path(__file__).resolve().parents[2] / "persona"
OTHERS = [x for x in LANGUAGES if x != FRENCH]
#: ce qui trahit une phrase restée en français ; une balise ou un chemin de la console (« Connexions › Dépôts Git »)
#: garde le sien
_FRENCH = re.compile(r"\b(?:est|sont|avec|dans|pour|une|des|les|elle|qui|que|mais|pas|ton|tes|leur)\b", re.IGNORECASE)
_PATH = re.compile(r"[^\n.;:]*›[^\n.;:]*")


def _voice(language: str) -> dict[str, str | tuple[str, ...]]:
    return read_file(PERSONA / ("voix.yaml" if language == FRENCH else f"voix.{language}.yaml"))


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_phrase_never_silently_overwrites_another(language: str) -> None:
    # Après la construction du dictionnaire, seule la dernière définition resterait visible.
    path = PERSONA / ("voix.yaml" if language == FRENCH else f"voix.{language}.yaml")

    def check(node: yaml.Node) -> None:
        if isinstance(node, yaml.MappingNode):
            seen = {}
            for key, child in node.value:
                line = key.start_mark.line + 1
                assert key.value not in seen, f"{path.name}:{line} écrase {key.value} ligne {seen[key.value]}"
                seen[key.value] = line
                check(child)
        elif isinstance(node, yaml.SequenceNode):
            for item in node.value:
                check(item)

    check(yaml.compose(path.read_text(encoding="utf-8"), Loader=yaml.SafeLoader))


def _lines(leaf: str | tuple[str, ...]) -> tuple[str, ...]:
    return (leaf,) if isinstance(leaf, str) else leaf


@pytest.mark.parametrize("language", OTHERS)
def test_every_phrase_has_its_twin(language: str) -> None:
    ours, theirs = _voice(FRENCH), _voice(language)
    assert not set(ours) - set(theirs), f"phrases à écrire dans voix.{language}.yaml"
    assert not set(theirs) - set(ours), f"phrases à retirer de voix.{language}.yaml"
    assert not [k for k, v in ours.items() if type(v) is not type(theirs[k])], "une phrase ici, une liste là"


@pytest.mark.parametrize("language", OTHERS)
def test_a_translated_phrase_invents_no_hole(language: str) -> None:
    """Le code remplit les trous du français : un trou de plus resterait vide. Un de moins est permis (un accord)."""
    ours, theirs = _voice(FRENCH), _voice(language)
    wrong = {k: sorted(set().union(*map(holes, _lines(v))) - set().union(*map(holes, _lines(ours[k]))))
             for k, v in theirs.items() if k in ours}
    assert not {k: v for k, v in wrong.items() if v}


@pytest.mark.parametrize("language", OTHERS)
def test_a_translated_phrase_keeps_its_edges(language: str) -> None:
    """Le code met des phrases bout à bout : une espace ou un retour à la ligne de moins les collerait."""
    def edges(text: str) -> tuple[str, str]:
        return text[:len(text) - len(text.lstrip())], text[len(text.rstrip()):]

    ours, theirs = _voice(FRENCH), _voice(language)
    assert not [k for k, v in ours.items() if isinstance(v, str) and isinstance(theirs.get(k), str)
                and theirs[k] and edges(v) != edges(str(theirs[k]))]


@pytest.mark.parametrize("language", OTHERS)
def test_nothing_stays_in_french(language: str) -> None:
    left = {}
    for key, leaf in _voice(language).items():
        for line in _lines(leaf):
            bare = _PATH.sub("", line)
            if "«" in bare or "»" in bare or len(_FRENCH.findall(bare)) >= 3:
                left[key] = line[:120]
    assert not left


@pytest.mark.parametrize("language", OTHERS)
def test_the_same_person_in_every_language(language: str) -> None:
    """Le caractère ne dépend pas de la langue : les curseurs, les seuils et les rythmes sont les mêmes."""
    ours = yaml.safe_load((PERSONA / "mika.yaml").read_text(encoding="utf-8"))
    theirs = yaml.safe_load((PERSONA / f"mika.{language}.yaml").read_text(encoding="utf-8"))

    def shape(node: object) -> object:
        """Tout, sauf ce qui se lit : un texte devient sa place."""
        if isinstance(node, dict):
            return {k: shape(v) for k, v in node.items() if k != "language"}
        if isinstance(node, list):
            return [shape(v) for v in node]
        return "…" if isinstance(node, str) else node

    assert shape(ours) == shape(theirs)
