"""Le décodeur du kit des écrans d'une app (ADR 0322) : un écran valide se normalise, chaque défaut le refuse en
entier au chemin près, et ce qui n'est qu'à lire perd ses gestes sans perdre sa vérification."""

from __future__ import annotations

import copy

import pytest

from mika.adapters.forge.manifest import read_manifest
from mika.plugins.forge import guide, kit
from mika.ports.forge import interface_spec

MANIFEST = """
title: Courses
interface:
  icon: cart
  color: green
  screens:
    - key: liste
      label: Liste
      params: [{key: rayon, label: Rayon, kind: select, choices: [Frais, Épicerie]}]
      actions:
        - {key: ajouter, label: Ajouter, fields: [{key: nom, type: text, required: true}, {key: q, type: text}]}
        - {key: cocher, label: Cocher, fields: [{key: id, type: int}]}
        - {key: vider, label: Vider, danger: true, confirm: "Tout retirer ?"}
    - key: recette
      label: Recette
      parent: liste
      params: [{key: id, label: Recette}]
"""
IFACE = interface_spec(read_manifest(MANIFEST)[0]["interface"])
LISTE, RECETTE = IFACE.screen("liste"), IFACE.screen("recette")
IMG = "https://exemple.org/tomate.jpg"
NOW = 1_795_000_000_000

#: un écran qui emploie chaque bloc et chaque cellule au moins une fois
FULL = {"ui": 1, "title": "Courses", "subtitle": "12 à prendre",
        "actions": [{"label": "Ajouter", "icon": "plus", "style": "primary", "action": "ajouter", "form": True},
                    {"label": "Le site", "href": {"url": "https://exemple.org/"}}],
        "blocks": [
            {"type": "hero", "title": "12 articles", "text": "Léa en a ajouté trois.", "kicker": "Semaine 48",
             "icon": "cart", "style": "band", "color": "green", "stats": [{"value": 24, "label": "km"}],
             "actions": [{"label": "Vider", "action": "vider", "form": True}],
             "progress": {"value": 5, "max": 17, "text": "5/17", "label": "pris"}},
            {"type": "grid", "columns": 3, "items": [
                {"type": "card", "span": 2, "title": "Budget", "icon": "wallet", "style": "tint", "tone": "warn",
                 "badge": {"text": "3", "tone": "accent"}, "image": IMG,
                 "items": [{"type": "progress", "value": 86, "max": 120, "style": "ring"}],
                 "actions": [{"label": "Les dépenses", "href": {"screen": "recette", "params": {"id": "ratatouille"}}}]},
                {"type": "divider", "label": "la suite"}]},
            {"type": "split", "side_width": "lg", "main": [
                {"type": "section", "title": "Fruits", "count": 3, "collapsible": True, "items": [
                    {"type": "list", "style": "rows", "items": [
                        {"title": "Tomates", "subtitle": "1 kg", "lead": {"emoji": "🍅"},
                         "badges": [{"text": "bio", "tone": "ok"}], "meter": {"ratio": 0.7, "color": "teal"},
                         "check": {"action": "cocher", "args": {"id": 1}, "on": False},
                         "actions": [{"icon": "trash", "hint": "Retirer", "action": "cocher", "args": {"id": 1}}]},
                        {"title": "Comté", "lead": {"value": 412, "label": "pts"}, "href": {"chat": "Une recette ?"}},
                    ], "pagination": {"page": 1, "total": 30, "per_page": 2}}]}],
             "side": [{"type": "note", "tone": "accent", "icon": "sparkle", "text": "Une **idée** de Mika."},
                      {"type": "tags", "title": "Souvent", "items": [{"text": "Lait", "icon": "plus",
                                                                       "action": "ajouter", "args": {"nom": "Lait"}},
                                                                      {"text": "Frais", "href": {"screen": "liste",
                                                                                                 "params": {"rayon": "Frais"}}}]}]},
            {"type": "tabs", "style": "pills", "items": [
                {"key": "a", "label": "À faire", "count": 3, "items": [{"type": "text", "style": "lead", "text": "Bonjour"}]},
                {"key": "b", "label": "Fait", "items": [{"type": "empty", "title": "Rien", "icon": "inbox",
                                                         "action": {"label": "Ajouter", "action": "ajouter", "form": True}}]}]},
            {"type": "stats", "columns": 4, "items": [
                {"label": "Ce mois", "value": "412", "unit": "€", "icon": "euro", "delta": {"text": "6 %", "dir": "down", "tone": "ok"},
                 "spark": [1, 2, 3.5], "progress": 0.4, "href": {"screen": "liste"}}]},
            {"type": "facts", "columns": 2, "items": [
                {"label": "Surface", "value": "24 m²"}, {"label": "Vu", "value": {"kind": "when", "at": NOW}},
                {"label": "Fiche", "value": {"kind": "link", "text": "le site", "href": {"url": "https://exemple.org/"}}}]},
            {"type": "table", "columns": ["Plant", {"key": "eau", "label": "Eau", "align": "num"}, "Santé", "Qui", "Note", "Où"],
             "rows": [["Tomates", 2, {"kind": "meter", "ratio": 0.9, "tone": "ok"}, {"kind": "avatar", "text": "Léa"},
                       {"kind": "badge", "text": "bio", "color": "green"}, {"kind": "icon", "icon": "pin", "text": "Serre"}],
                      {"cells": [{"kind": "text", "text": "Basilic", "emphasis": True}, {"kind": "num", "text": "0"},
                                 {"kind": "mono", "text": "x1"}, {"kind": "muted", "text": "—"}, None, True], "tone": "danger"}]},
            {"type": "timeline", "items": [{"at": NOW, "title": "Arrosé", "icon": "droplet", "tone": "info"}]},
            {"type": "chart", "kind": "stack", "title": "Par semaine", "unit": "€", "x": ["s1", "s2"], "mark": 1,
             "series": [{"label": "Alimentation", "values": [84, 92]}, {"label": "Maison", "values": [12, 26], "color": "blue", "dash": True}]},
            {"type": "chart", "kind": "donut", "series": [{"label": "A", "values": [3]}, {"label": "B", "values": [1]}]},
            {"type": "calendar", "month": "2026-11", "today": "2026-11-28", "legend": ["peu", "beaucoup"],
             "days": {"2026-11-01": {"level": 2, "label": "6"}, "2026-11-08": {"level": 4, "href": {"screen": "liste"}}}},
            {"type": "image", "src": IMG, "ratio": "banner", "caption": "Le jardin"},
            {"type": "gallery", "columns": 4, "items": [{"src": IMG, "title": "Tomates", "badge": {"text": "nouveau"}}]},
            {"type": "buttons", "items": [{"label": "Ajouter", "action": "ajouter", "args": {"nom": "Pain"}}]},
            {"type": "form", "action": "ajouter", "layout": "inline", "initial": {"q": "1"}},
        ]}


