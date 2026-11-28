"""L'interface d'une app de la Forge, telle que la relecture la lit (ADR 0322) : ses écrans, leurs actions et leurs
champs, ce qu'elle refuse en le disant au chemin près, et ce que le port en garde pour les clients."""

from __future__ import annotations

import pytest

from mika.adapters.forge.manifest import coherence, read_manifest, signatures
from mika.ports import forge_kit
from mika.ports.forge import interface_spec, ui_dump, ui_load
from mika.ports.forge_args import arg_specs, check_args

SHOP = """
title: Courses
interface:
  icon: cart
  color: green
  nav: bar
  screens:
    - key: liste
      label: Liste
      icon: list-check
      group: La maison
      params: [{key: rayon, label: Rayon, kind: select, choices: [Frais, Épicerie]}]
      actions:
        - key: ajouter
          label: Ajouter un article
          icon: plus
          submit: Ajouter
          fields:
            - {key: nom, type: text, label: Article, required: true, max_length: 60, placeholder: "Lait…", wide: true}
            - {key: poids, type: number, label: Poids, unit: kg, min: 0, group: Détail}
            - {key: jour, type: date, label: Pour le, default: 2026-11-28}
        - {key: vider, label: Tout vider, danger: true, confirm: "Tout retirer ?"}
    - key: recette
      label: Recette
      parent: liste
      params: [{key: id, label: Recette}]
"""
SHOP_CODE = """
def screen_liste(api, params):
    return {"ui": 1, "blocks": []}
def screen_recette(api, params):
    return {"ui": 1, "blocks": []}
def action_liste_ajouter(api, data):
    return {"ok": True, "message": "ajouté"}
def action_liste_vider(api, data):
    return {"ok": True, "message": "vidé"}
"""


def manifest(extra: str) -> tuple[dict, list[str]]:
    return read_manifest("title: Essai\n" + extra)


def test_an_interface_is_read_with_its_screens_actions_and_fields():
    m, problems = read_manifest(SHOP)
    assert problems == []
    iface = m["interface"]
    assert (iface["icon"], iface["color"], iface["nav"]) == ("cart", "green", "bar")
    liste, recette = iface["screens"]
    assert liste["function"] == "screen_liste" and liste["group"] == "La maison" and liste["parent"] == ""
    assert recette["parent"] == "liste"
    ajouter = liste["actions"][0]
    assert ajouter["function"] == "action_liste_ajouter" and ajouter["icon"] == "plus" and ajouter["submit"] == "Ajouter"
    nom, poids, jour = ajouter["fields"]
    assert nom["placeholder"] == "Lait…" and nom["wide"] is True
    assert poids["unit"] == "kg" and poids["group"] == "Détail"
    assert jour["type"] == "date" and jour["default"] == "2026-11-28"  # YAML lit un jour : il reste un texte


def test_an_app_without_interface_has_none():
    m, problems = manifest("schedule: manual\n")
    assert problems == [] and m["interface"] is None


@pytest.mark.parametrize(("extra", "expected"), [
    ("interface: {color: rose, screens: [{key: a}]}\n", "couleur inconnue « rose »"),
    ("interface: {icon: licorne, screens: [{key: a}]}\n", "icône inconnue « licorne »"),
    ("interface: {nav: drawer, screens: [{key: a}]}\n", "« nav » inconnu « drawer »"),
    ("interface: {screens: []}\n", "interface.screens : une liste de 1 à 16 écrans"),
    ("interface: {screens: [{key: a}, {key: a}]}\n", "écran en double"),
    ("interface: {screens: [{key: a, parent: b}]}\n", "« parent » nomme un écran qui n'existe pas : « b »"),
    ("interface: {screens: [{key: a, parent: b}, {key: b, parent: a}]}\n", "« parent » tourne en rond"),
    ("interface: {screens: [{key: a, couleur: rouge}]}\n", "option(s) inconnue(s) : couleur"),
    ("interface: {screens: [{key: a, actions: [{key: x, fields: [{key: n, type: text, unit: kg}]}]}]}\n",
     "« unit » ne va qu'avec un nombre"),
    ("interface: {screens: [{key: a, actions: [{key: x, fields: [{key: j, type: date, default: demain}]}]}]}\n",
     "« default » doit être un jour AAAA-MM-JJ"),
    ("interface: {screens: [{key: a, actions: [{key: x, icon: fusée}]}]}\n", "icône inconnue « fusée »"),
])
def test_an_invalid_interface_is_refused_in_french_naming_the_place(extra, expected):
    _, problems = manifest(extra)
    assert any(expected in p for p in problems), problems


