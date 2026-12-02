"""Ce que le coffre répond à l'hôte de la Forge (ADR 0329, lot C : ``app/domains/forge/vault.py``), dans le vrai noyau
composé, avec la vraie base du coffre :

- le coffre où cherche une app est celui de qui a confié son projet ; sans projet confié, aucun ;
- une clé absente et une entrée invisible se disent pareil : introuvable ;
- une app n'a jamais accès d'office : la première requête ne part pas, une carte ``vault.link`` va au propriétaire
  (une seule, même si l'app réessaie) ; acceptée, la valeur part ; refusée, rien n'est redemandé avant le lendemain ;
- « Le connaît » donne l'identifiant, jamais la valeur ; « Sur ton accord » demande chaque usage (``vault.use``) et
  l'accord se reprend une fois — même après un redémarrage ;
- la valeur ne part que vers un site de l'entrée (``edf.fr.evil.com`` n'est pas ``edf.fr``) ;
- l'historique dit chaque envoi (l'app, l'hôte, ok) et chaque refus (une fois par heure au plus pour le même) ; le
  lien compte ses envois ; une app effacée ne figure plus sur aucune entrée ;
- aucune valeur dans le journal ni dans une carte.
"""

from __future__ import annotations

import asyncio
import base64
from types import SimpleNamespace

import pytest

from mika.app.domains.forge import vault as gate_module
from mika.app.domains.forge.vault import NO_VAULT, NOT_FOUND, AppVaultGate, owner_of_app
from mika.contracts import projects as projects_c
from mika.contracts import vault as vault_c
from mika.ports.vault import (
    ALONE,
    ASK,
    ASKED,
    INVISIBLE,
    KNOWS,
    LINK_APP,
    REFUSED,
    SENT,
    WAITING,
    Act,
    EntryDraft,
)
from tests.unit.test_vault_in_conversation import LEA, MARK, SEED, everything, live

APP, OTHER, ORPHAN = "releves", "autre", "orpheline"
WHAT = "POST https://espace.edf.fr/api/connexion — dans le corps"


@pytest.fixture(autouse=True)
def owners(monkeypatch):
    """Les apps de Léa (un projet qu'elle a confié), et une app sans projet."""
    monkeypatch.setattr(gate_module, "owner_of_app", lambda frame, app: "" if app == ORPHAN else LEA)


def seed(store) -> dict:
    me = Act(LEA, "web")
    home = store.add_category(LEA, "Maison", level=KNOWS)
    papers = store.add_category(LEA, "Banque et papiers", level=INVISIBLE)
    return {
        "edf": store.create(LEA, EntryDraft(name="EDF", key="edf", login="lea@exemple.fr", secret=f"{MARK}-edf",
                                            sites=("edf.fr", "*.edf.fr"), totp=SEED, category=home.id,
                                            level=ALONE), me),
        "wifi": store.create(LEA, EntryDraft(name="Wi-Fi", key="wifi", login="maison-5G", secret=f"{MARK}-wifi",
                                             sites=("box.example",), category=home.id), me),
        "banque": store.create(LEA, EntryDraft(name="Banque", key="banque", secret=f"{MARK}-banque",
                                               sites=("banque.example",), category=papers.id), me),
        "impots": store.create(LEA, EntryDraft(name="Impôts", key="impots", secret=f"{MARK}-impots",
                                               sites=("impots.gouv.fr",), category=home.id, level=ASK), me),
    }


async def decide(w, capability: str, yes: bool) -> int:
    """Léa décide de la carte qui attend pour cette capacité ; rend sa proposition."""
    card = next(c for c in await w.port.approval_cards(LEA) if c["capability"] == capability)
    await w.port.decide_card(LEA, card["id"], yes, card["digest"])
    await asyncio.sleep(1)
    return card["id"]


