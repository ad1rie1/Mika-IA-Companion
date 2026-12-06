"""Le terminal web (ADR 0331, 0333, 0334) : un WebSocket de ``/api/moi/serveurs`` — ``/api/moi/serveurs/terminal``,
une session SSH par connexion (un onglet du client). Le contrat de ses trames : ``docs/protocole-moi/serveurs/
terminal.md``.

Pourquoi un WebSocket à lui, et pas la connexion du chat (``/ws``) : un terminal est un flux d'octets par onglet,
interactif ; sur la connexion du chat, un écran bavard retarderait ses trames, et fermer un onglet ne fermerait pas sa
session. Il est sous ``/api/moi`` parce que le domaine porte ses routes (ADR 0310 : le transport web ne nomme aucun
domaine).

- **Qui** : un navigateur par sa session et une ``Origin`` du client web (un cookie sans ``Origin`` ne vaut rien),
  l'application du téléphone par son jeton (sans ``Origin``, un jeton de téléphone : les autres clients natifs ne font
  que lire). En http hors du réseau local, refusé avant tout (403 ``insecure_transport``), comme le coffre. Au plus
  ``OPEN_MAX`` terminaux par personne, ceux qui attendent leur premier geste ou leur connexion compris.
- **Ouvrir** (``open``) : une machine qu'elle a (la sienne, ou partagée), un de ses comptes (``reach.person_accounts``),
  une de ses routes (la route serveur, ou un rebond par une machine où elle a un compte) ; le serveur s'authentifie
  seul, par le secret du compte (``Hands.login`` : l'usage s'inscrit à l'historique de l'entrée, à son nom).
- **La clé d'hôte** : inconnue ou changée, elle est rangée « à confirmer » et montrée (``host_key``) ; rien ne va plus
  loin tant que le propriétaire de la machine ne la confirme pas — telle qu'elle a été vue (ADR 0331 : ses secrets ne
  partent que vers l'hôte qu'il a confirmé). Un partage, même Administrer, la voit « à confirmer par » lui.
- **L'écran** : ce que la machine affiche part au client et à l'enregistrement, masqué par les secrets des comptes et
  les valeurs injectées ; les frappes ne s'enregistrent jamais. Une commande se **repère** à l'écran quand la ligne
  tapée revient (``Spotter``) : rangée (``reperee``) et marquée dans l'enregistrement, masquée.
- **Injecter** : le serveur tape une entrée du coffre qu'elle peut utiliser ; la valeur ne passe jamais par le
  navigateur (son écho est masqué), l'enregistrement n'en garde que le nom.
- **Mika** : la session est tenue au registre ``bastion_sessions`` (``hold`` avec le panneau et le repère, ``release``
  à la fermeture) ; ce qu'elle lance en rebond arrive au panneau (``panel``), ses demandes d'accord qui passent par
  cette session aussi (``accords`` : la carte se décide par ``POST …/accords/<id>/decider``, ou dans le chat).
  « Couper Mika » (``mika``) la lui retire et refuse ce qu'elle attendait par là ; la rendre la lui rouvre.
- **Fermer** : le shell qui finit, le client qui ferme, le propriétaire de la machine (``POST …/sessions/<s>/fermer``),
  un compte ou un jeton révoqué, l'arrêt du serveur ; et l'accès qui tombe : un partage retiré ou quitté, son compte
  parti, le réseau local refermé sous elle (chaque écriture de la base du bastion revérifie les terminaux des machines
  touchées), sa session web finie ou déconnectée (revérifiée toutes les ``CHECK_S``). Elle se ferme dans la base (ses
  codes, qui, pourquoi) ; Mika perd son rebond, ce qu'elle y attendait est refusé.
"""

from __future__ import annotations

import asyncio
import codecs
import contextlib
import json
import logging
import re
from collections.abc import Awaitable, Callable, Iterable
from typing import Any, TypeVar

from starlette.responses import JSONResponse
from starlette.routing import WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from mika.adapters.ssh.recorder import Recorder
from mika.adapters.web.accounts import CLIENT_MOBILE, CREDENTIAL_CHECK_S
from mika.adapters.web.hub import WS_UNAUTHORIZED
from mika.adapters.web.session import SESSION_COOKIE, native_token
from mika.app.domains.bastion.api.read import accord_json, names_of
from mika.app.domains.bastion.hands import VIA, Refusal
from mika.app.domains.bastion.reach import access_of, local_ok, name_of, person_accounts
from mika.app.domains.vault.reach import INSECURE, INSECURE_SAID, can_use, secure_transport
from mika.app.domains.vault.reach import access_of as entry_access
from mika.app.me.api import PREFIX, Call, MeApiBase, me_of
from mika.contracts import runtime as rt
from mika.contracts.bastion import CAPABILITIES, OWNER, REACH_ALL, REACH_PRIVATE, StreamMask, masked
from mika.ports.bastion import (
    AUTH_FAILED,
    HOST_KEY_CHANGED,
    HOST_KEY_UNKNOWN,
    HOST_KEY_WORDS,
    LEVEL_WORDS,
    NO_ACCOUNT,
    NO_LOGIN,
    NO_SSH,
    ROUTE_REFUSED,
    SPOTTED,
    TERMINAL,
    UNREACHABLE,
    BastionError,
    CommandDraft,
    Machine,
    PanelLine,
    SessionDraft,
    jump_of,
    person_key,
)
from mika.ports.changes import SERVERS
from mika.ports.ssh import ROUTE_SERVER, TERM, AuthFailed, RouteRefused, SshError, SshMissing, Unreachable
from mika.ports.vault import KEY, KIND_WORDS, LOGIN, SENT, Act, VaultError
from mika.runtime import decisions
from mika.vocab.ownership import OWNED

log = logging.getLogger("mika.bastion")

T = TypeVar("T")

