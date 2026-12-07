"""Le chat du terminal (ADR 0343) : le fil d'une machine, la présence (le terminal d'où part le message), ses outils
``terminal_read`` et ``terminal_type``, leurs cartes et ce qui se relit au moment de partir, puis juste avant d'écrire
— dans le vrai noyau composé (``tests/fixtures/bastion_world``), le vrai registre des sessions ouvertes, et un
terminal factice qui prête son écran et son dactylo (le vrai est éprouvé de bout en bout dans
``tests/protocol/test_moi_servers_terminal_chat.py``) ; et ce que le terminal comprend de son écran (``api/screen.py`` :
le texte, l'invite du shell de la session, l'invite libre).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest

from mika.app.domains.bastion.api.screen import (
    WHY_ALT,
    WHY_BUSY,
    WHY_TYPING,
    Prompt,
    ScreenText,
    Spotter,
    at_prompt,
    busy_why,
    learn,
    same_shell,
)
from mika.app.domains.bastion.api.terminal import Terminal, Typing
from mika.contracts import bastion as bastion_c
from mika.contracts import runtime as rt
from mika.contracts.bastion import HISTORY_RULE, MASK, OP_TYPE, RUN, SENSITIVE, recalls_history
from mika.kernel.frame import Frame
from mika.plugins import bastion as bastion_plugin
from mika.plugins.bastion.cards import still_allowed
from mika.plugins.bastion.presence import strand_for, typing_recheck, typing_refused
from mika.ports.bastion import (
    CUT,
    GONE,
    GRANT_CARD,
    GRANT_TRUST,
    HER,
    INVISIBLE,
    KNOWS,
    NEEDS_CARD,
    NO_ACCOUNT,
    NOT_ALLOWED,
    WRITTEN,
    CommandDraft,
    MachineChange,
    Screen,
    SessionDraft,
    Typed,
)
from mika.ports.vault import VIA_WEB, Act, EntryDraft
from mika.runtime.operations import perform
from tests.fixtures.bastion_world import (
    JULIEN,
    LEA,
    PASS,
    FakeConn,
    World,
    ask,
    last_request,
    live,
    no_secret,
    pending,
    replies,
    tool_said,
)
from tests.fixtures.mika import connect

STRAND = "fil-nas"
NAMES = {LEA: "Léa", JULIEN: "Julien"}


def form(fixed: dict[str, str]) -> dict[str, list[str]]:
    return {"_champs": [], "_fixes": list(fixed), **{k: [v] for k, v in fixed.items()}}


async def bind(w: World, who: str, machine: str, strand: str = STRAND, *, operator: bool = True) -> Any:
    """``who`` lie ce fil à la machine ; ``operator`` : connectée d'abord en opératrice (un fil du mode pro)."""
    if operator:
        await connect(w.kernel, who, NAMES[who], operator=True)
    return await perform(w.kernel, "bastion.lier_fil", form({"machine": str(w.machines[machine]), "strand": strand}),
                         by=who)


@dataclass
class FakeTerminal:
    """Un terminal ouvert par ``who`` sur une machine, tenu au registre : son écran (``text``, ``alt``) et un dactylo
    qui relit ce qu'on lui donne juste avant d'écrire (``check``) et range la commande à son nom à elle, comme le vrai ;
    ``meanwhile`` : ce qui change pendant qu'elle attend l'invite ; ``lose`` : coupée juste après sa frappe."""

    w: World
    session: Any
    text: str = f"$ cat .env\nMOT={PASS}\n$ "
    alt: bool = False
    typed: list[tuple[str, int, str, str, tuple[str, ...]]] = field(default_factory=list)
    reads: list[int] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)
    meanwhile: Callable[[], None] | None = None
    lose: bool = False

    def screen(self, lines: int) -> Screen:
        self.reads.append(lines)
        return Screen(self.text, self.alt, min(lines, self.text.count("\n") + 1))

    async def typist(self, command: str, timeout_s: float, *, proposal: int = 0, grant: str = "",
                     granted_by: str = "", sensitive: tuple[str, ...] = (), check: Callable[[], str] | None = None,
                     sent: Callable[[int, str], None] | None = None) -> Typed:
        if self.meanwhile is not None:
            self.meanwhile()
        refused = check() if check is not None else ""
        if refused:
            self.refused.append(refused)
            return Typed(refused=refused)
        self.typed.append((command, proposal, grant, granted_by, tuple(sensitive)))
        cmd = self.w.store.add_command(CommandDraft(session=self.session.id, who=HER, text=command, source=WRITTEN,
                                                    grant=grant, granted_by=granted_by, sensitive=tuple(sensitive)))
        if sent is not None:
            sent(cmd.id, "début de la sortie")
        if self.lose:  # la personne la coupe : sa commande est partie, sa ligne se clôt sur l'écran jusque-là
            self.w.store.finish_command(cmd.id, exit_status=None, duration_us=1_000, output="début de la sortie")
            self.w.sessions.cut(self.session.id, self.session.who)
            await asyncio.sleep(3600)
        out = f"sortie de {command}"
        self.w.store.finish_command(cmd.id, exit_status=None, duration_us=1_000, output=out)
        return Typed(command=cmd.id, output=out)


