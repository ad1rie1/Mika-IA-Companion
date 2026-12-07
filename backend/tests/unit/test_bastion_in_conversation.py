"""Ce que Mika fait sur les machines de chacun en conversation (ADR 0331–0334), dans le vrai noyau composé, avec la
vraie base du bastion, le vrai coffre et ses vraies mains — sur un client SSH factice (``tests/fixtures/bastion_world``).

- ses outils sont offerts à qui est reconnu en tête-à-tête, jamais à une inconnue ni dans un salon ; ``server_list``
  rend ce qu'elle a le droit de connaître, jamais un secret ni une machine invisible ;
- **Seule** : la commande part après son message, la sortie lui revient masquée, la session et la commande sont dans
  la base (pour qui, d'où), un résumé borné entre dans sa vie ; **La connaît** : rien ne part ;
- **Sur ton accord** : une carte chez le propriétaire, et lui seul (ni la personne qui l'a en partage, ni un
  opérateur) ; acceptée, l'acte part ; refusée ou échue, rien ; « Accorder 30 min » ouvre la machine une demi-heure
  pour cette personne, jamais une commande sensible, dont la carte n'offre que Accorder ou Refuser ;
- **le coffre** : une référence se remplace au moment d'envoyer, à son niveau sur l'entrée (Seule : tout de suite ;
  Sur ton accord : sur une carte ; La connaît : refusée), et sa valeur est masquée dans ce qui revient ;
- **une clé d'hôte jamais confirmée** : rien ne part, l'empreinte est rangée « à confirmer » et dite ;
- **aucun secret** n'est dans le journal, ses prompts, ses traces, ses cartes ni la base.
"""

from __future__ import annotations

import asyncio

from mika.app import composition
from mika.contracts import bastion as bastion_c
from mika.contracts import runtime as rt
from mika.contracts.bastion import MASK, RIGHTS_SORT, BastionRule, machine_resource
from mika.kernel.frame import Audience
from mika.kernel.registry import ArbitrationPolicy
from mika.plugins.bastion.tools import bounded
from mika.ports.bastion import (
    ALONE,
    ASK,
    CONNECT,
    HER,
    KNOWS,
    PENDING,
    VALIDATED,
    CommandDraft,
    MachineDraft,
    SessionDraft,
)
from mika.ports.llm_budget import TOOL_CUT
from mika.ports.vault import VIA_WEB, Act, EntryDraft
from mika.runtime.tool_offer import offer
from mika.vocab.access import EVERYONE, Table
from mika.vocab.episodes import Kind
from mika.vocab.privacy import ChannelTrust
from mika.vocab.rights import Rights
from tests.fixtures.bastion_world import (
    BANK,
    DB,
    FINGERPRINT,
    JULIEN,
    LEA,
    PASS,
    TOKEN,
    FakeFiles,
    World,
    ask,
    everything,
    last_request,
    live,
    no_secret,
    pending,
    prompts,
    run,
    tool_said,
)

TOOLS = {"server_list", "server_run", "server_read", "server_write", "server_edit", "server_procedure",
         "server_propose", "server_history"}


# ── à qui ───────────────────────────────────────────────────────────────────


def test_her_tools_are_offered_face_to_face_never_to_a_stranger_or_a_room(tmp_path):
    async def scenario(w: World):
        await ask(w, LEA, "bonjour")
        offered = {t.name for t in w.llm.calls[-1].tools}
        frame, reg = w.kernel.mind.frame(), w.kernel.mind.registry
        policy = composition.policies()[Kind.REPLY]
        stranger = Audience(persons=("web_9",), channel="web", public=False, trust=ChannelTrust.ACCOUNT.value)
        room = Audience(persons=(LEA, JULIEN), channel="web", room="salon", public=True,
                        trust=ChannelTrust.AUTHENTICATED.value, person=LEA)
        others = [set(offer(reg.tools, policy, Kind.REPLY, aud, frame=frame, rights=Rights(), ports=w.kernel.ports))
                  for aud in (stranger, room)]
        return offered, others

    offered, (stranger, room) = live(tmp_path, scenario)
    assert TOOLS <= offered
    assert not TOOLS & stranger and not TOOLS & room


