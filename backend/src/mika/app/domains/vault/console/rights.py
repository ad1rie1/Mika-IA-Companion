"""Les coffres dans Réglages › Droits (ADR 0329, lot D ; ADR 0310, 0316) : leur sous-onglet — chaque catégorie de
chaque coffre, et chaque entrée réglée à part —, et le tableau de chacune, réglé là : ses lignes (qui, par où, quand,
ce qu'elle en fait), leur ordre. La part du coffre dans cette page (``SORT``, une ``RightsSort`` ; la page,
``app/handmade/rights.py``, et son gabarit, ``handmade/droits/tableau.html``, restent au cadre).

- **La ligne par défaut est le niveau rangé dans la base** (celui de l'entrée, sinon de sa catégorie), que son
  propriétaire choisit dans son coffre : le tableau réglé n'en garde que ses lignes (``VaultSettings.save_vault_table``).
- **L'opérateur ne donne aucun accès** (ADR 0329) : une ligne ne dépasse jamais le niveau de son propriétaire (les
  niveaux au-dessus sont grisés, et refusés à l'enregistrement) ; la ligne par défaut peut seulement descendre — elle
  s'écrit alors dans le coffre, au nom de l'opérateur, par la console (l'historique de l'entrée le dit).
"""

from __future__ import annotations

import secrets
from typing import Annotated, Any
from urllib.parse import urlencode

from markupsafe import Markup
from pydantic import Field, ValidationError
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from starlette.routing import Route

from mika.app.domains.domain import RightsSort
from mika.app.domains.vault.console.reads import color
from mika.app.domains.vault.settings import VaultSettings
from mika.app.handmade.rights import PAGE, one_page
from mika.contracts import identity as identity_c
from mika.contracts.vault import RIGHTS_SORT, VaultRule, category_resource, entry_resource, resource_of
from mika.inspector.pages.rights_tables import choices, rows_of, table_args
from mika.inspector.pages.subjects import subject_url
from mika.inspector.ui import UI, env, secure
from mika.kernel.forms import Knob
from mika.plugins.vault.inspect import (
    FLOORS,
    KIND,
    LEVEL_SAID,
    PREFIX,
    entry_key,
    name_of,
    ruled,
    store_of,
    vaults,
    viewer,
)
from mika.plugins.vault.rights import table_of
from mika.ports.vault import (
    INVISIBLE,
    LEVEL_RANK,
    LEVELS,
    VIA_CONSOLE,
    Act,
    Category,
    Entry,
    EntryChange,
    person_key,
)
from mika.runtime import operations
from mika.vocab.access import OWNER, Table, TableArgs, moved
from mika.vocab.rights import rights_of

#: où « Enregistrer » le tableau d'une catégorie ou d'une entrée envoie son formulaire, et la ligne qu'on ajoute : toi,
#: par tous les canaux, toujours, invisible (fermée)
COFFRE_TABLE = f"{PAGE}/coffre"
NEW_ROW = VaultRule(who=(OWNER,), level=INVISIBLE)
ROWS = 30


class VaultTableArgs(TableArgs):
    """Le tableau d'une ressource du coffre, d'un seul envoi : ses lignes (``TableArgs``) et ce qu'elle en fait, puis
    la ligne par défaut ; la clé de la ressource (``cle`` : ``coffre:categorie:<id>``, ``coffre:entree:<id>``)."""

    cle: Annotated[str, Knob(label="Ressource")] = Field("", max_length=80)
    niveau: Annotated[dict[str, str], Knob(label="Ce qu'elle en fait", advanced=False)] = Field(default_factory=dict)
    defaut_niveau: Annotated[str, Knob(label="Par défaut, ce qu'elle en fait")] = ""


def _found(store: Any, key: str) -> tuple[str, Entry | None, Category | None] | None:
    """La ressource d'une clé de la console (``coffre:…``) : sa clé de tableau, l'entrée ou la catégorie."""
    if store is None or not key.startswith(PREFIX):
        return None
    resource = key[len(PREFIX):]
    got = resource_of(resource)
    if got is None:
        return None
    sort, number = got
    if sort == "entree":
        e = store.entry(number)
        return (resource, e, store.category(e.category) if e is not None and e.category else None) \
            if e is not None else None
    c = store.category(number)
    return (resource, None, c) if c is not None else None


def _table(rights: Any, e: Entry | None, c: Category | None, resource: str) -> Table[VaultRule]:
    """Le tableau d'une entrée (``plugins/vault/rights.py::table_of``), ou celui d'une catégorie : ses lignes réglées,
    son niveau en ligne par défaut."""
    if e is not None:
        return table_of(rights, e, c)
    stored = rights.sort(RIGHTS_SORT).get(resource)
    return Table[VaultRule](lines=tuple(stored.lines) if stored is not None else (),
                            default=VaultRule(level=c.level if c is not None else INVISIBLE))


