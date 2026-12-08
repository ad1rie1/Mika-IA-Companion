"""Les clés d'une personne qu'elle connaît seulement, sur sa fiche de l'annuaire (ADR 0359) : celles sous lesquelles
sa mémoire la connaît — un expéditeur du téléphone, un nom qu'on lui a raconté —, ce qui les a reliées, ce qui en est
tenu à part, et les deux gestes qui passent par l'identité.

- **Une clé** se dit par sa sorte (l'appli du téléphone, « Nom raconté »), sa valeur (le nom que le téléphone écrit, le
  nom tel qu'on l'a dit), où elle l'a vue, depuis quand, combien d'éléments de sa mémoire la concernent, et pourquoi
  ce qu'elle en sait reste à qui le lui a confié ou montré (ADR 0120). La racine est « la clé à laquelle les autres se
  rattachent » ; une autre dit qui l'a reliée — l'annuaire, d'office (``identity.joined``), ou un opérateur (le
  journal ne garde pas son compte) — et quand (le dernier ``identity.name_bound`` de la clé).
- **« Détacher »** une clé passe par l'identité (``identity.denommer`` : sujet, ce à quoi la clé est reliée ; ``key``,
  la clé) et demande confirmation en disant ce qui part avec elle ; l'annuaire suit (ADR 0355). Jamais la racine, ni
  une clé du téléphone qui partage son identifiant avec une autre (l'annuaire ne saurait pas les séparer).
- **« Tenues à part »** se lisent dans les deux sens (``dismissed``, comme ``held_apart``) : une clé détachée par un
  opérateur, une suggestion écartée ; « Relier de nouveau » (``identity.reunir``) seulement pour une clé détachée
  restée libre. Les clés de la fiche qui mènent à une autre personne s'y disent aussi : l'annuaire va suivre.

Les formulaires sont écrits à la main (champs cachés, le jeton de la page) : leurs actions sont celles d'une fiche de
l'identité, pas de celle-ci.
"""

from __future__ import annotations

import secrets
from collections.abc import Mapping, Sequence
from typing import Any

from mika.app.domains.contacts.console.directory import Accounts, contact_url, place_name
from mika.app.domains.contacts.console.known import Known, memo
from mika.app.handmade import Look
from mika.app.handmade.person.knowledge import NAMELESS, name_of
from mika.app.handmade.subjects.parts import safely
from mika.contracts import identity as identity_c
from mika.faculties.identity.faculty import aliases_of
from mika.faculties.identity.inspect import known_exists
from mika.inspector.ui import PREFIX
from mika.kernel.inspect import plural
from mika.plugins.contacts.inspect import app_word
from mika.ports.contacts import (
    OPAQUE_KINDS,
    PHONE_APP,
    PHONE_SOURCE,
    TOLD,
    TOLD_NAME,
    ContactSheet,
    Identifier,
    key_identifiers,
    sender_digest,
    subject_aliases,
)
from mika.vocab.people import PHONE_PREFIX, is_known_only, key_rank, known_label, named_label
from mika.vocab.words import elided

#: les deux gestes de l'identité que la fiche écrit à la main
DETACH, UNITE = "identity.denommer", "identity.reunir"
#: les liaisons d'une clé relues dans le journal, au plus (« Reliée … il y a 2 j »)
BOUND_READ = 20


def names(items: Sequence[str]) -> str:
    """« adrien », « adrien et Bea », « adrien, Bea et Karim »."""
    items = list(dict.fromkeys(i for i in items if i))
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " et " + items[-1] if items else ""


def holder_of(port: Any, sheet: ContactSheet, key: str) -> tuple[ContactSheet | None, Identifier | None]:
    """La fiche et l'identifiant de l'annuaire qui tiennent cette clé : sur cette fiche d'abord, sinon sur celle qui
    la tient ; (``None``, ``None``) : aucune (un nom confié en secret n'a pas de fiche)."""
    phone = key.startswith(PHONE_PREFIX)
    digest = sender_digest(key)

    def match(i: Identifier) -> bool:
        return i.value.split(":", 1)[-1] == digest if phone and i.kind == PHONE_APP else \
            not phone and i.kind == TOLD_NAME and i.value == key

    found = next((i for i in sheet.identifiers if match(i)), None)
    if found is not None or port is None:
        return (sheet, found) if found is not None else (None, None)
    for kind, value in key_identifiers(key):
        cid = safely(lambda k=kind, v=value: port.contact_of(k, v), "fiche d'une clé")
        other = safely(lambda c=cid: port.sheet(c), "fiche d'une clé") if cid else None
        hit = next((i for i in (other.identifiers if other is not None else ()) if match(i)), None)
        if hit is not None:
            return other, hit
    return None, None


