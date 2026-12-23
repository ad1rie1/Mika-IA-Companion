"""Les liens entre personnes, tels qu'elle les lit (ADR 0357).

Un lien n'a pas de texte à lui : ses mots sont la croyance qui le porte (« Sam a un fils, Hugo »). Ce fichier garde
ce que cette croyance devient à la lecture :

- elle revient dès qu'on nomme la personne, ou que parle celui qui l'a dite, même endormie depuis des mois, même
  chassée par des notes plus importantes — sous le verdict de sa mémoire, jamais au-delà ;
- deux personnes nommées ensemble : ce qui les concerne toutes les deux passe devant ;
- la relecture d'une conversation la voit parmi ce qu'elle sait déjà ;
- ``contacts_lookup`` la dit d'abord.

Le graphe lui-même (ce qui y entre, ce qui en sort) est gardé par ``test_social_relations.py`` et
``test_knowledge_coherence.py``.
"""

from __future__ import annotations

from typing import Any

from mika.contracts import memory as mc
from mika.contracts import social as sc
from mika.faculties.memory.conversation import Conversation, Line
from mika.faculties.memory.params import MemoryParams
from mika.faculties.memory.recall import between_named, tied_beliefs
from mika.faculties.memory.shown import KNOWN_SHOWN, known_beliefs
from mika.faculties.memory.speakers import People, mention_scope
from mika.kernel.clock import DAY
from mika.kernel.events import Content, Origin
from mika.kernel.frame import Audience
from mika.ports.vectors import VectorItem
from mika.sim.clock import run_virtual
from tests.fixtures.memory import Script, chat, section
from tests.fixtures.mika import AFTERNOON, befriend, boot, build, connect
from tests.unit.test_knowledge_coherence import ALICE, Frame, Store, alice_says, index
from tests.unit.test_presumed_names import MENTION, Presuming

SAM, BOB = "user_2", "user_3"
REVIENT = "CE QUI TE REVIENT"
#: ce qu'on lui a nommé dans le fil privé de Sam
HERE = mention_scope(f"private:{SAM}")
HUGO, CLARA, KARIM, LEA = (f"name:{HERE}:{n}" for n in ("hugo", "clara", "karim", "lea"))


def believed(text: str, about: tuple[str, ...], told_by: str = SAM, *, ties: tuple[tuple[str, str, str], ...] = (),
             importance: float = 0.7, sensitivity: int = 2, secret: bool = False, status: str = "active") -> Any:
    """Une croyance telle que la relecture la garde ; ``ties`` : ses liens (sujet, autre, sorte)."""
    return mc.BELIEVED.draft(
        text=Content.of(text, level=sensitivity), about=about, told_by=(told_by,), heard_by=(told_by,),
        source=told_by, sensitivity=sensitivity, importance=importance, confidence=0.7, secret=secret,
        relations=tuple(mc.Relation(subject=s, other=o, kind=k, status=status) for s, o, k in ties))


def life(tmp_path, drafts: list[Any], lines: list[str], *, handle: str = SAM, later_days: int = 0,
         people: tuple[tuple[str, str], ...] = ((SAM, "Sam"),)) -> Script:
    """Elle apprend ``drafts``, puis ``later_days`` jours passent (un redémarrage plus tard), puis ``handle`` lui
    écrit ``lines`` : le script, avec tout ce qu'on lui a montré pour répondre."""
    script = Script()
    kernel, clock, _, _out = build(tmp_path, script)

    async def learn():
        await boot(kernel)
        for person, name in people:
            await connect(kernel, person, name)
            await befriend(kernel, person, "close")
        await kernel.mind.append(drafts, emitter="memory", origin=Origin.GENESIS, correlation="test-liens")
        if not later_days:
            await chat(kernel, handle, lines)
        await kernel.stop()

    run_virtual(clock, learn)
    if later_days:
        kernel, clock, _, _out = build(tmp_path, script, start=AFTERNOON + later_days * DAY, seed=1)

        async def ask():
            await boot(kernel)
            await connect(kernel, handle, dict(people)[handle])
            await chat(kernel, handle, lines)
            await kernel.stop()

        run_virtual(clock, ask)
    return script