def test_the_list_says_what_she_may_know_never_a_secret_nor_an_invisible_machine(tmp_path):
    async def scenario(w: World):
        w.script.calls = {"machines": ("server_list", {})}
        await ask(w, LEA, "quelles machines ?")
        mine = tool_said(w.llm)
        await ask(w, JULIEN, "quelles machines ?")
        return mine, tool_said(w.llm)

    mine, julien = live(tmp_path, scenario)
    assert "« NAS de la maison » (clé nas)" in mine and "« Serveur web » (clé web)" in mine
    assert "« Machine de la cave » (clé cave)" in mine and "à quoi sert nas" in mine
    assert "Coffre-fort" not in mine  # Invisible : elle ignore qu'elle existe
    assert "tu y agis seule" in mine and "tu la connais" in mine and "tes comptes : admin" in mine
    assert "jointe par rebond depuis : NAS de la maison" in mine
    assert "Serveur web" in julien and "NAS" not in julien  # Julien n'a que ce qu'on lui partage
    no_secret(mine, julien)


# ── Seule, La connaît ───────────────────────────────────────────────────────


def test_alone_it_runs_after_her_message_and_what_comes_back_is_masked(tmp_path):
    async def scenario(w: World):
        said = await run(w, LEA, "nas", "montre ⟦coffre:jeton⟧")
        await asyncio.sleep(1)
        req = last_request(w.kernel)
        session = w.store.session(req.session)
        commands = w.store.commands(session=req.session)
        history = w.vault.history(w.entries["jeton"])
        return w, said, req, session, commands, history, everything(w.kernel), prompts(w.llm)

    w, said, req, session, commands, history, journal, read = live(tmp_path, scenario)
    # la commande ne porte pas la valeur (ni la machine ni un journal ne la voient) : elle passe par son entrée standard
    assert w.ssh.sent == [("nas.example.org", 'IFS= read -r __bastion_1 && {\nmontre "${__bastion_1}"\n}',
                           f"{TOKEN}\n")]
    assert w.ssh.secrets_seen == [PASS]  # le secret du compte, ouvert au dernier moment
    assert "Fait sur « NAS de la maison »" in said and MASK in said
    assert req.status == rt.ANSWERED and not req.approval
    assert session.who == HER and session.person == LEA and session.origin == "chat" and session.ended
    assert commands[0].text == "montre ⟦coffre:jeton⟧" and MASK in commands[0].output
    assert any(h.action == "envoyee" and h.host == "nas.example.org" for h in history)
    assert '"bastion.acted"' in journal or "Sur « NAS de la maison » : montre ⟦coffre:jeton⟧ (code 0)" in journal
    no_secret(said, journal, read, commands[0].output, "\n".join(w.traces))


def test_knowing_a_machine_is_not_acting_on_it(tmp_path):
    async def scenario(w: World):
        said = await run(w, LEA, "cave", "uptime")
        return w, said, pending(w.kernel)

    w, said, waiting = live(tmp_path, scenario)
    assert "sans pouvoir y agir" in said and not waiting and not w.ssh.sent


def test_a_reference_she_only_knows_is_refused_before_anything_leaves(tmp_path):
    async def scenario(w: World):
        said = await run(w, LEA, "nas", "echo ⟦coffre:banque⟧")
        unknown = await run(w, LEA, "nas", "echo ⟦coffre:inconnue⟧")
        return w, said, unknown

    w, said, unknown = live(tmp_path, scenario)
    assert "⟦coffre:banque⟧ ne t'est pas ouverte" in said and "⟦coffre:inconnue⟧" in unknown
    assert not w.ssh.sent


# ── Sur ton accord ──────────────────────────────────────────────────────────


def test_on_her_word_a_card_goes_to_the_owner_and_only_the_owner_decides(tmp_path):
    async def scenario(w: World):
        said = await run(w, LEA, "web", "uptime")
        (proposal,) = pending(w.kernel)
        cards = await w.port.approval_cards(LEA)
        before = list(w.ssh.sent)
        stolen = await w.port.decide_card(JULIEN, proposal, True, cards[0]["digest"])
        operator = await w.port.decide_card("user_1", proposal, True, cards[0]["digest"])
        done = await w.port.decide_card(LEA, proposal, True, cards[0]["digest"])
        await asyncio.sleep(1)
        return w, said, cards, before, stolen, operator, done, last_request(w.kernel)

    w, said, cards, before, stolen, operator, done, req = live(tmp_path, scenario)
    assert "rien n'est encore parti sur « Serveur web »" in said and not before
    assert len(cards) == 1 and cards[0]["choices"] == [bastion_c.GRANT_CHOICE]
    assert "uptime" in cards[0]["text"] and "Accorder 30 min" in cards[0]["text"]
    assert stolen == "forbidden" and operator == "forbidden" and done == "approved"
    assert w.ssh.sent == [("web.example.org", "uptime", "")] and req.status == rt.ANSWERED