def decode(payload, screen=LISTE, **kw):
    return kit.decode(payload, IFACE, screen, **kw)


def test_a_full_screen_decodes_with_every_block_and_every_cell():
    got = decode(copy.deepcopy(FULL))
    assert got.ok, got.error
    assert {k for k, _ in got.counts} == set(kit.BLOCK_SHAPES)
    assert got.images == (IMG,)  # une image nommée deux fois n'est allée chercher qu'une fois
    assert got.actions == ("ajouter", "cocher", "vider")
    assert got.summary().startswith("écran valide : ")
    table = next(b for b in got.page["blocks"] if b["type"] == "table")
    assert table["columns"][0] == {"key": "Plant", "label": "Plant"}
    assert table["rows"][0]["cells"][0] == "Tomates"  # une ligne en liste devient un objet {cells}
    assert {c["kind"] for r in table["rows"] for c in r["cells"] if isinstance(c, dict)} >= \
        {"meter", "avatar", "badge", "icon", "text", "num", "mono", "muted"}


def test_what_can_only_be_read_loses_its_gestures_but_not_its_checks():
    got = decode(copy.deepcopy(FULL), can_act=False)
    assert got.ok, got.error
    page = got.page
    assert [b["label"] for b in page["actions"]] == ["Le site"]  # le lien reste, l'action part
    types = [b["type"] for b in page["blocks"]]
    assert "form" not in types and "buttons" not in types  # un bloc de boutons tous gestes disparaît
    hero = page["blocks"][0]
    assert "actions" not in hero or hero["actions"] == []
    row = page["blocks"][2]["main"][0]["items"][0]["items"][0]
    assert row["check"] == {"on": False} and row.get("actions") == []
    tags = page["blocks"][2]["side"][1]["items"]
    assert "action" not in tags[0] and tags[1]["href"]["screen"] == "liste"
    empty = page["blocks"][3]["items"][1]["items"][0]
    assert "action" not in empty
    # vérifié quand même : une action inconnue refuse l'écran pour qui ne peut que lire aussi
    bad = copy.deepcopy(FULL)
    bad["actions"][0]["action"] = "inconnue"
    assert not decode(bad, can_act=False).ok


