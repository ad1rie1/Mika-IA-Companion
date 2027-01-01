"""Vrai SDK Python OpenAI sur un transport en mémoire, sans clé ni service réel."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace

import httpx
import httpx2
import openai
import pytest

from mika.adapters.api_endpoint import OPENAI_BASE_URL, api_base
from mika.adapters.llm import openai_client
from mika.adapters.llm.config import BackendSpec, LiveGateway, LLMConfig, ModelLimits, build_backend
from mika.adapters.llm.gateway import CreditHeld, Gateway, SignedOutHeld
from mika.adapters.llm.models import list_models
from mika.adapters.llm.openai_client import sdk_client
from mika.adapters.llm.openai_compat import OpenAICompatBackend
from mika.adapters.llm.openai_responses import OpenAIResponsesBackend
from mika.adapters.llm.pricing import price_usd
from mika.adapters.preprocess import whisper
from mika.kernel.clock import ManualClock
from mika.ports.llm import Image, LLMRequest, Message, ToolCall, ToolDecl, Usage, json_object

HOST = "https://compatible.invalid/v1"
MODEL = "gpt-6-luna"
REQ = LLMRequest("triage", "episode", "instructions", messages=(Message("user", "Bonjour"),))
TOOL = ToolDecl("lire", "Lire", json_object())


def test_price_distinguishes_provider_snapshot_cache_and_long_context():
    usage = Usage(1_000, 2_000, 3_000)
    assert price_usd("gpt-5.4-2026-03-05", usage, provider="openai") == pytest.approx(0.03325)
    assert price_usd("gpt-5.4", usage, provider="openai_compatible") == 0
    assert price_usd("gpt-5.4-unknown", usage, provider="openai") == 0
    assert price_usd("gpt-5.4", Usage(270_000, 1_000, 2_000)) == pytest.approx(0.6905)
    assert price_usd("gpt-5.4", Usage(270_000, 1_000, 3_000)) == pytest.approx(1.374)
    mixed = Usage(1_000, 100, cache_write=1_000, cache_write_12h=400)
    assert price_usd("gpt-6.2-sol", mixed) == pytest.approx(0.0065)


def reply(*items, status="completed", reason=None):
    return httpx2.Response(200, json={
        "id": "resp_test", "object": "response", "model": MODEL, "status": status, "output": list(items),
        "incomplete_details": {"reason": reason} if reason else None,
        "usage": {"input_tokens": 110, "input_tokens_details": {"cached_tokens": 60, "cache_write_tokens": 10},
                  "output_tokens": 12, "output_tokens_details": {"reasoning_tokens": 2}, "total_tokens": 122}})


def chat():
    return httpx2.Response(200, json={"id": "chatcmpl_test", "object": "chat.completion", "created": 1,
        "model": "local", "choices": [{"index": 0, "finish_reason": "stop",
                                       "message": {"role": "assistant", "content": "ok"}}]})


@pytest.mark.parametrize("base,key", [("", "fiche"), (OPENAI_BASE_URL + "/", "fiche"), (HOST, ""), (HOST, "tiers")])
async def test_sdk_uses_only_the_configured_endpoint_and_key(monkeypatch, base, key):
    for k, v in {"API_KEY": "ambiante", "BASE_URL": "https://other.invalid", "ORG_ID": "autre",
                 "PROJECT_ID": "projet", "CUSTOM_HEADERS": "Authorization: Bearer ambiante\nX-Private: secret"}.items():
        monkeypatch.setenv("OPENAI_" + k, v)
    seen = []

    def handle(request):
        seen.append(request)
        return chat() if base == HOST else reply()

    monkeypatch.setattr(openai_client, "sdk_client",
                        lambda k, url: sdk_client(k, url, transport=httpx2.MockTransport(handle)))
    spec = BackendSpec(kind="openai", model=MODEL, base_url=base, api_key=key)
    backend = build_backend("test", spec)
    assert isinstance(backend, OpenAICompatBackend if base == HOST else OpenAIResponsesBackend)
    gateway = LiveGateway(Gateway({"test": backend}, {"triage": "test"}, clock=ManualClock()))
    try:
        for priority in (0, 3):
            await gateway.call(replace(REQ, priority=priority))
        assert len(seen) == 2
        for request in seen:
            assert str(request.url) == (HOST + "/chat/completions" if base == HOST else OPENAI_BASE_URL + "/responses")
            assert request.headers.get("authorization") == ("Bearer " + key if key else None)
            assert not {"openai-project", "openai-organization", "x-private"}.intersection(request.headers)
    finally:
        await gateway.aclose()
    assert backend._client.is_closed()


@pytest.mark.parametrize("base", ["https://nom@tiers.invalid", "https://tiers.invalid?token=valeur",
                                  "https://tiers.invalid:70000", "/v1", "https://tiers.invalid/#fragment"])
def test_invalid_endpoints_are_rejected_without_echoing_credentials(base):
    with pytest.raises(ValueError) as error:
        api_base(base)
    assert base not in str(error.value)


async def test_redirects_do_not_forward_content_or_keys():
    seen = []

    def handle(request):
        seen.append(str(request.url))
        return httpx2.Response(307, headers={"location": "https://autre.invalid/v1/responses"})

    async with sdk_client("k", OPENAI_BASE_URL, transport=httpx2.MockTransport(handle)) as client:
        with pytest.raises(openai.APIStatusError):
            await OpenAIResponsesBackend("k", MODEL, client=client).complete(REQ)
    assert seen == [OPENAI_BASE_URL + "/responses"]


def test_model_limits_follow_the_endpoint():
    spec = BackendSpec(kind="openai", model=MODEL, base_url=HOST)
    fitted, _ = spec.fitted(ModelLimits(60_000))
    assert fitted.detected_window == 60_000
    moved = BackendSpec.model_validate({**fitted.model_dump(), "base_url": HOST + "/other"})
    assert moved.detected_window == 0 and not moved.detected_for


def test_native_constraints_include_roles_using_a_fallback_but_not_third_party_models():
    spec = BackendSpec(kind="openai", api_key="test", model="gpt-5.4")
    cfg = LLMConfig(backends={"oa": spec}, efforts={"triage": "max"})
    assert any("triage" in p and "max" in p for p in cfg.problems())
    old = spec.model_copy(update={"model": "o1-mini"})
    assert any("outils" in p for p in LLMConfig(backends={"oa": old}).problems())
    assert not LLMConfig(backends={"oa": old.model_copy(update={"base_url": HOST})}).problems()
    assert not LLMConfig(backends={"oa": spec}, efforts={"triage": "high"}).problems()


async def test_discovery_only_filters_specialized_models_on_openai():
    spec = BackendSpec(kind="openai", model=MODEL)
    assert LLMConfig(backends={"x": spec}).problems()
    assert LLMConfig(backends={"x": spec.model_copy(update={"api_key": "test", "model": "gpt-image-2"})}).problems()
    names = [MODEL, "whisper-1", "gpt-image-2", "text-embedding-3-small"]
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json={"data": [{"id": n} for n in names]}))
    async with httpx.AsyncClient(transport=transport) as http:
        assert [n for n, _ in await list_models(spec.model_copy(update={"api_key": "test"}), client=http)] == [MODEL]
        assert [n for n, _ in await list_models(spec.model_copy(update={"base_url": HOST}), client=http)] == sorted(names)


CALL = {"type": "function_call", "status": "completed", "id": "fc_1", "call_id": "call_1",
        "name": "lire", "arguments": "{}"}
REASON = {"type": "reasoning", "id": "rs_test", "summary": [], "encrypted_content": "opaque"}


def message(text, phase="final_answer"):
    return {"id": "msg_" + phase, "role": "assistant", "type": "message", "status": "completed",
            "phase": phase, "content": [{"type": "output_text", "text": text, "annotations": []}]}


async def test_responses_round_trips_tools_reasoning_and_images_without_remote_state():
    sent = []

    def handle(request):
        sent.append(json.loads(request.content))
        if len(sent) == 1:
            return reply(REASON, message("Un instant", "commentary"), CALL)
        return reply(message("Préambule", "commentary"), message("Réponse"))

    async with sdk_client("k", OPENAI_BASE_URL, transport=httpx2.MockTransport(handle)) as client:
        backend = OpenAIResponsesBackend("k", MODEL, client=client, effort="high", temperature=0.1)
        req = replace(REQ, tools=(TOOL,), effort="low", max_tokens=500,
                      messages=(Message("user", "Lis", images=(Image("image/png", "AAAA"),)),))
        first = await backend.complete(req)
        assert first.tool_calls == (ToolCall("call_1", "lire", {}),) and first.stop == "tool_use"
        assert first.usage == Usage(40, 12, 60, 10)
        follow = req.extend(Message("assistant", first.text, tool_calls=first.tool_calls),
                            Message("tool", "résultat", tool_call_id="call_1"))
        second = await backend.complete(replace(follow, tool_choice="none", output_schema=json_object()))
        assert second.text == "Réponse" and second.stop == "end"
        a, b = sent
        assert a["store"] is False and "previous_response_id" not in b and "temperature" not in a
        assert a["instructions"] == "instructions" and a["max_output_tokens"] == 500
        assert a["input"][0]["content"][1]["image_url"] == "data:image/png;base64,AAAA"
        assert a["tools"][0]["name"] == "lire" and a["tools"][0]["strict"] is False
        assert a["reasoning"] == {"effort": "low"} and a["include"] == ["reasoning.encrypted_content"]
        assert b["input"][1:4] == [REASON, message("Un instant", "commentary"), CALL]
        assert b["input"][4] == {"type": "function_call_output", "call_id": "call_1", "output": "résultat"}
        assert b["tool_choice"] == "none" and b["text"]["format"]["strict"] is True
        backend.release(REQ.call_id)
        assert "opaque" not in json.dumps(backend.payload(follow))
        await backend.aclose()
        assert not client.is_closed()


async def test_refused_or_truncated_responses_never_execute_tools():
    refusal = {**message(""), "content": [{"type": "refusal", "refusal": "non"}]}
    results = [reply(CALL, status="incomplete", reason="max_output_tokens"), reply(refusal, CALL)]
    async with sdk_client("k", OPENAI_BASE_URL, transport=httpx2.MockTransport(lambda r: results.pop(0))) as client:
        backend = OpenAIResponsesBackend("k", MODEL, client=client)
        cut = await backend.complete(REQ)
        assert cut.truncated_tool_call and not cut.tool_calls and cut.stop == "max_tokens"
        refused = await backend.complete(REQ)
        assert refused.stop == "refusal" and not refused.tool_calls


@pytest.mark.parametrize("native", [True, False])
@pytest.mark.parametrize("code,status,held,reason", [
    ("invalid_api_key", 401, SignedOutHeld, "déconnecté"),
    ("credit_balance_exhausted", 429, CreditHeld, "crédit"),
    ("insufficient_quota", 429, CreditHeld, "crédit"),
    ("project_spend_limit_exceeded", 429, CreditHeld, "plafond"),
])
async def test_account_errors_stop_background_work_without_sdk_retries(native, code, status, held, reason):
    seen = []

    def handle(request):
        seen.append(request)
        return httpx2.Response(status, json={"error": {"code": code, "message": "refus"}})

    async with sdk_client("k", HOST, transport=httpx2.MockTransport(handle)) as client:
        kind = OpenAIResponsesBackend if native else OpenAICompatBackend
        gateway = Gateway({"test": kind("k", MODEL, client=client)}, {"triage": "test"}, clock=ManualClock())
        for _ in range(2):
            with pytest.raises(held):
                await gateway.call(REQ)
        assert reason in gateway.held("triage") and len(seen) == 1


async def test_throttle_is_retried_but_invalid_schema_does_not_disable_future_formats():
    seen = []

    def handle(request):
        seen.append(json.loads(request.content))
        if len(seen) == 1:
            return httpx2.Response(400, json={"error": {"code": "invalid_json_schema", "param": "response_format",
                                                        "message": "Invalid schema for response_format"}})
        if len(seen) == 2:
            return httpx2.Response(429, headers={"retry-after-ms": "1"}, json={"error": {"code": "rate_limit_exceeded"}})
        return chat()

    async with sdk_client("k", HOST, transport=httpx2.MockTransport(handle)) as client:
        backend = OpenAICompatBackend("k", MODEL, client=client)
        with pytest.raises(openai.BadRequestError):
            await backend.complete(replace(REQ, output_schema={"type": "object"}))
        assert (await backend.complete(replace(REQ, output_schema=json_object()))).text == "ok"
        assert len(seen) == 3 and all("response_format" in body for body in seen)


async def test_reloading_keeps_inflight_calls_open_until_their_return(monkeypatch):
    entered, finish = asyncio.Event(), asyncio.Event()

    async def handle(request):
        entered.set()
        await finish.wait()
        return reply()

    monkeypatch.setattr(openai_client, "sdk_client",
                        lambda k, url: sdk_client(k, url, transport=httpx2.MockTransport(handle)))
    backend = OpenAIResponsesBackend("k", MODEL)
    live = LiveGateway(Gateway({"x": backend}, {"triage": "x"}, clock=ManualClock()))
    task = asyncio.create_task(live.call(REQ))
    await asyncio.wait_for(entered.wait(), 2)
    live.set(None)
    assert not backend._client.is_closed()
    finish.set()
    await task
    await live.aclose()
    assert backend._client.is_closed()


async def test_transcription_sends_to_explicit_or_default_service(monkeypatch):
    seen = []

    def handle(r):
        seen.append((str(r.url), r.read()))
        return httpx.Response(200, json={"text": "Bonjour"})

    factory = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: factory(transport=httpx.MockTransport(handle), **kw))
    cfg = {"base_url": "", "api_key": ""}
    transcribe = whisper(lambda: cfg)
    assert await transcribe(b"audio", "test.ogg", "audio/ogg") is None
    cfg["api_key"] = "test"
    assert await transcribe(b"audio", "test.ogg", "audio/ogg") == "Bonjour"
    cfg["base_url"] = HOST
    await transcribe(b"audio", "test.ogg", "audio/ogg")
    assert seen[0][0] == OPENAI_BASE_URL + "/audio/transcriptions" and b"gpt-transcribe" in seen[0][1]
    assert seen[1][0] == HOST + "/audio/transcriptions" and b"whisper-1" in seen[1][1]
