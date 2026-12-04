"""Les procédures du bastion (ADR 0333), dans le vrai noyau composé, sur un client SSH factice
(``tests/fixtures/bastion_world``).

- elle **propose** (``server_propose``) : la procédure est dans la base, « proposée », et ne part pas ;
- seul le **propriétaire** de la machine la valide (ni la personne qui l'a en partage, ni un opérateur) ;
- validée, elle se **lance à la demande** (seule selon le niveau, ses commandes l'une après l'autre, arrêtées à la
  première qui échoue ; sur une carte au niveau « Sur ton accord ») ;
- une commande **changée** la ramène à « proposée » : elle ne part plus, ni à la demande ni à son heure, avant d'être
  revalidée ;
- à **heure fixe** : chaque jour à l'heure que le propriétaire lui donne, sans carte (sa validation en tient lieu),
  dans une session « procédure » ; pas de veille, pas d'alerte.
"""

from __future__ import annotations

import asyncio

from mika.contracts import bastion as bastion_c
from mika.contracts import runtime as rt
from mika.contracts.bastion import RIGHTS_SORT, BastionRule, machine_resource
from mika.plugins.bastion.actions import procedure_seen
from mika.ports.bastion import HER, KNOWS, PROCEDURE, PROPOSED, VALIDATED, ProcedureChange
from mika.runtime.operations import perform
from mika.vocab.access import SELF, Table
from mika.vocab.rights import Rights
from tests.fixtures.bastion_world import (
    JULIEN,
    LEA,
    World,
    ask,
    everything,
    last_request,
    live,
    no_secret,
    pending,
)
from tests.fixtures.bastion_world import tool_said as said_last


def form(values: dict[str, str], fixed: dict[str, str] | None = None) -> dict[str, list[str]]:
    out = {"_champs": [k for k in values if not k.startswith("_")], **{k: [v] for k, v in values.items()}}
    if fixed:
        out["_fixes"] = list(fixed)
        out.update({k: [v] for k, v in fixed.items()})
    return out


async def propose(w: World, machine: str, steps: list[str], *, name: str = "Mise à jour", change: int = 0) -> str:
    args = {"machine": machine, "name": name, "steps": steps, "why": "pour la garder à jour"}
    if change:
        args["procedure"] = change
    w.script.calls = {"propose": ("server_propose", args)}
    await ask(w, LEA, "propose une procédure")
    return said_last(w.llm)


async def launch(w: World, machine: str, procedure: str, who: str = LEA) -> str:
    w.script.calls = {"procédure": ("server_procedure", {"machine": machine, "procedure": procedure})}
    await ask(w, who, "lance la procédure")
    return said_last(w.llm)


async def validate(w: World, procedure: int, by: str = LEA, *, seen: str | None = None):
    """Valider ce qu'on a lu (ADR 0333) : l'empreinte de ses commandes et de son compte, telle que la fiche la montre."""
    read = procedure_seen(w.store, w.store.procedure(procedure)) if seen is None else seen
    return await perform(w.kernel, "bastion.valider_procedure",
                         form({}, {"procedure": str(procedure), "seen": read}), by=by)


def test_she_proposes_the_owner_alone_validates_then_it_runs_on_demand(tmp_path):
    async def scenario(w: World):
        said = await propose(w, "nas", ["echo un", "fail", "echo trois"])
        (proc,) = w.store.procedures(w.machines["nas"])
        early = await launch(w, "nas", "Mise à jour")
        julien = await validate(w, proc.id, JULIEN)
        operator = await validate(w, proc.id, "user_1")
        done = await validate(w, proc.id, LEA)
        ran = await launch(w, "nas", str(proc.id))
        await asyncio.sleep(1)
        return w, said, proc, early, julien, operator, done, ran, w.store.procedure(proc.id), last_request(w.kernel)

    w, said, proc, early, julien, operator, done, ran, now, req = live(tmp_path, scenario)
    assert f"Proposée : « Mise à jour » (n° {proc.id})" in said and proc.state == PROPOSED
    assert proc.proposed_by == HER and proc.steps == ("echo un", "fail", "echo trois")
    assert "n'est pas validée" in early
    assert not julien.ok and not operator.ok and done.ok and now.state == VALIDATED and now.validated_by == LEA
    # arrêtée à la première qui échoue
    assert [c for _h, c, _s in w.ssh.sent] == ["echo un", "fail"]
    assert req.status == rt.ANSWERED and "Fait sur « NAS de la maison »" in ran
    assert len(w.store.commands(session=req.session)) == 2


def test_on_her_word_a_procedure_goes_through_a_card_and_a_sensitive_step_through_its_own(tmp_path):
    async def scenario(w: World):
        await propose(w, "web", ["echo un"], name="Douce")
        await propose(w, "web", ["rm -rf /srv/cache"], name="Rude")
        soft, rough = w.store.procedures(w.machines["web"])
        for proc in (soft, rough):
            await validate(w, proc.id)
        asked = await launch(w, "web", "Douce")
        cards = await w.port.approval_cards(LEA)
        for proposal in pending(w.kernel):
            await w.port.decide_card(LEA, proposal, False, "")
        await asyncio.sleep(1)
        sensitive = await launch(w, "web", "Rude")
        return w, asked, cards, sensitive

    w, asked, cards, sensitive = live(tmp_path, scenario)
    assert "rien n'est encore parti" in asked and cards[0]["choices"] == [bastion_c.GRANT_CHOICE]
    assert "Une commande sensible" in sensitive and not w.ssh.sent