def opened(w: World, machine: str = "nas", who: str = LEA, account: int = 0) -> FakeTerminal:
    session = w.store.open_session(SessionDraft(machine=w.machines[machine], who=who,
                                                account=account or w.accounts[machine], user="admin",
                                                route="serveur", origin="terminal", recorded=True))
    t = FakeTerminal(w, session)
    w.sessions.hold(session, FakeConn(w.ssh, f"{machine}.example.org", "serveur"), screen=t.screen,
                    typist=t.typist)
    return t


async def in_strand(w: World, who: str, text: str, tool: str = "", strand: str = STRAND, terminal: int = 0,
                    **args: Any) -> str:
    """``who`` parle à Mika dans ce fil du mode pro, depuis le panneau du terminal ``terminal`` (0 : d'ailleurs, le
    Chat) ; ``tool`` : l'outil qu'elle appelle. Ce que l'outil a rendu."""
    w.script.calls = {text: (tool, args)} if tool else {}
    await ask(w, who, text, mode="pro", strand=strand, **({"terminal": terminal} if terminal else {}))
    return tool_said(w.llm) if tool else ""


def offered(w: World) -> set[str]:
    return {t.name for t in replies(w.llm)[-1].tools}


def volatile(w: World) -> str:
    """Tout ce que sa dernière réponse a lu (en mode pro, ses sections peuvent être ailleurs que la zone volatile)."""
    r = replies(w.llm)[-1]
    return "\n".join([r.system_stable, r.system_volatile, *(str(m.content) for m in r.messages)])


def requests_of(w: World) -> list[Any]:
    found = w.kernel.mind.frame().state(bastion_c.OWNER).requests
    return [found[k] for k in sorted(found)]


# ── l'écran, l'invite libre ─────────────────────────────────────────────────


def at(line: str) -> tuple[ScreenText, Spotter]:
    """Un écran et son repère, la ligne courante ``line`` (ce que la machine vient d'écrire)."""
    screen, spotter = ScreenText(), Spotter()
    shown(screen, spotter, "bienvenue\r\n" + line)
    return screen, spotter


def shown(screen: ScreenText, spotter: Spotter, text: str) -> None:
    screen.feed(text)
    spotter.seen(text)


def test_the_screen_text_applies_the_line_as_shown_and_keeps_its_last_lines():
    s = ScreenText(kept=3)
    s.feed("\x1b[32mvert\x1b[0m\r\nabc\rX\r\n\tT\x1b[2K\r$ ls\x08\x08pwd\r\n")
    assert s.lines == ["vert", "Xbc", "$ pwd"] and s.end == 3
    s.feed("un\r\ndeux\r\n$ ")
    assert s.lines == ["$ pwd", "un", "deux"] and s.end == 5 and s.current == "$ "
    assert s.tail(2) == ("deux\n$ ", 2)
    assert s.since(4) == ["deux", "$ "]
    s.feed("\x1b[?1049hun éditeur\r\n\x1b[?1049l")  # l'écran alterné ne se range pas
    assert s.end == 5 and not s.alt
    s.feed("\x1b[H\x1b[2J$ ")  # « clear » : ce qui précède part
    assert s.lines == [] and s.end == 5 and s.current == "$ $ "


def test_the_sessions_shell_is_learned_from_its_first_prompt_never_a_continuation_or_an_interpreter():
    assert at_prompt("lea@nas:~$ ") and at_prompt("root@nas:/# ") and at_prompt("❯") and at_prompt("PS C:\\> ")
    assert not at_prompt("lea@nas:~$ ls") and not at_prompt("$  ") and not at_prompt("") and not at_prompt("ça tourne")
    assert learn("lea@nas:~$ ") == Prompt("$", who="lea@nas") and learn("[lea@nas ~]$ ") == Prompt("$", who="lea@nas")
    assert learn("$ ") == Prompt("$", head="$") and learn("PS C:\\> ") == Prompt(">", head="PS")
    for not_a_shell in ("> ", ">>> ", "... ", "..> ", "en cours", ""):
        assert learn(not_a_shell) is None, not_a_shell
    shell = learn("lea@nas:~$ ")
    assert same_shell(shell, "lea@nas:/var/log$ ")
    for other in ("root@nas:~# ", "lea@web:~$ ", "lea@nas:~# ", "> ", ">>> ", "mysql> ", "postgres=# "):
        assert not same_shell(shell, other), other
    assert not same_shell(None, "lea@nas:~$ ")


