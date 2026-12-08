"""Ses avis sur les gens (ADR 0361). D'abord, ce qui fuyait avant qu'ils aient leur place : ce qu'elle disait de
quelqu'un passait pour une note sur elle (dicible à tous), ou devenait l'avis de qui lui parlait (« opinion, point de
vue d'Alice », dicible à qui a un lien avec elle) ; son pronostic sur quelqu'un qu'elle connaît se gardait « sur
elle », sans personne. Ce qu'elle dit d'elle seule, ce qu'on dit d'elle, ses pronostics sur le monde restent."""
from __future__ import annotations

from mika.contracts import memory as mc
from mika.faculties.memory.extraction import Extraction, XCroyance, XPrevision
from tests.unit.test_knowledge_coherence import Store, alice_says, drafts, mika_says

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
