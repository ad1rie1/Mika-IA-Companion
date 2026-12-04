"""Les serveurs dans Réglages › Droits (ADR 0333, 0334, lot C2 ; ADR 0310, 0316 ; la maquette : ``droits.html``,
``droits-vps.html``) : leur sous-onglet — une colonne par personne, chaque machine, son niveau, ses lignes, avec qui
elle est partagée — et le tableau d'une machine, réglé là : ses lignes (qui, par où, quand, ce qu'elle peut y faire),
leur ordre. Les partages des machines sont dans le sous-onglet Partages, avec ceux des autres domaines (la part du
bastion : ``sharing.py``) ; « Retirer » y mène à la fiche de la machine (``shared``, ``unshared``), qui le fait
(``bastion.retirer_partage``). La part du bastion dans cette page (``SORT``,
une ``RightsSort`` ; la page, ``app/handmade/rights.py``, et son gabarit, ``handmade/droits/tableau.html``, restent au
cadre).

- **La ligne par défaut est le niveau rangé sur la machine** (dans la base du bastion), que son propriétaire choisit
  dans son espace : le tableau réglé n'en garde que ses lignes (``BastionSettings.save_bastion_table``).
- **Un opérateur règle le tableau de ses machines** ; celui d'une autre personne se lit ici : il peut au plus rendre sa
  machine invisible à Mika, depuis sa fiche (``bastion.rendre_invisible``). Il ne donne aucun accès : une ligne ne
  dépasse jamais le niveau de la machine (refusée à l'enregistrement), et la ligne par défaut peut seulement descendre —
  elle s'écrit alors sur la machine.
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

from mika.app.domains.bastion.console.reads import read
from mika.app.domains.bastion.settings import BastionSettings
from mika.app.domains.domain import RightsSort
from mika.app.handmade.rights import PAGE, one_page
from mika.contracts import identity as identity_c
from mika.contracts.bastion import RIGHTS_SORT, BastionRule, machine_resource, resource_of
from mika.inspector.pages.rights_tables import choices, rows_of, table_args
from mika.inspector.pages.subjects import subject_url
from mika.inspector.ui import UI, env, secure
from mika.kernel.forms import Knob
from mika.plugins.bastion.inspect import (
    FLOORS,
    KIND,
    LEVEL_SAID,
    PREFIX,
    machine_key,
    name_of,
    store_of,
    viewer,
)
from mika.plugins.bastion.rights import table_of
from mika.ports.bastion import INVISIBLE, LEVEL_RANK, LEVELS, Machine, MachineChange, person_key
from mika.runtime import operations
from mika.vocab.access import OWNER, Table, TableArgs, moved
from mika.vocab.rights import rights_of

#: où « Enregistrer » le tableau d'une machine envoie son formulaire, et la ligne qu'on ajoute : toi, par tous les
#: canaux, toujours, invisible (fermée)
SERVEURS_TABLE = f"{PAGE}/serveurs"
NEW_ROW = BastionRule(who=(OWNER,), level=INVISIBLE)
ROWS = 30


class BastionTableArgs(TableArgs):
    """Le tableau d'une machine, d'un seul envoi : ses lignes (``TableArgs``) et ce qu'elle peut y faire, puis la
    ligne par défaut ; la clé de la ressource (``cle`` : ``serveurs:machine:<id>``)."""

    cle: Annotated[str, Knob(label="Ressource")] = Field("", max_length=80)
    niveau: Annotated[dict[str, str], Knob(label="Ce qu'elle peut y faire", advanced=False)] = Field(
        default_factory=dict)
    defaut_niveau: Annotated[str, Knob(label="Par défaut, ce qu'elle peut y faire")] = ""


def _found(store: Any, key: str) -> tuple[str, Machine] | None:
    """La machine d'une clé de la console (``serveurs:machine:<id>``) : sa clé de tableau, la machine."""
    if store is None or not key.startswith(PREFIX):
        return None
    resource = key[len(PREFIX):]
    number = resource_of(resource)
    m = store.machine(number) if number is not None else None
    return (resource, m) if m is not None else None


def _columns(default: str) -> list[dict[str, Any]]:
    """Sa colonne : ce qu'elle peut y faire — au plus le niveau de la machine (au-dessus : grisé, 🔒)."""
    top = LEVEL_RANK.get(default, 0)
    said = tuple((k, LEVEL_SAID.get(k, text)) for k, text in LEVELS)
    return [{"key": "niveau", "label": "Ce qu'elle peut y faire", "kind": "pick",
             "choices": choices(said, [k for k, _ in said if LEVEL_RANK[k] > top]),
             "help": "Au plus le niveau choisi pour la machine : la console ne donne aucun accès. Une commande "
                     "sensible passe toujours par une carte."}]


