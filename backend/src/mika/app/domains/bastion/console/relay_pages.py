"""Déclarer un relais et prendre son zip, dans la console (ADR 0392 ; la maquette validée :
``output/maquette-relais-console/nouveau.html``) : les deux gestes d'un opérateur qui ne tiennent pas dans une action
déclarée, l'un rendant un fichier qui porte une clé.

- **Nouveau relais** (``/admin/serveurs/relais/nouveau``) : à qui il est, son nom, à quoi il sert, le système et
  l'adresse du zip, ce que Mika peut y faire. Un seul geste : le relais est déclaré et son zip se télécharge. Tout ce
  qui empêcherait le zip se vérifie avant de déclarer quoi que ce soit.
- **Son zip** (``/admin/serveurs/relais/<n>/zip``) : une clé neuve, mise dans le zip et nulle part ailleurs ; ce qui
  se branchait avec l'ancienne se débranche.
- **La réponse est le zip**, et ``Content-Location`` la fiche du relais : le script (``static/handmade/serveurs_relais.js``)
  l'enregistre puis y mène ; sans lui, le navigateur l'enregistre et la page reste.
- **Jamais en clair sur Internet** : ces pages se refusent en http hors du réseau local, comme le coffre.

Chaque geste est au journal des gestes, au nom de l'opérateur, sans la clé.
"""

from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import quote

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from mika.adapters.web.gate import new_key, token_digest
from mika.app.domains.bastion import relay_kit
from mika.app.domains.bastion.console.reads import HOME, Read, read
from mika.app.domains.bastion.console.relays import (
    LIST,
    NEW,
    SCRIPTS,
    STYLES,
    SYSTEM_WORDS,
    draw,
    levels,
    relay_href,
    zip_href,
)
from mika.app.domains.vault.reach import secure_transport
from mika.contracts import identity as identity_c
from mika.inspector.ui import UI, secure
from mika.plugins.bastion.inspect import NO_PORT
from mika.plugins.bastion.inspect_relays import RELAY_GONE, relay_at
from mika.ports.bastion import ASK, NAME_MAX, PURPOSE_MAX, BastionError, person_key
from mika.ports.relays import KEY_PREFIX, Relay
from mika.runtime.operations import audit

NEW_TITLE, NEW_ABOUT = "Nouveau relais", ("Un programme à poser sur un autre réseau. Il se branche seul : rien à "
                                          "ouvrir sur la box.")
ZIP_ABOUT = ("Le programme et une clé neuve. Ce qui se branchait avec l'ancienne se débranche, et son zip ne vaut "
             "plus rien.")
INSECURE = ("Le zip porte une clé : il ne se prend pas en http hors du réseau local. Ouvre la console par son adresse "
            "en https.")
BAD_FORM = "Jeton de formulaire invalide : recharge la page."
NO_OWNER = "Choisis la personne à qui il est."
NOT_BUILT = ("Le programme n'est construit pour aucun système sur ce serveur : lance "
             "services/mika-relaie/construire.sh, puis reviens.")


def _people(r: Read) -> list[dict[str, Any]]:
    """Les personnes qui ont un compte, toi d'abord : à qui un relais peut être."""
    found: dict[str, str] = {}
    for a in r.ui.deps.accounts.all():
        if not a.active:
            continue
        person = person_key(str(r.frame.get(identity_c.PERSON(a.handle)) or a.handle))
        found.setdefault(person, r.name(person))
    return [{"key": p, "name": name, "me": p == r.me}
            for p, name in sorted(found.items(), key=lambda x: (x[0] != r.me, x[1].casefold()))]


def _systems() -> list[tuple[str, str]]:
    return [(k, text) for k, text in SYSTEM_WORDS.items() if k in relay_kit.available()]


def _values(request: Request, given: dict[str, Any]) -> dict[str, str]:
    """Ce que montre le formulaire : ce qu'on vient d'envoyer, sinon ce qui se devine (le premier système construit,
    l'adresse de cette page)."""
    systems = _systems()
    start = {"qui": "", "nom": "", "sert": "", "niveau": ASK, "systeme": systems[0][0] if systems else "",
             "adresse": f"{request.url.scheme}://{request.url.netloc}"}
    return {k: str(given.get(k, v)) for k, v in start.items()}


def _page(ui: UI, request: Request, r: Read, relay: Relay | None, given: dict[str, Any], *, error: str = "",
          status: int = 200) -> Response:
    v = _values(request, given)
    if not error:
        error = "" if _systems() else NOT_BUILT
    owner = next((p["name"].split(" ", 1)[0] for p in _people(r) if p["key"] == v["qui"] and not p["me"]), "")
    form = draw("serveurs/relais_nouveau.html", relay=relay, action=zip_href(relay) if relay else NEW,
                back=relay_href(relay) if relay else LIST, csrf=ui.csrf(request), error=error, v=v, her=r.her,
                people=_people(r) if relay is None else [], systems=_systems(),
                levels=levels(v["niveau"], owner or "la personne à qui il est"), name_max=NAME_MAX,
                purpose_max=PURPOSE_MAX, address_max=relay_kit.SERVER_MAX)
    title = f"Nouveau zip pour « {relay.name} »" if relay else NEW_TITLE
    crumbs = [("Outils", ""), ("Serveurs", HOME), ("Relais", LIST),
              *([(relay.name, relay_href(relay)), ("Zip", "")] if relay else [("Nouveau", "")])]
    return ui.page(request, "page.html", title, heading=title, subtitle=ZIP_ABOUT if relay else NEW_ABOUT,
                   crumbs=crumbs, blocks=[], overview=form, fiche_styles=STYLES, fiche_scripts=SCRIPTS, active="serveurs",
                   status=status)


