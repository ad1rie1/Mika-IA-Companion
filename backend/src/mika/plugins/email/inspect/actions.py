"""Ce qu'un opérateur fait depuis le courrier : écrire, répondre, relever,
ranger. Un mail écrit ici part **tout de suite** de sa boîte (c'est
l'opérateur qui décide : pas d'accord à demander) et **elle le sait** :
``email.sent`` est un signal que son attention remarque, sa boîte le lui
montre deux jours, et une réponse à ce mail lui est présentée comme telle."""

from __future__ import annotations

import dataclasses
import difflib
import email.utils
import re
from collections.abc import Sequence
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, ValidationError

from mika.contracts import email as c
from mika.contracts import identity as identity_c
from mika.kernel import forms
from mika.kernel.events import Content
from mika.kernel.forms import Knob
from mika.kernel.frame import Frame
from mika.kernel.inspect import Ref, plural
from mika.kernel.language import COLON, SEMICOLON
from mika.kernel.operate import Decision, Done, Refused
from mika.kernel.translate import localized
from mika.plugins.email import BUNDLE, EMAIL, POLL_ASKED, READ, WAITING, EmailState, keeper_name
from mika.plugins.email.inspect.common import (
    SECTION,
    WRITE_TITLE,
    can_send,
    clip,
    mail_key,
    ready,
    resolve,
    unread,
    view_link,
)
from mika.plugins.email.inspect.mail import apply, read_draft
from mika.ports.mail import (
    PIECE_MAX,
    PIECES_MAX,
    PIECES_TOTAL_MAX,
    RECIPIENTS_TEXT_MAX,
    File,
    Moved,
    addresses,
    recipients_problem,
    whole,
)
from mika.ports.preprocess import inert
from mika.vocab.access import SELF
from mika.vocab.people import is_identifiable
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity

#: les champs d'un envoi, tels que son formulaire les nomme
FIELD_WORDS = {"to": "À", "cc": "Copie", "bcc": "Copie cachée"}
NOT_READY = "Aucune boîte ne peut envoyer : elle n'est pas configurée (Courrier › Paramètres)."
#: une sorte de fichier qu'un envoi annonce telle quelle : rien de ce qu'un en-tête interpréterait
_MIME = re.compile(r"[a-z0-9][a-z0-9.+-]*/[a-z0-9][a-z0-9.+-]*")
#: la sorte d'un fichier qu'on n'annonce pas, ou qui se prendrait pour une structure du mail
_OPAQUE = "application/octet-stream"
#: l'aide des copies cachées, sur chaque formulaire qui en a
_BCC_HELP = "Elles reçoivent le mail sans que les autres le voient. Seule la copie rangée dans « Envoyés » les garde."


class WriteArgs(BaseModel):
    account: Annotated[str | None, Knob(label="Depuis", widget="select", advanced=False,
                                        help="La boîte d'où il part (vide : la première qui peut envoyer).")] = None
    to: Annotated[str, Knob(label="À", help="Une adresse, ou « Nom <adresse> » ; plusieurs, séparées par des "
                                            "virgules.", advanced=False)] = \
        Field(min_length=3, max_length=RECIPIENTS_TEXT_MAX)
    cc: Annotated[str, Knob(label="Copie", advanced=False)] = Field(default="", max_length=RECIPIENTS_TEXT_MAX)
    bcc: Annotated[str, Knob(label="Copie cachée", advanced=False, help=_BCC_HELP)] = \
        Field(default="", max_length=RECIPIENTS_TEXT_MAX)
    subject: Annotated[str, Knob(label="Objet", advanced=False)] = Field(min_length=1, max_length=200)
    body: Annotated[str, Knob(label="Message", widget="textarea", advanced=False,
                              help="Sans signature : celle de la boîte est ajoutée.")] = \
        Field(min_length=1, max_length=20_000)


class ReplyArgs(BaseModel):
    to: Annotated[str, Knob(label="À", advanced=False)] = Field(min_length=3, max_length=RECIPIENTS_TEXT_MAX)
    cc: Annotated[str, Knob(label="Copie", advanced=False)] = Field(default="", max_length=RECIPIENTS_TEXT_MAX)
    bcc: Annotated[str, Knob(label="Copie cachée", advanced=False, help=_BCC_HELP)] = \
        Field(default="", max_length=RECIPIENTS_TEXT_MAX)
    subject: Annotated[str, Knob(label="Objet", advanced=False)] = Field(min_length=1, max_length=200)
    body: Annotated[str, Knob(label="Message", widget="textarea", advanced=False,
                              help="Sans signature : celle de la boîte est ajoutée.")] = \
        Field(min_length=1, max_length=20_000)
    quote: Annotated[bool, Knob(label="Citer le mail auquel tu réponds", advanced=False)] = True
    #: le mail auquel on répond : posé par la fiche, jamais tapé
    reply_to: Annotated[str, Knob(label="En réponse à", widget="hidden")] = Field(default="", max_length=500)


