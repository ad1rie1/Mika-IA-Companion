"""Écrire ses serveurs (ADR 0331–0333) : déclarer une machine, la modifier, la supprimer, régler le niveau de Mika ; ses
comptes (une entrée du coffre, « réservé aux personnes ») ; sa clé d'hôte (la confirmer, l'oublier) ; ses commandes
sensibles ; ses partages ; fermer une session ouverte.

- **Qui** (``reach.py``) : déclarer, à soi ; ce qui la décrit (nom, clé, à quoi elle sert, étiquettes) et ses comptes, à
  qui l'administre ; son adresse, son port, ses routes et sa clé d'hôte (ADR 0331 : ses secrets ne partent que vers
  l'hôte qu'il a confirmé), « réservé aux personnes » sur un compte, le niveau de Mika, les commandes sensibles, les
  partages et la supprimer, à son propriétaire. Fermer une session : la sienne, ou n'importe laquelle de sa machine au
  propriétaire.
- **Un compte** nomme une entrée du coffre qu'elle voit (la sienne, ou partagée avec elle) qui porte un secret (un
  identifiant, une clé d'API, une clé SSH) : jamais une valeur ici. Le serveur s'en sert seul au moment de se connecter.
- **Une clé d'hôte se confirme par son propriétaire** : l'empreinte qu'il a vue, telle que la base l'a vue.
- Chaque écriture se pousse au direct (la base le dit : ``live.py``) et s'audite (``moi.serveur_<geste>`` : qui, quelle
  machine, jamais une valeur). Un geste qui retire un accès (un partage, un compte) revérifie aussitôt les terminaux
  ouverts : celui qui l'a perdu se ferme avant la réponse. Une création redite avec la même clé d'envoi ne refait rien
  (``Call.once``). Un refus de la base (un nom vide, un hôte illisible, une clé prise) est un 400 en mots.
"""

from __future__ import annotations

from typing import Any

from mika.app.domains.bastion.api.read import machine as machine_page
from mika.app.domains.bastion.api.shapes import host_key_json, machine_json, start_list
from mika.app.domains.bastion.reach import (
    admin_machine,
    me_key,
    number,
    opened_session,
    owned_machine,
    reads_all,
    store_of,
)
from mika.app.domains.bastion.settings import BastionSettings
from mika.app.me.api import Call, Denied, missing
from mika.app.me.sharing import people
from mika.contracts.bastion import START_LINE_MAX, machine_resource
from mika.ports.bastion import (
    HER,
    LEVEL_RANK,
    NAME_MAX,
    NOTE_MAX,
    PATTERN_MAX,
    PURPOSE_MAX,
    REASON_MAX,
    ROUTES_MAX,
    SHARE_RANK,
    TAGS_MAX,
    BastionError,
    Machine,
    MachineChange,
    MachineDraft,
    machine_host,
    machine_routes,
    person_key,
)
from mika.ports.vault import KEY, LOGIN, SSH_KEY
from mika.runtime.operations import audit
from mika.vocab.ownership import OWNED

#: les sortes d'entrées du coffre qui servent de secret à un compte
ACCOUNT_KINDS = (LOGIN, KEY, SSH_KEY)
#: le registre des terminaux ouverts (``api/terminal.py``), un port du noyau
TERMINALS = "bastion_terminals"
ONLY_OWNER_ADDRESS = ("Seul son propriétaire change son adresse, son port ou ses routes : ses secrets ne partent que "
                      "vers l'hôte qu'il a confirmé.")
ONLY_OWNER_PEOPLE = "Seul son propriétaire décide qu'un compte est réservé aux personnes, ou ne l'est plus."


def refused(exc: BastionError) -> Denied:
    return Denied(400, str(exc)[:300] or "Refusé.")


async def gesture(call: Call, what: str, machine: int) -> None:
    """L'audit d'un geste sur une machine (ADR 0334 : loger ce qu'un utilisateur fait) — qui, laquelle ; jamais une
    valeur."""
    await audit(call.kernel, f"moi.serveur_{what}", by=call.me.handle, subject_kind="machine", subject=str(machine))


async def recheck(call: Call, machine: int) -> None:
    """Les terminaux ouverts sur cette machine (ou qui y rebondissent), revérifiés tout de suite : qui a perdu son
    accès voit le sien se fermer avant la réponse."""
    terminals = call.port(TERMINALS)
    if terminals is not None:
        await terminals.recheck({machine})