def _columns(default: str) -> list[dict[str, Any]]:
    """Sa colonne : ce qu'elle en fait — au plus le niveau de son propriétaire (au-dessus : grisé, 🔒)."""
    top = LEVEL_RANK.get(default, 0)
    said = tuple((k, LEVEL_SAID.get(k, text)) for k, text in LEVELS)
    return [{"key": "niveau", "label": "Ce qu'elle en fait", "kind": "pick",
             "choices": choices(said, [k for k, _ in said if LEVEL_RANK[k] > top]),
             "help": "Au plus le niveau choisi par son propriétaire : la console ne donne aucun accès."}]


def _cells(line: VaultRule) -> dict[str, Any]:
    return {"niveau": line.level}


def editor(ui: UI, key: str, csrf: str) -> dict[str, Any] | None:
    """Le tableau d'une catégorie ou d'une entrée, à régler (``handmade/droits/tableau.html``) ; ``None`` : pas une
    ressource du coffre d'ici."""
    store = store_of(ui.kernel.ports)
    found = _found(store, key)
    if found is None:
        return None
    resource, e, c = found
    frame = ui.kernel.mind.frame()
    rights = rights_of(frame.env)
    table = _table(rights, e, c, resource)
    stored = resource in rights.sort(RIGHTS_SORT)
    owner = e.owner if e is not None else c.owner if c is not None else ""
    who = name_of(frame, owner).split(" ", 1)[0]
    name = e.name if e is not None else c.name if c is not None else resource
    rows = rows_of(ui, table.lines, _cells)
    inside = [x for x in store.entries(owner, category=c.id) if x.level is None] if e is None and c is not None else []
    note = (f"{len(inside)} entrée{'s' if len(inside) > 1 else ''} suit ce tableau ; celles qui sont réglées à part ont "
            "le leur." if e is None else "Réglée à part : son tableau est le sien, les lignes de sa catégorie ne valent "
                                         "pas pour elle.")
    return {"id": "coffre", "key": key,
            "title": f"Qui peut quoi sur « {name} », {'catégorie' if e is None else 'entrée'} de {who}",
            "intro": "De haut en bas : la première ligne qui correspond (qui, par où, quand) décide ; aucune, le "
                     f"comportement par défaut — le niveau que {who} a choisi dans son coffre. Une ligne ne dépasse "
                     "jamais ce niveau : la console ne donne aucun accès. Le baisser l'écrit dans son coffre.",
            "note": note if stored else f"{note} Aucune ligne fine : seul le niveau décide.",
            "below": "", "action": COFFRE_TABLE, "csrf": csrf, "rows": rows, "default": _cells(table.default),
            "columns": _columns(table.default.level), "show_canal": True, "show_tools": False,
            "pager": one_page(len(rows) + 1), "floors": FLOORS, "set": stored,
            "fiche": subject_url(KIND, entry_key(e), "droits") if e is not None
            else subject_url("person", owner, "coffre")}


def _rows(args: VaultTableArgs) -> list[VaultRule]:
    sent = args.rows(level=args.niveau)
    return [VaultRule(who=r["who"], canal=r["canal"], when=r["when"], level=r["level"] or INVISIBLE) for r in sent]


async def coffre_table_post(ui: UI, request: Request) -> Response:
    """Le tableau d'une ressource du coffre, enregistré d'un coup par un opérateur (``cle``) ; « remettre » retire ses
    lignes (son niveau vaut seul). Une ligne au-dessus du niveau de son propriétaire est refusée ; un niveau par défaut
    plus bas s'écrit dans le coffre. Audité ; vaut dès son prochain épisode."""
    got = await ui.form_lists(request)
    account = ui.operator(request)
    token = secrets.token_urlsafe(9)
    data = got[0] if got is not None else {}
    key = str(data.get("cle", ""))
    settings, store = ui.deps.settings, store_of(ui.kernel.ports)
    found = _found(store, key)
    if got is None or account is None:
        ui.flash(token, "danger", "Jeton de formulaire invalide : recharge la page.")
    elif settings is None or found is None:
        ui.flash(token, "warn", "Cette ressource du coffre n'est plus là, ou les réglages ne sont pas joignables : "
                                "rien n'a été enregistré.")
    else:
        resource, e, c = found
        frame = ui.kernel.mind.frame()
        current = _table(rights_of(frame.env), e, c, resource).default.level
        own = settings.of(VaultSettings)
        try:
            args = table_args(VaultTableArgs, data)
            wanted = args.defaut_niveau or current
            if LEVEL_RANK.get(wanted, 99) > LEVEL_RANK.get(current, 0):
                raise ValueError("La ligne par défaut est le niveau que son propriétaire a choisi : la console peut le "
                                 "baisser, jamais le monter.")
            if args.faire.strip() == "remettre":
                await own.save_vault_table(resource, None)
                said = "Ses lignes sont retirées : son niveau vaut seul."
            else:
                rows, said = moved(_rows(args), args.faire.strip(), NEW_ROW, ROWS)
                over = [n for n, line in enumerate(rows, start=1) if LEVEL_RANK[line.level] > LEVEL_RANK[wanted]]
                if over:
                    raise ValueError(f"Ligne {over[0]} : au plus « {LEVEL_SAID.get(wanted, wanted)} », le niveau de son "
                                     "propriétaire — la console ne donne aucun accès.")
                await own.save_vault_table(resource, Table[VaultRule](lines=tuple(rows),
                                                                      default=VaultRule(level=wanted)))
            if wanted != current:
                act = Act(person_key(str(frame.get(identity_c.PERSON(account.handle)) or account.handle)), VIA_CONSOLE)
                if e is not None:
                    store.edit(e.id, EntryChange(level=wanted), act)
                elif c is not None:
                    store.edit_category(c.id, level=wanted)
                said += f" Par défaut : « {LEVEL_SAID.get(wanted, wanted)} », écrit dans son coffre."
            await operations.audit(ui.kernel, "console.droits.coffre", by=account.handle, subject_kind=KIND,
                                   subject=entry_key(e) if e is not None else key)
            ui.flash(token, "ok", f"{said} Vaut dès son prochain épisode.")
        except (ValueError, ValidationError) as exc:
            ui.flash(token, "danger", str(exc)[:300])
    target = f"{PAGE}?" + urlencode({"detail": key, "regler": "1", "flash": token}) + "#t-coffre"
    return secure(RedirectResponse(target, status_code=303))