class NoArgs(BaseModel):
    pass


class ForwardArgs(BaseModel):
    original: Annotated[str, Knob(label="Message original", widget="hidden")] = Field(min_length=1, max_length=500)
    to: Annotated[str, Knob(label="À", advanced=False)] = Field(min_length=3, max_length=RECIPIENTS_TEXT_MAX)
    cc: Annotated[str, Knob(label="Copie", advanced=False)] = Field(default="", max_length=RECIPIENTS_TEXT_MAX)
    bcc: Annotated[str, Knob(label="Copie cachée", advanced=False, help=_BCC_HELP)] = \
        Field(default="", max_length=RECIPIENTS_TEXT_MAX)
    subject: Annotated[str, Knob(label="Objet", advanced=False)] = Field(min_length=1, max_length=200)
    body: Annotated[str, Knob(label="Message d'accompagnement", widget="textarea", advanced=False,
                              help="Le message original complet est ajouté après ton texte.")] = Field(default="", max_length=20_000)
    attachments: Annotated[bool, Knob(label="Joindre les pièces jointes du message original", advanced=False)] = True


class FolderArgs(BaseModel):
    compte: Annotated[str, Knob(label="Boîte", widget="hidden")] = Field(default="", max_length=40)
    dossier: Annotated[str, Knob(label="Dossier", widget="hidden")] = Field(default="INBOX", max_length=300)


#: ce qu'on fait des mails cochés dans la liste (sur le serveur) ; jamais de suppression définitive d'un coup
GESTURES = (("lu", "Marquer lu"), ("non_lu", "Marquer non lu"), ("archiver", "Archiver"), ("suivre", "Suivre"),
            ("ne_plus_suivre", "Ne plus suivre"), ("corbeille", "Corbeille"))
#: au plus autant de mails rangés d'un coup (une page de la boîte en compte douze)
TIDY_MAX = 100
#: les gestes qui sortent les mails de leur dossier, en une session par boîte (ADR 0302) : le rôle du dossier
#: d'arrivée (vide : ``dossier``), et ce qu'elle en sait. « deplacer » sert à l'API par personne : la barre de la
#: console (``GESTURES``) n'a pas où choisir un dossier
MOVES = {"archiver": ("archive", "archivé"), "corbeille": ("trash", "corbeille"), "deplacer": ("", "déplacé")}
_TIDY_CHOICES = (*GESTURES, ("deplacer", "Déplacer dans un dossier"))


class TidyArgs(BaseModel):
    mails: Annotated[tuple[str, ...], Knob(label="Mails", advanced=False,
                                           help="Ceux qu'on a cochés dans la liste (une clé par ligne).")] = \
        Field(min_length=1, max_length=TIDY_MAX)
    geste: Annotated[Literal["lu", "non_lu", "archiver", "suivre", "ne_plus_suivre", "corbeille", "deplacer"],
                     Knob(label="Geste", choices=_TIDY_CHOICES, advanced=False)] = "lu"
    dossier: Annotated[str, Knob(label="Dossier", help="Pour « deplacer » : un dossier de leur boîte.")] = \
        Field("", max_length=300)


def _check(to: str, cc: str, bcc: str) -> None:
    """Chaque destinataire est une adresse : une entrée qui n'en est pas une (« paul » dans « lea@x.fr, paul ») est
    refusée en la nommant, jamais écartée en silence ; au plus ``RECIPIENTS_MAX`` adresses par champ (ADR 0339)."""
    bad = {"to": "une adresse, comme nom@exemple.fr"} if not addresses(to) else {}
    for name, field in (("to", to), ("cc", cc), ("bcc", bcc)):
        problem = recipients_problem(field)
        if problem:
            bad[name] = problem
    if bad:
        said = SEMICOLON.join(f"{localized(FIELD_WORDS[k])}{COLON}{localized(v)}" for k, v in bad.items())
        raise Refused(localized(f"Adresse invalide : {said}"), bad)


