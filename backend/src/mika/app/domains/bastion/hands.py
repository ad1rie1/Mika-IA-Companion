"""Ses mains sur une machine (``ports/bastion.py::BastionHands``, ADR 0331–0333) : ce que le serveur fait pour elle,
après le commit d'un acte que son plugin a jugé (``plugins/bastion/cards.py``).

- **Les secrets s'ouvrent ici, au dernier moment**, et nulle part ailleurs : le secret du compte (``unseal_ssh_key``
  ou ``unseal``) juste avant de se connecter, chaque référence au coffre (``⟦coffre:<clé>⟧``) juste avant d'envoyer
  ce qui la porte ; chaque usage s'inscrit à l'historique de l'entrée (envoyée vers la machine). Ce qui revient passe
  par le masque : les valeurs envoyées, les secrets de tous les comptes de la machine, et les valeurs du coffre de la
  personne pour qui elle agit et du propriétaire de la machine (``unseal_to_mask``) — un fichier relu peut rendre ce
  qu'une autre fois y a écrit.
- **Relu au moment d'agir** : la machine, le compte (jamais un compte réservé aux personnes), chaque référence au
  coffre à son niveau sur l'entrée — devant la personne pour qui elle agit comme sur un écran du web, ou « elle
  seule » pour une procédure à son heure. Une référence « Sur ton accord » ne part que sur un accord de son
  propriétaire, qui est celui de la machine (une carte, une procédure validée ; jamais « 30 min »).
- **Par où** : la route serveur (le réseau local s'il est permis : une machine ouverte par un opérateur, ou dont le
  propriétaire est opérateur), ou celle d'un relais du propriétaire (ADR 0392 : l'adresse est jointe depuis son
  réseau, la règle du réseau local de ce serveur-ci ne la regarde pas) ; un rebond par une machine qu'elle tient elle-même ; ou la session ouverte d'une
  personne, empruntée au registre (``sessions.py``) — son propre canal sur la même machine, ou un rebond plus loin.
  Une clé d'hôte inconnue ou changée : refusé, l'empreinte vue rangée « à confirmer » (une personne la confirme).
- **Ce qui reste** : sa session dans la base (elle, pour qui, d'où, par où), ses commandes masquées, et l'écran de la
  session (l'enregistrement : la sortie entière, masquée). En rebond, le panneau « Mika » du terminal la montre et
  l'écran de la personne en garde un repère « Mika (rebond) ».
- **Taper dans le shell d'une personne** (``OP_TYPE``, ADR 0343) : jamais un canal à elle — la commande passe par le
  registre (``OpenSessions.type``) dans la session que la personne tient ouverte, sous le compte de cette session
  (celui de l'ordre, sinon refusé), sans référence au coffre ni secret ; le terminal la range à son nom.
- **Rien ne lève** : un refus ou une panne est un ``Outcome`` sans ``ok`` (un code de ``ports/bastion.py::REFUSALS``).
  Une commande en arrière-plan rend la main dès qu'elle est partie ; elle continue ici (``stop`` l'arrête).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from mika.adapters.ssh.client import AsyncSshClient
from mika.adapters.ssh.recorder import Recorder, rebound_marker
from mika.adapters.ssh.routes import ServerRoute
from mika.contracts import identity as identity_c
from mika.contracts.bastion import (
    OP_PROCEDURE,
    OP_READ,
    OP_RUN,
    OP_TYPE,
    OP_WRITE,
    Unplaceable,
    difference,
    for_model,
    forms_of,
    local_reach,
    masked,
    placements,
    reads_code,
    references,
    substitute,
    substitute_command,
)
from mika.kernel.clock import Clock
from mika.kernel.translate import localized
from mika.plugins.bastion import params_of
from mika.plugins.bastion.rights import accounts_for, facing
from mika.plugins.vault.rights import at_work, level_here, reach
from mika.ports.bastion import (
    ASK,
    AUTH_FAILED,
    CUT,
    FAILED,
    FILE_FAILED,
    GONE,
    HER,
    HOST_KEY_CHANGED,
    HOST_KEY_UNKNOWN,
    INVISIBLE,
    LEVEL_RANK,
    NO_ACCOUNT,
    NO_LOGIN,
    NO_SSH,
    OUTPUT_KEEP,
    PROCEDURE,
    REFERENCE_REFUSED,
    RELAY_AWAY,
    ROUTE_REFUSED,
    UNREACHABLE,
    Account,
    BastionError,
    BastionPort,
    CommandDraft,
    Machine,
    OpenSessions,
    Order,
    Outcome,
    PanelLine,
    Reference,
    SessionCut,
    SessionDraft,
    jump_of,
    person_key,
)
from mika.ports.relays import RelayAway, RelaysPort, direct_route
from mika.ports.ssh import (
    FILE_MAX,
    ROUTE_JUMP,
    AuthFailed,
    HostKeyChanged,
    HostKeyUnknown,
    Login,
    RemoteFileError,
    Route,
    RouteRefused,
    SshClient,
    SshConnection,
    SshError,
    SshMissing,
    Target,
    Unreachable,
    route_name,
)
from mika.ports.vault import SENT, SSH_KEY, Act, VaultError, VaultPort
from mika.vocab.episodes import Kind
from mika.vocab.rights import closeness_of, rights_of
from mika.vocab.textedit import Edit, edited, read_lines

log = logging.getLogger("mika.bastion")

#: par où elle agit, tel que l'historique d'une entrée du coffre le dit
VIA = "bastion"
#: la taille de l'écran d'une de ses sessions (une commande n'a pas de terminal : ce que l'enregistrement en dit)
COLS, ROWS = 120, 40


class Refusal(Exception):
    """Un acte qui ne part pas, ou s'arrête : son code (``ports/bastion.py::REFUSALS``), sans secret."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


