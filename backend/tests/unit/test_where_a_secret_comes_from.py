"""D'où vient un secret (ADR 0385) : seul ce qu'on lui a **demandé** de taire en ferme d'autres par ressemblance.

- ce qui ressemble à un secret demandé se ferme, et n'en ferme pas un second ;
- ce qu'elle a lu à un service gardé en confidence reste fermé, sans fermer ce qui lui ressemble ni ce qu'elle savait
  déjà d'ailleurs ;
- le modèle qui dit « secret » sans qu'une demande se voie ferme l'élément, rien d'autre ;
- un journal d'avant, qui ne disait pas d'où venait un secret, se relit dans ses messages ;
- l'opératrice lève ceux que personne n'avait demandés : ils retrouvent leur sensibilité, partout où ils étaient fermés.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace as NS

import pytest

from mika.app import cli
from mika.app.cli import memory as cli_memory
from mika.contracts import memory as mc
from mika.contracts import runtime as rt
from mika.faculties.memory import kept
from mika.faculties.memory.extraction import Extraction, XCroyance, XSouvenir
from mika.faculties.memory.faculty import MemoryState, _noted, _unsealed
from mika.faculties.memory.kept import floored
from mika.faculties.memory.life_archive import decode
from mika.faculties.memory.params import MemoryParams
from mika.faculties.memory.secrets import kept_secrets, unasked
from mika.faculties.social.faculty import SocialState, _knit, _ties
from mika.kernel.clock import DAY
from mika.kernel.events import Content, Origin
from mika.vocab.privacy import Sensitivity
from tests.fixtures.mika import connect
from tests.unit.test_cli_operator import _journal, _live, _read
from tests.unit.test_knowledge_coherence import CX, FRAME, Store
from tests.unit.test_memory_consolidation import hushed_thread

ALICE, BOB = "user_2", "user_3"
CONFIDENCE, PERSONAL = int(Sensitivity.CONFIDENCE), int(Sensitivity.PERSONAL)
SERVER = "Alice m'a montré les disques et la mémoire de son serveur de jeux"


class Told(Store):
    """Sa mémoire et le fil, avec les événements que relit un secret d'avant."""

    def __init__(self) -> None:
        super().__init__()
        self.journal: dict[int, NS] = {}

    def get_events(self, seqs):
        return [self.journal[s] for s in sorted(set(seqs)) if s in self.journal]

    def said(self, seq: int, text: str, *, person: str = ALICE) -> None:
        self.execute("INSERT INTO thread(id,at,role,person,text) VALUES(?,?,?,?,?)", (seq, DAY + seq, "user", person, text))

    def answered(self, seq: int, reply_to: int, *, floor: int = 0, person: str = ALICE) -> None:
        self.execute("INSERT INTO thread(id,at,role,person,text,reply_to) VALUES(?,?,?,?,?,?)",
                     (seq, DAY + seq, "assistant", person, "voilà", reply_to))
        self.journal[seq] = NS(seq=seq, type=rt.UTTERANCE.name,
                               data=json.dumps({"target": person, "floor": floor, "reply_to": reply_to}))

    def row(self, item: int) -> tuple[bool, str, int]:
        (found,) = self.query("SELECT secret, secret_from, sensitivity FROM memory_items WHERE id=?", (item,))
        return bool(found[0]), found[1], int(found[2])

    def heard(self, item: int) -> list[tuple[bool, str]]:
        return [(bool(s), why) for s, why in self.query(
            "SELECT secret, secret_from FROM memory_testimonies WHERE item=? ORDER BY seq", (item,))]


@pytest.fixture
def db():
    db = Told()
    yield db
    db.conn.close()


def told(text: str, *, by: str = ALICE, about: tuple[str, ...] = (ALICE,), sens: int = PERSONAL, **kw):
    return mc.BELIEVED.draft(text=Content.of(text, level=sens), about=about, told_by=(by,), heard_by=(by,),
                             sensitivity=sens, **kw)


def lived(text: str, *, sens: int = PERSONAL, **kw):
    return mc.REMEMBERED.draft(text=Content.of(text, level=sens), about=(ALICE,), told_by=(ALICE,), heard_by=(ALICE,),
                               sensitivity=sens, **kw)


async def reread(db, ex: Extraction, conv=None):
    frame, thread, people = hushed_thread()
    return await kept._drafts(ex, frame, MemoryState(), db, conv or thread, people, [], [], None, MemoryParams(), "t")


