"""Interroger un appareil par un relais (ADR 0395) : deux outils de la famille ``bastion`` — une requête HTTP ou HTTPS, un
dialogue en telnet, en TCP ou en TLS — et leur capacité (``bastion.exchange``).

- **À qui, à quel niveau** : comme un ping (``relays.py``) — le relais de la personne en face, son niveau à elle dessus.
  « Sur ton accord » : une carte par échange, sans « 30 min ». « Seule » : elle lit seule (une adresse, sans en-tête ni
  corps ni identifiant ; une connexion où elle ne fait qu'écouter) sur ce réseau ; ce qui envoie quelque chose, ou part
  vers Internet, prend quand même une carte (``ports/exchanges.py::alone_may``).
- **Un secret** ne s'écrit que par sa référence au coffre, sur une carte qui dit vers où il part, et si c'est en clair.
- **Ce qui se demande** se juge ici, et de nouveau au moment de partir ; **ce qui revient** est dans la base, rangé comme
  une mesure : le résultat de l'effet n'en porte que le numéro.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, Field

from mika.contracts import runtime as rt
from mika.contracts.bastion import EXCHANGE, MASK, PINNED, references
from mika.kernel.faculty import REMOTE, ToolResult
from mika.kernel.operate import Preview
from mika.plugins.bastion import BASTION, BUNDLE
from mika.plugins.bastion.cards import NAME_SHOWN, agent_lines, ports_of
from mika.plugins.bastion.exchange_words import card_lines
from mika.plugins.bastion.measures import relay_name
from mika.plugins.bastion.relays import (
    blocked_through,
    granted_through,
    propose_through,
    relay_of_args,
    usable_relay,
)
from mika.plugins.bastion.rights import offered
from mika.plugins.bastion.tools import ACT_CALLS, EPISODES, Desk, cut_marks, desk_of, references_for, refused
from mika.ports.bastion import ALONE, FAILED, GONE, NOT_ALLOWED, BastionError
from mika.ports.exchanges import (
    BASIC,
    BODY_MAX,
    HEADERS_MAX,
    HTTP,
    LISTEN_MAX_S,
    LISTEN_S,
    STEP_MAX,
    STEPS_MAX,
    TELNET,
    URL_MAX,
    Ask,
    ExchangeOrder,
    Step,
    alone_may,
    ask_json,
    ask_of,
    holders,
    http_ask,
    others,
    talk_ask,
)
from mika.ports.preprocess import inert
from mika.vocab.phrasebook import phrase

# ── la carte, et ce qui part ────────────────────────────────────────────────


def _refs(args: Mapping[str, Any]) -> tuple[tuple[str, int], ...]:
    return tuple((str(r[0]), int(r[1])) for r in args.get("refs") or () if isinstance(r, (list, tuple)) and len(r) == 2)


def preview_exchange(args: Mapping[str, Any], ports: Mapping[str, Any]) -> Preview:
    """Exactement ce qui partirait : par quel relais, vers où, avec quoi."""
    store, _hands, frame = ports_of(ports)
    relay = relay_of_args(store, args)
    blocked = blocked_through(relay, args, frame)
    lines = [phrase("bastion.cards.by_relay", relay=relay_name(store, rt.arg_int(args, "relay")))]
    try:
        lines += card_lines(ask_of(args.get("ask")), tuple(key for key, _ in _refs(args)))
    except BastionError as exc:
        blocked = blocked or str(exc)
    lines += agent_lines(args)
    return Preview("\n".join(lines), rt.call_digest(args, PINNED[EXCHANGE]), blocked)


@BASTION.capability("exchange", description=phrase("bastion.relays.cards.exchange_capability"),
                    preview=preview_exchange, slots=REMOTE)
async def exchange(args: Mapping[str, Any], context: str, ports: Mapping[str, Any]) -> tuple[bool, str]:
    """Un échange, relu au moment de partir : le relais, son niveau, l'accord, ce qui est demandé. Rend son numéro
    (``mesure=<n>``), ou le code d'un refus — jamais ce qui a été répondu."""
    store, _hands, frame = ports_of(ports)
    exchanges = ports.get("bastion_exchanges")
    if store is None or frame is None or exchanges is None:
        return False, FAILED
    relay = relay_of_args(store, args)
    if relay is None:
        return False, GONE
    grant = granted_through(args, relay, frame)
    if grant is None:
        return False, NOT_ALLOWED
    try:
        done = await exchanges.exchange(frame, ExchangeOrder(
            relay=relay.id, ask=ask_of(args.get("ask")), person=str(args.get("person") or ""), refs=_refs(args),
            granted_by=grant[1], grant=grant[0], approved=bool(grant[0])))
    except BastionError:  # le relais vient de partir, ou la demande ne tient plus
        return False, GONE
    return (False, f"{done.refused} mesure={done.id}") if done.refused else (True, f"mesure={done.id}")


# ── ses outils ──────────────────────────────────────────────────────────────


