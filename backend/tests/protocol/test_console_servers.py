"""La console des serveurs (ADR 0331–0334, lot C2), à travers le vrai serveur composé : Outils › Serveurs et ses
onglets, sa roue, la fiche d'une machine et ses onglets, celle d'une session (son écran rejoué, sa frise), l'onglet
« Serveurs » de la fiche d'une personne, Réglages › Droits › Serveurs et le tableau d'une machine, la file
« À valider ».

- **Aucun secret** : aucune page ne porte la valeur d'un compte ni ce que le masque a retiré d'un écran ; un compte se
  dit par son identifiant et le nom de son entrée du coffre ; une injection, par le nom de l'entrée.
- **L'opérateur ne décide pas à la place du propriétaire** : une carte sur la machine d'une autre se lit sans
  « Approuver » ni « Accorder 30 min » ; sur la sienne, il la décide, et « Accorder 30 min » lui est offert.
- **Il ne fait que retirer ou fermer** : fermer une session, couper Mika, retirer une validation, remettre une clé
  d'hôte à confirmer, retirer un partage, rendre une machine invisible, ouvrir ou refermer le réseau local. Chaque geste
  est une action de la console, à son nom (le journal des gestes le dit).
- **Il ne donne aucun accès** : il règle le tableau de ses machines seulement, une ligne ne dépasse pas le niveau de la
  machine, la ligne par défaut ne fait que descendre.
- **Ses paramètres** sont de vrais réglages : la garde (l'entretien l'honore), la liste de départ des commandes
  sensibles et le réseau local (le plugin les reçoit), le tout journalisé.
"""

from __future__ import annotations

import html
import json
import re
import time
from typing import Any
from urllib.parse import quote

import pytest

from mika.adapters.ssh.recorder import Recorder, read_cast
from mika.app.domains.bastion.console.session import prompt_parts, render_screen
from mika.app.domains.bastion.settings import BastionSettings
from mika.app.handmade import pages
from mika.contracts import bastion as bastion_c
from mika.contracts import identity as identity_c
from mika.contracts import runtime as rt
from mika.contracts.bastion import machine_resource
from mika.kernel.events import Content, Origin
from mika.plugins.bastion import params_of
from mika.ports.bastion import (
    ALONE,
    ASK,
    CONFIRMED,
    CONNECT,
    HER,
    INVISIBLE,
    KNOWS,
    ON_SESSION,
    PENDING,
    CommandDraft,
    MachineChange,
    MachineDraft,
    ProcedureDraft,
    SessionDraft,
)
from mika.ports.vault import VIA_WEB, Act, EntryDraft
from mika.vocab.privacy import Sensitivity
from tests.fixtures.console_html import ConsoleHTML
from tests.protocol.test_moi_mail import second_person
from tests.protocol.test_web import bootstrap, world  # noqa: F401 — fixture partagée

#: ce qui ne doit paraître nulle part : la valeur d'un compte, ce qu'un écran affichait avant le masque
MARK = "REPERE4S9V"
SECRET = f"Hq3!{MARK}-pw"
FINGERPRINT = "SHA256:" + "C" * 43


def _page(client, url: str) -> str:
    r = client.get(url)
    assert r.status_code == 200, (url, r.status_code, r.text[:400])
    try:
        ConsoleHTML(r.text).check()
    except AssertionError as exc:
        raise AssertionError(f"{url} : {exc}") from None
    text = html.unescape(r.text)
    assert MARK not in text and MARK.lower() not in text, url
    return text


def _csrf(page: str) -> str:
    found = re.search(r'name="csrf" value="([^"]+)"', page)
    assert found is not None
    return html.unescape(found.group(1))


def fiche(kind: str, key: str, tab: str = "") -> str:
    return f"/admin/fiche/{kind}/{quote(key, safe='~')}" + (f"?onglet={tab}" if tab else "")


def _record(path, lines: list[tuple[str, str]]) -> None:
    """Un écran enregistré, au fil d'une horloge réglée à la main : ce qui s'affiche, les repères."""
    clock = [0.0]
    with Recorder(path, cols=120, rows=32, started=time.time(), hide=(SECRET,), monotonic=lambda: clock[0]) as rec:
        for kind, data in lines:
            clock[0] += 1.0
            if kind == "o":
                rec.output(data)
            elif kind == "cmd":
                rec.command(data)
            elif kind == "inj":
                rec.injected(data, (SECRET,))
            elif kind == "r":
                cols, rows = data.split("x")
                rec.resize(int(cols), int(rows))


