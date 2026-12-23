"""Les procédures à heure fixe (ADR 0333) : une procédure validée par le propriétaire de sa machine, à qui il a donné
une heure, part chaque jour à cette heure (l'heure locale de sa vie).

- **Ce qui la règle** : ``bastion.scheduled`` (posé par ``actions`` : valider, donner une heure, retirer), avec
  l'empreinte de ses commandes telles qu'elles ont été validées.
- **Au moment de partir**, tout se relit dans la base : la procédure est-elle toujours validée, à la même heure, avec
  les mêmes commandes, et la machine à au moins « Sur ton accord » par la ligne « elle seule » de son tableau de
  droits (``rights.at_work`` : une ligne « la nuit → La connaît » l'arrête) ? Sinon elle ne part pas et sort de l'horaire
  (``daily_at = -1``) : une commande changée se revalide avant de repartir. Validée avec son heure, l'accord est
  celui du propriétaire : elle part sans carte, ses commandes sensibles comprises (il les a validées telles quelles).
- **Un serveur arrêté à son heure** : en retard de moins que ``late_us``, elle part encore ; au-delà, elle attend le
  lendemain.
- Personne n'est en face : ce qu'elle a donné reste dans la base (l'historique de la machine) ; pas d'alerte.
- **Lancée à la demande** par le propriétaire depuis Serveurs (« Lancer », ``app/domains/bastion/api/procedures.py``) :
  la même demande (``run_payload``, ``proposal_of``), sans carte — son geste est l'accord —, ``launched_by`` à sa
  place de ``daily`` : elle ne touche pas à l'horaire.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from mika.contracts import bastion as bastion_c
from mika.contracts import runtime as rt
from mika.contracts.bastion import OP_PROCEDURE, RUN, references, sensitive, start_of, steps_digest
from mika.kernel.clock import next_local
from mika.kernel.events import Content
from mika.plugins.bastion import BASTION, BastionState, Daily, params_of
from mika.plugins.bastion.cards import title_of
from mika.plugins.bastion.rights import at_work
from mika.ports.bastion import ASK, LEVEL_RANK, PROCEDURE, VALIDATED
from mika.ports.preprocess import inert
from mika.ports.relays import way_to
from mika.vocab.privacy import Sensitivity
from mika.vocab.rights import closeness_of, rights_of

log = logging.getLogger("mika.bastion")


def due_of(d: Daily, tz: Any) -> int:
    """Son prochain départ : la première fois que l'horloge locale affiche son heure après qu'elle a été réglée, ou
    après son dernier départ."""
    return int(next_local(max(d.since, d.last), d.daily_at // 60, d.daily_at % 60, tz))


def judged(hands: Any, frame: Any, machine: Any, steps: Any) -> list[list[Any]] | None:
    """Ses références au coffre dans les commandes d'une procédure, jugées quand elle travaille seule, pour le
    propriétaire de la machine : au moins « Sur ton accord » (la validation en tient lieu), et à lui ; ``None`` si
    l'une ne passe pas."""
    keys = references("\n".join(steps))
    if not keys:
        return []
    if hands is None:
        return None
    judged = hands.references(frame, machine.owner, keys, None, "")
    out: list[list[Any]] = []
    for key in keys:
        ref = judged.get(key)
        if ref is None or not ref.entry or LEVEL_RANK.get(ref.level, 0) < LEVEL_RANK[ASK] \
                or (ref.level == ASK and ref.owner != machine.owner):
            return None
        out.append([key, ref.entry])
    return out


