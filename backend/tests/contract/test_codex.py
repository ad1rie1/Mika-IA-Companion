"""Contrat du fournisseur Codex (ADR 0378) : ChatGPT est le cerveau, le runtime reste les mains.

Un faux ``codex app-server`` (``tests/fixtures/fake_codex.py``, un vrai sous-processus qui parle JSON-RPC sur son
entrée et sa sortie) remplace la CLI :

- un outil que Codex demande est exécuté **par la boucle du runtime** ; les appels qu'un même message écrit font
  un seul tour, dans l'ordre écrit, même si Codex ne demande le suivant qu'après la réponse au précédent ;
- ce que Codex reçoit se vérifie sur ce qu'il reçoit vraiment : la zone stable pour seules consignes, ses ajouts et
  ses outils coupés, un environnement construit (aucune clé), son dossier à lui, nos outils en deux espaces ;
- la cage se vérifie sur la ligne de commande : bubblewrap, le réseau à part, son dossier, rien d'autre ;
- un abonnement trop entamé retient les appels de fond, jamais la conversation ; un échec se dit en mots ;
- une annulation arrête Codex ; une boucle d'outils ne se reprend pas dans une nouvelle session.
"""

from __future__ import annotations

import asyncio
import json
import os
import stat
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import BaseModel

from mika.adapters.llm import codex
from mika.adapters.llm.cli_session import runtime_dir
from mika.adapters.llm.codex import (
    CageTools,
    CodexBackend,
    CodexError,
    CodexQuotaHeld,
    CodexQuotaReached,
)
from mika.adapters.llm.config import BackendSpec, build_backend, price_kind
from mika.adapters.llm.gateway import Gateway
from mika.adapters.llm.pricing import price_usd
from mika.kernel.clock import ManualClock
from mika.kernel.faculty import ToolSpec
from mika.kernel.prompt import CONTEXT_HEADER
from mika.ports.llm import Held, Image, LLMRequest, Message, ToolCall, ToolDecl, Usage, json_object
from mika.runtime.tool_offer import declare
from mika.runtime.tools import ToolResult, run_tool_loop

FAKE = Path(__file__).resolve().parents[1] / "fixtures" / "fake_codex.py"


@pytest.fixture
def cli(tmp_path: Path) -> str:
    """Le faux, exécutable, lancé par l'interpréteur des tests (un enrobage ``sh`` : un chemin avec des espaces ne
    tient pas dans un shebang)."""
    path = tmp_path / "codex"
    path.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE}" "$@"\n', encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


def backend(tmp_path: Path, cli: str, **kw: Any) -> CodexBackend:
    home = tmp_path / "codex-home"
    home.mkdir(exist_ok=True)
    return CodexBackend("", codex_bin=cli, codex_home=str(home), work_dir=tmp_path / "work", caged=False, **kw)


def scenario(**steps: Any) -> str:
    return "Tu es Mika.\nSCENARIO: " + json.dumps(steps)


def say(text: str, phase: str | None = None) -> dict[str, Any]:
    return {"say": text, **({"phase": phase} if phase else {})}


def call(tool: str, ns: str = "mika", lag: float = 0.0, **args: Any) -> dict[str, Any]:
    return {"call": tool, "args": args, "ns": ns, "lag": lag}


class AddArgs(BaseModel):
    what: str


def notes(seen: list[str]) -> ToolSpec:
    async def note_add(args: AddArgs, ctx: Any) -> ToolResult:
        seen.append(args.what)
        return ToolResult(content=f"noté {args.what}")

    return ToolSpec(owner="notes", name="note_add", description="Ajoute une note.", args=AddArgs,
                    handler=note_add, bundle="notes", episodes=frozenset({"REPLY"}), max_calls_per_episode=4)