def _megabytes(size: int) -> str:
    return f"{size // (1024 * 1024)} Mo"


def _mime(raw: str) -> str:
    """La sorte qu'une pièce annonce, sans ses paramètres ; une sorte illisible, ou une structure de mail
    (``multipart/``, ``message/``), part en ``application/octet-stream`` : elle est un fichier parmi d'autres."""
    base = str(raw or "").split(";", 1)[0].strip().lower()
    return base if _MIME.fullmatch(base) and not base.startswith(("multipart/", "message/")) else _OPAQUE


def _pieces(given: Sequence[File]) -> tuple[File, ...]:
    """Ce que ce geste joint au mail (ADR 0214), prêt à partir, ou refusé ici, d'où que le geste vienne : un nom sans
    dossier, une sorte sûre, 25 Mo par pièce (ce que le courrier garde d'une pièce, ADR 0172), et un mail qui tient en
    mémoire le temps de partir."""
    if len(given) > PIECES_MAX:
        raise Refused(f"Un mail porte au plus {PIECES_MAX} pièces.", {"files": f"{PIECES_MAX} au plus"})
    out = []
    for got in given:
        name = forms.safe_name(got.name) or "piece-jointe"
        if len(got.data) > PIECE_MAX:
            raise Refused(f"« {clip(name)} » est trop grosse : {_megabytes(PIECE_MAX)} par pièce.",
                          {"files": f"{_megabytes(PIECE_MAX)} par pièce"})
        out.append(File(name, _mime(got.mime), got.data))
    if sum(len(f.data) for f in out) > PIECES_TOTAL_MAX:
        raise Refused(f"Ces pièces sont trop lourdes pour un seul mail : {_megabytes(PIECES_TOTAL_MAX)} en tout.",
                      {"files": f"{_megabytes(PIECES_TOTAL_MAX)} en tout"})
    return tuple(out)


#: à partir de cette ressemblance, une réponse reprend un de ses brouillons (comme Teams, ``SIMILAR``)
HER_WORDS = 0.5


async def _send(frame: Frame, ctx: Any, args: Any, *, account: str = "", reply_to: str = "",
                quote: bool = False, original: str = "", hers: bool = False) -> Done:
    port = ctx.ports.get("mail")
    if not can_send(port):
        raise Refused(NOT_READY)
    _check(args.to, args.cc, args.bcc)
    files = _pieces(ctx.files)
    try:
        if original:
            mail_id = await port.forward(original, args.to, args.subject, args.body, cc=args.cc,
                                         by=ctx.by, attachments=args.attachments, bcc=args.bcc, files=files)
        else:
            mail_id = await port.send(args.to, args.subject, args.body, reply_to, by=ctx.by, account=account,
                                     cc=args.cc, quote=quote, bcc=args.bcc, files=files)
    except (OSError, RuntimeError, ValueError) as exc:  # une erreur SMTP est une OSError
        raise Refused(f"L'envoi a échoué : {exc}"[:300]) from None
    gone = port.sent_mail(mail_id)
    refused = tuple(gone.refused) if gone is not None else ()
    # une copie cachée refusée se dit ici, à qui envoie, et nulle part ailleurs : ni l'envoi, ni sa vie (ADR 0214)
    hidden = port.refused_hidden(mail_id)
    who = keeper_name(frame, ctx.by)
    summary = phrase("email.operator_sent", who=f"{who[:1].upper()}{who[1:]}", to=inert(whole(args.to, 200), 200),
                     subject=inert(args.subject, 200))
    if refused:  # parti pour les autres : elle sait chez qui il n'est pas arrivé (ADR 0339)
        summary += phrase("email.refused_recipients", who=inert(", ".join(refused), 200))
    first = email.utils.parseaddr(args.to)[1].lower()
    draft = c.SENT.draft(source="email", kind=c.SENT_KIND, summary=Content.of(summary[:400],
                         level=int(Sensitivity.PERSONAL)), pertinence=0.5, sensitivity=int(Sensitivity.PERSONAL),
                         bundle=BUNDLE, mail=mail_id, to=whole(args.to, 200), address=first, by=ctx.by,
                         in_reply_to=reply_to, account=gone.account if gone is not None else account,
                         about=tuple(h for h in (c.address_handle(first),) if h), dedupe_key=f"sent:{mail_id}",
                         refused=refused)
    # ses mots à elle (un brouillon repris) ne disent rien de ce que la personne écrit aux autres (ADR 0365)
    wrote = () if hers else _wrote(frame, port, ctx.by, gone.account if gone is not None else account, mail_id,
                                   (args.to, args.cc, args.bcc))
    joined = f", avec {len(files)} pièce{'s' if len(files) > 1 else ''} jointe{'s' if len(files) > 1 else ''}" if files else ""
    go = Ref.subject("mail", mail_key(mail_id), clip(args.subject))
    hidden_said = f" Copie cachée refusée par le serveur d'envoi, non parvenue : {whole(', '.join(hidden), 300)}." \
        if hidden else ""
    if refused:
        return Done(drafts=(draft, *wrote), tone="warn", go=go,
                    message=f"Envoyé, mais le serveur d'envoi l'a refusé pour {whole(', '.join(refused), 300)} : il ne "
                            f"leur est pas parvenu. Parti pour les autres{joined}. Elle le sait.{hidden_said}")
    if hidden:
        return Done(drafts=(draft, *wrote), tone="warn", go=go,
                    message=f"Envoyé à {whole(args.to, 300)}{joined}. Elle le sait.{hidden_said}")
    return Done(drafts=(draft, *wrote), message=f"Envoyé à {whole(args.to, 300)}{joined}. Elle le sait.", go=go)