def test_the_free_prompt_is_the_sessions_shell_nothing_left_on_the_line_nothing_running_no_full_screen():
    shell = learn("lea@nas:~$ ")
    screen, spotter = at("lea@nas:~$ ")
    assert busy_why(screen, spotter, False, shell) == ""
    assert busy_why(screen, spotter, False, None) == WHY_BUSY  # sans invite apprise, jamais libre
    assert busy_why(screen, spotter, True, shell) == WHY_TYPING  # une frappe pas encore revenue
    spotter.typed("ls\r")
    assert busy_why(screen, spotter, False, shell) == WHY_TYPING  # une Entrée en attente
    for part in ("ls\r\n", "fichier\r\n", "en cours"):
        shown(screen, spotter, part)
    assert busy_why(screen, spotter, False, shell) == WHY_BUSY
    shown(screen, spotter, "\x1b[?1049h")
    assert busy_why(screen, spotter, False, shell) == WHY_ALT
    # ce qui attend n'est pas le shell de la session : une continuation, un interpréteur, un autre compte ou hôte
    for line in ("> ", ">>> ", "mysql> ", "root@nas:~# ", "lea@autre:~$ "):
        s, sp = at(line)
        assert busy_why(s, sp, False, shell) == WHY_BUSY, line


@pytest.mark.parametrize("left", ["sudo systemctl stop nginx #", "cat app.log >", "echo $", "date +%"])
def test_a_line_the_person_started_is_hers_even_ending_with_a_prompt_sign_even_erased(left):
    shell = learn("lea@nas:~$ ")
    screen, spotter = at("lea@nas:~$ ")
    spotter.typed(left)
    shown(screen, spotter, left)
    assert busy_why(screen, spotter, False, shell) == WHY_TYPING
    spotter.typed("\x7f" * len(left))
    shown(screen, spotter, "\b \b" * len(left))
    assert screen.before == "lea@nas:~$ " and busy_why(screen, spotter, False, shell) == WHY_TYPING
    spotter.typed("\r")  # sa ligne, vide, part : la suivante est libre
    shown(screen, spotter, "\r\nlea@nas:~$ ")
    assert busy_why(screen, spotter, False, shell) == ""


def test_a_zsh_prompt_with_its_partial_line_mark_and_a_right_prompt_is_free():
    shell = learn("lea@nas ~ % ")
    screen, spotter = at("")
    zsh = "\x1b[1m\x1b[7m%\x1b[27m\x1b[1m\x1b[0m" + " " * 79 + "\r \r" + "\r\x1b[0m\x1b[27m\x1b[24m\x1b[J" \
        + "lea@nas ~ % \x1b[K\x1b[60C12:00\x1b[65D"
    shown(screen, spotter, zsh)
    assert screen.before == "lea@nas ~ % " and busy_why(screen, spotter, False, shell) == ""


def test_a_wakeup_that_comes_while_she_judges_the_prompt_is_never_lost():
    """Une sortie arrivée pendant qu'elle juge l'invite (l'invite revient, puis le shell se tait) la réveille."""
    async def main() -> int:
        stub = SimpleNamespace(_activity=asyncio.Event(), _spawn=lambda coro: coro.close(),
                               _say_typing=lambda job, state: asyncio.sleep(0))
        calls: list[str] = []

        def ready() -> str:
            calls.append("jugée")
            if len(calls) == 1:
                stub._activity.set()
                return WHY_BUSY
            return ""

        await asyncio.wait_for(Terminal._settle(stub, ready, Typing(1, "uptime")), 5)
        return len(calls)

    assert asyncio.run(main()) == 2


def test_what_her_line_showed_keeps_every_line_when_her_line_left_the_buffer():
    screen = ScreenText(kept=3)
    stub = SimpleNamespace(screen=screen, mask=SimpleNamespace(forms=()))
    screen.feed("$ ")
    start = screen.end
    screen.feed("lignes 5\r\nligne 1\r\nligne 2\r\nligne 3\r\nligne 4\r\nligne 5\r\n$ ")
    assert Terminal._output_since(stub, start, False) == "ligne 3\nligne 4\nligne 5"
    short = ScreenText(kept=10)
    stub.screen = short
    short.feed("$ ")
    start = short.end
    short.feed("echo a\r\na\r\n$ ")
    assert Terminal._output_since(stub, start, False) == "a"  # sa ligne encore là : elle ne compte pas