async def loop_through(be: CodexBackend, spec: ToolSpec, system: str):
    gateway = Gateway({"cx": be}, {"reply": "cx"}, clock=ManualClock(0))
    req = LLMRequest(role="reply", call_id="ep-1#0", system_stable=system,
                     messages=(Message("user", "Adrien: note pain et lait"),), tools=declare([spec]))
    loop = await run_tool_loop(gateway, req, {spec.name: spec},
                               lambda s, call_id: SimpleNamespace(call_id=call_id), max_turns=6)
    return loop, gateway


def report(text: str) -> dict[str, Any]:
    return json.loads(text[text.index("{"):])


def ask(text: str = "salut", **kw: Any) -> LLMRequest:
    return LLMRequest(role="reply", call_id=kw.pop("call_id", "ep-9#0"), system_stable=kw.pop("system"),
                      messages=(Message("user", text, images=kw.pop("images", ())),), **kw)


# ── La boucle reste celle du runtime ─────────────────────────────────


async def test_calls_written_together_are_one_runtime_turn_in_the_order_written(tmp_path, cli):
    """Codex ne demande le second appel qu'une fois le premier répondu ; il les annonce pourtant dès qu'ils sont
    écrits : le runtime reçoit les deux d'un coup, même le second écrit une demi-seconde après (ADR 0072)."""
    seen: list[str] = []
    be = backend(tmp_path, cli)
    steps = [[say("Je note.", "commentary"), call("note_add", what="pain"), call("note_add", what="lait", lag=0.5)],
             [say("Noté : {results}", "final_answer")]]
    loop, gateway = await loop_through(be, notes(seen), scenario(responses=steps))
    assert seen == ["pain", "lait"]  # exécutés par le gestionnaire, dans l'ordre écrit
    assert [t.outcome for t in gateway.traces] == ["ok", "ok"]  # un tour d'outils, puis la réponse
    assert loop.text == "Noté : note_add=noté pain | note_add=noté lait"
    assert loop.stop == "end" and loop.last.model == "gpt-faux"
    await asyncio.sleep(0.2)
    assert be.status()["sessions"] == 0


async def test_without_announcements_each_call_makes_its_own_turn(tmp_path, cli):
    """Une version de Codex qui n'annoncerait plus ce que le modèle écrit : rien ne se perd, chaque appel fait son
    tour."""
    seen: list[str] = []
    be = backend(tmp_path, cli)
    steps = [[call("note_add", what="pain"), call("note_add", what="lait")], [say("{results}")]]
    loop, gateway = await loop_through(be, notes(seen), scenario(responses=steps, raw=False))
    assert seen == ["pain", "lait"]
    assert [t.outcome for t in gateway.traces] == ["ok", "ok", "ok"]
    assert loop.text == "note_add=noté pain | note_add=noté lait"


async def test_each_turn_reports_the_usage_of_its_own_model_calls(tmp_path, cli):
    seen: list[str] = []
    be = backend(tmp_path, cli)
    steps = [[call("note_add", what="pain")], [say("fini")]]
    loop, gateway = await loop_through(be, notes(seen), scenario(responses=steps))
    first, last = gateway.traces
    assert (first.input_tokens, first.cache_read, first.output_tokens) == (60, 40, 10)
    assert (last.input_tokens, last.cache_read, last.output_tokens) == (160, 40, 10)  # pas le cumul de la session
    assert loop.last.prompt_tokens == 200  # la plus grande entrée d'un seul appel, cache compris


async def test_the_closing_word_reaches_codex_with_the_last_result_written(tmp_path, cli):
    be = backend(tmp_path, cli)
    system = scenario(responses=[[call("note_add", what="pain"), call("note_add", what="lait")], [say("{report}")]])
    req = ask(system=system, tools=(ToolDecl("note_add", "Ajoute.", {"type": "object"}),))
    first = await be.complete(req)
    assert first.stop == "tool_use" and [c.args["what"] for c in first.tool_calls] == ["pain", "lait"]
    assert be.carries(req.extend(Message("assistant", "", tool_calls=first.tool_calls),
                                 *(Message("tool", "ok", tool_call_id=c.id) for c in first.tool_calls)))
    following = req.extend(Message("assistant", "", tool_calls=first.tool_calls),
                           *(Message("tool", f"noté {c.args['what']}", tool_call_id=c.id) for c in first.tool_calls),
                           Message("user", "Réponds maintenant, sans outil."))
    final = await be.complete(following)
    got = report(final.text)["results"]
    assert [r["text"] for r in got] == ["noté pain", "noté lait\n\nRéponds maintenant, sans outil."]
    await be.aclose()


