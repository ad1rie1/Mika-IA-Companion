"""Ce que le propriétaire d'une machine décide de ce que Mika y fait (ADR 0333) : les actions (``@BASTION.action``), au
nom de qui agit (``ctx.by``), que la carte du chat appelle (« Accorder 30 min ») et que l'API par personne appellera
(``moi.bastion.<action>``, lot C).

- **Seul son propriétaire en décide** : un partage, même Administrer, ne décide ni d'un accord ni d'une procédure
  (ADR 0331). Une demande qui n'attend plus, ou celle d'un autre, est refusée.
- **Accorder 30 min** (``accorder_30_min``) : la demande est acceptée, et toute la machine lui est accordée une
  demi-heure (``bastion.granted``) — jamais une commande sensible, dont la carte n'offre pas ce choix. Si la demande a
  été décidée ailleurs pendant ce temps, rien ne s'écrit.
- **Les procédures** : valider (telle que son propriétaire l'a lue — ``seen``, l'empreinte de ses commandes et de son
  compte, comme une carte ; une autre : refusé —, sur ce compte, qu'elle garde ; son heure, si elle en a une, la met à
  l'horaire), donner ou retirer une heure, retirer la validation. Une procédure changée (ses commandes, son compte)
  redevient proposée (la base le tient) et sort de l'horaire à son heure suivante (``schedule``).
- **Lier un fil** (``lier_fil``, ADR 0343) : le fil de travail du mode pro que son terminal ouvre devient celui de la
  machine, pour l'adresse de qui agit (``bastion.strand_bound``) — sa machine ou une qu'on lui partage, que Mika ne
  lui voit pas Invisible. Ce qu'elle tape dans son shell se décide par lui seul, jamais pour 30 minutes.
"""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Any

from pydantic import BaseModel, Field

from mika.contracts import bastion as bastion_c
from mika.contracts import identity as identity_c
from mika.contracts import runtime as rt
from mika.contracts import transcript as transcript_c
from mika.contracts.bastion import GRANT_US, OP_TYPE, RUN, steps_digest
from mika.kernel.forms import Knob
from mika.kernel.frame import Frame
from mika.kernel.operate import Decision, Done, Refused
from mika.plugins.bastion import BASTION, BastionState, Request
from mika.plugins.bastion.presence import visible_to
from mika.plugins.bastion.rights import reach
from mika.ports.bastion import VALIDATED, Account, BastionError, Procedure, ProcedureChange, person_key
from mika.vocab.episodes import lent_point


def person_of(frame: Frame, by: str) -> str:
    """La personne derrière l'adresse qui agit (sa clé), telle que l'identité la relie maintenant."""
    return person_key(str(frame.get(identity_c.PERSON(by)) or by))


def handles_of(frame: Frame, by: str) -> set[str]:
    """Les adresses de la personne qui agit : ce qu'une demande nomme pour qui en décide."""
    return {by, *(frame.get(identity_c.HANDLES(person_of(frame, by))) or ())}


def waiting_for(s: BastionState, frame: Frame, by: str, proposal: int) -> Request:
    """Une demande qui attend, dont qui agit décide, et qui est le propriétaire de la machine."""
    req = s.requests.get(proposal)
    if req is None or req.status != rt.WAITING or not req.approval or not req.decider \
            or req.decider not in handles_of(frame, by) or person_of(frame, by) != req.owner:
        raise Refused("Cette demande n'attend plus ta décision.")
    return req


class DecideArgs(BaseModel):
    proposal: Annotated[int, Knob(label="Demande", widget="hidden")] = Field(ge=1)
    seen: Annotated[str, Knob(label="Lu", widget="hidden")] = Field(default="", max_length=100)


@BASTION.action("accorder_30_min", title="Accorder 30 min", args=DecideArgs, emits=[bastion_c.GRANTED],
                description="Tel que tu l'as lu : cette commande part, et toute la machine lui est accordée pendant "
                            "30 minutes — sauf une commande sensible, qui te sera toujours demandée.")
