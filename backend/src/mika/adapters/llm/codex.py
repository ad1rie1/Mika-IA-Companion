"""Fournisseur Codex : ChatGPT par la CLI ``codex app-server``, avec son propre login (ADR 0378).

Mika ne lit, ne stocke ni ne transmet aucun jeton : Codex se connecte dans **son dossier à lui** (``CODEX_HOME``),
jamais celui de l'utilisateur — ``~/.codex`` porte ses plugins, ses serveurs MCP et ses consignes, qu'il donnerait
au modèle. On s'y connecte une fois (``mika codex login``) ; l'environnement du processus est construit, rien n'est
hérité (ni ``OPENAI_API_KEY``, ni ``CODEX_API_KEY``, ni ``CODEX_ACCESS_TOKEN``).

Une requête du runtime devient une session de ``codex app-server`` (JSON-RPC, une ligne par message sur son entrée
et sa sortie), tenue le temps de la boucle d'outils de l'épisode (même ``call_id`` d'un tour à l'autre) :

- **dans la cage** (``adapters/cage.py``) : le système en lecture, son dossier en écriture, un ``/tmp`` éphémère où
  il travaille, le réseau à part (pasta : Internet, jamais cette machine ni le réseau local). Codex garde des outils
  qu'aucun réglage ne retire (``view_image`` lit toute image qu'on lui nomme) : dans la cage, ils ne voient rien de
  la machine. Sans bubblewrap ou sans pasta, rien ne se lance ;
- ses consignes sont la zone stable, **seule** (``baseInstructions`` remplace celles de Codex) ; ce qu'il ajoute
  d'habitude est coupé (permissions, environnement, skills, mémoires, historique), ses outils aussi (shell, web,
  sous-agents, apps, plugins…) — par ``--disable`` : un drapeau qu'une version de Codex ne connaît plus l'arrête au
  lieu de laisser l'outil ouvert, et ``mika codex check`` le dit ;
- le fil part en un message (``cli_session.fold``), les images de son dernier tour en données incluses : la cage ne
  montre aucun fichier ;
- les outils du runtime sont des « outils dynamiques » : ceux en main dans l'espace ``mika``, ceux à la demande dans
  ``mika_plus`` (chargés par la recherche d'outils de Codex). Codex demande chaque appel à Mika (``item/tool/call``)
  et attend : la réponse est ``stop="tool_use"`` et c'est **le runtime** qui l'exécute ;
- les appels d'un même message du modèle forment **un** lot, comme sur l'API (ADR 0072). Codex ne demande le suivant
  qu'une fois le précédent répondu ; mais il annonce chaque appel dès que le modèle l'écrit (ses événements bruts,
  ``rawResponseItem/completed``), et la fin du message (``thread/tokenUsage/updated``). Le lot rendu au runtime est
  donc tout ce que le message annonce, dans l'ordre écrit ; un résultat qu'il n'a pas encore demandé lui est rendu
  dès qu'il le demande. Sans événements bruts, chaque appel fait son tour ;
- tour suivant (les résultats dans la requête) : ils sont rendus à Codex, qui continue — rien d'autre ne part
  (``carries``, ADR 0142). Le dernier mot du runtime qui clôt la boucle accompagne le dernier résultat ;
- **une boucle d'outils ne se reprend pas** : une requête qui porte déjà des échanges d'outils sans session vivante
  est refusée ;
- la réponse : les messages du modèle marqués « réponse » (``final_answer``) quand il en marque, sinon ses passages
  (``cli_session.answer``, un préambule court écarté) ;
- un outil de Codex qui s'ouvre quand même (une commande, un fichier, le web, un serveur MCP, un sous-agent) arrête
  la session : il devait être coupé ;
- annulation (préemption, délai) : le groupe de processus est arrêté ; une boucle finie sur un appel d'outil est
  relâchée par ``release(call_id)``, à défaut fauchée après ``idle_s`` ;
- ni plafond de sortie, ni séquences d'arrêt chez Codex : l'appelant coupe lui-même ce qu'il garde ; le schéma de
  sortie (``output_schema``), lui, part (``outputSchema``) ; l'effort aussi (``max`` devient ``xhigh``).

Codex rend aussi l'usage de l'abonnement (``account/rateLimits/updated``, ses deux fenêtres) : au-delà de
``quota_ceiling``, les appels de fond sont refusés d'avance (``CodexQuotaHeld``, un ``Held`` : ADR 0127), la
conversation passe toujours. Le dernier relevé est gardé dans le dossier des appels (``quota.json``).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import shutil
import signal
import tempfile
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mika.adapters import cage
from mika.adapters.llm.claude import THINKING_OUTPUT_TOKENS
from mika.adapters.llm.cli_session import (
    QuotaReading,
    answer,
    closing_word,
    fold,
    foreign_owner,
    live_readings,
    load_readings,
    quota_hold,
    results_of,
    runtime_dir,
    save_readings,
)
from mika.ports.llm import (
    RAW_ARGS_KEY,
    Held,
    LLMRequest,
    LLMResponse,
    SignedOut,
    ToolCall,
    ToolDecl,
    Usage,
    checked_effort,
)

log = logging.getLogger("mika.llm.codex")

#: jamais transmises, même si le processus de Mika les a (l'environnement est construit, on le vérifie quand même)
FORBIDDEN = ("OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN")
#: l'espace des outils en main, celui des outils à la demande (``deferLoading`` : Codex les trouve par sa recherche)
CORE, DEFERRED = "mika", "mika_plus"
NAMESPACES = (CORE, DEFERRED)
CLIENT = {"name": "mika", "version": "1"}
#: ce que Codex ajoute d'habitude au prompt ou garde sur le disque, coupé (``-c clé=valeur``)
SETTINGS = (
    "include_permissions_instructions=false", "include_environment_context=false",
    "include_apps_instructions=false", "skills.bundled.enabled=false", "skills.include_instructions=false",
    'web_search="disabled"', "project_doc_max_bytes=0", 'model_reasoning_summary="none"',
    'history.persistence="none"', "memories.use_memories=false", "memories.generate_memories=false",
    "check_for_update_on_startup=false", "analytics.enabled=false", "feedback.enabled=false",
)
#: ses outils et ce qui en ouvre (``--disable`` : un nom inconnu arrête Codex au lieu de laisser l'outil ouvert)
DISABLED = (
    "shell_tool", "unified_exec", "multi_agent", "apps", "plugins", "browser_use", "computer_use", "in_app_browser",
    "image_generation", "tool_suggest", "codex_hooks", "personality", "general_analytics", "shell_snapshot",
    "skill_mcp_dependency_install", "workspace_dependencies",
)
#: les notifications qu'on ne lit pas (le texte arrive entier dans ``item/completed``)
QUIET = ("item/agentMessage/delta", "item/reasoning/textDelta", "item/reasoning/summaryTextDelta",
         "item/reasoning/summaryPartAdded", "item/plan/delta", "thread/status/changed")
#: ce que le modèle écrit (un message de l'assistant à part) : il est en train d'écrire son message
WRITTEN = frozenset({"reasoning", "function_call", "custom_tool_call", "tool_search_call", "web_search_call",
                     "local_shell_call", "image_generation_call"})
#: les outils de Codex qui doivent rester coupés : en voir un s'ouvrir arrête la session
NATIVE = frozenset({"commandExecution", "fileChange", "mcpToolCall", "collabAgentToolCall", "webSearch",
                    "imageGeneration"})
#: l'effort de Mika → celui de Codex (il n'a pas de « max »)
EFFORTS = {"low": "low", "medium": "medium", "high": "high", "xhigh": "xhigh", "max": "xhigh"}
#: dans la cage : son HOME et son dossier de travail, dans le ``/tmp`` éphémère
CAGE_HOME, CAGE_WORK = "/tmp/maison", "/tmp/travail"
CAGE_PATH = "/usr/local/bin:/usr/bin:/bin"
#: en plus du système de la cage : la politique de chiffrement de la machine, que la configuration d'OpenSSL inclut
#: (Fedora) — sans elle, ``node``, qui lance Codex, s'arrête avant d'ouvrir une connexion
CAGE_FILES = ("/etc/crypto-policies",)
#: le temps de regrouper les appels quand Codex n'annonce pas ce que le modèle écrit
BATCH_WINDOW_S = 0.15
HANDSHAKE_S = 30.0
READ_LIMIT = 16 * 1024 * 1024
STDERR_KEPT = 4000
QUOTA_FILE = "quota.json"
NO_BWRAP = "bubblewrap est absent : Codex ne se lance pas sans sa cage"
NO_NETWORK = ("pas de réseau à part ici (il faut « pasta », du paquet passt, et « ip ») : Codex ne part pas sur "
              "le réseau de la machine")


def default_home() -> Path:
    """Le dossier de Codex à Mika quand la fiche n'en dit pas : jamais ``~/.codex``, celui de l'utilisateur."""
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "mika" / "codex"


class CodexError(RuntimeError):
    """Codex a échoué (absent, pas connecté, arrêté, erreur en cours de tour)."""


class CodexQuotaReached(CodexError):
    """L'abonnement ChatGPT a atteint sa limite d'usage : l'appel a été tenté et refusé."""