async def test_a_tool_loop_begun_elsewhere_is_not_resumed(tmp_path, cli):
    be = backend(tmp_path, cli)
    asked = ToolCall("c1", "note_add", {"what": "pain"})
    req = LLMRequest(role="reply", call_id="ep-2#0", system_stable=scenario(),
                     messages=(Message("user", "note"), Message("assistant", "", tool_calls=(asked,)),
                               Message("tool", "noté", tool_call_id="c1")))
    with pytest.raises(CodexError, match="ne se reprend pas"):
        await be.complete(req)


# ── Ce que Codex reçoit ──────────────────────────────────────────────


async def test_codex_gets_her_stable_zone_alone_his_extras_cut_and_no_key(tmp_path, cli, monkeypatch):
    for key in codex.FORBIDDEN:
        monkeypatch.setenv(key, "sk-secret")
    be = backend(tmp_path, cli, effort="max")
    system = scenario(responses=[[say("{report}")]])
    tools = (ToolDecl("note_add", "Ajoute.", {"type": "object"}), ToolDecl("clock_now", "L'heure.", {}, deferred=True))
    resp = await be.complete(ask("tu te souviens ?", system=system, system_volatile="--- COURRIER ---\nun mail",
                                 tools=tools, images=(Image("image/png", "QUJD"),),
                                 output_schema=json_object(mood={"type": "string"})))
    got = report(resp.text)
    assert got["argv"][0] == "app-server"
    assert {got["argv"][i + 1] for i, a in enumerate(got["argv"]) if a == "--disable"} >= {
        "shell_tool", "unified_exec", "multi_agent", "apps", "plugins", "browser_use", "computer_use"}
    assert "include_permissions_instructions=false" in got["argv"] and 'web_search="disabled"' in got["argv"]
    assert not set(codex.FORBIDDEN) & set(got["env"])  # rien n'est hérité, aucune clé
    assert got["env"]["CODEX_HOME"] == str((tmp_path / "codex-home").resolve())
    assert got["init"]["capabilities"]["experimentalApi"] is True
    thread = got["thread"]
    assert thread["baseInstructions"] == system  # la zone stable, seule
    assert (thread["ephemeral"], thread["sandbox"], thread["approvalPolicy"], thread["experimentalRawEvents"]) == \
        (True, "read-only", "never", True)
    assert thread["dynamicTools"] == [
        {"name": "note_add", "description": "Ajoute.", "inputSchema": {"type": "object"}, "namespace": "mika"},
        {"name": "clock_now", "description": "L'heure.", "inputSchema": {}, "namespace": "mika_plus",
         "deferLoading": True}]
    turn = got["turn"]
    assert turn["input"][0] == {"type": "image", "url": "data:image/png;base64,QUJD"}  # en données incluses
    text = turn["input"][1]["text"]
    assert text.startswith(CONTEXT_HEADER) and "--- COURRIER ---" in text and text.endswith("tu te souviens ?")
    assert turn["effort"] == "xhigh"  # Codex n'a pas de « max »
    assert turn["outputSchema"]["required"] == ["mood"] and turn["summary"] == "none"


async def test_the_answer_is_what_the_model_marks_as_its_answer(tmp_path, cli):
    be = backend(tmp_path, cli)
    marked = scenario(responses=[[say("Je regarde ce que je sais de lui, une seconde.", "commentary"),
                                  say("Il aime le thé.", "final_answer")]])
    assert (await be.complete(ask(system=marked))).text == "Il aime le thé."
    unmarked = scenario(responses=[[say("Je vérifie."), say("Il aime le thé.")]])
    assert (await be.complete(ask(system=unmarked, call_id="ep-9#1"))).text == "Il aime le thé."  # préambule court
    await be.aclose()


