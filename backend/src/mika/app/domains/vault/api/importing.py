"""Importer des mots de passe dans son coffre (ADR 0329) : un fichier exporté d'un autre gestionnaire (KeePass
``.kdbx`` et son mot de passe, Bitwarden JSON, le CSV de Chrome, Firefox, Bitwarden, KeePassXC ou 1Password),
reconnu à son contenu, lu en mémoire sur le serveur, jamais gardé.

Deux envois du même fichier, en ``multipart/form-data`` (``file`` ; ``password`` pour un ``.kdbx``) : **l'aperçu**
(``apercu`` : combien d'entrées, ses groupes et la catégorie que chacun prendrait, les doublons, les codes 2FA), puis
**l'import** (``appliquer``, avec ``plan`` : où va chaque groupe, le sort des doublons, le niveau de Mika sur ce qui
arrive — invisible par défaut). Rien n'est gardé entre les deux : le client renvoie le fichier. Un fichier trop gros
est refusé (413) ; une source que les réglages ne permettent pas aussi (403) ; un ``.kdbx`` quand ``pykeepass``
manque au serveur le dit (503). Au plus ``IMPORTS`` lectures par personne : ouvrir un ``.kdbx`` coûte.
"""

from __future__ import annotations

import asyncio
import json
import weakref
from typing import Any

from mika.adapters.vault.imports import FILE_MAX, KeePassMissing, read
from mika.adapters.web.gate import SlidingWindow
from mika.app.domains.vault.reach import act, guard_transport, me_key, options, vault_of
from mika.app.me.api import Call, Denied
from mika.kernel.text import fold
from mika.ports.vault import (
    DUPLICATES,
    INVISIBLE,
    LEVEL_RANK,
    SHOW,
    SOURCE_WORDS,
    GroupPlan,
    ImportBatch,
    ImportPlan,
    VaultError,
)

#: au plus tant de fichiers lus par personne dans la fenêtre (s)
IMPORTS = (10, 600.0)
#: le mot de passe d'un ``.kdbx``, le plan : au plus tant de caractères
PASSWORD_MAX, PLAN_MAX = 1000, 60_000

_windows: weakref.WeakKeyDictionary[Any, SlidingWindow] = weakref.WeakKeyDictionary()


def _spend(call: Call) -> None:
    window = _windows.get(call.api)
    if window is None:
        window = _windows[call.api] = SlidingWindow(*IMPORTS)
    key = f"compte:{call.me.account.id}"
    if window.blocked(key):
        raise Denied(429, "Trop d'imports d'affilée : attends quelques minutes.")
    window.fail(key)


async def batch_of(call: Call) -> ImportBatch:
    """Le fichier envoyé, lu hors de la boucle ; ses octets ne sont gardés nulle part. Jamais en clair sur Internet
    (403 ``insecure_transport``)."""
    guard_transport(call)
    if len(call.files) != 1:
        raise Denied(400, "« file » : un seul fichier, l'export de ton gestionnaire.", {"file": "un fichier"})
    data = call.files[0].data
    if len(data) > FILE_MAX:
        raise Denied(413, f"Ce fichier dépasse {FILE_MAX // (1024 * 1024)} Mo : ce n'est pas un export de mots de "
                          "passe.")
    password = call.arg("password", limit=PASSWORD_MAX)
    _spend(call)
    try:
        batch = await asyncio.to_thread(read, data, password=password)
    except KeePassMissing as exc:
        raise Denied(503, str(exc)[:300]) from None
    except VaultError as exc:
        raise Denied(400, str(exc)[:300]) from None
    if batch.source not in options(call).sources:
        raise Denied(403, f"Les exports de {SOURCE_WORDS.get(batch.source, batch.source)} ne s'importent pas sur ce "
                          "serveur.")
    return batch


async def preview(call: Call) -> dict[str, Any]:
    """L'aperçu d'un import : la source, combien d'entrées, ses groupes (chacun avec la catégorie qu'il prendrait :
    une des tiennes au même nom, sinon une neuve), les doublons (une entrée déjà là : le même identifiant et un site
    en commun), combien ont un code 2FA, ce qui ne s'importe pas (une carte bancaire, une ligne illisible)."""
    batch = await batch_of(call)
    store, me = vault_of(call), me_key(call)
    found = store.preview_import(me, batch)
    mine = {fold(c.name): c for c in store.categories(me)}
    groups = []
    for g in found.groups:
        same = mine.get(fold(g.name.rsplit("/", 1)[-1])) if g.name else None
        groups.append({"name": g.name, "count": g.count, "totp": g.totp,
                       "suggestion": {"category": same.id} if same is not None else
                       {"create": g.name.rsplit("/", 1)[-1]} if g.name else {"category": 0}})
    return {"source": found.source, "source_label": SOURCE_WORDS.get(found.source, found.source),
            "total": found.total, "groups": groups, "totp": found.totp, "skipped": found.skipped,
            "duplicates": [{"index": d.index, "entry": d.entry, "name": d.name,
                            "imported": batch.entries[d.index].name} for d in found.duplicates]}


def plan_of(call: Call) -> ImportPlan:
    """Le plan, un objet JSON (``plan``, un champ du formulaire) : ``groups`` (son nom → ``{"category": id}``,
    ``{"create": "Jeux"}`` ou ``{"skip": true}`` ; un groupe absent va hors catégorie), ``duplicates`` (``montrer``, ``ignorer``,
    ``garder``), ``level`` (ce que Mika fait de ce qui arrive ; invisible par défaut)."""
    raw = call.arg("plan", "{}", limit=PLAN_MAX) or "{}"
    bad = Denied(400, "« plan » : {groups, duplicates, level}.", {"plan": "un plan d'import"})
    try:
        got = json.loads(raw)
    except ValueError:
        raise bad from None
    if not isinstance(got, dict) or not isinstance(got.get("groups", {}), dict):
        raise bad
    duplicates, level = got.get("duplicates", SHOW), got.get("level", INVISIBLE)
    if duplicates not in DUPLICATES or level not in LEVEL_RANK:
        raise bad
    groups: dict[str, GroupPlan] = {}
    for name, fate in got.get("groups", {}).items():
        if not isinstance(fate, dict):
            raise bad
        category, create, skip = fate.get("category", 0), fate.get("create", ""), fate.get("skip", False)
        if isinstance(category, bool) or not isinstance(category, int) or category < 0 \
                or not isinstance(create, str) or not isinstance(skip, bool):
            raise bad
        groups[str(name)] = GroupPlan(category=category, create=create, skip=skip)
    return ImportPlan(groups=groups, duplicates=duplicates, level=level)


async def apply(call: Call) -> dict[str, Any]:
    """Importer le fichier selon le plan, en une écriture : chaque entrée créée le dit à son historique."""
    plan = plan_of(call)
    batch = await batch_of(call)
    try:
        done = vault_of(call).apply_import(me_key(call), batch, plan, act(call))
    except VaultError as exc:
        raise Denied(400, str(exc)[:300]) from None
    return {"ok": True, "message": f"{len(done.created)} entrée{'s' if len(done.created) > 1 else ''} importée"
                                   f"{'s' if len(done.created) > 1 else ''}.",
            "created": len(done.created), "categories": list(done.categories), "duplicates": done.duplicates,
            "skipped": done.skipped}


__all__ = ["IMPORTS", "apply", "batch_of", "plan_of", "preview"]
