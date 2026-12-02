"""L'API par personne, ses services MCP et son coffre (ADR 0329, lot C) : un en-tête de son service peut être pris dans
une entrée de son coffre au lieu d'être collé. La fiche n'en garde qu'une référence ; l'API dit laquelle (son nom, si
elle sert encore), jamais la valeur ; le service figure sur l'entrée tant qu'il la prend ; l'entrée d'une autre
personne, ou une autre cible qu'un en-tête, est refusée ; une adresse qui mène ailleurs redemande ce qu'il prend dans
le coffre comme ses en-têtes collés (ADR 0236) ; retirer le service le retire de l'entrée."""

from __future__ import annotations

from mika.ports.vault import LINK_SERVICE
from tests.protocol.test_moi_mail import API, login, post, second_person
from tests.protocol.test_moi_mcp import SERVICE, servers
from tests.protocol.test_moi_vault import MARK, create, vault  # noqa: F401 — fixture partagée
from tests.protocol.test_web import world  # noqa: F401 — fixture partagée

HEADER = {"target": "entete:Authorization", "prefix": "Bearer "}


def test_a_header_of_her_service_comes_from_her_vault_by_reference(vault):  # noqa: F811
    client, live, store = vault
    theirs = create(client, key="factures-adrien")  # l'entrée d'Adrien
    second_person(client, live)
    login(client, "lea")
    mine = create(client)

    def save(values: dict):
        return post(client, "/mcp/save", {"name": "factures", "values": values})

    made = post(client, "/mcp/plug", {**SERVICE, "headers": "", "vault": [{**HEADER, "entry": mine["id"]}]})
    assert made.status_code == 200, made.text
    spec = servers(client, live)["factures"]
    assert [(v.target, v.entry, v.owner, v.prefix, v.host) for v in spec.vault] == [
        ("entete:Authorization", mine["id"], spec.owner, "Bearer ", "mcp.factures.example.test")]
    assert [(lk.kind, lk.name) for lk in store.links(mine["id"])] == [(LINK_SERVICE, "factures")]
    got = client.get(API + "/mcp/services")
    assert got.json()["items"][0]["vault"] == [{"target": "entete:Authorization", "entry": mine["id"], "name": "EDF",
                                                "prefix": "Bearer ", "ok": True}]
    assert MARK not in got.text
    # l'entrée d'un autre, une autre cible qu'un en-tête, une ligne mal formée : refusées, rien d'écrit
    for wrong in ([{**HEADER, "entry": theirs["id"]}], [{**HEADER, "entry": 999_999}],
                  [{"target": "jeton", "entry": mine["id"]}], [{**HEADER, "entry": mine["id"], "valeur": "x"}],
                  "Authorization"):
        refused = save({"vault": wrong})
        assert refused.status_code == 400 and "vault" in refused.json()["fields"], wrong
    assert servers(client, live)["factures"].vault == spec.vault
    # une adresse qui mène ailleurs : ce qu'il prend dans le coffre ne la suit pas sans qu'on le redise
    moved = save({"url": "https://autre.example.test/mcp"})
    assert moved.status_code == 400 and set(moved.json()["fields"]) == {"vault"}
    assert save({"url": "https://autre.example.test/mcp", "vault": [{**HEADER, "entry": mine["id"]}]}
                ).status_code == 200
    assert servers(client, live)["factures"].vault[0].host == "autre.example.test"  # redonné pour cette adresse
    # ne plus le prendre : le service quitte l'entrée ; le reprendre, il y revient ; le retirer, il la quitte
    assert save({"vault": []}).status_code == 200
    assert servers(client, live)["factures"].vault == () and store.links(mine["id"]) == []
    assert save({"vault": [{**HEADER, "entry": mine["id"]}]}).status_code == 200
    assert [lk.name for lk in store.links(mine["id"])] == ["factures"]
    assert post(client, "/mcp/remove", {"name": "factures"}).status_code == 200
    assert store.links(mine["id"]) == []
