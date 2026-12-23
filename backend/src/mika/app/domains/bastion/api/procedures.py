"""Les procédures d'une machine et les accords de Mika (ADR 0333) : ce qu'on y décide depuis Serveurs.

- **Les procédures** : qui administre la machine en écrit, en modifie (une commande ou le compte changés la ramènent à
  « proposée »), en supprime (audité ``moi.serveur_procedure_ecrite``) ; son propriétaire seul la valide — telle qu'il
  l'a lue (``seen`` : l'empreinte que rend la procédure, ses commandes et son compte ; une autre : 409, ADR 0333) —,
  lui donne une heure ou la lui retire, et retire une validation — par les actions de son plugin
  (``bastion.valider_procedure``, ``heure_procedure``, ``retirer_procedure``), auditées comme faites depuis son
  espace (``moi.<action>``), qui la mettent à son horaire.
  Une procédure écrite ici est proposée, comme celle qu'elle propose : son propriétaire la valide ensuite.
- **Les accords** : une demande de Mika sur une machine se décide par son seul propriétaire (ADR 0331 : Administrer ne
  la donne pas) — ce qu'elle tape dans un shell, par la personne dont c'est le shell, sans « 30 min » (ADR 0343) —,
  telle qu'il l'a lue (``seen`` : l'empreinte que rend ``GET …/accords``) — Accorder, « Accorder 30
  min » (``trente`` : l'action ``bastion.accorder_30_min``, jamais pour une commande sensible), Refuser. La même carte
  est dans le chat : y répondre suffit.
- **Lancer** une procédure validée, à la demande : son propriétaire seul ; son geste est l'accord (ADR 0333 : une
  procédure validée vaut accord pour ses commandes, les sensibles comprises). Elle part par Mika, comme à son heure
  (``plugins/bastion/schedule.py::run_payload``), dans une session « procédure » ; il faut donc que Mika soit au moins
  « Sur ton accord » sur la machine. « Valider et lancer » : ``valider`` avec ``lancer``.
- **Ses lancements** (``GET …/procedures/<p>``) : ce que le journal en garde (ses dernières demandes), d'où ils sont
  partis (à son heure, lancée par son propriétaire, sur la carte d'un accord), leur issue et leur session.
"""

from __future__ import annotations

from typing import Any

from mika.app.domains.bastion.api.shapes import procedure_json, who_json
from mika.app.domains.bastion.api.write import gesture, refused
from mika.app.domains.bastion.reach import admin_machine, me_key, number, opened_machine, reads_all, store_of
from mika.app.me.api import Call, Denied, done, form, missing
from mika.app.me.common import millis
from mika.contracts import runtime as rt
from mika.contracts import self_ as self_c
from mika.contracts.bastion import CAPABILITIES, GRANT_CHOICE, OP_PROCEDURE, OP_TYPE, OWNER, RUN, decider_key
from mika.kernel.events import Origin
from mika.kernel.translate import spoken
from mika.plugins.bastion import params_of
from mika.plugins.bastion.cards import REFUSAL_KEYS
from mika.plugins.bastion.schedule import proposal_of, run_payload
from mika.ports.bastion import (
    ASK,
    COMMAND_MAX,
    LEVEL_RANK,
    LEVEL_WORDS,
    NAME_MAX,
    REASON_MAX,
    STEPS_MAX,
    VALIDATED,
    BastionError,
    ProcedureChange,
    ProcedureDraft,
)
from mika.runtime import decisions
from mika.runtime.operations import audit
from mika.vocab.phrasebook import phrase

#: l'action de son plugin qui fait chaque décision du propriétaire sur une procédure
ACTIONS = {"valider": "bastion.valider_procedure", "heure": "bastion.heure_procedure",
           "retirer": "bastion.retirer_procedure"}
GRANT_ACTION = "bastion.accorder_30_min"
DECISIONS = ("accept", GRANT_CHOICE, "refuse")
#: ce qu'une procédure montre au plus de ses derniers lancements
RUNS_SHOWN = 20
#: où en est un lancement, en mots
RUN_WORDS = {rt.WAITING: "attend un accord", rt.APPROVED: "en cours", rt.ANSWERED: "faite", rt.FAILED: "échouée",
             rt.REFUSED: "refusée", rt.EXPIRED: "sans réponse"}