def _moves(call: Call, m: Machine) -> bool:
    """La demande change-t-elle son adresse, son port ou ses routes (ce qui ne change pas ne compte pas : un client
    qui renvoie toute la fiche passe) ?"""
    try:
        host = machine_host(call.arg("host", limit=300)) if "host" in call.data else m.host
        routes = set(machine_routes(_strings(call, "routes", ROUTES_MAX, 40) or (), itself=m.id)) \
            if "routes" in call.data else set(m.routes)
    except BastionError:
        return True  # illisible : c'est bien une autre adresse ou d'autres routes qu'on demande
    port = _port(call)
    return host != m.host or (port is not None and port != m.port) or routes != set(m.routes)


def _strings(call: Call, name: str, limit: int, size: int) -> tuple[str, ...] | None:
    return tuple(call.strings(name, limit=limit, size=size)) if name in call.data else None


def _port(call: Call) -> int | None:
    if "port" not in call.data:
        return None
    raw = call.data.get("port")
    if not isinstance(raw, int) or isinstance(raw, bool):
        raise Denied(400, "« port » : un nombre entre 1 et 65535.", {"port": "un nombre"})
    return raw


def _level(call: Call) -> str:
    level = call.arg("level", limit=20)
    if level not in LEVEL_RANK:
        raise Denied(400, "« level » : invisible, connait, accord ou seule.", {"level": "un niveau"})
    return level


# ── ses machines ──


async def create(call: Call) -> dict[str, Any]:
    """``POST …/serveurs/machines/creer`` : une machine à soi (``name``, ``host`` ; ``port``, ``key``, ``purpose``,
    ``tags``, ``routes``, ``level`` — Invisible par défaut)."""
    store, me = store_of(call), me_key(call)
    given: dict[str, Any] = {"port": _port(call), "routes": _strings(call, "routes", ROUTES_MAX, 40),
                             "level": _level(call) if "level" in call.data else None}
    draft = MachineDraft(name=call.arg("name", limit=NAME_MAX), host=call.arg("host", limit=300),
                         key=call.arg("key", limit=60), purpose=call.arg("purpose", limit=PURPOSE_MAX),
                         tags=_strings(call, "tags", TAGS_MAX, 60) or (),
                         **{k: v for k, v in given.items() if v})  # absent : le défaut du port

    async def make() -> dict[str, Any]:
        try:
            m = store.add_machine(me, draft)
        except BastionError as exc:
            raise refused(exc) from None
        await gesture(call, "machine", m.id)
        return {"ok": True, "message": f"« {m.name} » déclarée.", "machine": machine_json(call, m, OWNED, {})}

    return await call.once(make)


async def edit(call: Call) -> dict[str, Any]:
    """``POST …/machines/<n>/modifier`` : ce qui la décrit — à qui l'administre ; son adresse, son port et ses routes,
    à son propriétaire seul (ADR 0331 ; une autre adresse remet ses clés d'hôte à confirmer et referme le réseau
    local : la base le tient) ; le niveau de Mika : ``niveau``."""
    m, access = admin_machine(call, call.request.path_params["machine"])
    if "level" in call.data:
        raise Denied(400, "Son niveau à elle se règle à part (…/niveau), par le propriétaire.", {"level": "à part"})
    if access != OWNED and _moves(call, m):
        raise Denied(403, ONLY_OWNER_ADDRESS)
    change = MachineChange(
        name=call.arg("name", limit=NAME_MAX) if "name" in call.data else None,
        key=call.arg("key", limit=60) if "key" in call.data else None,
        host=call.arg("host", limit=300) if "host" in call.data else None, port=_port(call),
        purpose=call.arg("purpose", limit=PURPOSE_MAX) if "purpose" in call.data else None,
        tags=_strings(call, "tags", TAGS_MAX, 60), routes=_strings(call, "routes", ROUTES_MAX, 40))
    try:
        store_of(call).edit_machine(m.id, change)
    except BastionError as exc:
        raise refused(exc) from None
    await gesture(call, "machine", m.id)
    await recheck(call, m.id)  # une autre adresse : le réseau local s'est peut-être refermé sous un terminal
    return {"ok": True, "message": "Enregistré.", "machine": await machine_page(call)}


async def level(call: Call) -> dict[str, Any]:
    """``POST …/machines/<n>/niveau`` : ce que Mika peut y faire (ADR 0333), par son propriétaire."""
    m = owned_machine(call, call.request.path_params["machine"])
    try:
        store_of(call).edit_machine(m.id, MachineChange(level=_level(call)))
    except BastionError as exc:
        raise refused(exc) from None
    await gesture(call, "niveau", m.id)
    return {"ok": True, "message": "Niveau enregistré.", "machine": await machine_page(call)}


