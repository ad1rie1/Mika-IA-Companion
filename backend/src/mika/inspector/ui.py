"""Ce que partagent toutes les pages de la console : l'accès (opérateurs
seulement), le jeton CSRF à double soumission, les en-têtes de sécurité, le
rendu (Jinja2, échappement automatique), la navigation et ses badges, les
vitaux."""

from __future__ import annotations

import dataclasses
import json
import logging
import secrets
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from functools import cached_property
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader, select_autoescape
from starlette.datastructures import UploadFile
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

from mika.adapters.web.accounts import Account, Accounts
from mika.adapters.web.gate import SlidingWindow, same_secret
from mika.adapters.web.session import CSRF_COOKIE, SESSION_COOKIE
from mika.contracts import runtime as rt
from mika.contracts import self_ as self_c
from mika.inspector import render
from mika.inspector.catalog import (
    Builtin,
    Destination,
    Labels,
    MenuGroup,
    NavGroup,
    SettingsSection,
    SettingsTab,
    builtin_keys,
    destinations,
    menu_place,
)
from mika.inspector.framed import Documents
from mika.inspector.names import Names
from mika.kernel import forms
from mika.kernel.clock import US
from mika.kernel.faculty import InspectSpec
from mika.kernel.inspect import VIEWER, Vital
from mika.runtime import health
from mika.runtime.bootstrap import Kernel
from mika.runtime.boundary import Failed, call
from mika.runtime.effects import with_content
from mika.runtime.inspection import Inspection

PREFIX = render.PREFIX
TEMPLATES = Path(__file__).parent / "templates"
STATIC = Path(__file__).parent / "static"
ASSET_VERSION = "100"

log = logging.getLogger("mika.console")

#: échecs de connexion tolérés par identifiant et adresse IP, puis par adresse IP seule, sur la fenêtre
LOGIN_FAILURES = 5
LOGIN_FAILURES_PER_IP = 20
LOGIN_WINDOW_S = 60.0

SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'self'; script-src 'self'; font-src 'self'; img-src 'self' data:; "
                               "connect-src 'self'; form-action 'self'; frame-src 'self'; frame-ancestors 'none'; "
                               "base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
}


@dataclass(slots=True)
class InspectorDeps:
    kernel: Kernel
    accounts: Accounts
    #: réglages d'exploitation (``app/settings.py``)
    settings: Any
    #: les derniers appels de modèle (en mémoire)
    traces: Sequence[Any]
    #: le menu de l'opératrice (``app/console_menu.py``) : la navigation de la console
    menu: Sequence[MenuGroup]
    tz: ZoneInfo | None = None
    #: le code de premier démarrage (``app/server.py``, écrit au journal) : créer le premier compte depuis une autre
    #: machine que celle du serveur le demande — vide : pas de code (tests, ligne de commande), audit du 2026-10-26
    bootstrap_code: str = ""
    #: le port d'entrée (décider d'un effet, santé)
    port: Any = None
    #: le registre durable des appels de modèle (``adapters/llm/calls.py``)
    calls: Any = None
    #: après une décision d'approbation (rafraîchit les panneaux du frontend)
    after_decision: Callable[[], Awaitable[Any]] | None = None
    #: rejournalise les paramètres des facultés après un réglage qu'ils lisent (les tableaux des canaux, ADR 0134)
    reconfigure: Callable[[], Awaitable[Any]] | None = None
    #: les rapports de simulation (``mika sim run --report``)
    reports: Path | None = None
    #: la carte de la console (``app/console.py``)
    navigation: Sequence[NavGroup] = field(default_factory=tuple)
    #: les séries mesurées : ``sampler(clé, depuis, jusqu'à, points)``
    sampler: Callable[..., list[tuple[int, float]]] | None = None
    #: les sections de réglages (``app/settings_sections/``) et leurs onglets
    sections: Sequence[SettingsSection] = field(default_factory=tuple)
    settings_tabs: Sequence[SettingsTab] = field(default_factory=tuple)
    #: les paramètres internes des facultés (``runtime/params.Parameters``)
    parameters: Any = None
    #: les sauvegardes : ``fn() -> {sauvegarde, tentative, verification, archives, donnees, unite, place}``
    #: (``app/backup.overview``)
    backups: Callable[[], Mapping[str, Any]] | None = None
    #: Réglages › Paramètres avancés : (famille, facultés) et le nom lisible de chacune
    param_families: Sequence[tuple[str, Sequence[str]]] = field(default_factory=tuple)
    faculty_labels: Mapping[str, str] = field(default_factory=dict)
    #: les noms en français de ce que déclarent les facultés (sections, raisons, vetos, processus…)
    labels: Labels | None = None
    #: le relais MCP du moteur Claude Code (« Prêter à un agent » : ses sessions ouvertes)
    relay: Any = None
    #: ses outils prêtés à un agent (``app/domains/tools/lending.py``, ADR 0122) : ce que chaque point sert, ses derniers appels
    lending: Any = None
    #: les vues d'ensemble dessinées à la main, par type d'objet (ADR 0121) : le premier onglet de sa fiche, ouvert
    #: par défaut (voir ``Overview``)
    overviews: Mapping[str, Any] = field(default_factory=dict)
    #: les onglets des destinations dessinés à la main, par « destination/onglet » (ADR 0121, voir ``Drawn``)
    drawn: Mapping[str, Any] = field(default_factory=dict)
    #: les propriétaires dont les vues gardent le rendu de la console, bloc par bloc (leur interface est un contrat :
    #: les apps de la Forge) ; les autres pages se dessinent dans le vocabulaire des pages dessinées
    plain_owners: frozenset[str] = frozenset()
    #: la file « À valider » (ADR 0177) : ses onglets (``QueueTab``) et ce qui attend une décision sans être une
    #: demande d'envoi (``QueueItem`` : une identité à confirmer, un nom à relier), que la composition fournit
    #: (``app/handmade/waiting.py``) ; rien : la file ne montre que les demandes d'envoi
    queue: Any = None
    #: d'où vient une demande à autoriser, en liens (texte, adresse) : ``fn(ui, capacité, contexte, arguments)``
    #: (``app/handmade/approval_sources.py``) — la boîte et le brouillon d'un mail, la conversation Teams, le service,
    #: le projet, la personne ; rien : la demande ne dit pas sa source
    approval_sources: Callable[..., Sequence[tuple[str, str]]] | None = None
    #: ce que les tableaux de droits montrent et qu'un plugin ou une faculté possède (``app/handmade/access.py``) : les
    #: personnes qu'une ligne peut nommer, ``fn(ui) -> [{key, name}]`` ; les instances de chaque type de canal,
    #: ``fn(ui) -> {type: [(clé, nom)]}`` ; l'adresse de la fiche d'une famille d'outils venue d'ailleurs, ``fn(lot)``
    #: (vide : aucune) — l'inspecteur ne lit pas ces réglages et ne nomme pas ces plugins
    nameable: Callable[..., list[dict[str, str]]] | None = None
    canal_instances: Callable[..., dict[str, list[tuple[str, str]]]] | None = None
    family_href: Callable[[str], str] | None = None