def test_a_line_that_recalls_the_shells_history_is_sensitive():
    for line in ("!!", "sudo !!", "!git", "echo !-2", "^feature^main", "  ^a^b", "fc -s", "r", "history | tail",
                 'echo "a!b"'):
        assert recalls_history(line), line
    for line in ("uptime", "echo 'a!b'", "grep -r foo .", "printf ok", "if ! grep -q x f; then echo non; fi",
                 "[ ! -f x ]", "test a != b", "echo fini!"):
        assert not recalls_history(line), line


# ── le fil d'une machine ────────────────────────────────────────────────────


def test_a_strand_binds_to_a_machine_of_hers_or_shared_never_an_invisible_one_and_is_forgotten_with_her(tmp_path):
    async def scenario(w: World):
        not_operator = await bind(w, LEA, "nas", operator=False)
        done = await bind(w, LEA, "nas")
        again = await bind(w, LEA, "nas", "autre-fil")
        shared = await bind(w, JULIEN, "web", "fil-julien")
        not_his = await bind(w, JULIEN, "nas", "vol")
        hidden = await bind(w, LEA, "coffre-fort", "cache")
        s = w.kernel.mind.frame().state(bastion_c.OWNER)
        before = (dict(s.strands), dict(s.bound))
        await w.kernel.forget(LEA)
        after = w.kernel.mind.frame().state(bastion_c.OWNER)
        return w, not_operator, done, again, shared, not_his, hidden, before, after

    w, not_operator, done, again, shared, not_his, hidden, (strands, bound), after = live(tmp_path, scenario)
    assert not not_operator.ok and "opérateurs" in not_operator.message
    assert done.ok and again.ok and shared.ok and not not_his.ok and not hidden.ok
    nas, web = w.machines["nas"], w.machines["web"]
    assert {k: v.machine for k, v in strands.items()} == {f"{LEA}\n{STRAND}": nas, f"{LEA}\nautre-fil": nas,
                                                          f"{JULIEN}\nfil-julien": web}
    assert bound == {f"{LEA}\n{nas}": "autre-fil", f"{JULIEN}\n{web}": "fil-julien"}  # le dernier lié
    assert set(after.strands) == {f"{JULIEN}\nfil-julien"} and set(after.bound) == {f"{JULIEN}\n{web}"}


def test_a_strand_rebound_elsewhere_or_a_machine_turned_invisible_has_no_strand_any_more(tmp_path):
    async def scenario(w: World):
        await bind(w, LEA, "nas")
        nas, cave = w.store.machine(w.machines["nas"]), w.store.machine(w.machines["cave"])
        first = strand_for(w.kernel.mind.frame(), w.store, LEA, LEA, nas)
        await bind(w, LEA, "cave")  # le même fil, relié à la cave
        frame = w.kernel.mind.frame()
        moved = (strand_for(frame, w.store, LEA, LEA, nas), strand_for(frame, w.store, LEA, LEA, cave))
        w.store.edit_machine(cave.id, MachineChange(level=INVISIBLE))
        hidden = strand_for(w.kernel.mind.frame(), w.store, LEA, LEA, w.store.machine(cave.id))
        return first, moved, hidden

    first, moved, hidden = live(tmp_path, scenario)
    assert first == STRAND and moved == ("", STRAND) and hidden == ""


def test_the_oldest_strands_are_let_go_and_a_machine_keeps_only_a_strand_still_bound_to_it(tmp_path, monkeypatch):
    monkeypatch.setattr(bastion_plugin, "STRANDS_KEPT", 2)

    async def scenario(w: World):
        steps = []
        for strand, machine in (("s1", "nas"), ("s2", "cave"), ("s3", "nas"), ("s4", "web")):
            await bind(w, LEA, machine, strand)
            await asyncio.sleep(1)
            s = w.kernel.mind.frame().state(bastion_c.OWNER)
            steps.append((sorted(v.strand for v in s.strands.values()),
                          {k.split("\n")[1]: v for k, v in s.bound.items()}))
        return w, steps

    w, steps = live(tmp_path, scenario)
    nas, cave, web = (str(w.machines[k]) for k in ("nas", "cave", "web"))
    assert steps == [(["s1"], {nas: "s1"}),
                     (["s1", "s2"], {nas: "s1", cave: "s2"}),
                     (["s2", "s3"], {nas: "s3", cave: "s2"}),  # s1 part ; la machine garde s3, liée depuis
                     (["s3", "s4"], {nas: "s3", web: "s4"})]