async def delete(call: Call) -> dict[str, Any]:
    """``POST …/machines/<n>/supprimer`` : la machine part avec ses comptes, ses partages, ses sessions et leurs écrans,
    ses procédures ; ses terminaux ouverts se ferment ; son tableau de droits réglé part aussi."""
    m = owned_machine(call, call.request.path_params["machine"])
    terminals = call.port(TERMINALS)
    if terminals is not None:
        await terminals.close_machine(m.id, by=me_key(call), reason="machine supprimée")
    store_of(call).drop_machine(m.id)
    settings = call.api.settings
    if settings is not None:
        await settings.of(BastionSettings).forget_tables([machine_resource(m.id)])
    await gesture(call, "machine", m.id)
    return {"ok": True, "message": f"« {m.name} » supprimée."}


# ── ses comptes ──


def _entry(call: Call) -> tuple[int, str]:
    """L'entrée du coffre d'un compte : une qu'elle voit (la sienne, ou partagée avec elle), qui porte un secret et
    un identifiant — celui du compte (ADR 0342). Rend son numéro et cet identifiant."""
    entry = call.number("entry", 0, 0, 10**18)
    if not entry:
        raise Denied(400, "« entry » : l'entrée du coffre qui porte son secret.", {"entry": "valeur requise"})
    vault, me = call.port("vault"), me_key(call)
    found = vault.entry(entry) if vault is not None else None
    if found is None or not (found.owner == me or vault.shared_level(found.id, me)):
        raise Denied(400, "Cette entrée du coffre n'est pas à toi, ni partagée avec toi.", {"entry": "introuvable"})
    if found.kind not in ACCOUNT_KINDS:
        raise Denied(400, "Un compte se sert d'un identifiant, d'une clé d'API ou d'une clé SSH du coffre.",
                     {"entry": "sans secret"})
    login = (found.login or "").strip()
    if not login:
        raise Denied(400, f"« {found.name} » n'a pas d'identifiant : ajoute-le dans le coffre, le compte le prend là.",
                     {"entry": "sans identifiant"})
    return found.id, login


def _account_of(call: Call, machine: int) -> Any:
    account = store_of(call).account(number(call.request.path_params["account"]))
    if account is None or account.machine != machine:
        raise missing()
    return account


async def account_create(call: Call) -> dict[str, Any]:
    """``POST …/machines/<n>/comptes/creer`` : ``entry`` (son identifiant est celui de l'entrée, ADR 0342 ; un
    ``user`` envoyé est ignoré) ; ``people_only`` (jamais à Mika), ``note``."""
    m, _access = admin_machine(call, call.request.path_params["machine"])
    entry, user = _entry(call)

    async def make() -> dict[str, Any]:
        try:
            a = store_of(call).add_account(m.id, user, entry, people_only=call.flag("people_only"),
                                           note=call.arg("note", limit=NOTE_MAX))
        except BastionError as exc:
            raise refused(exc) from None
        await gesture(call, "compte", m.id)
        return {"ok": True, "message": f"Compte « {a.user} » ajouté.", "account": a.id}

    return await call.once(make)


async def account_edit(call: Call) -> dict[str, Any]:
    """``POST …/machines/<n>/comptes/<a>/modifier`` : son entrée (et avec elle son identifiant, ADR 0342 ; un ``user``
    envoyé est ignoré), sa note ; « réservé aux personnes », au propriétaire seul (une barrière qu'il pose, comme le
    niveau de Mika). Une autre entrée ou un autre identifiant ramènent ses procédures validées à « proposée » (la base
    le tient)."""
    m, access = admin_machine(call, call.request.path_params["machine"])
    a = _account_of(call, m.id)
    if access != OWNED and "people_only" in call.data and call.flag("people_only") != a.people_only:
        raise Denied(403, ONLY_OWNER_PEOPLE)
    entry, user = _entry(call) if "entry" in call.data else (None, None)
    try:
        store_of(call).edit_account(
            a.id, user=user, entry=entry,
            people_only=call.flag("people_only") if "people_only" in call.data else None,
            note=call.arg("note", limit=NOTE_MAX) if "note" in call.data else None)
    except BastionError as exc:
        raise refused(exc) from None
    await gesture(call, "compte", m.id)
    return {"ok": True, "message": "Compte enregistré."}


