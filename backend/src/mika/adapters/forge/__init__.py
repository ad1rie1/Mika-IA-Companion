"""L'hôte de la Forge : les apps qu'elle écrit, exécutées hors de son processus.

**Le bac à sable, c'est le système** (bubblewrap) : chaque app tourne dans
son propre processus, sans réseau, sans les bases ni les clés de Mika (rien
n'est monté hormis ``/usr`` en lecture, son dossier en lecture, un ``/tmp``
éphémère), dans un environnement reconstruit, mémoire, CPU, fichiers et
descripteurs bornés. Un appel qui dépasse son délai **tue** le processus : c'est le seul moyen
d'interrompre un appel C (une expression régulière pathologique tiendrait un
fil pendant des secondes). Sans
bubblewrap, rien ne tourne.

La relecture à l'écriture (syntaxe, imports inutiles dans un bac à sable,
fonctions attendues, taille) est une politesse, pas la défense.

**Son réseau est libre** (ADR 0105) : l'app n'a pas de réseau, elle demande
ses requêtes à l'hôte (``api.http``, ``api.http_get``) — toute adresse
d'Internet, toute méthode, ses en-têtes, les redirections suivies ; jamais
cette machine — ses propres adresses comprises, ni le port où Mika écoute —
ni le réseau local (chaque nom est résolu une fois et vérifié, à chaque saut, par la règle
d'``adapters/addresses.py``, ADR 0228, que lisent aussi les flux et l'API par personne).
``allowed_domains`` n'est plus qu'une indication. La sortie elle-même (en-têtes,
corps, méthodes, redirections, délais, taille lue) est dans ``forge/http.py`` ;
l'hôte compte les requêtes d'un appel (``HTTP_PER_CALL``) et note celles qui échouent.

**Le coffre** (ADR 0329, ``forge/vault.py``) : ``api.password``, ``api.totp`` et ``api.credentials`` rendent à l'app
une référence, jamais la valeur ; l'hôte la remplace au moment d'envoyer une requête, si le coffre le permet (``vault``,
un ``ports.vault.AppVault`` que le domaine pose : l'app acceptée sur l'entrée, le niveau de Mika, l'hôte un site de
l'entrée, revérifié à chaque redirection), et la masque dans ce qui revient. ``api.login`` rend l'identifiant en clair.

Le processus d'une app reste chaud entre deux appels ; une nouvelle version
le remplace ; il est relancé s'il meurt.

**Sa base** (``bases.py``, ADR 0101) : une base SQL à elle, créée à sa
première écriture, que l'hôte interroge pour elle (``api.query``,
``api.execute``) sous un utilisateur qui n'a de droits que sur elle ; son
stockage clé/valeur en est une table. Une nouvelle version la garde ; vider
la vide ; effacer l'exporte dans la corbeille, puis la supprime.

**Seules les fonctions déclarées s'appellent** : les fixes (``tick``,
``context``, ``view``, ``action``, ``on_event``) quand elles existent, et
celles que le manifeste déclare (``view_<vue>``, ``screen_<écran>``,
``action_<vue ou écran>_<action>``, ``tool_<nom>``). Une vue rendue pour la
console, un écran rendu pour une personne (ADR 0322 : la personne est dans la
clé) sont gardés un instant (``cache_s``) ; tout autre appel à l'app les oublie.
Un appel qui a écrit dans sa base le dit, une fois fini, à qui s'est abonné
(``on_write``) : ce que ses écrans montrent a pu changer.
"""

from __future__ import annotations

import asyncio
import base64
import concurrent.futures
import functools
import hashlib
import json
import logging
import os
import re
import resource
import select
import shutil
import signal
import subprocess
import threading
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy.exc import SQLAlchemyError

from mika.adapters import cage
from mika.adapters.addresses import public_host
from mika.adapters.forge.bases import ForgeBases, SqlRefused
from mika.adapters.forge.http import (
    HTTP_MAX,
    body_of,
    checked_headers,
    has_header,
    outage,
    real_http,
    shown_url,
    text_of,
)
from mika.adapters.forge.manifest import HANDLERS, coherence, lint, read_manifest, signatures
from mika.adapters.forge.signals import read_signal
from mika.adapters.forge.vault import (
    basic,
    credentials_ref,
    masked,
    masked_bytes,
    masks_of,
    new_ref,
    placed_body,
    placed_header,
    placed_url,
    refs_in,
    scrubbed,
    what_of,
)
from mika.kernel.language import COLON, SEMICOLON, either
from mika.kernel.translate import localized
from mika.ports.forge import (
    AppInfo,
    AppService,
    AppTool,
    CallResult,
    ForgeRefused,
    Signaled,
    SignalRules,
    StagedVersion,
    config_form,
    interface_spec,
    ui_dump,
    view_specs,
)
from mika.ports.forge_args import arg_specs
from mika.ports.vault import APP_PARTS, LOGIN_PART, AppVault, VaultError, host_matches, valid_key

__all__ = ["ForgeBases", "ForgeHost", "Limits", "lint", "read_manifest"]

log = logging.getLogger("mika.forge")

WORKER = Path(__file__).with_name("worker.py")
NAME = re.compile(r"^[a-z][a-z0-9_]{1,30}$")
#: une ligne de l'app au plus (octets) : de quoi porter un corps de ``http.HTTP_BODY_MAX`` encodé en JSON, avec une
#: marge ; au-delà, le processus est tué (``worker.MAX_LINE``, le même, refuse avant d'envoyer une demande plus grosse)
MAX_LINE = 2_000_000
MAX_RESULT = 64_000
MAX_LOGS = 500
#: ce qu'une requête de Mika (ses outils, la console) a pour s'exécuter
DB_TIMEOUT_S = 5.0
#: les vues rendues gardées un instant (même app, version, fonction, paramètres, réglages)
CACHE_MAX = 64


@dataclass(frozen=True, slots=True)
class Limits:
    memory_bytes: int = 512 * 1024 * 1024
    cpu_seconds: int = 600  # filet : la durée de vie d'un processus chaud (un service peut durer deux minutes)
    file_bytes: int = 10 * 1024 * 1024
    files: int = 64
    processes: int = 64  # fils compris, comptés dans l'espace de la cage
    tmp_bytes: int = 64 * 1024 * 1024  # son ``/tmp`` est en mémoire : sans borne, il prenait celle de la machine
    load_timeout_s: float = 5.0


def screens_of(manifest: Mapping[str, Any], functions: Mapping[str, int] | set[str]) -> dict[str, Any] | None:
    """Son interface (ADR 0322), réduite aux écrans et aux actions dont les fonctions existent ; ``None`` sans écran.
    Un écran dont le parent n'est plus là n'en a plus."""
    iface = manifest.get("interface")
    if not iface:
        return None
    screens = [{**s, "actions": [a for a in s["actions"] if a["function"] in functions]}
               for s in iface.get("screens", []) if s["function"] in functions]
    keys = {s["key"] for s in screens}
    screens = [{**s, "parent": s["parent"] if s["parent"] in keys else ""} for s in screens]
    return {**iface, "screens": screens} if screens else None


def surface(manifest: Mapping[str, Any], functions: Mapping[str, int] | set[str], title: str
            ) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """(vues déclarées dont les fonctions existent, outils, fonctions appelables).
    Une ancienne ``view(api)`` sans vues déclarées devient la vue « principale »."""
    views = []
    for v in manifest.get("views", []):
        if v["function"] not in functions:
            continue
        views.append({**v, "actions": [a for a in v["actions"] if a["function"] in functions]})
    if not views and "view" in functions:
        views = [{"key": "principale", "label": title or "Vue principale", "description": "", "order": 100,
                  "params": [], "actions": [], "function": "view"}]
    tools = [t["name"] for t in manifest.get("tools", []) if f"tool_{t['name']}" in functions]
    services = {f"service_{s['name']}" for s in manifest.get("services", [])} & set(functions)
    callable_ = {h for h in HANDLERS if h in functions} | {v["function"] for v in views} \
        | {a["function"] for v in views for a in v["actions"]} | {f"tool_{t}" for t in tools} | services
    iface = screens_of(manifest, functions)
    if iface:
        callable_ |= {s["function"] for s in iface["screens"]} | {a["function"] for s in iface["screens"]
                                                                  for a in s["actions"]}
    return views, tools, sorted(callable_)


