"""Pinger et scanner par un relais (ADR 0392) : deux outils de la famille ``bastion``, et leur capacité
(``bastion.measure``) ; et ce qu'ils partagent avec les échanges (``exchanges.py``, ADR 0395) : trouver le relais
(``usable_relay``), proposer (``propose_through``), rendre ce qui est revenu (``came_back``).

- **À qui** : un relais ne sert qu'à son propriétaire, reconnu, en tête-à-tête (``rights.relay_here``), à son niveau à
  elle : « La connaît » (elle sait qu'il existe), « Sur ton accord » (une carte par mesure), « Seule ». Une mesure
  n'a pas de « 30 min », ni de commande sensible. Se connecter en SSH à travers lui suit le niveau de la machine visée
  (``tools``), pas le sien.
- **Ce qui se demande** se juge avant de partir (``ports/relays.py`` : des adresses, des noms, un réseau privé) et se
  relit au moment de partir : le relais, son propriétaire, son niveau, l'accord.
- **Ce qui revient** : la mesure est dans la base (le résultat de l'effet n'en porte que le numéro) ; elle la lit par
  son outil, ou plus tard dans sa section (``prompt``), comme un acte sur une machine.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from typing import Any

from pydantic import BaseModel, Field

from mika.contracts import runtime as rt
from mika.contracts.bastion import EXCHANGE, MEASURE, PINNED, PROVENANCE
from mika.kernel.events import Content
from mika.kernel.faculty import REMOTE, ToolResult
from mika.kernel.language import quoted
from mika.kernel.operate import Preview
from mika.kernel.text import fold
from mika.plugins.bastion import BASTION, BUNDLE, OWNER, Request, params_of
from mika.plugins.bastion.cards import NAME_SHOWN, agent_lines, asker_words, granted_by, ports_of, request_of
from mika.plugins.bastion.exchange_words import exchange_lines, mask_of
from mika.plugins.bastion.measures import (
    failed_words,
    measure_lines,
    ports_said,
    relay_name,
    what_said,
    why_words,
)
from mika.plugins.bastion.rights import offered, relay_here, relay_now
from mika.plugins.bastion.tools import (
    ACT_CALLS,
    EPISODES,
    FLOOR,
    WAIT_MARGIN_S,
    Desk,
    desk_of,
    refused,
    settled,
    since_of,
)
from mika.ports.bastion import (
    ALONE,
    ASK,
    CHAT,
    FAILED,
    GONE,
    HER,
    LEVEL_RANK,
    NOT_ALLOWED,
    PRO,
    RELAY_AWAY,
    BastionError,
    agent_origin,
)
from mika.ports.preprocess import cite, inert
from mika.ports.relays import (
    MEASURE_S,
    PING,
    PING_HOSTS_MAX,
    PINGS,
    PINGS_MAX,
    SCAN,
    SCAN_TARGETS_MAX,
    MeasureDraft,
    Relay,
    ping_targets,
    scan_ports,
    scan_targets,
)
from mika.vocab.episodes import PRO as PRO_MODE
from mika.vocab.episodes import lent_point, waits_for_card
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity
from mika.vocab.rights import closeness_of, rights_of

#: ce qu'on attend de plus qu'une mesure pour qu'elle revienne
WAIT_S = MEASURE_S + WAIT_MARGIN_S


# ── la carte, et ce qui part ────────────────────────────────────────────────


def relay_of_args(store: Any, args: Mapping[str, Any]) -> Relay | None:
    """Le relais qu'une demande nomme, s'il est encore à son propriétaire."""
    relay = store.relay(rt.arg_int(args, "relay")) if store is not None else None
    return relay if relay is not None and relay.owner == str(args.get("owner") or "") else None


def draft_of(args: Mapping[str, Any], *, by: str, grant: str) -> MeasureDraft:
    """La mesure telle que la demande la dit, jugée de nouveau (``BastionError`` : elle ne tient plus dans les bornes)."""
    kind = PING if args.get("op") == PING else SCAN
    hosts = [str(h) for h in args.get("hosts") or ()]
    return MeasureDraft(
        relay=rt.arg_int(args, "relay"), kind=kind, who=HER, person=str(args.get("person") or ""), granted_by=by,
        grant=grant, targets=ping_targets(hosts) if kind == PING else scan_targets(hosts),
        ports=scan_ports(",".join(str(p) for p in args.get("ports") or ())) if kind == SCAN else (),
        count=max(1, min(PINGS_MAX, rt.arg_int(args, "count") or PINGS)))


def preview_measure(args: Mapping[str, Any], ports: Mapping[str, Any]) -> Preview:
    """Exactement ce qui partirait : par quel relais, vers quoi, sur quels ports."""
    store, _hands, frame = ports_of(ports)
    relay = relay_of_args(store, args)
    lines = [phrase("bastion.relays.cards.what", relay=relay_name(store, rt.arg_int(args, "relay")),
                    what=what_said(dict(args)))]
    if args.get("op") == SCAN:
        lines.append(phrase("bastion.relays.cards.ports", ports=ports_said(dict(args))))
    lines += agent_lines(args)
    return Preview("\n".join(lines), rt.call_digest(args, PINNED[MEASURE]), blocked_through(relay, args, frame))


def blocked_through(relay: Relay | None, args: Mapping[str, Any], frame: Any) -> str:
    """Ce qui empêcherait la demande de partir par ce relais, en mots ; vide : rien."""
    if relay is None:
        return phrase("bastion.relays.gone")
    if LEVEL_RANK.get(relay.level, 0) < LEVEL_RANK[ASK]:
        return phrase("bastion.relays.not_allowed")
    if rt.arg_int(args, rt.EXPIRES) and frame is not None and frame.now > rt.arg_int(args, rt.EXPIRES):
        return phrase("bastion.refused.expiree")
    return ""


def granted_through(args: Mapping[str, Any], relay: Relay, frame: Any) -> tuple[str, str] | None:
    """(Ce qui l'accorde, qui) au moment de partir ; ``None`` : son niveau sur ce relais ne le permet plus."""
    state = frame.state(OWNER)
    how, by = granted_by(state, frame, args, request_of(state, args))
    level = relay_now(rights_of(frame.env), relay, str(args.get("person") or ""), frame,
                      close=closeness_of(frame.env, frame))
    allowed = LEVEL_RANK.get(level, 0) >= LEVEL_RANK[ASK] if how else level == ALONE
    return (how, by) if allowed else None


@BASTION.capability("measure", description=phrase("bastion.relays.cards.capability"), preview=preview_measure,
                    slots=REMOTE)
async def measure(args: Mapping[str, Any], context: str, ports: Mapping[str, Any]) -> tuple[bool, str]:
    """Une mesure, relue au moment de partir : le relais, son niveau, l'accord. Rend son numéro (``mesure=<n>``), ou le
    code d'un refus — jamais ce qu'elle a trouvé."""
    store, _hands, frame = ports_of(ports)
    relays = ports.get("bastion_relays")
    if store is None or frame is None or relays is None:
        return False, FAILED
    relay = relay_of_args(store, args)
    if relay is None:
        return False, GONE
    grant = granted_through(args, relay, frame)
    if grant is None:
        return False, NOT_ALLOWED
    try:
        done = await relays.measure(draft_of(args, by=grant[1], grant=grant[0]))
    except BastionError:  # le relais vient de partir
        return False, GONE
    if done.refused and not done.seen:
        return False, f"{done.refused} mesure={done.id}"
    return True, f"mesure={done.id}"


# ── ses outils ──────────────────────────────────────────────────────────────


def _find_relay(desk: Desk, wanted: str) -> tuple[Relay, str] | ToolResult:
    """Le relais qu'elle nomme (sa clé, son nom, un morceau de son nom ; rien : le seul), et son niveau dessus."""
    seen = []
    for r in desk.store.relays(owner=desk.person):
        got = relay_here(desk.rights, r, desk.frame.audience, desk.kind, close=desk.close)
        if got is not None:
            seen.append((r, got.level))
    if not seen:
        return refused(phrase("bastion.relays.none"))
    key, folded = wanted.strip().lower(), fold(wanted.strip())
    found = seen if not key else [x for x in seen if x[0].key == key] \
        or [x for x in seen if fold(x[0].name) == folded] or [x for x in seen if folded and folded in fold(x[0].name)]
    if len(found) == 1:
        return found[0]
    if not found:
        return refused(phrase("bastion.relays.unknown", name=inert(wanted, NAME_SHOWN)))
    return refused(phrase("bastion.relays.ambiguous", names=", ".join(
        f"{quoted(inert(r.name, NAME_SHOWN))} ({r.key})" for r, _ in found[:8])))


async def propose_through(desk: Desk, relay: Relay, capability: str, call: Mapping[str, Any], *, approval: bool,
                          title: Callable[[str], str], preview: Callable[..., Preview]) -> ToolResult:
    """Proposer ce qui passe par ce relais (``call`` : ce qui est propre à sa capacité), sur une carte s'il le faut, et
    attendre ce qu'il donne quand elle le peut. ``title`` : le titre de la carte, d'après qui la demande."""
    ctx, frame = desk.ctx, desk.frame
    name = inert(relay.name, NAME_SHOWN)
    ep = frame.episode
    pro = ep is not None and ep.attrs.get("mode") == PRO_MODE
    agent = lent_point(ep.id if ep is not None else None)  # un agent à qui l'outil est prêté (ADR 0394)
    payload: dict[str, Any] = {
        **call, "relay": relay.id, "owner": relay.owner, "person": desk.person, "target": desk.target,
        "origin": agent_origin(agent) if agent else PRO if pro else CHAT,
        "request": f"{ctx.episode_id}:{ctx.call_key or ctx.call_id}"}
    if approval:
        payload |= {"approval": "conversation", rt.DECIDER: desk.target, rt.EXPIRES: frame.now + params_of(frame).ask_us}
    shown = preview(payload, ctx.ports)
    if shown.blocked:
        return refused(phrase("bastion.tools.blocked", why=inert(shown.blocked, 200)))
    payload["_apercu"] = shown.digest
    commit = await ctx.propose(rt.EFFECT_PROPOSED.draft(
        capability=capability, owner=OWNER, args_json=json.dumps(payload, ensure_ascii=False, sort_keys=True),
        summary=Content.of(title(asker_words(agent))[:400], level=int(Sensitivity.PERSONAL)),
        approval=approval, context=f"bastion-relais:{relay.id}", about=(desk.target,)))
    proposal = commit.seqs[-1]
    if not approval:
        done = await ctx.until(lambda f: settled(f, proposal), WAIT_S)
        return came_back(desk, (done or ctx.mind.frame()).state(OWNER).requests.get(proposal), relay)
    if waits_for_card(ep):  # la personne regarde le travail : elle attend la carte (ADR 0165, 0394)
        wait = (payload[rt.EXPIRES] - frame.now) / 1_000_000 + rt.EXPIRY_GRACE_S + WAIT_S
        done = await ctx.until(lambda f: settled(f, proposal), wait)
        if done is not None:
            return came_back(desk, done.state(OWNER).requests.get(proposal), relay)
    if agent:
        return ToolResult(content=phrase("bastion.relays.agent_asked", relay=name,
                                         who=phrase("bastion.tools.act.agent_by_you")), proof=True)
    return ToolResult(content=phrase("bastion.relays.asked", relay=name, who=phrase("bastion.tools.act.by_you")),
                      proof=True)


def usable_relay(desk: Desk, wanted: str) -> tuple[Relay, str] | ToolResult:
    """Le relais qu'elle nomme, s'il est branché et que son niveau lui permet de s'en servir."""
    got = _find_relay(desk, wanted)
    if isinstance(got, ToolResult):
        return got
    relay, level = got
    name = inert(relay.name, NAME_SHOWN)
    if level not in (ASK, ALONE):
        return refused(phrase("bastion.relays.knows_only", relay=name))
    if not since_of(desk)(relay.id):
        return refused(phrase("bastion.relays.failed", relay=name, why=why_words(RELAY_AWAY)))
    return relay, level


async def _propose_measure(desk: Desk, wanted: str, op: str, hosts: list[str], *, ports: str = "",
                           count: int = PINGS) -> ToolResult:
    """Juger la mesure, puis la proposer."""
    got = usable_relay(desk, wanted)
    if isinstance(got, ToolResult):
        return got
    relay, level = got
    try:
        # rien de nommé : les réseaux où le relais se trouve
        targets = ping_targets(hosts) if op == PING else scan_targets(hosts or list(relay.networks))
        listed = scan_ports(ports) if op == SCAN else ()
    except BastionError as exc:
        return refused(phrase("bastion.tools.blocked", why=inert(str(exc), 200)))
    name = inert(relay.name, NAME_SHOWN)
    return await propose_through(
        desk, relay, MEASURE, {"op": op, "hosts": list(targets), "ports": list(listed),
                               "count": int(count) if op == PING else 0},
        approval=level != ALONE, preview=preview_measure,
        title=lambda who: phrase("bastion.relays.cards.title_ping", relay=name, who=who) if op == PING
        else phrase("bastion.relays.cards.title_scan", relay=name, who=who))


def came_back(desk: Desk, req: Request | None, relay: Relay) -> ToolResult:
    """Ce qu'est devenu ce qui est passé par un relais, attendu dans la boucle : ce qui est revenu, ou pourquoi rien."""
    name = inert(relay.name, NAME_SHOWN)
    if req is None or req.status not in rt.FINAL:
        ep = desk.frame.episode
        said = phrase("bastion.relays.agent_running", relay=name) if ep is not None and lent_point(ep.id) \
            else phrase("bastion.relays.still_running", relay=name)
        return ToolResult(content=said, proof=True)
    told = (f"{PROVENANCE}{req.proposal}",)
    found = desk.store.measure(req.measure) if req.measure else None
    limit = params_of(desk.frame).shown_chars
    if req.status == rt.ANSWERED and found is not None:
        if req.capability == EXCHANGE:
            lines = exchange_lines(found, limit, mask_of(desk.ctx.ports, desk.person))
            content = phrase("bastion.relays.exchange.done", relay=name) + "\n" + cite("\n".join(lines), limit * 2)
        else:
            content = "\n".join([phrase("bastion.relays.done", relay=name), *measure_lines(found, limit)])
        return ToolResult(content=content, proof=True, floor=FLOOR, provenance=told)
    if req.status == rt.EXPIRED:
        why = phrase("bastion.relays.expired", relay=name)
    elif req.status == rt.REFUSED:
        why = phrase("bastion.relays.refused", relay=name)
    else:
        why = failed_words(name, req, found)
    return ToolResult(ok=False, content=why, provenance=told)


class PingArgs(BaseModel):
    hosts: list[str] = Field(min_length=1, max_length=PING_HOSTS_MAX, description=phrase("bastion.relays.args.hosts"))
    relay: str = Field(default="", max_length=200, description=phrase("bastion.relays.args.relay"))
    count: int = Field(default=PINGS, ge=1, le=PINGS_MAX, description=phrase("bastion.relays.args.count"))


@BASTION.tool("relay_ping", acts=True, description=phrase("bastion.relays.ping.description"),
              label=phrase("bastion.relays.ping.label"), args=PingArgs, bundle=BUNDLE, episodes=EPISODES,
              max_calls_per_episode=ACT_CALLS, owner_only=True, owned=offered, outside=True, needs="bastion")
async def relay_ping(args: PingArgs, ctx: Any) -> Any:
    desk = desk_of(ctx)
    if isinstance(desk, ToolResult):
        return desk
    return await _propose_measure(desk, args.relay, PING, args.hosts, count=args.count)


class ScanArgs(BaseModel):
    targets: list[str] = Field(default_factory=list, max_length=SCAN_TARGETS_MAX,
                               description=phrase("bastion.relays.args.targets"))
    ports: str = Field(default="", max_length=400, description=phrase("bastion.relays.args.ports"))
    relay: str = Field(default="", max_length=200, description=phrase("bastion.relays.args.relay"))


@BASTION.tool("relay_scan", acts=True, description=phrase("bastion.relays.scan.description"),
              label=phrase("bastion.relays.scan.label"), args=ScanArgs, bundle=BUNDLE, episodes=EPISODES,
              max_calls_per_episode=ACT_CALLS, owner_only=True, owned=offered, outside=True, needs="bastion")
async def relay_scan(args: ScanArgs, ctx: Any) -> Any:
    desk = desk_of(ctx)
    if isinstance(desk, ToolResult):
        return desk
    return await _propose_measure(desk, args.relay, SCAN, args.targets, ports=args.ports)


__all__ = ["blocked_through", "came_back", "draft_of", "granted_through", "measure", "preview_measure",
           "propose_through", "relay_of_args", "relay_ping", "relay_scan", "usable_relay"]