def _procedure(call: Call) -> tuple[Any, Any, str]:
    """Une procédure d'une machine qu'elle voit, sa machine et son accès ; sinon introuvable."""
    proc = store_of(call).procedure(number(call.request.path_params["procedure"]))
    if proc is None:
        raise missing()
    machine, access = opened_machine(call, proc.machine)
    return proc, machine, access


def _steps(call: Call) -> tuple[str, ...]:
    return tuple(call.strings("steps", limit=STEPS_MAX, size=COMMAND_MAX))


def _daily(call: Call) -> int | None:
    raw = call.data.get("daily_at")
    if raw is None or raw == -1:
        return None
    if not isinstance(raw, int) or isinstance(raw, bool) or not 0 <= raw < 24 * 60:
        raise Denied(400, "« daily_at » : des minutes après minuit (0 à 1439), ou -1.", {"daily_at": "0 à 1439"})
    return raw


async def create(call: Call) -> dict[str, Any]:
    """``POST …/machines/<n>/procedures/creer`` : ``name``, ``steps`` ; ``account``, ``daily_at``, ``why`` — proposée,
    à valider par son propriétaire."""
    m, _access = admin_machine(call, call.request.path_params["machine"])
    draft = ProcedureDraft(name=call.arg("name", limit=NAME_MAX), steps=_steps(call),
                           account=call.number("account", 0, 0, 10**18), daily_at=_daily(call),
                           why=call.arg("why", limit=REASON_MAX))

    async def make() -> dict[str, Any]:
        try:
            p = store_of(call).add_procedure(m.id, draft, me_key(call))
        except BastionError as exc:
            raise refused(exc) from None
        accounts = {a.id: a for a in store_of(call).accounts(m.id)}
        await gesture(call, "procedure_ecrite", m.id)
        return {"ok": True, "message": f"« {p.name} » écrite : à valider.", "procedure": procedure_json(call, p, accounts)}

    return await call.once(make)


async def edit(call: Call) -> dict[str, Any]:
    """``POST …/procedures/<p>/modifier`` : son nom, ses commandes, son compte, sa raison — une commande ou le compte
    changés la ramènent à « proposée ». Son heure se règle par ``…/heure``."""
    proc, m, _access = _procedure(call)
    admin_machine(call, m.id)
    if "daily_at" in call.data:
        raise Denied(400, "L'heure se règle à part (…/heure), par son propriétaire.", {"daily_at": "à part"})
    change = ProcedureChange(name=call.arg("name", limit=NAME_MAX) if "name" in call.data else None,
                             steps=_steps(call) if "steps" in call.data else None,
                             account=call.number("account", 0, 0, 10**18) if "account" in call.data else None,
                             why=call.arg("why", limit=REASON_MAX) if "why" in call.data else None)
    try:
        p = store_of(call).edit_procedure(proc.id, change, me_key(call))
    except BastionError as exc:
        raise refused(exc) from None
    accounts = {a.id: a for a in store_of(call).accounts(m.id)}
    await gesture(call, "procedure_ecrite", m.id)
    return {"ok": True, "message": "Enregistrée.", "procedure": procedure_json(call, p, accounts)}


async def delete(call: Call) -> dict[str, Any]:
    """``POST …/procedures/<p>/supprimer`` : à qui administre la machine."""
    proc, m, _access = _procedure(call)
    admin_machine(call, m.id)
    store_of(call).drop_procedure(proc.id)
    await gesture(call, "procedure_ecrite", m.id)
    return {"ok": True, "message": f"« {proc.name} » supprimée."}


async def _decide(call: Call, what: str, **values: Any) -> dict[str, Any]:
    proc, m, _access = _procedure(call)
    if m.owner != me_key(call):
        raise Denied(403, "Seul le propriétaire de la machine décide de ses procédures.")
    fixed = {"procedure": str(proc.id)}
    if "seen" in values:  # ce qu'il a lu : un champ caché de l'action, comme pour un accord
        fixed["seen"] = str(values.pop("seen") or "")
        if not fixed["seen"]:
            raise Denied(400, "« seen » : l'empreinte de la procédure que tu as lue.", {"seen": "valeur requise"})
    outcome = await call.act(ACTIONS[what], form(fixed=fixed, **values))
    return done(outcome)


