"""Ses outils du terminal (ADR 0343) : dans le fil d'une machine, lire l'écran de la personne et taper dans son shell.

- **Où** : seulement en réponse à un message écrit dans le panneau d'un terminal, dans un fil de travail du mode pro
  lié à une machine, en privé (``presence.in_machine_strand``, la condition ``ToolSpec.here`` de chacun) ; chaque
  appel relit la présence (``presence.presence``) : la session de ce terminal, tenue par la personne, pas coupée.
- **Lire** (``terminal_read``) : l'écran par le registre (``OpenSessions.screen``), remasqué pour le modèle
  (``tools.masker_of``), cité comme ce qui vient d'une machine (``outside``). Un compte « réservé aux personnes » se
  lit ; un programme plein écran, non.
- **Taper** (``terminal_type``) : une ligne, à une invite libre, dans le shell de la personne (``hands`` passe par
  ``OpenSessions.type``, jamais par un canal à elle). C'est ``bastion.run`` (ou ``bastion.sensitive``) avec
  ``op: "taper"`` : la carte, l'échéance, « Couper Mika » et ce qu'elle en garde restent ceux d'un acte. La carte va
  à la personne dont c'est le shell ; « Tout accepter » de la session (``Held.trust``) s'en passe, jamais pour une
  commande sensible, ni pour une ligne qui rappelle l'historique du shell (``presence.typed_sensitive``). Ni
  ``⟦masqué⟧``, ni référence au coffre (« passe par ``server_run``, sur ton canal »), ni un secret en clair (ce que le
  masque de la machine cacherait), ni un caractère de contrôle ou de format, ni un compte réservé aux personnes. La boucle attend ce qu'elle devient (ADR 0165), puis rend ce que l'écran
  a montré.
"""

from __future__ import annotations

import json
import unicodedata
from typing import Any

from pydantic import BaseModel, Field

from mika.contracts import runtime as rt
from mika.contracts.bastion import OP_TYPE, RUN, SENSITIVE, references
from mika.kernel.clock import US
from mika.kernel.events import Content
from mika.kernel.faculty import ToolResult
from mika.plugins.bastion import BASTION, BUNDLE, OWNER, params_of
from mika.plugins.bastion.cards import preview_act, title_of
from mika.plugins.bastion.presence import in_machine_strand, presence, typed_sensitive
from mika.plugins.bastion.rights import offered
from mika.plugins.bastion.tools import (
    EPISODES,
    FLOOR,
    WAIT_MARGIN_S,
    Act,
    bounded,
    came_back,
    desk_of,
    machine_name,
    masker_of,
    refused,
    settled,
    unsendable,
)
from mika.ports.bastion import COMMAND_MAX, ON_SESSION, SCREEN_LINES_MAX, TYPE_WAIT_S, USER_MAX
from mika.ports.preprocess import inert, visible
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity

#: ses appels par épisode : lire l'écran ; taper
READ_CALLS, TYPE_CALLS = 6, 8
#: ce qu'elle lit de l'écran, par défaut
LINES_SHOWN = 60
#: ce qui ne se tape pas dans une ligne : un caractère de contrôle (une tabulation, un retour, un échappement), un
#: caractère de format (invisible sur la carte : une espace sans largeur, un renversement de sens), un séparateur de
#: ligne ou de paragraphe
UNTYPABLE = frozenset({"Cc", "Cf", "Zl", "Zp"})


def _where(ctx: Any) -> Any:
    """Sa présence dans le fil où elle répond, ou pourquoi rien : pas un fil de machine, pas de terminal ouvert,
    coupée."""
    desk = desk_of(ctx)
    if isinstance(desk, ToolResult):
        return desk
    got = presence(ctx.frame, ctx.ports)
    if got is None:
        return refused(phrase("bastion.terminal.no_strand"))
    if not got.terminal:
        return refused(phrase("bastion.terminal.elsewhere", machine=machine_name(got.machine)))
    if got.held is None and got.cut is not None:
        return refused(phrase("bastion.terminal.cut", machine=machine_name(got.machine)))
    if got.held is None:
        return refused(phrase("bastion.terminal.not_open", machine=machine_name(got.machine)))
    return desk, got


# ── lire son écran ─────────────────────────────────────────────────────────


class TerminalReadArgs(BaseModel):
    lines: int = Field(default=LINES_SHOWN, ge=1, le=SCREEN_LINES_MAX,
                       description=phrase("bastion.terminal.args.lines"))


@BASTION.tool("terminal_read", description=phrase("bastion.terminal.read.description"),
              label=phrase("bastion.terminal.read.label"), args=TerminalReadArgs, bundle=BUNDLE, episodes=EPISODES,
              max_calls_per_episode=READ_CALLS, owner_only=True, owned=offered, outside=True, needs="bastion",
              here=in_machine_strand)
