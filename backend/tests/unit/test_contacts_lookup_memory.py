"""Ce que sa mémoire garde d'un contact, dit par sa fiche (ADR 0351) : ``contacts_lookup`` — sur le vrai annuaire et le
vrai outil, sa mémoire en doublure (les deux vues de sa porte, ``KNOWLEDGE`` et ``KNOWLEDGE_ABOUT``, en vraies tables
SQLite : la vraie requête s'y lit, le vrai verdict s'y applique).

- **la fiche retrouve sa personne par le registre de l'identité** (ses vraies fonctions, sur l'état que ses vrais
  réducteurs laissent) : ses clés (un nom raconté ``name:…``, un expéditeur du téléphone ``phone:<empreinte>:<nom>``,
  telle que le journal la nomme) disent qui elle est, et tout ce qu'on a relié à cette personne se lit avec ; quand
  cette personne lui parle, devant ses propriétaires seulement ;
- **rien que le verdict ne laisse dire** : ni le secret confié par un autre, ni ce qu'elle garde pour elle, ni ce
  qu'elle ne tient plus, ni une promesse ; et rien de ce qui vient du téléphone d'un autre ;
- **les mêmes mises en garde que ``memory_search``** : qui l'a confié, ce qu'est une croyance ;
- **bornée** : les plus importants, du plus récent au plus ancien, puis combien il en reste — relus jusqu'au bout ;
- **une fiche qui réunit ce que le registre tient à part le dit** ;
- **« rien compris »** ne se dit que sans fait ni souvenir.

Avant (le 7 décembre 2026), la fiche d'Arthur — un nom raconté, cinq souvenirs — et celle d'Elo — 203 messages sur
Messenger, quatorze souvenirs — disaient toutes deux « rien compris de particulier ».
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import asdict
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import MetaData, create_engine, insert

from mika.adapters.contacts import ContactsStore
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import social as social_c
from mika.contracts import transcript as transcript_c
from mika.faculties.identity.faculty import (
    IDENTITY,
    IdentityState,
    handles_of,
    keys_of,
    root_person,
    spoken_person,
)
from mika.kernel.frame import Audience
from mika.kernel.state import FrozenDict
from mika.plugins.contacts.tools import MEMORY_SCANNED, MEMORY_SHOWN, LookupArgs, contacts_lookup
from mika.ports.contacts import PHONE_APP, PHONE_SOURCE, TOLD, TOLD_NAME, Observation, phone_app_value
from mika.vocab.phrasebook import family, phrase
from mika.vocab.privacy import ChannelTrust, Sensitivity
from tests.fixtures import backend

NOW = 1_790_000_000_000_000
HOUR = 3_600_000_000
DAY = 24 * HOUR
ADRIEN, BEA, CHLOE = "user_1", "user_2", "user_3"
PARIS = ZoneInfo("Europe/Paris")
ARTHUR = "name:aaaaaaaaaaaaaaaa:arthur"
ELO = "phone:abc123def456:Elo Petit Kolala"
NO_FACT = phrase("contacts.tools.lookup.no_fact")


class Mind:
    """Sa mémoire telle que la fiche la lit : les deux vues de sa porte, en tables, et les sujets du journal."""

    def __init__(self, tmp) -> None:
        self.engine = create_engine(f"sqlite:///{tmp / 'mind.db'}")
        meta = MetaData()
        self.items = memory_c.KNOWLEDGE.to_metadata(meta)
        self.about = memory_c.KNOWLEDGE_ABOUT.to_metadata(meta)
        self.links = social_c.relations_table().to_metadata(meta)
        meta.create_all(self.engine)
        self.n = 1000
        self.known: set[str] = set()

    def add(self, about: tuple[str, ...], told_by: tuple[str, ...], text: str, *, kind: str = memory_c.EPISODE_MEMORY,
            status: str = memory_c.ACTIVE_STATUS, born: int = NOW, importance: float = 0.5,
            sensitivity: int = int(Sensitivity.PERSONAL), secret: int = 0, internal_only: int = 0,
            heard_by: tuple[str, ...] | None = None) -> int:
        self.n += 1
        heard = told_by if heard_by is None else heard_by
        with self.engine.begin() as c:
            c.execute(insert(self.items).values(
                id=self.n, kind=kind, text=text, about=json.dumps(list(about)), told_by=json.dumps(list(told_by)),
                heard_by=json.dumps(list(heard)), born_at=born, touched_at=born, status=status, secret=secret,
                internal_only=internal_only, importance=importance, sensitivity=sensitivity, constraints="[]"))
            for key in about:
                c.execute(insert(self.about).values(item=self.n, person=key))
        self.known |= {*about, *told_by}
        return self.n

    def tie(self, item: int, subject: str, other: str, kind: str = "family") -> None:
        """Le lien que porte une croyance, tel que le graphe de ``social`` le range."""
        edge = social_c.KnownRelation(other, kind, "active", item, NOW)
        with self.engine.begin() as c:
            c.execute(insert(self.links).values(subject=subject, key=social_c.relation_key(other, kind, ()),
                                                other=other, item=item, payload=json.dumps(asdict(edge))))

    def query_mind(self, sql, params=()):
        with self.engine.connect() as c:
            return [tuple(r) for r in c.execute(sql)]

    def subjects(self, prefix: str) -> list[str]:
        return sorted(k for k in self.known if k.startswith(prefix))


@pytest.fixture
def ports(tmp_path):
    contacts = ContactsStore(backend.target(tmp_path, "contacts"), now=lambda: NOW)
    contacts.observe_now([
        Observation(TOLD_NAME, ARTHUR, TOLD, ADRIEN, "Arthur", 3, NOW - 18 * DAY, NOW - 3 * DAY),
        Observation(PHONE_APP, phone_app_value("messenger", ELO), PHONE_SOURCE, ADRIEN, "Elo Petit Kolala", 203,
                    NOW - 13 * DAY, NOW, thread="t1")])
    yield {"contacts": contacts, "store": Mind(tmp_path)}
    contacts.close()


#: l'identité d'un test : l'état que ses vrais réducteurs laissent après les liaisons du test (``bind``) ; Chloé a
#: une adresse. Repartie de zéro d'un test à l'autre
START = IdentityState(by_person=FrozenDict({CHLOE: ("ext_9",)}))
STATE = [START]


@pytest.fixture(autouse=True)
def unbound():
    yield
    STATE[0] = START


def bind(key: str, person: str | None) -> None:
    """Une liaison de l'identité (``identity.name_bound``), passée par son vrai réducteur."""
    reduce = next(r.fn for r in IDENTITY.reducers if identity_c.NAME_BOUND in r.types)
    STATE[0] = reduce(STATE[0], SimpleNamespace(data=identity_c.NameBound(name=key, person=person)), None)


