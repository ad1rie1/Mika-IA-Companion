"""Ce qu'une personne a du bastion, dans son espace (ADR 0331, 0334, 0310) : la base de son API (``api/``), du
terminal (``api/terminal.py``) et du direct (``live.py``). Ce module n'importe jamais l'API : c'est elle qui le lit.

- **Ses machines** : celles dont elle est la propriétaire (``call.me.person``, sa clé sans ``personne:``). **Celles
  qu'on lui partage**, à un niveau : ``connecter`` (la voir, ses procédures ; ouvrir un terminal par ses comptes — le
  seul que nomme le partage s'il en nomme un) ; ``administrer`` (en plus : la décrire autrement — nom, à quoi elle
  sert, étiquettes —, ses comptes, écrire ses procédures). Ni l'un ni l'autre ne donne son adresse, son port, ses
  routes ni sa clé d'hôte (ADR 0331 : les secrets du propriétaire ne partent que vers l'hôte qu'il a confirmé), « réservé
  aux personnes » sur un compte, les sessions des autres, la décision d'un accord, le niveau de Mika, les commandes
  sensibles, les partages, valider une procédure ni supprimer la machine : c'est au propriétaire.
- **Les portes** : ``opened_machine`` — une machine qui n'est ni à elle ni partagée avec elle est introuvable (404, la
  même réponse qu'une inconnue) ; ``admin_machine`` réserve un geste à qui l'administre (403), ``owned_machine`` au
  propriétaire (403). Une session se lit par ``opened_session`` : la sienne, celle que Mika a ouverte pour elle, et,
  au propriétaire, toutes celles de sa machine (ADR 0334) ; une autre est introuvable. L'opérateur relit tout dans la
  console, pas ici.
- **Ses comptes au terminal** (``person_accounts``) : tous ceux de la machine (« réservés aux personnes » compris) ; à
  qui a un partage borné à un compte, celui-là.
- **Le réseau local** (``local_ok``, ADR 0331) : par la route serveur, une adresse privée ou locale n'est permise qu'à
  un opérateur, ou sur une machine qu'un opérateur a ouverte (ou dont le propriétaire est opérateur : un partage n'y
  joint que l'hôte exact qu'il a déclaré, lui seul le change) — sauf ce que l'opérateur a réglé pour le serveur
  (ouvert à tous les comptes, le serveur lui-même excepté ; fermé à tous). Une autre adresse referme l'ouverture.
- **Pour le direct** : les machines qu'elle voit (``seen_machines``), par les mêmes règles.
"""

from __future__ import annotations

from typing import Any

from mika.app.domains.bastion.hands import operator
from mika.app.domains.vault.reach import person_name
from mika.app.me.api import Call, Denied, missing
from mika.contracts.bastion import local_reach
from mika.plugins.bastion import params_of
from mika.ports.bastion import ADMIN, SHARE_RANK, Account, Machine, Session, person_key
from mika.vocab.ownership import OWNED

ONLY_OWNER = "Seul le propriétaire de cette machine fait ce geste."
ONLY_ADMIN = "Cette machine t'est partagée pour t'y connecter : seul son propriétaire, ou qui l'administre, la règle."


def store_of(call: Call) -> Any:
    """La base du bastion (le port ``bastion``) ; 503 si elle n'est pas branchée."""
    found = call.port("bastion")
    if found is None:
        raise Denied(503, "Les serveurs ne sont pas branchés sur ce serveur.")
    return found


def me_key(call: Call) -> str:
    """Sa clé, telle que le bastion la range (sans ``personne:``)."""
    return person_key(call.me.person)


def number(raw: Any) -> int:
    """Un numéro de la route ; illisible : introuvable."""
    text = str(raw).strip()
    if not text.isdigit() or len(text) > 18:
        raise missing()
    return int(text)


def access_of(store: Any, machine: Machine, me: str) -> str:
    """Son accès à une machine : la sienne (``proprietaire``), son partage (``connecter``, ``administrer``), ou rien."""
    if not me:
        return ""
    return OWNED if machine.owner == me else str(store.shared_level(machine.id, me) or "")


