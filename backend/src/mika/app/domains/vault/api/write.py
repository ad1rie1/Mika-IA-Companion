"""Écrire dans son coffre (ADR 0329) : créer une entrée, la modifier (la valeur ancienne part en version), la
supprimer, la mettre en favori, la déplacer, régler ce que Mika en fait, restaurer une version ; ses catégories (les
créer, les régler, les ranger, les supprimer).

- **Qui** : la sienne, tout ; une entrée partagée pour la ``modifier``, son contenu (le nom, l'identifiant, la valeur,
  les notes, le code 2FA, les champs en plus) et ses versions. Ce qui règle l'entrée reste à son propriétaire (403) :
  la clé pour le code, la catégorie, le favori, les sites (là où une app peut l'envoyer), le niveau de Mika, la
  supprimer, la partager.
- **Le niveau de Mika** se range dans la base, sur l'entrée (vide : celui de sa catégorie) ou sur la catégorie : c'est
  la ligne par défaut de son tableau de droits (``plugins/vault/rights.py``). Supprimer une entrée ou une catégorie
  retire aussi son tableau réglé (``VaultSettings.forget_tables``).
- **Une clé SSH** (ADR 0332) ne se tape pas : elle se génère (Ed25519, ou RSA 4096 ; une phrase de passe au choix) ou
  s'importe (``cles-ssh/…``), rangée par défaut dans « Serveurs ». Ni sa clé privée ni sa phrase de passe ne
  ressortent par aucune de ces routes ; sa clé publique est dans sa fiche.
- Chaque écriture s'inscrit à l'historique de l'entrée (le magasin) et se pousse au direct (``live.py``). Une création
  redite avec la même clé d'envoi ne refait rien (``Call.once``). Un refus du magasin (un nom vide, une clé prise, un
  site illisible) est un 400 en mots.
"""

from __future__ import annotations

import asyncio
from typing import Any

from mika.adapters.vault import sshkeys
from mika.adapters.vault.sshkeys import COMMENT_MAX, KEY_TEXT_MAX
from mika.app.domains.vault.api.read import Mine
from mika.app.domains.vault.api.shapes import category_json, entry_json
from mika.app.domains.vault.reach import (
    ONLY_OWNER,
    act,
    category_of,
    editable_entry,
    guard_transport,
    me_key,
    owned_category,
    owned_entry,
    vault_of,
)
from mika.app.domains.vault.settings import VaultSettings
from mika.app.me.api import Call, Denied, missing
from mika.contracts.vault import category_resource, entry_resource
from mika.ports.vault import (
    CATEGORY_NAME_MAX,
    CHARACTERS,
    FIELD_NAME_MAX,
    FIELDS_MAX,
    KEY_MAX,
    KINDS,
    LEVEL_RANK,
    LOGIN,
    LOGIN_MAX,
    NAME_MAX,
    PASSPHRASE,
    SECRET_MAX,
    SITES_MAX,
    EntryChange,
    EntryDraft,
    ExtraDraft,
    Recipe,
    VaultError,
)
from mika.vocab.ownership import OWNED

#: ce qui règle une entrée, et reste à son propriétaire même quand on la partage pour la modifier
OWNER_ONLY = ("key", "category", "favorite", "sites", "level", "twin")
#: un site, une icône, une couleur, la graine d'un code 2FA (une adresse ``otpauth://``) : au plus tant de caractères
SITE_MAX, STYLE_MAX, TOTP_MAX = 300, 40, 2000
#: au plus autant de catégories rangées d'un geste
ORDER_MAX = 500
#: ce qui porte une valeur dans un corps : refusé en clair sur Internet (``reach.guard_transport``)
VALUES = ("secret", "generate", "notes", "totp", "fields")
#: une phrase de passe de clé SSH : au plus tant de caractères
PASSPHRASE_MAX = 1000


def _carries_value(call: Call) -> None:
    """Une écriture qui porte une valeur (la valeur, une recette, les notes, la graine 2FA, des champs) : 403
    ``insecure_transport`` en http hors du réseau local ; renommer, déplacer ou régler, non."""
    if any(k in call.data and call.data[k] not in (None, "", False) for k in VALUES):
        guard_transport(call)


def _refused(exc: VaultError) -> Denied:
    return Denied(400, str(exc)[:300] or "Refusé.")