# ── La cage ──────────────────────────────────────────────────────────


def system_binary() -> str:
    found = next((p for p in ("/usr/bin/true", "/bin/true", "/usr/bin/env") if Path(p).is_file()), None)
    if found is None:
        pytest.skip("aucun binaire du système à nommer")
    return found


def test_codex_runs_in_the_cage_on_a_network_apart(tmp_path):
    home = tmp_path / "codex-home"
    home.mkdir()
    box = CageTools("/usr/bin/bwrap", "/usr/bin/pasta", "/usr/bin/ip", "/bin/sh")
    be = CodexBackend(codex_bin=system_binary(), codex_home=str(home), work_dir=tmp_path / "work", tools=box)
    be._prepare_work_dir()
    argv = be.command()
    assert argv[0] == "/usr/bin/pasta"  # le réseau à part : Internet, jamais cette machine ni le réseau local
    cage = argv[argv.index("/usr/bin/bwrap"):]
    assert {"--unshare-all", "--disable-userns", "--die-with-parent"} <= set(cage)
    binds = [(cage[i + 1], cage[i + 2]) for i, a in enumerate(cage) if a == "--bind"]
    assert binds == [(str(home.resolve()), str(home.resolve()))]  # son dossier, rien d'autre en écriture
    assert str(Path.home()) not in {s for s, _ in binds}
    assert ("--chdir", codex.CAGE_WORK) == tuple(cage[cage.index("--chdir"):cage.index("--chdir") + 2])
    inner = cage[cage.index("--", cage.index("--chdir")) + 1:]
    assert inner[1] == "app-server" and "--disable" in inner
    assert be.env()["HOME"] == codex.CAGE_HOME and be.env()["PATH"] == codex.CAGE_PATH


def test_no_cage_no_codex(tmp_path):
    home = tmp_path / "codex-home"
    home.mkdir()
    bare = CodexBackend(codex_bin=system_binary(), codex_home=str(home), work_dir=tmp_path / "w",
                        tools=CageTools(None, "/usr/bin/pasta", "/usr/bin/ip", "/bin/sh"))
    with pytest.raises(CodexError, match="bubblewrap"):
        bare.command()
    offline = CodexBackend(codex_bin=system_binary(), codex_home=str(home), work_dir=tmp_path / "w",
                           tools=CageTools("/usr/bin/bwrap", None, "/usr/bin/ip", "/bin/sh"))
    with pytest.raises(CodexError, match="pasta"):
        offline.command()


def test_a_codex_the_cage_cannot_see_is_refused(tmp_path, cli):
    box = CageTools("/usr/bin/bwrap", "/usr/bin/pasta", "/usr/bin/ip", "/bin/sh")
    be = CodexBackend(codex_bin=cli, codex_home=str(tmp_path), work_dir=tmp_path / "w", tools=box)
    with pytest.raises(CodexError, match="installée dans le système"):
        be.command()
    script = Path("/usr/bin/env")
    if script.is_file():
        assert codex._interpreter(script) is None  # un binaire n'a pas d'interpréteur
    shebang = tmp_path / "lanceur"
    shebang.write_text("#!/usr/bin/env node\n")
    found = codex._interpreter(shebang)  # ``env node`` : node, cherché dans le PATH de la cage
    assert found is not None and found.name.startswith("node")


# ── Le quota, les échecs ─────────────────────────────────────────────