def plain_thread(*said: str):
    """Un fil où Alice ne demande rien."""
    _frame, conv, _people = hushed_thread()
    lines = tuple(kept.replace(conv.lines[0], seq=201 + i, text=text) for i, text in enumerate(said))
    return kept.replace(conv, lines=lines)


# ── ce qui en ferme d'autres ──────────────────────────────────────────────


async def test_what_resembles_an_asked_secret_closes_and_the_chain_stops_there(db):
    db.put(told("Alice démissionne de son agence en mars", secret=True, secret_from=mc.ASKED), 1)
    near = "Alice prépare sa démission : elle a vu le directeur de l'agence à Nantes"
    further = "Alice va visiter Nantes et le directeur du musée lui fera la visite"
    conv = plain_thread("j'ai vu le directeur hier", "je vais à Nantes samedi")
    (first,) = await reread(db, Extraction(croyances=[XCroyance(texte=near, personnes=["Alice"], messages=[201])]), conv)
    assert (first.data.secret, first.data.secret_from) == (True, mc.GUESSED)
    db.put(first, 2)
    assert kept_secrets(db, [ALICE]) == ["Alice démissionne de son agence en mars"]
    # deux mots en commun avec le second, aucun avec le premier : l'ancienne règle le fermait aussi
    (second,) = await reread(db, Extraction(croyances=[XCroyance(texte=further, personnes=["Alice"], messages=[202])]),
                             conv)
    assert (second.data.secret, second.data.secret_from) == (False, "")


async def test_a_request_seen_in_the_messages_is_an_asked_secret(db):
    hushed = "Alice démissionne de son agence en mars"
    (draft,) = await reread(db, Extraction(croyances=[XCroyance(texte=hushed, personnes=["Alice"], messages=[101])]))
    assert (draft.data.secret, draft.data.secret_from) == (True, mc.ASKED)


async def test_the_model_alone_closes_an_item_and_nothing_else(db):
    conv = plain_thread("mon serveur de jeux a planté", "j'ai remis de la mémoire dans le serveur")
    flagged = XSouvenir(texte="Alice m'a dit que son serveur de jeux avait planté", personnes=["Alice"], messages=[201],
                        secret=True)
    after = XSouvenir(texte="Alice a remis de la mémoire dans son serveur de jeux", personnes=["Alice"], messages=[202])
    one, two = await reread(db, Extraction(souvenirs=[flagged, after]), conv)
    assert (one.data.secret, one.data.secret_from) == (True, mc.GUESSED)
    assert not two.data.secret
    db.put(one, 1)
    assert kept_secrets(db, [ALICE]) == []


def test_what_a_service_told_her_stays_closed_and_closes_nothing_else(db):
    conv = plain_thread("regarde mon serveur")
    conv = kept.replace(conv, lines=(kept.replace(conv.lines[0], floor=CONFIDENCE),))
    (served, asked) = floored([lived(SERVER, sources=(201,)),
                               lived("Alice cache une panne", sources=(201,), secret=True, secret_from=mc.ASKED)], conv)
    assert (served.data.secret, served.data.secret_from, served.data.sensitivity) == (True, mc.SERVED, CONFIDENCE)
    assert asked.data.secret_from == mc.ASKED  # une vraie demande reste une demande
    db.put(served, 1)
    assert kept_secrets(db, [ALICE]) == []


# ── ce qu'un secret ferme dans l'élément ──────────────────────────────────


def test_a_served_testimony_does_not_close_what_she_already_knew(db):
    relation = mc.Relation(subject=ALICE, other=BOB, kind="friend", status="active")
    social = _knit(SocialState(), db.put(told("Alice est amie avec Bob", relations=(relation,)), 1), CX)
    served = mc.ATTESTED.draft(item=1, told_by=(ALICE,), heard_by=(ALICE,), about=(ALICE,), sensitivity=CONFIDENCE,
                               **mc.sealed(mc.SERVED))
    assert mc.withdrawals(mc.ATTESTED.name, served.data, 2) == ()
    social = _knit(social, db.put(served, 2), CX)
    assert db.row(1) == (False, "", PERSONAL)
    assert db.heard(1) == [(False, ""), (True, mc.SERVED)]
    assert _ties(social, CX, BOB) == (ALICE,)
    assert json.loads(db.query("SELECT payload FROM social_relations")[0][0])["secret"] is False
    # la même chose, demandée : tout se ferme, et le dit
    asked = mc.ATTESTED.draft(item=1, told_by=(ALICE,), heard_by=(ALICE,), about=(ALICE,), restricts=True, everyone=True,
                              sensitivity=CONFIDENCE, **mc.sealed(mc.ASKED))
    assert mc.withdrawals(mc.ATTESTED.name, asked.data, 3) == (mc.Withdrawal(1, mc.SECRET),)
    social = _knit(social, db.put(asked, 3), CX)
    assert db.row(1) == (True, mc.ASKED, CONFIDENCE)
    assert db.heard(1) == [(True, mc.ASKED), (True, mc.ASKED)]
    assert _ties(social, CX, BOB) == ()


