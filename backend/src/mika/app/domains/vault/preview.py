"""Le coffre de l'aperçu (ADR 0329, lot D) : le monde de la maquette validée (``output/maquette-coffre-console/``),
porté sur les deux comptes de l'aperçu — adrien (l'opérateur, « toi ») et Béa, qui tient le rôle de Léa. Les noms, les
sites et les apps sont inventés ; les valeurs aussi, et aucune ne se montre jamais.

- **Adrien** : ses catégories de départ, plus « Famille » (partagée à Béa) ; Développement réglée « Sur accord », avec
  trois lignes fines ; EDF, Strava et OpenWeather « S'en sert seule » (réglées à part), GitHub « Le connaît » ; des
  valeurs faibles et réutilisées (« À revoir ») ; des apps acceptées (Relevés EDF, Factures OVH, Course à pied, Météo —
  que le site refuse depuis la veille) et un service MCP (Factures) ; une carte de 24 h tendue à Béa ; deux demandes
  qui l'attendent (l'app « Suivi conso » demande EDF ; faire passer « Amazon » à Béa).
- **Béa** : son coffre, « Loisirs » réglée « Sur accord », Disney+ partagée à Adrien, l'app « Créneau piscine » qui
  attend son accord pour se servir de « Piscines de Lille » — une demande que l'opérateur ne décide pas.

L'historique est daté comme celui de la maquette : le magasin est rouvert ici sur la même base, avec une horloge
qu'on recule (``Clock``) ; ce qu'il écrit ne passe pas par le direct (personne ne regarde un aperçu).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

from mika.adapters.vault.store import VaultStore
from mika.app import schema
from mika.contracts import identity as identity_c
from mika.contracts import runtime as rt
from mika.contracts import vault as vault_c
from mika.contracts.vault import category_resource
from mika.inspector.render import PREFIX
from mika.kernel.clock import DAY, HOUR, MINUTE
from mika.kernel.events import Content
from mika.ports.vault import (
    ALONE,
    APP_PREFIX,
    ASK,
    ASKED,
    COPIED,
    KEY,
    KNOWS,
    LINK_APP,
    LINK_SERVICE,
    NOTE,
    OK,
    PASSED,
    REFUSED,
    REVEALED,
    SELF,
    SENT,
    SERVICE_PREFIX,
    USE,
    VIA_ANDROID,
    VIA_CHAT,
    VIA_IMPORT,
    VIA_WEB,
    WAITING,
    Act,
    EntryChange,
    EntryDraft,
    ExtraDraft,
    person_key,
)
from mika.vocab.access import OWNER, Table
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity


class Clock:
    """L'horloge du magasin rouvert : maintenant, ou l'instant qu'on veut (µs)."""

    def __init__(self, now: int) -> None:
        self.now = now
        self.at: int | None = None

    def __call__(self) -> int:
        return self.at if self.at is not None else self.now


def _person(live: Any, handle: str) -> str:
    return person_key(str(live.kernel.mind.frame().get(identity_c.PERSON(handle)) or handle))


async def preview(live: Any, now: int, people: Mapping[str, str]) -> list[str]:
    """Ce que le coffre ajoute à la vie fictive de l'aperçu (``Domain.preview``, ADR 0310) : rend les adresses de ses
    pages à exporter."""
    if live.kernel.ports.get("vault") is None or live.data is None:
        return []
    adrien, bea = _person(live, people["adrien"]), _person(live, people["bea"])
    clock = Clock(now)
    store = VaultStore(schema.targets(live.data)["vault"], live.settings.box, now=clock)
    try:
        keys = _world(store, clock, now, adrien, bea)
    finally:
        store.close()
    await _requests(live, now, adrien, bea, keys)
    await _tables(live, adrien, keys)
    base = f"{PREFIX}/coffres"
    urls = [f"{base}/entrees?vue=revoir", f"{base}/entrees?vue=partagees", f"{base}/entrees?qui={quote(bea)}",
            f"{base}/entrees?q=edf", f"{base}/fait?periode=7j", f"{base}/apps?sorte=services"]
    for name, key in keys.items():
        if name.startswith("_"):
            continue
        fiche = f"{PREFIX}/fiche/coffre/{quote(key, safe='~')}"
        urls += [fiche, *(f"{fiche}?onglet={t}" for t in ("qui", "partages", "historique", "droits"))]
    urls += [f"{PREFIX}/fiche/coffre/{quote(keys['edf'], safe='~')}?onglet=historique&quoi=elle",
             f"{PREFIX}/fiche/person/{quote(bea, safe='')}?onglet=coffre",
             f"{PREFIX}/fiche/person/{quote(adrien, safe='')}?onglet=coffre",
             f"{PREFIX}/reglages/droits?detail=coffre:{category_resource(keys['_dev_category_id'])}&regler=1"
             if keys.get("_dev_category_id") else f"{PREFIX}/reglages/droits"]
    return [u for u in urls if "_dev_category_id" not in u]