@pytest.fixture
def serveurs(world):  # noqa: F811
    """Adrien (l'opérateur) et Léa : le NAS d'Adrien (un compte, partagé à Léa, une procédure validée, sa clé
    confirmée, un écran enregistré avec une injection), le NUC de Léa à une adresse locale (une carte de Mika y attend
    l'accord de Léa), une session de Léa ouverte sur le NAS où Mika rebondit, une session de Mika."""
    client, live, _ = world
    bootstrap(client)
    lea = second_person(client, live, "lea")
    frame = live.kernel.mind.frame()
    adrien = next(a for a in client.portal.call(live.accounts.all) if a.username == "adrien")
    me = str(frame.get(identity_c.PERSON(adrien.handle)) or adrien.handle)
    store, vault = live.kernel.ports["bastion"], live.kernel.ports["vault"]
    entry = vault.create(me, EntryDraft(name="NAS · admin", key="nas-admin", login="admin", secret=SECRET),
                         Act(me, VIA_WEB))
    nas = store.add_machine(me, MachineDraft(name="NAS de la maison", host="nas.example.org", key="nas",
                                             purpose="les sauvegardes", tags=("maison",), level=ASK))
    account = store.add_account(nas.id, "admin", entry.id)
    store.saw_host_key(nas.id, "ssh-ed25519", FINGERPRINT)
    store.confirm_host_key(nas.id, FINGERPRINT, me)
    share = store.share(nas.id, lea, CONNECT, me)
    proc = store.add_procedure(nas.id, ProcedureDraft(name="Mises à jour", steps=("apt update", "apt upgrade -y"),
                                                      daily_at=4 * 60), me)
    store.validate_procedure(proc.id, me)
    nuc = store.add_machine(lea, MachineDraft(name="Le NUC de Léa", host="192.168.1.31", key="nuc-lea", level=ASK))
    lea_entry = vault.create(lea, EntryDraft(name="NUC · plex", key="nuc-plex", login="plex", secret=SECRET),
                             Act(lea, VIA_WEB))
    lea_account = store.add_account(nuc.id, "plex", lea_entry.id)
    # un écran d'Adrien, fini : une injection (la valeur, masquée, ne s'enregistre pas), deux commandes
    mine = store.open_session(SessionDraft(machine=nas.id, who=me, account=account.id, user="admin", route="serveur",
                                           origin="terminal", recorded=True))
    _record(store.recording_path(mine.id), [
        ("o", "Welcome to Debian\r\n"), ("o", "admin@nas:~$ "), ("cmd", "sudo systemctl restart nfs"),
        ("o", "sudo systemctl restart nfs\r\n[sudo] password for admin: "), ("inj", "NAS · admin"),
        ("o", f"{SECRET}\r\n"), ("r", "160x44"), ("o", "admin@nas:~$ \x1b[1mexit\x1b[0m\r\nlogout\r\n")])
    store.add_command(CommandDraft(session=mine.id, who=me, text="sudo systemctl restart nfs", source="reperee"))
    store.close_session(mine.id, closed_by=me, reason="terminée")
    # Léa sur le NAS, ouverte, et Mika qui y rebondit (son propre canal)
    hers = store.open_session(SessionDraft(machine=nas.id, who=lea, account=account.id, user="admin",
                                           route="serveur", origin="terminal", recorded=True))
    _record(store.recording_path(hers.id), [("o", "admin@nas:~$ "), ("cmd", "df -h"), ("o", "df -h\r\n")])
    live.kernel.ports["bastion_sessions"].hold(hers, None)
    rebound = store.open_session(SessionDraft(machine=nas.id, who=HER, account=account.id, user="admin",
                                              route="serveur", origin=ON_SESSION, via_session=hers.id, person=lea))
    store.add_command(CommandDraft(session=rebound.id, who=HER, text="df -h /", exit_status=0, duration_us=100_000,
                                   output="/dev/sda1 80G 74G 6.4G 92% /"))
    # une carte de Mika sur le NUC de Léa : seule Léa en décide ; une sur le NAS : Adrien
    now = live.kernel.mind.clock.now()
    lea_handle = str((frame.get(identity_c.HANDLES(lea)) or (lea,))[0])
    seqs = []
    for m, owner, decider, a, command in ((nuc, lea, lea_handle, lea_account, "journalctl -u plex -n 100"),
                                          (nas, me, adrien.handle, account, "apt list --upgradable")):
        payload = {"machine": m.id, "owner": owner, "person": owner, "target": decider, "op": "commande",
                   "account": a.id, "user": a.user, "command": command, "stdin": "", "path": "", "content": "",
                   "procedure": 0, "name": "", "steps": [], "via_session": 0, "jump": 0, "refs": [], "sensitive": [],
                   "granted": False, "background": False, "timeout_s": 120, "origin": "chat", "request": "1:a",
                   "approval": "conversation", rt.DECIDER: decider, rt.EXPIRES: now + 3_600_000_000}
        payload["_apercu"] = rt.call_digest(payload, bastion_c.PINNED[bastion_c.RUN])
        draft = rt.EFFECT_PROPOSED.draft(
            capability=bastion_c.RUN, owner=bastion_c.OWNER, args_json=json.dumps(payload, sort_keys=True),
            summary=Content.of(f"Lancer une commande sur {m.name}", level=int(Sensitivity.PERSONAL)), approval=True,
            context=f"bastion:{m.id}", about=(decider,))
        commit = client.portal.call(lambda d=draft: live.kernel.mind.append([d], emitter=rt.OWNER, correlation="sv",
                                                                            origin=Origin.GENESIS))
        seqs += list(commit.seqs)
    return {"client": client, "live": live, "store": store, "me": me, "lea": lea, "nas": nas, "nuc": nuc,
            "share": share, "proc": proc, "mine": mine, "hers": hers, "rebound": rebound, "on_nuc": seqs[0],
            "on_nas": seqs[1]}


