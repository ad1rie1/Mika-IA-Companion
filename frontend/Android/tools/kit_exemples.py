"""Les exemples du kit pour l'app Android (ADR 0322) : chaque écran de la vitrine (`backend/examples/forge/vitrine`),
rendu par ses vraies fonctions et décodé par le vrai kit du serveur (`plugins/forge/kit.py`), sous la forme que rend
`GET /api/moi/apps/<app>/<écran>` (`app/domains/forge/api.py`), images comprises ; en écriture et en lecture seule, et
la liste des apps. Ils servent les tests JVM (`app/src/test/resources/apps/`) et le studio des apps
(`app/src/debug/assets/apps/`). À relancer quand le kit ou la vitrine changent, depuis `backend/` :

    .venv/bin/python ../frontend/Android/tools/kit_exemples.py
"""
import importlib.util
import json
import types
from pathlib import Path
from urllib.parse import urlencode

from mika.adapters.forge.manifest import read_manifest
from mika.plugins.forge import kit
from mika.plugins.forge.screens import screen_params
from mika.ports.forge import interface_spec

REPO = Path(__file__).resolve().parents[3]
ROOT = REPO / "backend" / "examples" / "forge" / "vitrine"
APP = REPO / "frontend" / "Android" / "app" / "src"
OUTS = [APP / "test" / "resources" / "apps", APP / "debug" / "assets" / "apps"]
NOW_MS = 1795865040000  # 2026-11-28 10:24 (Europe/Paris)

manifest, problems = read_manifest((ROOT / "manifest.yaml").read_text())
assert not problems, problems
iface = interface_spec(manifest["interface"])
spec = importlib.util.spec_from_file_location("vitrine_main", ROOT / "main.py")
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)
main.time = types.SimpleNamespace(time=lambda: NOW_MS / 1000)


class Api:
    user = {"key": "user_1", "name": "Adrien"}

    def __init__(self):
        self.kv = {"taches:user_1": [{"id": 1, "texte": "Pailler les fraisiers", "pour": "2026-11-29", "fait": False},
                                     {"id": 2, "texte": "Semer la mâche", "pour": "", "fait": True}]}

    def kv_get(self, key, default=None):
        return self.kv.get(key, default)


def images(page, found, app):
    mapped = {u: "/api/moi/apps/" + app + "/image?" + urlencode({"u": u, "s": "c2lnbmF0dXJl"}) for u in found}

    def walk(v):
        if isinstance(v, dict):
            return {k: (mapped.get(x, x) if k in ("src", "image") and isinstance(x, str) else walk(x)) for k, x in v.items()}
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v

    return walk(page)


cases = [("accueil", {}), ("listes", {"etat": "à arroser"}), ("chiffres", {}), ("textes", {}), ("gestes", {}),
         ("plant", {"nom": "Basilic"})]
for key, raw in cases:
    s = iface.screen(key)
    values, notes = screen_params(s, raw)
    payload = getattr(main, s.function)(Api(), values)
    for can_act in (True, False):
        got = kit.decode(payload, iface, s, can_act=can_act)
        assert got.ok, got.error
        body = {"app": "vitrine", "screen": key, "page": images(got.page, got.images, "vitrine"),
                "params": [{"key": p.key, "label": p.label, "kind": p.kind, "choices": [list(c) for c in p.choices],
                            "default": p.default, "value": values.get(p.key)} for p in s.params],
                "actions": {a.key: a.json() for a in s.actions} if can_act else {}, "notes": notes,
                "can": {"act": can_act}}
        name = f"vitrine-{key}{'' if can_act else '-lecture'}.json"
        for out in OUTS:
            out.mkdir(parents=True, exist_ok=True)
            (out / name).write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n")
        print(name, got.summary())
listing = {"items": [{"name": "vitrine", "title": manifest["title"], "description": manifest["description"],
                      "icon": iface.icon, "color": iface.color, "nav": iface.nav, "first": iface.first.key,
                      "screens": [s.json() for s in iface.screens], "mine": True, "owner": "", "project": None,
                      "can": {"act": True}, "state": "ok", "why": "", "version": 1}]}
for out in OUTS:
    (out / "vitrine-liste.json").write_text(json.dumps(listing, ensure_ascii=False, indent=1) + "\n")
