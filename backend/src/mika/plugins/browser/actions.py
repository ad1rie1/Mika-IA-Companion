"""« Accorder 30 min » (ADR 0402) : la personne accepte des gestes et laisse Mika remplir et cliquer sur ce site pendant
une demi-heure, sans carte (``browser.granted``). Jamais ce qui engage : sa carte n'offre pas ce choix. Une demande que
personne ne décide à temps est refusée au nom du délai (``browser.expire``)."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BaseModel, Field

from mika.contracts import browser as c
from mika.contracts import runtime as rt
from mika.kernel.forms import Knob
from mika.kernel.frame import Frame
from mika.kernel.guards import Superseded
from mika.kernel.operate import Decision, Done, Refused
from mika.plugins.browser import BROWSER, BrowserState
from mika.vocab.phrasebook import phrase


class DecideArgs(BaseModel):
    proposal: Annotated[int, Knob(label="Demande", widget="hidden")] = Field(ge=1)
    seen: Annotated[str, Knob(label="Lu", widget="hidden")] = Field(default="", max_length=100)


@BROWSER.action("accorder_30_min", title="Accorder 30 min", args=DecideArgs, emits=[c.GRANTED],
                description="Tel que tu l'as lu : ces gestes partent, et elle peut remplir et cliquer sur ce site pendant "
                            "30 minutes. Payer, envoyer, publier, supprimer ou s'engager te sera toujours demandé.")
def _grant(s: BrowserState, frame: Frame, args: DecideArgs, ctx: Any) -> Done:
    r = s.requests.get(args.proposal)
    if r is None or r.status != rt.WAITING or not c.decides(frame, {"person": r.person}, ctx.by):
        raise Refused("Cette demande n'attend plus ta décision.")
    if r.capability != c.ACT:
        raise Refused("Un geste qui engage ne s'accorde qu'une fois, jamais pour 30 minutes.")
    draft = c.GRANTED.draft(proposal=r.proposal, person=r.person, site=r.site, until=frame.now + c.GRANT_US)
    return Done(drafts=(draft,), guard=rt.still_pending(r.proposal),
                decide=(Decision(r.proposal, True, seen=args.seen),),
                message="Accordé : ses gestes partent, et ce site lui est ouvert pendant 30 minutes.")


@BROWSER.process("browser.expire", wake_on=[rt.EFFECT_PROPOSED, rt.EFFECT_RESOLVED], max_quantum_s=60, priority=60)
class Expire:
    """Une demande sans accord à temps est refusée au nom du délai."""

    def next_due(self, s: BrowserState, frame: Frame, last_run: int | None) -> int | None:
        waiting = [r.expires for r in s.requests.values() if r.status == rt.WAITING and r.expires]
        return max(frame.now, min(waiting)) if waiting else None

    async def run(self, ctx: Any) -> None:
        now = ctx.frame.now
        for r in [r for r in ctx.state.requests.values() if r.status == rt.WAITING and r.expires and r.expires <= now]:
            draft = rt.expiry_draft(phrase("approvals.no_answer"), proposal=r.proposal, capability=r.capability,
                                    owner=c.OWNER, args_json=r.args_json, context=r.context,
                                    about=(r.target,) if r.target else ())
            try:
                await ctx.emit(draft, guard=rt.still_pending(r.proposal), emitter=rt.OWNER)
            except Superseded:  # décidée entre-temps : rien à faire
                continue
