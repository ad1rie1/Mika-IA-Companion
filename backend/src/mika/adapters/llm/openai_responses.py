"""API Responses, sans conversation distante. Mika exécute les outils.

Avec store=False la suite d'un appel d'outil doit rendre aussi les éléments de raisonnement chiffrés.
Ils restent en mémoire, associés à cette boucle et à ce lot précis, jusqu'à release().
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Any

from mika.adapters.llm.openai_client import OpenAIClient, raise_if_refused, unsupported
from mika.adapters.llm.openai_compat import (
    count,
    decode_args,
    encode_args,
    plain,
    system_text,
    tool_content,
)
from mika.ports.llm import (
    TOOL_CHOICE_NONE,
    LLMRequest,
    LLMResponse,
    Message,
    ToolCall,
    Usage,
    checked_effort,
)

REPLAY_CAPACITY = 256


def _usage(raw: Any) -> Usage:
    details = getattr(raw, "input_tokens_details", None)
    cached, written = count(details, "cached_tokens"), count(details, "cache_write_tokens")
    retained = count(getattr(details, "cache_write_tokens_details", None), "ttl_12h_tokens")
    return Usage(max(0, count(raw, "input_tokens") - cached - written), count(raw, "output_tokens"),
                 cached, written, retained)


def _user(m: Message) -> dict[str, Any]:
    if not m.images:
        return {"role": "user", "content": m.content}
    parts = [{"type": "input_text", "text": m.content}] if m.content else []
    parts.extend({"type": "input_image", "image_url": f"data:{i.mime};base64,{i.data}"} for i in m.images)
    return {"role": "user", "content": parts}


class OpenAIResponsesBackend(OpenAIClient):
    def __init__(self, api_key: str, model: str, *, temperature: float | None = None,
                 effort: str = "", name: str = "openai", client: Any = None) -> None:
        self.effort = checked_effort(effort)
        super().__init__(api_key, model, temperature=temperature, name=name, client=client)
        self._replays: OrderedDict[tuple[str, tuple[str, ...]], tuple[Message, list[dict[str, Any]]]] = OrderedDict()
        self._no_temperature = False

    def release(self, call_id: str) -> None:
        for key in list(self._replays):
            if key[0] == call_id:
                del self._replays[key]

    async def aclose(self) -> None:
        self._replays.clear()
        await super().aclose()

    def _input(self, req: LLMRequest) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for m in req.messages:
            if m.role == "user":
                items.append(_user(m))
            elif m.role == "tool":
                items.append({"type": "function_call_output", "call_id": m.tool_call_id, "output": tool_content(m)})
            elif m.role == "assistant":
                key = (req.call_id, tuple(c.id for c in m.tool_calls))
                replay = self._replays.get(key)
                if replay and replay[0] == m:
                    items.extend(replay[1])
                    self._replays.move_to_end(key)
                    continue
                if m.content:
                    items.append({"role": "assistant", "content": m.content})
                items.extend({"type": "function_call", "name": c.name, "call_id": c.id,
                              "arguments": encode_args(c.args)} for c in m.tool_calls)
        return items

    def payload(self, req: LLMRequest) -> dict[str, Any]:
        body: dict[str, Any] = {"model": self.model, "input": self._input(req), "store": False,
                                "max_output_tokens": req.max_tokens}
        if system := system_text(req):
            body["instructions"] = system
        if req.tools:
            body["include"] = ["reasoning.encrypted_content"]
            # Les schémas d'outils de Mika ont des champs facultatifs, validés par le runtime.
            body["tools"] = [{"type": "function", "name": t.name, "description": t.description,
                              "parameters": plain(t.schema), "strict": False}
                             for t in sorted(req.tools, key=lambda t: t.name)]
            if req.tool_choice == TOOL_CHOICE_NONE:
                body["tool_choice"] = "none"
        if req.output_schema is not None:
            body["text"] = {"format": {"type": "json_schema", "name": "sortie", "strict": True,
                                       "schema": plain(req.output_schema)}}
        if effort := req.effort or self.effort:
            body["reasoning"] = {"effort": checked_effort(effort)}
        elif self.temperature is not None and not self._no_temperature:
            body["temperature"] = self.temperature
        # Responses n'a pas de séquence d'arrêt. Le lecteur de la seconde passe coupe déjà le texte.
        return body

    async def complete(self, req: LLMRequest) -> LLMResponse:
        client = self.client_for(req.priority)
        body = self.payload(req)
        while True:
            try:
                resp = await client.responses.create(**body)
                break
            except Exception as exc:
                raise_if_refused(exc)
                if "temperature" in body and unsupported(exc, "temperature", value=True):
                    self._no_temperature = True
                    del body["temperature"]
                    continue
                raise
        return self._read(req, resp)

    def _read(self, req: LLMRequest, resp: Any) -> LLMResponse:
        model = getattr(resp, "model", None) or self.model
        usage = _usage(getattr(resp, "usage", None))
        reason = getattr(getattr(resp, "incomplete_details", None), "reason", None)
        if resp.status not in ("completed", "incomplete") or getattr(resp, "error", None):
            raise RuntimeError("Réponse OpenAI en échec ou inachevée.")
        text, final, calls = [], [], []
        refused = reason == "content_filter"
        truncated = False
        for item in resp.output:
            if item.type == "message":
                for part in item.content:
                    if part.type == "refusal":
                        refused = True
                    elif part.type == "output_text":
                        text.append(part.text)
                        if getattr(item, "phase", None) == "final_answer":
                            final.append(part.text)
            elif item.type == "function_call":
                truncated |= getattr(item, "status", None) in ("incomplete", "in_progress")
                calls.append(ToolCall(item.call_id, item.name, decode_args(item.arguments)))
        answer = "".join(final or text)
        if refused:
            return LLMResponse("", stop="refusal", stop_detail=reason or "refusal", usage=usage, model=model)
        if resp.status == "incomplete" or truncated:
            return LLMResponse(answer, stop="max_tokens", truncated_tool_call=bool(calls), usage=usage, model=model)
        if calls:
            if any(not c.id or not c.name for c in calls) or len({c.id for c in calls}) != len(calls):
                raise RuntimeError("Appels d'outils OpenAI sans identifiant unique ou sans nom.")
            key = (req.call_id, tuple(c.id for c in calls))
            replay = [item.model_dump(mode="json", by_alias=True, exclude_none=True) for item in resp.output
                      if item.type in ("message", "reasoning", "function_call")]
            self._replays[key] = (Message("assistant", answer, tool_calls=tuple(calls)), replay)
            self._replays.move_to_end(key)
            while len(self._replays) > REPLAY_CAPACITY:
                self._replays.popitem(last=False)
        return LLMResponse(answer, tuple(calls), "tool_use" if calls else "end", usage, model)
