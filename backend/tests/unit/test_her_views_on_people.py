"""Ses avis sur les gens (ADR 0361). D'abord, ce qui fuyait avant qu'ils aient leur place : ce qu'elle disait de
quelqu'un passait pour une note sur elle (dicible à tous), ou devenait l'avis de qui lui parlait (« opinion, point de
vue d'Alice », dicible à qui a un lien avec elle) ; son pronostic sur quelqu'un qu'elle connaît se gardait « sur
elle », sans personne. Ce qu'elle dit d'elle seule, ce qu'on dit d'elle, ses pronostics sur le monde restent.

Puis son avis lui-même, écrit à la main (la relecture n'en écrit pas encore) : sa forme, que le contrat tient ; à qui
il se dit — préliminaire, aux seuls confidents dont les mots l'ont fait naître, jamais à la personne jugée, à un
tiers ni dans un salon ; forgé, à la personne jugée et, comme une impression, à qui le niveau personnel ouvre ; ce
qui ne le rouvre jamais (un témoignage, une jointure, la parole d'un autre) ; ce qu'il n'est pas (ce qu'elle sait
sans pouvoir le dire, la vie de la personne, ce qu'on lui a confié, un secret à garder, une preuve de qui l'on est) ;
ses mots (« ton avis »), et le revoir, qui est changer d'avis."""
from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from mika.app.domains.contacts.api import _told
from mika.contracts import memory as mc
from mika.faculties.attention.faculty import AttentionParams, AttentionState, _revised
from mika.faculties.attention.watch import Watch
from mika.faculties.goals.prompt import life_of
from mika.faculties.identity.faculty import IdentityState
from mika.faculties.identity.reading import _candidates
from mika.faculties.memory.extraction import Extraction, XCroyance, XPrevision
from mika.faculties.memory.faculty import MemoryState, _retained
from mika.faculties.memory.hearing import items_by_id, verdict_of
from mika.faculties.memory.kept import kept_secrets
from mika.faculties.memory.night import joinable_pairs
from mika.faculties.memory.params import MemoryParams
from mika.faculties.memory.projections import Told
from mika.faculties.memory.recall import Recall, Recalled, _held_about, _recall, _their_life, about_any
from mika.faculties.memory.recall_sections import _body, _lines
from mika.faculties.memory.tables import Testimony as Said
from mika.faculties.memory.testimonies import CONTEST, SUPERSEDE, judge, target_of
from mika.faculties.memory.tools import SearchArgs, memory_search
from mika.faculties.transcript.compact import secret_sources
from mika.kernel.clock import DAY, HOUR
from mika.kernel.events import Content
from mika.kernel.frame import Audience
from mika.plugins.contacts.tools import memory_lines
from mika.ports.contacts import PERSON_KIND, ContactSheet
from mika.ports.vectors import VectorItem
from mika.vocab.affect import Emotion
from mika.vocab.phrasebook import family, phrase
from mika.vocab.privacy import Sensitivity, Verdict
from tests.unit.test_knowledge_coherence import Frame, Store, alice_says, ask, drafts, index, mika_says
from tests.unit.test_validity import said_by

CAMILLE_SAYS = alice_says("il m'a encore relancée hier soir, je sais pas quoi faire")
MIKA_SAYS = mika_says("Franchement, je trouve qu'il ne te mérite pas.")


async def kept_beliefs(*items, lines=(CAMILLE_SAYS, MIKA_SAYS)):
    db = Store()
    ex = Extraction(croyances=[i for i in items if isinstance(i, XCroyance)],
                    previsions=[i for i in items if isinstance(i, XPrevision)])
    out = [d.data for d in await drafts(db, ex, lines) if d.type.name == mc.BELIEVED.name]
    db.conn.close()
    return out


async def test_what_she_says_of_someone_is_not_a_note_about_herself():
    """« Je trouve qu'il ne la mérite pas », rangé « sur elle » avec Alice pour point de vue : ni une note sur elle
    (anodine, dicible à tous), ni rien d'autre pour l'instant."""
    view = XCroyance(texte="Je trouve qu'il ne la mérite pas", sur_elle=True, genre="avis", point_de_vue="P1",
                     messages=[10001])
    assert await kept_beliefs(view) == []


