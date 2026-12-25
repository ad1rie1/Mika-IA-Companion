"""L'hôte de la Forge contre son contrat : ce qu'une app forgée peut et ne
peut pas faire.

- elle ne lit ni les bases ni l'environnement du serveur, n'a pas de réseau ;
- une boucle infinie, une bombe d'expression régulière et une bombe mémoire
  sont arrêtées (tuées à leur délai, ou à leur limite) — et l'app repart à
  l'appel suivant ;
- son stockage lui est propre et borné ; son réseau est libre (ADR 0105) : tout
  Internet, jamais une adresse privée, jamais la machine elle-même (ses adresses
  propres, le port où Mika écoute) ;
- une écriture refusée ne change rien ; une version se remplace, se
  restaure ; sans bubblewrap, rien ne tourne ;
- sa base (ADR 0101) : l'app y range ses lignes par l'hôte, n'atteint aucune
  autre base, la garde d'une version à l'autre ; vider la vide, effacer
  l'exporte dans la corbeille, et une app recréée repart de rien. Sous
  ``--mariadb``, ses bases vivent sur le serveur, chacune sous son utilisateur.
"""

from __future__ import annotations

import asyncio
import ipaddress
import os
import shutil
import socket
import time
from pathlib import Path

import httpx
import pytest

from mika.adapters import addresses, cage
from mika.adapters import forge as forge_adapter
from mika.adapters.forge import ForgeBases, ForgeHost, lint
from mika.adapters.forge import http as forge_http
from mika.ports.forge import ForgeRefused
from tests.fixtures import backend

needs_bwrap = pytest.mark.skipif(shutil.which("bwrap") is None, reason="bubblewrap absent")
MANIFEST = "title: Essai\nschedule: manual\nallowed_domains: [api.exemple.fr]\nconfig: {seuil: 3}\n"
WITH_CONTEXT = MANIFEST + "context: true\n"


_RUNNER: list[asyncio.Runner] = []


@pytest.fixture(scope="module", autouse=True)
def _one_loop():
    """Une seule boucle pour tout le fichier, comme le serveur : la cage d'une app (``bwrap --die-with-parent``) meurt
    avec le **fil** qui l'a lancée. Une boucle par appel fermait ses fils entre deux appels, et l'app mourait parfois
    juste après qu'on l'avait vue vivante."""
    with asyncio.Runner() as runner:
        _RUNNER.append(runner)
        yield
        _RUNNER.clear()


def go(coro):
    return _RUNNER[0].run(coro)


def host(tmp_path, **kw):
    if backend.active() and "bases" not in kw:  # la voie MariaDB : ses bases sur le serveur, sous le préfixe du test
        kw["bases"] = ForgeBases(tmp_path / "forge", server=backend.url(), prefix=os.environ["MIKA_DATABASE_PREFIX"],
                                 logs=backend.target(tmp_path, "views"))
    return ForgeHost(tmp_path / "forge", **kw)


def write(h, code, manifest=MANIFEST, app="essai"):
    return go(h.write(app, manifest, code))


@needs_bwrap
def test_an_app_sees_neither_the_databases_nor_the_environment_nor_the_network(tmp_path, monkeypatch):
    monkeypatch.setenv("MIKA_SECRET_KEY", "CANARI-cle")
    secret = tmp_path / "mind.db"
    secret.write_text("CANARI-base")
    h = host(tmp_path)
    # une oreille sur la boucle locale de l'hôte : l'app a la sienne, vide (audit du 2026-10-26)
    ear = socket.socket()
    ear.bind(("127.0.0.1", 0))
    ear.listen(1)
    port = ear.getsockname()[1]
    write(h, f'''
import os
def view(api):
    out = {{"env": sorted(os.environ.items())}}
    try:
        out["db"] = open({str(secret)!r}).read()
    except OSError as exc:
        out["db"] = type(exc).__name__
    try:
        out["home"] = os.listdir({os.path.expanduser("~")!r})
    except OSError as exc:
        out["home"] = type(exc).__name__
    try:
        import urllib.request
        urllib.request.urlopen("http://127.0.0.1:{port}", timeout=2)
        out["net"] = "ouvert"
    except Exception as exc:
        out["net"] = type(exc).__name__
    return out
''')
    try:
        r = go(h.call("essai", "view"))
    finally:
        ear.close()
    assert r.ok, r.error
    assert "CANARI" not in str(r.value["env"]) and r.value["db"] in ("FileNotFoundError", "PermissionError")
    assert r.value["home"] in ("FileNotFoundError", "PermissionError") and r.value["net"] != "ouvert"
    h.shutdown()


