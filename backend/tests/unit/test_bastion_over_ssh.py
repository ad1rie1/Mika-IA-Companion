"""Le bastion de bout en bout sur une vraie machine SSH (ADR 0331–0333) : le vrai noyau composé, ses vraies mains
(``app/domains/bastion/hands.py``) et le vrai client SSH, contre la machine lancée dans le processus des tests
(``tests/fixtures/ssh_servers.py`` : asyncssh, sans réseau), sur une vraie boucle.

Léa demande une commande sur une machine « Sur ton accord » : une carte, et rien n'est parti ; elle l'accorde ; la
commande part sur la machine, le secret du compte ouvert au dernier moment ; ce qui revient (le mot de passe brut, en
base64, en hexadécimal) est masqué dans la base, dans l'enregistrement et dans ce qu'elle relit ; la session et la
commande sont rangées ; rien de secret dans le journal, les prompts ni les traces.
"""

from __future__ import annotations

import asyncio
import base64
import gzip

from mika.adapters.ssh.client import AsyncSshClient
from mika.adapters.ssh.routes import ServerRoute
from mika.contracts import bastion as bastion_c
from mika.contracts import runtime as rt
from mika.contracts.bastion import MASK
from mika.ports.bastion import ASK, HER, KNOWS, ROUTE_SERVER, MachineDraft
from mika.ports.vault import VIA_WEB, Act, EntryDraft
from mika.sim.clock import SimClock
from tests.fixtures.bastion_world import (
    LEA,
    ask,
    everything,
    last_request,
    make,
    pending,
    prompts,
    run,
    started,
)
from tests.fixtures.mika import AFTERNOON
from tests.fixtures.ssh_servers import PASSWORD, USER, serve_machines

RAW = PASSWORD.encode()
#: le secret du compte sous les formes où la machine le rend
FORMS = (PASSWORD, base64.b64encode(RAW).decode(), RAW.hex())


def clean(*texts: str) -> None:
    for text in texts:
        for form in FORMS:
            assert form not in text


async def settled(w, limit_s: float = 20.0):
    """La demande, une fois faite (ou ratée) : le travail part après le commit de l'accord."""
    for _ in range(int(limit_s / 0.05)):
        req = last_request(w.kernel)
        if req is not None and req.status in rt.FINAL:
            return req
        await asyncio.sleep(0.05)
    raise AssertionError(f"la commande n'a pas fini : {last_request(w.kernel)}")


async def test_on_her_accord_a_command_runs_on_a_real_machine_and_comes_back_masked(tmp_path):
    async with serve_machines(tmp_path / "ssh") as m:
        w = make(tmp_path, SimClock(AFTERNOON), AsyncSshClient(),
                 lambda ok: ServerRoute(local_ok=True, local=(), server_ports=()))
        async with started(w, seeded=False):
            entry = w.vault.create(LEA, EntryDraft(name="Compte témoin", key="temoin", login=USER, secret=PASSWORD,
                                                   level=KNOWS), Act(LEA, VIA_WEB))
            machine = w.store.add_machine(LEA, MachineDraft(name="Machine témoin", key="temoin", host=m.a.host,
                                                            port=m.a.port, routes=(ROUTE_SERVER,), level=ASK))
            w.store.add_account(machine.id, USER, entry.id)
            w.store.saw_host_key(machine.id, m.a.algorithm, m.a.fingerprint)
            w.store.confirm_host_key(machine.id, m.a.fingerprint, LEA)

            asked = await run(w, LEA, "temoin", "montre-secret")
            (proposal,) = pending(w.kernel)
            cards = await w.port.approval_cards(LEA)
            before = w.store.sessions(machine=machine.id)
            await w.port.decide_card(LEA, proposal, True, cards[0]["digest"])
            req = await settled(w)
            await ask(w, LEA, "alors ?")
            reread = next(r for r in reversed(w.llm.calls) if r.role == "reply")
            seen = "\n".join([reread.system_stable, reread.system_volatile, *(str(x.content) for x in reread.messages)])
            session = w.store.session(req.session)
            (command,) = w.store.commands(session=req.session)
            recordings = [gzip.decompress(p.read_bytes()).decode(errors="replace")
                          for p in (tmp_path / "bastion").rglob("*.gz")]
            journal, read, traces = everything(w.kernel), prompts(w.llm), "\n".join(w.traces)

    assert "rien n'est encore parti" in asked and not before
    assert len(cards) == 1 and cards[0]["choices"] == [bastion_c.GRANT_CHOICE]
    assert req.status == rt.ANSWERED and req.exit_status == 0 and req.by == LEA
    assert session.who == HER and session.person == LEA and session.route == ROUTE_SERVER
    assert session.ended and session.exits == (0,) and session.recording
    assert command.text == "montre-secret" and command.exit_status == 0 and command.granted_by == LEA
    assert f"brut {MASK}" in command.output and f"base64 {MASK}" in command.output and f"hex {MASK}" in command.output
    assert "montre-secret" in seen and f"brut {MASK}" in seen  # ce qu'elle relit de ce qui est revenu
    assert recordings and any(MASK in r for r in recordings)
    clean(asked, command.output, seen, journal, read, traces, *recordings)