SON = believed("Sam a un fils, Hugo. (CANARI-LIEN)", (SAM, HUGO), ties=((SAM, HUGO, "family"),))
#: le lien d'un tiers avec un tiers, dit sans le prénom de l'enfant : seule la table des liens le rattache à lui
MOTHER = believed("Clara est sa mère. (CANARI-MERE)", (CLARA, HUGO), ties=((CLARA, HUGO, "family"),))


def tournaments(n: int = 10) -> list[Any]:
    """Des notes sur Hugo, plus importantes que ce qui dit qui il est, et plus proches de ce qu'on va demander."""
    return [believed(f"Hugo a gagné le tournoi numéro {i} du club d'échecs.", (HUGO,), importance=0.95)
            for i in range(n)]


def revient(script: Script, handle: str = SAM) -> str:
    return section(script.replies(handle)[-1], REVIENT)


# ── Qui est quelqu'un pour qui : ça revient dès qu'on le nomme ────────────


def test_who_someone_is_comes_back_when_they_are_named_even_after_a_long_sleep(tmp_path):
    """Seize mois sans qu'on reparle d'Hugo : la croyance dort (elle ne revient plus toute seule). Qu'on le nomme, et
    elle sait encore qui il est."""
    script = life(tmp_path, [SON], ["Hugo a fait une bêtise à l'école"], later_days=500)
    assert "CANARI-LIEN" in revient(script)


def test_a_sleeping_note_that_ties_nobody_stays_asleep(tmp_path):
    """Le témoin du test d'avant : la même note, sans lien, dort toujours — seul un lien réveille d'office."""
    plain = believed("Sam a un fils, Hugo. (CANARI-LIEN)", (SAM, HUGO))
    script = life(tmp_path, [plain], ["Hugo a fait une bêtise à l'école"], later_days=500)
    assert "CANARI-LIEN" not in script.replies(SAM)[-1]


def test_who_someone_is_is_not_crowded_out_by_heavier_notes(tmp_path):
    """Dix notes plus importantes sur Hugo, et plus proches de la question : le rappel n'en garde que quelques-unes
    par personne nommée, et huit croyances en tout. Ce qui dit qui il est en fait toujours partie, et passe devant —
    lu ici par l'autre bout du lien (Clara en est le sujet, on nomme Hugo)."""
    script = life(tmp_path, [MOTHER, *tournaments()], ["Hugo a gagné quoi au club d'échecs ?"])
    shown = revient(script)
    assert "CANARI-MERE" in shown
    assert shown.index("CANARI-MERE") < shown.index("tournoi")


def test_a_tie_takes_no_room_from_what_the_question_wakes(tmp_path):
    """Ce qui dit un lien s'ajoute au plafond : autant de notes réveillées par la question qu'avant."""
    alone = life(tmp_path / "sans", tournaments(), ["Hugo a gagné quoi au club d'échecs ?"])
    tied = life(tmp_path / "avec", [MOTHER, *tournaments()], ["Hugo a gagné quoi au club d'échecs ?"])
    assert revient(alone).count("tournoi") == revient(tied).count("tournoi") > 0


def test_a_tie_is_read_from_its_subject_too(tmp_path):
    """On nomme Clara, le sujet du lien, seize mois plus tard : la même croyance revient."""
    mother = believed("C'est la mère du petit. (CANARI-MERE)", (CLARA, HUGO), ties=((CLARA, HUGO, "family"),))
    script = life(tmp_path, [mother, *tournaments(3)], ["Clara m'a écrit ce matin"], later_days=500)
    assert "CANARI-MERE" in revient(script)


def test_what_who_speaks_said_of_their_own_comes_back_without_a_name(tmp_path):
    """« Le petit est malade » ne nomme personne. Seize mois après « j'ai un fils, Hugo », elle sait encore de qui
    on parle : ce que la personne a dit elle-même de ses liens revient d'office."""
    script = life(tmp_path, [SON], ["le petit est malade depuis ce matin"], later_days=500)
    assert "CANARI-LIEN" in revient(script)