async def test_what_she_says_of_someone_never_becomes_the_view_of_who_told_her():
    """Son avis sur Alice, qui cite sa réplique et le message d'Alice : par le chemin commun, il devenait « l'avis
    d'Alice », confié par Alice — dicible à qui a un lien avec elle."""
    view = XCroyance(texte="Mika pense qu'Alice mérite mieux que lui", sur_elle=True, genre="avis",
                     personnes=["P1"], messages=[10000, 10001])
    assert await kept_beliefs(view) == []


async def test_what_she_says_of_herself_and_what_alice_says_of_her_stay():
    """Contrôles : ce qu'elle dit d'elle seule reste une note sur elle ; ce qu'Alice dit d'elle (son message seul)
    reste ce qu'Alice lui a appris."""
    hers = XCroyance(texte="Ma couleur préférée, c'est le vert", sur_elle=True, genre="gout", importance=3,
                     messages=[10001])
    alices = XCroyance(texte="Alice trouve que Mika est de bon conseil", sur_elle=True, genre="avis",
                       personnes=["P1"], messages=[10000])
    kept = await kept_beliefs(hers, alices,
                              lines=(alice_says("t'es de bon conseil toi"), mika_says("Ma couleur préférée ? Le vert.")))
    assert [(b.about_self, b.told_by) for b in kept] == [(True, ()), (False, ("user_2",))]


async def test_her_forecast_about_someone_she_knows_is_not_kept_about_herself():
    """« Je suis sûre qu'Alice sera prise » : gardé sur elle, sans personne, il se disait à tous. Contrôles : son
    pronostic sur le monde, et sur quelqu'un qu'elle ne connaît que de nom (une personnalité publique, peut-être),
    restent à elle."""
    alice = XPrevision(texte="Je suis sûre qu'Alice sera prise", sur_elle=True, personnes=["P1"], messages=[10001])
    rates = XPrevision(texte="Les taux vont remonter d'ici l'été", sur_elle=True, messages=[10001])
    public = XPrevision(texte="Je pense que le président va dissoudre", sur_elle=True, personnes=["le président"],
                        messages=[10001])
    kept = await kept_beliefs(alice, rates, public)
    assert sorted(b.text.text for b in kept) == ["Je pense que le président va dissoudre",
                                                 "Les taux vont remonter d'ici l'été"]
    assert all(b.about_self and b.about == () for b in kept)


# ── Son avis sur quelqu'un : sa forme, à qui il se dit, ce qu'il n'est pas ──
#
# Camille lui parle de Bastien, son copain ; Nadia est une amie de l'un et de l'autre ; Inès ne connaît ni l'un ni
# l'autre. Le cadre de test (``test_knowledge_coherence``) les nomme Alice, Bob, Carol et Inès.

CAMILLE, BASTIEN, NADIA, INES = "user_2", "user_3", "user_4", "user_5"
PERSONAL, CONFIDENCE, ANODYNE = int(Sensitivity.PERSONAL), int(Sensitivity.CONFIDENCE), int(Sensitivity.ANODYNE)
PRELIMINARY = "Bastien ne mérite pas Camille, à force de la relancer sans arrêt"
FORMED = "Bastien est plus attentionné qu'on ne le dit"
AT = Frame.now - HOUR


def private(who, **kw):
    return Audience(persons=(who,), public=False, level=PERSONAL, witness_level=CONFIDENCE, private_ok=True,
                    untied_level=ANODYNE, **kw)


TO_CAMILLE = private(CAMILLE)
TO_BASTIEN = private(BASTIEN, tied_level=CONFIDENCE, ties=(CAMILLE,))  # devenu un ami, lié à Camille
TO_NADIA = private(NADIA, tied_level=CONFIDENCE, ties=(CAMILLE, BASTIEN))  # proche, liée aux deux
TO_INES = private(INES)
IN_SALON = Audience(persons=(CAMILLE,), room="salon", public=True, level=PERSONAL, witness_level=CONFIDENCE,
                    private_ok=False, untied_level=ANODYNE)


class To(Frame):
    """Le cadre d'une réponse à ``who`` devant ``aud`` ; ``owners`` : ses propriétaires."""

    def __init__(self, who, aud, owners=()):
        super().__init__(aud)
        self.episode = NS(target=who, kind="REPLY",
                          attrs={"reply_to": 10000, **({"room": aud.room} if aud.room else {})})
        self.owners = owners

    def get(self, key):
        if key.name == "identity.owners":
            return self.owners
        return super().get(key)


