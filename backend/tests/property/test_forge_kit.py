"""Le décodeur des écrans d'une app (ADR 0322) ne lève jamais : n'importe quel JSON donne un écran normalisé ou un
refus qui dit où, et un écran normalisé se redécode à l'identique."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from mika.adapters.forge.manifest import read_manifest
from mika.plugins.forge import kit
from mika.ports.forge import interface_spec

IFACE = interface_spec(read_manifest("title: x\ninterface:\n  screens:\n    - key: a\n      actions: [{key: b}]\n")[0]["interface"])
SCREEN = IFACE.screen("a")

words = st.sampled_from(["type", "ui", "blocks", "items", "text", "title", "hero", "list", "table", "rows",
                         "columns", "cells", "kind", "href", "screen", "action", "b", "a", "icon", "cart", "color",
                         "green", "tone", "ok", "values", "series", "chart", "at", "lead", "value"])
leaves = st.one_of(st.none(), st.booleans(), st.integers(), st.floats(allow_nan=True), st.text(max_size=12), words)
json = st.recursive(leaves, lambda inner: st.one_of(st.lists(inner, max_size=4),
                                                     st.dictionaries(st.one_of(words, st.text(max_size=6)), inner,
                                                                     max_size=4)), max_leaves=30)


@settings(max_examples=400, deadline=None)
@given(json)
def test_any_json_is_either_a_screen_or_a_refusal_that_says_where(payload):
    got = kit.decode(payload, IFACE, SCREEN)
    assert (got.page is None) == bool(got.error)


@settings(max_examples=200, deadline=None)
@given(st.lists(st.sampled_from([{"type": "divider"}, {"type": "text", "text": "x"}, {"type": "note", "text": "y"},
                                 {"type": "buttons", "items": [{"label": "z", "action": "b"}]}]), max_size=6))
def test_a_normalized_screen_decodes_to_itself(blocks):
    first = kit.decode({"ui": 1, "blocks": blocks}, IFACE, SCREEN)
    assert first.ok
    again = kit.decode(first.page, IFACE, SCREEN)
    assert again.page == first.page