@needs_bwrap
@pytest.mark.parametrize("bomb", [
    "while True:\n        pass",
    "import re\n    re.match(r'(a+)+$', 'a' * 40 + 'b')",  # un appel C : seul un processus tué l'interrompt
])
def test_a_runaway_call_is_killed_at_its_deadline_and_the_app_restarts(tmp_path, bomb):
    h = host(tmp_path)
    write(h, f"def tick(api):\n    {bomb}\n\ndef view(api):\n    return 'vivante'\n")
    async def both():  # dans la même boucle, comme en service (le processus ne meurt pas par hasard entre deux)
        return await h.call("essai", "tick", timeout_s=1.0), await h.call("essai", "view", timeout_s=3.0)

    r, again = go(both())
    assert not r.ok and r.killed and 900 <= r.duration_ms < 5000
    assert again.ok and again.value == "vivante"  # un processus neuf
    h.shutdown()


@needs_bwrap
def test_a_memory_bomb_hits_its_limit_not_the_server(tmp_path):
    h = host(tmp_path)
    write(h, "def tick(api):\n    x = []\n    while True:\n        x.append(' ' * 10_000_000)\n\n"
             "def view(api):\n    return 'vivante'\n")
    r = go(h.call("essai", "tick", timeout_s=10.0))
    assert not r.ok and ("MemoryError" in r.error or r.killed)
    assert go(h.call("essai", "view")).ok
    h.shutdown()


@needs_bwrap
def test_storage_config_logs_signals_and_http_go_through_the_host(tmp_path):
    fetched = []

    def http(url):
        fetched.append(url)
        return '{"prix": 12}'

    h = host(tmp_path, http_get=http, public=lambda host_: host_ == "api.exemple.fr")
    write(h, '''
def tick(api):
    n = api.kv_get("n", 0) + 1
    api.kv_set("n", n)
    print("tour", n)
    api.signal("le café a baissé", pertinence=0.6, emotion="happy")
    api.emit("prix", {"n": n})
    return {"n": n, "seuil": api.config("seuil"), "prix": api.http_get("https://api.exemple.fr/prix")}

def context(api):
    return "le café coûte " + str(api.kv_get("n"))
''', manifest=WITH_CONTEXT)
    first = go(h.call("essai", "tick"))
    second = go(h.call("essai", "tick"))
    assert first.ok and second.ok and second.value["n"] == 2 and second.value["seuil"] == 3
    assert second.signals == (("le café a baissé", 0.6, "happy", ""),) and second.emits == (("prix", '{"n": 2}'),)
    assert "tour 2" in second.logs and h.logs("essai")[-1] == "tour 2"
    assert fetched == ["https://api.exemple.fr/prix"] * 2
    write(h, 'def tick(api):\n    return api.http_get("http://169.254.169.254/latest")\n')
    blocked = go(h.call("essai", "tick"))
    assert not blocked.ok and "privée" in blocked.error  # libre sur Internet (ADR 0105), jamais chez elle
    # un domaine déclaré qui pointe vers une adresse privée : refusé quand même
    write(h, 'def tick(api):\n    return api.http_get("https://interne.exemple.fr/admin")\n',
          manifest="title: Essai\nallowed_domains: [interne.exemple.fr]\n")
    private = go(h.call("essai", "tick"))
    assert not private.ok and "privée" in private.error and "https://interne.exemple.fr/admin" not in fetched
    h.shutdown()


NOTES = """
def tick(api):
    api.execute("CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, txt VARCHAR(200))")
    n = api.query("SELECT COUNT(*) AS n FROM notes")[0]["n"]
    api.execute("INSERT INTO notes (id, txt) VALUES (:id, :txt)", {"id": n + 1, "txt": "note " + str(n + 1)})
    api.kv_set("dernier", n + 1)
    return api.query("SELECT txt FROM notes ORDER BY id")

def view(api):
    out = {}
    for key, fn, sql in (("attache", api.execute, "ATTACH 'ailleurs.db' AS a"),
                         ("lecture", api.query, "DELETE FROM notes"),
                         ("absente", api.query, "SELECT * FROM absente")):
        try:
            fn(sql)
            out[key] = "passé"
        except RuntimeError as exc:
            out[key] = str(exc)
    return out
"""


