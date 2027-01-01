"""Les réglages déclarés : chaque section se découpe en sous-pages rangées dans un
sous-menu (jamais toute une section d'un coup), se rend depuis son modèle,
s'enregistre par un formulaire protégé, refuse champ par champ, ne réaffiche
jamais un secret, ne montre un champ que s'il sert, propose un sélecteur quand
les choix sont limités, et laisse une trace dans le journal des modifications.

Canari : des secrets connus sont posés, puis cherchés dans chaque page de la
console et dans le journal — ils n'y sont jamais.
"""

from __future__ import annotations

import ast
import hashlib
import html
import json
import re
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from mika.adapters.llm.config import ModelLimits
from mika.app.console import NAVIGATION
from mika.app.domains.mail.settings import MailSettings
from mika.app.domains.senses.settings import SensesSettings
from mika.contracts import runtime as rt
from mika.contracts import self_ as self_c
from mika.vocab import temperament as T
from tests.protocol.test_web import bootstrap, world  # noqa: F401 — fixture partagée

CANARY_KEY = "sk-ant-api-CANARI-7f3e"
CANARY_MAIL = "mot-de-passe-CANARI"
CANARY_STT = "sk-CANARI-whisper"
BASE = "/admin/reglages"


def html_of(r) -> str:
    return html.unescape(r.text)


def post(client, path: str, data: dict) -> object:
    return client.post(path, data={"csrf": client.cookies.get("csrftoken"), **data})


def backend(name: str, **fields: str) -> dict:
    return {"_section": "modeles", "_enregistrement": "backends", "_ancienne": "", "_cle": name,
            "_champs": list(fields), **fields}


def links(page: str, prefix: str) -> set[str]:
    return set(re.findall(rf'href="({re.escape(prefix)}/[\w-]+)"', page))


def test_a_new_claude_backend_left_at_the_prefilled_context_gets_room_to_think(world):  # noqa: F811
    """Le formulaire pré-remplit le contexte commun (24 000) : laissé tel quel sur une entrée neuve, il n'est pas
    « dit », et un fournisseur Claude reçoit le sien (40 000) — redit, il lui prenait la moitié de son prompt
    (``PromptBudgetError`` en mode pro). Une valeur changée est gardée, et retaper 24 000 sur l'entrée faite aussi."""
    client, live, _ = world
    bootstrap(client)
    url = f"{BASE}/fournisseurs"
    assert 'value="24000"' in html_of(client.get(f"{url}?enregistrement=backends&cle=")).replace("24 000", "24000")
    post(client, url, backend("opus", kind="claude_code", model="claude-opus-5-5", context_tokens="24000"))
    post(client, url, backend("local", kind="ollama", model="gemma", context_tokens="24000"))
    post(client, url, backend("large", kind="claude_code", model="claude-opus-5-5", context_tokens="80000"))
    got = client.portal.call(live.settings.llm).backends
    assert (got["opus"].context_tokens, got["local"].context_tokens, got["large"].context_tokens) == \
        (40_000, 24_000, 80_000)
    post(client, url, {**backend("opus", context_tokens="24000"), "_ancienne": "opus"})
    assert client.portal.call(live.settings.llm).backends["opus"].context_tokens == 24_000