async def _propose(desk: Desk, wanted: str, ask: Ask) -> ToolResult:
    """Juger l'échange, puis le proposer : une carte, sauf ce qu'elle lit seule."""
    got = usable_relay(desk, wanted)
    if isinstance(got, ToolResult):
        return got
    relay, level = got
    texts = (*holders(ask), *others(ask))
    if any(MASK in text for text in texts):
        return refused(phrase("bastion.relays.exchange.masked_text"))
    marks = cut_marks()
    if any(marks.search(text) for text in texts):
        return refused(phrase("bastion.tools.act.cut_text"))
    if references("\n".join(others(ask))):
        return refused(phrase("bastion.relays.exchange.reference_place"))
    pairs = references_for(desk, relay.owner, "\n".join(holders(ask)))
    if isinstance(pairs, ToolResult):
        return pairs
    name = inert(relay.name, NAME_SHOWN)
    return await propose_through(
        desk, relay, EXCHANGE, {"op": ask.kind, "ask": ask_json(ask), "refs": pairs[0]},
        approval=level != ALONE or bool(pairs[0]) or not alone_may(ask), preview=preview_exchange,
        title=lambda who: phrase("bastion.relays.cards.title_http", relay=name, who=who) if ask.kind == HTTP
        else phrase("bastion.relays.cards.title_talk", relay=name, who=who))


def _blocked(exc: BastionError) -> ToolResult:
    return refused(phrase("bastion.tools.blocked", why=inert(str(exc), 200)))


class HttpArgs(BaseModel):
    url: str = Field(min_length=1, max_length=URL_MAX, description=phrase("bastion.relays.args.url"))
    method: Literal["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"] = "GET"
    headers: dict[str, str] = Field(default_factory=dict, max_length=HEADERS_MAX,
                                    description=phrase("bastion.relays.args.headers"))
    body: str = Field(default="", max_length=BODY_MAX, description=phrase("bastion.relays.args.body"))
    user: str = Field(default="", max_length=200, description=phrase("bastion.relays.args.user"))
    password: str = Field(default="", max_length=1_000, description=phrase("bastion.relays.args.password"))
    auth: Literal["basic", "digest"] = Field(default=BASIC, description=phrase("bastion.relays.args.auth"))
    certificate: str = Field(default="", max_length=120, description=phrase("bastion.relays.args.certificate"))
    source: bool = Field(default=False, description=phrase("bastion.relays.args.source"))
    relay: str = Field(default="", max_length=200, description=phrase("bastion.relays.args.relay"))


@BASTION.tool("relay_http", acts=True, description=phrase("bastion.relays.http.description"),
              label=phrase("bastion.relays.http.label"), args=HttpArgs, bundle=BUNDLE, episodes=EPISODES,
              max_calls_per_episode=ACT_CALLS, owner_only=True, owned=offered, outside=True, needs="bastion")
async def relay_http(args: HttpArgs, ctx: Any) -> Any:
    desk = desk_of(ctx)
    if isinstance(desk, ToolResult):
        return desk
    try:
        ask = http_ask(args.url, args.method, args.headers, args.body, args.user, args.password, args.auth,
                       args.certificate, args.source)
    except BastionError as exc:
        return _blocked(exc)
    return await _propose(desk, args.relay, ask)


class StepArgs(BaseModel):
    wait: str = Field(default="", max_length=STEP_MAX, description=phrase("bastion.relays.args.wait"))
    send: str = Field(default="", max_length=STEP_MAX, description=phrase("bastion.relays.args.send"))
    raw: bool = Field(default=False, description=phrase("bastion.relays.args.raw"))
    hexa: bool = Field(default=False, description=phrase("bastion.relays.args.hexa"))


class TalkArgs(BaseModel):
    host: str = Field(min_length=1, max_length=253, description=phrase("bastion.relays.args.host"))
    port: int = Field(default=0, ge=0, le=65535, description=phrase("bastion.relays.args.port"))
    protocol: Literal["telnet", "tcp", "tls"] = Field(default=TELNET, description=phrase("bastion.relays.args.protocol"))
    steps: list[StepArgs] = Field(default_factory=list, max_length=STEPS_MAX,
                                  description=phrase("bastion.relays.args.steps"))
    listen: int = Field(default=LISTEN_S, ge=1, le=LISTEN_MAX_S, description=phrase("bastion.relays.args.listen"))
    certificate: str = Field(default="", max_length=120, description=phrase("bastion.relays.args.certificate"))
    relay: str = Field(default="", max_length=200, description=phrase("bastion.relays.args.relay"))


@BASTION.tool("relay_talk", acts=True, description=phrase("bastion.relays.talk.description"),
              label=phrase("bastion.relays.talk.label"), args=TalkArgs, bundle=BUNDLE, episodes=EPISODES,
              max_calls_per_episode=ACT_CALLS, owner_only=True, owned=offered, outside=True, needs="bastion")
async def relay_talk(args: TalkArgs, ctx: Any) -> Any:
    desk = desk_of(ctx)
    if isinstance(desk, ToolResult):
        return desk
    try:
        ask = talk_ask(args.host, args.port, args.protocol,
                       [Step(s.wait, s.send, s.raw, s.hexa) for s in args.steps], args.listen, args.certificate)
    except BastionError as exc:
        return _blocked(exc)
    return await _propose(desk, args.relay, ask)


__all__ = ["exchange", "preview_exchange", "relay_http", "relay_talk"]