def _cells(line: BastionRule) -> dict[str, Any]:
    return {"niveau": line.level}


def editor(ui: UI, key: str, csrf: str) -> dict[str, Any] | None:
    """Le tableau d'une de tes machines, à régler (``handmade/droits/tableau.html``) ; ``None`` : pas une machine d'ici,
    ou celle d'une autre personne (son tableau se lit, son propriétaire seul le règle)."""
    store = store_of(ui.kernel.ports)
    found = _found(store, key)
    if found is None:
        return None
    resource, m = found
    frame = ui.kernel.mind.frame()
    if m.owner != viewer(frame):
        return None
    rights = rights_of(frame.env)
    table = table_of(rights, m)
    stored = resource in rights.sort(RIGHTS_SORT)
    rows = rows_of(ui, table.lines, _cells)
    shares = store.shares(machine=m.id)
    note = ("Partagée avec " + ", ".join(name_of(frame, x.person).split(" ", 1)[0] for x in shares) + " : une ligne "
            "peut dire ce qu'elle fait pour qui la reçoit." if shares else "Partagée avec personne.")
    return {"id": "serveurs", "key": key,
            "title": f"Qui peut quoi sur « {m.name} » ({m.key})",
            "intro": "De haut en bas : la première ligne qui correspond (qui, par où, quand) décide ; aucune, le "
                     "comportement par défaut — le niveau choisi pour la machine. Une ligne ne dépasse jamais ce "
                     "niveau : la console ne donne aucun accès. Le baisser l'écrit sur la machine.",
            "note": note if stored else f"{note} Aucune ligne fine : seul le niveau décide.",
            "below": "", "action": SERVEURS_TABLE, "csrf": csrf, "rows": rows, "default": _cells(table.default),
            "columns": _columns(table.default.level), "show_canal": True, "show_tools": False,
            "pager": one_page(len(rows) + 1), "floors": FLOORS, "set": stored,
            "fiche": subject_url(KIND, machine_key(m), "acces")}


def _rows(args: BastionTableArgs) -> list[BastionRule]:
    sent = args.rows(level=args.niveau)
    return [BastionRule(who=r["who"], canal=r["canal"], when=r["when"], level=r["level"] or INVISIBLE) for r in sent]


async def serveurs_table_post(ui: UI, request: Request) -> Response:
    """Le tableau d'une de ses machines, enregistré d'un coup par un opérateur (``cle``) ; « remettre » retire ses
    lignes (son niveau vaut seul). La machine d'une autre personne est refusée ; une ligne au-dessus du niveau de la
    machine aussi ; un niveau par défaut plus bas s'écrit sur la machine. Audité ; vaut dès son prochain épisode."""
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
        ui.flash(token, "warn", "Cette machine n'est plus là, ou les réglages ne sont pas joignables : rien n'a été "
                                "enregistré.")
    else:
        resource, m = found
        frame = ui.kernel.mind.frame()
        me = person_key(str(frame.get(identity_c.PERSON(account.handle)) or account.handle))
        current = table_of(rights_of(frame.env), m).default.level
        own = settings.of(BastionSettings)
        try:
            if m.owner != me:
                raise ValueError(f"Seul {name_of(frame, m.owner).split(' ', 1)[0]} règle le tableau de « {m.name} » ; "
                                 "tu peux au plus la lui rendre invisible, depuis sa fiche.")
            args = table_args(BastionTableArgs, data)
            wanted = args.defaut_niveau or current
            if wanted not in LEVEL_RANK:
                raise ValueError("Ce niveau n'existe pas.")
            if LEVEL_RANK[wanted] > LEVEL_RANK.get(current, 0):
                raise ValueError("La ligne par défaut est le niveau choisi pour la machine : la console peut le "
                                 "baisser, jamais le monter (son espace le monte).")
            if args.faire.strip() == "remettre":
                await own.save_bastion_table(resource, None)
                said = "Ses lignes sont retirées : son niveau vaut seul."
            else:
                rows, said = moved(_rows(args), args.faire.strip(), NEW_ROW, ROWS)
                over = [n for n, line in enumerate(rows, start=1) if LEVEL_RANK[line.level] > LEVEL_RANK[wanted]]
                if over:
                    raise ValueError(f"Ligne {over[0]} : au plus « {LEVEL_SAID.get(wanted, wanted)} », le niveau de la "
                                     "machine — la console ne donne aucun accès.")
                await own.save_bastion_table(resource, Table[BastionRule](lines=tuple(rows),
                                                                          default=BastionRule(level=wanted)))
            if wanted != current:
                store.edit_machine(m.id, MachineChange(level=wanted))
                said += f" Par défaut : « {LEVEL_SAID.get(wanted, wanted)} », écrit sur la machine."
            await operations.audit(ui.kernel, "console.droits.serveurs", by=account.handle, subject_kind=KIND,
                                   subject=machine_key(m))
            ui.flash(token, "ok", f"{said} Vaut dès son prochain épisode.")
        except (ValueError, ValidationError) as exc:
            ui.flash(token, "danger", str(exc)[:300])
    target = f"{PAGE}?" + urlencode({"detail": key, "regler": "1", "flash": token}) + "#t-serveurs"
    return secure(RedirectResponse(target, status_code=303))