def bound_at(look: Look, key: str, *, linked: bool = True) -> int:
    """Quand cette clé a été reliée pour la dernière fois (``linked`` ; faux : détachée), au journal ; 0 : inconnu."""
    got = safely(lambda: look.events([identity_c.NAME_BOUND, identity_c.NAME_DISMISSED], BOUND_READ,
                                     where=("name", key)), "liaisons d'une clé", []) or []
    for e in sorted(got, key=lambda e: -e.at):
        person = getattr(e.data, "person", None)
        if e.type.name == identity_c.NAME_BOUND.name and (person is not None) == linked:
            return int(e.at)
        if not linked and e.type.name == identity_c.NAME_DISMISSED.name:
            return int(e.at)
    return 0


def describe(look: Look, acc: Accounts, port: Any, known: Known, key: str) -> dict[str, Any]:
    """Une clé en mots : sa sorte, sa valeur, où elle l'a vue, depuis quand, sa fiche, sous quel nom un élément de sa
    mémoire y est né (« WhatsApp « Maman » », « nom raconté par adrien »), qui l'a montrée ou racontée."""
    holder, ident = holder_of(port, known.sheet, key)
    sightings = sorted(ident.sightings if ident is not None else (), key=lambda x: -x.last)
    first = min((x.first for x in sightings if x.first), default=0)
    by = [acc.label.get((x.source, x.account), x.account) for x in sightings if x.source in (PHONE_SOURCE, TOLD)]
    if key.startswith(PHONE_PREFIX):
        kind = app_word(ident.value) if ident is not None else "Téléphone"
        value = known_label(key) or (holder.name if holder is not None else "") or NAMELESS
        where = [f"{place_name(acc, (x.source, x.account))} · {plural(x.count, 'message', 'messages')}"
                 for x in sightings]
        under, short = f"{kind} « {value} »", kind
    else:
        kind = "Nom raconté"
        value = next((x.name for x in sightings if x.name), "") or named_label(key)
        where = [f"{place_name(acc, (x.source, x.account))} · {plural(x.count, 'fois', 'fois')}" for x in sightings]
        under, short = ("nom raconté par " + names(by)) if by else "nom raconté", "nom raconté"
    return {"key": key, "kind": kind, "short": short, "value": value, "where": where, "first": first, "by": by,
            "under": under, "phone": key.startswith(PHONE_PREFIX),
            "href": contact_url(holder.id) if holder is not None and holder.id != known.sheet.id else "",
            "nowhere": holder is None}


def views_of(look: Look, acc: Accounts, port: Any, known: Known) -> dict[str, dict[str, Any]]:
    """Ce que ``describe`` dit de chacune de ses clés, la racine d'abord : une fois par rendu, pour ses tuiles, ses
    lignes, ce que cela change et ce qu'elle en sait."""
    return memo(look.ui, ("views", known.sheet.id, known.root, known.held),
                lambda: {k: describe(look, acc, port, known, k) for k in ordered(known)})


def ordered(known: Known) -> list[str]:
    """Ses clés : la racine d'abord, puis les autres dans l'ordre où une clé devient celle de la personne."""
    rest = sorted((k for k in known.mine if k != known.root), key=key_rank)
    return [known.root, *rest] if known.root in known.mine else rest


def _shared_digest(known: Known, key: str) -> bool:
    """Une clé du téléphone qui partage son identifiant avec une autre de ses clés (« Maman » renommée « Mum ») :
    l'annuaire ne saurait pas les séparer."""
    digest = sender_digest(key)
    return bool(digest) and any(k != key and sender_digest(k) == digest for k in known.mine)


def detach_form(look: Look, s: Any, known: Known, key: str, value: str, back: str, csrf: str,
                said: Mapping[str, str]) -> dict[str, Any] | None:
    """« Détacher » cette clé, par l'identité (``identity.denommer``) : le sujet est ce à quoi elle est reliée ; la
    confirmation dit ce qui part avec elle. ``None`` : la racine, une clé libre, une clé du téléphone qui partage son
    identifiant, ou sans jeton (un rendu hors d'une page)."""
    target = s.names.get(key)
    if not csrf or key == known.root or target is None or _shared_digest(known, key):
        return None
    return unname(s, key, target, value, known.sheet.name or "cette personne", back, csrf, said)


