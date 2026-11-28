"""Un écran d'une app pour une personne (ADR 0322) : il se rend pour elle seule, sans ses gestes si elle ne peut que
lire ; un geste passe par l'action de la console, champs vérifiés, au nom de qui agit ; les lignes d'accès de son
projet disent qui l'ouvre et qui s'en sert ; un écran invalide est noté dans le journal de l'app, et ``forge_test``
l'essaie comme le verrait un client."""

from __future__ import annotations

import asyncio
from pathlib import Path

from mika.plugins.forge import access
from mika.plugins.forge.access import gestures_name, screen_reach, screens_name
from mika.plugins.forge.guide import SCREENS_CODE, SCREENS_MANIFEST
from mika.plugins.forge.screens import WHO_NAME, Went, fields_of, render
from mika.plugins.forge.tools import _test_screen, who_tries
from mika.ports.forge import CallResult, interface_spec
from mika.runtime.operations import dynamic_fields, perform
from mika.vocab.access import OWNER_OK
from mika.vocab.episodes import Kind
from tests.unit.test_forge_console import ADRIEN, form, install, needs_bwrap, run
from tests.unit.test_project_access import facing

MANIFEST = """\
title: Courses
interface:
  icon: cart
  color: green
  screens:
    - key: liste
      label: Liste
      actions:
        - key: ajouter
          label: Ajouter
          fields:
            - {key: nom, type: text, required: true, max_length: 20}
            - {key: pour, type: date}
        - {key: vider, label: Vider, danger: true, confirm: "Tout retirer ?"}
    - {key: article, label: Article, parent: liste, params: [{key: nom, label: Article}]}
    - {key: casse, label: Cassé}
"""
CODE = '''\
def screen_liste(api, params):
    items = api.kv_get("liste", [])
    return {"ui": 1, "subtitle": api.user["name"], "blocks": [
        {"type": "list", "items": [{"title": n, "href": {"screen": "article", "params": {"nom": n}}} for n in items]},
        {"type": "form", "action": "ajouter"}]}

def screen_article(api, params):
    return {"ui": 1, "title": params.get("nom") or "?", "blocks": []}

def screen_casse(api, params):
    return {"ui": 1, "blocks": [{"type": "form", "action": "envoyer"}]}

def action_liste_ajouter(api, data):
    api.kv_set("liste", api.kv_get("liste", []) + [data["nom"]])
    return {"ok": True, "message": data["nom"] + " par " + api.user["name"] + " (" + api.user["key"] + ")",
            "go": {"screen": "article", "params": {"nom": data["nom"]}}}

def action_liste_vider(api, data):
    api.kv_set("liste", [])
    return {"ok": True, "message": "vidé", "go": {"screen": "nulle_part"}}
'''
FIXED = {"app": "courses", "ecran": "liste", "action": "ajouter", WHO_NAME: "Adrien"}


@needs_bwrap
def test_a_gesture_from_a_screen_runs_its_action_as_the_person_and_says_where_to_go(tmp_path):
    async def scenario(kernel, forge, store):
        await install(kernel, forge, "courses", MANIFEST, CODE)
        spec = kernel.registry.actions["forge.agir"]
        out = {"champs": [f.path for f in dynamic_fields(kernel, spec, "courses", FIXED)]}
        out["ok"] = await perform(kernel, "forge.agir", form({"nom": "Lait", "pour": "2026-11-28"}, FIXED), by="user_1",
                                  subject="courses", nonce="a1")
        out["requis"] = await perform(kernel, "forge.agir", form({"nom": ""}, FIXED), by="user_1", subject="courses",
                                      nonce="a2")
        out["jour"] = await perform(kernel, "forge.agir", form({"nom": "Pain", "pour": "demain"}, FIXED), by="user_1",
                                    subject="courses", nonce="a3")
        vider = {**FIXED, "action": "vider"}
        out["sans confirmer"] = await perform(kernel, "forge.agir", form({}, vider), by="user_1", subject="courses",
                                              nonce="v1")
        out["vidé"] = await perform(kernel, "forge.agir", form({"confirmer": "on"}, vider), by="user_1",
                                    subject="courses", nonce="v2")
        out["inconnue"] = await perform(kernel, "forge.agir", form({}, {**FIXED, "action": "envoyer"}), by="user_1",
                                        subject="courses", nonce="x1")
        return out

    got = run(tmp_path, scenario)
    assert got["champs"] == ["nom", "pour"]
    ok = got["ok"]
    assert ok.ok and ok.message == "Lait par Adrien (user_1)"  # l'app sait qui agit : sa clé et son nom
    assert ok.show == (Went("article", (("nom", "Lait"),)),)
    assert got["requis"].errors == {"nom": "valeur requise"}
    assert got["jour"].errors == {"pour": "un jour AAAA-MM-JJ est attendu"}
    assert got["sans confirmer"].errors == {"confirmer": "coche pour confirmer : Tout retirer ?"}
    assert got["vidé"].ok and got["vidé"].show == ()  # un « go » vers un écran inconnu est ignoré, pas l'action
    assert not got["inconnue"].ok