def test_models_are_records_with_sealed_keys_roles_and_a_loader_that_degrades(world):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    url = f"{BASE}/fournisseurs"
    page = html_of(client.get(url))
    # Le contexte appartient à chaque fournisseur ; les rôles ont leur propre page.
    assert "Fournisseurs" in page and "répondre (voix)" not in page and "Aucune entrée configurée" in page
    assert {f"{BASE}/roles", f"{BASE}/identite", f"{BASE}/comptes"} <= links(page, BASE)
    assert f"{BASE}/contexte" not in links(page, BASE)
    r = post(client, url, backend("claude", kind="claude", model="claude-sonnet-5", api_key=CANARY_KEY))
    assert r.status_code == 200 and "« claude » enregistré" in html_of(r)
    assert CANARY_KEY not in r.text and "défini" in html_of(r)
    # sa carte le dit en mots : son type, sa clé, son modèle, ce qu'il sert, ses appels
    card = html_of(r).split('class="settings-record described"')[1].split("</article>")[0]
    for part in ("Claude, par l'API", "clé d'API définie", "claude-sonnet-5", "Sert", "Contexte",
                 "Aucun appel ces dernières 24 h"):
        assert part in card, part
    # une borne dépassée : refus au champ, rien n'est gardé
    bad = post(client, url, {**backend("claude", slots="99"), "_ancienne": "claude"})
    assert bad.status_code == 400 and "doit être entre 0 et 32" in html_of(bad)
    # modifier sans retaper la clé la garde ; un nom déjà pris est refusé
    kept = post(client, url, {**backend("claude", model="claude-opus-5", temperature="0,4"), "_ancienne": "claude"})
    assert kept.status_code == 200
    cfg = client.portal.call(live.settings.llm)
    assert cfg.backends["claude"].api_key == CANARY_KEY and cfg.backends["claude"].model == "claude-opus-5"
    assert cfg.backends["claude"].temperature == 0.4
    post(client, url, backend("local", kind="ollama", model="gemma", host="http://127.0.0.1:9"))
    taken = post(client, url, {**backend("claude", kind="ollama", model="x"), "_ancienne": "local"})
    assert taken.status_code == 400 and "Ce nom existe déjà" in html_of(taken)
    # la page d'un fournisseur : le repli est un sélecteur parmi les autres, la clé ne se montre que si elle sert,
    # et la liste des modèles ne se charge que sur le bouton — afficher la page n'interroge personne (CON-30) ;
    # injoignable : un message, pas une erreur, et rien n'est enregistré
    edit = html_of(client.get(f"{url}?enregistrement=backends&cle=local"))
    assert 'name="fallback"' not in edit
    assert 'data-only="kind=claude|openai|ollama_cloud||kind=claude_code;auth=cle_api"' in edit
    assert "Liste indisponible" not in edit and "Charger la liste" in edit and "Options avancées" in edit
    asked = post(client, url, {**backend("local", kind="ollama", model="autre", host="http://127.0.0.1:9"),
                               "_ancienne": "local", "_charger": "model"})
    assert asked.status_code == 200 and "Liste indisponible" in html_of(asked)
    assert client.portal.call(live.settings.llm).backends["local"].model == "gemma"  # rien d'enregistré
    # les rôles : une correspondance rôle → fournisseur ; un choix hors liste est refusé ; ce qui sert vraiment
    roles = f"{BASE}/roles"
    routed = post(client, roles, {"_section": "modeles", "_champs": ["routes"], "routes.reply": "claude",
                                  "routes.extract": "local"})
    assert routed.status_code == 200 and "Qui sert quoi : enregistré" in html_of(routed)
    assert "Ce qui sert vraiment chaque rôle" in html_of(routed) and "par repli" in html_of(routed)
    unknown = post(client, roles, {"_section": "modeles", "_champs": ["routes"], "routes.reply": "fantome"})
    assert unknown.status_code == 400 and "choix inconnu" in html_of(unknown)
    ctx = post(client, url, {**backend("claude", context_tokens="32 000"), "_ancienne": "claude"})
    assert ctx.status_code == 200
    cfg = client.portal.call(live.settings.llm)
    assert cfg.routes == {"reply": "claude", "extract": "local"}
    assert cfg.backends["claude"].context_tokens == 32_000 and cfg.backends["local"].context_tokens == 24_000
    # retirer un fournisseur emporte les rôles qui le visaient
    gone = post(client, url, {"_section": "modeles", "_supprimer": "backends", "_cle": "local"})
    assert "« local » retiré" in html_of(gone)
    assert client.portal.call(live.settings.llm).routes == {"reply": "claude"}
    # les anciennes adresses mènent aux nouvelles pages
    moved = client.get(f"{BASE}/modeles?enregistrement=backends&cle=claude", follow_redirects=False)
    assert moved.status_code == 301 and moved.headers["location"].startswith(f"{BASE}/fournisseurs?")