class Kept(Store):
    """Sa mémoire, ce qu'elle a répété (rien ici) et les sujets du journal que lit la fiche d'un contact (aucun)."""

    def __init__(self):
        super().__init__()
        Told().create(self, "")

    def subjects(self, prefix):
        return []


def opinion(text=PRELIMINARY, origin=mc.OWN_PRELIMINARY, told_by=(CAMILLE,), **kw):
    """Son avis sur Bastien : préliminaire, le secret de qui l'a fait naître ; forgé, personnel."""
    secret = origin == mc.OWN_PRELIMINARY
    sens = CONFIDENCE if secret else PERSONAL
    fields = dict(text=Content.of(text, level=sens), about=(BASTIEN,), told_by=told_by, heard_by=told_by,
                  origin=origin, knowledge_kind="opinion", secret=secret, sensitivity=sens, sources=(10000,))
    return mc.BELIEVED.draft(**{**fields, **kw})


def told(text, about, by, *, sensitivity=PERSONAL, **kw):
    """Ce que quelqu'un lui a appris (un fait)."""
    return mc.BELIEVED.draft(text=Content.of(text, level=sensitivity), about=about, told_by=by, heard_by=by,
                             source=by[0], sensitivity=sensitivity, **kw)


def verdict(db, item, who, aud):
    return verdict_of(To(who, aud), items_by_id(db, [item])[item], who, aud, {}, db)


def test_her_view_has_one_shape_and_the_contract_refuses_the_others():
    """Une opinion, sur une seule personne, ni sur elle ni durable, sans lien ni porteur ; préliminaire : secrète, une
    confidence ; forgée : au moins personnelle. Un témoignage de son avis suit les mêmes règles."""
    opinion()
    opinion(FORMED, mc.OWN_FORMED, (BASTIEN,))  # contrôles : les deux formes permises
    friends = mc.Relation(subject=BASTIEN, other=CAMILLE, kind="friend", status="active")
    for wrong in ({"knowledge_kind": "claim"}, {"about_self": True}, {"durable": True}, {"relations": (friends,)},
                  {"holder": CAMILLE}, {"about": ()}, {"about": (BASTIEN, CAMILLE)}, {"secret": False},
                  {"sensitivity": PERSONAL}):
        with pytest.raises(ValidationError):
            opinion(**wrong)
    with pytest.raises(ValidationError):
        opinion(FORMED, mc.OWN_FORMED, (BASTIEN,), sensitivity=ANODYNE)
    again = dict(item=1, told_by=(CAMILLE,), origin=mc.OWN_PRELIMINARY, secret=True, sensitivity=CONFIDENCE,
                 about=(BASTIEN,))
    mc.ATTESTED.draft(**again)  # contrôle
    for wrong in ({"secret": False}, {"sensitivity": PERSONAL}, {"about": (BASTIEN, CAMILLE)}, {"about_self": True},
                  {"knowledge_kind": "claim"}, {"relations": (friends,)}):
        with pytest.raises(ValidationError):
            mc.ATTESTED.draft(**{**again, **wrong})


async def test_her_preliminary_view_is_said_to_who_gave_rise_to_it_and_to_no_one_else():
    """« Franchement, il ne te mérite pas » : à Camille, en privé, comme son avis. Pas à Bastien devenu un ami lié à
    Camille (le niveau « lié » l'aurait ouvert, ADR 0058), pas à Nadia, proche des deux, pas dans un salon où Camille
    parle — et nulle part une ligne « sans pouvoir le dire »."""
    db = Kept()
    db.put(opinion(), 1, AT)
    ask(db, "Bastien m'a encore relancée sans arrêt, tu penses quoi de lui ?")
    vectors = await index(db, [VectorItem(1, mc.BELIEF, PRELIMINARY, (BASTIEN,))])
    to_camille = To(CAMILLE, TO_CAMILLE)
    body = _body(await _recall(MemoryState(), to_camille, {"store": db, "vectors": vectors}), to_camille,
                 witness=False)
    assert body and PRELIMINARY in body.content
    assert family("memory.recall.origin")[mc.OWN_PRELIMINARY] in body.content
    for who, aud in ((BASTIEN, TO_BASTIEN), (NADIA, TO_NADIA), (CAMILLE, IN_SALON)):
        assert not verdict(db, 1, who, aud).ok, who
        frame = To(who, aud)
        recall = await _recall(MemoryState(), frame, {"store": db, "vectors": vectors})
        body = _body(recall, frame, witness=False)
        assert not body or PRELIMINARY not in body.content, who
        assert recall.unsaid == [], who
    db.conn.close()


