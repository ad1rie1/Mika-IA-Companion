"""L'hôte de la Forge et les écrans d'une app (ADR 0322) : l'app sait qui regarde, rien d'autre ; un écran gardé
l'est pour cette personne seule ; une écriture dans sa base se dit une fois l'appel fini."""

from __future__ import annotations

import asyncio
import os
import shutil
import threading

import pytest

from mika.adapters.forge import ForgeBases, ForgeHost
from mika.ports.forge import ForgeRefused
from tests.fixtures import backend

pytestmark = pytest.mark.skipif(shutil.which("bwrap") is None, reason="bubblewrap absent")

MANIFEST = """
title: Bonjour
schedule: manual
interface:
  icon: smile
  screens:
    - key: accueil
      label: Accueil
      actions: [{key: noter, label: Noter, fields: [{key: mot, type: text}]}]
    - {key: compteur, label: Compteur}
"""
CODE = """
import time

def tick(api):
    return api.user

def screen_accueil(api, params):
    return {"ui": 1, "blocks": [{"type": "text", "text": "Bonjour " + api.user["name"] + " " + str(time.time())}],
            "who": api.user}

def screen_compteur(api, params):
    n = (api.kv_get("vu") or 0) + 1  # un écran qui écrit (ses tables, un compteur) : jamais annoncé, jamais gardé
    api.kv_set("vu", n)
    return {"ui": 1, "blocks": [{"type": "text", "text": str(n)}]}

def action_accueil_noter(api, data):
    api.kv_set("mot:" + api.user["key"], data.get("mot") or "")
    return {"ok": True, "message": api.user["name"]}
"""
ADRIEN, LEA = {"key": "user_1", "name": "Adrien"}, {"key": "user_2", "name": "Léa"}
#: ces tests disent qui regarde, pas la vitesse : un délai large, que la charge de la machine ne fait pas manquer
SLOW = 30.0


def go(coro):
    return asyncio.run(coro)


def calls(h, *asked):
    """Plusieurs appels dans une seule boucle : le processus de l'app meurt avec le fil qui l'a lancé
    (``--die-with-parent``), et chaque ``asyncio.run`` ferme les fils de sa boucle — l'appel suivant ferait la course
    avec cette mort, que la charge de la machine fait perdre."""

    async def run():
        return [await h.call("bonjour", method, args, timeout_s=SLOW, **kw) for method, args, kw in asked]

    return go(run())


def host(tmp_path):
    kw = {}
    if backend.active():  # la voie MariaDB : ses bases sur le serveur, sous le préfixe du test
        kw["bases"] = ForgeBases(tmp_path / "forge", server=backend.url(), prefix=os.environ["MIKA_DATABASE_PREFIX"],
                                 logs=backend.target(tmp_path, "views"))
    h = ForgeHost(tmp_path / "forge", **kw)
    go(h.write("bonjour", MANIFEST, CODE))
    return h


def test_the_app_info_carries_its_interface_and_its_screens_are_callable(tmp_path):
    info = host(tmp_path).info("bonjour")
    assert info is not None and info.error == ""
    assert info.interface is not None and info.interface.icon == "smile"
    assert info.interface.first.key == "accueil"
    assert {"screen_accueil", "action_accueil_noter"} <= set(info.callable)


def test_the_app_knows_who_looks_and_no_one_outside_a_screen(tmp_path):
    shown, acted, ticked = calls(host(tmp_path), ("screen_accueil", {}, {"user": ADRIEN}),
                                 ("action_accueil_noter", {"mot": "salut"}, {"user": LEA}), ("tick", {}, {}))
    assert shown.ok, shown.error
    assert shown.value["who"] == ADRIEN
    assert acted.ok and acted.value["message"] == "Léa", acted.error
    assert ticked.ok and ticked.value is None  # un battement n'a personne en face, même juste après un écran


