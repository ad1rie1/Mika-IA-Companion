"""Un secret d'un service MCP pris dans le coffre (ADR 0329, lot C), côté ``app`` : ce que règle l'API par personne
(et que la console reprendra) — lire ce qu'on en dit, le juger, et tenir les liens de l'entrée.

- **Ce qu'on en dit** (``wanted``) : une liste de ``{target, entry, prefix?}`` ; ``target`` : ``entete:<Nom>`` pour un
  service joint par son adresse (le seul qu'une personne branche ici), ``jeton`` ou ``variable:<NOM>`` à la console.
  L'entrée est une des siennes (son coffre, jamais une entrée qu'on lui partage) : 400 sinon, sans dire si elle
  existe chez un autre.
- **Les liens** (``settle_links``) : choisir une entrée y fait figurer le service (« Qui s'en sert »), la quitter l'en
  retire — par l'historique de l'entrée, au nom de qui règle. Le propriétaire qui retire le service de l'entrée lui
  coupe l'accès : le hub ne l'ouvre plus tant qu'on ne la choisit pas de nouveau. Retirer le service les retire tous
  (``McpHub.unplug``).
- **Ce qu'on en montre** (``vault_json``) : la cible, l'entrée (son numéro, son nom pour son propriétaire), le
  préfixe, et si elle sert encore (``ok`` : dans son coffre et liée) — jamais la valeur.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from mika.adapters.mcp.config import VAULT_HEADER, VAULT_MAX, VAULT_TARGET, McpServer, url_hostname
from mika.app.me.api import Call, Denied
from mika.ports.vault import LINK_SERVICE, Act, VaultError, VaultPort, person_key
from mika.vocab.access import PERSON

FIELD = "vault"
#: ce qu'une personne peut viser ici : un en-tête (ses services sont joints par leur adresse, sans authentification
#: nommée) ; la console vise aussi le jeton et une variable
PERSON_TARGETS = (VAULT_HEADER,)


def wanted(call: Call, raw: Any, store: VaultPort | None) -> list[dict[str, Any]]:
    """Ce qu'une personne prend dans son coffre pour un service, jugé : la forme rangée dans sa fiche
    (``McpServer.vault``), l'hôte en moins (``for_url``). 400 sur ``vault`` si une ligne ne va pas."""
    if not isinstance(raw, list) or len(raw) > VAULT_MAX:
        raise Denied(400, f"« vault » : une liste de {VAULT_MAX} au plus.", {FIELD: "une liste"})
    if raw and store is None:
        raise Denied(503, "Le coffre n'est pas branché sur ce serveur.")
    me = person_key(call.me.person)
    out: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict) or set(item) - {"target", "entry", "prefix"}:
            raise Denied(400, "« vault » : chaque ligne {target, entry, prefix}.", {FIELD: "{target, entry, prefix}"})
        target, prefix = str(item.get("target") or "").strip(), str(item.get("prefix") or "")
        if not VAULT_TARGET.fullmatch(target) or not target.startswith(PERSON_TARGETS):
            raise Denied(400, "« vault » : un en-tête, « entete:<Nom> ».", {FIELD: "entete:<Nom>"})
        try:
            number = int(item.get("entry") or 0)
        except (TypeError, ValueError):
            number = 0
        entry = store.entry(number) if store is not None and number > 0 else None
        if entry is None or entry.owner != me:
            raise Denied(400, "« vault » : une entrée de ton coffre.", {FIELD: "une entrée de ton coffre"})
        out.append({"target": target, "entry": entry.id, "owner": PERSON + me, "prefix": prefix})
    return out


def for_url(refs: list[dict[str, Any]], url: str) -> list[dict[str, Any]]:
    """Ce qu'il prend dans le coffre, choisi pour l'hôte de cette adresse : une adresse qui mènera ailleurs ne
    l'emportera pas (``McpServer._vault``)."""
    host = url_hostname(url)
    return [{**v, "host": host} for v in refs]


def entries_of(spec: McpServer | None) -> set[int]:
    return {v.entry for v in spec.vault} if spec is not None else set()


def settle_links(store: VaultPort | None, name: str, before: Iterable[int], after: Iterable[int], act: Act) -> None:
    """Le service figure sur les entrées qu'il prend désormais, et quitte celles qu'il ne prend plus (l'historique de
    chacune le dit). Une entrée partie entre-temps n'a plus de lien à tenir."""
    if store is None:
        return
    before, after = set(before), set(after)
    for entry in sorted(after):
        try:
            store.link(entry, LINK_SERVICE, name, act)
        except VaultError:
            continue
    for entry in sorted(before - after):
        found = store.linked(entry, LINK_SERVICE, name)
        if found is not None:
            store.unlink(found.id, act)


def vault_json(store: VaultPort | None, name: str, spec: McpServer, me: str) -> list[dict[str, Any]]:
    """Ce qu'un service prend dans le coffre, tel que son propriétaire le voit : la cible, l'entrée (son nom, s'il est
    dans son coffre), le préfixe, et ``ok`` — elle sert encore (dans son coffre, et le service y figure)."""
    out = []
    for v in spec.vault:
        entry = store.entry(v.entry) if store is not None else None
        mine = entry is not None and entry.owner == person_key(v.owner) == person_key(me)
        ok = mine and store is not None and store.linked(v.entry, LINK_SERVICE, name) is not None
        out.append({"target": v.target, "entry": v.entry, "name": entry.name if mine and entry else "",
                    "prefix": v.prefix, "ok": bool(ok)})
    return out


__all__ = ["FIELD", "PERSON_TARGETS", "entries_of", "for_url", "settle_links", "vault_json", "wanted"]