def _sites(call: Call) -> tuple[str, ...]:
    raw = call.data.get("sites")
    if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
        raise Denied(400, "« sites » : une liste de sites (edf.fr, *.edf.fr).", {"sites": "une liste de sites"})
    if len(raw) > SITES_MAX or any(len(x) > SITE_MAX for x in raw):
        raise Denied(400, f"« sites » : {SITES_MAX} au plus, de {SITE_MAX} caractères chacun.",
                     {"sites": f"{SITES_MAX} au plus"})
    return tuple(raw)


def _extras(call: Call) -> tuple[ExtraDraft, ...]:
    """Ses champs en plus : ``{"name", "value", "sealed"}`` ; en modifiant, ``id`` désigne un champ déjà là, et sans
    ``value`` il garde la sienne."""
    raw = call.data.get("fields")
    bad = Denied(400, "« fields » : une liste de {name, value, sealed}.", {"fields": "une liste de champs"})
    if not isinstance(raw, list) or len(raw) > FIELDS_MAX:
        raise bad
    out = []
    for x in raw:
        if not isinstance(x, dict) or not isinstance(x.get("name"), str) or len(x["name"]) > FIELD_NAME_MAX:
            raise bad
        value = x.get("value")
        if value is not None and (not isinstance(value, str) or len(value) > SECRET_MAX):
            raise bad
        ident = x.get("id", 0)
        if isinstance(ident, bool) or not isinstance(ident, int) or ident < 0:
            raise bad
        out.append(ExtraDraft(name=x["name"], value=value, sealed=x.get("sealed") is True, id=ident))
    return tuple(out)


def recipe_from(raw: Any) -> Recipe:
    """Une recette du générateur dans un corps (``generate`` : ``true``, ou ``{kind, length, upper, digits, symbols,
    words, separator}``) ; ses bornes, c'est le générateur qui les juge."""
    if raw is True:
        return Recipe()
    bad = Denied(400, "« generate » : true, ou {kind, length, upper, digits, symbols, words, separator}.",
                 {"generate": "une recette"})
    if not isinstance(raw, dict):
        raise bad
    kind = raw.get("kind", CHARACTERS)
    numbers = {k: raw.get(k, d) for k, d in (("length", 20), ("words", 5))}
    flags = {k: raw.get(k, True) for k in ("upper", "digits", "symbols")}
    separator = raw.get("separator", "-")
    if kind not in (CHARACTERS, PASSPHRASE) or not isinstance(separator, str) or len(separator) > 3 \
            or any(isinstance(v, bool) or not isinstance(v, int) for v in numbers.values()) \
            or any(not isinstance(v, bool) for v in flags.values()):
        raise bad
    return Recipe(kind=kind, separator=separator, **numbers, **flags)


def _level(call: Call) -> str:
    level = call.arg("level", limit=20)
    if level and level not in LEVEL_RANK:
        raise Denied(400, "« level » : invisible, connait, accord ou seule (vide : celui de la catégorie).",
                     {"level": "un niveau connu"})
    return level


def _category(call: Call) -> int:
    raw = call.arg("category", "0", limit=20) or "0"
    if not raw.isdigit():
        raise missing()
    return owned_category(call, raw).id if int(raw) else 0


def _json(call: Call, e: Any, level: str) -> dict[str, Any]:
    if level == OWNED:
        return Mine(call).json(e)
    return entry_json(call, e, level, category=category_of(call, e, {}))


async def _forget(call: Call, resource: str) -> None:
    """Le tableau de droits réglé d'une entrée ou d'une catégorie qui n'est plus (``VaultSettings``)."""
    settings = call.api.settings
    if settings is not None:
        await settings.of(VaultSettings).forget_tables([resource])


# ── une entrée ──


async def create(call: Call) -> dict[str, Any]:
    """Une entrée neuve dans son coffre : ``kind`` (``login``, ``cle``, ``note``), ``name``, ``key`` (vide : tirée du
    nom), ``category``, ``login``, ``secret`` ou ``generate`` (le serveur la tire), ``sites``, ``notes``, ``totp``,
    ``fields``, ``favorite``, ``level`` (vide : celui de la catégorie), ``icon`` (vide : ses initiales)."""
    store, me = vault_of(call), me_key(call)
    _carries_value(call)
    kind = call.arg("kind", LOGIN, limit=10) or LOGIN
    if kind not in KINDS:
        raise Denied(400, "« kind » : login, cle ou note.", {"kind": "une sorte connue"})
    draft = EntryDraft(
        name=call.arg("name", limit=NAME_MAX), kind=kind, key=call.arg("key", limit=KEY_MAX),
        category=_category(call), login=call.arg("login", limit=LOGIN_MAX),
        secret=call.arg("secret", limit=SECRET_MAX),
        generate=recipe_from(call.data["generate"]) if call.data.get("generate") not in (None, False) else None,
        sites=_sites(call) if "sites" in call.data else (), notes=call.arg("notes", limit=SECRET_MAX),
        totp=call.arg("totp", limit=TOTP_MAX), fields=_extras(call) if "fields" in call.data else (),
        favorite=call.flag("favorite"), level=_level(call) or None, icon=call.arg("icon", limit=STYLE_MAX))

    async def make() -> dict[str, Any]:
        try:
            e = store.create(me, draft, act(call))
        except VaultError as exc:
            raise _refused(exc) from None
        return {"ok": True, "message": f"« {e.name} » est rangée dans ton coffre.", "entry": _json(call, e, OWNED)}

    return await call.once(make)