def _world(store: VaultStore, clock: Clock, now: int, adrien: str, bea: str) -> dict[str, Any]:
    """Les deux coffres, leurs partages, leurs apps, leur historique ; rend la clé de fiche de chaque entrée montrée."""

    def at(days: float, hour: int = -1, minute: int = 0) -> int:
        """Il y a ``days`` jours (à ``hour``:``minute`` si dit, sinon à la même heure)."""
        t = now - int(days * DAY)
        if hour >= 0:
            t = t - (t % DAY) + hour * HOUR + minute * MINUTE
        return min(t, now - MINUTE)

    def when(t: int) -> None:
        clock.at = t

    me, web, phone = Act(adrien, VIA_WEB), Act(adrien, VIA_ANDROID), Act(bea, VIA_ANDROID)
    when(at(400))
    cats = {c.name: c for c in store.seed_categories(adrien)}
    cats["Famille"] = store.add_category(adrien, "Famille", icon="home", color="orange", level=KNOWS)
    store.edit_category(cats["Développement"].id, level=ASK)

    def entry(owner: str, name: str, cat: Any, *, kind: str = "login", key: str = "", sites: tuple[str, ...] = (),
              login: str = "", secret: str = "", level: str | None = None, totp: str = "", notes: str = "",
              fields: tuple[ExtraDraft, ...] = (), created: float = 300, act: Act | None = None) -> Any:
        when(at(created))
        return store.create(owner, EntryDraft(name=name, kind=kind, key=key, category=cat.id if cat else 0,
                                              login=login, secret=secret, sites=sites, level=level, totp=totp,
                                              notes=notes, fields=fields),
                            act or Act(owner, VIA_IMPORT if created > 200 else VIA_WEB))

    edf = entry(adrien, "EDF", cats["Personnel"], key="edf", sites=("edf.fr", "*.edf.fr"), login="adrien.moreau",
                secret="Fond-Tasse-Orage-42-Lune", level=ALONE, notes="contrat n° fictif",
                fields=(ExtraDraft("N° de client", "0000000000", False), ExtraDraft("Code confidentiel", "0000", True)),
                created=600)
    for days in (60, 21):
        when(at(days, 19, 5))
        store.edit(edf.id, EntryChange(secret=f"Fond-Tasse-Orage-{days}-Lune-Verte"), web)
    free = entry(adrien, "Freebox · espace abonné", cats["Personnel"], key="free",
                 sites=("subscribe.free.fr", "mafreebox.freebox.fr"), login="fbx", secret="azerty123", created=500)
    entry(adrien, "Doctolib", cats["Personnel"], key="doctolib", sites=("doctolib.fr",), login="adrien",
          secret="Pomme-Cerise-Ancre-88-Vent", created=120)
    wifi = entry(adrien, "Wi-Fi maison", cats["Famille"], key="wifi", login="Maison-5G", secret="Brume-Pin-Rivage-7",
                 created=300)
    netflix = entry(adrien, "Netflix", cats["Famille"], key="netflix", sites=("netflix.com",), login="famille",
                    secret="Ocre-Toile-Sable-31-Nuit", created=200)
    entry(adrien, "Code du portail", cats["Famille"], kind=NOTE, key="portail", secret="le code fictif du portail",
          created=250)
    github = entry(adrien, "GitHub", cats["Développement"], key="github", sites=("github.com",), login="adrien-dev",
                   secret="Givre-Lampe-Orme-64-Quai", level=KNOWS, totp="JBSWY3DPEHPK3PXP", created=180)
    ovh = entry(adrien, "OVH · clé d'API", cats["Développement"], kind=KEY, key="ovh",
                sites=("api.ovh.com", "eu.api.ovh.com"), secret="ovh-fictive-0000000000", created=90)
    meteo = entry(adrien, "OpenWeather · clé d'API", cats["Développement"], kind=KEY, key="openweather",
                  sites=("api.openweathermap.org",), secret="ow-fictive-1111111111", level=ALONE, created=180)
    strava = entry(adrien, "Strava · clé d'API", cats["Développement"], kind=KEY, key="strava",
                   sites=("www.strava.com",), secret="st-fictive-2222222222", level=ALONE, created=34)
    factures = entry(adrien, "Factures · jeton du service", cats["Travail"], kind=KEY, key="factures",
                     sites=("factures.lan",), secret="fa-fictive-3333333333", created=180)
    entry(adrien, "Crédit Agricole", cats["Banque et papiers"], key="credit-agricole", sites=("credit-agricole.fr",),
          login="0000", secret="Saule-Navire-Blé-19-Cuivre", created=450)
    amazon = entry(adrien, "Amazon", cats["Achats"], key="amazon", sites=("amazon.fr",), login="adrien",
                   secret="soleil2019", created=700)
    entry(adrien, "Leboncoin", cats["Achats"], key="leboncoin", sites=("leboncoin.fr",), login="adrien",
          secret="soleil2019", created=650)
    entry(adrien, "Instagram", cats["Réseaux sociaux"], key="instagram", sites=("instagram.com",), login="adrien",
          secret="Plume-Récif-Tilleul-5-Ambre", created=800)

    # ── Béa (le rôle de Léa) ──
    when(at(380))
    bcats = {c.name: c for c in store.seed_categories(bea)}
    bcats["Loisirs"] = store.add_category(bea, "Loisirs", icon="star", color="orange", level=ASK)
    piscine = entry(bea, "Piscines de Lille", bcats["Loisirs"], key="piscine", sites=("reservation.lille.fr",),
                    login="bea", secret="Vague-Ligne-Corail-12-Bleu", created=70, act=Act(bea, VIA_WEB))
    disney = entry(bea, "Disney+", bcats["Loisirs"], key="disney", sites=("disneyplus.com",), login="famille",
                   secret="Étoile-Rideau-Phare-9", created=170, act=Act(bea, VIA_WEB))
    entry(bea, "Ameli", bcats["Banque et papiers"], key="ameli", sites=("ameli.fr",), login="0000",
          secret="Cèdre-Lune-Fanal-3-Rose", created=400, act=Act(bea, VIA_WEB))
    entry(bea, "Vinted", bcats["Achats"], key="vinted", sites=("vinted.fr",), login="bea", secret="bea1234",
          created=500, act=Act(bea, VIA_WEB))

    # ── les partages et la carte ──
    when(at(300))
    store.share(adrien, bea, USE, me, category=cats["Famille"].id)
    when(at(166))
    store.share(bea, adrien, USE, Act(bea, VIA_WEB), entry=disney.id)
    when(now - HOUR)
    doctolib = store.by_key(adrien, "doctolib")
    if doctolib is not None:
        store.give_card(doctolib.id, bea, now + 23 * HOUR, Act(adrien, VIA_CHAT))
        store.note(doctolib.id, Act(SELF, VIA_CHAT), PASSED, detail=bea, outcome=OK)

    # ── les apps et le service ──
    for e, app, days in ((edf, "releves-edf", 11), (ovh, "factures-ovh", 90), (strava, "course-a-pied", 34),
                         (meteo, "meteo", 180)):
        when(at(days, 9, 40))
        store.note(e.id, Act(SELF, APP_PREFIX + app), ASKED, outcome=WAITING, detail="")
        when(at(days, 9, 41))
        store.link(e.id, LINK_APP, app, Act(adrien, VIA_CHAT))
    when(at(180, 8, 0))
    store.link(factures.id, LINK_SERVICE, "factures", Act(adrien, VIA_WEB))
    when(at(57, 10, 0))
    store.link(piscine.id, LINK_APP, "creneau-piscine", Act(bea, VIA_CHAT))

    def sent(e: Any, app: str, host: str, t: int, outcome: str = OK, detail: str = "", service: bool = False) -> None:
        when(t)
        who = SERVICE_PREFIX + app if service else SELF
        via = SERVICE_PREFIX + app if service else APP_PREFIX + app
        store.note(e.id, Act(who, via), SENT, host=host, outcome=outcome, detail=detail)
        if outcome == OK:
            store.count_use(e.id, LINK_SERVICE if service else LINK_APP, app)

    for d in range(9, -1, -1):
        sent(edf, "releves-edf", "espace-client.edf.fr", at(d, 6, 0))
        sent(strava, "course-a-pied", "www.strava.com", at(d, 7, 15))
        if d >= 2:
            sent(meteo, "meteo", "api.openweathermap.org", at(d, 12, 5))
    sent(meteo, "meteo", "api.openweathermap.org", at(1, 12, 5), REFUSED, "le site répond 401 : la clé n'est plus acceptée")
    sent(meteo, "meteo", "api.openweathermap.org", at(0, 12, 5), REFUSED, "le site répond 401 : la clé n'est plus acceptée")
    sent(edf, "releves-edf", "edf-releves.app", at(3, 21, 14), REFUSED, "pas un site de l'entrée")
    sent(ovh, "factures-ovh", "eu.api.ovh.com", at(0, 13, 40))
    for d in range(12, -1, -2):
        sent(factures, "factures", "factures.lan", at(d, 13, 58), service=True)
    sent(piscine, "creneau-piscine", "reservation.lille.fr", at(7, 14, 2))

    # ── ce que les personnes en ont fait ──
    for e, act, action, t, detail in ((edf, web, COPIED, at(4, 18, 32), ""), (edf, phone, REVEALED, at(28, 12, 20), ""),
                                      (wifi, Act(bea, VIA_ANDROID), REVEALED, at(9, 20, 12), ""),
                                      (netflix, web, REVEALED, at(2, 21, 0), ""),
                                      (free, web, COPIED, at(16, 10, 2), "")):
        when(t)
        store.note(e.id, act, action, detail=detail)
    when(at(9, 20, 11))
    store.note(wifi.id, Act(SELF, VIA_CHAT), PASSED, detail=bea, outcome=OK)
    when(now - 10 * MINUTE)
    store.note(github.id, Act(SELF, VIA_CHAT), PASSED, detail=adrien, outcome=OK)

    clock.at = None
    keys = {name: f"{e.owner}~{e.key}" for name, e in (
        ("edf", edf), ("wifi", wifi), ("netflix", netflix), ("github", github), ("ovh", ovh), ("openweather", meteo),
        ("factures", factures), ("free", free), ("piscine", piscine), ("disney", disney), ("amazon", amazon))}
    return {**keys, "_edf_id": edf.id, "_amazon_id": amazon.id, "_piscine_id": piscine.id,
            "_dev_category_id": cats["Développement"].id}