def _wrote(frame: Frame, port: Any, by: str, account: str, mail_id: str,
           recipients: Sequence[str]) -> tuple[Any, ...]:
    """Pour son attention (ADR 0365) : la personne qui a écrit ce mail aux autres — celle qui l'a écrit, jamais la
    propriétaire de la boîte —, à l'heure de l'envoi. Rien depuis une de ses boîtes à elle, ni s'il va aussi à l'une
    d'elles : c'est aussi à elle qu'il est écrit."""
    person = frame.get(identity_c.PERSON(by)) if by and is_identifiable(by) else ""
    boxes = port.accounts()
    hers = {a.address.lower() for a in boxes if a.owner == SELF and a.address}
    to = {address for field in recipients for _name, address in addresses(field or "")}
    if not person or to & hers or any(a.key == account and a.owner == SELF for a in boxes):
        return ()
    return (c.WROTE.draft(person=str(person), wrote_at=frame.now, source="email",
                          dedupe_key=f"email-ailleurs:{mail_id}"),)


def _write_fields(s: EmailState, frame: Frame, key: str, fixed: Any, ports: Any = None) -> list[Any]:
    port = ports.get("mail") if ports is not None else None
    choices = tuple((a.key, f"{a.name} <{a.address}>") for a in (port.accounts() if port is not None else ())
                    if a.can_send)
    return [dataclasses.replace(f, choices=choices, nullable=False, required=True, default=choices[0][0] if choices else None) if f.path == "account" else f
            for f in forms.describe(WriteArgs)]


@EMAIL.action("ecrire", title=WRITE_TITLE, args=WriteArgs, emits=[c.SENT, c.WROTE], section=SECTION, order=10,
              fields=_write_fields, description="Il part de sa boîte tout de suite ; elle le saura.",
              confirm="Envoyer ce mail depuis sa boîte ?")
async def _write(s: EmailState, frame: Frame, args: Any, ctx: Any) -> Done:
    try:
        model = WriteArgs.model_validate(forms.nest({k: v for k, v in dict(args).items()
                                                     if k in WriteArgs.model_fields}))
    except ValidationError as exc:
        raise Refused("Le formulaire a des erreurs.", forms.errors_fr(exc)) from None
    return await _send(frame, ctx, model, account=model.account or "")


@EMAIL.action("repondre", title="Répondre", args=ReplyArgs, emits=[c.SENT, c.WROTE],
              description="La réponse part de sa boîte tout de suite ; elle le saura. Ses brouillons qui attendaient "
                          "pour ce mail sont refusés : rien ne part deux fois.",
              confirm="Envoyer cette réponse depuis sa boîte ?")