def known(key):
    """L'identité, lue par ses vraies fonctions sur l'état du test : ce qu'une clé vaut devant qui écoute
    (``PERSON``), sa personne au registre (``KNOWN``), toutes les clés de cette personne (``KEYS``)."""
    family, arg = getattr(key, "family", None), getattr(key, "arg", None)
    if key == identity_c.OWNERS:
        return (ADRIEN,)
    if key == identity_c.IDENTITY(CHLOE):
        return SimpleNamespace(name="Chloé")
    if family is identity_c.IDENTITY:
        return SimpleNamespace(name={ADRIEN: "Adrien", BEA: "Béa"}.get(arg, ""))
    if family is identity_c.HANDLES:
        return handles_of(STATE[0], arg)
    if family is identity_c.PERSON:
        return spoken_person(STATE[0], arg)
    if family is identity_c.KNOWN:
        return root_person(STATE[0], arg)
    if family is identity_c.KEYS:
        return keys_of(STATE[0], arg)
    if family is identity_c.PRESUMED:
        return ""
    if family is transcript_c.LAST_FROM:
        return 0  # personne ne lui a encore écrit : Chloé a un compte, sans plus
    return None


def private(person: str, *, owner: bool) -> Audience:
    """En tête-à-tête, avec une personne reconnue : sa fiche ouverte, le personnel d'autrui seulement si elle était
    là."""
    return Audience(persons=(person,), channel="web", public=False, trust=ChannelTrust.AUTHENTICATED.value,
                    person=person, owner=owner, private_ok=True, level=int(Sensitivity.ANODYNE),
                    witness_level=int(Sensitivity.PERSONAL), untied_level=int(Sensitivity.ANODYNE))