def _ssh_place(call: Call) -> int | None:
    """La catégorie d'une clé SSH : absente, « Serveurs » (née au premier besoin) ; 0, hors catégorie."""
    return None if call.data.get("category") in (None, "") else _category(call)


def _sealed_text(call: Call, name: str, limit: int) -> str:
    """Un texte à sceller, lu dans le corps seul : jamais dans l'adresse, qu'un journal d'accès garde."""
    if name in call.request.query_params:
        raise Denied(400, f"« {name} » : dans le corps de la requête, jamais dans l'adresse.", {name: "dans le corps"})
    return call.arg(name, limit=limit)


async def ssh_generate(call: Call) -> dict[str, Any]:
    """``POST …/coffre/cles-ssh/generer`` : une clé SSH neuve dans son coffre — ``name`` ; ``kind`` (``ed25519`` par
    défaut, ``rsa`` : 4096 bits, pour une très vieille machine), ``passphrase`` (facultative : la clé est chiffrée
    avec, la phrase scellée à côté ; dans le corps, en https ou sur le réseau local), ``key``, ``category`` (absente :
    « Serveurs »), ``login`` (le compte qui s'en sert), ``comment`` (celui de sa clé publique), ``level``. La réponse a
    sa clé publique (``entry.ssh``), jamais sa clé privée ni sa phrase de passe."""
    store, me = vault_of(call), me_key(call)
    passphrase = _sealed_text(call, "passphrase", PASSPHRASE_MAX)
    if passphrase:
        guard_transport(call)
    kind = call.arg("kind", sshkeys.ED25519, limit=20) or sshkeys.ED25519
    if kind not in sshkeys.KINDS:
        raise Denied(400, "« kind » : ed25519 ou rsa.", {"kind": "ed25519 ou rsa"})
    name, key = call.arg("name", limit=NAME_MAX), call.arg("key", limit=KEY_MAX)
    place, login = _ssh_place(call), call.arg("login", limit=LOGIN_MAX)
    comment, level = call.arg("comment", limit=COMMENT_MAX), _level(call) or None
    who = act(call)

    async def make() -> dict[str, Any]:
        try:  # une RSA de 4096 bits prend quelques dixièmes de seconde : hors de la boucle
            e = await asyncio.to_thread(store.generate_ssh_key, me, name, who, key=key, category=place, login=login,
                                        comment=comment, level=level, kind=kind, passphrase=passphrase)
        except VaultError as exc:
            raise _refused(exc) from None
        return {"ok": True, "message": f"« {e.name} » est rangée dans ton coffre : pose sa clé publique sur la machine.",
                "entry": _json(call, e, OWNED)}

    return await call.once(make)


async def ssh_import(call: Call) -> dict[str, Any]:
    """``POST …/coffre/cles-ssh/importer`` : ``private_key`` (le texte de son fichier) et ``passphrase`` s'il en faut
    une, dans le corps, en https ou sur le réseau local (403 ``insecure_transport``) ; le reste comme ``generer``.
    Une clé illisible, d'une sorte refusée ou une phrase fausse : 400 en mots, sans rien de la clé."""
    guard_transport(call)
    store, me = vault_of(call), me_key(call)
    private = _sealed_text(call, "private_key", KEY_TEXT_MAX)
    passphrase = _sealed_text(call, "passphrase", PASSPHRASE_MAX)
    name, key = call.arg("name", limit=NAME_MAX), call.arg("key", limit=KEY_MAX)
    place, login = _ssh_place(call), call.arg("login", limit=LOGIN_MAX)
    comment, level = call.arg("comment", limit=COMMENT_MAX), _level(call) or None

    who = act(call)

    async def make() -> dict[str, Any]:
        try:  # ouvrir une clé chiffrée coûte (bcrypt, PBKDF2 : plafonnés, ``sshkeys.check_cost``) : hors de la boucle
            e = await asyncio.to_thread(store.import_ssh_key, me, name, private, who, passphrase=passphrase, key=key,
                                        category=place, login=login, comment=comment, level=level)
        except VaultError as exc:
            raise _refused(exc) from None
        return {"ok": True, "message": f"« {e.name} » est rangée dans ton coffre.", "entry": _json(call, e, OWNED)}

    return await call.once(make)


