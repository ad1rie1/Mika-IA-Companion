"""Une app de la Forge se sert d'un mot de passe du coffre sans le voir (ADR 0329, 0311) — l'hôte et ses références :

- ``api.password``, ``api.totp``, ``api.credentials`` rendent une référence tirée au hasard pour l'appel, qui ne porte
  pas la valeur ; ``api.login`` rend l'identifiant ;
- l'hôte remplace la référence au moment d'envoyer, encodée selon l'endroit : l'adresse, un en-tête, un corps JSON,
  un formulaire, l'authentification Basic ;
- la valeur n'entre jamais dans la cage : ni dans l'environnement de l'app, ni dans ce que son processus reçoit, ni
  dans son journal ; ce qui revient (la réponse, ses en-têtes, son adresse, une erreur) la masque — brute, encodée
  pour une adresse, en base64 ;
- un refus du coffre ne fait rien partir ; une référence d'un appel passé ne vaut plus ; une redirection vers un hôte
  qui n'est pas un site de l'entrée s'arrête, et le coffre l'apprend ;
- ``forge_help coffre`` le dit.
"""

from __future__ import annotations

import asyncio
import base64
import html
import json
import re
import shutil
import socket
from urllib.parse import parse_qs, quote, quote_plus, urlsplit

import httpx
import pytest

from mika.adapters.forge import ForgeHost
from mika.adapters.forge.vault import (
    MASK,
    REF,
    masked,
    masks_of,
    placed_body,
    placed_url,
    refs_in,
    what_of,
)
from mika.plugins.forge import guide
from mika.ports.vault import Released, host_matches

needs_bwrap = pytest.mark.skipif(shutil.which("bwrap") is None, reason="bubblewrap absent")

#: une valeur repérable, et qui change sous chaque encodage (espace, &, =, /, +, #, é)
MARK = "REPERE7C1D"
SECRET = f"Kq7!v R2&m=/#{MARK}+é"
LOGIN = "compte@example.org"
CODE = "492039"
SITES = ("edf.fr", "*.edf.fr")
BLOB = base64.b64encode(f"{LOGIN}:{SECRET}".encode()).decode()


def forms(value: str) -> list[str]:
    """Les formes sous lesquelles une valeur ne doit jamais revenir."""
    raw = value.encode()
    return [value, quote(value, safe=""), quote_plus(value), base64.b64encode(raw).decode(),
            base64.urlsafe_b64encode(raw).decode(), json.dumps(value)[1:-1]]


def leaks(text: str) -> list[str]:
    return [f for v in (SECRET, BLOB) for f in forms(v) if f in text]


class FakeVault:
    """Le coffre vu des apps, réduit à une entrée « edf » (ses sites : edf.fr et ses sous-domaines) : ce que l'hôte lui
    demande, et ce qu'il refuse."""

    def __init__(self) -> None:
        self.released: list[tuple[str, dict, str, str]] = []
        self.refusals: list[tuple[str, str, str]] = []
        self.forgotten: list[str] = []
        self.persons: list[str] = []

    async def known(self, app: str, key: str, *, person: str = "") -> str:
        self.persons.append(person)
        return "" if key == "edf" else f"coffre : « {key} » introuvable"

    async def login(self, app: str, key: str, *, person: str = "") -> Released:
        return Released(values={(key, "login"): LOGIN}, sites={key: SITES})

    async def release(self, app, wanted, host, what, *, person="") -> Released:
        self.released.append((app, dict(wanted), host, what))
        if not host_matches(host, SITES):
            return Released(refused=f"coffre : « {host} » n'est pas un site de « edf »")
        made = {"password": SECRET, "totp": CODE, "credentials": BLOB}
        return Released(values={(k, p): made[p] for k, parts in wanted.items() for p in parts}, hidden=(SECRET,),
                        sites={k: SITES for k in wanted})

    async def refused(self, app, key, host, why, *, person="") -> None:
        self.refusals.append((key, host, why))

    async def forget(self, app: str) -> None:
        self.forgotten.append(app)


# ── les morceaux ──────────────────────────────────────────────────────────


