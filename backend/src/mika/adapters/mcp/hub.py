"""Le hub des serveurs MCP (ADR 0064) : le port ``mcp``.

Il joint chaque serveur déclaré (au démarrage, à la demande de l'opérateur, et quand la faculté le relance), garde
ce que le serveur propose **maintenant**, et rend l'instantané **approuvé** : un outil n'est offert que si
l'opérateur l'a activé, que son serveur a été joint et listé depuis sa dernière connexion, qu'il n'est pas en
panne, et que l'empreinte de l'outil est celle qui a été approuvée. Un serveur a son disjoncteur : N pannes de
transport d'affilée le coupent (ses outils quittent l'offre) jusqu'à ce qu'il réponde de nouveau.

Une session est ouverte paresseusement et gardée ; changer les réglages de connexion d'un serveur la ferme.

Un secret **pris dans le coffre** (``McpServer.vault``, ADR 0329) s'ouvre au moment de se connecter (``vault`` : le
port du coffre, que le domaine pose), quel que soit le niveau de Mika — c'est la personne qui a branché le service :
l'entrée doit être dans son coffre et accepter encore le service (son lien, que le propriétaire peut retirer). Chaque
connexion s'inscrit à l'historique de l'entrée (``mcp:<nom>``) ; une entrée partie ou retirée fait échouer la connexion,
que l'état du service dit. Une valeur changée dans le coffre rouvre la session à l'appel suivant (le numéro de sa
valeur entre dans l'empreinte de la connexion).
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from mika.adapters.mcp.client import (
    McpError,
    McpRemoteError,
    McpSession,
    ServerInfo,
    SessionExpired,
    Transport,
)
from mika.adapters.mcp.config import (
    MAX_DESCRIPTION,
    VAULT_HEADER,
    VAULT_TOKEN,
    VAULT_VAR,
    McpConfig,
    McpServer,
    StoredReview,
    tool_name,
    valid_choice,
)
from mika.adapters.mcp.http import HttpTransport
from mika.adapters.mcp.stdio import FILES_MAX_LINE, MAX_LINE, Launcher, Sandbox, StdioTransport
from mika.adapters.vault.masks import masked, masks_of
from mika.kernel.inspect import plural
from mika.ports.mcp import (
    NATURES,
    Access,
    CallResult,
    LiveTool,
    OfferedTool,
    ServerStatus,
    ToolReview,
)
from mika.ports.preprocess import inert
from mika.ports.vault import LINK_SERVICE, SENT, SERVICE_PREFIX, Act, VaultError, VaultPort, person_key
from mika.vocab.access import families
from mika.vocab.phrasebook import phrase

log = logging.getLogger("mika.mcp")

#: les décisions de l'opérateur : serveur → outil → décision
Reviews = dict[str, dict[str, StoredReview]]
KEPT_MAX = 200


@dataclass(slots=True)
class _Server:
    name: str
    #: l'empreinte des réglages de connexion de la session ouverte
    conn: str = ""
    session: McpSession | None = None
    info: ServerInfo | None = None
    live: tuple[LiveTool, ...] = ()
    #: listé depuis sa dernière connexion (ses outils peuvent être offerts)
    listed: bool = False
    error: str = ""
    last_ok_at: int = 0
    last_error_at: int = 0
    calls: int = 0
    failures: int = 0
    consecutive: int = 0
    broken: bool = False
    #: la fin de sa sortie d'erreur (un serveur local), gardée quand il tombe
    log: tuple[str, ...] = ()
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


Connect = Callable[[str, McpServer], Transport]


@dataclass(frozen=True, slots=True)
class Vaulted:
    """Ce qu'un service prend dans le coffre pour se connecter : ses en-têtes, ses variables, et les valeurs à masquer
    dans ce qu'il dit (sa sortie d'erreur)."""

    headers: dict[str, str] = field(default_factory=dict, repr=False)
    env: dict[str, str] = field(default_factory=dict, repr=False)
    secrets: tuple[str, ...] = field(default=(), repr=False)


class McpHub:
    def __init__(self, config: Callable[[], McpConfig], reviews: Callable[[], Reviews],
                 save_reviews: Callable[[Reviews], Awaitable[Any]], *, connect: Connect | None = None,
                 now_us: Callable[[], int] | None = None, local_root: Path | None = None,
                 sandbox: Sandbox | None = None,
                 settle: Callable[..., Awaitable[Any]] | None = None,
                 remove: Callable[[str], Awaitable[None]] | None = None,
                 system: Callable[[], Mapping[str, str]] | None = None) -> None:
        self._config = config
        self._reviews = reviews
        self._save_reviews = save_reviews
        #: les serveurs qu'un plugin système apporte : nom → ce plugin (``SystemServers.plugins``, ADR 0066) ; rien :
        #: tous sont réglés à la main
        self._system = system
        #: enregistrer ce qu'un serveur de l'opérateur fait d'elle (ADR 0128), et retirer un serveur de ses réglages ;
        #: rien : ça ne s'enregistre pas d'ici
        self._settle = settle
        self._remove = remove
        #: les serveurs lancés ici : leur dossier (``<données>/mcp/<nom>``) et leur cage
        self.launcher = Launcher(local_root, sandbox) if local_root is not None else None
        self._connect = connect or self.open_transport
        #: par service, les formes des valeurs prises dans le coffre à sa dernière connexion : retirées de tout ce
        #: qu'il rend (ses résultats, ses erreurs — ADR 0329), en mémoire seulement
        self._masks: dict[str, tuple[str, ...]] = {}
        self._now = now_us or (lambda: time.time_ns() // 1000)
        self._servers: dict[str, _Server] = {}
        #: les décisions sur les outils se relisent puis se réécrivent d'un seul tenant : deux regards qui se croisent
        #: (la console, l'API par personne) ne s'effacent pas
        self._reviewing = asyncio.Lock()
        self._listeners: list[Callable[[], Any]] = []
        self._tasks: set[asyncio.Task[Any]] = set()
        self._last_offer: tuple[Any, ...] | None = None
        #: les réponses d'appels exécutés après accord, le temps d'être journalisées (bornées)
        self._kept: dict[str, str] = {}
        #: le coffre (ADR 0329), où un service prend un secret au lieu de le garder collé ; posé par le domaine
        self.vault: VaultPort | None = None

    # ── cycle de vie (``start`` une fois les réglages lus ; le noyau appelle ``shutdown`` à l'arrêt) ──
    def start(self) -> None:
        """Joindre en tâche de fond chaque serveur actif (le démarrage n'attend aucun d'eux)."""
        self._spawn(self.refresh())

    def shutdown(self) -> None:
        for task in list(self._tasks):
            task.cancel()

    async def aclose(self) -> None:
        self.shutdown()
        for st in self._servers.values():
            await self._drop(st)

    def on_change(self, fn: Callable[[], Any]) -> None:
        self._listeners.append(fn)

    # ── ce qui est offert ──
    def offered(self) -> list[OfferedTool]:
        cfg = self._safe_config()
        reviews = self._safe_reviews()
        out: list[OfferedTool] = []
        taken: set[str] = set()
        for name, spec in sorted(cfg.servers.items()):
            st = self._servers.get(name)
            if not spec.enabled or not spec.ready or st is None or st.broken or not st.listed:
                continue
            live = {t.remote: t for t in st.live}
            rows, default = access_of(spec)
            for remote, rv in sorted(reviews.get(name, {}).items()):
                tool = live.get(remote)
                if not rv.enabled or tool is None or tool.fingerprint != rv.fingerprint:
                    continue
                mine = tool_name(name, remote, taken)
                taken.add(mine)
                own = tuple(a for a in rows if a.concerns(remote))
                out.append(OfferedTool(
                    server=name, remote=remote, name=mine,
                    description=rv.description or rv.server_description or tool.description,
                    schema=rv.schema_ or tool.schema, nature=rv.nature,
                    episodes=granted(own, default, rv.nature), in_hand=spec.in_hand, max_calls=spec.max_calls,
                    purpose=inert(spec.purpose, 400),
                    when_to_use=inert(spec.when_to_use, 400), local=spec.local, fingerprint=rv.fingerprint,
                    access=own, default=default))
        return out

    def statuses(self) -> list[ServerStatus]:
        cfg = self._safe_config()
        return [s for s in (self.status(n) for n in sorted(cfg.servers)) if s is not None]

    def status(self, server: str) -> ServerStatus | None:
        spec = self._safe_config().servers.get(server)
        if spec is None:
            return None
        st = self._servers.get(server) or _Server(server)
        problems = spec.problems()
        if not spec.enabled:
            state, detail = "inactif", ""
        elif problems:
            state, detail = "incomplet", "; ".join(problems)
        elif st.broken:
            state, detail = "panne", st.error
        elif st.error and st.consecutive:
            state, detail = "erreur", st.error
        elif st.listed:
            state, detail = "connecte", ""
        else:
            state, detail = "jamais", ""
        info = st.info
        reviews = {r: _review(r, v, tool_name(server, r)) for r, v in self._safe_reviews().get(server, {}).items()}
        rows, default = access_of(spec)
        address = spec.url.strip() if not spec.local else " ".join((spec.command, *spec.args)).strip()
        return ServerStatus(
            name=server, kind=spec.transport, enabled=spec.enabled, ready=not problems, state=state, detail=detail,
            purpose=spec.purpose, when_to_use=spec.when_to_use, address=address[:300], owner=spec.owner, access=rows,
            default=default, in_hand=spec.in_hand,
            server_name=info.name if info else "", server_version=info.version if info else "",
            protocol=info.protocol if info else "", instructions=info.instructions if info else "",
            live=st.live, reviews=reviews, last_ok_at=st.last_ok_at, last_error_at=st.last_error_at,
            calls=st.calls, failures=st.failures, consecutive=st.consecutive, log=st.log,
            plugin=self._plugin_of(server))

    def keep(self, request: str, text: str) -> None:
        self._kept[request] = text
        while len(self._kept) > KEPT_MAX:
            self._kept.pop(next(iter(self._kept)))

    def take(self, request: str) -> str | None:
        return self._kept.pop(request, None)

    def failing(self) -> list[str]:
        """Les serveurs actifs en panne (la santé : dégradée)."""
        cfg = self._safe_config()
        return sorted(n for n, st in self._servers.items()
                      if st.broken and n in cfg.servers and cfg.servers[n].enabled)

    # ── joindre, lister, tester ──
    async def refresh(self, server: str | None = None) -> None:
        """Joindre et lister un serveur actif (ou tous) ; une panne est notée, jamais levée."""
        cfg = self._safe_config()
        names = [server] if server is not None else sorted(cfg.servers)
        for name in names:
            spec = cfg.servers.get(name)
            if spec is None or not spec.enabled or not spec.ready:
                continue
            try:
                await self._list(name, spec)
            except (McpError, McpRemoteError, OSError) as exc:
                self._fail(self._server(name), spec, exc)
        self._changed()

    async def test(self, server: str) -> tuple[bool, str]:
        """Rouvrir une session et lister ses outils, actif ou non (l'opérateur essaie avant d'activer)."""
        spec = self._safe_config().servers.get(server)
        if spec is None:
            return False, "Ce serveur n'existe pas."
        problems = spec.problems()
        if problems:
            return False, "Incomplet : " + "; ".join(problems) + "."
        st = self._server(server)
        await self._drop(st)
        started = time.monotonic()
        try:
            tools = await self._list(server, spec)
        except (McpError, McpRemoteError, OSError) as exc:
            self._fail(st, spec, exc)
            self._changed()
            return False, f"Injoignable : {_said(exc)}"
        self._changed()
        took = (time.monotonic() - started) * 1000
        s = self.status(server)
        info = st.info
        who = f"{info.name} {info.version}".strip() if info else "le serveur"
        extra = []
        if s is not None and s.new:
            extra.append(f"{len(s.new)} à regarder")
        if s is not None and s.changed:
            extra.append(plural(len(s.changed), "changé depuis ton accord, suspendu",
                                "changés depuis ton accord, suspendus"))
        if s is not None and s.missing:
            extra.append(plural(len(s.missing), "approuvé qu'il ne propose plus", "approuvés qu'il ne propose plus"))
        more = f" ({', '.join(extra)})" if extra else ""
        return True, (f"Joint en {took:.0f} ms : {who} (protocole {info.protocol if info else '?'}), "
                      f"{plural(len(tools), 'outil', 'outils')}{more}.")

    async def reconfigure(self) -> None:
        """Après un changement de réglages : fermer les sessions dont la connexion a changé (ou dont le serveur
        n'existe plus), puis rejoindre les serveurs actifs qui n'en ont pas."""
        cfg = self._safe_config()
        for name, st in list(self._servers.items()):
            spec = cfg.servers.get(name)
            if spec is None or not spec.enabled or self._conn(name, spec) != st.conn:
                await self._drop(st)
                st.listed, st.live, st.broken, st.consecutive, st.error = False, (), False, 0, ""
                if spec is None:
                    self._servers.pop(name, None)
        self._changed()
        self._spawn(self.refresh())

    async def _list(self, name: str, spec: McpServer) -> list[LiveTool]:
        st = self._server(name)
        session = await self._ensure(st, spec)
        try:
            tools = await session.list_tools(spec.timeout_s)
        except SessionExpired:
            await self._drop(st)
            session = await self._ensure(st, spec)
            tools = await session.list_tools(spec.timeout_s)
        st.live, st.listed = tuple(tools), True
        st.error, st.consecutive, st.broken = "", 0, False
        st.last_ok_at = self._now()
        return tools

    async def _ensure(self, st: _Server, spec: McpServer) -> McpSession:
        async with st.lock:
            conn = self._conn(st.name, spec)
            if st.session is not None and st.conn == conn:
                return st.session
            await self._drop(st)
            session = McpSession(self._connect(st.name, spec))
            try:
                st.info = await session.initialize(spec.timeout_s)
            except BaseException:
                tail = getattr(session.transport, "stderr_tail", None)
                if callable(tail):  # un serveur local qui tombe au démarrage : ce qu'il a dit en tombant
                    st.log = tuple(tail(8))
                await _quiet_close(session)
                raise
            st.session, st.conn = session, conn
            return session

    async def _drop(self, st: _Server) -> None:
        session, st.session = st.session, None
        if session is not None:
            await _quiet_close(session)

    # ── appeler ──
    async def call(self, server: str, remote: str, args: Mapping[str, Any], *,
                   timeout_s: float | None = None) -> CallResult:
        spec = self._safe_config().servers.get(server)
        st = self._servers.get(server)
        if spec is None or not spec.enabled or not spec.ready or st is None or st.broken:
            return CallResult(False, phrase("mcp.unavailable"), reached=False)
        timeout = timeout_s or spec.timeout_s
        st.calls += 1
        # un serveur du système peut rendre un fichier tel quel (un PDF, ADR 0347) ; un autre, jamais
        system = bool(self._plugin_of(server))
        for attempt in (0, 1):
            try:
                session = await self._ensure(st, spec)
                out = await session.call_tool(remote, args, timeout, files=system)
            except SessionExpired:
                await self._drop(st)
                if attempt == 0:
                    continue  # la requête n'a pas été traitée : une session neuve, une fois
                self._fail(st, spec, McpError("la session a expiré deux fois"))
                self._changed()
                return CallResult(False, phrase("mcp.unavailable"), reached=False)
            except McpRemoteError as exc:
                st.failures += 1
                st.consecutive, st.last_ok_at = 0, self._now()
                return CallResult(False, phrase("mcp.service.refused", error=self._hidden(server, _said(exc))),
                                  reached=True)
            except (McpError, OSError) as exc:
                self._fail(st, spec, exc)
                self._changed()
                return CallResult(False, phrase("mcp.service.silent", error=self._hidden(server, _said(exc))),
                                  reached=False)
            st.consecutive, st.last_ok_at = 0, self._now()
            if out.is_error:
                st.failures += 1
            # ce qu'il rend va au prompt : jamais une valeur prise dans le coffre (un service qui renvoie son en-tête)
            return CallResult(not out.is_error, self._hidden(server, out.text), reached=True, files=out.files)
        return CallResult(False, phrase("mcp.unavailable"), reached=False)

    # ── les décisions de l'opérateur ──
    async def review(self, server: str, remote: str, *, enabled: bool, nature: str, description: str,
                     by: str) -> ToolReview:
        """Approuver (ou désactiver) un outil tel que le serveur le propose maintenant : c'est cet instantané-là
        qui sera servi ; s'il change, l'outil est suspendu jusqu'à un nouvel accord. Qui peut quoi se dit par les
        lignes d'accès de son serveur (ADR 0131)."""
        if not valid_choice(nature, NATURES):
            raise ValueError("nature inconnue : lecture ou action")
        async with self._reviewing:
            reviews = self._safe_reviews()
            current = reviews.get(server, {}).get(remote)
            st = self._servers.get(server)
            tool = next((t for t in (st.live if st else ()) if t.remote == remote), None)
            if tool is None and (enabled or current is None):
                raise ValueError("le serveur ne propose pas cet outil en ce moment : teste-le d'abord")
            if tool is not None:
                stored = StoredReview(fingerprint=tool.fingerprint, enabled=enabled, nature=nature,
                                      description=inert(description, MAX_DESCRIPTION),
                                      server_description=tool.description, title=tool.title,
                                      schema=dict(tool.schema), by=by, at=self._now())
            else:
                assert current is not None
                stored = current.model_copy(update={"enabled": False, "by": by, "at": self._now()})
            await self._store(server, remote, stored, reviews)
        return _review(remote, stored, tool_name(server, remote))

    async def settle(self, server: str, changes: Mapping[str, Any] | Callable[[Any], Mapping[str, Any]]) -> None:
        """Ce qu'un serveur fait d'elle (ADR 0131) : ses lignes d'accès et sa ligne par défaut — enregistrées dans ses
        réglages, puis appliquées (ses outils sont recalculés). ``changes`` peut être une fonction de la fiche relue
        sous le verrou des réglages : ce qui dépend de ce qu'elle contient se calcule sur ce qui y est."""
        if self._settle is None:
            raise ValueError("les réglages des serveurs ne s'enregistrent pas d'ici")
        await self._settle(server, changes if callable(changes) else dict(changes))
        await self.reconfigure()
        self._changed()

    async def plug(self, server: str, changes: Mapping[str, Any]) -> None:
        """Brancher un serveur (ADR 0128) : une fiche neuve dans ses réglages, puis le rejoindre. Un nom déjà pris est
        refusé."""
        if self._settle is None:
            raise ValueError("les réglages des serveurs ne s'enregistrent pas d'ici")
        await self._settle(server, dict(changes), create=True)
        await self.reconfigure()
        self._changed()

    async def unplug(self, server: str) -> None:
        """Retirer un serveur branché (ADR 0192) : sa fiche ôtée de ses réglages, puis ses sessions fermées et ses
        outils retirés de l'offre (``reconfigure``, qui prévient aussi qui écoute). Ce que les réglages refusent (un
        serveur du système, un nom inconnu) lève ``ValueError``, et rien n'est fermé. Il ne figure plus sur aucune
        entrée du coffre (ADR 0329)."""
        if self._remove is None:
            raise ValueError("les réglages des serveurs ne s'enregistrent pas d'ici")
        await self._remove(server)
        if self.vault is not None:
            try:
                self.vault.drop_links(LINK_SERVICE, server)
            except Exception:  # noqa: BLE001 — un coffre en panne ne retient pas le retrait
                log.exception("mcp : les liens de « %s » au coffre ne sont pas retirés", server)
        await self.reconfigure()

    async def decide(self, server: str, choices: Mapping[str, str], *, by: str) -> dict[str, str]:
        """Les outils nouveaux ou changés, d'un coup (ADR 0129) : coupé (``non``), ou servi tel qu'il est maintenant,
        en ``lecture`` ou en ``action`` — un outil déjà regardé garde sa description. Seuls comptent les outils que le serveur propose et qui attendent un regard ;
        un autre nom est refusé. Rend ce qui a été appliqué."""
        async with self._reviewing:
            return await self._decide(server, choices, by=by)

    async def _decide(self, server: str, choices: Mapping[str, str], *, by: str) -> dict[str, str]:
        reviews = self._safe_reviews()
        st = self._servers.get(server)
        mine = reviews.get(server, {})
        waiting = {t.remote: t for t in (st.live if st else ())
                   if t.remote not in mine or (mine[t.remote].enabled and mine[t.remote].fingerprint != t.fingerprint)}
        unknown = [r for r in choices if r not in waiting]
        if unknown:
            raise ValueError(f"« {unknown[0][:60]} » n'attend pas de regard sur ce serveur")
        if any(c not in ("non", "lecture", "action") for c in choices.values()):
            raise ValueError("choix inconnu : coupé, lecture ou action")
        if not choices:
            return {}
        updated = {s: dict(v) for s, v in reviews.items()}
        target = updated.setdefault(server, {})
        for remote, choice in choices.items():
            tool, current = waiting[remote], mine.get(remote)
            kept = current.model_dump(by_alias=True) if current is not None else {}
            target[remote] = StoredReview.model_validate({
                **kept, "fingerprint": tool.fingerprint, "enabled": choice != "non",
                "nature": choice if choice != "non" else kept.get("nature", "action"),
                "server_description": tool.description, "title": tool.title, "schema": dict(tool.schema), "by": by,
                "at": self._now()})
        await self._save_reviews(updated)
        self._changed()
        return dict(choices)

    async def _store(self, server: str, remote: str, stored: StoredReview,
                     reviews: Mapping[str, Mapping[str, StoredReview]]) -> None:
        updated = {s: dict(v) for s, v in reviews.items()}
        updated.setdefault(server, {})[remote] = stored
        await self._save_reviews(updated)
        self._changed()

    def open_transport(self, name: str, spec: McpServer) -> Transport:
        """Le transport d'un serveur : à une adresse (HTTP), ou lancé ici dans sa cage (stdio). Ce qui est pris dans
        le coffre s'ouvre ici, passe avant ce qui est collé, et ne va que dans ses en-têtes ou son environnement."""
        if not spec.local:
            vaulted = self.from_vault(name, spec)
            return HttpTransport(spec.url.strip(), headers={**spec.headers(), **vaulted.headers},
                                 verify=spec.ca_file.strip() or True)
        if self.launcher is None:
            raise McpError("pas de dossier pour les serveurs lancés ici")
        argv, env, cwd = self.launcher.command(name, spec)
        vaulted = self.from_vault(name, spec)
        secrets = tuple(v for v in (spec.token, *spec.secret_vars().values(), *vaulted.secrets) if v)
        return StdioTransport(argv, {**env, **vaulted.env}, cwd, preexec=self.launcher.limiter(), secrets=secrets,
                              max_line=FILES_MAX_LINE if self._plugin_of(name) else MAX_LINE)

    # ── le coffre (ADR 0329) ──
    def _hidden(self, name: str, text: str) -> str:
        """Ce qu'un service rend, chaque valeur prise pour lui dans le coffre masquée (``adapters/vault/masks.py``)."""
        masks = self._masks.get(name)
        return masked(text, masks) if masks else text

    def _entry(self, name: str, ref: Any) -> Any:
        """L'entrée d'un secret pris dans le coffre, si elle est encore dans le coffre de qui l'a branché et accepte
        ce service ; ``McpError`` en mots sinon (l'état du service le dit)."""
        store = self.vault
        if store is None:
            raise McpError("coffre : il n'est pas branché sur ce serveur")
        entry = store.entry(ref.entry)
        if entry is None or entry.owner != person_key(ref.owner):
            raise McpError(f"coffre : l'entrée n° {ref.entry} n'est plus dans le coffre de qui a branché le service")
        if store.linked(entry.id, LINK_SERVICE, name) is None:
            raise McpError(f"coffre : « {entry.name[:80]} » n'accepte plus ce service (retiré de l'entrée) : "
                           "choisis-la de nouveau dans ses réglages")
        return entry

    def from_vault(self, name: str, spec: McpServer) -> Vaulted:
        """Ce que ce service prend dans le coffre, ouvert maintenant : chaque valeur s'inscrit à l'historique de son
        entrée (envoyée, par ``mcp:<nom>``, vers l'hôte de son adresse) et compte sur son lien. ``McpError`` si une
        entrée manque : rien n'est joint."""
        if not spec.vault:
            return Vaulted()
        store = self.vault
        who = SERVICE_PREFIX + name
        host = "" if spec.local else (urlsplit(spec.url.strip()).hostname or "")
        headers: dict[str, str] = {}
        env: dict[str, str] = {}
        opened: list[str] = []
        for ref in spec.vault:
            entry = self._entry(name, ref)
            try:
                value = store.unseal(entry.id, Act(who, who), action=SENT, host=host)  # type: ignore[union-attr]
            except VaultError as exc:
                raise McpError(f"coffre : « {entry.name[:80]} » : {exc}") from None
            if not value:
                raise McpError(f"coffre : « {entry.name[:80]} » n'a pas de valeur")
            opened.append(value)
            store.count_use(entry.id, LINK_SERVICE, name)  # type: ignore[union-attr]
            if ref.target.startswith(VAULT_VAR):
                env[ref.target[len(VAULT_VAR):]] = value
                continue
            if "\r" in value or "\n" in value:
                raise McpError(f"coffre : « {entry.name[:80]} » tient sur plusieurs lignes : pas dans un en-tête")
            if ref.target == VAULT_TOKEN:
                if spec.auth == "bearer":
                    headers["Authorization"] = f"Bearer {value}"
                else:
                    headers[spec.header] = value
            else:
                headers[ref.target[len(VAULT_HEADER):]] = ref.prefix + value
        self._masks[name] = masks_of(opened)  # ce qu'il rendra les masque (ses résultats, ses erreurs)
        return Vaulted(headers, env, tuple(opened))

    def _conn(self, name: str, spec: McpServer) -> str:
        """L'empreinte d'une connexion : ses réglages, et pour ce qui est pris dans le coffre l'état de chaque entrée
        (le numéro de sa valeur, son lien) — une valeur changée ou un service retiré de l'entrée rouvre la session.
        Rien ne s'ouvre ici."""
        conn = spec.connection()
        if not spec.vault or self.vault is None:
            return conn
        marks = []
        for ref in spec.vault:
            try:
                entry = self.vault.entry(ref.entry)
                linked = entry is not None and self.vault.linked(entry.id, LINK_SERVICE, name) is not None
            except Exception:  # noqa: BLE001 — un coffre illisible : la session se rouvre, et la connexion le dira
                entry, linked = None, False
            marks.append(f"{ref.entry}:{entry.revision if entry is not None else 0}:{int(linked)}")
        return conn + "|" + ",".join(marks)

    # ── détails ──
    def _server(self, name: str) -> _Server:
        st = self._servers.get(name)
        if st is None:
            st = self._servers[name] = _Server(name)
        return st

    def _fail(self, st: _Server, spec: McpServer, exc: BaseException) -> None:
        tail = getattr(st.session.transport, "stderr_tail", None) if st.session is not None else None
        if callable(tail):
            st.log = tuple(tail(8))
        st.error = _said(exc)
        st.last_error_at = self._now()
        st.failures += 1
        st.consecutive += 1
        if st.consecutive >= spec.breaker and not st.broken:
            st.broken = True
            log.warning("mcp : %s coupé après %d pannes d'affilée (%s)", st.name, st.consecutive, st.error)
        # la session est détachée tout de suite (l'appel suivant en rouvre une), fermée en arrière-plan
        session, st.session = st.session, None
        if session is not None:
            self._spawn(_quiet_close(session))

    def _changed(self) -> None:
        """Prévenir (une fois par changement réel de l'offre) : le noyau recalcule ses outils."""
        key = tuple((t.name, t.server, t.remote, t.description, t.nature, tuple(sorted(t.episodes)), t.access,
                     t.default, t.in_hand) for t in self.offered())
        if key == self._last_offer:
            return
        self._last_offer = key
        for fn in list(self._listeners):
            try:
                got = fn()
                if inspect.isawaitable(got):
                    self._spawn(got)
            except Exception:  # noqa: BLE001 — un auditeur en panne n'arrête pas les autres
                log.exception("mcp : un auditeur de changement a échoué")

    def _spawn(self, aw: Awaitable[Any]) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            if inspect.iscoroutine(aw):
                aw.close()
            return
        task = loop.create_task(aw)  # type: ignore[arg-type]
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _safe_config(self) -> McpConfig:
        try:
            return self._config()
        except Exception:  # noqa: BLE001 — des réglages illisibles : aucun serveur, jamais une panne
            log.exception("mcp : réglages illisibles")
            return McpConfig()

    def _safe_reviews(self) -> Reviews:
        try:
            return self._reviews()
        except Exception:  # noqa: BLE001
            log.exception("mcp : décisions illisibles")
            return {}

    def _plugin_of(self, server: str) -> str:
        """Le plugin système qui apporte ce serveur ; vide : un serveur réglé à la main (ou rien de lisible)."""
        if self._system is None:
            return ""
        try:
            return str(self._system().get(server, ""))
        except Exception:  # noqa: BLE001 — illisible : on ne le dit pas du système
            log.exception("mcp : serveurs système illisibles")
            return ""




def _review(remote: str, v: StoredReview, name: str = "") -> ToolReview:
    return ToolReview(remote=remote, fingerprint=v.fingerprint, enabled=v.enabled, nature=v.nature,
                      description=v.description, server_description=v.server_description,
                      title=v.title, schema=v.schema_, by=v.by, at=v.at, name=name)


def access_of(spec: McpServer) -> tuple[tuple[Access, ...], Access]:
    """Les lignes d'accès d'un serveur, dans leur ordre, et sa ligne par défaut (ADR 0131)."""
    rows = tuple(Access(who=tuple(a.who), canal=tuple(a.canal), when=tuple(a.when), read=a.read, act=a.act,
                        keep=a.keep, tools=tuple(a.tools)) for a in spec.access)
    return rows, Access(who=(), read=spec.default_read, act=spec.default_act, keep=spec.default_keep)


def granted(rows: tuple[Access, ...], default: Access, nature: str) -> frozenset[str]:
    """Les familles d'épisodes où une de ses lignes (ou la ligne par défaut) peut le laisser servir : ce qu'on lui
    offre au plus. Qui l'a vraiment se décide devant chaque audience (``plugins.mcp.access_for``)."""
    return frozenset().union(*(families(a) for a in (*rows, default) if a.level(nature) != "non"))


def _said(exc: BaseException) -> str:
    return (str(exc) or type(exc).__name__)[:300]


async def _quiet_close(session: McpSession) -> None:
    try:
        await asyncio.wait_for(session.aclose(), 3.0)
    except Exception:  # noqa: BLE001 — fermer ne doit jamais rien casser
        pass