def test_a_sharer_asks_the_owner_decides_and_the_session_is_for_the_sharer(tmp_path):
    async def scenario(w: World):
        said = await run(w, JULIEN, "web", "uptime")
        (proposal,) = pending(w.kernel)
        his = await w.port.approval_cards(JULIEN)
        hers = await w.port.approval_cards(LEA)
        await w.port.decide_card(LEA, proposal, True, hers[0]["digest"])
        await asyncio.sleep(1)
        req = last_request(w.kernel)
        w.script.calls = {"historique": ("server_history", {"machine": "web"})}
        await ask(w, LEA, "lance uptime toi-même")  # rien : son outil n'est appelé que sur « historique »
        await ask(w, JULIEN, "l'historique ?")
        seen_by_julien = tool_said(w.llm)
        return said, his, hers, w.store.session(req.session), seen_by_julien

    said, his, hers, session, seen = live(tmp_path, scenario)
    assert "Léa, à qui est la machine, l'accepte" in said
    assert his == [] and len(hers) == 1  # la carte va chez le propriétaire, pas chez qui l'a en partage
    assert session.person == JULIEN and session.who == HER
    assert f"session {session.id}" in seen


def test_refused_or_expired_nothing_leaves(tmp_path):
    async def scenario(w: World):
        await run(w, LEA, "web", "uptime")
        (first,) = pending(w.kernel)
        await w.port.decide_card(LEA, first, False, "")
        await asyncio.sleep(1)
        refused = last_request(w.kernel)
        await run(w, LEA, "web", "echo deux")
        await asyncio.sleep(11 * 60)  # la carte vaut 10 minutes
        return w, refused, last_request(w.kernel), pending(w.kernel)

    w, refused, expired, waiting = live(tmp_path, scenario)
    assert refused.status == rt.REFUSED and expired.status == rt.EXPIRED and not waiting
    assert not w.ssh.sent


def test_thirty_minutes_open_the_machine_but_never_a_sensitive_command(tmp_path):
    async def scenario(w: World):
        await run(w, LEA, "web", "uptime")
        (proposal,) = pending(w.kernel)
        cards = await w.port.approval_cards(LEA)
        chosen = await w.port.choose_card(LEA, proposal, bastion_c.GRANT_CHOICE, cards[0]["digest"])
        await asyncio.sleep(1)
        free = await run(w, LEA, "web", "echo sans carte")
        await asyncio.sleep(1)
        sensitive = await run(w, LEA, "web", "rm -rf /srv/site")
        (asked,) = pending(w.kernel)
        sensitive_cards = await w.port.approval_cards(LEA)
        refused_choice = await w.port.choose_card(LEA, asked, bastion_c.GRANT_CHOICE, sensitive_cards[0]["digest"])
        await w.port.decide_card(LEA, asked, False, "")
        await asyncio.sleep(31 * 60)
        later = await run(w, LEA, "web", "echo trop tard")
        julien = await run(w, JULIEN, "web", "echo pour julien")
        return w, chosen, free, sensitive, sensitive_cards, refused_choice, later, julien

    w, chosen, free, sensitive, cards, refused_choice, later, julien = live(tmp_path, scenario)
    assert chosen == "approved"
    assert "Fait sur « Serveur web »" in free
    assert "Une commande sensible" in sensitive and cards[0]["choices"] == []
    assert refused_choice == "invalid"
    assert "rien n'est encore parti" in later  # 30 minutes passées : une carte de nouveau
    assert "rien n'est encore parti" in julien  # l'accord valait pour Léa
    assert [c for _h, c, _s in w.ssh.sent] == ["uptime", "echo sans carte"]


def test_a_reference_on_her_word_goes_through_a_card_of_its_owner(tmp_path):
    async def scenario(w: World):
        said = await run(w, LEA, "nas", "echo ⟦coffre:base⟧")
        (proposal,) = pending(w.kernel)
        cards = await w.port.approval_cards(LEA)
        await w.port.decide_card(LEA, proposal, True, cards[0]["digest"])
        await asyncio.sleep(1)
        req = last_request(w.kernel)
        return w, said, cards, w.store.commands(session=req.session), everything(w.kernel)

    w, said, cards, commands, journal = live(tmp_path, scenario)
    assert "rien n'est encore parti" in said and "base" in cards[0]["text"]
    assert w.ssh.sent == [("nas.example.org", 'IFS= read -r __bastion_1 && {\necho "${__bastion_1}"\n}', f"{DB}\n")]
    assert MASK in commands[0].output
    no_secret(journal, cards[0]["text"])


