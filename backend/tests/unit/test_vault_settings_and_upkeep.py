"""Les réglages et le câblage du coffre (ADR 0329, 0316) : ``app/domains/vault/settings.py`` et ``wiring.py``.

- ses réglages d'exploitation ont leurs défauts (un an, 30 s, 20 par heure, 24 h, toutes les sources, les catégories
  de départ du port), s'enregistrent revalidés, et un réglage illisible n'est jamais bloquant ;
- le tableau de droits réglé d'une entrée ou d'une catégorie se range sous la sorte ``coffres`` et la porte le relit
  aussitôt ; une clé qui n'est pas une ressource du coffre est refusée ; une ressource partie s'oublie ;
- ce que ses réglages donnent au plugin : la durée d'une carte, rien d'autre ;
- un coffre neuf reçoit les catégories des réglages, une seule fois ;
- l'entretien retire l'historique plus vieux que la durée gardée et les cartes échues.
"""

from __future__ import annotations

import asyncio

from cryptography.fernet import Fernet

from mika.adapters.store_sql import SqlStore
from mika.adapters.vault import VaultStore
from mika.adapters.vault.config import Starter, VaultOptions
from mika.app.domains.vault import wiring
from mika.app.domains.vault.settings import VAULT_KEY, VaultSettings
from mika.app.settings import SecretBox, Settings
from mika.contracts.vault import RIGHTS_SORT, VaultRule, category_resource, entry_resource
from mika.ports.vault import (
    ALONE,
    HISTORY_KEEP_US,
    INVISIBLE,
    KNOWS,
    SOURCES,
    STARTERS,
    VIA_WEB,
    Act,
    EntryDraft,
)
from mika.vocab.access import Table
from tests.fixtures import backend

DAY = 24 * 3600 * 1_000_000


def with_settings(tmp_path, scenario):
    async def run():
        store = SqlStore(tmp_path / "mind.db", tmp_path / "views.db", threaded=False)
        await store.open()
        try:
            settings = Settings(store, SecretBox.for_data(tmp_path))
            await settings.open()
            return await scenario(settings, settings.of(VaultSettings))
        finally:
            await store.close()

    return asyncio.run(run())


def test_its_options_have_their_defaults_save_revalidated_and_never_block(tmp_path):
    async def scenario(settings, own):
        before = own.options()
        saved = await own.save_options(VaultOptions(card_us=12 * 3600 * 1_000_000, sources=("chrome", "keepass")))
        after = own.options()
        await own._put(VAULT_KEY, {"card_us": "pas un nombre"})
        broken = own.options()
        return before, saved, after, broken, wiring.inputs(settings)

    before, saved, after, broken, given = with_settings(tmp_path, scenario)
    assert before.history_us == HISTORY_KEEP_US and before.mask_us == 30 * 1_000_000 and before.reveals_per_h == 20
    assert before.card_us == DAY and before.sources == SOURCES
    assert [(s.name, s.level) for s in before.starters] == [(name, level) for name, _i, _c, level in STARTERS]
    assert saved == after and after.card_us == 12 * 3600 * 1_000_000 and after.sources == ("chrome", "keepass")
    assert broken == VaultOptions()  # illisible : les défauts, jamais une panne
    assert given == {"vault": {"card_us": DAY}}  # ce que le plugin reçoit, et rien d'autre


def test_a_rights_table_is_kept_under_its_sort_and_read_back_at_once(tmp_path):
    only_face = Table[VaultRule](lines=(VaultRule(who=("personne:user_2",), canal=("web",), level=KNOWS),),
                                 default=VaultRule(level=ALONE))

    async def scenario(settings, own):
        await own.save_vault_table(entry_resource(7), only_face)
        await own.save_vault_table(category_resource(3), only_face)
        kept = settings.access_tables().sort(RIGHTS_SORT)
        refused = ""
        try:
            await own.save_vault_table("agenda:7", only_face)
        except ValueError as exc:
            refused = str(exc)
        await own.forget_tables([entry_resource(7)])
        left = dict(settings.access_tables().sort(RIGHTS_SORT))
        await own.save_vault_table(category_resource(3), None)
        return kept, refused, left, dict(settings.access_tables().sort(RIGHTS_SORT))

    kept, refused, left, none = with_settings(tmp_path, scenario)
    assert kept[entry_resource(7)].lines == only_face.lines and set(kept) == {"entree:7", "categorie:3"}
    assert "pas une ressource du coffre" in refused
    assert set(left) == {"categorie:3"} and none == {}


def test_a_new_vault_gets_the_categories_of_the_settings_once(tmp_path):
    store = VaultStore(backend.target(tmp_path, "vault"), SecretBox(Fernet.generate_key()))
    try:
        options = VaultOptions(starters=(Starter(name="Famille", icon="home", level=KNOWS),
                                         Starter(name="Papiers", level=INVISIBLE)))
        first = wiring.seed(store, options, "user_2")
        again = wiring.seed(store, options, "user_2")
    finally:
        store.close()
    assert [(c.name, c.level) for c in first] == [("Famille", KNOWS), ("Papiers", INVISIBLE)]
    assert [c.id for c in again] == [c.id for c in first]


def test_the_upkeep_drops_old_history_and_cards_past_due(tmp_path):
    now = [1_795_000_000_000_000]
    store = VaultStore(backend.target(tmp_path, "vault"), SecretBox(Fernet.generate_key()), now=lambda: now[0])
    try:
        me = Act("user_2", VIA_WEB)
        made = store.create("user_2", EntryDraft(name="Wi-Fi", secret="valeur"), me)
        store.give_card(made.id, "user_3", now[0] + DAY, me)
        now[0] += 2 * DAY
        store.note(made.id, me, "copiee")
        upkeep = wiring.Upkeep(store, None)  # type: ignore[arg-type] — ``tidy`` reçoit la durée
        lines, cards = upkeep.tidy(DAY)
        left = [h.action for h in store.history(made.id)]
    finally:
        store.close()
    assert cards == 1 and lines == 2  # créée, carte donnée : plus vieilles qu'un jour
    assert left == ["copiee"]