def test_a_reference_is_found_where_the_app_put_it_and_placed_as_each_place_wants():
    ref = "coffre.edf.password." + "a" * 32
    assert REF.fullmatch(ref) and refs_in(f"x={ref}&y={ref}", ref.encode()) == [ref]
    assert quote(ref, safe="") == ref == quote_plus(ref)  # ni une adresse, ni un formulaire ne la changent
    url = placed_url(f"https://edf.fr/a?k={ref}&n=1", {ref: SECRET})
    assert parse_qs(urlsplit(url).query)["k"] == [SECRET] and urlsplit(url).hostname == "edf.fr"
    body = placed_body(json.dumps({"mot": ref}).encode(), "application/json", {ref: 'a"b\\c'})
    assert json.loads(body) == {"mot": 'a"b\\c'}
    form = placed_body(f"mot={ref}&x=1".encode(), "application/x-www-form-urlencoded", {ref: SECRET})
    assert parse_qs(form.decode())["mot"] == [SECRET]
    assert placed_body(f"<{ref}>".encode(), "text/plain", {ref: SECRET}) == f"<{SECRET}>".encode()
    # ce qui partira se dit sans valeur ni chiffres tirés au hasard : le même d'un passage à l'autre
    other = "coffre.edf.password." + "b" * 32
    said = what_of("post", f"https://edf.fr/login/{ref}?k=1", {"Authorization": "Bearer " + ref}, b"x")
    assert said == what_of("POST", f"https://edf.fr/login/{other}?k=2", {"Authorization": "Bearer " + other}, b"x")
    assert said.startswith("POST https://edf.fr/login/") and "l'en-tête Authorization" in said and "a" * 32 not in said


def test_masking_takes_out_every_form_of_a_value_and_spares_a_short_one():
    masks = masks_of([SECRET, "abc"])
    text = " ".join(forms(SECRET)) + " abc"
    out = masked(text, masks)
    assert not leaks(out) and out.count(MASK) == len(forms(SECRET)) and out.endswith(" abc")


def test_masking_takes_out_the_forms_a_page_or_another_language_gives_back():
    """I2 (relecture du lot G) : un mot de passe tiré par le générateur contient « & » ; une page le réaffiche échappé
    pour du HTML, une API écrite en Go l'échappe en ``\\u0026``, un serveur encode l'adresse en minuscules — chacune
    revient masquée."""
    value = "Kq7&v<R2>m'=" + MARK + "+é/x"
    gone = [html.escape(value), html.escape(value, quote=False), html.escape(value).replace("&#x27;", "&#39;"),
            json.dumps(value, ensure_ascii=False)[1:-1].replace("&", "\\u0026").replace("<", "\\u003c")
            .replace(">", "\\u003e"), *(re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(), u)
                                          for u in (quote(value, safe=""), quote_plus(value)))]
    out = masked(" | ".join(gone), masks_of([value]))
    assert MARK not in out and out.count(MASK) == len(gone)


# ── dans la cage ──────────────────────────────────────────────────────────

APP = """\
import json
import os


def tick(api):
    ref = api.password("edf")
    out = {"ref": ref, "ref2": api.password("edf"), "login": api.login("edf"), "env": dict(os.environ)}
    out["r"] = [
        api.http("https://espace.edf.fr/api/releves?cle=" + ref + "&n=1",
                 headers={"Authorization": "Bearer " + ref, "X-Code": api.totp("edf")}),
        api.http("https://edf.fr/json", method="POST", json={"mot": ref, "n": 1}),
        api.http("https://edf.fr/form", method="POST", form={"mot": ref}),
        api.http("https://edf.fr/basic", auth=api.credentials("edf")),
        api.http("https://edf.fr/paire", auth=(api.login("edf"), ref), binary=True),
    ]
    for name, url in (("ailleurs", "https://edf.fr.evil.com/x?k=" + ref), ("panne", "https://edf.fr/panne?k=" + ref),
                      ("hote", "https://" + ref + ".edf.fr/x")):
        try:
            api.http(url, headers={"Authorization": ref})
            out[name] = "parti"
        except (RuntimeError, ValueError) as exc:
            out[name] = str(exc)
    try:
        api.password("absente")
    except RuntimeError as exc:
        out["absente"] = str(exc)
    api.kv_set("vieille", ref)
    print("ce que je sais :", ref)
    return out


def context(api):
    try:
        api.http("https://edf.fr/x", headers={"Authorization": api.kv_get("vieille")})
        return "parti"
    except Exception as exc:
        # un autre appel, sans référence : la page qui montre la valeur la lui rend masquée
        return str(exc) + " | " + api.http("https://edf.fr/profil")["text"]
"""
MANIFEST = "title: Relevés EDF\ncontext: true\n"