@needs_bwrap
def test_an_app_keeps_its_rows_in_its_own_base_across_versions(tmp_path):
    h = host(tmp_path)
    write(h, NOTES)
    assert go(h.call("essai", "tick")).value == [{"txt": "note 1"}]
    second = go(h.call("essai", "tick"))
    assert second.ok and second.value == [{"txt": "note 1"}, {"txt": "note 2"}]
    refused = go(h.call("essai", "view")).value
    assert "écriture" in refused["attache"] and "lecture" in refused["lecture"] and refused["absente"] != "passé"
    # Mika (ses outils) et la console voient la même base
    assert {t["name"]: t["rows"] for t in go(h.db_schema("essai"))["tables"]} == {"_kv": 1, "notes": 2}
    assert go(h.db_query("essai", "SELECT txt FROM notes WHERE id = :id", {"id": 2})) == [{"txt": "note 2"}]
    assert go(h.db_execute("essai", "DELETE FROM notes WHERE id = :id", {"id": 1}))["rows"] == 1
    # une nouvelle version puis le retour à la précédente : le code change, la base reste
    write(h, NOTES + "\n# v2\n")
    go(h.rollback("essai"))
    assert go(h.db_query("essai", "SELECT COUNT(*) AS n FROM notes")) == [{"n": 1}]
    assert go(h.reset_storage("essai")) == 2  # une note, une clé
    assert [t["name"] for t in go(h.db_schema("essai"))["tables"]] == ["_kv"]
    h.shutdown()


@needs_bwrap
def test_an_app_reaches_no_other_base(tmp_path):
    h = host(tmp_path)
    write(h, "def tick(api):\n    api.execute(\"CREATE TABLE secret (txt VARCHAR(20))\")\n"
             "    api.execute(\"INSERT INTO secret VALUES ('CANARI')\")\n    return 1\n", app="coffre")
    assert go(h.call("coffre", "tick")).ok
    target = f"`{h.bases.name('coffre')}`.secret" if h.bases.server else "secret"
    write(h, "def tick(api):\n    try:\n        return api.query(\"SELECT * FROM " + target + "\")\n"
             "    except RuntimeError as exc:\n        return 'refusé : ' + str(exc)\n", app="curieuse")
    r = go(h.call("curieuse", "tick"))
    assert r.ok and str(r.value).startswith("refusé") and "CANARI" not in str(r.value)
    h.shutdown()


def test_erasing_an_app_exports_its_base_and_a_new_one_starts_empty(tmp_path):
    h = host(tmp_path, bwrap="")
    write(h, "def view(api):\n    return 1\n")
    go(h.db_execute("essai", "CREATE TABLE notes (txt VARCHAR(20))"))
    go(h.db_execute("essai", "INSERT INTO notes VALUES ('gardée')"))
    trash = Path(go(h.erase("essai")))
    exported = trash / ("base.json" if h.bases.server else "base.db")
    assert exported.exists() and "gardée".encode() in exported.read_bytes()
    write(h, "def view(api):\n    return 1\n")
    assert [t["name"] for t in go(h.db_schema("essai"))["tables"]] == ["_kv"]
    with pytest.raises(ForgeRefused, match="n'existe pas"):
        go(h.db_query("inconnue", "SELECT 1"))
    with pytest.raises(ForgeRefused, match="lecture"):
        go(h.db_query("essai", "DROP TABLE _kv"))
    h.shutdown()


def test_a_refused_write_changes_nothing_and_versions_can_be_restored(tmp_path):
    h = host(tmp_path, bwrap="")
    assert write(h, "def view(api):\n    return 1\n")[0] == 1
    with pytest.raises(ForgeRefused, match="syntaxe"):
        write(h, "def view(api) return 2\n")
    with pytest.raises(ForgeRefused, match="import subprocess"):
        write(h, "import subprocess\ndef view(api):\n    return 2\n")
    with pytest.raises(ForgeRefused, match="context"):
        write(h, "def view(api):\n    return 2\n", manifest="title: x\ncontext: true\n")
    assert h.source("essai")[1] == "def view(api):\n    return 1\n" and h.info("essai").version == 1
    assert write(h, "def view(api):\n    return 2\n")[0] == 2
    assert go(h.rollback("essai")) == 3 and "return 1" in h.source("essai")[1]
    go(h.erase("essai"))
    assert h.info("essai") is None and any((tmp_path / "forge" / "_corbeille").iterdir())


def test_without_bubblewrap_no_app_runs(tmp_path):
    h = host(tmp_path, bwrap="")
    write(h, "def view(api):\n    return 1\n")
    r = go(h.call("essai", "view"))
    assert not r.ok and "bubblewrap" in r.error


def test_the_lint_explains_in_french():
    problems, functions = lint("import socket\ndef nothing():\n    pass\n")
    assert any("import socket" in p for p in problems) and any("aucune fonction attendue" in p for p in problems)
    assert functions == {"nothing"}


# ── Manifeste v2 : vues, actions, réglages typés ──────────────────────────

