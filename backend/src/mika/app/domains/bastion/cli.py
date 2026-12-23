"""``mika relais`` (ADR 0392, 0310) : les relais de chacun, hors ligne — les lister, en déclarer un, changer sa clé, le
retirer, le mettre sur une machine ou l'en retirer. Serveur arrêté : la personne derrière un compte se lit dans le
journal, une seule écriture à la fois. Sa clé de branchement se montre une fois, ou part dans un zip prêt à lancer
(``--zip``, ``relay_kit.py``), et ne s'affiche alors pas.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mika.adapters.bastion.store import BastionStore
from mika.adapters.web.accounts import Accounts
from mika.adapters.web.gate import new_key, token_digest
from mika.app import schema
from mika.app.cli.common import CLI_BY, close_offline, offline_kernel
from mika.app.domains.bastion import relay_kit
from mika.app.me.api import person_of
from mika.contracts.self_ import name_of as her_name
from mika.plugins.bastion.inspect import name_of
from mika.ports.bastion import ASK, LEVELS, BastionError, MachineChange, person_key
from mika.ports.relays import KEY_PREFIX, Relay, relay_route, relays_of
from mika.runtime.operations import audit

#: ce qu'on lance sur l'autre machine
USAGE = "mika-relaie https://<adresse du serveur> <clé>"


@dataclass(slots=True)
class Desk:
    """Ce qu'une commande lit et écrit : la base du bastion, le noyau relu, les comptes."""

    store: BastionStore
    kernel: Any
    accounts: Accounts

    def owner(self, username: str) -> str:
        """La clé de la personne d'un compte ; ``BastionError`` s'il n'existe pas."""
        found = self.accounts.by_name(username)
        if found is None:
            raise BastionError(f"aucun compte « {username} »")
        return person_key(person_of(self.kernel.mind.frame(), found[0].handle))

    def relay(self, relay_id: int) -> Relay:
        found = self.store.relay(relay_id)
        if found is None:
            raise BastionError("relais inconnu")
        return found

    async def said(self, what: str, relay: int) -> None:
        await audit(self.kernel, f"cli.{what}", by=CLI_BY, subject_kind="relais", subject=str(relay))


def _line(relay: Relay, desk: Desk) -> dict[str, Any]:
    through = [m.key for m in desk.store.machines(owner=relay.owner) if relay.id in relays_of(m.routes)]
    return {"numéro": relay.id, "nom": relay.name, "clé": relay.key, "à": relay.owner, "niveau": relay.level,
            "machine": relay.hostname or None, "réseaux": list(relay.networks), "machines": through}


async def _list(desk: Desk, args: argparse.Namespace) -> dict[str, Any]:
    owner = desk.owner(args.compte) if args.compte else None
    return {"ok": True, "relais": [_line(r, desk) for r in desk.store.relays(owner=owner)]}


def _checked(args: argparse.Namespace) -> None:
    """Avant tout geste : un zip demandé pourra se faire (le programme est construit, l'adresse est bonne)."""
    if args.zip:
        relay_kit.ready(args.systeme, args.serveur or "")
        if args.zip.exists():
            raise BastionError(f"{args.zip} existe déjà")


