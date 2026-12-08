"""Ce que l'oubli d'une fiche de l'annuaire atteint, et ce qu'il épargne (ADR 0298) : sur le vrai annuaire, l'identité
en doublure (ses faits ``IDENTITY`` et ``PERSON``).

- **oublier une personne qui lui parle** atteint aussi ce que l'annuaire lit d'elle par ses fiches reliées : leurs
  identifiants Teams, leurs adresses — que Teams et le courrier gardent sous eux ; une clé de sa mémoire (une clé du
  téléphone, un nom raconté), seulement si le registre de l'identité la range sous cette personne (ADR 0351) ;
- **oublier une fiche de l'annuaire** n'ampute jamais une personne qui lui parle : ni un de ses moyens de
  communication (reliée ou non à la fiche), ni un nom que l'identité relie à elle.
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from mika.adapters.contacts import ContactsStore
from mika.contracts import identity as identity_c
from mika.faculties.identity.faculty import IdentityState
from mika.faculties.identity.inspect import directory_aliases
from mika.kernel.state import FrozenDict
from mika.plugins.contacts.inspect import aliases_of
from mika.ports.contacts import (
    EMAIL,
    MAIL,
    PHONE,
    PHONE_APP,
    PHONE_SOURCE,
    TEAMS,
    TEAMS_ID,
    TOLD,
    TOLD_NAME,
    Observation,
)
from tests.fixtures import backend

NOW = 1_790_000_000_000_000
LEA = "name:aaaaaaaaaaaaaaaa:lea martin"


@pytest.fixture
def store(tmp_path):
    found = ContactsStore(backend.target(tmp_path, "contacts"), now=lambda: NOW)
    yield found
    found.close()


class Identity:
    """L'identité en doublure : les moyens de communication qu'elle connaît, les clés de sa mémoire que son registre
    relie à une personne (``identity.known``, ADR 0351)."""

    def __init__(self, handles: dict[str, str], names: dict[str, str]) -> None:
        self.handles, self.names = handles, names

    def get(self, key):
        if key.family is identity_c.IDENTITY:
            return SimpleNamespace(known=key.arg in self.handles, person=self.handles.get(key.arg, key.arg))
        if key.family is identity_c.KNOWN:
            return self.handles.get(key.arg) or self.names.get(key.arg) or key.arg
        return None


def gilles(store: ContactsStore) -> int:
    store.observe_now([
        Observation(TEAMS_ID, "8:orgid:gilles", TEAMS, "equipe", "Gilles Rousseau", 3, NOW, NOW),
        Observation(EMAIL, "gilles@nordis.fr", TEAMS, "equipe", "Gilles Rousseau", 0, NOW, NOW,
                    joins=(TEAMS_ID, "8:orgid:gilles"), proof=True),
        Observation(PHONE_APP, "whatsapp:abc123", PHONE_SOURCE, "user_1", "Gilles", 2, NOW, NOW,
                    joins=(TEAMS_ID, "8:orgid:gilles")),
        Observation(TOLD_NAME, LEA, TOLD, "user_1", "Léa Martin", 1, NOW, NOW)])
    cid = store.contact_of(TEAMS_ID, "8:orgid:gilles")
    store.merge(cid, store.contact_of(TOLD_NAME, LEA))
    return cid


def test_forgetting_someone_who_talks_to_her_reaches_her_linked_directory_entries(store):
    """Relecture I6 : Gilles lui parle par le chat ; sa fiche reliée de l'annuaire a son identifiant Teams et son
    adresse pro, qui ne sont pas des moyens de communication de l'identité. Oublier la personne ne les atteignait pas :
    Teams gardait ses messages et son profil, le courrier ses mails — et il revenait dans l'annuaire."""
    cid = gilles(store)
    store.link(cid, "ext_5")
    journal = SimpleNamespace(subjects=lambda prefix: [f"{prefix}Gilles"] if prefix == "phone:abc123:" else [])
    ctx = SimpleNamespace(ports={"contacts": store}, store=journal)
    # le registre range sa clé du téléphone sous lui ; « Léa Martin », que le juge a réunie à sa fiche, non
    known = replace(IdentityState(), names=FrozenDict({"phone:abc123:Gilles": "ext_5"}))
    got = directory_aliases(known, ctx, "ext_5")
    assert set(got) == {"teams:8:orgid:gilles", "mail:gilles@nordis.fr", "phone:abc123:Gilles"}
    assert directory_aliases(known, ctx, "ext_9") == ()
    assert directory_aliases(known, SimpleNamespace(ports={}, store=None), "ext_5") == ()