V2 = """\
title: Météo
config:
  - {key: ville, type: str, label: Ville, group: Lieu, default: Paris}
  - {key: cle_api, type: secret, label: Clé d'API}
  - {key: n, type: int, min: 1, max: 20, default: 5}
  - {key: villes, type: lines, default: [Paris, Lyon]}
  - {key: unite, type: select, choices: [celsius, {value: fahrenheit, label: Fahrenheit}], default: celsius}
views:
  - key: jour
    label: Aujourd'hui
    params: [{key: ville, label: Ville, kind: search}, {key: n, kind: int, default: 3}]
    actions:
      - {key: rafraichir, label: Rafraîchir, fields: [{key: ville, type: text, required: true, max_length: 40}]}
"""
V2_CODE = '''\
def view_jour(api, params):
    return {"version": 2, "blocks": [{"type": "note", "text": "il fait beau à " + (params.get("ville") or "?")}]}

def action_jour_rafraichir(api, data):
    return {"ok": True, "message": "rafraîchi : " + data["ville"]}

def view_cachee(api, params):
    return {"version": 2, "blocks": []}

def action_jour_secret(api, data):
    return {"ok": True, "message": "jamais"}

def tool_cache(api, args):
    return "jamais"
'''


def refused(h, manifest, code=V2_CODE, app="meteo") -> str:
    with pytest.raises(ForgeRefused) as info:
        write(h, code, manifest=manifest, app=app)
    return str(info.value)


def test_a_v2_manifest_declares_typed_settings_views_and_actions(tmp_path):
    h = host(tmp_path, bwrap="")
    write(h, V2_CODE, manifest=V2, app="meteo")
    info = h.info("meteo")
    assert info.error == ""
    fields = {f.path: f for f in info.config_fields}
    assert [f.kind for f in info.config_fields] == ["text", "secret", "int", "lines", "select"]
    assert fields["ville"].group == "Lieu" and fields["ville"].default == "Paris"
    assert fields["cle_api"].secret and fields["cle_api"].default is None
    assert (fields["n"].lo, fields["n"].hi, fields["n"].default) == (1.0, 20.0, 5)
    assert fields["villes"].default == ["Paris", "Lyon"]
    assert fields["unite"].choices == (("celsius", "celsius"), ("fahrenheit", "Fahrenheit"))
    assert dict(info.config) == {"ville": "Paris", "n": 5, "unite": "celsius"}  # la forme simple : ni secret, ni liste
    [view] = info.views
    assert (view.key, view.label, view.function) == ("jour", "Aujourd'hui", "view_jour")
    assert [(p.key, p.kind, p.default) for p in view.params] == [("ville", "search", ""), ("n", "int", "3")]
    [action] = view.actions
    assert action.function == "action_jour_rafraichir" and action.fields[0].required
    assert action.rules[0].max_length == 40
    # seules les fonctions déclarées (et les fixes présentes) s'appellent
    assert set(info.callable) == {"view_jour", "action_jour_rafraichir"}


@pytest.mark.parametrize(("manifest", "expected"), [
    (V2.replace("type: int, min: 1", "type: entier, min: 1"),
     "config[2] (« n ») : type inconnu « entier » (au choix : str, text, int, float, bool, secret, select, lines)"),
    (V2.replace("label: Clé d'API}", "label: Clé d'API, default: sk-123}"),
     "config[1] (« cle_api ») : un secret n'a jamais de valeur par défaut"),
    (V2.replace("default: 5}", "default: 50}"), "config[2] (« n ») : « default » est hors de [min, max]"),
    (V2.replace("choices: [celsius, {value: fahrenheit, label: Fahrenheit}], ", ""),
     "config[4] (« unite ») : « choices » est requis"),
    (V2.replace("{key: n, kind: int, default: 3}", "{key: page, kind: int}"),
     "views[0] (« jour »).params[1] (« page ») : « page » est réservé à la console"),
    (V2.replace("type: text, required: true", "type: couleur, required: true"),
     "views[0] (« jour »).actions[0] (« rafraichir »).fields[0] (« ville ») : type inconnu « couleur »"),
    (V2.replace("{key: ville, type: text, required: true", "{key: app, type: text, required: true"),
     "« app » est réservé au formulaire"),
    (V2.replace("label: Aujourd'hui", "label: Aujourd'hui\n    couleur: bleue"),
     "views[0] (« jour ») : option(s) inconnue(s) : couleur"),
])
def test_an_invalid_v2_manifest_is_refused_in_french_naming_the_field(tmp_path, manifest, expected):
    assert expected in refused(host(tmp_path, bwrap=""), manifest)


