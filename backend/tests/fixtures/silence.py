"""Ce que répond un modèle à qui on demande ce que lui fait un silence (ADR 0393)."""

from __future__ import annotations

from mika.faculties.attention.silence import TOOL_NAME
from mika.ports.llm import LLMRequest, LLMResponse, ToolCall


def asks(req: LLMRequest) -> bool:
    """Lui demande-t-on ce que lui fait un silence ?"""
    return any(t.name == TOOL_NAME for t in req.tools)


def feels(**felt: float) -> LLMResponse:
    """``feels(sad=0.4)`` : un pincement ; ``feels()`` : ça ne lui fait rien."""
    return LLMResponse("", tool_calls=(ToolCall("1", TOOL_NAME, {
        "ressenti": [{"emotion": e, "intensite": x} for e, x in felt.items()]}),))