def test_what_others_said_of_who_speaks_does_not_come_back_unasked(tmp_path):
    """Bob a raconté que Sam est son voisin. Sam parle d'autre chose : ce lien-là n'est pas de ceux qu'il a dits,
    il ne revient pas d'office."""
    neighbour = believed("Sam est le voisin de Bob. (CANARI-TIERS)", (BOB, SAM), told_by=BOB,
                         ties=((BOB, SAM, "acquaintance"),), sensitivity=1)
    script = life(tmp_path, [neighbour], ["le petit est malade depuis ce matin"], people=((SAM, "Sam"), (BOB, "Bob")))
    assert "CANARI-TIERS" not in script.replies(SAM)[-1]


# ── Lesquels reviennent d'office, et dans quel ordre ──────────────────────


def tie(db: Store, seq: int, text: str, subject: str, other: str, kind: str, told_by: str, *,
        status: str = "active") -> None:
    """Une croyance qui porte un lien, rangée dans sa mémoire et dans le graphe comme le noyau les range."""
    db.put(mc.BELIEVED.draft(text=Content.of(text), about=(subject, other), told_by=(told_by,), heard_by=(told_by,),
                             relations=(mc.Relation(subject=subject, other=other, kind=kind, status=status),)),
           seq, seq * DAY)


def unasked(db: Store, named: dict[str, tuple[str, ...]], person: str, frame: Any = None) -> tuple[list[int], set[int]]:
    first, awake = tied_beliefs(frame or Frame(), db, named, person, {})
    return [item.id for item in first], awake


def test_ties_given_unasked_start_with_the_people_present_then_family_then_the_latest():
    """Cinq liens d'Hugo, trois reviennent d'office : celui avec une autre personne nommée d'abord (le plus ancien
    pourtant), puis sa famille, puis le dernier dit."""
    db = Store()
    tie(db, 1, "Bob est le parrain d'Hugo.", "user_3", HUGO, "friend", "user_3")
    tie(db, 2, "Clara est la mère d'Hugo.", CLARA, HUGO, "family", "user_4")
    for seq, name in ((3, "nino"), (4, "malo"), (5, "yanis")):
        tie(db, seq, f"Hugo et {name} sont copains.", HUGO, f"name:{HERE}:{name}", "friend", "user_4")
    first, awake = unasked(db, {HUGO: (HUGO,), "user_3": ("user_3",)}, "user_5")
    assert first == [1, 2, 5]
    assert awake == {1, 2, 3, 4, 5}, "les autres ne reviennent pas d'office, mais ne dorment pas"
    db.conn.close()


def test_the_same_pair_and_kind_gives_only_what_was_said_last():
    """« Sam et Clara sont en couple », puis « ils sont séparés », par deux témoins, sans que l'une remplace l'autre :
    d'office, seulement le dernier dit."""
    db = Store()
    tie(db, 1, "Sam et Clara sont en couple.", "user_3", CLARA, "partner", "user_3")
    tie(db, 2, "Sam et Clara sont séparés.", "user_3", CLARA, "partner", "user_4", status="ended")
    assert unasked(db, {CLARA: (CLARA,)}, "user_5") == ([2], {1, 2})
    db.conn.close()


def test_ties_of_who_speaks_are_only_those_they_told_themselves():
    db = Store()
    tie(db, 1, "Alice a un fils, Hugo.", "user_2", HUGO, "family", "user_2")
    tie(db, 2, "Bob est le voisin d'Alice.", "user_3", "user_2", "acquaintance", "user_3")
    assert unasked(db, {}, "user_2") == ([1], {1})
    db.conn.close()


def test_naming_someone_does_not_bring_back_what_others_said_of_the_listener():
    """Carol nomme Bob. Ce qu'Inès a raconté de Bob et Carol ne lui revient pas d'office (ce serait lui dire qu'on a
    parlé d'elle) ; devant Inès, qui l'a dit, si."""
    db = Store()
    tie(db, 1, "Bob et Carol se sont connus à l'asso de jeux.", "user_3", "user_4", "friend", "user_5")
    assert unasked(db, {"user_3": ("user_3",)}, "user_4") == ([], set())
    assert unasked(db, {"user_3": ("user_3",)}, "user_5") == ([1], {1})
    db.conn.close()