def test_a_memory_heard_again_from_a_service_keeps_its_own_rights(db):
    db.put(lived(SERVER), 1)
    db.put(mc.REINFORCED.draft(item=1, sensitivity=CONFIDENCE, **mc.sealed(mc.SERVED)), 2)
    assert db.row(1) == (False, "", PERSONAL)
    db.put(mc.REINFORCED.draft(item=1, sensitivity=CONFIDENCE, **mc.sealed(mc.GUESSED)), 3)
    assert db.row(1) == (True, mc.GUESSED, CONFIDENCE)
    db.put(mc.REINFORCED.draft(item=1, **mc.sealed(mc.ASKED)), 4)
    db.put(mc.REINFORCED.draft(item=1, **mc.sealed(mc.GUESSED)), 5)
    assert db.row(1) == (True, mc.ASKED, CONFIDENCE)  # une demande l'emporte, et le reste


def test_an_asked_discretion_of_an_old_journal_is_asked(db):
    db.put(told("Alice déménage à Nantes"), 1)
    db.put(mc.ATTESTED.draft(item=1, told_by=(ALICE,), heard_by=(ALICE,), restricts=True, everyone=True, secret=True,
                             sensitivity=CONFIDENCE), 2)
    assert db.row(1) == (True, mc.ASKED, CONFIDENCE) and kept_secrets(db, [ALICE]) == ["Alice déménage à Nantes"]


def test_a_moment_moved_keeps_what_closed_it(db):
    noted = db.put(mc.EVENT_NOTED.draft(text=Content.of("L'entretien d'Alice"), when=FRAME.now, about=(ALICE,),
                                        told_by=(ALICE,), **mc.sealed(mc.ASKED)), 1)
    ev = mc.life_event_of(1, noted.data)
    assert kept.carried(db, ev) == mc.sealed(mc.ASKED)
    assert kept.carried(db, kept.replace(ev, secret=False), mc.GUESSED) == mc.sealed(mc.GUESSED)


# ── un journal d'avant, et ce qui se lève ─────────────────────────────────


def before(db) -> None:
    """Six secrets d'un journal qui ne disait pas d'où ils venaient."""
    db.said(11, "je quitte mon mari, dis-le à personne")
    db.said(21, "j'ai été licenciée")
    db.said(22, "garde ça pour toi")
    db.said(31, "regarde mon serveur")
    db.answered(32, 31, floor=CONFIDENCE)
    db.said(41, "j'ai changé la mémoire du serveur")
    db.answered(42, 41)
    for i in range(5):  # la demande suivante est loin
        db.said(50 + i, "et sinon ?")
    db.put(told("Alice quitte son mari", secret=True, sources=(11,), sens=CONFIDENCE), 1)
    db.put(told("Alice a été licenciée", secret=True, sources=(21,)), 2)
    db.put(lived(SERVER, secret=True, sources=(31,), sens=CONFIDENCE), 3)
    db.put(told("Alice a changé la mémoire de son serveur", secret=True, sources=(41, 42)), 4)
    db.put(told("Je trouve Bob pénible", about=(BOB,), secret=True, sources=(41,), sens=CONFIDENCE,
                origin=mc.OWN_PRELIMINARY, knowledge_kind="opinion"), 5)
    db.put(mc.REMEMBERED.draft(text=Content.of("J'ai menti à Alice"), about=(ALICE,), heard_by=(ALICE,), secret=True,
                               lie=True, sources=(41,)), 6)


def test_an_old_secret_is_read_again_in_its_messages(db):
    before(db)
    assert [item.id for item in unasked(db)] == [4]
    assert kept_secrets(db, [ALICE]) == ["Alice a été licenciée", "Alice quitte son mari"]


def test_a_lifted_secret_finds_its_sensitivity_again_and_the_others_stay_closed(db):
    before(db)
    db.put(mc.UNSEALED.draft(items=(1, 2, 3, 4, 5)), 7)  # tout listé à tort : la projection ne lève que l'indû
    assert db.row(4) == (False, "", PERSONAL) and db.heard(4) == [(False, "")]
    assert db.row(5)[0]  # son avis à elle
    db.put(told("Alice part vivre à Nantes", **mc.sealed(mc.ASKED)), 8)
    db.put(lived(SERVER, **mc.sealed(mc.SERVED)), 9)
    db.put(mc.UNSEALED.draft(items=(8, 9)), 10)
    assert db.row(8)[:2] == (True, mc.ASKED) and db.row(9)[:2] == (True, mc.SERVED)