async def test_her_view_never_shows_as_something_she_knows_without_being_able_to_say_it():
    """Devant Inès, qui ne connaît pas Bastien, son avis forgé ne se dit pas, et ne laisse pas « Bastien t'a confié
    des choses » : personne ne le lui a confié. Contrôle : ce que Bastien a dit de lui-même laisse la ligne."""
    question = "Tu trouves que Bastien est attentionné ?"
    unsaid = []
    for draft in (opinion(FORMED, mc.OWN_FORMED, (BASTIEN,)),
                  told("Bastien est attentionné avec ses collègues", (BASTIEN,), (BASTIEN,))):
        db = Kept()
        db.put(draft, 1, AT)
        ask(db, question)
        vectors = await index(db, [VectorItem(1, mc.BELIEF, draft.data.text.text, (BASTIEN,))])
        frame = To(INES, TO_INES)
        recall = await _recall(MemoryState(), frame, {"store": db, "vectors": vectors})
        assert not recall.beliefs
        unsaid.append(recall.unsaid)
        db.conn.close()
    assert unsaid[0] == [] and unsaid[1]


def test_her_view_is_neither_his_life_nor_what_she_holds_about_him():
    """Ni « ce qu'il t'a raconté de sa vie » au premier salut, ni parmi ce qu'elle garde de lui quand on le nomme (son
    retour au rappel est à part) ; contrôle : ce qu'il lui a appris de lui-même."""
    db = Kept()
    db.put(opinion(FORMED, mc.OWN_FORMED, (BASTIEN,), importance=0.9), 1, AT)
    db.put(told("Bastien commence un nouveau travail lundi", (BASTIEN,), (BASTIEN,), first_hand=True), 2, AT)
    frame = To(BASTIEN, TO_BASTIEN)
    out = Recall()
    _their_life(out, frame, db, BASTIEN, TO_BASTIEN, MemoryParams(), {}, {})
    assert [r.item.id for r in out.beliefs] == [2]
    assert [it.id for it in _held_about(frame, db, MemoryParams(), about_any((BASTIEN,)))] == [2]
    db.conn.close()


def test_her_view_is_not_what_you_told_her_and_says_whose_it_is():
    """L'écran d'une personne (ce que tu lui as confié d'elle) ne montre pas son avis, même né de tes mots ; la fiche
    d'un contact, qu'elle lit, le dit « ton avis »."""
    db = Kept()
    db.put(opinion(FORMED, mc.OWN_FORMED, (CAMILLE, BASTIEN)), 1, AT)
    db.put(told("Bastien joue du piano", (BASTIEN,), (CAMILLE,)), 2, AT)
    frame = To(CAMILLE, TO_CAMILLE, owners=(CAMILLE,))
    sheet = ContactSheet(id=1, kind=PERSON_KIND, name="Bastien", person=BASTIEN)
    mine, _keys = _told(NS(me=NS(person=CAMILLE), frame=frame, port=lambda _name: db), sheet)
    assert [k.id for k in mine] == [2]
    lines = memory_lines(NS(ports={"store": db}, frame=frame), sheet, CAMILLE, owner=True)
    assert [line for line in lines if FORMED in line and "(ton avis)" in line]
    db.conn.close()


def test_no_testimony_reopens_her_view():
    """Nadia qui lui redit la même chose, ou dont les mots referaient le même avis, n'en devient pas une confidente :
    il ne reçoit que des témoignages de son origine et de ses confidents."""
    db = Kept()
    db.put(opinion(), 1, AT)
    db.put(mc.ATTESTED.draft(item=1, told_by=(NADIA,), heard_by=(NADIA,), source=NADIA, sensitivity=PERSONAL), 2, AT)
    db.put(mc.ATTESTED.draft(item=1, told_by=(NADIA,), heard_by=(NADIA,), origin=mc.OWN_PRELIMINARY, secret=True,
                             sensitivity=CONFIDENCE), 3, AT)
    assert [t.told_by for t in items_by_id(db, [1])[1].testimonies] == [(CAMILLE,)]
    assert not verdict(db, 1, NADIA, TO_NADIA).ok
    db.put(mc.ATTESTED.draft(item=1, told_by=(CAMILLE,), heard_by=(CAMILLE, NADIA), origin=mc.OWN_PRELIMINARY,
                             secret=True, sensitivity=CONFIDENCE), 4, AT)
    assert len(items_by_id(db, [1])[1].testimonies) == 2  # contrôle : de son origine et de Camille, il le reçoit
    db.conn.close()


