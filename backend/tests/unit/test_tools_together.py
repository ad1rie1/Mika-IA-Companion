"""Les appels d'un même message qui ne font que lire partent ensemble (ADR 0346) : lire trois fichiers, trois mails
ou trois pages coûte le temps du plus long, pas leur somme. Un appel qui agit, qui conclut ou qui se déclare seul
attend ceux d'avant et passe seul, à son rang ; les résultats reviennent dans l'ordre du modèle, et ce qu'un appel
du lot écrit dans sa vie attend ceux d'avant lui — le journal garde l'ordre du modèle."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from pydantic import BaseModel

from mika.kernel.faculty import ToolSpec
from mika.plugins.forge.access import _app_tools
from mika.plugins.mcp import specs_of
from mika.ports.forge import AppInfo, AppTool
from mika.ports.llm import LLMRequest, LLMResponse, ToolCall
from mika.runtime.tool_offer import declare
from mika.runtime.tools import ToolContext, run_tool_loop, together
from tests.unit.test_mcp_plugin import offered_tool


class Args(BaseModel):
    q: str = ""


class Replies:
    """Une passerelle jouet : rend ses réponses dans l'ordre, garde chaque requête."""

    def __init__(self, *outs: LLMResponse) -> None:
        self.outs, self.seen = list(outs), []

    async def call(self, req: LLMRequest) -> LLMResponse:
        self.seen.append(req)
        return self.outs.pop(0)


def tool(name: str, handler, **kw) -> ToolSpec:
    return ToolSpec(owner="x", name=name, description="Regarde.", args=Args, handler=handler, bundle="x",
                    episodes=frozenset({"REPLY"}), **kw)


def _ctx(spec, call_id):
    return ToolContext(mind=None, spec=spec, call_id=call_id, episode_id="ep", frame=None)  # type: ignore[arg-type]


async def _loop(specs: list[ToolSpec], *calls: tuple[str, str]):
    gw = Replies(LLMResponse("", tuple(ToolCall(i, name, {"q": i}) for name, i in calls), stop="tool_use"),
                 LLMResponse("fini"))
    req = LLMRequest(role="reply", call_id="c#0", system_stable="s", tools=declare(specs))
    loop = await asyncio.wait_for(run_tool_loop(gw, req, {s.name: s for s in specs}, _ctx, max_turns=3), 5)
    results = [(m.tool_call_id, m.content) for m in gw.seen[1].messages if m.role == "tool"]
    return loop, results


async def test_two_readings_of_one_message_run_at_the_same_time_and_answer_in_its_order():
    """La première attend que la seconde ait commencé : une après l'autre, elles ne finiraient jamais."""
    second_started = asyncio.Event()

    async def slow(args: Args, ctx) -> str:
        await asyncio.wait_for(second_started.wait(), 2)
        return f"lu {args.q}"

    async def fast(args: Args, ctx) -> str:
        second_started.set()
        return f"lu {args.q}"

    loop, results = await _loop([tool("slow", slow), tool("fast", fast)], ("slow", "a"), ("fast", "b"))
    assert results == [("a", "lu a"), ("b", "lu b")]
    assert [r.call_id for r in loop.records] == ["a", "b"] and loop.calls == [("slow", True), ("fast", True)]


async def test_an_acting_call_waits_for_the_readings_before_it_and_the_ones_after_wait_for_it():
    seen: list[str] = []

    def reading(name: str):
        async def handler(args: Args, ctx) -> str:
            seen.append(f"{args.q}:début")
            await asyncio.sleep(0)
            seen.append(f"{args.q}:fin")
            return name
        return handler

    async def act(args: Args, ctx) -> str:
        seen.append("agit")
        return "fait"

    specs = [tool("lire", reading("lire")), tool("agir", act, acts=True)]
    loop, results = await _loop(specs, ("lire", "r1"), ("lire", "r2"), ("agir", "x"), ("lire", "r3"))
    assert [cid for cid, _ in results] == ["r1", "r2", "x", "r3"]
    assert seen[:2] == ["r1:début", "r2:début"]  # les deux premières ensemble
    assert seen.index("agit") > max(seen.index("r1:fin"), seen.index("r2:fin"))
    assert seen.index("r3:début") > seen.index("agit")


async def test_a_tool_declared_alone_or_concluding_never_runs_beside_another():
    running: list[int] = []
    peak: list[int] = []

    async def count(args: Args, ctx) -> str:
        running.append(1)
        peak.append(len(running))
        await asyncio.sleep(0)
        running.pop()
        return "vu"

    alone, plain = tool("seul", count, alone=True), tool("lire", count)
    assert not together(alone) and together(plain) and not together(tool("fin", count, ends_loop=True))
    await _loop([alone, plain], ("lire", "a"), ("seul", "b"), ("lire", "c"))
    assert max(peak) == 1
    peak.clear()
    await _loop([plain], ("lire", "a"), ("lire", "b"))
    assert max(peak) == 2


async def test_what_a_batch_writes_keeps_the_order_the_model_wrote_whatever_the_speed_of_each():
    journal: list[str] = []

    async def write(args: Args, ctx) -> str:
        if args.q == "premier":
            await asyncio.sleep(0.05)  # le plus lent écrit quand même le premier
        await ctx.in_turn()
        journal.append(args.q)
        return "noté"

    await _loop([tool("noter", write)], ("noter", "premier"), ("noter", "second"), ("noter", "troisième"))
    assert journal == ["premier", "second", "troisième"]


async def test_a_refused_call_in_a_batch_keeps_its_place_in_the_trace():
    async def read(args: Args, ctx) -> str:
        return "lu"

    loop, results = await _loop([tool("lire", read)], ("lire", "a"), ("inconnu", "b"), ("lire", "c"))
    assert [cid for cid, _ in results] == ["a", "b", "c"]
    assert [(r.call_id, r.executed) for r in loop.records] == [("a", True), ("b", False), ("c", True)]


def test_an_outside_tool_that_acts_and_an_app_that_acts_pass_alone():
    reading, acting = specs_of([offered_tool(), offered_tool(name="mcp_meteo_alerte", remote="alerte",
                                                             nature="action")])[0]
    assert together(reading) and not together(acting)
    app = AppInfo(name="cours", title="Cours", tools=(AppTool("maintenant", "le cours", reads=True),
                                                      AppTool("acheter", "acheter")))
    port = SimpleNamespace(apps=lambda: [app])
    specs = {s.name: s for s in _app_tools({"forge": port})[0]}
    assert together(specs["cours_maintenant"]) and not together(specs["cours_acheter"])


def test_a_call_alone_at_its_rank_waits_for_no_one():
    """Seul à son rang, un appel n'attend personne : ``in_turn`` rend tout de suite."""
    ctx = _ctx(tool("lire", None), "a")
    asyncio.run(asyncio.wait_for(ctx.in_turn(), 1))
    assert ctx.before == ()