def test_a_lifted_moment_and_a_lifted_tie_open_everywhere(db):
    noted = db.put(mc.EVENT_NOTED.draft(text=Content.of("Alice reçoit son serveur"), when=FRAME.now + DAY, about=(ALICE,),
                                        told_by=(ALICE,), secret=True), 1, FRAME.now)
    cx = NS(params=MemoryParams(), facts=NS(get=lambda _r: None), now=FRAME.now)
    state = _noted(MemoryState(), noted, cx)
    relation = mc.Relation(subject=ALICE, other=BOB, kind="friend", status="active")
    social = _knit(SocialState(), db.put(told("Alice est amie avec Bob", secret=True, relations=(relation,)), 2), CX)
    assert state.events[1].secret and _ties(social, CX, BOB) == ()
    lifted = db.put(mc.UNSEALED.draft(items=(1, 2)), 3)
    assert not _unsealed(state, lifted, cx).events[1].secret
    assert not decode(db.query("SELECT payload FROM memory_life WHERE id=1")[0][0]).secret
    assert _ties(_knit(social, lifted, CX), CX, BOB) == (ALICE,)
    assert json.loads(db.query("SELECT payload FROM social_relations")[0][0])["secret"] is False


def test_the_operator_reads_the_list_then_lifts_from_the_command_line(tmp_path, capsys):
    async def scene(kernel) -> None:
        await connect(kernel, ALICE, "Alice")
        await kernel.mind.append(
            [told("Alice a changé la mémoire de son serveur", secret=True),
             told("Alice part vivre à Nantes", **mc.sealed(mc.ASKED))],
            emitter=mc.OWNER, correlation="essai", origin=Origin.EXTERNAL)

    _live(tmp_path, scene)
    (listed,) = asyncio.run(cli_memory.listed(tmp_path))["secrets"]
    assert listed["texte"] == "Alice a changé la mémoire de son serveur" and listed["sensibilité"] == PERSONAL
    asked = _read(tmp_path, "SELECT id FROM memory_items WHERE secret_from = ?", (mc.ASKED,))[0][0]
    assert cli.main(["--data", str(tmp_path), "secrets", "--lever", str(asked)]) == 1  # demandé : refusé
    assert not _journal(tmp_path, mc.UNSEALED.name)
    capsys.readouterr()
    assert cli.main(["--data", str(tmp_path), "secrets", "--tous"]) == 0
    assert json.loads(capsys.readouterr().out)["levés"] == [listed["numéro"]]
    assert cli.main(["--data", str(tmp_path), "secrets"]) == 0
    assert json.loads(capsys.readouterr().out)["secrets"] == []
    assert _journal(tmp_path, rt.OPERATED.name)  # audité, comme dans la console


def test_lifting_everything_leaves_what_resembles_a_secret_she_was_asked_to_keep(tmp_path, capsys):
    """Dans un journal d'avant, rien ne disait qu'une note était fermée parce qu'elle laisse deviner un vrai secret :
    la liste le signale, « tout lever » la laisse, son numéro la lève."""
    async def scene(kernel) -> None:
        await connect(kernel, ALICE, "Alice")
        await kernel.mind.append(
            [told("Alice part vivre à Nantes avec son frère", **mc.sealed(mc.ASKED)),
             told("Alice cherche un appartement à Nantes pour vivre au calme", secret=True),
             told("Alice a changé la mémoire de son serveur", secret=True)],
            emitter=mc.OWNER, correlation="essai", origin=Origin.EXTERNAL)

    _live(tmp_path, scene)
    near, plain = asyncio.run(cli_memory.listed(tmp_path))["secrets"]
    assert (near["ressemble_à_un_secret_demandé"], plain["ressemble_à_un_secret_demandé"]) == (True, False)
    assert cli.main(["--data", str(tmp_path), "secrets", "--tous"]) == 0
    assert json.loads(capsys.readouterr().out) == {"ok": True, "levés": [plain["numéro"]], "laissés": [near["numéro"]]}
    assert cli.main(["--data", str(tmp_path), "secrets", "--lever", str(near["numéro"])]) == 0
    assert asyncio.run(cli_memory.listed(tmp_path))["secrets"] == []
