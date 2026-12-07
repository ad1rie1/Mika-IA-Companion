"""Le monde extérieur simulé : une boîte aux lettres, des flux.

Ils appartiennent au monde, pas au noyau : ils survivent à ses redémarrages,
et le monde y dépose ce qui arrive (un mail, un article) à l'instant voulu.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from email.message import EmailMessage

from mika.adapters.mail import compose
from mika.ports.feeds import Entry
from mika.ports.mail import (
    ASIDE,
    AccountInfo,
    AccountStatus,
    Attachment,
    Contact,
    Correspondent,
    CorrespondentsSince,
    Draft,
    File,
    Folder,
    Found,
    Mail,
    MailHit,
    MailQuery,
    Moved,
    Preview,
    Sent,
    addresses,
    forwarded_text,
    reference_key,
    split_ref,
)
from mika.ports.paging import Page, fold_text, has_words, words_of
from mika.ports.signin import SignIn

#: la boîte simulée par défaut : un compte sans clé (les références restent les Message-ID)
DEFAULT_ACCOUNT = AccountInfo(key="", label="Sa boîte", address="mika@exemple.fr", ready=True, can_send=True)
FOLDERS = (("INBOX", "inbox"), ("Brouillons", "drafts"), ("Envoyés", "sent"), ("Archives", "archive"),
           ("Indésirables", "junk"), ("Corbeille", "trash"))


def _addressed(m: Mail, recipient: str) -> bool:
    """Chaque mot de ``recipient`` dans un même destinataire du mail (« À » ou copie), comme le cache le cherche."""
    return not words_of(recipient) or any(has_words(f"{name} {address}", recipient)
                                          for name, address in addresses(f"{m.to},{m.cc}"))


def _within(m: Mail, query: MailQuery) -> bool:
    """Le mail tombe dans la période demandée."""
    return (not query.since or m.date >= query.since) and (not query.until or m.date < query.until)


@dataclass(slots=True)
class FakeMail:
    """Une boîte aux lettres simulée, qui suit le port du courrier : des comptes,
    des dossiers, des drapeaux, des brouillons ; ce qui part est mis en forme
    comme par l'adaptateur réel (``compose``)."""

    inbox: list[Mail] = field(default_factory=list)
    handed: set[str] = field(default_factory=set)
    #: rendus par un relevé, pas encore accusés (son tri ne les a pas encore lus)
    offered: set[str] = field(default_factory=set)
    sent: list[tuple[str, str, str, str]] = field(default_factory=list)
    #: ce qui est parti, avec qui l'a écrit (la console, « Envoyés »)
    outgoing: list[Sent] = field(default_factory=list)
    #: l'horloge du monde (l'instant d'un envoi)
    now: Callable[[], int] = lambda: 0
    enabled: bool = True
    polls: int = 0
    #: les comptes (par défaut : un seul, sans clé)
    boxes: list[AccountInfo] = field(default_factory=lambda: [DEFAULT_ACCOUNT])
    kept_drafts: dict[str, Draft] = field(default_factory=dict)
    read_elsewhere: list[str] = field(default_factory=list)
    #: les actions faites sur le serveur (``("seen", réf)``, ``("move", réf, dossier)``…)
    actions: list[tuple[str, ...]] = field(default_factory=list)
    files: dict[tuple[str, str], File] = field(default_factory=dict)
    outgoing_files: dict[str, tuple[File, ...]] = field(default_factory=dict)
    #: ses copies cachées, par mail parti (ce qu'il a mis dans l'enveloppe, et que personne d'autre ne voit)
    outgoing_bcc: dict[str, str] = field(default_factory=dict)
    #: les images intégrées d'un mail, par sa référence : (Content-ID, type, octets)
    inline: dict[str, tuple[tuple[str, str, bytes], ...]] = field(default_factory=dict)
    #: les expéditeurs dont les images distantes s'affichent (ADR 0175)
    images_from: set[str] = field(default_factory=set)
    #: ce que le serveur a et que la boîte n'a pas encore ramené ici (son historique, ce qui vient d'arriver) : une
    #: relecture, une recherche ou l'historique le ramènent dans ``inbox`` (ADR 0247, 0249)
    remote: list[Mail] = field(default_factory=list)
    #: les dossiers qu'elle a créés, par boîte (ADR 0248)
    made: dict[str, list[str]] = field(default_factory=dict)
    #: les dossiers dont tout l'historique est ici
    complete: set[tuple[str, str]] = field(default_factory=set)
    #: les adresses que son serveur d'envoi refuse : le mail part pour les autres, et le dit (ADR 0339)
    refusing: set[str] = field(default_factory=set)
    #: les copies cachées refusées d'un envoi, jusqu'à ce que qui l'envoie les lise (``refused_hidden``)
    hidden_refused: dict[str, tuple[str, ...]] = field(default_factory=dict)

    # ── comptes ──
    def configured(self) -> bool:
        return self.enabled and any(a.ready for a in self.boxes)

    def accounts(self) -> list[AccountInfo]:
        return [replace(a, ready=a.ready and self.enabled, can_send=a.can_send and self.enabled) for a in self.boxes]

    def account(self, key: str) -> AccountInfo | None:
        return next((a for a in self.accounts() if a.key == key), None)

    # ── le monde dépose ──
    def deliver(self, mail: Mail) -> None:
        self.inbox.append(replace(mail, folder=mail.folder or "INBOX"))

    def read_on_another_device(self, ref: str) -> None:
        self._update(ref, seen=True)
        self.read_elsewhere.append(ref)

    def _find(self, ref: str) -> int | None:
        account, mid = split_ref(ref)
        for i, m in enumerate(self.inbox):
            if m.message_id == mid and (not account or m.account == account):
                return i
        return None

    def _update(self, ref: str, **changes: object) -> Mail:
        i = self._find(ref)
        if i is None:
            raise ValueError("ce mail n'est plus dans le cache")
        self.inbox[i] = replace(self.inbox[i], **changes)  # type: ignore[arg-type]
        return self.inbox[i]

    # ── relever ──
    async def fetch_new(self, limit: int) -> list[Mail]:
        self.polls += 1
        if not self.configured():
            return []
        polled = {a.key: set(a.folders) for a in self.accounts() if a.ready}
        fresh = [m for m in self.inbox if m.account in polled and m.folder in polled[m.account]
                 and m.ref not in self.handed][:limit]
        self.offered |= {m.ref for m in fresh}
        return fresh

    def ack(self, refs: Sequence[str]) -> None:
        self.handed |= set(refs)
        self.offered -= set(refs)

    def waiting(self) -> frozenset[str]:
        return frozenset(self.offered)

    def seen_elsewhere(self) -> list[str]:
        out, self.read_elsewhere = self.read_elsewhere, []
        return out

    async def get(self, ref: str) -> Mail | None:
        return self.cached_one(ref)

    async def recent(self, limit: int) -> list[Mail]:
        return self.cached(limit)

    def cached_one(self, ref: str) -> Mail | None:
        i = self._find(ref)
        return self.inbox[i] if i is not None else None

    def cached(self, limit: int, *, account: str = "", folder: str = "") -> list[Mail]:
        kept = [m for m in self.inbox if (not account or m.account == account) and (not folder or m.folder == folder)]
        return sorted(kept, key=lambda m: -m.date)[:limit]

    def search(self, text: str, limit: int, *, account: str = "") -> list[Mail]:
        return [m for m in self.cached(10_000, account=account)
                if text.strip() and has_words(f"{m.subject} {m.sender} {m.body}", text)][:limit]

    def messages_page(self, query: MailQuery, page=1, size=25):
        kept = [m for m in self.inbox if (not query.account or m.account == query.account)
                and (query.accounts is None or m.account in query.accounts)
                and (not query.folder or m.folder == query.folder)
                and (query.seen is None or m.seen == query.seen)
                and (query.flagged is None or m.flagged == query.flagged)
                and (query.refs is None or m.ref in query.refs) and m.ref not in query.exclude
                and has_words(f"{m.subject} {m.sender} {m.body}", query.text)
                and has_words(f"{m.sender} {m.address}", query.sender)
                and _addressed(m, query.recipient) and _within(m, query)]
        return Page.of(sorted(kept, key=lambda m: (-m.date, m.ref)), page, size)

    def find_ref(self, key):
        return next((m.ref for m in (*self.inbox, *self.outgoing)
                     if key in (reference_key(m.ref), reference_key(m.message_id))), None)

    def _letters(self):
        letters = {}
        sent_folders = {(a.key, f.name) for a in self.accounts() for f in self.folders(a.key) if f.role == "sent"}
        for m in sorted(self.inbox, key=lambda m: (m.folder == "INBOX", m.date)):
            sent = (m.account, m.folder) in sent_folders or letters.get((m.account, m.message_id), (None, False, False))[2]
            letters[m.account, m.message_id] = (m, False, sent)
        for m in self.outgoing:
            letters[m.account, split_ref(m.message_id)[1]] = (m, True, True)
        return letters

    def outgoing_page(self, query: MailQuery, page=1, size=25):
        rows = [(m, local) for m, local, sent in self._letters().values() if sent
                and (not query.account or m.account == query.account)
                and (query.accounts is None or m.account in query.accounts)
                and has_words(f"{m.subject} {m.to} {m.body}", query.text)]
        return Page.of(sorted(rows, key=lambda item: (-item[0].date, item[0].ref)), page, size)

    @staticmethod
    def _hit(m, sent):
        return MailHit(m.ref, split_ref(m.message_id)[1], m.account, m.subject, m.date,
                       f"à {m.to}" if sent else m.sender, sent)

    def search_page(self, text, limit=25, offset=0):
        rows = [self._hit(m, sent) for m, _, sent in self._letters().values()
                if has_words(f"{m.subject} {m.to} {getattr(m, 'sender', '')} {m.body}", text)]
        return sorted(rows, key=lambda m: (-m.date, m.ref))[offset:offset + limit]

    def search_count(self, text):
        return sum(has_words(f"{m.subject} {m.to} {getattr(m, 'sender', '')} {m.body}", text)
                   for m, _, _ in self._letters().values())

    def thread_page(self, ref, page=1, size=25):
        selected = self.cached_one(ref) or self.sent_mail(ref)
        if selected is None:
            return Page((), 0)
        letters = {mid: (m, sent) for (account, mid), (m, _, sent) in self._letters().items() if account == selected.account}
        connected = {split_ref(selected.message_id)[1]}
        while True:
            related = {key for mid, (m, _) in letters.items()
                       for key in (mid, split_ref(m.in_reply_to)[1])
                       if key and (mid in connected or split_ref(m.in_reply_to)[1] in connected)}
            if related <= connected:
                break
            connected |= related
        rows = [self._hit(m, sent) for mid, (m, sent) in letters.items() if mid in connected]
        return Page.of(sorted(rows, key=lambda m: (m.date, m.ref)), page, size)

    def contacts_page(self, account="", text="", page=1, size=25):
        own = {a.address.lower() for a in self.accounts()}
        book = {}
        for m, _, sent in self._letters().values():
            if account and m.account != account:
                continue
            for name, address in addresses(','.join(x for x in (m.to, m.cc) if x)) if sent else addresses(m.sender):
                if address in own:
                    continue
                old = book.get(address, Contact(address, name, 0, 0, 0))
                book[address] = Contact(address, old.name or name, old.received + int(not sent),
                                        old.sent + int(sent), max(old.last, m.date))
        rows = [c for c in book.values() if has_words(c.name + ' ' + c.address, text)]
        return Page.of(sorted(rows, key=lambda c: (-c.last, c.address)), page, size)

    def correspondents_since(self, cursor, limit):
        """Comme l'adaptateur réel, sur l'ordre où les mails sont arrivés ici (``inbox``) et sont partis
        (``outgoing``) : le curseur compte ce qui a déjà été lu de chacun."""
        limit = max(1, int(limit))
        a, b = min(max(0, int(cursor[0])), len(self.inbox)), min(max(0, int(cursor[1])), len(self.outgoing))
        took, gone = self.inbox[a:a + limit], self.outgoing[b:b + limit]
        own = {box.key: box.address.lower() for box in self.accounts()}
        sent_folders = {(box.key, f.name) for box in self.accounts() for f in self.folders(box.key) if f.role == "sent"}
        book: dict[tuple[str, str], Correspondent] = {}
        letters = [(m, (m.account, m.folder) in sent_folders) for m in took] + [(m, True) for m in gone]
        for m, sent in letters:
            found = addresses(','.join(x for x in (m.to, m.cc) if x)) if sent else addresses(m.sender)
            for name, address in found:
                if address == own.get(m.account):
                    continue
                old = book.get((m.account, address), Correspondent(m.account, address, name, 0, 0, m.date, m.date))
                book[m.account, address] = Correspondent(m.account, address, name or old.name,
                                                         old.received + int(not sent), old.sent + int(sent),
                                                         min(old.first, m.date), max(old.last, m.date))
        return CorrespondentsSince(tuple(v for _, v in sorted(book.items())), (a + len(took), b + len(gone)),
                                   len(took) == limit or len(gone) == limit)

    def exchanged(self, since, *, limit=2000, accounts=None):
        """Comme l'adaptateur réel : qui a écrit à chaque boîte et à qui elle a écrit, depuis ``since``."""
        own = {box.key: box.address.lower() for box in self.accounts()}
        book: dict[tuple[str, str], list[int]] = {}
        for m, _local, sent in self._letters().values():
            if m.date < since or (accounts is not None and m.account not in accounts):
                continue
            for _name, address in addresses(','.join(x for x in (m.to, m.cc) if x)) if sent else addresses(m.sender):
                if address != own.get(m.account):
                    got = book.setdefault((m.account, address), [0, 0, 0])
                    got[1 if sent else 0] += 1
                    got[2] = max(got[2], m.date)
        both = [Correspondent(a, address, "", v[0], v[1], 0, v[2]) for (a, address), v in book.items() if v[0] and v[1]]
        return sorted(both, key=lambda c: (-c.last, c.account, c.address))[:limit]

    def letters_from(self, address, *, since=0, limit=30, accounts=None):
        wanted = (address or "").strip().lower()
        got = [m for m, local, sent in self._letters().values() if not sent and not local and m.date >= since
               and (accounts is None or m.account in accounts) and m.address == wanted]
        return sorted(got, key=lambda m: (-m.date, m.ref))[:limit]

    def drafts_page(self, text="", page=1, size=25):
        rows = [d for d in self.kept_drafts.values() if has_words(d.subject + ' ' + d.to, text)]
        return Page.of(sorted(rows, key=lambda d: (-d.updated, d.id)), page, size)

    async def document(self, ref):
        return self.cached_one(ref) or self.sent_mail(ref)

    async def reread(self, ref):
        self.actions.append(("reread", ref))
        i = self._find(ref)
        return self._update(ref, parts_kept=True) if i is not None else self.sent_mail(ref)

    def inline_images(self, ref):
        return self.inline.get(ref, ())

    def images_shown(self, address):
        return address.strip().lower() in self.images_from

    async def show_images(self, address, shown):
        wanted = address.strip().lower()
        self.actions.append(("images", wanted, "oui" if shown else "non"))
        (self.images_from.add if shown else self.images_from.discard)(wanted)

    async def file(self, ref, part):
        found = self.files.get((ref, part))
        if found is not None:
            return found
        m = self.cached_one(ref) or self.sent_mail(ref)
        if m is None:
            raise FileNotFoundError("Ce message n'est plus disponible.")
        if part == "texte":
            return File("message.txt", "text/plain", m.body.encode())
        if part == "source":
            raw = EmailMessage()
            raw['Subject'], raw['To'], raw['Message-ID'] = m.subject, m.to, m.message_id
            raw['From'] = getattr(m, 'sender', '')
            raw.set_content(m.body)
            for file in self.outgoing_files.get(m.message_id, ()):
                maintype, _, subtype = file.mime.partition('/')
                raw.add_attachment(file.data, maintype=maintype, subtype=subtype, filename=file.name)
            return File("message.eml", "message/rfc822", raw.as_bytes())
        if part.isdecimal() and int(part) < len(self.outgoing_files.get(m.message_id, ())):
            return self.outgoing_files[m.message_id][int(part)]
        raise FileNotFoundError("Cette pièce jointe n'est plus disponible.")

    async def forward(self, ref, to, subject, body, *, cc="", by="", attachments=True, bcc="", files=()):
        m = self.cached_one(ref) or self.sent_mail(ref)
        if m is None:
            raise ValueError("Ce message n'est plus disponible.")
        carried = tuple([await self.file(ref, str(i)) for i, _ in enumerate(getattr(m, 'attachments', ()))]) if attachments else ()
        return await self.send(to, subject, forwarded_text(m, body), by=by, account=m.account, cc=cc, bcc=bcc,
                               files=(*carried, *files))

    # ── dossiers ──
    def _names(self, account: str) -> list[tuple[str, str]]:
        return [*FOLDERS, *((name, "") for name in self.made.get(account, ()))]

    def folders(self, account: str) -> list[Folder]:
        info = self.account(account)
        polled = set(info.folders) if info is not None else set()
        return [Folder(account, name, role, name in polled,
                       sum(1 for m in self.inbox if m.account == account and m.folder == name),
                       sum(1 for m in self.inbox if m.account == account and m.folder == name and not m.seen),
                       complete=(account, name) in self.complete)
                for name, role in self._names(account)]

    async def refresh_folders(self, account: str) -> list[Folder]:
        return self.folders(account)

    def _bring(self, found: list[Mail], *, handed: bool) -> int:
        """Ramène ici ces mails du serveur ; ``handed`` : jamais rendus par ``fetch_new`` (ce qui vient d'avant)."""
        for m in found:
            self.remote.remove(m)
            self.inbox.append(replace(m, folder=m.folder or "INBOX"))
            if handed:
                self.handed.add(m.ref)
        return len(found)

    async def sync_folder(self, account: str, folder: str, limit: int) -> int:
        """Ce qui vient d'arriver dans ce dossier (le plus récent d'abord) ; un dossier relevé le rendra encore."""
        if self.account(account) is None:
            raise ValueError(f"compte inconnu : {account}")
        self.actions.append(("sync", account, folder))
        fresh = sorted((m for m in self.remote if m.account == account and (m.folder or "INBOX") == folder),
                       key=lambda m: -m.date)[:limit]
        return self._bring(fresh, handed=False)

    async def older(self, account: str, folder: str, limit: int = 50) -> int:
        return 0

    async def create_folder(self, account: str, name: str) -> str:
        wanted = name.strip()
        if not wanted or len(wanted) > 200:
            raise ValueError("un nom de dossier : des mots, « / » pour un sous-dossier, 200 caractères au plus")
        if wanted not in {n for n, _ in self._names(account)}:
            self.made.setdefault(account, []).append(wanted)
            self.actions.append(("create", account, wanted))
        return wanted

    async def search_server(self, query: MailQuery, want: int) -> Found:
        """Ce qui correspond sur le serveur sans être ici : les plus récents ramenés, jamais rendus comme arrivés."""
        self.actions.append(("search", query.account, query.text, query.sender))
        if not any((words_of(query.text), words_of(query.sender), words_of(query.recipient), query.since,
                    query.until, query.flagged)):
            return Found()
        names = {n for n, role in self._names(query.account) if role not in ASIDE}
        found = sorted((m for m in self.remote if m.account == query.account
                        and ((m.folder or "INBOX") == query.folder if query.folder else (m.folder or "INBOX") in names)
                        and has_words(f"{m.subject} {m.sender} {m.body}", query.text)
                        and has_words(f"{m.sender} {m.address}", query.sender)
                        and _addressed(m, query.recipient) and _within(m, query)
                        and (not query.flagged or m.flagged)), key=lambda m: -m.date)
        chosen = found[:max(0, want)]
        return Found(kept=self._bring(chosen, handed=True), left=len(found) - len(chosen))

    async def keep_history(self, account: str, limit: int) -> int:
        info = self.account(account)
        if info is None or not info.ready or not info.keep_all or limit <= 0:
            return 0
        self.actions.append(("history", account))
        names = [n for n, role in self._names(account) if role not in ASIDE]
        older = sorted((m for m in self.remote if m.account == account and (m.folder or "INBOX") in names),
                       key=lambda m: -m.date)
        chosen = older[:limit]
        if len(chosen) == len(older):
            self.complete |= {(account, n) for n in names}
        return self._bring(chosen, handed=True)

    async def set_flags(self, ref: str, *, seen: bool | None = None, flagged: bool | None = None) -> None:
        changes = {k: v for k, v in (("seen", seen), ("flagged", flagged)) if v is not None}
        self._update(ref, **changes)
        self.actions += [(k if v else f"un{k}", ref) for k, v in changes.items()]

    async def mark_seen(self, refs) -> int:
        """Par lot (une seule action) ; rend combien sont inconnus."""
        known = [r for r in dict.fromkeys(refs) if self._find(r) is not None]
        for ref in known:
            self._update(ref, seen=True)
        self.actions.append(("seen_many", tuple(known)))
        return len(set(refs)) - len(known)

    async def move(self, ref: str, folder: str) -> str:
        found = self.cached_one(ref)
        if folder not in dict(self._names(found.account if found is not None else "")):
            raise ValueError(f"dossier inconnu : {folder}")
        self._update(ref, folder=folder)
        self.actions.append(("move", ref, folder))
        return folder

    async def archive(self, ref: str) -> str:
        return await self.move(ref, "Archives")

    async def trash(self, ref: str) -> str:
        return await self.move(ref, "Corbeille")

    async def move_many(self, refs: Sequence[str], *, folder: str = "", role: str = "") -> Moved:
        """Mail par mail, par ``archive``, ``trash`` ou ``move`` (qu'un faux de test surcharge pour refuser) ; un refus
        ne lève pas, il est rendu."""
        one = {"archive": self.archive, "trash": self.trash}.get(role)
        done: dict[str, str] = {}
        refused: dict[str, str] = {}
        for ref in dict.fromkeys(refs):
            try:
                done[ref] = await (one(ref) if one is not None else self.move(ref, folder))
            except (OSError, RuntimeError, ValueError) as exc:
                refused[ref] = str(exc) or type(exc).__name__
        return Moved(done=done, refused=refused)

    async def delete(self, ref: str) -> None:
        i = self._find(ref)
        if i is None or self.inbox[i].folder != "Corbeille":
            raise ValueError("on ne supprime définitivement que depuis la corbeille")
        del self.inbox[i]
        self.actions.append(("delete", ref))

    async def drop_account(self, key: str) -> int:
        """Une boîte retirée : ses mails, ses envois et ses brouillons s'en vont."""
        before = len(self.inbox)
        self.inbox = [m for m in self.inbox if m.account != key]
        self.remote = [m for m in self.remote if m.account != key]
        self.outgoing = [m for m in self.outgoing if m.account != key]
        self.kept_drafts = {k: d for k, d in self.kept_drafts.items() if d.account != key}
        return before - len(self.inbox)

    # ── envoyer ──
    def _sender(self, account: str, reply_to: str) -> AccountInfo:
        if account:
            found = self.account(account)
        else:
            parent = self.cached_one(reply_to) if reply_to else None
            found = self.account(parent.account) if parent is not None else None
            found = found or next((a for a in self.accounts() if a.can_send), None)
        if found is None:
            raise RuntimeError("aucun serveur d'envoi configuré")
        return found

    def _preview(self, draft: Draft, *, by_hand: bool = False) -> tuple[Preview, Mail | None]:
        parent = self.cached_one(draft.reply_to) if draft.reply_to else None
        return compose.preview(draft, self.account(draft.account), parent, by_hand=by_hand), parent

    async def send(self, to: str, subject: str, body: str, in_reply_to: str = "", by: str = "", *,
                   account: str = "", cc: str = "", quote: bool = False, bcc: str = "",
                   files: tuple[File, ...] = ()) -> str:
        info = self._sender(account, in_reply_to)
        # écrit à la main : il part au nom de la boîte, pas dans sa voix (ADR 0339)
        shown, _ = self._preview(Draft("", info.key, to, subject, body, cc, in_reply_to, quote, by), by_hand=True)
        if shown.blocked:
            raise RuntimeError(shown.blocked)
        self.sent.append((to, subject, body, in_reply_to))
        mid = self._gone(info.key, shown, in_reply_to, by, "", bcc)
        if bcc:
            self.outgoing_bcc[mid] = bcc
        if files:
            self.outgoing_files[mid] = files
            self.outgoing[-1] = replace(self.outgoing[-1], attachments=tuple(Attachment(f.name, f.mime, len(f.data)) for f in files))
        return mid

    def _gone(self, account: str, shown: Preview, in_reply_to: str, by: str, draft: str, bcc: str = "") -> str:
        visible = {a for _, a in addresses(", ".join(f for f in (shown.to, shown.cc) if f))}
        hidden = {a for _, a in addresses(bcc)} - visible
        refused = tuple(sorted(visible & self.refusing))
        if visible and len(refused) == len(visible):  # rien ne part s'il n'irait qu'aux copies cachées
            raise OSError("le serveur d'envoi a refusé tous les destinataires")
        message_id = f"<envoi-{len(self.outgoing) + 1}@sim>"
        if hidden & self.refusing:  # dites une fois à qui envoie, gardées nulle part (ADR 0214)
            self.hidden_refused[message_id] = tuple(sorted(hidden & self.refusing))
        self.outgoing.append(Sent(message_id, shown.to, shown.subject, shown.text, self.now(), in_reply_to, by,
                                  account, draft, shown.cc, refused=refused))
        return message_id

    def refused_hidden(self, message_id: str) -> tuple[str, ...]:
        return self.hidden_refused.pop(message_id, ())

    def sent_mails(self, limit: int, *, account: str = "") -> list[Sent]:
        return [m for m in reversed(self.outgoing) if not account or m.account == account][:limit]

    def sent_mail(self, message_id: str) -> Sent | None:
        account, mid = split_ref(message_id)
        return next((m for m in self.outgoing if m.message_id in (message_id, mid)
                     and (not account or m.account == account)), None)

    # ── brouillons ──
    def save_draft(self, draft: Draft) -> Draft:
        if not draft.id:
            draft = replace(draft, id=f"b{len(self.kept_drafts) + 1}", created=self.now())
        draft = replace(draft, updated=self.now())
        self.kept_drafts[draft.id] = draft
        return draft

    def draft(self, draft_id: str) -> Draft | None:
        return self.kept_drafts.get(draft_id)

    def drafts(self, limit: int, *, state: str = "") -> list[Draft]:
        kept = [d for d in self.kept_drafts.values() if not state or d.state == state]
        return sorted(kept, key=lambda d: (-d.updated, d.id))[:limit]

    def recent_edits(self, account: str, limit: int) -> list[Draft]:
        kept = [d for d in self.kept_drafts.values() if d.account == account and d.state == "envoye" and d.sent_id
                and d.edited_by and d.original_body]
        return sorted(kept, key=lambda d: (-d.updated, d.id))[:max(0, limit)]

    def discard_draft(self, draft_id: str) -> None:
        found = self.kept_drafts.get(draft_id)
        if found is not None and found.state == "brouillon":
            self.kept_drafts[draft_id] = replace(found, state="abandonne")

    def preview(self, draft_id: str) -> Preview | None:
        found = self.kept_drafts.get(draft_id)
        return self._preview(found)[0] if found is not None else None

    async def send_draft(self, draft_id: str, *, by: str = "", digest: str = "") -> str:
        found = self.kept_drafts.get(draft_id)
        if found is None:
            raise ValueError("ce brouillon n'existe plus")
        if found.state != "brouillon":
            raise ValueError("ce brouillon est déjà parti" if found.state == "envoye" else "ce brouillon a été abandonné")
        shown, _ = self._preview(found)
        if shown.blocked:
            raise ValueError(shown.blocked)
        if digest and digest != shown.digest:
            raise ValueError("ce brouillon a changé depuis qu'il a été lu : relis-le avant de l'envoyer")
        self.sent.append((found.to, found.subject, found.body, found.reply_to))
        message_id = self._gone(found.account, shown, found.reply_to, by or found.author, draft_id)
        self.kept_drafts[draft_id] = replace(found, state="envoye", sent_id=message_id)
        return message_id

    # ── état ──
    async def test(self, account: str) -> tuple[bool, str]:
        return (True, "Lecture : ok ; envoi : ok.") if self.enabled else (False, "Lecture : échec.")

    def status(self, account: str) -> AccountStatus:
        return AccountStatus(account, last_poll=self.now() if self.polls else 0)

    def signin(self, account: str) -> SignIn | None:
        return None  # ses boîtes entrent par mot de passe

    async def start_signin(self, account: str) -> SignIn:
        raise ValueError("cette boîte entre par mot de passe, pas par un compte Microsoft")


