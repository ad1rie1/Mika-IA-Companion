"""Ce qu'une personne a du coffre, dans son espace (ADR 0329, 0310) : la base de son API (``api/``), de ses partages
(``sharing.py``) et du direct (``live.py``). Ce module n'importe jamais l'API : c'est elle qui le lit.

- **Son coffre** : les entrées dont elle est la propriétaire (``call.me.person``, sa clé sans ``personne:``).
  **Ce qu'on lui partage** : une entrée, ou une catégorie entière, d'un autre coffre, à un niveau — ``utiliser``
  (révéler, copier, le code 2FA) ou ``modifier`` (en plus, changer la valeur) ; le plus fort l'emporte
  (``VaultPort.shared_level``). **Ses cartes** : une entrée qu'on lui tend jusqu'à une échéance, qu'elle n'ouvre que
  par sa référence (``c<n>``), jamais par les routes d'une entrée.
- **Les portes** : ``opened_entry`` — une entrée qui n'est ni à elle ni partagée avec elle est introuvable (404, la
  même réponse qu'une inconnue) ; ``owned_entry`` réserve un geste au propriétaire (403 : le niveau de Mika, les
  partages, les cartes, la catégorie, supprimer) ; ``editable_entry`` l'ouvre aussi à ``modifier``. Une catégorie
  n'est qu'à son propriétaire (``owned_category``). Une carte du chat se lit par ``opened_card`` : ``c<n>`` (ou
  ``<n>``), la carte n, à son seul destinataire tant qu'elle vaut — une carte du code 2FA n'ouvre que lui ; ``e<n>``,
  l'entrée n, à qui l'a (son propriétaire, un partage).
- **Qui fait le geste et par où** (``act``) : sa personne, et ``android`` pour l'application du téléphone (un jeton
  sans ``Origin``), ``web`` sinon — ce que l'historique de l'entrée garde.
- **Pour le direct** : les entrées qu'elle voit (``seen_entries``), lues par les mêmes règles.
- **Ses réglages** (``options``) : la cadence de révéler, le masque, ce que vaut une carte, les sources d'import, les
  catégories d'un coffre neuf (``settings.py``) ; sans réglages branchés, ceux par défaut.
- **Jamais en clair sur Internet** (``secure_transport``, ``guard_transport``) : une route qui rend ou reçoit une
  valeur répond 403 ``insecure_transport`` quand la requête n'est pas en https et ne vient ni de la boucle locale ni du
  réseau local. Derrière un mandataire déclaré (``serve --behind-proxy``), le schéma et l'adresse sont ceux que le
  mandataire transmet (``X-Forwarded-Proto``, ``X-Forwarded-For``) : un serveur derrière Caddy en https n'est pas
  refusé. Sans mandataire déclaré, l'adresse vue fait foi.
"""

from __future__ import annotations

import ipaddress
import re
from typing import Any

from mika.adapters import addresses
from mika.adapters.web.session import native_token
from mika.app.domains.vault.settings import VaultOptions, VaultSettings
from mika.app.me.api import Call, Denied, missing
from mika.contracts import identity as identity_c
from mika.ports.vault import (
    EDIT,
    SHARE_RANK,
    USE,
    VIA_ANDROID,
    VIA_WEB,
    Act,
    Card,
    Category,
    Entry,
    person_key,
)
from mika.vocab.ownership import OWNED

#: une carte reçue : ce qu'elle ouvre (révéler, copier, le code 2FA), le temps qu'elle vaut
CARD = "carte"
ONLY_OWNER = "Seul son propriétaire règle cette entrée."
TOO_LOW = ("Cette entrée t'est partagée pour t'en servir : seul son propriétaire, ou qui l'a pour la modifier, la "
           "change.")
#: la référence d'une carte du chat : ``c<n>`` ou ``<n>`` (une carte), ``e<n>`` (une entrée)
REF = re.compile(r"([ce]?)([1-9][0-9]{0,17})")


