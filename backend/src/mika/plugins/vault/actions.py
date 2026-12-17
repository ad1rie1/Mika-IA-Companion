"""Ce que le propriétaire d'une entrée décide de ce que Mika demande (ADR 0329) : les actions de la console
(``@VAULT.action``), au nom de qui agit (``ctx.by``), que l'API par personne appelle (``moi.vault.<action>``).

- **Seul qui en décide** (son adresse est celle de la demande, ``_decider`` : le propriétaire de l'entrée) : jamais un
  opérateur à sa place (ADR 0329). Une demande qui n'attend plus, ou celle d'un autre, est refusée.
- **Les trois issues d'une carte « faire passer »** (``vault.pass``) : la refuser (``refuser``), l'accepter — une carte à
  usage limité (``accepter``) —, ou **partager durablement** (``partager_durablement``) : l'entrée est partagée à la
  personne (Utiliser, ou Modifier), puis la demande est acceptée — la carte lui va alors comme à qui l'a déjà. Si la
  demande a été décidée ailleurs pendant ce temps, le partage posé se retire (``Done.undo``, ADR 0321).
- Accepter ou refuser une app (``vault.link``) ou un usage (``vault.use``) passe par les mêmes ``accepter`` et
  ``refuser``.
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BaseModel, Field

from mika.contracts import identity as identity_c
from mika.contracts import runtime as rt
from mika.contracts.vault import PASS
from mika.kernel.forms import Knob
from mika.kernel.frame import Frame
from mika.kernel.operate import Decision, Done, Refused
from mika.kernel.translate import localized
from mika.plugins.vault import VAULT, Request, VaultState
from mika.plugins.vault.rights import has_account
from mika.ports.vault import SHARES, USE, VIA_CHAT, Act, VaultError


def person_of(frame: Frame, by: str) -> str:
    """La personne derrière l'adresse qui agit (sa clé), telle que l'identité la relie maintenant."""
    return str(frame.get(identity_c.PERSON(by)) or by)


def handles_of(frame: Frame, by: str) -> set[str]:
    """Les adresses de la personne qui agit : ce qu'une demande nomme pour qui en décide."""
    return {by, *(frame.get(identity_c.HANDLES(person_of(frame, by))) or ())}


def waiting_for(s: VaultState, frame: Frame, by: str, proposal: int) -> Request:
    """Une demande qui attend, dont qui agit décide."""
    req = s.requests.get(proposal)
    if req is None or req.status != rt.WAITING or not req.approval or not req.decider \
            or req.decider not in handles_of(frame, by):
        raise Refused("Cette demande n'attend plus ta décision.")
    return req


class DecideArgs(BaseModel):
    proposal: Annotated[int, Knob(label="Demande", widget="hidden")] = Field(ge=1)
    seen: Annotated[str, Knob(label="Lu", widget="hidden")] = Field(default="", max_length=100)


class ShareArgs(DecideArgs):
    level: Annotated[str, Knob(label="Partagée pour", choices=SHARES)] = USE


@VAULT.action("accepter", title="Accepter ce qu'elle demande", args=DecideArgs, emits=[],
              description="Tel que tu l'as lu : la carte part (24 h), l'app est acceptée, ou cet usage-là part.")
def _accept(s: VaultState, frame: Frame, args: DecideArgs, ctx: Any) -> Done:
    req = waiting_for(s, frame, ctx.by, args.proposal)
    return Done(decide=(Decision(req.proposal, True, seen=args.seen),), message="Accepté, tel que tu l'as lu.")


@VAULT.action("refuser", title="Refuser ce qu'elle demande", args=DecideArgs, emits=[],
              description="Rien ne part ; elle le saura.")
def _refuse(s: VaultState, frame: Frame, args: DecideArgs, ctx: Any) -> Done:
    req = waiting_for(s, frame, ctx.by, args.proposal)
    return Done(decide=(Decision(req.proposal, False, note=localized("refusé")),), message="Refusé : rien n'est parti.")


@VAULT.action("partager_durablement", title="Partager durablement ce qu'elle veut faire passer", args=ShareArgs,
              emits=[], description="L'entrée est partagée à la personne jusqu'à ce que tu retires le partage ; "
                                    "la carte lui va comme à qui l'a déjà.")
async def _share(s: VaultState, frame: Frame, args: ShareArgs, ctx: Any) -> Done:
    req = waiting_for(s, frame, ctx.by, args.proposal)
    if req.capability != PASS or not req.entry or not req.person:
        raise Refused("Seule une entrée qu'elle veut faire passer se partage ainsi.")
    store = ctx.ports.get("vault")
    if store is None:
        raise Refused("Le coffre n'est pas branché sur ce serveur.")
    if not has_account(frame, req.person):
        raise Refused("Un partage va à une personne qui a un compte : celle-ci n'en a pas.")
    act = Act(req.owner, VIA_CHAT)
    already = store.shares(entry=req.entry, person=req.person)
    try:
        made = store.share(req.owner, req.person, args.level, act, entry=req.entry)
    except VaultError as exc:
        raise Refused(str(exc)) from None

    async def undo() -> None:
        """La demande a été décidée ailleurs pendant ce temps : le partage qu'on vient de poser se retire."""
        store.unshare(made.id, act)

    return Done(decide=(Decision(req.proposal, True, seen=args.seen),),
                message="Partagé durablement : l'entrée est dans son coffre jusqu'à ce que tu retires le partage.",
                undo=None if already else undo)


__all__ = ["DecideArgs", "ShareArgs", "handles_of", "person_of", "waiting_for"]