def test_a_kept_screen_is_kept_for_one_person_only(tmp_path):
    kept = {"cache_s": 60}
    first, again, other = calls(host(tmp_path), ("screen_accueil", {}, {"user": ADRIEN, **kept}),
                                ("screen_accueil", {}, {"user": ADRIEN, **kept}),
                                ("screen_accueil", {}, {"user": LEA, **kept}))
    assert first.ok and other.ok, first.error or other.error
    assert again.value == first.value  # resservi
    assert other.value["who"] == LEA and other.value != first.value


def test_a_write_in_its_base_is_said_once_the_call_is_over(tmp_path):
    h = host(tmp_path)
    heard: list[str] = []
    h.on_write(heard.append)
    seen: list[list[str]] = []

    async def run():
        await h.call("bonjour", "screen_accueil", {}, user=ADRIEN, timeout_s=SLOW)
        await h.call("bonjour", "screen_compteur", {}, user=ADRIEN, timeout_s=SLOW)
        seen.append(list(heard))  # un écran, même qui écrit, n'annonce rien
        return await h.call("bonjour", "action_accueil_noter", {"mot": "un"}, user=ADRIEN, timeout_s=SLOW)

    acted = go(run())
    assert acted.ok, acted.error
    assert seen == [[]] and heard == ["bonjour"]  # une fois par appel ; ce qu'écrit l'écran ne relit pas l'écran


def test_a_screen_kept_while_a_write_ran_is_not_served_after_it(tmp_path):
    """Un rendu gardé ne survit pas à une écriture : le direct relit l'écran, il doit voir ce qui a changé (et un écran
    qui écrit lui-même ne se garde pas)."""
    h = host(tmp_path)
    kept = {"user": ADRIEN, "cache_s": 60}

    async def run():
        first = await h.call("bonjour", "screen_accueil", {}, timeout_s=SLOW, **kept)
        await h.call("bonjour", "action_accueil_noter", {"mot": "deux"}, user=LEA, timeout_s=SLOW)
        after = await h.call("bonjour", "screen_accueil", {}, timeout_s=SLOW, **kept)
        counts = [await h.call("bonjour", "screen_compteur", {}, timeout_s=SLOW, **kept) for _ in range(2)]
        return first, after, counts

    first, after, counts = go(run())
    assert first.ok and after.ok
    assert after.value != first.value  # relu après l'écriture de Léa, pas resservi
    assert [c.value["blocks"][0]["text"] for c in counts] == ["1", "2"]


def test_a_line_too_deep_to_read_does_not_bring_the_host_down(tmp_path):
    h = ForgeHost(tmp_path / "forge")
    deep = """
import os

def screen_accueil(api, params):
    os.write(1, b'{"result": ' + b'[' * 100000 + b']' * 100000 + b'}\\n')
    return {"ui": 1, "blocks": []}
"""
    go(h.write("bonjour", MANIFEST, CODE.replace('def screen_accueil(api, params):\n    return', 'def _old(api, params):\n    return') + deep))
    got = go(h.call("bonjour", "screen_accueil", {}, user=ADRIEN, timeout_s=SLOW))
    assert not got.ok and "illisible" in got.error


def test_an_image_that_failed_is_not_fetched_again_at_once_and_uses_its_own_threads(tmp_path):
    """Une image refusée (une page au lieu d'une image) l'est encore un moment sans rien joindre ; et l'image est allée
    chercher sur les fils des images, jamais ceux du serveur (relecture du 2026-11-28)."""
    h = host(tmp_path)
    asked: list[str] = []

    def net(method, url, headers, body):
        asked.append(threading.current_thread().name)
        return {"status": 200, "url": url, "headers": {}, "body": b"<html>pas une image</html>"}

    h._net = net

    async def run():
        said = []
        for _ in range(2):
            try:
                await h.image("bonjour", "https://images.exemple.org/x.png")
            except ForgeRefused as exc:
                said.append(str(exc))
        return said

    said = go(run())
    assert len(said) == 2 and said[0] == said[1] and "PNG" in said[0]
    assert len(asked) == 1 and asked[0].startswith("forge-image")