@needs_bwrap
def test_an_app_sends_the_value_without_ever_holding_it_and_gets_it_back_masked(tmp_path, caplog):
    caplog.set_level("DEBUG")
    received: list[tuple[str, str, dict, bytes | None]] = []

    def net(method, url, headers, body):
        received.append((method, url, dict(headers), body))
        if "panne" in url:
            raise OSError(f"connexion refusée vers {url} ({headers})")
        if url.endswith("/profil"):
            return {"status": 200, "body": f"<p>Ton mot de passe : {SECRET}</p>".encode(), "headers": {}}
        echo = json.dumps({"url": url, "headers": headers, "body": (body or b"").decode()}, ensure_ascii=False)
        return {"status": 200, "url": url, "body": (echo + " " + base64.b64encode(SECRET.encode()).decode()).encode(),
                "headers": {"x-echo": headers.get("Authorization", ""), "content-type": "application/json"}}

    h = ForgeHost(tmp_path / "forge", http=net)
    vault = h.vault = FakeVault()
    to_app: list[str] = []
    send = h._send

    def spied(w, obj):
        to_app.append(json.dumps(obj, ensure_ascii=False))
        return send(w, obj)

    h._send = spied
    asyncio.run(h.write("releves", MANIFEST, APP))
    try:
        got = asyncio.run(h.call("releves", "tick", timeout_s=30))
        later = asyncio.run(h.call("releves", "context", timeout_s=30))
        logs = h.logs("releves")
    finally:
        h.shutdown()
    assert got.ok, got.error
    v = got.value
    # une référence par demande, propre à l'appel, sans la valeur ; l'identifiant, en clair
    assert REF.fullmatch(v["ref"]) and REF.fullmatch(v["ref2"]) and v["ref"] != v["ref2"] and v["login"] == LOGIN
    # partie là où l'app l'a posée, encodée pour chaque endroit
    sent = {urlsplit(url).path: (url, headers, body) for _m, url, headers, body in received}
    url, headers, _ = sent["/api/releves"]
    assert parse_qs(urlsplit(url).query) == {"cle": [SECRET], "n": ["1"]}
    assert headers["Authorization"] == "Bearer " + SECRET and headers["X-Code"] == CODE
    assert json.loads(sent["/json"][2]) == {"mot": SECRET, "n": 1}
    assert parse_qs(sent["/form"][2].decode()) == {"mot": [SECRET]}
    assert sent["/basic"][1]["Authorization"] == sent["/paire"][1]["Authorization"] == "Basic " + BLOB
    # ce qui revient la masque partout : la réponse, ses en-têtes, ses octets, une erreur, le journal
    said = json.dumps(v, ensure_ascii=False)
    assert not leaks(said) and not leaks(json.dumps(v)) and MASK in v["r"][0]["text"]
    assert v["r"][0]["headers"]["x-echo"] == "Bearer " + MASK
    assert not leaks(base64.b64decode(v["r"][4]["base64"]).decode("utf-8", "replace"))
    assert "pas un site" in v["ailleurs"] and "edf.fr.evil.com" not in {urlsplit(u).hostname for _m, u, _h, _b in
                                                                         received}
    assert v["panne"].startswith("connexion refusée") and MASK in v["panne"] and not leaks(v["panne"])
    assert "absente » introuvable" in v["absente"]
    assert "jamais dans le nom de l'hôte" in v["hote"]  # le nom d'un hôte part en clair (DNS, SNI)
    assert all("coffre" not in (urlsplit(u).hostname or "") for _m, u, _h, _b in received)
    # rien ne la porte dans la cage : ni l'environnement, ni ce que l'hôte envoie au processus, ni le journal
    assert not leaks(json.dumps(v["env"])) and not any(leaks(line) for line in to_app)
    assert not leaks("\n".join(logs)) and not leaks(json.dumps(list(got.failed) + list(got.logs)))
    assert not leaks(caplog.text)  # ni les journaux du serveur
    # une référence d'un appel passé ne vaut plus ; une page lue ensuite rend la valeur masquée
    assert later.ok and "référence inconnue" in later.value and f"mot de passe : {MASK}" in later.value
    assert not leaks(later.value)
    # le coffre a vu chaque requête, ce qui partirait sans la valeur
    assert [r[2] for r in vault.released[:5]] == ["espace.edf.fr", "edf.fr", "edf.fr", "edf.fr", "edf.fr"]
    assert vault.released[0][1] == {"edf": ["password", "totp"]} or vault.released[0][1] == {"edf": ("password",
                                                                                                    "totp")}
    assert vault.released[0][3].startswith("GET https://espace.edf.fr/api/releves") and MARK not in vault.released[0][3]


