"""L'annuaire de l'aperçu (ADR 0298) : des personnes connues de loin et des organisations, vues dans le compte Teams
« Équipe » (à adrien, partagé à Béa) et dans les boîtes de l'aperçu (« Atelier », à toi ; « Personnel », à elle) —
rangées comme la collecte les rangerait, profils Teams compris —, ce que le téléphone d'adrien lui montre (« Maman »
sur WhatsApp, en tête-à-tête et dans le groupe « Famille » ; un SMS du numéro de Gilles) et ce qu'adrien lui a raconté
(« Léa », « Maman »), une fiche reliée à Béa, et des rapprochements à valider. Maman est une personne qu'elle connaît
seulement (ADR 0359) : sa fiche réunit son expéditeur et deux noms racontés, sa mémoire en garde quelque chose sous
chacun, et « Maman » de Béa — une autre — en est tenue à part ; la fiche de Gilles tient aussi une clé de sa
mémoire (le SMS de son numéro). Elle s'est fait deux avis préliminaires sur Maman (ADR 0361) : l'un sur ce qu'en dit
adrien, qu'elle lui a dit ; l'autre sur ce qu'en dit Béa, pensé, jamais dit, qui l'agace un peu (sa réserve, à
l'essai). Les noms, adresses et numéros sont inventés."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

from sqlalchemy import select

from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import transcript as transcript_c
from mika.inspector.render import PREFIX
from mika.kernel.clock import DAY, HOUR
from mika.kernel.events import Content, Origin
from mika.plugins.contacts.ingest import CURSOR_TOLD_RULE, TOLD_RULE
from mika.plugins.contacts.inspect import SAME_PARAM
from mika.ports.contacts import (
    COMPANY,
    EMAIL,
    MAIL,
    PHONE,
    PHONE_APP,
    PHONE_SOURCE,
    TEAMS,
    TEAMS_ID,
    TENANT,
    TOLD,
    TOLD_NAME,
    Note,
    Observation,
    Portrait,
)
from mika.vocab.privacy import Sensitivity

GILLES = "8:orgid:7c2e41d0-5b8a-4f0e-9d21-3a6e0c1f91ab"
DOMINIQUE = "8:orgid:51aa09e2-3c44-4d1b-8f02-77e1c0d4a6b1"
SOPHIE = "8:orgid:0e9f6c3b-28d4-4a5e-b1c7-9d3a2f6e8c40"
ADRIEN = "8:orgid:3e51ce13-6eb8-463b-a75a-a40b2ab67602"
#: le téléphone d'adrien : « Maman » sur WhatsApp, un SMS du numéro de Gilles ; deux conversations
MAMAN, SMS_GILLES = "whatsapp:a1b2c3d4e5f6", "messages:0f1e2d3c4b5a"
DUO, FAMILY, TEXTED = "0a1b2c3d4e5f6a7b", "1b2c3d4e5f6a7b8c", "2c3d4e5f6a7b8c9d"
#: ce qu'adrien lui a raconté (des clés de sa mémoire)
TOLD_LEA, TOLD_MAMAN = "name:9f8e7d6c5b4a3921:lea", "name:9f8e7d6c5b4a3921:maman"
#: la mère d'adrien, comme sa mémoire la connaît (ADR 0359) : l'expéditeur du téléphone, « Maman » qu'adrien lui a
#: racontée (une même fiche : l'annuaire les relie d'office), « ma mère » que Béa lui a racontée (reliée par un
#: opérateur), et « Maman » de Béa — sa mère à elle, détachée par un opérateur
MAMAN_KEY = f"phone:{MAMAN.split(':', 1)[1]}:Maman"
BEA_SCOPE = "7a6b5c4d3e2f1a09"
TOLD_MOTHER, TOLD_BEA_MAMAN = f"name:{BEA_SCOPE}:ma mere", f"name:{BEA_SCOPE}:maman"
#: le SMS du numéro de Gilles, hors du carnet : le téléphone ne nomme son expéditeur que par son numéro
GILLES_SMS_KEY = f"phone:{SMS_GILLES.split(':', 1)[1]}:06 12 34 56 78"


def _seen(kind: str, value: str, source: str, account: str, name: str, count: int, first: int, last: int,
          **more: Any) -> Observation:
    return Observation(kind, value, source, account, name, count, first, last, **more)


def directory(live: Any, now: int, adrien: str, bea: str) -> list[str]:
    """L'annuaire rempli ; rend les adresses de ses fiches et de ses onglets à exporter."""
    store = live.kernel.ports.get("contacts")
    if store is None:
        return []
    t = now
    team, box, hers = (TEAMS, "equipe"), (MAIL, "atelier"), (MAIL, "perso")
    profile = {"count": 0, "first": t - 30 * DAY, "last": t - 30 * DAY}
    seen = [
        # adrien, la personne du compte Teams : le compte le désigne d'office
        _seen(TEAMS_ID, ADRIEN, *team, "Adrien Moreau", 0, t - 40 * DAY, t - 40 * DAY, own=True),
        # Gilles, de Nordis : ses messages Teams, ses courriers, son profil (e-mail, numéro, entreprise)
        _seen(TEAMS_ID, GILLES, *team, "Gilles ROUSSEAU", 48, t - 41 * DAY, t - 2 * HOUR, title="Responsable réseau",
              department="Infrastructures"),
        _seen(EMAIL, "gilles.rousseau@nordis.fr", *box, "Gilles Rousseau", 12, t - 39 * DAY, t - 1 * DAY),
        _seen(EMAIL, "gilles.rousseau@nordis.fr", *team, "Gilles ROUSSEAU", joins=(TEAMS_ID, GILLES), proof=True,
              **profile),
        _seen(PHONE, "+33612345678", *team, "Gilles ROUSSEAU", joins=(TEAMS_ID, GILLES), **profile),
        _seen(COMPANY, "Nordis", *team, "Nordis", joins=(TEAMS_ID, GILLES), **profile),
        _seen(TENANT, "Nordis", *team, "Nordis", joins=(TEAMS_ID, GILLES), **profile),
        _seen(TEAMS_ID, DOMINIQUE, *team, "Dominique ORTEGA", 31, t - 20 * DAY, t - 5 * HOUR,
              title="Tests des mises à jour"),
        _seen(EMAIL, "d.ortega@nordis.fr", *team, "Dominique ORTEGA", joins=(TEAMS_ID, DOMINIQUE), proof=True,
              **profile),
        # une adresse sans personne derrière : rangée à l'organisation
        _seen(EMAIL, "support@nordis.fr", *box, "Support Nordis", 9, t - 35 * DAY, t - 3 * DAY),
        # Sophie, collègue : ses courriers et Teams
        _seen(EMAIL, "sophie.lambert@calix.fr", *box, "Sophie Lambert", 7, t - 25 * DAY, t - 2 * DAY),
        _seen(TEAMS_ID, SOPHIE, *team, "Sophie LAMBERT", 3, t - 22 * DAY, t - 6 * DAY, department="Réseau"),
        _seen(EMAIL, "sophie.lambert@calix.fr", *team, "Sophie LAMBERT", joins=(TEAMS_ID, SOPHIE), proof=True,
              **profile),
        _seen(COMPANY, "Calix Énergie", *team, "Calix Énergie", joins=(TEAMS_ID, SOPHIE), **profile),
        # Léa, qui écrit à l'atelier (ses courriers sont dans la boîte de l'aperçu)
        _seen(EMAIL, "lea@example.net", *box, "Léa Martin", 2, t - 3 * HOUR, t - 37 * 60 * 1_000_000),
        # dans sa boîte à elle : à tout le monde ; « G. Rousseau » rappelle Gilles (un rapprochement)
        _seen(EMAIL, "g.rousseau@gmail.com", *hers, "G. Rousseau", 3, t - 9 * DAY, t - 4 * DAY),
        _seen(EMAIL, "k.haddad@ondes.fr", *hers, "Karim Haddad", 4, t - 12 * DAY, t - 4 * DAY),
        # Béa, qui lui parle aussi : sa fiche de l'annuaire lui est reliée
        _seen(EMAIL, "bea.martin@calix.fr", *box, "Bea Martin", 5, t - 15 * DAY, t - 3 * HOUR),
    ]
    if adrien:
        phone, told = (PHONE_SOURCE, adrien), (TOLD, adrien)
        seen += [
            _seen(PHONE_APP, MAMAN, *phone, "Maman", 49, t - 30 * DAY, t - 1 * DAY, thread=DUO),
            _seen(PHONE_APP, MAMAN, *phone, "Maman", 7, t - 20 * DAY, t - 2 * DAY, thread=FAMILY,
                  thread_title="Famille", group=True),
            # un SMS d'un numéro hors du carnet : celui du profil de Gilles, sa fiche le reçoit
            _seen(PHONE, "06 12 34 56 78", *phone, "", 0, t - 6 * DAY, t - 6 * DAY, same=((PHONE_APP, SMS_GILLES),)),
            _seen(PHONE_APP, SMS_GILLES, *phone, "", 2, t - 6 * DAY, t - 6 * DAY, joins=(PHONE, "+33612345678"),
                  proof=True, thread=TEXTED),
            _seen(TOLD_NAME, TOLD_LEA, *told, "Léa", 3, t - 5 * DAY, t - 3 * DAY),
            _seen(TOLD_NAME, TOLD_MAMAN, *told, "Maman", 4, t - 20 * DAY, t - 2 * DAY),
        ]
    if adrien and bea:
        told_bea = (TOLD, bea)
        seen += [_seen(TOLD_NAME, TOLD_MOTHER, *told_bea, "ma mère", 2, t - 4 * DAY, t - 3 * DAY),
                 _seen(TOLD_NAME, TOLD_BEA_MAMAN, *told_bea, "Maman", 1, t - 4 * DAY, t - 4 * DAY)]
    store.observe_now(seen)
    # ce qu'adrien lui a raconté est rangé ici, pas tiré de sa mémoire : la collecte ne le relit pas sous sa règle
    store.set_cursor(CURSOR_TOLD_RULE, TOLD_RULE)
    for kind, value, person in ((TEAMS_ID, ADRIEN, adrien), (EMAIL, "bea.martin@calix.fr", bea)):
        found = store.contact_of(kind, value)
        if found is not None and person:
            store.link(found, person)
    maman = store.contact_of(PHONE_APP, MAMAN)
    if maman is not None and adrien and bea:  # une même fiche pour Maman ; « Maman » de Béa tenue à part (ADR 0355)
        for kind, value in ((TOLD_NAME, TOLD_MAMAN), (TOLD_NAME, TOLD_MOTHER)):
            other = store.contact_of(kind, value)
            if other is not None and other != maman:
                store.merge(maman, other)
        apart = store.contact_of(TOLD_NAME, TOLD_BEA_MAMAN)
        if apart is not None:
            store.dismiss(maman, apart)
    gilles = store.contact_of(TEAMS_ID, GILLES)
    if gilles is not None:  # ce qu'elle a compris de ses derniers messages (lot 6)
        store.portrayed(Portrait(gilles, TEAMS, "equipe", t - HOUR, t - 2 * HOUR, 24, call_id="apercu#1"), [
            Note(0, gilles, TEAMS, "equipe", text, kind, confidence, "", place, t - ago, t - HOUR, "apercu#1")
            for text, kind, confidence, place, ago in (
                ("Il est responsable réseau chez Nordis.", "role", 0.85, "dans le groupe « Déploiement PDV »", 9 * DAY),
                ("Il suit pour adrien la migration des centrales vers le VPN.", "topic", 0.8, "en tête-à-tête",
                 2 * HOUR),
                ("Pour une urgence, il préfère qu'on l'appelle.", "expectation", 0.6, "en tête-à-tête", DAY))])
    urls = [f"{PREFIX}/personnes/personnes?qui=loin", f"{PREFIX}/personnes/personnes?qui=organisations",
            f"{PREFIX}/personnes/personnes?qui=lui_parlent", f"{PREFIX}/personnes/personnes?affichage=tableau",
            f"{PREFIX}/personnes/personnes?q=nordis", f"{PREFIX}/personnes/personnes?de=tous",
            f"{PREFIX}/approbations/rapprochements"]
    if adrien:
        urls.append(f"{PREFIX}/personnes/personnes?de={quote(adrien, safe='')}")
    tabs = [v.name for v in live.kernel.registry.inspectors if v.subject == "contact"]
    for c in store.page(size=100).items:
        base = f"{PREFIX}/fiche/contact/{quote(f'contact:{c.id}', safe='')}"
        urls += [base, *(f"{base}?onglet={name}" for name in tabs)]
    return urls