def operator(frame: Any, person: str) -> bool:
    """Cette personne (sa clé) a-t-elle un compte opérateur ?"""
    handles = frame.get(identity_c.HANDLES(person)) or (person,)
    return any(getattr(frame.get(identity_c.IDENTITY(h)), "operator", False) for h in handles)


def server_route(local_ok: bool | str) -> Route:
    """La route serveur du client SSH, ce qu'elle laisse joindre du réseau local (``contracts/bastion.py::local_reach``
    : rien, les adresses privées, tout)."""
    return ServerRoute(local_ok=local_ok)


class Hands:
    """``ports.bastion.BastionHands`` (le module le dit). ``clock`` : l'horloge du serveur (l'en-tête d'un
    enregistrement, la durée d'une lecture) ; ``client`` et ``route`` : le client SSH et la route serveur (les tests
    en donnent d'autres) ; ``relays`` : les relais branchés (``None`` : aucun) ; ``her`` : son nom, celui de sa persona, lu à l'appel (le repère « <nom> (rebond) »)."""

    def __init__(self, store: BastionPort, vault: VaultPort, sessions: OpenSessions, clock: Clock, *,
                 client: SshClient | None = None, route: Callable[[bool | str], Route] = server_route,
                 her: Callable[[], str] | None = None, relays: RelaysPort | None = None) -> None:
        self.store = store
        self.her = her or (lambda: "")
        self.vault = vault
        self.sessions = sessions
        self.clock = clock
        self.client: SshClient = client if client is not None else AsyncSshClient()
        self.route = route
        self.relays = relays
        self._tasks: set[asyncio.Task[Any]] = set()

    # ── ses références au coffre ──
    def _entry(self, person: str, key: str) -> Any:
        """L'entrée de cette clé qui sert à cette personne : la sienne, sinon la seule qu'on lui partage."""
        own = self.vault.by_key(person, key)
        if own is not None:
            return own
        shared = [e for e in self.vault.shared_with(person) if e.key == key]
        return shared[0] if len(shared) == 1 else None

    def _level(self, frame: Any, entry: Any, person: str, audience: Any, kind: str, *, alone: bool) -> str:
        """Son niveau sur une entrée qui sert à cette personne : devant elle, ou elle seule (``alone``)."""
        if not reach(self.vault, entry, person):
            return INVISIBLE
        category = self.vault.category(entry.category) if entry.category else None
        rights, close = rights_of(frame.env), closeness_of(frame.env, frame)
        if alone:
            return at_work(rights, entry, category, close=close)
        got = level_here(rights, entry, category, audience, kind, close=close)
        return got.level if got is not None else INVISIBLE

    def references(self, frame: Any, person: str, keys: Sequence[str], audience: Any,
                   kind: str) -> dict[str, Reference]:
        who = person_key(person)
        out: dict[str, Reference] = {}
        for key in keys:
            entry = self._entry(who, key) if who else None
            if entry is None:
                out[key] = Reference(key)
                continue
            level = self._level(frame, entry, who, audience, kind, alone=audience is None)
            out[key] = Reference(key, entry.id, entry.owner, entry.name, level)
        return out

    def _refs_now(self, frame: Any, order: Order, machine: Machine) -> dict[str, int]:
        """Ses références, relues au moment d'envoyer : chacune jugée, et toutes celles du texte jugées ; chacune à
        une place d'où elle part sans risque (``contracts/bastion.py::placements``), jamais dans ce qu'une commande
        lit comme du code sur son entrée standard (``reads_code``), ni dans le fragment qu'une retouche cherche."""
        written = references("\n".join((order.command, order.stdin, order.content, *order.steps,
                                         *(new for _, new, _ in order.edits))))
        judged = dict(order.refs)
        if set(written) - set(judged) or any(references(old) for old, _, _ in order.edits):
            raise Refusal(REFERENCE_REFUSED)
        try:
            for command in ([order.command] if order.op == OP_RUN else order.steps if order.op == OP_PROCEDURE else []):
                placements(command)
        except Unplaceable:
            raise Refusal(REFERENCE_REFUSED) from None
        if order.op == OP_RUN and references(order.stdin) and reads_code(order.command):
            raise Refusal(REFERENCE_REFUSED)
        person = person_key(order.person or machine.owner)
        out: dict[str, int] = {}
        for key in written:
            entry = self.vault.entry(judged[key])
            if entry is None or entry.key != key:
                raise Refusal(REFERENCE_REFUSED)
            level = self._level(frame, entry, person, facing(frame, person), Kind.REPLY,
                                alone=order.origin == PROCEDURE)
            if LEVEL_RANK.get(level, 0) < LEVEL_RANK[ASK] \
                    or (level == ASK and (not order.approved or entry.owner != machine.owner)):
                raise Refusal(REFERENCE_REFUSED)
            out[key] = entry.id
        return out

    def _value(self, entry: int, machine: Machine) -> str:
        try:
            return self.vault.unseal(entry, Act(HER, VIA), action=SENT, host=machine.host)
        except VaultError:
            raise Refusal(REFERENCE_REFUSED) from None

    # ── se connecter ──
    def login(self, machine: Machine, account: Account, act: Act | None = None) -> Login:
        """Le compte tel que le dit son entrée du coffre maintenant (ADR 0342) : son identifiant, et son secret ouvert
        (inscrit à l'historique de l'entrée, au nom de qui se connecte : elle, ou la personne d'un terminal)."""
        act = act or Act(HER, VIA)
        entry = self.vault.entry(account.entry) if account.entry else None
        if entry is None:
            raise Refusal(NO_ACCOUNT)
        user = self._user_of(account, entry.login, act)
        try:
            if entry.kind == SSH_KEY:
                key, passphrase = self.vault.unseal_ssh_key(entry.id, act, host=machine.host)
                return Login(user, key=key, passphrase=passphrase)
            return Login(user, password=self.vault.unseal(entry.id, act, action=SENT, host=machine.host))
        except VaultError:
            raise Refusal(NO_ACCOUNT) from None

    def _user_of(self, account: Account, login: str, act: Act) -> str:
        """L'identifiant de l'entrée du coffre. Le reflet du compte le suit déjà à chaque écriture du coffre
        (``follow_vault``) ; s'il en diffère encore (le coffre changé serveur arrêté), il le suit ici, ses procédures
        validées repassent « proposées », et elle ne part pas sur un identifiant que personne n'a revu."""
        user = (login or "").strip()
        if not user:
            raise Refusal(NO_LOGIN)
        if user != account.user:
            try:
                self.store.edit_account(account.id, user=user)
            except BastionError:  # illisible, ou celui d'un autre compte de la machine
                raise Refusal(NO_LOGIN) from None
            if act.who == HER:
                raise Refusal(NO_LOGIN)
        return user

    def follow_vault(self, entries: Iterable[int]) -> int:
        """Ces entrées du coffre viennent d'être écrites : les comptes qui s'en servent reprennent leur identifiant
        (ADR 0342 ; un identifiant changé ramène leurs procédures validées à « proposée », la base le tient). Un
        identifiant vide, illisible ou déjà pris sur la machine laisse le reflet tel quel : la connexion le refusera.
        Rend le nombre de comptes changés."""
        changed = 0
        for entry_id in sorted({int(e) for e in entries if int(e) > 0}):
            accounts = self.store.accounts_using(entry_id)
            entry = self.vault.entry(entry_id) if accounts else None
            user = (entry.login or "").strip() if entry is not None else ""
            for account in accounts:
                if not user or user == account.user:
                    continue
                try:
                    self.store.edit_account(account.id, user=user)
                    changed += 1
                except BastionError as exc:
                    log.info("bastion : le compte n° %s garde « %s » (%s)", account.id, account.user, exc)
        return changed

    def hidden(self, *machines: Machine) -> list[str]:
        """Les secrets des comptes de ces machines, pour le masque seulement (son écran, celui d'un terminal)."""
        return self._hidden(*machines)

    def _hidden(self, *machines: Machine) -> list[str]:
        """Les secrets des comptes de ces machines, pour le masque seulement."""
        out: list[str] = []
        for m in machines:
            for a in self.store.accounts(m.id):
                if a.entry:
                    out.extend(self.vault.unseal_to_mask(a.entry))
        return out

    def masker(self, machine: Machine | None, persons: Sequence[str] = ()) -> Callable[[str], str]:
        machines = [machine, *(m for m in (self.store.machine(jump_of(r)) for r in machine.routes if jump_of(r))
                               if m is not None)] if machine is not None else []
        owner = (machine.owner,) if machine is not None else ()
        forms = forms_of(self._hidden(*machines) + self.kept_values(*owner, *persons))
        return lambda text: for_model(text, forms)

    def kept_values(self, *persons: str) -> list[str]:
        """Les valeurs du coffre de ces personnes (les leurs, et celles qu'on leur partage), pour le masque seulement :
        un fichier ou une sortie peut rendre un secret qu'une autre fois a écrit sur la machine."""
        out: list[str] = []
        seen: set[int] = set()
        for person in dict.fromkeys(person_key(p) for p in persons if p):
            for entry in [*self.vault.entries(person), *self.vault.shared_with(person)]:
                if entry.id not in seen:
                    seen.add(entry.id)
                    out.extend(self.vault.unseal_to_mask(entry.id))
        return out

    def _local_ok(self, frame: Any, machine: Machine) -> str:
        """Ce qu'elle peut joindre du réseau local pour cette machine (ADR 0331) : selon le réglage du serveur, la
        machine ouverte par un opérateur, ou son propriétaire opérateur."""
        return local_reach(params_of(frame).local, opened=machine.local_open, operator=operator(frame, machine.owner))

    def way(self, machine: Machine, relay: int, local_ok: bool | str) -> Route:
        """La route sans rebond vers cette machine : la route serveur (``relay`` 0), ou ce relais — une des siennes,
        sinon ``Refusal``."""
        if direct_route(relay) not in machine.routes:
            raise Refusal(ROUTE_REFUSED)
        if not relay:
            return self.route(local_ok)
        if self.relays is None:
            raise Refusal(RELAY_AWAY)
        return self.relays.route(relay)

    async def connect(self, machine: Machine, account: Account, route: Route, act: Act | None = None) -> SshConnection:
        """Une connexion à la machine par ce compte et cette route ; une clé d'hôte inconnue ou changée est rangée « à
        confirmer » et refusée (``Refusal`` : son code, l'empreinte vue). Ouverte, ce qu'elle a dit d'elle-même (sa
        bannière, l'adresse jointe) se range avec la machine : rien n'est lancé pour le savoir (ADR 0333)."""
        return await self._connect(machine, account, route, act)

    async def _connect(self, machine: Machine, account: Account, route: Route,
                       act: Act | None = None) -> SshConnection:
        login = self.login(machine, account, act)
        try:
            conn = await self.client.connect(Target(machine.host, machine.port), login, route,
                                             host_key=self.store.expected_host_key(machine.id))
        except HostKeyUnknown as exc:
            self.store.saw_host_key(machine.id, exc.seen.algorithm, exc.seen.fingerprint)
            raise Refusal(HOST_KEY_UNKNOWN, exc.seen.fingerprint) from None
        except HostKeyChanged as exc:
            self.store.saw_host_key(machine.id, exc.seen.algorithm, exc.seen.fingerprint)
            raise Refusal(HOST_KEY_CHANGED, exc.seen.fingerprint) from None
        seen = conn.host_key
        if seen.banner or seen.address:
            with contextlib.suppress(BastionError):  # la machine partie entre-temps : rien à ranger
                self.store.saw_host_key(machine.id, seen.algorithm, seen.fingerprint, banner=seen.banner,
                                        address=seen.address)
        return conn

    # ── agir ──
    async def act(self, frame: Any, order: Order) -> Outcome:
        if not order.background:
            return await self._guarded(frame, order, None)
        started: asyncio.Future[Outcome] = asyncio.get_running_loop().create_future()

        def ready(outcome: Outcome) -> None:
            if not started.done():
                started.set_result(outcome)

        task = asyncio.ensure_future(self._guarded(frame, order, ready))
        self._tasks.add(task)

        def done(t: asyncio.Task[Outcome]) -> None:
            self._tasks.discard(t)
            if not started.done():
                started.set_result(t.result() if not t.cancelled() else Outcome(False, refused=CUT))

        task.add_done_callback(done)
        return await started

    async def stop(self) -> None:
        """Ce qui tourne encore en arrière-plan s'arrête (le serveur s'arrête) : sa session se ferme."""
        tasks, self._tasks = list(self._tasks), set()
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def _guarded(self, frame: Any, order: Order, ready: Callable[[Outcome], None] | None) -> Outcome:
        try:
            return await self._act(frame, order, ready)
        except Refusal as exc:
            return Outcome(False, refused=exc.code, detail=exc.detail)
        except SessionCut:
            return Outcome(False, refused=CUT)
        except SshMissing:
            return Outcome(False, refused=NO_SSH)
        except RouteRefused:
            return Outcome(False, refused=ROUTE_REFUSED)
        except RelayAway:
            return Outcome(False, refused=RELAY_AWAY)
        except Unreachable:
            return Outcome(False, refused=UNREACHABLE)
        except AuthFailed:
            return Outcome(False, refused=AUTH_FAILED)
        except RemoteFileError:
            return Outcome(False, refused=FILE_FAILED)
        except (SshError, OSError) as exc:
            log.info("bastion : un acte sur la machine %s n'a pas abouti : %r", order.machine, exc)
            return Outcome(False, refused=UNREACHABLE)
        except BastionError as exc:
            log.info("bastion : un acte sur la machine %s n'a pas abouti : %s", order.machine, exc)
            return Outcome(False, refused=GONE)
        except Exception:  # noqa: BLE001 — rien ne lève (le port le dit) : la panne est journalisée et dite
            log.exception("bastion : un acte sur la machine %s est tombé en panne", order.machine)
            return Outcome(False, refused=FAILED)

    async def _act(self, frame: Any, order: Order, ready: Callable[[Outcome], None] | None) -> Outcome:
        machine = self.store.machine(order.machine)
        if machine is None:
            raise Refusal(GONE)
        account = self.store.account(order.account)
        if account is None or account.machine != machine.id or account.people_only:
            raise Refusal(NO_ACCOUNT)
        if order.op == OP_TYPE:
            return await self._type(order, machine, account)
        refs = self._refs_now(frame, order, machine)
        hide = self._hidden(machine) + self.kept_values(order.person, machine.owner)

        async def on(conn: SshConnection, route: str) -> Outcome:
            return await self._session(order, machine, account, conn, route, hide, refs, ready)

        if order.via_session:
            held = self.sessions.get(order.via_session)
            if held is None or held.cut:
                raise Refusal(CUT)
            if held.machine == machine.id:  # son propre canal, sur la connexion de la personne
                if held.account != account.id:
                    raise Refusal(NO_ACCOUNT)
                return await self.sessions.lend(held.session, lambda conn: on(conn, held.route))
            through = route_name(ROUTE_JUMP, held.machine)
            if through not in machine.routes:
                raise Refusal(ROUTE_REFUSED)
            tenure = self.store.account(held.account)
            if tenure is None or tenure.people_only:  # un compte réservé aux personnes ne lui sert pas, même de passage
                raise Refusal(NO_ACCOUNT)
            base = self.store.machine(held.machine)
            if base is not None:
                hide += self._hidden(base)

            async def further(conn: SshConnection) -> Outcome:
                inner = await self._connect(machine, account, conn.through(through))
                try:
                    return await on(inner, through)
                finally:
                    await inner.close()

            return await self.sessions.lend(held.session, further)
        if order.jump:
            jump = self.store.machine(order.jump)
            through = route_name(ROUTE_JUMP, order.jump)
            if jump is None or through not in machine.routes:
                raise Refusal(ROUTE_REFUSED)
            mine = accounts_for(self.store, jump, person_key(order.person or machine.owner))
            if not mine:
                raise Refusal(NO_ACCOUNT)
            hide += self._hidden(jump)
            outer = await self._connect(jump, mine[0], self.way(jump, order.relay, self._local_ok(frame, jump)))
            try:
                inner = await self._connect(machine, account, outer.through(through))
                try:
                    return await on(inner, through)
                finally:
                    await inner.close()
            finally:
                await outer.close()
        way = self.way(machine, order.relay, self._local_ok(frame, machine))
        conn = await self._connect(machine, account, way)
        try:
            return await on(conn, way.name)
        finally:
            await conn.close()

    async def _type(self, order: Order, machine: Machine, account: Account) -> Outcome:
        """Ce qu'elle tape dans le shell d'une personne (ADR 0343) : dans sa session tenue, sous son compte, par le
        registre — la commande rangée à son nom, ce que l'écran a montré, ou pourquoi rien n'a été tapé."""
        held = self.sessions.get(order.via_session)
        if held is None or held.cut or held.machine != machine.id or held.who != person_key(order.person):
            raise Refusal(CUT)
        if held.account != account.id:
            raise Refusal(NO_ACCOUNT)
        if references(order.command) or order.refs:  # une valeur du coffre s'écrirait en clair dans son shell
            raise Refusal(REFERENCE_REFUSED)
        typed = await self.sessions.type(held.session, order.command, order.timeout_s, proposal=order.proposal,
                                         grant=order.grant, granted_by=order.granted_by, sensitive=order.sensitive,
                                         check=order.recheck)
        commands = (typed.command,) if typed.command else ()
        if typed.refused:
            return Outcome(False, held.session, commands, refused=typed.refused)
        if typed.lost:  # partie, puis coupée ou fermée : elle tourne peut-être, sa suite ne se lira pas
            return Outcome(True, held.session, commands, refused=CUT, background=True)
        return Outcome(True, held.session, commands, background=typed.running)

    async def _session(self, order: Order, machine: Machine, account: Account, conn: SshConnection, route: str,
                       hide: list[str], refs: dict[str, int], ready: Callable[[Outcome], None] | None) -> Outcome:
        """Sa session sur la machine, de bout en bout : ouverte, ses commandes, refermée."""
        session = self.store.open_session(SessionDraft(
            machine=machine.id, who=HER, account=account.id, user=account.user, route=route, origin=order.origin,
            via_session=order.via_session, recorded=True, person=person_key(order.person) if order.person else ""))
        screen: Recorder | None = None
        values: dict[str, str] = {}

        def resolve(key: str) -> str:
            if key not in values:
                values[key] = self._value(refs[key], machine)
            return values[key]

        commands: list[int] = []
        exits: list[int] = []
        last: int | None = None
        ok, why = True, ""
        try:
            path = self.store.recording_path(session.id)
            if path is not None:
                screen = Recorder(path, cols=COLS, rows=ROWS, started=self.clock.now() / 1_000_000,
                                  title=machine.name[:120], hide=hide)
            if order.op in (OP_RUN, OP_PROCEDURE):
                steps = [(order.command, order.stdin)] if order.op == OP_RUN else [(s, "") for s in order.steps]
                for text, stdin in steps:
                    try:  # la commande ne porte aucune valeur : elles passent par son entrée standard
                        sent, fed = substitute_command(text, resolve), substitute(stdin, resolve)
                    except Unplaceable:
                        raise Refusal(REFERENCE_REFUSED) from None
                    secret = [*hide, *sent.values, *fed.values]
                    shown = masked(text, forms_of(secret))
                    cmd = self._started(order, session.id, machine, shown, secret, screen)
                    commands.append(cmd)
                    if ready is not None:
                        ready(Outcome(True, session.id, (cmd,), background=True))
                    began = self.clock.now()
                    ran = await conn.run(sent.text, stdin=sent.head + fed.text, timeout_s=order.timeout_s,
                                         limit=OUTPUT_KEEP, hide=secret,
                                         on_output=screen.output if screen is not None else None)
                    if screen is not None:
                        screen.pause()
                    self._finished(order, session.id, machine, cmd, shown, ran.exit_status,
                                   ran.duration_us or self.clock.now() - began, ran.output)
                    last = ran.exit_status
                    if ran.exit_status is not None:
                        exits.append(ran.exit_status)
                    if ran.exit_status != 0:  # une procédure s'arrête à la première qui échoue
                        break
            elif order.op in (OP_READ, OP_WRITE):
                last, ok = await self._file(order, session.id, machine, conn, hide, resolve, screen, commands, ready)
                if not ok:
                    why = FILE_FAILED
            else:
                ok, why = False, FAILED
        except asyncio.CancelledError:
            why = CUT
            raise
        except Refusal as exc:
            why = exc.code
            raise
        finally:
            if screen is not None:
                screen.close()
            with contextlib.suppress(BastionError):
                self.store.close_session(session.id, exits=exits, closed_by=HER, reason=why)
        return Outcome(ok, session.id, tuple(commands), exit_status=last, refused=why,
                       background=ready is not None)

    def _started(self, order: Order, session: int, machine: Machine, shown: str, secret: Sequence[str],
                 screen: Recorder | None) -> int:
        """Une commande qui part : rangée (masquée), à l'écran, et, en rebond, au panneau et à l'écran de la
        personne."""
        cmd = self.store.add_command(CommandDraft(session=session, who=HER, text=shown, sensitive=order.sensitive,
                                                  granted_by=order.granted_by, grant=order.grant))
        if screen is not None:
            screen.hide(secret)
            screen.command(shown)
        if order.via_session:
            self.sessions.mark(order.via_session, rebound_marker(shown, forms_of(secret), name=self.her()))
            self.sessions.tell(PanelLine(order.via_session, session, machine.id, cmd.id, shown, grant=order.grant))
        return cmd.id

    def _finished(self, order: Order, session: int, machine: Machine, cmd: int, shown: str, code: int | None,
                  duration_us: int, output: str) -> None:
        self.store.finish_command(cmd, exit_status=code, duration_us=duration_us, output=output)
        if order.via_session:
            self.sessions.tell(PanelLine(order.via_session, session, machine.id, cmd, shown, done=True,
                                         exit_status=code, output=output[-OUTPUT_KEEP:], grant=order.grant))

    async def _file(self, order: Order, session: int, machine: Machine, conn: SshConnection, hide: list[str],
                    resolve: Callable[[str], str], screen: Recorder | None, commands: list[int],
                    ready: Callable[[Outcome], None] | None) -> tuple[int | None, bool]:
        """Lire ou écrire un fichier par SFTP : ce qu'il contient (lu : les lignes demandées, numérotées, dans la
        place d'une sortie — un gros fichier se lit par morceaux, jamais coupé au milieu), ou la différence (écrit),
        masqués ; l'ancien est gardé à côté. Retouché (``order.edits``), il est relu, retouché tout ou rien — un
        fragment introuvable ou ambigu n'écrit rien et dit pourquoi —, puis récrit."""
        reading = order.op == OP_READ
        values: dict[str, str] = {}

        def once(key: str) -> str:  # une entrée du coffre s'ouvre une fois, même citée par plusieurs retouches
            if key not in values:
                values[key] = resolve(key)
            return values[key]

        try:
            sent = substitute("" if reading else order.content, once)
            news = [substitute(new, once) for _, new, _ in order.edits]
        except Unplaceable:
            raise Refusal(REFERENCE_REFUSED) from None
        secret = [*hide, *sent.values, *(v for n in news for v in n.values)]
        forms = forms_of(secret)
        shown = masked(f"{'sftp get' if reading else 'sftp put'} {order.path}", forms)
        cmd = self._started(order, session, machine, shown, secret, screen)
        commands.append(cmd)
        if ready is not None:
            ready(Outcome(True, session, (cmd,), background=True))
        began = self.clock.now()
        files = None
        ok = True
        try:
            async with asyncio.timeout(order.timeout_s):  # un montage figé, un fichier qui ne finit pas : borné
                files = await conn.files()
                if reading:
                    data = await files.read(order.path, limit=FILE_MAX)
                    out = read_lines(masked(order.path, forms), masked(data.decode("utf-8", errors="replace"), forms),
                                     order.offset, order.limit, min(order.room or OUTPUT_KEEP, OUTPUT_KEEP))
                else:
                    before, text, why = None, sent.text, ""
                    if order.edits:
                        before, text, why = edited(
                            await files.read(order.path, limit=FILE_MAX),
                            [Edit.model_construct(old_string=old, new_string=n.text, replace_all=every)
                             for (old, _, every), n in zip(order.edits, news, strict=True)], "server_read", order.path)
                    if why:
                        out, ok = masked(why, forms), False
                    else:
                        written = await files.write(order.path, text.encode(), keep=True, limit=FILE_MAX)
                        if before is None:
                            before = written.old.decode("utf-8", errors="replace") if written.old is not None else ""
                        out = masked(difference(before, text, order.path), forms)
                        if written.kept:
                            out = localized(f"ancien gardé : {written.kept}") + f"\n{out}"
            code = 0 if ok else 1
        except TimeoutError:
            out, code, ok = masked(localized(
                f"« {order.path[:200]} » : rien en {int(order.timeout_s)} s, abandonné"), forms), 1, False
        except RemoteFileError as exc:
            out, code, ok = masked(localized(str(exc)), forms), 1, False
        finally:
            if files is not None:
                await files.close()
        if screen is not None:
            screen.output(out)
            screen.pause()
        self._finished(order, session, machine, cmd, shown, code, self.clock.now() - began, out)
        return code, ok


__all__ = ["COLS", "ROWS", "VIA", "Hands", "Refusal", "operator", "server_route"]
