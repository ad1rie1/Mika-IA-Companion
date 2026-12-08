"""Ses avis sur les gens (ADR 0361). D'abord, ce qui fuyait avant qu'ils aient leur place : ce qu'elle disait de
quelqu'un passait pour une note sur elle (dicible à tous), ou devenait l'avis de qui lui parlait (« opinion, point de
vue d'Alice », dicible à qui a un lien avec elle) ; son pronostic sur quelqu'un qu'elle connaît se gardait « sur
elle », sans personne. Ce qu'elle dit d'elle seule, ce qu'on dit d'elle, ses pronostics sur le monde restent.

Puis son avis lui-même, écrit à la main : sa forme, que le contrat tient ; à qui
il se dit — préliminaire, aux seuls confidents dont les mots l'ont fait naître, jamais à la personne jugée, à un
tiers ni dans un salon ; forgé, à la personne jugée et, comme une impression, à qui le niveau personnel ouvre ; ce
qui ne le rouvre jamais (un témoignage, une jointure, la parole d'un autre) ; ce qu'il n'est pas (ce qu'elle sait
sans pouvoir le dire, la vie de la personne, ce qu'on lui a confié, un secret à garder, une preuve de qui l'on est) ;
ses mots (« ton avis »), et le revoir, qui est changer d'avis.

Enfin la relecture qui l'écrit (« avis ») : préliminaire sur un on-dit, forgé quand la personne jugée a parlé, rien
d'un mensonge ni d'une conversation lue sur un téléphone ; un témoignage de plus seulement dans sa même enveloppe ;
« remplace » sur un de ses avis montrés de la même personne ; ce qu'elle voit de ses avis ; le souvenir qui reprend
son jugement suit son secret.

Et le rappel : son avis lui revient quand on nomme la personne, même endormi, en plus de ce que le rappel en garde ;
un par personne, le dernier qui peut se dire ici ; après la rencontre, son impression — jamais « il te l'a dit »."""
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
from mika.faculties.memory import kept
from mika.faculties.memory.conversation import Conversation, Line, Speaker, render
from mika.faculties.memory.extraction import (
    Extraction,
    XAvisPersonne,
    XCroyance,
    XPrevision,
    XSouvenir,
    parse,
)
from mika.faculties.memory.faculty import MemoryState, _retained
from mika.faculties.memory.hearing import items_by_id, verdict_of
from mika.faculties.memory.kept import kept_secrets
from mika.faculties.memory.night import joinable_pairs
from mika.faculties.memory.params import MemoryParams
from mika.faculties.memory.projections import Told
from mika.faculties.memory.recall import Recall, Recalled, _held_about, _recall, _their_life, about_any
from mika.faculties.memory.recall_sections import _body, _lines
from mika.faculties.memory.salience import dormant
from mika.faculties.memory.shown import _views, known_beliefs
from mika.faculties.memory.speakers import People
from mika.faculties.memory.tables import Testimony as Said
from mika.faculties.memory.testimonies import CONTEST, SUPERSEDE, judge, target_of
from mika.faculties.memory.tools import SearchArgs, memory_search
from mika.faculties.transcript.compact import secret_sources
from mika.kernel.clock import DAY, HOUR
from mika.kernel.events import Content
from mika.kernel.frame import Audience
from mika.plugins.contacts.tools import memory_lines
from mika.ports.contacts import PERSON_KIND, ContactSheet
from mika.ports.llm import LLMResponse, ToolCall
from mika.ports.vectors import VectorItem
from mika.vocab.affect import Emotion
from mika.vocab.phrasebook import family, phrase
from mika.vocab.privacy import Sensitivity, Verdict
from tests.unit.test_knowledge_coherence import FRAME, Frame, Store, alice_says, ask, drafts, index, mika_says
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
    assert phrase("memory.tag.own_from", who="Bob") in found and "te l'a dit" not in found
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


# ── La relecture qui l'écrit (« avis »), et sa révision ──
#
# Camille (P1) lui parle ; Bastien, qu'elle connaît sous son nom complet, n'est pas là — sauf quand il parle (P2).

ONLY_CAMILLE = (Speaker("P1", CAMILLE, "Camille"),)
WITH_BASTIEN = (*ONLY_CAMILLE, Speaker("P2", BASTIEN, "Bastien"))
DIRECTORY = {"bastien martin": (BASTIEN,), "nadia": (NADIA,)}
SAYS = "Bastien m'a encore relancée hier soir, il dit qu'il a changé"
SHE_SAYS = "Franchement ? Je le trouve pas réglo avec toi. Il te mérite pas."