def test_persona_pages_yaml_import_and_back_to_the_file(world):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    identite = html_of(client.get(f"{BASE}/identite"))
    assert "Nom" in identite and "Centres d'intérêt" not in identite  # un sujet par page
    assert re.search(r'<select name="timezone"[^>]*>.*?<option value="Europe/Paris" selected', identite, re.S)
    temperament = html_of(client.get(f"{BASE}/temperament"))
    assert "Ce que pilote chaque curseur" in temperament and "Son caractère, écrit" in temperament
    # l'état de la section, pour la modale qui suit l'écriture de son caractère (ADR 0139)
    probe = client.get(f"{BASE}/temperament/etat")
    assert probe.status_code == 200 and probe.json()["etat"] in ("ecrit", "en_cours")
    assert client.get(f"{BASE}/identite/etat").status_code == 404  # une page sans sonde
    kernel = live.kernel

    def revisions() -> int:
        return len(client.portal.call(lambda: kernel.mind.store.latest([self_c.PERSONA_REVISED.name], 50)))

    before = revisions()
    saved = post(client, f"{BASE}/identite", {"_section": "personnage", "_champs": ["name"], "name": "Mikaela"})
    assert saved.status_code == 200 and "Identité : enregistré" in html_of(saved)
    interests = post(client, f"{BASE}/portrait", {"_section": "personnage", "_champs": ["interests"],
                                                  "interests": "Le dessin — aquarelle\nLes plantes"})
    assert interests.status_code == 200 and "Portrait : enregistré" in html_of(interests)
    doc = client.portal.call(lambda: kernel.mind.frame().get(self_c.PERSONA))
    assert doc.name == "Mikaela" and doc.interests == ("Le dessin — aquarelle", "Les plantes")
    assert revisions() == before + 2
    document = f"{BASE}/document"
    assert "Révisions de sa persona" in html_of(client.get(document))
    unknown = post(client, document, {"_section": "personnage", "_yaml": "1", "_texte": "name: Mika\ncouleur: bleue\n"})
    assert unknown.status_code == 400 and "champ inconnu" in html_of(unknown) and revisions() == before + 2
    broken = post(client, document, {"_section": "personnage", "_yaml": "1", "_texte": "name: [Mika\n"})
    assert broken.status_code == 400 and "YAML illisible" in html_of(broken)
    back = post(client, document, {"_section": "personnage", "_commande": "fichier"})
    assert "Retour au fichier" in html_of(back)
    assert client.portal.call(lambda: kernel.mind.frame().get(self_c.PERSONA)).name == "Mika"


def test_temperament_sliders_rederive_the_parameters(world):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    url = f"{BASE}/temperament"
    client.get(url)
    kernel = live.kernel

    def needs():
        return client.portal.call(lambda: kernel.mind.frame().env.params_of("needs", kernel.mind.root))

    before = needs().tau_social_h
    fields = ["reactivity", "resilience", "contagion", "optimism", "sociability", "curiosity", "perseverance",
              "chronotype", "background"]
    r = post(client, url, {"_section": "temperament", "_champs": fields, **{k: "0.5" for k in fields},
                           "sociability": "0,9", "background": "curious"})
    assert r.status_code == 200 and "Tempérament : enregistré" in html_of(r)
    assert needs().tau_social_h < before  # plus sociable : le besoin de compagnie revient plus vite
    doc = client.portal.call(lambda: kernel.mind.frame().get(self_c.PERSONA))
    assert doc.temperament.sociability == 0.9 and doc.temperament.background.value == "curious"
    out = post(client, url, {"_section": "temperament", "_champs": fields, **{k: "0.5" for k in fields},
                             "background": "curious", "reactivity": "1,5"})
    # la console s'arrête à 0,1 et 0,9 (ADR 0100) : jamais tout à fait 0 ni 1
    assert out.status_code == 400 and "doit être entre 0,1 et 0,9" in html_of(out)


def test_a_profile_prefills_the_temperament_and_saves_nothing(world):  # noqa: F811
    """Un profil n'est qu'un préréglage du tempérament : il se choisit en haut de sa page (l'ancienne page Profil y
    mène). ``?profil=`` ouvre le formulaire sur ses valeurs, son chronotype gardé, sans rien enregistrer ; la forme
    de son caractère montre la proposée et celle d'aujourd'hui, et chacun des 18 profils a sa silhouette."""
    client, live, _ = world
    bootstrap(client)
    url = f"{BASE}/temperament"

    def slider(body: str, name: str) -> str:
        return re.search(rf'<input type="range" name="{name}"[^>]*value="([0-9.]+)"', body).group(1)

    def temperament():
        return client.portal.call(lambda: live.kernel.mind.frame().get(self_c.PERSONA)).temperament

    page = client.get(url).text
    shown = html.unescape(page)
    assert "La forme de son caractère" in shown and 'class="temper-figure"' in page
    assert "Son profil" in shown and shown.count('<svg class="temper-mini"') == 18
    assert shown.count('class="temper-point"') == len(T.SLIDERS)  # tous ses curseurs, famille par famille
    assert "Quand on la blesse" in shown and T.PROFILES["tsundere"].notes["mask"] in shown  # ses choix, leurs précisions
    assert 'class="temper-before"' not in page  # rien de proposé : une seule forme
    before = temperament()
    proposed = client.get(url, params={"profil": "anxieuse"}).text
    assert float(slider(proposed, "anxiety")) == 0.9 and float(slider(proposed, "optimism")) == 0.3
    assert float(slider(proposed, "chronotype")) == before.chronotype  # son chronotype, gardé
    assert 'class="temper-before"' in proposed and "Rien n'est enregistré" in html.unescape(proposed)
    assert temperament() == before  # rien d'enregistré
    assert float(slider(client.get(url, params={"profil": "inconnu"}).text, "anxiety")) == before.anxiety
    moved = client.get(f"{BASE}/profil", follow_redirects=False)
    assert moved.status_code == 301 and moved.headers["location"].endswith("/reglages/temperament")