#: le refus d'une valeur en clair sur Internet : son code, que les clients reconnaissent, et ce qu'il dit
INSECURE = "insecure_transport"
INSECURE_SAID = ("Le coffre ne s'ouvre pas en http hors de ton réseau local : passe par l'adresse en https de ton "
                 "serveur (ou par ton réseau local).")


#: les préfixes de traduction IPv6 → IPv4 (RFC 6052, RFC 8215) : le client est au-delà d'une passerelle
_TRANSLATED = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("64:ff9b:1::/48"))


def _nearby(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Un client de la boucle locale ou du réseau local. Une IPv6 de tunnel (6to4, Teredo) ou traduite (NAT64) vient
    d'Internet, quoi qu'elle embarque : ``ipaddress`` la dit « non globale », ce qui ne la rend pas locale."""
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return _nearby(ip.ipv4_mapped)
        if ip.sixtofour is not None or ip.teredo is not None or any(ip in net for net in _TRANSLATED):
            return False
    return not addresses.is_global(ip)


def secure_transport(request: Any) -> bool:
    """La requête peut-elle porter une valeur du coffre : en https, ou depuis la boucle locale ou le réseau local (ni
    Internet — un tunnel IPv6 compris —, ni un nom qu'on ne sait pas lire). Derrière un mandataire déclaré, le schéma
    et l'adresse sont déjà ceux du client (uvicorn les lit dans ce qu'il transmet)."""
    if str(getattr(request.url, "scheme", "")).lower() in ("https", "wss"):
        return True
    host = (request.client.host if request.client else "") or ""
    if host == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return False
    return _nearby(ip)


def guard_transport(call: Call) -> None:
    """403 ``insecure_transport`` pour une route qui rend ou reçoit une valeur, sur un transport qui la mettrait en
    clair sur Internet."""
    if not secure_transport(call.request):
        raise Denied(403, INSECURE_SAID, code=INSECURE)


def options(call: Call) -> VaultOptions:
    """Les réglages d'exploitation du coffre ; sans réglages branchés (un test), ceux par défaut."""
    settings = call.api.settings
    return settings.of(VaultSettings).options() if settings is not None else VaultOptions()


def vault_of(call: Call) -> Any:
    """Le magasin du coffre (le port ``vault``) ; 503 s'il n'est pas branché."""
    found = call.port("vault")
    if found is None:
        raise Denied(503, "Le coffre n'est pas branché sur ce serveur.")
    return found


def me_key(call: Call) -> str:
    """Sa clé, telle que le coffre la range (sans ``personne:``)."""
    return person_key(call.me.person)


def device(call: Call) -> str:
    """Par où elle passe : l'application du téléphone (son jeton, sans ``Origin``), sinon le web."""
    return VIA_ANDROID if native_token(call.request.headers) else VIA_WEB


def act(call: Call) -> Act:
    """Qui fait le geste, et par où : ce que l'historique en garde."""
    return Act(me_key(call), device(call))


def person_name(call: Call, person: str) -> str:
    """Le nom d'une personne, par sa clé."""
    return identity_c.person_name(call.frame, person) or str(
        getattr(call.frame.get(identity_c.IDENTITY(person)), "name", "") or person)


def _number(raw: Any) -> int:
    text = str(raw).strip()
    if not text.isdigit() or len(text) > 18:
        raise missing()
    return int(text)


def access_of(store: Any, entry: Entry, me: str) -> str:
    """Son niveau sur une entrée : la sienne (``proprietaire``), ce qu'on lui en partage (``utiliser``,
    ``modifier``), ou rien."""
    return OWNED if entry.owner == me else str(store.shared_level(entry.id, me) or "")


def opened_entry(call: Call, raw: Any) -> tuple[Entry, str]:
    """Une entrée qu'elle a, et son niveau : la sienne, ou qu'on lui partage ; sinon introuvable."""
    store = vault_of(call)
    entry = store.entry(_number(raw))
    if entry is None:
        raise missing()
    level = access_of(store, entry, me_key(call))
    if not level:
        raise missing()
    return entry, level


def owned_entry(call: Call, raw: Any) -> Entry:
    """Une entrée à elle : un partage n'y suffit pas (403)."""
    entry, level = opened_entry(call, raw)
    if level != OWNED:
        raise Denied(403, ONLY_OWNER)
    return entry


def can_edit(level: str) -> bool:
    return level == OWNED or SHARE_RANK.get(level, 0) >= SHARE_RANK[EDIT]


def can_use(level: str) -> bool:
    return level in (OWNED, CARD) or SHARE_RANK.get(level, 0) >= SHARE_RANK[USE]


def editable_entry(call: Call, raw: Any) -> tuple[Entry, str]:
    """Une entrée qu'elle peut changer : la sienne, ou partagée pour la modifier (403 pour ``utiliser``)."""
    entry, level = opened_entry(call, raw)
    if not can_edit(level):
        raise Denied(403, TOO_LOW)
    return entry, level


def owned_category(call: Call, raw: Any) -> Category:
    """Une catégorie de son coffre ; celle d'un autre n'existe pas."""
    found = vault_of(call).category(_number(raw))
    if found is None or found.owner != me_key(call):
        raise missing()
    return found


def opened_card(call: Call, ref: str) -> tuple[Entry, Card | None, str]:
    """Ce qu'une carte du chat ouvre : ``c<n>`` (ou ``<n>``), la carte n — à son destinataire, tant qu'elle vaut
    (son niveau : ``carte``) ; ``e<n>``, l'entrée n — à qui l'a. Sinon introuvable : une carte échue, ou d'une
    autre."""
    found = REF.fullmatch(ref or "")
    if found is None:
        raise missing()
    number = int(found.group(2))
    if found.group(1) == "e":
        entry, level = opened_entry(call, number)
        return entry, None, level
    store = vault_of(call)
    card = next((c for c in store.cards(person=me_key(call)) if c.id == number), None)
    entry = store.entry(card.entry) if card is not None else None
    if card is None or entry is None:
        raise missing()
    return entry, card, CARD


def card_ref(card: Card) -> str:
    return f"c{card.id}"


def entry_ref(entry: Entry) -> str:
    return f"e{entry.id}"


def category_of(call: Call, e: Entry, cache: dict[int, Category | None]) -> Category | None:
    """La catégorie d'une entrée, lue une fois par ``cache`` : celle d'un autre coffre se montre avec l'entrée qu'il
    partage (son nom, sa couleur, le niveau de Mika qu'il y a réglé)."""
    if not e.category:
        return None
    if e.category not in cache:
        cache[e.category] = vault_of(call).category(e.category)
    return cache[e.category]


def seen_entries(call: Call) -> frozenset[str]:
    """Le direct (ADR 0308) : les entrées qu'elle voit — les siennes, celles qu'on lui partage, celles de ses cartes
    encore valables —, par leur numéro (en texte, comme les clés d'un ``Change``)."""
    store = call.port("vault")
    if store is None:
        return frozenset()
    me = me_key(call)
    ids = {e.id for e in store.entries(me)} | {e.id for e in store.shared_with(me)}
    ids |= {c.entry for c in store.cards(person=me)}
    return frozenset(str(i) for i in ids)


__all__ = ["CARD", "INSECURE", "INSECURE_SAID", "ONLY_OWNER", "REF", "TOO_LOW", "access_of", "act", "can_edit", "can_use",
           "card_ref", "category_of", "device", "editable_entry", "entry_ref", "guard_transport", "me_key", "opened_card",
           "opened_entry", "options", "owned_category", "owned_entry", "person_name", "secure_transport",
           "seen_entries", "vault_of"]
