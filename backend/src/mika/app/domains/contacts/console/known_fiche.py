"""La fiche de l'annuaire d'une personne qu'elle connaît seulement, dessinée (ADR 0359) : ce que la fiche d'un contact
(``subject``) y ajoute ou y change — elle lui passe ce qu'elle a déjà lu.

- **L'en-tête** : « dans sa mémoire » à côté de « connue de loin » dès qu'un élément actif la concerne ; le lien de ses
  identifiants compte ses clés (« 3 clés · WhatsApp, 2 noms racontés »), puis ses autres moyens de communication.
- **La vue d'ensemble** : la bande de chiffres (dans sa mémoire, dans son entourage, ses clés, messages lus, fois
  racontée) ; à gauche « Ce qu'elle sait de X », son dernier avis sur elle (« son avis », ADR 0361) puis ses trois
  éléments les plus récents (``knowing``), et dessous ce que
  ses profils et ses derniers messages en disent quand il y en a ; à droite ses clés en une ligne chacune, où elle la
  voit, de qui c'est le contact ; puis son entourage en pleine largeur (la carte de la fiche d'une personne,
  ``app/handmade/person/knowledge.py``, sur sa racine).
- **Ce qui l'identifie** : ses clés en tuiles (``keys``), puis ses autres moyens de communication comme avant (leurs
  tuiles et « Détacher » de l'annuaire), ses noms, ce qui est tenu à part.
- **Ce qu'elle en sait** : ses chiffres, ses trois listes paginées — « Ce qu'elle en pense », ses avis, en tête de la
  colonne de droite s'il y en a —, ses promesses et ce qu'elle a menti s'il y en a, puis ce que ses derniers messages
  en disent.

Une fiche dont la racine est quelqu'un qui lui parle (la collecte ne l'a pas encore reliée) garde sa forme d'avant,
sous un bandeau qui le dit.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from markupsafe import Markup

from mika.app.domains.contacts.console.directory import Accounts, contact_url, place_name
from mika.app.domains.contacts.console.keys import apart_of, keys_of, other_ids, views_of
from mika.app.domains.contacts.console.knowing import (
    counts_of,
    extras,
    latest_view,
    lists,
    overview,
    per_key,
    read,
)
from mika.app.domains.contacts.console.known import Known
from mika.app.handmade import Look
from mika.app.handmade.person.common import Who
from mika.app.handmade.person.knowledge import circle, name_of
from mika.inspector.ui import Forms, env
from mika.kernel.inspect import plural
from mika.plugins.contacts.inspect import KIND_WORDS, app_word
from mika.ports.contacts import PHONE_APP, ContactSheet, sender_digest
from mika.vocab.people import PHONE_PREFIX
from mika.vocab.words import elided


def total(got: Mapping[str, Sequence[Any]]) -> int:
    return sum(len(items) for items in got.values())


def head(look: Look, known: Known, h: dict[str, Any], got: Mapping[str, Sequence[Any]]) -> dict[str, Any]:
    """L'en-tête d'une personne qu'elle connaît seulement : « dans sa mémoire », et ses clés en lien."""
    sheet = known.sheet
    tags = list(h["tags"])
    if total(got):
        tags.insert(1, {"text": "dans sa mémoire", "cls": "mem", "href": contact_url(sheet.id, "savoir")})
    apps = []
    for key in known.mine:
        if key.startswith(PHONE_PREFIX):
            found = next((i for i in sheet.identifiers if i.kind == PHONE_APP
                          and i.value.split(":", 1)[-1] == sender_digest(key)), None)
            apps.append(app_word(found.value) if found is not None else "téléphone")
    told = sum(1 for k in known.mine if not k.startswith(PHONE_PREFIX))
    kinds = [*dict.fromkeys(apps), *([plural(told, "nom raconté", "noms racontés")] if told else [])]
    keys = plural(len(known.mine), "clé", "clés") + (f" · {', '.join(kinds)}" if kinds else "")
    links = [{"text": keys, "href": contact_url(sheet.id, "identifiants")}]
    others = [i for i in other_ids(sheet) if not i.generic]
    if others:
        words = list(dict.fromkeys(KIND_WORDS.get(i.kind, i.kind) for i in others))
        links.append({"text": plural(len(others), "moyen de communication", "moyens de communication")
                      + f" · {', '.join(words)}", "href": contact_url(sheet.id, "identifiants")})
    links += h["links"][1:]
    return {**h, "tags": tags, "links": links}


def key_lines(look: Look, acc: Accounts, tiles: Sequence[dict[str, Any]], sheet: ContactSheet,
              shown: Any) -> list[dict[str, str]]:
    """Ses clés sur la vue d'ensemble, une ligne chacune (sorte, valeur, d'où, qui l'a reliée), puis ses autres
    moyens de communication."""
    out = []
    for t in tiles:
        if t["phone"]:
            where = ", ".join(w.split(" · ")[0] for w in t["where"]) or "sans fiche dans l'annuaire"
        else:
            where = ("par " + ", ".join(t["by"])) if t["by"] else "sans fiche dans l'annuaire"
        out.append({"k": t["short"], "v": t["value"], "m": " · ".join(filter(None, (where, t["how"])))})
    for i in other_ids(sheet):
        if not i.generic:
            out.append({"k": KIND_WORDS.get(i.kind, i.kind), "v": shown(i),
                        "m": ", ".join(dict.fromkeys(place_name(acc, (x.source, x.account)) for x in i.sightings))})
    return out