def test_senses_mail_feeds_transcription_and_a_device_token_shown_once(world):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    url = f"{BASE}/boites"
    client.get(url)
    account = {"_section": "courrier", "_enregistrement": "accounts", "_ancienne": "", "_cle": "perso",
               # sa voix ne s'écrit qu'avec un serveur d'envoi (sans lui, elle n'écrit pas depuis la boîte)
               "_champs": ["address", "imap_host", "user", "password", "imap_port", "smtp_host", "voice", "tone"],
               "address": "mika@exemple.fr", "imap_host": "imap.exemple.fr", "user": "mika",
               "smtp_host": "smtp.exemple.fr",
               "password": CANARY_MAIL, "imap_port": "993", "voice": "proprietaire", "tone": "sobre",
               "_retour": "/admin/courrier/comptes"}
    mail = post(client, url, account)
    assert mail.status_code == 200 and CANARY_MAIL not in mail.text
    assert "/admin/courrier/parametres" in str(mail.url)  # ancien onglet : les paramètres du courrier
    saved = client.portal.call(live.settings.of(MailSettings).email).accounts["perso"]
    assert saved.password == CANARY_MAIL and saved.voice == "proprietaire" and saved.tone == "sobre"
    # modifier sans retaper le mot de passe le garde ; un retour hors de la console est ignoré
    again = post(client, url, {**account, "_ancienne": "perso", "password": "", "tone": "chaleureux",
                               "_retour": "https://ailleurs.example/"})
    assert again.status_code == 200 and "ailleurs.example" not in str(again.url)
    saved = client.portal.call(live.settings.of(MailSettings).email).accounts["perso"]
    assert saved.password == CANARY_MAIL and saved.tone == "chaleureux"
    assert CANARY_MAIL not in html_of(client.get("/admin/courrier/comptes"))
    assert CANARY_MAIL not in html_of(client.get("/admin/fiche/compte/perso"))
    bad = post(client, url, {**account, "_cle": "Mon Compte"})
    assert bad.status_code == 400 and "Nom refusé : des minuscules, chiffres, - ou _" in html_of(bad)
    feeds = f"{BASE}/flux"
    refused = post(client, feeds, {"_section": "flux", "_champs": ["urls"], "urls": "https://a.fr/rss\nftp://b"})
    assert refused.status_code == 400 and "non http(s)" in html_of(refused)
    post(client, feeds, {"_section": "flux", "_champs": ["urls"], "urls": "https://a.fr/rss\nhttps://b.fr/atom"})
    assert client.portal.call(live.settings.of(SensesSettings).feeds) == ["https://a.fr/rss", "https://b.fr/atom"]
    post(client, f"{BASE}/transcription", {"_section": "transcription", "_champs": ["api_key"],
                                           "api_key": CANARY_STT})
    assert client.portal.call(live.settings.stt)["api_key"] == CANARY_STT
    devices = f"{BASE}/appareils"
    shown = post(client, devices, {"_section": "appareils", "_commande": "jeton"})
    token = re.search(r"montré une seule fois\) : ([A-Za-z0-9_\-]{20,})", html_of(shown)).group(1)  # montré une fois…
    assert hashlib.sha256(token.encode()).hexdigest() == client.portal.call(live.settings.sensors_digest)  # …empreinte
    assert token not in client.get(devices).text  # … et plus jamais
    # qui l'a pressé, la console l'audite : le bouton, lui, ne reçoit rien (``Command.run()``, audit du 2026-11-05, LR2)
    ops = client.portal.call(lambda: live.kernel.mind.store.latest([rt.OPERATED.name], 50))
    pressed = [json.loads(o.data) for o in ops if "console.reglages.appareils.jeton" in o.data]
    assert [(p["action"], p["by"]) for p in pressed] == [("console.reglages.appareils.jeton", "user_1")]
    assert token not in " ".join(o.data for o in ops)
    # un envoi sur la page d'une autre section est refusé
    wrong = post(client, feeds, {"_section": "transcription", "_champs": ["model"], "model": "x"})
    assert wrong.status_code == 400 and "Section inconnue" in html_of(wrong)