def _key(c: dict[str, Any], name: str) -> str:
    m = c[name]
    return f"{m.owner}~{m.key}"


# ── aucun secret, chaque page dessinée ──


def test_every_page_of_the_servers_shows_no_secret(serveurs):
    c = serveurs
    client = c["client"]
    nas, nuc = _key(c, "nas"), _key(c, "nuc")
    urls = ["/admin/serveurs", "/admin/serveurs/machines", "/admin/serveurs/machines?vue=partagees",
            f"/admin/serveurs/machines?qui={c['lea']}", "/admin/serveurs/en-cours", "/admin/serveurs/sessions",
            "/admin/serveurs/sessions?periode=30j", f"/admin/serveurs/sessions?qui={c['lea']}",
            "/admin/serveurs/commandes", "/admin/serveurs/commandes?q=nfs", "/admin/serveurs/commandes?vue=sensibles",
            "/admin/serveurs/cles", "/admin/serveurs/parametres",
            fiche("machine", nas), *(fiche("machine", nas, t) for t in ("historique", "procedures", "acces", "cle")),
            fiche("machine", nuc), fiche("machine", nuc, "acces"),
            *(fiche("session", str(c[k].id)) for k in ("mine", "hers", "rebound")),
            fiche("person", c["lea"], "serveurs"), fiche("person", c["me"], "serveurs"),
            "/admin/reglages/droits", f"/admin/reglages/droits?detail=serveurs:{machine_resource(c['nas'].id)}",
            f"/admin/reglages/droits?detail=serveurs:{machine_resource(c['nas'].id)}&regler=1",
            *(f"/admin/approbations/en_attente?demande={c[k]}" for k in ("on_nuc", "on_nas"))]
    seen = {u: _page(client, u) for u in urls}
    # ce qu'elles montrent : la clé pour le code, le compte par son identifiant et le nom de son entrée
    machines = seen["/admin/serveurs"]
    assert "nas" in machines and "nuc-lea" in machines and "Le NUC de Léa" in machines
    screen = seen[fiche("session", str(c["mine"].id))]
    assert "data-sv-player" in screen and "injection de « NAS · admin »" in screen
    assert "admin · « NAS · admin »" in screen and "La frise" in screen and "160 × 44" in screen
    assert "sudo systemctl restart nfs" in screen and "⟦masqué⟧" in screen
    live = seen[fiche("session", str(c["hers"].id))]
    assert "df -h /" in live and "Session ouverte" in live
    access = seen[fiche("machine", nas, "acces")]
    assert "NAS · admin" in access and "Retirer" in access and "bastion.retirer_partage" in access
    assert "Retirer la validation" in seen[fiche("machine", nas, "procedures")]
    assert "Couper Mika" in live or "Couper " in live
    assert 'id="d-serveurs"' in seen["/admin/reglages/droits"]
    assert "Le NUC de Léa" in seen[fiche("person", c["lea"], "serveurs")]
    assert "Ouvrir le réseau local" in seen[fiche("machine", nuc, "acces")]


