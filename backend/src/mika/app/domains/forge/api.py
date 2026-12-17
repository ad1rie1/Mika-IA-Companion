"""Les apps de la Forge, pour qui est connecté (ADR 0322, ``docs/protocole-moi/apps.md``) : celles qu'elle peut
ouvrir, l'écran d'une app rendu pour elle, un geste depuis cet écran, et les images qu'il nomme.

- **Ce qu'elle a d'une app** se lit dans ``reach.py`` (les lignes d'accès de son projet). Une app qui ne lui est pas
  ouverte n'existe pas (404) ; un geste qu'elle ne peut pas faire est refusé (403) ; une app arrêtée ou en panne se
  liste et le dit, ses écrans ne se rendent pas (409).
- **Un écran** est rendu par l'app pour elle (``api.user`` : sa clé et son nom), puis décodé par le kit
  (``plugins/forge/kit.py``) : sans ses gestes si elle ne peut que lire. Un écran qui ne se rend pas : 502, son détail
  à une opératrice seulement — il est dans le journal de l'app, que son projet lit.
- **Un geste** passe par l'action de la console (``forge.agir``), en son nom, audité ``moi.forge.agir`` et dédoublonné
  par la clé d'envoi ; il rend l'écran relu (``screen``), ou l'écran où l'app l'envoie (``go``).
- **Une image** qu'un écran nomme n'est jamais chargée du dehors par le client : l'adresse est remplacée par celle de
  ``…/apps/<app>/image``, signée pour ce compte et cette adresse (le serveur n'est pas un relais ouvert), et l'hôte va
  la chercher comme les requêtes de l'app (Internet seulement), en vérifie la sorte et la garde un jour.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import weakref
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlencode

from starlette.responses import Response
from starlette.routing import Route

from mika.adapters.web.gate import SlidingWindow
from mika.app.domains.forge.reach import BROKEN, DISABLED, HELD, RUNNING, AppLine, lines, opened_app, user_of
from mika.app.me.api import PREFIX, Call, Denied, MeApiBase, done, form, missing, spend
from mika.app.me.common import texts_of
from mika.kernel.words import theirs
from mika.plugins.forge import trusted
from mika.plugins.forge.screens import WHO_NAME, Went, render, screen_params
from mika.ports.forge import AppScreenSpec, ForgeRefused

PATH = "/apps"
#: un geste depuis un écran, une lecture d'écran, une image : au plus tant par compte dans la fenêtre (un geste fait
#: tourner l'app ; un écran aussi, au-delà de l'instant où il est gardé)
GESTURES, READS, IMAGES = (60, 60.0), (240, 60.0), (300, 60.0)
#: les paramètres d'un écran : combien au plus, et leur longueur
PARAMS_MAX, PARAM_MAX = 20, 200
#: ce qu'on dit à qui n'est pas opératrice quand un écran ou un geste n'aboutit pas (le détail est dans le journal de
#: l'app, que son projet lit)
SCREEN_FAILED = "Cet écran ne s'est pas rendu : son projet le réparera."
GESTURE_FAILED = "Ce geste n'a pas abouti : son projet le réparera."
#: un geste de qui ne peut que lire (``ScreenReach.why`` : ``READ_ONLY``)
READ_ONLY = "Cette app ne t'est ouverte qu'en lecture : ce geste reste à son propriétaire."
#: une app qui ne tourne pas en ce moment
STOPPED = "Cette app ne tourne pas en ce moment : {why}"
#: pourquoi, à qui n'est pas opératrice : l'erreur de l'app et ce qu'on dit à Mika pour la réparer restent à la console
STOPPED_WORDS = {HELD: "elle est mise de côté.", DISABLED: "elle est éteinte.", BROKEN: "elle est en panne ; son projet la réparera."}

#: par API (une par serveur) : ses bornes, et la clé qui signe les adresses d'images (le temps que le serveur tourne)
_STATE: weakref.WeakKeyDictionary[MeApiBase, dict[str, Any]] = weakref.WeakKeyDictionary()


def _state(api: MeApiBase) -> dict[str, Any]:
    got = _STATE.get(api)
    if got is None:
        got = _STATE[api] = {"gestures": SlidingWindow(*GESTURES), "reads": SlidingWindow(*READS),
                             "images": SlidingWindow(*IMAGES), "key": secrets.token_bytes(32)}
    return got


def _spend(call: Call, which: str, said: str) -> None:
    if not spend(_state(call.api)[which], call.me.account):
        raise Denied(429, said)


# ── Ce qu'un client reçoit ────────────────────────────────────────────────


def _why(call: Call, x: AppLine) -> str:
    """Pourquoi elle ne tourne pas : le détail à une opératrice, des mots simples aux autres."""
    if x.state == RUNNING:
        return ""
    return x.why if call.me.operator else STOPPED_WORDS.get(x.state, "")


def _item(call: Call, x: AppLine, titles: Mapping[str, str]) -> dict[str, Any]:
    iface = x.info.interface
    assert iface is not None and iface.first is not None
    return {"name": x.name, "title": x.info.title, "description": x.info.description, "icon": iface.icon,
            "color": iface.color, "nav": iface.nav, "first": iface.first.key,
            "screens": theirs([s.json() for s in iface.screens]), "mine": x.mine, "owner": x.owner,
            "project": {"id": x.project[0], "title": titles.get(x.project[1], "")} if x.project else None,
            "can": {"act": x.reach.act}, "state": x.state, "why": _why(call, x), "version": x.info.version}


def _params(spec: AppScreenSpec, values: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [{"key": p.key, "label": p.label, "kind": p.kind, "choices": [list(c) for c in p.choices],
             "default": p.default, "value": values.get(p.key)} for p in spec.params]


def _sign(call: Call, app: str, url: str) -> str:
    key = _state(call.api)["key"]
    mac = hmac.new(key, f"{call.me.account.id}\n{app}\n{url}".encode(), hashlib.sha256).digest()[:18]
    return base64.urlsafe_b64encode(mac).decode().rstrip("=")


def _image_url(call: Call, app: str, url: str) -> str:
    return f"{PREFIX}{PATH}/{app}/image?{urlencode({'u': url, 's': _sign(call, app, url)})}"


#: ce qu'un écran porte sans que ce soit à montrer : les valeurs d'un geste, d'un formulaire, d'un lien
NOT_IMAGES = frozenset({"args", "initial", "params", "href"})


def _with_images(call: Call, app: str, page: Any, images: tuple[str, ...]) -> Any:
    """La page, ses adresses d'images remplacées par celles de ce serveur (signées) : le client ne joint jamais un
    tiers."""
    if not images:
        return page
    mapped = {u: _image_url(call, app, u) for u in images}

    def walk(v: Any) -> Any:
        if isinstance(v, dict):  # ce qu'un geste ou un lien porte n'est pas une image : on n'y touche pas
            return {k: (x if k in NOT_IMAGES else mapped.get(x, x) if k in ("src", "image") and isinstance(x, str)
                        else walk(x)) for k, x in v.items()}
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v

    return walk(page)


def _query(call: Call) -> dict[str, str]:
    """Les paramètres de l'écran, tels que l'adresse les porte : bornés, jamais coupés."""
    items = list(call.request.query_params.multi_items())
    if len(items) > PARAMS_MAX:
        raise Denied(400, f"{PARAMS_MAX} paramètres au plus.")
    out: dict[str, str] = {}
    for key, value in items:
        if len(value) > PARAM_MAX or len(key) > 48:
            raise Denied(400, f"« {key[:48]} » : {PARAM_MAX} caractères au plus.", {key[:48]: f"{PARAM_MAX} caractères au plus"})
        out[key] = value
    return out


async def _screen(call: Call, x: AppLine, spec: AppScreenSpec, raw: Mapping[str, str], *, cached: bool = True
                  ) -> dict[str, Any]:
    """L'écran rendu pour elle, prêt pour son client ; 502 s'il ne se rend pas."""
    values, notes = screen_params(spec, raw)
    port = call.port("forge")
    got = await render(port, x.name, x.info, spec, values, user=user_of(call), can_act=x.reach.act,
                       secrets=trusted(x.app), **({} if cached else {"cache_s": 0.0}))
    if not got.ok:
        raise Denied(502, got.error if call.me.operator else SCREEN_FAILED)
    acts = {a.key: a.json() for a in spec.actions} if x.reach.act else {}
    return {"app": x.name, "screen": spec.key, "page": theirs(_with_images(call, x.name, got.page, got.images)),
            "params": theirs(_params(spec, values)), "actions": theirs(acts), "notes": notes, "can": {"act": x.reach.act}}


def _running(call: Call, x: AppLine) -> None:
    if x.state != RUNNING:
        raise Denied(409, STOPPED.format(why=_why(call, x) or "elle est arrêtée."))


def _spec(x: AppLine, key: str) -> AppScreenSpec:
    spec = x.info.interface.screen(key) if x.info.interface is not None else None
    if spec is None:
        raise missing()
    return spec


# ── Les routes ────────────────────────────────────────────────────────────


async def listing(call: Call) -> dict[str, Any]:
    """Les apps qu'elle peut ouvrir : les siennes, puis celles qu'on lui ouvre."""
    found = lines(call)
    titles = texts_of(call, [x.project[1] for x in found if x.project])
    return {"items": [_item(call, x, titles) for x in found]}


async def screen(call: Call) -> dict[str, Any]:
    """Un écran d'une app, rendu pour elle (ses paramètres dans l'adresse)."""
    x = opened_app(call, str(call.request.path_params["app"]))
    _running(call, x)
    spec = _spec(x, str(call.request.path_params["screen"]))
    _spend(call, "reads", "Trop d'écrans ouverts d'affilée : attends une minute.")
    return await _screen(call, x, spec, _query(call))


def _values(call: Call, fields: tuple[str, ...]) -> dict[str, Any]:
    raw = call.data.get("values", {})
    if not isinstance(raw, dict):
        raise Denied(400, "« values » : un objet {champ: valeur}.")
    out: dict[str, Any] = {}
    for key in fields:
        if key not in raw:
            continue
        value = raw[key]
        if not (value is None or isinstance(value, str | int | float | bool)
                or (isinstance(value, list) and all(isinstance(v, str | int | float) for v in value))):
            raise Denied(400, f"« {key} » : une valeur simple, ou une liste de textes.", {key: "valeur illisible"})
        out[key] = value
    return out


def _back_params(call: Call) -> dict[str, str]:
    raw = call.data.get("params", {})
    if not isinstance(raw, dict) or len(raw) > PARAMS_MAX:
        raise Denied(400, "« params » : un objet {paramètre: valeur}.")
    return {str(k)[:48]: str(v)[:PARAM_MAX] for k, v in raw.items() if isinstance(v, str | int | float | bool)}


async def act(call: Call) -> dict[str, Any]:
    """Un geste depuis un écran : l'action déclarée de cet écran, au nom de qui agit. Rend l'écran relu (``screen``)
    ou celui où l'app l'envoie (``go``)."""
    x = opened_app(call, str(call.request.path_params["app"]))
    if not x.reach.act:
        raise Denied(403, READ_ONLY)
    _running(call, x)
    spec = _spec(x, str(call.request.path_params["screen"]))
    action = spec.action(str(call.request.path_params["action"]))
    if action is None:
        raise missing()
    _spend(call, "gestures", "Trop de gestes d'affilée : attends une minute.")
    values = _values(call, tuple(f.key for f in action.fields))
    if action.confirm:
        values["confirmer"] = call.data.get("confirmer") is True
    fixed = {"app": x.name, "ecran": spec.key, "action": action.key, WHO_NAME: user_of(call)["name"]}
    outcome = await call.act("forge.agir", form(fixed, **values), subject=x.name)
    done(outcome)  # un refus : 400 (ses champs) ou 409
    failed = outcome.tone == "danger"
    went = next((s for s in outcome.show if isinstance(s, Went)), None)
    said = outcome.message if outcome.deduped else theirs(outcome.message)  # renvoyé deux fois : le serveur le dit, pas l'app
    out: dict[str, Any] = {"ok": True, "message": GESTURE_FAILED if failed and not call.me.operator else said,
                           "tone": outcome.tone, "deduped": outcome.deduped,
                           "go": went.json() if went is not None else None, "screen": None}
    if went is None:  # relu tout de suite : un geste ne coûte qu'un aller-retour
        try:
            out["screen"] = await _screen(call, x, spec, _back_params(call), cached=False)
        except Denied:
            out["screen"] = None  # le geste a eu lieu ; l'écran se relira
    return out


async def image(call: Call) -> Response:
    """Une image qu'un écran de cette app a nommée pour elle (l'adresse signée), allée chercher par l'hôte."""
    name = str(call.request.path_params["app"])
    url, sig = call.request.query_params.get("u", ""), call.request.query_params.get("s", "")
    if not url or not sig or len(url) > 2048 or not hmac.compare_digest(sig.encode(), _sign(call, name, url).encode()):
        raise missing()
    opened_app(call, name)  # toujours ouverte à elle
    _spend(call, "images", "Trop d'images d'affilée : attends une minute.")
    try:
        data, kind = await call.port("forge").image(name, url)
    except ForgeRefused as exc:
        raise Denied(502, str(exc) if call.me.operator else "Cette image n'a pas pu être lue.") from None
    return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=86400",
                                                    "X-Content-Type-Options": "nosniff",
                                                    "Content-Security-Policy": "default-src 'none'; sandbox"})


def routes(api: MeApiBase) -> list[Route]:
    r = api.route
    one = PATH + "/{app}"
    return [r(PATH, listing), r(one + "/image", image, raw=True), r(one + "/{screen}", screen),
            r(one + "/{screen}/{action}", act, write=True)]