def test_a_mention_only_presumed_to_be_someone_gives_no_tie_unasked():
    """Une « Alice » dont Bob a parlé, qu'elle présume être l'Alice qu'elle connaît (ADR 0075) : elle y pense quand
    on nomme Alice, mais les liens de la mention ne sont pas ceux d'Alice."""
    db = Store()
    tie(db, 1, "Alice est la nouvelle collègue de Bob.", "user_3", MENTION, "colleague", "user_3")
    assert unasked(db, {"user_2": (MENTION,)}, "user_5", Presuming()) == ([], set())
    assert unasked(db, {MENTION: (MENTION,)}, "user_5") == ([1], {1}), "contrôle : la mention elle-même, si"
    db.conn.close()


#: ce qu'un téléphone a montré d'Alice, et une autre clé de Karim, que le registre leur relie
PHONE, KARIM_TOO = "phone:user_3:alice", f"name:{mention_scope('private:user_5')}:karim"


class Registered(Frame):
    """Le cadre de test, avec un registre : une clé du téléphone reliée à Alice (``user_2``), deux clés pour Karim.
    Le verdict, lui, ne les suit pas (``identity.person`` rend la clé)."""

    def get(self, key):
        if key.name == "identity.known":
            return {PHONE: SAM, KARIM_TOO: KARIM}.get(key.arg, key.arg)
        return super().get(key)


def test_what_was_said_of_the_listener_under_a_key_the_registry_ties_to_them_stays_back():
    """Bob a raconté « Karim est l'ex d'Alice », Alice rangée sous ce que son téléphone a montré d'elle. Alice nomme
    Karim : la clé n'est pas elle pour le verdict, mais c'est d'elle qu'on a parlé — rien d'office."""
    db = Store()
    tie(db, 1, "Karim est l'ex d'Alice.", KARIM, PHONE, "partner", BOB, status="ended")
    assert unasked(db, {KARIM: (KARIM,)}, SAM, Registered()) == ([], set())
    assert unasked(db, {KARIM: (KARIM,)}, SAM) == ([1], {1}), "contrôle : sans le registre, la clé n'est personne"
    db.conn.close()


def test_what_was_said_of_someone_presumed_to_be_the_listener_stays_back():
    """Bob a raconté que Karim s'est disputé avec « Alice », qu'elle présume être l'Alice qu'elle connaît (ADR 0075).
    Alice nomme Karim : présumer suffit à retenir — on ne lui ramène pas d'office ce qui se serait dit d'elle."""
    db = Store()
    tie(db, 1, "Karim s'est disputé avec Alice.", KARIM, MENTION, "hostile", BOB)
    assert unasked(db, {KARIM: (KARIM,)}, "user_2", Presuming()) == ([], set())
    assert unasked(db, {KARIM: (KARIM,)}, "user_5", Presuming()) == ([1], {1}), "devant une autre, si"
    db.conn.close()


def test_two_keys_of_one_person_are_not_a_tie():
    db = Store()
    tie(db, 1, "Karim, c'est Karim de l'asso.", KARIM, KARIM_TOO, "acquaintance", BOB)
    assert unasked(db, {KARIM: (KARIM, KARIM_TOO)}, "user_5", Registered()) == ([], set())
    db.conn.close()


def test_what_someone_else_confided_since_does_not_silence_what_the_listener_said_themselves():
    """Alice a dit « Karim et Léa sont en couple ». Depuis, Bob a confié en secret qu'ils sont séparés. Alice nomme
    Karim : le dernier dit ne peut pas se dire ici ; ce qu'elle a dit elle-même revient, pas rien."""
    db = Store()
    tie(db, 1, "Karim et Léa sont en couple.", KARIM, LEA, "partner", SAM)
    db.put(mc.BELIEVED.draft(text=Content.of("Karim et Léa sont séparés."), about=(KARIM, LEA), told_by=(BOB,),
                             heard_by=(BOB,), sensitivity=3, secret=True,
                             relations=(mc.Relation(subject=KARIM, other=LEA, kind="partner", status="ended"),)),
           2, 2 * DAY)
    assert unasked(db, {KARIM: (KARIM,)}, SAM) == ([1], {1, 2})
    assert unasked(db, {KARIM: (KARIM,)}, BOB, Frame(Audience(persons=(BOB,), public=False, level=1, witness_level=2,
                                                              private_ok=True))) == ([2], {1, 2}), "à Bob : le sien"
    db.conn.close()