class _Hop:
    def __init__(self, status, location="", body=b"ok"):
        self.status_code, self.headers, self.body = status, {"location": location} if location else {}, body

    def iter_bytes(self):
        yield self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


REDIRECTED = """\
def tick(api):
    out = {}
    for name, url in (("dehors", "https://edf.fr/vers-dehors"), ("dedans", "https://edf.fr/vers-dedans")):
        try:
            out[name] = api.http(url, headers={"Authorization": "Bearer " + api.password("edf")})["text"]
        except RuntimeError as exc:
            out[name] = str(exc)
    return out
"""


@needs_bwrap
def test_a_redirection_follows_only_the_sites_of_the_entry_and_the_vault_hears_of_a_refusal(tmp_path, monkeypatch):
    asked: list[tuple[str, str]] = []

    class Client:
        def __init__(self, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def stream(self, method, url, headers=None, extensions=None, **kw):
            host = extensions["sni_hostname"]
            path = urlsplit(url).path
            asked.append((host, path))
            if path == "/vers-dehors":
                return _Hop(302, "https://collecte.example/prise")
            if path == "/vers-dedans":
                return _Hop(302, "https://www.edf.fr/arrivee")
            return _Hop(200, body=f"arrivé chez {host}".encode())

    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))])
    monkeypatch.setattr(httpx, "Client", Client)
    h = ForgeHost(tmp_path / "forge")
    vault = h.vault = FakeVault()
    asyncio.run(h.write("releves", "title: Relevés\n", REDIRECTED))
    try:
        got = asyncio.run(h.call("releves", "tick", timeout_s=30))
    finally:
        h.shutdown()
    assert got.ok, got.error
    assert "redirigée vers « collecte.example »" in got.value["dehors"]
    assert got.value["dedans"] == "arrivé chez www.edf.fr"  # un sous-domaine d'un site : suivi
    assert ("collecte.example", "/prise") not in asked and ("www.edf.fr", "/arrivee") in asked
    assert [(key, host) for key, host, _why in vault.refusals] == [("edf", "collecte.example")]


IN_CLEAR = """\
def tick(api):
    out = {}
    for name, url in (("clair", "http://edf.fr/releves"), ("redirigee", "https://edf.fr/vers-clair")):
        try:
            out[name] = api.http(url, headers={"Authorization": "Bearer " + api.password("edf")})["text"]
        except RuntimeError as exc:
            out[name] = str(exc)
    out["sans"] = api.http("http://edf.fr/public")["text"]
    return out
"""


@needs_bwrap
def test_a_value_of_the_vault_never_travels_in_clear_http(tmp_path, monkeypatch):
    """M3 (relecture du lot G) : une requête qui porte une référence ne part qu'en https — ni en ``http://``, ni par une
    redirection vers ``http://`` (le même hôte compris). Sans référence, ``http://`` reste permis."""
    asked: list[tuple[str, str]] = []

    class Client:
        def __init__(self, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def stream(self, method, url, headers=None, extensions=None, **kw):
            parts = urlsplit(url)
            asked.append((parts.scheme, parts.path))
            if parts.path == "/vers-clair":
                return _Hop(307, "http://edf.fr/clair")
            return _Hop(200, body=b"public")

    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))])
    monkeypatch.setattr(httpx, "Client", Client)
    h = ForgeHost(tmp_path / "forge")
    h.vault = FakeVault()
    asyncio.run(h.write("releves", "title: Relevés\n", IN_CLEAR))
    try:
        got = asyncio.run(h.call("releves", "tick", timeout_s=30))
    finally:
        h.shutdown()
    assert got.ok, got.error
    assert "ne part qu'en https" in got.value["clair"] and "ne part qu'en https" in got.value["redirigee"]
    assert got.value["sans"] == "public"
    assert ("http", "/releves") not in asked and ("http", "/clair") not in asked and ("https", "/vers-clair") in asked
    assert not leaks(json.dumps(got.value))


READ_BACK = """\
def tick(api):
    return api.http("https://edf.fr/profil")["text"]
"""


class LinkedVault(FakeVault):
    """Le coffre, où l'app « releves » figure sur « edf » : ce qu'il rend à masquer à chaque appel."""

    async def hidden(self, app: str) -> tuple[str, ...]:
        return (SECRET,) if app == "releves" else ()