def test_forgetting_someone_never_forgets_a_key_of_her_memory_the_registry_does_not_put_under_her(store):
    """La fiche de Gilles tient, par le juge ou une preuve, le nom raconté d'une autre et une clé du téléphone que
    le registre ne lui relie pas : l'oublier, lui, ne les oublie pas — l'oubli suit l'identité, jamais l'annuaire
    seul. Reliées à lui dans le registre, même de proche en proche, elles partent avec lui."""
    cid = gilles(store)
    store.link(cid, "ext_5")
    journal = SimpleNamespace(subjects=lambda prefix: [f"{prefix}Gilles"] if prefix == "phone:abc123:" else [])
    ctx = SimpleNamespace(ports={"contacts": store}, store=journal)
    assert set(directory_aliases(IdentityState(), ctx, "ext_5")) == {"teams:8:orgid:gilles", "mail:gilles@nordis.fr"}
    chained = replace(IdentityState(), names=FrozenDict({LEA: "phone:abc123:Gilles", "phone:abc123:Gilles": "ext_5"}))
    assert set(directory_aliases(chained, ctx, "ext_5")) == {
        "teams:8:orgid:gilles", "mail:gilles@nordis.fr", "phone:abc123:Gilles", LEA}


def test_forgetting_an_unlinked_entry_never_forgets_a_handle_or_a_name_of_someone_who_talks_to_her(store):
    """Relecture I7 : la fiche « connue de loin » ``gilles@nordis.fr`` n'est pas reliée, mais cette adresse est aussi un
    moyen de communication de Gilles qui lui écrit, et « Léa Martin » un nom que l'identité relie à Léa. L'oublier
    lançait ``mail:gilles@nordis.fr`` et ``name:…`` : l'identité perdait un moyen de Gilles, sa mémoire ce qu'il avait
    confié par lui. Seul ce qui n'est à personne qui lui parle reste dans l'oubli."""
    cid = gilles(store)
    sheet = store.sheet(cid)
    nobody = Identity({}, {})
    assert set(aliases_of(sheet, (), None, nobody)) == {"teams:8:orgid:gilles", "mail:gilles@nordis.fr", LEA}
    talking = Identity({"mail:gilles@nordis.fr": "ext_5"}, {LEA: "ext_7"})
    assert aliases_of(sheet, (), None, talking) == ("teams:8:orgid:gilles",)
    # une mention que l'identité ne relie qu'à un nom, ou à rien, reste à oublier avec la fiche
    assert LEA in aliases_of(sheet, (), None, Identity({}, {LEA: "name:bbbbbbbbbbbbbbbb:lea"}))
    # sa clé d'expéditeur du téléphone, reliée à quelqu'un qui lui parle, est à lui aussi (ADR 0351) : oublier la
    # fiche du téléphone ne l'ampute pas de ce que ce téléphone a montré de lui
    journal = SimpleNamespace(subjects=lambda prefix: [f"{prefix}Gilles"] if prefix == "phone:abc123:" else [])
    assert "phone:abc123:Gilles" in aliases_of(sheet, (), journal, nobody)
    assert "phone:abc123:Gilles" not in aliases_of(sheet, (), journal, Identity({}, {"phone:abc123:Gilles": "ext_5"}))
    assert {a for a in aliases_of(store.sheet(cid), (), None, None)} >= {"mail:gilles@nordis.fr", LEA}


