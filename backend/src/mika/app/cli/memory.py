"""Sa mémoire, corrigée d'ici : les secrets que personne n'a demandés (``secrets``, ADR 0385)."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from mika.adapters.store_sql import SqlStore
from mika.app import schema
from mika.app.cli.common import CLI_BY, close_offline, offline_kernel
from mika.contracts import memory as memory_c
from mika.faculties.memory.salience import Item
from mika.faculties.memory.secrets import resembling, unasked
from mika.kernel.events import Origin
from mika.runtime import operations


def _line(item: Item, near: bool) -> dict[str, Any]:
    return {"numéro": item.id, "sorte": item.kind, "sensibilité": item.sensitivity, "concerne": list(item.about),
            "confié_par": list(item.told_by), "ressemble_à_un_secret_demandé": near, "texte": item.text}


async def listed(data: Path) -> dict[str, Any]:
    """Les secrets que personne ne lui a demandés, à relire avant de les lever. Ne touche à rien : serveur en marche
    sans risque."""
    bases = schema.targets(data)
    store = SqlStore(bases["mind"], bases["views"], threaded=False)
    await store.open()
    try:
        found = unasked(store)
        near = resembling(store, found)
    finally:
        await store.close()
    return {"ok": True, "secrets": [_line(item, item.id in near) for item in found]}


async def unseal(data: Path, items: list[int], *, everything: bool) -> dict[str, Any]:
    """Les lève : ceux de la liste seulement — un secret demandé, ou lu à un service qui le garde en confidence, est
    refusé. ``everything`` laisse ceux qui ressemblent à un secret demandé : ils se lèvent par leur numéro, une fois
    lus. Audité ; serveur arrêté."""
    kernel = await offline_kernel(data)
    try:
        found = unasked(kernel.mind.store)
        known = [item.id for item in found]
        left = sorted(resembling(kernel.mind.store, found)) if everything else []
        refused = sorted(set(items) - set(known))
        if refused:
            return {"ok": False, "message": "Rien n'est levé : ces numéros ne sont pas dans la liste (secret demandé, "
                                            "lu à un service, ou déjà levé).", "refusés": refused}
        wanted = [i for i in known if i not in left] if everything else sorted(set(items))
        if not wanted:
            return {"ok": True, "levés": [], "laissés": left}
        commit = await kernel.mind.append([memory_c.UNSEALED.draft(items=tuple(wanted))], emitter=memory_c.OWNER,
                                          correlation="opérateur:cli.secrets", origin=Origin.EXTERNAL)
        await operations.audit(kernel, "cli.secrets.lever", by=CLI_BY, subject_kind="", subject="",
                               seqs=tuple(commit.seqs))
    finally:
        await close_offline(kernel, data)
    return {"ok": True, "levés": wanted, "laissés": left}


def _run_secrets(args: argparse.Namespace) -> int:
    lifting = args.tous or args.lever
    out = asyncio.run(unseal(args.data, args.lever or [], everything=args.tous) if lifting else listed(args.data))
    print(json.dumps(out, ensure_ascii=False, indent=None if lifting else 1))
    return 0 if out["ok"] else 1


def add_memory(sub) -> None:  # type: ignore[no-untyped-def]
    sec = sub.add_parser("secrets", help="les secrets que personne ne lui a demandés ; les lever (serveur arrêté)")
    which = sec.add_mutually_exclusive_group()
    which.add_argument("--lever", type=int, nargs="+", metavar="N", help="lever ceux-là, par leur numéro dans la liste")
    which.add_argument("--tous", action="store_true", help="lever toute la liste (la lire d'abord, sans option), "
                       "sauf ce qui ressemble à un secret demandé")
    sec.set_defaults(run=_run_secrets)
