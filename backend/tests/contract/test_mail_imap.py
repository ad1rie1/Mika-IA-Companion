"""Le courrier réel, contre de faux serveurs IMAP et SMTP qui parlent le vrai
protocole.

- relever : chaque mail rendu une fois, en texte brut ; UID par dossier ;
  plusieurs comptes sans collision ; **un relevé ne marque rien comme lu** ;
  un mail lu ailleurs est su ; un UIDVALIDITY qui change fait tout relire sans
  rien rendre deux fois ;
- ranger : les dossiers et leurs rôles (special-use, noms en UTF-7 modifié),
  leur liste relue à chaque relève, « tous les dossiers » tenus à jour sans
  rien lui rendre, lu/non lu et suivi sur le serveur, archiver, corbeille,
  supprimer depuis la corbeille, déplacer sans MOVE (COPY + EXPUNGE) ;
- envoyer : l'expéditeur suit la voix du compte, la signature et la citation
  sont ajoutées, le fil est chaîné, une copie est rangée dans « Envoyés » et le
  mail d'origine est marqué répondu ; un brouillon ne part que tel qu'il a été
  lu, et jamais avec un « [À COMPLÉTER » ;
- l'ancienne configuration (un seul compte) est reprise ;
- créer un dossier : sous la racine que dit ``NAMESPACE``, abonné, jamais deux
  fois (ADR 0248) ;
- chercher sur le serveur : chaque mot dans l'objet, l'expéditeur ou le texte,
  un littéral UTF-8 pour un mot accentué, jamais dans les indésirables ni la
  corbeille sans qu'on les nomme ; les plus récents qui manquent sont ramenés,
  sans jamais être rendus comme arrivés, sauf ce que la relève n'a pas encore
  atteint ; tout garder en local télécharge l'historique, les plus récents
  d'abord, sans rien rendre, et un dossier allé au bout est complet (ADR 0249) ;
- tenir face aux vrais serveurs (ADR 0339) : un mail qu'il refuse de rendre est
  sauté, pas la relève, redemandé plus tard puis abandonné et compté ; un
  dossier relevé qu'il n'a plus, ou qui refuse de s'ouvrir, est dit par la
  boîte et les autres relevés ; un dossier disparu part d'ici avec ses mails, un mail disparu aussi,
  même loin des derniers ; un geste sur un mail parti n'est pas un succès ; la
  date d'arrivée quand l'en-tête n'en dit pas de croyable ; les dossiers de
  copies de Gmail ni gardés ni montrés deux fois ; le dossier que le serveur
  désigne d'abord ; un SELECT refusé n'en laisse aucun d'ouvert ; ce qui suit
  un littéral, les noms en littéral, un mot de passe accentué ; sans UIDPLUS,
  jamais un EXPUNGE des mails d'un autre ; les gros mails lus seuls ;
- une boîte retirée emporte ce qui était gardé d'elle, même d'un envoi en cours ;
  ce qu'on écrit soi-même part à son nom, jamais dans sa voix, et ne porte la
  signature qu'à sa place ; un destinataire refusé est su, une copie cachée
  refusée dite une fois et gardée nulle part.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser

import pytest
from sqlalchemy import func, select

from mika.adapters.mail import ImapSmtpMail, MailAccount, MailConfig, compose, from_stored, utf7
from mika.adapters.mail import client as client_module
from mika.adapters.mail import imap as imap_module
from mika.adapters.mail.imap import Gone, ImapError, Session
from mika.adapters.mail.models import StatusRow
from mika.adapters.mail.parse import attachment_files, parse
from mika.ports.mail import AccountInfo, Draft, Found, Mail, MailQuery, reply_recipients, split_ref
from tests.fixtures.mail_servers import Box, Imap, Smtp, raw_mail, serve

NOW = datetime(2026, 9, 28, 12, tzinfo=UTC)


def go(coro):
    return asyncio.run(coro)


@pytest.fixture
def servers():
    Imap.reset({3: raw_mail(3, "Coucou", "Tu viens samedi ?"), 7: raw_mail(7, "Lettre", "", bulk=True)})
    Smtp.received = []
    imap, smtp = serve(Imap), serve(Smtp)
    yield imap.server_address[1], smtp.server_address[1]
    imap.shutdown()
    smtp.shutdown()


def account(imap_port: int, smtp_port: int, **more) -> MailAccount:
    base = dict(address="mika@exemple.fr", imap_host="127.0.0.1", imap_port=imap_port, imap_ssl=False, user="mika",
                password="secret", smtp_host="127.0.0.1", smtp_port=smtp_port, smtp_security="none", since_days=7)
    return MailAccount(**{**base, **more})


def box_for(tmp_path, *accounts: tuple[str, MailAccount]) -> ImapSmtpMail:
    return ImapSmtpMail(lambda: MailConfig(accounts=dict(accounts)), tmp_path / "mail.db", now=lambda: NOW, tz=UTC)


def test_imap_hands_each_mail_once_as_plain_text_and_never_marks_it_read(tmp_path, servers):
    box = box_for(tmp_path, ("perso", account(*servers)))
    first = go(box.fetch_new(10))
    assert [m.ref for m in first] == ["perso:<mail-3@exemple.fr>", "perso:<mail-7@exemple.fr>"]
    coucou, lettre = first
    assert coucou.address == "alice@exemple.fr" and coucou.subject == "Coucou" and "samedi" in coucou.body
    assert coucou.account == "perso" and coucou.folder == "INBOX" and not coucou.seen
    assert not coucou.bulk and lettre.bulk and coucou.date > 0
    box.ack([m.ref for m in first])
    assert go(box.fetch_new(10)) == []  # déjà rendus
    Imap.boxes["INBOX"].add(raw_mail(9, "En HTML", "", html=True))
    [html] = go(box.fetch_new(10))
    assert "Bonjour Mika" in html.body and "alert" not in html.body and "<" not in html.body and html.has_html
    assert go(box.get(coucou.ref)) == coucou and len(go(box.recent(10))) == 3
    assert box.cached_one("<mail-3@exemple.fr>") == coucou  # une ancienne référence, sans compte
    assert Imap.logins[0] == ("mika", "secret")
    assert all(not flags for flags, _ in Imap.boxes["INBOX"].mails.values())  # rien n'est marqué lu
    assert not any(c.upper().startswith(("UID STORE", "SELECT")) for c in Imap.commands)  # EXAMINE seulement


def test_two_accounts_on_the_same_uids_never_collide(tmp_path, servers):
    box = box_for(tmp_path, ("perso", account(*servers)), ("pro", account(*servers, user="pro")))
    got = go(box.fetch_new(10))
    assert sorted(m.ref for m in got) == sorted(["perso:<mail-3@exemple.fr>", "perso:<mail-7@exemple.fr>",
                                                 "pro:<mail-3@exemple.fr>", "pro:<mail-7@exemple.fr>"])
    assert len(box.cached(10)) == 4 and len(box.cached(10, account="pro")) == 2
    assert [a.key for a in box.accounts()] == ["perso", "pro"] and box.configured()


def test_a_mail_read_elsewhere_is_known_and_a_new_uidvalidity_hands_nothing_twice(tmp_path, servers):
    box = box_for(tmp_path, ("perso", account(*servers)))
    box.ack([m.ref for m in go(box.fetch_new(10))])
    Imap.boxes["INBOX"].mails[3][0].add("\\Seen")  # lu dans un autre client
    assert go(box.fetch_new(10)) == [] and box.seen_elsewhere() == ["perso:<mail-3@exemple.fr>"]
    assert box.seen_elsewhere() == []  # vidé à la lecture
    assert box.cached_one("perso:<mail-3@exemple.fr>").seen
    inbox = Imap.boxes["INBOX"]
    inbox.validity = 99  # le serveur a renuméroté
    inbox.mails = {1: [set(), inbox.mails[3][1]], 2: [set(), inbox.mails[7][1]]}
    inbox.next_uid = 3
    assert go(box.fetch_new(10)) == []  # relus, pas rendus deux fois
    assert len(box.cached(10)) == 2


def test_folders_their_roles_and_what_the_console_does_on_the_server(tmp_path, servers):
    box = box_for(tmp_path, ("perso", account(*servers)))
    box.ack([m.ref for m in go(box.fetch_new(10))])
    folders = {f.name: f for f in box.folders("perso")}
    assert {n: f.role for n, f in folders.items()} == {"INBOX": "inbox", "Envoyés": "sent", "Archives": "archive",
                                                     "Corbeille": "trash", "Indésirables": "junk"}
    assert folders["INBOX"].polled and not folders["Archives"].polled and folders["INBOX"].unseen == 2
    ref = "perso:<mail-3@exemple.fr>"
    go(box.set_flags(ref, seen=True, flagged=True))
    assert Imap.boxes["INBOX"].mails[3][0] == {"\\Seen", "\\Flagged"}
    assert box.cached_one(ref).seen and box.cached_one(ref).flagged
    assert box.seen_elsewhere() == []  # c'est elle (la console) qui l'a lu, pas « ailleurs »
    assert go(box.archive(ref)) == "Archives"
    assert 3 not in Imap.boxes["INBOX"].mails and len(Imap.boxes["Archives"].mails) == 1
    assert box.cached_one(ref).folder == "Archives"
    assert go(box.trash(ref)) == "Corbeille" and box.cached_one(ref).folder == "Corbeille"
    go(box.delete(ref))
    assert Imap.boxes["Corbeille"].mails == {} and box.cached_one(ref) is None
    with pytest.raises(ValueError, match="corbeille"):
        go(box.delete("perso:<mail-7@exemple.fr>"))
    assert go(box.sync_folder("perso", "Archives", 10)) == 0  # rien de neuf là-bas
    assert go(box.fetch_new(10)) == []  # ranger ne rend rien à nouveau


def test_moving_without_the_move_extension_copies_then_expunges(tmp_path, servers):
    Imap.caps = "IMAP4rev1"
    box = box_for(tmp_path, ("perso", account(*servers)))
    go(box.fetch_new(10))
    assert go(box.move("perso:<mail-7@exemple.fr>", "Indésirables")) == "Indésirables"
    assert 7 not in Imap.boxes["INBOX"].mails and len(Imap.boxes["Indésirables"].mails) == 1
    assert any(c.upper().startswith("UID COPY") for c in Imap.commands)
    assert any(c.upper().startswith("EXPUNGE") for c in Imap.commands)


def test_a_selection_moves_in_one_session_each_mail_at_its_own_uid(tmp_path, servers):
    # ADR 0302 : une connexion pour le lot, un SELECT par dossier de départ ; chaque mail suit son UID d'arrivée
    box = box_for(tmp_path, ("perso", account(*servers)))
    box.ack([m.ref for m in go(box.fetch_new(10))])
    coucou, lettre, lost = "perso:<mail-3@exemple.fr>", "perso:<mail-7@exemple.fr>", "perso:<inconnu@exemple.fr>"
    logins = len(Imap.logins)
    moved = go(box.move_many([coucou, lettre, lost], role="trash"))
    assert moved.done == {coucou: "Corbeille", lettre: "Corbeille"}
    assert moved.refused == {lost: "ce mail n'est plus dans le cache"}
    assert len(Imap.logins) == logins + 1
    assert sum(c.upper().startswith("SELECT") for c in Imap.commands) == 1
    trash = Imap.boxes["Corbeille"]
    assert Imap.boxes["INBOX"].mails == {} and sorted(trash.mails) == [1, 2]
    assert {box.cached_one(r).folder for r in (coucou, lettre)} == {"Corbeille"}
    assert {f.name: f.total for f in box.folders("perso")}["Corbeille"] == 2  # les comptes suivent
    go(box.delete(lettre))  # le cache le tient à sa place : c'est bien lui qui part
    assert [b"Lettre" in raw for _flags, raw in trash.mails.values()] == [False]
    assert box.cached_one(coucou).folder == "Corbeille" and box.cached_one(lettre) is None
    # déjà à la corbeille : refusé sans se connecter ; dans un dossier nommé, il y est, c'est fait
    logins = len(Imap.logins)
    assert go(box.move_many([coucou], role="trash")).refused == {coucou: "il y est déjà"}
    assert go(box.move_many([coucou], folder="Corbeille")).done == {coucou: "Corbeille"}
    assert len(Imap.logins) == logins
    # un dossier qui n'existe pas : refusé pour chacun, et ce n'est pas une panne de la boîte
    assert go(box.move_many([coucou], folder="Nulle part")).refused == {coucou: "dossier inconnu : Nulle part"}
    assert box.status("perso").error == ""


def test_folder_names_travel_in_modified_utf7():
    assert utf7.encode("Envoyés") == "Envoy&AOk-s" and utf7.decode("Envoy&AOk-s") == "Envoyés"
    assert utf7.encode("R&D") == "R&-D" and utf7.decode("R&-D") == "R&D"
    for name in ("Éléments supprimés", "日本語", "a/b & c"):
        assert utf7.decode(utf7.encode(name)) == name


def test_sending_follows_the_voice_signature_and_thread(tmp_path, servers):
    acc = account(*servers, voice="proprietaire", display_name="Adrien Dupont", signature="Adrien\n06 00 00 00 00")
    box = box_for(tmp_path, ("perso", acc))
    go(box.fetch_new(10))
    parent = "perso:<mail-3@exemple.fr>"
    message_id = go(box.send("alice@exemple.fr", "Re: Coucou", "Oui, je viens !", in_reply_to=parent, quote=True,
                             by="user_1"))
    [(sender, rcpts, data, auth)] = Smtp.received
    text = data.decode()
    assert "mika@exemple.fr" in sender and rcpts == ["<alice@exemple.fr>"] and auth == "\0mika\0secret"
    assert "From: Adrien Dupont <mika@exemple.fr>" in text  # à sa place : son nom à lui
    assert "Oui, je viens !" in text and "-- \r\nAdrien" in text and "> Tu viens samedi ?" in text
    assert "In-Reply-To: <mail-3@exemple.fr>" in text and message_id in text
    sent_copy = list(Imap.boxes["Envoyés"].mails.values())
    assert len(sent_copy) == 1 and "\\Seen" in sent_copy[0][0] and b"Oui, je viens" in sent_copy[0][1]
    assert "\\Answered" in Imap.boxes["INBOX"].mails[3][0]
    [gone] = box.sent_mails(5)
    assert gone.by == "user_1" and gone.account == "perso" and gone.in_reply_to == parent
    assert "Oui, je viens !" in gone.body and box.sent_mail(message_id) == gone


def test_smtp_sends_as_written_even_for_a_mail_not_in_the_cache(tmp_path, servers):
    box = box_for(tmp_path, ("perso", account(*servers, save_sent=False)))
    message_id = go(box.send("bob@exemple.fr", "Samedi", "Oui, je viens !", in_reply_to="<mail-3@exemple.fr>"))
    [(sender, rcpts, data, auth)] = Smtp.received
    assert "mika@exemple.fr" in sender and rcpts == ["<bob@exemple.fr>"] and "\0mika\0secret" == auth
    assert b"Oui, je viens !" in data and b"In-Reply-To: <mail-3@exemple.fr>" in data
    # écrit à la main : à l'adresse seule (aucun nom réglé pour la boîte), jamais au nom de Mika (ADR 0339)
    assert b"From: mika@exemple.fr\r\n" in data and b"Mika <" not in data
    assert message_id.encode() in data and Imap.boxes["Envoyés"].mails == {}


def test_a_draft_leaves_only_as_it_was_read(tmp_path, servers):
    box = box_for(tmp_path, ("perso", account(*servers, voice="assistante", display_name="Adrien")))
    go(box.fetch_new(10))
    draft = box.save_draft(Draft(id="", account="perso", to="alice@exemple.fr", subject="Re: Coucou",
                                 body="Adrien viendra samedi. [À COMPLÉTER : l'heure]",
                                 reply_to="perso:<mail-3@exemple.fr>"))
    assert draft.id and draft.state == "brouillon"
    shown = box.preview(draft.id)
    assert shown.sender == "\"Mika (pour Adrien)\" <mika@exemple.fr>" and "compléter" in shown.blocked
    with pytest.raises(ValueError, match="compléter"):
        go(box.send_draft(draft.id))
    read = box.save_draft(replace(draft, body="Adrien viendra samedi vers 15 h."))
    seen = box.preview(read.id)
    assert not seen.blocked and "> Tu viens samedi ?" in seen.text
    box.save_draft(replace(read, body="Adrien viendra samedi vers 16 h."))  # modifié après lecture
    with pytest.raises(ValueError, match="changé"):
        go(box.send_draft(read.id, digest=seen.digest))
    now = box.preview(read.id)
    message_id = go(box.send_draft(read.id, by="user_1", digest=now.digest))
    assert box.draft(read.id).state == "envoye" and box.draft(read.id).sent_id == message_id
    assert b"16 h" in Smtp.received[-1][2]
    with pytest.raises(ValueError, match="déjà parti"):
        go(box.send_draft(read.id))
    assert box.sent_mail(message_id).draft == read.id


def test_voices_recipients_and_what_blocks_a_draft():
    base = AccountInfo("perso", "", "mika@exemple.fr", display_name="Adrien", can_send=True)
    assert compose.sender(base) == "Mika <mika@exemple.fr>"
    assert compose.sender(_voice(base, "assistante")) == "\"Mika (pour Adrien)\" <mika@exemple.fr>"
    assert compose.sender(_voice(base, "proprietaire")) == "Adrien <mika@exemple.fr>"
    parent = Mail("<p@x>", "Alice <alice@x.fr>", "alice@x.fr", "Salut", 0, "Ça va ?", to="mika@exemple.fr, bob@x.fr",
                  cc="Carla <carla@x.fr>", reply_to="Alice Pro <alice@pro.fr>")
    assert reply_recipients(parent, ("mika@exemple.fr",)) == ("Alice Pro <alice@pro.fr>", "")
    to, cc = reply_recipients(parent, ("mika@exemple.fr",), everyone=True)
    assert to == "Alice Pro <alice@pro.fr>" and cc == "bob@x.fr, Carla <carla@x.fr>"
    nobody = Draft("d", "perso", "pas-une-adresse", "x", "y")
    assert "destinataire" in compose.blocked(nobody, base)
    assert "envoyer" in compose.blocked(Draft("d", "perso", "a@b.fr", "x", "y"), _voice(base, "elle", send=False))
    assert split_ref("perso:<a@b>") == ("perso", "<a@b>") and split_ref("<a@b>") == ("", "<a@b>")


def _voice(info: AccountInfo, voice: str, *, send: bool = True) -> AccountInfo:
    return replace(info, voice=voice, can_send=send)


def test_the_old_single_account_config_is_taken_over():
    cfg = MailConfig.model_validate(from_stored({"address": "mika@x.fr", "imap_host": "h", "user": "u",
                                                 "password": "p", "folder": "Boîte"}))
    assert list(cfg.accounts) == ["principal"] and cfg.accounts["principal"].folders == ("Boîte",)
    assert MailConfig.model_validate(from_stored({})).accounts == {}
    with pytest.raises(ValueError, match="nom de compte invalide"):
        MailConfig(accounts={"Mon compte": MailAccount()})


def test_an_unconfigured_box_reads_nothing(tmp_path):
    box = ImapSmtpMail(lambda: MailConfig(), tmp_path / "mail.db")
    assert not box.configured() and go(box.fetch_new(10)) == [] and box.accounts() == []


def test_a_failing_account_is_noted_and_does_not_stop_the_others(tmp_path, servers):
    broken = account(1, servers[1])  # personne n'écoute là
    box = box_for(tmp_path, ("casse", broken), ("perso", account(*servers)))
    got = go(box.fetch_new(10))
    assert {m.account for m in got} == {"perso"}
    assert box.status("casse").error and not box.status("perso").error and box.status("perso").last_poll
    ok, said = go(box.test("casse"))
    assert not ok and "lecture : échec" in said.lower()
    ok, said = go(box.test("perso"))
    assert ok and "5 dossier(s)" in said and "envoi : ok" in said.lower()


def test_manual_refresh_recovers_html_for_preexisting_messages_without_marking_read(tmp_path, servers):
    from dataclasses import replace

    Imap.boxes["INBOX"].add(raw_mail(9, "En HTML", "", html=True))
    box = box_for(tmp_path, ("perso", account(*servers)))
    box.ack([m.ref for m in go(box.fetch_new(10))])
    rich = next(m for m in box.cached(10) if m.has_html)
    assert "Bonjour <b>Mika</b>" in rich.html
    located = box._cache.located(rich.ref)
    box._cache.store(replace(rich, html=""), located[1])  # cache d'avant la refonte
    assert go(box.fetch_new(10)) == [] and not box.cached_one(rich.ref).html
    go(box.sync_folder("perso", "INBOX", 25))
    assert box.cached_one(rich.ref).html == rich.html and not box.cached_one(rich.ref).seen


def test_complete_read_download_forward_and_quote_preserve_text_and_files(tmp_path, servers):
    text = "Un paragraphe entier.\n" * 6000 + "FIN DU MESSAGE INTÉGRAL"
    message = EmailMessage()
    message['From'], message['To'], message['Subject'], message['Message-ID'] = 'alice@exemple.fr', 'mika@exemple.fr', 'Document long', '<long@exemple.fr>'
    message.set_content(text)
    message.add_attachment(b'%PDF-test\x00\xffFIN', maintype='application', subtype='pdf', filename='devis été.pdf')
    nested = EmailMessage()
    nested['From'], nested['Subject'] = 'bob@exemple.fr', 'Message joint'
    nested.set_content('CONTENU DU MAIL JOINT')
    message.add_attachment(nested, filename='courrier.eml')
    Imap.reset({3: message.as_bytes()})
    box = box_for(tmp_path, ('pro', account(*servers)), ('perso', account(*servers, address='autre@exemple.fr')))
    go(box.sync_folder('pro', 'INBOX', 1))
    m = box.cached_one('pro:<long@exemple.fr>')
    assert m.complete and m.body.endswith('FIN DU MESSAGE INTÉGRAL') and len(m.body) > 100_000
    assert [a.name for a in m.attachments] == ['devis été.pdf', 'courrier.eml']
    assert go(box.file(m.ref, '0')).data == b'%PDF-test\x00\xffFIN'
    assert b'CONTENU DU MAIL JOINT' in go(box.file(m.ref, '1')).data
    assert go(box.file(m.ref, 'texte')).data.decode() == text
    assert go(box.file(m.ref, 'source')).data == message.as_bytes()
    assert not Imap.boxes['INBOX'].mails[3][0]  # lire et télécharger ne marque pas lu
    # Cache antérieur : la récupération explicite remplace l'ancien extrait.
    box._cache.store(replace(m, body=m.body[:20_000], complete=False), 3)
    assert go(box.document(m.ref)).body == text
    mid = go(box.forward(m.ref, 'dest@exemple.fr', 'Tr : Document long', 'Pour information.'))
    sent = box.sent_mail(mid)
    assert sent.account == 'pro' and text in sent.body and len(sent.attachments) == 2
    delivered = BytesParser(policy=policy.default).parsebytes(Smtp.received[-1][2])
    assert 'FIN DU MESSAGE INTÉGRAL' in str(delivered.get_body(preferencelist=('plain',)).get_content())
    files = attachment_files(Smtp.received[-1][2])
    assert files[0].data == b'%PDF-test\x00\xffFIN' and b'CONTENU DU MAIL JOINT' in files[1].data
    assert go(box.file(sent.ref, '0')).data == files[0].data
    assert box.sent_mail('perso:' + mid) is None
    mid = go(box.send('alice@exemple.fr', 'Re: Document long', 'Bien reçu.', m.ref, quote=True))
    assert '> FIN DU MESSAGE INTÉGRAL' in box.sent_mail(mid).body
    box._cache.close()


def test_manual_history_recovers_old_messages_without_noticing_them_or_pruning(tmp_path, servers):
    Imap.reset({i: raw_mail(i, f'Historique {i}', 'Texte') for i in range(1, 76)})
    box = box_for(tmp_path, ('pro', account(*servers)))
    # Le dossier avait été synchronisé à partir des messages récents.
    for uid in (74, 75):
        box._cache.store(parse(Imap.boxes['INBOX'].mails[uid][1], str(uid), account='pro', folder='INBOX', complete=True), uid)
        box._cache.hand('pro', f'<mail-{uid}@exemple.fr>')
    box._cache.save_folder('pro', 'INBOX', uidvalidity=Imap.boxes['INBOX'].validity, uidnext=76)
    assert go(box.older('pro', 'INBOX')) == 50
    assert box._cache.oldest_uid('pro', 'INBOX') == 24
    assert go(box.older('pro', 'INBOX')) == 23
    assert go(box.older('pro', 'INBOX')) == 0
    assert go(box.fetch_new(50)) == []
    assert all(not flags for flags, _ in Imap.boxes['INBOX'].mails.values())
    assert not any(c.upper().startswith('UID STORE') for c in Imap.commands)
    box._cache.close()


def test_missing_attachment_refuses_forward_before_smtp_and_changed_uids_are_rejected(tmp_path, servers):
    box = box_for(tmp_path, ('pro', account(*servers)))
    m = go(box.fetch_new(1))[0]
    box._cache.store(replace(m, complete=False), 3)
    Imap.boxes['INBOX'].validity += 1
    with pytest.raises(ValueError, match='changé'):
        go(box.forward(m.ref, 'dest@exemple.fr', 'Tr : Coucou', ''))
    assert not Smtp.received
    Imap.boxes['INBOX'].validity -= 1
    del Imap.boxes['INBOX'].mails[3]
    with pytest.raises(FileNotFoundError):
        go(box.file(m.ref, '0'))
    assert not Smtp.received
    box._cache.close()


# ── la liste des dossiers, et « tous les dossiers » (ADR 0171) ──────────


def test_the_folder_list_is_reread_at_each_poll_even_when_the_inbox_was_known_first(tmp_path, servers):
    box = box_for(tmp_path, ("perso", account(*servers)))
    go(box.sync_folder("perso", "INBOX", 10))  # « Actualiser le dossier » avant toute relève : la réception seule
    assert [f.name for f in box.folders("perso")] == ["INBOX"]
    box.ack([m.ref for m in go(box.fetch_new(10))])
    assert {f.name for f in box.folders("perso")} == {"INBOX", "Envoyés", "Archives", "Corbeille", "Indésirables"}
    Imap.boxes["Projets"] = Box()  # créé dans un autre client
    del Imap.boxes["Indésirables"]  # supprimé ailleurs
    assert go(box.fetch_new(10)) == []
    assert {f.name for f in box.folders("perso")} == {"INBOX", "Envoyés", "Archives", "Corbeille", "Projets"}


def test_all_folders_are_kept_up_to_date_for_the_console_but_she_only_notices_the_polled_ones(tmp_path, servers):
    Imap.boxes["Archives"].add(raw_mail(4, "Facture", "Votre facture d'octobre"))
    Imap.boxes["Indésirables"].add(raw_mail(5, "Gagnez", "un lot"))
    box = box_for(tmp_path, ("perso", account(*servers, sync_all=True)))
    first = go(box.fetch_new(10))
    assert [m.folder for m in first] == ["INBOX", "INBOX"]  # rien des autres dossiers ne lui est rendu
    box.ack([m.ref for m in first])
    assert [m.subject for m in box.cached(10, folder="Archives")] == ["Facture"]
    assert [m.subject for m in box.cached(10, folder="Indésirables")] == ["Gagnez"]
    folders = {f.name: f for f in box.folders("perso")}
    assert folders["Archives"].last_sync and folders["Archives"].total == 1 and not folders["Archives"].polled
    Imap.boxes["Archives"].add(raw_mail(6, "Relance", "Votre facture attend"))
    assert go(box.fetch_new(10)) == []  # suivi pour la console, jamais remarqué
    assert {m.subject for m in box.cached(10, folder="Archives")} == {"Facture", "Relance"}
    assert all(not flags for b in Imap.boxes.values() for flags, _ in b.mails.values())  # rien n'est marqué lu


def test_without_all_folders_the_others_wait_for_the_console(tmp_path, servers):
    Imap.boxes["Archives"].add(raw_mail(4, "Facture", "Votre facture d'octobre"))
    box = box_for(tmp_path, ("perso", account(*servers)))
    box.ack([m.ref for m in go(box.fetch_new(10))])
    assert box.cached(10, folder="Archives") == []
    assert go(box.sync_folder("perso", "Archives", 10)) == 1


# ── créer un dossier (ADR 0248) ─────────────────────────────────────────


def test_she_creates_a_folder_under_the_servers_root_subscribed_and_only_once(tmp_path, servers):
    box = box_for(tmp_path, ("perso", account(*servers)))
    assert go(box.create_folder("perso", "Factures/EDF")) == "Factures/EDF"
    assert "Factures/EDF" in Imap.boxes and Imap.subscribed == ["Factures/EDF"]
    assert "Factures/EDF" in {f.name for f in box.folders("perso")}
    assert go(box.create_folder("perso", "Factures/EDF")) == "Factures/EDF"  # il existe : rien de plus
    assert sum(c.upper().startswith("CREATE") for c in Imap.commands) == 1
    # un nom accentué voyage en UTF-7 modifié ; on y range aussitôt
    assert go(box.create_folder("perso", "Données")) == "Données" and "Données" in Imap.boxes
    [m, _] = go(box.fetch_new(10))
    assert go(box.move(m.ref, "Données")) == "Données" and len(Imap.boxes["Données"].mails) == 1
    for bad in ("", "  ", "a//b", "x" * 201):
        with pytest.raises(ValueError):
            go(box.create_folder("perso", bad))


def test_a_server_that_roots_folders_under_inbox_gets_them_there(tmp_path, servers):
    Imap.caps += " NAMESPACE"
    Imap.namespace = ("INBOX.", ".")
    box = box_for(tmp_path, ("perso", account(*servers)))
    assert go(box.create_folder("perso", "Factures")) == "INBOX.Factures"
    assert go(box.create_folder("perso", "Factures/EDF")) == "INBOX.Factures.EDF"
    assert go(box.create_folder("perso", "INBOX.Factures")) == "INBOX.Factures"  # son nom sur le serveur suffit
    assert {"INBOX.Factures", "INBOX.Factures.EDF"} <= set(Imap.boxes)
    labels = {f.name: f.label for f in box.folders("perso")}
    assert labels["INBOX.Factures"] == "Factures"


# ── chercher sur le serveur, tout garder en local (ADR 0249) ─────────────


def _dated(uid: int, subject: str, body: str, day: int, **kw) -> bytes:
    return raw_mail(uid, subject, body, date=f"{day:02d} Mar 2025 09:00:00 +0100", **kw)


def test_a_search_on_the_server_brings_the_newest_missing_and_never_hands_them_to_her(tmp_path, servers):
    for uid, day in ((1, 3), (2, 10), (3, 20)):
        Imap.boxes["Archives"].add(_dated(100 + uid, f"Facture EDF {day} mars", "Votre facture", day), uid=uid)
    Imap.boxes["Archives"].add(_dated(104, "Autre chose", "rien à voir", 25), uid=4)
    Imap.boxes["Corbeille"].add(_dated(105, "Facture EDF jetée", "Votre facture", 28))
    Imap.boxes["Envoyés"].add(_dated(106, "Re: au café", "On se voit au café de la gare", 5))
    box = box_for(tmp_path, ("perso", account(*servers)))
    box.ack([m.ref for m in go(box.fetch_new(10))])  # la relève : la réception seule
    # arrivé après la relève : la recherche le ramène, la relève le lui rendra quand même
    Imap.boxes["INBOX"].add(_dated(107, "Facture EDF avril", "Votre facture", 30), uid=9)
    before = len(Imap.commands)
    found = go(box.search_server(MailQuery(account="perso", text="facture edf"), 3))
    assert found == Found(kept=3, left=1)
    assert {m.subject for m in box.cached(20) if "EDF" in m.subject} == \
        {"Facture EDF avril", "Facture EDF 20 mars", "Facture EDF 10 mars"}  # les plus récents
    sent = Imap.commands[before:]
    assert not any(c.upper().startswith(("SELECT", "UID STORE")) for c in sent)  # EXAMINE : rien n'est marqué lu
    assert not any('"Corbeille"' in c or "Corbeille" in c for c in sent if c.upper().startswith("EXAMINE"))
    arrived = go(box.fetch_new(10))
    assert [m.subject for m in arrived] == ["Facture EDF avril"]  # le seul arrivé
    box.ack([m.ref for m in arrived])
    # la page suivante ramène le reste ; la corbeille, seulement nommée
    assert go(box.search_server(MailQuery(account="perso", text="facture edf"), 3)) == Found(kept=1, left=0)
    assert go(box.search_server(MailQuery(account="perso", folder="Corbeille", text="facture"), 3)) == \
        Found(kept=1, left=0)
    # un mot accentué part en littéral UTF-8, sans casse ; l'expéditeur aussi se cherche
    assert go(box.search_server(MailQuery(account="perso", text="Café gare"), 5)) == Found(kept=1, left=0)
    assert any("CHARSET UTF-8" in c for c in Imap.commands)
    assert go(box.search_server(MailQuery(account="perso", sender="personne@ailleurs.fr"), 5)) == Found()
    assert go(box.fetch_new(10)) == []
    assert all(not flags for b in Imap.boxes.values() for flags, _ in b.mails.values())


def test_a_search_on_the_server_asks_for_a_recipient_a_period_and_the_flagged(tmp_path, servers):
    Imap.boxes["Archives"].add(_dated(201, "Devis", "Le devis", 3, to="Bob <bob@exemple.fr>"), uid=1)
    Imap.boxes["Archives"].add(_dated(202, "Planning", "Le planning", 10, cc="Bob <bob@exemple.fr>"), uid=2)
    Imap.boxes["Archives"].add(_dated(203, "Autre", "rien", 20, to="carole@exemple.fr"), uid=3)
    box = box_for(tmp_path, ("perso", account(*servers)))
    box.ack([m.ref for m in go(box.fetch_new(10))])
    # « À » ou copie : les deux se cherchent
    assert go(box.search_server(MailQuery(account="perso", recipient="bob"), 5)) == Found(kept=2, left=0)
    # une période et les suivis seuls se demandent au serveur, un jour plus large de chaque côté
    before = len(Imap.commands)
    go(box.search_server(MailQuery(account="perso", since=int(datetime(2025, 3, 3, tzinfo=UTC).timestamp() * 1e6),
                                   until=int(datetime(2025, 3, 11, tzinfo=UTC).timestamp() * 1e6), flagged=True), 5))
    searched = [c for c in Imap.commands[before:] if "SEARCH" in c.upper()]
    assert searched and all("SINCE 02-Mar-2025 BEFORE 12-Mar-2025 FLAGGED" in c for c in searched)


def test_keeping_everything_downloads_history_newest_first_and_never_hands_it(tmp_path, servers):
    Imap.reset({i: raw_mail(i, f"Historique {i}", "Texte") for i in range(1, 31)})
    for uid in range(1, 6):
        Imap.boxes["Archives"].add(raw_mail(200 + uid, f"Archive {uid}", "Texte"), uid=uid)
    Imap.boxes["Indésirables"].add(raw_mail(300, "Gagnez", "un lot"))
    box = box_for(tmp_path, ("pro", account(*servers, keep_all=True)))
    # la réception avait été relevée à partir des deux derniers
    for uid in (29, 30):
        box._cache.store(parse(Imap.boxes["INBOX"].mails[uid][1], str(uid), account="pro", folder="INBOX",
                               complete=True), uid)
        box._cache.hand("pro", f"<mail-{uid}@exemple.fr>")
    box._cache.save_folder("pro", "INBOX", uidvalidity=Imap.boxes["INBOX"].validity, uidnext=31)
    assert go(box.keep_history("pro", 20)) == 20
    assert box._cache.oldest_uid("pro", "INBOX") == 9  # les plus récents d'abord
    assert not {f.name: f for f in box.folders("pro")}["INBOX"].complete
    assert go(box.keep_history("pro", 20)) == 8 + 5  # la fin de la réception, puis les archives
    folders = {f.name: f for f in box.folders("pro")}
    assert folders["INBOX"].complete and folders["Archives"].complete and folders["Envoyés"].complete
    assert not folders["Indésirables"].complete and box.cached(5, folder="Indésirables") == []  # à part
    logins = len(Imap.logins)
    assert go(box.keep_history("pro", 20)) == 0 and len(Imap.logins) == logins  # tout est là : pas de connexion
    assert go(box.fetch_new(50)) == []  # rien de l'historique ne lui est rendu
    assert len(box.cached(100, folder="INBOX")) == 30
    assert not any(c.upper().startswith("UID STORE") for c in Imap.commands)
    # sans la case, rien ne se télécharge
    plain = box_for(tmp_path / "autre", ("pro", account(*servers)))
    assert go(plain.keep_history("pro", 20)) == 0


def test_keeping_everything_keeps_every_folder_up_to_date_but_junk_and_trash(tmp_path, servers):
    Imap.boxes["Archives"].add(raw_mail(4, "Facture", "Votre facture d'octobre"))
    Imap.boxes["Indésirables"].add(raw_mail(5, "Gagnez", "un lot"))
    box = box_for(tmp_path, ("perso", account(*servers, keep_all=True)))
    first = go(box.fetch_new(10))
    assert [m.folder for m in first] == ["INBOX", "INBOX"]
    assert [m.subject for m in box.cached(10, folder="Archives")] == ["Facture"]
    assert box.cached(10, folder="Indésirables") == []
    assert box.account("perso").keep_all


def test_a_forgotten_correspondent_never_comes_back_from_history_or_a_search(tmp_path, servers):
    paul = "Paul <paul@ailleurs.fr>"
    for uid in range(1, 4):
        Imap.boxes["Archives"].add(_dated(400 + uid, f"Facture Paul {uid}", "Votre facture", uid, sender=paul), uid=uid)
    Imap.boxes["Archives"].add(_dated(410, "Facture Alice", "Votre facture", 9), uid=10)
    Imap.boxes["Envoyés"].add(_dated(411, "Re: Facture", "Votre facture, Paul", 9, to=paul,
                                      sender="Mika <mika@exemple.fr>"))
    first = box_for(tmp_path, ("perso", account(*servers)))  # sans la case : la réception seule est relevée
    first.ack([m.ref for m in go(first.fetch_new(10))])
    assert go(first.forget("mail:paul@ailleurs.fr")) == 0  # rien de lui n'était encore ici
    first._cache.close()
    box = box_for(tmp_path, ("perso", account(*servers, keep_all=True)))  # puis on coche « Tout garder en local »
    # la recherche ne les relit pas et ne les compte pas ; l'historique les passe sans les garder
    assert go(box.search_server(MailQuery(account="perso", text="facture"), 10)) == Found(kept=1, left=0)
    go(box.keep_history("perso", 50))
    kept = [m.subject for m in box.cached(50)]
    assert "Facture Alice" in kept and not [s for s in kept if "Paul" in s or s == "Re: Facture"]
    assert {f.name: f for f in box.folders("perso")}["Archives"].complete  # sans tourner en rond
    assert go(box.keep_history("perso", 50)) == 0
    # ce qu'il écrit après l'oubli est une correspondance nouvelle
    Imap.boxes["INBOX"].add(raw_mail(420, "Bonjour", "Je reviens", sender=paul,
                                     date="Tue, 29 Sep 2026 10:00:00 +0200"))
    assert [m.subject for m in go(box.fetch_new(10))] == ["Bonjour"]


def test_history_fills_the_holes_a_search_left_and_is_complete_only_when_everything_is_here(tmp_path, servers):
    Imap.reset({i: raw_mail(i, f"Historique {i}", "Texte") for i in range(1, 31)})
    Imap.boxes["INBOX"].mails[5][1] = raw_mail(5, "Facture EDF 2019", "Texte")
    box = box_for(tmp_path, ("pro", account(*servers, keep_all=True)))
    for uid in (29, 30):
        box._cache.store(parse(Imap.boxes["INBOX"].mails[uid][1], str(uid), account="pro", folder="INBOX",
                               complete=True), uid)
        box._cache.hand("pro", f"<mail-{uid}@exemple.fr>")
    box._cache.save_folder("pro", "INBOX", uidvalidity=Imap.boxes["INBOX"].validity, uidnext=31)
    assert go(box.search_server(MailQuery(account="pro", text="facture edf"), 5)).kept == 1  # un mail épars, ancien
    while go(box.keep_history("pro", 10)):
        pass
    assert len(box.cached(100, folder="INBOX")) == 30  # aucun trou entre lui et les plus récents
    assert {f.name: f for f in box.folders("pro")}["INBOX"].complete
    assert go(box.fetch_new(50)) == []


def test_a_copy_read_elsewhere_never_hides_a_new_mail_from_her_triage(tmp_path, servers):
    box = box_for(tmp_path, ("perso", account(*servers, keep_all=True)))
    box.ack([m.ref for m in go(box.fetch_new(10))])  # la relève : 3 et 7, curseur à 8
    # Gmail : le même mail arrive dans la réception et dans « Tous les messages », pendant qu'elle dort
    fresh = raw_mail(9, "Arrivé cette nuit", "Bonjour")
    Imap.boxes["INBOX"].add(fresh, uid=9)
    Imap.boxes["Archives"].add(fresh, uid=1)
    go(box.keep_history("perso", 50))  # l'historique passe d'abord, et lit ses deux copies
    assert [m.subject for m in go(box.fetch_new(10))] == ["Arrivé cette nuit"]  # son tri le lira quand même


# ── tenir face aux vrais serveurs (ADR 0339) ──────────────────────────────


def bare(subject: str, *, date: str = "") -> bytes:
    """Un mail sans Message-ID (et sans date, si on n'en donne pas) : ce que des robots envoient."""
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = "Robot <robot@exemple.fr>", "mika@exemple.fr", subject
    if date:
        m["Date"] = date
    m.set_content("Bonjour")
    return bytes(m)


def test_a_mail_the_server_refuses_to_give_is_skipped_then_asked_again(tmp_path, servers):
    Imap.refuse = {("INBOX", 3)}  # Exchange : « could not be converted », pour tout le paquet
    clock = [NOW]
    box = ImapSmtpMail(lambda: MailConfig(accounts={"perso": account(*servers)}), tmp_path / "mail.db",
                       now=lambda: clock[0], tz=UTC)
    got = go(box.fetch_new(10))
    assert [m.ref for m in got] == ["perso:<mail-7@exemple.fr>"] and box.status("perso").error == ""
    box.ack([m.ref for m in got])
    assert go(box.fetch_new(10)) == []  # le curseur est passé : il ne bloque pas chaque relève
    # un refus souvent passager (Gmail : « Some messages could not be FETCHed ») : redemandé plus tard, il arrive
    Imap.refuse = set()
    clock[0] = NOW + timedelta(microseconds=client_module.REFUSED_EVERY)
    assert [m.ref for m in go(box.fetch_new(10))] == ["perso:<mail-3@exemple.fr>"]
    assert {f.name: f for f in box.folders("perso")}["INBOX"].given_up == 0


def test_a_mail_refused_to_the_live_watch_is_asked_again_on_its_kept_session(tmp_path, servers):
    Imap.refuse = {("INBOX", 3)}
    clock = [NOW]
    acc = account(*servers)
    box = ImapSmtpMail(lambda: MailConfig(accounts={"perso": acc}), tmp_path / "mail.db", now=lambda: clock[0], tz=UTC)
    with box.watch_session(acc, "") as kept:  # le direct garde sa connexion d'un passage à l'autre
        assert go(box.range_box("perso", session=kept))
        Imap.refuse = set()
        clock[0] = NOW + timedelta(microseconds=client_module.REFUSED_EVERY)
        assert go(box.range_box("perso", session=kept))
    assert {m.subject for m in go(box.fetch_new(10))} == {"Coucou", "Lettre"}


def test_a_mail_the_server_always_refuses_is_given_up_and_counted(tmp_path, servers):
    # Dovecot, sur un mail abîmé : [SERVERBUG] à chaque fois — il ne bloque ni la relève, ni le curseur
    Imap.refuse = {("INBOX", 3)}
    Imap.refusal = "[SERVERBUG] Internal error occurred. Refer to server log for more information."
    clock = [NOW]
    box = ImapSmtpMail(lambda: MailConfig(accounts={"perso": account(*servers)}), tmp_path / "mail.db",
                       now=lambda: clock[0], tz=UTC)
    got = go(box.fetch_new(10))
    assert [m.ref for m in got] == ["perso:<mail-7@exemple.fr>"] and box.status("perso").error == ""
    box.ack([m.ref for m in got])
    for tries in range(1, client_module.REFUSED_TRIES):
        clock[0] = NOW + timedelta(microseconds=client_module.REFUSED_EVERY * tries)
        assert go(box.fetch_new(10)) == []
    assert {f.name: f for f in box.folders("perso")}["INBOX"].given_up == 1  # abandonné, mais compté
    Imap.refuse = set()
    clock[0] += timedelta(days=1)
    assert go(box.fetch_new(10)) == []  # plus redemandé


def test_a_polled_folder_the_server_lost_is_said_and_the_others_are_polled(tmp_path, servers):
    Imap.boxes["Pro"] = Box()
    Imap.boxes["Pro"].add(raw_mail(11, "Projet", "Le plan"))
    Imap.boxes["Bloqué"] = Box()
    Imap.broken = {"Bloqué"}  # listé, mais refusé à l'ouverture
    box = box_for(tmp_path, ("perso", account(*servers, folders=("INBOX", "Pro", "Disparu", "Bloqué"))))
    got = go(box.fetch_new(10))
    assert {m.folder for m in got} == {"INBOX", "Pro"}
    # la panne reste celle de la boîte, et nomme ses dossiers : les écrans ne lisent qu'elle
    error = box.status("perso").error
    assert "« Disparu »" in error and "« Bloqué »" in error and "« Pro »" not in error
    assert box.status("perso").missing == ("Disparu",)
    folders = {f.name: f for f in box.folders("perso")}
    assert folders["Disparu"].error and folders["Bloqué"].error and not folders["INBOX"].error
    assert not any("Disparu" in c for c in Imap.commands if c.upper().startswith(("SELECT", "EXAMINE")))
    # le dossier rouvert, et l'autre recréé : la relève suivante efface la panne
    Imap.broken = set()
    Imap.boxes["Disparu"] = Box()
    go(box.fetch_new(10))
    assert box.status("perso").error == "" and box.status("perso").missing == ()


def test_a_folder_deleted_elsewhere_leaves_with_its_mails(tmp_path, servers):
    Imap.boxes["Projets"] = Box()
    Imap.boxes["Projets"].add(raw_mail(12, "Plan", "Le plan"))
    box = box_for(tmp_path, ("perso", account(*servers, sync_all=True)))
    box.ack([m.ref for m in go(box.fetch_new(10))])
    assert [m.subject for m in box.cached(10, folder="Projets")] == ["Plan"]
    del Imap.boxes["Projets"]  # supprimé dans un autre client
    go(box.fetch_new(10))
    assert box.cached(10, folder="Projets") == [] and "Projets" not in {f.name for f in box.folders("perso")}
    assert len(box.cached(10, folder="INBOX")) == 2


def test_a_mail_deleted_elsewhere_leaves_even_far_from_the_newest(tmp_path, servers, monkeypatch):
    monkeypatch.setattr(client_module, "FLAGS_WINDOW", 1)  # seuls les derniers se relisent à chaque relève…
    monkeypatch.setattr(client_module, "FLAGS_SLICE", 1)  # … et une tranche des autres, tour à tour
    Imap.boxes["INBOX"].add(raw_mail(9, "Neuf", "Texte"), uid=9)
    box = box_for(tmp_path, ("perso", account(*servers)))
    box.ack([m.ref for m in go(box.fetch_new(10))])
    del Imap.boxes["INBOX"].mails[3]
    for _ in range(3):
        go(box.fetch_new(10))
    assert box.cached_one("perso:<mail-3@exemple.fr>") is None
    assert {m.subject for m in box.cached(10)} == {"Lettre", "Neuf"}


def test_a_gesture_on_a_mail_gone_from_the_server_is_not_a_success(tmp_path, servers):
    box = box_for(tmp_path, ("perso", account(*servers)))
    box.ack([m.ref for m in go(box.fetch_new(10))])
    del Imap.boxes["INBOX"].mails[3], Imap.boxes["INBOX"].mails[7]  # rangés ailleurs
    with pytest.raises(Gone):
        go(box.set_flags("perso:<mail-3@exemple.fr>", seen=True))
    with pytest.raises(Gone):
        go(box.archive("perso:<mail-7@exemple.fr>"))
    assert box.cached(10) == [] and Imap.boxes["Archives"].mails == {}  # partis d'ici aussi, rien d'inventé


def test_a_mail_without_a_believable_date_takes_its_arrival(tmp_path, servers):
    inbox = Imap.boxes["INBOX"]
    inbox.add(bare("Sans date"), uid=9)
    inbox.arrived[9] = "27-Sep-2026 08:30:00 +0000"
    inbox.add(raw_mail(10, "Du futur", "Texte", date="Mon, 01 Jan 2035 10:00:00 +0000"), uid=10)
    inbox.arrived[10] = "28-Sep-2026 09:00:00 +0000"
    box = box_for(tmp_path, ("perso", account(*servers)))
    dated = {m.subject: m.date for m in go(box.fetch_new(10))}
    assert dated["Sans date"] == int(datetime(2026, 9, 27, 8, 30, tzinfo=UTC).timestamp() * 1_000_000)
    assert dated["Du futur"] == int(datetime(2026, 9, 28, 9, tzinfo=UTC).timestamp() * 1_000_000)
    assert dated["Coucou"] == int(datetime(2026, 9, 28, 8, tzinfo=UTC).timestamp() * 1_000_000)  # la sienne


def test_gmails_copy_folders_are_neither_kept_nor_shown_twice(tmp_path, servers):
    copies = {"[Gmail]/Tous les messages": "\\All", "[Gmail]/Important": "\\Important",
              "[Gmail]/Suivis": "\\Flagged"}
    for name, attrs in copies.items():
        Imap.boxes[name] = Box(attrs)
        Imap.boxes[name].add(Imap.boxes["INBOX"].mails[3][1])
    box = box_for(tmp_path, ("perso", account(*servers, sync_all=True, keep_all=True)))
    box.ack([m.ref for m in go(box.fetch_new(10))])
    while go(box.keep_history("perso", 50)):
        pass
    assert all(box.cached(10, folder=name) == [] for name in copies)
    assert go(box.sync_folder("perso", "[Gmail]/Tous les messages", 10)) == 1  # ouvert depuis la console
    page = box.messages_page(MailQuery(account="perso"), 1, 50)
    assert [m.folder for m in page.items if m.subject == "Coucou"] == ["INBOX"]  # une fois, dans la réception
    # rien ne tient ces copies à jour : la relève suivante les ôte, comme d'un dossier disparu
    go(box.fetch_new(10))
    assert box.cached(10, folder="[Gmail]/Tous les messages") == []
    assert go(box.sync_folder("perso", "[Gmail]/Tous les messages", 10)) == 1  # rouvert : relu depuis le début
    # relevé exprès, un dossier de copies se garde
    polled = box_for(tmp_path / "relevé", ("perso", account(*servers, folders=("INBOX", "[Gmail]/Suivis"))))
    polled.ack([m.ref for m in go(polled.fetch_new(10))])
    go(polled.fetch_new(10))
    assert [m.subject for m in polled.cached(10, folder="[Gmail]/Suivis")] == ["Coucou"]


def test_the_folder_the_server_designates_comes_before_a_name(tmp_path, servers):
    Imap.boxes["Archives"].attrs = ""  # un dossier qui n'est « Archives » que par son nom
    Imap.boxes["Classement"] = Box("\\Archive")  # celui que le serveur désigne
    box = box_for(tmp_path, ("perso", account(*servers)))
    box.ack([m.ref for m in go(box.fetch_new(10))])
    assert go(box.archive("perso:<mail-3@exemple.fr>")) == "Classement"


def test_a_refused_select_leaves_no_folder_open(servers):
    with Session(account(*servers)) as s:
        s.select("INBOX")
        with pytest.raises(ImapError):
            s.select("Nulle part")
        s.select("INBOX")  # le serveur n'a plus rien d'ouvert : rouvert, pas supposé
        assert [uid for uid, *_ in s.fetch([3])] == [3]
    opened = [c for c in Imap.commands if c.upper().startswith(("SELECT", "EXAMINE")) and "INBOX" in c]
    assert len(opened) == 2


def test_flags_said_after_the_literal_are_read(servers):
    Imap.after_literal = True  # Gmail : « BODY[] {n} … UID 3 FLAGS (\\Seen)) »
    Imap.boxes["INBOX"].mails[3][0].add("\\Seen")
    with Session(account(*servers)) as s:
        s.select("INBOX")
        got = {uid: flags for uid, flags, _raw, _at in s.fetch([3, 7])}
    assert got == {3: frozenset({"\\seen"}), 7: frozenset()}


def test_folder_names_in_literals_and_an_accented_password(servers):
    Imap.literal_names = True
    with Session(account(*servers, password="sécret ünïcode")) as s:
        assert {name for name, _flags in s.folders()} == {"INBOX", "Envoyés", "Archives", "Corbeille",
                                                          "Indésirables"}
    assert Imap.logins[-1] == ("mika", "sécret ünïcode")  # par AUTHENTICATE PLAIN, en UTF-8


def test_without_uidplus_a_move_never_expunges_another_clients_deleted_mails(tmp_path, servers):
    Imap.caps = "IMAP4rev1"  # ni MOVE ni UIDPLUS : EXPUNGE efface tout ce qui est marqué supprimé
    Imap.boxes["INBOX"].add(raw_mail(9, "Marqué ailleurs", "Texte"), {"\\Deleted"}, uid=9)
    box = box_for(tmp_path, ("perso", account(*servers)))
    box.ack([m.ref for m in go(box.fetch_new(10))])
    with pytest.raises(ImapError, match="marqués supprimés"):
        go(box.move("perso:<mail-3@exemple.fr>", "Archives"))
    assert sorted(Imap.boxes["INBOX"].mails) == [3, 7, 9] and Imap.boxes["Archives"].mails == {}


def test_a_mail_without_message_id_is_found_again_after_a_move_without_uidplus(tmp_path, servers):
    Imap.caps = "IMAP4rev1 MOVE"  # le serveur ne dit pas où il arrive (pas de COPYUID)
    Imap.boxes["INBOX"].add(bare("Sans identifiant", date="Mon, 28 Sep 2026 10:00:00 +0200"), uid=9)
    box = box_for(tmp_path, ("perso", account(*servers)))
    box.ack([m.ref for m in go(box.fetch_new(10))])
    ref = next(m.ref for m in box.cached(10) if m.subject == "Sans identifiant")
    assert go(box.move(ref, "Archives")) == "Archives"
    go(box.set_flags(ref, seen=True))  # retrouvé à sa place d'arrivée, pas par un Message-ID qu'il n'a pas
    [(flags, _raw)] = Imap.boxes["Archives"].mails.values()
    assert "\\Seen" in flags


def test_big_mails_are_read_alone_after_their_sizes(servers, monkeypatch):
    monkeypatch.setattr(imap_module, "BIG_MAIL", 2000)
    Imap.boxes["INBOX"].add(raw_mail(8, "Lourd", "x" * 5000), uid=8)
    with Session(account(*servers)) as s:
        s.select("INBOX")
        assert [uid for uid, *_ in s.fetch([3, 7, 8])] == [3, 7, 8]
    fetches = [c.split(" ", 3)[2:] for c in Imap.commands if c.upper().startswith("UID FETCH")]
    assert fetches == [["3,7,8", "(UID RFC822.SIZE)"], ["3,7", "(UID FLAGS INTERNALDATE BODY.PEEK[])"],
                       ["8", "(UID FLAGS INTERNALDATE BODY.PEEK[])"]]


def test_a_removed_box_takes_what_was_kept_of_it(tmp_path, servers):
    accounts = {"perso": account(*servers, save_sent=False), "pro": account(*servers)}
    box = ImapSmtpMail(lambda: MailConfig(accounts=dict(accounts)), tmp_path / "mail.db", now=lambda: NOW, tz=UTC)
    box.ack([m.ref for m in go(box.fetch_new(10))])
    sent = go(box.send("bob@exemple.fr", "Salut", "À samedi.", account="perso"))
    draft = box.save_draft(Draft(id="", account="perso", to="bob@exemple.fr", subject="Re", body="Oui."))
    del accounts["perso"]  # retirée des réglages, puis purgée
    assert go(box.drop_account("perso")) == 2
    assert go(box.fetch_new(10)) == []  # rien ne la ramène
    assert {m.account for m in box.cached(10)} == {"pro"} and len(box.cached(10)) == 2
    assert box.sent_mail(sent) is None and box.draft(draft.id) is None and box.folders("perso") == []
    assert box.status("perso").last_poll == 0 and box.status("pro").last_poll


# ── envoyer : à son nom, et ce que le serveur refuse (ADR 0339) ─────────


def test_what_you_write_yourself_leaves_under_your_name_and_her_draft_in_her_voice(tmp_path, servers):
    box = box_for(tmp_path, ("perso", account(*servers, display_name="Adrien Dupont", save_sent=False)))
    go(box.send("bob@exemple.fr", "Salut", "À samedi."))
    assert b"From: Adrien Dupont <mika@exemple.fr>" in Smtp.received[-1][2]  # sa voix (« elle ») n'y change rien
    draft = box.save_draft(Draft(id="", account="perso", to="bob@exemple.fr", subject="Salut", body="Il viendra."))
    go(box.send_draft(draft.id))
    assert b"From: Mika <mika@exemple.fr>" in Smtp.received[-1][2]  # ce qu'elle a écrit : en son nom


@pytest.mark.parametrize(("voice", "signed"), [("elle", False), ("assistante", False), ("proprietaire", True)])
def test_the_signature_belongs_to_the_voice(tmp_path, servers, voice, signed):
    """La signature fait partie de la voix : ce que tu écris toi-même ne la porte que si elle écrit à ta place ; ce
    qu'elle écrit la porte toujours."""
    box = box_for(tmp_path, ("perso", account(*servers, display_name="Adrien", voice=voice, signature="Le Labo",
                                              save_sent=False)))
    go(box.send("bob@exemple.fr", "Salut", "À samedi."))
    assert (b"Le Labo" in Smtp.received[-1][2]) is signed
    draft = box.save_draft(Draft(id="", account="perso", to="bob@exemple.fr", subject="Salut", body="Il viendra."))
    go(box.send_draft(draft.id))
    assert b"Le Labo" in Smtp.received[-1][2]


def test_a_recipient_the_server_refuses_is_kept_with_the_mail_and_the_others_get_it(tmp_path, servers, monkeypatch):
    monkeypatch.setattr(Smtp, "refuse", {"paul@exemple.fr"})
    box = box_for(tmp_path, ("perso", account(*servers, save_sent=False)))
    mid = go(box.send("bob@exemple.fr, Paul <paul@exemple.fr>", "Salut", "À samedi."))
    assert Smtp.received[-1][1] == ["<bob@exemple.fr>"]
    assert box.sent_mail(mid).refused == ("paul@exemple.fr",)
    with pytest.raises(OSError):  # tous refusés : rien n'est parti, et rien n'est gardé comme parti
        go(box.send("paul@exemple.fr", "Salut", "À samedi."))
    assert len(box.sent_mails(5)) == 1


def test_a_refused_blind_copy_is_said_once_and_kept_nowhere(tmp_path, servers, monkeypatch):
    monkeypatch.setattr(Smtp, "refuse", {"paul@exemple.fr", "cachee@exemple.fr"})
    box = box_for(tmp_path, ("perso", account(*servers, save_sent=False)))
    mid = go(box.send("bob@exemple.fr", "Salut", "À samedi.", bcc="cachee@exemple.fr, ok@exemple.fr"))
    assert Smtp.received[-1][1] == ["<bob@exemple.fr>", "<ok@exemple.fr>"]
    assert box.sent_mail(mid).refused == ()  # ni gardée avec l'envoi…
    assert box.refused_hidden(mid) == ("cachee@exemple.fr",)  # … seulement dite, une fois, à qui envoie
    assert box.refused_hidden(mid) == ()
    count = len(Smtp.received)
    # tous les destinataires visibles refusés : rien ne part, pas même aux copies cachées acceptées
    with pytest.raises(OSError):
        go(box.send("paul@exemple.fr", "Salut", "À samedi.", bcc="ok@exemple.fr"))
    assert len(Smtp.received) == count and len(box.sent_mails(5)) == 1


def test_a_mail_sent_while_its_box_is_removed_leaves_nothing_behind(tmp_path, servers, monkeypatch):
    accounts = {"perso": account(*servers, save_sent=False)}
    box = ImapSmtpMail(lambda: MailConfig(accounts=dict(accounts)), tmp_path / "mail.db", now=lambda: NOW, tz=UTC)
    sending = box._smtp_sync

    def removed_meanwhile(*args):
        got = sending(*args)
        accounts.clear()  # retirée pendant que le serveur d'envoi répondait…
        box._cache.drop_account("perso")  # … et purgée
        return got

    monkeypatch.setattr(box, "_smtp_sync", removed_meanwhile)
    go(box.send("bob@exemple.fr", "Salut", "À samedi.", account="perso"))
    assert box.sent_mails(5) == [] and box._cache.status("perso").error == ""
    with box._cache._use(write=False) as s:
        assert s.scalar(select(func.count()).select_from(StatusRow)) == 0