async def test_someone_elses_word_never_replaces_her_view_nor_hers_a_fact():
    """Nadia qui dit le contraire, en désignant son avis, ne le remplace pas ; son avis ne remplace pas un fait. Entre
    deux avis à elle, sa parole tranche, sans lire qui les a fait naître."""
    db = Kept()
    db.put(opinion(), 1, AT)
    db.put(told("Bastien a quitté Camille", (BASTIEN, CAMILLE), (NADIA,)), 2, AT)
    (d,) = [d.data for d in await said_by(db, NADIA, "Bob mérite Alice", personnes=["Bob"], remplace=1)
            if d.type.name == mc.BELIEVED.name]
    assert d.replaces is None
    assert target_of(db, 2, "opinion", None, origin=mc.OWN_FORMED) is None
    assert target_of(db, 1, "opinion", None, origin=mc.OWN_FORMED) == 1  # contrôle : son avis remplace son avis
    hers = Said(1, (CAMILLE,), (CAMILLE,), CONFIDENCE, True, 0.7, origin=mc.OWN_PRELIMINARY)
    assert judge([hers], Said(0, (BASTIEN,), (BASTIEN,), PERSONAL, False, 0.7, origin=mc.OWN_FORMED)) == SUPERSEDE
    assert judge([hers], Said(0, (BASTIEN,), (BASTIEN,), PERSONAL, False, 0.7, first_hand=True)) == CONTEST
    db.conn.close()


def test_the_night_joins_her_view_only_to_her_view_from_the_same_people():
    """Les mêmes mots, l'avis de quelqu'un d'autre ou son avis né des mots de Nadia : la nuit ne les joint pas au sien
    — une jointure le rouvrirait. Redit des mots de Camille, si."""
    db = Kept()
    db.put(opinion(), 1, AT)
    db.put(told(PRELIMINARY, (BASTIEN,), (NADIA,), knowledge_kind="opinion"), 2, AT)
    db.put(opinion(told_by=(NADIA,)), 3, AT)
    assert joinable_pairs(db, MemoryParams()) == ()
    db.put(mc.JOINED.draft(night="2026-10-08", pairs=((1, 2),)), 4, AT)  # même écrite en amont, la jointure n'a pas lieu
    assert [t.told_by for t in items_by_id(db, [1])[1].testimonies] == [(CAMILLE,)]
    db.put(opinion(), 5, AT)
    assert joinable_pairs(db, MemoryParams()) == ((1, 5),)  # contrôle
    db.conn.close()


async def test_her_formed_view_is_said_to_him_and_as_an_impression_to_a_friend():
    """Forgé après avoir parlé avec Bastien : à lui, et à Nadia, amie de Bastien, au niveau personnel — « ton avis »,
    jamais « opinion » ; pas à Inès, qui ne le connaît pas."""
    db = Kept()
    db.put(opinion(FORMED, mc.OWN_FORMED, (BASTIEN,)), 1, AT)
    friend = private(NADIA, tied_level=PERSONAL, ties=(BASTIEN,))
    assert verdict(db, 1, BASTIEN, TO_BASTIEN).ok
    impression = verdict(db, 1, NADIA, friend)
    assert impression.ok and impression.tied
    assert not verdict(db, 1, INES, TO_INES).ok
    ask(db, "Tu trouves Bastien attentionné ?")
    vectors = await index(db, [VectorItem(1, mc.BELIEF, FORMED, (BASTIEN,))])
    found = await memory_search(SearchArgs(query=FORMED),
                                NS(ports={"store": db, "vectors": vectors}, frame=To(NADIA, friend)))
    assert FORMED in found and "(ton avis)" in found and "opinion" not in found
    db.conn.close()


