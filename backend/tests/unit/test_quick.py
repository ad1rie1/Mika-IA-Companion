import asyncio
import json
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from mika.adapters import jev
from mika.kernel.arbitration import Row
from mika.runtime.quick import consult

FIRST = Row("travel", "ask", (), 0, (), 1.0, 0.8)
SECOND = replace(FIRST, target="walk", hazard=0.7)
PAIR = (FIRST, SECOND)
QUERY = dict(yes="walk", no="ask", state="Crossroads.", question="Keep going?")


@pytest.mark.parametrize(("score", "expected"), [(0, FIRST), (0.95, SECOND), (0.51, None)])
async def test_consult_only_proposes_an_existing_row(score, expected):
    judge = AsyncMock(return_value=score)
    result = await consult(PAIR, judge, **QUERY)
    assert result.proposal is expected
    assert result.score == score
    judge.assert_awaited_once_with("Crossroads.", "Keep going?")


@pytest.mark.parametrize(
    "rows",
    [
        (),
        (FIRST,),
        PAIR + (FIRST,),
        (FIRST, FIRST),
        (FIRST, replace(SECOND, kind="other")),
        (FIRST, replace(SECOND, target="other")),
        (FIRST, replace(SECOND, vetoes=(("gate", "busy"),))),
        (FIRST, replace(SECOND, awaited=True)),
        (FIRST, replace(SECOND, hazard=0.0)),
        (FIRST, replace(SECOND, hazard=float("nan"))),
        (FIRST, replace(SECOND, deadline=123)),
        (FIRST, replace(SECOND, resources=frozenset({"speech"}))),
    ],
)
async def test_no_model_call_when_not_free_to_choose(rows):
    judge = AsyncMock()
    assert (await consult(rows, judge, **QUERY)).status == "ineligible"
    judge.assert_not_awaited()


@pytest.mark.parametrize("value", [True, -1, 1.1, "walk", float("nan"), None])
async def test_reject_uncalibrated_score(value):
    assert (await consult(PAIR, AsyncMock(return_value=value), **QUERY)).status == "invalid"


async def test_fallback_keeps_external_cancellation():
    async def stalled(state, question):
        await asyncio.Event().wait()
        return 1.0

    assert (await consult(PAIR, stalled, budget=0.001, **QUERY)).status == "timeout"
    for err in (OSError, ValueError):
        result = await consult(PAIR, AsyncMock(side_effect=err), **QUERY)
        assert result.status == "unavailable"
    with pytest.raises(asyncio.CancelledError):
        await consult(PAIR, AsyncMock(side_effect=asyncio.CancelledError), **QUERY)


def test_local_binary_contract(monkeypatch):
    class Local:
        status = 200
        model = "jevos-v5"
        value = 0.84
        closed = False

        def __init__(self, host, port, timeout):
            assert (host, port, timeout) == ("127.0.0.1", 8017, 0.08)

        def request(self, method, path, body, headers):
            assert (method, path) == ("POST", "/v1/systemone")
            data = json.loads(body)
            assert data["questions"] == {"decision": {"type": "noul", "instructions": "Keep going?"}}

        def getresponse(self):
            return self

        def read(self, size):
            assert size == 8193
            answer = {"type": "noul", "noul": self.value}
            return json.dumps({"model": self.model, "answers": {"decision": answer}}).encode()

        def close(self):
            Local.closed = True

    monkeypatch.setattr(jev.http.client, "HTTPConnection", Local)
    assert asyncio.run(jev.judge("Here", "Keep going?")) == 0.84
    for name, value in (("value", True), ("value", -1.0), ("model", "unknown"), ("status", 302)):
        Local.closed = False
        Local.value = 0.95
        setattr(Local, name, value)
        with pytest.raises(ValueError):
            asyncio.run(jev.judge("Here", "Keep going?"))
        assert Local.closed