PATH = "/serveurs/terminal"
#: des terminaux ouverts par personne, au plus
OPEN_MAX = 8
#: le premier geste (``open``) arrive en ce délai (s) ; une clé d'hôte se confirme en ce délai (s)
OPEN_WAIT_S, HOST_KEY_WAIT_S = 30.0, 300.0
#: une clé d'hôte se redemande au plus tant de fois par ouverture (la cible, puis le rebond)
HOST_KEY_TRIES = 3
#: le flux se tait depuis tant (s) : le masque rend ce qui ne peut plus commencer un secret (une invite ne reste pas
#: en attente) ; ce qui pourrait en commencer un attend encore jusqu'à ``SETTLE_S`` (un lien lent coupe une valeur)
QUIET_S, SETTLE_S = 0.03, 1.0
#: les secrets des comptes de la machine se relisent au coffre au plus tous les tant (µs) : une valeur changée
#: depuis l'ouverture est masquée elle aussi
REFRESH_US = 5_000_000
#: une trame du client fait au plus (caractères) ; un écran, au plus (colonnes, lignes)
FRAME_MAX, COLS_MAX, ROWS_MAX = 65_536, 500, 300
#: les trames du client en attente d'être lues, au plus (au-delà, on cesse de lire : le client attend)
INCOMING_MAX = 64
#: la session web ou le jeton de chaque terminal se revérifient tous les tant (s), comme ceux du chat
CHECK_S = CREDENTIAL_CHECK_S
#: ce que le réseau local laisse joindre, du moins au plus (``contracts/bastion.py::local_reach``)
_REACH_RANK = {REACH_PRIVATE: 1, REACH_ALL: 2}
#: ce qu'une ligne du panneau de Mika montre au plus de sa sortie (caractères)
PANEL_OUTPUT = 4000
#: les sortes d'entrées que l'on injecte : celles qui ont une valeur à taper (pas une clé SSH, ni une note)
INJECTABLE = (LOGIN, KEY)
#: ce qui a changé une demande d'accord (le journal : proposée, décidée, faite)
_EFFECTS = {rt.EFFECT_PROPOSED.name, rt.EFFECT_RESOLVED.name, rt.EFFECT_EXECUTED.name}
#: pourquoi une session se ferme, tel que la base le garde
CLOSED_BY_CLIENT, CLOSED_BY_SHELL, CLOSED_BY_SERVER = "terminal fermé", "fin du shell", "serveur arrêté"
#: l'accès qui tombe sous un terminal ouvert : sa session web, son jeton, la machine, son partage ou son compte, le
#: réseau local
CLOSED_SIGNED_OUT, CLOSED_TOKEN, CLOSED_GONE = "compte déconnecté", "jeton révoqué", "machine supprimée"
CLOSED_ACCESS, CLOSED_LOCAL = "accès retiré", "réseau local refermé"
#: les refus du terminal qui ne sont pas ceux de ses mains : une machine qu'elle n'a pas, trop de terminaux, une
#: première trame qui n'ouvre rien, une entrée qui ne s'injecte pas, une empreinte qui n'est pas celle montrée
UNKNOWN_MACHINE, TOO_MANY, UNREADABLE, BAD_ENTRY, BAD_FINGERPRINT = "machine", "trop", "illisible", "entree", "empreinte"

#: ce que dit chaque refus, au client (sans secret)
REFUSED_SAID = {
    UNKNOWN_MACHINE: "Cette machine n'existe pas, ou elle n'est pas à toi.",
    NO_ACCOUNT: "Ce compte n'est pas à toi sur cette machine.",
    ROUTE_REFUSED: "Cette route n'est pas permise (une adresse du réseau local s'ouvre par un opérateur ; un rebond "
                   "demande un compte sur la machine du rebond).",
    HOST_KEY_UNKNOWN: "La clé d'hôte de cette machine est à confirmer par son propriétaire.",
    HOST_KEY_CHANGED: "La clé d'hôte de cette machine a changé : la connexion est refusée tant que son propriétaire "
                      "ne l'a pas confirmée.",
    UNREACHABLE: "La machine ne répond pas.",
    AUTH_FAILED: "La machine a refusé le compte.",
    NO_LOGIN: "L'entrée du coffre de ce compte n'a pas d'identifiant utilisable (vide, ou déjà celui d'un autre "
              "compte de la machine) : corrige-le dans le coffre.",
    NO_SSH: "Le client SSH n'est pas installé sur ce serveur.",
    TOO_MANY: f"Tu as déjà {OPEN_MAX} terminaux ouverts.",
    UNREADABLE: "La première trame ouvre la session (open).",
}