def test_a_family_tie_said_long_ago_is_not_lost_under_newer_ties():
    """Soixante-dix liens plus récents, racontés par d'autres : celui qu'Alice a dit elle-même il y a longtemps reste
    de ceux qui reviennent quand elle parle (la borne de lecture tombe avant les filtres)."""
    db = Store()
    tie(db, 1, "Alice a un fils, Hugo.", SAM, HUGO, "family", SAM)
    for n in range(2, 72):
        tie(db, n, f"Alice connaît le voisin numéro {n}.", SAM, f"name:{HERE}:voisin{n}", "acquaintance", BOB)
    assert unasked(db, {}, SAM) == ([1], {1})
    db.conn.close()


def pairs(db: Store, named: dict[str, tuple[str, ...]], person: str, frame: Any = None) -> list[int]:
    return [item.id for item in between_named(frame or Frame(), db, named, MemoryParams(), person, {})]


def test_what_concerns_two_named_people_never_comes_first_behind_the_listener_s_back():
    """Inès a raconté « Karim et Léa se sont disputés à cause d'Alice ». Alice demande des nouvelles de Karim et
    Léa : passer devant, c'est revenir d'office — pas ce qui s'est dit d'elle sans elle. Devant Inès, si."""
    db = Store()
    db.put(mc.BELIEVED.draft(text=Content.of("Karim et Léa se sont disputés à cause d'Alice."),
                             about=(KARIM, LEA, SAM), told_by=("user_5",), heard_by=("user_5",)), 1)
    named = {KARIM: (KARIM,), LEA: (LEA,)}
    assert pairs(db, named, SAM) == []
    assert pairs(db, named, "user_5") == [1]
    db.conn.close()


def test_a_mention_only_presumed_to_be_someone_does_not_pair_them():
    """« Alice » dont Bob a parlé, présumée être Alice : ce qui la concerne avec Karim n'est pas « ce qui concerne
    Alice et Karim » — elle y pense par le rappel ordinaire, avec son doute, pas d'office."""
    db = Store()
    db.put(mc.BELIEVED.draft(text=Content.of("Alice et Karim montent un projet."), about=(MENTION, KARIM),
                             told_by=(BOB,), heard_by=(BOB,)), 1)
    assert pairs(db, {"user_2": (MENTION,), KARIM: (KARIM,)}, "user_5", Presuming()) == []
    assert pairs(db, {MENTION: (MENTION,), KARIM: (KARIM,)}, "user_5") == [1], "contrôle : la mention elle-même"
    db.conn.close()


def test_the_graph_reads_a_tie_from_either_end():
    """Le contrat du graphe : un lien se lit par son sujet comme par l'autre, avec l'élément d'où il vient."""
    db = Store()
    tie(db, 1, "Clara est la mère d'Hugo.", CLARA, HUGO, "family", "user_2")
    for key in (CLARA, HUGO):
        ((subject, item, payload),) = db.query(sc.links_touching([key]))
        edge = sc.known_relation(payload)
        assert (subject, int(item), edge.other, edge.kind, edge.told_by) == (CLARA, 1, HUGO, "family", ("user_2",))
        assert [int(i) for (i,) in db.query(sc.link_items([key]))] == [1]
    assert not db.query(sc.links_touching([KARIM]))
    db.conn.close()


# ── Revenir d'office n'ouvre rien ─────────────────────────────────────────


def test_a_secret_tie_never_comes_back_to_someone_else(tmp_path):
    """Bob lui a confié, en demandant le silence, que Sam est son demi-frère. Sam lui parle de Bob : le lien a beau
    revenir d'office, le verdict de sa mémoire le tait — pas un mot dans ce qu'on lui montre."""
    half = believed("Sam est le demi-frère de Bob. (CANARI-SECRET)", (BOB, SAM), told_by=BOB,
                    ties=((BOB, SAM, "family"),), sensitivity=3, secret=True)
    script = life(tmp_path, [half], ["Bob m'a appelé hier soir"], people=((SAM, "Sam"), (BOB, "Bob")))
    assert "CANARI-SECRET" not in script.replies(SAM)[-1]


