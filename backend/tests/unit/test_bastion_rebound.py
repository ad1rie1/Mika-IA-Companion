"""Le rebond sur la session ouverte d'une personne (ADR 0333), dans le vrai noyau composé, sur un client SSH factice
(``tests/fixtures/bastion_world``) et le vrai registre des sessions ouvertes (``app/domains/bastion/sessions.py``).

- ``server_list`` montre les sessions de la personne où elle peut rebondir, et ce qu'on joint plus loin par elles ;
- sur la même machine, elle ouvre **son propre canal** sur la connexion de la personne (aucune connexion neuve, aucun
  secret ouvert) ; sa session dit d'où elle vient (``rebond``, la session de la personne) ; le panneau « Mika » la
  montre, l'écran de la personne en garde un repère ;
- plus loin, vers une machine déclarée « rebond par » celle-ci, par un canal de cette connexion ;
- « Couper Mika » le lui retire, une session fermée ne prête plus rien, une coupure en route l'interrompt ;
- la session d'une autre personne ne lui sert pas.
"""

from __future__ import annotations

import asyncio

from mika.contracts import runtime as rt
from mika.ports.bastion import HER, ON_SESSION, SessionDraft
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
    run,
    tool_said,
)


def held(w: World, machine: str = "nas", who: str = LEA):
    """Une session de terminal ouverte par ``who`` sur ``machine``, tenue au registre, avec son panneau et son
    écran."""
    session = w.store.open_session(SessionDraft(machine=w.machines[machine], who=who, account=w.accounts[machine],
                                                user="admin", route="serveur", origin="terminal", recorded=True))
    conn = FakeConn(w.ssh, f"{machine}.example.org", "serveur")
    panel, marks = [], []
    w.sessions.hold(session, conn, panel=panel.append, marker=marks.append)
    return session, conn, panel, marks


def test_the_list_shows_where_she_may_bounce_and_further(tmp_path):
    async def scenario(w: World):
        session, *_ = held(w)
        w.script.calls = {"machines": ("server_list", {})}
        await ask(w, LEA, "quelles machines ?")
        return session, tool_said(w.llm)

    session, said = live(tmp_path, scenario)
    assert f"session {session.id} sur « NAS de la maison », compte admin" in said
    assert "plus loin, par cette session : Machine interne" in said


def test_on_her_session_she_opens_her_own_channel_shown_on_the_panel_and_marked_on_the_screen(tmp_path):
    async def scenario(w: World):
        session, conn, panel, marks = held(w)
        said = await run(w, LEA, "nas", "uptime", session=session.id)
        await asyncio.sleep(1)
        req = last_request(w.kernel)
        return w, session, said, panel, marks, w.store.session(req.session), conn

    w, session, said, panel, marks, mine, conn = live(tmp_path, scenario)
    assert w.ssh.sent == [("nas.example.org", "uptime", "")]
    assert w.ssh.logins == [] and w.ssh.secrets_seen == []  # la connexion de la personne : rien d'ouvert
    assert mine.who == HER and mine.origin == ON_SESSION and mine.via_session == session.id
    assert mine.person == LEA and not conn.closed  # son canal se referme, pas la connexion de la personne
    assert [(p.text, p.done) for p in panel] == [("uptime", False), ("uptime", True)]
    assert panel[-1].output == "up 3 days\n" and panel[-1].exit_status == 0
    assert marks == ["Mika (rebond) : uptime"]
    assert "Fait sur « NAS de la maison »" in said


def test_further_she_bounces_to_a_machine_declared_through_this_one(tmp_path):
    async def scenario(w: World):
        session, *_ = held(w)
        said = await run(w, LEA, "interne", "echo plus loin", session=session.id)
        await asyncio.sleep(1)
        req = last_request(w.kernel)
        return w, said, w.store.session(req.session)

    w, said, mine = live(tmp_path, scenario)
    assert w.ssh.logins == [("interne.example.org", "admin", f"rebond:{w.machines['nas']}")]
    assert w.ssh.sent == [("interne.example.org", "echo plus loin", "")]
    assert mine.route == f"rebond:{w.machines['nas']}" and mine.origin == ON_SESSION
    assert w.ssh.secrets_seen == [PASS]
    no_secret(said)


def test_cut_or_closed_the_session_lends_nothing(tmp_path):
    async def scenario(w: World):
        session, *_ = held(w)
        w.sessions.cut(session.id, LEA)
        cut = await run(w, LEA, "nas", "uptime", session=session.id)
        w.sessions.cut(session.id, LEA, on=False)
        back = await run(w, LEA, "nas", "echo rendue", session=session.id)
        await asyncio.sleep(1)
        w.sessions.release(session.id)
        closed = await run(w, LEA, "nas", "echo fermee", session=session.id)
        return w, cut, back, closed

    w, cut, back, closed = live(tmp_path, scenario)
    assert "n'est pas ouverte pour toi" in cut and "n'est pas ouverte pour toi" in closed
    assert "Fait sur" in back
    assert [c for _h, c, _s in w.ssh.sent] == ["echo rendue"]


def test_cutting_her_while_it_runs_stops_it(tmp_path):
    async def scenario(w: World):
        session, *_ = held(w)
        w.ssh.slow = 30.0

        async def cut_soon():
            await asyncio.sleep(5)
            w.sessions.cut(session.id, LEA)

        cutter = asyncio.ensure_future(cut_soon())
        said = await run(w, LEA, "nas", "uptime", session=session.id)
        await cutter
        await asyncio.sleep(1)
        req = last_request(w.kernel)
        return said, req, w.store.session(req.session) if req.session else None

    said, req, mine = live(tmp_path, scenario)
    assert req.status == rt.FAILED and req.why == "coupee"
    assert "elle t'a coupée" in said


def test_another_persons_session_is_not_hers_to_bounce_on(tmp_path):
    async def scenario(w: World):
        session, *_ = held(w, "web", LEA)
        said = await run(w, JULIEN, "web", "uptime", session=session.id)
        return w, said

    w, said = live(tmp_path, scenario)
    assert "n'est pas ouverte pour toi" in said and not w.ssh.sent


def test_further_a_session_whose_account_is_for_people_only_lends_nothing(tmp_path):
    """Plus loin aussi, le compte de la session la porte : réservé aux personnes, il ne lui sert pas, même de
    passage (sur la même machine, c'était déjà refusé)."""
    async def scenario(w: World):
        session, *_ = held(w)
        w.store.edit_account(w.accounts["nas"], people_only=True)
        said = await run(w, LEA, "interne", "echo plus loin", session=session.id)
        return w, said

    w, said = live(tmp_path, scenario)
    assert "réservé aux personnes" in said
    assert not w.ssh.sent and not w.ssh.logins


def test_held_again_a_session_stays_cut(tmp_path):
    """Retenue une seconde fois (une connexion neuve pour la même session), elle garde « Couper Mika »."""
    async def scenario(w: World):
        session, *_ = held(w)
        w.sessions.cut(session.id, LEA)
        again = w.sessions.hold(session, FakeConn(w.ssh, "nas.example.org", "serveur"))
        said = await run(w, LEA, "nas", "uptime", session=session.id)
        return w, again, said

    w, again, said = live(tmp_path, scenario)
    assert again.cut and again.cut_by == LEA
    assert "n'est pas ouverte pour toi" in said and not w.ssh.sent