def test_each_declared_view_and_action_needs_its_function_with_its_signature(tmp_path):
    h = host(tmp_path, bwrap="")
    missing = refused(h, V2, V2_CODE.replace("def view_jour(api, params):", "def vue_du_jour(api, params):"))
    assert "la vue « jour » est déclarée sans fonction view_jour(api, params)" in missing
    arity = refused(h, V2, V2_CODE.replace("def action_jour_rafraichir(api, data):", "def action_jour_rafraichir(api):"))
    assert "action_jour_rafraichir doit accepter 2 arguments : action_jour_rafraichir(api, data)" in arity
    twins = V2.replace("    actions:\n", "    actions:\n      - {key: b_c}\n") \
        .replace("  - key: jour", "  - key: a\n    actions: [{key: b_c}]\n  - key: a_b\n    actions: [{key: c}]\n"
                 "  - key: jour")
    assert "donneraient la même fonction action_a_b_c" in refused(h, twins)
    assert h.info("meteo") is None  # rien n'a été écrit


def test_an_old_manifest_still_loads(tmp_path):
    h = host(tmp_path, bwrap="")
    write(h, "def view(api):\n    return [api.config('seuil')]\n\ndef tick(api):\n    return 1\n",
          manifest="title: Ancienne\nconfig: {seuil: 3, actif: false, ratio: 0.5, nom: Mika}\n", app="ancienne")
    info = h.info("ancienne")
    assert info.error == "" and dict(info.config) == {"seuil": 3, "actif": False, "ratio": 0.5, "nom": "Mika"}
    assert [(f.path, f.kind, f.default) for f in info.config_fields] == [
        ("seuil", "int", 3), ("actif", "bool", False), ("ratio", "float", 0.5), ("nom", "text", "Mika")]
    [view] = info.views  # une view(api) seule devient la vue « principale »
    assert (view.key, view.function, view.label) == ("principale", "view", "Ancienne")
    assert set(info.callable) == {"view", "tick"}


def test_secret_settings_never_appear_in_the_app_info(tmp_path):
    h = host(tmp_path, bwrap="", config=lambda app: {"cle_api": "sk-TRES-SECRET"})
    write(h, V2_CODE, manifest=V2, app="meteo")
    assert "sk-TRES-SECRET" not in repr(h.info("meteo")) and "sk-TRES-SECRET" not in repr(h.apps())


@needs_bwrap
def test_only_declared_functions_can_be_called(tmp_path):
    h = host(tmp_path)
    write(h, V2_CODE, manifest=V2, app="meteo")
    ok = go(h.call("meteo", "view_jour", {"ville": "Lyon", "page": 1}))
    assert ok.ok and ok.value["blocks"][0]["text"] == "il fait beau à Lyon"
    act = go(h.call("meteo", "action_jour_rafraichir", {"ville": "Lyon"}))
    assert act.ok and act.value == {"ok": True, "message": "rafraîchi : Lyon"}
    for undeclared in ("view_cachee", "action_jour_secret", "tool_cache", "tick", "__import__"):
        r = go(h.call("meteo", undeclared))
        assert not r.ok and "n'est pas une fonction déclarée" in r.error, undeclared
    h.shutdown()


FRAGILE = """\
title: Fragile
views:
  - {key: lente, label: Lente}
  - {key: grosse, label: Grosse}
  - {key: invalide, label: Invalide}
  - {key: vivante, label: Vivante}
"""
FRAGILE_CODE = '''\
def view_lente(api, params):
    while True:
        pass

def view_grosse(api, params):
    return {"version": 2, "blocks": [{"type": "prose", "text": "x" * 9000}] * 40}

def view_invalide(api, params):
    return {"version": 2, "blocks": [{"type": "table", "columns": ["a"], "rows": [["x", "y"]]}]}

def view_vivante(api, params):
    return {"version": 2, "blocks": [{"type": "note", "text": "vivante"}]}
'''


@pytest.mark.slow
@needs_bwrap
def test_a_slow_huge_or_invalid_view_becomes_a_note_and_the_app_lives_on(tmp_path):
    from mika.kernel.inspect import Note
    from mika.plugins.forge.views import render, view_params

    h = host(tmp_path)
    write(h, FRAGILE_CODE, manifest=FRAGILE, app="fragile")
    info = h.info("fragile")

    async def show(key):
        spec = next(v for v in info.views if v.key == key)
        return await render(h, "fragile", info, spec, view_params(spec, {})[0], cache_s=0)

    async def all_of_them():
        return {k: await show(k) for k in ("lente", "grosse", "invalide", "vivante")}

    got = go(all_of_them())
    [slow], [huge], [bad], [alive] = got["lente"], got["grosse"], got["invalide"], got["vivante"]
    assert isinstance(slow, Note) and "plus de 3 s" in slow.text and "Rien n'est compté" in slow.text
    assert isinstance(huge, Note) and "trop de données" in huge.text and "256 Ko" in huge.text
    assert bad.title == "Vue invalide" and "blocks[0].rows[0] : 2 cellules pour 1 colonnes" in bad.text
    assert alive == Note("vivante")  # l'app repart après avoir été tuée
    h.shutdown()