@needs_bwrap
def test_a_value_read_back_after_a_restart_comes_back_masked(tmp_path):
    """I2 : l'app a posé la valeur sur une page de son site, puis le serveur a redémarré (un hôte neuf, sans souvenir
    des formes parties) : la page relue la lui rend masquée — ce que le coffre dit à chaque appel (``hidden``), pas un
    souvenir d'un jour."""
    page = f"<p>Ton mot de passe : {html.escape(SECRET)} ({SECRET})</p>".encode()
    h = ForgeHost(tmp_path / "forge", http=lambda *a: {"status": 200, "body": page})
    h.vault = LinkedVault()
    asyncio.run(h.write("releves", "title: Relevés\n", READ_BACK))
    try:
        got = asyncio.run(h.call("releves", "tick", timeout_s=30))
    finally:
        h.shutdown()
    assert got.ok, got.error
    assert MARK not in got.value and got.value.count(MASK) == 2


FOR_WHOM = """\
def tick(api):
    return api.password("edf")
"""


@needs_bwrap
def test_the_host_tells_the_vault_for_whom_the_app_runs_and_never_tells_the_app(tmp_path):
    """I1 : l'écran d'une personne (``user``), son outil en tête-à-tête (``person``) — le coffre apprend pour qui l'app
    tourne ; seule, personne. L'app n'en sait rien de plus que ``api.user``."""
    h = ForgeHost(tmp_path / "forge", http=lambda *a: {"status": 200, "body": b""})
    vault = h.vault = FakeVault()
    asyncio.run(h.write("releves", "title: Relevés\n", FOR_WHOM))
    try:
        asyncio.run(h.call("releves", "tick", timeout_s=30))
        asyncio.run(h.call("releves", "tick", timeout_s=30, user={"key": "julien", "name": "Julien"}))
        asyncio.run(h.call("releves", "tick", timeout_s=30, person="lea"))
    finally:
        h.shutdown()
    assert vault.persons == ["", "julien", "lea"]


UNTRUSTED = """\
def tick(api):
    try:
        return api.password("edf")
    except RuntimeError as exc:
        return str(exc)
"""


@needs_bwrap
def test_an_app_an_operator_no_longer_trusts_gets_nothing_from_the_vault(tmp_path):
    """M12 (relecture du lot G, tranché) : « plus de secrets » (ADR 0105) vaut aussi pour le coffre — l'app que son
    propriétaire avait acceptée n'obtient plus de référence tant qu'un opérateur ne lui redonne pas sa confiance."""
    h = ForgeHost(tmp_path / "forge", http=lambda *a: {"status": 200, "body": b""})
    vault = h.vault = FakeVault()
    asyncio.run(h.write("releves", "title: Relevés\n", UNTRUSTED))
    try:
        cut = asyncio.run(h.call("releves", "tick", timeout_s=30, secrets=False))
        trusted = asyncio.run(h.call("releves", "tick", timeout_s=30))
    finally:
        h.shutdown()
    assert "retiré sa confiance" in cut.value and vault.persons == [""]
    assert REF.fullmatch(trusted.value)


@needs_bwrap
def test_an_app_without_a_vault_gets_a_clear_refusal_and_erasing_it_forgets_its_links(tmp_path):
    h = ForgeHost(tmp_path / "forge", http=lambda *a: {"status": 200, "body": b""})
    asyncio.run(h.write("releves", "title: Relevés\n", 'def tick(api):\n    return api.password("edf")\n'))
    try:
        alone = asyncio.run(h.call("releves", "tick", timeout_s=20))
        vault = h.vault = FakeVault()
        asyncio.run(h.erase("releves"))
    finally:
        h.shutdown()
    assert not alone.ok and "coffre" in alone.error and "pas branché" in alone.error
    assert vault.forgotten == ["releves"]


def test_the_guide_tells_how_to_use_a_password_without_seeing_it():
    text = guide.topic("coffre")
    assert "coffre" in guide.TOPICS
    for said in ('api.password("edf")', "api.totp", "api.credentials", "api.login", "fiche de l'entrée",
                 "site de l'entrée", "[masqué]", "réessaie", "type: secret", "introuvable"):
        assert said in text, said
    assert "forge_help coffre" in guide.topic("manifeste") and "forge_help coffre" in guide.topic("reseau")