def view(text, personne="Bastien Martin", messages=(10000, 10001), **kw):
    return XAvisPersonne(personne=personne, texte=text, messages=list(messages), **kw)


async def views_kept(db, avis, lines=None, *, speakers=ONLY_CAMILLE, room=None, relayed="", shown=(), judged=None,
                     souvenirs=()):
    """Ce que la relecture garde de ces avis (et de ces souvenirs) : les seuls brouillons de la mémoire."""
    lines = lines or (alice_says(SAYS), mika_says(SHE_SAYS))
    conv = Conversation("private:user_2" if room is None else f"room:{room}", speakers, tuple(lines), room=room,
                        relayed=relayed)
    people = People.of(speakers, DIRECTORY, "Mika", scope=conv.key)
    ex = Extraction(avis=list(avis), souvenirs=list(souvenirs))
    return await kept._drafts(ex, FRAME, MemoryState(), db, conv, people, [], [], None, MemoryParams(), "audit",
                              views=list(shown), judged=judged)


def own(out):
    return [d.data for d in out if getattr(d.data, "origin", None) in mc.OWN]


def bastien_says(text, seq=10002):
    return Line(seq, FRAME.now, "Bastien", text, BASTIEN)


async def test_the_relecture_writes_her_view_preliminary_on_hearsay_and_formed_once_they_spoke():
    """Camille lui parle de Bastien : son avis sur lui est préliminaire — le secret de Camille, une confidence, sur lui
    seul. Son avis sur Camille, qui lui parle : forgé, personnel, né de ce que Camille a dit. Une opinion à elle, sans
    porteur. Quand Bastien parle aussi, son avis sur lui est forgé."""
    db = Store()
    hearsay, formed = own(await views_kept(db, [
        view("Je trouve que Bastien n'est pas réglo avec Camille", mon_ressenti="agacement:0.6"),
        view("Je trouve Camille bien patiente avec lui", personne="P1", messages=[10000])]))
    assert (hearsay.origin, hearsay.secret, hearsay.sensitivity) == (mc.OWN_PRELIMINARY, True, CONFIDENCE)
    assert [e for e, _ in hearsay.empathy] == [Emotion.FRUSTRATED] and formed.empathy == ()  # ce qu'elle en ressent
    assert (hearsay.about, hearsay.told_by) == ((BASTIEN,), (CAMILLE,))
    assert (formed.origin, formed.secret, formed.sensitivity) == (mc.OWN_FORMED, False, PERSONAL)
    assert (formed.about, formed.told_by) == ((CAMILLE,), (CAMILLE,))
    assert all(v.knowledge_kind == "opinion" and v.holder is None and not v.about_self for v in (hearsay, formed))
    met = own(await views_kept(db, [view("Je trouve Bastien plutôt sincère", personne="P2", messages=[10002])],
                               (alice_says(SAYS), bastien_says("je m'en veux, j'ai merdé avec elle")),
                               speakers=WITH_BASTIEN, room="salon"))
    assert [(v.origin, v.about, v.told_by) for v in met] == [(mc.OWN_FORMED, (BASTIEN,), (BASTIEN,))]
    db.conn.close()


async def test_no_view_from_a_lie_from_herself_or_from_a_conversation_read_on_a_phone():
    """Ce qu'elle a dit en mentant (« il a du goût »), un « avis » sur elle-même, ce qu'elle lit des messages de
    Camille sur son téléphone : rien. Contrôle : la même relecture, sans mensonge, le garde."""
    db = Store()
    lie = Line(10001, FRAME.now, "Mika", "Il a du goût, Bastien !", lie=True)
    lines = (alice_says("Bastien m'a offert un pull horrible"), lie)
    assert own(await views_kept(db, [view("Je trouve que Bastien a du goût")], lines)) == []
    assert own(await views_kept(db, [view("Je suis de bon conseil", personne="Mika")])) == []
    phone = (Line(10000, FRAME.now, "Bastien", "t'es où ? réponds", BASTIEN),)
    assert own(await views_kept(db, [view("Je trouve Bastien bien insistant", messages=[10000])], phone,
                                speakers=(Speaker("P1", BASTIEN, "Bastien"),), relayed=CAMILLE)) == []
    assert len(own(await views_kept(db, [view("Je trouve que Bastien a du goût")]))) == 1
    db.conn.close()