# ── http_get : une seule résolution, Internet seulement, une durée totale (PRJ-16) ──


@pytest.mark.parametrize("address, public", [
    ("93.184.216.34", True), ("2606:2800:220:1:248:1893:25c8:1946", True),
    ("127.0.0.1", False), ("10.1.2.3", False), ("192.168.1.1", False), ("169.254.169.254", False),
    ("100.64.0.1", False),  # l'espace partagé d'un opérateur (CGNAT) : pas Internet
    ("::1", False), ("fd00::1", False), ("fe80::1", False),
    ("::ffff:10.0.0.1", False),  # une adresse privée déguisée en IPv6
    ("64:ff9b::a00:1", False), ("64:ff9b::7f00:1", False),  # …derrière le préfixe NAT64 (10.0.0.1, 127.0.0.1)
    ("64:ff9b::5db8:d822", True),  # une adresse publique derrière NAT64, elle, l'est
    ("2002:a00:1::", False),  # 6to4 vers 10.0.0.1
    ("224.0.0.1", False), ("0.0.0.0", False),
])
def test_only_an_internet_address_is_public(address, public):
    assert addresses.is_global(ipaddress.ip_address(address)) is public


def test_the_machine_itself_and_her_own_port_are_refused_even_when_public(monkeypatch):
    """Un serveur à adresse publique (un VPS, une box en pont) : une app ne joint ni Mika, ni MariaDB, ni SSH par
    l'adresse de l'hôte — ses adresses, v4 et v6, relues au plus toutes les cinq minutes —, ni le port où Mika
    écoute, même sous une adresse qui n'est pas la sienne (une box qui relaie ce port vers elle)."""
    ip = ipaddress.ip_address
    public = ip("93.184.216.34")
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (str(public), 443))])
    assert addresses.resolve_public("moi.exemple.fr", local=set(), server_ports=set()) == [public]
    with pytest.raises(ValueError, match="cette machine"):
        addresses.resolve_public("moi.exemple.fr", local={public, ip("::1")}, server_ports=set())
    with pytest.raises(ValueError, match="port"):
        addresses.resolve_public("moi.exemple.fr", 8001, local=set(), server_ports={8001})
    # les adresses de la machine : relues au plus toutes les ``LOCAL_REFRESH_S`` secondes
    clock, reads = {"t": 0.0}, []
    local = addresses.LocalAddresses(lambda: reads.append(1) or [public], ttl_s=300.0,
                                     monotonic=lambda: clock["t"])
    assert local.get() == local.get() == frozenset({public}) and len(reads) == 1
    clock["t"] = 299.0
    assert local.get() and len(reads) == 1
    clock["t"] = 300.0
    assert local.get() and len(reads) == 2
    # …telles que ``ip -o addr show`` les dit, v4 et v6 (pasta, lui, ne retient que les v4)
    listing = ("1: lo    inet 127.0.0.1/8 scope host lo\\       valid_lft forever preferred_lft forever\n"
               "1: lo    inet6 ::1/128 scope host noprefixroute \\       valid_lft forever\n"
               "2: eth0    inet 203.0.113.7/24 brd 203.0.113.255 scope global dynamic eth0\n"
               "2: eth0    inet6 2001:db8::7/64 scope global\n2: eth0    inet6 fe80::1/64 scope link\n"
               "3: tun0    inet6 pas-une-adresse/64\n")
    assert cage.parse_addresses(listing) == [ip("127.0.0.1"), ip("::1"), ip("203.0.113.7"), ip("2001:db8::7"),
                                             ip("fe80::1")]
    assert addresses.SERVER_PORTS == set() or 8001 in addresses.SERVER_PORTS  # posé par ``serve`` seul


