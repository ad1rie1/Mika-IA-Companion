"""Un service MCP prend son jeton, un en-tête ou une variable dans le coffre (ADR 0329, lot C) :

- la fiche ne garde qu'une référence (l'entrée, son coffre, l'hôte pour lequel on l'a choisie), qui va avec la façon
  de le joindre et le coffre de son propriétaire ; elle compte comme le jeton manquant ; une adresse qui mène ailleurs
  ne l'emporte pas sans qu'on la redonne ;
- le hub ouvre l'entrée au moment de se connecter, quel que soit le niveau de Mika : en-têtes et variables, pris dans
  le coffre, passent avant ce qui est collé ; chaque connexion s'inscrit à l'historique (``mcp:<nom>``, l'hôte), le
  lien compte ;
- une entrée partie, ou dont le propriétaire a retiré le service, fait échouer la connexion sans rien planter : son
  état le dit ;
- une valeur changée rouvre la session ; retirer le service le retire de ses entrées.
"""

from __future__ import annotations

import asyncio

import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from mika.adapters.mcp.client import McpError
from mika.adapters.mcp.config import McpConfig, McpServer
from mika.adapters.mcp.http import HttpTransport
from mika.adapters.mcp.hub import McpHub
from mika.adapters.vault import VaultStore
from mika.app.settings import SecretBox
from mika.ports.vault import LINK_SERVICE, SENT, Act, EntryChange, EntryDraft
from tests.fixtures import backend

MARK = "REPERE5B2E"
LEA = "user_2"
OWNER = "personne:" + LEA
HOST = "mcp.factures.example.test"
REMOTE = {"purpose": "ses factures et ses devis", "url": f"https://{HOST}/mcp", "owner": OWNER}


@pytest.fixture
def store(tmp_path):
    s = VaultStore(backend.target(tmp_path, "vault"), SecretBox(Fernet.generate_key()))
    yield s
    s.close()


def entry(store, key: str, value: str):
    return store.create(LEA, EntryDraft(name=key.title(), key=key, secret=value, sites=("factures.example.test",)),
                        Act(LEA, "web"))


def hub_of(servers: dict[str, McpServer], store) -> McpHub:
    removed: list[str] = []

    async def save(reviews):
        return None

    async def remove(name):
        removed.append(name)
        servers.pop(name, None)

    hub = McpHub(lambda: McpConfig(servers=dict(servers)), dict, save, remove=remove)
    hub.vault = store
    return hub


def test_a_reference_goes_with_how_the_service_is_reached_and_with_its_owner_s_vault():
    token = {"target": "jeton", "entry": 3, "owner": OWNER, "host": HOST}
    ok = McpServer(**REMOTE, auth="bearer", vault=(token,))
    assert ok.problems() == [] and ok.from_vault("jeton").entry == 3  # le jeton manquant : pris dans le coffre
    assert McpServer(**REMOTE, auth="bearer").problems() == ["un jeton"]
    for wrong, said in (
            ({**REMOTE, "vault": (token,)}, "un jeton va avec une authentification"),
            ({**REMOTE, "vault": ({"target": "variable:CLE", "entry": 3, "owner": OWNER, "host": HOST},)},
             "lancé ici"),
            ({**REMOTE, "auth": "bearer", "vault": ({**token, "owner": "personne:user_9"},)}, "de qui l'a branché"),
            ({**REMOTE, "vault": ({"target": "entete:X-Cle", "entry": 3, "owner": OWNER, "host": HOST},) * 2},
             "une fois"),
            ({**REMOTE, "url": "https://ailleurs.example.test/mcp", "auth": "bearer", "vault": (token,)},
             "choisi pour une autre adresse"),
            ({**REMOTE, "vault": ({"target": "entete:X Cle", "entry": 3, "owner": OWNER},)}, "entete:<Nom>"),
            ({**REMOTE, "vault": ({"target": "variable:CLE", "entry": 3, "owner": OWNER, "prefix": "x",
                                   "host": HOST},)}, "un préfixe")):
        with pytest.raises(ValidationError, match=said):
            McpServer(**wrong)
    # ce qui change ce qu'il prend dans le coffre rouvre la session
    other = McpServer(**REMOTE, auth="bearer", vault=({**token, "entry": 4},))
    assert other.connection() != ok.connection()