async def validate(call: Call) -> dict[str, Any]:
    """``POST …/procedures/<p>/valider`` : ``seen``, l'empreinte de la procédure lue (ses commandes et son compte) —
    elle a changé depuis : 409, rien n'est validé ; à son heure si elle en a une. ``lancer`` : « Valider et lancer »,
    elle part aussitôt validée."""
    got = await _decide(call, "valider", seen=call.arg("seen", limit=100))
    if not call.flag("lancer") or not got.get("ok"):
        return got
    return await _launch(call, spoken("« {name} » validée et lancée : sa session paraît dans Sessions."))


async def launch(call: Call) -> dict[str, Any]:
    """``POST …/procedures/<p>/lancer`` : son propriétaire la lance, validée, telle qu'elle est (son geste est
    l'accord) ; elle part par Mika — qui doit être au moins « Sur ton accord » sur la machine — dans une session
    « procédure ». Rend la demande (``proposal``) : sa session paraît dans le direct (``serveurs``)."""
    return await _launch(call, spoken("« {name} » lancée : sa session paraît dans Sessions."))


async def _launch(call: Call, said: str) -> dict[str, Any]:
    """Lancer une procédure ; ``said`` : ce qu'on en répond (« {name} », son nom)."""
    proc, m, _access = _procedure(call)
    me = me_key(call)
    if m.owner != me:
        raise Denied(403, "Seul le propriétaire de la machine lance ses procédures.")
    if proc.state != VALIDATED:
        raise Denied(409, f"« {proc.name} » n'est pas validée : valide-la d'abord.")
    her = self_c.name_of(call.frame.get(self_c.PERSONA))
    if LEVEL_RANK.get(m.level, 0) < LEVEL_RANK[ASK]:
        raise Denied(409, f"{her} est « {LEVEL_WORDS.get(m.level, m.level)} » sur cette machine : une procédure part "
                          "par elle, à partir de « Sur ton accord ».")

    async def run() -> dict[str, Any]:
        frame = call.frame
        stamp = call.nonce() or f"{call.kernel.mind.clock.now()}"
        payload = run_payload(store_of(call), call.port("bastion_hands"), frame, m, proc,
                              request=f"lance:{proc.id}:{stamp}", timeout_s=params_of(frame).background_s,
                              launched_by=me, relays=call.port("bastion_relays"))
        if payload is None:
            raise Denied(409, f"Une de ses commandes cite une entrée du coffre que {her} ne peut pas prendre ici.")
        commit = await call.kernel.mind.append([proposal_of(payload, m)], emitter=rt.OWNER,
                                               correlation=f"bastion:lancer:{proc.id}", origin=Origin.EXTERNAL)
        await audit(call.kernel, "moi.serveur_procedure", by=call.me.handle, subject_kind="machine", subject=str(m.id))
        return {"ok": True, "message": said.format(name=proc.name),
                "proposal": commit.seqs[0] if commit.seqs else 0, "deduped": bool(commit.deduped)}

    return await call.once(run)


def _run_json(call: Call, req: Any, m: Any, me: str) -> dict[str, Any]:
    """Un lancement : quand, d'où (à son heure, lancée par son propriétaire, sur une carte ou seule), où il en est, sa
    session (si elle la relit), son code."""
    args = rt.proposal_args(req.args_json)
    launched_by = str(args.get("launched_by") or "")
    how = "heure" if req.daily else "lancee" if launched_by else "carte" if req.approval else "seule"
    why = phrase(f"bastion.refused.{req.why}") if req.why in REFUSAL_KEYS else ""
    sees = reads_all(m, me) or me == req.person
    return {"proposal": req.proposal, "at": millis(req.at), "done_at": millis(req.done_at), "how": how,
            "by": who_json(call, launched_by) if launched_by else None,
            "status": req.status, "status_label": RUN_WORDS.get(req.status, req.status), "ok": req.status == rt.ANSWERED,
            "why": why, "session": req.session if sees else 0, "exit_status": req.exit_status}