def test_a_view_action_keeps_its_closed_keys():
    """Ce qu'une action d'écran dit en plus (son icône, son bouton, l'unité d'un champ) ne va pas à une vue."""
    _, problems = manifest("views: [{key: v, actions: [{key: a, icon: plus, fields: [{key: n, type: int, unit: kg}]}]}]\n")
    assert any("option(s) inconnue(s) : icon" in p for p in problems), problems
    _, problems = manifest("views: [{key: v, actions: [{key: a, fields: [{key: n, type: int, unit: kg}]}]}]\n")
    assert any("option(s) inconnue(s) : unit" in p for p in problems), problems


def test_a_screen_cannot_share_a_key_or_a_function_with_a_view():
    _, problems = manifest("views: [{key: liste}]\ninterface: {screens: [{key: liste}]}\n")
    assert any("une vue a déjà cette clé" in p for p in problems), problems
    _, problems = manifest("views: [{key: a_b, actions: [{key: c}]}]\n"
                           "interface: {screens: [{key: a, actions: [{key: b_c}]}]}\n")
    assert any("donneraient la même fonction action_a_b_c" in p for p in problems), problems


def test_the_navigation_holds_eight_screens_and_needs_one():
    many = ", ".join(f"{{key: e{i}}}" for i in range(9))
    _, problems = manifest(f"interface: {{screens: [{many}]}}\n")
    assert any("8 écrans au plus sans « parent »" in p for p in problems), problems
    details = ", ".join(f"{{key: d{i}, parent: e0}}" for i in range(7))
    _, problems = manifest(f"interface: {{screens: [{{key: e0}}, {details}]}}\n")
    assert problems == []


def test_each_screen_and_screen_action_needs_its_function_with_its_signature():
    m, _ = read_manifest(SHOP)
    _, functions = signatures("def screen_liste(api):\n    return {}\n")
    said = coherence(m, functions)
    assert any("screen_liste doit accepter 2 arguments" in p for p in said), said
    assert any("l'écran « recette » est déclaré sans fonction screen_recette(api, params)" in p for p in said), said
    assert any("l'action « ajouter » de l'écran « liste » est déclarée sans fonction action_liste_ajouter" in p
               for p in said), said
    _, functions = signatures(SHOP_CODE)
    assert coherence(m, functions) == []


def test_a_screen_function_alone_is_an_expected_function():
    problems, _ = signatures("def screen_liste(api, params):\n    return {}\n")
    assert problems == []


def test_the_date_type_is_checked_by_the_host_like_every_argument():
    specs = arg_specs([{"key": "jour", "type": "date", "required": True}])
    assert check_args(specs, {"jour": "2026-11-28"}) == ({"jour": "2026-11-28"}, {})
    for bad in ("28/11/2026", "2026-02-31", "demain"):
        _, errors = check_args(specs, {"jour": bad})
        assert errors == {"jour": "un jour AAAA-MM-JJ est attendu"}, bad


def test_the_port_keeps_the_interface_and_says_it_to_clients():
    m, _ = read_manifest(SHOP)
    iface = interface_spec(m["interface"])
    assert iface is not None and iface.first is not None and iface.first.key == "liste"
    ajouter = iface.screen("liste").action("ajouter")
    assert [s.key for s in ajouter.specs] == ["nom", "poids", "jour"]
    assert ajouter.json()["fields"][1] == {"key": "poids", "type": "number", "label": "Poids", "unit": "kg",
                                           "group": "Détail", "min": 0}
    assert iface.screen("recette").json() == {"key": "recette", "label": "Recette", "parent": "liste"}
    ui = ui_load(ui_dump([], [], (), (), m["interface"]))
    assert ui.interface == iface


def test_the_closed_sets_are_those_of_the_validated_mockups():
    assert len(forge_kit.COLORS) == 12 and len(forge_kit.TONES) == 6 and len(forge_kit.ICONS) == 135
    assert "pink" not in forge_kit.COLORS and "mika" not in forge_kit.COLORS  # le rose reste à elle
    assert not forge_kit.known(["cart"], forge_kit.ICONS)  # une valeur qui n'est pas un texte n'est jamais connue
