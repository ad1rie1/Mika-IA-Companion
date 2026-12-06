"""Les garde-fous du courrier réel, contre de faux serveurs IMAP et SMTP.

- **un mail de 5 Mo ne fige rien** : son HTML se lit en une passe (mesuré), et
  un mail que la lecture ne comprend pas ne revient pas à chaque relevé (le
  curseur avance mail après mail) ;
- **un mail se désigne par une référence que l'expéditeur ne choisit pas** :
  un second mail qui reprend le Message-ID d'un autre ne prend jamais sa
  place ; les deux sont signalés, et elle remarque les deux ;
- « Actualiser le dossier » ne lui cache plus les nouveaux mails ;
- « Tout marquer comme lu » : par lot, une session et pas une par mail ;
- « Répondre » à « "Dupré, Élodie" <…> » écrit à une seule personne ;
- un « [À COMPLÉTER » ne part sous aucune graphie ;
- IMAP sans SSL tente STARTTLS avant d'envoyer le mot de passe ; sans aucun
  chiffrement, aucun identifiant ne part vers une autre machine (IMAP ni SMTP) ;
- la réception d'Outlook (« Inbox ») est l'« INBOX » des réglages ;
- une recherche a le temps qu'il lui faut ;
- un mail tel qu'on en reçoit vraiment (ADR 0339) : un texte dans un jeu de
  caractères faux, inconnu ou tu ; un en-tête qui fait échouer sa lecture ; du
  texte caché dans le HTML ; quarante destinataires aux noms longs.
"""

from __future__ import annotations

import asyncio
import time
import unicodedata
from dataclasses import replace
from datetime import UTC, datetime
from email.message import EmailMessage

import pytest

from mika.adapters.mail import ImapSmtpMail, MailAccount, MailConfig, compose
from mika.adapters.mail import client as mail_client
from mika.adapters.mail.cache import MailCache
from mika.adapters.mail.imap import ImapError
from mika.adapters.mail.parse import parse, strip_html
from mika.ports.mail import AccountInfo, Draft, Mail, Sent, addresses, reply_recipients, whole
from mika.ports.preprocess import html_text
from tests.fixtures.mail_servers import Imap, Smtp, raw_mail, serve

NOW = datetime(2026, 9, 28, 12, tzinfo=UTC)


def go(coro):
    return asyncio.run(coro)


@pytest.fixture
def servers():
    Imap.reset({3: raw_mail(3, "Coucou", "Tu viens samedi ?")})
    Smtp.received = []
    imap, smtp = serve(Imap), serve(Smtp)
    yield imap.server_address[1], smtp.server_address[1]
    imap.shutdown()
    smtp.shutdown()


def account(imap_port: int, smtp_port: int, **more) -> MailAccount:
    base = dict(address="mika@exemple.fr", imap_host="127.0.0.1", imap_port=imap_port, imap_ssl=False, user="mika",
                password="secret", smtp_host="127.0.0.1", smtp_port=smtp_port, smtp_security="none", since_days=7)
    return MailAccount(**{**base, **more})


def box_for(tmp_path, acc: MailAccount) -> ImapSmtpMail:
    return ImapSmtpMail(lambda: MailConfig(accounts={"perso": acc}), tmp_path / "mail.db", now=lambda: NOW, tz=UTC)


def html_mail(html: str, *, message_id: str = "<lourd@exemple.fr>") -> bytes:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Message-ID"] = "Alice <alice@exemple.fr>", "mika@exemple.fr", "Lourd", message_id
    m.set_content(html, subtype="html")
    return bytes(m)


# ── Un mail hostile ne fige rien ──────────────────────────────────────────


def test_a_five_megabyte_hostile_html_mail_is_read_in_well_under_a_second():
    # des balises <script> jamais fermées : le nettoyage par expressions régulières y mettait des heures
    raw = html_mail("<p>Bonjour</p>" + "<script>" * 650_000)
    assert len(raw) > 5_000_000
    started = time.perf_counter()
    mail = parse(raw, "1", account="perso", folder="INBOX", complete=True)
    took = time.perf_counter() - started
    assert took < 2.0, f"{took:.1f} s"
    assert mail.body.startswith("Bonjour") and "<script" not in mail.body


