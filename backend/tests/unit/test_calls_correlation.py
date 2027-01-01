"""Les appels de modèle d'un épisode se retrouvent après un redémarrage : la
passerelle note la corrélation de chaque appel, le registre durable la garde
(une entité, ADR 0101 : ouvrir deux fois ne casse rien)."""

from __future__ import annotations

from mika.adapters.llm.calls import CallLog
from mika.adapters.llm.gateway import Gateway, LLMTrace
from mika.adapters.store_sql import SqlStore
from mika.kernel.clock import ManualClock
from mika.ports.llm import LLMRequest, LLMResponse, Usage
from mika.sim.llm.scripted import ScriptedLLM


def store_at(tmp_path) -> SqlStore:
    return SqlStore(tmp_path / "mind.db", tmp_path / "views.db", threaded=False)


async def test_a_restarted_log_finds_an_episodes_calls(tmp_path):
    clock = ManualClock(1_000_000)
    store = store_at(tmp_path)
    await store.open()
    calls = CallLog(store)
    await calls.open()
    turns = iter([LLMResponse("", model="m", usage=Usage(10, 1)), LLMResponse("fini", model="m", usage=Usage(12, 3)),
                  LLMResponse("{}", model="m")])
    llm = ScriptedLLM(clock, lambda req: next(turns))
    gateway = Gateway({"fake": llm}, {"reply": "fake", "extract": "fake"}, clock=clock, on_trace=calls.record)
    reply = LLMRequest(role="reply", call_id="ep-1#0", system_stable="Tu es Mika.",
                       meta={"episode": "ep-1", "kind": "REPLY"})
    await gateway.call(reply)
    clock.advance(1_000_000)
    await gateway.call(reply)  # un second tour de la boucle d'outils : même identifiant
    await gateway.call(LLMRequest(role="extract", call_id="memory.consolidate:xyz#0", system_stable="Extrais."))
    assert [t.correlation for t in gateway.traces] == ["ep-1", "ep-1", "memory.consolidate:xyz"]
    await calls.flush()
    await store.close()

    # un redémarrage : un autre registre sur la même base
    store2 = store_at(tmp_path)
    await store2.open()
    again = CallLog(store2)
    await again.open()
    episode = again.for_correlation("ep-1")
    assert [(t.call_id, t.input_tokens) for t in episode] == [("ep-1#0", 10), ("ep-1#0", 12)]
    assert all(t.estimated_input_tokens > 0 for t in episode)  # l'estimation du budget, gardée à côté du réel
    process = again.for_correlation("memory.consolidate:xyz")
    assert len(process) == 1 and process[0].role == "extract"
    assert again.for_correlation("absent") == []
    await store2.close()


async def test_opening_twice_keeps_the_log(tmp_path):
    store = store_at(tmp_path)
    await store.open()
    calls = CallLog(store)
    await calls.open()
    clock = ManualClock(10)
    gateway = Gateway({"fake": ScriptedLLM(clock, lambda req: LLMResponse("ok"))}, {"reply": "fake"}, clock=clock,
                      on_trace=calls.record)
    await gateway.call(LLMRequest(role="reply", call_id="neuf#0", system_stable="Tu es Mika."))
    await calls.flush()
    await calls.open()  # idempotent
    assert [t.call_id for t in calls.for_correlation("neuf")] == ["neuf#0"]
    assert calls.count(correlation="neuf") == 1
    await store.close()


async def test_episode_call_pages_reach_beyond_the_old_two_hundred_call_limit(tmp_path):
    store = store_at(tmp_path)
    await store.open()
    calls = CallLog(store)
    await calls.open()
    try:
        for i in range(555):
            calls.record(LLMTrace(at=i, role="reply", backend="fake", model="m", call_id=f"long#{i}", correlation="long",
                                 lane="conversation", priority=0, latency_us=1, wait_us=0, input_tokens=1, output_tokens=1, outcome="ok"))
        await calls.flush()
        assert calls.count(correlation="long") == 555 and calls.count(correlation="absent") == 0
        tail = calls.for_correlation("long", limit=25, offset=550)
        assert [t.call_id for t in tail] == [f"long#{i}" for i in range(550, 555)]
        assert not calls.for_correlation("long", offset=555)
    finally:
        await store.close()


async def test_workshop_usage_counts_each_logged_call_and_failure_in_the_period(tmp_path):
    store = store_at(tmp_path)
    await store.open()
    calls = CallLog(store)
    await calls.open()
    try:
        for i, run in enumerate(("self.experiment:old", "self.experiment:one", "self.experiment:one",
                                 "self.experiment:two", "self.experiment_extra:three", "self.confide:four")):
            calls.record(LLMTrace(at=i, role="narrative", backend="fake", model="m", call_id=f"{run}#choose_activity",
                                  correlation=run, lane="background", priority=4, latency_us=1, wait_us=0,
                                  input_tokens=1, output_tokens=1, outcome="timeout" if i == 1 else "ok"))
        await calls.flush()
        workshop, = calls.usage(1, process="self.experiment")
        assert (workshop.calls, workshop.failures) == (3, 1)
        assert calls.usage(1)[0].calls == 5
    finally:
        await store.close()
