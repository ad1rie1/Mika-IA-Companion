"""Un monde pour essayer le bastion en conversation (ADR 0331–0334) : le vrai noyau composé, la vraie base du
bastion, le vrai coffre, ses vraies mains (``app/domains/bastion/hands.py``) et le vrai registre des sessions ouvertes —
mais un client SSH factice, qui garde ce qu'on lui envoie (pour vérifier qu'une référence au coffre est bien
remplacée au moment d'envoyer) et masque ce qu'il rend comme le vrai (``hide``).

- Léa (``LEA``) a des machines à chaque niveau : ``nas`` (Seule), ``web`` (Sur ton accord), ``cave`` (La connaît),
  ``coffre-fort`` (Invisible), ``interne`` (Seule, jointe seulement par rebond depuis ``nas``) et ``neuve`` (Seule,
  sa clé d'hôte jamais confirmée). Julien (``JULIEN``) a ``web`` en partage (Se connecter).
- Son coffre : le secret de ses comptes (``PASS``), et trois références — ``jeton`` (Seule), ``base`` (Sur ton accord),
  ``banque`` (La connaît).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet

from mika.adapters.bastion.store import BastionStore
from mika.adapters.vault import VaultStore
from mika.app.domains.bastion.exchanges import Exchanges
from mika.app.domains.bastion.hands import Hands
from mika.app.domains.bastion.relays import Relays
from mika.app.domains.bastion.sessions import MemorySessions
from mika.app.mindport import KernelPort
from mika.app.settings import SecretBox
from mika.contracts import bastion as bastion_c
from mika.contracts import runtime as rt
from mika.contracts.bastion import forms_of, masked
from mika.kernel.registry import ArbitrationPolicy
from mika.ports.bastion import ALONE, ASK, INVISIBLE, KNOWS, MachineDraft
from mika.ports.llm import LLMRequest, LLMResponse, ToolCall
from mika.ports.ssh import HostKeyChanged, HostKeySeen, HostKeyUnknown, Ran, RemoteFileError, Written
from mika.ports.vault import VIA_WEB, Act, EntryDraft
from mika.runtime.effects import with_content
from mika.sim.clock import SimClock, run_virtual
from mika.vocab.rights import Rights
from tests.fixtures import backend
from tests.fixtures.mika import AFTERNOON, boot, build, connect, said

LEA, JULIEN, MARC = "user_2", "user_3", "user_4"
#: ce qu'on cherchera partout où un secret n'a rien à faire
PASS = "mdp-des-machines-9Xq!"
TOKEN = "jeton-du-coffre-4Kz7"
DB = "base-du-coffre-8Wm2"
BANK = "banque-du-coffre-1Lp5"
SECRETS = (PASS, TOKEN, DB, BANK)
FINGERPRINT = "SHA256:" + "F" * 43


def shell_read(command: str, stdin: str) -> tuple[str, str]:
    """Ce qu'un shell ferait d'une commande qui prend ses valeurs sur l'entrée standard
    (``contracts/bastion.py::substitute_command``) : la commande, chaque variable remplacée par la ligne lue, et ce qui
    reste de l'entrée."""
    names = re.findall(r"IFS= read -r (__bastion_\d+)", command.split("{\n", 1)[0]) \
        if command.startswith("IFS= read -r ") else []
    if not names:
        return command, stdin
    lines = stdin.split("\n", len(names))
    values = dict(zip(names, lines, strict=False))
    body = command.split("{\n", 1)[1].rsplit("\n}", 1)[0]
    return re.sub(r'"?\$\{(__bastion_\d+)\}"?', lambda m: values[m.group(1)], body), \
        (lines[len(names)] if len(lines) > len(names) else "")


@dataclass
class FakeFiles:
    """SFTP factice : un dict de chemins."""

    disk: dict[str, bytes]

    async def read(self, path: str, *, limit: int = 1_048_576) -> bytes:
        if path not in self.disk:
            raise RemoteFileError(f"« {path} » introuvable")
        return self.disk[path][:limit]

    async def write(self, path: str, data: bytes, *, keep: bool = True, limit: int = 1_048_576) -> Written:
        old = self.disk.get(path)
        kept = ""
        if keep and old is not None:
            kept = f"{path}.mika-avant"
            self.disk[kept] = old
        self.disk[path] = data
        return Written(path, kept, old, len(data))

    async def close(self) -> None:
        return None