def ask(ports, audience: Audience, name: str) -> str:
    frame = SimpleNamespace(audience=audience, episode=SimpleNamespace(kind="REPLY"), get=known,
                            local=lambda t=None: datetime.fromtimestamp((NOW if t is None else t) / 1e6, PARIS))
    return asyncio.run(contacts_lookup(LookupArgs(name=name), SimpleNamespace(frame=frame, ports=ports)))


def kept(text: str, when: str) -> str:
    return phrase("contacts.tools.lookup.memory", text=text, when=when)


def test_a_person_she_was_told_about_says_what_her_memory_keeps(ports):
    mind = ports["store"]
    mind.add((ARTHUR, ADRIEN), (ADRIEN,), "Adrien a un fils, Arthur.", kind=memory_c.BELIEF, born=NOW - 20 * DAY)
    mind.add((ARTHUR,), (ADRIEN,), "Arthur a des tests auditifs après son opération.", born=NOW - DAY)
    got = ask(ports, private(ADRIEN, owner=True), "Arthur")
    lines = got.splitlines()
    # du plus récent au plus ancien, chacun daté ; et plus de « rien compris »
    assert lines[-2] == kept("Arthur a des tests auditifs après son opération.", "hier")
    # une croyance dit ce qu'elle est, comme dans ``memory_search``
    nature = family("memory.recall.nature")["claim"]
    assert lines[-1].startswith("  · dans ta mémoire (le ")
    assert lines[-1].endswith(f": Adrien a un fils, Arthur. ({nature})")
    assert NO_FACT not in got and ARTHUR not in got  # la clé de sa mémoire ne se dit pas


def test_a_sender_of_the_phone_says_what_the_phone_showed_her_and_its_app(ports):
    """Elo écrit sur Messenger : ce que le téléphone a montré est rangé sous sa clé d'expéditeur
    (``phone:<empreinte>:<nom>``), confié par elle et par la personne qui l'a montré."""
    mind = ports["store"]
    mind.add((ELO,), (ELO, ADRIEN), "J'ai lu dans les messages d'Adrien qu'Elo a payé un bon d'achat qui a bugué.")
    got = ask(ports, private(ADRIEN, owner=True), "Elo")
    assert kept("J'ai lu dans les messages d'Adrien qu'Elo a payé un bon d'achat qui a bugué.", "aujourd'hui") in got
    assert "(Messenger, sous le nom « Elo Petit Kolala »)" in got and "une messagerie" not in got
    assert NO_FACT not in got and "abc123def456" not in got


def test_nothing_the_verdict_of_her_memory_would_not_say_here(ports):
    mind = ports["store"]
    mind.add((ARTHUR,), (ADRIEN,), "Arthur va au centre aéré.")
    mind.add((ARTHUR,), (BEA,), "Arthur a redoublé, garde-le pour toi.", secret=1)  # le secret d'une autre
    mind.add((ARTHUR,), (BEA,), "Arthur voit une orthophoniste.")  # personnel, confié par une autre, sans lien
    mind.add((ARTHUR,), (ADRIEN,), "Je trouve qu'Adrien couve trop Arthur.", internal_only=1)  # gardé pour elle
    mind.add((ARTHUR,), (ADRIEN,), "Arthur a six ans.", status=memory_c.SUPERSEDED_STATUS)  # elle ne le tient plus
    mind.add((ARTHUR,), (ADRIEN,), "Rappeler le cadeau d'Arthur.", kind=memory_c.PROMISE)  # pas un souvenir
    got = ask(ports, private(ADRIEN, owner=True), "Arthur")
    assert "centre aéré" in got and got.count("dans ta mémoire") == 1
    for hidden in ("redoublé", "orthophoniste", "couve", "six ans", "cadeau"):
        assert hidden not in got, hidden
    # ce qui ne peut pas se dire ne se compte pas non plus : rien ne dit qu'il en reste
    assert "memory_search" not in got


def test_what_another_person_s_phone_showed_is_not_hers_to_hear(ports):
    """La fiche se lit dans ce que la personne en face voit : Béa ne voit ni le téléphone d'Adrien, ni ce qu'il a
    raconté — la fiche n'existe pas pour elle, sa mémoire ne s'y lit donc pas."""
    mind = ports["store"]
    mind.add((ELO,), (ELO, ADRIEN), "Elo n'a plus de carte bancaire.")
    mind.add((ARTHUR,), (ADRIEN,), "Arthur va au centre aéré.", sensitivity=int(Sensitivity.ANODYNE))
    for name in ("Elo", "Arthur"):
        assert ask(ports, private(BEA, owner=False), name) == phrase("contacts.tools.lookup.nobody", name=name)