def can_admin(access: str) -> bool:
    return access == OWNED or SHARE_RANK.get(access, 0) >= SHARE_RANK[ADMIN]


def opened_machine(call: Call, raw: Any) -> tuple[Machine, str]:
    """Une machine qu'elle a, et son accès : la sienne, ou qu'on lui partage ; sinon introuvable."""
    store = store_of(call)
    machine = store.machine(number(raw))
    if machine is None:
        raise missing()
    access = access_of(store, machine, me_key(call))
    if not access:
        raise missing()
    return machine, access


def admin_machine(call: Call, raw: Any) -> tuple[Machine, str]:
    """Une machine qu'elle administre : la sienne, ou partagée pour l'administrer (403 pour ``connecter``)."""
    machine, access = opened_machine(call, raw)
    if not can_admin(access):
        raise Denied(403, ONLY_ADMIN)
    return machine, access


def owned_machine(call: Call, raw: Any) -> Machine:
    """Une machine à elle : un partage n'y suffit pas (403)."""
    machine, access = opened_machine(call, raw)
    if access != OWNED:
        raise Denied(403, ONLY_OWNER)
    return machine


def reads_all(machine: Machine, me: str) -> bool:
    """Relit-elle toutes les sessions de cette machine (ADR 0334) ? Son propriétaire seul."""
    return bool(me) and machine.owner == me


def sees_session(session: Session, machine: Machine, me: str) -> bool:
    """Une session qu'elle relit : la sienne, celle que Mika a ouverte pour elle, toutes au propriétaire."""
    return reads_all(machine, me) or (bool(me) and me in (session.who, session.person))


def opened_session(call: Call, raw: Any) -> tuple[Session, Machine, str]:
    """Une session qu'elle relit, sa machine et son accès à la machine ; sinon introuvable (une machine qu'on ne lui
    partage plus garde ses sessions à elle lisibles)."""
    store = store_of(call)
    session = store.session(number(raw))
    machine = store.machine(session.machine) if session is not None else None
    me = me_key(call)
    if session is None or machine is None or not sees_session(session, machine, me):
        raise missing()
    return session, machine, access_of(store, machine, me)


def person_accounts(store: Any, machine: Machine, me: str) -> list[Account]:
    """Les comptes dont elle se sert au terminal : tous (« réservés aux personnes » compris) ; à qui a un partage
    borné à un compte, celui-là."""
    accounts = store.accounts(machine.id)
    if me and me != machine.owner:
        limited = {s.account for s in store.shares(machine=machine.id, person=me) if s.account}
        if limited:
            accounts = [a for a in accounts if a.id in limited]
    return accounts


def local_ok(frame: Any, machine: Machine, me: str) -> str:
    """Ce que la route serveur laisse joindre du réseau local (ADR 0331 ; ``contracts/bastion.py::local_reach``) :
    selon le réglage du serveur, tout à un opérateur, sur une machine qu'un opérateur a ouverte ou dont le
    propriétaire est opérateur ; ouvert à tous, les adresses privées à chacun ; fermé, rien."""
    return local_reach(params_of(frame).local, opened=machine.local_open,
                       operator=(bool(me) and operator(frame, me)) or operator(frame, machine.owner))


def name_of(call: Call, person: str) -> str:
    """Le nom d'une personne par sa clé ; elle (``self``) et une personne oubliée se disent à part."""
    return person_name(call, person) if person else ""


def seen_machines(call: Call) -> frozenset[str]:
    """Le direct (ADR 0308) : les machines qu'elle voit — les siennes, celles qu'on lui partage —, par leur numéro
    (en texte, comme les clés d'un ``Change``)."""
    store = call.port("bastion")
    me = me_key(call)
    if store is None or not me:
        return frozenset()
    ids = {m.id for m in store.machines(owner=me)} | {s.machine for s in store.shares(person=me)}
    return frozenset(str(i) for i in ids)


__all__ = ["ONLY_ADMIN", "ONLY_OWNER", "access_of", "admin_machine", "can_admin", "local_ok", "me_key", "name_of",
           "number", "opened_machine", "opened_session", "owned_machine", "person_accounts", "reads_all",
           "sees_session", "seen_machines", "store_of"]