# ── ses outils, là seulement ────────────────────────────────────────────────


def test_her_terminal_tools_are_offered_only_for_a_message_from_a_terminal_in_a_strand_bound_to_a_machine(tmp_path):
    async def scenario(w: World):
        await ask(w, LEA, "bonjour")
        ordinary = offered(w)
        await in_strand(w, LEA, "bonjour", strand="un-fil-libre", terminal=99)
        unbound = offered(w)
        await bind(w, LEA, "nas")
        await in_strand(w, LEA, "bonjour")  # le même fil, depuis le Chat
        from_chat, chat_prompt = offered(w), volatile(w)
        await in_strand(w, LEA, "bonjour", terminal=99)  # depuis un terminal qui n'est plus ouvert
        return ordinary, unbound, from_chat, chat_prompt, offered(w), volatile(w)

    ordinary, unbound, from_chat, chat_prompt, bound, prompt = live(tmp_path, scenario)
    terminal = {"terminal_read", "terminal_type"}
    assert not terminal & ordinary and not terminal & unbound and not terminal & from_chat
    assert "ne vient pas de son terminal" in chat_prompt
    assert terminal <= bound and "server_run" in bound  # en main : ses outils du bastion, hors du catalogue
    assert "LE TERMINAL DE CE FIL" in prompt and "« NAS de la maison » (clé nas)" in prompt
    assert "t'écrit depuis son terminal" in prompt and "n'est plus ouvert" in prompt


def test_she_reads_the_screen_masked_and_the_terminal_hears_it_never_a_full_screen_one(tmp_path):
    async def scenario(w: World):
        await bind(w, LEA, "nas")
        closed = await in_strand(w, LEA, "lis l'écran", "terminal_read", terminal=99)
        t = opened(w)
        here = t.session.id
        read = await in_strand(w, LEA, "lis l'écran", "terminal_read", terminal=here, lines=20)
        prompt = volatile(w)
        t.alt = True
        full = await in_strand(w, LEA, "lis l'écran", "terminal_read", terminal=here)
        w.sessions.cut(here, LEA)
        cut = await in_strand(w, LEA, "lis l'écran", "terminal_read", terminal=here)
        return t, closed, read, prompt, full, cut

    t, closed, read, prompt, full, cut = live(tmp_path, scenario)
    assert "n'est plus ouvert" in closed
    assert "cat .env" in read and "ses 3 dernières lignes" in read and MASK in read
    no_secret(read)
    assert t.reads == [20, 60]
    assert "« Un par un »" in prompt and "compte admin" in prompt
    assert "plein écran" in full
    assert "coupée" in cut


def test_the_terminal_of_the_message_decides_never_another_session_of_hers(tmp_path):
    """Deux terminaux de Léa sur le NAS : « Couper Mika » dans l'un ne laisse pas l'autre lui prêter son shell, et un
    message n'a prise que sur le terminal d'où il part — jamais sur celui de quelqu'un d'autre."""
    async def scenario(w: World):
        await bind(w, LEA, "nas")
        logs, work = opened(w), opened(w)
        w.sessions.trust(logs.session.id, True)
        w.sessions.cut(work.session.id, LEA)
        read = await in_strand(w, LEA, "lis", "terminal_read", terminal=work.session.id)
        typed = await in_strand(w, LEA, "tape", "terminal_type", terminal=work.session.id, command="uptime")
        await in_strand(w, LEA, "lis", "terminal_read", terminal=logs.session.id)
        julien = opened(w, "web", JULIEN)
        theirs = await in_strand(w, LEA, "lis", "terminal_read", terminal=julien.session.id)
        return logs, work, julien, read, typed, theirs

    logs, work, julien, read, typed, theirs = live(tmp_path, scenario)
    assert "coupée" in read and "coupée" in typed
    assert logs.typed == [] and work.typed == [] and work.reads == [] and logs.reads == [60]
    assert "n'est plus ouvert" in theirs and julien.reads == []


