"""L'apparence de l'avatar est commune. Les quatre réserves restent privées à la console."""

from __future__ import annotations

import json

from starlette.testclient import TestClient

from mika.adapters.vectors import HashEmbedder
from mika.adapters.web.app import WebConfig
from mika.app.appearance import SEGMENTS
from mika.app.handmade.appearance import MAX_BYTES
from mika.app.server import build
from mika.contracts import runtime as rt
from tests.protocol.test_moi_mail import journal, login, second_person
from tests.protocol.test_web import bootstrap, csrf, world  # noqa: F401 — fixture partagée

CONSOLE = "/admin/apparence/profils"
CHAT = "/api/moi/apparence"
DEFAULT = {"version": 1, "active": None}
EMPTY = {**DEFAULT, "slots": [None] * 4, "revision": 0}
ORIGIN = "http://localhost:8001"


def profile(style: int = 0) -> dict:
    blank = dict(volume=0, graisse=0, muscle=0, souplesse=0, facteurMasse=0, hauteur=0)
    tissue = dict(volume=1, graisse=.44, muscle=.42, souplesse=.62, facteurMasse=1, hauteur=0)
    return {
        "aspect": dict(taille=1, ovale=1, ouverture=0, ecart=0, longueur=.18, teint=0, iris=0, cheveux=0,
                       parure=3, veste=0, motif=3, jupe=3, taches=False, ensemble=0, coloris=0, coiffure=style,
                       nez=0, sourire=0, projectionNez=0, largeurNez=0, intensiteSourire=0, inverserSourire=False),
        "tissus": [dict(tissue if i in SEGMENTS else blank) for i in range(117)],
        "cheveux": .16, "liberte": 0, "ecartPoitrine": 0,
    }


def test_only_the_operator_manages_profiles_and_only_the_active_one_leaves_the_console(world):  # noqa: F811
    client, live, _ = world
    client.headers["origin"] = ORIGIN
    assert client.get(CHAT).status_code == 401
    assert client.get(CONSOLE, follow_redirects=False).status_code == 303
    bootstrap(client, username="alice")
    assert client.get(CHAT).json() == DEFAULT
    assert client.get(CONSOLE).json() == EMPTY
    headers = csrf(client)
    given = {**EMPTY, "slots": [profile(i) for i in range(4)]}
    saved = client.post(CONSOLE, json=given, headers=headers)
    assert saved.json() == {**given, "revision": 1}
    assert client.get(CHAT).json() == DEFAULT
    applied = {**saved.json(), "active": profile(2)}
    response = client.post(CONSOLE, json=applied, headers=headers)
    assert response.json() == {**applied, "revision": 2}
    assert response.headers["cache-control"] == "no-store"
    assert client.post(CONSOLE, json=applied, headers=headers).status_code == 409
    assert client.get(CONSOLE).json() == response.json()
    cleared = client.post(CONSOLE, json={**response.json(), "slots": [None] * 4}, headers=headers)
    assert cleared.json() == {**EMPTY, "revision": 3, "active": profile(2)}
    audits = [e.data for e in journal(live, rt.OPERATED) if e.data.action == "console.reglages.apparence"]
    assert len(audits) == 3 and all(a.by == "user_1" and a.subject == "apparence" for a in audits)
    assert client.post(CHAT, json=given, headers=headers).status_code == 405
    second_person(client, live)
    login(client, "lea")
    assert client.get(CONSOLE, follow_redirects=False).status_code == 303
    assert client.post(CONSOLE, json=cleared.json(), headers=csrf(client), follow_redirects=False).status_code == 303
    read = client.get(CHAT)
    assert read.headers["cache-control"] == "no-store"
    assert read.json() == {**DEFAULT, "active": profile(2)}


def test_operator_json_writes_are_protected_and_bounded(world):  # noqa: F811
    client, _, _ = world
    bootstrap(client, username="alice")
    client.headers["origin"] = ORIGIN
    valid = csrf(client)
    assert client.post(CONSOLE, json=EMPTY).status_code == 403
    assert client.post(CONSOLE, json=EMPTY, headers={"X-CSRFToken": "perime"}).status_code == 403
    other = {**valid, "origin": "https://autre.test"}
    assert client.post(CONSOLE, json=EMPTY, headers=other).status_code == 403
    assert client.get(CONSOLE, headers=other).status_code == 403
    unlisted = {**valid, "origin": "https://localhost:8001", "x-forwarded-proto": "https"}
    assert client.post(CONSOLE, json=EMPTY, headers=unlisted).status_code == 403
    assert client.post(CONSOLE, content=json.dumps(EMPTY), headers=valid).status_code == 415
    body = {**valid, "content-type": "application/json"}
    assert client.post(CONSOLE, content=b"x" * (MAX_BYTES + 1), headers=body).status_code == 413
    assert client.post(CONSOLE, content=b"{", headers=body).status_code == 400
    assert client.get(CONSOLE).json() == EMPTY


def test_tls_termination_requires_the_declared_https_origin_and_exact_host(tmp_path):
    public = "https://console.example.test"
    origins = (public, "https://console.example.test:8443", "https://autre.test", "http://192.168.1.2:8001")
    app, _ = build(tmp_path / "data", web=WebConfig(origins=origins), embedder=HashEmbedder())
    with TestClient(app, base_url="http://console.example.test", headers={"Origin": public}) as client:
        bootstrap(client, username="alice")
        valid = csrf(client)
        assert client.get(CONSOLE).json() == EMPTY
        assert client.post(CONSOLE, json=EMPTY).status_code == 403
        for other in origins[1:]:
            headers = {**valid, "origin": other, "x-forwarded-host": other.split("://")[1]}
            assert client.post(CONSOLE, json=EMPTY, headers=headers).status_code == 403
        saved = client.post(CONSOLE, json={**EMPTY, "active": profile()}, headers=valid)
        assert saved.json() == {**EMPTY, "revision": 1, "active": profile()}
        assert client.get(CONSOLE).json() == saved.json()


def test_invalid_profiles_are_refused_in_full(world):  # noqa: F811
    client, _, _ = world
    bootstrap(client, username="alice")
    client.headers["origin"] = ORIGIN
    headers = {**csrf(client), "content-type": "application/json"}
    p = profile()
    invalid = [{**EMPTY, "version": 2}, {**EMPTY, "slots": []}, {**EMPTY, "revision": True},
               {**EMPTY, "slots": [None, None, None, profile(6)]}, {k: v for k, v in EMPTY.items() if k != "active"}]
    invalid.extend({**EMPTY, "active": {**p, **change}} for change in (
        {"fichier": "x.vrm"}, {"cheveux": float("nan")}, {"cheveux": "0.1"}, {"ecartPoitrine": .03},
        {"tissus": p["tissus"][:-1]}, {"aspect": {**p["aspect"], "taille": 1.13}},
        {"aspect": {**p["aspect"], "inverserSourire": 1}},
    ))
    for i, field, value in ((0, "volume", 1), (1, "muscle", .9), (60, "facteurMasse", 0), (116, "volume", .67)):
        altered = profile()
        altered["tissus"][i][field] = value
        invalid.append({**EMPTY, "active": altered})
    for document in invalid:
        assert client.post(CONSOLE, content=json.dumps(document), headers=headers).status_code == 400
    assert client.get(CONSOLE).json() == EMPTY