def _text(call: Call, name: str, limit: int) -> str | None:
    return call.arg(name, limit=limit) if name in call.data else None


async def edit(call: Call) -> dict[str, Any]:
    """Modifier une entrée : seuls les champs présents changent. Une valeur neuve (``secret``, ou ``generate``) pousse
    l'ancienne dans ses versions ; ``notes`` ou ``totp`` vides les retirent ; ``fields`` remplace la liste ; ``twin`` à
    0 : ce n'est plus un doublon à revoir. Ce qui règle l'entrée reste à son propriétaire (``OWNER_ONLY``)."""
    e, level = editable_entry(call, call.request.path_params["entry"])
    if level != OWNED and any(k in call.data for k in OWNER_ONLY):
        raise Denied(403, ONLY_OWNER)
    _carries_value(call)
    twin = call.data.get("twin")
    if "twin" in call.data and twin != 0:
        raise Denied(400, "« twin » : 0, ce n'est plus un doublon à revoir.", {"twin": "0"})
    generate = call.data.get("generate")
    change = EntryChange(
        name=_text(call, "name", NAME_MAX), key=_text(call, "key", KEY_MAX),
        category=_category(call) if "category" in call.data else None, login=_text(call, "login", LOGIN_MAX),
        secret=_text(call, "secret", SECRET_MAX),
        generate=recipe_from(generate) if generate not in (None, False) else None,
        sites=_sites(call) if "sites" in call.data else None, notes=_text(call, "notes", SECRET_MAX),
        totp=_text(call, "totp", TOTP_MAX), fields=_extras(call) if "fields" in call.data else None,
        favorite=call.flag("favorite") if "favorite" in call.data else None,
        level=_level(call) if "level" in call.data else None, twin=0 if "twin" in call.data else None,
        icon=_style(call, "icon"))
    try:
        changed = vault_of(call).edit(e.id, change, act(call))
    except VaultError as exc:
        raise _refused(exc) from None
    return {"ok": True, "message": "Enregistrée.", "entry": _json(call, changed, level)}


async def delete(call: Call) -> dict[str, Any]:
    """Supprimer une entrée, avec ses versions, son historique, ses partages, ses cartes et ses apps : une app qui la
    demande reçoit ensuite « introuvable »."""
    e = owned_entry(call, call.request.path_params["entry"])
    vault_of(call).delete(e.id)
    await _forget(call, entry_resource(e.id))
    return {"ok": True, "message": f"« {e.name} » est supprimée, avec ses versions et son historique."}


async def duplicate(call: Call) -> dict[str, Any]:
    """Une copie de l'une de ses entrées, dans son coffre (« … (copie) ») : ses valeurs copiées scellé à scellé, sur le
    serveur — aucune ne passe par l'écran ; ni ses versions, ni ses partages, ni ses apps, ni son historique."""
    e = owned_entry(call, call.request.path_params["entry"])

    async def make() -> dict[str, Any]:
        try:
            copy = vault_of(call).duplicate(e.id, act(call))
        except VaultError as exc:
            raise _refused(exc) from None
        return {"ok": True, "message": f"« {copy.name} » est rangée dans ton coffre.", "entry": _json(call, copy, OWNED)}

    return await call.once(make)


async def _owner_change(call: Call, change: EntryChange, said: str) -> dict[str, Any]:
    e = owned_entry(call, call.request.path_params["entry"])
    try:
        changed = vault_of(call).edit(e.id, change, act(call))
    except VaultError as exc:
        raise _refused(exc) from None
    return {"ok": True, "message": said, "entry": _json(call, changed, OWNED)}


async def favorite(call: Call) -> dict[str, Any]:
    """``favorite`` : vrai, en favori ; faux, retirée des favoris."""
    on = call.flag("favorite")
    return await _owner_change(call, EntryChange(favorite=on), "En favori." if on else "Retirée des favoris.")