# ── la clé d'hôte ───────────────────────────────────────────────────────────


def test_a_host_key_never_confirmed_stops_everything_and_is_kept_to_confirm(tmp_path):
    async def scenario(w: World):
        said = await run(w, LEA, "neuve", "uptime")
        return w, said, w.store.host_keys(w.machines["neuve"]), last_request(w.kernel)

    w, said, keys, req = live(tmp_path, scenario)
    assert not w.ssh.sent and req.status == rt.FAILED and req.why == "cle_inconnue"
    assert [k.state for k in keys] == [PENDING] and keys[0].fingerprint == FINGERPRINT
    assert FINGERPRINT in said and "c'est son propriétaire qui la confirme" in said


# ── aucun secret ────────────────────────────────────────────────────────────


def test_no_secret_reaches_her_journal_prompts_traces_cards_or_the_base(tmp_path):
    async def scenario(w: World):
        await run(w, LEA, "nas", "montre ⟦coffre:jeton⟧")
        await run(w, LEA, "web", "montre")
        (proposal,) = pending(w.kernel)
        cards = await w.port.approval_cards(LEA)
        await w.port.decide_card(LEA, proposal, True, cards[0]["digest"])
        await asyncio.sleep(1)
        w.script.calls = {"historique": ("server_history", {"machine": "web"})}
        await ask(w, LEA, "l'historique ?")
        base = "\n".join(c.text + c.output for c in w.store.commands(limit=100))
        params = w.kernel.mind.frame().env.params_of(bastion_c.OWNER, w.kernel.mind.root).model_dump_json()
        return everything(w.kernel), prompts(w.llm), "\n".join(w.traces), str(cards), base, params

    for text in live(tmp_path, scenario):
        no_secret(text)


def test_the_procedure_state_is_read_from_the_base(tmp_path):
    """Une procédure qu'elle propose est dans la base, à valider ; elle ne part pas avant."""
    async def scenario(w: World):
        w.script.calls = {"propose": ("server_propose", {"machine": "nas", "name": "Mise à jour",
                                                         "steps": ["echo un", "echo deux"], "why": "chaque semaine"})}
        await ask(w, LEA, "propose une procédure")
        said = tool_said(w.llm)
        return said, w.store.procedures(w.machines["nas"])

    said, procs = live(tmp_path, scenario)
    assert "Proposée : « Mise à jour »" in said
    assert len(procs) == 1 and procs[0].state != VALIDATED and procs[0].proposed_by == HER


# ── les fichiers, l'arrière-plan, le mode pro, ce qu'elle dit ensuite ───────


def test_a_file_is_read_and_written_by_sftp_the_old_one_kept_and_the_difference_masked(tmp_path):
    async def scenario(w: World):
        w.ssh.disk["nas.example.org"] = {"/etc/app.conf": b"cle=ancienne\nport=80\n"}
        w.script.calls = {"écris": ("server_write", {"machine": "nas", "path": "/etc/app.conf",
                                                       "content": "cle=⟦coffre:jeton⟧\nport=80\n"})}
        await ask(w, LEA, "écris la conf")
        wrote = tool_said(w.llm)
        w.script.calls = {"lis": ("server_read", {"machine": "nas", "path": "/etc/app.conf"})}
        await ask(w, LEA, "lis la conf")
        read = tool_said(w.llm)
        return w, wrote, read, everything(w.kernel)

    w, wrote, read, journal = live(tmp_path, scenario)
    disk = w.ssh.disk["nas.example.org"]
    assert disk["/etc/app.conf"] == f"cle={TOKEN}\nport=80\n".encode()  # remplacée au moment d'écrire
    assert disk["/etc/app.conf.mika-avant"] == b"cle=ancienne\nport=80\n"
    assert "-cle=ancienne" in wrote and f"+cle={MASK}" in wrote and "ancien gardé" in wrote
    assert f"cle={MASK}" in read and "sftp get /etc/app.conf" in read
    no_secret(wrote, read, journal)