async def _reply(s: EmailState, frame: Frame, args: ReplyArgs, ctx: Any) -> Done:
    """La réponse part ; ses brouillons qui attendaient pour ce mail sont refusés dans le même geste, quel que soit qui
    répond et d'où (la console, l'espace d'une personne) : une réponse est partie, une seconde ne partira pas
    (ADR 0188). Elle en lit la raison, dans sa voix (``email.drafts.answered_by_hand``). Un refus ne vaut que tant
    que le brouillon attend (``if_pending``) : décidé ailleurs pendant l'envoi, il ne retient pas la réponse, déjà
    partie, qui s'écrit au journal."""
    waiting = [d for d in s.drafts.values() if args.reply_to and d.mail == args.reply_to and d.state == WAITING]
    done = await _send(frame, ctx, args, reply_to=args.reply_to, quote=args.quote and bool(args.reply_to),
                       hers=_her_words(s, ctx.ports.get("mail"), args.reply_to, args.body))
    if not waiting:
        return done
    port = ctx.ports.get("mail")
    for d in waiting:
        port.discard_draft(d.draft)
    note = phrase("email.drafts.answered_by_hand")
    return dataclasses.replace(done, decide=tuple(Decision(d.proposal, False, note=note, if_pending=True)
                                                  for d in waiting),
                               message=f"{done.message} Son brouillon pour ce mail ne partira pas.")


def _her_words(s: EmailState, port: Any, mail: str, body: str) -> bool:
    """La réponse reprend un de ses brouillons pour ce mail (« Préremplir avec Mika », quel qu'en soit l'état) : ce
    sont ses mots, pas ce que la personne écrit aux autres (ADR 0365)."""
    said = " ".join((body or "").split()).casefold()
    for d in s.drafts.values():
        found = port.draft(d.draft) if mail and d.mail == mail and port is not None else None
        if found is not None and difflib.SequenceMatcher(
                None, said, " ".join(found.body.split()).casefold()).ratio() >= HER_WORDS:
            return True
    return False


@EMAIL.action("transferer", title="Transférer", args=ForwardArgs, emits=[c.SENT, c.WROTE],
              description="Envoie le message complet depuis son compte d'origine, avec ses pièces jointes si choisies.",
              confirm="Transférer ce message aux destinataires indiqués ?")
async def _forward(s: EmailState, frame: Frame, args: ForwardArgs, ctx: Any) -> Done:
    return await _send(frame, ctx, args, original=args.original)


@EMAIL.action("relever", title="Relever maintenant", args=NoArgs, emits=[POLL_ASKED], section=SECTION, order=20,
              description="Sans attendre la prochaine relève (même si elle dort).")
def _poll(s: EmailState, frame: Frame, args: NoArgs, ctx: Any) -> Done:
    if not ready(ctx.ports.get("mail")):
        raise Refused("Aucune boîte n'est prête à relever : la boîte n'est pas configurée (Courrier › Paramètres).")
    return Done(drafts=(POLL_ASKED.draft(by=ctx.by),), message="Relève demandée : les nouveaux mails arrivent "
                "dans quelques secondes.")


@EMAIL.action("relire", title="Actualiser le dossier", args=FolderArgs, emits=[],
              description="Va chercher ce qui est arrivé dans ce dossier. S'il fait partie des dossiers qu'elle "
                          "relève, elle remarquera quand même les nouveaux mails à sa prochaine relève.")
async def _reread(s: EmailState, frame: Frame, args: FolderArgs, ctx: Any) -> Done:
    port = ctx.ports.get("mail")
    info = port.account(args.compte) if port is not None else None
    if info is None or not info.ready:
        raise Refused("Ce compte n'est pas prêt à relever.")
    try:
        n = await port.sync_folder(args.compte, args.dossier, 50)
    except (OSError, RuntimeError, ValueError) as exc:
        raise Refused(f"Le serveur a refusé : {exc}"[:300]) from None
    return Done(message=f"{plural(n, 'nouveau mail', 'nouveaux mails')} dans « {args.dossier} »." if n
                else "Rien de nouveau.")


@EMAIL.action("historique", title="Charger des messages plus anciens", args=FolderArgs, emits=[],
              description="Charge jusqu'à 50 messages antérieurs aux messages déjà synchronisés dans ce dossier.")
async def _older(s: EmailState, frame: Frame, args: FolderArgs, ctx: Any) -> Done:
    port = ctx.ports.get("mail")
    info = port.account(args.compte) if port is not None else None
    if info is None or not info.ready:
        raise Refused("Ce compte n'est pas prêt à relever.")
    try:
        n = await port.older(args.compte, args.dossier, 50)
    except (OSError, RuntimeError, ValueError):
        raise Refused("L'historique n'a pas pu être chargé. Actualise le dossier et vérifie la connexion du compte.") from None
    return Done(message=f"{plural(n, 'message ancien ajouté', 'messages anciens ajoutés')}." if n
                else "Tout l'historique disponible de ce dossier est chargé.",
                go=view_link("reception", "Retour au dossier", (("compte", args.compte), ("dossier", args.dossier))))