def _grant(s: BastionState, frame: Frame, args: DecideArgs, ctx: Any) -> Done:
    req = waiting_for(s, frame, ctx.by, args.proposal)
    if req.op == OP_TYPE:
        raise Refused("Ce qu'elle tape dans ton shell s'accepte une commande à la fois, ou par « Tout accepter » dans "
                      "ton terminal — jamais pour 30 minutes.")
    if req.capability != RUN:
        raise Refused("Une commande sensible ne s'accorde qu'une fois, jamais pour 30 minutes.")
    draft = bastion_c.GRANTED.draft(proposal=req.proposal, machine=req.machine, owner=req.owner,
                                    by=person_of(frame, ctx.by), until=frame.now + GRANT_US, person=req.person,
                                    agent=lent_point(req.request))
    return Done(drafts=(draft,), guard=rt.still_pending(req.proposal),
                decide=(Decision(req.proposal, True, seen=args.seen),),
                message="Accordé : la commande part, et la machine lui est ouverte pendant 30 minutes.")


# ── les procédures ──────────────────────────────────────────────────────────


class ProcedureArgs(BaseModel):
    procedure: Annotated[int, Knob(label="Procédure", widget="hidden")] = Field(ge=1)


class ValidateArgs(ProcedureArgs):
    #: l'empreinte de ce que son propriétaire a lu (``procedure_seen``) : une autre, et rien n'est validé
    seen: Annotated[str, Knob(label="Lu", widget="hidden")] = Field(default="", max_length=100)


class HourArgs(ProcedureArgs):
    #: minutes après minuit, heure locale ; -1 : à la demande seulement
    daily_at: Annotated[int, Knob(label="Chaque jour à (minutes après minuit, -1 : à la demande)", lo=-1,
                                  hi=24 * 60 - 1)] = -1


def _mine(frame: Frame, ctx: Any, procedure: int) -> tuple[Any, Procedure]:
    """La base, et une procédure d'une machine dont qui agit est le propriétaire."""
    store = ctx.ports.get("bastion")
    if store is None:
        raise Refused("Le bastion n'est pas branché sur ce serveur.")
    proc = store.procedure(procedure)
    machine = store.machine(proc.machine) if proc is not None else None
    if proc is None or machine is None:
        raise Refused("Cette procédure n'existe plus.")
    if machine.owner != person_of(frame, ctx.by):
        raise Refused("Seul le propriétaire de la machine décide de ses procédures.")
    return store, proc


def account_of(store: Any, proc: Procedure) -> Account | None:
    """Le compte sur lequel elle partirait : le sien, sinon le premier dont Mika peut se servir."""
    accounts = store.accounts(proc.machine)
    if proc.account:
        return next((a for a in accounts if a.id == proc.account), None)
    return next((a for a in accounts if not a.people_only), None)


def procedure_seen(store: Any, proc: Procedure) -> str:
    """L'empreinte de ce que son propriétaire lit avant de la valider (ADR 0333) : ses commandes et son compte (son
    numéro, son identifiant, son entrée du coffre). Une commande ou un compte changés la changent."""
    account = account_of(store, proc)
    shown = [list(proc.steps), [account.id, account.user, account.entry] if account is not None else None]
    return hashlib.sha256(json.dumps(shown, ensure_ascii=False).encode()).hexdigest()[:24]


def _scheduled(proc: Procedure, owner: str, by: str) -> Any:
    """Ce que l'horaire en sait : à son heure si elle est validée et en a une, sinon hors de l'horaire."""
    on = proc.state == VALIDATED and proc.daily_at is not None
    return bastion_c.SCHEDULED.draft(procedure=proc.id, machine=proc.machine, owner=owner,
                                     daily_at=proc.daily_at if on else -1,
                                     digest=steps_digest(proc.steps) if on else "", by=by)


@BASTION.action("valider_procedure", title="Valider cette procédure", args=ValidateArgs,
                emits=[bastion_c.SCHEDULED],
                description="Telle que tu l'as lue : elle pourra la lancer (sur ton accord, ou seule selon son niveau) "
                            "et, si elle a une heure, elle partira chaque jour à cette heure. Une commande ou un compte "
                            "changés devront être revalidés.")
