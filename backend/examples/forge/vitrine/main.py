"""vitrine — tous les blocs qu'un écran peut montrer, sur l'exemple d'un potager (ADR 0322).

C'est l'exemple livré avec la Forge : on le lit pour écrire ses propres écrans (forge_help interface, forge_help
composants). Chaque écran rend {"ui": 1, "blocks": [...]} ; chaque geste nomme une action de son écran. Les tâches
sont rangées par personne (api.user["key"]) : chacun a les siennes.
"""

import time

PLANTS = [
    {"nom": "Tomates", "etat": "à récolter", "eau": 2, "sante": 0.9, "icone": "leaf", "couleur": "red"},
    {"nom": "Courgettes", "etat": "en fleurs", "eau": 1, "sante": 0.7, "icone": "leaf", "couleur": "green"},
    {"nom": "Basilic", "etat": "à arroser", "eau": 0, "sante": 0.3, "icone": "droplet", "couleur": "teal"},
    {"nom": "Potimarrons", "etat": "à récolter", "eau": 3, "sante": 0.8, "icone": "basket", "couleur": "orange"},
]
TONS = {"à arroser": "danger", "en fleurs": "ok", "à récolter": "warn"}
JOUR = 86_400_000


def _maintenant():
    return int(time.time() * 1000)


def _image(cle):
    return "https://picsum.photos/seed/" + cle + "/640/400"


def _taches(api):
    return api.kv_get("taches:" + api.user["key"], [])


def screen_accueil(api, params):
    a_arroser = [p for p in PLANTS if p["etat"] == "à arroser"]
    return {"ui": 1, "subtitle": "le potager de " + api.user["name"],
            "actions": [{"label": "Arroser le basilic", "icon": "droplet", "style": "primary", "action": "arroser",
                         "args": {"plant": "Basilic"}}],
            "blocks": [
                {"type": "hero", "icon": "leaf", "kicker": "Potager · novembre", "title": "Bonjour " + api.user["name"],
                 "text": str(len(a_arroser)) + " plant à arroser cette semaine. Le gel est annoncé jeudi.",
                 "stats": [{"value": len(PLANTS), "label": "plants"}, {"value": "31 kg", "label": "récoltés"}],
                 "progress": {"value": 3, "max": 4, "text": "3/4", "label": "arrosés"},
                 "actions": [{"label": "Les tâches", "icon": "list-check", "href": {"screen": "listes"}}]},
                {"type": "stats", "items": [
                    {"label": "Récoltes", "value": 31, "unit": "kg", "icon": "basket",
                     "delta": {"text": "18 %", "dir": "up"}, "spark": [2, 4, 3, 6, 5, 8, 7, 9]},
                    {"label": "Eau", "value": 412, "unit": "L", "icon": "droplet", "color": "cyan",
                     "delta": {"text": "9 %", "dir": "down", "tone": "ok"}, "sub": "ce mois"},
                    {"label": "Plants", "value": len(PLANTS), "icon": "leaf", "progress": 0.75},
                    {"label": "Alertes", "value": 1, "icon": "alert", "tone": "warn", "sub": "gel jeudi"}]},
                {"type": "grid", "columns": 3, "items": [
                    {"type": "card", "style": "outline", "title": "Le basilic a soif", "icon": "droplet",
                     "badge": {"text": "urgent", "tone": "danger"},
                     "items": [{"type": "text", "text": "Arrosé il y a **trois jours**."}],
                     "actions": [{"label": "Arroser", "icon": "droplet", "action": "arroser", "args": {"plant": "Basilic"}}]},
                    {"type": "card", "style": "tint", "color": "orange", "title": "Potimarrons", "icon": "basket",
                     "items": [{"type": "progress", "value": 6, "max": 8, "label": "Récoltés", "text": "6 sur 8"}]},
                    {"type": "card", "style": "fill", "color": "teal", "title": "Gel jeudi", "icon": "thermometer",
                     "items": [{"type": "text", "text": "Jusqu'à −3 °C : pense au voile."}]}]},
                {"type": "split", "side_width": "md",
                 "main": [{"type": "chart", "kind": "area", "title": "Récoltes cumulées", "unit": "kg",
                           "x": ["juin", "juil.", "août", "sept.", "oct.", "nov."],
                           "series": [{"label": "Potager", "values": [1, 5, 13, 22, 28, 31]},
                                      {"label": "Prévu", "values": [2, 6, 12, 20, 26, 30], "color": "slate",
                                       "dash": True}]}],
                 "side": [{"type": "note", "tone": "accent", "icon": "sparkle", "title": "Une idée",
                           "text": "Pailler les fraisiers ce week-end.",
                           "actions": [{"label": "En parler", "href": {"chat": "Comment pailler les fraisiers ?"}}]}]},
            ]}