def test_a_file_is_read_by_lines_from_where_she_asks_and_a_big_one_in_whole_lines_with_where_it_stops(tmp_path):
    """Un fichier se lit par lignes numérotées (ADR 0344) : la plage demandée, ou ce que tient la place d'une sortie,
    en lignes entières. L'exécutant le découpe : un gros fichier n'est jamais coupé au milieu, ni au magasin ni pour
    elle, et l'en-tête dit d'où repartir."""
    big = "\n".join(f"option_{i:04d} = " + "v" * 60 for i in range(1, 3001))

    async def scenario(w: World):
        w.ssh.disk["nas.example.org"] = {"/etc/gros.conf": big.encode()}
        w.script.calls = {"lis": ("server_read", {"machine": "nas", "path": "/etc/gros.conf", "offset": 1500,
                                                  "limit": 3})}
        await ask(w, LEA, "lis le milieu")
        middle = tool_said(w.llm)
        w.script.calls = {"tout": ("server_read", {"machine": "nas", "path": "/etc/gros.conf"})}
        await ask(w, LEA, "lis tout")
        whole = tool_said(w.llm)
        req = last_request(w.kernel)
        return middle, whole, w.store.commands(session=req.session)

    middle, whole, commands = live(tmp_path, scenario)
    assert "/etc/gros.conf, lignes 1500 à 1502 sur 3000 :" in middle
    assert "  1500\toption_1500 = " in middle and "option_1503" not in middle and "option_1499" not in middle
    assert "/etc/gros.conf, lignes 1 à " in whole and "sur 3000 :" in whole
    assert "caractères coupés" not in whole and "option_3000" not in whole  # le début, en lignes entières
    shown = [line for line in whole.splitlines() if "\toption_" in line]
    assert shown and all(line.endswith("v" * 60) for line in shown)
    assert len(commands) == 1 and shown[-1].endswith(commands[0].output.splitlines()[-1]), \
        "la session garde ce qu'elle a lu"


def test_a_file_is_edited_by_exact_fragments_all_or_nothing_the_old_one_kept(tmp_path):
    """Retoucher un fichier (ADR 0344) : relu par l'exécutant, retouché tout ou rien, récrit ; l'ancien est gardé et
    la différence revient, masquée. Un fragment introuvable n'écrit rien et dit pourquoi."""
    conf = f"cle={TOKEN}\nport=80\nhote=nas\n"

    async def scenario(w: World):
        w.ssh.disk["nas.example.org"] = {"/etc/app.conf": conf.encode()}
        w.script.calls = {"change": ("server_edit", {"machine": "nas", "path": "/etc/app.conf", "edits": [
            {"old_string": "port=80", "new_string": "port=81"},
            {"old_string": "hote=nas", "new_string": "hote=⟦coffre:jeton⟧"}]})}
        await ask(w, LEA, "change le port")
        edited = tool_said(w.llm)
        after = w.ssh.disk["nas.example.org"]["/etc/app.conf"]
        w.script.calls = {"encore": ("server_edit", {"machine": "nas", "path": "/etc/app.conf", "edits": [
            {"old_string": "port=81", "new_string": "port=82"},
            {"old_string": "port=9999", "new_string": "port=1"}]})}
        await ask(w, LEA, "encore")
        missed = tool_said(w.llm)
        return w, edited, after, missed, everything(w.kernel)

    w, edited, after, missed, journal = live(tmp_path, scenario)
    assert after == f"cle={TOKEN}\nport=81\nhote={TOKEN}\n".encode()  # la référence remplacée au moment d'écrire
    assert w.ssh.disk["nas.example.org"]["/etc/app.conf.mika-avant"] == conf.encode()
    assert "-port=80" in edited and "+port=81" in edited and f"+hote={MASK}" in edited and "ancien gardé" in edited
    assert "ne trouve pas son fragment" in missed and "port=9999" in missed
    assert w.ssh.disk["nas.example.org"]["/etc/app.conf"] == after, "tout ou rien : la première non plus"
    no_secret(edited, missed, journal)


def test_an_edit_never_looks_for_a_secret_and_its_card_shows_each_fragment(tmp_path):
    """Un fragment cherché ne porte ni « ⟦masqué⟧ » ni une référence au coffre (chercher une valeur la devinerait) ;
    sur une machine « Sur ton accord », la carte montre chaque retouche."""
    async def scenario(w: World):
        w.ssh.disk["nas.example.org"] = {"/etc/app.conf": f"cle={TOKEN}\n".encode()}
        w.script.calls = {"masque": ("server_edit", {"machine": "nas", "path": "/etc/app.conf", "edits": [
            {"old_string": f"cle={MASK}", "new_string": "cle=autre"}]})}
        await ask(w, LEA, "masque")
        masked_old = tool_said(w.llm)
        w.script.calls = {"devine": ("server_edit", {"machine": "nas", "path": "/etc/app.conf", "edits": [
            {"old_string": "cle=⟦coffre:jeton⟧", "new_string": "cle=autre"}]})}
        await ask(w, LEA, "devine")
        guessed = tool_said(w.llm)
        w.script.calls = {"carte": ("server_edit", {"machine": "web", "path": "/etc/nginx.conf", "edits": [
            {"old_string": "listen 80;", "new_string": "listen 8080;", "replace_all": True}]})}
        await ask(w, LEA, "carte")
        cards = await w.port.approval_cards(LEA)
        return w, masked_old, guessed, cards

    w, masked_old, guessed, cards = live(tmp_path, scenario)
    assert "porte « ⟦masqué⟧ »" in masked_old and "ne se cherche pas dans un fichier" in guessed
    assert w.ssh.disk["nas.example.org"]["/etc/app.conf"] == f"cle={TOKEN}\n".encode()
    assert len(cards) == 1 and "« listen 80; » devient « listen 8080; » (partout dans le fichier)" in cards[0]["text"]