def test_one_by_one_she_types_on_a_card_her_person_decides_whatever_her_level(tmp_path):
    """« La connaît » sur la cave : dans son terminal ouvert, son niveau ne compte pas — une carte à la personne."""
    async def scenario(w: World):
        await bind(w, LEA, "cave")
        t = opened(w, "cave")
        asking = asyncio.ensure_future(in_strand(w, LEA, "tape uptime", "terminal_type", terminal=t.session.id,
                                                 command="uptime"))
        await asyncio.sleep(5)
        (proposal,) = pending(w.kernel)
        cards = await w.port.approval_cards(LEA)
        await w.port.decide_card(LEA, proposal, True, cards[0]["digest"])
        said = await asking
        return w, t, cards, said, last_request(w.kernel)

    w, t, cards, said, req = live(tmp_path, scenario)
    (card,) = cards
    assert card["title"] == "Mika voudrait taper dans ton shell sur « Machine de la cave »"
    assert card["op"] == OP_TYPE  # le panneau du terminal la reconnaît
    assert "elle tapera dans ton shell" in card["text"] and "uptime" in card["text"]
    assert card["choices"] == []  # jamais « 30 min »
    assert [(c, p, g) for c, p, g, _by, _s in t.typed] == [("uptime", req.proposal, GRANT_CARD)]
    assert req.op == OP_TYPE and req.capability == RUN and req.session == t.session.id and req.command
    assert "Tapé dans son terminal sur « Machine de la cave »" in said and "sortie de uptime" in said
    (row,) = w.store.commands(session=t.session.id)
    assert row.who == HER and row.grant == GRANT_CARD


def test_trust_all_types_without_a_card_but_a_sensitive_command_or_a_history_recall_always_has_one(tmp_path):
    async def scenario(w: World):
        await bind(w, LEA, "nas")
        t = opened(w)
        here = t.session.id
        w.sessions.trust(here, True)
        said = await in_strand(w, LEA, "tape uptime", "terminal_type", terminal=here, command="uptime")
        cards: dict[str, Any] = {}
        for command in ("reboot", "!!", "^feature^main"):
            asking = asyncio.ensure_future(in_strand(w, LEA, f"tape {command}", "terminal_type", terminal=here,
                                                     command=command))
            await asyncio.sleep(5)
            (proposal, args), = pending(w.kernel).items()
            (card,) = await w.port.approval_cards(LEA)
            cards[command] = (args["sensitive"], card)
            await w.port.decide_card(LEA, proposal, False, "")
            await asking
        return t, said, cards, requests_of(w)

    t, said, cards, reqs = live(tmp_path, scenario)
    assert [(c, g, by) for c, _p, g, by, _s in t.typed] == [("uptime", GRANT_TRUST, LEA)]
    assert "sortie de uptime" in said
    for command, (rules, card) in cards.items():
        assert card["title"].startswith("Mika voudrait taper une commande sensible") and card["choices"] == []
        assert rules and (HISTORY_RULE in rules) == (command != "reboot"), command
    assert [r.capability for r in reqs[1:]] == [SENSITIVE] * 3 and len(t.typed) == 1


def test_what_never_gets_typed_in_her_shell(tmp_path):
    async def scenario(w: World):
        await bind(w, LEA, "nas")
        t = opened(w)
        here = t.session.id
        w.sessions.trust(here, True)
        vault = await in_strand(w, LEA, "coffre", "terminal_type", terminal=here, command="echo ⟦coffre:jeton⟧")
        lines = await in_strand(w, LEA, "lignes", "terminal_type", terminal=here, command="ls\nrm -r /tmp/x")
        tab = await in_strand(w, LEA, "tab", "terminal_type", terminal=here, command="ls\t")
        invisible = await in_strand(w, LEA, "format", "terminal_type", terminal=here, command="ls\u202e -la")
        masked = await in_strand(w, LEA, "masque", "terminal_type", terminal=here, command=f"echo {MASK}")
        secret = await in_strand(w, LEA, "secret", "terminal_type", terminal=here, command=f"mysql -p{PASS}")
        entry = w.vault.create(LEA, EntryDraft(name="Racine", key="racine", login="root", secret="racine-9Xz!",
                                               level=KNOWS), Act(LEA, VIA_WEB))
        people = w.store.add_account(w.machines["nas"], "root", entry.id, people_only=True)
        w.sessions.release(here)
        reserved_t = opened(w, account=people.id)
        reserved = await in_strand(w, LEA, "réservé", "terminal_type", terminal=reserved_t.session.id,
                                   command="uptime")
        return t, vault, lines, tab, invisible, masked, secret, reserved, pending(w.kernel)

    t, vault, lines, tab, invisible, masked, secret, reserved, waiting = live(tmp_path, scenario)
    assert "server_run" in vault and "Rien n'a été tapé" in vault
    assert "Une seule ligne" in lines and "Une seule ligne" in tab and "Une seule ligne" in invisible
    assert "⟦masqué⟧" in masked and "Rien n'est parti" in masked
    assert "Un secret ne se tape pas" in secret
    no_secret(secret)
    assert "réservé aux personnes" in reserved
    assert t.typed == [] and waiting == {}