def test_forgetting_one_key_of_her_memory_leaves_the_other_on_a_shared_sheet(store):
    """Relecture de l'ADR 0355 : deux personnes connues réunies sur une fiche (un nom raconté, un expéditeur du
    téléphone). Oublier le nom n'oublie pas l'expéditeur d'à côté — avant, la fiche partait entière. Seule sur sa
    fiche, la clé l'emporte, comme avant."""
    store.observe_now([Observation(PHONE_APP, "whatsapp:abc123", PHONE_SOURCE, "user_1", "Léa", 2, NOW, NOW),
                       Observation(TOLD_NAME, LEA, TOLD, "user_1", "Léa Martin", 1, NOW, NOW)])
    store.merge(store.contact_of(PHONE_APP, "whatsapp:abc123"), store.contact_of(TOLD_NAME, LEA))
    assert store.forget_now(LEA) > 0
    kept = store.sheet(store.contact_of(PHONE_APP, "whatsapp:abc123"))
    assert kept is not None and [i.kind for i in kept.identifiers] == [PHONE_APP]
    assert store.contact_of(TOLD_NAME, LEA) is None
    assert store.forget_now("phone:abc123:Léa") > 0 and store.contact_of(PHONE_APP, "whatsapp:abc123") is None


def test_the_judge_never_unites_a_sheet_made_only_of_her_memory_with_someone_who_talks_to_her(store):
    """Relecture de l'ADR 0355 : un expéditeur du téléphone que rien ne prouve, face à la fiche de quelqu'un qui lui
    parle — c'est l'identité qui les relie (sa mémoire le saura), jamais le juge, comme pour un nom raconté. Avec un
    numéro que le téléphone montre, la fiche n'est plus faite que de sa mémoire : le juge peut."""
    store.observe_now([Observation(PHONE_APP, "whatsapp:abc123", PHONE_SOURCE, "user_1", "Gilles", 2, NOW, NOW),
                       Observation(EMAIL, "gilles@nordis.fr", MAIL, "pro", "Gilles Rousseau", 3, NOW, NOW)])
    phone, linked = store.contact_of(PHONE_APP, "whatsapp:abc123"), store.contact_of(EMAIL, "gilles@nordis.fr")
    store.link(linked, "ext_5")
    assert store.unite(phone, linked) == 0 and store.unite(linked, phone) == 0
    store.observe_now([Observation(PHONE, "+33612345678", PHONE_SOURCE, "user_1", "Gilles", 0, NOW, NOW,
                                   joins=(PHONE_APP, "whatsapp:abc123"))])
    assert store.contact_of(PHONE, "+33612345678") == phone
    assert store.unite(phone, linked) in (phone, linked)


def test_forgetting_a_key_of_her_memory_never_takes_the_sheet_of_someone_who_talks_to_her(store):
    """Relecture de l'ADR 0359 : une clé de sa mémoire que l'oubli d'une personne connue atteint (``held_keys``) peut
    être encore tenue par une fiche reliée à quelqu'un qui lui parle — seule sur sa fiche, elle emportait la fiche
    entière, son adresse comprise. Elle seule part : la fiche est à cette personne, qui s'oublie sur la sienne."""
    store.observe_now([Observation(EMAIL, "gilles@nordis.fr", MAIL, "pro", "Gilles Rousseau", 3, NOW, NOW),
                       Observation(PHONE_APP, "whatsapp:abc123", PHONE_SOURCE, "user_1", "Gilles", 2, NOW, NOW,
                                   joins=(EMAIL, "gilles@nordis.fr"))])
    cid = store.contact_of(EMAIL, "gilles@nordis.fr")
    assert store.contact_of(PHONE_APP, "whatsapp:abc123") == cid
    store.link(cid, "ext_5")
    assert store.forget_now("phone:abc123:Gilles") > 0
    kept = store.sheet(cid)
    assert kept is not None and kept.person == "ext_5" and [i.kind for i in kept.identifiers] == [EMAIL]
    assert store.contact_of(PHONE_APP, "whatsapp:abc123") is None
