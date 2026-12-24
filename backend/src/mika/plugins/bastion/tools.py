"""Ses outils du bastion (ADR 0333), la famille ``bastion`` : ce qu'elle a le droit de connaître des machines, et ce
qu'elle y fait — jamais un secret.

- **À qui** : offerts à qui est reconnu, en tête-à-tête, quand elle lui répond (``rights.offered``) ; chacun ne voit
  que les machines que les portes laissent ici (``rights.here`` : la sienne ou un partage, puis son niveau, ses lignes
  fines, le canal et le plafond). Jamais dans un salon, jamais pour une inconnue.
- **Voir** (``server_list``) : les machines, à quoi elles servent, ce qu'elle peut y faire, ses comptes, ses
  procédures ; et les sessions ouvertes de la personne où elle peut rebondir. **L'historique** (``server_history``) :
  les sessions et les commandes d'une machine, à la demande, en citation — une commande longue s'y relit.
- **Agir** (``server_run``, ``server_read``, ``server_write``, ``server_edit``, ``server_procedure``) : un acte proposé (une capacité,
  ``cards``), qui part après le commit — seule si son niveau le permet, sinon sur une carte chez le propriétaire ;
  une commande sensible, toujours sur une carte. Seule, elle attend ce qu'il donne ; en mode pro, elle attend aussi
  la carte (ADR 0165) ; sinon ce qui revient lui est dit ensuite (``prompt``). Une référence au coffre
  (``⟦coffre:<clé>⟧``) se juge d'abord à son niveau sur l'entrée. Sur la session ouverte de la personne
  (``session``), elle ouvre son propre canal, à côté de son shell ; plus loin, vers une machine « rebond par »
  celle-ci.
- **Proposer une procédure** (``server_propose``) : à valider par le propriétaire ; en changer une la ramène à
  « proposée ».
- Ce que rend une machine est d'ailleurs : ses outils sont ``outside`` (leur réponse entre citée), et ce qu'elle en
  tire vaut au moins une confidence. Ses phrases sont dans sa voix (``bastion.*``).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field

from mika.contracts import runtime as rt
from mika.contracts.bastion import (
    MASK,
    OP_PROCEDURE,
    OP_READ,
    OP_RUN,
    OP_TYPE,
    OP_WRITE,
    PROPOSE,
    PROVENANCE,
    RUN,
    SENSITIVE,
    Unplaceable,
    decider_of,
    for_model,
    placements,
    reads_code,
    references,
    sensitive,
    start_of,
)
from mika.kernel.clock import US, local
from mika.kernel.events import Content
from mika.kernel.faculty import ToolResult
from mika.kernel.frame import Frame
from mika.kernel.language import COLON, numbered, quoted
from mika.kernel.text import fold
from mika.kernel.translate import localized
from mika.plugins.bastion import BASTION, BUNDLE, OWNER, Request, granted, params_of
from mika.plugins.bastion.cards import (
    NAME_SHOWN,
    REFUSAL_KEYS,
    name_of,
    preview_act,
    preview_propose,
    title_of,
)
from mika.plugins.bastion.excerpt import bounded
from mika.plugins.bastion.rights import Here, accounts_for, here, offered, person_in_front, relay_here
from mika.ports.bastion import (
    ALONE,
    ASK,
    CHANGED,
    CHAT,
    COMMAND_MAX,
    CUT,
    FILE_FAILED,
    FORGOTTEN,
    HER,
    HOST_KEY_CHANGED,
    HOST_KEY_UNKNOWN,
    LEVEL_RANK,
    ON_SESSION,
    PENDING,
    PRO,
    SHARES,
    STEPS_MAX,
    USER_MAX,
    VALIDATED,
    Account,
    Machine,
    agent_origin,
    jump_of,
    origin_words,
)
from mika.ports.llm_budget import TOOL_CUT
from mika.ports.preprocess import inert, visible
from mika.ports.relays import relays_of, way_to
from mika.vocab.access import KEEP_FLOORS
from mika.vocab.episodes import PRO as PRO_MODE
from mika.vocab.episodes import Kind, is_work_target, lent_point, waits_for_card
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity
from mika.vocab.rights import closeness_of, rights_of
from mika.vocab.textedit import EDITS_MAX, Edit

EPISODES = [Kind.REPLY]
#: ses appels par épisode : voir ; agir ; l'historique ; proposer
LIST_CALLS, ACT_CALLS, HISTORY_CALLS, PROPOSE_CALLS = 4, 8, 6, 3
#: au plus tant de machines montrées
SHOWN_MAX = 30
#: au plus tant de sessions, de commandes dans l'historique
HISTORY_MAX = 30
#: ce qu'elle attend de plus qu'une commande pour qu'elle revienne (la connexion, l'écriture de la base)
WAIT_MARGIN_S = 30.0
#: proposer une procédure : elle attend au plus tant que ce soit écrit
PROPOSE_WAIT_S = 20.0
#: ce qu'elle tire de ce qu'elle lit d'une machine : au moins une confidence (ADR 0128)
FLOOR = KEEP_FLOORS["prive"]
#: ce qu'on accepte au plus d'un contenu à écrire, d'une entrée standard
CONTENT_MAX = 200_000
STDIN_MAX = 20_000
#: une lecture de fichier par lignes : combien de lignes au plus d'un coup (ADR 0344)
READ_LIMIT_MAX = 5000
#: la marge d'une lecture sur la place d'une sortie : l'exécutant l'y découpe déjà, en-tête compris et en lignes
#: entières ; le remasquage peut l'allonger un peu, sans qu'elle soit coupée au milieu pour autant
READ_HEAD_ROOM = 200
#: ce qu'elle lit au plus de ce que l'exécutant a dit d'un fichier qui n'a pas abouti
FILE_SAID = 800
SHARE_WORDS = dict(SHARES)


# ── ce qu'un appel voit ───────────────────────────────────────────────────


@dataclass(slots=True)
class Desk:
    """Ce qu'un appel d'outil voit du bastion ici : la base, ses mains, les sessions ouvertes, la personne en face (sa
    clé, son adresse), et de quoi lire les droits."""

    ctx: Any
    store: Any
    hands: Any
    sessions: Any
    relays: Any
    person: str
    target: str
    kind: str
    rights: Any
    close: Any

    @property
    def frame(self) -> Frame:
        return self.ctx.frame

    def judged(self, machine: Machine) -> Here | None:
        return here(self.store, self.rights, machine, self.frame.audience, self.kind, close=self.close)

    def visible(self) -> list[Here]:
        """Les machines qui servent ici et qu'elle connaît : celles de la personne, puis celles qu'on lui partage."""
        shared = {s.machine for s in self.store.shares(person=self.person)}
        machines = [*self.store.machines(owner=self.person),
                    *(m for m in (self.store.machine(n) for n in sorted(shared)) if m is not None)]
        out = []
        for m in machines:
            got = self.judged(m)
            if got is not None:
                out.append(got)
        return out


def refused(text: str) -> ToolResult:
    return ToolResult(ok=False, content=text)


def desk_of(ctx: Any) -> Desk | ToolResult:
    """Les machines de qui est en face, ou pourquoi rien : reconnu, en tête-à-tête, quand elle lui répond."""
    store = ctx.ports.get("bastion")
    if store is None:
        return refused(phrase("bastion.tools.no_port"))
    frame = ctx.frame
    ep, audience = frame.episode, frame.audience
    target = (ep.target if ep is not None else None) or ""
    kind = ep.kind if ep is not None else ""
    person = person_in_front(audience, kind)
    if not target or is_work_target(target) or audience is None or target not in audience.persons or not person:
        return refused(phrase("bastion.tools.not_here"))
    return Desk(ctx, store, ctx.ports.get("bastion_hands"), ctx.ports.get("bastion_sessions"),
                ctx.ports.get("bastion_relays"), person, target, kind,
                rights_of(frame.env), closeness_of(frame.env, frame))


def since_of(desk: Desk) -> Callable[[int], int]:
    """Depuis quand un relais est branché (0 : il ne l'est pas, ou aucun registre)."""
    return desk.relays.since if desk.relays is not None else lambda _n: 0


def _find(desk: Desk, wanted: str) -> Here | ToolResult:
    """Une machine qui sert ici, par sa clé pour le code, son nom, ou un morceau de son nom s'il n'en désigne
    qu'une."""
    seen = desk.visible()
    key, folded = wanted.strip().lower(), fold(wanted.strip())
    found = [h for h in seen if h.machine.key == key] or [h for h in seen if fold(h.machine.name) == folded] \
        or [h for h in seen if folded and folded in fold(h.machine.name)]
    if len(found) == 1:
        return found[0]
    if not found:
        return refused(phrase("bastion.tools.unknown_machine", name=inert(wanted, NAME_SHOWN)))
    names = ", ".join(f"{quoted(inert(h.machine.name, NAME_SHOWN))} ({h.machine.key})" for h in found[:8])
    return refused(phrase("bastion.tools.ambiguous", names=names))


def machine_name(machine: Machine) -> str:
    return inert(machine.name, NAME_SHOWN)


def _whose(desk: Desk, h: Here) -> str:
    if h.owned:
        return phrase("bastion.words.yours")
    return phrase("bastion.words.shared", name=name_of(desk.frame, h.machine.owner),
                  level=localized(SHARE_WORDS.get(h.reach, h.reach)).lower())


def _who(desk: Desk, who: str) -> str:
    """Qui a fait une session, une commande : toi (elle), une personne, une personne oubliée."""
    if who == HER:
        return phrase("bastion.words.you")
    if who == FORGOTTEN:
        return phrase("bastion.words.forgotten")
    return name_of(desk.frame, who)


def _when(frame: Frame, t: int) -> str:
    return local(t, frame.env.tz_of(frame.root)).strftime("%d/%m %H:%M") if t else "—"


def _held_here(desk: Desk) -> list[Any]:
    """Les sessions ouvertes de la personne en face où elle peut rebondir : sur une machine qu'elle y peut au moins
    « Sur ton accord », pas coupées."""
    if desk.sessions is None:
        return []
    out = []
    for held in desk.sessions.held(who=desk.person):
        machine = desk.store.machine(held.machine)
        h = desk.judged(machine) if machine is not None else None
        if h is not None and h.allowance.acts and not held.cut:
            out.append(held)
    return out


# ── voir ──────────────────────────────────────────────────────────────────


def relay_lines(desk: Desk, needle: str) -> list[str]:
    """Ses relais (ADR 0392) : ceux de la personne en face qu'elle connaît, branchés ou pas, et ce qu'elle y peut."""
    since = since_of(desk)
    out: list[str] = []
    for r in desk.store.relays(owner=desk.person):
        got = relay_here(desk.rights, r, desk.frame.audience, desk.kind, close=desk.close)
        if got is None or (needle and needle not in fold(" ".join((r.name, r.key, r.purpose)))):
            continue
        state = phrase("bastion.relays.list.here", since=_when(desk.frame, since(r.id))) if since(r.id) \
            else phrase("bastion.relays.list.away", seen=_when(desk.frame, r.seen))
        out.append(phrase("bastion.relays.list.line", name=inert(r.name, NAME_SHOWN), key=r.key, state=state,
                          level=phrase(f"bastion.relays.level.{got.level}")))
        if r.purpose:
            out.append(phrase("bastion.tools.list.purpose", purpose=inert(r.purpose, 400)))
        if r.networks:
            out.append(phrase("bastion.relays.list.networks", networks=inert(", ".join(r.networks), 300)))
    return [phrase("bastion.relays.list.head"), *out] if out else []


class ListArgs(BaseModel):
    text: str = Field(default="", max_length=100, description=phrase("bastion.tools.args.text"))


def machine_lines(desk: Desk, h: Here) -> list[str]:
    """Une machine telle qu'elle la lit : ce qu'elle a le droit d'en connaître, jamais un secret."""
    m = h.machine
    lines = [phrase("bastion.tools.list.line", name=machine_name(m), key=m.key, whose=_whose(desk, h),
                    level=phrase(f"bastion.words.level.{h.level}"))]
    if m.purpose:
        lines.append(phrase("bastion.tools.list.purpose", purpose=inert(m.purpose, 400)))
    if m.tags:
        lines.append(phrase("bastion.tools.list.tags", tags=inert(", ".join(m.tags), 200)))
    if h.allowance.acts:
        users = [a.user for a in accounts_for(desk.store, m, desk.person)]
        lines.append(phrase("bastion.tools.list.accounts", users=inert(", ".join(users), 300) or "—"))
        jumps = [desk.store.machine(jump_of(r)) for r in m.routes if jump_of(r)]
        # une machine de rebond qu'elle ne connaît pas ici ne se nomme pas : « par un rebond »
        through = [machine_name(j) if desk.judged(j) is not None else phrase("bastion.tools.list.unnamed_jump")
                   for j in jumps if j is not None]
        through = list(dict.fromkeys(through))
        if through:
            lines.append(phrase("bastion.tools.list.through", machines=", ".join(through)))
        by = [desk.store.relay(n) for n in relays_of(m.routes)]
        if any(by):
            lines.append(phrase("bastion.tools.list.by_relay", relays=", ".join(
                inert(r.name, NAME_SHOWN) if r.owner == desk.person else phrase("bastion.tools.list.unnamed_relay")
                for r in by if r is not None)))
    procs = desk.store.procedures(m.id)
    if procs:
        lines.append(phrase("bastion.tools.list.procedures", procedures="; ".join(
            _procedure_words(p) for p in procs[:10])))
    return lines


def _procedure_words(p: Any) -> str:
    state = phrase("bastion.words.validated") if p.state == VALIDATED else phrase("bastion.words.proposed")
    hour = f" — {p.daily_at // 60:02d}:{p.daily_at % 60:02d}" if p.daily_at is not None else ""
    return f"{quoted(inert(p.name, NAME_SHOWN))} ({numbered(p.id)}, {state}{hour})"


@BASTION.tool("server_list", description=phrase("bastion.tools.list.description"),
              label=phrase("bastion.tools.list.label"), args=ListArgs, bundle=BUNDLE, episodes=EPISODES,
              max_calls_per_episode=LIST_CALLS, owner_only=True, owned=offered, outside=True, needs="bastion")
async def server_list(args: ListArgs, ctx: Any) -> Any:
    desk = desk_of(ctx)
    if isinstance(desk, ToolResult):
        return desk
    needle = fold(args.text.strip())
    seen = [h for h in desk.visible()
            if not needle or needle in fold(" ".join((h.machine.name, h.machine.key, h.machine.purpose,
                                                       *h.machine.tags)))]
    lines = [phrase("bastion.tools.list.head")] if seen else [phrase("bastion.tools.list.nothing")]
    for h in seen[:SHOWN_MAX]:
        lines += machine_lines(desk, h)
    if len(seen) > SHOWN_MAX:
        lines.append(phrase("bastion.tools.list.more", n=len(seen) - SHOWN_MAX))
    lines += relay_lines(desk, needle)
    held = _held_here(desk)
    if held:
        lines.append(phrase("bastion.tools.list.sessions"))
        for s in held:
            machine = desk.store.machine(s.machine)
            further = [h.machine for h in desk.visible() if f"rebond:{s.machine}" in h.machine.routes
                       and h.allowance.acts]
            lines.append(phrase("bastion.tools.list.session", session=s.session, machine=machine_name(machine),
                                user=inert(s.user, USER_MAX), since=_when(desk.frame, s.since)))
            if further:
                lines.append(phrase("bastion.tools.list.further", machines=", ".join(machine_name(m) for m in further)))
    return ToolResult(content="\n".join(lines), floor=FLOOR)


# ── agir ──────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Act:
    """Ce qu'elle veut faire, avant d'être jugé."""

    op: str
    account: str = ""
    command: str = ""
    stdin: str = ""
    path: str = ""
    content: str = ""
    steps: tuple[str, ...] = ()
    procedure: int = 0
    name: str = ""
    session: int = 0
    background: bool = False
    timeout_s: int = 0
    #: une lecture par lignes (``server_read``) : la première, et combien (0 : autant que la place le permet)
    offset: int = 1
    limit: int = 0
    #: une retouche (``server_edit``) : (fragment exact, ce qui le remplace, partout), dans l'ordre
    edits: tuple[tuple[str, str, bool], ...] = ()


def _pick_account(desk: Desk, machine: Machine, wanted: str) -> Account | ToolResult:
    """Le compte dont elle se sert : celui qu'elle nomme, sinon le seul qu'elle ait."""
    mine = accounts_for(desk.store, machine, desk.person)
    if wanted.strip():
        found = [a for a in mine if a.user == wanted.strip()]
        if found:
            return found[0]
        return refused(phrase("bastion.tools.act.unknown_account", user=inert(wanted, USER_MAX),
                               users=inert(", ".join(a.user for a in mine), 300) or "—"))
    if len(mine) == 1:
        return mine[0]
    if not mine:
        return refused(phrase("bastion.tools.act.no_account", machine=machine_name(machine)))
    return refused(phrase("bastion.tools.act.which_account", users=inert(", ".join(a.user for a in mine), 300)))


def _route(desk: Desk, h: Here, act: Act) -> tuple[int, int, int, Account] | ToolResult:
    """Par où elle passe et avec quel compte : (session de rebond, machine de rebond, relais, compte). Sur la session ouverte
    de la personne : la même machine (son compte à elle) ou une machine « rebond par » celle-ci ; d'elle-même, la
    route serveur ou un relais branché (ADR 0392), ou un rebond par une machine qu'elle tient elle-même."""
    m = h.machine
    if act.session:
        held = desk.sessions.get(act.session) if desk.sessions is not None else None
        if held is None or held.cut or held.who != desk.person:
            return refused(phrase("bastion.tools.act.no_session", session=act.session))
        base = desk.store.machine(held.machine)
        judged = desk.judged(base) if base is not None else None
        if judged is None or not judged.allowance.acts:
            return refused(phrase("bastion.tools.act.no_session", session=act.session))
        if held.machine == m.id:
            account = desk.store.account(held.account)
            if account is None or account.people_only:
                return refused(phrase("bastion.tools.act.people_only"))
            return act.session, 0, 0, account
        if f"rebond:{held.machine}" not in m.routes:
            return refused(phrase("bastion.tools.act.not_through", machine=machine_name(m), via=machine_name(base)))
        tenure = desk.store.account(held.account)  # plus loin aussi, le compte de la session la porte
        if tenure is None or tenure.people_only:
            return refused(phrase("bastion.tools.act.people_only"))
        picked = _pick_account(desk, m, act.account)
        return picked if isinstance(picked, ToolResult) else (act.session, 0, 0, picked)
    picked = _pick_account(desk, m, act.account)
    if isinstance(picked, ToolResult):
        return picked
    since = since_of(desk)
    direct = way_to(m.routes, since)
    if direct is not None and (not direct or since(direct)):
        return 0, 0, direct, picked
    for route in m.routes:
        jump = desk.store.machine(jump_of(route)) if jump_of(route) else None
        judged = desk.judged(jump) if jump is not None else None
        # y passer est un acte sur elle : seule, ou « Sur ton accord » quand c'est le propriétaire de la machine visée
        # qui accorde (sa carte vaut pour les deux) — jamais sur l'accord d'un autre
        usable = judged is not None and (judged.level == ALONE or (judged.level == ASK and jump.owner == m.owner))
        first = way_to(jump.routes, since) if usable else None
        if first is not None and (not first or since(first)) and accounts_for(desk.store, jump, desk.person):
            return 0, jump.id, first, picked
    if direct:  # son relais existe, il n'est pas branché : le dire, plutôt que « aucune route »
        return refused(phrase("bastion.tools.act.relay_away", machine=machine_name(m)))
    return refused(phrase("bastion.tools.act.no_route", machine=machine_name(m)))


def sensitive_of(desk: Desk, machine: Machine, act: Act) -> tuple[str, ...]:
    """Les règles sensibles que l'acte touche, sur cette machine (la liste de départ du serveur, ses ajouts, ses
    retraits)."""
    rules = desk.store.sensitive_rules(machine.id)
    start = start_of(params_of(desk.frame).start)
    added = [r.pattern for r in rules if not r.removed]
    removed = [r.pattern for r in rules if r.removed]
    texts = [act.command] if act.op in (OP_RUN, OP_TYPE) else [act.path] if act.op in (OP_READ, OP_WRITE) \
        else list(act.steps)
    if act.op == OP_READ:
        return ()
    stdin = act.stdin if act.op == OP_RUN else ""  # lu quand la commande y lit du code (``sh`` et ``reboot``)
    out: dict[str, None] = {}
    for text in texts:
        out |= dict.fromkeys(sensitive(text, added=added, removed=removed, start=start, stdin=stdin))
    return tuple(out)


def cut_marks() -> re.Pattern[str]:
    """Les marques d'une coupure qu'elle a pu lire : celle d'une sortie coupée au milieu (``bounded``), celle d'un
    résultat abrégé pour le contexte (``TOOL_CUT``) — quel que soit le nombre de caractères qu'elles disent."""
    gap = "\x00"
    middle = re.escape(phrase("bastion.tools.cut", n=gap).strip()).replace(re.escape(gap), r"\d+")
    return re.compile(f"{middle}|{re.escape(TOOL_CUT.strip())}")


def unsendable(act: Act) -> ToolResult | None:
    """Ce qui ne part pas, quoi qu'en dise son niveau : le masque d'un secret (``MASK``, qu'elle a lu et recopierait à
    la place de la valeur, ADR 0332) ; la marque d'une coupure (``cut_marks`` : recopiée, elle remplacerait ce
    qu'elle n'a pas lu) ; une référence au coffre mal placée (derrière une barre oblique inverse, dans un document en
    ligne, dans ce qu'une commande lit comme du code sur son entrée standard)."""
    texts = (act.command, act.stdin, act.content, *act.steps, *(t for e in act.edits for t in e[:2]))
    if any(MASK in text for text in texts):
        return refused(phrase("bastion.tools.act.masked_text"))
    marks = cut_marks()
    if any(marks.search(text) for text in texts):
        return refused(phrase("bastion.tools.act.cut_text"))
    if any(references(old) for old, _, _ in act.edits):  # chercher une valeur dans un fichier la devinerait
        return refused(phrase("bastion.tools.act.reference_place.fragment"))
    commands = [act.command] if act.op == OP_RUN else list(act.steps) if act.op == OP_PROCEDURE else []
    try:
        for command in commands:
            placements(command)
    except Unplaceable as exc:
        return refused(phrase(f"bastion.tools.act.reference_place.{exc.why}"))
    if act.op == OP_RUN and references(act.stdin) and reads_code(act.command):
        return refused(phrase("bastion.tools.act.reference_place.code"))
    return None


def _references(desk: Desk, machine: Machine, act: Act) -> tuple[list[list[Any]], bool] | ToolResult:
    """Ses références au coffre, jugées pour la personne en face : (clé, entrée) ; et si l'une est « Sur ton accord »
    (l'acte passe alors par une carte). Une entrée invisible, qu'elle connaît sans s'en servir, ou introuvable :
    refusé. Une entrée « Sur ton accord » qui n'est pas au propriétaire de la machine : refusé (seul le propriétaire
    d'une entrée accepte qu'elle s'en serve, ADR 0329)."""
    return references_for(desk, machine.owner,
                          "\n".join((act.command, act.stdin, act.content, *act.steps, *(e[1] for e in act.edits))))


def references_for(desk: Desk, owner: str, text: str) -> tuple[list[list[Any]], bool] | ToolResult:
    """Les références au coffre de ce texte, jugées pour la personne en face, vers une machine ou un relais de
    ``owner`` (``_references`` le dit)."""
    keys = references(text)
    if not keys:
        return [], False
    if desk.hands is None:
        return refused(phrase("bastion.tools.no_hands"))
    judged = desk.hands.references(desk.frame, desk.person, keys, desk.frame.audience, desk.kind)
    pairs: list[list[Any]] = []
    ask = False
    for key in keys:
        ref = judged.get(key)
        if ref is None or not ref.entry or LEVEL_RANK.get(ref.level, 0) < LEVEL_RANK[ASK]:
            return refused(phrase("bastion.tools.act.reference", key=inert(key, 60)))
        if ref.level == ASK:
            if ref.owner != owner:
                return refused(phrase("bastion.tools.act.reference_owner", key=inert(key, 60)))
            ask = True
        pairs.append([key, ref.entry])
    return pairs, ask


def settled(frame: Frame, proposal: int) -> bool:
    req = frame.state(OWNER).requests.get(proposal)
    return req is not None and req.status in rt.FINAL


async def _propose_act(desk: Desk, h: Here, act: Act) -> ToolResult:
    """Juger l'acte, le proposer (une carte s'il le faut), et attendre ce qu'il donne quand elle le peut."""
    ctx, frame, m = desk.ctx, desk.frame, h.machine
    if not h.allowance.acts:
        return refused(phrase("bastion.tools.act.knows_only", machine=machine_name(m)))
    if desk.hands is None:
        return refused(phrase("bastion.tools.no_hands"))
    route = _route(desk, h, act)
    if isinstance(route, ToolResult):
        return route
    via, jump, relay, account = route
    stop = unsendable(act)
    if stop is not None:
        return stop
    refs = _references(desk, m, act)
    if isinstance(refs, ToolResult):
        return refs
    pairs, ask_refs = refs
    hits = sensitive_of(desk, m, act)
    p = params_of(frame)
    ep = frame.episode
    agent = lent_point(ep.id if ep is not None else None)  # un agent à qui l'outil est prêté (ADR 0394)
    grant = granted(frame.state(OWNER), m.id, desk.person, frame.now, agent)
    jumped = desk.store.machine(jump) if jump else None  # un rebond « Sur ton accord » : la carte vaut pour lui aussi
    ask_jump = jumped is not None and getattr(desk.judged(jumped), "level", "") != ALONE
    if hits:
        capability, approval, by_grant = SENSITIVE, True, False
    elif h.level == ALONE and not ask_refs and not ask_jump:
        capability, approval, by_grant = RUN, False, False
    elif grant is not None and not ask_refs and not ask_jump:
        capability, approval, by_grant = RUN, False, True
    else:
        capability, approval, by_grant = RUN, True, False
    decider = ""
    if approval:
        decider = desk.target if m.owner == desk.person else decider_of(frame, m.owner)
        if not decider:
            return refused(phrase("bastion.tools.act.no_owner", name=name_of(frame, m.owner)))
    pro = ep is not None and ep.attrs.get("mode") == PRO_MODE
    ceiling = p.background_s if act.background else p.run_s  # jamais plus que le délai réglé sur le serveur
    timeout = min(act.timeout_s, ceiling) if act.timeout_s else ceiling
    payload: dict[str, Any] = {
        "machine": m.id, "owner": m.owner, "person": desk.person, "target": desk.target, "op": act.op,
        "account": account.id, "user": account.user, "command": act.command, "stdin": act.stdin, "path": act.path,
        "content": act.content, "procedure": act.procedure, "name": act.name, "steps": list(act.steps),
        "via_session": via, "jump": jump, "relay": relay, "refs": pairs, "sensitive": list(hits), "granted": by_grant,
        "background": act.background, "timeout_s": int(timeout),
        **({"offset": act.offset, "limit": act.limit, "room": p.shown_chars} if act.op == OP_READ else {}),
        **({"edits": [list(e) for e in act.edits]} if act.edits else {}),
        "origin": ON_SESSION if via else agent_origin(agent) if agent else PRO if pro else CHAT,
        "request": f"{ctx.episode_id}:{ctx.call_key or ctx.call_id}"}
    if approval:
        payload |= {"approval": "conversation", rt.DECIDER: decider, rt.EXPIRES: frame.now + p.ask_us}
    shown = preview_act(payload, ctx.ports)
    if shown.blocked:
        return refused(phrase("bastion.tools.blocked", why=inert(shown.blocked, 200)))
    payload["_apercu"] = shown.digest
    summary = title_of(act.op, machine_name(m), agent=agent)
    commit = await ctx.propose(rt.EFFECT_PROPOSED.draft(
        capability=capability, owner=OWNER, args_json=json.dumps(payload, ensure_ascii=False, sort_keys=True),
        summary=Content.of(summary[:400], level=int(Sensitivity.PERSONAL)), approval=approval,
        context=f"bastion:{m.id}", about=tuple(dict.fromkeys(x for x in (desk.target, decider) if x))))
    proposal = commit.seqs[-1]
    if not approval:
        done = await ctx.until(lambda f: settled(f, proposal), timeout + WAIT_MARGIN_S)
        return came_back(desk, (done or ctx.mind.frame()).state(OWNER).requests.get(proposal), m, act)
    if decider == desk.target and waits_for_card(ep):  # la personne regarde le travail : elle attend (ADR 0165, 0394)
        wait = (payload[rt.EXPIRES] - frame.now) / US + rt.EXPIRY_GRACE_S + timeout + WAIT_MARGIN_S
        done = await ctx.until(lambda f: settled(f, proposal), wait)
        if done is not None:
            return came_back(desk, done.state(OWNER).requests.get(proposal), m, act)
    who = phrase("bastion.tools.act.by_you") if decider == desk.target \
        else phrase("bastion.tools.act.by_owner", name=name_of(frame, m.owner))
    if agent:
        who = phrase("bastion.tools.act.agent_by_you") if decider == desk.target else who
        return ToolResult(content=phrase("bastion.tools.act.agent_asked", machine=machine_name(m), who=who), proof=True)
    if hits:
        return ToolResult(content=phrase("bastion.tools.act.sensitive_asked", machine=machine_name(m), who=who), proof=True)
    return ToolResult(content=phrase("bastion.tools.act.asked", machine=machine_name(m), who=who), proof=True)


def masker_of(hands: Any, machine: Machine | None, persons: Any = ()) -> Any:
    """Ce que le modèle lira d'un texte de cette machine : remasqué avec le coffre, maintenant (``hands.masker``) ;
    sans mains, ses formes connues seulement, et sans ce qu'un terminal cache."""
    if hands is None or machine is None:
        return for_model
    return hands.masker(machine, tuple(p for p in persons if p and p != HER))


def outcome_lines(store: Any, req: Request, limit: int, mask: Any = for_model) -> list[str]:
    """Ce qu'un acte fait a donné, lu dans la base et remasqué pour le modèle (``mask`` : ``masker_of``) : chaque
    commande, son code, sa sortie bornée. Ce qu'elle a tapé dans le shell d'une personne : sa commande seule, jamais
    celles de la personne dans la même session."""
    typed = req.op == OP_TYPE
    rows = list(reversed(store.commands(session=req.session, limit=STEPS_MAX + 1))) \
        if req.session and not typed else []
    if typed:
        rows = [r for r in store.commands(session=req.session, who=HER, limit=200) if r.id == req.command] \
            if req.session and req.command else []
    elif req.command and not any(r.id == req.command for r in rows):
        rows = [r for r in store.commands(machine=req.machine, limit=200) if r.id == req.command]
    if not rows:
        return [phrase("bastion.tools.act.nothing_kept")]
    room = max(500, limit // max(1, len(rows)))
    lines = []
    for r in rows:
        code = "—" if r.exit_status is None else str(r.exit_status)
        lines.append(phrase("bastion.tools.act.command", text=inert(mask(r.text), 400), code=code, n=r.id))
        lines.append(visible(bounded(mask(r.output), room)) if r.output.strip()
                     else phrase("bastion.tools.act.silent"))
    return lines


def came_back(desk: Desk, req: Request | None, m: Machine, act: Act | None = None) -> ToolResult:
    """Ce qu'est devenu un acte attendu dans la boucle : ce qu'il a donné, ou pourquoi il n'a pas abouti. Son message
    suivant l'emporte comme dit (``bastion:<proposition>``). Un fichier lu (``act``) revient par lignes."""
    if req is None or req.status not in rt.FINAL:
        ep = desk.frame.episode
        said = phrase("bastion.tools.act.agent_running", machine=machine_name(m)) \
            if ep is not None and lent_point(ep.id) else phrase("bastion.tools.act.still_running", machine=machine_name(m))
        return ToolResult(content=said, proof=True)
    told = (f"{PROVENANCE}{req.proposal}",)
    if req.status == rt.ANSWERED:
        if req.op == OP_TYPE:  # tapée dans le shell de la personne : ce que son écran a montré, finie ou pas
            if req.why == CUT:  # partie, puis coupée ou fermée : elle tourne peut-être, sa suite ne se lira pas
                head = phrase("bastion.terminal.type.lost", machine=machine_name(m))
            elif req.background:
                head = phrase("bastion.terminal.type.running", machine=machine_name(m))
            else:
                head = phrase("bastion.terminal.type.done", machine=machine_name(m))
            lines = [head]
            lines += outcome_lines(desk.store, req, params_of(desk.frame).shown_chars,
                                   masker_of(desk.hands, m, (desk.person, req.person)))
            return ToolResult(content="\n".join(lines), proof=True, floor=FLOOR, provenance=told)
        if req.background:
            return ToolResult(content=phrase("bastion.tools.act.background", machine=machine_name(m), n=req.command),
                              proof=True, provenance=told)
        lines = [phrase("bastion.tools.act.done", machine=machine_name(m), session=req.session)]
        mask = masker_of(desk.hands, m, (desk.person, req.person))
        if act is not None and act.op == OP_READ:
            lines += read_back(desk.store, req, params_of(desk.frame).shown_chars, mask)
        else:
            lines += outcome_lines(desk.store, req, params_of(desk.frame).shown_chars, mask)
        return ToolResult(content="\n".join(lines), proof=True, floor=FLOOR, provenance=told)
    if req.status == rt.FAILED:
        return ToolResult(ok=False, content=failed_words(desk.store, req, m), provenance=told)
    if req.status == rt.EXPIRED:
        return ToolResult(ok=False, content=phrase("bastion.tools.act.expired", machine=machine_name(m)), provenance=told)
    return ToolResult(ok=False, content=phrase("bastion.tools.act.refused", machine=machine_name(m)), provenance=told)


def read_back(store: Any, req: Request, room: int, mask: Any = for_model) -> list[str]:
    """Un fichier lu (``server_read``, ADR 0344) : sa seule lecture, telle que l'exécutant l'a découpée — les lignes
    demandées, numérotées, en lignes entières dans la place d'une sortie, sous un en-tête qui dit la plage lue et le
    total, de quoi lire la suite. Même rebondie dans une session où d'autres commandes ont tourné, elle a toute la
    place. Une lecture en échec, ou introuvable : ce qu'a donné l'acte."""
    rows = [r for r in store.commands(session=req.session, limit=STEPS_MAX + 1) if r.id == req.command] \
        if req.session and req.command else []
    if not rows or rows[0].exit_status != 0 or not rows[0].output.strip():
        return outcome_lines(store, req, room, mask)
    r = rows[0]
    return [phrase("bastion.tools.act.command", text=inert(mask(r.text), 400), code="0", n=r.id),
            visible(bounded(mask(r.output), room + READ_HEAD_ROOM))]


def failed_words(store: Any, req: Request, m: Machine) -> str:
    """Pourquoi un acte n'a pas abouti, en mots ; une clé d'hôte à confirmer dit son empreinte (une personne la
    confirme, jamais elle) ; un fichier qui n'a pas pu se lire, s'écrire ou se retoucher, ce que l'exécutant en a dit
    (un fragment introuvable, un fichier absent), masqué."""
    why = phrase(f"bastion.refused.{req.why}") if req.why in REFUSAL_KEYS else phrase("bastion.refused.panne")
    if req.why == FILE_FAILED and req.session and req.command:
        said = next((r.output for r in store.commands(session=req.session, limit=STEPS_MAX + 1)
                     if r.id == req.command), "")
        if said.strip():
            why = f"{why}{COLON}{visible(bounded(for_model(said), FILE_SAID))}"
    if req.why in (HOST_KEY_UNKNOWN, HOST_KEY_CHANGED):
        seen = next((k for k in store.host_keys(m.id) if k.state in (PENDING, CHANGED)), None)
        if seen is not None:
            why += " " + phrase("bastion.tools.act.fingerprint", fingerprint=inert(seen.fingerprint, 120))
    return phrase("bastion.tools.act.failed", machine=machine_name(m), why=why)


class RunArgs(BaseModel):
    machine: str = Field(min_length=1, max_length=200, description=phrase("bastion.tools.args.machine"))
    command: str = Field(min_length=1, max_length=COMMAND_MAX, description=phrase("bastion.tools.args.command"))
    account: str = Field(default="", max_length=USER_MAX, description=phrase("bastion.tools.args.account"))
    stdin: str = Field(default="", max_length=STDIN_MAX, description=phrase("bastion.tools.args.stdin"))
    session: int = Field(default=0, ge=0, description=phrase("bastion.tools.args.session"))
    background: bool = Field(default=False, description=phrase("bastion.tools.args.background"))
    timeout_s: int = Field(default=0, ge=0, le=6 * 3600, description=phrase("bastion.tools.args.timeout"))


@BASTION.tool("server_run", acts=True, description=phrase("bastion.tools.run.description"),
              label=phrase("bastion.tools.run.label"), args=RunArgs, bundle=BUNDLE, episodes=EPISODES,
              max_calls_per_episode=ACT_CALLS, owner_only=True, owned=offered, outside=True, needs="bastion")
async def server_run(args: RunArgs, ctx: Any) -> Any:
    desk = desk_of(ctx)
    if isinstance(desk, ToolResult):
        return desk
    h = _find(desk, args.machine)
    if isinstance(h, ToolResult):
        return h
    return await _propose_act(desk, h, Act(OP_RUN, account=args.account, command=args.command, stdin=args.stdin,
                                            session=args.session, background=args.background,
                                            timeout_s=args.timeout_s))


class ReadArgs(BaseModel):
    machine: str = Field(min_length=1, max_length=200, description=phrase("bastion.tools.args.machine"))
    path: str = Field(min_length=1, max_length=1000, description=phrase("bastion.tools.args.path"))
    offset: int = Field(default=1, ge=1, description=phrase("bastion.tools.args.offset"))
    limit: int = Field(default=0, ge=0, le=READ_LIMIT_MAX, description=phrase("bastion.tools.args.limit"))
    account: str = Field(default="", max_length=USER_MAX, description=phrase("bastion.tools.args.account"))
    session: int = Field(default=0, ge=0, description=phrase("bastion.tools.args.session"))


@BASTION.tool("server_read", acts=True, description=phrase("bastion.tools.read.description"),
              label=phrase("bastion.tools.read.label"), args=ReadArgs, bundle=BUNDLE, episodes=EPISODES,
              max_calls_per_episode=ACT_CALLS, owner_only=True, owned=offered, outside=True, needs="bastion")
async def server_read(args: ReadArgs, ctx: Any) -> Any:
    desk = desk_of(ctx)
    if isinstance(desk, ToolResult):
        return desk
    h = _find(desk, args.machine)
    if isinstance(h, ToolResult):
        return h
    return await _propose_act(desk, h, Act(OP_READ, account=args.account, path=args.path.strip(),
                                           session=args.session, offset=args.offset, limit=args.limit))


class WriteArgs(BaseModel):
    machine: str = Field(min_length=1, max_length=200, description=phrase("bastion.tools.args.machine"))
    path: str = Field(min_length=1, max_length=1000, description=phrase("bastion.tools.args.path"))
    content: str = Field(max_length=CONTENT_MAX, description=phrase("bastion.tools.args.content"))
    account: str = Field(default="", max_length=USER_MAX, description=phrase("bastion.tools.args.account"))
    session: int = Field(default=0, ge=0, description=phrase("bastion.tools.args.session"))


@BASTION.tool("server_write", acts=True, description=phrase("bastion.tools.write.description"),
              label=phrase("bastion.tools.write.label"), args=WriteArgs, bundle=BUNDLE, episodes=EPISODES,
              max_calls_per_episode=ACT_CALLS, owner_only=True, owned=offered, outside=True, needs="bastion")
async def server_write(args: WriteArgs, ctx: Any) -> Any:
    desk = desk_of(ctx)
    if isinstance(desk, ToolResult):
        return desk
    h = _find(desk, args.machine)
    if isinstance(h, ToolResult):
        return h
    return await _propose_act(desk, h, Act(OP_WRITE, account=args.account, path=args.path.strip(),
                                            content=args.content, session=args.session))


class EditArgs(BaseModel):
    machine: str = Field(min_length=1, max_length=200, description=phrase("bastion.tools.args.machine"))
    path: str = Field(min_length=1, max_length=1000, description=phrase("bastion.tools.args.path"))
    edits: list[Edit] = Field(min_length=1, max_length=EDITS_MAX, description=phrase("bastion.tools.args.edits"))
    account: str = Field(default="", max_length=USER_MAX, description=phrase("bastion.tools.args.account"))
    session: int = Field(default=0, ge=0, description=phrase("bastion.tools.args.session"))


@BASTION.tool("server_edit", acts=True, description=phrase("bastion.tools.edit.description"),
              label=phrase("bastion.tools.edit.label"), args=EditArgs, bundle=BUNDLE, episodes=EPISODES,
              max_calls_per_episode=ACT_CALLS, owner_only=True, owned=offered, outside=True, needs="bastion")
async def server_edit(args: EditArgs, ctx: Any) -> Any:
    """Retoucher un fichier d'une machine par fragments exacts (ADR 0344) : une écriture (``OP_WRITE``) qui porte ses
    retouches au lieu d'un contenu. L'exécutant relit le fichier, les applique toutes ou aucune, puis le récrit ; la
    carte les montre, et la différence revient."""
    size = sum(len(e.old_string) + len(e.new_string) for e in args.edits)
    if size > CONTENT_MAX:
        return refused(phrase("bastion.tools.edit.too_long", size=size, max=CONTENT_MAX))
    desk = desk_of(ctx)
    if isinstance(desk, ToolResult):
        return desk
    h = _find(desk, args.machine)
    if isinstance(h, ToolResult):
        return h
    edits = tuple((e.old_string, e.new_string, e.replace_all) for e in args.edits)
    return await _propose_act(desk, h, Act(OP_WRITE, account=args.account, path=args.path.strip(), edits=edits,
                                           session=args.session))


# ── les procédures ────────────────────────────────────────────────────────


def _procedure(desk: Desk, m: Machine, wanted: str) -> Any:
    """Une procédure de la machine, par son numéro ou son nom."""
    procs = desk.store.procedures(m.id)
    w = wanted.strip()
    found = [p for p in procs if w.isdigit() and p.id == int(w)] or [p for p in procs if fold(p.name) == fold(w)]
    if len(found) == 1:
        return found[0]
    names = ", ".join(_procedure_words(p) for p in procs[:10]) or "—"
    return refused(phrase("bastion.tools.procedure.unknown", name=inert(wanted, NAME_SHOWN), names=names))


class ProcedureArgs(BaseModel):
    machine: str = Field(min_length=1, max_length=200, description=phrase("bastion.tools.args.machine"))
    procedure: str = Field(min_length=1, max_length=200, description=phrase("bastion.tools.args.procedure"))
    background: bool = Field(default=False, description=phrase("bastion.tools.args.background"))


@BASTION.tool("server_procedure", acts=True, description=phrase("bastion.tools.procedure.description"),
              label=phrase("bastion.tools.procedure.label"), args=ProcedureArgs, bundle=BUNDLE, episodes=EPISODES,
              max_calls_per_episode=ACT_CALLS, owner_only=True, owned=offered, outside=True, needs="bastion")
async def server_procedure(args: ProcedureArgs, ctx: Any) -> Any:
    desk = desk_of(ctx)
    if isinstance(desk, ToolResult):
        return desk
    h = _find(desk, args.machine)
    if isinstance(h, ToolResult):
        return h
    proc = _procedure(desk, h.machine, args.procedure)
    if isinstance(proc, ToolResult):
        return proc
    if proc.state != VALIDATED:
        return refused(phrase("bastion.tools.procedure.not_validated", name=inert(proc.name, NAME_SHOWN)))
    account = desk.store.account(proc.account) if proc.account else None
    return await _propose_act(desk, h, Act(OP_PROCEDURE, account=account.user if account is not None else "",
                                            steps=proc.steps, procedure=proc.id, name=proc.name,
                                            background=args.background))


class ProposeArgs(BaseModel):
    machine: str = Field(min_length=1, max_length=200, description=phrase("bastion.tools.args.machine"))
    name: str = Field(min_length=1, max_length=200, description=phrase("bastion.tools.args.name"))
    steps: list[str] = Field(min_length=1, max_length=STEPS_MAX, description=phrase("bastion.tools.args.steps"))
    account: str = Field(default="", max_length=USER_MAX, description=phrase("bastion.tools.args.account"))
    why: str = Field(default="", max_length=400, description=phrase("bastion.tools.args.why"))
    procedure: int = Field(default=0, ge=0, description=phrase("bastion.tools.args.change"))


def _proposed(frame: Frame, proposal: int) -> bool:
    req = frame.state(OWNER).requests.get(proposal)
    return req is not None and req.status in (rt.ANSWERED, rt.FAILED)


@BASTION.tool("server_propose", acts=True, description=phrase("bastion.tools.propose.description"),
              label=phrase("bastion.tools.propose.label"), args=ProposeArgs, bundle=BUNDLE, episodes=EPISODES,
              max_calls_per_episode=PROPOSE_CALLS, owner_only=True, owned=offered, outside=True, needs="bastion")
async def server_propose(args: ProposeArgs, ctx: Any) -> Any:
    desk = desk_of(ctx)
    if isinstance(desk, ToolResult):
        return desk
    h = _find(desk, args.machine)
    if isinstance(h, ToolResult):
        return h
    m = h.machine
    steps = [s.strip() for s in args.steps if s.strip()]
    if not steps or any(len(s) > COMMAND_MAX for s in steps):
        return refused(phrase("bastion.tools.propose.empty"))
    stop = unsendable(Act(OP_PROCEDURE, steps=tuple(steps)))
    if stop is not None:
        return stop
    account = 0
    if args.account.strip():
        found = [a for a in accounts_for(desk.store, m, desk.person) if a.user == args.account.strip()]
        if not found:
            return refused(phrase("bastion.tools.act.unknown_account", user=inert(args.account, USER_MAX),
                                   users=", ".join(a.user for a in accounts_for(desk.store, m, desk.person)) or "—"))
        account = found[0].id
    if args.procedure:
        proc = next((p for p in desk.store.procedures(m.id) if p.id == args.procedure), None)
        if proc is None:
            return refused(phrase("bastion.tools.procedure.unknown", name=str(args.procedure), names="—"))
    payload: dict[str, Any] = {"machine": m.id, "owner": m.owner, "procedure": args.procedure,
                               "name": args.name.strip(), "steps": steps, "account": account,
                               "daily_at": -1, "why": args.why.strip(), "target": desk.target,
                               "person": desk.person,
                               "request": f"{ctx.episode_id}:{ctx.call_key or ctx.call_id}"}
    shown = preview_propose(payload, ctx.ports)
    if shown.blocked:
        return refused(phrase("bastion.tools.blocked", why=inert(shown.blocked, 200)))
    payload["_apercu"] = shown.digest
    commit = await ctx.propose(rt.EFFECT_PROPOSED.draft(
        capability=PROPOSE, owner=OWNER, args_json=json.dumps(payload, ensure_ascii=False, sort_keys=True),
        summary=Content.of(phrase("bastion.cards.title_propose", name=inert(args.name, NAME_SHOWN),
                                  machine=machine_name(m))[:400], level=int(Sensitivity.PERSONAL)),
        approval=False, context=f"bastion:{m.id}", about=(desk.target,)))
    proposal = commit.seqs[-1]
    done = await ctx.until(lambda f: _proposed(f, proposal), PROPOSE_WAIT_S)
    req = (done or ctx.mind.frame()).state(OWNER).requests.get(proposal)
    if req is None or req.status != rt.ANSWERED:
        return refused(phrase("bastion.tools.propose.failed"))
    who = phrase("bastion.tools.act.by_you") if m.owner == desk.person \
        else phrase("bastion.tools.propose.by_owner", name=name_of(desk.frame, m.owner))
    return ToolResult(content=phrase("bastion.tools.propose.done", name=inert(args.name, NAME_SHOWN),
                                     n=req.procedure, machine=machine_name(m), who=who), proof=True)


# ── l'historique ──────────────────────────────────────────────────────────


class HistoryArgs(BaseModel):
    machine: str = Field(min_length=1, max_length=200, description=phrase("bastion.tools.args.machine"))
    text: str = Field(default="", max_length=200, description=phrase("bastion.tools.args.history_text"))
    session: int = Field(default=0, ge=0, description=phrase("bastion.tools.args.history_session"))
    command: int = Field(default=0, ge=0, description=phrase("bastion.tools.args.history_command"))


def _session_line(desk: Desk, s: Any) -> str:
    codes = ", ".join(str(c) for c in s.exits) or "—"
    return phrase("bastion.tools.history.session", n=s.id, who=_who(desk, s.who), user=inert(s.user, USER_MAX),
                  origin=origin_words(s.origin), start=_when(desk.frame, s.started),
                  end=_when(desk.frame, s.ended) if s.ended else phrase("bastion.words.open"), codes=codes)


def _command_line(desk: Desk, c: Any, mask: Any = for_model) -> str:
    code = "—" if c.exit_status is None else str(c.exit_status)
    return phrase("bastion.tools.history.command", n=c.id, who=_who(desk, c.who), at=_when(desk.frame, c.at),
                  text=inert(mask(c.text), 400), code=code)


@BASTION.tool("server_history", description=phrase("bastion.tools.history.description"),
              label=phrase("bastion.tools.history.label"), args=HistoryArgs, bundle=BUNDLE, episodes=EPISODES,
              max_calls_per_episode=HISTORY_CALLS, owner_only=True, owned=offered, outside=True, needs="bastion")
async def server_history(args: HistoryArgs, ctx: Any) -> Any:
    desk = desk_of(ctx)
    if isinstance(desk, ToolResult):
        return desk
    h = _find(desk, args.machine)
    if isinstance(h, ToolResult):
        return h
    m, store = h.machine, desk.store
    limit = params_of(desk.frame).shown_chars
    # relu avec le coffre (ADR 0332) : une valeur que quelqu'un a tapée, ou gardée au coffre après coup, ne passe pas ;
    # ce qu'on cherche se cherche dans ce qu'elle lirait (la base n'est pas un oracle de ses secrets)
    people = [desk.person, *(w for x in store.sessions(machine=m.id, limit=HISTORY_MAX) for w in (x.who, x.person))]
    mask = masker_of(desk.hands, m, tuple(dict.fromkeys(people)))
    # qui relit (ADR 0334) : le propriétaire, tout ce qui s'est passé sur sa machine ; une personne qui l'a en
    # partage, ses sessions et celles qu'elle a ouvertes pour elle
    seen_by = None if h.owned else desk.person
    if args.command:
        found = [c for c in store.commands(machine=m.id, limit=500, seen_by=seen_by) if c.id == args.command]
        if not found:
            return refused(phrase("bastion.tools.history.unknown_command", n=args.command))
        c = found[0]
        out = visible(bounded(mask(c.output), limit)) if c.output.strip() else phrase("bastion.tools.act.silent")
        return ToolResult(content=phrase("bastion.tools.history.head", machine=machine_name(m)) + "\n"
                          + _command_line(desk, c, mask) + "\n" + out, floor=FLOOR)
    if args.session:
        s = store.session(args.session)
        if s is None or s.machine != m.id or (seen_by is not None and desk.person not in (s.who, s.person)):
            return refused(phrase("bastion.tools.history.unknown_session", n=args.session))
        rows = list(reversed(store.commands(session=s.id, limit=HISTORY_MAX)))
        room = max(300, limit // max(1, len(rows)))
        lines = [phrase("bastion.tools.history.head", machine=machine_name(m)), _session_line(desk, s)]
        for c in rows:
            lines.append(_command_line(desk, c, mask))
            if c.output.strip():
                lines.append(visible(bounded(mask(c.output), room)))
        return ToolResult(content="\n".join(lines), floor=FLOOR)
    lines = [phrase("bastion.tools.history.head", machine=machine_name(m))]
    if args.text.strip():
        needle = fold(args.text.strip())
        rows = [c for c in store.commands(machine=m.id, limit=500, seen_by=seen_by)
                if needle in fold(mask(c.text))][:HISTORY_MAX]
        lines += [_command_line(desk, c, mask) for c in rows] or [phrase("bastion.tools.history.nothing")]
        return ToolResult(content="\n".join(lines), floor=FLOOR)
    sessions = store.sessions(machine=m.id, limit=HISTORY_MAX, seen_by=seen_by)
    if not sessions:
        lines.append(phrase("bastion.tools.history.nothing"))
    for s in sessions:
        lines.append(_session_line(desk, s))
        for c in reversed(store.commands(session=s.id, limit=5)):
            lines.append("  " + _command_line(desk, c, mask))
    return ToolResult(content="\n".join(lines), floor=FLOOR)


__all__ = ["EPISODES", "FLOOR", "WAIT_MARGIN_S", "Act", "Desk", "EditArgs", "HistoryArgs", "ListArgs",
           "ProcedureArgs", "ProposeArgs", "ReadArgs", "RunArgs", "WriteArgs", "bounded", "came_back", "desk_of",
           "failed_words", "machine_lines", "machine_name", "masker_of", "outcome_lines", "refused", "sensitive_of",
           "server_edit", "server_history", "server_list", "server_procedure", "server_propose", "server_read",
           "server_run", "server_write", "settled", "unsendable"]
