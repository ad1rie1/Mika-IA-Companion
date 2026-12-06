"""Ce que la Forge coupe, elle le dit (ADR 0344) : la valeur rendue par un essai, son journal, une app relue sans
morceau — jamais une fin coupée qui se ferait passer pour la fin."""

from __future__ import annotations

import json

from mika.plugins.forge.tools import TEST_LOGS_SHOWN, TEST_VALUE_SHOWN, _tested, _whole
from mika.ports.forge import CallResult
from mika.vocab.phrasebook import phrase
from mika.vocab.textedit import READ_LINES


def test_a_long_value_and_a_long_log_say_what_is_missing():
    value = ["x" * 50] * 200
    said = _tested(CallResult(ok=True, value=value, logs=tuple(f"ligne {i}" for i in range(40)))).content
    size = len(json.dumps(value, ensure_ascii=False))
    assert phrase("forge.tools.test.value_cut", size=size, shown=TEST_VALUE_SHOWN) in said
    assert phrase("forge.tools.test.logs_more", shown=TEST_LOGS_SHOWN, count=40) in said
    assert "ligne 39" in said and "ligne 29\n" not in said


def test_a_short_value_and_log_say_nothing_of_a_cut():
    said = _tested(CallResult(ok=True, value={"a": 1}, logs=("bonjour",))).content
    assert "coupée" not in said and phrase("forge.tools.test.logs") in said


def test_a_code_longer_than_a_reading_says_where_the_rest_is():
    code = "\n".join(f"x{i} = {i}" for i in range(READ_LINES + 5))
    shown = _whole(code, "code")
    assert shown[-1] == phrase("forge.tools.read.more", file="code", shown=READ_LINES, total=READ_LINES + 5,
                               next=READ_LINES + 1)
    assert _whole("a = 1\n", "manifest") == ["     1\ta = 1"]