def test_an_app_is_accepted_once_then_sends_only_to_the_sites_of_its_entry(tmp_path):
    async def scenario(w):
        made = seed(w.store)
        gate = AppVaultGate(w.kernel, w.store)
        edf = made["edf"]
        first = await gate.release(APP, {"edf": ("password",)}, "espace.edf.fr", WHAT)
        again = await gate.release(APP, {"edf": ("password",)}, "espace.edf.fr", WHAT)
        cards = [c for c in await w.port.approval_cards(LEA)]
        await decide(w, vault_c.LINK, True)
        sent = await gate.release(APP, {"edf": ("password", "totp")}, "Espace.EDF.fr.", WHAT)
        basic = await gate.release(APP, {"edf": ("credentials",)}, "edf.fr", WHAT)
        login = await gate.login(APP, "edf")
        evil = [await gate.release(APP, {"edf": ("password",)}, "edf.fr.evil.com", WHAT) for _ in range(3)]
        history = w.store.history(edf.id, limit=50)
        links = w.store.links(edf.id)
        await gate.forget(APP)
        return first, again, cards, sent, basic, login, evil, history, links, w.store.links(edf.id), everything(
            w.kernel)

    first, again, cards, sent, basic, login, evil, history, links, after, journal = live(tmp_path, scenario)
    # la première fois : rien ne part, une carte (une seule) chez Léa
    assert first.waiting and not first.values and "première fois" in first.refused
    assert again.waiting and "pas encore accepté" in again.refused
    assert [c["capability"] for c in cards] == [vault_c.LINK]
    assert "releves" in cards[0]["title"] and "EDF" in cards[0]["title"]
    # acceptée : la valeur, le code du moment, l'encodage Basic — vers un site de l'entrée (casse, point final)
    assert sent.values[("edf", "password")] == f"{MARK}-edf" and sent.values[("edf", "totp")].isdigit()
    assert sent.sites == {"edf": ("edf.fr", "*.edf.fr")}
    assert base64.b64decode(basic.values[("edf", "credentials")]).decode() == f"lea@exemple.fr:{MARK}-edf"
    assert basic.hidden == (f"{MARK}-edf",) and login.values[("edf", "login")] == "lea@exemple.fr"
    # ailleurs : refusé, et dit une fois à l'historique
    assert all(not r.values and "n'est pas un site" in r.refused for r in evil)
    lines = [(h.action, h.outcome, h.host, h.via) for h in history]
    assert lines.count((SENT, REFUSED, "edf.fr.evil.com", "app:releves")) == 1
    assert (SENT, "ok", "espace.edf.fr", "app:releves") in lines and (SENT, "ok", "edf.fr", "app:releves") in lines
    assert (ASKED, WAITING, "", "app:releves") in lines
    # le lien compte ses envois (trois requêtes parties) ; l'app effacée n'y figure plus
    assert [(lk.name, lk.uses) for lk in links] == [(APP, 2)] and links[0].used > 0
    assert after == []
    assert MARK not in journal


def test_an_invisible_entry_is_not_found_like_an_absent_one_and_an_app_without_project_has_no_vault(tmp_path):
    async def scenario(w):
        made = seed(w.store)
        gate = AppVaultGate(w.kernel, w.store)
        said = (await gate.known(APP, "banque"), await gate.known(APP, "absente"))
        sent = await gate.release(APP, {"banque": ("password",)}, "banque.example", WHAT)
        login = await gate.login(APP, "banque")
        orphan = await gate.known(ORPHAN, "edf")
        cards = await w.port.approval_cards(LEA)
        return said, sent, login, orphan, cards, w.store.history(made["banque"].id, limit=10)

    said, sent, login, orphan, cards, history = live(tmp_path, scenario)
    assert said == (NOT_FOUND.format(key="banque"), NOT_FOUND.format(key="absente"))
    assert sent.refused == login.refused == NOT_FOUND.format(key="banque") and not sent.values
    assert orphan == NO_VAULT.format(key="edf") and cards == []  # ni demande, ni carte
    # son propriétaire, lui, voit qu'une app l'a cherchée
    assert [(h.action, h.outcome, h.host, h.detail) for h in history if h.outcome] == [
        (SENT, REFUSED, "banque.example", "invisible pour elle")]


