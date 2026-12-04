"""Lancer une procédure depuis Serveurs (ADR 0333), de bout en bout : le vrai serveur composé et ses vraies mains,
contre la machine SSH lancée dans le processus des tests (``tests/fixtures/ssh_servers.py``).

- seul le **propriétaire** de la machine la lance, validée ; son geste est l'accord (pas de carte) ; elle part par
  Mika, dans une session « procédure », et paraît dans ses lancements (``GET …/procedures/<p>``) ;
- « Valider et lancer » : ``valider`` avec ``lancer`` ;
- refusée : à qui la reçoit en partage (403), non validée (409), Mika en dessous de « Sur ton accord » (409) ; le
  geste est audité sous un titre en français.
"""

from __future__ import annotations

import time
from typing import Any

from mika.contracts import runtime as rt
from mika.inspector import names
from mika.ports.bastion import HER, PROCEDURE
from tests.protocol.test_moi_mail import API, login, post, second_person
from tests.protocol.test_moi_servers import servers  # noqa: F401 — fixture
from tests.protocol.test_moi_servers_terminal import declare, ssh  # noqa: F401 — fixture
from tests.protocol.test_web import world  # noqa: F401 — fixture partagée
from tests.unit.test_operations import events

SERVERS = API + "/serveurs"
WAIT_S = 20.0


def procedure(client, machine: dict, steps: list[str], name: str = "Dire bonjour") -> dict:
    r = post(client, f"/serveurs/machines/{machine['id']}/procedures/creer", {"name": name, "steps": steps})
    assert r.status_code == 200, r.text
    return r.json()["procedure"]


def finished(client, proc: int) -> dict[str, Any]:
    """Son dernier lancement, une fois fini (fait ou échoué)."""
    deadline = time.monotonic() + WAIT_S
    while time.monotonic() < deadline:
        runs = client.get(SERVERS + f"/procedures/{proc}").json()["runs"]
        if runs and runs[0]["status"] in (rt.ANSWERED, rt.FAILED):
            return runs[0]
        time.sleep(0.05)
    raise AssertionError("la procédure n'a pas fini à temps")


def test_the_owner_launches_a_validated_procedure_and_it_runs_through_her_without_a_card(ssh):  # noqa: F811
    client, live, store, m, _asked = ssh
    found, _a, _e = declare(client, m, level="accord", confirmed=store)
    p = procedure(client, found, ["echo bonjour-procedure"])
    refused = post(client, f"/serveurs/procedures/{p['id']}/lancer", {})
    assert refused.status_code == 409 and "validée" in refused.json()["error"]  # proposée : elle ne part pas

    assert post(client, f"/serveurs/procedures/{p['id']}/valider", {"seen": p["seen"]}).json()["ok"]
    got = post(client, f"/serveurs/procedures/{p['id']}/lancer", {"nonce": "lance-1"})
    assert got.status_code == 200 and got.json()["ok"] and got.json()["proposal"], got.text
    again = post(client, f"/serveurs/procedures/{p['id']}/lancer", {"nonce": "lance-1"})
    assert again.json()["deduped"] and again.json()["proposal"] == got.json()["proposal"]  # un double clic : rien de plus

    run = finished(client, p["id"])
    assert run["ok"] and run["how"] == "lancee" and run["status_label"] == "faite" and run["exit_status"] == 0
    assert run["by"]["kind"] == "personne" and run["proposal"] == got.json()["proposal"]
    s = store.session(run["session"])
    assert s.who == HER and s.origin == PROCEDURE and s.ended
    assert [c.text for c in store.commands(session=s.id)] == ["echo bonjour-procedure"]
    req = live.kernel.mind.frame().state("bastion").requests[run["proposal"]]
    assert not req.approval and not req.daily  # sans carte, et hors de l'horaire
    assert client.get(API + "/serveurs/accords").json()["items"] == []
    listed = client.get(SERVERS + "/sessions").json()["items"]
    assert listed[0]["id"] == s.id and listed[0]["origin"] == "procedure"
    audited = [e for e in events(live.kernel, rt.OPERATED.name) if e.data.action == "moi.serveur_procedure"]
    assert len(audited) == 1 and names.GESTURES["moi.serveur_procedure"]


def test_validate_and_launch_in_one_gesture(ssh):  # noqa: F811
    client, _live, store, m, _asked = ssh
    found, _a, _e = declare(client, m, level="seule", confirmed=store)
    p = procedure(client, found, ["echo deux-en-un"], name="Deux en un")
    got = post(client, f"/serveurs/procedures/{p['id']}/valider", {"seen": p["seen"], "lancer": True})
    assert got.status_code == 200 and got.json()["proposal"] and "validée et lancée" in got.json()["message"], got.text
    assert store.procedure(p["id"]).state == "validee"
    assert finished(client, p["id"])["ok"]


def test_only_the_owner_launches_and_only_from_on_your_word(ssh):  # noqa: F811
    client, live, store, m, _asked = ssh
    lea = second_person(client, live)
    found, _a, _e = declare(client, m, level="connait", confirmed=store)
    p = procedure(client, found, ["uptime"])
    assert post(client, f"/serveurs/procedures/{p['id']}/valider", {"seen": p["seen"]}).json()["ok"]
    low = post(client, f"/serveurs/procedures/{p['id']}/lancer", {})
    assert low.status_code == 409 and "Sur ton accord" in low.json()["error"]  # « La connaît » : elle ne s'y connecte pas
    post(client, f"/serveurs/machines/{found['id']}/niveau", {"level": "accord"})
    post(client, f"/serveurs/machines/{found['id']}/partager", {"person": lea, "level": "administrer"})

    login(client, "lea")  # elle administre la machine : lancer reste au propriétaire
    assert post(client, f"/serveurs/procedures/{p['id']}/lancer", {}).status_code == 403
    seen = client.get(SERVERS + f"/procedures/{p['id']}").json()
    assert seen["procedure"]["id"] == p["id"] and seen["runs"] == []
    login(client, "adrien")
    assert client.get(SERVERS + "/procedures/999999").status_code == 404
    assert not [r for r in live.kernel.mind.frame().state("bastion").requests.values() if r.procedure == p["id"]]
