"""Ses actes et ses cartes (ADR 0333) : les capacités du bastion, ce qu'elles montrent à qui décide, ce qu'elles
font faire au serveur, et ce qui en revient au journal.

- **Agir** (``bastion.run``) : une commande, lire ou écrire un fichier, une procédure — exécuté après le commit, par
  le port ``bastion_hands`` (la couche ``app`` : elle seule ouvre les secrets, au dernier moment). Sur accord, une
  carte chez le propriétaire de la machine, et lui seul ; elle offre aussi « Accorder 30 min ». **Une commande
  sensible** a sa capacité à elle (``bastion.sensitive``), même acte, dont la carte n'offre qu'Accorder ou Refuser.
- **Au moment d'agir**, tout se relit : la machine et son propriétaire, son niveau par son tableau de droits — devant
  la personne pour qui elle agit, ou la ligne « elle seule » pour une procédure à son heure (``rights.level_now``) :
  au moins « Sur ton accord » pour un acte accordé, « Seule » sinon —, la machine de rebond de même (« Seule », ou
  « Sur ton accord » quand l'accord vient de son propriétaire, qui est celui de la machine), le compte parmi ceux
  qui lui servent pour cette personne, l'accord de 30 min s'il en tient lieu, la procédure validée telle quelle. Un
  niveau baissé ou une ligne ajoutée entre-temps arrête tout.
- **Ce qui revient au runtime** (le résultat d'un effet, gardé au journal) : des numéros — la session, la commande,
  le code —, ou le code d'un refus. Jamais une sortie : elle est dans la base du bastion, masquée, et l'outil la lit
  là. Puis ``bastion.acted`` : un résumé borné de ce qu'elle a fait (un contenu, l'oubli l'atteint).
- **Proposer une procédure** (``bastion.propose``) : écrite dans la base après le commit, à valider par le
  propriétaire ; une procédure qu'elle change redevient proposée.
- **L'échéance** (``bastion.expire``) : une carte sans réponse à temps est refusée au nom du délai.
- **Taper dans le shell d'une personne** (``OP_TYPE``, ADR 0343) : la même capacité (``bastion.run`` ou
  ``bastion.sensitive``), mais sa carte va à la personne dont c'est le shell (``contracts/bastion.py::decider_key``)
  et n'offre jamais « 30 min » ; au moment de partir, c'est sa présence qui se relit, pas son niveau
  (``presence.typing_refused``) — sans carte, « Tout accepter » de la session doit être encore en place.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from typing import Any

from mika.contracts import bastion as bastion_c
from mika.contracts import identity as identity_c
from mika.contracts import runtime as rt
from mika.contracts.bastion import (
    CAPABILITIES,
    CARDS,
    GRANT_CHOICE,
    MEASURE,
    OP_PROCEDURE,
    OP_READ,
    OP_RUN,
    OP_TYPE,
    OP_WRITE,
    PINNED,
    PROPOSE,
    RUN,
    SENSITIVE,
    steps_digest,
)
from mika.kernel.events import Content
from mika.kernel.faculty import REMOTE
from mika.kernel.guards import Superseded
from mika.kernel.operate import Preview
from mika.plugins.bastion import BASTION, OWNER, BastionState, Request, granted
from mika.plugins.bastion.measures import measure_summary
from mika.plugins.bastion.presence import typing_recheck, typing_refused
from mika.plugins.bastion.rights import accounts_for, level_now
from mika.ports.bastion import (
    ALONE,
    ASK,
    CHAT,
    CUT,
    FAILED,
    GONE,
    GRANT_CARD,
    GRANT_PROCEDURE,
    GRANT_TRUST,
    HER,
    INVISIBLE,
    LEVEL_RANK,
    NO_ACCOUNT,
    NOT_ALLOWED,
    REFUSALS,
    VALIDATED,
    BastionError,
    Machine,
    Order,
    ProcedureChange,
    ProcedureDraft,
    origin_kind,
    person_key,
)
from mika.ports.preprocess import inert
from mika.vocab.episodes import lent_point
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity
from mika.vocab.rights import closeness_of, rights_of

log = logging.getLogger("mika.bastion")

#: ce qu'on lit au plus d'un nom (une machine, une personne, une procédure)
NAME_SHOWN = 120
#: ce qu'une carte montre au plus d'une commande, d'un contenu à écrire
SHOWN_COMMAND, SHOWN_CONTENT = 2_000, 1_500
#: ce qu'un résumé de sa vie garde au plus de ce qu'elle a lancé
SUMMARY_COMMAND = 160
#: au plus tant de commandes d'une procédure montrées sur sa carte
SHOWN_STEPS = 20


def ports_of(ports: Mapping[str, Any]) -> tuple[Any, Any, Any]:
    """La base du bastion, ses mains, et ce qu'elle vit maintenant."""
    frame_of = ports.get("frame")
    return ports.get("bastion"), ports.get("bastion_hands"), (frame_of() if frame_of is not None else None)