def _refused(ui: UI, request: Request, said: str, status: int) -> Response:
    return ui.page(request, "page.html", "Relais", heading="Relais", blocks=[], active="serveurs", status=status,
                   crumbs=[("Outils", ""), ("Serveurs", HOME), ("Relais", LIST)], messages=[("danger", said)],
                   overview=draw("serveurs/relais_refus.html", back=LIST))


async def _asked(ui: UI, request: Request) -> tuple[dict[str, Any], str] | Response:
    """Un envoi : ses champs, et le compte de l'opérateur ; le refus sinon."""
    data, account = await ui.form(request), ui.operator(request)
    if data is None or account is None:
        return _refused(ui, request, BAD_FORM, 403)
    return data, account.handle


async def new_relay(ui: UI, request: Request) -> Response:
    r = read(ui)
    if r.store is None:
        return _refused(ui, request, NO_PORT, 503)
    if not secure_transport(request):
        return _refused(ui, request, INSECURE, 403)
    if request.method != "POST":
        return _page(ui, request, r, None, {})
    got = await _asked(ui, request)
    if isinstance(got, Response):
        return got
    data, by = got
    owner, system = str(data.get("qui", "")), str(data.get("systeme", ""))
    try:
        if owner not in {p["key"] for p in _people(r)}:
            raise BastionError(NO_OWNER)
        address, plug = relay_kit.ready(system, str(data.get("adresse", ""))), new_key(KEY_PREFIX)
        relay = r.store.add_relay(owner, str(data.get("nom", "")), token_digest(plug),
                                  purpose=str(data.get("sert", "")), level=str(data.get("niveau", "") or ASK),
                                  packed_for=system)
        zipped = await _zipped(r, relay, plug, system, address)
    except BastionError as exc:
        return _page(ui, request, r, None, data, error=_said(exc), status=400)
    await audit(ui.kernel, "console.relais.creer", by=by, subject_kind="relais", subject=str(relay.id))
    return _handed(relay, system, zipped)


async def _zipped(r: Read, relay: Relay, plug: str, system: str, address: str) -> bytes:
    """Son zip, comprimé dans un autre fil : le programme pèse plusieurs Mo."""
    return await asyncio.to_thread(relay_kit.packed, relay, plug, system=system, server=address,
                                   owner=r.name(relay.owner), her=r.her)


def _handed(relay: Relay, system: str, zipped: bytes) -> Response:
    """Le zip, à enregistrer ; où aller ensuite : la fiche de son relais."""
    name = relay_kit.filename(relay, system)
    return secure(Response(zipped, media_type="application/zip", headers={
        "Content-Disposition": f"attachment; filename=\"{name}\"; filename*=UTF-8''{quote(name)}",
        "Content-Location": relay_href(relay)}))


async def relay_zip(ui: UI, request: Request) -> Response:
    r = read(ui)
    if r.store is None:
        return _refused(ui, request, NO_PORT, 503)
    relay = relay_at(r.store, str(request.path_params["relay"]))
    if relay is None:
        return _refused(ui, request, RELAY_GONE, 404)
    if not secure_transport(request):
        return _refused(ui, request, INSECURE, 403)
    if request.method != "POST":
        return _page(ui, request, r, relay, {"systeme": relay.packed_for} if relay.packed_for in dict(_systems()) else {})
    got = await _asked(ui, request)
    if isinstance(got, Response):
        return got
    data, by = got
    system, plug = str(data.get("systeme", "")), new_key(KEY_PREFIX)
    try:
        address = relay_kit.ready(system, str(data.get("adresse", "")))
        # le zip d'abord : s'il ne se fait pas, l'ancienne clé vaut encore
        zipped = await _zipped(r, relay, plug, system, address)
        r.store.rekey_relay(relay.id, token_digest(plug), packed_for=system)
    except BastionError as exc:
        return _page(ui, request, r, relay, data, error=_said(exc), status=400)
    await audit(ui.kernel, "console.relais.zip", by=by, subject_kind="relais", subject=str(relay.id))
    return _handed(relay, system, zipped)


def _said(exc: BastionError) -> str:
    text = str(exc)[:300]
    return text[:1].upper() + text[1:] + ("" if text.endswith(".") else ".")


def routes(ui: UI) -> list[Route]:
    """Ses pages à part, avant celles de la console."""
    async def new(request: Request) -> Response:
        return await new_relay(ui, request)

    async def packed(request: Request) -> Response:
        return await relay_zip(ui, request)

    return [Route(NEW, ui.guarded(new), methods=["GET", "POST"]),
            Route(f"{LIST}/{{relay:int}}/zip", ui.guarded(packed), methods=["GET", "POST"])]


__all__ = ["new_relay", "relay_zip", "routes"]