def screen_listes(api, params):
    q = (params.get("q") or "").lower()
    plants = [p for p in PLANTS if (not params.get("etat") or p["etat"] == params["etat"]) and q in p["nom"].lower()]
    taches = _taches(api)
    return {"ui": 1, "subtitle": str(len(plants)) + " plants",
            "actions": [{"label": "Noter une tâche", "icon": "plus", "style": "primary", "action": "noter", "form": True}],
            "blocks": [
                {"type": "tabs", "items": [
                    {"key": "plants", "label": "Plants", "icon": "leaf", "count": len(plants), "items": [
                        {"type": "list", "style": "rows", "empty": "Aucun plant ne correspond", "items": [
                            {"title": p["nom"], "subtitle": "arrosé il y a " + str(p["eau"]) + " j",
                             "lead": {"icon": p["icone"], "color": p["couleur"]},
                             "badges": [{"text": p["etat"], "tone": TONS[p["etat"]]}],
                             "meter": {"ratio": p["sante"], "text": str(round(p["sante"] * 100)) + " %"},
                             "href": {"screen": "plant", "params": {"nom": p["nom"]}}} for p in plants]}]},
                    {"key": "taches", "label": "Mes tâches", "icon": "list-check", "count": len(taches), "items": [
                        {"type": "form", "action": "noter", "layout": "inline"},
                        {"type": "list", "style": "compact", "empty": "Rien à faire.", "items": [
                            {"title": t["texte"], "meta": t.get("pour") or "",
                             "check": {"action": "cocher", "args": {"id": t["id"]}, "on": t["fait"]}} for t in taches]},
                        {"type": "buttons", "items": [{"label": "Oublier les tâches faites", "icon": "trash",
                                                       "style": "plain", "action": "oublier", "form": True}]}]},
                    {"key": "fil", "label": "Le fil", "icon": "clock", "items": [
                        {"type": "list", "style": "feed", "items": [
                            {"title": "Deux kilos de tomates", "subtitle": "dimanche, dans la serre",
                             "text": "Les dernières de la saison : à mettre en sauce avant mardi.",
                             "lead": {"image": _image("tomates")}, "badges": [{"text": "récolte", "tone": "ok"}]},
                            {"title": "Le gel arrive", "subtitle": "jeudi soir",
                             "text": "Jusqu'à −3 °C. Rentrer les géraniums, pailler les fraisiers.",
                             "lead": {"value": -3, "label": "°C", "color": "blue"}}]}]}]},
                {"type": "table", "title": "Les plants", "columns": [
                    "Plant", {"key": "eau", "label": "Arrosé", "align": "num"}, "État", "Santé", "Vu", "Par"],
                 "rows": [{"cells": [p["nom"], str(p["eau"]) + " j", {"kind": "badge", "text": p["etat"],
                                                                      "tone": TONS[p["etat"]]},
                                     {"kind": "meter", "ratio": p["sante"]},
                                     {"kind": "when", "at": _maintenant() - (p["eau"] + 1) * JOUR},
                                     {"kind": "avatar", "text": api.user["name"]}],
                           **({"tone": "danger"} if p["etat"] == "à arroser" else {})} for p in plants]},
                {"type": "timeline", "title": "Les derniers jours", "items": [
                    {"at": _maintenant() - JOUR // 2, "title": "Arrosage fait", "text": "12 litres", "icon": "droplet",
                     "tone": "info"},
                    {"at": _maintenant() - JOUR, "title": "Récolte : 2 kg de tomates", "icon": "check", "tone": "ok"},
                    {"at": _maintenant() - 3 * JOUR, "title": "Semis de mâche"}]},
                {"type": "tags", "title": "État", "items": [
                    {"text": "Tous", "on": not params.get("etat"), "href": {"screen": "listes"}}] + [
                    {"text": e, "tone": TONS[e], "on": params.get("etat") == e,
                     "href": {"screen": "listes", "params": {"etat": e}}} for e in TONS]},
            ]}