def wants_table(query: Mapping[str, str]) -> bool:
    """La page demande une liste en tableau (``vue_<table>=table``) : un onglet dessiné rend alors la main aux blocs
    de sa faculté, et à leur tableau (ADR 0121)."""
    return any(k.startswith("vue_") and v == "table" for k, v in query.items())


@dataclass(frozen=True, slots=True)
class QueueTab:
    """Un onglet de la file « À valider » (ADR 0177), que la composition déclare : ce qu'il garde — les demandes de
    ces capacités (``capabilities``), les éléments de ces sortes (``kinds``)."""

    slug: str
    title: str
    capabilities: tuple[str, ...] = ()
    kinds: tuple[str, ...] = ()
    #: sa place dans la barre de la file, après « Tout ce qui attend » et avant l'historique, qui vient après tous
    #: (``pages/approvals.py::HISTORY_ORDER``) ; son lien de menu a la même place (``app/console_menu.py``)
    order: int = 100
    description: str = ""
    #: ce que dit l'onglet vide (« Aucun mail n'attend ton accord »)
    empty: str = ""
    #: ce qu'on y trouve, en quelques mots, sous son lien dans le menu de « À valider » — le lien porte son ``title``
    hint: str = ""


@dataclass(frozen=True, slots=True)
class QueueItem:
    """Ce qui attend une décision dans la file « À valider » sans être une demande d'envoi (ADR 0177) : une identité
    à confirmer, un nom à relier, un rapprochement. ``facts`` : des cellules rendues (``render.cell``) ; ``sources`` :
    d'où il vient, en liens ; ``links`` : ses actions sur leur propre page (texte, adresse — leur retour est la file) ;
    ``actions`` : des boutons que la console prépare (clé de l'action, valeurs posées, titre) ; ``warn`` : son seul
    bandeau ; ``body`` : ce que la composition en dessine (HTML déjà échappé), montré avant ses faits — deux fiches
    côte à côte (ADR 0298)."""

    kind: str
    key: str
    label: str
    summary: str
    context: str = ""
    at: int = 0
    facts: tuple[tuple[str, Any], ...] = ()
    sources: tuple[tuple[str, str], ...] = ()
    links: tuple[tuple[str, str], ...] = ()
    actions: tuple[tuple[str, Mapping[str, Any], str], ...] = ()
    note: str = ""
    warn: str = ""
    body: Any = None


class Forms(dict[str, Any]):
    """Les formulaires que la console a préparés pour les actions d'un onglet, par emplacement (leur jeton, leurs
    champs, leur retour) ; ``of(blocs rendus, sujet)`` prépare ceux d'autres blocs pour un objet — une fiche que
    l'onglet ouvre dans la page (un message dans la liseuse du courrier). ``csrf`` : le jeton de la page, pour un
    formulaire que le dessin écrit lui-même (relancer un effet de la file de sortie)."""

    def __init__(self, page: Mapping[str, Any], of: Callable[[Sequence[Any], str], dict[str, Any]],
                 csrf: str = "") -> None:
        super().__init__(page)
        self.of = of
        self.csrf = csrf