def body(ui: UI, rows: list[dict[str, Any]]) -> Markup | None:
    """Son sous-onglet de Réglages › Droits, dessiné comme la maquette : une colonne par coffre — chaque catégorie,
    son nombre d'entrées, son niveau, ses lignes ; sous elle, ses entrées réglées à part — et « régler » sur chacune.
    Les lignes que la page a lues (``rows``) donnent le lien du détail et ce que la personne choisie en a."""
    store = store_of(ui.kernel.ports)
    if store is None:
        return None
    frame = ui.kernel.mind.frame()
    me = viewer(frame)
    rights = rights_of(frame.env)
    tables = rights.sort(RIGHTS_SORT)
    by_key = {str(r.get("key", "")): r for r in rows}
    shares = store.shares()
    people = []
    for v in sorted(vaults(store, health=False), key=lambda v: (v.owner != me, name_of(frame, v.owner).casefold())):
        items = []
        for _v, c, e in ruled(store, [v], tables):
            resource = entry_resource(e.id) if e is not None else category_resource(c.id) if c is not None else ""
            key = PREFIX + resource
            row = by_key.get(key, {})
            lines = len(tables[resource].lines) if resource in tables else 0
            sub = []
            if e is None and c is not None:
                sub.append(str(len(v.in_category(c.id))) if v.in_category(c.id) else "vide")
                shared = sorted({name_of(frame, x.person).split(" ", 1)[0] for x in shares if x.category == c.id})
                if shared:
                    sub.append("partagée avec " + ", ".join(shared))
            else:
                sub.append("réglée à part")
            if lines:
                sub.append(f"{lines} ligne{'s' if lines > 1 else ''}")
            lv = (e.level if e is not None and e.level is not None else c.level if c is not None else INVISIBLE) \
                or INVISIBLE
            items.append({"name": e.name if e is not None else c.name if c is not None else "—",
                          "color": color(c), "entry": e is not None, "sub": " · ".join(sub),
                          "level": {"key": lv, "text": LEVEL_SAID.get(lv, lv), "own": False, "title": ""},
                          "edit": edit(key), "detail": row.get("detail", ""), "exact": row.get("exact", "")})
        name = name_of(frame, v.owner)
        people.append({"name": name, "initial": (name[:1] or "?").upper(), "me": v.owner == me, "rows": items})
    return Markup(env.get_template("handmade/coffres/droits.html").render(people=people, floors=FLOORS))


def edit(key: str) -> str:
    """Où mène « Modifier » sur le détail des accès d'une ressource du coffre : son tableau, à régler ici même."""
    return f"{PAGE}?" + urlencode({"detail": key, "regler": "1"}) + "#t-coffre"


def routes(ui: UI) -> list[Route]:
    async def coffre(request: Request) -> Response:
        return await coffre_table_post(ui, request)

    return [Route(COFFRE_TABLE, ui.guarded(coffre), methods=["POST"])]


#: sa sorte dans Réglages › Droits : chaque catégorie de chaque coffre et chaque entrée réglée à part, son tableau
#: (ADR 0329) — réglé ici même ; ce qu'une personne a de chacune, rangé sous « coffres »
SORT = RightsSort(RIGHTS_SORT, title="Coffres",
                  hint="ce qu'elle fait de chaque catégorie, et de chaque entrée réglée à part : son propriétaire "
                       "choisit le niveau, les lignes au-dessus disent qui, par où, quand",
                  prefix=PREFIX, sort=RIGHTS_SORT, edit=edit, editor=editor, routes=routes, named="La fiche",
                  body=body)

__all__ = ["COFFRE_TABLE", "SORT", "VaultTableArgs", "editor"]