def test_a_long_command_goes_to_the_background_and_is_read_back_in_the_history(tmp_path):
    async def scenario(w: World):
        w.ssh.slow = 600.0
        said = await run(w, LEA, "nas", "echo longue", background=True)
        req = last_request(w.kernel)
        early = w.store.commands(session=req.session)
        await asyncio.sleep(11 * 60)
        w.script.calls = {"historique": ("server_history", {"machine": "nas", "command": req.command})}
        await ask(w, LEA, "l'historique ?")
        return said, req, early, tool_said(w.llm)

    said, req, early, history = live(tmp_path, scenario)
    assert "arrière-plan" in said and f"commande n° {req.command}" in said
    assert early[0].exit_status is None  # partie, pas finie
    assert "longue" in history and "code 0" in history


def test_in_pro_mode_the_loop_waits_for_the_card(tmp_path):
    async def scenario(w: World):
        asking = asyncio.ensure_future(run(w, LEA, "web", "uptime", mode="pro"))
        await asyncio.sleep(5)
        (proposal,) = pending(w.kernel)
        cards = await w.port.approval_cards(LEA)
        await w.port.decide_card(LEA, proposal, True, cards[0]["digest"])
        return await asking

    said = live(tmp_path, scenario)
    assert "Fait sur « Serveur web »" in said and "up 3 days" in said


def test_after_an_approval_she_says_what_came_back_once(tmp_path):
    fast = ArbitrationPolicy(thresholds={Kind.INITIATIVE: 9.0}, max_rates={Kind.INITIATIVE: 1.0})

    async def scenario(w: World):
        await run(w, LEA, "web", "uptime")
        (proposal,) = pending(w.kernel)
        cards = await w.port.approval_cards(LEA)
        await w.port.decide_card(LEA, proposal, True, cards[0]["digest"])
        await asyncio.sleep(3 * 60)
        spoken = done(w)
        await asyncio.sleep(20 * 60)
        return spoken, done(w), last_request(w.kernel)

    def done(w: World) -> list[str]:
        """Ses initiatives sur ce qu'elle a fait (les autres disent bonjour à qui vient de se connecter)."""
        prompts = ["\n".join([r.system_stable, r.system_volatile, *(str(m.content) for m in r.messages)])
                   for r in w.llm.calls if r.role == "initiative"]
        return [p for p in prompts if "CE QUE TU AS FAIT SUR SES MACHINES" in p]

    spoken, again, req = live(tmp_path, scenario, arbitration=fast)
    assert len(spoken) == len(again) == 1 and req.told
    assert "écris à « Léa »" in spoken[0] and "up 3 days" in spoken[0]
    no_secret(spoken[0])


# ── ce qui ne part pas, et ce qui se relit au moment de partir ──────────────


def test_a_shell_fed_a_sensitive_command_on_its_input_asks_first(tmp_path):
    """« sh » qui lit « reboot » sur son entrée est une commande sensible : une carte, même au niveau « Seule »."""
    async def scenario(w: World):
        said = await run(w, LEA, "nas", "sh", stdin="reboot")
        return w, said, pending(w.kernel)

    w, said, waiting = live(tmp_path, scenario)
    assert "Une commande sensible" in said and len(waiting) == 1 and not w.ssh.sent