class Drawn:
    """Un onglet d'une destination, dessiné par la composition (ADR 0121) : les mêmes données que sa faculté (ses
    blocs), une autre forme. ``render`` reçoit aussi les formulaires que la console a préparés pour les actions de
    ces blocs (``forms`` : ``Forms``) ; il rend son HTML (déjà échappé), un couple (HTML, blocs
    que la console rend après), un triplet (HTML, blocs, actions de la page : le HTML que la barre de titre porte à
    droite, ADR 0176), ou ``None`` : ses blocs, tels quels. ``styles`` et ``scripts`` : ce que ses gabarits
    demandent (sous ``static/``). ``last`` : son HTML vient après les blocs et le panneau de la console (un onglet
    qui ne redessine que sa liste, sous les chiffres et les boutons qui restent à la console). ``panel`` : la console
    garde le panneau de l'onglet ; faux, le dessin dit ce qu'il disait. ``params`` : ses filtres à lui (des ``Param``),
    à la place de ceux de la vue — un onglet qui réunit plusieurs sources (l'Annuaire, ADR 0298) les lit lui-même dans
    l'adresse ; un petit choix y devient un bouton à choix au bout de la barre d'onglets (ADR 0176). ``description`` :
    ce que l'onglet dit sous son titre, à la place de la description de la vue (vide : la sienne)."""

    styles: tuple[str, ...] = ()
    scripts: tuple[str, ...] = ()
    #: ceux que ses onglets dessinés demandent (``render_tab`` ; ADR 0297 : l'éditeur d'une page de documentation)
    tab_scripts: tuple[str, ...] = ()
    last: bool = False
    panel: bool = True
    params: tuple[Any, ...] = ()
    description: str = ""

    def render(self, ui: UI, blocks: Sequence[Any], query: Mapping[str, str],
               forms: Mapping[str, Any] | None = None) -> Any:
        raise NotImplementedError


class Overview:
    """Ce qu'une vue d'ensemble offre à la fiche d'un type d'objet (ADR 0121) : la composition la dessine à la main
    en croisant les facultés ; la console n'en sait que l'onglet (``slug``, ``title``, ``description``). ``render``
    rend son HTML, déjà échappé (un gabarit de la console), ou ``None`` : la fiche retombe sur ses onglets. ``head``
    dessine l'en-tête de la fiche sur tous ses onglets (son titre principal compris) — la console y ajoute ses
    actions ; ``None`` : l'en-tête de la faculté qui déclare l'objet."""

    #: son onglet à elle, en tête de la fiche ; vide : elle ne dessine que des onglets des facultés (``tabs``)
    slug = "ensemble"
    title = "Vue d'ensemble"
    description = ""
    #: les feuilles et les scripts de la console (sous ``static/``) que ses gabarits demandent
    styles: tuple[str, ...] = ()
    scripts: tuple[str, ...] = ()
    #: ceux que ses onglets dessinés demandent (``render_tab`` ; ADR 0297 : l'éditeur d'une page de documentation)
    tab_scripts: tuple[str, ...] = ()
    #: les onglets des facultés que la vue d'ensemble résume : rangés au bout de la barre, sous ``folded_title``
    folded: tuple[str, ...] = ()
    folded_title = "Le détail"
    #: les onglets des facultés qu'elle dessine (``render_tab``) : leurs données restent celles de la faculté
    tabs: tuple[str, ...] = ()
    #: des onglets des facultés réunis sous un autre : son nom → ceux qu'il porte. Ils quittent la barre, et leur
    #: adresse mène au sien, ouvert sur leur section (``#<nom>``). La console exécute chacun et passe leurs blocs à
    #: ``render_tab`` dans une ``Section`` par onglet, à son titre, le sien d'abord ; les filtres restent les siens
    joined: Mapping[str, tuple[str, ...]] = {}
    #: des onglets des facultés dont l'adresse mène à un autre sans être exécutés : son nom → celui qui l'a remplacé
    #: (ADR 0297 : l'arbre de travail d'un projet, qu'aucun dessin ne montre plus). Ils quittent la barre ; leur
    #: adresse mène au sien, ouvert sur leur section (``#<nom>``), comme un onglet réuni — sans rien lire
    moved: Mapping[str, str] = {}
    #: les paramètres de l'adresse que son panneau lit (``panel`` : sa recherche, la personne choisie) : la console les
    #: tient hors des liens de ses onglets
    panel_params: tuple[str, ...] = ()

    def render(self, ui: UI, key: str) -> Any:
        raise NotImplementedError

    def elsewhere(self, ui: UI, key: str, tab: str) -> str | None:
        """L'adresse où la fiche de cet objet se montre désormais pour cet onglet (vide : sa vue d'ensemble), quand une
        autre la dit (ADR 0359 : une personne qu'elle connaît seulement, sur sa fiche de l'annuaire) : la console y
        mène sans rien lire d'autre. ``None`` : ici."""
        return None

    def panel(self, ui: UI, key: str, query: Mapping[str, str], forms: Forms) -> Any:
        """Un panneau qu'elle dessine dans la barre de titre, avant les actions de la console (ADR 0359 : « C'est la
        même personne que… ») : son HTML, déjà échappé ; ``query`` : les paramètres de la page ; ``forms`` : le jeton
        de la page (``Forms.csrf``), pour le formulaire qu'il écrit lui-même. ``None`` : aucun."""
        return None

    def dropped(self, ui: UI, key: str) -> Sequence[str]:
        """Les actions de la barre de titre qu'elle retire de la fiche de cet objet (leurs clés), parce que son panneau
        les dit autrement (ADR 0359). Rien par défaut."""
        return ()

    def preview(self, ui: UI, key: str, text: str, where: str = "") -> Any:
        """Un texte en Markdown que la fiche de cet objet rendrait tel qu'elle le montre (ADR 0297 : l'aperçu de
        l'éditeur d'une page de documentation ; ``where`` : où il sera, pour ses liens relatifs) : son HTML, déjà
        échappé ; ``None`` : elle n'en rend pas."""
        return None

    def head(self, ui: UI, key: str) -> Any:
        return None

    def links(self, ui: UI, key: str) -> Sequence[tuple[str, str]]:
        """Des liens (texte, adresse) posés avec les actions de l'en-tête, à droite : ses réglages, par exemple."""
        return ()

    def counts(self, ui: UI, key: str) -> Mapping[str, int]:
        """Combien chaque onglet en compte, par son nom (« objectifs » : 8), dits en petit à côté de son titre (la
        maquette) ; rien : des onglets sans compte."""
        return {}

    def shows(self, ui: UI, key: str) -> Sequence[str]:
        """Des onglets des facultés qu'elle montre sur la fiche de cet objet même quand leur faculté n'a rien à en dire
        (``InspectSpec.shown``), parce qu'elle y dessine elle-même autre chose (``render_tab``) : leurs noms. Rien
        par défaut. ``UI.subject_tabs`` les réunit aux autres."""
        return ()

    def hidden(self, ui: UI, key: str) -> Sequence[str]:
        """Des onglets des facultés qu'elle tient hors de la barre de cet objet tant qu'on n'y est pas (ADR 0297 : les
        listes d'un projet qui n'en a pas) : leurs noms. Leur adresse marche toujours, et l'onglet ouvert reprend sa
        place dans la barre. Rien par défaut."""
        return ()

    def render_tab(self, ui: UI, key: str, tab: str, blocks: Sequence[Any], query: Mapping[str, str],
                   forms: Mapping[str, Any] | None = None) -> Any:
        """Un onglet d'une faculté, dessiné : ``blocks`` sont ceux que la faculté a rendus (ses lignes, ses
        cellules, sa pagination), ``query`` les paramètres de la page, ``forms`` les formulaires que la console a
        préparés pour leurs actions (``Forms``). ``None`` : ses blocs, tels quels ; un couple (HTML, blocs) : ce
        qu'elle a dessiné, puis des blocs que la console rend après."""
        return None