@needs_bwrap
def test_a_screen_is_rendered_for_one_person_and_without_gestures_for_who_only_reads(tmp_path):
    async def scenario(kernel, forge, store):
        info = await install(kernel, forge, "courses", MANIFEST, CODE)
        await perform(kernel, "forge.agir", form({"nom": "Lait"}, FIXED), by="user_1", subject="courses", nonce="a1")
        liste, casse = info.interface.screen("liste"), info.interface.screen("casse")
        adrien, lea = {"key": "user_1", "name": "Adrien"}, {"key": "user_2", "name": "Léa"}
        return (await render(forge, "courses", info, liste, {}, user=adrien, can_act=True, secrets=False),
                await render(forge, "courses", info, liste, {}, user=lea, can_act=False, secrets=False),
                await render(forge, "courses", info, casse, {}, user=adrien, can_act=True, secrets=False),
                forge.problems("courses"))

    acting, reading, broken, problems = run(tmp_path, scenario)
    assert acting.ok and acting.page["subtitle"] == "Adrien"
    assert [b["type"] for b in acting.page["blocks"]] == ["list", "form"]
    assert acting.page["blocks"][0]["items"][0]["href"] == {"screen": "article", "params": {"nom": "Lait"}}
    assert reading.ok and reading.page["subtitle"] == "Léa"  # gardé un instant, mais pas pour une autre personne
    assert [b["type"] for b in reading.page["blocks"]] == ["list"]  # sans son formulaire
    assert not broken.ok and "ne déclare pas l'action « envoyer »" in broken.error
    assert any("screen_casse : écran invalide" in p for p in problems)  # son projet le lira, et le réparera


@needs_bwrap
def test_the_access_lines_say_who_opens_an_app_and_who_uses_it(tmp_path):
    async def scenario(kernel, forge, store):
        await install(kernel, forge, "courses", MANIFEST, CODE)
        frame = kernel.mind.frame()
        return (screen_reach(frame, kernel.ports, "courses", ADRIEN, Kind.REPLY),
                screen_reach(frame, kernel.ports, "courses", facing("user_2"), Kind.REPLY),
                screen_reach(frame, kernel.ports, "inconnue", ADRIEN, Kind.REPLY))

    owner, other, unknown = run(tmp_path, scenario)
    # une app sans projet : à sa propriétaire seule (son minimum vital, ADR 0134)
    assert owner.see and owner.act and owner.why == ""
    assert not other.see and not other.act and other.why
    assert not unknown.see
    assert (screens_name("courses"), gestures_name("courses")) == ("courses_ecrans", "courses_gestes")


@needs_bwrap
def test_asking_the_owner_opens_nothing_to_anyone_else_reading_as_acting(tmp_path, monkeypatch):
    """« Demande ton accord » (``toi``) : la personne qui se sert de son client ne peut pas le demander à elle-même —
    seul le propriétaire, dont le clic est l'accord, ouvre les écrans et s'en sert ; pas la lecture plus que les gestes
    (relecture du 2026-11-28)."""
    monkeypatch.setattr(access, "app_level", lambda *a, **k: (OWNER_OK, ""))

    async def scenario(kernel, forge, store):
        await install(kernel, forge, "courses", MANIFEST, CODE)
        frame = kernel.mind.frame()
        return (screen_reach(frame, kernel.ports, "courses", facing("user_2"), Kind.REPLY),
                screen_reach(frame, kernel.ports, "courses", facing("user_1", owner=True), Kind.REPLY))

    other, owner = run(tmp_path, scenario)
    assert not other.see and not other.act
    assert owner.see and owner.act


@needs_bwrap
def test_forge_test_tries_a_screen_as_a_client_would_see_it(tmp_path):
    async def scenario(kernel, forge, store):
        await install(kernel, forge, "courses", MANIFEST, CODE)
        user = who_tries(kernel.mind.frame())
        return (await _test_screen(forge, "courses", "screen_liste", {}, False, user),
                await _test_screen(forge, "courses", "screen_casse", {}, False, user),
                await _test_screen(forge, "courses", "screen_nulle", {}, False, user), user)

    good, bad, missing, user = run(tmp_path, scenario)
    assert good.ok and "écran valide : 1 form, 1 list ; actions : ajouter" in good.content
    assert "blocks[0].action : l'écran « casse » ne déclare pas l'action « envoyer »" in bad.content
    assert not missing.ok and "Pas d'écran déclaré pour screen_nulle" in missing.content
    assert user["key"]  # la personne dont elle s'occupe (ou un essai)