def broken(mutate) -> str:
    page = copy.deepcopy(FULL)
    mutate(page)
    got = decode(page)
    assert not got.ok and got.page is None
    return got.error


@pytest.mark.parametrize(("mutate", "expected"), [
    (lambda p: p.update(ui=2), "ui : la version 1 est attendue"),
    (lambda p: p.pop("blocks"), "champ requis « blocks » manquant"),
    (lambda p: p.update(couleur="rose"), "champ inconnu « couleur »"),
    (lambda p: p["blocks"].append({"type": "carousel"}), "blocks[15].type : type de bloc inconnu « carousel »"),
    (lambda p: p["blocks"][0].update(icon="licorne"), "blocks[0].icon : icône inconnue « licorne »"),
    (lambda p: p["blocks"][0].update(color="pink"), "blocks[0].color : couleur inconnue « pink »"),
    (lambda p: p["blocks"][0].update(tone="amber"), "blocks[0].tone : ton inconnu « amber »"),
    (lambda p: p["blocks"][0].update(title=True), "blocks[0].title : un texte est attendu, pas un booléen"),
    (lambda p: p["blocks"][0].update(title="x" * 201), "texte de plus de 200 caractères"),
    (lambda p: p["blocks"][0].update(title="a\x00b"), "caractère de contrôle"),
    (lambda p: p["blocks"][1]["items"][0]["actions"][0]["href"].update(screen="nulle_part"),
     "blocks[1].items[0].actions[0].href.screen : écran inconnu « nulle_part »"),
    (lambda p: p["blocks"][1]["items"][0]["actions"][0]["href"]["params"].update(tri="a"),
     "l'écran « recette » ne déclare pas ce paramètre"),
    (lambda p: p["actions"][1]["href"].update(url="javascript:alert(1)"), "seules les adresses http(s) sont permises"),
    (lambda p: p["actions"][1]["href"].update(screen="liste"), "un lien porte un seul de : screen, url, chat"),
    (lambda p: p["actions"][0].update(action="envoyer"), "l'écran « liste » ne déclare pas l'action « envoyer »"),
    (lambda p: p["blocks"][13]["items"][0]["args"].update(prix=3), "l'action « ajouter » n'a pas ce champ"),
    (lambda p: [p["actions"][0].pop(k) for k in ("label", "icon")], "un « label », une « icon », ou les deux"),
    (lambda p: p["blocks"][7]["items"][0].update(at=NOW * 1000), "ressemble à des microsecondes"),
    (lambda p: p["blocks"][8]["series"].extend([{"label": str(i), "values": [1]} for i in range(6)]),
     "plus de 6 série"),
    (lambda p: p["blocks"][9]["series"][0]["values"].append(2), "une part (« donut ») est une série d'une seule valeur"),
    (lambda p: p["blocks"][6]["rows"][0].pop(), "5 cellules pour 6 colonnes"),
    (lambda p: p["blocks"][10]["days"].update({"2026-12-01": {"level": 1}}), "ce jour n'est pas du mois 2026-11"),
    (lambda p: p["blocks"][10]["days"].update({"2026-11-31": {}}), "jour qui n'existe pas"),
    (lambda p: p["blocks"][11].update(src="data:image/png;base64,AAAA"), "seules les adresses http(s) sont permises"),
    (lambda p: p["blocks"][2]["main"][0]["items"][0]["items"][0]["lead"].update(icon="cart"),
     "une tête de ligne porte un seul de"),
    (lambda p: p["blocks"][2]["main"][0]["items"][0].update(pagination={"page": 9, "total": 3, "per_page": 2}),
     "page 9 au-delà de la dernière (2)"),
    (lambda p: p["blocks"][1].update(columns=5), "entier hors de [1, 4]"),
    (lambda p: p["blocks"][5]["items"][1]["value"].update(kind="video"), "sorte de cellule inconnue « video »"),
])
def test_each_violation_refuses_the_whole_screen_and_names_its_place(mutate, expected):
    assert expected in broken(mutate)