def body(ui: UI, rows: list[dict[str, Any]]) -> Markup | None:
    """Son sous-onglet de Réglages › Droits, dessiné comme la maquette : une colonne par personne — chaque machine, son
    niveau, ses lignes, avec qui elle est partagée — « régler » sur les tiennes, « lire » sur les autres ; puis ce
    qu'aucune ligne n'ouvre. Les lignes que la page a lues (``rows``) donnent le lien du détail et ce que la personne
    choisie en a."""
    r = read(ui)
    if r.store is None:
        return None
    frame = r.frame
    rights = rights_of(frame.env)
    tables = rights.sort(RIGHTS_SORT)
    by_key = {str(x.get("key", "")): x for x in rows}
    shares = r.store.shares()
    owners = sorted({m.owner for m in r.store.machines()} | ({r.me} if r.me else set()),
                    key=lambda p: (p != r.me, r.name(p).casefold()))
    people = []
    for owner in owners:
        items = []
        for m in r.store.machines(owner=owner):
            key = PREFIX + machine_resource(m.id)
            row = by_key.get(key, {})
            lines = len(tables[machine_resource(m.id)].lines) if machine_resource(m.id) in tables else 0
            sub = [m.name]
            if lines:
                sub.append(f"{lines} ligne{'s' if lines > 1 else ''}")
            shared = sorted({r.whose(x.person) for x in shares if x.machine == m.id})
            if shared:
                sub.append("partagée avec " + ", ".join(shared))
            items.append({"m": r.machine(m), "sub": " · ".join(sub), "level": r.level(m),
                          "edit": edit(key) if m.owner == r.me else "", "detail": row.get("detail", ""),
                          "exact": row.get("exact", ""),
                          "ro": f"Seul son propriétaire, {r.short(m.owner)}, le règle ; tu peux rendre la machine "
                                f"invisible à {r.her} depuis sa fiche."})
        people.append({"pav": r.pav(owner), "name": r.name(owner), "me": owner == r.me, "rows": items})
    return Markup(env.get_template("handmade/serveurs/droits.html").render(people=people, floors=FLOORS, her=r.her))


def shared(s: Any) -> str:
    """Où mène, dans la console, la machine d'un partage (Réglages › Droits › Partages, la fiche d'une personne) : sa
    fiche, par son numéro (``plugins/bastion/inspect.py::machine_of`` la retrouve, sans que le cadre lise la base)."""
    number = resource_of(str(s.key))
    return subject_url(KIND, str(number), "") if number is not None else ""


def unshared(s: Any) -> str:
    """Où se retire le partage d'une machine, que la console ne retire pas par les réglages (sa base le tient) : ses
    partages, dans l'onglet Accès de sa fiche (« Retirer », ``bastion.retirer_partage``)."""
    number = resource_of(str(s.key))
    return subject_url(KIND, str(number), "acces") + "#partages" if number is not None else ""


def edit(key: str) -> str:
    """Où mène « Modifier » sur le détail des accès d'une machine : son tableau, à régler ici même."""
    return f"{PAGE}?" + urlencode({"detail": key, "regler": "1"}) + "#t-serveurs"


def routes(ui: UI) -> list[Route]:
    async def serveurs(request: Request) -> Response:
        return await serveurs_table_post(ui, request)

    return [Route(SERVEURS_TABLE, ui.guarded(serveurs), methods=["POST"])]


#: sa sorte dans Réglages › Droits : chaque machine, son tableau (ADR 0333) — réglé ici même par son propriétaire ;
#: ce qu'une personne a de chacune, rangé sous « serveurs »
SORT = RightsSort(RIGHTS_SORT, title="Serveurs",
                  hint="le tableau de chaque machine : sa ligne par défaut est le niveau que son propriétaire a "
                       "choisi pour elle ; les lignes au-dessus disent qui, par où, quand. Tu règles celui de tes "
                       "machines ; celui d'une autre personne se lit ici, et tu peux au plus la lui rendre "
                       "invisible, depuis sa fiche",
                  prefix=PREFIX, sort=RIGHTS_SORT, edit=edit, editor=editor, routes=routes, named="La fiche de la machine",
                  body=body)

__all__ = ["SERVEURS_TABLE", "SORT", "BastionTableArgs", "editor", "shared", "unshared"]
