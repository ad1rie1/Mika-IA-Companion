"""Sa commande (ADR 0329, 0310) : ``mika coffre`` — les coffres hors ligne, sans jamais une valeur.

- ``lister`` : les coffres (à qui, combien d'entrées, de catégories, de partages, de cartes en cours) ; avec
  ``--personne``, les entrées d'un coffre — leur nom, leur clé pour le code, leur sorte, leur catégorie, leurs sites,
  ce que Mika en fait —, ni valeur ni identifiant, comme la console ;
- ``importer`` : un fichier exporté (KeePass, Bitwarden, CSV) dans le coffre d'une personne, ses groupes en
  catégories, ce qui arrive invisible à Mika par défaut ; le mot de passe d'un ``.kdbx`` se tape (jamais en argument :
  il resterait dans l'historique du shell) ;
- ``purger`` : l'historique plus ancien que sa durée de garde (un réglage, ``--jours`` pour une autre), et les cartes
  échues.

``importer`` et ``purger`` écrivent : serveur arrêté (le dossier de données est pris, code 3 sinon), et le direct ne
le saurait pas.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import sys
from pathlib import Path
from typing import Any

from mika.adapters.system import RealClock
from mika.adapters.vault import VaultStore
from mika.adapters.vault.imports import KDBX_SIGNATURE, KeePassMissing, read
from mika.app import datadir, schema
from mika.app.cli.common import CLI_BY, with_settings
from mika.app.domains.vault.settings import VaultSettings
from mika.app.settings import Settings
from mika.kernel.clock import DAY
from mika.ports.vault import (
    DUPLICATES,
    INVISIBLE,
    LEVEL_RANK,
    SHOW,
    VIA_IMPORT,
    Act,
    GroupPlan,
    ImportPlan,
    VaultError,
    effective_level,
)


def _store(data: Path, settings: Settings) -> VaultStore:
    """Sa base (déjà à sa dernière révision : ``with_settings`` y a passé chaque base), scellée par la clé du
    serveur."""
    return VaultStore(schema.targets(data)["vault"], settings.box, now=RealClock().now)


def listing(store: VaultStore, person: str) -> dict[str, Any]:
    """Les coffres, ou les entrées d'un coffre : jamais une valeur, ni un identifiant."""
    if not person:
        return {"ok": True, "coffres": [{
            "personne": owner, "entrees": len(store.entries(owner)), "categories": len(store.categories(owner)),
            "partages": len(store.shares(owner=owner)),
            "cartes": sum(1 for c in store.cards() if (e := store.entry(c.entry)) is not None and e.owner == owner)}
            for owner in store.owners()]}
    categories = {c.id: c for c in store.categories(person)}
    return {"ok": True, "personne": person,
            "categories": [{"id": c.id, "nom": c.name, "mika": c.level} for c in categories.values()],
            "entrees": [{"id": e.id, "nom": e.name, "cle": e.key, "sorte": e.kind,
                         "categorie": categories[e.category].name if e.category in categories else "",
                         "sites": list(e.sites), "code_2fa": e.has_totp,
                         "mika": effective_level(e.level, categories[e.category].level
                                                 if e.category in categories else None)}
                        for e in store.entries(person)]}


def _password(data: bytes) -> str:
    """Le mot de passe d'un ``.kdbx``, tapé (ou lu sur l'entrée standard, sans terminal)."""
    if not data.startswith(KDBX_SIGNATURE):
        return ""
    if sys.stdin.isatty():
        return getpass.getpass("Mot de passe du fichier KeePass : ")
    return sys.stdin.readline().rstrip("\n")


def importing(store: VaultStore, args: argparse.Namespace) -> dict[str, Any]:
    """Un fichier dans le coffre d'une personne : chaque groupe en catégorie (une des siennes au même nom, sinon une
    neuve) ou tout hors catégorie (``--groupes aucune``) ; le sort des doublons ; le niveau de Mika."""
    if args.niveau not in LEVEL_RANK or args.doublons not in DUPLICATES:
        return {"ok": False, "error": "--niveau : invisible, connait, accord ou seule ; --doublons : montrer, ignorer "
                                      "ou garder"}
    raw = Path(args.fichier).read_bytes()
    try:
        batch = read(raw, password=_password(raw))
    except (KeePassMissing, VaultError) as exc:
        return {"ok": False, "error": str(exc)}
    groups = {g: GroupPlan(create=g.rsplit("/", 1)[-1]) for g in batch.groups if g} \
        if args.groupes == "categories" else {}
    plan = ImportPlan(groups=groups, duplicates=args.doublons, level=args.niveau)
    try:
        done = store.apply_import(args.personne, batch, plan, Act(CLI_BY, VIA_IMPORT))
    except VaultError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "personne": args.personne, "source": batch.source, "importees": len(done.created),
            "categories_creees": len(done.categories), "doublons": done.duplicates, "laissees": done.skipped}


async def vault_command(settings: Settings, args: argparse.Namespace) -> dict[str, Any]:
    if args.coffre_cmd == "lister":
        store = _store(args.data, settings)
        try:
            return listing(store, args.personne or "")
        finally:
            store.close()
    datadir.hold(args.data)  # serveur arrêté : une seule écriture à la fois, et le direct ne la verrait pas
    try:
        store = _store(args.data, settings)
        try:
            if args.coffre_cmd == "importer":
                return importing(store, args)
            keep = args.jours * DAY if args.jours else settings.of(VaultSettings).options().history_us
            return {"ok": True, "historique": store.purge_history(keep), "cartes": store.purge_cards()}
        finally:
            store.close()
    finally:
        datadir.release(args.data)


def _run_vault(args: argparse.Namespace) -> int:
    out = asyncio.run(with_settings(args.data, lambda settings, _store: vault_command(settings, args)))
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("ok", True) else 1


def add(sub) -> None:  # type: ignore[no-untyped-def]
    """Sa commande et ses sous-commandes, dans l'analyseur de ``mika``."""
    cf = sub.add_parser("coffre", help="le coffre de mots de passe (ADR 0329) : lister, importer, purger, sans "
                                       "jamais une valeur")
    cfsub = cf.add_subparsers(dest="coffre_cmd", required=True)
    ls = cfsub.add_parser("lister", help="les coffres ; avec --personne, les entrées d'un coffre (ni valeur ni "
                                         "identifiant)")
    ls.add_argument("--personne", help="la clé d'une personne (celle que donne GET /api/moi, « person »)")
    im = cfsub.add_parser("importer", help="un export KeePass, Bitwarden ou CSV dans le coffre d'une personne "
                                           "(serveur arrêté)")
    im.add_argument("fichier", help="le fichier exporté (.kdbx, .json, .csv) ; le mot de passe d'un .kdbx se tape")
    im.add_argument("--personne", required=True, help="la clé de la personne dont c'est le coffre")
    im.add_argument("--niveau", default=INVISIBLE,
                    help="son niveau sur ce qui arrive : invisible (par défaut), connait, accord, seule")
    im.add_argument("--doublons", default=SHOW, help="montrer (importés, marqués à revoir), ignorer ou garder")
    im.add_argument("--groupes", choices=("categories", "aucune"), default="categories",
                    help="les groupes du fichier en catégories, ou tout hors catégorie")
    pu = cfsub.add_parser("purger", help="l'historique plus ancien que sa durée de garde, et les cartes échues "
                                         "(serveur arrêté)")
    pu.add_argument("--jours", type=int, default=0, help="garder tant de jours (par défaut : le réglage, un an)")
    cf.set_defaults(run=_run_vault)


__all__ = ["add", "importing", "listing", "vault_command"]