def test_knowing_an_entry_gives_its_login_never_its_value(tmp_path):
    async def scenario(w):
        seed(w.store)
        gate = AppVaultGate(w.kernel, w.store)
        asked = await gate.login(APP, "wifi")
        await decide(w, vault_c.LINK, True)
        return asked, await gate.login(APP, "wifi"), await gate.release(APP, {"wifi": ("password",)},
                                                                         "box.example", WHAT)

    asked, login, sent = live(tmp_path, scenario)
    assert asked.waiting and login.values == {("wifi", "login"): "maison-5G"}
    assert not sent.values and "sans s'en servir" in sent.refused


def test_on_her_owner_s_word_each_use_is_asked_and_taken_once_even_after_a_restart(tmp_path):
    async def scenario(w):
        made = seed(w.store)
        gate = AppVaultGate(w.kernel, w.store)
        await gate.release(APP, {"impots": ("password",)}, "impots.gouv.fr", WHAT)
        await decide(w, vault_c.LINK, True)
        asked = await gate.release(APP, {"impots": ("password",)}, "impots.gouv.fr", WHAT)
        use = await decide(w, vault_c.USE, True)
        sent = await gate.release(APP, {"impots": ("password",)}, "impots.gouv.fr", WHAT)
        # M7 : un service qui se reconnecte souvent écrit à l'historique de l'entrée après l'envoi — l'accord se lit
        # toujours consommé (avant, seules les 50 dernières lignes « elle et les services » étaient relues)
        for _ in range(60):
            w.store.note(made["impots"].id, Act("mcp:factures", "mcp:factures"), SENT, host="impots.gouv.fr",
                         outcome="ok")
        # un redémarrage : une passerelle neuve ne reprend pas l'accord déjà consommé (l'historique le dit)
        fresh = AppVaultGate(w.kernel, w.store)
        twice = await fresh.release(APP, {"impots": ("password",)}, "impots.gouv.fr", WHAT)
        await decide(w, vault_c.USE, False)
        refused = await fresh.release(APP, {"impots": ("password",)}, "impots.gouv.fr", WHAT)
        cards = await w.port.approval_cards(LEA)
        return made["impots"], asked, use, sent, twice, refused, cards, w.kernel.mind.frame()

    impots, asked, use, sent, twice, refused, cards, frame = live(tmp_path, scenario)
    assert asked.waiting and "demande envoyée" in asked.refused
    assert frame.get(vault_c.REQUEST(use)) == "rendue"
    assert sent.values == {("impots", "password"): f"{MARK}-impots"}
    assert twice.waiting and not twice.values  # consommé : un autre usage, un autre accord
    assert not refused.values and "a refusé cet usage" in refused.refused and cards == []


def test_a_refused_app_is_not_asked_for_again_the_same_day(tmp_path):
    async def scenario(w):
        made = seed(w.store)
        gate = AppVaultGate(w.kernel, w.store)
        await gate.release(OTHER, {"edf": ("password",)}, "edf.fr", WHAT)
        await decide(w, vault_c.LINK, False)
        again = await gate.release(OTHER, {"edf": ("password",)}, "edf.fr", WHAT)
        return again, await w.port.approval_cards(LEA), w.store.linked(made["edf"].id, LINK_APP, OTHER)

    again, cards, linked = live(tmp_path, scenario)
    assert not again.waiting and "a refusé la demande" in again.refused and cards == [] and linked is None