async def _requests(live: Any, now: int, adrien: str, bea: str, keys: Mapping[str, Any]) -> None:
    """Trois demandes d'accord, écrites au journal comme le plugin et la Forge les écrivent : l'app « Suivi conso »
    demande EDF (Adrien en décide) ; faire passer « Amazon » à Béa (Adrien en décide, ou la partage durablement) ;
    l'app « Créneau piscine » veut se servir de « Piscines de Lille » (Béa seule en décide)."""
    frame = live.kernel.mind.frame()
    a_handle = str((frame.get(identity_c.HANDLES(adrien)) or (adrien,))[0])
    b_handle = str((frame.get(identity_c.HANDLES(bea)) or (bea,))[0])
    linking = vault_c.link_request(entry=int(keys["_edf_id"]), owner=adrien, name="EDF", app="suivi-conso",
                                   title="Suivi conso", decider=a_handle, expires=now + 3 * HOUR)
    payload = {"entry": int(keys["_amazon_id"]), "owner": adrien, "person": bea, "handle": "", "code": False,
               "target": adrien, "approval": "conversation", rt.DECIDER: a_handle, rt.EXPIRES: now + 2 * HOUR}
    payload["_apercu"] = rt.call_digest(payload, vault_c.PINNED[vault_c.PASS])
    passing = rt.EFFECT_PROPOSED.draft(
        capability=vault_c.PASS, owner=vault_c.OWNER, args_json=json.dumps(payload, ensure_ascii=False, sort_keys=True),
        summary=Content.of(phrase("vault.cards.pass.title", name="Amazon", who="Béa"), level=int(Sensitivity.PERSONAL)),
        approval=True, context=f"coffre:{int(keys['_amazon_id'])}", about=(a_handle,))
    using = vault_c.use_request(entry=int(keys["_piscine_id"]), owner=bea, name="Piscines de Lille",
                                app="creneau-piscine", title="Créneau piscine", host="reservation.lille.fr",
                                what="POST https://reservation.lille.fr/api/creneaux · samedi 10:00, mot de passe : "
                                     "{{coffre:piscine}}", decider=b_handle, expires=now + 2 * HOUR)
    for draft, corr in ((linking, "apercu-coffre-lien"), (passing, "apercu-coffre-passe"), (using, "apercu-coffre-usage")):
        await live.kernel.mind.append([draft], emitter=rt.OWNER, correlation=corr)


async def _tables(live: Any, adrien: str, keys: Mapping[str, Any]) -> None:
    """Les trois lignes fines de « Développement » d'Adrien (la maquette) : au plus « Sur accord », son niveau."""
    own = live.settings.named("vault")
    rows = (vault_c.VaultRule(who=(OWNER,), canal=("web",), when=("conversation",), level=vault_c.ASK),
            vault_c.VaultRule(who=(OWNER,), canal=("mobile",), level=vault_c.KNOWS),
            vault_c.VaultRule(who=(OWNER,), when=("initiative",), level=vault_c.KNOWS))
    try:
        await own.save_vault_table(category_resource(int(keys["_dev_category_id"])),
                                   Table[vault_c.VaultRule](lines=rows, default=vault_c.VaultRule(level=vault_c.ASK)))
    except ValueError:
        return


__all__ = ["preview"]