env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(default=True),
                  trim_blocks=True, lstrip_blocks=True)
env.globals.update(PREFIX=PREFIX, ASSET_VERSION=ASSET_VERSION)

#: les dossiers de console qui s'ajoutent à celui de l'inspecteur (ADR 0310), dans l'ordre où ils se sont inscrits
FOLDERS: list[Path] = []


def console_folder(folder: Path) -> None:
    """Inscrit un dossier de console : ses gabarits (``templates/``) et ses fichiers statiques (``static/``)
    s'ajoutent à ceux de l'inspecteur, sous les mêmes noms (``handmade/reveils/reveils.html``,
    ``handmade/reveils.css``) et aux mêmes adresses. Le paquet de console d'un domaine le fait en s'important
    (``app/domains/<nom>/console/__init__.py``) : ses pages trouvent leurs gabarits dès qu'on peut les appeler.
    L'inspecteur ne nomme aucun domaine : il lit les dossiers qu'on lui donne. Un même nom n'existe que dans un
    dossier — le premier trouvé gagnerait sans bruit —, ce que ``tests/architecture/test_package_data.py`` garde."""
    folder = Path(folder)
    if folder not in FOLDERS:
        FOLDERS.append(folder)
        env.loader = FileSystemLoader(template_roots())


def template_roots() -> list[Path]:
    """Les dossiers de gabarits : celui de l'inspecteur, puis ceux des dossiers de console inscrits."""
    return [TEMPLATES, *(f / "templates" for f in FOLDERS if (f / "templates").is_dir())]


def static_roots() -> list[Path]:
    """Les dossiers de fichiers statiques, servis sous une même adresse (``/admin/static/…``)."""
    return [STATIC, *(f / "static" for f in FOLDERS if (f / "static").is_dir())]


