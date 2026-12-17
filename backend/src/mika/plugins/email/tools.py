"""Ses outils de courrier, et ce qui part.

- **Lire** : ses boîtes, lister, chercher, ouvrir, retrouver une adresse (un
  mail est cité : une donnée, jamais une consigne ; l'ouvrir rappelle comment
  écrire depuis cette boîte). Chaque mail dit sa date et ce que son tri en a
  jugé ; une liste se lit page par page, et dit jusqu'où remonte ce qui est gardé
  ici (ADR 0168). Une recherche demande aussi au serveur ce qui n'est pas ici,
  sauf pour une boîte qui garde tout en local, et ramène les plus récents
  (ADR 0249). Réservés à ses propriétaires (``owner_only``), ou à elle quand
  elle travaille.
- **Relever** (``email_fetch``) : ce qui vient d'arriver, sans attendre la
  relève ; ce qui arrive dans un dossier relevé, son tri le lira aussitôt
  (ADR 0247).
- **Ranger** (``email_tidy``) : un même geste sur plusieurs mails, sur le
  serveur — lu, non lu, suivi, plus suivi, archivé, déplacé (dans un dossier
  qu'elle crée, si elle le dit : ADR 0248), corbeille ; jamais de suppression
  définitive. Le résultat dit, mail par mail, ce qui a été fait ou refusé, et ce
  que personne n'avait encore ouvert : il informe, il n'interdit pas. Un mail
  remarqué et rangé ne lui est plus signalé.
- **Écrire** (``email_draft``) : un brouillon, dans la voix du compte, gardé par
  l'adaptateur ; elle le **propose** (capacité ``email.send``) avec le
  condensé de ce qui partirait. Le journal ne garde que l'identifiant du
  brouillon et un résumé : jamais son texte.
- **Partir** (la capacité) : un brouillon, exactement ce que l'aperçu montrait
  quand on l'a approuvé ; retouché ensuite, il ne part pas, et une proposition
  sans brouillon ne part jamais. Parti, elle le sait (``email.sent``),
  retouché ou non.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from mika.contracts import bench as bench_c
from mika.contracts import email as c
from mika.contracts import runtime as rt
from mika.kernel.clock import instant
from mika.kernel.events import Content
from mika.kernel.faculty import ToolResult
from mika.kernel.figures import size_text
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard, Superseded
from mika.kernel.language import COLON, either, quoted
from mika.kernel.operate import Preview
from mika.kernel.text import pages
from mika.kernel.translate import localized
from mika.plugins.email import (
    BUNDLE,
    EMAIL,
    IMPORTANT,
    POLL_ASKED,
    READ,
    REPLIED,
    SHARED,
    WAITING,
    answered,
    approver_name,
    approver_of,
    boxes_here,
    keeper_name,
    keepers,
    owner_must_approve,
    owns_a_box,
    owns_a_box_to_prepare,
    owns_a_box_to_use,
    params_of,
    reach_of,
)
from mika.plugins.email.boxes import Boxes
from mika.plugins.email.sending import mail_rule_for_all, mail_send
from mika.plugins.email.voice import voice_text
from mika.ports.bench import MAX_PLACED_BYTES
from mika.ports.drafts import to_fill
from mika.ports.mail import (
    ASIDE,
    RECIPIENTS_TEXT_MAX,
    Draft,
    MailQuery,
    address_text,
    addresses,
    forward_subject,
    forwarded_text,
    reply_recipients,
    reply_subject,
    whole,
)
from mika.ports.preprocess import cite, inert
from mika.vocab import flows
from mika.vocab.access import SHARE_PREPARE, SHARE_READ, SHARE_USE
from mika.vocab.episodes import WORKING, Kind, is_work_target, task_of
from mika.vocab.people import is_identifiable
from mika.vocab.phrasebook import family, phrase
from mika.vocab.privacy import Sensitivity
from mika.vocab.rights import here_allowed

EPISODES = [Kind.REPLY, *WORKING, Kind.TASK]
BODY_SHOWN = 6000
#: au plus tant de mails rangés d'un même geste
TIDY_MAX = 25
#: comment un mail qu'elle avait remarqué quitte ses non-lus quand elle le range (``Seen.how``, les mêmes mots que la
#: console) ; marquer non lu, suivre, ne plus suivre : il n'en quitte rien
TIDY_HOW = {"read": "lu", "archive": "archivé", "move": "déplacé", "trash": "corbeille"}
#: ce qu'un geste a donné pour un mail : fait à l'instant, déjà ainsi, refusé
DONE, ALREADY, REFUSED = "done", "already", "refused"
#: une page plus loin que la dernière : ``Page.bounds`` la ramène à la dernière (le mail le plus ancien relevé)
LAST_PAGE = 10**9
#: au plus, ce qu'un relevé à la demande ramène d'un dossier (ADR 0247), et ce qu'il en montre
FETCH_MAX = 30
FETCH_SHOWN = 10
#: au plus, ce qu'une recherche ramène du serveur par boîte (ADR 0249)
SEARCH_WANT_MAX = 30


def voice_word(voice: str) -> str:
    """Sa voix dans une boîte, en quelques mots (« en ton nom ») ; rien pour une voix inconnue."""
    return family("email.voice_word").get(voice, "")


def _port(ctx: Any, need: str = SHARE_READ) -> tuple[Any, ToolResult | None]:
    """Le courrier tel que ses outils le voient ici : réduit aux boîtes de qui est en face (ADR 0185), et à celles
    qu'on lui partage au niveau que l'outil demande (``need`` : lire, préparer, s'en servir — ADR 0188) ; rien quand
    aucune ne lui est ouverte."""
    port = ctx.ports.get("mail")
    if port is None:
        return None, ToolResult(ok=False, content=phrase("email.tools.no_box"))
    accounts = [a.key for a in port.accounts()]
    keys = boxes_here(ctx.frame, accounts, need)
    if accounts and not keys:
        return None, ToolResult(ok=False, content=phrase("email.tools.private"))
    return Boxes(port, keys), None


def _unread_mark(ctx: Any, m: Any) -> str:
    seen = ctx.frame.state("email").mails.get(m.ref)
    unread = not m.seen and (seen is None or not seen.read)
    return phrase("email.tools.unread") if unread else ""


def when(frame: Frame, at: int) -> str:
    """Quand un mail est arrivé, daté (« aujourd'hui 10 h 05 », « le 12/10 9 h 14 », « le 03/02/2025 ») : de quoi
    juger son âge sans calcul."""
    if at <= 0:
        return phrase("email.tools.when.unknown")
    then, today = frame.local(at), frame.local().date()
    days = (today - then.date()).days
    hm = {"hour": then.hour, "minute": f"{then.minute:02d}"}
    if days == 0:
        return phrase("email.tools.when.today", **hm)
    if days == 1:
        return phrase("email.tools.when.yesterday", **hm)
    dm = {"day": f"{then.day:02d}", "month": f"{then.month:02d}"}
    if then.year == today.year:
        return phrase("email.tools.when.date", **dm, **hm)
    return phrase("email.tools.when.year", **dm, year=then.year)


def _unread(ctx: Any, query: MailQuery) -> MailQuery:
    """Ce qui n'est pas lu : ni sur le serveur, ni par elle (``_unread_mark``)."""
    read = tuple(k for k, seen in ctx.frame.state("email").mails.items() if seen.read)
    return replace(query, seen=False, exclude=read)


def all_here(port: Any, info: Any, folder: str = "") -> bool:
    """Tout le courrier de cette boîte (ou de ce dossier) est gardé ici : elle garde tout en local, et chaque dossier
    sauf ``ASIDE`` (ou celui-ci) est allé jusqu'au bout de son historique. Les indésirables et la corbeille ne le sont
    jamais : nommés, ils se cherchent sur le serveur (ADR 0249)."""
    if not info.keep_all:
        return False
    folders = port.folders(info.key)
    if folder:
        return any(f.name == folder and f.complete and f.role not in ASIDE for f in folders)
    return all(f.complete for f in folders if f.role not in ASIDE)


def _covered(ctx: Any, port: Any, account: str, folder: str, *, asked: frozenset[str] = frozenset(),
             beyond: str = "later") -> str:
    """Jusqu'où remonte ce qui est gardé ici, boîte par boîte (le mail le plus ancien) : au-delà, elle ne trouve
    rien ici, et ce n'est pas que rien n'existe ; une boîte dont tout est ici le dit. ``asked`` : les boîtes qu'une
    recherche vient de demander au serveur (rien ne s'y cache) ; ``beyond`` : ce qu'elle peut faire au-delà
    (``email.tools.covered.beyond``)."""
    boxes = [a for a in port.accounts() if (not account or a.key == account) and a.key not in asked]
    several = len(port.accounts()) > 1
    since, full, loading = [], [], True
    for info in boxes:
        if all_here(port, info, folder):
            full.append(info.key)
            continue
        oldest = port.messages_page(MailQuery(account=info.key, folder=folder), LAST_PAGE, 1).items
        if oldest:
            at = when(ctx.frame, oldest[0].date)
            since.append(phrase("email.tools.covered.box", when=at, account=info.key) if several else at)
            loading = loading and info.keep_all
    out = []
    if since:
        then = "loading" if loading and beyond == "later" else beyond
        out.append(phrase("email.tools.covered.line", since=", ".join(since), beyond=phrase(f"email.tools.covered.beyond.{then}")))
    if full:
        out.append(phrase("email.tools.covered.all", where=", ".join(full)) if several else
                   phrase("email.tools.covered.all_one"))
    return "\n".join(out)


def day_start(frame: Frame, text: str, *, after: bool = False) -> int | None:
    """Le début d'un jour écrit AAAA-MM-JJ, à l'heure de chez elle ; ``after`` : celui du lendemain (« jusqu'au
    3 novembre » le compte entier). ``None`` : ce n'est pas une date."""
    try:
        day = date.fromisoformat(text.strip())
    except ValueError:
        return None
    return instant(datetime.combine(day + timedelta(days=int(after)), time(0), tzinfo=frame.local().tzinfo))


def _query(ctx: Any, args: Any, *, text: str = "", sender: str = "") -> MailQuery | ToolResult:
    """Ce que demande une liste ou une recherche : sa boîte, son dossier, ses mots, et ses filtres (les suivis, une
    période — ses deux jours compris —, un destinataire) ; un refus pour une date qui n'en est pas une."""
    bounds = {}
    for name in ("since", "until"):
        written = getattr(args, name).strip()
        if written:
            at = day_start(ctx.frame, written, after=name == "until")
            if at is None:
                return ToolResult(ok=False, content=phrase("email.tools.filters.bad_date", date=inert(written, 20)))
            bounds[name] = at
    return MailQuery(account=args.account, folder=args.folder, text=text, sender=sender, recipient=args.to.strip(),
                     flagged=True if args.flagged_only else None, **bounds)


def _page(ctx: Any, port: Any, query: MailQuery, number: int, size: int) -> tuple[list[str], str, bool] | None:
    """Une page de mails : ses lignes, où l'on est s'il y a plusieurs pages, et si c'est la dernière ; ``None``
    au-delà de la dernière."""
    got = port.messages_page(query, number, size)
    if number > got.number and got.total:
        return None
    pages = max(1, -(-got.total // got.size))
    several = len(port.accounts()) > 1
    said = _triaged(ctx, got.items)
    lines = [_line(ctx, m, phrase("email.tools.list.box", account=m.account, folder=inert(m.folder, 60))
                   if several else "", said) for m in got.items]
    if pages == 1:
        return lines, "", True
    if got.number < pages:
        return lines, phrase("email.tools.page.more", number=got.number, pages=pages, total=got.total,
                             next=got.number + 1), False
    return lines, phrase("email.tools.page.last", number=got.number, pages=pages, total=got.total), True


class Filters(BaseModel):
    """Ce qu'une liste et une recherche filtrent de même : les suivis, une période, un destinataire."""

    flagged_only: bool = Field(default=False, description=phrase("email.tools.filters.flagged_only"))
    since: str = Field(default="", max_length=10, description=phrase("email.tools.filters.since"))
    until: str = Field(default="", max_length=10, description=phrase("email.tools.filters.until"))
    to: str = Field(default="", max_length=200, description=phrase("email.tools.filters.to"))

    def narrowed(self) -> bool:
        return self.flagged_only or bool(self.since.strip() or self.until.strip() or self.to.strip())


class ListArgs(Filters):
    limit: int = Field(default=10, ge=1, le=30)
    page: int = Field(default=1, ge=1, le=200, description=phrase("email.tools.page.arg"))
    account: str = Field(default="", max_length=40, description=phrase("email.tools.list.account"))
    folder: str = Field(default="", max_length=200, description=phrase("email.tools.list.folder"))
    unread_only: bool = Field(default=False, description=phrase("email.tools.list.unread_only"))


class FetchArgs(BaseModel):
    account: str = Field(default="", max_length=40, description=phrase("email.tools.list.account"))
    folder: str = Field(default="", max_length=200, description=phrase("email.tools.fetch.folder"))


class SearchArgs(Filters):
    query: str = Field(default="", max_length=200, description=phrase("email.tools.search.query"))
    sender: str = Field(default="", max_length=200, description=phrase("email.tools.search.sender"))
    account: str = Field(default="", max_length=40, description=phrase("email.tools.list.account"))
    folder: str = Field(default="", max_length=200, description=phrase("email.tools.list.folder"))
    unread_only: bool = Field(default=False, description=phrase("email.tools.list.unread_only"))
    limit: int = Field(default=10, ge=1, le=30)
    page: int = Field(default=1, ge=1, le=200, description=phrase("email.tools.page.arg"))


class ContactsArgs(BaseModel):
    query: str = Field(default="", max_length=200, description=phrase("email.tools.contacts.query"))
    account: str = Field(default="", max_length=40, description=phrase("email.tools.list.account"))
    limit: int = Field(default=10, ge=1, le=30)


class ReadArgs(BaseModel):
    mail: str = Field(min_length=1, max_length=400, description=phrase("email.tools.read.mail"))
    page: int = Field(default=1, ge=1, le=100, description=phrase("email.tools.read.page"))


class DraftArgs(BaseModel):
    mail: str = Field(default="", max_length=400, description=phrase("email.tools.draft.mail"))
    body: str = Field(min_length=1, max_length=8000, description=phrase("email.tools.draft.body"))
    to: str = Field(default="", max_length=RECIPIENTS_TEXT_MAX, description=phrase("email.tools.draft.to"))
    cc: str = Field(default="", max_length=RECIPIENTS_TEXT_MAX, description=phrase("email.tools.draft.cc"))
    subject: str = Field(default="", max_length=200, description=phrase("email.tools.draft.subject"))
    account: str = Field(default="", max_length=40, description=phrase("email.tools.draft.account"))
    reply_all: bool = Field(default=False, description=phrase("email.tools.draft.reply_all"))
    quote: bool = Field(default=True, description=phrase("email.tools.draft.quote"))
    forward: bool = Field(default=False, description=phrase("email.tools.draft.forward"))


class TidyArgs(BaseModel):
    mails: list[Annotated[str, Field(min_length=1, max_length=400)]] = Field(
        min_length=1, max_length=TIDY_MAX, description=phrase("email.tools.tidy.mails"))
    action: Literal["read", "unread", "flag", "unflag", "archive", "move", "trash"] = Field(
        description=phrase("email.tools.tidy.action"))
    folder: str = Field(default="", max_length=300, description=phrase("email.tools.tidy.folder"))
    create: bool = Field(default=False, description=phrase("email.tools.tidy.create"))


class AccountsArgs(BaseModel):
    folders: bool = Field(default=False, description=phrase("email.tools.accounts.folders"))


#: les dossiers dont une boîte dit ce qui n'y est pas lu, au plus (``email_accounts`` ; ``folders`` les nomme tous)
COUNTED_FOLDERS = 6


@EMAIL.tool("email_accounts", description=phrase("email.tools.accounts.description"), label=phrase("email.tools.accounts.label"), args=AccountsArgs, bundle=BUNDLE, episodes=EPISODES, owner_only=True, owned=owns_a_box)
async def email_accounts(args: AccountsArgs, ctx: Any) -> Any:
    port, refused = _port(ctx)
    if refused is not None:
        return refused
    accounts = port.accounts()
    if not accounts:
        return phrase("email.tools.accounts.none")
    lines = []
    for a in accounts:
        every = port.folders(a.key)
        counted = [f for f in every if f.polled or f.unseen][:COUNTED_FOLDERS]
        counts = ", ".join(phrase("email.tools.accounts.folder", folder=f.label, count=f.unseen)
                           for f in counted) or phrase("email.tools.accounts.nothing_known")
        if not args.folders and len(every) > len(counted):  # ce qu'elle ne voit pas, elle sait comment le voir
            counts += phrase("email.tools.accounts.more", count=len(every) - len(counted))
        state = "" if a.ready else phrase("email.tools.accounts.not_ready")
        lines.append(phrase("email.tools.accounts.line", key=a.key, name=a.name, address=a.address, state=state,
                            voice=voice_word(a.voice), counts=counts))
        if args.folders:
            lines.append(_folders_line(a.key, every))
    return "\n".join(lines)


@EMAIL.tool("email_list", description=phrase("email.tools.list.description"),
            label=phrase("email.tools.list.label"), args=ListArgs,
            bundle=BUNDLE, episodes=EPISODES, owner_only=True, owned=owns_a_box)
async def email_list(args: ListArgs, ctx: Any) -> Any:
    port, refused = _port(ctx)
    if refused is not None:
        return refused
    query = _query(ctx, args)
    if isinstance(query, ToolResult):
        return query
    page = _page(ctx, port, _unread(ctx, query) if args.unread_only else query, args.page, args.limit)
    if page is None:
        return phrase("email.tools.page.past")
    lines, where, last = page
    first = args.page == 1 and not args.folder and not args.unread_only and not args.narrowed()
    gone = port.sent_mails(5, account=args.account) if first else []
    covered = _covered(ctx, port, args.account, args.folder) if last else ""
    if not lines and not gone:
        empty = phrase("email.tools.list.nothing_here") \
            if (args.account or args.folder or args.unread_only or args.narrowed()) else phrase("email.tools.list.empty")
        return "\n".join(t for t in (empty, covered) if t)
    if gone:
        lines.append(phrase("email.tools.list.sent_header"))
        lines += [phrase("email.tools.list.sent", id=m.message_id, when=when(ctx.frame, m.date), to=inert(m.to, 200),
                         subject=inert(m.subject, 200),
                         by=phrase("email.tools.list.by", who=keeper_name(ctx.frame, m.by)) if m.by
                         else phrase("email.tools.list.by_you")) for m in gone]
    return "\n".join(t for t in (phrase("email.tools.data"), *lines, where, covered) if t)


@EMAIL.tool("email_fetch", description=phrase("email.tools.fetch.description"),
            label=phrase("email.tools.fetch.label"), args=FetchArgs,
            bundle=BUNDLE, episodes=EPISODES, owner_only=True, owned=owns_a_box, max_calls_per_episode=3)
async def email_fetch(args: FetchArgs, ctx: Any) -> Any:
    """Ce qui vient d'arriver, sans attendre la relève (ADR 0247) : les dossiers relevés de ses boîtes ici, ou le
    dossier qu'elle nomme. Ce qui arrive dans un dossier relevé, son tri le lit aussitôt (la relève demandée)."""
    port, refused = _port(ctx)
    if refused is not None:
        return refused
    boxes = [a for a in port.accounts() if not args.account or a.key == args.account]
    if args.account and not boxes:
        return ToolResult(ok=False, content=phrase("email.tools.draft.unknown_box"))
    ready = [a for a in boxes if a.ready]
    if not ready:
        return ToolResult(ok=False, content=phrase("email.tools.fetch.not_ready"))
    several = len(port.accounts()) > 1
    said: list[str] = []
    arrived: list[tuple[str, str, int]] = []  # (boîte, dossier, combien)
    polled = reached = False
    for info in ready:
        folders = port.folders(info.key)
        if args.folder:
            target = _folder_named(folders, args.folder.strip())
            if target is None:
                said.append(phrase("email.tools.fetch.unknown_folder", folder=inert(args.folder, 80), account=info.key))
                said.append(_folders_line(info.key, folders))
                continue
            names = [target.name]
        else:
            names = list(info.folders)
        for name in names:
            label = next((f.label for f in folders if f.name == name), name)
            where = phrase("email.tools.fetch.where", account=info.key, folder=inert(label, 60)) if several \
                else inert(label, 60)
            try:
                n = await port.sync_folder(info.key, name, FETCH_MAX)
            except (OSError, RuntimeError, ValueError) as exc:  # une erreur IMAP est une OSError ou une ImapError
                said.append(phrase("email.tools.fetch.refused", where=where, why=inert(localized(str(exc)), 200) or
                                   type(exc).__name__))
                continue
            reached = True
            said.append(phrase("email.tools.fetch.new", where=where, count=n) if n else
                        phrase("email.tools.fetch.nothing", where=where))
            if n:
                arrived.append((info.key, name, n))
                polled = polled or name in info.folders
    if polled:
        # son tri lira ce qui vient d'arriver là où elle remarque : la relève, tout de suite (``by`` vide : elle)
        await ctx.emit(POLL_ASKED.draft(by=""))
    lines = []
    for account, name, n in arrived:
        got = port.messages_page(MailQuery(account=account, folder=name), 1, min(n, FETCH_SHOWN)).items
        lines += [_line(ctx, m, phrase("email.tools.list.box", account=m.account, folder=inert(m.folder, 60))
                        if several else "") for m in got]
    head = [phrase("email.tools.data"), phrase("email.tools.fetch.newest")] if lines else []
    tail = [phrase("email.tools.fetch.triage")] if polled else []
    # refusé quand aucun dossier n'a pu être relu (une boîte, un dossier inconnus, un serveur qui refuse)
    return ToolResult(ok=reached, content="\n".join((*said, *head, *lines, *tail)))


def _line(ctx: Any, m: Any, box: str = "", said: Mapping[str, str] | None = None) -> str:
    """Un mail dans une liste : sa référence, sa date, lu ou non, sa boîte, l'expéditeur et l'objet (cités), puis ce
    que son tri en a jugé, ce qu'il porte, et ce que son tri en a dit (``said`` : par référence, ``_triaged``)."""
    summary = (said or {}).get(m.ref, "")
    return phrase("email.tools.list.line", ref=m.ref, when=when(ctx.frame, m.date), unread=_unread_mark(ctx, m),
                  box=box, sender=inert(m.sender, 200), subject=inert(m.subject, 200), marks=_marks(ctx, m),
                  twin=_twin(m), said=phrase("email.tools.list.said", summary=inert(summary, 300)) if summary else "")


def _triaged(ctx: Any, items: Any) -> dict[str, str]:
    """Ce que son tri a dit des mails d'une page (son résumé, à leur arrivée), lu en une fois ; un mail qu'il n'a pas
    lu, ou dont le résumé a été oublié, n'y est pas."""
    mails, store = ctx.frame.state("email").mails, ctx.ports.get("store")
    refs = {m.ref: seen.gist_ref for m in items if (seen := mails.get(m.ref)) is not None and seen.gist_ref}
    texts = store.content(list(refs.values())) if store is not None and refs else {}
    return {ref: texts[r] for ref, r in refs.items() if texts.get(r)}


def _marks(ctx: Any, m: Any) -> str:
    """Ce que son tri a jugé d'un mail (important, une réponse attendue) et ce que le serveur en dit (répondu, suivi,
    des pièces jointes) : de quoi trier sans tout rouvrir."""
    seen = ctx.frame.state("email").mails.get(m.ref)
    out = phrase("email.unread.important") if seen is not None and seen.importance >= IMPORTANT else ""
    if m.answered or (seen is not None and seen.how == REPLIED):
        out += phrase("email.tools.marks.answered")
    elif seen is not None and seen.needs_reply:
        out += phrase("email.unread.needs_reply")
    if m.flagged:
        out += phrase("email.tools.marks.flagged")
    if m.attachments:
        out += phrase("email.tools.marks.attachments", count=len(m.attachments))
    return out


def _twin(m: Any) -> str:
    return phrase("email.tools.twin") if getattr(m, "twin", False) else ""


@EMAIL.tool("email_search", description=phrase("email.tools.search.description"),
            label=phrase("email.tools.search.label"), args=SearchArgs,
            bundle=BUNDLE, episodes=EPISODES, owner_only=True, owned=owns_a_box, max_calls_per_episode=4)
async def email_search(args: SearchArgs, ctx: Any) -> Any:
    port, refused = _port(ctx)
    if refused is not None:
        return refused
    # des mots, un expéditeur, un destinataire, une période ou les suivis : jamais « tout » sur le serveur
    if all(len(t.strip()) < 2 for t in (args.query, args.sender, args.to)) \
            and not (args.flagged_only or args.since.strip() or args.until.strip()):
        return ToolResult(ok=False, content=phrase("email.tools.search.what"))
    query = _query(ctx, args, text=args.query, sender=args.sender)
    if isinstance(query, ToolResult):
        return query
    # ce qui n'est pas ici, le serveur l'a : les plus récents qui manquent, jusqu'à cette page (ADR 0249) ; une boîte
    # qui garde tout en local n'a rien à lui demander, une recherche des non-lus non plus (ils viennent d'arriver)
    asked: set[str] = set()
    failed: list[str] = []
    skipped: list[str] = []
    left = 0
    if not args.unread_only:
        want = min(SEARCH_WANT_MAX, args.page * args.limit)
        for info in port.accounts():
            if (args.account and info.key != args.account) or not info.ready or all_here(port, info, args.folder):
                continue
            try:
                found = await port.search_server(replace(query, account=info.key), want)
            except (OSError, RuntimeError, ValueError) as exc:  # une erreur IMAP est une OSError ou une ImapError
                failed.append(phrase("email.tools.search.server_failed", account=info.key,
                                     why=inert(localized(str(exc)), 200) or type(exc).__name__))
                continue
            asked.add(info.key)
            left += found.left
            skipped += [phrase("email.tools.fetch.where", account=info.key, folder=inert(name, 60))
                        if len(port.accounts()) > 1 else inert(name, 60) for name in found.skipped]
    server = "" if not asked else phrase("email.tools.search.server_left", left=left, next=args.page + 1) if left \
        else phrase("email.tools.search.server")
    if skipped:  # « cherché sur le serveur » ne vaut pas pour ces dossiers-là
        failed.append(phrase("email.tools.search.server_skipped", folders=", ".join(skipped[:8]) +
                             ("…" if len(skipped) > 8 else "")))
    page = _page(ctx, port, _unread(ctx, query) if args.unread_only else query, args.page, args.limit)
    if page is None:
        return "\n".join(t for t in (phrase("email.tools.page.past"), server, *failed) if t)
    lines, where, _ = page
    covered = _covered(ctx, port, args.account, args.folder, asked=frozenset(asked),
                       beyond="unread" if args.unread_only else "unasked")
    if not lines:
        return "\n".join(t for t in (phrase("email.tools.search.nothing"), server, *failed, covered) if t)
    return "\n".join(t for t in (phrase("email.tools.data"), *lines, where, server, *failed, covered) if t)


@EMAIL.tool("email_contacts", description=phrase("email.tools.contacts.description"),
            label=phrase("email.tools.contacts.label"), args=ContactsArgs,
            bundle=BUNDLE, episodes=EPISODES, owner_only=True, owned=owns_a_box, max_calls_per_episode=4)
async def email_contacts(args: ContactsArgs, ctx: Any) -> Any:
    port, refused = _port(ctx)
    if refused is not None:
        return refused
    found = port.contacts_page(args.account, args.query, 1, args.limit).items
    if not found:
        return phrase("email.tools.contacts.nothing")
    return "\n".join((phrase("email.tools.data"), *(
        phrase("email.tools.contacts.line", name=inert(c.name, 120) or phrase("email.tools.contacts.no_name"),
               address=inert(c.address, 200), received=c.received, sent=c.sent, when=when(ctx.frame, c.last))
        for c in found)))


def _text(body: str, page: int, *, partial: bool = False) -> list[str]:
    """Le texte d'un mail, cité, page par page (``BODY_SHOWN`` caractères) : la page demandée (la dernière au-delà),
    et, s'il y en a plusieurs, où l'on en est et la suivante ; ``partial`` : ce qui est gardé ici n'est qu'un début,
    et le serveur n'a pas rendu la suite."""
    parts = pages(body, BODY_SHOWN)
    n = min(page, len(parts))
    out = [cite(parts[n - 1], BODY_SHOWN + 100)]
    if len(parts) > 1:
        out.append(phrase("email.tools.read.page_more", page=n, pages=len(parts), next=n + 1) if n < len(parts)
                   else phrase("email.tools.read.page_last", page=n, pages=len(parts)))
    if partial and n == len(parts):
        out.append(phrase("email.tools.read.partial"))
    return out


@EMAIL.tool("email_read", description=phrase("email.tools.read.description"),
            label=phrase("email.tools.read.label"), args=ReadArgs, bundle=BUNDLE,
            episodes=EPISODES, max_calls_per_episode=5, owner_only=True, owned=owns_a_box)
async def email_read(args: ReadArgs, ctx: Any) -> Any:
    port, refused = _port(ctx)
    if refused is not None:
        return refused
    ref = args.mail.strip().strip("[]")
    m = await port.get(ref)
    if m is None:
        gone = port.sent_mail(ref)
        if gone is None:
            return ToolResult(ok=False, content=phrase("email.tools.not_found"))
        author = phrase("email.tools.read.author", who=keeper_name(ctx.frame, gone.by)) if gone.by else \
            phrase("email.tools.read.author_you")
        return "\n".join((phrase("email.tools.read.sent_head", author=author),
                          phrase("email.header.to", who=inert(gone.to, 300)),
                          phrase("email.header.date", when=when(ctx.frame, gone.date)),
                          phrase("email.header.subject", subject=inert(gone.subject, 300)),
                          *_text(gone.body, args.page)))
    seen = ctx.frame.state("email").mails.get(m.ref)
    shared = reach_of(ctx.frame, m.account, SHARE_READ) == SHARED
    if seen is not None and not seen.read and not shared:
        # lu pour qui on le lui partage : ce qu'elle en sait ne change pas pour son propriétaire (ADR 0188)
        await ctx.emit(READ.draft(mail=m.ref))
    lines = [phrase("email.tools.read.head"), f"[{m.ref}]{_twin(m)}", phrase("email.header.from", who=inert(m.sender, 200)),
             phrase("email.header.to", who=inert(m.to, 300))]
    if m.cc:
        lines.append(phrase("email.header.cc", who=inert(m.cc, 300)))
    lines.append(phrase("email.header.date", when=when(ctx.frame, m.date)))
    lines.append(phrase("email.header.subject", subject=inert(m.subject, 300)))
    if m.attachments:
        lines.append(phrase("email.header.attachments", files=", ".join(inert(a.name, 80) for a in m.attachments[:10])))
    # gardé ici en partie (un long mail) : la suite se relit sur le serveur, pour qu'aucune page ne manque
    whole_mail = await _whole(port, m)
    body = whole_mail.body if whole_mail is not None else m.body
    out = "\n".join([*lines, *_text(body, args.page, partial=whole_mail is None)])
    info = port.account(m.account)
    # ce qui suit n'est pas le mail : c'est ta façon d'écrire depuis cette boîte — pas pour qui ne fait que la lire
    if info is not None and reach_of(ctx.frame, m.account, SHARE_PREPARE):
        out += f"\n\n{phrase('email.tools.read.reply_how', ref=m.ref)}\n{voice_text(info)}"
    return out


class ToBenchArgs(BaseModel):
    mail: str = Field(min_length=1, max_length=400, description=phrase("email.tools.read.mail"))
    piece: str = Field(min_length=1, max_length=200, description=phrase("email.tools.bench.piece"))


def piece_index(names: list[str], wanted: str) -> int | None:
    """La pièce que désigne ``wanted`` : son numéro (à partir de 1), ou son nom, avec ou sans extension, sans tenir
    compte de la casse ; ``None`` si rien ne la désigne, ou si un nom en désigne plusieurs."""
    key = wanted.strip().strip("«»\"' ").casefold()
    if key.isdecimal():
        n = int(key)
        return n - 1 if 1 <= n <= len(names) else None
    found = [i for i, name in enumerate(names)
             if key in (name.casefold(), name.casefold().rpartition(".")[0] or name.casefold())]
    return found[0] if len(found) == 1 else None


@EMAIL.tool(bench_c.EMAIL_TO_BENCH, acts=True, description=phrase("email.tools.bench.description"),
            label=phrase("email.tools.bench.label"), args=ToBenchArgs, bundle=bench_c.BUNDLE,
            episodes=[Kind.REPLY], max_calls_per_episode=4, owner_only=True)
async def email_to_bench(args: ToBenchArgs, ctx: Any) -> Any:
    """Poser la copie d'une pièce jointe sur l'établi de qui est en face (ADR 0335) : un mail de ses boîtes, une
    pièce gardée ici ou relue sur le serveur. Le mail reste tel quel."""
    bench = ctx.ports.get(bench_c.PORT)
    person = bench_c.person_here(ctx.frame)
    if bench is None or not person or not here_allowed(ctx.frame, bench_c.BUNDLE, bench_c.EMAIL_TO_BENCH, True):
        return ToolResult(ok=False, content=phrase("email.tools.bench.not_here"))
    port, refused = _port(ctx)
    if refused is not None:
        return refused
    m = await port.get(args.mail.strip().strip("[]"))
    if m is None:
        return ToolResult(ok=False, content=phrase("email.tools.not_found"))
    names = [a.name for a in m.attachments]
    if not names:
        return ToolResult(ok=False, content=phrase("email.tools.bench.none"))
    index = piece_index(names, args.piece)
    if index is None:
        return ToolResult(ok=False, content=phrase("email.tools.bench.which", files=", ".join(
            f"{i}. {inert(n, 80)}" for i, n in enumerate(names[:20], 1))))
    if m.attachments[index].size > MAX_PLACED_BYTES:
        return ToolResult(ok=False, content=phrase("email.tools.bench.too_big", most=size_text(MAX_PLACED_BYTES)))
    try:
        got = await port.file(m.ref, str(index))
    except FileNotFoundError:
        return ToolResult(ok=False, content=phrase("email.tools.bench.gone"))
    except (OSError, RuntimeError, ValueError):
        return ToolResult(ok=False, content=phrase("email.tools.bench.unreachable"))
    if len(got.data) > MAX_PLACED_BYTES:
        return ToolResult(ok=False, content=phrase("email.tools.bench.too_big", most=size_text(MAX_PLACED_BYTES)))
    bench.touch(person, ctx.frame.now)
    try:
        # qui l'a envoyée : l'oublier vide l'établi où elle a été posée (ADR 0335)
        rel = await bench.put(person, got.name or names[index], got.data,
                              subjects=tuple(h for h in (c.address_handle(m.address),) if h))
    except (OSError, ValueError) as exc:  # hors de l'établi, établi plein (``WorkshopFull`` est une ValueError)
        return ToolResult(ok=False, content=phrase("email.tools.bench.refused", error=inert(localized(str(exc)), 300)))
    placed = phrase("email.tools.bench.placed", path=inert(rel, 300), size=size_text(len(got.data)))
    note = bench_c.executable_note(got.name or names[index], got.data)
    return placed + ("\n" + note if note else "")


def _asker(ctx: Any) -> tuple[str, ...]:
    """La personne à qui elle parlait en l'écrivant (le résumé peut la citer)."""
    ep = ctx.frame.episode
    target = ep.target if ep is not None else ""
    return (target,) if target and is_identifiable(target) and not is_work_target(target) else ()


def copies(given: str, extra: str, *, besides: str, own: tuple[str, ...]) -> str:
    """La copie d'un mail : ce qu'elle y a écrit, tel quel (une entrée qui n'est pas une adresse est refusée en la
    nommant, jamais écartée : ADR 0339), puis chaque adresse d'``extra`` (« répondre à tous ») qui n'y est pas déjà, ni
    parmi les destinataires (``besides``), ni une de ses boîtes."""
    taken = {a for _, a in addresses(f"{given},{besides}")} | {a.lower() for a in own}
    added = []
    for name, address in addresses(extra):
        if address not in taken:
            taken.add(address)
            added.append(address_text(name, address))
    return ", ".join(t for t in (given.strip(), *added) if t)


async def _whole(port: Any, m: Any) -> Any:
    """Le mail entier : tel qu'il est gardé ici, ou relu sur le serveur s'il ne l'est qu'en partie ; ``None`` si le
    serveur ne le rend pas (un transfert ne part jamais coupé)."""
    if m.complete:
        return m
    try:
        found = await port.document(m.ref)
    except (OSError, RuntimeError, ValueError):  # une erreur IMAP est une OSError ou une ImapError
        return None
    return found if found is not None and found.complete else None


@EMAIL.tool("email_draft", acts=True, description=phrase("email.tools.draft.description"),
            label=phrase("email.tools.draft.label"), args=DraftArgs,
            bundle=BUNDLE, episodes=EPISODES, max_calls_per_episode=2, owner_only=True, owned=owns_a_box_to_prepare)
async def email_draft(args: DraftArgs, ctx: Any) -> Any:
    port, refused = _port(ctx, SHARE_PREPARE)
    if refused is not None:
        return refused
    ref = args.mail.strip().strip("[]")
    if args.forward and not ref:
        return ToolResult(ok=False, content=phrase("email.tools.draft.forward_which"))
    parent = await port.get(ref) if ref else None
    # un mail parti de sa boîte (« Partis récemment ») : elle y donne suite, dans son fil, à ses destinataires
    followed = port.sent_mail(ref) if ref and parent is None and not args.forward else None
    if ref and parent is None and followed is None:
        return ToolResult(ok=False, content=phrase("email.tools.not_found"))
    since: int | None = None  # au travail : la demande qu'elle remplit (son seq), relue au moment de proposer
    # un transfert n'est pas une réponse : ni un brouillon de réponse qui attend, ni une réponse partie ne l'arrêtent
    replying = parent is not None and not args.forward
    if replying:
        ref = parent.ref
        s = ctx.frame.state("email")
        waiting = [d for d in s.drafts.values() if d.mail == ref and d.state == WAITING]
        if waiting:
            return ToolResult(ok=False, content=phrase("email.tools.draft.waiting",
                                                       who=approver_name(ctx.frame, waiting[0].account)))
        # au travail, une réponse partie entre-temps (à la main, pendant qu'elle écrivait) rend la sienne sans objet ;
        # une nouvelle demande d'après la rouvre. En conversation, la personne demande elle-même : elle décide.
        ask = s.asked.get(ref)
        episode = ctx.frame.episode
        if episode is not None and episode.kind == Kind.TASK:
            since = ask.seq if ask is not None else 0
            if answered(s, ref, since):
                return ToolResult(ok=False, content=phrase("email.tools.draft.answered"))
    earlier = parent if parent is not None else followed
    key = args.account or (earlier.account if earlier is not None else "")
    accounts = port.accounts()
    info = next((a for a in accounts if a.key == key), None) if key or earlier is not None \
        else next((a for a in accounts if a.can_send), None)
    if info is None:
        return ToolResult(ok=False, content=phrase("email.tools.draft.unknown_box") if key else
                          phrase("email.tools.draft.no_box"))
    to, cc = args.to.strip(), args.cc.strip()
    if replying:
        own = tuple(a.address for a in accounts)
        first, others = reply_recipients(parent, own, everyone=args.reply_all)
        if not to:
            to = first
        elif args.reply_all:  # « à tous », adressé à quelqu'un d'autre : l'expéditeur est de « tous », en copie
            others = ", ".join(x for x in (first, others) if x)
        cc = copies(cc, others, besides=to, own=own)
    elif followed is not None and not to:  # la même conversation : ses destinataires, copies comprises
        to = followed.to
        cc = copies(cc, followed.cc, besides=to, own=tuple(a.address for a in accounts))
    if parent is not None and args.forward:
        subject = args.subject or forward_subject(parent.subject)
        if not to:
            return ToolResult(ok=False, content=phrase("email.tools.draft.forward_to"))
    else:
        subject = args.subject or (reply_subject(earlier.subject) if earlier is not None else "")
    if not to or not subject:
        return ToolResult(ok=False, content=phrase("email.tools.draft.incomplete"))
    # récrit par l'autrice de sa boîte, s'il y en a une (ADR 0124) : ce qu'elle a écrit, dans les codes de ce flux
    about = f"{inert(parent.sender, 120)} — {inert(parent.subject, 200)}\n{cite(parent.body, 2000)}" if parent else \
        f"{inert(followed.to, 120)} — {inert(followed.subject, 200)}\n{cite(followed.body, 2000)}" if followed else ""
    body = await flows.written(ctx, flows.mail(info.key), args.body, about)
    left_out: tuple[str, ...] = ()
    if parent is not None and args.forward:
        # le mail entier, cité sous son texte ; ses pièces ne le suivent pas : elle ne renvoie jamais une pièce reçue
        # (ADR 0106), et le mail transféré le dit
        original = await _whole(port, parent)
        if original is None:
            return ToolResult(ok=False, content=phrase("email.tools.draft.forward_partial"))
        left_out = tuple(inert(a.name, 80) for a in original.attachments)
        body = forwarded_text(original, body, phrase("mail.forward_left_out", files=", ".join(left_out))
                              if left_out else "")
    draft = port.save_draft(Draft(id="", account=info.key, to=to, subject=subject, body=body, cc=cc,
                                  reply_to=ref if replying else followed.ref if followed is not None else "",
                                  quote=args.quote and replying))
    shown = port.preview(draft.id)
    # un passage à compléter n'empêche pas de proposer (on le remplira) ; tout autre blocage, si
    if shown is None or (shown.blocked and not to_fill(draft.body, draft.subject, shown.text)):
        port.discard_draft(draft.id)
        return ToolResult(ok=False, content=phrase("email.tools.draft.blocked",
                                                   why=shown.blocked if shown else phrase("email.tools.draft.error")))
    p = params_of(ctx.frame)
    # la ligne de sa boîte (ADR 0132, 0134) : il ne part seul que si chaque destinataire le permet, et jamais avec
    # un passage à compléter
    rule = mail_rule_for_all(p.canaux, info.key, (a for _, a in addresses(f"{to},{cc}")))
    # ce qu'elle prépare pour qui n'a qu'un partage « lire et préparer » attend toujours l'accord du propriétaire
    needs_approval = mail_send(rule) != "seule" or bool(shown.blocked) or owner_must_approve(ctx.frame, info.key)
    about = tuple(dict.fromkeys((*_asker(ctx), *(c.address_handle(a) for _, a in addresses(to)[:3]))))
    what = localized(f"Répondre à {inert(to, 200)}" if replying or followed is not None else
                     f"Transférer à {inert(to, 200)}" if args.forward else f"Écrire à {inert(to, 200)}")
    box = localized(f"boîte « {inert(info.name, 60)} »")
    summary = f"{what} ({box}, {localized(voice_word(info.voice))}){COLON}{quoted(inert(subject, 200))}"
    # un transfert est un mail neuf : il ne répond pas au mail qu'il cite
    payload = {"draft": draft.id, "account": info.key, "mail": ref if replying else "", "_apercu": shown.digest}
    if needs_approval and (handle := approver_of(ctx.frame, info.key)):
        payload[rt.DECIDER] = handle  # la boîte d'une personne : sa carte d'accord, dans son chat (ADR 0185)
    # … et toujours pas de réponse partie au moment même de proposer : l'autrice de sa boîte a pu prendre quelques
    # secondes, le temps qu'on réponde à la main
    still = None if since is None else Guard(
        "pas encore répondu", predicate=lambda view, r=ref, n=since: view.get(c.ANSWERED(r)) <= n)
    try:
        await ctx.propose(rt.EFFECT_PROPOSED.draft(
            capability=c.SEND, owner=c.OWNER, args_json=json.dumps(payload, ensure_ascii=False, sort_keys=True),
            summary=Content.of(summary[:400], level=int(Sensitivity.PERSONAL)), approval=needs_approval,
            context="email", about=about), guard=still)
    except Superseded:
        port.discard_draft(draft.id)  # rien n'a été proposé : son brouillon ne sert plus
        if still is None or still.predicate is None or still.predicate(ctx.mind.frame().view):
            raise  # c'est la garde de l'épisode qui a cédé
        return ToolResult(ok=False, content=phrase("email.tools.draft.answered"))
    who = approver_name(ctx.frame, info.key)
    after = phrase("email.tools.draft.proposed", who=who) if needs_approval else \
        phrase("email.tools.draft.queued")
    if shown.blocked:
        after += phrase("email.tools.draft.to_fill", who=who)
    if left_out:
        after += "\n" + phrase("email.tools.draft.left_out", files=", ".join(left_out), who=who)
    # un brouillon préparé prouve qu'une exécution a produit (ADR 0104)
    head = [phrase("email.header.from", who=shown.sender), phrase("email.header.to", who=shown.to)]
    if shown.cc:
        head.append(phrase("email.header.cc", who=shown.cc))
    return ToolResult(content="\n".join((after, phrase("email.tools.draft.would_go"), *head,
                                         phrase("email.header.subject", subject=shown.subject), "",
                                         shown.text[:3000])), proof=True)


# ── Ranger ────────────────────────────────────────────────────────────────


def _may_tidy(frame: Frame) -> bool:
    """Ranger ici : ce que ses droits laissent de cet outil qui agit (la règle de la porte d'offre, revérifiée à
    l'exécution) ; elle seule, avec sa boîte, ou dans une de ses tâches de courrier."""
    return here_allowed(frame, BUNDLE, "email_tidy", acts=True,
                        tasks=lambda target: (task_of(target) or ("", ""))[0] == EMAIL.name)


def _path(name: str) -> tuple[str, ...]:
    """Le chemin d'un dossier, quel que soit le séparateur du serveur (« / » ou « . ») : sans casse ni blancs."""
    return tuple(p.strip().casefold() for p in re.split(r"[./]", name) if p.strip())


def _folder_named(folders: list[Any], wanted: str) -> Any:
    """Le dossier demandé : par son nom sur le serveur, sinon par son nom ou son libellé (« Archives ») sans tenir
    compte de la casse, sinon par son chemin (« Factures/EDF » pour « INBOX.Factures.EDF ») ; ``None`` s'il n'existe
    pas dans cette boîte."""
    exact = next((f for f in folders if f.name == wanted), None)
    if exact is not None:
        return exact
    folded = wanted.casefold()
    found = next((f for f in folders if folded in (f.name.casefold(), f.label.casefold())), None)
    if found is not None or not _path(wanted):
        return found
    return next((f for f in folders if _path(wanted) in (_path(f.name), _path(f.label))), None)


def _folders_line(account: str, folders: list[Any]) -> str:
    """Les dossiers d'une boîte (leur libellé et leur nom sur le serveur) : où l'on peut ranger."""
    named = [inert(f.name, 80) if f.label == f.name else
             phrase("email.tools.tidy.folder_named", label=inert(f.label, 60), name=inert(f.name, 80))
             for f in folders]
    return phrase("email.tools.tidy.folders", account=account,
                  folders=", ".join(named) or phrase("email.tools.tidy.no_folders"))


def _refusal(why: Exception | str) -> str:
    """Ce que le serveur a répondu, dit comme une donnée (une réponse IMAP peut porter ce qu'elle veut)."""
    text = why if isinstance(why, str) else str(why) or type(why).__name__
    return phrase("email.tools.tidy.refused", why=inert(localized(text), 200))


async def _gesture(port: Any, ref: str, action: str) -> None:
    """Un drapeau sur un mail, sur le serveur (ce qui le change de dossier passe par ``move_many``). Jamais de
    suppression définitive : ``port.delete`` n'est pas un geste d'elle."""
    if action == "unread":
        await port.set_flags(ref, seen=False)
    elif action in ("flag", "unflag"):
        await port.set_flags(ref, flagged=action == "flag")
    else:
        raise ValueError(f"geste inconnu : {action}")


@EMAIL.tool("email_tidy", acts=True, description=phrase("email.tools.tidy.description"),
            label=phrase("email.tools.tidy.label"), args=TidyArgs,
            bundle=BUNDLE, episodes=EPISODES, max_calls_per_episode=6, owner_only=True, owned=owns_a_box_to_use)
async def email_tidy(args: TidyArgs, ctx: Any) -> Any:
    port, refused = _port(ctx, SHARE_USE)
    if refused is not None:
        return refused
    if not _may_tidy(ctx.frame):
        return ToolResult(ok=False, content=phrase("email.tools.tidy.not_here"))
    action, wanted = args.action, args.folder.strip()
    if action == "move" and not wanted:
        return ToolResult(ok=False, content=phrase("email.tools.tidy.which_folder"))
    mails: dict[str, Any] = {}
    missing: list[str] = []
    for given in dict.fromkeys(r.strip().strip("[]").strip() for r in args.mails):
        m = await port.get(given) if given else None
        if m is not None:
            mails.setdefault(m.ref, m)
        elif given:
            missing.append(phrase("email.tools.tidy.sent", ref=inert(given, 200)) if port.sent_mail(given) is not None
                           else phrase("email.tools.tidy.not_found", ref=inert(given, 200)))
    boxes: dict[str, list[Any]] = {}
    outcome: dict[str, tuple[str, str]] = {}  # réf → (ce qui en est dit, ce que ça a donné)
    targets: dict[str, str] = {}
    lost: set[str] = set()  # les boîtes où le dossier demandé n'existe pas
    made: list[str] = []  # ce qu'elle a créé, ou pas pu créer (ADR 0248)
    created = False
    named: dict[str, str] = {}  # par boîte, le dossier tel que le serveur l'a nommé (« INBOX.Factures.EDF »)
    todo: list[Any] = []
    already = family("email.tools.tidy.already")
    for m in mails.values():
        if m.account not in boxes:
            boxes[m.account] = port.folders(m.account)
            if action == "move" and args.create and _folder_named(boxes[m.account], wanted) is None:
                # le dossier qu'elle a dit de créer, une fois par boîte ; un refus vaut pour chacun de ses mails
                try:
                    name = await port.create_folder(m.account, wanted)
                except (OSError, RuntimeError, ValueError) as exc:  # une erreur IMAP est une OSError ou une ImapError
                    made.append(phrase("email.tools.tidy.not_created", folder=inert(wanted, 80), account=m.account,
                                       why=inert(localized(str(exc)), 200) or type(exc).__name__))
                else:
                    existed = any(f.name == name for f in boxes[m.account])
                    boxes[m.account] = port.folders(m.account)
                    named[m.account] = name
                    if not existed:
                        created = True
                        made.append(phrase("email.tools.tidy.created", folder=inert(name, 80), account=m.account))
        folders = boxes[m.account]
        role = next((f.role for f in folders if f.name == m.folder), "")
        if action == "move":
            target = _folder_named(folders, named.get(m.account, wanted))
            if target is None:
                lost.add(m.account)
                outcome[m.ref] = (phrase("email.tools.tidy.unknown_folder", folder=inert(wanted, 80)), REFUSED)
                continue
            targets[m.ref] = target.name
        there = {"read": m.seen, "unread": not m.seen, "flag": m.flagged, "unflag": not m.flagged,
                 "archive": role == "archive", "trash": role == "trash", "move": targets.get(m.ref) == m.folder}
        if there[action]:
            outcome[m.ref] = (already[action], ALREADY)
        else:
            todo.append(m)
    done = family("email.tools.tidy.done")
    if action == "read" and todo:
        # par lot : une session par boîte et par dossier ; ce que le serveur n'a pas pris se relit dans le cache
        try:
            await port.mark_seen([m.ref for m in todo])
        except (OSError, RuntimeError, ValueError) as exc:  # une erreur IMAP est une OSError ou une ImapError
            outcome.update((m.ref, (_refusal(exc), REFUSED)) for m in todo)
        else:
            for m in todo:
                now = await port.get(m.ref)
                outcome[m.ref] = (done["read"], DONE) if now is not None and now.seen else \
                    (phrase("email.tools.tidy.missed"), REFUSED)
    elif action in ("archive", "trash", "move"):
        # par lot : une session par boîte (ADR 0302), un appel par dossier d'arrivée
        groups: dict[str, list[Any]] = {}
        for m in todo:
            groups.setdefault(targets.get(m.ref, ""), []).append(m)
        for target, group in groups.items():
            try:
                moved = await port.move_many([m.ref for m in group], folder=target,
                                             role="" if action == "move" else action)
            except (OSError, RuntimeError, ValueError) as exc:
                outcome.update((m.ref, (_refusal(exc), REFUSED)) for m in group)
                continue
            for m in group:
                where = moved.done.get(m.ref)
                if where is None:
                    outcome[m.ref] = (_refusal(moved.refused.get(m.ref, "")), REFUSED)
                else:
                    into = phrase("email.tools.tidy.into", folder=inert(where, 80)) if where else ""
                    outcome[m.ref] = (done[action] + into, DONE)
    else:
        for m in todo:
            try:
                await _gesture(port, m.ref, action)
            except (OSError, RuntimeError, ValueError) as exc:
                outcome[m.ref] = (_refusal(exc), REFUSED)
                continue
            outcome[m.ref] = (done[action], DONE)
    # elle n'en parlera plus : un mail qu'elle avait remarqué et pas lu, lu ou rangé par elle (``by`` vide)
    state, how, who = ctx.frame.state("email"), TIDY_HOW.get(action, ""), keepers(ctx.frame)
    quiet, lines = [], []
    for m in mails.values():
        said, result = outcome[m.ref]
        seen = state.mails.get(m.ref)
        if how and result != REFUSED and seen is not None and not seen.read:
            quiet.append(READ.draft(mail=m.ref, how=how))
        # ce que personne n'avait encore ouvert sur le serveur : elle le sait, et en fait ce qu'elle veut
        unseen = phrase("email.tools.tidy.unseen", who=who) if how and result == DONE and not m.seen else ""
        lines.append(phrase("email.tools.tidy.line", ref=m.ref, sender=inert(m.sender, 200),
                            subject=inert(m.subject, 200), outcome=said, unseen=unseen))
    if quiet:
        await ctx.emit(*quiet)
    lines += missing
    lines += made
    lines += [_folders_line(account, boxes[account]) for account in sorted(lost)]
    results = [result for _, result in outcome.values()]
    # ranger prouve qu'une exécution a produit, quand un mail a changé (ADR 0104)
    # ranger, ou créer le dossier où ranger, prouve qu'une exécution a produit (ADR 0104)
    return ToolResult(ok=any(r != REFUSED for r in results), content="\n".join((phrase("email.tools.data"), *lines)),
                      proof=DONE in results or created)


# ── Ce qui part ───────────────────────────────────────────────────────────


def preview(args: Mapping[str, Any], ports: Mapping[str, Any]) -> Preview | None:
    """Exactement ce qui partirait (l'en-tête, le texte avec sa signature et sa citation). Un mail ne part que d'un
    brouillon, dont l'empreinte est celle qu'on approuve : une proposition sans brouillon est bloquée."""
    port = ports.get("mail")
    if port is None:
        return None
    draft_id = str(args.get("draft") or "")
    if not draft_id:
        return Preview(localized("(proposition sans brouillon)"), "", blocked=localized("proposition sans brouillon"))
    shown = port.preview(draft_id)
    draft = port.draft(draft_id)
    if shown is None or draft is None:
        return Preview(localized("(ce brouillon n'existe plus)"), "", blocked=localized("ce brouillon n'existe plus"))
    if draft.state != "brouillon":
        return Preview(localized("(ce brouillon n'est plus à envoyer)"), shown.digest,
                       blocked=localized("il est déjà parti ou abandonné"))
    head = [either("De : ", "From: ") + shown.sender, either("À : ", "To: ") + shown.to]
    head += [either("Cc : ", "Cc: ") + shown.cc] if shown.cc else []
    head.append(either("Objet : ", "Subject: ") + shown.subject)
    if draft.edited_by:
        head.append(localized(f"(retouché par {draft.edited_by})"))
    return Preview("\n".join(head) + "\n\n" + shown.text, shown.digest, shown.blocked)


@EMAIL.capability("send", description="Envoyer un mail (un brouillon, après accord).", preview=preview)
async def send(args: Mapping[str, Any], context: str, ports: Mapping[str, Any]) -> tuple[bool, str]:
    port = ports.get("mail")
    if port is None:
        return False, "pas de boîte aux lettres"
    draft_id = str(args.get("draft") or "")
    if not draft_id:  # rien ne part sans le brouillon et l'empreinte qu'on a approuvés
        return False, "pas de brouillon"
    try:
        sent = await port.send_draft(draft_id, digest=str(args.get("_apercu") or ""))
    except (OSError, RuntimeError, ValueError) as exc:  # une erreur SMTP est une OSError
        return False, localized(str(exc))[:300] or type(exc).__name__
    gone = port.sent_mail(sent)
    refused = ", ".join(gone.refused) if gone is not None else ""
    return True, f"envoyé ({sent})" + (phrase("email.refused_recipients", who=whole(refused, 300)) if refused else "")


@EMAIL.effect(rt.EFFECT_EXECUTED)
async def _gone(ev: Any, ports: Mapping[str, Any]) -> list[Any] | None:
    """Son brouillon est parti : elle le sait (retouché par son opérateur, ou tel qu'elle l'avait écrit)."""
    frame_of, port = ports.get("frame"), ports.get("mail")
    if frame_of is None or port is None or not ev.data.ok:
        return None
    frame = frame_of()
    seen = frame.state("email").drafts.get(ev.data.proposal)
    draft = port.draft(seen.draft) if seen is not None and seen.draft else None
    if draft is None or not draft.sent_id:
        return None
    edited = bool(draft.edited_by)
    first = next(iter(addresses(draft.to)), ("", ""))
    who = first[0] or first[1] or draft.to
    gone = port.sent_mail(draft.sent_id)
    refused = tuple(gone.refused) if gone is not None else ()
    summary = phrase("email.tools.sent", who=inert(who, 120), subject=inert(draft.subject, 200),
                     edited=phrase("email.tools.edited", name=keeper_name(frame, draft.edited_by)) if edited else "")
    if refused:  # parti pour les autres : elle sait chez qui il n'est pas arrivé (ADR 0339)
        summary += phrase("email.refused_recipients", who=inert(", ".join(refused), 200))
    return [c.SENT.draft(
        source="email", kind=c.SENT_KIND, summary=Content.of(summary[:400], level=int(Sensitivity.PERSONAL)),
        pertinence=0.55 if edited or refused else 0.35, sensitivity=int(Sensitivity.PERSONAL), bundle=BUNDLE,
        mail=draft.sent_id, to=whole(draft.to, 200), address=first[1], by=seen.by if seen is not None else "",
        in_reply_to=draft.reply_to, account=draft.account, draft=draft.id, edited=edited,
        about=tuple(h for h in (c.address_handle(first[1]),) if h), dedupe_key=f"sent:{draft.sent_id}",
        refused=refused)]