class CodexSignedOut(CodexError, SignedOut):
    """Codex n'est pas connecté, ou sa session a expiré : la passerelle retient le fond (ADR 0397)."""


class CodexQuotaHeld(CodexError, Held):
    """Appel de fond refusé d'avance : l'abonnement est trop entamé (un ``Held`` : rien n'a été tenté, ADR 0127)."""


@dataclass(frozen=True, slots=True)
class CageTools:
    """Les programmes qui font la cage (``None`` : absent)."""

    bwrap: str | None
    pasta: str | None
    ip: str | None
    sh: str | None

    @staticmethod
    def find() -> CageTools:
        return CageTools(shutil.which("bwrap"), shutil.which("pasta"), shutil.which("ip"), shutil.which("sh"))


@dataclass(slots=True)
class _Run:
    proc: asyncio.subprocess.Process | None = None
    events: asyncio.Queue[tuple[str, Any]] = field(default_factory=asyncio.Queue)
    #: nos demandes à Codex qui attendent sa réponse (identifiant → future)
    replies: dict[int, asyncio.Future[Any]] = field(default_factory=dict)
    next_id: int = 1
    thread: str = ""
    turn: str = ""
    model: str = ""
    version: str = ""
    stderr: str = ""
    tasks: list[asyncio.Task[Any]] = field(default_factory=list)
    reaper: asyncio.TimerHandle | None = None
    #: hors cage (les tests) : le dossier de travail de cet appel
    workdir: Path | None = None
    #: Codex annonce ce que le modèle écrit (ses événements bruts) : un lot se ferme à la fin du message
    raw: bool = False
    #: le modèle écrit un message (entre ce qu'il en annonce et son usage)
    writing: bool = False
    #: les appels de nos espaces que les messages annoncent, dans l'ordre écrit : (id, outil, arguments)
    announced: list[tuple[str, str, Mapping[str, Any]]] = field(default_factory=list)
    #: les appels que Codex a demandés et qui attendent notre réponse : id → (identifiant de sa demande, outil, args)
    asked: dict[str, tuple[Any, str, Mapping[str, Any]]] = field(default_factory=dict)
    #: le dernier lot rendu au runtime, dans l'ordre écrit : ses résultats sont attendus
    handed: list[str] = field(default_factory=list)
    #: les appels déjà rendus au runtime (jamais deux fois)
    settled: set[str] = field(default_factory=set)
    #: les résultats du runtime pour des appels que Codex n'a pas encore demandés : id → (texte, erreur)
    ready: dict[str, tuple[str, bool]] = field(default_factory=dict)
    #: les messages du modèle depuis le dernier lot : (texte, phase)
    passages: list[tuple[str, str]] = field(default_factory=list)
    #: l'usage cumulé de la session (entrée cache comprise, cache, sortie), ce qui en est déjà rendu, et la plus
    #: grande entrée d'un seul appel au modèle depuis
    total: tuple[int, int, int] = (0, 0, 0)
    reported: tuple[int, int, int] = (0, 0, 0)
    peak: int = 0