def test_its_tabs_and_its_fiches_are_drawn():
    assert {"serveurs/machines", "serveurs/en-cours", "serveurs/sessions", "serveurs/commandes",
            "serveurs/cles"} <= set(pages.DRAWN)
    assert {"machine", "session"} <= set(pages.OVERVIEWS)


def test_a_recorded_screen_is_replayed_in_lines_and_markers(tmp_path):
    """L'écran rejoué : les séquences du terminal ôtées, un retour chariot réécrit la ligne, une injection dite par le
    nom de son entrée sur sa ligne, une commande et un redimensionnement dans la frise."""
    path = tmp_path / "s.cast.gz"
    _record(path, [("o", "admin@nas:~$ "), ("cmd", "ls"), ("o", "ls\r\n\x1b[01;34mbin\x1b[0m  etc\r\n"),
                   ("o", "progress 10%\rprogress 100%\r\n"), ("inj", "NAS · admin"), ("r", "160x44")])
    from mika.ports.bastion import Session

    s = Session(id=1, machine=1, who="adrien", account=1, user="admin", route="serveur", origin="terminal",
                started=1, ended=0)
    screen = render_screen(read_cast(path), s, "Connexion")
    texts = [x["text"] for x in screen.lines]
    assert "bin  etc" in texts and "progress 100%" in texts
    assert any("injection de « NAS · admin »" in x.get("inj", []) for x in screen.lines)
    kinds = [e["kind"] for e in screen.events]
    assert kinds[0] == "sys" and "cmd" in kinds and "inj" in kinds and kinds.count("sys") == 2
    assert prompt_parts("admin@nas:~$ ls") == {"who": "admin@nas", "dir": "~", "end": "$ ", "rest": "ls"}
    assert prompt_parts("bin  etc") is None


# ── ce qu'elle en garde, la place prise, les partages avec les autres ──


def test_what_she_keeps_the_room_taken_and_the_machines_among_the_shares(serveurs):
    c = serveurs
    client, store, live = c["client"], c["store"], c["live"]
    # Accès : là où elle agit (le NAS : sur accord), le souvenir de ses actes ; ailleurs, rien — fixé, pas réglé
    access = _page(client, fiche("machine", _key(c, "nas"), "acces"))
    assert "Ce qu'elle en garde" in access and "Personnel — un souvenir" in access
    store.edit_machine(c["nas"].id, MachineChange(level=KNOWS))
    known = _page(client, fiche("machine", _key(c, "nas"), "acces"))
    assert "Personnel — un souvenir" not in known and ">Rien<" in known
    # la session où elle a rebondi : ce qu'elle en a retenu, relu de sa mémoire (le résumé de son acte)
    said = "J'ai regardé la place sur le NAS de la maison : 92 % pris."
    acted = bastion_c.ACTED.draft(proposal=c["on_nas"], machine=c["nas"].id, owner=c["me"], person=c["lea"],
                                  session=c["rebound"].id, ok=True,
                                  summary=Content.of(said, level=int(Sensitivity.PERSONAL)))
    client.portal.call(lambda: live.kernel.mind.append([acted], emitter=bastion_c.OWNER, correlation="sv-fait",
                                                       origin=Origin.GENESIS))
    for session in ("hers", "rebound"):
        page = _page(client, fiche("session", str(c[session].id)))
        assert "Ce qu'elle en a retenu" in page and said in page, session
    assert "Ce qu'elle en a retenu" not in _page(client, fiche("session", str(c["mine"].id)))
    # Paramètres › Ce qui est gardé : la place prise, les écrans comptés sur le disque
    settings = _page(client, "/admin/serveurs/parametres")
    assert "Place prise" in settings and "d'écrans (90 jours)" in settings
    assert "de sessions et de commandes" in settings
    # Réglages › Droits › Partages : le NAS partagé à Léa, avec les partages des autres domaines ; « Retirer » mène à
    # sa fiche (Accès), qui le fait
    rights = _page(client, "/admin/reglages/droits")
    shares = rights[rights.index('id="d-partages"'):]
    assert "NAS de la maison" in shares and f"/admin/fiche/machine/{c['nas'].id}?onglet=acces#partages" in shares
    assert "Les partages des machines" not in rights  # plus de liste à part dans le sous-onglet Serveurs


# ── qui décide d'une carte ──