def test_the_bounds_hold():
    small = kit.Limits(depth=3, blocks=5, total_chars=100, images=1)
    deep = {"ui": 1, "blocks": [{"type": "grid", "items": [{"type": "grid", "items": [
        {"type": "grid", "items": [{"type": "grid", "items": []}]}]}]}]}
    assert "imbrication au-delà de 3 niveaux" in decode(deep, limits=small).error
    many = {"ui": 1, "blocks": [{"type": "divider"}] * 6}
    assert "plus de 5 blocs au total" in decode(many, limits=small).error
    talk = {"ui": 1, "blocks": [{"type": "text", "text": "x" * 60}, {"type": "text", "text": "y" * 60}]}
    assert "plus de 100 caractères au total" in decode(talk, limits=small).error
    pics = {"ui": 1, "blocks": [{"type": "image", "src": IMG}, {"type": "image", "src": IMG + "?2"}]}
    assert "plus de 1 images dans l'écran" in decode(pics, limits=small).error


class Sly(dict):
    """Un dict qui ment : le décodeur ne doit pas l'accepter, ni exécuter son code."""

    def __eq__(self, other):  # pragma: no cover - n'est jamais appelé
        raise AssertionError("du code de l'app a été exécuté")

    __hash__ = None  # type: ignore[assignment]


class Twelve(int):
    def __lt__(self, other):  # pragma: no cover - n'est jamais appelé
        raise AssertionError("du code de l'app a été exécuté")


@pytest.mark.parametrize("payload", [
    Sly(ui=1, blocks=[]), {"ui": 1, "blocks": [Sly(type="divider")]}, {"ui": Twelve(1), "blocks": []},
    {"ui": 1, "blocks": [{"type": "stats", "items": [{"label": "n", "value": Twelve(3)}]}]},
    {"ui": True, "blocks": []}, None, [], "écran",
])
def test_an_exotic_value_never_reaches_the_decoder_code(payload):
    got = decode(payload)
    assert not got.ok and got.error


def test_a_detail_screen_decodes_with_its_back():
    page = {"ui": 1, "title": "Ratatouille", "back": {"screen": "liste", "params": {"rayon": "Frais"}, "label": "Liste"},
            "blocks": [{"type": "text", "text": "Couper les légumes."}]}
    got = decode(page, screen=RECETTE)
    assert got.ok and got.page["back"] == {"screen": "liste", "params": {"rayon": "Frais"}, "label": "Liste"}
    page["blocks"].append({"type": "form", "action": "ajouter"})  # une action d'un autre écran
    assert "l'écran « recette » ne déclare pas l'action « ajouter »" in decode(page, screen=RECETTE).error


def test_the_guide_says_every_block_and_every_cell():
    said = guide.topic("composants")  # le texte de sa voix, et ses morceaux : les tables du décodeur
    for kind in (*kit.BLOCK_SHAPES, *kit.CELL_SHAPES):
        assert f"- {kind}" in said
    assert "int(time.time() * 1000)" in said and "check-circle" in said


@pytest.mark.parametrize("month", ["2026-13", "2026-00", "2026-11\n", "26-11"])
def test_a_calendar_month_is_a_real_month_and_nothing_more(month):
    page = {"ui": 1, "blocks": [{"type": "calendar", "month": month}]}
    got = decode(page)
    assert not got.ok and "un mois AAAA-MM" in got.error
    assert decode({"ui": 1, "blocks": [{"type": "calendar", "month": "2026-12"}]}).ok