def _validate(s: BastionState, frame: Frame, args: ValidateArgs, ctx: Any) -> Done:
    store, proc = _mine(frame, ctx, args.procedure)
    if args.seen != procedure_seen(store, proc):
        raise Refused("Cette procédure a changé depuis ta lecture (ses commandes ou son compte) : relis-la avant de "
                      "la valider.")
    account = account_of(store, proc)
    if account is None or account.people_only:
        raise Refused("Cette procédure n'a pas de compte d'où partir (aucun, ou réservé aux personnes) : choisis-en "
                      "un, puis valide-la.")
    by = person_of(frame, ctx.by)
    try:
        proc = store.validate_procedure(proc.id, by, account=account.id)
    except BastionError as exc:
        raise Refused(str(exc)) from None
    owner = store.machine(proc.machine).owner
    return Done(drafts=(_scheduled(proc, owner, by),), message="Validée.")


@BASTION.action("heure_procedure", title="Donner une heure à cette procédure", args=HourArgs,
                emits=[bastion_c.SCHEDULED],
                description="Chaque jour à cette heure (validée, elle part d'elle-même) ; -1 : à la demande seulement.")
def _hour(s: BastionState, frame: Frame, args: HourArgs, ctx: Any) -> Done:
    store, proc = _mine(frame, ctx, args.procedure)
    by = person_of(frame, ctx.by)
    try:
        proc = store.edit_procedure(proc.id, ProcedureChange(daily_at=args.daily_at), by)
    except BastionError as exc:
        raise Refused(str(exc)) from None
    owner = store.machine(proc.machine).owner
    return Done(drafts=(_scheduled(proc, owner, by),),
                message="Elle partira chaque jour à cette heure." if proc.daily_at is not None
                else "Elle ne part plus qu'à la demande.")


@BASTION.action("retirer_procedure", title="Retirer la validation", args=ProcedureArgs, emits=[bastion_c.SCHEDULED],
                description="Elle redevient proposée : ni lancée, ni à son heure, tant que tu ne la revalides pas.")
def _withdraw(s: BastionState, frame: Frame, args: ProcedureArgs, ctx: Any) -> Done:
    store, proc = _mine(frame, ctx, args.procedure)
    by = person_of(frame, ctx.by)
    try:
        proc = store.withdraw_procedure(proc.id, by)
    except BastionError as exc:
        raise Refused(str(exc)) from None
    owner = store.machine(proc.machine).owner
    return Done(drafts=(_scheduled(proc, owner, by),), message="Validation retirée.")


# ── le fil d'une machine (ADR 0343) ─────────────────────────────────────────


class BindArgs(BaseModel):
    machine: Annotated[int, Knob(label="Machine", widget="hidden")] = Field(ge=1)
    strand: Annotated[str, Knob(label="Fil", widget="hidden")] = Field(
        min_length=1, max_length=transcript_c.STRAND_MAX, pattern=r"^[A-Za-z0-9_-]+$")


@BASTION.action("lier_fil", title="Lier ce fil à la machine", args=BindArgs, emits=[bastion_c.STRAND_BOUND],
                description="Ce fil de travail devient celui de la machine pour toi : dans ton terminal ouvert dessus, "
                            "elle y lit ton écran et tape dans ton shell, sur ton accord.")
def _bind(s: BastionState, frame: Frame, args: BindArgs, ctx: Any) -> Done:
    store = ctx.ports.get("bastion")
    if store is None:
        raise Refused("Le bastion n'est pas branché sur ce serveur.")
    seen = frame.get(identity_c.IDENTITY(ctx.by))
    if not (seen.authenticated and seen.operator):  # le fil d'une machine est un fil du mode pro (ADR 0164)
        raise Refused("Le fil d'une machine est un fil du mode pro, réservé aux opérateurs.")
    machine = store.machine(args.machine)
    person = person_of(frame, ctx.by)
    if machine is None or not reach(store, machine, person):
        raise Refused("Cette machine n'existe pas, ou elle n'est ni à toi ni partagée avec toi.")
    if not visible_to(store, frame, machine, person):
        raise Refused("Sur cette machine, son niveau pour toi est Invisible (ton réglage ou celui de son "
                      "propriétaire) : pas de fil.")
    draft = bastion_c.STRAND_BOUND.draft(handle=ctx.by, strand=args.strand, machine=machine.id)
    return Done(drafts=(draft,), message="Ce fil est celui de la machine.")


__all__ = ["BindArgs", "DecideArgs", "HourArgs", "ProcedureArgs", "ValidateArgs", "account_of", "handles_of",
           "person_of", "procedure_seen", "waiting_for"]