async def account_delete(call: Call) -> dict[str, Any]:
    """``POST …/machines/<n>/comptes/<a>/supprimer`` : un partage borné à ce compte part avec lui."""
    m, _access = admin_machine(call, call.request.path_params["machine"])
    a = _account_of(call, m.id)
    store_of(call).drop_account(a.id)
    await gesture(call, "compte", m.id)
    await recheck(call, m.id)  # les terminaux ouverts par ce compte se ferment
    return {"ok": True, "message": f"Compte « {a.user} » retiré."}


# ── sa clé d'hôte ──


async def host_key_confirm(call: Call) -> dict[str, Any]:
    """``POST …/machines/<n>/cle-hote/confirmer`` : ``fingerprint``, l'empreinte vue, telle que la fiche la montre —
    par son propriétaire seul (ADR 0331), jamais par elle ; l'ancienne confirmée devient « remplacée »."""
    m = owned_machine(call, call.request.path_params["machine"])
    fingerprint = call.arg("fingerprint", limit=120).strip()
    if not fingerprint:
        raise Denied(400, "« fingerprint » : l'empreinte que tu as vérifiée.", {"fingerprint": "valeur requise"})
    try:
        k = store_of(call).confirm_host_key(m.id, fingerprint, me_key(call))
    except BastionError as exc:
        raise refused(exc) from None
    await gesture(call, "cle_hote", m.id)
    return {"ok": True, "message": "Clé d'hôte confirmée.", "host_key": host_key_json(k, call)}


async def host_key_forget(call: Call) -> dict[str, Any]:
    """``POST …/machines/<n>/cle-hote/oublier`` : la clé confirmée repasse « à confirmer » ; la prochaine connexion
    redemande l'empreinte, à son propriétaire (lui seul la confirme, lui seul l'oublie ; un opérateur la remet à
    confirmer depuis la console)."""
    m = owned_machine(call, call.request.path_params["machine"])
    done = store_of(call).reset_host_key(m.id, me_key(call))
    if done:
        await gesture(call, "cle_hote", m.id)
    return {"ok": True, "message": "Clé oubliée : elle se confirmera à la prochaine connexion." if done
            else "Aucune clé n'était confirmée."}


# ── ses commandes sensibles ──


async def sensitive_add(call: Call) -> dict[str, Any]:
    """``POST …/machines/<n>/sensibles/ajouter`` : une commande ou un chemin de plus (``pattern``, ``why``)."""
    m = owned_machine(call, call.request.path_params["machine"])
    try:
        rule = store_of(call).add_sensitive(m.id, call.arg("pattern", limit=PATTERN_MAX), me_key(call),
                                            why=call.arg("why", limit=REASON_MAX))
    except BastionError as exc:
        raise refused(exc) from None
    await gesture(call, "sensibles", m.id)
    return {"ok": True, "message": f"« {rule.pattern} » demandera toujours ton accord ici.", "rule": rule.id}


async def sensitive_remove(call: Call) -> dict[str, Any]:
    """``POST …/machines/<n>/sensibles/retirer`` : une commande de la liste de départ du serveur (``key`` : sa clé, ou
    le motif que l'opérateur y a ajouté) ne vaut plus ici."""
    m = owned_machine(call, call.request.path_params["machine"])
    key = " ".join(call.arg("key", limit=START_LINE_MAX).split())
    if key not in {k for k, _label, _why in start_list(call).entries()}:
        raise Denied(400, "« key » : une commande de la liste de départ.", {"key": "inconnue"})
    try:
        rule = store_of(call).add_sensitive(m.id, key, me_key(call), removed=True,
                                            why=call.arg("why", limit=REASON_MAX))
    except BastionError as exc:
        raise refused(exc) from None
    await gesture(call, "sensibles", m.id)
    return {"ok": True, "message": "Retirée pour cette machine ; elle reste dans la liste de départ.",
            "rule": rule.id}


async def sensitive_drop(call: Call) -> dict[str, Any]:
    """``POST …/machines/<n>/sensibles/<r>/supprimer`` : un ajout retiré, ou une commande par défaut rendue."""
    m = owned_machine(call, call.request.path_params["machine"])
    store = store_of(call)
    raw = number(call.request.path_params["rule"])
    if not any(r.id == raw for r in store.sensitive_rules(m.id)):
        raise missing()
    store.drop_sensitive(raw)
    await gesture(call, "sensibles", m.id)
    return {"ok": True, "message": "Enregistré."}


# ── ses partages ──