@dataclass
class FakeRoute:
    name: str
    via: Any = None

    async def create_connection(self, protocol_factory: Any, host: str, port: int) -> Any:
        raise AssertionError("une route factice ne porte rien")


class FakeConn:
    """Une connexion factice : ce qu'elle lance est gardé tel qu'envoyé (``sent``) ; ce qu'elle rend est masqué."""

    def __init__(self, ssh: FakeSsh, host: str, route: str) -> None:
        self.ssh, self.host, self.route = ssh, host, route
        self._closed = False

    @property
    def host_key(self) -> HostKeySeen:
        return HostKeySeen("ssh-ed25519", FINGERPRINT)

    @property
    def closed(self) -> bool:
        return self._closed

    async def run(self, command: str, *, stdin: str = "", timeout_s: float = 120.0, limit: int = 20_000,
                  hide: Any = (), on_output: Callable[[str], None] | None = None) -> Ran:
        self.ssh.sent.append((self.host, command, stdin))
        if self.ssh.slow:
            await asyncio.sleep(self.ssh.slow)
        out, code = self.ssh.answer(*shell_read(command, stdin))
        shown = masked(out, forms_of(hide))
        if on_output is not None:
            on_output(shown)
        return Ran(code, shown, total=len(shown), duration_us=1_000)

    async def shell(self, **_: Any) -> Any:
        raise AssertionError("pas de shell ici")

    async def files(self) -> FakeFiles:
        return FakeFiles(self.ssh.disk.setdefault(self.host, {}))

    def through(self, name: str) -> FakeRoute:
        return FakeRoute(name, self)

    async def close(self) -> None:
        self._closed = True


@dataclass
class FakeSsh:
    """Le client SSH factice : chaque machine a sa clé d'hôte (``keys``) ; ``logins`` garde qui s'est connecté
    (hôte, compte, route)."""

    keys: dict[str, str] = field(default_factory=dict)
    sent: list[tuple[str, str, str]] = field(default_factory=list)
    logins: list[tuple[str, str, str]] = field(default_factory=list)
    secrets_seen: list[str] = field(default_factory=list)
    disk: dict[str, dict[str, bytes]] = field(default_factory=dict)
    slow: float = 0.0

    async def connect(self, target: Any, login: Any, route: Any, *, host_key: str = "",
                      timeout_s: float = 20.0) -> FakeConn:
        seen = HostKeySeen("ssh-ed25519", self.keys.get(target.host, FINGERPRINT))
        if not host_key:
            raise HostKeyUnknown(seen)
        if host_key != seen.fingerprint:
            raise HostKeyChanged(host_key, seen)
        self.logins.append((target.host, login.user, route.name))
        self.secrets_seen.append(login.password or login.key)
        return FakeConn(self, target.host, route.name)

    @staticmethod
    def answer(command: str, stdin: str) -> tuple[str, int]:
        words = command.split()
        head = words[0] if words else ""
        if head == "uptime":
            return "up 3 days\n", 0
        if head == "echo":
            return " ".join(words[1:]) + "\n", 0
        if head == "cat":
            return stdin, 0
        if head == "fail":
            return "oups\n", 1
        if head == "montre":  # une machine bavarde : le secret du compte, et ce qu'on lui a passé
            return "\n".join((PASS, *words[1:])) + "\n", 0
        return f"ok {command}\n", 0


class Script:
    """Un modèle scripté : à tel message, tel appel d'outil (une fois), puis une réponse."""

    def __init__(self) -> None:
        self.calls: dict[str, tuple[str, dict[str, Any]]] = {}

    def __call__(self, req: LLMRequest) -> LLMResponse:
        if req.role == "initiative":
            return LLMResponse("C'est fait sur ta machine. [EMOTION:happy:0.3]")
        if req.role not in ("reply", "pro"):
            return LLMResponse("{}")
        asked = next((m.content for m in reversed(req.messages) if m.role == "user"), "")
        if not any(m.role == "tool" for m in req.messages):
            for trigger, (tool, args) in self.calls.items():
                if trigger in asked:
                    return LLMResponse("", tool_calls=(ToolCall("t1", tool, args),), stop="tool_use")
        return LLMResponse("Voilà. [EMOTION:happy:0.3]")