def test_her_view_says_whose_it_is_and_never_when_she_learned_it():
    """Relu trois semaines plus tard, un fait dit depuis quand elle le sait ; son avis, seulement qu'il est le sien."""
    db = Kept()
    db.put(opinion(), 1, Frame.now - 21 * DAY)
    db.put(told("Bastien joue du piano", (BASTIEN,), (CAMILLE,)), 2, Frame.now - 21 * DAY)
    items = items_by_id(db, [1, 2])
    mine, fact = _lines([Recalled(items[i], Verdict(True), items[i].text) for i in (1, 2)], Frame.now, beliefs=True)
    assert mine == f"- {PRELIMINARY} ({family('memory.recall.origin')[mc.OWN_PRELIMINARY]})"
    assert "appris" in fact  # contrôle
    db.conn.close()


def _event(draft, seq):
    return NS(type=draft.type, data=draft.data, seq=seq, at=Frame.now)


def test_revising_her_view_of_someone_is_changing_her_mind_not_confusion():
    db = Kept()
    before = "Bastien est égoïste"
    db.put(opinion(before, mc.OWN_FORMED, (BASTIEN,)), 1, AT)
    revised = opinion(FORMED, mc.OWN_FORMED, (BASTIEN,), replaces=1)
    db.put(revised, 2, AT)
    cx = NS(params=AttentionParams(), facts=NS(get=lambda _r: None), now=Frame.now)
    (q,) = _revised(AttentionState(), _event(revised, 2), cx).pending
    assert q.emotion == Emotion.THINKING.value
    thought = Watch()._thought(q, To(CAMILLE, TO_CAMILLE), db)
    assert thought.data.text.text == phrase("attention.thought.changed_mind", old=before, new=FORMED)
    db.conn.close()


def test_a_harsh_view_says_nothing_hard_is_happening_to_him():
    """Un avis sévère et marquant ne dit pas que quelque chose de grave touche Bastien (ce que d'autres facultés
    liraient) ; contrôle : ce qu'il vit lui-même, si."""
    cx = NS(params=MemoryParams(), facts=NS(get=lambda _r: None), now=Frame.now)
    worried = {"inquiète": 0.8}
    for draft, hard in ((opinion(FORMED, mc.OWN_FORMED, (BASTIEN,), importance=0.95, felt=worried), False),
                        (told("Le père de Bastien est à l'hôpital", (BASTIEN,), (BASTIEN,), importance=0.95,
                              felt=worried), True)):
        e = NS(type=mc.BELIEVED, seq=7, at=Frame.now, data=draft.data)
        assert (BASTIEN in _retained(MemoryState(), e, cx).hard) is hard


def _message(db, seq, person, room=None):
    db.execute("INSERT INTO thread(id,at,role,person,text,room) VALUES(?,?,?,?,?,?)",
               (seq, AT, "user", person, "…", room))


def test_her_view_is_no_secret_she_was_asked_to_keep():
    """Son avis préliminaire est secret sans que personne l'ait demandé : la relecture suivante ne le reçoit pas
    parmi « ce qu'on t'a demandé de garder », et le fil compacté n'en masque pas les messages."""
    db = Kept()
    _message(db, 10000, CAMILLE, "salon")
    _message(db, 10001, CAMILLE, "salon")
    db.put(opinion(), 1, AT)
    db.put(told("Camille cherche un autre appartement", (CAMILLE,), (CAMILLE,), secret=True, sources=(10001,)), 2, AT)
    assert kept_secrets(db, [CAMILLE]) == ["Camille cherche un autre appartement"]
    assert secret_sources(db, "salon", 10010) == {10001}
    db.conn.close()


def test_her_view_is_not_his_life_nor_proof_of_who_he_is():
    """Ce qu'une réflexion sur Bastien sait de sa vie, ce que seul Bastien pouvait savoir (pour reconnaître qu'un
    compte est le sien) : pas son avis sur lui. Contrôle : ce qu'il lui a appris de lui-même."""
    db = Kept()
    _message(db, 10002, BASTIEN)
    db.put(opinion(FORMED, mc.OWN_FORMED, (BASTIEN,), sources=(10002,)), 1, AT)
    db.put(told("Bastien commence un nouveau travail lundi", (BASTIEN,), (BASTIEN,), sources=(10002,)), 2, AT)
    assert [text for text, _s in life_of(db, Frame(), BASTIEN)] == ["Bastien commence un nouveau travail lundi"]
    assert [c.id for c in _candidates(db, IdentityState(), BASTIEN)] == [2]
    db.conn.close()