def _handed(desk: Desk, relay: Relay, plug: str, args: argparse.Namespace) -> dict[str, Any]:
    """La clé, une fois : dans le zip demandé (lisible de ce compte seul), ou à l'écran."""
    said = {"ok": True, "relais": _line(relay, desk)}
    if not args.zip:
        return {**said, "clé de branchement": plug, "usage": USAGE}
    root = desk.kernel.mind.root
    data = relay_kit.packed(relay, plug, system=args.systeme, server=args.serveur,
                            owner=name_of(desk.kernel.mind.frame(), relay.owner), her=her_name(root.slices["self"].persona))
    with open(os.open(args.zip, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
        out.write(data)
    return {**said, "zip": str(args.zip)}


async def _create(desk: Desk, args: argparse.Namespace) -> dict[str, Any]:
    _checked(args)
    plug = new_key(KEY_PREFIX)
    relay = desk.store.add_relay(desk.owner(args.compte), args.nom, token_digest(plug), key=args.cle or "",
                                 purpose=args.sert or "", level=args.niveau,
                                 packed_for=args.systeme if args.zip else "")
    await desk.said("relais.creer", relay.id)
    return _handed(desk, relay, plug, args)


async def _rekey(desk: Desk, args: argparse.Namespace) -> dict[str, Any]:
    _checked(args)
    plug = new_key(KEY_PREFIX)
    relay = desk.store.rekey_relay(desk.relay(args.relais).id, token_digest(plug),
                                   packed_for=args.systeme if args.zip else "")
    await desk.said("relais.cle", relay.id)
    return _handed(desk, relay, plug, args)


async def _drop(desk: Desk, args: argparse.Namespace) -> dict[str, Any]:
    relay = desk.relay(args.relais)
    desk.store.drop_relay(relay.id)
    await desk.said("relais.retirer", relay.id)
    return {"ok": True, "retiré": relay.name}


async def _join(desk: Desk, args: argparse.Namespace) -> dict[str, Any]:
    """La machine passe d'abord par ce relais (``--seul`` : par lui seul) ; ``detacher`` : plus par lui."""
    relay = desk.relay(args.relais)
    machine = desk.store.by_key(relay.owner, args.machine)
    if machine is None:
        raise BastionError(f"« {args.machine} » n'est pas une machine de la personne à qui est ce relais")
    route = relay_route(relay.id)
    others = [r for r in machine.routes if r != route]
    if args.relais_cmd == "detacher":
        routes = others
        if not routes:
            raise BastionError("c'est sa seule route : donne-lui-en une autre avant")
    else:
        routes = [route] if args.seul else [route, *others]
    after = desk.store.edit_machine(machine.id, MachineChange(routes=tuple(routes)))
    await desk.said(f"relais.{args.relais_cmd}", relay.id)
    return {"ok": True, "machine": after.key, "routes": list(after.routes)}


COMMANDS: dict[str, Callable[[Desk, argparse.Namespace], Awaitable[dict[str, Any]]]] = {
    "lister": _list, "creer": _create, "cle": _rekey, "retirer": _drop, "attacher": _join, "detacher": _join}


async def relays_command(data: Path, args: argparse.Namespace) -> dict[str, Any]:
    kernel = await offline_kernel(data)
    try:
        accounts = Accounts(kernel.mind.store)
        await accounts.open()
        store = BastionStore(schema.targets(data)["bastion"], recordings=data / "bastion", now=kernel.mind.clock.now)
        try:
            return await COMMANDS[args.relais_cmd](Desk(store, kernel, accounts), args)
        except BastionError as exc:
            return {"ok": False, "error": str(exc)}
        finally:
            store.close()
    finally:
        await close_offline(kernel, data)


def _run_relays(args: argparse.Namespace) -> int:
    out = asyncio.run(relays_command(args.data, args))
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("ok", True) else 1


def add(sub) -> None:  # type: ignore[no-untyped-def]
    """Sa commande et ses sous-commandes, dans l'analyseur de ``mika``."""
    rl = sub.add_parser("relais", help="les relais de chacun (ADR 0392 ; serveur arrêté) : un programme posé sur "
                                       "un autre réseau y ouvre une route et y mesure")
    rlsub = rl.add_subparsers(dest="relais_cmd", required=True)
    ls = rlsub.add_parser("lister", help="les relais déclarés, à qui, et les machines qui passent par eux")
    ls.add_argument("--compte", help="ceux d'un compte seulement")
    handed = argparse.ArgumentParser(add_help=False)
    handed.add_argument("--zip", type=Path, help="écrire ce zip, prêt à lancer (le programme, la clé, à qui il est), "
                                                 "plutôt que montrer la clé")
    handed.add_argument("--systeme", choices=list(relay_kit.SYSTEMS), default=relay_kit.WINDOWS,
                        help="le système de la machine où il tournera (défaut : windows)")
    handed.add_argument("--serveur", help="avec --zip : l'adresse par où elle joindra ce serveur (https://…)")
    new = rlsub.add_parser("creer", parents=[handed], help="déclarer un relais ; sa clé de branchement n'est montrée qu'une fois")
    new.add_argument("compte", help="le nom de connexion de la personne à qui il est")
    new.add_argument("nom", help="« La maison », « Le bureau »")
    new.add_argument("--cle", help="sa clé pour le code (tirée du nom sinon)")
    new.add_argument("--sert", help="à quoi il sert : ce qu'elle en lit")
    new.add_argument("--niveau", choices=[k for k, _ in LEVELS], default=ASK,
                     help="ce qu'elle peut y mesurer (défaut : sur accord)")
    for name, said in (("cle", "une autre clé de branchement : l'ancienne ne vaut plus"),
                       ("retirer", "le retirer, avec ses mesures ; ses machines perdent sa route")):
        one = rlsub.add_parser(name, parents=[handed] if name == "cle" else [], help=said)
        one.add_argument("relais", type=int, help="son numéro (« lister »)")
    for name, said in (("attacher", "joindre une machine par ce relais d'abord"),
                       ("detacher", "ne plus la joindre par ce relais")):
        join = rlsub.add_parser(name, help=said)
        join.add_argument("relais", type=int, help="son numéro (« lister »)")
        join.add_argument("machine", help="la clé pour le code de la machine (« nas »)")
        if name == "attacher":
            join.add_argument("--seul", action="store_true", help="par lui seul : ses autres routes partent")
    rl.set_defaults(run=_run_relays)