def test_a_tie_confided_by_someone_else_is_kept_like_any_confidence(tmp_path):
    """Ce que Bob lui a confié de personnel sur lui et Hugo ne se dit pas à Sam parce qu'on nomme Hugo : pas un mot
    du contenu, et la même ligne vague que pour toute confidence que ses mots réveillent — la règle de tout ce qui
    revient, pas une règle à part."""
    two = ((SAM, "Sam"), (BOB, "Bob"))
    told = believed("Bob est le parrain d'Hugo. (CANARI-CONFIE)", (BOB, HUGO), told_by=BOB,
                    ties=((BOB, HUGO, "family"),), sensitivity=3)
    plain = believed("Bob est le parrain d'Hugo. (CANARI-CONFIE)", (BOB, HUGO), told_by=BOB, sensitivity=3)
    tied = life(tmp_path / "lien", [told, SON], ["Hugo a fait une bêtise à l'école"], people=two)
    # la même confidence sans lien, réveillée par ses mots
    woken = life(tmp_path / "sans", [plain, SON], ["Hugo a un parrain, Bob ?"], people=two)

    def vague(script: Script) -> list[str]:
        return [ln for ln in script.replies(SAM)[-1].splitlines() if ln.startswith("- Bob t'a confié")]

    assert "CANARI-CONFIE" not in tied.replies(SAM)[-1]
    assert vague(tied) == vague(woken) and len(vague(tied)) == 1


def test_a_sleeping_tie_that_cannot_be_said_here_stays_asleep(tmp_path):
    """Seize mois plus tard, la confidence de Bob dort. Nommer Hugo réveille ce qui peut se dire à Sam ; ce qui ne le
    peut pas reste endormi, sans même la ligne vague."""
    told = believed("Bob est le parrain d'Hugo. (CANARI-CONFIE)", (BOB, HUGO), told_by=BOB,
                    ties=((BOB, HUGO, "family"),), sensitivity=3)
    script = life(tmp_path, [told, SON], ["Hugo a fait une bêtise à l'école"], later_days=500,
                  people=((SAM, "Sam"), (BOB, "Bob")))
    shown = script.replies(SAM)[-1]
    assert "CANARI-LIEN" in shown
    assert "CANARI-CONFIE" not in shown and "Bob t'a confié" not in shown


# ── Deux personnes nommées ensemble ───────────────────────────────────────


def test_what_concerns_two_named_people_comes_first(tmp_path):
    """« Des nouvelles de Karim et Léa ? » : chacun a des notes plus importantes, et plus proches de la question.
    Ce qui les concerne tous les deux revient quand même, devant."""
    solo = [believed(f"{name} prépare le marathon numéro {i}, des nouvelles bientôt.", (key,), importance=0.95)
            for name, key in (("Karim", KARIM), ("Léa", LEA)) for i in range(6)]
    both = believed("Ils ont tenu le stand ensemble samedi. (CANARI-PAIRE)", (KARIM, LEA), importance=0.4)
    script = life(tmp_path, [*solo, both], ["des nouvelles de Karim et Léa ?"])
    shown = revient(script)
    assert "CANARI-PAIRE" in shown
    assert shown.index("CANARI-PAIRE") < shown.index("marathon")


def test_what_concerns_two_named_people_still_sleeps(tmp_path):
    """Ce qui les concerne tous les deux passe devant, sans être réveillé d'office : seul un lien l'est."""
    both = believed("Ils ont tenu le stand ensemble samedi. (CANARI-PAIRE)", (KARIM, LEA), importance=0.4)
    fresh = believed("Karim et Léa sont amis. (CANARI-LIEN)", (KARIM, LEA), ties=((KARIM, LEA, "friend"),))
    script = life(tmp_path, [both, fresh], ["des nouvelles de Karim et Léa ?"], later_days=500)
    shown = script.replies(SAM)[-1]
    assert "CANARI-LIEN" in shown and "CANARI-PAIRE" not in shown


# ── La relecture d'une conversation voit les liens de ses personnes ───────


async def reread(db: Store, lines: tuple[Line, ...], *, room: str | None = None, vectors: Any = None,
                 theirs: tuple[str, ...] = (SAM,), directory: dict[str, tuple[str, ...]] | None = None,
                 registry: Any = None) -> list[int]:
    """Les numéros de ce que la relecture de cette conversation d'Alice (``user_2``) voit de ce qu'elle sait déjà."""
    conv = Conversation(f"room:{room}" if room else f"private:{SAM}", ALICE, lines, room=room)
    people = People.of(ALICE, {}, "Mika", scope=conv.key)
    return [i for i, _text in await known_beliefs(db, vectors, conv, people, directory or {}, theirs, registry)]