def test_the_history_rereads_what_was_typed_with_the_vault(tmp_path):
    """Une valeur du coffre tapée à la main dans un terminal (ou gardée au coffre après coup) ne revient pas en clair
    par l'historique, et ne s'y cherche pas."""
    async def scenario(w: World):
        session = w.store.open_session(SessionDraft(machine=w.machines["nas"], who=LEA, account=w.accounts["nas"],
                                                    user="admin", route="serveur", origin="terminal"))
        typed = w.store.add_command(CommandDraft(session=session.id, who=LEA, text=f"export API={TOKEN}",
                                                 output=f"{BANK}\n"))
        w.store.close_session(session.id)
        said = []
        for trigger, args in (("historique", {}), ("cherche", {"text": TOKEN[:12]}), ("détail", {"command": typed.id})):
            w.script.calls = {trigger: ("server_history", {"machine": "nas", **args})}
            await ask(w, LEA, f"{trigger} ?")
            said.append(tool_said(w.llm))
        return said, prompts(w.llm)

    (listed, searched, detail), read = live(tmp_path, scenario)
    assert f"export API={MASK}" in listed and f"export API={MASK}" in detail and MASK in detail.split("\n")[-1]
    assert "export API" not in searched
    no_secret(listed, searched, detail, read)


def test_a_text_carrying_the_mask_never_leaves(tmp_path):
    """Recopier « ⟦masqué⟧ » remplacerait le secret sur la machine : refusé, quoi qu'en dise son niveau."""
    async def scenario(w: World):
        w.ssh.disk["nas.example.org"] = {"/etc/app.conf": f"cle={TOKEN}\nport=80\n".encode()}
        w.script.calls = {"écris": ("server_write", {"machine": "nas", "path": "/etc/app.conf",
                                                       "content": f"cle={MASK}\nport=81\n"})}
        await ask(w, LEA, "écris la conf")
        wrote = tool_said(w.llm)
        ran = await run(w, LEA, "nas", f"echo {MASK} > /etc/app.conf")
        return w, wrote, ran

    w, wrote, ran = live(tmp_path, scenario)
    assert "porte « ⟦masqué⟧ »" in wrote and "porte « ⟦masqué⟧ »" in ran
    assert w.ssh.disk["nas.example.org"]["/etc/app.conf"] == f"cle={TOKEN}\nport=80\n".encode()
    assert not w.ssh.sent and not w.ssh.logins


def test_a_text_carrying_a_cut_mark_never_leaves(tmp_path):
    """Recopier la marque d'une coupure remplacerait ce qu'elle n'a pas lu : refusé, quoi qu'en dise son niveau — celle
    d'une sortie coupée au milieu comme celle d'un résultat abrégé pour le contexte."""
    middle = bounded("x" * 9000, 1000)

    async def scenario(w: World):
        w.ssh.disk["nas.example.org"] = {"/etc/app.conf": b"port=80\n"}
        w.script.calls = {"écris": ("server_write", {"machine": "nas", "path": "/etc/app.conf",
                                                       "content": f"port=81\n{middle}\n"})}
        await ask(w, LEA, "écris la conf")
        wrote = tool_said(w.llm)
        ran = await run(w, LEA, "nas", f"printf 'a{TOOL_CUT}' > /etc/app.conf")
        return w, wrote, ran

    w, wrote, ran = live(tmp_path, scenario)
    assert "marque d'une coupure" in wrote and "marque d'une coupure" in ran
    assert w.ssh.disk["nas.example.org"]["/etc/app.conf"] == b"port=80\n"
    assert not w.ssh.sent and not w.ssh.logins


def test_the_delay_she_asks_stays_under_the_servers_and_shows_on_the_card(tmp_path):
    async def scenario(w: World):
        await run(w, LEA, "web", "uptime", timeout_s=6 * 3600)
        (args,) = pending(w.kernel).values()
        cards = await w.port.approval_cards(LEA)
        return args, cards[0]["text"]

    args, text = live(tmp_path, scenario)
    assert args["timeout_s"] == 120  # le délai réglé (``run_s``), pas les 6 h qu'elle demandait
    assert "Arrêtée au bout de 120 s" in text
    assert "timeout_s" in bastion_c.PINNED[bastion_c.RUN]  # la carte décide aussi du délai


def test_a_jump_she_does_not_know_is_not_named(tmp_path):
    async def scenario(w: World):
        behind = w.store.add_machine(LEA, MachineDraft(name="Derrière le coffre", key="derriere",
                                                       host="derriere.example.org", level=ALONE,
                                                       routes=(f"rebond:{w.machines['coffre-fort']}",)))
        w.store.add_account(behind.id, "admin", w.entries["compte"])
        w.script.calls = {"machines": ("server_list", {})}
        await ask(w, LEA, "quelles machines ?")
        return tool_said(w.llm)

    said = live(tmp_path, scenario)
    assert "Derrière le coffre" in said and "une machine que tu ne connais pas" in said
    assert "Coffre-fort" not in said


