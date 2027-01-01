"""Une lecture facultative avant la rédaction, sans outils ni texte libre réinjecté."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from typing import Any

from mika.kernel.prompt import ChatPrompt, ComposeTrace, Focus
from mika.ports.llm import DEADLINE_AT, LLMGateway, LLMRequest, Message, json_object
from mika.runtime.tools import release
from mika.vocab.episodes import Role

MAX_TOKENS = 96
SCHEMA = json_object(focus={"type": "array", "items": {"type": "integer"}})


def choices(text: str, count: int) -> list[int] | None:
    """Liste vide = choix du fil seul. Une sortie ambiguë laisse le prompt intact."""
    try:
        pairs = json.loads(text, object_pairs_hook=lambda pairs: tuple(pairs))
    except (ValueError, RecursionError):
        return None
    if not isinstance(pairs, tuple) or len(pairs) != 1 or pairs[0][0] != "focus":
        return None
    ids = pairs[0][1]
    if (not isinstance(ids, list) or len(ids) > 2
            or any(type(i) is not int or not 1 <= i <= count for i in ids) or len(set(ids)) != len(ids)):
        return None
    return ids


def mark(prompt: ChatPrompt, trace: ComposeTrace, plan: Focus, ids: list[int]) -> tuple[ChatPrompt, ComposeTrace]:
    """Les repères portent sur les corps rendus. Même libellé dans deux sections, deux positions distinctes."""
    lines = {plan.options[i - 1] for i in ids}
    key, alone = plan.alone
    offsets = dict(prompt.offsets)
    previous = dict(prompt.bodies)
    bodies = previous.copy()
    extra = {}
    for section, row in lines or {(key, 1)}:
        parts = bodies[section].split("\n")
        parts[row - 1] = (plan.marker if lines else alone) + parts[row - 1]
        bodies[section] = "\n".join(parts)
    text = prompt.system_volatile
    shift = 0
    for section, start in prompt.offsets:
        offsets[section] = start + shift
        old, new = previous[section], bodies[section]
        if old != new:
            pos = offsets[section]
            text = text[:pos] + new + text[pos + len(old):]
            extra[section] = len(new) - len(old)
            shift += extra[section]
    sizes = tuple((k, size + extra.get(k, 0)) for k, size in trace.sizes)
    return (replace(prompt, system_volatile=text, bodies=tuple(bodies.items()), offsets=tuple(offsets.items())),
            replace(trace, sizes=sizes, chars=trace.chars + shift))


async def highlight(gateway: LLMGateway, request: LLMRequest, prompt: ChatPrompt, trace: ComposeTrace,
                    plan: Focus, limit: int, seen: dict[str, Any]) -> tuple[ChatPrompt, ComposeTrace] | None:
    """Même voix et même échéance. L'appel ne peut ni agir ni faire perdre une pièce du contexte."""
    log: dict[str, Any] = {"options": len(plan.options), "status": "unavailable"}
    seen["focus"] = log
    space = limit - trace.reserved - trace.chars
    persona = request.persona
    system = ((persona.text + "\n\n") if persona else "") + plan.system
    budget = getattr(gateway, "budget", None)
    capacity = budget(Role.FOCUS, MAX_TOKENS).max_chars if budget else limit
    if (space < max(len(plan.marker) * 2, len(plan.alone[1]))
            or len(system) + len(plan.question) + 512 > capacity):
        log["status"] = "budget"
        return None
    now = asyncio.get_running_loop().time()
    deadline = request.meta.get(DEADLINE_AT)
    left = deadline - now if deadline is not None else request.deadline_s
    seconds = min(plan.seconds, left / 4) if left is not None else plan.seconds
    if seconds < 1:
        log["status"] = "timeout"
        return None
    read = LLMRequest(role=Role.FOCUS, call_id=request.call_id + "-focus", persona=persona, system_stable=system,
                      messages=(Message("user", plan.question),), tool_choice="none", output_schema=SCHEMA,
                      lane=request.lane, priority=request.priority, max_tokens=MAX_TOKENS, deadline_s=seconds,
                      meta={**request.meta, "phase": "focus", DEADLINE_AT: now + seconds})
    try:
        async with asyncio.timeout(seconds):
            response = await gateway.call(read)
    except TimeoutError:
        log["status"] = "timeout"
        return None
    finally:
        release(gateway, read.call_id)
    ids = choices(response.text, len(plan.options)) if response.stop == "end" and not response.tool_calls else None
    if ids is None:
        log["status"] = "invalid"
        return None
    result = mark(prompt, trace, plan, ids)
    log.update(status="selected" if ids else "present", selected=[plan.options[i - 1] for i in ids])
    return result
