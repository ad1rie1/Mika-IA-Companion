"""Ce que l'API du coffre rend d'une entrée, d'une catégorie, d'une ligne d'historique, d'une carte (ADR 0329) — jamais
une valeur scellée : ni la valeur, ni les notes, ni la graine d'un code 2FA, ni un champ scellé, ni une version. Un
champ en plus non scellé est en clair dans la fiche seulement (c'est ainsi qu'on l'a rangé).

Ce qu'une personne voit d'une entrée suit son niveau (``reach.py``) : la sienne, tout ce qui se montre ; une entrée
partagée, ce qu'elle en lit, avec le nom de son propriétaire et le niveau de Mika qu'il a réglé ; une carte, son nom,
son identifiant et ses sites — le code 2FA seul pour une carte du code.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from mika.app.domains.vault.reach import CARD, can_edit, card_ref, me_key, person_name
from mika.app.me.api import Call
from mika.app.me.common import millis
from mika.kernel.words import words
from mika.ports.vault import (
    APP_PREFIX,
    CARD_DROPPED,
    CARD_GIVEN,
    FORGOTTEN,
    KIND_WORDS,
    LEVEL_WORDS,
    SERVICE_PREFIX,
    SHARED,
    SSH_KEY,
    UNSHARED,
    Card,
    Category,
    Entry,
    HistoryLine,
    effective_level,
    history_group,
)
from mika.vocab.access import SELF
from mika.vocab.ownership import OWNED

#: ce que « À revoir » ajoute à la santé : un doublon qu'un import a laissé à revoir
TWIN = "doublon"


def category_json(c: Category, *, count: int = 0, shares: Iterable[dict[str, Any]] = ()) -> dict[str, Any]:
    return {"id": c.id, "name": c.name, "icon": c.icon, "color": c.color, "level": c.level,
            "level_label": LEVEL_WORDS.get(c.level, c.level), "position": c.position, "count": count,
            "shares": list(shares)}


def entry_json(call: Call, e: Entry, level: str, *, category: Category | None = None,
               health: Iterable[str] = (), shared: bool = False, twin: Entry | None = None,
               card: Card | None = None) -> dict[str, Any]:
    """Une entrée dans une liste : ce qu'elle est et ce que Mika en fait, sans aucune valeur. ``level`` : celui de la
    personne qui la lit (``proprietaire``, ``utiliser``, ``modifier``, ``carte``)."""
    mine = level == OWNED
    mika = effective_level(e.level, category.level if category is not None else None)
    # une carte reçue ne dit rien du rangement de son propriétaire (le nom, l'icône, la couleur de sa catégorie) ; un
    # partage, si : la catégorie fait partie de ce qu'on partage
    shown = category if category is not None and level != CARD else None
    out: dict[str, Any] = {
        "id": e.id, "key": e.key, "kind": e.kind, "kind_label": KIND_WORDS.get(e.kind, e.kind), "name": e.name,
        # l'icône de l'entrée (vide : ses initiales), celle de son propriétaire, même pour une carte : elle la dessine
        "icon": e.icon,
        "category": e.category if mine else 0, "category_name": shown.name if shown is not None else "",
        "category_icon": shown.icon if shown is not None else "",
        "category_color": shown.color if shown is not None else "",
        "login": e.login, "sites": list(e.sites), "has_totp": e.has_totp, "has_secret": e.has_secret,
        "has_notes": e.has_notes, "favorite": e.favorite if mine else False,
        "level": mika, "level_label": LEVEL_WORDS.get(mika, mika), "level_own": (e.level or "") if mine else "",
        "strength": e.strength, "created": millis(e.created), "updated": millis(e.updated),
        "changed": millis(e.changed), "revision": e.revision, "versions": e.versions if can_edit(level) else 0,
        "health": list(health) if mine else [], "twin": {"id": twin.id, "name": twin.name} if mine and twin else None,
        "mine": mine, "access": level, "shared": shared if mine else False,
        "owner": "" if mine else e.owner, "owner_name": "" if mine else person_name(call, e.owner),
        "card": {"ref": card_ref(card), "expires": millis(card.expires), "code": card.code} if card else None,
        # à qui elle est partagée ou tendue (la sienne seulement) : ``Mine.json`` les pose
        "recipients": [],
        # une clé SSH : sa clé publique (une ligne d'``authorized_keys``, à copier sur la machine) et son empreinte ;
        # sa clé privée et sa phrase de passe restent scellées
        "ssh": {"public_key": e.public_key, "fingerprint": e.fingerprint, "has_passphrase": e.has_passphrase,
                "type": e.public_key.split(" ", 1)[0]} if e.kind == SSH_KEY else None,
    }
    if card is not None and card.code:  # une carte du code 2FA : rien d'autre que ce qu'il faut pour le lire
        out.update(key="", login="", sites=[], has_secret=False, has_notes=False, strength="", versions=0, ssh=None)
    return out


def can_json(e: Entry, level: str, *, received: bool = False) -> dict[str, bool]:
    """Ce qu'elle peut en faire ; l'écran éteint le reste (la route le refuse aussi)."""
    mine = level == OWNED
    edit = can_edit(level)
    return {"reveal": e.has_secret, "notes": e.has_notes, "code": e.has_totp, "edit": edit, "delete": mine,
            "favorite": mine, "move": mine, "level": mine, "share": mine, "card": mine, "versions": edit and
            e.versions > 0, "restore": edit and e.versions > 0, "history": level != CARD, "quit": received}


def fields_json(e: Entry, *, card: Card | None = None) -> list[dict[str, Any]]:
    """Ses champs en plus : leur nom, s'ils sont scellés ; la valeur des seuls champs non scellés."""
    if card is not None and card.code:
        return []
    return [{"id": f.id, "name": f.name, "sealed": f.sealed, "value": "" if f.sealed else f.value} for f in e.fields]