async def move(call: Call) -> dict[str, Any]:
    """Dans une autre de ses catégories (``category`` ; 0 : hors catégorie — invisible à Mika sans son propre
    niveau)."""
    return await _owner_change(call, EntryChange(category=_category(call)), "Déplacée.")


async def level(call: Call) -> dict[str, Any]:
    """Ce que Mika en fait (``level`` : ``LEVELS`` ; vide : celui de sa catégorie), rangé sur l'entrée."""
    return await _owner_change(call, EntryChange(level=_level(call)), "Niveau enregistré.")


async def restore(call: Call) -> dict[str, Any]:
    """Une ancienne valeur (``version``) redevient la valeur ; celle d'aujourd'hui va aux versions."""
    e, level_ = editable_entry(call, call.request.path_params["entry"])
    raw = call.arg("version", limit=20)
    store = vault_of(call)
    if not raw.isdigit() or not any(v.id == int(raw) for v in store.versions(e.id)):
        raise missing()
    try:
        changed = store.restore(e.id, int(raw), act(call))
    except VaultError as exc:
        raise _refused(exc) from None
    return {"ok": True, "message": "Version restaurée.", "entry": _json(call, changed, level_)}


# ── ses catégories ──


def _style(call: Call, name: str) -> str | None:
    return call.arg(name, limit=STYLE_MAX) if name in call.data else None


async def category_create(call: Call) -> dict[str, Any]:
    """Une catégorie de plus : ``name``, ``icon``, ``color``, ``level`` (ce que Mika fait de ses entrées ; par défaut
    « Le connaît »)."""
    store, me = vault_of(call), me_key(call)
    name, icon, color, lv = (call.arg("name", limit=CATEGORY_NAME_MAX), call.arg("icon", limit=STYLE_MAX),
                             call.arg("color", limit=STYLE_MAX), _level(call))

    async def make() -> dict[str, Any]:
        try:
            c = store.add_category(me, name, icon=icon, color=color, **({"level": lv} if lv else {}))
        except VaultError as exc:
            raise _refused(exc) from None
        return {"ok": True, "message": f"Catégorie « {c.name} » créée.", "category": category_json(c)}

    return await call.once(make)


async def category_edit(call: Call) -> dict[str, Any]:
    """Régler une catégorie : ``name``, ``icon``, ``color``, ``level``, ``position`` — seuls ceux présents."""
    c = owned_category(call, call.request.path_params["category"])
    lv = _level(call) if "level" in call.data else None
    if lv == "":
        raise Denied(400, "« level » : une catégorie a toujours son niveau.", {"level": "un niveau connu"})
    try:
        changed = vault_of(call).edit_category(
            c.id, name=_text(call, "name", CATEGORY_NAME_MAX), icon=_style(call, "icon"), color=_style(call, "color"),
            level=lv, position=call.number("position", 0, low=0) if "position" in call.data else None)
    except VaultError as exc:
        raise _refused(exc) from None
    return {"ok": True, "message": "Catégorie enregistrée.", "category": category_json(changed)}


async def category_order(call: Call) -> dict[str, Any]:
    """Ranger ses catégories : ``order``, leurs numéros dans l'ordre voulu ; celles qu'il ne nomme pas suivent."""
    raw = call.data.get("order")
    if not isinstance(raw, list) or len(raw) > ORDER_MAX or not all(isinstance(i, int) and not isinstance(i, bool)
                                                                     for i in raw):
        raise Denied(400, "« order » : la liste des numéros de tes catégories.", {"order": "des numéros"})
    for i in raw:
        owned_category(call, i)  # une catégorie qui n'est pas à toi : introuvable, comme ailleurs
    cats = vault_of(call).order_categories(me_key(call), raw)
    return {"ok": True, "message": "Catégories rangées.", "categories": [category_json(c) for c in cats]}


async def category_delete(call: Call) -> dict[str, Any]:
    """Supprimer une catégorie : ses entrées restent, hors catégorie (invisibles à Mika si elles n'ont pas leur
    propre niveau) ; ses partages partent."""
    c = owned_category(call, call.request.path_params["category"])
    vault_of(call).drop_category(c.id)
    await _forget(call, category_resource(c.id))
    return {"ok": True, "message": f"Catégorie « {c.name} » supprimée : ses entrées restent, hors catégorie."}


__all__ = ["OWNER_ONLY", "category_create", "category_delete", "category_edit", "category_order", "create", "delete", "duplicate",
           "edit", "favorite", "level", "move", "recipe_from", "restore", "ssh_generate", "ssh_import"]