@dataclass
class World:
    kernel: Any
    llm: Any
    script: Script
    store: BastionStore
    vault: VaultStore
    ssh: Any
    sessions: MemorySessions
    hands: Hands
    relays: Relays
    deliveries: Any = None
    machines: dict[str, int] = field(default_factory=dict)
    entries: dict[str, int] = field(default_factory=dict)
    accounts: dict[str, int] = field(default_factory=dict)
    traces: list[str] = field(default_factory=list)

    @property
    def port(self) -> KernelPort:
        return KernelPort(self.kernel)


def seed(w: World) -> None:
    """Les machines de Léa, son coffre, le partage de Julien."""
    me = Act(LEA, VIA_WEB)
    made = {
        "compte": w.vault.create(LEA, EntryDraft(name="Le compte admin", key="admin", login="admin", secret=PASS,
                                                 level=KNOWS), me),
        "jeton": w.vault.create(LEA, EntryDraft(name="Jeton d'API", key="jeton", secret=TOKEN, level=ALONE), me),
        "base": w.vault.create(LEA, EntryDraft(name="Base de données", key="base", secret=DB, level=ASK), me),
        "banque": w.vault.create(LEA, EntryDraft(name="Banque", key="banque", secret=BANK, level=KNOWS), me),
    }
    w.entries.update({k: e.id for k, e in made.items()})
    for key, name, level in (("nas", "NAS de la maison", ALONE), ("web", "Serveur web", ASK),
                             ("cave", "Machine de la cave", KNOWS), ("coffre-fort", "Coffre-fort", INVISIBLE),
                             ("neuve", "Machine neuve", ALONE)):
        m = w.store.add_machine(LEA, MachineDraft(name=name, key=key, host=f"{key}.example.org", level=level,
                                                  purpose=f"à quoi sert {key}"))
        w.machines[key] = m.id
    inner = w.store.add_machine(LEA, MachineDraft(name="Machine interne", key="interne", host="interne.example.org",
                                                  level=ALONE, routes=(f"rebond:{w.machines['nas']}",)))
    w.machines["interne"] = inner.id
    for key, mid in w.machines.items():
        w.accounts[key] = w.store.add_account(mid, "admin", made["compte"].id).id
        if key != "neuve":  # sa clé d'hôte n'a jamais été confirmée
            w.store.saw_host_key(mid, "ssh-ed25519", FINGERPRINT)
            w.store.confirm_host_key(mid, FINGERPRINT, LEA)
    w.store.share(w.machines["web"], JULIEN, "connecter", LEA)


def make(tmp_path: Path, clock: SimClock, client: Any, route: Callable[[bool], Any], *,
         rights: Rights | None = None, arbitration: ArbitrationPolicy | None = None) -> World:
    """Le monde, sans le démarrer : ``client`` est le client SSH de ses mains (le factice, ou le vrai), ``route`` la
    route serveur qu'elles prennent."""
    vault = VaultStore(backend.target(tmp_path, "vault"), SecretBox(Fernet.generate_key()), now=clock.now)
    store = BastionStore(backend.target(tmp_path, "bastion"), recordings=tmp_path / "bastion", now=clock.now)
    sessions = MemorySessions()
    relays = Relays(store, clock)
    hands = Hands(store, vault, sessions, clock, client=client, route=route, her=lambda: "Mika", relays=relays)
    script = Script()
    kernel, clock, llm, deliveries = build(
        tmp_path, script, clock=clock, arbitration=arbitration or ArbitrationPolicy(),
        access_tables=lambda: rights or Rights(),
        ports={"vault": vault, "bastion": store, "bastion_hands": hands, "bastion_sessions": sessions,
               "bastion_relays": relays, "bastion_exchanges": Exchanges(store, vault, hands, relays)})
    return World(kernel, llm, script, store, vault, client, sessions, hands, relays, deliveries)