@dataclass(slots=True)
class _Worker:
    proc: subprocess.Popen[bytes]
    version: int
    buffer: bytes = b""


@dataclass(slots=True)
class _Call:
    logs: list[str] = field(default_factory=list)
    signals: list[Signaled] = field(default_factory=list)
    emits: list[tuple[str, str]] = field(default_factory=list)
    #: l'échéance de l'appel (``time.monotonic``) : un service ne la dépasse pas
    deadline: float = 0.0
    #: l'app lit-elle ses réglages secrets (une app qu'un opérateur a validée)
    secrets: bool = True
    #: ses requêtes sur le réseau pendant cet appel (``HTTP_PER_CALL`` au plus), et celles qui ont échoué
    requests: int = 0
    failed: list[str] = field(default_factory=list)
    #: sa dernière requête n'a pas eu de réponse, ou une panne d'en face (``http.outage``)
    outside: bool = False
    #: il a écrit dans sa base : ses écrans ont pu changer (ADR 0322)
    wrote: bool = False
    #: la boucle du serveur, où le coffre décide (``ForgeHost._on_vault``) ; ``None`` : un appel fait hors d'elle
    loop: asyncio.AbstractEventLoop | None = None
    #: les références au coffre rendues pendant cet appel (référence → (clé de l'entrée, partie)), et les formes des
    #: valeurs parties, à retirer de tout ce qui revient (ADR 0329)
    refs: dict[str, tuple[str, str]] = field(default_factory=dict)
    masks: tuple[str, ...] = ()
    #: pour qui l'app tourne (sa clé de personne : son écran, son outil en tête-à-tête) — le coffre ne lui sert une
    #: entrée que si elle l'a ; vide : elle travaille seule (ADR 0329). Jamais montré à l'app
    person: str = ""


@dataclass(frozen=True, slots=True)
class _Sealed:
    """Une requête dont les références sont remplacées : ce qui part, et le juge de chaque hôte visé (une redirection
    ne suit que les sites des entrées). Les formes des valeurs à masquer vont à l'appel (``_Call.masks``)."""

    url: str
    headers: dict[str, str]
    body: bytes | None
    hop: Callable[[str], None]


#: une image qu'un écran nomme (ADR 0322) : sa taille au plus, combien de temps on la garde sur le disque, combien par
#: app, et les sortes qu'on sert, reconnues à leurs premiers octets (jamais au type que dit le serveur, ni un SVG)
IMAGE_MAX = 2_000_000
IMAGE_KEPT_S = 86_400
IMAGES_PER_APP = 200
IMAGE_TIMEOUT_S = 10.0
#: les images vont chercher le dehors sur leurs propres fils, jamais sur ceux du serveur (les écrans, les battements,
#: les outils de Mika, le direct) : un serveur lent n'en prend que ceux-là ; un échec se retient un moment, une
#: relecture ne le refait pas
IMAGE_WORKERS = 4
IMAGE_RETRY_S = 300.0


def image_kind(head: bytes) -> str:
    """La sorte d'une image, d'après ses premiers octets ; vide : pas une image qu'on sert."""
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return ""


#: le code d'une version, sur le disque
SOURCES = ("manifest.yaml", "main.py")
#: ce qu'une écriture attend au plus l'appel en cours (s) : au-delà du plus long délai qu'une app déclare (120 s)
SETTLE_S = 130.0
#: les problèmes d'une app vus hors de ses appels qu'on garde, au plus (ADR 0161)
PROBLEMS_KEPT = 5
#: les signaux qu'un appel peut émettre au plus (ils vont dans la file de l'app, ADR 0105)
SIGNALS_PER_CALL = 20
#: les requêtes d'un même appel au plus : de quoi parcourir des pages, pas marteler un site par une boucle ratée
HTTP_PER_CALL = 200
#: les références au coffre qu'un appel peut demander au plus, et ce qu'on attend du coffre au plus (s)
REFS_PER_CALL = 50
VAULT_TIMEOUT_S = 10.0
#: une valeur partie reste masquée dans ce qui revient à l'app tant (s) — d'un appel à l'autre aussi : une page lue
#: avec la session ouverte la veille ne la lui rend pas ; et au plus tant de formes par app, en mémoire seulement
MASK_KEEP_S = 86_400.0
MASKS_PER_APP = 400


def _said(exc: BaseException) -> str:
    """Ce qu'une erreur de base dit, sans la requête que SQLAlchemy y ajoute."""
    text = str(getattr(exc, "orig", None) or exc).strip()
    return text.splitlines()[0][:300] if text else type(exc).__name__


def _numbers(kept: Iterable[int]) -> str:
    """Des numéros de version, du plus récent, les dix premiers."""
    return ", ".join(str(n) for n in sorted(kept, reverse=True)[:10]) or "—"


def fingerprint_of(manifest: str, code: str) -> str:
    """L'empreinte d'une version : son manifeste et son code, rien d'autre."""
    return hashlib.sha256(manifest.encode() + b"\x00" + code.encode()).hexdigest()[:16]


#: les résultats d'appels gardés le temps d'être journalisés, au plus
KEPT_MAX = 200