class CodexBackend:
    #: une boucle d'outils commencée ailleurs ne se reprend pas ici (voir l'en-tête)
    resumes_tool_loops = False

    def __init__(
        self,
        model: str = "",
        *,
        name: str = "codex",
        codex_bin: str = "",
        codex_home: str = "",
        work_dir: str | Path | None = None,
        idle_s: float = 660.0,
        quota_ceiling: float = 0.8,
        turn_timeout_s: float = 900.0,
        effort: str = "",
        caged: bool = True,
        tools: CageTools | None = None,
    ) -> None:
        #: l'effort de réflexion quand l'appel n'en demande pas (``LLMRequest.effort``, ADR 0285) ; vide : son défaut
        self.effort = checked_effort(effort)
        self.name = name
        self.model = model
        self.codex_bin = codex_bin
        self.home = Path(codex_home).expanduser() if codex_home else default_home()
        self.work_dir = Path(work_dir) if work_dir else runtime_dir(kind="codex")
        self.idle_s = idle_s
        self.quota_ceiling = quota_ceiling
        #: l'attente d'un tour de Codex (entre deux appels d'outils, ou jusqu'à sa réponse)
        self.turn_timeout_s = turn_timeout_s
        #: dans la cage (toujours en service ; seuls les tests du protocole la retirent)
        self.caged = caged
        self.tools = tools or CageTools.find()
        self.quota: dict[str, QuotaReading] = self._load_quota()
        self._runs: dict[str, _Run] = {}

    # ── Ce que Codex reçoit ──────────────────────────────────────────────

    def binary(self) -> str:
        return self.codex_bin or shutil.which("codex") or "codex"

    def command(self) -> list[str]:
        """La ligne de commande : ``codex app-server``, ses ajouts coupés, dans la cage."""
        exe = self._visible(self.binary())
        inner = [exe, "app-server", *(a for s in SETTINGS for a in ("-c", s)),
                 *(a for f in DISABLED for a in ("--disable", f))]
        if not self.caged:
            return inner
        box = self.tools
        if not box.bwrap:
            raise CodexError(NO_BWRAP)
        if not (box.pasta and box.ip and box.sh):
            raise CodexError(NO_NETWORK)
        home = str(self.home.resolve())
        args = [*cage.head(box.bwrap, "isolated"), *cage.system("isolated"),
                *(a for f in CAGE_FILES if Path(f).exists() for a in ("--ro-bind", f, f)),
                "--ro-bind", str(cage.resolver(self.work_dir / "reseau")), "/etc/resolv.conf",
                "--bind", home, home, "--dir", CAGE_HOME, "--dir", CAGE_WORK, "--chdir", CAGE_WORK, "--", *inner]
        return cage.isolated(args, pasta=box.pasta, ip=box.ip, sh=box.sh, addresses=cage.host_addresses(box.ip))

    def env(self) -> dict[str, str]:
        """Construit, jamais hérité : son dossier, une langue, un ``PATH`` du système."""
        out = {"CODEX_HOME": str(self.home.resolve()), "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "TMPDIR": "/tmp",
               "RUST_LOG": "error", "NO_COLOR": "1"}
        if self.caged:
            out.update(PATH=CAGE_PATH, HOME=CAGE_HOME)
        else:
            out.update(PATH=os.environ.get("PATH", CAGE_PATH), HOME=str(self.work_dir))
        for key in FORBIDDEN:
            out.pop(key, None)
        return out

    def _visible(self, program: str) -> str:
        """Le programme, s'il existe — et, dans la cage, s'il est dans le système (ce qu'elle montre), son
        interpréteur aussi (``#!/usr/bin/env node``)."""
        found = program if "/" in program else shutil.which(program)
        if not found or not Path(found).is_file():
            raise CodexError(f"CLI Codex introuvable : {program} (npm install -g @openai/codex)")
        if not self.caged:
            return found
        if not _in_system(Path(found)):
            raise CodexError(f"la CLI Codex ({Path(found).resolve()}) doit être installée dans le système (/usr…) : "
                             "la cage ne montre que lui")
        interpreter = _interpreter(Path(found))
        if interpreter is not None and not _in_system(interpreter):
            raise CodexError(f"l'interpréteur de la CLI Codex ({interpreter}) n'est pas dans le système : la cage ne "
                             "le montre pas")
        return found

    def thread_params(self, req: LLMRequest, cwd: str) -> dict[str, Any]:
        """Le fil de Codex : la zone stable pour toutes consignes, nos outils, rien de gardé, rien d'exécuté."""
        params: dict[str, Any] = {
            "baseInstructions": req.system_stable or " ", "dynamicTools": [_tool(t) for t in req.tools],
            "cwd": cwd, "ephemeral": True, "experimentalRawEvents": True, "sandbox": "read-only",
            "approvalPolicy": "never"}
        if self.model:
            params["model"] = self.model
        return params

    def turn_params(self, req: LLMRequest, thread: str) -> dict[str, Any]:
        """Le tour : le fil replié, ses images d'abord (en données incluses) ; l'effort et la forme de la réponse."""
        text, images = fold(req)
        params: dict[str, Any] = {
            "threadId": thread, "summary": "none",
            "input": [*({"type": "image", "url": f"data:{i.mime};base64,{i.data}"} for i in images),
                      {"type": "text", "text": text}]}
        effort = EFFORTS.get(req.effort or self.effort)
        if effort:
            params["effort"] = effort
        if req.output_schema is not None:
            params["outputSchema"] = dict(req.output_schema)
        return params

    def output_tokens(self, req: LLMRequest) -> int:
        """La sortie que la passerelle réserve : Codex n'a pas de plafond, et son modèle réfléchit."""
        return max(int(req.max_tokens), THINKING_OUTPUT_TOKENS)

    # ── Appel ────────────────────────────────────────────────────────────

    async def complete(self, req: LLMRequest) -> LLMResponse:
        run = self._runs.get(req.call_id)
        try:
            if run is not None and self._answers(run, req):
                self._feed(run, req)
            else:
                if run is not None:
                    await self._stop(req.call_id)
                run = await self._start(req)
            return await self._next(req.call_id, run)
        except BaseException:
            await self._stop(req.call_id)
            raise

    def carries(self, req: LLMRequest) -> bool:
        """``req`` poursuit-elle une boucle dont la session est vivante ? Alors seuls ses nouveaux résultats partent :
        la passerelle ne mesure pas le reste du fil contre le budget (ADR 0142)."""
        run = self._runs.get(req.call_id)
        return run is not None and self._answers(run, req)

    def _answers(self, run: _Run, req: LLMRequest) -> bool:
        results = results_of(req.messages)
        return bool(run.handed) and bool(results) and {m.tool_call_id for m in results} >= set(run.handed)

    def _feed(self, run: _Run, req: LLMRequest) -> None:
        """Les résultats du lot rendus à Codex : tout de suite pour un appel qu'il attend, sinon dès qu'il le
        demandera. Le dernier mot du runtime accompagne le dernier résultat dans l'ordre écrit — celui que Codex
        demandera en dernier."""
        if run.reaper is not None:
            run.reaper.cancel()
            run.reaper = None
        got = {m.tool_call_id: m for m in results_of(req.messages) if m.tool_call_id in run.handed}
        closing = closing_word(req.messages)
        for i, call_id in enumerate(run.handed):
            m = got[call_id]
            content = f"{m.content}\n\n{closing}" if closing and i == len(run.handed) - 1 else m.content
            if call_id in run.asked:
                rpc, _, _ = run.asked.pop(call_id)
                self._answer(run, rpc, content, bool(m.is_error))
            else:
                run.ready[call_id] = (content, bool(m.is_error))
        run.handed = []

    async def _start(self, req: LLMRequest) -> _Run:
        if any(m.role == "tool" or m.tool_calls for m in req.messages):
            raise CodexError("une boucle d'outils commencée ailleurs (ou avant un redémarrage) ne se reprend pas dans "
                             "une nouvelle session de Codex")
        reason = self.holds(req.priority)
        if reason:
            raise CodexQuotaHeld(f"{reason} : appel de fond refusé pour préserver la réserve")
        run = _Run()
        self._runs[req.call_id] = run  # tout de suite : une erreur plus loin l'arrête entière
        cwd = CAGE_WORK
        if not self.caged:
            self._prepare_work_dir()
            run.workdir = Path(tempfile.mkdtemp(prefix="appel-", dir=self.work_dir))
            cwd = str(run.workdir)
        await self._spawn(run)
        account = await self._request(run, "account/read", {})
        if isinstance(account, Mapping) and account.get("account") is None and account.get("requiresOpenaiAuth"):
            raise CodexSignedOut("Codex n'est pas connecté dans son dossier : lance « mika codex login »")
        started = await self._request(run, "thread/start", self.thread_params(req, cwd))
        thread = started.get("thread") if isinstance(started, Mapping) else None
        run.thread = str(thread.get("id") or "") if isinstance(thread, Mapping) else ""
        run.model = str(started.get("model") or self.model) if isinstance(started, Mapping) else self.model
        if not run.thread:
            raise CodexError("Codex n'a pas ouvert de fil")
        turn = await self._request(run, "turn/start", self.turn_params(req, run.thread))
        turn = turn.get("turn") if isinstance(turn, Mapping) else None
        run.turn = str(turn.get("id") or "") if isinstance(turn, Mapping) else ""
        return run

    async def _spawn(self, run: _Run) -> None:
        """Lance Codex et se présente ; rend quand il est prêt à ouvrir un fil."""
        if not self.home.is_dir():
            raise CodexError(f"le dossier de Codex ({self.home}) n'existe pas : lance « mika codex login »")
        if self.caged:
            self._prepare_work_dir()  # avant la cage : son résolveur s'y range
        argv = self.command()
        run.proc = await asyncio.create_subprocess_exec(
            *argv, cwd=self.work_dir if self.caged else run.workdir, env=self.env(),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            start_new_session=True, limit=READ_LIMIT)
        run.tasks = [asyncio.create_task(self._read(run)), asyncio.create_task(self._drain_stderr(run))]
        hello = await self._request(run, "initialize", {
            "clientInfo": CLIENT, "capabilities": {"experimentalApi": True, "optOutNotificationMethods": list(QUIET)}})
        agent = str(hello.get("userAgent") or "") if isinstance(hello, Mapping) else ""
        found = re.search(r"/(\d+\.\d+\.\d+)", agent)
        run.version = found.group(1) if found else ""
        self._send(run, {"method": "initialized"})

    def _prepare_work_dir(self) -> None:
        """Le dossier des appels, privé (``0700``) ; un dossier tenu par un autre compte est refusé."""
        squatted = foreign_owner(self.work_dir)
        if squatted is not None:
            raise CodexError(f"le dossier des appels passe par {squatted}, qui appartient à un autre compte : rien n'y "
                             "est écrit (définis XDG_RUNTIME_DIR)")
        self.work_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        with contextlib.suppress(OSError):
            self.work_dir.chmod(0o700)

    async def _next(self, call_id: str, run: _Run) -> LLMResponse:
        while True:
            try:
                kind, value = await asyncio.wait_for(run.events.get(), self.turn_timeout_s)
            except TimeoutError:
                self._schedule_stop(call_id)
                raise CodexError(f"Codex n'a rien dit en {self.turn_timeout_s:.0f} s") from None
            if kind == "wake" or (kind == "call" and (value not in run.asked or value in run.settled)):
                continue
            if kind != "call":
                return self._ended(call_id, run, kind, value)
            ended = await self._gather(run)
            if ended is not None:  # Codex s'est arrêté pendant qu'on complétait le lot : c'est l'issue
                return self._ended(call_id, run, *ended)
            batch = self._batch(run)
            run.handed = [c for c, _, _ in batch]
            run.settled.update(run.handed)
            self._arm_reaper(call_id, run)
            usage, prompt = self._unreported(run)
            text = "\n\n".join(t for t, _ in run.passages)
            run.passages.clear()
            return LLMResponse(text, tuple(ToolCall(c, tool, args) for c, tool, args in batch), stop="tool_use",
                               usage=usage, model=run.model or self.model, prompt_tokens=prompt)

    async def _gather(self, run: _Run) -> tuple[str, Any] | None:
        """Attend la fin du message du modèle (les appels qu'il écrit encore rejoignent le lot) ; sans événements
        bruts, une courte fenêtre. Rend l'issue de Codex s'il s'arrête entre-temps."""
        loop = asyncio.get_running_loop()
        start = loop.time()
        while True:
            if not run.raw:
                wait = start + BATCH_WINDOW_S - loop.time()
            elif run.writing:
                wait = start + self.turn_timeout_s - loop.time()
            else:
                return None
            if wait <= 0:
                return None
            try:
                kind, value = await asyncio.wait_for(run.events.get(), wait)
            except TimeoutError:
                continue
            if kind not in ("wake", "call"):
                return kind, value

    @staticmethod
    def _batch(run: _Run) -> list[tuple[str, str, Mapping[str, Any]]]:
        """Le lot : ce que le message annonce et qui n'est pas encore rendu, dans l'ordre écrit, puis ce que Codex a
        demandé sans qu'on l'ait vu annoncé."""
        batch = [(c, tool, run.asked[c][2] if c in run.asked else args)
                 for c, tool, args in run.announced if c not in run.settled]
        known = {c for c, _, _ in batch}
        batch += [(c, tool, args) for c, (_, tool, args) in run.asked.items() if c not in run.settled and c not in known]
        return batch

    def _ended(self, call_id: str, run: _Run, kind: str, value: Any) -> LLMResponse:
        self._schedule_stop(call_id)
        if kind == "exit":
            raise CodexError(f"Codex s'est arrêté sans réponse (code {value}) : {run.stderr[-300:]}".strip())
        if kind == "native":
            raise CodexError(f"Codex a ouvert un de ses outils ({value}), qui devait rester coupé : session arrêtée")
        turn: Mapping[str, Any] = value if isinstance(value, Mapping) else {}
        status = str(turn.get("status") or "")
        if status == "interrupted":
            raise CodexError("le tour de Codex a été interrompu")
        if status != "completed":
            error = turn.get("error")
            raise _failure(error if isinstance(error, Mapping) else {})
        usage, prompt = self._unreported(run)
        return LLMResponse(_final(run.passages), stop="end", usage=usage, model=run.model or self.model,
                           prompt_tokens=prompt)

    # ── Parler à Codex ───────────────────────────────────────────────────

    def _send(self, run: _Run, message: Mapping[str, Any]) -> None:
        proc = run.proc
        if proc is None or proc.stdin is None or proc.stdin.is_closing():
            return
        proc.stdin.write((json.dumps(message, ensure_ascii=False) + "\n").encode())

    async def _request(self, run: _Run, method: str, params: Mapping[str, Any]) -> Any:
        rid = run.next_id
        run.next_id += 1
        future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        run.replies[rid] = future
        self._send(run, {"id": rid, "method": method, "params": params})
        try:
            return await asyncio.wait_for(future, HANDSHAKE_S)
        except TimeoutError:
            raise CodexError(f"Codex n'a pas répondu à « {method} » en {HANDSHAKE_S:.0f} s : "
                             f"{run.stderr[-300:]}".strip()) from None
        finally:
            run.replies.pop(rid, None)

    def _answer(self, run: _Run, rpc: Any, content: str, error: bool) -> None:
        self._send(run, {"id": rpc, "result": {"contentItems": [{"type": "inputText", "text": content}],
                                               "success": not error}})

    async def _read(self, run: _Run) -> None:
        """Lit Codex jusqu'au bout. Ne meurt jamais en silence : une ligne qu'on ne comprend pas est sautée, et la
        fin est **toujours** signalée (``exit``), les demandes en attente échouent."""
        assert run.proc is not None and run.proc.stdout is not None
        code: int | None = None
        try:
            while True:
                try:
                    line = await run.proc.stdout.readline()
                except ValueError:  # ligne au-delà de READ_LIMIT : le tampon est vidé, la suite se relit
                    log.warning("Codex : une ligne trop longue a été sautée")
                    continue
                if not line:
                    break
                try:
                    self._line(run, line)
                except Exception as exc:  # une forme inattendue ne tue pas la lecture
                    log.warning("Codex : ligne illisible sautée (%r)", exc)
            code = await run.proc.wait()
        finally:
            for future in run.replies.values():
                if not future.done():
                    future.set_exception(CodexError(f"Codex s'est arrêté (code {code}) : {run.stderr[-300:]}".strip()))
            run.events.put_nowait(("exit", code))

    def _line(self, run: _Run, line: bytes) -> None:
        try:
            msg = json.loads(line)
        except ValueError:
            return
        if not isinstance(msg, Mapping):
            return
        method = msg.get("method")
        params = msg.get("params") if isinstance(msg.get("params"), Mapping) else {}
        if method and "id" in msg:
            self._asked(run, msg["id"], str(method), params)
        elif "id" in msg:
            future = run.replies.get(msg["id"]) if isinstance(msg["id"], int) else None
            if future is None or future.done():
                return
            error = msg.get("error")
            if isinstance(error, Mapping):
                future.set_exception(CodexError(f"Codex refuse : {error.get('message') or error}"))
            else:
                future.set_result(msg.get("result"))
        elif method:
            self._notified(run, str(method), params)

    def _asked(self, run: _Run, rpc: Any, method: str, params: Mapping[str, Any]) -> None:
        """Une demande de Codex : un appel de nos outils (gardé pour le runtime, ou répondu s'il l'est déjà) ; tout
        le reste (une approbation, une question, un jeton) est refusé."""
        if method != "item/tool/call":
            self._send(run, {"id": rpc, "error": {"code": -32601, "message": "refusé"}})
            return
        call_id, tool = str(params.get("callId") or ""), str(params.get("tool") or "")
        if params.get("namespace") not in NAMESPACES or not call_id:
            self._answer(run, rpc, f"outil inconnu : {tool}", True)
            return
        if call_id in run.ready:
            content, error = run.ready.pop(call_id)
            self._answer(run, rpc, content, error)
            return
        run.asked[call_id] = (rpc, tool, _args(params.get("arguments")))
        run.events.put_nowait(("call", call_id))

    def _notified(self, run: _Run, method: str, params: Mapping[str, Any]) -> None:
        item = params.get("item") if isinstance(params.get("item"), Mapping) else {}
        if method == "rawResponseItem/completed":
            run.raw = True
            kind = item.get("type")
            if kind in WRITTEN or (kind == "message" and item.get("role") == "assistant"):
                run.writing = True
            if kind == "function_call" and item.get("namespace") in NAMESPACES and item.get("call_id"):
                run.announced.append((str(item["call_id"]), str(item.get("name") or ""), _args(item.get("arguments"))))
        elif method == "thread/tokenUsage/updated":
            self._note_usage(run, params.get("tokenUsage"))
            run.writing = False  # le message du modèle est fini : il en a rendu l'usage
        elif method == "item/completed" and item.get("type") == "agentMessage":
            text = str(item.get("text") or "")
            if text.strip():
                run.passages.append((text, str(item.get("phase") or "")))
        elif method == "item/started" and item.get("type") in NATIVE:
            run.events.put_nowait(("native", item.get("type")))
            return
        elif method == "account/rateLimits/updated":
            limits = params.get("rateLimits")
            self._note_quota(limits if isinstance(limits, Mapping) else {})
        elif method == "model/rerouted":
            run.model = str(params.get("toModel") or run.model)
        elif method == "turn/completed":
            turn = params.get("turn") if isinstance(params.get("turn"), Mapping) else {}
            if not run.turn or turn.get("id") in (None, run.turn):
                run.events.put_nowait(("done", turn))
            return
        elif method == "error":
            log.info("Codex : %s", str(params.get("error"))[:300])
        run.events.put_nowait(("wake", None))

    async def _drain_stderr(self, run: _Run) -> None:
        assert run.proc is not None and run.proc.stderr is not None
        while chunk := await run.proc.stderr.read(4096):
            run.stderr = (run.stderr + chunk.decode(errors="replace"))[-STDERR_KEPT:]

    # ── L'usage ──────────────────────────────────────────────────────────

    @staticmethod
    def _note_usage(run: _Run, usage: Any) -> None:
        """Le cumul de la session ; la plus grande entrée d'un seul appel au modèle depuis le dernier rendu. Codex
        redit parfois le même cumul : seul un cumul qui bouge compte."""
        if not isinstance(usage, Mapping):
            return
        total, last = usage.get("total"), usage.get("last")
        now = (_n(total, "inputTokens"), _n(total, "cachedInputTokens"), _n(total, "outputTokens"))
        if now != run.total:
            run.total = now
            run.peak = max(run.peak, _n(last, "inputTokens"))

    @staticmethod
    def _unreported(run: _Run) -> tuple[Usage, int]:
        """L'usage pas encore rendu (l'entrée hors cache, le cache lu à part) et la plus grande entrée d'un seul appel
        (``LLMResponse.prompt_tokens``)."""
        inp, cached, out = (a - b for a, b in zip(run.total, run.reported, strict=True))
        run.reported, peak, run.peak = run.total, run.peak, 0
        return Usage(input_tokens=max(0, inp - cached), output_tokens=out, cache_read=cached), peak

    # ── Quota de l'abonnement ────────────────────────────────────────────

    def _note_quota(self, limits: Mapping[str, Any]) -> None:
        """Ses deux fenêtres (``primary``, ``secondary``), nommées par leur durée ; une forme qui changerait ne casse
        jamais la lecture."""
        noted = False
        for key in ("primary", "secondary"):
            w = limits.get(key)
            if not isinstance(w, Mapping) or not isinstance(w.get("usedPercent"), (int, float)):
                continue
            window = _window(w.get("windowDurationMins")) or key
            resets = w.get("resetsAt")
            self.quota[window] = QuotaReading(window, float(w["usedPercent"]) / 100,
                                              int(resets) if isinstance(resets, (int, float)) else 0)
            noted = True
        if noted:
            try:
                self._prepare_work_dir()
                save_readings(self.work_dir / QUOTA_FILE, self.quota)
            except (OSError, CodexError) as exc:
                log.warning("Codex : relevé du quota non gardé (%s)", type(exc).__name__)

    def _load_quota(self) -> dict[str, QuotaReading]:
        """Le relevé gardé au dernier démarrage (vide : aucun, illisible, ou un dossier tenu par un autre compte)."""
        if foreign_owner(self.work_dir) is not None:
            return {}
        return load_readings(self.work_dir / QUOTA_FILE)

    def holds(self, priority: int) -> str:
        """Un appel à cette priorité serait-il refusé d'avance (``CodexQuotaHeld``) ? La raison en mots, « » : il
        passerait. La conversation (priorité 0) passe toujours."""
        return quota_hold(self.quota, self.quota_ceiling, priority)

    def status(self) -> dict[str, Any]:
        return {"sessions": len(self._runs),
                "quota": {q.window: round(q.utilization, 3)
                          for q in sorted(live_readings(self.quota), key=lambda q: q.window)}}

    def release(self, call_id: str) -> None:
        """La boucle ``call_id`` est finie : la session, si elle attend encore un résultat d'outil, est arrêtée."""
        if call_id in self._runs:
            self._schedule_stop(call_id)

    # ── Sans fil : ce qu'il dit de lui ───────────────────────────────────

    @contextlib.asynccontextmanager
    async def _bare(self) -> AsyncIterator[_Run]:
        """Codex lancé et présenté, sans fil ouvert ; arrêté à la sortie."""
        key = f"__seul__{id(object())}"
        run = _Run()
        self._runs[key] = run
        try:
            if not self.caged:
                self._prepare_work_dir()
                run.workdir = Path(tempfile.mkdtemp(prefix="appel-", dir=self.work_dir))
            await self._spawn(run)
            yield run
        finally:
            await self._stop(key)

    async def about(self) -> dict[str, Any]:
        """Sa version et sa connexion (le type de compte et l'offre, jamais l'adresse)."""
        async with self._bare() as run:
            got = await self._request(run, "account/read", {})
        account = got.get("account") if isinstance(got, Mapping) else None
        return {"version": run.version,
                "connexion": str(account.get("type") or "") if isinstance(account, Mapping) else "",
                "offre": str(account.get("planType") or "") if isinstance(account, Mapping) else ""}

    async def models(self) -> list[str]:
        """Les modèles que propose son compte (ceux qu'il ne cache pas)."""
        async with self._bare() as run:
            got = await self._request(run, "model/list", {})
        rows = got.get("data") if isinstance(got, Mapping) else None
        return [str(m.get("model") or m.get("id")) for m in rows or ()
                if isinstance(m, Mapping) and not m.get("hidden") and (m.get("model") or m.get("id"))]

    # ── Arrêt ────────────────────────────────────────────────────────────

    def _arm_reaper(self, call_id: str, run: _Run) -> None:
        if run.reaper is not None:
            run.reaper.cancel()
        run.reaper = asyncio.get_running_loop().call_later(self.idle_s, self._schedule_stop, call_id)

    def _schedule_stop(self, call_id: str) -> None:
        task = asyncio.get_running_loop().create_task(self._stop(call_id))
        task.add_done_callback(lambda t: t.cancelled() or t.exception())

    async def _stop(self, call_id: str) -> None:
        run = self._runs.pop(call_id, None)
        if run is None:
            return
        if run.reaper is not None:
            run.reaper.cancel()
        for future in run.replies.values():
            future.cancel()
        proc = run.proc
        if proc is not None and proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGTERM)
            try:
                await asyncio.wait_for(asyncio.shield(proc.wait()), 3.0)
            except TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
                await proc.wait()
        for task in run.tasks:
            task.cancel()
        if run.workdir is not None:
            shutil.rmtree(run.workdir, ignore_errors=True)

    async def aclose(self) -> None:
        for call_id in list(self._runs):
            await self._stop(call_id)