def test_a_jump_through_someone_elses_machine_on_her_word_is_no_route(tmp_path):
    """Passer par la machine d'un autre « Sur ton accord » demanderait l'accord de cet autre, que la carte du
    propriétaire de la machine visée ne donne pas : pas de route."""
    async def scenario(w: World):
        his = w.vault.create(JULIEN, EntryDraft(name="Son compte", key="sien", login="admin", secret="sien-9Kq!",
                                                level=ALONE), Act(JULIEN, VIA_WEB))
        relay = w.store.add_machine(JULIEN, MachineDraft(name="Relais de Julien", key="relais",
                                                         host="relais.example.org", level=ASK))
        w.store.add_account(relay.id, "admin", his.id)
        w.store.share(relay.id, LEA, CONNECT, JULIEN)
        behind = w.store.add_machine(LEA, MachineDraft(name="Derrière le relais", key="loin", host="loin.example.org",
                                                       level=ALONE, routes=(f"rebond:{relay.id}",)))
        w.store.add_account(behind.id, "admin", w.entries["compte"])
        said = await run(w, LEA, "loin", "uptime")
        return w, said, pending(w.kernel)

    w, said, waiting = live(tmp_path, scenario)
    assert "Aucune route ne t'est ouverte" in said and not waiting and not w.ssh.sent and not w.ssh.logins


def test_a_line_that_lowers_her_level_after_the_card_stops_the_act(tmp_path):
    """L'acte se relit au départ par son tableau (``rights.level_now``) : une ligne « tous → La connaît » posée après la
    carte l'arrête, même acceptée."""
    tables: dict[str, Table[BastionRule]] = {}

    async def scenario(w: World):
        await run(w, LEA, "web", "uptime")
        (proposal,) = pending(w.kernel)
        cards = await w.port.approval_cards(LEA)
        tables[machine_resource(w.machines["web"])] = Table[BastionRule](
            lines=(BastionRule(who=(EVERYONE,), level=KNOWS),), default=BastionRule())
        await w.port.decide_card(LEA, proposal, True, cards[0]["digest"])
        await asyncio.sleep(1)
        return w, last_request(w.kernel)

    w, req = live(tmp_path, scenario, rights=Rights(tables={RIGHTS_SORT: tables}))
    assert not w.ssh.sent and req.status == rt.FAILED


def test_a_share_narrowed_to_another_account_after_the_card_stops_the_act(tmp_path):
    async def scenario(w: World):
        await run(w, JULIEN, "web", "uptime")
        (proposal,) = pending(w.kernel)
        cards = await w.port.approval_cards(LEA)
        deploy = w.store.add_account(w.machines["web"], "deploy", w.entries["compte"])
        w.store.share(w.machines["web"], JULIEN, CONNECT, LEA, account=deploy.id)
        await w.port.decide_card(LEA, proposal, True, cards[0]["digest"])
        await asyncio.sleep(1)
        return w, last_request(w.kernel)

    w, req = live(tmp_path, scenario)
    assert not w.ssh.sent and req.status == rt.FAILED


def test_a_session_whose_recording_cannot_open_is_still_closed(tmp_path):
    async def scenario(w: World):
        def full(_session: int):
            raise OSError("disque plein")

        w.store.recording_path = full
        await run(w, LEA, "nas", "uptime")
        await asyncio.sleep(1)
        return w.store.sessions(machine=w.machines["nas"])

    (session,) = live(tmp_path, scenario)
    assert session.ended


def test_a_file_that_never_ends_is_given_up_within_the_delay(tmp_path, monkeypatch):
    """Un montage figé ou un fichier sans fin ne tient pas l'acte ouvert : la lecture SFTP est bornée par son délai."""
    async def frozen(self, path: str, *, limit: int = 0) -> bytes:
        await asyncio.sleep(24 * 3600)
        return b""

    monkeypatch.setattr(FakeFiles, "read", frozen)

    async def scenario(w: World):
        w.script.calls = {"lis": ("server_read", {"machine": "nas", "path": "/mnt/fige/fichier"})}
        await ask(w, LEA, "lis le fichier")
        await asyncio.sleep(5 * 60)
        req = last_request(w.kernel)
        return req, w.store.session(req.session), w.store.commands(session=req.session)

    req, session, commands = live(tmp_path, scenario)
    assert session.ended and req.status in (rt.ANSWERED, rt.FAILED)
    assert "rien en 120 s, abandonné" in commands[0].output