async def test_a_worn_subscription_holds_background_calls_never_the_conversation(tmp_path, cli):
    be = backend(tmp_path, cli)
    soon = int(time.time()) + 3600
    limits = {"primary": {"usedPercent": 42, "windowDurationMins": 300, "resetsAt": soon},
              "secondary": {"usedPercent": 85, "windowDurationMins": 10080, "resetsAt": soon}}
    await be.complete(ask(system=scenario(limits=limits), priority=0))
    assert be.status()["quota"] == {"5 h": 0.42, "7 j": 0.85}
    assert be.holds(1) == "abonnement entamé à 85% (7 j)" and be.holds(0) == ""
    with pytest.raises(CodexQuotaHeld) as held:
        await be.complete(ask(system=scenario(), call_id="ep-3#0", priority=1))
    assert isinstance(held.value, Held)  # rien n'a été tenté : une retenue, pas une panne (ADR 0127)
    again = backend(tmp_path, cli)  # un redémarrage ne l'oublie pas
    assert again.holds(1)
    await be.aclose()


async def test_a_window_already_reset_no_longer_holds(tmp_path, cli):
    be = backend(tmp_path, cli)
    gone = int(time.time()) - 10
    await be.complete(ask(system=scenario(limits={"primary": {"usedPercent": 99, "windowDurationMins": 300,
                                                              "resetsAt": gone}})))
    assert be.holds(1) == ""
    await be.aclose()


@pytest.mark.parametrize(("info", "error", "words"), [
    ("usageLimitExceeded", CodexQuotaReached, "limite d'usage"),
    ("unauthorized", CodexError, "mika codex login"),
    ("contextWindowExceeded", CodexError, "fenêtre du modèle"),
])
async def test_a_failed_turn_says_why(tmp_path, cli, info, error, words):
    be = backend(tmp_path, cli)
    with pytest.raises(error, match=words):
        await be.complete(ask(system=scenario(fail={"message": "refusé", "info": info})))


async def test_codex_without_its_login_says_so(tmp_path, cli):
    be = backend(tmp_path, cli)
    (be.home / "deconnecte").touch()
    with pytest.raises(CodexError, match="pas connecté"):
        await be.complete(ask(system=scenario()))
    gone = CodexBackend(codex_bin=cli, codex_home=str(tmp_path / "nulle-part"), work_dir=tmp_path / "w", caged=False)
    with pytest.raises(CodexError, match="mika codex login"):
        await gone.complete(ask(system=scenario()))


async def test_one_of_codex_s_own_tools_opening_stops_the_session(tmp_path, cli):
    be = backend(tmp_path, cli)
    with pytest.raises(CodexError, match="commandExecution"):
        await be.complete(ask(system=scenario(native="commandExecution", hang=True)))
    await asyncio.sleep(0.1)
    assert be.status()["sessions"] == 0


async def test_cancelling_stops_codex(tmp_path, cli):
    be = backend(tmp_path, cli)
    task = asyncio.create_task(be.complete(ask(system=scenario(hang=True))))
    pid_file = be.home / "pid"
    for _ in range(100):
        if pid_file.exists() and pid_file.read_text():
            break
        await asyncio.sleep(0.05)
    await asyncio.sleep(0.2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    pid = int(pid_file.read_text())
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


# ── Ce qu'il dit de lui, et sa fiche ─────────────────────────────────


async def test_codex_says_its_version_plan_and_models_never_the_address(tmp_path, cli):
    be = backend(tmp_path, cli)
    assert await be.about() == {"version": "0.125.0", "connexion": "chatgpt", "offre": "plus"}
    assert await be.models() == ["gpt-5.5"]  # ceux qu'il cache ne sont pas proposés


def test_a_codex_card_builds_a_caged_backend_of_its_own(tmp_path):
    spec = BackendSpec(kind="codex", model="gpt-5.5", codex_home=str(tmp_path / "h"), effort="high")
    be = build_backend("cx", spec, scope=tmp_path / "data")
    assert isinstance(be, CodexBackend) and be.caged and be.effort == "high" and be.model == "gpt-5.5"
    assert be.work_dir == runtime_dir(tmp_path / "data", "codex") != runtime_dir(tmp_path / "data")
    assert spec.context_tokens == 40_000  # son modèle réfléchit
    assert price_kind(spec) == "codex" and price_usd("gpt-5.5", Usage(1000, 1000), provider="codex") == 0.0
    assert CodexBackend(codex_home="").home == codex.default_home() != Path.home() / ".codex"