def test_the_most_important_ones_then_how_many_remain(ports):
    mind = ports["store"]
    for i in range(MEMORY_SHOWN + 3):
        mind.add((ARTHUR,), (ADRIEN,), f"Souvenir numéro {i}.", born=NOW - i * DAY, importance=0.2)
    mind.add((ARTHUR,), (ADRIEN,), "Arthur est le fils d'Adrien.", born=NOW - 40 * DAY, importance=0.9)
    got = ask(ports, private(ADRIEN, owner=True), "Arthur")
    lines = [x for x in got.splitlines() if "dans ta mémoire (" in x]
    assert len(lines) == MEMORY_SHOWN
    assert lines[-1].endswith("Arthur est le fils d'Adrien.")  # le plus important y est, à sa date (le plus ancien)
    assert lines[0].endswith("Souvenir numéro 0.")  # puis les plus récents
    assert got.endswith(phrase("contacts.tools.lookup.memory_more.many", count=4))
    mind.add((ELO,), (ELO, ADRIEN), "Premier.", importance=0.9)
    for i in range(MEMORY_SHOWN):
        mind.add((ELO,), (ELO, ADRIEN), f"Suivant {i}.")
    assert ask(ports, private(ADRIEN, owner=True), "Elo").endswith(phrase("contacts.tools.lookup.memory_more.one"))


def test_what_says_who_he_is_to_someone_comes_before_what_weighs_more(ports):
    """Plus de souvenirs importants qu'elle n'en dit, et une croyance qui porte un lien (ADR 0357) : qui Arthur est
    pour Adrien fait partie de ce qu'elle lit, même la moins importante — les mêmes éléments, le même compte."""
    mind = ports["store"]
    for i in range(MEMORY_SHOWN + 3):
        mind.add((ARTHUR,), (ADRIEN,), f"Souvenir numéro {i}.", born=NOW - i * DAY, importance=0.9)
    son = mind.add((ARTHUR, ADRIEN), (ADRIEN,), "Arthur est le fils d'Adrien.", kind=memory_c.BELIEF,
                   born=NOW - 40 * DAY, importance=0.1)
    without = ask(ports, private(ADRIEN, owner=True), "Arthur")
    assert "Arthur est le fils d'Adrien." not in without  # contrôle : sans lien, elle ne passe pas le plafond
    mind.tie(son, ADRIEN, ARTHUR)
    got = ask(ports, private(ADRIEN, owner=True), "Arthur")
    lines = [x for x in got.splitlines() if "dans ta mémoire (" in x]
    assert len(lines) == MEMORY_SHOWN and "Arthur est le fils d'Adrien." in lines[-1]
    assert got.endswith(phrase("contacts.tools.lookup.memory_more.many", count=4))


def test_nothing_understood_is_said_only_without_fact_nor_memory(ports):
    assert ask(ports, private(ADRIEN, owner=True), "Arthur").endswith(NO_FACT)
    ports["store"].add((ARTHUR,), (ADRIEN,), "Arthur aime les Lego.")
    assert NO_FACT not in ask(ports, private(ADRIEN, owner=True), "Arthur")
    # sans journal branché, la fiche se dit comme avant
    assert ask({"contacts": ports["contacts"]}, private(ADRIEN, owner=True), "Arthur").endswith(NO_FACT)


