"""Décision explicite pour les scénarios qui testent le travail après le choix."""

import re

from mika.ports.llm import LLMResponse, ToolCall


def engage(req, *hints):
    text = req.messages[0].content
    title, = re.findall(r"^Piste 1 · « (.*?) » —", text, re.MULTILINE)
    assert "Piste 2 ·" not in text
    quote = next((hint for hint in hints if hint in text), "")
    decision = dict(piste=1, extrait=title[:300], affinite=int(bool(quote)), extrait_affinite=quote, minutes=1)
    return LLMResponse("", tool_calls=(ToolCall("test", "choose_activity", decision),), stop="tool_use")