async def terminal_read(args: TerminalReadArgs, ctx: Any) -> Any:
    where = _where(ctx)
    if isinstance(where, ToolResult):
        return where
    desk, got = where
    m = got.machine
    screen = desk.sessions.screen(got.held.session, args.lines) if desk.sessions is not None else None
    if screen is None:
        return refused(phrase("bastion.terminal.not_open", machine=machine_name(m)))
    if screen.alt:
        return refused(phrase("bastion.terminal.read.alt", machine=machine_name(m)))
    mask = masker_of(desk.hands, m, (got.person,))
    text = bounded(mask(screen.text), params_of(desk.frame).shown_chars)
    head = phrase("bastion.terminal.read.head", machine=machine_name(m), user=inert(got.held.user, USER_MAX),
                  lines=screen.lines)
    body = visible(text) if text.strip() else phrase("bastion.terminal.read.empty")
    return ToolResult(content=head + "\n" + body, floor=FLOOR)


# ── taper dans son shell ───────────────────────────────────────────────────


class TerminalTypeArgs(BaseModel):
    command: str = Field(min_length=1, max_length=COMMAND_MAX, description=phrase("bastion.terminal.args.command"))
    timeout_s: int = Field(default=0, ge=0, le=6 * 3600, description=phrase("bastion.terminal.args.timeout"))


def untypable(command: str) -> bool:
    """Ce qui ne se tape pas comme une ligne : vide, ou un caractère de contrôle ou de format, un saut de ligne."""
    return not command.strip() or any(unicodedata.category(ch) in UNTYPABLE for ch in command)


@BASTION.tool("terminal_type", acts=True, description=phrase("bastion.terminal.type.description"),
              label=phrase("bastion.terminal.type.label"), args=TerminalTypeArgs, bundle=BUNDLE, episodes=EPISODES,
              max_calls_per_episode=TYPE_CALLS, owner_only=True, owned=offered, outside=True, needs="bastion",
              here=in_machine_strand)
async def terminal_type(args: TerminalTypeArgs, ctx: Any) -> Any:
    where = _where(ctx)
    if isinstance(where, ToolResult):
        return where
    desk, got = where
    frame, m, held = desk.frame, got.machine, got.held
    if not got.types:
        return refused(phrase("bastion.terminal.type.people_only"))
    if desk.hands is None:
        return refused(phrase("bastion.tools.no_hands"))
    command = args.command
    if untypable(command):
        return refused(phrase("bastion.terminal.type.one_line"))
    act = Act(OP_TYPE, account=got.account.user, command=command, session=held.session, timeout_s=args.timeout_s)
    stop = unsendable(act)
    if stop is not None:
        return stop
    if references(command):
        return refused(phrase("bastion.terminal.type.vault"))
    if masker_of(desk.hands, m, (got.person,))(command) != command:  # il s'écrirait en clair, écran et historique
        return refused(phrase("bastion.terminal.type.secret"))
    hits = typed_sensitive(desk.store, frame, m, command)
    approval = bool(hits) or not held.trust
    p = params_of(frame)
    timeout = min(args.timeout_s, p.run_s) if args.timeout_s else p.run_s
    payload: dict[str, Any] = {
        "machine": m.id, "owner": m.owner, "person": got.person, "target": desk.target, "op": OP_TYPE,
        "account": got.account.id, "user": got.account.user, "command": command, "stdin": "", "path": "",
        "content": "", "procedure": 0, "name": "", "steps": [], "via_session": held.session, "jump": 0, "refs": [],
        "sensitive": list(hits), "granted": False, "background": False, "timeout_s": int(timeout),
        "origin": ON_SESSION, "request": f"{ctx.episode_id}:{ctx.call_key or ctx.call_id}"}
    if approval:  # la carte va à la personne dont c'est le shell, dans cette conversation
        payload |= {"approval": "conversation", rt.DECIDER: desk.target, rt.EXPIRES: frame.now + p.ask_us}
    shown = preview_act(payload, ctx.ports)
    if shown.blocked:
        return refused(phrase("bastion.tools.blocked", why=inert(shown.blocked, 200)))
    payload["_apercu"] = shown.digest
    summary = title_of(OP_TYPE, machine_name(m), sensitive=bool(hits))
    commit = await ctx.propose(rt.EFFECT_PROPOSED.draft(
        capability=SENSITIVE if hits else RUN, owner=OWNER,
        args_json=json.dumps(payload, ensure_ascii=False, sort_keys=True),
        summary=Content.of(summary[:400], level=int(Sensitivity.PERSONAL)), approval=approval,
        context=f"bastion:{m.id}", about=(desk.target,)))
    proposal = commit.seqs[-1]
    # l'invite qui se libère, la commande, ce qu'il faut pour l'écrire ; sur une carte, d'abord sa réponse (ADR 0165)
    wait = TYPE_WAIT_S + timeout + WAIT_MARGIN_S
    if approval:
        wait += (payload[rt.EXPIRES] - frame.now) / US + rt.EXPIRY_GRACE_S
    done = await ctx.until(lambda f: settled(f, proposal), wait)
    req = (done or ctx.mind.frame()).state(OWNER).requests.get(proposal)
    if done is None and req is not None and req.status == rt.WAITING:
        return ToolResult(content=phrase("bastion.terminal.type.asked", machine=machine_name(m)), proof=True)
    return came_back(desk, req, m)


__all__ = ["LINES_SHOWN", "READ_CALLS", "TYPE_CALLS", "TerminalReadArgs", "TerminalTypeArgs", "terminal_read",
           "terminal_type", "untypable"]