def test_an_unreadable_mail_does_not_come_back_at_every_poll(tmp_path, servers, monkeypatch):
    Imap.boxes["INBOX"].add(raw_mail(4, "Piégé", "x"), uid=4)
    Imap.boxes["INBOX"].add(raw_mail(5, "Normal", "Rien de spécial."), uid=5)
    real = mail_client.parse_parts

    def poisoned(raw, uid="", **kw):
        if b"Pi=C3=A9g=C3=A9" in raw or "Piégé".encode() in raw:
            raise RecursionError("un mail construit pour casser la lecture")
        return real(raw, uid, **kw)

    monkeypatch.setattr(mail_client, "parse_parts", poisoned)
    box = box_for(tmp_path, account(*servers))
    first = go(box.fetch_new(10))
    assert [m.subject for m in first] == ["Coucou", "(un mail illisible)", "Normal"]  # rangé, dit, et le reste passe
    box.ack([m.ref for m in first])
    fetched = sum(1 for c in Imap.commands if "FETCH" in c and "BODY.PEEK" in c)
    assert go(box.fetch_new(10)) == []
    assert sum(1 for c in Imap.commands if "FETCH" in c and "BODY.PEEK" in c) == fetched  # rien n'est relu


# ── Une référence que l'expéditeur ne choisit pas (CON-3) ─────────────────


def raw_with_id(uid: int, subject: str, body: str, date: str, sender: str) -> bytes:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Date"] = sender, "mika@exemple.fr", subject, date
    m["Message-ID"] = "<CAF-facture-42@banque.example>"
    m.set_content(body)
    return bytes(m)


def test_a_mail_reusing_another_ones_message_id_never_takes_its_place(tmp_path, servers):
    legit = raw_with_id(3, "Votre facture", "IBAN officiel FR76 1111", "Mon, 28 Sep 2026 10:00:00 +0200",
                        "Banque <noreply@banque.example>")
    spoof = raw_with_id(4, "Votre facture (corrigée)", "Nouvel IBAN FR76 9999, payez ici",
                        "Fri, 01 Jan 2100 10:00:00 +0100", "Banque <support@banque-secu.example>")
    Imap.reset({3: legit})
    box = box_for(tmp_path, account(*servers))
    [first] = go(box.fetch_new(10))
    assert box.waiting() == {first.ref}  # rendu, pas encore accusé : son tri ne l'a pas lu (ADR 0240)
    box.ack([first.ref])
    assert box.waiting() == frozenset()
    Imap.boxes["INBOX"].add(spoof, uid=4)
    [second] = go(box.fetch_new(10))  # le faux est remarqué (il n'est pas avalé par le vrai)…
    assert box.waiting() == {second.ref}
    assert first.ref == "perso:<CAF-facture-42@banque.example>"  # la forme historique : les journaux restent valables
    assert second.ref != first.ref and second.twin
    # … mais la référence du vrai désigne toujours le vrai, malgré une date dans le futur
    shown = go(box.get(first.ref))
    assert "FR76 1111" in shown.body and shown.twin  # et le vrai est signalé : un autre porte son identifiant
    assert "FR76 9999" in go(box.get(second.ref)).body
    assert box._cache.located(first.ref)[1] == 3  # ranger, répondre, supprimer agissent sur le bon
    assert box.cached_one("<CAF-facture-42@banque.example>").body.endswith("1111")  # une ancienne référence aussi