def name_of(frame: Any, person: str) -> str:
    """Le nom d'une personne (sa clé), rendu inerte ; sa clé si on ne le sait pas."""
    view = frame.get(identity_c.IDENTITY(person)) if frame is not None and person else None
    return inert(getattr(view, "name", "") or person, NAME_SHOWN)


def machine_of(store: Any, args: Mapping[str, Any]) -> Machine | None:
    """La machine qu'une demande nomme, si elle est encore à son propriétaire ; ``None`` sinon."""
    if store is None:
        return None
    machine = store.machine(rt.arg_int(args, "machine"))
    return machine if machine is not None and machine.owner == str(args.get("owner") or "") else None


def request_of(s: BastionState, args: Mapping[str, Any]) -> Request | None:
    """La demande dont ce sont les arguments (``request`` : son identifiant d'appel)."""
    wanted = str(args.get("request") or "")
    if not wanted:
        return None
    return next((r for r in reversed(s.requests.values()) if r.request == wanted), None)


def _steps(args: Mapping[str, Any]) -> tuple[str, ...]:
    return tuple(str(x) for x in (args.get("steps") or ()))


def edits_of(args: Mapping[str, Any]) -> tuple[tuple[str, str, bool], ...]:
    """Les retouches d'un fichier, telles que la demande les porte : (fragment exact, ce qui le remplace, partout)."""
    out = []
    for e in args.get("edits") or ():
        if isinstance(e, (list, tuple)) and len(e) == 3:
            out.append((str(e[0]), str(e[1]), bool(e[2])))
    return tuple(out)


def _refs(args: Mapping[str, Any]) -> tuple[tuple[str, int], ...]:
    out = []
    for pair in args.get("refs") or ():
        if isinstance(pair, (list, tuple)) and len(pair) == 2 and str(pair[1]).isdigit():
            out.append((str(pair[0]), int(pair[1])))
    return tuple(out)


def _expired(args: Mapping[str, Any], frame: Any) -> bool:
    expires = rt.arg_int(args, rt.EXPIRES)
    return bool(expires) and frame is not None and frame.now > expires


def asker_words(agent: str) -> str:
    """Qui demande, au début du titre d'une carte : elle, ou l'agent (son point de prêt) à qui ses outils sont prêtés
    (ADR 0394)."""
    return phrase("bastion.cards.who_agent", agent=inert(agent, NAME_SHOWN)) if agent else phrase("bastion.cards.who_her")


def title_of(op: str, machine: str, *, sensitive: bool = False, agent: str = "") -> str:
    """Le titre de sa carte : ce qu'elle veut faire (ou l'agent qui se sert de ses outils), et où."""
    if op == OP_TYPE and sensitive:
        return phrase("bastion.cards.title_type_sensitive", machine=machine)
    if op == OP_TYPE:
        return phrase("bastion.cards.title_type", machine=machine)
    if op == OP_READ:
        return phrase("bastion.cards.title_read", machine=machine, who=asker_words(agent))
    if op == OP_WRITE:
        return phrase("bastion.cards.title_write", machine=machine, who=asker_words(agent))
    if op == OP_PROCEDURE:
        return phrase("bastion.cards.title_procedure", machine=machine, who=asker_words(agent))
    return phrase("bastion.cards.title_run", machine=machine, who=asker_words(agent))