def test_in_his_shell_on_her_machine_the_card_goes_to_him_and_no_other_path_lets_her_decide(tmp_path):
    """Julien a « web » en partage : ce qu'elle tape dans son shell, c'est lui qui le décide, pas Léa — ni dans le
    chat, ni à la console, ni par « 30 min »."""
    async def scenario(w: World):
        await bind(w, JULIEN, "web", "fil-julien")
        t = opened(w, "web", JULIEN)
        asking = asyncio.ensure_future(in_strand(w, JULIEN, "tape uptime", "terminal_type", strand="fil-julien",
                                                 terminal=t.session.id, command="uptime"))
        await asyncio.sleep(5)
        (proposal,) = pending(w.kernel)
        his, hers = await w.port.approval_cards(JULIEN), await w.port.approval_cards(LEA)
        digest = his[0]["digest"]
        out = {"owner_may": w.port.may_accept(proposal, LEA),
               "owner_card": await w.port.decide_card(LEA, proposal, True, digest),
               "owner_console": await w.port.resolve_effect(proposal, True, by=LEA, seen=digest),
               "thirty_card": await w.port.choose_card(JULIEN, proposal, bastion_c.GRANT_CHOICE, digest)}
        for who in (LEA, JULIEN):
            done = await perform(w.kernel, "bastion.accorder_30_min",
                                 form({"proposal": str(proposal), "seen": digest}), by=who)
            out[f"thirty_action_{who}"] = done.ok
        out["still_waiting"] = proposal in pending(w.kernel)
        await w.port.decide_card(JULIEN, proposal, True, digest)
        return his, hers, out, await asking

    his, hers, out, said = live(tmp_path, scenario)
    assert len(his) == 1 and hers == []
    assert out == {"owner_may": False, "owner_card": "forbidden", "owner_console": "forbidden",
                   "thirty_card": "invalid", f"thirty_action_{LEA}": False, f"thirty_action_{JULIEN}": False,
                   "still_waiting": True}
    assert "sortie de uptime" in said


# ── relu au moment de partir, puis juste avant d'écrire ─────────────────────


def test_what_she_types_is_reread_at_departure_by_presence_not_by_level(tmp_path):
    async def scenario(w: World):
        t = opened(w, "cave")
        frame: Frame = w.kernel.mind.frame()
        cave = w.store.machine(w.machines["cave"])
        args = {"op": OP_TYPE, "person": LEA, "via_session": t.session.id, "account": w.accounts["cave"]}
        out = {"card": typing_refused(w.store, frame, w.sessions, cave, args, GRANT_CARD),
               "no_card": typing_refused(w.store, frame, w.sessions, cave, args, ""),
               "sensitive": typing_refused(w.store, frame, w.sessions, cave, {**args, "sensitive": ["reboot"]}, ""),
               "thirty": typing_refused(w.store, frame, w.sessions, cave, args, "trente"),
               "other": typing_refused(w.store, frame, w.sessions, cave, {**args, "person": JULIEN}, GRANT_CARD),
               "account": typing_refused(w.store, frame, w.sessions, cave, {**args, "account": w.accounts["nas"]},
                                         GRANT_CARD)}
        w.sessions.trust(t.session.id, True)
        out["trusted"] = typing_refused(w.store, frame, w.sessions, cave, args, "")
        out["trusted_sensitive"] = typing_refused(w.store, frame, w.sessions, cave,
                                                  {**args, "sensitive": ["reboot"]}, "")
        w.sessions.cut(t.session.id, LEA)
        out["cut"] = typing_refused(w.store, frame, w.sessions, cave, args, GRANT_CARD)
        w.sessions.cut(t.session.id, LEA, on=False)
        out["given_back_trust"] = w.sessions.get(t.session.id).trust  # rendue : de nouveau « Un par un »
        out["given_back"] = typing_refused(w.store, frame, w.sessions, cave, args, "")
        return out

    out = live(tmp_path, scenario)
    assert out == {"card": "", "no_card": NEEDS_CARD, "sensitive": NEEDS_CARD, "thirty": NOT_ALLOWED,
                   "other": CUT, "account": NO_ACCOUNT, "trusted": "", "trusted_sensitive": NEEDS_CARD,
                   "cut": CUT, "given_back_trust": False, "given_back": NEEDS_CARD}