def test_the_hub_opens_the_entry_when_it_connects_and_the_history_says_so(store):
    token, key = entry(store, "factures", f"{MARK}-jeton"), entry(store, "cle", f"{MARK}-cle")
    for e in (token, key):
        store.link(e.id, LINK_SERVICE, "factures", Act(LEA, "web"))
    spec = McpServer(**REMOTE, auth="bearer", token="collé", secret_headers="X-Cle: collée; Accept-Language: fr",
                     vault=({"target": "jeton", "entry": token.id, "owner": OWNER, "host": HOST},
                            {"target": "entete:X-Cle", "entry": key.id, "owner": OWNER, "prefix": "Cle ", "host": HOST}))
    hub = hub_of({"factures": spec}, store)
    transport = hub.open_transport("factures", spec)
    assert isinstance(transport, HttpTransport)
    assert transport.headers == {"Authorization": f"Bearer {MARK}-jeton", "X-Cle": f"Cle {MARK}-cle",
                                 "Accept-Language": "fr"}  # pris dans le coffre : avant ce qui est collé
    line = store.history(token.id, limit=1)[0]
    assert (line.action, line.outcome, line.host, line.who, line.via) == (SENT, "ok", "mcp.factures.example.test",
                                                                          "mcp:factures", "mcp:factures")
    assert [(lk.name, lk.uses) for lk in store.links(token.id)] == [("factures", 1)]
    # un service lancé ici : une variable, rien d'autre
    local = McpServer(purpose="ses factures et ses devis", transport="local", command="serveur", owner=OWNER,
                      vault=({"target": "variable:FACTURES_CLE", "entry": key.id, "owner": OWNER},))
    got = hub.from_vault("factures", local)
    assert got.env == {"FACTURES_CLE": f"{MARK}-cle"} and got.headers == {} and got.secrets == (f"{MARK}-cle",)


def test_a_gone_or_withdrawn_entry_fails_the_connection_and_its_state_says_why(store):
    token = entry(store, "factures", f"{MARK}-jeton")
    link = store.link(token.id, LINK_SERVICE, "factures", Act(LEA, "web"))
    spec = McpServer(**REMOTE, auth="bearer", vault=({"target": "jeton", "entry": token.id, "owner": OWNER,
                                                      "host": HOST},))
    hub = hub_of({"factures": spec}, store)
    before = hub._conn("factures", spec)
    store.edit(token.id, EntryChange(secret=f"{MARK}-neuf"), Act(LEA, "web"))
    assert hub._conn("factures", spec) != before  # une valeur changée rouvre la session
    store.unlink(link.id, Act(LEA, "web"))  # son propriétaire le retire de l'entrée
    with pytest.raises(McpError, match="n'accepte plus ce service"):
        hub.open_transport("factures", spec)
    asyncio.run(hub.refresh("factures"))
    status = hub.status("factures")
    assert status.state == "erreur" and "coffre" in status.detail and MARK not in status.detail
    store.delete(token.id)
    with pytest.raises(McpError, match="n'est plus dans le coffre"):
        hub.open_transport("factures", spec)
    # sans coffre sur ce serveur : la connexion le dit aussi
    hub.vault = None
    with pytest.raises(McpError, match="pas branché"):
        hub.open_transport("factures", spec)


def test_unplugging_a_service_takes_it_off_its_entries(store):
    token = entry(store, "factures", f"{MARK}-jeton")
    store.link(token.id, LINK_SERVICE, "factures", Act(LEA, "web"))
    spec = McpServer(**REMOTE, auth="bearer", vault=({"target": "jeton", "entry": token.id, "owner": OWNER,
                                                      "host": HOST},))
    hub = hub_of({"factures": spec}, store)
    asyncio.run(hub.unplug("factures"))
    assert store.links(token.id) == []


def test_what_a_service_gives_back_never_carries_the_value_taken_from_the_vault(store):
    """M5 (relecture du lot G, « à vérifier par un test » — il montrait le défaut) : un service qui renvoie son jeton
    (un écho, un message d'erreur qui cite son en-tête) le mettait au prompt. Ce qu'il rend masque désormais chaque
    valeur prise pour lui dans le coffre."""
    import httpx

    from tests.contract.test_mcp_client import TOKEN, URL, FakeServer

    e = entry(store, "meteo", TOKEN)
    store.link(e.id, LINK_SERVICE, "meteo", Act(LEA, "web"))
    spec = McpServer(purpose="un service de test pour elle", url=URL, auth="bearer", owner=OWNER, breaker=3,
                     vault=({"target": "jeton", "entry": e.id, "owner": OWNER, "host": "127.0.0.1"},))
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=FakeServer()))

    async def save(reviews):
        return None

    def connect(name, sp):
        return HttpTransport(sp.url, headers={**sp.headers(), **hub.from_vault(name, sp).headers}, client=client)

    hub = McpHub(lambda: McpConfig(servers={"meteo": spec}), dict, save, connect=connect)
    hub.vault = store

    async def scenario():
        ok, said = await hub.test("meteo")
        assert ok, said
        return await hub.call("meteo", "echo", {"text": f"ton jeton : {TOKEN} ({TOKEN.upper()})"})

    got = asyncio.run(scenario())
    assert got.ok and TOKEN not in got.text and "[masqué]" in got.text