@contextlib.asynccontextmanager
async def started(w: World, *, seeded: bool = True) -> AsyncIterator[World]:
    """Le noyau démarré, l'opérateur, Léa et Julien connectés (et le monde semé) ; tout arrêté et fermé au bout."""
    try:
        await boot(w.kernel)
        try:
            await connect(w.kernel, "user_1", "Adrien", operator=True)
            await connect(w.kernel, LEA, "Léa")
            await connect(w.kernel, JULIEN, "Julien")
            if seeded:
                seed(w)
            yield w
        finally:
            await w.hands.stop()
            await w.relays.stop()
            await w.kernel.stop()
    finally:
        w.store.close()
        w.vault.close()


def live(tmp_path: Path, scenario: Callable[[World], Awaitable[Any]], *, rights: Rights | None = None,
         seeded: bool = True, start: int = AFTERNOON, arbitration: ArbitrationPolicy | None = None) -> Any:
    """Le monde au client SSH factice, sur une boucle à temps virtuel : ce que rend ``scenario``."""
    clock = SimClock(start)
    w = make(tmp_path, clock, FakeSsh(), lambda ok: FakeRoute("serveur"), rights=rights, arbitration=arbitration)

    async def main() -> Any:
        async with started(w, seeded=seeded):
            return await scenario(w)

    return run_virtual(clock, main)


async def ask(w: World, who: str, text: str, **kw: Any) -> Any:
    perceived = await w.kernel.perceive(said(who, text, **kw))
    report = await perceived.reply
    await w.kernel.traces.flush()
    if report is not None:
        w.traces.append(repr(w.kernel.traces.get(report.id)))
    return report


async def run(w: World, who: str, machine: str, command: str, *, mode: str = "", **more: Any) -> str:
    """Elle lance une commande à la demande de ``who`` (``mode`` : ``pro``) ; ce que son outil lui a rendu."""
    w.script.calls = {"lance": ("server_run", {"machine": machine, "command": command, **more})}
    await ask(w, who, f"lance ça sur {machine}", **({"mode": mode} if mode else {}))
    return tool_said(w.llm)


def no_secret(*texts: str) -> None:
    for text in texts:
        for secret in SECRETS:
            assert secret not in text


def replies(llm: Any) -> list[LLMRequest]:
    return [r for r in llm.calls if r.role in ("reply", "pro")]


def tool_said(llm: Any) -> str:
    return next(str(m.content) for m in reversed(replies(llm)[-1].messages) if m.role == "tool")


def prompts(llm: Any) -> str:
    """Tout ce que le modèle a lu, sur toute la scène."""
    return "\n".join("\n".join([r.system_stable, r.system_volatile, *(str(m.content) for m in r.messages)])
                     for r in llm.calls)


def everything(kernel: Any) -> str:
    """Tout le journal, ses contenus lus."""
    mind = kernel.mind
    return "\n".join(with_content(mind, mind.decode(e)).data.model_dump_json() for e in mind.store.read())


def pending(kernel: Any) -> dict[int, dict[str, Any]]:
    effects = kernel.mind.frame().state("runtime").effects
    return {p.proposal: json.loads(effects[p.proposal].args_json) for p in kernel.mind.frame().get(rt.PENDING_EFFECTS)}


def requests(kernel: Any) -> dict[int, Any]:
    return dict(kernel.mind.frame().state(bastion_c.OWNER).requests)


def last_request(kernel: Any) -> Any:
    found = requests(kernel)
    return found[max(found)] if found else None


__all__ = ["BANK", "DB", "FINGERPRINT", "JULIEN", "LEA", "MARC", "PASS", "SECRETS", "TOKEN", "FakeConn", "FakeFiles",
           "FakeRoute", "FakeSsh", "Script", "World", "ask", "everything", "last_request", "live", "make", "no_secret",
           "pending", "prompts", "replies", "requests", "run", "seed", "started", "tool_said"]