def overview_context(look: Look, acc: Accounts, port: Any, known: Known, c: dict[str, Any], *, read_n: int,
                     told_n: int, shown: Any) -> dict[str, Any]:
    """Ce que la vue d'ensemble d'une personne qu'elle connaît seulement ajoute à celle d'un contact (``c``)."""
    sheet = known.sheet
    got = read(look, known)
    tiles = keys_of(look, acc, port, known, per_key(known, got), dated=False)
    under = {t["key"]: t["under"] for t in tiles}
    name = sheet.name or name_of(look, known.root)
    entourage = circle(look, Who(known.root, name, (), known.held))
    memory = total(got)
    figures = [{"n": memory, "text": "dans sa mémoire", "href": contact_url(sheet.id, "savoir")}]
    if entourage["count"]:
        figures.append({"n": entourage["count"], "text": "dans son entourage", "href": "#person-circle-title"})
    figures.append({"n": len(known.mine), "text": "clés réunies" if len(known.mine) > 1 else "clé",
                    "href": contact_url(sheet.id, "identifiants")})
    if read_n:
        figures.append({"n": read_n, "text": "messages lus", "href": contact_url(sheet.id, "vues")})
    if told_n:
        figures.append({"n": told_n, "text": "fois racontée", "href": contact_url(sheet.id, "vues")})
    # ses noms sont dans « Ce qui l'identifie » : la carte de ses profils n'en garde que le poste, le service…
    profile = [(k, v) for k, v in c.get("known", ()) if k != "ses noms"]
    return {**c, "mind": True, "known": profile, "figures": figures, "memory": overview(look, known, got, under),
            "memory_view": latest_view(look, got, name), "memory_count": memory, "memory_href": contact_url(sheet.id, "savoir"),
            "key_lines": key_lines(look, acc, tiles, sheet, shown), "circle": entourage,
            "circle_of": elided(name, "de")}


def keys_tab(look: Look, acc: Accounts, port: Any, known: Known, query: Mapping[str, str], forms: Any, *,
             other_tiles: Sequence[dict[str, Any]], names: Sequence[dict[str, Any]], org: Any,
             store: Any) -> Markup:
    """« Ce qui l'identifie » d'une personne qu'elle connaît seulement : ses clés, ses autres moyens de
    communication, ses noms, ce qui est tenu à part."""
    sheet = known.sheet
    csrf = forms.csrf if isinstance(forms, Forms) else ""
    back = contact_url(sheet.id, "identifiants")
    tiles = keys_of(look, acc, port, known, per_key(known, read(look, known)), back=back, csrf=csrf)
    apart = apart_of(look, acc, port, known, back=back, csrf=csrf, store=store)
    joined = sum(1 for t in tiles if t["how"] == "reliée par l'annuaire, d'office")
    by_hand = sum(1 for t in tiles if t["how"] == "reliée par un opérateur")
    counts = [(len(tiles), "clé de sa mémoire" if len(tiles) < 2 else "clés de sa mémoire"),
              (joined, "reliée d'office" if joined < 2 else "reliées d'office"),
              (by_hand, "reliée par un opérateur" if by_hand < 2 else "reliées par un opérateur"),
              (len(apart), "tenue à part" if len(apart) < 2 else "tenues à part")]
    if other_tiles:
        counts.append((len(other_tiles), "moyen de communication" if len(other_tiles) < 2
                       else "moyens de communication"))
    counts = counts[:1] + [c for c in counts[1:] if c[0]]  # un chiffre nul ne dit rien
    return Markup(env.get_template("handmade/personnes/cles.html").render(
        counts=counts, tiles=tiles, others=other_tiles, names=names, org=org, apart=apart))


def memory_tab(look: Look, acc: Accounts, port: Any, known: Known, query: Mapping[str, str],
               knows: Mapping[str, Any] | None = None) -> Markup:
    """« Ce qu'elle en sait » d'une personne qu'elle connaît seulement : ses chiffres, ses trois listes, puis ce
    qu'elle a tiré de ses derniers messages (``knows``, ce que ``subject.knows_context`` en lit), s'il y en a."""
    got = read(look, known)
    under = {k: v["under"] for k, v in views_of(look, acc, port, known).items()}
    name = known.sheet.name or name_of(look, known.root)
    n = len(known.mine)
    return Markup(env.get_template("handmade/personnes/memoire.html").render(
        counts=counts_of(look, got), cards=lists(look, known, got, under, query, extras(look, known)),
        of=elided(name, "de"),
        keys="sa clé" if n < 2 else f"ses {n} clés", knows=knows))


def counts(look: Look, known: Known) -> dict[str, int]:
    """Le compte de ses onglets : ses clés et ses autres identifiants, ce que sa mémoire en garde."""
    return {"identifiants": len(known.mine) + len(other_ids(known.sheet)), "savoir": total(read(look, known))}


__all__ = ["counts", "head", "keys_tab", "memory_tab", "overview_context", "total"]