#: ce qu'on dit d'une personne oubliée (``ports.vault.FORGOTTEN``)
FORGOTTEN_SAID = "une personne oubliée"


def who_json(call: Call, who: str) -> dict[str, str]:
    """Qui a fait un geste : toi, une personne, elle, un service (``mcp:<nom>``), une personne oubliée
    (``oubliee``) ; son nom en mots (elle : vide, le client sait le sien)."""
    if who == FORGOTTEN:
        return {"who_kind": "oubliee", "who_name": FORGOTTEN_SAID}
    if who == me_key(call):
        return {"who_kind": "moi", "who_name": call.me.name or person_name(call, who)}
    if who == SELF:
        return {"who_kind": "elle", "who_name": ""}
    if who.startswith(SERVICE_PREFIX):
        return {"who_kind": "service", "who_name": who[len(SERVICE_PREFIX):]}
    return {"who_kind": "personne", "who_name": person_name(call, who)}


def line_json(call: Call, line: HistoryLine) -> dict[str, Any]:
    """Une ligne d'historique, sans jamais une valeur : quand, qui, par où, quoi, vers quel hôte, l'issue ; ``about`` :
    la personne dont parle un partage ou une carte, par son nom."""
    out: dict[str, Any] = {"id": line.id, "at": millis(line.at), "who": line.who, **who_json(call, line.who),
                           "via": line.via,
                           "app": line.via[len(APP_PREFIX):] if line.via.startswith(APP_PREFIX) else "",
                           "action": line.action, "host": line.host, "outcome": line.outcome, "detail": line.detail,
                           "group": history_group(line.who, line.action), "about": ""}
    if line.action in (SHARED, UNSHARED, CARD_GIVEN, CARD_DROPPED) and line.detail:
        head = line.detail.split()[0]
        out["about"] = words(FORGOTTEN_SAID) if head == FORGOTTEN else person_name(call, head)
    return out


def card_json(call: Call, card: Card, entries: Mapping[int, Entry]) -> dict[str, Any]:
    """Une carte en cours : à qui, jusqu'à quand, quelle entrée (son nom seul)."""
    e = entries.get(card.entry)
    return {"ref": card_ref(card), "id": card.id, "entry": card.entry, "entry_name": e.name if e else "",
            "person": card.person, "name": person_name(call, card.person), "expires": millis(card.expires),
            "created": millis(card.created), "code": card.code}


__all__ = ["FORGOTTEN_SAID", "TWIN", "can_json", "card_json", "category_json", "entry_json", "fields_json", "line_json", "who_json"]