def run_payload(store: Any, hands: Any, frame: Any, machine: Any, proc: Any, *, request: str, timeout_s: int,
                launched_by: str = "", relays: Any = None) -> dict[str, Any] | None:
    """Ce que fait partir une procédure validée, au nom du propriétaire de sa machine : à son heure (``launched_by``
    vide : ``daily``), ou lancée par lui (``launched_by`` : sa clé) — ses commandes, son compte, ses références au coffre
    jugées, les règles sensibles qu'elles touchent (sa validation vaut accord), et le relais par où la machine se joint (``relays`` : les relais branchés, ADR 0392).
    ``None`` : une référence au coffre
    qu'elle ne peut plus prendre."""
    refs = judged(hands, frame, machine, proc.steps)
    if refs is None:
        return None
    account = proc.account or next((a.id for a in store.accounts(machine.id) if not a.people_only), 0)
    rules = store.sensitive_rules(machine.id)
    start = start_of(params_of(frame).start)
    hits = dict.fromkeys(hit for step in proc.steps for hit in sensitive(
        step, added=[r.pattern for r in rules if not r.removed], removed=[r.pattern for r in rules if r.removed],
        start=start))
    payload: dict[str, Any] = {
        "machine": machine.id, "owner": machine.owner, "person": machine.owner, "target": "",
        "op": OP_PROCEDURE, "account": account, "procedure": proc.id, "name": proc.name,
        "steps": list(proc.steps), "via_session": 0, "jump": 0,
        "relay": way_to(machine.routes, relays.since if relays is not None else lambda _n: 0) or 0, "refs": refs, "sensitive": list(hits),
        "granted": False, "background": False, "timeout_s": timeout_s, "origin": PROCEDURE,
        "daily": not launched_by, "validated_by": proc.validated_by, "request": request}
    if launched_by:
        payload["launched_by"] = launched_by
    payload["_apercu"] = rt.call_digest(payload, bastion_c.PINNED[RUN])
    return payload


def proposal_of(payload: dict[str, Any], machine: Any) -> Any:
    """La demande qui la fait partir, sans carte (l'accord est déjà là), à écrire au nom du runtime."""
    return rt.EFFECT_PROPOSED.draft(
        capability=RUN, owner=bastion_c.OWNER, args_json=json.dumps(payload, ensure_ascii=False, sort_keys=True),
        summary=Content.of(title_of(OP_PROCEDURE, inert(machine.name, 120))[:400], level=int(Sensitivity.PERSONAL)),
        approval=False, context=f"bastion:{machine.id}", about=(), dedupe_key=f"bastion-{payload['request']}")


def _off(d: Daily, by: str = "") -> Any:
    return bastion_c.SCHEDULED.draft(procedure=d.procedure, machine=d.machine, owner=d.owner, daily_at=-1, by=by)


@BASTION.process("bastion.procedures", wake_on=[bastion_c.SCHEDULED, rt.EFFECT_PROPOSED], max_quantum_s=60,
                 priority=60)
class Procedures:
    """Une procédure validée part à son heure, relue dans la base ; changée ou plus validée, elle sort de
    l'horaire."""

    def next_due(self, s: BastionState, frame: Any, last_run: int | None) -> int | None:
        if not s.schedule:
            return None
        tz = frame.env.tz_of(frame.root)
        return max(frame.now, min(due_of(d, tz) for d in s.schedule.values()))

    async def run(self, ctx: Any) -> None:
        frame = ctx.frame
        store = ctx.ports.get("bastion")
        if store is None:
            return
        tz = frame.env.tz_of(frame.root)
        late = params_of(frame).late_us
        for d in list(ctx.state.schedule.values()):
            due = due_of(d, tz)
            if due > frame.now:
                continue
            proc = store.procedure(d.procedure)
            machine = store.machine(d.machine)
            level = at_work(rights_of(frame.env), machine, close=closeness_of(frame.env, frame)) \
                if machine is not None else ""
            if proc is None or machine is None or proc.state != VALIDATED or proc.daily_at != d.daily_at \
                    or steps_digest(proc.steps) != d.digest or machine.owner != d.owner \
                    or LEVEL_RANK.get(level, 0) < LEVEL_RANK[ASK]:
                await ctx.emit(_off(d))
                continue
            if frame.now - due > late:  # trop tard : demain (on le note comme un départ manqué)
                await ctx.emit(bastion_c.SCHEDULED.draft(procedure=d.procedure, machine=d.machine, owner=d.owner,
                                                         daily_at=d.daily_at, digest=d.digest, by=d.by))
                continue
            payload = run_payload(store, ctx.ports.get("bastion_hands"), frame, machine, proc,
                                  request=f"heure:{proc.id}:{due}", timeout_s=params_of(frame).background_s,
                                  relays=ctx.ports.get("bastion_relays"))
            if payload is None:  # une référence au coffre qu'elle ne peut plus prendre : pas aujourd'hui
                log.info("bastion : la procédure %s n'est pas partie (une référence au coffre refusée)", proc.id)
                await ctx.emit(bastion_c.SCHEDULED.draft(procedure=d.procedure, machine=d.machine, owner=d.owner,
                                                         daily_at=d.daily_at, digest=d.digest, by=d.by))
                continue
            await ctx.emit(proposal_of(payload, machine), emitter=rt.OWNER)


__all__ = ["Procedures", "due_of", "judged", "proposal_of", "run_payload"]