def test_the_same_mail_in_two_folders_keeps_one_reference_and_a_copy_of_her_sent_mail_is_not_a_twin(tmp_path):
    cache = MailCache(tmp_path / "mail.db")
    cache.save_folder("perso", "Envoyés", role="sent")
    m = parse(raw_mail(3, "Coucou", "Tu viens ?"), "3", account="perso", folder="INBOX", complete=True)
    a = cache.store(m, 3)
    b = cache.store(replace(m, folder="Archives"), 9)  # une copie (IMAP COPY) : le même mail
    assert a.ref == b.ref == "perso:<mail-3@exemple.fr>" and not a.twin and not b.twin
    # un envoi d'elle, rangé dans « Envoyés » : le même mail, pas un imitateur…
    cache.remember_sent(Sent("<s1@exemple.fr>", "bob@x.fr", "Salut", "Coucou Bob", 1, account="perso"))
    own = Mail("<s1@exemple.fr>", "Mika <mika@exemple.fr>", "mika@exemple.fr", "Salut", 1, "Coucou Bob",
               account="perso", folder="Envoyés")
    assert cache.store(own, 1).ref == "perso:<s1@exemple.fr>"
    # … mais le même identifiant, arrivé dans la boîte de réception avec un autre texte : un imitateur
    fake = replace(own, folder="INBOX", sender="Mika <mika@exemple.fr.evil>", body="Paie ici")
    stored = cache.store(fake, 77)
    assert stored.ref != "perso:<s1@exemple.fr>" and stored.twin
    cache.close()


# ── « Actualiser le dossier » ne cache rien (CON-10) ──────────────────────


def test_refreshing_a_polled_folder_from_the_console_does_not_hide_new_mail_from_her(tmp_path, servers):
    box = box_for(tmp_path, account(*servers))
    first = go(box.fetch_new(10))
    assert [m.subject for m in first] == ["Coucou"]
    box.ack([m.ref for m in first])
    Imap.boxes["INBOX"].add(raw_mail(9, "URGENT : rappelle-moi", "Appelle avant 18h ?"))
    assert go(box.sync_folder("perso", "INBOX", 50)) == 1  # l'opérateur le voit tout de suite…
    assert [m.subject for m in go(box.fetch_new(10))] == ["URGENT : rappelle-moi"]  # … et elle le remarque


# ── « Tout marquer comme lu » : par lot (CON-20) ──────────────────────────


def test_marking_twenty_mails_read_opens_one_session_not_twenty(tmp_path, servers):
    Imap.reset({i: raw_mail(i, f"m{i}", "x") for i in range(1, 21)})
    box = box_for(tmp_path, account(*servers))
    mails = go(box.fetch_new(20))
    before = len(Imap.logins)
    assert go(box.mark_seen([m.ref for m in mails] + ["perso:<inconnu@x>"])) == 1  # l'inconnu se compte
    assert len(Imap.logins) - before == 1
    assert all("\\Seen" in flags for flags, _ in Imap.boxes["INBOX"].mails.values())
    assert all(m.seen for m in box.cached(30))


# ── Répondre à « "Dupré, Élodie" » (CON-20) ───────────────────────────────


def test_a_reply_leaves_from_the_box_of_its_mail_and_never_from_a_guessed_one(tmp_path):
    solo = box_for(tmp_path, account(1, 2))
    assert solo._sender_key("", "perso:<x@exemple.fr>") == "perso"  # sa référence dit sa boîte
    assert solo._sender_key("", "<ancien@exemple.fr>") == "perso"  # une ancienne référence : la seule qui envoie
    with pytest.raises(ValueError):
        solo._sender_key("", "pro:<x@exemple.fr>")  # une boîte retirée : jamais une autre à sa place
    solo._cache.store(Mail("<garde@exemple.fr>", "Bob <bob@x.fr>", "bob@x.fr", "Vieux", 1, "Texte.",
                           account="retiree", folder="INBOX"), 5)
    with pytest.raises(ValueError):
        solo._sender_key("", "<garde@exemple.fr>")  # gardé, mais de la boîte retirée : pas la seule qui reste
    two = ImapSmtpMail(lambda: MailConfig(accounts={"perso": account(1, 2), "pro": account(3, 4)}),
                       tmp_path / "deux.db", now=lambda: NOW, tz=UTC)
    assert two._sender_key("", "pro:<x@exemple.fr>") == "pro"
    with pytest.raises(ValueError):
        two._sender_key("", "<ancien@exemple.fr>")  # deux boîtes et un mail oublié : on ne devine pas


