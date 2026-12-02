"""Le coffre dit chacune de ses écritures au direct (ADR 0308, 0329) : une fois validée, le sujet ``coffre``, les
personnes qu'elle concerne — son propriétaire, qui a fait le geste, qui y gagne ou y perd un accès — et les entrées
touchées par leur numéro ; rien d'une écriture refusée, rien d'une carte échue qui part, jamais une valeur."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from mika.adapters.vault import VaultStore
from mika.app.settings import SecretBox
from mika.ports.changes import VAULT, Change
from mika.ports.vault import CARD_US, EDIT, USE, VIA_WEB, Act, EntryChange, EntryDraft, VaultError
from tests.fixtures import backend

NOW = 1_795_000_000_000_000
ADRIEN, LEA, JULIEN = "user_1", "user_2", "user_3"
ME = Act(ADRIEN, VIA_WEB)
SECRET = "valeur-temoin-du-direct-77"


@pytest.fixture
def store(tmp_path):
    found = VaultStore(backend.target(tmp_path, "vault"), SecretBox(Fernet.generate_key()), now=lambda: NOW)
    yield found
    found.close()


@pytest.fixture
def said(store) -> list[Change]:
    heard: list[Change] = []
    store.on_change(heard.append)
    return heard


def told(heard: list[Change]) -> list[tuple[tuple[str, ...], tuple[str, ...]]]:
    out = [(c.accounts, c.keys) for c in heard]
    assert all(c.topic == VAULT for c in heard)
    heard.clear()
    return out


def test_each_write_says_who_it_concerns_and_which_entries(store, said):
    cat = store.add_category(ADRIEN, "Famille")
    assert told(said) == [((ADRIEN,), ())]
    e = store.create(ADRIEN, EntryDraft(name="Wi-Fi", category=cat.id, secret=SECRET), ME).id
    assert told(said) == [((ADRIEN,), (str(e),))]
    store.share(ADRIEN, LEA, USE, ME, entry=e)
    assert told(said) == [((ADRIEN, LEA), (str(e),))]
    store.share(ADRIEN, JULIEN, EDIT, ME, category=cat.id)
    assert told(said) == [((ADRIEN, JULIEN), ())]  # toute une catégorie : tout le coffre, pour elle comme pour lui
    store.unseal(e, Act(LEA, VIA_WEB))
    assert told(said) == [((ADRIEN, LEA), (str(e),))]
    card = store.give_card(e, "user_4", NOW + CARD_US, ME)
    assert told(said) == [((ADRIEN, "user_4"), (str(e),))]
    store.drop_card(card.id, ME)
    assert told(said) == [((ADRIEN, "user_4"), (str(e),))]
    # changer de catégorie : qui l'avait par l'ancienne le perd, et l'apprend
    store.edit(e, EntryChange(category=0), ME)
    assert told(said) == [((ADRIEN, LEA, JULIEN), (str(e),))]
    [share] = store.shares(person=LEA)
    store.unshare(share.id, Act(LEA, VIA_WEB))
    assert told(said) == [((ADRIEN, LEA), (str(e),))]
    store.share(ADRIEN, LEA, USE, ME, entry=e)
    said.clear()
    store.delete(e)
    assert told(said) == [((ADRIEN, LEA), (str(e),))]
    store.drop_category(cat.id)
    assert told(said) == [((ADRIEN, JULIEN), ())]
    assert SECRET not in repr(said)


def test_a_refused_write_says_nothing_nor_an_ended_card(store, said):
    e = store.create(ADRIEN, EntryDraft(name="EDF", key="edf", secret=SECRET), ME).id
    store.give_card(e, LEA, NOW - 1, ME)
    said.clear()
    with pytest.raises(VaultError):
        store.create(ADRIEN, EntryDraft(name="EDF bis", key="edf"), ME)  # une clé prise
    with pytest.raises(VaultError):
        store.give_card(e, LEA, NOW + 1, ME, code=True)  # pas de code 2FA
    assert said == []
    assert store.purge_cards() == 1 and said == []  # une carte échue ne se montrait déjà plus


def test_a_person_gone_tells_who_shared_with_her_and_whom_she_shared_with(store, said):
    mine = store.create(ADRIEN, EntryDraft(name="Netflix", secret=SECRET), ME).id
    hers = store.create(LEA, EntryDraft(name="Disney+", secret=SECRET), Act(LEA, VIA_WEB)).id
    store.share(ADRIEN, LEA, USE, ME, entry=mine)
    store.share(LEA, JULIEN, USE, Act(LEA, VIA_WEB), entry=hers)
    said.clear()
    store.drop_person(LEA)
    assert sorted(told(said)) == [((ADRIEN,), ()), ((JULIEN,), ())]


def test_a_card_of_the_code_only_is_kept_as_such(store):
    e = store.create(ADRIEN, EntryDraft(name="GitHub", secret=SECRET,
                                        totp="otpauth://totp/GH:q?secret=JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"), ME).id
    card = store.give_card(e, LEA, NOW + CARD_US, ME, code=True)
    [kept] = store.cards(person=LEA)
    assert card.code and kept.code and kept.id == card.id
    assert store.history(e)[0].detail == f"{LEA} code2fa"
    assert store.reused(ADRIEN) == []
    other = store.create(ADRIEN, EntryDraft(name="GitLab", secret=SECRET), ME).id
    assert store.reused(ADRIEN) == [(e, other)]
    assert store.owners() == [ADRIEN]
    store.note(e, Act(LEA, VIA_WEB), "revelee")
    assert [x.who for x in store.history(e, who=LEA)] == [LEA] and store.history_count(e, who=LEA) == 1


def test_an_app_gone_and_an_old_history_say_whose_entries_they_touched(store, said):
    e = store.create(ADRIEN, EntryDraft(name="Strava", secret=SECRET), ME).id
    store.link(e, "app", "course", ME)
    store.unseal(e, Act(LEA, VIA_WEB))
    said.clear()
    assert store.drop_links("app", "course") == 1
    assert told(said) == [((ADRIEN,), (str(e),))]
    assert store.purge_history(0, at=NOW + 1) == 3  # créée, l'app acceptée, révélée
    assert sorted(told(said)) == [((ADRIEN,), ()), ((ADRIEN, LEA), ())]
