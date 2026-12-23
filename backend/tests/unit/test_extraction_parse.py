"""Ce que la consolidation lit de la réponse du modèle (``memory.extraction``) : une réponse invalide ou coupée ne
valide jamais une fenêtre, un élément invalide n'emporte pas les bons, rien n'est plafonné en douce, et les noms
se relient exactement, une mention inconnue restant propre à qui la fait."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from mika.faculties.memory import reread
from mika.faculties.memory.conversation import Speaker
from mika.faculties.memory.extraction import LEEWAY, SHORT_LENGTH, TEXT_LENGTH, Extraction, parse
from mika.faculties.memory.speakers import People
from mika.kernel.faculty import schema_of
from mika.ports.llm import LLMResponse, ToolCall


def test_names_are_exact_and_unknown_mentions_are_scoped():
    alice = People.of([Speaker("P1", "user_2", "Alice Dupont")], {})
    bob = People.of([Speaker("P1", "user_3", "Bob")], {})
    assert alice.one("Alice") == alice.one("Alice Dupont") == "user_2"
    assert alice.one("Alice Martin") != "user_2"
    assert alice.one("Alex") != bob.one("Alex")
    assert alice.one("Alex") == People.of([Speaker("P9", "user_2", "Alice Dupont")], {}).one("Alex")


@pytest.mark.parametrize("text", ['{"error":"context too long"}',
                                  '{"souvenirs":42}', '{}'])
def test_invalid_extraction_never_validates_a_window(text):
    assert parse(LLMResponse(text)) is None


def test_explicit_empty_tool_result_is_valid_but_truncated_result_is_not():
    response = LLMResponse("", tool_calls=(ToolCall("x", "record_memories", {}),), stop="tool_use")
    assert parse(response) == Extraction()
    assert parse(replace(response, stop="max_tokens")) is None


def test_valid_extraction_does_not_drop_promises_above_the_old_cap():
    raw = {"promesses": [{"texte": f"Promesse numéro {i}", "envers": "Alice"} for i in range(20)]}
    assert len(parse(LLMResponse(json.dumps(raw))).promesses) == 20


def test_invalid_item_keeps_good_evidence_and_reports_the_rejected_item():
    result = parse(LLMResponse(json.dumps({'croyances': [
        {'texte': 'Alice aime le jardinage'},
        {'texte': 'Alice est voisine de Bob', 'relations': [
            {'subject': 'Alice', 'other': 'Bob', 'kind': 'voisin'}]},
    ]})))
    assert [r.texte for r in result.croyances] == ['Alice aime le jardinage']
    assert result.issues and 'croyances[1]' in result.issues[0]


def _long(length: int) -> str:
    return ("Alice m'a raconté toute son histoire avec Bob. " * (length // 40 + 1))[:length - 1] + "."


def test_a_text_a_little_too_long_is_kept_whole():
    """Le plus riche d'une conversation débordait de quelques dizaines de caractères, et se perdait (ADR 0382)."""
    memory, view = _long(TEXT_LENGTH + 250), _long(SHORT_LENGTH + 30)
    result = parse(LLMResponse(json.dumps({"souvenirs": [{"texte": memory}], "croyances": [{"texte": memory}],
                                           "avis": [{"personne": "Alice", "texte": view}]})))
    assert result.issues == []
    assert (result.souvenirs[0].texte, result.croyances[0].texte, result.avis[0].texte) == (memory, memory, view)
    # la nuit, une lecture trop longue disparaissait sans même une trace
    night = reread.parse({"croyances": [{"texte": memory, "lecture": 1}], "avis": [{"texte": view, "lectures": [1]}]})
    assert [b.texte for b in night.croyances] == [memory] and [v.texte for v in night.avis] == [view]


def test_a_runaway_text_is_still_rejected_and_the_model_is_told_the_length():
    result = parse(LLMResponse(json.dumps({"souvenirs": [{"texte": _long(LEEWAY * TEXT_LENGTH + 10)}]})))
    assert result.souvenirs == [] and result.issues == ["souvenirs[0]: string_too_long"]
    fields = {name: d["properties"] for name, d in schema_of(Extraction)["$defs"].items()}
    assert fields["XSouvenir"]["texte"]["maxLength"] == fields["XCroyance"]["texte"]["maxLength"] == TEXT_LENGTH
    assert fields["XPromesse"]["texte"]["maxLength"] == fields["XAvisPersonne"]["texte"]["maxLength"] == SHORT_LENGTH