def unname(s: Any, key: str, target: str, value: str, person: str, back: str, csrf: str,
           said: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Le formulaire écrit à la main de ``identity.denommer`` pour une clé reliée à ``target`` : sa confirmation dit
    ce qui part avec elle (les clés qui y sont reliées, ``aliases_of``)."""
    followers = [(said or {}).get(k) or known_label(k) for k in aliases_of(s, key)]
    ask = (f"Détacher « {value} » de {person} ? Elle redevient une personne à part, avec ce que sa mémoire en garde, "
           "et l'annuaire suit.")
    if followers:
        ask += f" {names([f'« {f} »' for f in followers])} {'part' if len(followers) == 1 else 'partent'} avec elle."
    return {"url": f"{PREFIX}/action/{DETACH}", "csrf": csrf, "nonce": secrets.token_urlsafe(12), "back": back,
            "subject": target, "name": (value or known_label(key) or "?")[:60], "key": key, "ask": ask}


def key_detach(look: Look, store: Any, ident: Identifier, person: str, name: str, back: str,
               csrf: str) -> dict[str, Any] | None:
    """« Détacher » un identifiant de l'annuaire qui est une clé de sa mémoire reliée par l'identité à ``person``,
    sur sa fiche — quelqu'un qui lui parle (ADR 0359) : par ``identity.denommer``, comme sur celle d'une personne
    qu'elle connaît seulement. ``None`` : pas une clé de sa mémoire, une clé que l'identité ne relie pas ou range sous
    une autre personne (la fiche reliée la tient encore, la collecte n'est pas repassée : l'annuaire la détache), ou
    plusieurs clés sous un même identifiant du téléphone (un contact renommé : l'annuaire ne saurait pas les
    séparer)."""
    if not csrf or ident.kind not in OPAQUE_KINDS:
        return None
    found = [k for k in subject_aliases(((ident.kind, ident.value),), store.subjects if store is not None else None)
             if is_known_only(k)]
    s = look.frame.state("identity")
    bound = [k for k in found if k in s.names]
    if len(found) != 1 or not bound or look.frame.get(identity_c.KNOWN(bound[0])) != person:
        return None
    key = bound[0]
    value = next((x.name for x in ident.sightings if x.name), "") or known_label(key)
    return unname(s, key, s.names[key], value, name, back, csrf)


def keys_of(look: Look, acc: Accounts, port: Any, known: Known, counts: Mapping[str, int], *, back: str = "",
            csrf: str = "", dated: bool = True) -> list[dict[str, Any]]:
    """Une tuile par clé de sa mémoire (la racine d'abord) : ce que ``describe`` en dit, combien d'éléments de sa
    mémoire la concernent, pourquoi ce qu'elle en sait reste à qui le lui a confié ou montré, qui l'a reliée et —
    ``dated`` : seulement sur « Ce qui l'identifie », une lecture du journal par clé — quand, et « Détacher »
    (``detach_form``)."""
    s = look.frame.state("identity")
    person = known.sheet.name or "cette personne"
    views = list(views_of(look, acc, port, known).values())
    said = {v["key"]: v["value"] for v in views}
    out = []
    for v in views:
        key = v["key"]
        if v["phone"]:
            why = (f"Ce que ce téléphone a montré reste à {names(v['by'])}, et ne passe jamais pour les mots "
                   f"{elided(person, 'de')}.") if v["by"] else \
                f"Ce qu'un téléphone a montré reste à qui l'a montré, et ne passe jamais pour les mots {elided(person, 'de')}."
        else:
            teller = names(v["by"])
            why = f"On lui en a parlé sous ce nom : ce {elided(teller, 'que')} en a dit reste à {teller}." if teller \
                else "On lui en a parlé sous ce nom : ce qu'on en a dit reste à qui l'a dit."
        notes: list[tuple[str, bool]] = [(why, False)]
        how = ""
        if key == known.root:
            notes.append(("La clé à laquelle les autres se rattachent.", False))
        elif key in s.names:
            at = bound_at(look, key) if dated else 0
            when = f", {look.ago(at)}" if at else ""
            if key in s.joined:
                how = "reliée par l'annuaire, d'office"
                notes.append((f"Reliée par l'annuaire, d'office{when} : une même fiche réunissait les deux.", True))
            else:
                how = "reliée par un opérateur"
                notes.append((f"Reliée par un opérateur{when}.", True))
        if key != known.root and _shared_digest(known, key):
            notes.append(("Elle partage son identifiant de téléphone avec une autre de ses clés : elle ne se détache "
                          "pas seule.", False))
        facts = [("vu dans", " ; ".join(v["where"]) or "sans fiche dans l'annuaire")]
        if v["first"]:
            facts.append(("depuis", f"le {look.date(v['first'])}"))
        facts.append(("dans sa mémoire", str(counts.get(key, 0))))
        out.append({**v, "facts": facts, "notes": notes, "how": how, "state": ("elle le lit", "far"),
                    "detach": detach_form(look, s, known, key, v["value"], back, csrf, said)})
    return out


def apart_of(look: Look, acc: Accounts, port: Any, known: Known, *, back: str = "", csrf: str = "",
             store: Any = None) -> list[dict[str, Any]]:
    """Ce qu'un opérateur a tenu à part de cette personne, lu dans les deux sens (``dismissed``, comme
    ``held_apart``) : une clé détachée (« Relier de nouveau » tant qu'elle est libre), une suggestion écartée ; puis
    les clés de la fiche qui mènent à une autre personne (l'annuaire va suivre). Une décision se lit par sa paire : la
    clé détachée et la cible notée alors (un maillon, pas toujours la racine) — « Relier de nouveau » relie l'une à
    l'autre, et le registre lève la réserve ; ce que le registre a réuni depuis n'y est plus."""
    s = look.frame.state("identity")
    mine = set(known.held)
    found: dict[str, tuple[str, str]] = {}  # l'autre → (la clé qui porte la décision, la cible qu'elle a notée)
    for key in sorted(mine):
        for other in s.dismissed.get(key, ()):
            found.setdefault(other, (key, other))
    for key, others in sorted(s.dismissed.items()):
        noted = next((o for o in others if o in mine), None)
        if key not in mine and noted is not None:
            found.setdefault(key, (key, noted))
    out = []
    for other, (loose, noted) in found.items():
        root = look.frame.get(identity_c.KNOWN(other)) or other
        if other in mine or root == known.root:
            continue  # réunies depuis : plus à part
        detached = is_known_only(loose) and is_known_only(noted)
        at = bound_at(look, loose, linked=False)
        when = f" le {look.date(at)}" if at else ""
        if is_known_only(other):
            v = describe(look, acc, port, known, other)
            said, name = (v["where"][0] if v["where"] else v["short"]), v["value"]
        else:
            said, name = "lui parle", name_of(look, root)
        what = f"détachée par un opérateur{when} : ce n'est pas elle" if detached else \
            f"suggestion écartée par un opérateur{when} : ce n'est pas elle"
        relink = None
        if detached and csrf and loose not in s.names and known_exists(store, noted):
            relink = {"url": f"{PREFIX}/action/{UNITE}", "csrf": csrf, "nonce": secrets.token_urlsafe(12),
                      "back": back, "subject": loose, "person": noted}
        out.append({"name": name, "href": look.href(root), "meta": f"{said} · {what}", "relink": relink})
    for key in known.elsewhere:
        v = describe(look, acc, port, known, key)
        root = look.frame.get(identity_c.KNOWN(key)) or key
        out.append({"name": v["value"], "href": look.href(root),
                    "meta": f"{v['short']} · mène à {name_of(look, root)} : tenue à part, l'annuaire va suivre",
                    "relink": None})
    return out


def other_ids(sheet: ContactSheet) -> list[Identifier]:
    """Ses identifiants qui ne sont pas des clés de sa mémoire (un e-mail, Teams, un numéro) : leurs tuiles et
    « Détacher » restent ceux de l'annuaire (``contacts.detacher``)."""
    return [i for i in sheet.identifiers if i.kind not in OPAQUE_KINDS]


__all__ = ["DETACH", "UNITE", "apart_of", "bound_at", "describe", "detach_form", "holder_of", "key_detach", "keys_of",
           "names", "ordered", "other_ids", "unname", "views_of"]
