"""Ce que le coffre partage (ADR 0188, 0329, 0310) : une entrée, ou une catégorie entière — sa part des partages
(``app/me/sharing.py``).

Ses partages ne sont pas dans les réglages : sa base les tient (``VaultPort.shares``), avec leurs niveaux à lui —
``utiliser`` (révéler, copier, le code 2FA) et ``modifier`` (en plus, changer la valeur). Ils se lisent par ses ports
(``stored``) ; la ressource d'un partage a la clé de son tableau de droits (``entree:<id>``, ``categorie:<id>`` :
``contracts/vault.py``). Seul son propriétaire partage, comme dans l'écran du coffre (``api/shares.py``), par la même
écriture du magasin : chaque partage s'inscrit à l'historique de l'entrée, et se pousse au direct. La console ne le
retire pas elle-même (``write`` : aucune) : sa page du coffre le fait, au nom de l'opérateur (lot D).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from mika.app.domains.domain import SharingPart
from mika.app.domains.vault.reach import act, me_key, owned_category, owned_entry, vault_of
from mika.app.me.api import Call, Denied, missing
from mika.app.me.sharing import Shared
from mika.contracts.vault import category_resource, entry_resource, resource_of
from mika.kernel.translate import localized
from mika.ports.vault import SHARES, VaultError
from mika.vocab.access import PERSON

#: sa sorte, telle que l'API la dit
KIND = "coffre"


def stored(port: Callable[[str], Any]) -> list[Shared]:
    """Tous ses partages, tels que sa base les tient : une entrée (son nom) ou une catégorie (« catégorie … »), son
    propriétaire, qui le reçoit, à quel niveau."""
    store = port("vault")
    if store is None:
        return []
    out: list[Shared] = []
    for s in store.shares():
        if s.entry:
            e = store.entry(s.entry)
            key, title = entry_resource(s.entry), e.name if e is not None else str(s.entry)
        else:
            c = store.category(s.category)
            key, title = category_resource(s.category), localized(f"catégorie « {c.name} »") if c is not None \
                else str(s.category)
        out.append(Shared(KIND, key, title, PERSON + s.owner, s.person, s.level))
    return out


def every(settings: Any, names: Any = None) -> list[Shared]:
    """Ce que les réglages tiennent de ses partages : rien (sa base les tient, ``stored``)."""
    return []


async def share(call: Call, settings: Any, key: str, person: str, level: str) -> None:
    """Son propriétaire partage une de ses entrées ou de ses catégories (``entree:<id>``, ``categorie:<id>``), change
    ce niveau, ou le retire (vide)."""
    found = resource_of(key)
    if found is None:
        raise missing()
    sort, number = found
    target = owned_entry(call, number) if sort == "entree" else owned_category(call, number)
    entry, category = (target.id, 0) if sort == "entree" else (0, target.id)
    store, me = vault_of(call), me_key(call)
    if not level:
        for s in store.shares(owner=me, person=person, entry=entry, category=category):
            store.unshare(s.id, act(call))
        return
    try:
        store.share(me, person, level, act(call), entry=entry, category=category)
    except VaultError as exc:
        raise Denied(400, str(exc)[:300]) from None


SHARING = SharingPart(KIND, word="entrée du coffre", article="l'", every=every, share=share, stored=stored,
                      levels=SHARES, key_limit=40)


__all__ = ["KIND", "SHARING", "every", "share", "stored"]