class Closed(Exception):
    """Le terminal se ferme (le client, le shell, le propriétaire, un compte révoqué, le serveur) : pourquoi, par
    qui."""

    def __init__(self, reason: str, by: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.by = by


class HostKeyAsked(Exception):
    """Une clé d'hôte à confirmer en route : la machine (la cible, ou celle du rebond), son code, l'empreinte vue."""

    def __init__(self, machine: Machine, code: str, fingerprint: str) -> None:
        super().__init__(code)
        self.machine = machine
        self.code = code
        self.fingerprint = fingerprint


def refusal_of(exc: BaseException) -> str:
    """Le code d'un refus de se connecter."""
    if isinstance(exc, Refusal):
        return exc.code
    if isinstance(exc, SshMissing):
        return NO_SSH
    if isinstance(exc, RouteRefused):
        return ROUTE_REFUSED
    if isinstance(exc, AuthFailed):
        return AUTH_FAILED
    return UNREACHABLE


# ── repérer les commandes à l'écran ─────────────────────────────────────────

#: une séquence d'échappement : CSI (``ESC [ … lettre``), OSC (``ESC ] … BEL``), ou à deux caractères
_ESCAPE = re.compile(r"\x1b(?:\[([0-9;?]*)[ -/]*([@-~])|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])")
#: l'écran alterné (un éditeur, ``less``) : rien ne s'y repère
_ALT = re.compile(r"\x1b\[\?(?:1049|1047|47)([hl])")
LINE_MAX = 4000


class Spotter:
    """Repère une commande tapée : quand la ligne tapée revient à l'écran (le saut de ligne qui suit Entrée), ce que
    la ligne affiche après l'invite (ce qu'elle montrait à la première frappe). Un modèle de curseur suffit à une
    ligne que le shell réécrit (retour chariot, effacement, flèches) ; l'écran alterné ne repère rien, ni une ligne
    sans écho (un mot de passe tapé)."""

    def __init__(self) -> None:
        self.line: list[str] = []
        self.col = 0
        self.prompt: str | None = None
        #: l'invite de la dernière ligne repérée : celle d'une ligne tapée d'avance (avant que l'écran ait rendu la
        #: précédente), où l'on ne sait pas où elle commence
        self.last = ""
        self.entered = 0
        self.alt = False

    def typed(self, data: str) -> None:
        """Ce que la personne tape (jamais gardé) : où commence sa ligne, et ses Entrée. Tapé d'avance (une Entrée
        pas encore revenue à l'écran), sa ligne n'a pas encore commencé : son invite sera la dernière connue."""
        for ch in data:
            if ch == "\x03":  # Ctrl-C : la ligne est abandonnée
                self.entered = 0
                continue
            if self.prompt is None and not self.entered:
                self.prompt = "".join(self.line)
            if ch in "\r\n":
                self.entered += 1

    def seen(self, text: str) -> list[str]:
        """Ce que l'écran montre (masqué) : les commandes repérées."""
        out: list[str] = []
        pos = 0
        for found in _ESCAPE.finditer(text):
            self._plain(text[pos:found.start()], out)
            alt = _ALT.fullmatch(found.group(0))
            if alt is not None:
                self.alt = alt.group(1) == "h"
            elif found.group(2):
                self._escape(found.group(1) or "", found.group(2))
            pos = found.end()
        self._plain(text[pos:], out)
        return out

    def _escape(self, params: str, final: str) -> None:
        n = int(params) if params.isdigit() else 1
        if final == "K":  # effacer jusqu'au bout de la ligne (0), toute la ligne (2)
            if params in ("", "0"):
                del self.line[self.col:]
            elif params == "2":
                self.line, self.col = [], 0
        elif final == "D":
            self.col = max(0, self.col - n)
        elif final == "C":
            self.col = min(len(self.line), self.col + n)
        elif final == "P":  # supprimer des caractères
            del self.line[self.col:self.col + n]
        elif final == "@":  # insérer des blancs
            self.line[self.col:self.col] = [" "] * n

    def _plain(self, text: str, out: list[str]) -> None:
        for ch in text:
            if ch == "\n":
                if self.entered and not self.alt:
                    shown = "".join(self.line)
                    prompt = self.prompt if self.prompt is not None else self.last
                    command = (shown[len(prompt):] if shown.startswith(prompt) else shown).strip()
                    if command:
                        out.append(command)
                    self.entered -= 1
                    self.last = prompt
                self.line, self.col, self.prompt = [], 0, None
            elif ch == "\r":
                self.col = 0
            elif ch in "\x08\x7f":
                self.col = max(0, self.col - 1)
            elif ch >= " ":
                if self.col < len(self.line):
                    self.line[self.col] = ch
                else:
                    self.line.append(ch)
                self.col += 1
                if len(self.line) > LINE_MAX:
                    del self.line[:-LINE_MAX]
                    self.col = min(self.col, len(self.line))


# ── le registre des terminaux ouverts ───────────────────────────────────────


class Terminals:
    """Les terminaux ouverts du serveur (un état d'exécution, en mémoire), par leur session : ce que le propriétaire
    d'une machine ferme, ce qu'un compte ou un jeton révoqué ferme, ce que l'arrêt du serveur ferme. Fermer attend
    que le terminal ait fini de se fermer (la base dit la session fermée).

    Une place se prend dès la connexion (``join`` : ``OPEN_MAX`` par personne, ceux qui s'ouvrent encore compris) et se
    rend à la fermeture. L'accès se revérifie (``recheck``) : à chaque écriture de la base du bastion sur une machine
    (``changed``, branché par ``watch``), et toutes les ``CHECK_S`` avec la session web ou le jeton (``start``)."""

    def __init__(self) -> None:
        self._open: dict[int, Terminal] = {}
        #: tous ceux qui ont une place, ouverts ou en train de s'ouvrir
        self._live: set[Terminal] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        #: les machines à revérifier (``None`` dedans : toutes), en attente de leur tâche
        self._pending: set[int | None] = set()
        self._tasks: set[asyncio.Task[Any]] = set()
        self._ticker: asyncio.Task[None] | None = None

    def join(self, terminal: Terminal) -> bool:
        """Une place pour ce terminal, dès sa connexion ; ``False`` : sa personne en a déjà ``OPEN_MAX``."""
        if self.count(terminal.me) >= OPEN_MAX:
            return False
        self._live.add(terminal)
        self.start()
        return True

    def add(self, terminal: Terminal) -> None:
        self._open[terminal.session] = terminal
        self._live.add(terminal)

    def remove(self, terminal: Terminal) -> None:
        self._live.discard(terminal)
        if self._open.get(terminal.session) is terminal:
            del self._open[terminal.session]

    def count(self, person: str) -> int:
        return sum(1 for t in self._live if t.me == person)

    # ── l'accès qui tombe ──
    async def recheck(self, machines: Iterable[int] | None = None, *, credentials: bool = False) -> int:
        """Les terminaux ouverts sur ces machines (ou qui y rebondissent ; ``None`` : tous) dont l'accès est tombé se
        ferment, en disant pourquoi (``Terminal.lost``) ; ``credentials`` : leur session web ou leur jeton aussi.
        Rend combien."""
        wanted = None if machines is None else set(machines)
        found = [t for t in list(self._open.values())
                 if wanted is None or t.machine_id in wanted or t.jump_id in wanted]
        n = 0
        for t in found:
            why = await t.lost(credentials=credentials)
            if why:
                await t.shut(why)
                n += 1
        return n

    def watch(self, store: Any) -> None:
        """Écouter la base du bastion : chaque écriture validée revérifie les terminaux des machines qu'elle touche."""
        store.on_change(self.changed)

    def changed(self, change: Any) -> None:
        """Une écriture validée de la base (dans le fil qui l'a faite) : ses machines se revérifient, sur la boucle."""
        loop = self._loop
        if loop is None or not self._open or getattr(change, "topic", "") != SERVERS:
            return
        keys = [int(k) for k in getattr(change, "keys", ()) if str(k).isdigit()]
        with contextlib.suppress(RuntimeError):  # la boucle est fermée : il n'y a plus rien à fermer
            loop.call_soon_threadsafe(self._soon, keys)

    def _soon(self, keys: list[int]) -> None:
        idle = not self._pending
        self._pending.update(keys or [None])
        if idle:
            self._keep(asyncio.ensure_future(self._drain()))

    async def _drain(self) -> None:
        await asyncio.sleep(0)  # les écritures de ce tour d'abord : une seule revérification
        keys, self._pending = self._pending, set()
        try:
            await self.recheck(None if None in keys else {k for k in keys if k is not None})
        except Exception as exc:  # noqa: BLE001 — une base en panne : la revérification suivante reprendra
            log.warning("bastion : la revérification des terminaux a échoué : %r", exc)

    def _keep(self, task: asyncio.Task[Any]) -> None:
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def start(self) -> None:
        """Sur la boucle : la revérification régulière (sessions web et jetons, réglages du réseau local)."""
        self._loop = asyncio.get_running_loop()
        if self._ticker is None or self._ticker.done():
            self._ticker = asyncio.ensure_future(self._tick())

    async def _tick(self) -> None:
        while True:
            await asyncio.sleep(CHECK_S)
            try:
                await self.recheck(credentials=True)
            except Exception as exc:  # noqa: BLE001 — une lecture impossible ne ferme personne : on revérifiera
                log.warning("bastion : la revérification des terminaux a échoué : %r", exc)

    def sessions(self) -> list[int]:
        return sorted(self._open)

    async def close(self, session: int, *, by: str = "", reason: str = "") -> bool:
        """Fermer le terminal de cette session (``False`` : aucun ne la tient)."""
        terminal = self._open.get(session)
        if terminal is None:
            return False
        await terminal.shut(reason or "fermée", by)
        return True

    async def _close_all(self, which: Callable[[Terminal], bool], reason: str, by: str = "") -> int:
        found = [t for t in list(self._open.values()) if which(t)]
        for t in found:
            await t.shut(reason, by)
        return len(found)

    async def close_machine(self, machine: int, *, by: str = "", reason: str = "") -> int:
        """Les terminaux sur cette machine, ou qui y rebondissent (elle est supprimée)."""
        return await self._close_all(lambda t: machine in (t.machine_id, t.jump_id), reason, by)

    async def revoked(self, account_id: int) -> None:
        """Les sessions web d'un compte ne valent plus : ses terminaux se ferment."""
        await self._close_all(lambda t: t.account_id == account_id, CLOSED_SIGNED_OUT)

    async def token_revoked(self, token_id: int) -> None:
        """Le jeton d'un téléphone est révoqué : ses terminaux se ferment."""
        await self._close_all(lambda t: bool(t.token_id) and t.token_id == token_id, CLOSED_TOKEN)

    async def stop(self) -> None:
        ticker, self._ticker = self._ticker, None
        for task in [*([ticker] if ticker is not None else []), *self._tasks]:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await self._close_all(lambda t: True, CLOSED_BY_SERVER)


# ── un terminal ─────────────────────────────────────────────────────────────


def _int(frame: dict[str, Any], key: str, default: int = 0) -> int:
    raw = frame.get(key, default)
    return raw if isinstance(raw, int) and not isinstance(raw, bool) else default


class Terminal:
    """Une session SSH ouverte par une personne, de son ouverture à sa fermeture (le module le dit)."""

    def __init__(self, websocket: WebSocket, api: MeApiBase, account: Any, token_id: int) -> None:
        self.ws = websocket
        self.kernel = api.kernel
        self.account_id = account.id
        self.token_id = token_id
        self.handle = account.handle
        # ce que lisent les formes de l'API (un nom, une carte d'accord) : un ``Call`` sur la connexion
        self.call = Call(websocket, me_of(self.kernel.mind.frame(), account), self.kernel, {}, api)  # type: ignore[arg-type]
        self.me = person_key(self.call.me.person)
        # ce qui l'a ouvert, revérifié tant qu'il vit (``lost``) : son jeton, sinon sa session web
        self.accounts = api.accounts
        self._token = native_token(websocket.headers) if token_id else ""
        self._cookie = "" if token_id else str(websocket.cookies.get(SESSION_COOKIE) or "")
        ports = self.kernel.ports
        self.store = ports.get("bastion")
        self.hands = ports.get("bastion_hands")
        self.registry = ports.get("bastion_sessions")
        self.terminals: Terminals | None = ports.get("bastion_terminals")
        self.vault = ports.get("vault")
        self.session = self.machine_id = self.jump_id = 0
        #: le compte de la machine et celui du rebond ; ce que le réseau local laissait joindre à l'ouverture, et pour
        #: quelle machine (celle du rebond, s'il y en a un)
        self.ssh_account = self.jump_account = 0
        self._local, self._local_machine = "", 0
        self.machine: Machine | None = None
        self.cols, self.rows = 80, 24
        self.mask = StreamMask()
        self._hiding: tuple[Machine, ...] = ()
        self._refreshed = 0
        self.spotter = Spotter()
        self.recorder: Recorder | None = None
        self.shell: Any = None
        self.conns: list[Any] = []
        self._send_lock = asyncio.Lock()
        self._tasks: set[asyncio.Task[Any]] = set()
        self._incoming: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue(maxsize=INCOMING_MAX)
        self._stop = asyncio.Event()
        self._done = asyncio.Event()
        self._closing: Closed | None = None
        self._accords: tuple[tuple[int, str], ...] | None = None

    # ── envoyer, recevoir ──
    async def send(self, frame: dict[str, Any]) -> None:
        async with self._send_lock:
            with contextlib.suppress(WebSocketDisconnect, RuntimeError, OSError):
                await self.ws.send_text(json.dumps(frame, ensure_ascii=False))

    def _spawn(self, coro: Awaitable[Any]) -> None:
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def error(self, code: str, message: str = "") -> None:
        await self.send({"type": "error", "code": code, "message": message or REFUSED_SAID.get(code, "Refusé.")})

    async def _receive(self) -> None:
        """Les trames du client, rangées pour qui les attend ; ``None`` : il est parti."""
        try:
            while True:
                message = await self.ws.receive()
                if message["type"] == "websocket.disconnect":
                    return
                text = message.get("text")
                if not isinstance(text, str) or len(text) > FRAME_MAX:
                    continue
                try:
                    frame = json.loads(text)
                except ValueError:
                    continue
                if isinstance(frame, dict) and isinstance(frame.get("type"), str):
                    await self._incoming.put(frame)  # pleine (une connexion SSH en cours) : on cesse de lire
        except (WebSocketDisconnect, RuntimeError, OSError):
            return
        finally:
            while self._incoming.full():  # il est parti : ce qui restait à lire ne sert plus
                self._incoming.get_nowait()
            self._incoming.put_nowait(None)

    async def _next(self, timeout_s: float | None = None) -> dict[str, Any]:
        """La trame suivante du client ; ``Closed`` s'il est parti, ferme, ou se tait trop longtemps."""
        try:
            frame = await asyncio.wait_for(self._incoming.get(), timeout_s)
        except TimeoutError:
            raise Closed("sans réponse") from None
        if frame is None or frame.get("type") == "close":
            raise Closed(CLOSED_BY_CLIENT)
        return frame

    async def _until(self, work: Awaitable[T]) -> T:
        """Un travail, que la fermeture de l'extérieur (``shut``) interrompt : ``Closed``."""
        task = asyncio.ensure_future(work)
        stopper = asyncio.ensure_future(self._stop.wait())
        try:
            await asyncio.wait({task, stopper}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            stopper.cancel()
            if not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):  # ce qu'il laisse : on ferme
                    await task
        if not task.cancelled():
            return task.result()  # son résultat, ou ce qu'il a levé
        raise self._closing or Closed(CLOSED_BY_SERVER)

    def _size(self, frame: dict[str, Any]) -> None:
        self.cols = max(2, min(COLS_MAX, _int(frame, "cols", self.cols)))
        self.rows = max(2, min(ROWS_MAX, _int(frame, "rows", self.rows)))

    # ── ouvrir ──
    def _pick(self, frame: dict[str, Any]) -> tuple[Machine, Any, str, Machine | None, Any]:
        """La machine, le compte, la route — et, par rebond, la machine et le compte du rebond ; ``Refusal`` sinon."""
        machine = self.store.machine(_int(frame, "machine"))
        if machine is None or not access_of(self.store, machine, self.me):
            raise Refusal(UNKNOWN_MACHINE)
        accounts = person_accounts(self.store, machine, self.me)
        wanted = _int(frame, "account")
        account = next((a for a in accounts if a.id == wanted), None) if wanted else \
            (accounts[0] if len(accounts) == 1 else None)
        if account is None:
            raise Refusal(NO_ACCOUNT)
        route = str(frame.get("route") or "") or (ROUTE_SERVER if ROUTE_SERVER in machine.routes else machine.routes[0])
        if route not in machine.routes:
            raise Refusal(ROUTE_REFUSED)
        if route == ROUTE_SERVER:
            return machine, account, route, None, None
        jump = self.store.machine(jump_of(route))
        if jump is None or ROUTE_SERVER not in jump.routes or not access_of(self.store, jump, self.me):
            raise Refusal(ROUTE_REFUSED)
        mine = person_accounts(self.store, jump, self.me)
        if not mine:
            raise Refusal(ROUTE_REFUSED)
        return machine, account, route, jump, mine[0]

    async def _reach(self, machine: Machine, account: Any, route: Any) -> Any:
        try:
            conn = await self.hands.connect(machine, account, route, Act(self.me, VIA))
        except Refusal as exc:
            if exc.code in (HOST_KEY_UNKNOWN, HOST_KEY_CHANGED):
                raise HostKeyAsked(machine, exc.code, exc.detail) from None
            raise
        self.conns.append(conn)
        return conn

    async def _dial(self, machine: Machine, account: Any, route: str, jump: Machine | None, jump_account: Any) -> Any:
        """Les connexions : le rebond s'il y en a un, puis la machine (``HostKeyAsked`` pour une clé à confirmer)."""
        frame = self.kernel.mind.frame()
        first = jump if jump is not None else machine
        self._local, self._local_machine = local_ok(frame, first, self.me), first.id
        if jump is not None:
            outer = await self._reach(jump, jump_account, self.hands.route(self._local))
            return await self._reach(machine, account, outer.through(route))
        return await self._reach(machine, account, self.hands.route(self._local))

    async def _close_conns(self) -> None:
        conns, self.conns = self.conns, []
        for conn in reversed(conns):
            with contextlib.suppress(SshError, OSError, RuntimeError):
                await conn.close()

    async def _confirm(self, asked: HostKeyAsked) -> bool:
        """Montrer l'empreinte vue d'une clé d'hôte, et attendre que le propriétaire de la machine la confirme, telle
        quelle (ADR 0331 : ses secrets ne partent que vers l'hôte qu'il a confirmé) ; ``False`` : ce n'est pas lui, la
        trame dit qui la confirmera."""
        machine = asked.machine
        key = next((k for k in self.store.host_keys(machine.id) if k.fingerprint == asked.fingerprint), None)
        can = access_of(self.store, machine, self.me) == OWNED
        state = key.state if key is not None else ""
        await self.send({"type": "host_key",
                         "machine": {"id": machine.id, "name": machine.name, "host": machine.host, "port": machine.port},
                         "state": state, "state_label": HOST_KEY_WORDS.get(state, state),
                         "algorithm": key.algorithm if key is not None else "", "fingerprint": asked.fingerprint,
                         "expected": self.store.expected_host_key(machine.id) if asked.code == HOST_KEY_CHANGED else "",
                         "can_confirm": can,
                         "owner": {"key": machine.owner, "name": name_of(self.call, machine.owner)}})
        if not can:
            return False
        while True:
            frame = await self._next(HOST_KEY_WAIT_S)
            if frame["type"] == "resize":
                self._size(frame)
            elif frame["type"] == "host_key" and _int(frame, "machine") == machine.id:
                if str(frame.get("fingerprint") or "") == asked.fingerprint:
                    self.store.confirm_host_key(machine.id, asked.fingerprint, self.me)
                    return True
                await self.error(BAD_FINGERPRINT, "Ce n'est pas l'empreinte montrée.")

    async def _open(self) -> dict[str, Any]:
        """Du premier geste du client jusqu'au shell ouvert : la trame ``ready`` ; ``Refusal`` (son code), une panne
        SSH ou ``Closed``."""
        frame = await self._next(OPEN_WAIT_S)
        if frame["type"] != "open":
            raise Refusal(UNREADABLE)
        self._size(frame)
        machine, account, route, jump, jump_account = self._pick(frame)
        self.machine, self.machine_id, self.jump_id = machine, machine.id, jump.id if jump is not None else 0
        self.ssh_account, self.jump_account = account.id, jump_account.id if jump_account is not None else 0
        conn = None
        for _ in range(HOST_KEY_TRIES):
            try:
                conn = await self._dial(machine, account, route, jump, jump_account)
                break
            except HostKeyAsked as asked:
                await self._close_conns()
                if not await self._confirm(asked):
                    raise Refusal(asked.code) from None
        if conn is None:
            raise Refusal(HOST_KEY_UNKNOWN)
        self.shell = await conn.shell(cols=self.cols, rows=self.rows, term=TERM)
        self._hiding = (machine, *([jump] if jump is not None else []))
        hidden = self.hands.hidden(*self._hiding)
        self.mask.add(hidden)
        self._refreshed = self.kernel.mind.clock.now()
        account = self.store.account(account.id) or account  # son identifiant, s'il vient de suivre le coffre (ADR 0342)
        session = self.store.open_session(SessionDraft(machine=machine.id, who=self.me, account=account.id,
                                                       user=account.user, route=route, origin=TERMINAL,
                                                       recorded=True))
        self.session = session.id
        path = self.store.recording_path(session.id)
        if path is not None:
            self.recorder = Recorder(path, cols=self.cols, rows=self.rows,
                                     started=self.kernel.mind.clock.now() / 1_000_000, title=machine.name[:120],
                                     hide=hidden)
        if self.registry is not None:
            self.registry.hold(session, conn, panel=self._panel, marker=self._marker)
        if self.terminals is not None:
            self.terminals.add(self)
        seen = conn.host_key
        return {"type": "ready", "session": session.id,
                "machine": {"id": machine.id, "name": machine.name, "host": machine.host, "port": machine.port},
                "account": {"id": account.id, "user": account.user}, "route": route,
                "via": {"id": jump.id, "name": jump.name} if jump is not None else None,
                "cols": self.cols, "rows": self.rows,
                "host_key": {"algorithm": seen.algorithm, "fingerprint": seen.fingerprint}, "mika": self._mika()}

    def _mika(self) -> dict[str, Any]:
        held = self.registry.get(self.session) if self.registry is not None and self.session else None
        level = self.machine.level if self.machine is not None else ""
        return {"level": level, "level_label": LEVEL_WORDS.get(level, level), "cut": bool(held and held.cut)}

    # ── ce que Mika y fait ──
    def _panel(self, line: PanelLine) -> None:
        forms = self.mask.forms
        self._spawn(self.send({"type": "panel", "line": {
            "session": line.mine, "machine": line.machine, "command": line.command,
            "text": masked(line.text, forms), "done": line.done, "exit_status": line.exit_status,
            "output": masked(line.output[-PANEL_OUTPUT:], forms) if line.output else "", "grant": line.grant}}))

    def _marker(self, label: str) -> None:
        if self.recorder is not None:
            self.recorder.marker(label)

    def _waiting(self) -> list[Any]:
        """Ses demandes d'accord qui passent par cette session, et attendent encore."""
        if not self.session:
            return []
        frame = self.kernel.mind.frame()
        effects = frame.state("runtime").effects
        return [r for r in frame.state(OWNER).requests.values()
                if r.capability in CAPABILITIES and r.status == rt.WAITING and r.approval
                and effects.get(r.proposal) is not None
                and rt.arg_int(rt.proposal_args(r.args_json), "via_session") == self.session]

    async def _accords_now(self) -> None:
        waiting = self._waiting()
        names = names_of(self.store, [r.machine for r in waiting])
        items = [await accord_json(self.call, r, names) for r in sorted(waiting, key=lambda r: r.at)]
        said = tuple((i["id"], i["digest"]) for i in items)
        if said != self._accords:
            self._accords = said
            await self.send({"type": "accords", "items": items})

    def _journal(self, events: Any, root: Any) -> None:
        """Le journal a écrit (sur la boucle) : une demande d'accord a peut-être changé."""
        if self.session and any(e.type.name in _EFFECTS for e in events):
            self._spawn(self._accords_now())

    async def _refuse_waiting(self, note: str) -> None:
        """Ce qu'elle attendait par cette session est refusé : son canal n'est plus là."""
        for r in self._waiting():
            try:
                await decisions.decide(self.kernel.mind, self.kernel.ports, r.proposal, False, by=self.handle,
                                       note=note)
            except Exception as exc:  # noqa: BLE001 — une demande décidée entre-temps : la fermeture continue
                log.info("bastion : la demande %s n'a pas été refusée : %r", r.proposal, exc)

    async def _cut(self, on: bool) -> None:
        if self.registry is None:
            return
        self.registry.cut(self.session, self.me, on=on)
        if on:
            await self._refuse_waiting("coupée de cette session : elle n'y a plus la main")
        await self.send({"type": "mika", **self._mika()})

    # ── la session ouverte ──
    def _write(self, data: str) -> None:
        try:
            self.shell.write(data)
        except Exception as exc:  # noqa: BLE001 — le canal est tombé : la lecture le dira, la session se ferme
            log.info("bastion : une frappe n'est pas partie : %r", exc)

    async def _show(self, text: str) -> None:
        await self.send({"type": "output", "data": text})
        for command in self.spotter.seen(text):
            shown = masked(command, self.mask.forms)
            with contextlib.suppress(BastionError):
                self.store.add_command(CommandDraft(session=self.session, who=self.me, text=shown, source=SPOTTED))
            if self.recorder is not None:
                self.recorder.command(shown)

    def _refresh(self) -> None:
        """Les secrets des comptes relus au coffre (au plus tous les ``REFRESH_US``) : une valeur changée depuis
        l'ouverture rejoint le masque de l'écran et celui de l'enregistrement."""
        now = self.kernel.mind.clock.now()
        if not self._hiding or now - self._refreshed < REFRESH_US:
            return
        self._refreshed = now
        hidden = self.hands.hidden(*self._hiding)
        self.mask.add(hidden)
        if self.recorder is not None:
            self.recorder.hide(hidden)

    def _holding(self) -> bool:
        return self.mask.holding or (self.recorder is not None and self.recorder.holding)

    async def _pump(self) -> None:
        """L'écran : ce que la machine envoie, au client et à l'enregistrement, masqué ; les commandes repérées."""
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=64)

        async def read() -> None:
            while True:
                data = await self.shell.read()
                await queue.put(data)
                if not data:
                    return

        reader = asyncio.ensure_future(read())
        try:
            while True:
                try:
                    data = await asyncio.wait_for(queue.get(), QUIET_S)
                except TimeoutError:  # le flux se tait : part ce qui ne peut plus commencer un secret
                    self._refresh()
                    rest = self.mask.settle()
                    if rest:
                        await self._show(rest)
                    if self.recorder is not None:
                        self.recorder.settle()
                    try:
                        data = await asyncio.wait_for(queue.get(), SETTLE_S) if self._holding() else await queue.get()
                    except TimeoutError:  # un long silence : le reste part, masqué
                        rest = self.mask.flush()
                        if rest:
                            await self._show(rest)
                        if self.recorder is not None:
                            self.recorder.pause()
                        data = await queue.get()
                if not data:
                    rest = self.mask.flush() + self.mask.feed(decoder.decode(b"", final=True))
                    if rest:
                        await self._show(rest)
                    raise Closed(CLOSED_BY_SHELL)
                if self.recorder is not None:
                    self.recorder.output(data)
                shown = self.mask.feed(decoder.decode(data))
                if shown:
                    await self._show(shown)
        finally:
            reader.cancel()
            with contextlib.suppress(asyncio.CancelledError, SshError, OSError):
                await reader

    async def _entries(self) -> None:
        """Les entrées du coffre qu'elle peut injecter : les siennes et celles qu'on lui partage pour s'en servir, qui
        ont une valeur à taper — leur nom, jamais leur valeur."""
        items = []
        if self.vault is not None:
            seen: set[int] = set()
            for e in [*self.vault.entries(self.me), *self.vault.shared_with(self.me)]:
                if e.id in seen or e.kind not in INJECTABLE or not e.has_secret \
                        or not can_use(entry_access(self.vault, e, self.me)):
                    continue
                seen.add(e.id)
                items.append({"id": e.id, "name": e.name, "kind": e.kind, "kind_label": KIND_WORDS.get(e.kind, e.kind),
                              "login": e.login, "mine": e.owner == self.me,
                              "owner": "" if e.owner == self.me else name_of(self.call, e.owner)})
        await self.send({"type": "entries", "items": items})

    async def _inject(self, entry_id: int) -> None:
        """Le serveur tape la valeur d'une entrée qu'elle peut utiliser : masquée avant de partir (l'écran, son
        écho), l'enregistrement n'en garde que le nom ; l'usage s'inscrit à l'historique de l'entrée."""
        entry = self.vault.entry(entry_id) if self.vault is not None and entry_id else None
        if entry is None or entry.kind not in INJECTABLE or not entry.has_secret \
                or not can_use(entry_access(self.vault, entry, self.me)):
            await self.error(BAD_ENTRY, "Cette entrée ne s'injecte pas ici.")
            return
        try:
            value = self.vault.unseal(entry.id, Act(self.me, VIA), action=SENT,
                                      host=self.machine.host if self.machine is not None else "")
        except VaultError:
            await self.error(BAD_ENTRY, "Cette entrée ne s'ouvre pas.")
            return
        self.mask.add([value])
        if self.recorder is not None:
            self.recorder.injected(entry.name, [value])
        self.spotter.typed(value)  # où commence sa ligne ; la valeur n'y reste pas
        self._write(value)
        await self.send({"type": "injected", "entry": entry.id, "name": entry.name})

    async def _commands(self) -> None:
        """Ce que le client envoie, la session ouverte."""
        while True:
            frame = await self._next()
            kind = frame["type"]
            if kind == "input":
                data = frame.get("data")
                if isinstance(data, str) and data:
                    self.spotter.typed(data)
                    self._write(data)
            elif kind == "resize":
                self._size(frame)
                with contextlib.suppress(SshError, OSError, RuntimeError):
                    self.shell.resize(self.cols, self.rows)
                if self.recorder is not None:
                    self.recorder.resize(self.cols, self.rows)
            elif kind == "entries":
                await self._entries()
            elif kind == "inject":
                await self._inject(_int(frame, "entry"))
            elif kind == "mika":
                await self._cut(bool(frame.get("cut")))

    async def _running(self) -> None:
        """L'écran et les gestes du client, jusqu'à ce que l'un des deux finisse (``Closed``)."""
        pump, commands = asyncio.ensure_future(self._pump()), asyncio.ensure_future(self._commands())
        try:
            done, _ = await asyncio.wait({pump, commands}, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in (pump, commands):
                task.cancel()
            for task in (pump, commands):
                with contextlib.suppress(asyncio.CancelledError, Closed, SshError, OSError):
                    await task

    # ── sa vie ──
    async def shut(self, reason: str, by: str = "") -> None:
        """Fermer de l'extérieur (le propriétaire, un compte révoqué, l'arrêt du serveur), et attendre qu'il le
        soit."""
        if self._closing is None:
            self._closing = Closed(reason, by)
        self._stop.set()
        await self._done.wait()

    async def lost(self, *, credentials: bool = False) -> str:
        """Pourquoi ce terminal ouvert ne vaut plus (vide : il vaut encore) : la machine partie, son partage ou son
        compte retirés (sur la machine comme sur celle du rebond), le réseau local refermé sous elle ;
        ``credentials`` : sa session web ou son jeton tombés aussi. Une lecture impossible ne ferme rien : on
        revérifiera."""
        if not self.session or self._closing is not None:
            return ""
        try:
            if credentials and not self._signed_in():
                return CLOSED_TOKEN if self.token_id else CLOSED_SIGNED_OUT
            machine = self.store.machine(self.machine_id)
            if machine is None:
                return CLOSED_GONE
            jump = self.store.machine(self.jump_id) if self.jump_id else None
            if not self._usable(machine, self.ssh_account) \
                    or (self.jump_id and (jump is None or not self._usable(jump, self.jump_account))):
                return CLOSED_ACCESS
            first = jump if jump is not None else machine
            now = local_ok(self.kernel.mind.frame(), first, self.me)
            if _REACH_RANK.get(now, 0) < _REACH_RANK.get(self._local, 0):
                if not await self._still_reached(first, now):
                    return CLOSED_LOCAL
                self._local = now
        except Exception as exc:  # noqa: BLE001 — une base illisible ne ferme personne : on revérifiera
            log.info("bastion : le terminal %s n'a pas pu être revérifié : %r", self.session, exc)
        return ""

    def _signed_in(self) -> bool:
        """Ce qui l'a ouvert vaut-il encore : son jeton (pas révoqué), sinon sa session web (ni finie ni effacée)."""
        if self.token_id:
            found = self.accounts.token(self._token)
            return found is not None and found[1] == self.token_id
        account = self.accounts.session(self._cookie)
        return account is not None and account.id == self.account_id

    def _usable(self, machine: Machine, account: int) -> bool:
        """Elle a encore la machine (la sienne, ou partagée) et ce compte-là parmi les siens."""
        return bool(access_of(self.store, machine, self.me)) \
            and any(a.id == account for a in person_accounts(self.store, machine, self.me))

    async def _still_reached(self, machine: Machine, reach: str) -> bool:
        """Son adresse passe-t-elle encore la route serveur, avec ce que le réseau local laisse désormais joindre ?"""
        judge = getattr(self.hands.route(reach), "addresses", None)
        if judge is None:  # une route qui ne sait pas le dire : refermée, dans le doute
            return False
        try:
            await judge(machine.host, machine.port)
        except RouteRefused:
            return False
        except Unreachable:  # le nom ne se résout plus : on ne ferme pas sur une panne de nom
            return True
        return True

    async def _life(self) -> Closed:
        try:
            ready = await self._until(self._open())
        except Closed as exc:
            return exc
        except (Refusal, SshError, OSError) as exc:
            code = refusal_of(exc)
            if not isinstance(exc, Refusal):
                log.info("bastion : un terminal ne s'est pas ouvert : %r", exc)
            await self.error(code)
            return Closed(code)
        await self.send(ready)
        self.kernel.mind.subscribe(self._journal)
        try:
            await self._accords_now()
            await self._until(self._running())
        except Closed as exc:
            return exc
        finally:
            self.kernel.mind.unsubscribe(self._journal)
        return Closed(CLOSED_BY_CLIENT)

    async def run(self) -> None:
        if self.terminals is not None and not self.terminals.join(self):  # sa place, avant même son premier geste
            await self.error(TOO_MANY)
            with contextlib.suppress(RuntimeError, OSError):
                await self.ws.close(1000)
            return
        receiver = asyncio.ensure_future(self._receive())
        closed = Closed(CLOSED_BY_SERVER)
        try:
            closed = await self._life()
        finally:
            await self._teardown(self._closing or closed)
            receiver.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await receiver

    async def _teardown(self, closed: Closed) -> None:
        try:
            if self.registry is not None and self.session:
                self.registry.release(self.session)
            await self._refuse_waiting("la session de la personne s'est fermée")
            if self.recorder is not None:
                self.recorder.close()
            status = self.shell.exit_status if self.shell is not None else None
            if self.session:
                with contextlib.suppress(BastionError):
                    self.store.close_session(self.session, exits=[status] if status is not None else [],
                                             closed_by=closed.by or self.me, reason=closed.reason)
            if self.shell is not None:
                with contextlib.suppress(SshError, OSError, RuntimeError):
                    await self.shell.close()
            await self._close_conns()
            if self.terminals is not None:
                self.terminals.remove(self)
            for task in list(self._tasks):
                with contextlib.suppress(asyncio.CancelledError):
                    await task
            if self.session:
                by = closed.by if closed.by and closed.by != self.me else ""
                await self.send({"type": "closed", "session": self.session, "reason": closed.reason,
                                 "by": {"key": by, "name": name_of(self.call, by)} if by else None,
                                 "exit_status": status})
            with contextlib.suppress(RuntimeError, OSError):
                await self.ws.close(1000)
        finally:
            self._done.set()


async def _account_of(websocket: WebSocket, api: MeApiBase) -> tuple[Any, int] | None:
    """Le compte d'un terminal et son jeton (0 : une session web) : le jeton d'un téléphone (sans ``Origin``), sinon
    la session d'une origine du client web — un cookie sans ``Origin`` ne vient pas d'un navigateur, il ne vaut
    rien ; ``None`` : personne."""
    token = native_token(websocket.headers)
    if token:
        found = await api.accounts.use_token(token)
        if found is None or api.accounts.token_client(found[1]) != CLIENT_MOBILE:
            return None
        return found
    if websocket.headers.get("origin") is None:
        return None
    account = api.accounts.session(websocket.cookies.get(SESSION_COOKIE))
    return (account, 0) if account is not None else None


def route(api: MeApiBase) -> WebSocketRoute:
    """La route du terminal : une origine étrangère, fermée (1008) ; personne (un cookie sans ``Origin`` compris),
    fermée (4401, comme ``/ws``) ; en http hors du réseau local, refusée (403 ``insecure_transport``)."""

    async def endpoint(websocket: WebSocket) -> None:
        origin = websocket.headers.get("origin")
        if origin is not None and origin not in api.origins:
            await websocket.close(code=1008)
            return
        found = await _account_of(websocket, api)
        if found is None:
            await websocket.accept()
            await websocket.close(code=WS_UNAUTHORIZED)
            return
        if not secure_transport(websocket):
            if "websocket.http.response" in websocket.scope.get("extensions", {}):
                await websocket.send_denial_response(JSONResponse({"error": INSECURE_SAID, "code": INSECURE}, 403))
            else:  # un serveur sans réponse de refus : la connexion se ferme sur le même code
                await websocket.accept()
                await websocket.close(code=4403, reason=INSECURE)
            return
        await websocket.accept()
        if api.kernel.ports.get("bastion") is None or api.kernel.ports.get("bastion_hands") is None:
            await websocket.send_text(json.dumps({"type": "error", "code": "absent",
                                                  "message": "Les serveurs ne sont pas branchés sur ce serveur."}))
            await websocket.close(1000)
            return
        await Terminal(websocket, api, *found).run()

    return WebSocketRoute(f"{PREFIX}{PATH}", endpoint)


__all__ = ["BAD_ENTRY", "BAD_FINGERPRINT", "CHECK_S", "CLOSED_ACCESS", "CLOSED_BY_CLIENT", "CLOSED_BY_SERVER",
           "CLOSED_BY_SHELL", "CLOSED_GONE", "CLOSED_LOCAL", "CLOSED_SIGNED_OUT", "CLOSED_TOKEN", "INCOMING_MAX",
           "OPEN_MAX", "PATH", "REFUSED_SAID", "TOO_MANY", "UNKNOWN_MACHINE", "UNREADABLE", "Spotter", "Terminal",
           "Terminals", "refusal_of", "route"]