def test_just_before_writing_she_rereads_what_changed_while_she_waited_for_the_prompt(tmp_path):
    """Sous « Tout accepter », pendant qu'elle attend l'invite : la personne repasse en « Un par un », le propriétaire
    rend la machine Invisible, le compte devient réservé, une règle sensible touche la commande, la machine part —
    rien n'est tapé. Sur une carte acceptée, une règle ajoutée ne l'arrête pas : la personne a lu la commande."""
    async def scenario(w: World):
        frame_of = w.kernel.mind.frame
        nas = w.store.machine(w.machines["nas"])
        t = opened(w)
        w.sessions.trust(t.session.id, True)
        args = {"op": OP_TYPE, "person": LEA, "via_session": t.session.id, "account": w.accounts["nas"],
                "command": "systemctl restart nginx"}
        alone, carded = (typing_recheck(w.store, frame_of, w.sessions, nas, args, how) for how in ("", GRANT_CARD))
        out = {"nothing": alone()}
        w.sessions.trust(t.session.id, False)
        out["one_by_one"], out["one_by_one_card"] = alone(), carded()
        w.sessions.trust(t.session.id, True)
        rule = w.store.add_sensitive(nas.id, "systemctl restart", LEA)
        out["rule"], out["rule_card"] = alone(), carded()
        w.store.drop_sensitive(rule.id)
        w.store.edit_account(w.accounts["nas"], people_only=True)
        out["people_only"] = alone()
        w.store.edit_account(w.accounts["nas"], people_only=False)
        w.store.edit_machine(nas.id, MachineChange(level=INVISIBLE))
        out["invisible"] = alone()
        w.store.drop_machine(nas.id)
        out["gone"] = alone()
        return out

    out = live(tmp_path, scenario)
    assert out == {"nothing": "", "one_by_one": NEEDS_CARD, "one_by_one_card": "", "rule": NEEDS_CARD,
                   "rule_card": "", "people_only": NO_ACCOUNT, "invisible": NOT_ALLOWED, "gone": GONE}


def test_the_dactylo_rereads_before_writing_and_nothing_is_typed_when_trust_went_off(tmp_path):
    async def scenario(w: World):
        await bind(w, LEA, "nas")
        t = opened(w)
        w.sessions.trust(t.session.id, True)
        t.meanwhile = lambda: w.sessions.trust(t.session.id, False)  # elle repasse en « Un par un » entre-temps
        said = await in_strand(w, LEA, "tape uptime", "terminal_type", terminal=t.session.id, command="uptime")
        return t, said, last_request(w.kernel)

    t, said, req = live(tmp_path, scenario)
    assert t.typed == [] and t.refused == [NEEDS_CARD]
    assert req.status == rt.FAILED and req.why == NEEDS_CARD and "rien n'a été tapé" in said


def test_cut_after_her_line_left_she_knows_it_went_and_may_still_run(tmp_path):
    async def scenario(w: World):
        await bind(w, LEA, "nas")
        t = opened(w)
        w.sessions.trust(t.session.id, True)
        t.lose = True
        said = await in_strand(w, LEA, "installe", "terminal_type", terminal=t.session.id,
                               command="apt-get install -y foo")
        return w, t, said, last_request(w.kernel)

    w, t, said, req = live(tmp_path, scenario)
    (row,) = w.store.commands(session=t.session.id)
    assert [c for c, *_ in t.typed] == ["apt-get install -y foo"]
    assert req.status == rt.ANSWERED and req.why == CUT and req.command == row.id and req.background
    assert "la commande est partie" in said and "ne la retape pas" in said and "début de la sortie" in said


def test_still_allowed_reads_presence_for_what_she_types_and_the_level_for_the_rest(tmp_path):
    """« La connaît » sur la cave : une commande sur son canal ne part pas, même accordée ; tapée dans le shell de la
    personne, sur une carte, si — et sans carte, seulement sous « Tout accepter »."""
    async def scenario(w: World):
        t = opened(w, "cave")
        frame: Frame = w.kernel.mind.frame()
        cave = w.store.machine(w.machines["cave"])
        typed = {"op": OP_TYPE, "person": LEA, "via_session": t.session.id, "account": w.accounts["cave"]}
        run = {"op": "commande", "person": LEA, "account": w.accounts["cave"]}
        return (still_allowed(w.store, frame, cave, run, GRANT_CARD, holding=w.sessions),
                still_allowed(w.store, frame, cave, typed, GRANT_CARD, holding=w.sessions),
                still_allowed(w.store, frame, cave, typed, "", holding=w.sessions))

    run, card, alone = live(tmp_path, scenario)
    assert run == NOT_ALLOWED and card == "" and alone == NEEDS_CARD