def test_the_operator_never_decides_on_the_machine_of_someone_else(serveurs):
    c = serveurs
    client = c["client"]
    page = _page(client, f"/admin/approbations/en_attente?demande={c['on_nuc']}")
    assert "Attend Léa" in page
    assert 'value="approve"' not in page and "bastion.accorder_30_min" not in page
    for decision in ("approve", "reject"):
        r = client.post("/admin/approbations", data={"csrf": _csrf(page), "proposal": str(c["on_nuc"]),
                                                     "decision": decision, "seen": ""}, follow_redirects=False)
        assert r.status_code == 303 and "fait=autre" in r.headers["location"]
    pending = {p.proposal for p in c["live"].kernel.mind.frame().get(rt.PENDING_EFFECTS)}
    assert c["on_nuc"] in pending
    own = _page(client, f"/admin/approbations/en_attente?demande={c['on_nas']}")
    assert 'value="approve"' in own and "Accorder 30 min" in own and "bastion.accorder_30_min" in own
    assert "toi · nas" in own


# ── ce qu'il retire ou ferme ──


def _gesture(client, page: str, action: str, *, field: str = "", value: Any = "", subject: str = "",
             back: str = "/admin/serveurs") -> str:
    data = {"csrf": _csrf(page), "_retour": back}
    if subject:
        data["_sujet"] = subject
    if field:
        data |= {"_fixes": field, field: str(value)}
    r = client.post(f"/admin/action/bastion.{action}", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text[:500]
    return r.headers["location"]


def test_the_operator_closes_cuts_withdraws_resets_and_removes(serveurs):
    c = serveurs
    client, store, live = c["client"], c["store"], c["live"]
    held = live.kernel.ports["bastion_sessions"]
    page = _page(client, fiche("session", str(c["hers"].id)))
    _gesture(client, page, "couper_mika", subject=str(c["hers"].id))
    assert held.get(c["hers"].id).cut
    _gesture(client, page, "fermer_session", subject=str(c["hers"].id))
    s = store.session(c["hers"].id)
    assert s.ended and s.closed_by == c["me"] and s.reason == "fermée par un opérateur"
    procedures = _page(client, fiche("machine", _key(c, "nas"), "procedures"))
    _gesture(client, procedures, "retirer_validation", field="procedure", value=c["proc"].id)
    assert store.procedure(c["proc"].id).state != "validee"
    _gesture(client, procedures, "cle_a_confirmer", subject=_key(c, "nas"))
    assert not any(k.state == CONFIRMED for k in store.host_keys(c["nas"].id))
    access = _page(client, fiche("machine", _key(c, "nas"), "acces"))
    _gesture(client, access, "retirer_partage", field="partage", value=c["share"].id)
    assert store.shares(machine=c["nas"].id) == []
    _gesture(client, access, "rendre_invisible", subject=_key(c, "nas"))
    assert store.machine(c["nas"].id).level == INVISIBLE
    nuc = _page(client, fiche("machine", _key(c, "nuc"), "acces"))
    _gesture(client, nuc, "ouvrir_reseau_local", field="machine", value=c["nuc"].id)
    assert store.machine(c["nuc"].id).local_open and store.machine(c["nuc"].id).local_by == c["me"]
    _gesture(client, nuc, "fermer_reseau_local", field="machine", value=c["nuc"].id)
    assert not store.machine(c["nuc"].id).local_open
    # chaque geste est journalisé, au nom de l'opérateur
    audited = [json.loads(o.data) for o in client.portal.call(lambda: live.kernel.mind.store.latest([rt.OPERATED.name], 100))]
    done = {a["action"] for a in audited if a["outcome"] == "done"}
    assert {f"bastion.{g}" for g in ("couper_mika", "fermer_session", "retirer_validation", "cle_a_confirmer",
                                     "retirer_partage", "rendre_invisible", "ouvrir_reseau_local",
                                     "fermer_reseau_local")} <= done
    adrien = next(a for a in client.portal.call(live.accounts.all) if a.username == "adrien")
    assert {a["by"] for a in audited if a["action"].startswith("bastion.")} == {adrien.handle}


# ── il ne donne aucun accès ──


def test_the_operator_rules_the_table_of_his_machines_only_and_gives_no_access(serveurs):
    c = serveurs
    client, store, live = c["client"], c["store"], c["live"]
    key = f"serveurs:{machine_resource(c['nas'].id)}"
    page = _page(client, f"/admin/reglages/droits?detail={key}&regler=1")
    assert 'action="/admin/reglages/droits/serveurs"' in page and "🔒" in page
    token = _csrf(page)

    def table() -> Any:
        return client.portal.call(lambda: live.settings.of(BastionSettings).bastion_tables()).get(
            machine_resource(c["nas"].id))

    r = client.post("/admin/reglages/droits/serveurs", data={"csrf": token, "cle": key, "faire": "ajouter",
                                                             "defaut_niveau": ASK}, follow_redirects=True)
    assert r.status_code == 200 and len(table().lines) == 1 and table().lines[0].level == INVISIBLE
    r = client.post("/admin/reglages/droits/serveurs", data={
        "csrf": token, "cle": key, "faire": "", "ligne.1": "1", "qui.1|proprietaire": "on", "toujours.1": "on",
        "niveau.1": ALONE, "defaut_niveau": ASK}, follow_redirects=True)
    assert "la console ne donne aucun accès" in html.unescape(r.text)
    assert table().lines[0].level == INVISIBLE
    r = client.post("/admin/reglages/droits/serveurs", data={
        "csrf": token, "cle": key, "faire": "", "ligne.1": "1", "qui.1|proprietaire": "on", "toujours.1": "on",
        "niveau.1": KNOWS, "defaut_niveau": KNOWS}, follow_redirects=True)
    assert "Vaut dès son prochain épisode" in html.unescape(r.text)
    assert store.machine(c["nas"].id).level == KNOWS  # baissée : écrite sur la machine
    r = client.post("/admin/reglages/droits/serveurs", data={"csrf": token, "cle": key, "faire": "",
                                                             "defaut_niveau": ALONE}, follow_redirects=True)
    assert "jamais le monter" in html.unescape(r.text) and store.machine(c["nas"].id).level == KNOWS
    # la machine de Léa : son tableau se lit, ne se règle pas ici
    hers = f"serveurs:{machine_resource(c['nuc'].id)}"
    r = client.post("/admin/reglages/droits/serveurs", data={"csrf": token, "cle": hers, "faire": "ajouter",
                                                             "defaut_niveau": ASK}, follow_redirects=True)
    assert "règle le tableau" in html.unescape(r.text)
    assert client.portal.call(lambda: live.settings.of(BastionSettings).bastion_tables()).get(
        machine_resource(c["nuc"].id)) is None


# ── ses paramètres ──


def test_its_settings_are_real_settings_the_plugin_and_the_upkeep_read(serveurs):
    from tests.protocol.test_console_vault import _form_fields

    c = serveurs
    client, live = c["client"], c["live"]
    page = _page(client, "/admin/serveurs/parametres")
    assert "Les machines à une adresse locale" in page and "nuc-lea" in page and "Le masque" in page
    action, fields = _form_fields(page, "serveurs")
    sent: dict[str, list[str]] = {}
    for k, v in fields:
        sent.setdefault(k, []).append(v)
    # un écran gardé plus longtemps que sa session : refusé, rien n'est enregistré
    bad = {**sent, "sessions": ["3mois"], "screens": ["1an"]}
    r = client.post(action, data=bad, follow_redirects=True)
    assert "plus longtemps que sa session" in html.unescape(r.text)
    assert client.portal.call(lambda: live.settings.of(BastionSettings).options()).sessions == "1an"
    good = {**sent, "sessions": ["6mois"], "screens": ["30j"], "local": ["tous"], "start": ["rm -rf\nsystemctl stop"]}
    r = client.post(action, data=good, follow_redirects=True)
    assert r.status_code == 200
    options = client.portal.call(lambda: live.settings.of(BastionSettings).options())
    assert (options.sessions, options.screens, options.local) == ("6mois", "30j", "tous"), html.unescape(r.text)[:2000]
    assert options.start == ("rm -rf", "systemctl stop")
    params = params_of(live.kernel.mind.frame())
    assert params.local == "tous" and params.start == ("rm -rf", "systemctl stop")
    # l'API par personne lit les mêmes réglages : la garde, la liste de départ, le réseau local
    said = client.get("/api/moi/serveurs/reglages").json()
    assert said["keep"] == {"sessions_days": 182, "screens_days": 30}
    assert [s["key"] for s in said["sensitive"]] == ["rm-rf", "systemctl stop"]
    assert said["local"] == {"mode": "tous", "label": "Ouverte à tous les comptes"}


def test_a_pending_host_key_is_listed_to_confirm(serveurs):
    c = serveurs
    c["store"].saw_host_key(c["nuc"].id, "ssh-ed25519", FINGERPRINT)
    page = _page(c["client"], "/admin/serveurs/cles")
    assert "nuc-lea" in page and "à confirmer" in page
    assert any(k.state == PENDING for k in c["store"].host_keys(c["nuc"].id))