def test_addresses_already_resolved_are_judged_by_the_same_rule_and_say_why(monkeypatch):
    """Les flux résolvent eux-mêmes : ``refusal`` dit laquelle des trois refuse ce qu'ils ont obtenu, par la règle de
    la Forge (sans l'adresse, un flux la redit) ; ``check_public`` lève alors une ``ValueError`` simple, aux mots de
    la Forge ; ``resolve_public`` refuse le port de Mika avant même de résoudre."""
    ip = ipaddress.ip_address
    public = ip("93.184.216.34")
    assert addresses.refusal([public], 443, local=set(), server_ports=set()) is None
    addresses.check_public("journal.example", [public], 443, local=set(), server_ports=set())
    for ips, port, mine, ports, reason, said in [
        ([public], 8001, set(), {8001}, addresses.PORT, "le port 8001 est celui du serveur lui-même : refusé"),
        ([public, ip("64:ff9b::7f00:1")], 443, set(), set(), addresses.PRIVATE,  # une seule parmi les réponses suffit
         "« journal.example » est une adresse privée : refusée"),
        ([], 443, set(), set(), addresses.PRIVATE, "« journal.example » est une adresse privée : refusée"),
        ([public], 443, {public}, set(), addresses.MACHINE, "« journal.example » est cette machine : refusée"),
    ]:
        assert addresses.refusal(ips, port, local=mine, server_ports=ports) == reason
        with pytest.raises(ValueError) as refused:
            addresses.check_public("journal.example", ips, port, local=mine, server_ports=ports)
        assert type(refused.value) is ValueError and str(refused.value) == said
    asked = []
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: asked.append(a) or [])
    with pytest.raises(ValueError, match="port 8001 est celui du serveur"):
        addresses.resolve_public("moi.exemple.fr", 8001, local=set(), server_ports={8001})
    assert asked == []  # le port refusé ne coûte pas de résolution


def test_a_refused_request_is_logged_as_the_forge_always_said_it(tmp_path, monkeypatch):
    """Une requête d'une app que la règle refuse s'inscrit dans ``call.failed`` — que l'essai montre et que le
    journal de l'app garde (ADR 0161) — comme avant que la règle quitte la Forge : « → ValueError: … », quel que
    soit le refus (une adresse privée, la machine, le port de Mika)."""
    public = "93.184.216.34"
    answer = {"ip": "10.0.0.5"}
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (answer["ip"], 80))])
    h = host(tmp_path)
    ip = ipaddress.ip_address

    def failed(url):
        call = forge_adapter._Call()
        with pytest.raises(ValueError):
            h._http("essai", "get", url, call)
        return call.failed

    monkeypatch.setattr(addresses, "SERVER_PORTS", set())
    monkeypatch.setattr(addresses, "LOCAL", addresses.LocalAddresses(lambda: [ip(public)]))
    assert failed("http://prive.exemple.fr/prix?cle=secret") == [
        "GET http://prive.exemple.fr/prix?… → ValueError: « prive.exemple.fr » est une adresse privée : refusée"]
    answer["ip"] = public
    assert failed("http://moi.exemple.fr/") == [
        "GET http://moi.exemple.fr/ → ValueError: « moi.exemple.fr » est cette machine : refusée"]
    monkeypatch.setattr(addresses, "SERVER_PORTS", {8001})
    assert failed("http://ailleurs.exemple.fr:8001/") == [
        "GET http://ailleurs.exemple.fr:8001/ → ValueError: le port 8001 est celui du serveur lui-même : refusé"]
    h.shutdown()


def test_the_cage_forbids_nested_user_namespaces_and_her_folder_is_hers_alone(tmp_path):
    h = ForgeHost(tmp_path / "forge", bwrap="/usr/bin/bwrap")
    assert (tmp_path / "forge").stat().st_mode & 0o777 == 0o700  # ses apps et leurs bases : à elle seule
    args = h._command("essai")
    assert "--disable-userns" in args and args.index("--disable-userns") > args.index("--unshare-all")


class _Answer:
    status_code = 200

    def __init__(self, chunks):
        self.chunks = chunks

    def iter_bytes(self):
        yield from self.chunks

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_http_get_resolves_once_and_connects_to_the_address_it_checked(monkeypatch):
    """Le DNS qui répond une adresse publique au contrôle puis la machine elle-même à la connexion (le
    « rebinding ») ne joint rien : on se connecte à l'adresse vérifiée, le nom ne sert qu'à l'en-tête et au
    certificat."""
    answers = iter([[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
                    [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]])
    resolved, seen = [], {}

    def getaddrinfo(host, port, *args, **kwargs):
        resolved.append(host)
        return next(answers)

    class Client:
        def __init__(self, **kw):
            seen["client"] = kw

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def stream(self, method, url, headers=None, extensions=None):
            seen.update(url=url, headers=headers, extensions=extensions)
            return _Answer([b"ok"])

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(httpx, "Client", Client)
    assert forge_http.real_http_get("https://api.exemple.fr/prix?j=1") == "ok"
    assert resolved == ["api.exemple.fr"]  # une seule résolution
    assert seen["url"] == "https://93.184.216.34:443/prix?j=1"
    assert seen["headers"]["Host"] == "api.exemple.fr" and seen["extensions"] == {"sni_hostname": "api.exemple.fr"}
    assert seen["client"]["follow_redirects"] is False and seen["client"]["trust_env"] is False
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
                                         (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 443))])
    with pytest.raises(ValueError, match="privée"):  # une seule adresse privée parmi les réponses suffit
        forge_http.real_http_get("https://melange.exemple.fr/")