def test_a_sheet_linked_to_someone_who_talks_to_her_reads_that_person_only_for_her_owners(ports):
    """Reliée à Chloé (qui lui parle), la fiche lit aussi ce que sa mémoire range sous Chloé et ses moyens de
    communication — devant une propriétaire, qui voit le lien ; jamais devant une autre."""
    contacts, mind = ports["contacts"], ports["store"]
    morel = "name:cccccccccccccccc:chloe morel"  # Adrien et Béa lui en ont parlé ; l'identité l'a reliée à Chloé
    contacts.observe_now([Observation(TOLD_NAME, morel, TOLD, ADRIEN, "Chloé Morel", 1, NOW - HOUR, NOW),
                          Observation(TOLD_NAME, morel, TOLD, BEA, "Chloé Morel", 1, NOW - HOUR, NOW)])
    contacts.link(contacts.contact_of(TOLD_NAME, morel), CHLOE)
    anodyne = int(Sensitivity.ANODYNE)
    mind.add((CHLOE,), (CHLOE,), "Chloé aime le thé fumé.", sensitivity=anodyne)
    mind.add(("ext_9",), ("ext_9",), "Chloé joue du violoncelle.", sensitivity=anodyne)
    mind.add((CHLOE,), (CHLOE,), "Chloé cherche un autre poste.")  # personnel, confié par elle seule
    to_owner = ask(ports, private(ADRIEN, owner=True), "Chloé")
    assert "thé fumé" in to_owner and "violoncelle" in to_owner and "autre poste" not in to_owner
    to_other = ask(ports, private(BEA, owner=False), "Chloé")
    assert "Chloé Morel" in to_other and "dans ta mémoire" not in to_other and to_other.endswith(NO_FACT)


def test_what_was_bound_to_the_person_of_a_sheet_is_read_with_it(ports):
    """Adrien lui a aussi parlé d'« Elo » : une mention à part, que rien ne rattache à la fiche du téléphone. Un
    opérateur dit que c'est la même personne (dans l'identité) : la fiche le lit, sans qu'aucun souvenir soit
    réécrit — et un souvenir qui les concerne toutes les deux ne se dit qu'une fois."""
    mind = ports["store"]
    mention = "name:eeeeeeeeeeeeeeee:elo"
    mind.add((mention,), (ADRIEN,), "Elo est la compagne d'Adrien.", kind=memory_c.BELIEF)
    mind.add((ELO, ARTHUR), (ELO, ADRIEN), "Elo garde Arthur mercredi.")
    before = ask(ports, private(ADRIEN, owner=True), "Elo")
    assert "compagne" not in before and before.count("garde Arthur") == 1
    bind(mention, ELO)
    after = ask(ports, private(ADRIEN, owner=True), "Elo")
    assert "Elo est la compagne d'Adrien." in after and after.count("garde Arthur") == 1
    # un souvenir concerne autant de personnes qu'il en nomme : la fiche d'Arthur le dit aussi
    assert "Elo garde Arthur mercredi." in ask(ports, private(ADRIEN, owner=True), "Arthur")


def test_a_name_bound_to_someone_who_talks_follows_her_only_for_her_owners(ports):
    """L'identité a relié « Chloé Morel », dont Adrien et Béa lui ont parlé, à la Chloé qui lui écrit : devant une
    propriétaire, la fiche lit ce que sa mémoire range sous Chloé ; devant une autre, seulement ce qui est rangé
    sous le nom raconté — sinon la fiche dirait à qui elle est reliée."""
    contacts, mind = ports["contacts"], ports["store"]
    morel = "name:cccccccccccccccc:chloe morel"
    contacts.observe_now([Observation(TOLD_NAME, morel, TOLD, ADRIEN, "Chloé Morel", 1, NOW - HOUR, NOW),
                          Observation(TOLD_NAME, morel, TOLD, BEA, "Chloé Morel", 1, NOW - HOUR, NOW)])
    bind(morel, CHLOE)
    anodyne = int(Sensitivity.ANODYNE)
    mind.add((CHLOE,), (CHLOE,), "Chloé aime le thé fumé.", sensitivity=anodyne)
    mind.add((morel,), (BEA,), "Chloé Morel donne des cours de piano.", sensitivity=anodyne)
    to_owner = ask(ports, private(ADRIEN, owner=True), "Chloé")
    assert "thé fumé" in to_owner and "cours de piano" in to_owner
    to_other = ask(ports, private(BEA, owner=False), "Chloé")
    assert "cours de piano" in to_other and "thé fumé" not in to_other


def test_a_confidence_keeps_the_warning_memory_search_would_give(ports):
    """Adrien était là quand Béa a confié quelque chose d'Arthur : il peut l'entendre, mais la ligne dit, comme
    ``memory_search``, qui l'a confié — qu'elle ne le répète pas comme un fait anodin. Une croyance dit ce qu'elle
    est."""
    mind = ports["store"]
    mind.add((ARTHUR,), (BEA,), "Arthur voit une orthophoniste.", heard_by=(BEA, ADRIEN))
    mind.add((ARTHUR,), (ADRIEN,), "Arthur finira ingénieur.", kind=memory_c.BELIEF,
             sensitivity=int(Sensitivity.ANODYNE))
    got = ask(ports, private(ADRIEN, owner=True), "Arthur")
    line = next(x for x in got.splitlines() if "orthophoniste" in x)
    assert line.endswith(phrase("memory.tag.private_one", who="Béa"))
    belief = next(x for x in got.splitlines() if "ingénieur" in x)
    assert belief.endswith(f"({family('memory.recall.nature')['claim']})")