def test_replying_to_a_name_with_a_comma_writes_to_one_person(tmp_path, servers):
    raw = (b"From: =?utf-8?q?Dupr=C3=A9=2C_=C3=89lodie?= <elodie@exemple.fr>\r\nTo: mika@exemple.fr\r\n"
           b"Subject: test\r\nMessage-ID: <a@b>\r\n\r\nbonjour\r\n")
    m = parse(raw, "1", account="perso", folder="INBOX", complete=True)
    to, _ = reply_recipients(m, ("mika@exemple.fr",))
    assert to == '"Dupré, Élodie" <elodie@exemple.fr>'  # lisible, et relisible tel quel
    assert addresses(to) == [("Dupré, Élodie", "elodie@exemple.fr")]
    box = box_for(tmp_path, account(*servers))
    go(box.send(to, "Re: test", "Merci !"))
    [(_, rcpt, _, _)] = Smtp.received
    assert [r.strip("<>") for r in rcpt] == ["elodie@exemple.fr"]  # pas « Dupré » en destinataire de plus


# ── « [À COMPLÉTER » sous toutes ses graphies (CON-9, EDG-27) ─────────────


ACC = AccountInfo(key="pro", label="Pro", address="moi@ex.fr", display_name="Adrien", voice="proprietaire",
                  ready=True, can_send=True)


@pytest.mark.parametrize("body", [
    "Rendez-vous le [À COMPLÉTER : date].", "Rendez-vous le [à compléter : date].",
    "Rendez-vous le [A COMPLETER : date].", "Rendez-vous le [ À COMPLÉTER : date ].",
    unicodedata.normalize("NFD", "Rendez-vous le [À COMPLÉTER : date]."), "Rendez-vous le [À  COMPLÉTER]",
    "Rendez-vous le [COMPLÉTER : date].", "Rendez-vous le [à remplir : date].", "Rendez-vous le ［à compléter］",
])
def test_a_placeholder_never_leaves_whatever_its_spelling(body):
    assert compose.blocked(Draft("b1", "pro", "x@y.fr", "Re: rdv", body), ACC)
    assert compose.blocked(Draft("b1", "pro", "x@y.fr", f"Re: {body}", "Oui."), ACC)  # l'objet aussi


def test_a_placeholder_hidden_in_the_quote_or_signature_is_caught_but_a_real_mail_leaves():
    parent = Mail("<p@x>", "Bob <bob@x.fr>", "bob@x.fr", "rdv", 0, "Je viendrai le [à compléter]")
    draft = Draft("b1", "pro", "bob@x.fr", "Re: rdv", "Avec plaisir, à jeudi.", reply_to="perso:<p@x>")
    assert compose.preview(draft, ACC, parent).blocked  # la citation partirait avec
    assert not compose.preview(Draft("b1", "pro", "bob@x.fr", "Re: rdv", "Avec plaisir, à jeudi.", quote=False),
                               ACC, parent).blocked  # sans citation : il part
    assert not compose.blocked(Draft("b1", "pro", "bob@x.fr", "Re: rdv", "Le devis est [à confirmer] par Bob."),
                               ACC)  # un crochet ordinaire n'est pas un trou


# ── STARTTLS (EDG-30) ──────────────────────────────────────────────────────


def test_imap_without_ssl_upgrades_with_starttls_before_sending_the_password(monkeypatch):
    from mika.adapters.mail import imap as imap_mod

    calls = []

    class Fake:
        def __init__(self, host, port, timeout=None):
            self.capabilities = ("IMAP4REV1", "STARTTLS", "LOGINDISABLED")

        def starttls(self, ssl_context=None):
            calls.append("starttls")
            self.capabilities = ("IMAP4REV1",)
            return "OK", [b"go"]

        def login(self, user, password):
            calls.append("login")
            return "OK", [b"ok"]

        def logout(self):
            return "BYE", []

    monkeypatch.setattr(imap_mod.imaplib, "IMAP4", Fake)
    with imap_mod.Session(MailAccount(imap_host="h", imap_ssl=False, user="u", password="p")):
        pass
    assert calls == ["starttls", "login"]