__all__ = ["directory", "own_view", "thread_of"]


async def preview(live: Any, now: int, people: Mapping[str, str]) -> list[str]:
    """Ce que l'annuaire ajoute à la vie fictive de l'aperçu (``Domain.preview``, ADR 0310) : ses fiches, puis ce que
    sa mémoire garde de Maman et les liaisons de ses clés."""
    urls = directory(live, now, people["adrien"], people["bea"])
    store = live.kernel.ports.get("contacts")
    if store is not None and people["adrien"] and people["bea"]:
        await remembered(live, now, people["adrien"], people["bea"])
        maman = store.contact_of(PHONE_APP, MAMAN)
        if maman is not None:  # son panneau « C'est la même personne que… », ouvert
            urls.append(f"{PREFIX}/fiche/contact/{quote(f'contact:{maman}', safe='')}?{SAME_PARAM}=1")
        # la fiche de son identité mène à celle de l'annuaire : l'export ne la garde qu'une fois, sous la sienne
        urls += [f"{PREFIX}/fiche/person/{quote(MAMAN_KEY, safe='')}",
                 f"{PREFIX}/fiche/person/{quote(MAMAN_KEY, safe='')}?onglet=memoire"]
    return urls


def thread_of(live: Any, handle: str) -> tuple[list[int], list[int]]:
    """Le fil de l'aperçu avec cette personne : ses messages, puis les répliques d'elle, dans l'ordre (leurs numéros :
    les sources d'un élément de sa mémoire)."""
    t = transcript_c.thread_table()
    rows = live.kernel.mind.store.query_mind(select(t.c.id, t.c.role).where(t.c.person == handle).order_by(t.c.id))
    return [int(i) for i, role in rows if role == "user"], [int(i) for i, role in rows if role == "assistant"]