async def read_one(call: Call) -> dict[str, Any]:
    """``GET …/serveurs/procedures/<p>`` : la procédure et ses derniers lancements (ce que le journal en garde)."""
    proc, m, _access = _procedure(call)
    me = me_key(call)
    accounts = {a.id: a for a in store_of(call).accounts(m.id)}
    state = call.frame.state(OWNER)
    runs = [r for r in state.requests.values() if r.procedure == proc.id and r.op == OP_PROCEDURE
            and r.machine == m.id]
    runs.sort(key=lambda r: -r.at)
    return {"procedure": procedure_json(call, proc, accounts),
            "runs": [_run_json(call, r, m, me) for r in runs[:RUNS_SHOWN]]}


async def hour(call: Call) -> dict[str, Any]:
    """``POST …/procedures/<p>/heure`` : ``daily_at`` (minutes après minuit ; -1 : à la demande seulement)."""
    at = _daily(call)
    return await _decide(call, "heure", daily_at=-1 if at is None else at)


async def withdraw(call: Call) -> dict[str, Any]:
    """``POST …/procedures/<p>/retirer`` : la validation retirée, elle redevient proposée."""
    return await _decide(call, "retirer")


async def decide(call: Call) -> dict[str, Any]:
    """``POST …/serveurs/accords/<id>/decider`` : ``decision`` (``accept``, ``trente``, ``refuse``) et ``seen`` (pour
    accepter) — par le propriétaire de la machine seul (403 sinon), sur ce qu'il a lu : ce qui partirait a changé
    depuis, ou ne peut plus partir tel quel, rien ne part (409)."""
    proposal = number(call.request.path_params["accord"])
    state = call.frame.state(OWNER)
    req = state.requests.get(proposal)
    me = me_key(call)
    if req is None or req.capability not in CAPABILITIES or req.status != rt.WAITING or not req.approval \
            or me not in (req.owner, req.person):
        raise missing()
    if decider_key(rt.proposal_args(req.args_json)) != me:
        raise Denied(403, "Seule la personne dont c'est le shell décide de ce qu'elle y tape." if req.op == OP_TYPE
                     else "Seul le propriétaire de la machine décide de ce qu'elle y fait.")
    decision = call.arg("decision", limit=20)
    if decision not in DECISIONS:
        raise Denied(400, "« decision » : accept, trente ou refuse.", {"decision": "accept, trente ou refuse"})
    seen = call.arg("seen", limit=100)
    if decision != "refuse" and not seen:
        raise Denied(400, "« seen » : l'empreinte de ce que tu as lu.", {"seen": "valeur requise"})
    if decision == GRANT_CHOICE and req.op == OP_TYPE:
        raise Denied(400, "Ce qu'elle tape dans ton shell s'accepte une commande à la fois, jamais pour 30 minutes.",
                     {"decision": "accept ou refuse"})
    if decision == GRANT_CHOICE and req.capability != RUN:
        raise Denied(400, "Une commande sensible ne s'accorde qu'une fois, jamais pour 30 minutes.",
                     {"decision": "accept ou refuse"})

    async def run() -> dict[str, Any]:
        if decision == GRANT_CHOICE:
            outcome = await call.act(GRANT_ACTION, form(fixed={"proposal": str(proposal), "seen": seen}))
            if not outcome.ok:
                raise Denied(409, outcome.message)
            return {"ok": True, "status": decisions.APPROVED, "deduped": outcome.deduped, "message": outcome.message}
        got = await decisions.decide(call.kernel.mind, call.kernel.ports, proposal, decision == "accept",
                                     by=call.me.handle, seen=seen,
                                     note="" if decision == "accept" else "refusé depuis Serveurs")
        if got.status == decisions.UNKNOWN:
            raise missing()
        if got.status in (decisions.CHANGED, decisions.BLOCKED):
            raise Denied(409, got.message)
        await audit(call.kernel, "moi.serveur_accord", by=call.me.handle, subject_kind="machine",
                    subject=str(req.machine))
        return {"ok": True, "status": got.status, "deduped": False,
                "message": "Accordé : elle y va." if got.status == decisions.APPROVED else "Refusé : rien ne partira."}

    return await call.once(run)


__all__ = ["ACTIONS", "DECISIONS", "GRANT_ACTION", "RUNS_SHOWN", "RUN_WORDS", "create", "decide", "delete", "edit", "hour",
           "launch", "read_one", "validate", "withdraw"]