def test_internal_parameters_one_page_per_faculty_overrides_bounded_and_journaled(world):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    overview = html_of(client.get(f"{BASE}/comportement"))
    assert "Les facultés" in overview and "Ce que pilote chaque curseur" in overview
    assert f"{BASE}/comportement-body" in overview and "Corps et sommeil" in overview
    body_url = f"{BASE}/comportement-body"
    body = html_of(client.get(body_url))
    # un groupe à la fois (le corps en a cinq) : chaque paramètre dit sa provenance, ses bornes, son sens
    assert "shift_minutes" in body and "tempérament" in body and "Groupes" in body and "Sommeil" in body
    assert "sleep.tau_wake_h" not in body  # un autre groupe : une autre page
    assert "sleep.tau_wake_h" in html_of(client.get(f"{body_url}?groupe=sommeil"))
    # l'ancienne adresse redirige vers la page de la faculté
    moved = client.get(f"{BASE}/parametres?faculte=body", follow_redirects=False)
    assert moved.status_code == 301 and moved.headers["location"] == body_url
    nothing = post(client, body_url, {"_faculte": "body"})
    assert nothing.status_code == 200 and "Rien n'a changé" in html_of(nothing)
    refused = post(client, f"{BASE}/comportement", {"_faculte": "inconnue"})
    assert refused.status_code == 400 and "Faculté inconnue" in html_of(refused)
    over = post(client, body_url, {"_faculte": "body", "_champs": ["shift_minutes"], "shift_minutes": "45"})
    assert over.status_code == 200 and "surcharges enregistrées" in html_of(over)
    assert "revenir au tempérament" in html_of(over)
    kernel = live.kernel
    assert client.portal.call(lambda: kernel.mind.frame().env.params_of("body", kernel.mind.root)).shift_minutes == 45
    out = post(client, body_url, {"_faculte": "body", "_champs": ["shift_minutes"], "shift_minutes": "9999"})
    assert out.status_code == 400 and "doit être entre" in html_of(out)
    reset = post(client, body_url, {"_faculte": "body", "_reinitialiser_chemin": "shift_minutes"})
    assert reset.status_code == 200 and "surcharges enregistrées" in html_of(reset)
    assert client.portal.call(lambda: kernel.mind.frame().env.params_of("body", kernel.mind.root)).shift_minutes == 0


def test_every_settings_change_lands_in_the_configuration_journal_without_content(world):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    client.get(f"{BASE}/fournisseurs")
    post(client, f"{BASE}/fournisseurs", backend("claude", kind="claude", model="m", api_key=CANARY_KEY))
    post(client, f"{BASE}/transcription", {"_section": "transcription", "_champs": ["api_key"],
                                           "api_key": CANARY_STT})
    journal = html_of(client.get(f"{BASE}/journal"))
    # en mots (la section, le nom de l'opérateur) ; les clés restent au survol
    assert "Réglages · Modèles" in journal and "Réglages · Transcription" in journal and ">adrien<" in journal
    assert 'title="console.reglages.modeles"' in journal and 'title="user_1"' in journal
    ops = client.portal.call(lambda: live.kernel.mind.store.latest([rt.OPERATED.name], 50))
    raw = " ".join(o.data for o in ops)
    assert CANARY_KEY not in raw and CANARY_STT not in raw
    # canari : aucun secret dans aucune page de la console (chaque destination, chaque sous-page)
    urls: set[str] = {"/admin/"}  # l'accueil, dessiné à la main hors de la carte
    for group in NAVIGATION:
        for d in group.items:
            base = f"/admin/{d.key}"
            urls.add(base)
            first = client.get(base, follow_redirects=True)
            urls |= links(html_of(first), f"/admin/{d.key}")
    urls |= {f"{BASE}/fournisseurs?enregistrement=backends&cle=claude", f"{BASE}/comportement-identity",
             "/admin/systeme/operations"}
    # la transcription vit dans Ses sens, derrière sa roue (ADR 0206) : sa page y est relue aussi
    assert "/admin/sens/parametres-transcription" in urls and "/admin/systeme/sorties" in urls
    for u in sorted(urls):
        r = client.get(u, follow_redirects=True)
        assert r.status_code == 200, u
        for canary in (CANARY_KEY, CANARY_STT):
            assert canary not in r.text, (u, canary)
    stored = client.portal.call(live.kernel.mind.store.query_mind, "SELECT value FROM settings")
    assert all(CANARY_KEY not in row[0] and CANARY_STT not in row[0] for row in stored)  # scellés au repos