class UI:
    def __init__(self, deps: InspectorDeps, builtins: Mapping[str, Builtin], *, cookie_secure: bool = False) -> None:
        self.deps = deps
        self.kernel = deps.kernel
        self.cookie_secure = cookie_secure
        self.builtins = builtins
        #: le moteur des réglages déclarés (``pages/settings_form.py``), posé par ``app.routes``
        self.settings_forms: Any = None
        sampler = deps.sampler or getattr(getattr(deps.kernel, "series", None), "read", None)
        self.inspection = Inspection(deps.kernel, sampler=sampler)
        self.inspection.titled = self.named  # un titre de vue qui la nomme (ADR 0070)
        #: les documents HTML natifs des pages rendues, que leur cadre vient chercher (ADR 0169)
        self.documents = Documents()
        self.sampler = sampler
        labels = deps.labels or Labels()
        if not labels.faculties and deps.faculty_labels:
            labels = dataclasses.replace(labels, faculties=dict(deps.faculty_labels))
        #: le nom affiché de tout (``names.py``)
        self.names = Names(deps.kernel, labels)
        self._tz: tuple[int, ZoneInfo] | None = None
        #: les messages d'après une action, lus une fois (clé : le jeton du formulaire)
        self._flash: dict[str, tuple[str, str]] = {}
        #: un secret neuf (un jeton) montré à la page d'après, une seule fois : (pour quel compte, quoi), par clé
        self._reveals: dict[str, tuple[str, dict[str, str]]] = {}
        #: la connexion à la console : le même étranglement que /auth/login (identifiant et IP), plus
        #: un plafond par IP (qui essaierait cent identifiants)
        self.login_throttle = SlidingWindow(LOGIN_FAILURES, LOGIN_WINDOW_S)
        self.ip_throttle = SlidingWindow(LOGIN_FAILURES_PER_IP, LOGIN_WINDOW_S)

    def login_blocked(self, ip: str, username: str) -> bool:
        # l'adresse IP d'abord : une IP déjà bloquée ne fait plus naître d'entrée par identifiant tapé
        return self.ip_throttle.blocked(ip) or self.login_throttle.blocked(f"{ip}:{username.casefold()}")

    def login_failed(self, ip: str, username: str) -> None:
        """Un échec compté et journalisé (le nom tapé, borné et sans caractère de contrôle ; jamais le
        mot de passe)."""
        self.login_throttle.fail(f"{ip}:{username.casefold()}")
        self.ip_throttle.fail(ip)
        shown = "".join(c for c in username if c.isprintable())[:60]
        log.warning("console : connexion refusée pour « %s » depuis %s", shown, ip)

    def flash(self, key: str, tone: str, text: str) -> None:
        self._flash[key] = (tone, text)
        while len(self._flash) > 200:
            self._flash.pop(next(iter(self._flash)))

    def peek_flash(self, key: str) -> tuple[str, str] | None:
        """Le message d'un retour d'action, sans le consommer : une page dessinée peut se régler sur lui (un
        enregistrement réussi ou refusé, ADR 0297) avant que la page le montre."""
        return self._flash.get(key) if key else None

    def pop_flash(self, key: str) -> tuple[str, str] | None:
        return self._flash.pop(key, None) if key else None

    def reveal(self, handle: str, shown: dict[str, str]) -> str:
        """Un jeton neuf à montrer une seule fois, à l'opératrice qui l'a créé : la clé qui le retrouve (jamais le
        jeton dans une adresse)."""
        key = secrets.token_urlsafe(12)
        self._reveals[key] = (handle, shown)
        while len(self._reveals) > 50:
            self._reveals.pop(next(iter(self._reveals)))
        return key

    def pop_reveal(self, key: str, handle: str) -> dict[str, str] | None:
        """Ce que ``reveal`` a gardé, une fois, pour cette même opératrice."""
        got = self._reveals.pop(key, None) if key else None
        return got[1] if got is not None and got[0] == handle else None

    # ── temps ──
    @property
    def tz(self) -> ZoneInfo:
        """Le fuseau de sa persona (celui qu'elle vit), sinon celui des dépendances."""
        if self.deps.tz is not None:
            return self.deps.tz
        head = self.kernel.mind.head
        if self._tz is None or self._tz[0] != head:
            frame = self.kernel.mind.frame()
            self._tz = (head, frame.env.tz_of(frame.root))
        return self._tz[1]

    def when(self, t: int) -> str:
        if not t:
            return "—"
        return datetime.fromtimestamp(t / US, self.tz).strftime("%d/%m %H:%M")

    def when_long(self, t: int) -> str:
        if not t:
            return "—"
        return datetime.fromtimestamp(t / US, self.tz).strftime("%d/%m/%Y %H:%M:%S")

    def now(self) -> int:
        return self.kernel.mind.clock.now()

    def stamp(self, t: int, span: int) -> str:
        """Une graduation : l'heure sur un jour, la date au-delà."""
        fmt = "%H:%M" if span <= 2 * 86_400 * US else "%d/%m"
        return datetime.fromtimestamp(t / US, self.tz).strftime(fmt)

    @cached_property
    def view_places(self) -> dict[str, str]:
        """Où mène le lien de chaque vue rangée au menu : « propriétaire/nom » → « destination/onglet »."""
        return {f"{v.owner}/{v.name}": f"{d.key}/{v.name}" for d in destinations(self.deps.navigation).values()
                for v in self.inspection.in_section(d.key)}

    def env(self, when: Callable[[int], str] | None = None) -> render.Env:
        """Ce qu'il faut pour rendre, et où vit chaque page ; ``when`` : l'heure dite autrement qu'en entier."""
        return render.Env(when=when or self.when_long, now=self.now(), stamp=self.stamp, frame=self.frame,
                          views=self.view_places,
                          settings=self.settings_forms.url if self.settings_forms is not None else None)

    def frame(self, html: str, images: tuple[tuple[str, str, bytes], ...] = (), remote: bool = False) -> str:
        """L'adresse du cadre où se lit ce document HTML natif, tel qu'il a été écrit (ADR 0169), avec ses images
        intégrées (ADR 0172), et ses images distantes quand on les a permises (ADR 0175)."""
        return f"{PREFIX}/document/{self.documents.keep(html, images, remote=remote)}"

    # ── navigation ──
    def tabs_of(self, d: Destination) -> list[tuple[str, str, Builtin | InspectSpec]]:
        """Les onglets d'une destination, dans leur ordre : ``(slug, titre, ce qui le produit)``."""
        out: list[tuple[str, str, Builtin | InspectSpec]] = []
        for key in builtin_keys(d, self.builtins):
            b = self.builtins[key]
            out.append((b.slug, b.title, b))
        for v in self.inspection.in_section(d.key):
            out.append((v.name, v.title, v))
        if d.order:
            rank = {name: i for i, name in enumerate(d.order)}
            out.sort(key=lambda t: rank.get(t[0], len(rank)))
        return out

    def tab_bar(self, d: Destination) -> list[tuple[str, str]]:
        """La barre d'onglets d'une destination telle que sa page la montre, ``(adresse, titre)`` : sans ce qui est
        rangé derrière sa roue (``gear``), sa page dessinée à part en premier (``lead``). Vide s'il n'y en a qu'un."""
        base = f"{PREFIX}/{d.key}"
        bar = [(f"{base}/{slug}", title) for slug, title, _ in self.tabs_of(d) if slug not in d.gear]
        if d.lead:
            bar.insert(0, (base, d.lead))
        return bar if len(bar) > 1 else []

    def subject_tabs(self, kind: str, key: str) -> list[InspectSpec]:
        """Les onglets de la fiche de cet objet : ceux dont la faculté a quelque chose à en dire
        (``Inspection.tabs``), et ceux que sa vue d'ensemble montre quand même (``Overview.shows``), dans leur ordre."""
        tabs = self.inspection.tabs(kind, key)
        overview = self.deps.overviews.get(kind)
        extra = call(overview.shows, self, key, label=f"onglets montrés {kind}") if overview is not None else ()
        if isinstance(extra, Failed) or not extra:
            return tabs
        have = {t.name for t in tabs}
        more = [t for t in self.inspection.tabs(kind) if t.name in extra and t.name not in have]
        return sorted([*tabs, *more], key=lambda v: (v.order, v.title)) if more else tabs

    def attention_items(self, *, distinct: bool = False) -> list[dict[str, Any]]:
        """Ce qui demande une action, onglet par onglet : ``{label, count, hint, href}``
        (l'accueil en fait des cadres qui mènent à la bonne page). ``distinct`` : chaque chose une fois (l'accueil) —
        la file « À valider » par son seul « Tout ce qui attend », sans ses onglets ni les vues qui montrent les mêmes
        demandes (``InspectorDeps.queue.covers``, ADR 0177) ; son total dit alors ce qu'il compte, onglet par onglet
        (« courriers à envoyer : 3 · identités à confirmer : 1 »)."""
        covered: set[str] = set()
        queue = self.deps.queue
        if distinct and queue is not None:
            covered = {f"{PREFIX}/{path}" for path in getattr(queue, "covers", ())} | \
                {f"{PREFIX}/approbations/{tab.slug}" for tab in getattr(queue, "tabs", ())}
        out: list[dict[str, Any]] = []
        for g in self.deps.navigation:
            for d in g.items:
                base = f"{PREFIX}/{d.key}"
                found: list[dict[str, Any]] = []
                parts: list[tuple[str, int]] = []  # ses onglets couverts : ce que compte son total
                for key in builtin_keys(d, self.builtins):
                    b = self.builtins.get(key)
                    if b is None or b.badge is None:
                        continue
                    n, hint = b.badge_of(self)
                    if f"{base}/{b.slug}" in covered:
                        if n:
                            parts.append((b.title, n))
                        continue
                    if n:
                        found.append({"label": f"{d.label} › {b.title}", "count": n, "hint": hint,
                                      "href": f"{base}/{b.slug}"})
                for item in found if parts else ():
                    item["hint"] = self._made_of(parts, item["count"])
                out += found
                for v in self.inspection.in_section(d.key):
                    if f"{base}/{v.name}" in covered:
                        continue
                    got = self.inspection.badge(v)
                    if got and got[0]:
                        out.append({"label": f"{d.label} › {v.title}", "count": got[0],
                                    "hint": got[1] if len(got) > 1 else "", "href": f"{base}/{v.name}"})
        return out

    @staticmethod
    def _made_of(parts: Sequence[tuple[str, int]], total: int) -> str:
        """Ce que compte un total, onglet par onglet (« courriers à envoyer : 3 · identités à confirmer : 1 ») ; ce
        qu'aucun onglet ne garde (un appel d'outil, une commande d'un projet…), en « autres demandes »."""
        rest = total - sum(n for _, n in parts)
        said = [f"{title[:1].lower()}{title[1:]} : {n}" for title, n in parts]
        return " · ".join(said + ([f"autres demandes : {rest}"] if rest > 0 else []))

    def nav(self, active: str, path: str, *, tab: bool = True) -> list[dict[str, Any]]:
        """Le menu de l'opératrice : résout la rubrique la plus précise, y compris sur les fiches.

        Un lien vers une destination porte ses onglets, ceux de sa barre (ADR 0178) : la rubrique les montre en
        colonnes, et l'onglet de la page courante s'y allume (``tab`` : pas sur une fiche, qui n'est pas un onglet) ;
        une rubrique dont les liens se rangent en colonnes (Système, ADR 0202) en fait autant de groupes de pages.
        Les nombres restent sur les entrées et leurs onglets :
        deux vues peuvent montrer une même demande. Le groupe signale sa présence sans additionner ces nombres.
        """
        links = [(gi, li, link) for gi, group in enumerate(self.deps.menu)
                 for li, link in enumerate(group.items)]

        def locate(target: str) -> tuple[int, int] | None:
            # le lien le plus précis, celui de la rubrique où vit la page à précision égale (le fil en part aussi)
            got = menu_place(self.deps.menu, self.deps.navigation, target)
            return (got[0], got[1]) if got is not None else None

        dests = destinations(self.deps.navigation)
        here = path.split("?", 1)[0].rstrip("/")
        current = locate(here.removeprefix(PREFIX).strip("/"))
        if current is None and active:
            current = locate("" if active == "accueil" else active)
        if current is None and active:
            current = next(((gi, li) for gi, li, link in links if link.target.split("/")[0] == active), None)
            home = dests.get(active)
            if current is not None and home is not None and home.layout == "menu" \
                    and here.startswith(f"{PREFIX}/{active}/"):
                # une page de Système que le menu ne montre pas (Simulations sans dossier de rapports,
                # ``app/console_menu.py::menu_for``) : sa rubrique s'allume, aucune autre page à sa place
                current = (current[0], -1)
        badges: dict[tuple[int, int], int] = {}
        counts: dict[str, int] = {}
        for item in self.attention_items():
            counts[item["href"]] = counts.get(item["href"], 0) + item["count"]
            key = locate(item["href"].removeprefix(PREFIX).strip("/"))
            if key is not None:
                badges[key] = badges.get(key, 0) + item["count"]
        groups = []
        for gi, group in enumerate(self.deps.menu):
            items = []
            for li, link in enumerate(group.items):
                on = current == (gi, li)
                d = dests.get(link.target)
                bar = self.tab_bar(d) if d is not None else []
                tabs = [{"label": title, "href": href, "on": False, "badge": counts.get(href, 0)} for href, title in bar]
                if on and tab and tabs:
                    lit = next((t for t in tabs if t["href"] == here), None)
                    if lit is None and here == f"{PREFIX}/{link.target}":
                        lit = tabs[0]  # la destination s'ouvre sur son premier onglet
                    if lit is not None:
                        lit["on"] = True
                items.append({"label": link.label, "href": f"{PREFIX}/{link.target}", "icon": group.icon,
                              "hint": link.hint, "on": on, "badge": badges.get((gi, li), 0), "tabs": tabs,
                              "current": on and not any(t["on"] for t in tabs)})
            if any(link.column for link in group.items):
                items = self._in_columns(group, items, tab)
            label = self.her_name() if group.her else group.label
            groups.append({"label": label, "short": label if group.her else (group.short or group.label),
                           "question": group.question, "icon": group.icon, "items": items,
                           "columns": self._columns(items) if any(i["tabs"] for i in items) else [],
                           "active": current is not None and current[0] == gi,
                           "badge": any(i["badge"] for i in items)})
        return groups

    @staticmethod
    def _in_columns(group: MenuGroup, items: list[dict[str, Any]], tab: bool) -> list[dict[str, Any]]:
        """Les liens d'une rubrique rangés en colonnes (``MenuLink.column``, Système, ADR 0202) : chaque colonne se
        montre comme une destination à onglets (ADR 0178) — son nom et ce qu'on y trouve, qui mènent à sa première
        page, puis ses pages ; la page courante y allume la sienne (``tab``)."""
        hints = dict(group.columns)
        out: list[dict[str, Any]] = []
        column = ""
        for link, it in zip(group.items, items, strict=True):
            if not link.column:
                out.append(it)
                column = ""
                continue
            if link.column != column:
                column = link.column
                out.append({"label": column, "href": it["href"], "icon": it["icon"], "hint": hints.get(column, ""),
                            "on": False, "badge": 0, "tabs": [], "current": False})
            head = out[-1]
            head["tabs"].append({"label": it["label"], "href": it["href"], "on": it["on"] and tab,
                                 "badge": it["badge"]})
            head["on"] = head["on"] or it["on"]
            head["badge"] += it["badge"]
            head["current"] = head["on"] and not any(t["on"] for t in head["tabs"])
        return out

    @staticmethod
    def _columns(items: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
        """Les colonnes d'une rubrique à groupes de pages : une par destination à onglets ; les pages seules qui se
        suivent partagent la leur."""
        columns: list[list[dict[str, Any]]] = []
        for it in items:
            if not it["tabs"] and columns and not columns[-1][-1]["tabs"]:
                columns[-1].append(it)
            else:
                columns.append([it])
        return columns

    def her_name(self) -> str:
        """Son nom, celui de sa persona en vigueur : la console ne l'écrit jamais en dur (ADR 0070)."""
        return self_c.name_of(self.kernel.mind.frame().get(self_c.PERSONA))

    def named(self, text: str) -> str:
        """Un libellé écrit d'avance, son nom à sa place (``self_.NAME_SLOT`` : « L'agenda de {nom} », ADR 0070)."""
        return self_c.named(text, self.kernel.mind.frame().get(self_c.PERSONA)) if self_c.NAME_SLOT in text else text

    def vitals(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        report = health.report(self.kernel)
        states = {"ok": ("ok", "en forme"), "degraded": ("warn", "répond moins bien"), "ko": ("danger", "en panne")}
        dot, text = states.get(report.status, ("muted", report.status))
        out.append({"label": "Santé", "text": text, "dot": dot, "href": f"{PREFIX}/systeme/sante"})
        shown = self.env()
        for spec, v in self.inspection.vitals():
            out.append(self._vital(spec.label, v, shown))
        pending = len(self.kernel.mind.frame().get(rt.PENDING_EFFECTS))
        if pending:
            out.append({"label": "À approuver", "text": str(pending), "dot": "warn",
                        "href": f"{PREFIX}/approbations"})
        waiting = sum(self.kernel.lanes.pending(lane) for lane in self.kernel.lanes.capacities)
        if waiting:
            out.append({"label": "En file", "text": str(waiting), "dot": "info",
                        "href": f"{PREFIX}/decisions/episodes"})
        gateway = self.kernel.deps.gateway
        if not getattr(gateway, "configured", gateway is not None):
            out.append({"label": "Modèles", "text": "aucun", "dot": "danger", "href": f"{PREFIX}/reglages/fournisseurs"})
        out.append({"label": "Heure", "text": datetime.fromtimestamp(self.now() / US, self.tz).strftime("%H:%M"),
                    "optional": True})
        for vital in out:
            # ce qu'en dit la pastille d'état : une émotion se nomme elle-même (« curieuse »), une valeur avec son nom
            # (« énergie 53 % ») — l'intensité d'une émotion reste dans le panneau des vitaux
            label = vital["label"]
            vital["short"] = vital.get("short") or f"{label[:1].lower()}{label[1:]} {vital['text']}"
        return out

    @staticmethod
    def _vital(label: str, v: Vital, shown: render.Env | None = None) -> dict[str, Any]:
        return {"label": label, "text": v.text, "dot": render.tone(v.tone) if v.tone else "",
                "hint": v.hint, "href": render.href(v.href, shown) if v.href else "",
                "swatch": v.swatch.key if v.swatch else "", "short": v.swatch.text if v.swatch else "",
                "ratio": None if v.ratio is None else round(min(1.0, max(0.0, v.ratio)), 3)}

    # ── rendu ──
    def csrf(self, request: Request) -> str:
        """Le jeton de formulaire de cette requête (le cookie, ou un nouveau posé par la réponse)."""
        token = request.cookies.get(CSRF_COOKIE) or getattr(request.state, "csrf", "")
        if not token:
            token = secrets.token_urlsafe(32)
            request.state.csrf = token
        return token

    def page(self, request: Request, name: str, title: str, *, status: int = 200, active: str = "",
             **ctx: Any) -> Response:
        token = self.csrf(request)
        account = self.operator(request)
        # ``menu_path`` : la page que le menu allume, quand ce n'est pas celle-ci (une fiche ouverte depuis une liste)
        menu_path = ctx.pop("menu_path", "") or request.url.path
        menu_tab = ctx.pop("menu_tab", True)
        html = env.get_template(name).render(
            title=title, csrf=token, nav=self.nav(active, menu_path, tab=menu_tab), vitals=self.vitals(), her=self.her_name(), posted=request.method == "POST",
            who=account.display_name if account else "", me_href=self.account_href(account), **ctx)
        response = HTMLResponse(html, status_code=status)
        if not request.cookies.get(CSRF_COOKIE):
            response.set_cookie(CSRF_COOKIE, token, httponly=False, samesite="lax", secure=self.cookie_secure)
        return secure(response)

    def fragment(self, name: str, **ctx: Any) -> Response:
        return secure(HTMLResponse(env.get_template(name).render(**ctx)))

    def bare(self, request: Request, name: str, title: str, *, status: int = 200, **ctx: Any) -> Response:
        """Une page sans le cadre (connexion)."""
        token = request.cookies.get(CSRF_COOKIE) or secrets.token_urlsafe(32)
        response = HTMLResponse(env.get_template(name).render(title=title, csrf=token, **ctx), status_code=status)
        if not request.cookies.get(CSRF_COOKIE):
            response.set_cookie(CSRF_COOKIE, token, httponly=False, samesite="lax", secure=self.cookie_secure)
        return secure(response)

    # ── accès ──
    def operator(self, request: Request) -> Account | None:
        acc = self.deps.accounts.session(request.cookies.get(SESSION_COOKIE))
        return acc if acc is not None and acc.operator else None

    @staticmethod
    def account_href(account: Account | None) -> str:
        """La fiche d'un compte (Réglages › Comptes, ``?compte=<id>``) : « Mon compte », dans le menu du compte —
        son mot de passe, ses applications, ses sessions. Vide sans compte."""
        return f"{PREFIX}/reglages/comptes?compte={account.id}" if account is not None else ""

    async def form(self, request: Request) -> dict[str, Any] | None:
        """Le formulaire, si son jeton correspond au cookie ; sinon ``None``."""
        got = await self.form_lists(request)
        return None if got is None else got[0]

    async def form_lists(self, request: Request) -> tuple[dict[str, Any], dict[str, list[Any]]] | None:
        """Comme ``form``, avec les champs répétés (cases à cocher) ; un fichier envoyé arrive en ``Upload``."""
        data = await request.form()
        token = str(data.get("csrf") or "")
        cookie = request.cookies.get(CSRF_COOKIE, "")
        if not cookie or not same_secret(token, cookie):
            return None
        lists: dict[str, list[Any]] = {}
        for k, v in data.multi_items():
            lists.setdefault(k, []).append(await _upload(v) if isinstance(v, UploadFile) else str(v))
        return {k: vs[-1] for k, vs in lists.items()}, lists

    def guarded(self, fn: Callable[[Request], Awaitable[Response]]) -> Callable[[Request], Awaitable[Response]]:
        async def wrapper(request: Request) -> Response:
            account = self.operator(request)
            if account is None:
                if request.url.path.startswith(PREFIX + "/_"):
                    return secure(Response(status_code=401))
                return secure(RedirectResponse(PREFIX + "/connexion", status_code=303))
            seen = VIEWER.set(account.handle)  # qui regarde : ce qui n'est qu'à son propriétaire se lit par lui
            try:
                return await fn(request)
            finally:
                VIEWER.reset(seen)

        return wrapper

    # ── journal ──
    def decode(self, stored: Any) -> Any:
        return with_content(self.kernel.mind, self.kernel.mind.decode(stored))

    @staticmethod
    def show(e: Any, limit: int = 4000) -> str:
        return json.dumps(json.loads(e.data.model_dump_json()), ensure_ascii=False, indent=1)[:limit]


def secure(response: Response) -> Response:
    for k, v in SECURITY_HEADERS.items():
        response.headers.setdefault(k, v)
    return response


async def _upload(file: UploadFile) -> forms.Upload:
    """Un fichier envoyé, lu au plus ``UPLOAD_MAX`` octets (au-delà : marqué trop gros, pas gardé)."""
    data = await file.read(forms.UPLOAD_MAX + 1)
    await file.close()
    if len(data) > forms.UPLOAD_MAX:
        return forms.Upload(name=file.filename or "", too_big=True)
    return forms.Upload(name=file.filename or "", data=data)