def test_what_cannot_be_said_does_not_hide_what_can(ports):
    """Soixante confidences d'une autre, plus importantes, ne font pas « rien compris » : la fiche relit jusqu'au
    bout, et compte ce qui reste."""
    mind = ports["store"]
    for i in range(MEMORY_SCANNED + 5):
        mind.add((ARTHUR,), (BEA,), f"Confidence de Béa {i}.", importance=0.9)
    for i in range(MEMORY_SHOWN + 2):
        mind.add((ARTHUR,), (ADRIEN,), f"Arthur, jour {i}.", importance=0.1, born=NOW - i * DAY)
    got = ask(ports, private(ADRIEN, owner=True), "Arthur")
    assert NO_FACT not in got and "Confidence" not in got
    assert got.count("dans ta mémoire (") == MEMORY_SHOWN
    assert got.endswith(phrase("contacts.tools.lookup.memory_more.many", count=2))


def test_a_sheet_that_joins_what_the_registry_holds_apart_says_so(ports):
    """L'annuaire a réuni sur une fiche l'« Elo » du téléphone et une « Elo » racontée (son juge, un geste) ; le
    registre de l'identité les tient encore pour deux personnes : la fiche le dit, elle n'attribue pas en silence à
    l'une ce qu'elle sait de l'autre. Une fois reliées dans l'identité, plus rien à dire."""
    contacts, mind = ports["contacts"], ports["store"]
    mention = "name:eeeeeeeeeeeeeeee:elo"
    contacts.observe_now([Observation(TOLD_NAME, mention, TOLD, ADRIEN, "Elo", 1, NOW - HOUR, NOW)])
    told, phone = contacts.contact_of(TOLD_NAME, mention), contacts.contact_of(PHONE_APP, phone_app_value(
        "messenger", ELO))
    assert contacts.merge(phone, told)
    mind.add((mention,), (ADRIEN,), "Elo est la compagne d'Adrien.", kind=memory_c.BELIEF)
    mind.add((ELO,), (ELO, ADRIEN), "Elo n'a plus de carte bancaire.")
    apart = phrase("contacts.tools.lookup.memory_apart", count=2)
    got = ask(ports, private(ADRIEN, owner=True), "Elo")
    assert apart in got and "compagne" in got and "carte bancaire" in got
    bind(mention, ELO)
    assert apart not in ask(ports, private(ADRIEN, owner=True), "Elo")


def test_someone_she_only_knows_is_read_through_the_registry_for_anyone_who_sees_the_sheet(ports):
    """Béa aussi lui a parlé d'Arthur, dans une autre conversation ; l'identité a réuni les deux mentions. Aucune
    ne lui parle : rien à cacher du lien — devant Béa, la fiche lit les deux, chacune sous le verdict (ce qu'Adrien
    a dit de personnel ne se dit pas à Béa)."""
    contacts, mind = ports["contacts"], ports["store"]
    other = "name:bbbbbbbbbbbbbbbb:arthur"
    contacts.observe_now([Observation(TOLD_NAME, other, TOLD, BEA, "Arthur", 1, NOW - HOUR, NOW)])
    anodyne = int(Sensitivity.ANODYNE)
    mind.add((ARTHUR,), (ADRIEN,), "Arthur va au centre aéré.", sensitivity=anodyne)
    mind.add((ARTHUR,), (ADRIEN,), "Arthur a des tests auditifs.")
    mind.add((other,), (BEA,), "Arthur adore les dinosaures.", sensitivity=anodyne)
    alone = ask(ports, private(BEA, owner=False), "Arthur")
    assert "dinosaures" in alone and "centre aéré" not in alone
    bind(other, ARTHUR)
    joined = ask(ports, private(BEA, owner=False), "Arthur")
    assert "dinosaures" in joined and "centre aéré" in joined and "tests auditifs" not in joined
