"""Le terminal web, ses pièces sans réseau (``app/domains/bastion/api/terminal.py``) : le repérage des commandes à
l'écran (``Spotter``) et le registre des terminaux ouverts (``Terminals``). De bout en bout :
``tests/protocol/test_moi_servers_terminal.py``."""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path

from mika.app.domains.bastion.api import terminal as terminal_mod
from mika.app.domains.bastion.api.terminal import (
    CLOSED_ACCESS,
    INCOMING_MAX,
    OPEN_MAX,
    Spotter,
    Terminal,
    Terminals,
)
from mika.plugins.bastion.inspect import CLOSED_BY_OPERATOR
from mika.ports.bastion import ENDINGS
from mika.ports.changes import SERVERS, Change


def spot(*steps: tuple[str, str]) -> list[str]:
    """Des frappes (``>``) et des écrans (``<``), dans l'ordre : les commandes repérées."""
    s, out = Spotter(), []
    for way, text in steps:
        if way == ">":
            s.typed(text)
        else:
            out += s.seen(text)
    return out


def test_a_typed_line_is_spotted_when_it_comes_back_after_the_prompt():
    assert spot(("<", "adrien@nas:~$ "), (">", "ls -la\r"), ("<", "ls -la\r\n"), ("<", "total 0\r\nadrien@nas:~$ ")) \
        == ["ls -la"]


def test_a_line_the_shell_rewrites_is_read_as_shown():
    # une complétion (Tab) : le shell réécrit la ligne ; une flèche à gauche, une correction au milieu
    assert spot(("<", "$ "), (">", "cat /et"), ("<", "cat /et"), (">", "\t"), ("<", "c/"), (">", "\r"),
                ("<", "\r\n")) == ["cat /etc/"]
    assert spot(("<", "$ "), (">", "lss"), ("<", "lss"), (">", "\x1b[D\x7f"), ("<", "\x08\x1b[1P"),
                (">", "\r"), ("<", "\r\n")) == ["ls"]
    assert spot(("<", "$ "), (">", "x"), ("<", "x"), (">", "\x15uptime\r"), ("<", "\r\x1b[K$ uptime\r\n")) \
        == ["uptime"]


def test_nothing_is_spotted_without_echo_in_the_alternate_screen_or_after_ctrl_c():
    assert spot(("<", "Password: "), (">", "secret\r"), ("<", "\r\n")) == []  # tapé sans écho
    assert spot(("<", "$ "), (">", "vim f\r"), ("<", "vim f\r\n\x1b[?1049h"), (">", ":wq\r"), ("<", ":wq\r\n"),
                ("<", "\x1b[?1049l$ ")) == ["vim f"]
    assert spot(("<", "$ "), (">", "rm -rf x"), ("<", "rm -rf x"), (">", "\x03"), ("<", "^C\r\n$ ")) == []


def test_a_line_typed_ahead_takes_the_last_known_prompt():
    assert spot(("<", "$ "), (">", "echo a\r"), (">", "echo b\r"), ("<", "echo a\r\n$ echo b\r\n$ ")) \
        == ["echo a", "echo b"]


class FakeTerminal:
    def __init__(self, session: int, me: str, machine: int, jump: int = 0, account: int = 1, token: int = 0):
        self.session, self.me, self.machine_id, self.jump_id = session, me, machine, jump
        self.account_id, self.token_id = account, token
        self.shut_with: tuple[str, str] | None = None
        #: ce que ``lost`` dira (vide : l'accès tient) ; ce qu'on lui a demandé
        self.gone, self.asked = "", []

    async def shut(self, reason: str, by: str = "") -> None:
        self.shut_with = (reason, by)

    async def lost(self, *, credentials: bool = False) -> str:
        self.asked.append(credentials)
        return self.gone