def _tool(t: ToolDecl) -> dict[str, Any]:
    """Un outil du runtime en outil dynamique : en main dans ``mika``, à la demande dans ``mika_plus``."""
    out: dict[str, Any] = {"name": t.name, "description": t.description, "inputSchema": dict(t.schema),
                           "namespace": DEFERRED if t.deferred else CORE}
    if t.deferred:
        out["deferLoading"] = True
    return out


def _args(raw: Any) -> Mapping[str, Any]:
    """Les arguments d'un appel ; ce qui n'est pas un objet JSON est rendu tel quel sous ``RAW_ARGS_KEY`` (l'appel
    est refusé au modèle, jamais exécuté avec des défauts)."""
    if isinstance(raw, Mapping):
        return raw
    if isinstance(raw, str):
        try:
            value = json.loads(raw)
        except ValueError:
            return {RAW_ARGS_KEY: raw}
        return value if isinstance(value, Mapping) else {RAW_ARGS_KEY: raw}
    return {RAW_ARGS_KEY: json.dumps(raw)}


def _final(passages: Sequence[tuple[str, str]]) -> str:
    """La réponse d'un tour : les messages que le modèle marque comme sa réponse, s'il en marque ; sinon ses
    passages, un préambule court écarté (``cli_session.answer``)."""
    marked = [t for t, phase in passages if phase == "final_answer"]
    if marked:
        return "\n\n".join(marked)
    texts = [t for t, _ in passages]
    if len(texts) <= 1:
        return texts[0] if texts else ""
    return answer(["\n\n".join(texts[:-1]), texts[-1]], texts[-1])