def test_a_new_provider_picks_its_model_from_the_list_before_anything_is_saved(world, monkeypatch):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    seen: list[str] = []

    async def fake_models(spec):  # le fournisseur répond avec la clé tapée : rien ne sort de la machine
        seen.append(spec.api_key)
        return [("claude-haiku-4-5", ModelLimits()), ("claude-opus-5", ModelLimits(1_000_000, 128_000))]

    monkeypatch.setattr("mika.app.settings_sections.intelligence.list_models", fake_models)
    url = f"{BASE}/fournisseurs"
    page = html_of(client.get(f"{url}?enregistrement=backends&cle=&nouveau=1"))
    assert "Charger la liste" in page
    # le modèle est obligatoire et vide : sans formnovalidate, le navigateur refuse l'envoi et rien ne se charge
    assert re.search(r'<input name="model"[^>]*required', page)
    assert re.search(r'<button[^>]*name="_charger" value="model"[^>]*formnovalidate', page)
    loaded = post(client, url, {**backend("neuf", kind="claude", model="", api_key=CANARY_KEY), "_charger": "model"})
    text = html_of(loaded)
    assert loaded.status_code == 200 and "Rien n'est encore enregistré" in text and seen == [CANARY_KEY]
    assert re.search(r'<select name="model"[^>]*>.*?<option value="claude-opus-5"', text, re.S)
    assert "claude-opus-5 — fenêtre 1 000 000, réponse 128 000" in text  # ce que la liste en dit, avant de choisir
    assert CANARY_KEY not in loaded.text  # la clé tapée ne redescend pas : elle est gardée sous un jeton
    assert client.portal.call(live.settings.llm).backends == {}  # rien d'enregistré
    token = re.search(r'name="_reserve" value="([^"]+)"', text).group(1)
    saved = post(client, url, {**backend("neuf", kind="claude", model="claude-opus-5", api_key=""),
                               "_reserve": token})
    assert saved.status_code == 200 and "« neuf » enregistré" in html_of(saved)
    spec = client.portal.call(live.settings.llm).backends["neuf"]
    assert spec.model == "claude-opus-5" and spec.api_key == CANARY_KEY
    # un jeton inconnu ne rend aucun secret ; une liste indisponible le dit, sans rien enregistrer
    none = post(client, url, {**backend("autre", kind="claude", model="m", api_key=""), "_reserve": "faux"})
    assert none.status_code == 200 and client.portal.call(live.settings.llm).backends["autre"].api_key == ""

    async def broken(spec):
        raise __import__("mika.adapters.listing", fromlist=["ListingFailed"]).ListingFailed("hôte injoignable")

    monkeypatch.setattr("mika.app.settings_sections.intelligence.list_models", broken)
    failed = post(client, url, {**backend("local", kind="ollama", model=""), "_charger": "model"})
    assert failed.status_code == 200 and "Liste indisponible" in html_of(failed)
    assert "local" not in client.portal.call(live.settings.llm).backends