@EMAIL.action("ranger", title="Ranger la sélection", args=TidyArgs, emits=[READ],
              description="Un geste sur les mails cochés de la liste, sur le serveur : lu, non lu, archiver, suivre, "
                          "corbeille.")
async def _tidy(s: EmailState, frame: Frame, args: TidyArgs, ctx: Any) -> Done:
    port = ctx.ports.get("mail")
    if port is None:
        raise Refused("Courrier non branché.")
    found = [m for m in (port.cached_one(r) for r in dict.fromkeys(
        ref for ref in (resolve(s, port, key) for key in args.mails if len(key) <= 500) if ref is not None)) if m]
    if not found:
        raise Refused("Ces mails ne sont plus dans la boîte.")
    if args.geste == "lu":  # par lot : une session par compte et par dossier
        todo = [m for m in found if unread(m, s.mails.get(m.ref))]
        try:
            failed = await port.mark_seen([m.ref for m in todo]) if todo else 0
        except (OSError, RuntimeError, ValueError):
            failed = len(todo)
        drafts = tuple(d for m in todo for d in read_draft(s, m.ref, ctx.by, "lu"))
        done = len(todo) - failed
        note = f" ({plural(failed, 'refusé', 'refusés')} par le serveur)" if failed else ""
        said = f"{plural(done, 'mail marqué comme lu', 'mails marqués comme lus')}{note}." if todo else "Déjà lus."
        return Done(drafts=drafts, message=said, tone="info" if not todo else "ok")
    if args.geste in MOVES:
        return await _tidy_away(s, port, found, args, ctx.by)
    drafts_: list[Any] = []
    refused = 0
    for m in found:
        try:
            got, _ = await apply(port, s, m, args.geste, ctx.by)
        except (OSError, RuntimeError, ValueError):  # une erreur IMAP est une OSError ou une ImapError
            refused += 1
            continue
        drafts_.extend(got)
    label = dict(GESTURES)[args.geste]
    note = f" ; {plural(refused, 'refusé', 'refusés')} par le serveur" if refused else ""
    if refused == len(found):
        raise Refused(f"Le serveur a refusé « {label} » pour {plural(refused, 'mail', 'mails')}.")
    return Done(drafts=tuple(drafts_),
                message=f"{label} : {plural(len(found) - refused, 'mail', 'mails')}{note}.")


async def _tidy_away(s: EmailState, port: Any, found: list[Any], args: TidyArgs, by: str) -> Done:
    """Archiver, la corbeille, déplacer dans un dossier : toute la sélection en une session par boîte (ADR 0302) ;
    elle n'en parlera plus, de ceux qui sont partis."""
    role, how = MOVES[args.geste]
    folder = "" if role else args.dossier.strip()
    if not role and not folder:
        raise Refused("Dans quel dossier ?", {"dossier": "un dossier de leur boîte"})
    try:
        moved = await port.move_many([m.ref for m in found], folder=folder, role=role)
    except (OSError, RuntimeError, ValueError) as exc:  # un port qui lève malgré tout : rien n'est parti
        moved = Moved(done={}, refused={m.ref: str(exc) for m in found})
    done = moved.done
    drafts = tuple(d for m in found if m.ref in done for d in read_draft(s, m.ref, by, how))
    refused = len(found) - len(done)
    if role:
        label = dict(GESTURES)[args.geste]
        if refused == len(found):
            raise Refused(f"Le serveur a refusé « {label} » pour {plural(refused, 'mail', 'mails')}.")
        note = f" ; {plural(refused, 'refusé', 'refusés')} par le serveur" if refused else ""
        return Done(drafts=drafts, message=f"{label} : {plural(len(done), 'mail', 'mails')}{note}.")
    named = next((f.label or f.name for f in port.folders(found[0].account) if f.name == folder), folder)
    if refused == len(found):
        why = next(iter(moved.refused.values()), "")
        raise Refused((f"Le serveur a refusé de les déplacer dans « {named} » : {why}." if why else
                       f"Le serveur a refusé de les déplacer dans « {named} ».")[:300])
    note = f" ; {plural(refused, 'refusé', 'refusés')} par le serveur" if refused else ""
    return Done(drafts=drafts, message=f"{plural(len(done), 'mail déplacé', 'mails déplacés')} dans « {named} »{note}.")