async def test_her_view_that_presupposes_a_secret_is_one():
    """« Je suis enceinte, dis-le à personne » — « tu vas être une super maman » : son avis forgé sur Camille laisse
    deviner le secret, il l'est aussi, même quand le modèle ne le dit pas."""
    db = Store()
    lines = (alice_says("je suis enceinte !! dis-le à personne pour l'instant"), mika_says("Tu vas être une super maman"))
    (kept_view,) = own(await views_kept(db, [view("Je suis sûre que Camille sera une super maman", personne="P1")],
                                        lines))
    assert (kept_view.origin, kept_view.secret, kept_view.sensitivity) == (mc.OWN_FORMED, True, CONFIDENCE)
    db.conn.close()


async def test_her_view_said_again_is_one_more_testimony_only_from_the_same_people():
    """Le même avis, redit dans la conversation de Camille : un témoignage de plus. Né cette fois de ce que Nadia en
    dit : un autre avis, à elle aussi, que les mots de Camille ne rouvrent pas."""
    db = Store()
    db.put(opinion(), 1, AT)
    (again,) = [d for d in await views_kept(db, [view(PRELIMINARY)]) if d.type.name == mc.ATTESTED.name]
    assert (again.data.item, again.data.origin, again.data.told_by) == (1, mc.OWN_PRELIMINARY, (CAMILLE,))
    nadia = (Line(10000, FRAME.now, "Nadia", "Bastien la relance tout le temps", NADIA),)
    out = await views_kept(db, [view(PRELIMINARY, messages=[10000])], nadia,
                           speakers=(Speaker("P1", NADIA, "Nadia"),))
    assert [(d.type.name, d.data.told_by) for d in out if d.data in own(out)] == [(mc.BELIEVED.name, (NADIA,))]
    db.conn.close()


async def test_she_changes_her_mind_about_him_on_one_of_her_views_shown():
    """« Il s'est excusé, on a parlé deux heures » — « peut-être qu'il a changé » : le nouvel avis remplace celui
    qu'on lui a montré, et l'ancien n'est plus. Le redire en le désignant le confirme ; désigner un avis sur
    quelqu'un d'autre, ou ce que Camille lui a appris, ne remplace rien."""
    db = Store()
    db.put(opinion(), 1, AT)
    db.put(told("Bastien travaille à Lyon", (BASTIEN,), (CAMILLE,)), 2, AT)
    shown = [(1, "Bastien", PRELIMINARY)]
    changed = view("Bastien a peut-être vraiment changé, il s'est excusé auprès de Camille", remplace=1)
    (new,) = own(await views_kept(db, [changed], shown=shown, judged={1: (BASTIEN, True)}))
    assert (new.replaces, new.origin) == (1, mc.OWN_PRELIMINARY)
    db.put(mc.BELIEVED.draft(**new.model_dump()), 3, AT)
    status = dict(db.execute(f"SELECT id, status FROM {mc.ITEMS_TABLE} WHERE id IN (1, 3)").fetchall())
    assert status == {1: mc.SUPERSEDED_STATUS, 3: mc.ACTIVE_STATUS}
    db2 = Store()
    db2.put(opinion(), 1, AT)
    db2.put(told("Bastien travaille à Lyon", (BASTIEN,), (CAMILLE,)), 2, AT)
    (same,) = [d for d in await views_kept(db2, [view(PRELIMINARY, remplace=1)], shown=shown,
                                           judged={1: (BASTIEN, True)}) if d.type.name == mc.ATTESTED.name]
    assert (same.data.item, same.data.replaces) == (1, None)
    for judged, target in (({1: (NADIA, True)}, 1), ({1: (BASTIEN, True)}, 2)):
        (other,) = own(await views_kept(db2, [view("Bastien a l'air sincère quand il s'excuse", remplace=target)],
                                        shown=shown, judged=judged))
        assert other.replaces is None, (judged, target)
    db.conn.close()
    db2.conn.close()