def own_view(text: str, judged: str, born_of: str, sources: tuple[int, ...], **more: Any) -> Any:
    """Un avis à elle sur ``judged`` (ADR 0361) : préliminaire par défaut — né de ce qu'en dit ``born_of``, son
    secret, une confidence ; forgé (``origin=OWN_FORMED``) — personnel, né de leurs conversations."""
    formed = more.get("origin") == memory_c.OWN_FORMED
    level = int(Sensitivity.PERSONAL if formed else Sensitivity.CONFIDENCE)
    fields: dict[str, Any] = {
        "text": Content.of(text, level=level), "about": (judged,), "told_by": (born_of,), "heard_by": (born_of,),
        "origin": memory_c.OWN_PRELIMINARY, "knowledge_kind": "opinion", "secret": not formed, "sensitivity": level,
        "sources": sources}
    return memory_c.BELIEVED.draft(**{**fields, **more})


async def remembered(live: Any, now: int, adrien: str, bea: str) -> None:
    """Ce que sa mémoire garde de Maman, sous ses trois clés, son entourage, ce qu'elle en a menti et ce qu'elle en
    pense ; les liaisons de ses clés ; ce qu'elle garde de la mère de Béa, tenue à part, et du SMS de Gilles."""
    mind = live.kernel.mind

    async def emit(owner: str, drafts: list[Any]) -> None:
        await mind.append(drafts, emitter=owner, origin=Origin.GENESIS, correlation="apercu-annuaire")

    await emit(identity_c.OWNER, [
        identity_c.NAME_BOUND.draft(name=TOLD_MAMAN, person=MAMAN_KEY, by=identity_c.BY_DIRECTORY),
        identity_c.NAME_BOUND.draft(name=TOLD_MOTHER, person=MAMAN_KEY, by="operator"),
        identity_c.NAME_BOUND.draft(name=TOLD_BEA_MAMAN, person=MAMAN_KEY, by="operator")])
    await emit(identity_c.OWNER, [identity_c.NAME_BOUND.draft(name=TOLD_BEA_MAMAN, person=None, by="operator")])
    shown = (MAMAN_KEY, adrien)
    await emit(memory_c.OWNER, [
        memory_c.REMEMBERED.draft(text=Content.of("Elle attend adrien dimanche midi et demande s'il apporte le dessert."),
                                  about=(MAMAN_KEY,), told_by=shown),
        memory_c.REMEMBERED.draft(text=Content.of("Adrien dit qu'elle s'inquiète quand il ne répond pas le soir."),
                                  about=(TOLD_MAMAN,), told_by=(adrien,)),
        memory_c.REMEMBERED.draft(text=Content.of("Elle a croisé Léa au marché samedi ; elles ont parlé du déménagement."),
                                  about=(TOLD_MAMAN, TOLD_LEA), told_by=(adrien,)),
        memory_c.REMEMBERED.draft(text=Content.of("Béa la trouve « adorable, mais têtue » depuis le repas de novembre."),
                                  about=(TOLD_MOTHER,), told_by=(bea,), sensitivity=2),
        memory_c.BELIEVED.draft(text=Content.of("Elle écrit surtout le soir, après vingt heures."), about=(MAMAN_KEY,),
                                told_by=shown),
        memory_c.BELIEVED.draft(text=Content.of("Elle vit seule depuis deux ans."), about=(TOLD_MOTHER,), told_by=(bea,),
                                sensitivity=2),
        memory_c.REMEMBERED.draft(text=Content.of("La mère de Béa tient une boulangerie à Lille."),
                                  about=(TOLD_BEA_MAMAN,), told_by=(bea,)),
        # Gilles, par le SMS de son numéro : une fiche de Teams et du courrier qui tient aussi une clé de sa mémoire
        memory_c.BELIEVED.draft(text=Content.of("Gilles a écrit qu'il serait en retard au point de jeudi."),
                                about=(GILLES_SMS_KEY,), told_by=(GILLES_SMS_KEY, adrien)),
        memory_c.EVENT_NOTED.draft(text=Content.of("Ses soixante ans : adrien lui prépare une fête."), when=now + 98 * DAY,
                                   about=(TOLD_MAMAN,)),
        # ce qu'elle a menti à son sujet : sa carte à part, hors de ses chiffres
        memory_c.REMEMBERED.draft(text=Content.of("Elle a dit à adrien n'avoir rien su de la fête, alors qu'elle savait."),
                                  about=(TOLD_MAMAN,), heard_by=(adrien,), lie=True),
        memory_c.BELIEVED.draft(text=Content.of("Maman est la mère d'adrien ; elle vit à Tours."),
                                about=(adrien, TOLD_MAMAN), told_by=(adrien,),
                                relations=(memory_c.Relation(subject=adrien, other=TOLD_MAMAN, kind="family",
                                                             status="active"),)),
    ])
    # ce qu'elle en pense (ADR 0361) : deux avis préliminaires — sur ce qu'en dit adrien, et une de ses répliques à
    # adrien parmi ses sources (« dit à adrien ») ; sur ce qu'en dit Béa, sans réplique (« pensé, jamais dit »)
    said, hers = thread_of(live, adrien)
    told, _replies = thread_of(live, bea)
    await emit(memory_c.OWNER, [
        own_view("Je trouve Maman attachante : elle s'inquiète pour adrien dès qu'il ne répond pas le soir.",
                 TOLD_MAMAN, adrien, (*said[-1:], *hers[-1:])),
        own_view("D'après Béa, Maman veut tout régenter ; je me ferai mon idée en la connaissant.", TOLD_MOTHER, bea,
                 tuple(told[-1:]), empathy=(("frustrated", 0.4),))])
