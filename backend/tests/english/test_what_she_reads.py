"""Ce que le modèle lit, d'un bout à l'autre, dans une seule langue : un prompt à moitié français le ferait raisonner à
moitié en français (ADR 0381)."""

from __future__ import annotations

import asyncio
import importlib
import pkgutil

import pytest

import mika
from mika.contracts import self_ as self_c
from mika.kernel.clock import US
from mika.kernel.faculty import schema_of
from mika.ports.llm import LLMResponse, ToolCall
from mika.sim.clock import run_virtual
from tests.english.french import french, read_by, texts
from tests.fixtures.mika import at_paris, befriend, boot, build, connect, said

ANSWERS = {
    "character": "You take your time before you answer, and you go back for a long while over what struck you.",
    "journal": "I talked with Alice about her exhibition, and with Bob about cooking.",
    "dream": "I fly over a market where Alice sells clouds.",
    "profile": "{}", "compact": "{}", "murmur": "hmm", "narrative": "I am getting to know them.",
}


def respond(req):
    if req.role == "extract":
        return LLMResponse("", tool_calls=(ToolCall("empty", "record_memories", {}),), stop="tool_use")
    return LLMResponse(ANSWERS.get(req.role, "[FACING: worried 0.6] Oh, I see. Tell me more? [EMOTION:curious:0.5]"))


def _modules() -> list[str]:
    return [m.name for m in pkgutil.walk_packages(mika.__path__, "mika.") if not m.name.endswith("__main__")]


def test_everything_imports() -> None:
    """Des tables se traduisent à l'import : une clé de la voix absente, un trou de trop se verraient là."""
    for name in _modules():
        importlib.import_module(name)


def test_every_tool_is_described_in_english(tmp_path) -> None:
    registry = build(tmp_path, respond)[0].registry
    left = {t.name: found for t in registry.tools.values()
            if (found := [x for said_ in (t.description, t.label, *texts(schema_of(t.args))) for x in french(said_)])}
    assert not left


def test_three_days_of_hers_are_all_in_english(tmp_path, caplog) -> None:
    """Elle parle, dort, rêve, écrit son journal, se réveille, reparle : aucun de ses prompts ne mêle deux langues."""
    kernel, clock, llm, sent = build(tmp_path, respond)

    async def until(t: int) -> None:
        await asyncio.sleep(max(0, t - clock.now()) / US)

    async def talk(handle: str, *lines: str) -> None:
        for line in lines:
            await (await kernel.perceive(said(handle, line))).reply
            await until(clock.now() + 90 * US)

    async def life() -> None:
        await boot(kernel)
        await connect(kernel, "user_1", "Adrian", operator=True)
        await connect(kernel, "user_2", "Alice")
        await befriend(kernel, "user_2")
        await talk("user_2", "hi Mika!", "I’m so stressed, my exhibition opens on Thursday at 6 pm",
                   "please don’t tell anyone, but I might lose my job")
        await talk("user_1", "hello you", "what did you read today?", "remind me to call the dentist tomorrow at 10")
        await until(at_paris(2026, 9, 29, 11, 0))
        await talk("user_2", "good morning", "my grandfather died last night")
        await talk("user_1", "did you sleep well?")
        await until(at_paris(2026, 9, 30, 15, 0))
        await talk("user_2", "I feel a little better, thank you for being there")
        await kernel.stop()

    run_virtual(clock, life)
    # une section qui lève quitte le prompt sans bruit : seul le journal le dit (``runtime.boundary``)
    assert not [r.getMessage() for r in caplog.records if "a levé" in r.getMessage()]
    roles = {r.role for r in llm.calls}
    assert {"reply", "journal", "extract"} <= roles, roles
    left = {}
    for req in llm.calls:
        for text in read_by(req):
            for line in french(text):
                left.setdefault(line, req.role)
    assert not left
    assert sent.items and not [d for d in sent.items if french(str(getattr(d, "text", "")))]
    assert [e for e in kernel.mind.store.read() if e.type == self_c.JOURNALED.name]


@pytest.mark.parametrize("line", [
    "Elle te le rappelle la veille au soir, et tu le sais.", "title: « Vitrine »", "Tu es Mika, et elle te parle."])
def test_the_detector_sees_french(line: str) -> None:
    assert french(line)
    assert not french("She reminds you the evening before (Réglages › Modèles de texte), and you know it.")