async def test_her_judgment_retold_in_a_memory_follows_her_view_secret():
    """« J'ai dit à Camille que Bastien ne la mérite pas » : le souvenir qui reprend son avis préliminaire en suit le
    secret — de ce lot, ou d'un avis qu'on lui a montré ; celui qui reprend sa réplique qui le disait (« je lui ai dit
    franchement que je ne le trouvais pas réglo »), même avec un seul mot de l'avis, aussi (sonde réelle du
    2026-12-08) : il ne se dit qu'à Camille, sans version sans nom. Pas comme un secret qu'on lui a demandé de garder,
    qui fermerait par ressemblance ce que Camille racontera ensuite de Bastien. Contrôle : ce qui s'est passé, sans
    son jugement, reste ce que c'était."""
    db = Kept()
    judgment = XSouvenir(texte="J'ai dit à Camille que Bastien ne la mérite pas, à force de la relancer sans arrêt",
                         personnes=["P1", "Bastien Martin"], messages=[10000, 10001])
    retold = XSouvenir(texte="Je lui ai dit franchement que je ne le trouvais pas réglo avec elle",
                       personnes=["P1", "Bastien Martin"], messages=[10000, 10001])
    events = XSouvenir(texte="Camille m'a raconté que Bastien l'a encore relancée hier soir",
                       personnes=["P1", "Bastien Martin"], messages=[10000])

    def secrets(out):
        return {d.data.text.text: d.data.secret or any(rule.secret for rule in d.data.constraints)
                for d in out if d.type.name == mc.REMEMBERED.name}

    batch = await views_kept(db, [view("Je trouve que Bastien ne mérite pas Camille, il la relance sans arrêt")],
                             souvenirs=[judgment, retold, events])
    assert secrets(batch) == {judgment.texte: True, retold.texte: True, events.texte: False}
    (kept_judgment,) = [d for d in batch if d.type.name == mc.REMEMBERED.name and d.data.text.text == retold.texte]
    assert not kept_judgment.data.secret and kept_judgment.data.veiled is None
    db.put(kept_judgment, 1, AT)
    assert verdict(db, 1, CAMILLE, TO_CAMILLE).ok
    assert not verdict(db, 1, BASTIEN, TO_BASTIEN).ok and not verdict(db, 1, NADIA, TO_NADIA).ok
    assert kept_secrets(db, [CAMILLE]) == []
    shown = await views_kept(db, [], souvenirs=[judgment, events], shown=[(2, "Bastien", PRELIMINARY)],
                             judged={2: (BASTIEN, True)})
    assert secrets(shown) == {judgment.texte: True, events.texte: False}
    db.conn.close()


async def test_the_relecture_sees_her_views_born_here_apart_from_what_she_was_told():
    """Dans la conversation de Camille, elle voit son avis né de ce que Camille lui a dit — à part, avec le prénom de
    qui il juge — et pas celui né de ce que Bastien lui a dit lui-même ; ni l'un ni l'autre parmi « ce qu'elle sait
    déjà », ni dans un salon."""
    db = Store()
    db.put(opinion(), 1, AT)
    db.put(opinion(FORMED, mc.OWN_FORMED, (BASTIEN,)), 2, AT)
    conv = Conversation("private:user_2", ONLY_CAMILLE, (alice_says(SAYS),))
    people = People.of(ONLY_CAMILLE, DIRECTORY, "Mika", scope=conv.key)
    views, judged = _views(db, conv, {CAMILLE, BASTIEN}, {CAMILLE: "Camille", BASTIEN: "Bastien"}.get)
    assert (views, judged) == ([(1, "Bastien", PRELIMINARY)], {1: (BASTIEN, True)})
    vectors = await index(db, [VectorItem(1, mc.BELIEF, PRELIMINARY, (BASTIEN,)),
                               VectorItem(2, mc.BELIEF, FORMED, (BASTIEN,))])
    assert await known_beliefs(db, vectors, conv, people, DIRECTORY, (CAMILLE,)) == []
    text = render(conv, now=FRAME.local(), beliefs=(), promises=(), views=views)
    assert f"{phrase('memory.extraction.render.views')}\n[#1] (Bastien) {PRELIMINARY}" in text
    room = Conversation("room:salon", ONLY_CAMILLE, (alice_says(SAYS),), room="salon")
    assert _views(db, room, {CAMILLE, BASTIEN}, str) == ([], {})
    db.conn.close()