def test_a_screen_action_gives_its_fields_to_the_console_form():
    from mika.adapters.forge.manifest import read_manifest
    from mika.ports.forge import interface_spec

    action = interface_spec(read_manifest(MANIFEST)[0]["interface"]).screen("liste").action("ajouter")
    fields = fields_of(action)
    assert [(f.path, f.kind, f.required) for f in fields] == [("nom", "text", True), ("pour", "text", False)]



# ── L'exemple livré et celui du mode d'emploi (ADR 0322) ──────────────────

VITRINE = Path(__file__).resolve().parents[2] / "examples" / "forge" / "vitrine"


def every_screen(tmp_path: Path, manifest: str, code: str, app: str, actions: dict[tuple[str, str], dict],
                 params: dict[str, dict]):
    """Chaque action essayée comme un client, puis chaque écran de l'app rendu pour Adrien."""

    async def scenario(kernel, forge, store):
        info = await install(kernel, forge, app, manifest, code)
        done = {}
        for (screen, key), values in actions.items():
            sent = {k: ("on" if v else "") if isinstance(v, bool) else str(v) for k, v in values.items()}
            done[f"{screen}.{key}"] = await perform(
                kernel, "forge.agir", form(sent, {"app": app, "ecran": screen, "action": key, WHO_NAME: "Adrien"}),
                by="user_1", subject=app, nonce=f"{screen}-{key}")
        shown = {sc.key: await render(forge, app, info, sc, params.get(sc.key, {}),
                                      user={"key": "user_1", "name": "Adrien"}, can_act=True, secrets=False, cache_s=0)
                 for sc in info.interface.screens}
        return shown, done

    return run(tmp_path, scenario)


@needs_bwrap
def test_the_guide_example_installs_and_every_screen_and_action_works(tmp_path):
    shown, done = every_screen(tmp_path, SCREENS_MANIFEST, SCREENS_CODE, "liste", {
        ("liste", "ajouter"): {"nom": "Lait"}, ("liste", "cocher"): {"id": 1, "on": True},
        ("liste", "vider"): {"confirmer": True}}, {"article": {"id": "1"}})
    assert all(o.ok and o.tone == "ok" for o in done.values()), done
    assert all(s.ok for s in shown.values()), {k: s.error for k, s in shown.items()}
    assert done["liste.vider"].show == (Went("liste"),)


@needs_bwrap
def test_the_shipped_example_shows_every_block_of_the_kit(tmp_path):
    from mika.plugins.forge import kit

    manifest, code = (VITRINE / "manifest.yaml").read_text(), (VITRINE / "main.py").read_text()
    shown, done = every_screen(tmp_path, manifest, code, "vitrine", {
        ("accueil", "arroser"): {"plant": "Basilic"}, ("listes", "noter"): {"texte": "Pailler", "pour": "2026-11-29"},
        ("listes", "cocher"): {"id": 1, "on": True}, ("listes", "oublier"): {"confirmer": True},
        ("gestes", "recolter"): {"plant": "Tomates", "poids": "2.5", "jour": "2026-11-28", "belle": True, "note": ""},
    }, {"plant": {"nom": "Tomates"}})
    assert all(o.ok and o.tone == "ok" for o in done.values()), {k: o.message for k, o in done.items()}
    assert done["gestes.recolter"].show == (Went("chiffres"),)
    assert all(s.ok for s in shown.values()), {k: s.error for k, s in shown.items()}
    used = {k for s in shown.values() for k, _ in s.counts}
    assert used == set(kit.BLOCK_SHAPES), set(kit.BLOCK_SHAPES) - used


def test_a_screen_that_fails_goes_to_the_problems_its_project_reads(tmp_path):
    """Un écran qui plante ou dépasse son délai : ses problèmes récents le disent (son projet le lira et le réparera) ;
    une app seulement occupée n'a rien raté (relecture du 2026-11-28)."""
    iface = interface_spec({"icon": "list", "color": "green", "nav": "tabs",
                            "screens": [{"key": "liste", "label": "Liste", "function": "screen_liste"}]})
    noted: list[str] = []

    class Port:
        def __init__(self, result):
            self.result = result

        async def call(self, *a, **k):
            return self.result

        def note(self, app, line):
            noted.append(line)

    info = type("Info", (), {"interface": iface})()
    spec = iface.screens[0]
    for result in (CallResult(False, error="KeyError: 'x'"), CallResult(False, error="délai dépassé", killed=True),
                   CallResult(False, error="occupée", busy=True)):
        got = asyncio.run(render(Port(result), "courses", info, spec, {}, user={"key": "user_1", "name": "Adrien"},
                                 can_act=True, secrets=False))
        assert not got.ok
    assert len(noted) == 2 and noted[0].startswith("screen_liste : ") and "KeyError" in noted[0]