def what_lines(store: Any, machine: Machine | None, args: Mapping[str, Any]) -> list[str]:
    """Ce qui partirait, en lignes : la machine et le compte, ce qu'elle lance (tel qu'elle l'a écrit, ses références
    au coffre comprises), par où, et les références au coffre."""
    op = str(args.get("op") or OP_RUN)
    name = inert(machine.name, NAME_SHOWN) if machine is not None else "—"
    user = inert(str(args.get("user") or ""), 64) or "—"
    if op == OP_READ:
        head = phrase("bastion.cards.what_read", machine=name, user=user)
    elif op == OP_WRITE:
        head = phrase("bastion.cards.what_write", machine=name, user=user)
    elif op == OP_PROCEDURE:
        head = phrase("bastion.cards.what_procedure", machine=name, user=user)
    elif op == OP_TYPE:
        head = phrase("bastion.cards.what_type", machine=name, user=user)
    else:
        head = phrase("bastion.cards.what_run", machine=name, user=user)
    lines = [head]
    if op == OP_TYPE:
        lines.append(inert(str(args.get("command") or ""), SHOWN_COMMAND))
    elif op == OP_RUN:
        lines.append(inert(str(args.get("command") or ""), SHOWN_COMMAND))
        if args.get("stdin"):
            lines.append(phrase("bastion.cards.stdin", stdin=inert(str(args.get("stdin")), SHOWN_CONTENT)))
    elif op in (OP_READ, OP_WRITE):
        lines.append(inert(str(args.get("path") or ""), 400))
        edits = edits_of(args)
        if op == OP_WRITE and edits:
            room = max(200, SHOWN_CONTENT // len(edits))
            lines += [phrase("bastion.cards.edit", n=n, old=inert(old, room), new=inert(new, room))
                      + (" " + phrase("bastion.cards.edit_all") if every else "")
                      for n, (old, new, every) in enumerate(edits, 1)]
        elif op == OP_WRITE:
            lines.append(phrase("bastion.cards.content", content=inert(str(args.get("content") or ""),
                                                                        SHOWN_CONTENT)))
    else:
        steps = _steps(args)
        lines.append(phrase("bastion.cards.procedure", name=inert(str(args.get("name") or ""), NAME_SHOWN)))
        lines += [f"{i}. {inert(step, 400)}" for i, step in enumerate(steps[:SHOWN_STEPS], 1)]
        if len(steps) > SHOWN_STEPS:
            lines.append(phrase("bastion.cards.more_steps", n=len(steps) - SHOWN_STEPS))
    via = rt.arg_int(args, "via_session")
    jump = store.machine(rt.arg_int(args, "jump")) if store is not None and args.get("jump") else None
    if via and op == OP_TYPE:
        lines.append(phrase("bastion.cards.in_session", session=via))
    elif via:
        lines.append(phrase("bastion.cards.on_session", session=via))
    elif jump is not None:
        lines.append(phrase("bastion.cards.through", machine=inert(jump.name, NAME_SHOWN)))
    relay = store.relay(rt.arg_int(args, "relay")) if store is not None and args.get("relay") else None
    if relay is not None:
        lines.append(phrase("bastion.cards.by_relay", relay=inert(relay.name, NAME_SHOWN)))
    refs = _refs(args)
    if refs:
        lines.append(phrase("bastion.cards.refs", keys=", ".join(key for key, _ in refs)))
    if args.get("background"):
        lines.append(phrase("bastion.cards.background"))
    if op in (OP_RUN, OP_PROCEDURE) and rt.arg_int(args, "timeout_s"):
        lines.append(phrase("bastion.cards.timeout", seconds=rt.arg_int(args, "timeout_s")))
    elif op == OP_TYPE and rt.arg_int(args, "timeout_s"):
        lines.append(phrase("bastion.cards.type_timeout", seconds=rt.arg_int(args, "timeout_s")))
    return lines


#: deux refus de plus que ceux des mains (``ports/bastion.py::REFUSALS``) : la procédure n'est plus celle qu'on a
#: validée ; la carte a échu
PROCEDURE_CHANGED, EXPIRED_CARD = "procedure_changee", "expiree"
#: les codes de refus qui ont leurs mots (``bastion.refused.*``)
REFUSAL_KEYS = frozenset({*REFUSALS, PROCEDURE_CHANGED, EXPIRED_CARD})


def blocked_of(store: Any, machine: Machine | None, args: Mapping[str, Any], frame: Any, *,
               holding: Any = None) -> str:
    """Ce qui empêcherait l'acte de partir tel quel, en un code : la machine partie, son niveau baissé sous « Sur ton
    accord », le compte parti ou réservé aux personnes, la session de rebond fermée ou coupée, la procédure changée,
    la demande échue. Vide : rien."""
    if store is None or machine is None:
        return GONE
    typing = str(args.get("op") or "") == OP_TYPE  # dans le shell d'une personne : sa présence, pas son niveau
    if machine.level == INVISIBLE if typing else LEVEL_RANK.get(machine.level, 0) < LEVEL_RANK[ASK]:
        return NOT_ALLOWED
    account = store.account(rt.arg_int(args, "account")) if args.get("account") else None
    if account is None or account.machine != machine.id or account.people_only:
        return NO_ACCOUNT
    via = rt.arg_int(args, "via_session")
    held = holding.get(via) if via and holding is not None else None
    if via and (held is None or held.cut):
        return CUT
    if str(args.get("op") or "") == OP_PROCEDURE:
        proc = store.procedure(rt.arg_int(args, "procedure"))
        if proc is None or proc.machine != machine.id or proc.state != VALIDATED \
                or steps_digest(proc.steps) != steps_digest(_steps(args)):
            return PROCEDURE_CHANGED
    if _expired(args, frame):
        return EXPIRED_CARD
    return ""


def agent_lines(args: Mapping[str, Any]) -> list[str]:
    """Ce qu'une carte dit de plus quand un agent la demande : lequel, et que ce que l'acte donne lui revient."""
    agent = lent_point(str(args.get("request") or ""))
    return [phrase("bastion.cards.by_agent", agent=inert(agent, NAME_SHOWN))] if agent else []


def preview_act(args: Mapping[str, Any], ports: Mapping[str, Any]) -> Preview:
    """Exactement ce qui partirait — où, avec quel compte, quoi —, ce que la carte décide, et ce qui l'empêcherait."""
    store, _hands, frame = ports_of(ports)
    machine = machine_of(store, args)
    lines = what_lines(store, machine, args)
    lines += agent_lines(args)
    sensitive = [str(x) for x in (args.get("sensitive") or ())]
    capability = SENSITIVE if sensitive else RUN
    if sensitive:
        lines.append(phrase("bastion.cards.sensitive", rules=inert(", ".join(sensitive), 300)))
    elif str(args.get("op") or "") == OP_TYPE:
        lines.append(phrase("bastion.cards.type_trust"))
    else:
        lines.append(phrase("bastion.cards.thirty"))
    blocked = blocked_of(store, machine, args, frame, holding=ports.get("bastion_sessions"))
    return Preview("\n".join(lines), rt.call_digest(args, PINNED[capability]),
                   phrase(f"bastion.refused.{blocked}") if blocked else "")


#: ce qui accorde un acte : une carte, une procédure validée (``GRANT_CHOICE`` : 30 min) — ``ports/bastion.py::GRANTS``,
#: que la commande garde
CARD_GRANT, DAILY_GRANT = GRANT_CARD, GRANT_PROCEDURE


def granted_by(s: BastionState, frame: Any, args: Mapping[str, Any], req: Request | None) -> tuple[str, str]:
    """Ce qui l'accorde, et qui (sa clé) : ``"carte"`` (une carte acceptée), ``"procedure"`` (une procédure validée
    qui part à son heure, ou que son propriétaire lance depuis Serveurs : ``launched_by``), ``"trente"`` (l'accord de
    30 min qui vaut encore pour cette personne) ; rien : elle agit seule. Une carte et une procédure validée accordent
    aussi ses références « Sur ton accord » ; 30 min, non (ce n'est accordé que pour la machine)."""
    if req is not None and req.approval and req.status == rt.APPROVED:
        return CARD_GRANT, person_key(str(frame.get(identity_c.PERSON(req.by)) or req.by))
    if args.get("launched_by"):
        return DAILY_GRANT, str(args.get("launched_by"))
    if args.get("daily"):
        return DAILY_GRANT, str(args.get("validated_by") or "")
    if args.get("granted"):
        grant = granted(s, rt.arg_int(args, "machine"), str(args.get("person") or ""), frame.now,
                        lent_point(str(args.get("request") or "")))
        return (GRANT_CHOICE, grant.by) if grant is not None else ("", "")
    return "", ""


def order_of(args: Mapping[str, Any], approved: bool, by: str, timeout_s: float, grant: str = "",
             proposal: int = 0, recheck: Callable[[], str] | None = None) -> Order:
    """L'acte tel que la demande le dit ; ``grant`` : ce qui l'accorde (``granted_by``), que ses commandes gardent ;
    ``proposal`` : la demande ; ``recheck`` : ce qui se relit juste avant d'écrire dans un shell (``OP_TYPE``)."""
    origin = str(args.get("origin") or CHAT)
    return Order(machine=rt.arg_int(args, "machine"), op=str(args.get("op") or OP_RUN),
                 account=rt.arg_int(args, "account"), origin=origin if origin_kind(origin) else CHAT,
                 person=str(args.get("person") or ""), command=str(args.get("command") or ""),
                 stdin=str(args.get("stdin") or ""), path=str(args.get("path") or ""),
                 content=str(args.get("content") or ""), procedure=rt.arg_int(args, "procedure"),
                 steps=_steps(args), via_session=rt.arg_int(args, "via_session"), jump=rt.arg_int(args, "jump"),
                 relay=rt.arg_int(args, "relay"),
                 refs=_refs(args), sensitive=tuple(str(x) for x in (args.get("sensitive") or ())),
                 granted_by=by, grant=grant, approved=approved, timeout_s=timeout_s,
                 background=bool(args.get("background")), proposal=proposal, recheck=recheck,
                 offset=max(1, rt.arg_int(args, "offset")), limit=rt.arg_int(args, "limit"),
                 room=rt.arg_int(args, "room"), edits=edits_of(args))


def result_text(ok: bool, refused: str, session: int, commands: Sequence[int], exit_status: int | None,
                background: bool) -> str:
    """Ce qu'un acte rend au runtime : le code d'un refus d'abord, puis des numéros ; fait mais coupé ensuite (une
    commande tapée, ADR 0343), le code de la coupure en numéro (``coupee=1``)."""
    parts = [] if ok else [refused or FAILED]
    if ok and refused:
        parts.append(f"{refused}=1")
    parts.append(f"session={int(session)}")
    if commands:
        parts.append(f"commande={int(commands[-1])}")
    if exit_status is not None:
        parts.append(f"code={int(exit_status)}")
    if background:
        parts.append("fond=1")
    return " ".join(parts)


def still_allowed(store: Any, frame: Any, machine: Machine, args: Mapping[str, Any], how: str, *,
                  holding: Any = None) -> str:
    """L'acte relu au moment de partir, par le tableau de droits (``rights.level_now``) : son niveau sur la machine,
    sur la machine de rebond, et le compte ; ce qu'elle tape dans le shell d'une personne, par sa présence
    (``presence.typing_refused`` : ``holding``, le registre des sessions ouvertes). Vide : il part ; sinon le code du
    refus."""
    if str(args.get("op") or "") == OP_TYPE:
        return typing_refused(store, frame, holding, machine, args, how)
    person = person_key(str(args.get("person") or machine.owner))
    rights, close = rights_of(frame.env), closeness_of(frame.env, frame)
    alone = bool(args.get("daily")) and not args.get("launched_by")  # une procédure à son heure : elle seule
    level = level_now(store, rights, machine, person, frame, alone=alone, close=close)
    approved = how in (CARD_GRANT, DAILY_GRANT)
    allowed = LEVEL_RANK.get(level, 0) >= LEVEL_RANK[ASK] if how else level == ALONE
    if not allowed or (args.get("sensitive") and not approved):
        return NOT_ALLOWED
    if args.get("jump"):  # le rebond est un acte sur sa machine : elle y agit seule, ou sur l'accord de son propriétaire
        jump = store.machine(rt.arg_int(args, "jump"))
        through = level_now(store, rights, jump, person, frame, alone=alone, close=close) if jump is not None else ""
        if jump is None or not (through == ALONE or (through == ASK and approved and jump.owner == machine.owner)) \
                or not accounts_for(store, jump, person):
            return NOT_ALLOWED
    account = rt.arg_int(args, "account")
    if account and all(a.id != account for a in accounts_for(store, machine, person)):
        return NO_ACCOUNT
    return ""


async def act(args: Mapping[str, Any], context: str, ports: Mapping[str, Any]) -> tuple[bool, str]:
    """Un acte sur une machine, relu au moment de partir : la machine, son niveau, l'accord qui en tient lieu."""
    store, hands, frame = ports_of(ports)
    if store is None or hands is None or frame is None:
        return False, result_text(False, FAILED, 0, (), None, False)
    machine = machine_of(store, args)
    if machine is None:
        return False, result_text(False, GONE, 0, (), None, False)
    s: BastionState = frame.state(OWNER)
    req = request_of(s, args)
    how, by = granted_by(s, frame, args, req)
    holding = ports.get("bastion_sessions")
    refused = still_allowed(store, frame, machine, args, how, holding=holding)
    if refused:
        return False, result_text(False, refused, 0, (), None, False)
    blocked = blocked_of(store, machine, {**args, rt.EXPIRES: 0}, frame, holding=holding)
    if blocked:
        return False, result_text(False, blocked, 0, (), None, False)
    recheck = None
    if str(args.get("op") or "") == OP_TYPE:
        recheck = typing_recheck(store, ports.get("frame"), holding, machine, args, how)
        if not how:  # « Tout accepter » de sa session : la personne l'a voulu
            how, by = GRANT_TRUST, person_key(str(args.get("person") or ""))
    timeout_s = float(rt.arg_int(args, "timeout_s") or 120)
    outcome = await hands.act(frame, order_of(args, how in (CARD_GRANT, DAILY_GRANT), by, timeout_s, how,
                                              req.proposal if req is not None else 0, recheck))
    return outcome.ok, result_text(outcome.ok, outcome.refused, outcome.session, outcome.commands,
                                   outcome.exit_status, outcome.background)


@BASTION.capability("run", description=phrase("bastion.cards.run_capability"), preview=preview_act, slots=REMOTE)
async def run(args: Mapping[str, Any], context: str, ports: Mapping[str, Any]) -> tuple[bool, str]:
    return await act(args, context, ports)


@BASTION.capability("sensitive", description=phrase("bastion.cards.sensitive_capability"), preview=preview_act,
                    slots=REMOTE)
async def run_sensitive(args: Mapping[str, Any], context: str, ports: Mapping[str, Any]) -> tuple[bool, str]:
    return await act(args, context, ports)


# ── proposer une procédure ──────────────────────────────────────────────────


def preview_propose(args: Mapping[str, Any], ports: Mapping[str, Any]) -> Preview:
    """La procédure qu'elle propose : sa machine, son nom, ses commandes ; à valider par le propriétaire."""
    store, _hands, _frame = ports_of(ports)
    machine = machine_of(store, args)
    steps = _steps(args)
    lines = [phrase("bastion.cards.propose", name=inert(str(args.get("name") or ""), NAME_SHOWN),
                    machine=inert(machine.name, NAME_SHOWN) if machine is not None else "—")]
    lines += [f"{i}. {inert(step, 400)}" for i, step in enumerate(steps[:SHOWN_STEPS], 1)]
    blocked = phrase(f"bastion.refused.{GONE}") if machine is None else ""
    return Preview("\n".join(lines), rt.call_digest(args, PINNED[PROPOSE]), blocked)


@BASTION.capability("propose", description=phrase("bastion.cards.propose_capability"), preview=preview_propose)
async def propose(args: Mapping[str, Any], context: str, ports: Mapping[str, Any]) -> tuple[bool, str]:
    """Une procédure proposée (ou changée, qui redevient proposée), écrite dans la base : à valider."""
    store, _hands, _frame = ports_of(ports)
    machine = machine_of(store, args)
    if machine is None:
        return False, result_text(False, GONE, 0, (), None, False)
    daily = args.get("daily_at")
    try:
        if args.get("procedure"):
            proc = store.edit_procedure(rt.arg_int(args, "procedure"), ProcedureChange(
                name=str(args.get("name") or "") or None, steps=_steps(args),
                account=rt.arg_int(args, "account") or None, why=str(args.get("why") or "") or None), HER)
        else:
            proc = store.add_procedure(machine.id, ProcedureDraft(
                name=str(args.get("name") or ""), steps=_steps(args), account=rt.arg_int(args, "account"),
                daily_at=int(daily) if isinstance(daily, int) and daily >= 0 else None,
                why=str(args.get("why") or "")), HER)
    except BastionError as exc:
        log.info("bastion : une procédure proposée n'a pas pris : %s", exc)
        return False, result_text(False, GONE, 0, (), None, False)
    return True, f"procedure={proc.id}"


# ── ce qui revient au journal ───────────────────────────────────────────────


def _what(store: Any, req: Request, args: Mapping[str, Any]) -> str:
    """Ce qu'elle a fait, borné, tel que la base le garde (masqué, ses références comprises, jamais leurs valeurs)."""
    if req.op == OP_READ:
        return phrase("bastion.acted.read", path=inert(str(args.get("path") or ""), SUMMARY_COMMAND))
    if req.op == OP_WRITE:
        return phrase("bastion.acted.write", path=inert(str(args.get("path") or ""), SUMMARY_COMMAND))
    if req.op == OP_PROCEDURE:
        return phrase("bastion.acted.procedure", name=inert(str(args.get("name") or ""), NAME_SHOWN))
    if req.op == OP_TYPE:  # dans la session de la personne : sa commande à elle, pas la dernière de la session
        text = typed_text(store, req) or str(args.get("command") or "")
        return phrase("bastion.acted.typed", what=inert(text, SUMMARY_COMMAND))
    kept = store.commands(session=req.session, limit=1) if req.session else []
    text = kept[0].text if kept else str(args.get("command") or "")
    return inert(text, SUMMARY_COMMAND)


def typed_row(store: Any, req: Request) -> Any:
    """La commande qu'elle a tapée dans la session d'une personne (``Request.command``), telle que la base la garde
    (masquée) ; ``None`` : rien de tapé."""
    if not req.session or not req.command or store is None:
        return None
    return next((c for c in store.commands(session=req.session, who=HER, limit=200) if c.id == req.command), None)


def typed_text(store: Any, req: Request) -> str:
    row = typed_row(store, req)
    return row.text if row is not None else ""


@BASTION.effect(rt.EFFECT_EXECUTED)
async def _done(ev: Any, ports: Mapping[str, Any]) -> list[Any] | None:
    """Ce qu'elle a fait revient au journal : un résumé borné et la référence de la session — jamais une sortie,
    jamais une valeur."""
    store, _hands, frame = ports_of(ports)
    if frame is None or store is None:
        return None
    s: BastionState = frame.state(OWNER)
    req = s.requests.get(ev.data.proposal)
    if req is None or req.capability not in CARDS:
        return None
    if req.capability == MEASURE:  # un ping, un scan (ADR 0392) : ce qui a répondu est dans la base, pas ici
        code, _, _ = str(ev.data.result or "").partition(" ")
        summary = measure_summary(store, req, bastion_c.result_of(ev.data.result or "").get("mesure", 0),
                                  bool(ev.data.ok), "" if ev.data.ok else code)
        return [bastion_c.ACTED.draft(proposal=req.proposal, machine=0, owner=req.owner, person=req.person,
                                      ok=bool(ev.data.ok),
                                      summary=Content.of(summary[:500], level=int(Sensitivity.PERSONAL)),
                                      dedupe_key=f"bastion-fait:{req.proposal}")]
    args = rt.proposal_args(req.args_json)
    machine = store.machine(req.machine)
    name = inert(machine.name, NAME_SHOWN) if machine is not None else "—"
    got = bastion_c.result_of(ev.data.result or "")
    what = _what(store, replace(req, session=got.get("session", 0) or req.session,
                                command=got.get("commande", 0) or req.command), args)
    if ev.data.ok:
        summary = phrase("bastion.acted.ok", machine=name, what=what, code=got.get("code", "—"))
    else:
        refused = str(ev.data.result or "").partition(" ")[0]
        summary = phrase("bastion.acted.failed", machine=name, what=what,
                         why=phrase(f"bastion.refused.{refused}") if refused in REFUSAL_KEYS else refused[:40])
    return [bastion_c.ACTED.draft(proposal=req.proposal, machine=req.machine, owner=req.owner, person=req.person,
                                  session=got.get("session", 0), ok=bool(ev.data.ok),
                                  summary=Content.of(summary[:500], level=int(Sensitivity.PERSONAL)),
                                  dedupe_key=f"bastion-fait:{req.proposal}")]


# ── l'échéance ──────────────────────────────────────────────────────────────


@BASTION.process("bastion.expire", wake_on=[rt.EFFECT_PROPOSED, rt.EFFECT_RESOLVED], max_quantum_s=60, priority=60)
class Expire:
    """Une carte sans accord à temps est refusée au nom du délai (elle le saura comme un refus)."""

    def next_due(self, s: BastionState, frame: Any, last_run: int | None) -> int | None:
        waiting = [r.expires for r in s.requests.values() if r.status == rt.WAITING and r.expires]
        return max(frame.now, min(waiting)) if waiting else None

    async def run(self, ctx: Any) -> None:
        now = ctx.frame.now
        for r in [r for r in ctx.state.requests.values() if r.status == rt.WAITING and r.expires and r.expires <= now]:
            draft = rt.expiry_draft(phrase("approvals.no_answer"), proposal=r.proposal, capability=r.capability,
                                    owner=OWNER, args_json=r.args_json, context=r.context,
                                    about=(r.decider,) if r.decider else ())
            try:
                await ctx.emit(draft, guard=rt.still_pending(r.proposal), emitter=rt.OWNER)
            except Superseded:  # décidée entre-temps : rien à faire ; toute autre panne remonte, la santé la voit
                continue


__all__ = ["CAPABILITIES", "CARD_GRANT", "DAILY_GRANT", "EXPIRED_CARD", "NAME_SHOWN", "PROCEDURE_CHANGED",
           "REFUSAL_KEYS", "Expire", "act", "agent_lines", "asker_words", "blocked_of", "granted_by", "machine_of", "name_of", "order_of",
           "ports_of", "preview_act", "preview_propose", "propose", "request_of", "result_text", "run",
           "run_sensitive", "still_allowed", "title_of", "typed_row", "typed_text", "what_lines"]