async def test_the_reread_sees_who_my_ex_and_the_little_one_are():
    """« Mon ex m'a encore appelée, et le petit était là » ne ressemble à aucune de ses croyances. La relecture
    voit quand même, à la suite de ce qui s'en rapproche, ce qui dit les liens de qui parle : de quoi rattacher
    « mon ex » et « le petit » à quelqu'un. Ce qui s'en rapproche garde toutes ses places."""
    db = Store()
    tie(db, 1, "Alice a un fils, Hugo.", SAM, HUGO, "family", SAM)
    tie(db, 2, "Alice et Clara sont séparées depuis 2024.", SAM, CLARA, "partner", SAM, status="ended")
    close = [f"Alice a encore appelé le plombier numéro {n}." for n in range(12)]
    for n, text in enumerate(close, start=10):
        db.put(mc.BELIEVED.draft(text=Content.of(text), about=(SAM,), told_by=(SAM,), heard_by=(SAM,)), n)
    vectors = await index(db, [VectorItem(n, mc.BELIEF, text, (SAM,)) for n, text in enumerate(close, start=10)])
    known = await reread(db, (alice_says("mon ex m'a encore appelée, et le petit était là"),), vectors=vectors)
    assert len(known) == KNOWN_SHOWN + 2 and known[KNOWN_SHOWN:] == [2, 1], known
    assert all(i >= 10 for i in known[:KNOWN_SHOWN]), "ce qui s'en rapproche d'abord : une correction doit le voir"
    db.conn.close()


async def test_the_reread_sees_the_ties_of_someone_named_there():
    """« Hugo dort chez sa mère ce soir » : la relecture voit qui est sa mère, sans recherche (pas d'index ici)."""
    db = Store()
    tie(db, 1, "Clara est la mère du petit.", CLARA, HUGO, "family", SAM)
    tie(db, 2, "Karim et Léa sont amis.", KARIM, LEA, "friend", SAM)
    assert await reread(db, (alice_says("Hugo dort chez sa mère ce soir"),)) == [1]
    db.conn.close()


async def test_the_reread_reads_someone_named_there_through_the_registry():
    """On nomme Bob. Un de ses liens est rangé sous un nom dont on lui a parlé ailleurs, relié depuis à Bob : la
    relecture le lit par le registre (toutes les clés de sa personne), pas par sa seule clé."""
    db = Store()
    told = f"name:{mention_scope('private:user_5')}:bobby"
    tie(db, 1, "Bobby est le frère de Clara.", told, CLARA, "family", SAM)
    said, directory = (alice_says("Bob passe ce soir"),), {"bob": (BOB,)}
    assert await reread(db, said, directory=directory) == [], "contrôle : sa seule clé ne trouve rien"
    keys = {BOB: (BOB, told)}
    assert await reread(db, said, directory=directory, registry=lambda key: keys.get(key, (key,))) == [1]
    db.conn.close()


async def test_the_reread_shows_a_tie_under_the_same_rule_as_any_belief():
    """Un lien que Bob a confié (au-delà de l'anodin) ne se montre pas à la relecture d'une conversation d'Alice — le
    modèle pourrait le recopier comme dit par elle ; et dans un salon, seul l'anodin se montre."""
    db = Store()
    db.put(mc.BELIEVED.draft(text=Content.of("Alice est la demi-sœur de Bob."), about=("user_3", SAM),
                             told_by=("user_3",), heard_by=("user_3",), sensitivity=2,
                             relations=(mc.Relation(subject="user_3", other=SAM, kind="family", status="active"),)), 1)
    db.put(mc.BELIEVED.draft(text=Content.of("Alice a un fils, Hugo."), about=(SAM, HUGO), told_by=(SAM,),
                             heard_by=(SAM,), sensitivity=2,
                             relations=(mc.Relation(subject=SAM, other=HUGO, kind="family", status="active"),)), 2)
    said = (alice_says("le petit est malade"),)
    assert await reread(db, said) == [2]
    assert await reread(db, said, room="salon") == []
    db.conn.close()