async def share(call: Call) -> dict[str, Any]:
    """``POST …/machines/<n>/partager`` : ``person``, ``level`` (``connecter``, ``administrer`` ; vide : retirer) ;
    ``account`` : le seul compte qu'il ouvre (0 : tous)."""
    m = owned_machine(call, call.request.path_params["machine"])
    store, me = store_of(call), me_key(call)
    person = person_key(call.arg("person", limit=200))
    level_ = call.arg("level", limit=20)
    if not person:
        raise Denied(400, "« person » : la personne avec qui tu partages.", {"person": "valeur requise"})
    if person == me:
        raise Denied(400, "C'est déjà ta machine.", {"person": "c'est toi"})
    if level_ and not SHARE_RANK.get(level_):
        raise Denied(400, "« level » : connecter ou administrer (vide : retirer).", {"level": "un niveau"})
    if not level_:
        found = store.shares(machine=m.id, person=person)
        for s in found:
            store.unshare(s.id)
        if found:
            await gesture(call, "partage", m.id)
            await recheck(call, m.id)  # ses terminaux ouverts sur cette machine se ferment
        return {"ok": True, "message": "Partage retiré." if found else "Ce partage n'était plus là."}
    if person not in {person_key(p["person"]) for p in people(call)}:
        raise Denied(400, "Un partage va à une personne qui a un compte.", {"person": "personne inconnue"})
    try:
        store.share(m.id, person, level_, me, account=call.number("account", 0, 0, 10**18))
    except BastionError as exc:
        raise refused(exc) from None
    await gesture(call, "partage", m.id)
    await recheck(call, m.id)  # borné à un autre compte : le terminal d'un compte qu'il n'ouvre plus se ferme
    return {"ok": True, "message": "Partagée."}


async def unshare(call: Call) -> dict[str, Any]:
    """``POST …/machines/<n>/partages/<s>/retirer``."""
    m = owned_machine(call, call.request.path_params["machine"])
    store = store_of(call)
    raw = number(call.request.path_params["share"])
    if not any(s.id == raw for s in store.shares(machine=m.id)):
        raise missing()
    store.unshare(raw)
    await gesture(call, "partage", m.id)
    await recheck(call, m.id)  # ses terminaux ouverts sur cette machine se ferment
    return {"ok": True, "message": "Partage retiré."}


async def quit_share(call: Call) -> dict[str, Any]:
    """``POST …/serveurs/partages/<s>/quitter`` : celle à qui une machine est partagée n'en veut plus."""
    store = store_of(call)
    raw = number(call.request.path_params["share"])
    found = next((s for s in store.shares(person=me_key(call)) if s.id == raw), None)
    if found is None:
        raise missing()
    store.unshare(raw)
    await gesture(call, "partage", found.machine)
    await recheck(call, found.machine)  # ses terminaux ouverts sur cette machine se ferment
    return {"ok": True, "message": "Tu ne la reçois plus."}


# ── fermer une session ──


async def close_session(call: Call) -> dict[str, Any]:
    """``POST …/serveurs/sessions/<s>/fermer`` : la sienne, ou celle d'une autre personne sur sa machine (ADR 0334) —
    son terminal se ferme, son enregistrement s'arrête, Mika perd son rebond. Une session de Mika se ferme d'elle-même
    à la fin de ce qu'elle fait."""
    s, m, _access = opened_session(call, call.request.path_params["session"])
    me = me_key(call)
    if s.ended:
        return {"ok": True, "message": "Elle était déjà fermée."}
    if not (reads_all(m, me) or s.who == me):
        raise Denied(403, "Seul le propriétaire de la machine ferme la session d'une autre personne.")
    if s.who == HER:
        raise Denied(409, "Sa session à elle se ferme d'elle-même à la fin de ce qu'elle fait.")
    terminals = call.port(TERMINALS)
    reason = call.arg("reason", limit=REASON_MAX) or ("fermée par son propriétaire" if s.who != me else "")
    if terminals is None or not await terminals.close(s.id, by=me, reason=reason):
        try:  # aucun terminal ne la tient (le serveur a redémarré) : elle se ferme dans la base
            store_of(call).close_session(s.id, closed_by=me, reason=reason or "plus tenue")
        except BastionError:
            raise missing() from None
    await gesture(call, "session", m.id)
    return {"ok": True, "message": "Session fermée."}


__all__ = ["ACCOUNT_KINDS", "ONLY_OWNER_ADDRESS", "ONLY_OWNER_PEOPLE", "TERMINALS", "account_create", "account_delete",
           "account_edit", "close_session", "create", "delete", "edit", "gesture", "host_key_confirm", "host_key_forget",
           "level", "quit_share", "recheck", "refused", "sensitive_add", "sensitive_drop", "sensitive_remove", "share",
           "unshare"]