def test_a_saved_or_pending_key_never_follows_the_address_of_a_model_list(world, monkeypatch):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    seen = []

    async def models(spec):
        seen.append((spec.base_url, spec.api_key))
        return [("gpt-5.4", ModelLimits())]

    monkeypatch.setattr("mika.app.settings_sections.intelligence.list_models", models)
    url = f"{BASE}/fournisseurs"
    first = backend("oa", kind="openai", model="gpt-5.4", api_key=CANARY_KEY)
    assert post(client, url, first).status_code == 200
    other = "https://tiers.invalid/v1"
    move = {**backend("oa", base_url=other), "_ancienne": "oa"}
    for action in ({"_charger": "model"}, {}):
        blocked = post(client, url, {**move, **action})
        assert blocked.status_code == 400 and "adresse a changé" in html_of(blocked)
        assert CANARY_KEY not in blocked.text
    assert client.portal.call(live.settings.llm).backends["oa"].base_url == ""
    loaded = post(client, url, {**first, "_cle": "neuf", "_charger": "model"})
    token = re.search(r'name="_reserve" value="([^"]+)"', html_of(loaded)).group(1)
    changed = backend("neuf", kind="openai", model="gpt-5.4", base_url=other, api_key="")
    assert post(client, url, {**changed, "_reserve": token, "_charger": "model"}).status_code == 400
    assert seen == [("", CANARY_KEY)]
    cleared = {**changed, "_ancienne": "oa", "_cle": "oa", "_effacer": "api_key"}
    assert post(client, url, {**cleared, "_charger": "model"}).status_code == 200
    assert seen[-1] == (other, "")
    local = {**backend("oa", kind="ollama", model="local"), "_ancienne": "oa"}
    assert post(client, url, local).status_code == 200
    assert not client.portal.call(live.settings.llm).backends["oa"].api_key


def test_a_client_initialization_error_preserves_the_active_gateway_and_settings(world, monkeypatch):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    monkeypatch.setattr(live, "fixed", False)

    def broken(*args, **kwargs):
        raise RuntimeError(CANARY_KEY)

    monkeypatch.setattr("mika.app.server.build_gateway", broken)
    new = backend("oa", kind="openai", model="gpt-5.4", api_key=CANARY_KEY)
    blocked = post(client, f"{BASE}/fournisseurs", new)
    assert blocked.status_code == 400 and "initialiser les modèles" in html_of(blocked)
    assert CANARY_KEY not in blocked.text
    assert not client.portal.call(live.settings.llm).backends
    assert client.portal.call(live.gateway.serving, "reply") == "fake"


def test_the_transcription_key_is_bound_to_its_service_too(world):  # noqa: F811
    from mika.app.settings import STT_KEY

    client, live, _ = world
    bootstrap(client)
    settings = live.settings
    client.portal.call(settings._put, STT_KEY, {"api_key_sealed": settings.box.seal(CANARY_STT), "base_url": ""})
    assert not client.portal.call(settings.transcription)
    url = f"{BASE}/transcription"
    form = {"_section": "transcription", "_champs": ["api_key", "base_url", "model"]}
    assert post(client, url, {**form, "api_key": CANARY_STT, "model": "gpt-transcribe"}).status_code == 200
    cfg = client.portal.call(settings.transcription)
    assert cfg["base_url"] == "https://api.openai.com/v1" and cfg["model"] == "gpt-transcribe"
    assert post(client, url, {**form, "base_url": "https://tiers.invalid/v1"}).status_code == 400
    assert client.portal.call(settings.transcription) == cfg


def test_saving_a_provider_reads_its_model_window_and_lowers_never_raises(world):  # noqa: F811
    """ADR 0136 : à l'enregistrement, la fenêtre du modèle est lue chez son fournisseur ; un contexte plus grand y
    est ramené et la page le dit ; au-delà pour le même modèle, refusé ; un autre modèle est relu."""
    client, live, _ = world
    bootstrap(client)
    asked: list[str] = []

    async def read(spec):
        asked.append(spec.model)
        return {"gemma3:4b": ModelLimits(8_192), "qwen3:8b": ModelLimits(40_960)}.get(spec.model, ModelLimits())

    live.read_limits = read
    url = f"{BASE}/fournisseurs"
    saved = post(client, url, backend("local", kind="ollama", model="gemma3:4b", context_tokens="24000"))
    assert saved.status_code == 200 and "contexte ramené à 8 192 jetons, la fenêtre du modèle" in html_of(saved)
    spec = client.portal.call(live.settings.llm).backends["local"]
    assert (spec.context_tokens, spec.detected_window, asked) == (8_192, 8_192, ["gemma3:4b"])
    assert "Le modèle accepte" in html_of(client.get(url))  # la carte du fournisseur
    assert "Fenêtre du modèle" in html_of(client.get(f"{url}?enregistrement=backends&cle=local"))
    again = {"_ancienne": "local"}
    refused = post(client, url, {**backend("local", kind="ollama", model="gemma3:4b", context_tokens="9000"),
                                 **again})
    assert refused.status_code == 400 and "dépasse la fenêtre de ce modèle" in html_of(refused)
    assert client.portal.call(live.settings.llm).backends["local"].context_tokens == 8_192
    other = post(client, url, {**backend("local", kind="ollama", model="qwen3:8b", context_tokens="32000"), **again})
    assert other.status_code == 200
    spec = client.portal.call(live.settings.llm).backends["local"]
    assert (spec.context_tokens, spec.detected_window) == (32_000, 40_960)  # gardé : sous la fenêtre, jamais relevé
    assert asked == ["gemma3:4b", "qwen3:8b"]