def test_the_relecture_reads_her_views_from_the_tool():
    """La liste « avis » de l'outil : lue seule, ses jetons retirés du texte ; un avis illisible est signalé, pas la
    relecture entière."""
    args = {"avis": [{"personne": "[P2]", "texte": "Je trouve [P2] plutôt sincère", "messages": ["#12"]},
                     {"personne": "Bastien"}]}
    ex = parse(LLMResponse(text="", tool_calls=(ToolCall(id="1", name="record_memories", args=args),)))
    assert ex is not None and [(v.personne, v.messages) for v in ex.avis] == [("[P2]", [12])]
    assert "[P2]" not in ex.avis[0].texte and ex.issues == ["avis[1]: missing"]


# ── Le rappel : son avis lui revient quand on nomme la personne ──
#
# Dans le cadre du rappel, Camille s'appelle Alice et Bastien, Bob (``test_knowledge_coherence.NAMES``).


async def recalled(db, who, aud, text):
    """Ce que le rappel lui rend quand ``who`` lui écrit ``text`` (sans recherche par le sens : seul ce qu'on nomme)."""
    db.execute("DELETE FROM thread")
    db.execute("INSERT INTO thread(id,at,role,person,text,room) VALUES(?,?,?,?,?,?)",
               (10000, Frame.now, "user", who, text, aud.room))
    return await _recall(MemoryState(), To(who, aud), {"store": db, "vectors": None})


async def test_her_view_comes_back_when_he_is_named_even_asleep_and_beyond_what_the_recall_keeps():
    """« Tu penses quoi de Bob ? » : son avis d'il y a plus d'un an, endormi, lui revient — en plus de tout ce que
    Camille lui a appris de lui, qui garde sa place. Sans nommer Bob, rien ; devant Nadia, qui le nomme aussi, rien,
    pas même une ligne « sans pouvoir le dire »."""
    db = Kept()
    p = MemoryParams()
    db.put(opinion(), 1, Frame.now - 400 * DAY)
    assert dormant(items_by_id(db, [1])[1], Frame.now, p, 0.0)
    days = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
    for seq, day in enumerate(days[: p.max_person_items + 2], start=2):
        db.put(told(f"Bob joue au tennis le {day}", (BASTIEN,), (CAMILLE,), importance=0.9), seq, AT)
    out = await recalled(db, CAMILLE, TO_CAMILLE, "tu penses quoi de Bob en vrai ?")
    assert [r.label for r in out.beliefs if r.item.origin in mc.OWN] == [PRELIMINARY]
    assert len([r for r in out.beliefs if r.item.origin not in mc.OWN]) == p.max_person_items
    out = await recalled(db, CAMILLE, TO_CAMILLE, "tu as passé une bonne journée ?")
    assert all(r.item.id != 1 for r in out.beliefs)
    out = await recalled(db, NADIA, TO_NADIA, "tu penses quoi de Bob ?")
    assert all(r.item.id != 1 for r in out.beliefs) and out.unsaid == []
    db.conn.close()


async def test_after_meeting_him_she_recalls_her_impression_not_his_words():
    """Après avoir parlé avec Bob, à Alice qui le connaît : son impression, la dernière qui peut se dire — une seule —,
    « née de tes échanges avec Bob », jamais « Bob te l'a dit ». Avant, son avis préliminaire, à Alice qui l'a fait
    naître, sans « ne le répète pas »."""
    db = Kept()
    db.put(opinion(), 1, AT)
    db.put(opinion(FORMED, mc.OWN_FORMED, (BASTIEN,)), 2, AT)
    out = await recalled(db, CAMILLE, private(CAMILLE, tied_level=PERSONAL, ties=(BASTIEN,)),
                         "tu penses quoi de Bob maintenant ?")
    (line,) = [r.label for r in out.beliefs if r.item.origin in mc.OWN]
    assert line == FORMED + phrase("memory.tag.own_from", who="Bob")
    before = Kept()
    before.put(opinion(), 1, AT)
    out = await recalled(before, CAMILLE, TO_CAMILLE, "tu penses quoi de Bob ?")
    assert [r.label for r in out.beliefs if r.item.origin in mc.OWN] == [PRELIMINARY]
    db.conn.close()
    before.conn.close()


# ── Sa réserve envers qui elle ne connaît que par on-dit (à l'essai) ──
#
# Bob lui écrit ; elle ne le connaît que par ce qu'Alice lui en a dit, et l'a mal vécu.

#: ce qu'elle a ressenti en se forgeant son avis préliminaire : de l'agacement ; puis de la joie (Karim l'a aidée)
ANNOYED, GLAD = ((Emotion.FRUSTRATED, 0.6),), ((Emotion.HAPPY, 0.6),)