def _failure(error: Mapping[str, Any]) -> CodexError:
    """Un tour en échec, en mots : la limite de l'abonnement, une session expirée, un fil trop long."""
    info = error.get("codexErrorInfo")
    code = info if isinstance(info, str) else next(iter(info), "") if isinstance(info, Mapping) else ""
    message = str(error.get("message") or "").strip()
    if code == "usageLimitExceeded":
        return CodexQuotaReached(f"l'abonnement ChatGPT a atteint sa limite d'usage : {message}".rstrip(" :"))
    if code == "unauthorized":
        return CodexSignedOut("Codex n'est pas connecté, ou sa session a expiré : lance « mika codex login »")
    if code == "contextWindowExceeded":
        return CodexError(f"le fil dépasse la fenêtre du modèle : {message}".rstrip(" :"))
    return CodexError(f"Codex a échoué ({code or 'erreur'}) : {message}".rstrip(" :"))


def _window(minutes: Any) -> str:
    """Une fenêtre de l'abonnement par sa durée (« 5 h », « 7 j ») ; vide si elle n'est pas dite."""
    if not isinstance(minutes, int) or minutes <= 0:
        return ""
    if minutes % 1440 == 0:
        return f"{minutes // 1440} j"
    if minutes % 60 == 0:
        return f"{minutes // 60} h"
    return f"{minutes} min"


def _n(usage: Any, key: str) -> int:
    value = usage.get(key, 0) if isinstance(usage, Mapping) else 0
    return value if isinstance(value, int) else 0


def _in_system(path: Path) -> bool:
    real = path.resolve()
    return any(real.is_relative_to(Path(d).resolve()) for d in cage.SYSTEM_DIRS if Path(d).exists())


def _interpreter(path: Path) -> Path | None:
    """L'interpréteur d'un script (``#!/usr/bin/env node`` → ``node`` trouvé dans le ``PATH`` de la cage) ; ``None``
    pour un binaire."""
    try:
        with path.open("rb") as f:
            head = f.readline(256)
    except OSError:
        return None
    if not head.startswith(b"#!"):
        return None
    parts = head[2:].decode(errors="replace").split()
    if not parts:
        return None
    if Path(parts[0]).name == "env":
        name = next((p for p in parts[1:] if not p.startswith("-")), "")
        found = shutil.which(name, path=CAGE_PATH) if name else None
        return Path(found) if found else Path(name or parts[0])
    return Path(parts[0])