def test_the_registry_closes_by_session_machine_account_token_and_at_stop():
    async def main():
        reg = Terminals()
        a, b, c = FakeTerminal(1, "lea", 10), FakeTerminal(2, "lea", 11, jump=10, account=2), \
            FakeTerminal(3, "jo", 12, account=3, token=7)
        for t in (a, b, c):
            reg.add(t)
        assert reg.count("lea") == 2 and reg.sessions() == [1, 2, 3]
        assert await reg.close(1, by="adrien", reason="maintenance") and a.shut_with == ("maintenance", "adrien")
        assert not await reg.close(99)
        assert await reg.close_machine(10, by="adrien", reason="machine supprimée") == 2  # la cible, et le rebond
        assert b.shut_with == ("machine supprimée", "adrien")
        await reg.token_revoked(8)
        assert c.shut_with is None
        await reg.token_revoked(7)
        assert c.shut_with == ("jeton révoqué", "")
        c.shut_with = None
        await reg.revoked(3)
        assert c.shut_with == ("compte déconnecté", "")
        reg.remove(a)
        await reg.stop()
        assert c.shut_with == ("serveur arrêté", "") and reg.sessions() == [2, 3]

    asyncio.run(main())


def test_a_place_is_taken_on_connecting_not_once_the_session_is_open():
    """Relecture du 2026-12-04 (I5) : la place se comptait à l'ouverture du shell — des connexions simultanées
    passaient toutes. Elle se prend dès la connexion, ceux qui s'ouvrent encore compris, et se rend à la fermeture."""
    async def main():
        reg = Terminals()
        opening = [FakeTerminal(0, "lea", 10) for _ in range(OPEN_MAX)]
        assert all(reg.join(t) for t in opening)
        assert not reg.join(FakeTerminal(0, "lea", 10)) and reg.count("lea") == OPEN_MAX
        assert reg.join(FakeTerminal(0, "jo", 10))
        reg.remove(opening[0])
        assert reg.join(FakeTerminal(0, "lea", 10))
        await reg.stop()

    asyncio.run(main())


def test_a_write_to_the_bastion_rechecks_the_terminals_of_its_machines():
    """Relecture du 2026-12-04 (I1) : un partage retiré, un compte retiré, un réseau local refermé — d'où que vienne
    l'écriture (l'API, la console, le fil d'un autre) — ferment les terminaux des machines touchées dont l'accès est
    tombé ; les autres restent ouverts."""
    async def main():
        reg = Terminals()
        on_10, jumps_10, on_11 = FakeTerminal(1, "lea", 10), FakeTerminal(2, "lea", 12, jump=10), FakeTerminal(3, "jo", 11)
        for t in (on_10, jumps_10, on_11):
            assert reg.join(t)
            reg.add(t)
        on_10.gone = jumps_10.gone = on_11.gone = CLOSED_ACCESS
        await asyncio.to_thread(reg.changed, Change(SERVERS, keys=("10",)))  # le fil qui a écrit
        for _ in range(5):
            await asyncio.sleep(0)
        closed = [t.shut_with for t in (on_10, jumps_10, on_11)]
        assert closed == [(CLOSED_ACCESS, ""), (CLOSED_ACCESS, ""), None]
        assert await reg.recheck(credentials=True) == 3 and on_11.asked == [True]
        await reg.stop()

    asyncio.run(main())


def test_what_the_client_sends_waits_in_a_bounded_queue():
    """Relecture du 2026-12-04 (I5) : pendant une connexion SSH, les trames du client s'empilaient sans borne. Sa file
    est bornée : pleine, le terminal cesse de lire le WebSocket (TCP retient le reste)."""
    tree = ast.parse(Path(terminal_mod.__file__).read_text(encoding="utf-8"))
    init = next(n for c in ast.walk(tree) if isinstance(c, ast.ClassDef) and c.name == Terminal.__name__
                for n in c.body if isinstance(n, ast.FunctionDef) and n.name == "__init__")
    queues = [c for c in ast.walk(init) if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)
              and c.func.attr == "Queue"]
    assert queues and all(any(k.arg == "maxsize" and isinstance(k.value, ast.Name) and k.value.id == "INCOMING_MAX"
                              for k in q.keywords) for q in queues)
    assert 0 < INCOMING_MAX <= 256


def test_every_reason_the_code_gives_for_a_closed_session_is_known():
    """La raison d'une fermeture se garde en français et ne se traduit qu'à la lecture, si le code la connaît (ADR
    0381) : une raison neuve absente d'`ENDINGS` passerait pour les mots d'une personne, et resterait en français."""
    given = {v for k, v in vars(terminal_mod).items() if k.startswith("CLOSED_") and isinstance(v, str)}
    assert given and given | {CLOSED_BY_OPERATOR} <= ENDINGS
