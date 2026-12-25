"""Ce qu'une personne a des apps de la Forge, dans son espace (ADR 0322) : la base des routes (``api.py``) et du direct
(``live.py``).

Une app s'ouvre à qui les lignes d'accès de son projet l'ouvrent (``plugins.forge.access.screen_reach`` : ses écrans
sous ``<app>_ecrans``, ses gestes sous ``<app>_gestes``), par le canal du client de la personne (le chat web, l'app
du téléphone), en tête-à-tête — la lecture même de la conversation (``projects.api.reach.audience_at``). Une app sans
écran, ou qui ne lui est pas ouverte, n'existe pas pour elle (404).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from mika.adapters.web.session import native_token
from mika.app.domains.projects.api.reach import Scene, audience_at, reach
from mika.app.me.api import Call, missing
from mika.contracts import identity as identity_c
from mika.faculties.projects import links, todo
from mika.plugins.forge import App, stopped
from mika.plugins.forge.access import ScreenReach, screen_reach
from mika.ports.forge import AppInfo
from mika.vocab.episodes import Kind

#: l'état d'une app, tel qu'un client le dit
RUNNING, HELD, DISABLED, BROKEN = "ok", "held", "disabled", "broken"


@dataclass(frozen=True, slots=True)
class AppLine:
    """Une app ouverte à la personne : son état, son fichier, ce qu'elle en a, à qui elle est."""

    name: str
    app: App
    info: AppInfo
    reach: ScreenReach
    #: elle est à elle (le projet est à elle, ou l'était ; une app née sans projet, à qui s'occupe de Mika)
    mine: bool
    #: à qui elle est, quand ce n'est pas à elle (un prénom ; vide : on ne le dit pas)
    owner: str
    #: son projet : (numéro, référence de son titre) ; ``None`` : une app sans projet
    project: tuple[int, str] | None

    @property
    def state(self) -> str:
        if self.app.held:
            return HELD
        if self.app.broken:
            return BROKEN
        return RUNNING if self.app.enabled else DISABLED

    @property
    def why(self) -> str:
        """Pourquoi elle ne s'ouvre pas en ce moment (vide : elle s'ouvre)."""
        return stopped(self.app)


def channel_of(call: Call) -> str:
    return "mobile" if native_token(call.request.headers) else "web"


def user_of(call: Call) -> dict[str, str]:
    """Qui regarde, tel que l'app le lit (``api.user``) : la clé de sa personne (celle de son compte tant que rien ne
    l'a reliée ; la même pour une action de l'écran et pour ``forge_test``) et son nom, rien d'autre."""
    return {"key": call.me.person, "name": call.me.name or call.me.handle}


def _line(frame: Any, ports: Any, name: str, app: App, me: Any, channel: str) -> AppLine | None:
    port = ports.get("forge")
    info = port.info(name) if port is not None else None
    if info is None or info.interface is None or info.error:
        return None
    audience = audience_at(frame, me, channel)
    got = screen_reach(frame, ports, name, audience, Kind.REPLY)
    if not got.see:
        return None
    state = frame.state("projects")
    p = state.projects.get(app.project) if app.project else None
    world = links.world_of(frame)
    if p is not None:
        mine = todo.owns(p, me.person, world)
        owner_key = links.owner_of(p)
        # son projet ne se nomme qu'à qui le voit : une app ouverte n'ouvre pas son projet (relecture du 2026-11-28)
        shown = mine or reach(Scene(None, frame, state, world, audience, me.person), p).see  # type: ignore[arg-type]
        project: tuple[int, str] | None = (p.id, p.title_ref) if shown else None
    else:  # sans projet : à qui s'occupe de Mika, ou à la personne du projet d'où elle vient (ADR 0396)
        owner_key, project = app.kin_owner, None
        mine = me.person == owner_key if owner_key else world.keeper(me.person)
    owner = "" if mine or not owner_key else (identity_c.person_name(frame, owner_key) or "")
    return AppLine(name, app, info, got, mine, owner, project)


def lines(call: Call) -> list[AppLine]:
    """Les apps à écrans que la personne peut ouvrir : les siennes d'abord, puis celles qu'on lui ouvre, par titre."""
    frame, ports, channel = call.frame, call.kernel.ports, channel_of(call)
    found = [x for name, app in frame.state("forge").apps.items()
             if (x := _line(frame, ports, name, app, call.me, channel)) is not None]
    return sorted(found, key=lambda x: (not x.mine, x.info.title.lower(), x.name))


def opened_app(call: Call, name: str) -> AppLine:
    """L'app que nomme le chemin, si elle lui est ouverte : sinon introuvable (une app d'une autre n'existe pas)."""
    app = call.frame.state("forge").apps.get(name)
    got = _line(call.frame, call.kernel.ports, name, app, call.me, channel_of(call)) if app is not None else None
    if got is None:
        raise missing()
    return got


def seen(frame: Any, ports: Any, me: Any, channel: str) -> frozenset[str]:
    """Les apps qu'elle voit par ce canal (le direct : à qui va une touche d'une app)."""
    return frozenset(name for name, app in frame.state("forge").apps.items()
                     if _line(frame, ports, name, app, me, channel) is not None)