def screen_plant(api, params):
    p = next((p for p in PLANTS if p["nom"] == params.get("nom")), None)
    if p is None:
        return {"ui": 1, "title": "Plant", "blocks": [{"type": "empty", "icon": "search", "title": "Ce plant n'existe pas",
                                                      "action": {"label": "Les plants", "href": {"screen": "listes"}}}]}
    return {"ui": 1, "title": p["nom"], "back": {"screen": "listes", "label": "Les plants"}, "blocks": [
        {"type": "hero", "style": "cover", "image": _image(p["nom"].lower()), "kicker": p["etat"], "title": p["nom"]},
        {"type": "facts", "columns": 2, "items": [
            {"label": "État", "value": {"kind": "badge", "text": p["etat"], "tone": TONS[p["etat"]]}},
            {"label": "Arrosé", "value": "il y a " + str(p["eau"]) + " j", "icon": "droplet"},
            {"label": "Santé", "value": {"kind": "meter", "ratio": p["sante"]}},
            {"label": "Fiche", "value": {"kind": "link", "text": "en savoir plus",
                                         "href": {"url": "https://fr.wikipedia.org/wiki/" + p["nom"]}}}]}]}


def screen_chiffres(api, params):
    mois = ["juin", "juil.", "août", "sept.", "oct.", "nov."]
    jours = {"2026-11-%02d" % j: {"level": j % 5, "label": str(j % 5 * 3)} for j in range(1, 29, 2)}
    return {"ui": 1, "blocks": [
        {"type": "stats", "style": "inline", "items": [
            {"label": "Semis", "value": 14}, {"label": "Levés", "value": 11, "tone": "ok"},
            {"label": "Perdus", "value": 3, "tone": "danger"}, {"label": "Taux de levée", "value": "79 %"}]},
        {"type": "grid", "columns": 2, "items": [
            {"type": "chart", "kind": "line", "title": "Température", "unit": "°C", "x": mois,
             "series": [{"label": "Maximale", "values": [24, 28, 29, 23, 17, 11], "color": "orange"},
                        {"label": "Minimale", "values": [13, 16, 17, 12, 8, 3], "color": "blue"}]},
            {"type": "chart", "kind": "bars", "title": "Pluie", "unit": "mm", "x": mois, "mark": 5,
             "series": [{"label": "2026", "values": [42, 18, 25, 61, 88, 74], "color": "cyan"},
                        {"label": "2025", "values": [55, 30, 12, 48, 70, 92], "color": "slate"}]},
            {"type": "chart", "kind": "stack", "title": "Récoltes par famille", "unit": "kg", "x": mois,
             "series": [{"label": "Fruits", "values": [0, 2, 5, 4, 2, 0], "color": "red"},
                        {"label": "Légumes", "values": [1, 2, 3, 5, 4, 3]}]},
            {"type": "chart", "kind": "donut", "title": "La parcelle", "unit": "m²", "center_label": "cultivés",
             "series": [{"label": "Légumes", "values": [11]}, {"label": "Aromatiques", "values": [3], "color": "teal"},
                        {"label": "Allées", "values": [6], "color": "slate"}]}]},
        {"type": "grid", "columns": 3, "items": [
            {"type": "progress", "value": 86, "max": 120, "label": "Budget graines", "text": "86 € sur 120 €"},
            {"type": "progress", "style": "ring", "value": 7, "max": 12, "text": "7/12", "label": "Arrosés",
             "color": "cyan"},
            {"type": "progress", "style": "steps", "value": 3, "max": 5, "label": "Du semis à la récolte"}]},
        {"type": "calendar", "month": "2026-11", "today": "2026-11-28", "legend": ["peu", "beaucoup"], "days": jours},
    ]}