def test_phone_notifications_take_a_firebase_key_sealed_and_never_shown(world):  # noqa: F811
    """ADR 0077 : la clé du compte de service Firebase se colle telle quelle, se refuse en français si elle ne se lit
    pas, n'est jamais réaffichée ; vide, elle reste ; la page dit le projet et les téléphones notifiables."""
    client, live, _ = world
    bootstrap(client)
    url = f"{BASE}/notifications"
    instructions = html_of(client.get(url))
    assert "aucune (colle-la ici, ou pose firebase-service-account.json" in instructions
    assert "google-services.json" in instructions and "fr.qwartz.mika.debug" in instructions
    pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    key = json.dumps({"type": "service_account", "project_id": "mika-notif", "client_email": "m@mika-notif.iam",
                      "private_key": pem})
    refused = post(client, url, {"_section": "notifications", "_champs": ["service_account"],
                                 "service_account": '{"type": "authorized_user"}'})
    assert refused.status_code == 400 and "compte de service" in html_of(refused)
    saved = post(client, url, {"_section": "notifications", "_champs": ["service_account"], "service_account": key})
    assert saved.status_code == 200 and "PRIVATE KEY" not in saved.text
    assert client.portal.call(live.settings.push) == key
    page = html_of(client.get(url))
    assert "mika-notif" in page and "collée ici" in page and "PRIVATE KEY" not in page
    post(client, url, {"_section": "notifications", "_champs": ["service_account"], "service_account": ""})
    assert client.portal.call(live.settings.push) == key  # vide : inchangée


def test_her_authors_say_where_each_writes_and_a_flow_is_given_one(world):  # noqa: F811
    """Réglages › Autrices (ADR 0124) : en tête, où chacune écrit, flux par flux ; ses autrices en cartes, sous leur
    nom ; « Qui écrit où », une ligne par flux. Rien d'enregistré, chaque flux a son autrice livrée ; enregistré, le
    réglage fait foi et se lit aussitôt par le noyau ; retirer une autrice libère son flux."""
    client, live, _ = world
    bootstrap(client)
    url = f"{BASE}/autrices"
    page = html_of(client.get(url))
    assert "Où elles écrivent" in page and "Qui écrit où" in page
    assert "Mail pro" in page and "Pro Teams" in page and "teams-pro" in page
    assert 'name="flows.chat"' in page and 'name="flows.teams"' in page and 'name="flows.telephone"' in page
    assert "Aucun modèle ne sert le rôle « rendre naturel »" in page  # le monde de test n'en a pas
    assert "SMS perso" in page and live.settings.author_for("telephone").name == "SMS perso"  # d'office
    assert live.settings.author_for("teams").codes  # ses champs, remplis
    r = post(client, url, {"_section": "autrices", "_champs": ["flows"], "flows.chat": "message",
                           "flows.teams": "teams-pro"})
    assert r.status_code == 200, html_of(r)[:400]
    assert live.settings.author_for("teams").name == "Pro Teams"
    assert live.settings.author_for("chat").key == "message" and live.settings.author_for("telephone") is None
    gone = post(client, url, {"_section": "autrices", "_supprimer": "authors", "_cle": "teams-pro"})
    assert gone.status_code == 200 and live.settings.author_for("teams") is None


def test_the_table_of_what_each_slider_drives_is_built_once():
    """C7-13 : ce que pilote chaque curseur ne se lit qu'à un endroit (``inspector/pages/params.py``), que la page du
    tempérament, la vue d'ensemble des paramètres et l'onglet dessiné réutilisent."""
    root = Path(__file__).resolve().parents[2] / "src" / "mika"
    readers = sorted(path.relative_to(root).as_posix() for area in ("app", "inspector")
                     for path in (root / area).rglob("*.py")
                     for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
                     if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                     and node.func.attr == "influences")
    assert readers == ["inspector/pages/params.py"]