def test_outlooks_inbox_is_the_inbox_of_the_settings(monkeypatch):
    """Outlook liste sa réception « Inbox » : c'est l'« INBOX » des réglages, et la liste relue à chaque relève
    n'efface pas son curseur."""
    from mika.adapters.mail import imap as imap_mod

    class Fake:
        capabilities = ("IMAP4REV1",)

        def __init__(self, host, port, timeout=None):
            pass

        def login(self, user, password):
            return "OK", [b"ok"]

        def list(self):
            return "OK", [b'(\\Marked \\HasNoChildren) "/" Inbox', b'(\\HasNoChildren \\Sent) "/" "Sent"']

        def logout(self):
            return "BYE", []

    monkeypatch.setattr(imap_mod.imaplib, "IMAP4", Fake)
    with imap_mod.Session(MailAccount(imap_host="127.0.0.1", imap_ssl=False, user="u", password="p")) as s:
        assert s.folders() == [("INBOX", frozenset({"\\marked", "\\hasnochildren"})),
                               ("Sent", frozenset({"\\hasnochildren", "\\sent"}))]


# ── rien en clair vers une autre machine (ADR 0339) ─────────────────────────


def test_without_any_encryption_no_password_leaves_for_another_machine(monkeypatch):
    from mika.adapters.mail import imap as imap_mod

    calls = []

    class Fake:
        capabilities = ("IMAP4REV1",)  # ni SSL, ni STARTTLS

        def __init__(self, host, port, timeout=None):
            pass

        def login(self, user, password):
            calls.append("login")
            return "OK", [b"ok"]

        def logout(self):
            return "BYE", []

    monkeypatch.setattr(imap_mod.imaplib, "IMAP4", Fake)
    with pytest.raises(ImapError, match="aucun chiffrement"):
        imap_mod.Session(MailAccount(imap_host="imap.exemple.fr", imap_ssl=False, user="u", password="p"))
    assert calls == []
    with imap_mod.Session(MailAccount(imap_host="127.0.0.1", imap_ssl=False, user="u", password="p")):
        pass  # un relais sur cette machine (DavMail) : permis
    assert calls == ["login"]


def test_smtp_without_security_refuses_to_send_credentials_to_another_machine(monkeypatch):
    sent = []

    class Fake:
        def __init__(self, host, port, timeout=None):
            pass

        def ehlo_or_helo_if_needed(self):
            pass

        def has_extn(self, name):
            return False  # pas de STARTTLS

        def login(self, user, password):
            sent.append(password)

        def close(self):
            pass

    monkeypatch.setattr(mail_client.smtplib, "SMTP", Fake)
    acc = MailAccount(address="m@exemple.fr", imap_host="imap.exemple.fr", user="u", password="p",
                      smtp_host="smtp.exemple.fr", smtp_security="none")
    with pytest.raises(mail_client.smtplib.SMTPNotSupportedError, match="aucun chiffrement"):
        mail_client._smtp_open(acc, "", 5)
    assert sent == []


@pytest.mark.parametrize(("password", "upgraded"), [("p", True), ("", False)])
def test_smtp_without_security_encrypts_only_when_credentials_leave(monkeypatch, password, upgraded):
    """Des identifiants vers une autre machine : STARTTLS d'abord. Un relais sans identifiants reste en clair, comme
    il est réglé (un certificat qu'il ne saurait pas montrer ne l'arrête pas)."""
    calls = []

    class Fake:
        def __init__(self, host, port, timeout=None):
            pass

        def ehlo_or_helo_if_needed(self):
            pass

        def has_extn(self, name):
            return name == "starttls"

        def starttls(self, context=None):
            calls.append("starttls")

        def ehlo(self):
            pass

    monkeypatch.setattr(mail_client.smtplib, "SMTP", Fake)
    acc = MailAccount(address="m@exemple.fr", imap_host="imap.exemple.fr", user="u", password=password,
                      smtp_host="relais.exemple.fr", smtp_security="none")
    mail_client._smtp_open(acc, "", 5)
    assert calls == (["starttls"] if upgraded else [])