def test_the_vault_of_an_app_is_the_one_of_who_entrusted_its_project():
    projects = {7: SimpleNamespace(owner="personne:user_2", authority=projects_c.USER),
                8: SimpleNamespace(owner="user_3", authority=projects_c.SELF)}
    apps = {"releves": SimpleNamespace(project=7), "sienne": SimpleNamespace(project=8),
            "seule": SimpleNamespace(project=0)}
    states = {"forge": SimpleNamespace(apps=apps), "projects": SimpleNamespace(projects=projects)}
    frame = SimpleNamespace(state=lambda owner: states[owner])
    assert owner_of_app(frame, "releves") == "user_2"  # sans « personne: », comme le coffre range ses clés
    assert owner_of_app(frame, "sienne") == "" and owner_of_app(frame, "seule") == ""
    assert owner_of_app(frame, "inconnue") == ""


def test_an_app_run_for_someone_who_has_not_the_entry_gets_nothing_from_it(tmp_path):
    """I1 (relecture du lot G) : l'écran ou l'outil d'une app que Léa a ouverte à Julien — l'app tourne pour Julien,
    qui n'a pas « EDF » : introuvable, et l'historique le dit ; rien ne part, même acceptée et réglée « S'en sert
    seule ». Pour Léa, elle sert à son niveau devant elle ; pour Julien quand Léa la lui partage, aussi."""
    from mika.ports.vault import USE
    from tests.unit.test_vault_in_conversation import JULIEN

    async def scenario(w):
        made = seed(w.store)
        gate = AppVaultGate(w.kernel, w.store)
        await gate.release(APP, {"edf": ("password",)}, "edf.fr", WHAT)
        await decide(w, vault_c.LINK, True)
        alone = await gate.release(APP, {"edf": ("password",)}, "edf.fr", WHAT)
        for_julien = await gate.release(APP, {"edf": ("password",)}, "edf.fr", WHAT, person=JULIEN)
        said = await gate.known(APP, "edf", person=JULIEN)
        login = await gate.login(APP, "edf", person=JULIEN)
        for_lea = await gate.release(APP, {"edf": ("password",)}, "edf.fr", WHAT, person=LEA)
        in_a_room = await gate.known(APP, "edf", person="~salon")
        w.store.share(LEA, JULIEN, USE, Act(LEA, "web"), entry=made["edf"].id)
        shared = await gate.release(APP, {"edf": ("password",)}, "edf.fr", WHAT, person=JULIEN)
        return alone, for_julien, said, login, for_lea, in_a_room, shared, w.store.history(made["edf"].id, limit=50)

    alone, for_julien, said, login, for_lea, in_a_room, shared, history = live(tmp_path, scenario)
    assert alone.values[("edf", "password")] == f"{MARK}-edf"
    assert not for_julien.values and for_julien.refused == NOT_FOUND.format(key="edf")
    assert said == NOT_FOUND.format(key="edf") and login.refused == NOT_FOUND.format(key="edf")
    assert in_a_room == NOT_FOUND.format(key="edf")
    assert for_lea.values[("edf", "password")] == f"{MARK}-edf"
    assert shared.values[("edf", "password")] == f"{MARK}-edf"
    assert (SENT, REFUSED, "edf.fr", "pour une personne qui ne l'a pas") in [
        (h.action, h.outcome, h.host, h.detail) for h in history]


def test_the_values_of_the_entries_an_app_is_linked_to_are_given_to_mask_without_a_line_of_history(tmp_path):
    """I2 : ce que le pont rend à masquer à chaque appel d'une app (``hidden``) — les valeurs des entrées où elle
    figure, pas celles des autres ; ouvertes sans rien envoyer, donc sans ligne d'historique."""
    async def scenario(w):
        made = seed(w.store)
        gate = AppVaultGate(w.kernel, w.store)
        before = await gate.hidden(APP)
        await gate.release(APP, {"edf": ("password",)}, "edf.fr", WHAT)
        await decide(w, vault_c.LINK, True)
        lines = w.store.history_count(made["edf"].id)
        after = await gate.hidden(APP)
        return before, after, lines, w.store.history_count(made["edf"].id), await gate.hidden(OTHER)

    before, after, lines, lines_after, other = live(tmp_path, scenario)
    assert before == () and after == (f"{MARK}-edf",) and other == ()
    assert lines_after == lines