def test_http_get_stops_at_the_call_deadline_not_per_read(monkeypatch):
    """Une réponse qui goutte (un octet de temps en temps, sans jamais dépasser le délai d'une lecture) s'arrête au
    délai de l'appel."""
    clock = iter(range(0, 10_000))
    monkeypatch.setattr(time, "monotonic", lambda: float(next(clock)))
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))])

    class Client:
        def __init__(self, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def stream(self, method, url, headers=None, extensions=None):
            return _Answer([b"x"] * 1000)

    monkeypatch.setattr(httpx, "Client", Client)
    with pytest.raises(TimeoutError, match="délai"):
        forge_http.real_http_get("https://lent.exemple.fr/", deadline=20.0)


def test_going_back_goes_further_back_and_never_returns_to_what_was_left(tmp_path):
    """Revenir deux fois redonnait la version qu'on venait de quitter (ADR 0398)."""
    h = host(tmp_path, bwrap="")
    for n in (1, 2, 3):
        write(h, f"def view(api):\n    return {n}\n")
    seen = []
    for _ in range(2):
        go(h.rollback("essai"))
        seen.append(h.source("essai")[1].split("return ")[1].strip())
    assert seen == ["2", "1"] and h.info("essai").version == 5
    with pytest.raises(ForgeRefused, match="aucune version"):
        go(h.rollback("essai"))
    assert go(h.rollback("essai", 3)) == 6 and "return 3" in h.source("essai")[1]  # la version qu'on nomme
    go(h.rollback("essai"))
    assert "return 2" in h.source("essai")[1]  # et on repart de là
    with pytest.raises(ForgeRefused, match="gardée"):
        go(h.rollback("essai", 40))
    h.shutdown()


@needs_bwrap
def test_writing_waits_for_the_call_in_progress(tmp_path):
    """Une version écrite pendant un battement le tuait, et l'échec comptait contre l'app (ADR 0398)."""
    h = host(tmp_path)
    write(h, "import time\ndef tick(api):\n    api.log('parti')\n    time.sleep(1.5)\n    return 'fini'\n")
    assert go(h.call("essai", "tick", timeout_s=20)).ok  # chaud : le délai qui suit est celui de l'appel

    async def both():
        running = asyncio.create_task(h.call("essai", "tick", timeout_s=20))
        await asyncio.sleep(0.4)
        waiting = asyncio.create_task(h.write("essai", MANIFEST, "def tick(api):\n    return 'neuf'\n"))
        await asyncio.sleep(0.2)
        behind = asyncio.create_task(h.call("essai", "tick", timeout_s=20))
        return await running, await waiting, await behind

    running, (version, _), behind = go(both())
    assert running.ok and running.value == "fini" and version == 2
    assert behind.busy or behind.value == "neuf"  # derrière l'écriture : à refaire, jamais un échec
    assert go(h.call("essai", "tick", timeout_s=20)).value == "neuf"
    h.shutdown()


@needs_bwrap
def test_the_cage_of_an_app_is_bounded_in_processes_and_in_memory_files(tmp_path):
    h = host(tmp_path, limits=forge_adapter.Limits(processes=12, tmp_bytes=2 * 1024 * 1024))
    write(h, "import time\nfrom concurrent.futures import ThreadPoolExecutor\n"
             "def tick(api):\n    n, pool = 0, ThreadPoolExecutor(60)\n    try:\n        for _ in range(60):\n"
             "            pool.submit(time.sleep, 1)\n            n += 1\n"
             "    except RuntimeError:\n        pass\n    return n\n"
             "def view(api):\n    try:\n        for i in range(8):\n            with open('/tmp/f%d' % i, 'wb') as f:\n"
             "                f.write(b'x' * 1024 * 1024)\n    except OSError as exc:\n        return str(exc)\n"
             "    return 'tout écrit'\n")
    r = go(h.call("essai", "tick", timeout_s=20))
    assert r.ok and 0 < r.value < 12
    full = go(h.call("essai", "view", timeout_s=20))
    assert full.ok and full.value != "tout écrit"
    h.shutdown()