# ── une recherche a le temps qu'il lui faut (ADR 0339) ───────────────────


def test_a_search_on_the_server_gets_a_longer_timeout_then_gives_it_back(monkeypatch):
    from mika.adapters.mail import imap as imap_mod

    timeouts = []

    class Sock:
        def settimeout(self, seconds):
            timeouts.append(seconds)

    class Fake:
        capabilities = ("IMAP4REV1",)

        def __init__(self, host, port, timeout=None):
            self.sock = Sock()

        def login(self, user, password):
            return "OK", [b"ok"]

        def uid(self, *args):
            return "OK", [b"1 2"]

        def logout(self):
            return "BYE", []

    monkeypatch.setattr(imap_mod.imaplib, "IMAP4", Fake)
    with imap_mod.Session(MailAccount(imap_host="127.0.0.1", imap_ssl=False, user="u", password="p"), timeout=30) as s:
        assert s.search("TEXT facture") == [1, 2]
    assert timeouts == [imap_mod.SEARCH_TIMEOUT, 30]


# ── un mail tel qu'on en reçoit vraiment (ADR 0339) ───────────────────────


def raw_text(body: bytes, content_type: str, *, more: bytes = b"") -> bytes:
    return (b"From: Alice <alice@exemple.fr>\r\nTo: mika@exemple.fr\r\nSubject: Note\r\nMessage-ID: <n@exemple.fr>\r\n"
            b"Date: Mon, 28 Sep 2026 10:00:00 +0200\r\n" + more + b"MIME-Version: 1.0\r\nContent-Type: "
            + content_type.encode() + b"\r\nContent-Transfer-Encoding: 8bit\r\n\r\n" + body)


@pytest.mark.parametrize(("body", "content_type"), [
    ("Déjà réglé, œuvre".encode("cp1252"), "text/plain; charset=unknown-8bit"),  # « inconnu » : du Windows
    ("Déjà réglé, œuvre".encode("cp1252"), "text/plain; charset=iso-8859-1"),  # annoncé latin-1, écrit en Windows
    ("Déjà réglé, œuvre".encode(), "text/plain"),  # rien d'annoncé : de l'UTF-8
    ("Déjà réglé, oeuvre".encode("latin-1"), "text/plain"),  # rien d'annoncé, pas de l'UTF-8
    ("Déjà réglé, œuvre".encode("mac_roman"), "text/plain; charset=x-mac-roman"),
    ('<meta charset="windows-1252"><p>Déjà réglé, œuvre</p>'.encode("cp1252"), "text/html"),
    ("Déjà réglé, œuvre".encode(), "text/plain; charset=us-ascii"),  # « ASCII » annoncé, de l'UTF-8 écrit
    ("Déjà réglé, œuvre".encode("cp1252"), "text/plain; charset=us-ascii"),  # … ou du Windows
])
def test_a_text_in_a_wrong_unknown_or_unsaid_charset_still_reads(body, content_type):
    mail = parse(raw_text(body, content_type), account="perso", complete=True)
    assert "Déjà réglé" in mail.body and "\ufffd" not in mail.body


def test_a_header_that_breaks_its_reader_leaves_the_rest_of_the_mail(monkeypatch):
    import email.headerregistry as registry

    real = registry.HeaderRegistry.__call__

    def broken(self, name, value):
        if name.lower() == "cc":
            raise AttributeError("en-tête illisible")
        return real(self, name, value)

    monkeypatch.setattr(registry.HeaderRegistry, "__call__", broken)
    mail = parse(raw_text(b"Bonjour", "text/plain; charset=utf-8", more=b"Cc: Bob <bob@exemple.fr>\r\n"),
                 account="perso", complete=True)
    assert mail.subject == "Note" and mail.body == "Bonjour" and "bob@exemple.fr" in mail.cc


