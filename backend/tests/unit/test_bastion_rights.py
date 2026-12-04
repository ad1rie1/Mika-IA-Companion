"""Ce qu'elle peut faire d'une machine ici (``plugins/bastion/rights.py``, ADR 0333, 0316) : des fonctions pures, sur
le moteur commun des droits.

- **deux portes** : la machine sert à son propriétaire ou à qui l'a en partage, reconnus, en tête-à-tête ; puis son
  tableau, dont la ligne par défaut est le niveau rangé sur la machine ;
- une ligne fine abaisse son niveau pour une personne ; une ligne au-dessus du niveau rangé y est ramenée ;
- **les plafonds** : rien dans un salon, rien devant une inconnue ; « Invisible », la machine n'existe pas ici ;
- les deux colonnes : la connaître (« La connaît » et au-dessus), y agir (« Sur ton accord », « Seule ») ;
- quand elle travaille seule (une procédure à son heure), la ligne « elle seule », sinon le niveau rangé ;
- **ses comptes** : jamais un compte réservé aux personnes ; à qui a un partage limité à un compte, ce compte seul.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from mika.contracts.bastion import RIGHTS_SORT, BastionRule, machine_resource
from mika.kernel.frame import Audience
from mika.plugins.bastion.rights import OWNED, accounts_for, at_work, here, level_here, table_of
from mika.ports.bastion import ALONE, ASK, CONNECT, INVISIBLE, KNOWS, Account, Machine, MachineShare
from mika.vocab.access import PERSON, SELF, Table
from mika.vocab.episodes import Kind
from mika.vocab.privacy import ChannelTrust
from mika.vocab.rights import Rights

LEA, JULIEN, MARC = "user_2", "user_3", "user_4"


@dataclass
class Store:
    shared: dict[tuple[int, str], str] = field(default_factory=dict)
    rows: list[Account] = field(default_factory=list)
    limited: list[MachineShare] = field(default_factory=list)

    def shared_level(self, machine: int, person: str) -> str:
        return self.shared.get((machine, person), "")

    def accounts(self, machine: int) -> list[Account]:
        return [a for a in self.rows if a.machine == machine]

    def shares(self, *, machine: int | None = None, person: str | None = None) -> list[MachineShare]:
        return [s for s in self.limited if (machine is None or s.machine == machine)
                and (person is None or s.person == person)]


def facing(person: str, *, owner: bool = False, trust: str = ChannelTrust.AUTHENTICATED.value) -> Audience:
    return Audience(persons=(person,), channel="web", public=False, trust=trust, person=person, owner=owner)


def machine(level: str, *, id_: int = 7, owner: str = LEA) -> Machine:
    return Machine(id=id_, owner=owner, key="web", name="Serveur web", host="web.example.org", level=level)


def rights(*lines: BastionRule, id_: int = 7) -> Rights:
    return Rights(tables={RIGHTS_SORT: {machine_resource(id_): Table[BastionRule](lines=lines, default=BastionRule())}})


def test_the_default_line_is_the_level_kept_on_the_machine_and_finer_lines_are_capped_by_it():
    lowered = BastionRule(who=(PERSON + JULIEN,), level=KNOWS)
    above = BastionRule(who=(PERSON + LEA,), level=ALONE)
    table = table_of(rights(lowered, above), machine(ASK))
    assert table.default.level == ASK
    assert [line.level for line in table.lines] == [KNOWS, ASK]  # au plus le niveau rangé


def test_the_owner_and_a_sharer_reach_it_nobody_else():
    store = Store(shared={(7, JULIEN): CONNECT})
    m = machine(ASK)
    lea = here(store, Rights(), m, facing(LEA), Kind.REPLY)
    julien = here(store, Rights(), m, facing(JULIEN), Kind.REPLY)
    marc = here(store, Rights(), m, facing(MARC), Kind.REPLY)
    assert lea is not None and lea.reach == OWNED and lea.level == ASK and lea.allowance.acts
    assert julien is not None and julien.reach == CONNECT and julien.level == ASK
    assert marc is None  # ni à elle ni partagée avec elle : elle n'existe pas ici


def test_a_finer_line_lowers_her_level_for_one_person():
    store = Store(shared={(7, JULIEN): CONNECT})
    table = rights(BastionRule(who=(PERSON + JULIEN,), level=KNOWS))
    julien = here(store, table, machine(ALONE), facing(JULIEN), Kind.REPLY)
    lea = here(store, table, machine(ALONE), facing(LEA), Kind.REPLY)
    assert julien.level == KNOWS and julien.allowance.knows and not julien.allowance.acts
    assert lea.level == ALONE


def test_a_room_or_a_stranger_sees_no_machine_and_invisible_is_nothing():
    m = machine(ALONE)
    room = Audience(persons=(LEA, JULIEN), channel="web", room="salon", public=True,
                    trust=ChannelTrust.AUTHENTICATED.value, person=LEA)
    stranger = facing(LEA, trust=ChannelTrust.ACCOUNT.value)
    assert here(Store(), Rights(), m, room, Kind.REPLY) is None
    assert here(Store(), Rights(), m, stranger, Kind.REPLY) is None
    assert here(Store(), Rights(), machine(INVISIBLE), facing(LEA), Kind.REPLY) is None
    lone = level_here(Rights(), m, room, Kind.REPLY)
    assert lone is None or lone.level == INVISIBLE


def test_at_her_owner_the_line_of_you_names_her_too():
    table = rights(BastionRule(who=(PERSON + LEA,), level=KNOWS))
    got = here(Store(), table, machine(ALONE), facing(LEA, owner=True), Kind.REPLY)
    assert got is not None and got.level == KNOWS


def test_working_alone_she_reads_the_line_of_her_alone_else_the_kept_level():
    assert at_work(Rights(), machine(ASK)) == ASK
    assert at_work(rights(BastionRule(who=(SELF,), level=KNOWS)), machine(ALONE)) == KNOWS


def test_her_accounts_are_never_people_only_and_a_limited_share_keeps_its_one():
    rows = [Account(1, 7, "admin", 10), Account(2, 7, "root", 11, people_only=True), Account(3, 7, "deploy", 12)]
    store = Store(rows=rows, limited=[MachineShare(1, 7, LEA, JULIEN, CONNECT, account=3)])
    m = machine(ASK)
    assert [a.user for a in accounts_for(store, m, LEA)] == ["admin", "deploy"]
    assert [a.user for a in accounts_for(store, m, JULIEN)] == ["deploy"]