def screen_textes(api, params):
    return {"ui": 1, "blocks": [
        {"type": "split", "main": [
            {"type": "text", "style": "title", "icon": "leaf", "text": "Le potager en novembre"},
            {"type": "text", "style": "lead", "text": "Le mois où l'on prépare plus qu'on ne récolte."},
            {"type": "text", "text": "Il reste à **pailler** les fraisiers et à semer la *mâche* :\n- avant le "
                                     "premier gel ;\n- sur un sol encore tiède.\nLe détail est sur "
                                     "[un site de jardinage](https://fr.wikipedia.org/wiki/Potager)."},
            {"type": "text", "style": "quote", "text": "À la Sainte-Catherine, tout bois prend racine."},
            {"type": "text", "style": "caption", "text": "Relevé le 25 novembre."}],
         "side": [{"type": "note", "tone": t, "text": "Un encadré « " + t + " »."} for t in
                  ("info", "ok", "warn", "danger", "accent", "muted")]},
        {"type": "divider", "label": "les images"},
        {"type": "gallery", "columns": 4, "ratio": "square", "items": [
            {"src": _image(p["nom"].lower()), "title": p["nom"], "subtitle": p["etat"],
             "href": {"screen": "plant", "params": {"nom": p["nom"]}}} for p in PLANTS]},
        {"type": "image", "src": _image("jardin"), "ratio": "banner", "caption": "Le jardin, vu de la serre."},
    ]}


def screen_gestes(api, params):
    return {"ui": 1, "blocks": [
        {"type": "buttons", "items": [
            {"label": "Primaire", "style": "primary", "action": "recolter", "form": True},
            {"label": "Doux", "icon": "basket", "action": "recolter", "form": True},
            {"label": "Simple", "style": "plain", "href": {"screen": "accueil"}},
            {"label": "Dangereux", "style": "danger", "icon": "trash", "href": {"screen": "listes"}},
            {"icon": "refresh", "hint": "Actualiser", "style": "plain", "href": {"screen": "gestes"}}]},
        {"type": "section", "title": "Un formulaire posé dans l'écran", "icon": "form",
         "description": "Ses champs sont ceux du manifeste ; l'hôte les vérifie avant d'appeler l'app.",
         "items": [{"type": "form", "action": "recolter", "title": "Noter une récolte"}]},
        {"type": "empty", "icon": "basket", "title": "Pas encore de récolte cette semaine",
         "text": "Quand il n'y a rien à montrer : une icône, un titre, un mot, un geste.",
         "action": {"label": "Noter une récolte", "icon": "plus", "style": "primary", "action": "recolter",
                    "form": True}},
    ]}


def action_accueil_arroser(api, data):
    return {"ok": True, "message": data["plant"] + " arrosé."}


def action_listes_noter(api, data):
    taches = _taches(api)
    n = max([t["id"] for t in taches] + [0]) + 1
    taches.append({"id": n, "texte": data["texte"], "pour": data.get("pour") or "", "fait": False})
    api.kv_set("taches:" + api.user["key"], taches[-100:])
    return {"ok": True, "message": "Tâche notée."}


def action_listes_cocher(api, data):
    taches = _taches(api)
    for t in taches:
        if t["id"] == data["id"]:
            t["fait"] = bool(data["on"])
    api.kv_set("taches:" + api.user["key"], taches)
    return {"ok": True, "message": ""}


def action_listes_oublier(api, data):
    api.kv_set("taches:" + api.user["key"], [t for t in _taches(api) if not t["fait"]])
    return {"ok": True, "message": "Les tâches faites sont oubliées."}


def action_gestes_recolter(api, data):
    return {"ok": True, "message": str(data["poids"]) + " kg de " + data["plant"].lower() + " notés.",
            "go": {"screen": "chiffres"}}