class Writing(To):
    """Une réponse à ``who``, qui lui a envoyé ``inbound`` messages en tout ; ``params`` : ses réglages."""

    def __init__(self, who, aud, inbound=1, params=None):
        super().__init__(who, aud)
        self.inbound = inbound
        self.env = NS(tz_of=Frame.env.tz_of, params_of=lambda *_: params or MemoryParams())

    def get(self, key):
        if key.name == "social.contact":
            return NS(inbound=self.inbound, last_in=0)
        return super().get(key)


async def writes(db, who, aud, text="salut ! c'est Bob", **kw):
    db.execute("DELETE FROM thread")
    db.execute("INSERT INTO thread(id,at,role,person,text,room) VALUES(?,?,?,?,?,?)",
               (10000, Frame.now, "user", who, text, aud.room))
    frame = Writing(who, aud, **kw)
    return frame, await _recall(MemoryState(), frame, {"store": db, "vectors": None})


async def test_bob_known_only_by_hearsay_finds_her_a_little_reserved_without_a_word_of_why():
    """Bob lui écrit pour la première fois : elle reste un peu sur la réserve, en tête de ce qui lui revient — une
    ligne qui ne dit ni ce qu'Alice lui en a dit, ni qu'elle lui en a parlé, ni rien de son avis."""
    db = Kept()
    db.put(opinion(empathy=ANNOYED), 1, AT)
    frame, out = await writes(db, BASTIEN, TO_BASTIEN)
    assert out.reserve == phrase("memory.recall.reserve", who="Bob")
    assert not {"Alice", "mérite", "relance", "parlé", "raconté", "entendu"} & set(out.reserve.replace("'", " ").split())
    assert all(r.item.id != 1 for r in out.beliefs) and out.unsaid == []
    body = _body(out, frame, witness=False)
    assert body is not None and str(body.content).startswith(out.reserve)
    assert _body(out, frame, witness=True) is None
    # il lui parle de sa journée : toujours un peu sur la réserve
    _, out = await writes(db, BASTIEN, TO_BASTIEN, "je sors du boulot, grosse journée", inbound=3)
    assert out.reserve
    db.conn.close()


async def test_no_reserve_in_a_salon_to_anyone_else_nor_on_a_good_or_unfelt_hearsay():
    """Dans un salon, à Alice, à Nadia : rien. Un on-dit qui l'a réjouie (« Karim m'a aidée à déménager »), ou dont
    elle n'a rien ressenti : rien non plus — la réserve ne naît que d'un avis qu'elle a mal vécu."""
    db = Kept()
    db.put(opinion(empathy=ANNOYED), 1, AT)
    salon = Audience(persons=(BASTIEN, CAMILLE), room="salon", public=True, level=PERSONAL, witness_level=CONFIDENCE,
                     private_ok=False, untied_level=ANODYNE)
    for who, aud in ((BASTIEN, salon), (CAMILLE, TO_CAMILLE), (NADIA, TO_NADIA)):
        assert (await writes(db, who, aud))[1].reserve == ""
    for felt in (GLAD, ()):
        other = Kept()
        other.put(opinion(empathy=felt), 1, AT)
        assert (await writes(other, BASTIEN, TO_BASTIEN))[1].reserve == ""
        other.conn.close()
    db.conn.close()


async def test_her_reserve_fades_once_she_has_her_own_idea_of_him():
    """Son avis forgé en lui parlant l'efface ; quelques messages de Bob aussi, même sans avis forgé ; à zéro, le
    réglage n'en laisse jamais."""
    db = Kept()
    db.put(opinion(empathy=ANNOYED), 1, AT)
    p = MemoryParams()
    assert (await writes(db, BASTIEN, TO_BASTIEN, inbound=p.reserve_messages))[1].reserve
    assert (await writes(db, BASTIEN, TO_BASTIEN, inbound=p.reserve_messages + 1))[1].reserve == ""
    assert (await writes(db, BASTIEN, TO_BASTIEN, params=MemoryParams(reserve_messages=0)))[1].reserve == ""
    db.put(opinion(FORMED, mc.OWN_FORMED, (BASTIEN,)), 2, AT)
    assert (await writes(db, BASTIEN, TO_BASTIEN))[1].reserve == ""
    db.conn.close()