class ForgeHost:
    def __init__(self, root: Path, *, limits: Limits = Limits(), bwrap: str | None = None,
                 http_get: Callable[[str], str] | None = None, public: Callable[[str], bool] | None = None,
                 http: Callable[[str, str, dict[str, str], bytes | None], Mapping[str, Any]] | None = None,
                 config: Callable[[str], Mapping[str, Any]] | None = None,
                 which: Callable[[str], str | None] = shutil.which, bases: ForgeBases | None = None) -> None:
        self.root = cage.private_root(Path(root))  # ``forge/`` : ses apps et leurs bases SQLite, à elle seule
        self.limits = limits
        self.bwrap = bwrap if bwrap is not None else which("bwrap")
        self.python = which("python3") or "/usr/bin/python3"
        self.prlimit = which("prlimit")
        self._http_get = http_get
        #: un faux réseau entier (les essais) : (méthode, adresse, en-têtes, corps) → {status, headers, body, url}
        self._net = http
        self._public = public
        self._config = config
        self._workers: dict[str, _Worker] = {}
        self._locks: dict[str, threading.Lock] = {}
        #: leurs bases (sur le serveur de Mika, ou des fichiers sous ``root/_bases``) et leur journal
        self.bases = bases or ForgeBases(self.root)
        #: ``info`` relu seulement quand ses fichiers changent (la console le demande à chaque page)
        self._infos: dict[str, tuple[tuple[Any, ...], AppInfo | None]] = {}
        #: les vues rendues : clé → (instant, résultat)
        self._cache: dict[tuple[Any, ...], tuple[float, CallResult]] = {}
        self._cachelock = threading.Lock()
        #: combien de fois le cache de chaque app a été vidé : un rendu commencé avant un vidage ne s'y range pas (il
        #: montrerait ce qu'une écriture faite pendant lui vient de changer)
        self._generation: dict[str, int] = {}
        self._image_pool = ThreadPoolExecutor(max_workers=IMAGE_WORKERS, thread_name_prefix="forge-image")
        #: (app, adresse) → (quand, pourquoi) : une image refusée il y a peu l'est encore, sans rien joindre
        self._image_failed: dict[tuple[str, str], tuple[float, str]] = {}
        #: ses problèmes vus hors de ses appels (une vue invalide dans la console), jusqu'à sa version suivante
        self._problems: dict[str, list[str]] = {}
        #: qui veut savoir que l'offre a changé (une app écrite ou effacée : ses outils aussi, ADR 0104)
        self._listeners: list[Callable[[], Any]] = []
        #: qui veut savoir qu'une app a écrit dans sa base (ses écrans ont pu changer, ADR 0322)
        self._writers: list[Callable[[str], Any]] = []
        #: son fuseau (« Europe/Paris »), relu au lancement de chaque processus d'app : l'horloge d'une app est la
        #: sienne, comme ses rythmes (un bac à sable en UTC lui faisait croire ses relevés décalés, sonde du
        #: 2026-10-13) ; ``None`` : UTC
        self.zone: Callable[[], str] | None = None
        #: ce qu'ont rendu des appels faits après accord, le temps d'être journalisés comme contenus (bornés)
        self._kept: dict[str, CallResult] = {}
        #: le coffre, vu de ses apps (ADR 0329) : posé par le domaine une fois le noyau là ; ``None`` : pas de coffre
        self.vault: AppVault | None = None
        #: par app, les formes des valeurs parties et jusqu'à quand les masquer (``time.monotonic``), en mémoire
        self._masks: dict[str, dict[str, float]] = {}
        self._maskslock = threading.Lock()

    def on_change(self, fn: Callable[[], Any]) -> None:
        self._listeners.append(fn)

    def on_write(self, fn: Callable[[str], Any]) -> None:
        self._writers.append(fn)

    def _wrote(self, app: str) -> None:
        """Une app a écrit dans sa base : qui s'est abonné l'apprend (le direct, ADR 0322)."""
        for fn in self._writers:
            try:
                fn(app)
            except Exception:  # noqa: BLE001 — un auditeur en panne ne fait pas échouer l'appel
                log.exception("forge : un auditeur des écritures a échoué")

    def keep(self, request: str, result: CallResult) -> None:
        self._kept[request] = result
        while len(self._kept) > KEPT_MAX:
            self._kept.pop(next(iter(self._kept)))

    def take(self, request: str) -> CallResult | None:
        return self._kept.pop(request, None)

    def _zone(self) -> str:
        """Son fuseau, s'il se lit (un nom de la base IANA) ; vide sinon."""
        try:
            zone = str(self.zone()) if self.zone is not None else ""
        except Exception:  # noqa: BLE001 — un fuseau illisible : l'app tourne en UTC, jamais une panne
            return ""
        return zone if re.fullmatch(r"[A-Za-z_]+(?:/[A-Za-z0-9_+-]+)*", zone) else ""

    def _changed(self) -> None:
        for fn in self._listeners:
            try:
                fn()
            except Exception:  # noqa: BLE001 — un auditeur en panne ne fait pas échouer l'écriture
                log.exception("forge : un auditeur de l'offre a échoué")

    # ── les apps ──
    def _dir(self, app: str) -> Path:
        if not NAME.match(app):
            raise ForgeRefused("un nom d'app : des minuscules, chiffres et _, commençant par une lettre (2 à 31)")
        return self.root / app

    def _version(self, app: str) -> int:
        try:
            return int(json.loads((self._dir(app) / "version.json").read_text())["version"])
        except (OSError, ValueError, KeyError):
            return 0

    def apps(self) -> list[AppInfo]:
        out = []
        for d in sorted(self.root.iterdir()):
            if d.is_dir() and NAME.match(d.name) and (d / "main.py").exists():
                info = self.info(d.name)
                if info is not None:
                    out.append(info)
        return out

    def _stamp(self, d: Path) -> tuple[Any, ...]:
        out: list[Any] = []
        for name in ("manifest.yaml", "main.py", "version.json"):
            try:
                st = (d / name).stat()
                out.append((st.st_mtime_ns, st.st_size))
            except OSError:
                out.append(None)
        return tuple(out)

    def info(self, app: str) -> AppInfo | None:
        try:
            d = self._dir(app)
        except ForgeRefused:
            return None
        stamp = self._stamp(d)
        cached = self._infos.get(app)
        if cached is not None and cached[0] == stamp:
            return cached[1]
        info = self._read_info(app, d) if stamp[1] is not None else None
        self._infos[app] = (stamp, info)
        return info

    def _read_info(self, app: str, d: Path) -> AppInfo | None:
        try:
            text = (d / "manifest.yaml").read_text(encoding="utf-8") if (d / "manifest.yaml").exists() else ""
            code = (d / "main.py").read_text(encoding="utf-8")
        except OSError:
            return None
        manifest, problems = read_manifest(text)
        _, functions = signatures(code)
        title = manifest.get("title") or app
        views, tools, callable_ = surface(manifest, functions, title)
        iface = screens_of(manifest, functions)
        config = manifest.get("config_fields", [])
        return AppInfo(
            name=app, title=title, description=manifest.get("description", ""),
            version=self._version(app), schedule=manifest.get("schedule", "manual"),
            context=bool(manifest.get("context")) and "context" in functions,
            tools=tuple(AppTool(t["name"], t["description"], arg_specs(t.get("args") or ()),
                                float(t.get("timeout") or 0.0), reads=bool(t.get("lit")))
                        for t in manifest.get("tools", []) if t["name"] in tools),
            services=tuple(AppService(s["name"], s["schedule"], s["description"], float(s.get("timeout") or 0.0))
                           for s in manifest.get("services", []) if f"service_{s['name']}" in functions),
            timeout=float(manifest.get("timeout") or 0.0),
            signals=SignalRules(**manifest.get("signals") or {}),
            handlers=tuple(sorted(functions)), error="; ".join(problems),
            events=tuple(manifest.get("events", [])) if "on_event" in functions else (),
            config=tuple(manifest.get("config", {}).items()),
            views=view_specs(views), config_fields=config_form(config),
            ui=ui_dump(views, config, tools, callable_, iface), callable=tuple(callable_),
            fingerprint=fingerprint_of(text, code), domains=tuple(manifest.get("allowed_domains", [])),
            interface=interface_spec(iface))

    def source(self, app: str) -> tuple[str, str] | None:
        d = self._dir(app)
        if not (d / "main.py").exists():
            return None
        manifest = (d / "manifest.yaml").read_text(encoding="utf-8") if (d / "manifest.yaml").exists() else ""
        return manifest, (d / "main.py").read_text(encoding="utf-8")

    @staticmethod
    def _check(manifest: str, code: str) -> None:
        data, problems = read_manifest(manifest)
        code_problems, functions = signatures(code)
        problems += code_problems
        if not code_problems:
            problems += coherence(data, functions)
        if problems:
            raise ForgeRefused(SEMICOLON.join(problems))

    def _stage_dir(self, app: str, fingerprint: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{16}", fingerprint or ""):
            raise ForgeRefused("version mise de côté inconnue")
        return self.root / "_attente" / app / fingerprint

    async def stage(self, app: str, manifest: str, code: str) -> str:
        self._dir(app)
        self._check(manifest, code)
        fingerprint = fingerprint_of(manifest, code)
        d = self._stage_dir(app, fingerprint)
        d.mkdir(parents=True, exist_ok=True)
        (d / "manifest.yaml").write_text(manifest, encoding="utf-8")
        (d / "main.py").write_text(code, encoding="utf-8")
        return fingerprint

    def discard(self, app: str, fingerprint: str) -> None:
        """Oublier une version mise de côté (refusée par un opérateur, ADR 0104)."""
        shutil.rmtree(self._stage_dir(app, fingerprint), ignore_errors=True)

    def staged(self, app: str, fingerprint: str) -> StagedVersion | None:
        try:
            d = self._stage_dir(app, fingerprint)
            manifest, code = (d / "manifest.yaml").read_text(encoding="utf-8"), (d / "main.py").read_text(encoding="utf-8")
        except (OSError, ForgeRefused):
            return None
        if fingerprint_of(manifest, code) != fingerprint:
            return None
        data, _ = read_manifest(manifest)
        return StagedVersion(manifest, code, tuple(data.get("allowed_domains", [])))

    async def install(self, app: str, fingerprint: str) -> int:
        got = self.staged(app, fingerprint)
        if got is None:
            raise ForgeRefused("cette version mise de côté n'existe plus")
        version, _ = await self.write(app, got.manifest, got.code)
        shutil.rmtree(self._stage_dir(app, fingerprint), ignore_errors=True)
        return version

    async def write(self, app: str, manifest: str, code: str, *, origin: int = 0) -> tuple[int, list[str]]:
        """Installer cette version, après l'appel en cours s'il y en a un. ``origin`` : la version d'où vient ce code
        (un retour en arrière)."""
        d = self._dir(app)
        self._check(manifest, code)
        if not (d / "main.py").exists():  # une app neuve : sa base naît avec elle
            try:
                await asyncio.get_running_loop().run_in_executor(None, self.bases.ensure, app)
            except (SqlRefused, SQLAlchemyError) as exc:
                raise ForgeRefused(f"sa base ne se crée pas : {_said(exc)}") from None
        version = await self._settled(app, functools.partial(self._replace, app, d, manifest, code, origin))
        self._forget(app)
        self._problems.pop(app, None)  # ce qui n'allait pas venait de la version d'avant
        # une borne dans son journal : ce qui précède vient d'une version d'avant (sonde du 2026-10-13 — une erreur
        # d'une ancienne version, relue dans le journal, passait pour une erreur de l'actuelle)
        self._log(app, f"── version {version} ──")
        self._changed()
        return version, []

    async def rollback(self, app: str, version: int = 0) -> int:
        """Remet le code d'avant celui en vigueur, comme une version de plus. Revenir encore remonte plus loin : la
        version née d'un retour sait d'où vient son code (``from``), et on repart de là (ADR 0398)."""
        d = self._dir(app)
        kept = {int(p.name): p for p in (d / "_versions").glob("*") if p.name.isdigit()}
        if version and version not in kept:
            raise ForgeRefused(f"cette version n'est pas gardée (celles qui le sont : {_numbers(kept)})")
        current = self.source(app)
        before = sorted((n for n in kept if n < self._origin(d, self._version(app))), reverse=True)
        for number in (version,) if version else before:
            source = self._archived(kept[number])
            if source is not None and source != current:
                new, _ = await self.write(app, *source, origin=self._origin(kept[number], number))
                return new
        raise ForgeRefused("aucune version précédente")

    @staticmethod
    def _archived(folder: Path) -> tuple[str, str] | None:
        """Le manifeste et le code d'une version archivée (``None`` : incomplète)."""
        try:
            return tuple((folder / name).read_text(encoding="utf-8") for name in SOURCES)  # type: ignore[return-value]
        except OSError:
            return None

    @staticmethod
    def _origin(folder: Path, version: int) -> int:
        """La version dont vient ce code : elle-même, ou celle où un retour l'a pris."""
        try:
            return int(json.loads((folder / "version.json").read_text()).get("from") or version)
        except (OSError, ValueError, AttributeError):
            return version

    def _replace(self, app: str, d: Path, manifest: str, code: str, origin: int) -> int:
        """Archiver la version en vigueur et poser la suivante ; son processus repartira du disque."""
        version = self._version(app) + 1
        if (d / "main.py").exists():
            archive = d / "_versions" / str(version - 1)
            archive.mkdir(parents=True, exist_ok=True)
            for name in (*SOURCES, "version.json"):
                if (d / name).exists():
                    shutil.copy2(d / name, archive / name)
        d.mkdir(parents=True, exist_ok=True)
        (d / "manifest.yaml").write_text(manifest, encoding="utf-8")
        (d / "main.py").write_text(code, encoding="utf-8")
        (d / "version.json").write_text(json.dumps({"version": version, **({"from": origin} if origin else {})}))
        self._stop(app)
        return version

    async def _settled(self, app: str, change: Callable[[], Any]) -> Any:
        """Changer une app une fois l'appel en cours fini (ADR 0398) : changée pendant, elle le tuait, et c'était un
        échec de plus à son compte. Un appel est borné, l'attente aussi."""
        def held() -> Any:
            lock = self._lock(app)
            if not lock.acquire(timeout=SETTLE_S):
                raise ForgeRefused("l'app est occupée par un autre appel : réessaie plus tard")
            try:
                return change()
            finally:
                lock.release()

        return await asyncio.get_running_loop().run_in_executor(None, held)

    async def erase(self, app: str) -> str:
        d = self._dir(app)
        if not d.exists():
            raise ForgeRefused("cette app n'existe pas")
        trash = self.root / "_corbeille"
        trash.mkdir(exist_ok=True)

        def bin_it() -> Path:
            self._stop(app)
            target = trash / f"{app}-{self._version(app)}-{int(time.time())}"
            shutil.move(str(d), str(target))
            return target

        target = await self._settled(app, bin_it)
        self._forget(app)
        try:  # sa base : exportée à côté de son code, puis supprimée (recréée, l'app repartira de rien)
            await asyncio.get_running_loop().run_in_executor(None, self.bases.drop, app, target)
        except (SqlRefused, SQLAlchemyError, OSError) as exc:
            log.warning("forge : la base de « %s » n'a pas pu être supprimée : %s", app, _said(exc))
        shutil.rmtree(self._images(app), ignore_errors=True)  # ce qu'on gardait de ses écrans
        with self._maskslock:
            self._masks.pop(app, None)
        if self.vault is not None:
            try:  # elle ne figure plus sur aucune entrée du coffre
                await self.vault.forget(app)
            except Exception:  # noqa: BLE001 — un coffre en panne ne retient pas l'effacement
                log.exception("forge : les liens de « %s » au coffre ne sont pas retirés", app)
        self._changed()
        return str(target)

    # ── les images de ses écrans (ADR 0322) ──
    def _images(self, app: str) -> Path:
        return self.root / "_images" / app

    async def image(self, app: str, url: str) -> tuple[bytes, str]:
        """Une image qu'un écran de l'app nomme : allée chercher par le chemin de ses requêtes (Internet seulement,
        vérifié à chaque saut, ADR 0228), ``IMAGE_MAX`` au plus, sa sorte reconnue à ses premiers octets, gardée un
        jour. Rend (octets, sorte) ; ``ForgeRefused`` dit pourquoi pas (et rien n'est gardé)."""
        self._dir(app)
        failed = self._image_failed.get((app, url))
        if failed is not None and time.monotonic() - failed[0] < IMAGE_RETRY_S:
            raise ForgeRefused(failed[1])
        try:
            return await asyncio.get_running_loop().run_in_executor(self._image_pool, self._image_sync, app, url)
        except ForgeRefused as exc:
            if len(self._image_failed) >= IMAGES_PER_APP * 4:
                self._image_failed.clear()
            self._image_failed[(app, url)] = (time.monotonic(), str(exc))
            raise

    def _image_sync(self, app: str, url: str) -> tuple[bytes, str]:
        folder = self._images(app)
        key = hashlib.sha256(url.encode()).hexdigest()[:40]
        kept = folder / key
        if kept.exists() and time.time() - kept.stat().st_mtime < IMAGE_KEPT_S:
            data = kept.read_bytes()
            kind = image_kind(data[:16])
            if kind:
                return data, kind
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if parts.scheme not in ("http", "https") or not host:
            raise ForgeRefused("une adresse http(s) complète")
        try:
            if self._net is not None:  # un faux réseau entier (les essais)
                got = dict(self._net("GET", url, {"Accept": "image/*"}, None))
            else:
                if not (self._public or public_host)(host):
                    raise ForgeRefused(f"« {host} » est une adresse privée : refusée")
                got = real_http("GET", url, headers={"Accept": "image/*"}, timeout_s=IMAGE_TIMEOUT_S,
                                max_bytes=IMAGE_MAX + 1)
        except ForgeRefused:
            raise
        except (ValueError, RuntimeError, OSError, httpx.HTTPError) as exc:
            raise ForgeRefused(f"l'image n'a pas pu être lue : {str(exc)[:120]}") from None
        raw = got.get("body", b"")
        data = raw.encode() if isinstance(raw, str) else bytes(raw)
        if int(got.get("status", 200)) >= 400:
            raise ForgeRefused(f"l'image n'a pas pu être lue : HTTP {got.get('status')}")
        if got.get("truncated") or len(data) > IMAGE_MAX:
            raise ForgeRefused(f"image de plus de {IMAGE_MAX // 1_000_000} Mo")
        kind = image_kind(data[:16])
        if not kind:
            raise ForgeRefused("ce n'est pas une image PNG, JPEG, WebP ou GIF")
        folder.mkdir(parents=True, exist_ok=True)
        kept.write_bytes(data)
        older = sorted(folder.iterdir(), key=lambda f: f.stat().st_mtime)
        for f in older[:max(0, len(older) - IMAGES_PER_APP)]:
            f.unlink(missing_ok=True)
        return data, kind

    async def reset_storage(self, app: str) -> int:
        """Vide sa base (ses tables, ses vues, son stockage clé/valeur) ; rend combien de lignes il y avait."""
        self._dir(app)
        try:
            n = await self._settled(app, functools.partial(self.bases.reset, app))
        except (SqlRefused, SQLAlchemyError) as exc:
            raise ForgeRefused(_said(exc)) from None
        self._drop_cache(app)
        self._wrote(app)
        return n

    # ── sa base, pour Mika et la console ──
    async def _on_base(self, app: str, fn: Callable[..., Any], *args: Any) -> Any:
        if not (self._dir(app) / "main.py").exists():
            raise ForgeRefused("cette app n'existe pas")
        try:
            return await asyncio.get_running_loop().run_in_executor(None, functools.partial(fn, app, *args))
        except (SqlRefused, SQLAlchemyError) as exc:
            raise ForgeRefused(_said(exc)) from None

    async def db_schema(self, app: str) -> dict[str, Any]:
        return await self._on_base(app, self.bases.schema)

    async def db_query(self, app: str, sql: str, params: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
        return await self._on_base(app, self.bases.query, sql, dict(params or {}), time.monotonic() + DB_TIMEOUT_S)

    async def db_execute(self, app: str, sql: str, params: Mapping[str, Any] | None = None) -> dict[str, Any]:
        out = await self._on_base(app, self.bases.execute, sql, dict(params or {}), time.monotonic() + DB_TIMEOUT_S)
        self._drop_cache(app)  # ce qu'elle montre a pu changer
        self._wrote(app)
        return out

    async def reload(self, app: str) -> None:
        """Arrête son processus chaud (après l'appel en cours) : l'appel suivant
        repart du disque, et rien de ce qui était gardé ne resservira."""
        self._dir(app)
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self._reload_sync, app)

    def _reload_sync(self, app: str) -> None:
        with self._lock(app):
            self._stop(app)
        self._forget(app)

    def _forget(self, app: str) -> None:
        self._infos.pop(app, None)
        self._drop_cache(app)

    def _drop_cache(self, app: str) -> None:
        with self._cachelock:
            for key in [k for k in self._cache if k[0] == app]:
                del self._cache[key]
            self._generation[app] = self._generation.get(app, 0) + 1

    def note(self, app: str, line: str) -> None:
        kept = self._problems.setdefault(app, [])
        if line[:300] not in kept:  # une vue qui casse à chaque rendu ne s'écrit qu'une fois par version
            self._log(app, line[:500])
            kept.append(line[:300])
            del kept[:-PROBLEMS_KEPT]

    def problems(self, app: str) -> list[str]:
        return list(self._problems.get(app, ()))

    def logs(self, app: str, n: int = 20) -> list[str]:
        try:
            return self.bases.logs(app, n)
        except SQLAlchemyError as exc:
            log.warning("forge : journal illisible : %s", _said(exc))
            return []

    # ── l'exécution ──
    async def call(self, app: str, method: str, args: dict[str, Any] | None = None, *,
                   timeout_s: float = 5.0, max_result: int = MAX_RESULT, cache_s: float = 0.0,
                   secrets: bool = True, user: Mapping[str, str] | None = None,
                   person: str | None = None) -> CallResult:
        """``user`` : qui regarde un écran (``api.user``, ADR 0322) ; ``person`` : pour qui l'app tourne, ce que le
        coffre juge (ADR 0329) — par défaut la personne de ``user``, sinon personne (elle travaille seule)."""
        loop = asyncio.get_running_loop()
        who = {"key": str(user.get("key") or ""), "name": str(user.get("name") or "")} if user else None
        behalf = person if person is not None else (who["key"] if who else "")
        return await loop.run_in_executor(None, self._call_sync, app, method, dict(args or {}), timeout_s,
                                          max_result, cache_s, secrets, who, loop, behalf)

    def _lock(self, app: str) -> threading.Lock:
        return self._locks.setdefault(app, threading.Lock())

    def _limits(self) -> None:  # dans le processus fils, avant bubblewrap
        lim = self.limits
        resource.setrlimit(resource.RLIMIT_AS, (lim.memory_bytes, lim.memory_bytes))
        resource.setrlimit(resource.RLIMIT_CPU, (lim.cpu_seconds, lim.cpu_seconds))
        resource.setrlimit(resource.RLIMIT_FSIZE, (lim.file_bytes, lim.file_bytes))
        resource.setrlimit(resource.RLIMIT_NOFILE, (lim.files, lim.files))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    def _command(self, app: str) -> list[str]:
        assert self.bwrap
        args = [*cage.head(self.bwrap, ""), *cage.system("", files=(), tmp_bytes=self.limits.tmp_bytes),
                "--ro-bind", str(self._dir(app).resolve()), "/app",
                "--ro-bind", str(WORKER.resolve()), "/runner/worker.py", "--chdir", "/tmp", "--",
                *cage.few(self.prlimit, self.limits.processes)]
        return [*args, self.python, "-I", "-S", "/runner/worker.py"]

    def _start(self, app: str, info: AppInfo, call: _Call) -> _Worker | str:
        env = {"PATH": "/usr/bin:/bin", "HOME": "/tmp", "LANG": "C.UTF-8", "PYTHONIOENCODING": "utf-8",
               "PYTHONDONTWRITEBYTECODE": "1"}
        zone = self._zone()
        if zone:
            env["TZ"] = zone
        proc = subprocess.Popen(self._command(app), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, env=env, start_new_session=True,
                                preexec_fn=self._limits)  # noqa: PLW1509 — les limites du processus fils
        worker = _Worker(proc, info.version)
        deadline = call.deadline = time.monotonic() + self.limits.load_timeout_s
        hello = self._read(worker, deadline)
        # un ``print`` ou un ``api.*`` au niveau du module demande un service avant de se dire chargé
        while isinstance(hello, dict) and "host" in hello:
            reply = self._serve(app, info, str(hello.get("host")), hello.get("params") or {}, call)
            if not self._send(worker, reply):
                hello = "le processus de l'app ne répond plus"
                break
            hello = self._read(worker, deadline)
        if not isinstance(hello, dict) or not hello.get("loaded"):
            self._kill(worker)
            reason = hello.get("error") if isinstance(hello, dict) else hello
            return f"l'app ne se charge pas : {reason or 'délai dépassé au chargement'}"
        return worker

    def _kill(self, w: _Worker) -> None:
        try:
            os.killpg(w.proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            w.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        for stream in (w.proc.stdin, w.proc.stdout):
            try:
                if stream is not None:
                    stream.close()
            except OSError:
                pass

    def _stop(self, app: str) -> None:
        w = self._workers.pop(app, None)
        if w is not None:
            self._kill(w)

    def shutdown(self) -> None:
        for app in list(self._workers):
            self._stop(app)
        self.bases.close()

    def _read(self, w: _Worker, deadline: float) -> dict[str, Any] | str | None:
        """Une ligne JSON avant l'échéance ; ``None`` au délai, un texte si le processus meurt."""
        assert w.proc.stdout is not None
        fd = w.proc.stdout.fileno()
        while b"\n" not in w.buffer:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            ready, _, _ = select.select([fd], [], [], remaining)
            if not ready:
                return None
            chunk = os.read(fd, 65536)
            if not chunk:
                return "le processus de l'app est mort (mémoire, CPU, ou sortie)"
            w.buffer += chunk
            if len(w.buffer) > MAX_LINE:
                return "réponse trop longue"
        line, w.buffer = w.buffer.split(b"\n", 1)
        try:
            msg = json.loads(line)
        except (ValueError, RecursionError):  # une ligne trop profonde ne fait pas tomber l'hôte
            return "réponse illisible"
        return msg if isinstance(msg, dict) else "réponse illisible"

    def _send(self, w: _Worker, obj: Any) -> bool:
        try:
            assert w.proc.stdin is not None
            w.proc.stdin.write((json.dumps(obj, ensure_ascii=False, default=str) + "\n").encode())
            w.proc.stdin.flush()
            return True
        except (BrokenPipeError, OSError):
            return False

    def _call_sync(self, app: str, method: str, args: dict[str, Any], timeout_s: float,
                   max_result: int = MAX_RESULT, cache_s: float = 0.0, secrets: bool = True,
                   user: Mapping[str, str] | None = None,
                   loop: asyncio.AbstractEventLoop | None = None, person: str = "") -> CallResult:
        started = time.monotonic()
        call = _Call(secrets=secrets, loop=loop, person=person)
        call.masks = self._hidden_masks(app, call)

        def done(ok: bool, value: Any = None, error: str = "", killed: bool = False, busy: bool = False) -> CallResult:
            if call.failed:  # une ligne par appel, pas une par requête : le journal ne se noie pas (ADR 0161)
                self._log(app, f"{method}{COLON}" + either(
                    f"{len(call.failed)} requête(s) sur {call.requests} sans réponse",
                    f"{len(call.failed)} of {call.requests} requests got no reply") + f" — {call.failed[-1]}")
            # une fois l'appel fini, une fois par appel : ses écrans ont pu changer — sauf ce qu'écrit un écran (créer
            # ses tables) : annoncé, il relirait l'écran ouvert, qui réécrirait, sans fin (ADR 0322)
            if call.wrote:
                self._drop_cache(app)  # après l'écriture : un rendu gardé pendant elle serait d'avant
                if not method.startswith("screen_"):
                    self._wrote(app)
            hide = call.masks  # rien de ce qui revient ne porte une valeur du coffre (ADR 0329)
            return CallResult(ok, scrubbed(value, hide), masked(localized(error), hide)[:1000], killed,
                              int((time.monotonic() - started) * 1000), tuple(scrubbed(call.logs[-50:], hide)),
                              tuple(call.signals), tuple(call.emits), busy=busy, requests=call.requests,
                              failed=tuple(scrubbed(call.failed[-20:], hide)), outside=not ok and call.outside)

        if not self.bwrap:
            return done(False, error="bubblewrap est absent : aucune app ne tourne sans isolation")
        info = self.info(app)
        if info is None:
            return done(False, error="cette app n'existe pas")
        if info.error:
            return done(False, error=f"manifeste : {info.error}")
        if method not in info.callable:
            known = ", ".join(info.callable) or "aucune"
            return done(False, error=f"« {method[:60]} » n'est pas une fonction déclarée de cette app "
                                     f"(appelables : {known})")
        key = self._cache_key(app, info, method, args, secrets, user) if cache_s > 0 else None
        if key is not None:
            with self._cachelock:
                hit = self._cache.get(key)
            if hit is not None and time.monotonic() - hit[0] <= cache_s:
                return hit[1]
        if not method.startswith(("view", "screen_")):
            self._drop_cache(app)  # ce qu'elle fait peut changer ce qu'elle montre
        with self._cachelock:
            generation = self._generation.get(app, 0)
        result = self._run(app, info, method, args, timeout_s, max_result, call, done, user)
        if key is not None and result.ok:
            with self._cachelock:
                if self._generation.get(app, 0) != generation:
                    return result  # le cache a été vidé pendant ce rendu : il est peut-être d'avant
                if len(self._cache) >= CACHE_MAX:
                    del self._cache[min(self._cache, key=lambda k: self._cache[k][0])]
                self._cache[key] = (time.monotonic(), result)
        return result

    def _cache_key(self, app: str, info: AppInfo, method: str, args: Mapping[str, Any],
                   secrets: bool = True, user: Mapping[str, str] | None = None) -> tuple[Any, ...] | None:
        """La clé d'un rendu gardé : l'app, sa version, la fonction, ses paramètres, ses réglages — et la personne qui
        regarde (ADR 0322 : l'écran d'Adrien n'est pas celui de Léa)."""
        try:
            config = json.dumps(dict(self._config(app) if self._config else {}), sort_keys=True, default=str)
            return (app, info.version, info.fingerprint, method, json.dumps(args, sort_keys=True, default=str),
                    config, secrets, json.dumps(dict(user or {}), sort_keys=True))
        except (TypeError, ValueError):
            return None

    def _run(self, app: str, info: AppInfo, method: str, args: dict[str, Any], timeout_s: float, max_result: int,
             call: _Call, done: Callable[..., CallResult], user: Mapping[str, str] | None = None) -> CallResult:
        lock = self._lock(app)
        if not lock.acquire(timeout=max(0.0, timeout_s)):  # jamais une attente sans fin derrière un autre appel
            return done(False, error="l'app est occupée par un autre appel : réessaie plus tard", busy=True)
        try:
            now = self.info(app)
            if now is None or now.fingerprint != info.fingerprint:  # réécrite ou effacée pendant l'attente
                return done(False, error="l'app vient de changer : réessaie", busy=True)
            return self._run_locked(app, info, method, args, timeout_s, max_result, call, done, user)
        finally:
            lock.release()

    def _run_locked(self, app: str, info: AppInfo, method: str, args: dict[str, Any], timeout_s: float,
                    max_result: int, call: _Call, done: Callable[..., CallResult],
                    user: Mapping[str, str] | None = None) -> CallResult:
        w = self._workers.get(app)
        if w is None or w.version != info.version or w.proc.poll() is not None:
            if w is not None:
                self._stop(app)
            got = self._start(app, info, call)
            if isinstance(got, str):
                self._log(app, got)
                return done(False, error=got, killed=True)
            w = self._workers[app] = got
        deadline = call.deadline = time.monotonic() + timeout_s
        if not self._send(w, {"call": method, "args": args, "user": dict(user) if user else None}):
            self._stop(app)
            return done(False, error="le processus de l'app ne répond plus", killed=True)
        while True:
            msg = self._read(w, deadline)
            if msg is None or isinstance(msg, str):
                self._stop(app)
                reason = msg or either(f"délai de {timeout_s:g} s dépassé : tuée",
                                       f"timed out after {timeout_s:g} s: killed")
                self._log(app, f"{method}{COLON}{reason}")
                return done(False, error=reason, killed=True)
            if "host" in msg:
                reply = self._serve(app, info, str(msg.get("host")), msg.get("params") or {}, call)
                if not self._send(w, reply):
                    self._stop(app)
                    return done(False, error="le processus de l'app ne répond plus", killed=True)
                continue
            if "error" in msg:
                self._log(app, f"{method}{COLON}{msg['error']}")
                return done(False, error=str(msg["error"]))
            value = msg.get("result")
            size = len(json.dumps(value, ensure_ascii=False, default=str))
            if size > max_result:
                self._log(app, f"{method}{COLON}" + either(f"résultat trop gros ({size // 1000} Ko)",
                                                           f"result too big ({size // 1000} kB)"))
                return done(False, error=either(
                    f"résultat trop gros ({size // 1000} Ko ; au plus {max_result // 1000} Ko)",
                    f"result too big ({size // 1000} kB; at most {max_result // 1000} kB)"))
            return done(True, value)

    # ── les services de l'hôte ──
    def _failed(self, app: str, call: _Call, line: str) -> None:
        """Une requête de l'app qui a échoué : comptée pour l'appel — l'essai la montre, et son journal en garde une
        ligne à la fin de l'appel : une app qui rattrape tout ne se met jamais en panne, mais ce qui n'a pas répondu
        se voit (ADR 0161)."""
        call.failed.append(line)

    def _log(self, app: str, line: str) -> None:
        try:  # un journal qui ne s'écrit pas ne fait jamais échouer un appel
            self.bases.log(app, line, MAX_LOGS)
        except SQLAlchemyError as exc:
            log.warning("forge : journal de « %s » non écrit : %s", app, _said(exc))

    def _serve(self, app: str, info: AppInfo, name: str, p: Mapping[str, Any], call: _Call) -> dict[str, Any]:
        try:
            return {"result": self._service(app, name, p, call)}
        except (ValueError, RuntimeError, OSError, httpx.HTTPError) as exc:
            return {"error": localized(str(exc))[:300]}
        except SQLAlchemyError as exc:
            return {"error": localized(_said(exc))}

    def _service(self, app: str, name: str, p: Mapping[str, Any], call: _Call) -> Any:
        if name == "log":
            line = str(p.get("message") or "")[:1000]
            call.logs.append(line)
            self._log(app, line)
            return None
        if name == "kv_get":
            return self.bases.kv_get(app, str(p.get("key")), p.get("default"))
        if name == "kv_set":
            got = self.bases.kv_set(app, str(p.get("key")), p.get("value"))
            call.wrote = True
            return got
        if name == "kv_delete":
            got = self.bases.kv_delete(app, str(p.get("key")))
            call.wrote = True
            return got
        if name == "kv_keys":
            return self.bases.kv_keys(app, str(p.get("prefix") or ""))
        if name == "sql_query":
            return self.bases.query(app, str(p.get("sql") or ""), p.get("params"), call.deadline)
        if name == "sql_execute":
            got = self.bases.execute(app, str(p.get("sql") or ""), p.get("params"), call.deadline)
            call.wrote = True
            return got
        if name == "config":
            info = self.info(app)
            defaults = {**dict(info.config), **{f.path: f.default for f in info.config_fields
                                                if f.default is not None}} if info is not None else {}
            values = {**defaults, **dict((self._config(app) if self._config else {}) or {})}
            key = str(p.get("key"))
            secret = info is not None and any(f.path == key and f.kind == "secret" for f in info.config_fields)
            if secret and not call.secrets:  # une version qu'aucun opérateur n'a validée ne lit pas les secrets
                return p.get("default")
            return values.get(key, p.get("default"))
        if name == "emit":
            if len(call.emits) >= 5:
                raise ValueError("trop d'émissions pour un appel (5)")
            data = json.dumps(p.get("data"), ensure_ascii=False, default=str)
            if len(data) > 4000:
                raise ValueError("données trop grosses (4 Ko)")
            call.emits.append((re.sub(r"[^a-z0-9_]", "_", str(p.get("type") or "event").lower())[:40], data))
            return True
        if name == "signal":  # dans la file de l'app (ADR 0105) : bornée par ce qu'elle déclare, pas ici
            if len(call.signals) >= SIGNALS_PER_CALL:
                raise ValueError(f"trop de signaux pour un appel ({SIGNALS_PER_CALL})")
            text, link, lost = read_signal(str(p.get("summary") or ""), str(p.get("url") or ""))
            if lost:  # l'app ne perd rien sans le savoir (ADR 0398)
                line = f"api.signal{COLON}{lost}"
                call.logs.append(line)
                self._log(app, line)
            call.signals.append(Signaled(text, max(0.0, min(1.0, float(p.get("pertinence") or 0))),
                                         str(p.get("emotion") or "")[:20], link))
            return True
        if name == "http_get":  # la forme simple : le texte, une erreur HTTP lève une exception
            url = str(p.get("url") or "")
            got = self._http(app, "GET", url, call, headers=p.get("headers"), auth=p.get("auth"))
            if got["status"] >= 400:  # l'adresse avec le statut : « HTTP 429 » seul ne dit pas laquelle
                raise RuntimeError(f"HTTP {got['status']} sur {shown_url(url)}")
            return got["text"]
        if name == "http":  # la forme entière : toute méthode, un corps, la réponse avec son statut et ses en-têtes
            data, kind = body_of(p.get("json"), p.get("form"), p.get("body"))
            timeout = p.get("timeout")
            return self._http(app, str(p.get("method") or "GET"), str(p.get("url") or ""), call,
                              headers=p.get("headers"), body=data, kind=kind, binary=bool(p.get("binary")),
                              timeout_s=float(timeout) if isinstance(timeout, int | float) else None,
                              auth=p.get("auth"))
        if name == "vault":  # une référence au coffre, ou l'identifiant d'une entrée (ADR 0329)
            return self._vault_ref(app, str(p.get("key") or ""), str(p.get("part") or ""), call)
        raise ValueError(f"service inconnu : {name}")

    # ── le coffre (ADR 0329) ──
    def _kept_masks(self, app: str) -> tuple[str, ...]:
        """Les formes des valeurs parties pour cette app depuis ``MASK_KEEP_S`` : ce qui revient à un appel les masque
        toutes, même s'il n'a rien envoyé lui-même."""
        now = time.monotonic()
        with self._maskslock:
            kept = {f: until for f, until in self._masks.get(app, {}).items() if until > now}
            if kept:
                self._masks[app] = kept
            else:
                self._masks.pop(app, None)
        return tuple(sorted(kept, key=lambda f: (-len(f), f)))

    def _hidden_masks(self, app: str, call: _Call) -> tuple[str, ...]:
        """Ce que tout ce qui revient à cet appel masque : les formes des valeurs parties pour l'app
        (``_kept_masks``), et celles des entrées où elle figure, que le coffre rend à chaque appel (``hidden`` : une
        page relue après un redémarrage, ou le lendemain, ne lui rend pas une valeur) ; le coffre injoignable, les
        premières seulement (et le journal le dit)."""
        kept = self._kept_masks(app)
        hidden = getattr(self.vault, "hidden", None)
        if hidden is None or call.loop is None:
            return kept
        try:
            values = self._on_vault(call, lambda: hidden(app))
        except RuntimeError as exc:
            log.warning("forge : les valeurs à masquer pour « %s » ne sont pas venues : %s", app, exc)
            return kept
        return tuple(sorted({*kept, *masks_of(values)}, key=lambda f: (-len(f), f)))

    def _keep_masks(self, app: str, masks: tuple[str, ...]) -> None:
        until = time.monotonic() + MASK_KEEP_S
        with self._maskslock:
            kept = self._masks.setdefault(app, {})
            kept.update(dict.fromkeys(masks, until))
            for form in sorted(kept, key=kept.__getitem__)[:max(0, len(kept) - MASKS_PER_APP)]:
                del kept[form]

    def _on_vault(self, call: _Call, make: Callable[[], Awaitable[Any]]) -> Any:
        """Demander au coffre, sur la boucle du serveur (il lit sa vie et peut y écrire une demande d'accord), depuis le
        fil de l'appel ; jamais plus que ce qui reste à l'appel."""
        vault, loop = self.vault, call.loop
        if vault is None:
            raise RuntimeError("coffre : il n'est pas branché sur ce serveur")
        try:
            here = asyncio.get_running_loop()
        except RuntimeError:
            here = None
        if loop is None or loop.is_closed() or here is loop:
            raise RuntimeError("coffre : injoignable depuis cet appel")
        left = call.deadline - time.monotonic() if call.deadline else VAULT_TIMEOUT_S
        future = asyncio.run_coroutine_threadsafe(make(), loop)  # type: ignore[arg-type]
        try:
            return future.result(timeout=max(0.1, min(VAULT_TIMEOUT_S, left)))
        except concurrent.futures.TimeoutError:
            future.cancel()
            raise RuntimeError("coffre : pas de réponse à temps") from None
        except VaultError as exc:
            raise RuntimeError(f"coffre : {exc}") from None
        except Exception:  # noqa: BLE001 — une panne du coffre se journalise ; l'app n'en reçoit qu'un refus
            log.exception("forge : le coffre n'a pas répondu à une app")
            raise RuntimeError("coffre : en panne, rien n'est parti") from None

    def _vault_ref(self, app: str, key: str, part: str, call: _Call) -> str:
        """``api.password``, ``api.totp``, ``api.credentials`` : une référence neuve, propre à cet appel, si l'entrée
        existe pour l'app ; ``api.login`` : l'identifiant en clair."""
        key = key.strip().lower()
        if not valid_key(key):
            raise ValueError("coffre : la clé pour le code d'une entrée (des minuscules, des chiffres, - et _), "
                             "celle qu'on lit dans sa fiche")
        if not call.secrets:  # un opérateur lui a retiré sa confiance (ADR 0105) : ni ses secrets, ni le coffre
            raise RuntimeError("coffre : un opérateur a retiré sa confiance à cette app — elle ne se sert plus du "
                               "coffre")
        vault = self.vault
        if part == LOGIN_PART:
            got = self._on_vault(call, lambda: vault.login(app, key, person=call.person))  # type: ignore[union-attr]
            if got.refused or got.waiting:
                raise RuntimeError(got.refused or "coffre : en attente de l'accord du propriétaire")
            return str(got.values.get((key, LOGIN_PART), ""))
        if part not in APP_PARTS:
            raise ValueError(f"coffre : « {part[:20]} » n'est pas une partie d'une entrée")
        why = self._on_vault(call, lambda: vault.known(app, key, person=call.person))  # type: ignore[union-attr]
        if why:
            raise RuntimeError(why)
        if len(call.refs) >= REFS_PER_CALL:
            raise RuntimeError(f"coffre : {REFS_PER_CALL} références par appel au plus")
        ref = new_ref(key, part)
        call.refs[ref] = (key, part)
        return ref

    @staticmethod
    def _auth(headers: dict[str, str], auth: Any) -> tuple[str, str] | None:
        """L'authentification Basic d'une requête : une référence ``api.credentials`` (l'en-tête la porte, l'hôte la
        remplace) ou deux textes ; rend la paire qui porte encore une référence (encodée une fois remplacée)."""
        if auth is None:
            return None
        for name in [k for k in headers if k.lower() == "authorization"]:
            del headers[name]
        if isinstance(auth, str) and credentials_ref(auth):
            headers["Authorization"] = "Basic " + auth.strip()
            return None
        if isinstance(auth, list | tuple) and len(auth) == 2 and all(isinstance(x, str) for x in auth):
            user, password = str(auth[0]), str(auth[1])
            if refs_in(user, password):
                return user, password
            headers["Authorization"] = "Basic " + basic(user, password)
            return None
        raise ValueError("auth : api.credentials(clé), ou (identifiant, mot de passe)")

    def _sealed(self, app: str, method: str, url: str, host: str, headers: dict[str, str], body: bytes | None,
                pair: tuple[str, str] | None, call: _Call) -> _Sealed | None:
        """Les références d'une requête remplacées par leurs valeurs, si le coffre les donne toutes (sinon rien ne
        part : ``RuntimeError``, en mots) ; ``None`` : elle n'en porte pas."""
        refs = refs_in(url, *headers.values(), body, *(pair or ()))
        if not refs:
            return None
        if refs_in(urlsplit(url).netloc):  # le nom d'un hôte part en clair (DNS, SNI) : jamais une valeur
            raise ValueError("coffre : une référence va dans le chemin, la requête, un en-tête ou le corps — jamais "
                             "dans le nom de l'hôte")
        if urlsplit(url).scheme.lower() != "https":  # en http, la valeur passerait en clair sur le réseau
            raise ValueError("coffre : une valeur du coffre ne part qu'en https (https://…)")
        if any(r not in call.refs for r in refs):
            raise ValueError("coffre : une référence inconnue — elle ne vaut que pendant l'appel qui l'a demandée "
                             "(api.password, api.totp, api.credentials)")
        wanted: dict[str, list[str]] = {}
        for r in refs:
            key, part = call.refs[r]
            if part not in wanted.setdefault(key, []):
                wanted[key].append(part)
        what = what_of(method, url, headers, body)
        vault = self.vault
        got = self._on_vault(call, lambda: vault.release(  # type: ignore[union-attr]
            app, {k: tuple(v) for k, v in wanted.items()}, host, what, person=call.person))
        if got.refused or got.waiting or any(call.refs[r] not in got.values for r in refs):
            raise RuntimeError(got.refused or "coffre : rien n'est parti")
        values = {r: str(got.values[call.refs[r]]) for r in refs}
        outgoing = {name: placed_header(value, values) for name, value in headers.items()}
        extra: list[str] = []
        if pair is not None:  # une paire qui portait une référence : encodée une fois remplacée
            blob = basic(placed_header(pair[0], values), placed_header(pair[1], values))
            outgoing["Authorization"] = "Basic " + blob
            extra.append(blob)
        kind = next((v for k, v in headers.items() if k.lower() == "content-type"), "")
        masks = masks_of([*values.values(), *got.hidden, *extra])
        call.masks = tuple(sorted({*call.masks, *masks}, key=lambda f: (-len(f), f)))
        self._keep_masks(app, masks)
        sites = dict(got.sites)

        def hop(target: str) -> None:
            for key in wanted:
                if not host_matches(target, sites.get(key, ())):
                    why = f"redirigée vers « {target[:120]} », qui n'est pas un site de « {key} »"
                    self._on_vault(call, lambda key=key, why=why: vault.refused(  # type: ignore[union-attr]
                        app, key, target, why, person=call.person))
                    raise ValueError(f"coffre : la requête est {why} : elle s'arrête là")

        return _Sealed(placed_url(url, values), outgoing, placed_body(body, kind, values) if body else body, hop)

    def _http(self, app: str, method: str, url: str, call: _Call, *, headers: Any = None, body: bytes | None = None,
              kind: str = "", binary: bool = False, timeout_s: float | None = None, auth: Any = None) -> dict[str, Any]:
        """Une requête de l'app (ADR 0105 : son réseau est libre — tout Internet, toute méthode, ses en-têtes ;
        jamais cette machine ni le réseau local, que ``real_http`` refuse à chaque saut). Une référence au coffre
        qu'elle porte est remplacée au moment de partir, si le coffre le permet, et sa valeur masquée dans ce qui
        revient (ADR 0329). Rend ``{status, ok, url, headers, text | base64, truncated}`` ; une réponse coupée l'est
        dans son journal aussi."""
        sent = checked_headers(headers)
        if kind and not has_header(sent, "content-type"):
            sent["Content-Type"] = kind
        pair = self._auth(sent, auth)
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if parts.scheme not in ("http", "https") or not host:
            raise ValueError("une adresse http(s) complète")
        call.requests += 1
        if call.requests > HTTP_PER_CALL:
            raise RuntimeError(f"trop de requêtes pour un appel ({HTTP_PER_CALL}) : continue au prochain")
        sealed = self._sealed(app, method, url, host, sent, body, pair, call)
        target, outgoing, data = (sealed.url, sealed.headers, sealed.body) if sealed is not None else (url, sent,
                                                                                                         body)
        masks = call.masks  # toute valeur partie pour elle, par cette requête ou une autre
        try:
            if self._net is not None:  # un faux réseau entier (les essais)
                if sealed is not None:
                    sealed.hop(host)
                got = dict(self._net(method.upper(), target, outgoing, data))
            elif self._http_get is not None:  # un faux réseau qui ne sait que lire
                if not (self._public or public_host)(host):
                    raise ValueError(f"« {host} » est une adresse privée : refusée")
                if sealed is not None:
                    sealed.hop(host)
                got = {"status": 200, "url": target, "headers": {}, "body": self._http_get(target).encode(),
                       "truncated": False}
            else:  # le vrai : une seule résolution par saut, vérifiée, et la durée qui reste à l'appel
                got = real_http(method, target, headers=outgoing, body=data, deadline=call.deadline or None,
                                timeout_s=timeout_s, hop=sealed.hop if sealed is not None else None,
                                https_only=sealed is not None)
        except Exception as exc:  # noqa: BLE001 — comptée, puis rendue à l'app telle quelle
            call.outside = outage(exc)
            said = masked(f"{type(exc).__name__}: {str(exc)[:120]}", masks)
            self._failed(app, call, f"{method.upper()} {shown_url(url)} → {said}")
            if masks:  # ce qu'elle dit peut porter l'adresse ou un en-tête envoyés : masqué
                raise RuntimeError(masked(str(exc), masks)[:300]) from None
            raise
        raw = got.get("body", b"")
        raw = raw.encode() if isinstance(raw, str) else bytes(raw)
        status, shown = int(got.get("status", 200)), dict(got.get("headers") or {})
        call.outside = outage(status)
        if masks:  # rien de ce qui revient ne porte une valeur partie (ADR 0329)
            raw, shown = masked_bytes(raw, masks), scrubbed(shown, masks)
            got["url"] = masked(str(got.get("url") or url), masks)
        if status >= 400:
            self._failed(app, call, f"{method.upper()} {shown_url(url)} → {status}")
        if got.get("truncated"):
            line = f"{method.upper()} {shown_url(url)}{COLON}" + either(
                f"réponse coupée à {HTTP_MAX // 1_000_000} Mo", f"response cut at {HTTP_MAX // 1_000_000} MB")
            call.logs.append(line)
            self._log(app, line)
        out: dict[str, Any] = {"status": status, "ok": 200 <= status < 300, "url": str(got.get("url") or url),
                               "headers": shown, "truncated": bool(got.get("truncated"))}
        if binary:
            out["base64"] = base64.b64encode(raw).decode()
        else:
            out["text"] = text_of(raw, shown)
        return out