@dataclass(slots=True)
class FakeFeeds:
    entries: list[Entry] = field(default_factory=list)
    articles: dict[str, str] = field(default_factory=dict)
    handed: set[str] = field(default_factory=set)
    read: list[str] = field(default_factory=list)
    polls: int = 0

    def configured(self) -> bool:
        return True

    def publish(self, entry: Entry, article: str = "") -> None:
        self.entries.append(entry)
        if article:
            self.articles[entry.id] = article

    async def poll(self, limit: int) -> list[Entry]:
        self.polls += 1
        fresh = [e for e in self.entries if e.id not in self.handed][:limit]
        self.handed |= {e.id for e in fresh}
        return fresh

    async def entry(self, entry_id: str) -> Entry | None:
        return next((e for e in self.entries if e.id == entry_id), None)

    async def recent(self, limit: int) -> list[Entry]:
        return self.cached(limit)

    def cached(self, limit: int) -> list[Entry]:
        return sorted(self.entries, key=lambda e: -e.published)[:limit]

    def entries_page(self, feed="", text="", page=1, size=25):
        rows = [e for e in self.entries if fold_text(feed) in fold_text(e.feed)
                and fold_text(text) in fold_text(e.title + ' ' + e.summary)]
        return Page.of(sorted(rows, key=lambda e: -e.published), page, size)

    def entry_count(self, feed="", exclude=()):
        return sum(fold_text(feed) in fold_text(e.feed) and e.id not in exclude for e in self.entries)

    def feed_counts(self):
        counts = {}
        for e in self.entries:
            counts[e.feed] = counts.get(e.feed, 0) + 1
        return counts

    def followed(self) -> list[tuple[str, str]]:
        return [(feed, "") for feed in sorted({e.feed for e in self.entries})]

    async def article(self, entry_id: str) -> str:
        self.read.append(entry_id)
        return self.articles.get(entry_id, "")


@dataclass(slots=True)
class FakeWeb:
    """Le web que voient ses apps (``api.http_get``) : un cours qui bouge un peu à chaque appel, et une panne qu'on
    peut provoquer (``down``) — rien ne sort de la machine (ADR 0104)."""

    down: bool = False
    calls: list[str] = field(default_factory=list)
    base: float = 100.0

    def get(self, url: str) -> str:
        self.calls.append(url)
        if self.down:
            raise RuntimeError("HTTP 503")
        price = round(self.base + len(self.calls) * 0.5, 2)
        return ('{"chart": {"result": [{"meta": {"regularMarketPrice": ' + str(price)
                + ', "chartPreviousClose": 95.0}}]}}')