def test_a_changed_command_takes_it_back_to_proposed_until_revalidated(tmp_path):
    async def scenario(w: World):
        await propose(w, "nas", ["echo un"])
        (proc,) = w.store.procedures(w.machines["nas"])
        await validate(w, proc.id)
        read = procedure_seen(w.store, w.store.procedure(proc.id))
        changed = await propose(w, "nas", ["echo un", "echo deux"], change=proc.id)
        after = w.store.procedure(proc.id)
        stale = await validate(w, proc.id, seen=read)  # ce qu'il avait lu n'est plus ce qui partirait (ADR 0333)
        unchanged = w.store.procedure(proc.id).state
        refused = await launch(w, "nas", str(proc.id))
        await validate(w, proc.id)
        ran = await launch(w, "nas", str(proc.id))
        await asyncio.sleep(1)
        return w, changed, after, (stale, unchanged), refused, ran

    w, changed, after, (stale, unchanged), refused, ran = live(tmp_path, scenario)
    assert not stale.ok and "relis-la" in stale.message and unchanged == PROPOSED
    assert "Proposée" in changed and after.state == PROPOSED and after.steps == ("echo un", "echo deux")
    assert "n'est pas validée" in refused
    assert "Fait sur" in ran and [c for _h, c, _s in w.ssh.sent] == ["echo un", "echo deux"]


def test_at_its_hour_it_leaves_every_day_without_a_card_and_a_change_stops_it(tmp_path):
    async def scenario(w: World):
        await propose(w, "web", ["echo chaque jour", "rm -rf /tmp/vieux"])  # au niveau « Sur ton accord »
        (proc,) = w.store.procedures(w.machines["web"])
        await validate(w, proc.id)
        hour = await perform(w.kernel, "bastion.heure_procedure",
                             form({"daily_at": str(15 * 60)}, {"procedure": str(proc.id)}), by=LEA)
        stolen = await perform(w.kernel, "bastion.heure_procedure",
                               form({"daily_at": str(16 * 60)}, {"procedure": str(proc.id)}), by=JULIEN)
        await asyncio.sleep(65 * 60)  # 15 h 05
        first = list(w.ssh.sent)
        req = last_request(w.kernel)
        session = w.store.session(req.session)
        await asyncio.sleep(24 * 3600)  # le lendemain, 15 h 05
        second = list(w.ssh.sent)
        w.store.edit_procedure(proc.id, ProcedureChange(steps=("echo autre chose",)), LEA)
        await asyncio.sleep(24 * 3600)  # changée : elle ne part plus
        state = w.kernel.mind.frame().state(bastion_c.OWNER)
        return w, hour, stolen, first, req, session, second, list(w.ssh.sent), state, pending(w.kernel), \
            everything(w.kernel)

    w, hour, stolen, first, req, session, second, third, state, waiting, journal = live(tmp_path, scenario)
    assert hour.ok and not stolen.ok
    assert [c for _h, c, _s in first] == ["echo chaque jour", "rm -rf /tmp/vieux"]
    assert req.daily and not req.approval and req.status == rt.ANSWERED and not waiting
    assert session.origin == PROCEDURE and session.person == LEA
    assert len(second) == 4 and third == second
    assert not state.schedule  # sortie de l'horaire : elle se revalide
    assert "Sur « Serveur web » : la procédure « Mise à jour » (code 0)." in journal
    no_secret(journal)


def test_at_its_hour_a_line_her_alone_knows_it_keeps_it_from_leaving(tmp_path):
    """Son tableau compte à l'heure aussi : une ligne « elle seule → La connaît » sur la machine l'arrête, même validée
    (``rights.at_work``)."""
    tables: dict[str, Table[BastionRule]] = {}

    async def scenario(w: World):
        await propose(w, "web", ["echo chaque jour"])
        (proc,) = w.store.procedures(w.machines["web"])
        await validate(w, proc.id)
        await perform(w.kernel, "bastion.heure_procedure",
                      form({"daily_at": str(15 * 60)}, {"procedure": str(proc.id)}), by=LEA)
        tables[machine_resource(w.machines["web"])] = Table[BastionRule](
            lines=(BastionRule(who=(SELF,), level=KNOWS),), default=BastionRule())
        await asyncio.sleep(65 * 60)  # 15 h 05
        return w, w.kernel.mind.frame().state(bastion_c.OWNER), pending(w.kernel)

    w, state, waiting = live(tmp_path, scenario, rights=Rights(tables={RIGHTS_SORT: tables}))
    assert not w.ssh.sent and not waiting
    assert not state.schedule  # sortie de l'horaire