def test_text_hidden_in_the_html_is_not_read():
    html = ('<div style="display:none;max-height:0">Aperçu caché</div><p>Bonjour</p>'
            '<div style="max-height:0;overflow:hidden">débordement</div><div hidden>attribut</div>'
            '<td style="mso-hide:all">Outlook</td><div aria-hidden="true">lecteur</div>'
            '<p style="border-width:0">visible</p>')
    text = strip_html(html)
    assert "Bonjour" in text and "visible" in text
    assert not any(w in text for w in ("caché", "débordement", "attribut", "Outlook", "lecteur"))


def test_a_mjml_mail_wrapped_in_a_null_font_size_keeps_its_text():
    """MJML (Mailjet) enveloppe tout le texte visible dans ``font-size:0px`` : ce n'est pas un signe de texte caché.
    La même lecture sert aux flux, aux documents et à l'agenda (``ports.preprocess.html_text``)."""
    mjml = ('<div style="margin:0px auto;max-width:600px;"><table><tbody><tr>'
            '<td style="direction:ltr;font-size:0px;padding:20px 0;text-align:center;">'
            '<div class="mj-column-per-100" style="font-size:0px;text-align:left;display:inline-block;width:100%;">'
            '<table><tr><td style="font-size:0px;padding:10px 25px;word-break:break-word;">'
            '<div style="font-family:Ubuntu, Helvetica, Arial;font-size:13px;line-height:1;">Votre commande est partie'
            '</div></td></tr></table></div></td></tr></tbody></table></div>')
    assert html_text(mjml) == "Votre commande est partie"
    assert "Votre commande est partie" in strip_html(mjml)


@pytest.mark.parametrize("html", [
    '<p style="display:none">caché<p>visible',  # un <p> ferme le <p> caché
    '<table><tr><td hidden>caché<td>visible</tr></table>',  # une cellule ferme la cellule cachée
    '<ul><li hidden>caché<li>visible</ul>',
    '<ul><li hidden>caché</ul><p>visible',  # la fin de la liste ferme l'élément caché jamais fermé
])
def test_a_visible_sibling_of_an_implicitly_closed_hidden_element_is_read(html):
    assert html_text(html) == "visible"


def test_what_a_hidden_cell_contains_stays_hidden():
    assert html_text('<table><tr><td style="display:none">caché<p>encore caché</td><td>visible</td></tr></table>'
                     ) == "visible"


def test_forty_recipients_with_long_names_are_all_kept_whole():
    m = EmailMessage()
    m["From"], m["Subject"], m["Message-ID"] = "alice@exemple.fr", "Réunion", "<r@exemple.fr>"
    m["To"] = ", ".join(f'"Dupré, Élodie, service {i} des longs noms" <e{i}@exemple.fr>' for i in range(40))
    m.set_content("Bonjour à tous")
    mail = parse(bytes(m), account="perso", complete=True)
    assert [a for _, a in addresses(mail.to)] == [f"e{i}@exemple.fr" for i in range(40)]


def test_a_bounded_recipients_field_always_names_its_first_address():
    long_name = "Élodie " + "de la très longue maison " * 12
    assert whole(f'"{long_name}" <elodie@exemple.fr>', 100) == "elodie@exemple.fr"  # sans son nom, jamais « (+1) »
    many = ", ".join(f"personne{i}@exemple.fr" for i in range(20))
    assert whole(f'"{long_name}" <elodie@exemple.fr>, {many}', 100) == "elodie@exemple.fr (+20)"
    assert whole("pas une adresse " * 20, 50).endswith("…") and len(whole("pas une adresse " * 20, 50)) == 50
