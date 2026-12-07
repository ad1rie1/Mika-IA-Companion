"""La console des pièces reçues (ADR 0106) : leur liste et la place que chacun occupe (Mémoire › Pièces reçues), un
onglet « Pièces reçues » sur la fiche d'une personne, et la fiche d'une pièce — ce qu'elle y a lu, les messages qui
l'ont portée, ce qu'elle sait qui y est relié —, d'où un opérateur peut la télécharger ou la retirer. L'opérateur voit
tout : les règles de ce qu'elle peut rouvrir devant qui sont celles de ses outils, pas de la console. Un PDF qu'elle a
lu sur le web (une pièce trouvée, ADR 0347) a la même fiche : pour qui elle l'a lu, et d'où il vient.

Retirer (``attachments.retirer``, ADR 0205, confirmé, audité comme toute action) fait ce que fait la rétention, pour
une seule pièce : ``attachments.expired``, sa raison ``operator`` ; ses octets s'effacent après le commit, sa ligne,
ce qu'elle y a lu et ses liens restent (« retirée par un opérateur »). L'action est posée sur la fiche de la pièce
(``subject``) ; les onglets dessinés la posent aussi sur sa ligne, la pièce pour objet."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from mika.contracts import attachments as c
from mika.contracts import identity as identity_c
from mika.faculties.attachments.faculty import (
    ATTACHMENTS,
    MIB,
    MISSING,
    PORT,
    AttachmentsState,
    holder,
    params_of,
)
from mika.faculties.attachments.tables import (
    FileRow,
    by_prefix,
    carriers,
    count,
    linked_knowledge,
    links,
    recent,
    row,
    usage,
)
from mika.kernel.frame import Frame
from mika.kernel.inspect import (
    Badge,
    Block,
    Cell,
    Column,
    Download,
    Fields,
    Found,
    Head,
    InspectContext,
    Meter,
    Note,
    Param,
    Prose,
    Ref,
    Row,
    Table,
    Text,
    When,
    agree,
    plural,
)
from mika.kernel.operate import ActionContext, Done, Refused
from mika.ports.shares import MAX_SHARE_BYTES, valid_id
from mika.vocab.people import is_internal
from mika.vocab.privacy import Sensitivity

PAGE = 25
KIND = "piece"
#: « Retirer » une pièce (ADR 0205) : sur sa fiche, et sur sa ligne dans les onglets dessinés
REMOVE = "attachments.retirer"
#: ce que dit la ligne d'une pièce qu'un opérateur a retirée
BY_OPERATOR = "retirée par un opérateur"
GONE = "Cette pièce n'est plus là : déjà retirée, pas encore lue, ou sa personne oubliée."


def removal_question(name: str = "") -> str:
    """La question qui confirme « Retirer » (le nom de la pièce, quand la ligne le connaît)."""
    what = f"« {name} »" if name else "cette pièce"
    return (f"Retirer {what} ? Ses octets sont effacés : la pièce ne se télécharge plus, et elle ne peut plus la "
            "regarder de nouveau. Ce qu'elle y a lu et ses liens restent ; sa ligne aussi, « retirée par un "
            "opérateur ».")


def size_words(n: int) -> str:
    """Une taille, pour la console (« 12,5 Ko »)."""
    if n < 1024:
        return f"{n} o"
    if n < MIB:
        return f"{n / 1024:.1f} Ko".replace(".", ",")
    if n < 1024 * MIB:
        return f"{n / MIB:.1f} Mo".replace(".", ",")
    return f"{n / (1024 * MIB):.2f} Go".replace(".", ",")
KIND_LABELS = {c.IMAGE: "photo", c.AUDIO: "vocal", c.FILE: "document"}
#: l'état d'une pièce, sous la clé de son étiquette (``Badge.key``, que lisent les onglets dessinés) : gardée, gardée
#: sans rien en avoir lu, retirée (par la rétention ou un opérateur)
KEPT_STATE, UNREAD, GONE_STATE = "kept", "unread", "gone"
SENSITIVITY_LABELS = {int(Sensitivity.ANODYNE): "anodine", int(Sensitivity.PERSONAL): "personnelle",
                      int(Sensitivity.CONFIDENCE): "confidence"}
ITEM_LABELS = {"souvenir": "souvenir", "belief": "croyance", "event": "moment", "promise": "promesse"}
BY_LABELS = {c.BY_REREAD: "la relecture", c.BY_HER: "elle"}
REASON_LABELS = {c.RETENTION: "trop ancienne", c.BUDGET: "place dépassée", MISSING: "octets absents"}


def _who(frame: Frame, handle: str) -> Cell:
    """La personne, par son nom seul (sa clé s'il n'en a pas) : elle réunit tous ses moyens de communication ; celui
    par lequel une pièce est venue se dit sur la fiche de la pièce (« par »)."""
    if not handle or is_internal(handle):
        return Text("personne", "muted")
    person = frame.get(identity_c.PERSON(handle))
    name = frame.get(identity_c.IDENTITY(person)).name or frame.get(identity_c.IDENTITY(handle)).name
    return Ref.subject("person", person, name or handle)


def _state(r: FileRow) -> Badge:
    """Son état, sous sa clé (``KEPT_STATE``, ``UNREAD``, ``GONE_STATE``) : un onglet dessiné la lit, jamais
    ces mots."""
    if r.gone and r.reason == c.OPERATOR:
        return Badge(BY_OPERATOR, "muted", key=GONE_STATE)
    if r.gone:
        return Badge(f"retirée ({REASON_LABELS.get(r.reason or '', r.reason or '?')})", "muted", key=GONE_STATE)
    if not r.readable:
        return Badge("gardée, pas lue", "warn", key=UNREAD)
    return Badge("gardée", "ok", key=KEPT_STATE)


def _kind(r: FileRow) -> Badge:
    """Sa sorte en mots (photo, vocal, document), sous sa clé (``c.IMAGE``…)."""
    return Badge(KIND_LABELS.get(r.kind, r.kind), key=r.kind)


def _place_of(room: str | None) -> str:
    """Où une pièce est arrivée : un salon, son nom entre guillemets (la forme du fil et du pourquoi), ou en privé."""
    return f"salon « {room} »" if room else "en privé"


def _download_link(r: FileRow) -> Cell:
    if r.gone:
        return Text("—", "muted")
    return Ref.download(KIND, r.id, "Télécharger", r.name)


def _rows(frame: Frame, store: Any, found: list[FileRow], with_who: bool = True) -> tuple[Row, ...]:
    tied = links(store, [r.id for r in found])
    out = []
    for r in found:
        cells: list[Cell] = [When(r.at), Ref.subject(KIND, r.id, r.name or "(sans nom)")]
        if with_who:
            cells.append(_who(frame, r.handle))
        cells += [_kind(r), Text(size_words(r.size), "num"),
                  Text(r.seen or "—", "muted" if not r.seen else "text", clamp=140),
                  Text(str(len(tied.get(r.id, ()))), "num"), _state(r), _download_link(r)]
        out.append(Row(tuple(cells), href=Ref.subject(KIND, r.id, "")))
    return tuple(out)


def _columns(with_who: bool = True) -> tuple[Any, ...]:
    head: list[Any] = [Column("reçue", "fit"), "nom"]
    if with_who:
        head.append("de")
    return (*head, Column("sorte", "fit"), Column("taille", "num"), "ce qu'elle y a lu", Column("liens", "num"),
            Column("état", "fit"), Column("télécharger", "fit"))


_KINDS = (("", "toutes"), (c.IMAGE, "photos"), (c.FILE, "documents"), (c.AUDIO, "vocaux"))


@ATTACHMENTS.inspect("recues", title="Pièces reçues", section="memoire", order=42,
                     params=(Param("q", "chercher", placeholder="nom ou ce qu'elle y a lu"),
                             Param("sorte", "sorte", kind="select", choices=_KINDS)),
                     description="Ce qu'on lui a envoyé dans les conversations — photos, documents, vocaux — : gardé, "
                                 "lu de près, relié à ce qu'elle sait. Ses outils la laissent les retrouver et les "
                                 "rouvrir ; devant qui, c'est la règle de sa mémoire. Et ce que les pièces de chacun "
                                 "occupent, face à sa place.")
def _pieces(s: AttachmentsState, frame: Frame, ctx: InspectContext) -> list[Block]:
    store = ctx.store
    if store is None:
        return [Note("Le magasin n'est pas disponible : les pièces ne se relisent pas.", tone="muted")]
    words = [w for w in ctx.param("q").split() if w][:6]
    kind = str(ctx.value("sorte") or "")
    total = count(store, kind=kind, words=words)
    pager = ctx.pager(size=PAGE, total=total)
    found = recent(store, kind=kind, words=words, limit=pager.offset + pager.size)[pager.offset:]
    blocks: list[Block] = []
    if s.pending:
        n = len(s.pending)
        blocks.append(Note(f"{plural(n, 'pièce reçue', 'pièces reçues')} en cours de lecture "
                           f"({agree(n, 'elle apparaît ici une fois lue', 'elles apparaissent ici une fois lues')}).",
                           tone="info"))
    blocks.append(Table(_columns(), _rows(frame, store, found), title="Pièces reçues", pager=pager,
                        empty="aucune pièce reçue" if not words and not kind else "aucune pièce ne correspond",
                        caption="« liens » : les souvenirs, croyances et moments qui s'appuient sur la pièce — en "
                                "plus de leurs messages sources. « gardée, pas lue » : ses octets sont là, mais "
                                "rien n'a pu en être lu (un format illisible, pas de modèle qui voit). « retirée » : "
                                "ses octets sont effacés (trop ancienne, la place dépassée, ou par un opérateur), ce "
                                "qu'elle en a lu reste."))
    return blocks + _place(frame, store, ctx)


def _people_usage(frame: Frame, store: Any) -> list[tuple[str, int, int]]:
    """(personne, pièces gardées, octets), toutes ses adresses réunies, de la plus chargée à la moins chargée."""
    per: dict[str, list[int]] = {}
    for handle, (n, size) in usage(store).items():
        person = frame.get(identity_c.PERSON(handle)) or handle
        got = per.setdefault(person, [0, 0])
        got[0] += n
        got[1] += size
    return sorted(((p, n, size) for p, (n, size) in per.items()), key=lambda x: (-x[2], x[0]))


def _place(frame: Frame, store: Any, ctx: InspectContext) -> list[Block]:
    """Ce que les pièces de chacun occupent (tous ses moyens de communication réunis), face à sa place : au-delà, les
    plus anciennes sont retirées — leurs octets s'effacent, ce qu'elle en avait lu reste. Sa propre page : la liste
    se lit à côté de celle des pièces."""
    budget = params_of(frame).per_person_mb * MIB
    people = _people_usage(frame, store)
    pager = ctx.pager("page_personnes", size=PAGE, total=len(people))
    rows_ = []
    for person, n, size in people[pager.offset:pager.offset + pager.size]:
        ratio = size / budget if budget else 0.0
        tone = "danger" if ratio >= 1 else "warn" if ratio >= 0.8 else ""
        rows_.append(Row((_who(frame, person), Text(str(n), "num"), Text(size_words(size), "num"),
                          Meter(ratio, f"{round(ratio * 100)} %", tone=tone)),
                         href=Ref.subject("person", person, "", "pieces")))
    total = sum(size for _p, _n, size in people)
    return [Fields((("place par personne", size_words(budget)), ("en tout", size_words(total)),
                    ("personnes", str(len(people)))), title="Place"),
            Table(("personne", Column("pièces", "num"), Column("occupé", "num"), "de sa place"), tuple(rows_),
                  title="Par personne", pager=pager, empty="aucune pièce gardée")]


@ATTACHMENTS.inspect("pieces", title="Pièces reçues", subject="person", order=62,
                     description="Ce que cette personne lui a envoyé dans les conversations, et la place que ça occupe.")
def _person_tab(s: AttachmentsState, frame: Frame, ctx: InspectContext) -> list[Block]:
    person = ctx.subject
    if not person:
        return [Note("Ouvre la fiche d'une personne : Personnes, puis la personne.", tone="muted")]
    store = ctx.store
    if store is None:
        return [Note("Le magasin n'est pas disponible.", tone="muted")]
    handles = sorted({person, *frame.get(identity_c.HANDLES(person))})
    total = count(store, handles=handles)
    # sa propre page : l'onglet se lit aussi à côté d'un autre (les fichiers envoyés, sur la fiche)
    pager = ctx.pager("page_recues", size=PAGE, total=total)
    found = recent(store, handles=handles, limit=pager.offset + pager.size)[pager.offset:]
    used = sum(size for h, (_n, size) in usage(store).items() if h in handles)
    budget = params_of(frame).per_person_mb * MIB
    ratio = used / budget if budget else 0.0
    return [Fields((("occupé", size_words(used)), ("sa place", size_words(budget)),
                    ("", Meter(ratio, f"{round(ratio * 100)} %", tone="warn" if ratio >= 0.8 else ""))),
                   title="Sa place"),
            Table(_columns(with_who=False), _rows(frame, store, found, with_who=False), title="Pièces reçues",
                  pager=pager, empty="elle ne lui a encore rien envoyé")]


@ATTACHMENTS.subject(KIND, label="Pièce reçue", plural="Pièces reçues", icon="⧉")
def _head(s: AttachmentsState, frame: Frame, ctx: InspectContext, key: str) -> Head | None:
    if not valid_id(key):
        return None
    r = row(ctx.store, key) if ctx.store is not None else None
    if r is None:
        return None
    found = r.source is not None
    # une pièce trouvée l'a été pour quelqu'un, ou pour elle-même (au travail)
    who = Text("elle-même", "muted") if found and not r.handle else _who(frame, r.handle)
    facts: list[tuple[str, Cell]] = [("pour" if found else "de", who)]
    if found:
        facts.append(("trouvée sur", Text(r.source or "", "mono", clamp=300)))
    if r.handle and not is_internal(r.handle):
        # le moyen de communication, nommé comme sur sa fiche (« adrien · compte », jamais sa clé), vers elle
        facts.append(("par", Ref.subject("handle", r.handle, identity_c.handle_label(frame, r.handle))))
    facts += [
        ("lue" if found else "reçue", When(r.at)), ("taille", size_words(r.size)),
        ("sorte", KIND_LABELS.get(r.kind, r.kind)),
        ("format", Text(r.mime, "mono")),
        ("sensibilité", SENSITIVITY_LABELS.get(r.sensitivity, str(r.sensitivity))), ("où", _place_of(r.room))]
    if r.gone:
        facts.append(("retirée", When(r.expired_at or 0)))
    else:
        facts.append(("fichier", _download_link(r)))
    person = frame.get(identity_c.PERSON(r.handle)) if r.handle else ""
    back = Ref.subject("person", person, "Ses pièces", "pieces") if person else None
    subtitle = "Un PDF qu'elle a lu sur le web" if found else "Une pièce qu'on lui a envoyée"
    return Head(r.id, r.name or "(sans nom)", subtitle=subtitle, badges=(_state(r),), facts=tuple(facts), back=back)


@ATTACHMENTS.inspect("lu", title="Ce qu'elle y a lu", subject=KIND, order=10,
                     description="Ce qu'elle a lu de la pièce en la regardant de près : la description d'une photo et "
                                 "son texte visible, le texte d'un document, la transcription d'un vocal.")
def _seen_tab(s: AttachmentsState, frame: Frame, ctx: InspectContext) -> list[Block]:
    r = row(ctx.store, ctx.subject) if ctx.store is not None and valid_id(ctx.subject) else None
    if r is None:
        return [Note("Cette pièce n'est pas (ou plus) connue.", tone="muted")]
    if not r.seen:
        return [Note("Rien n'a pu en être lu : un format illisible, ou pas de modèle qui voit (Réglages › "
                     "Modèles de texte › Qui sert quoi, « décrire une image »).", tone="muted")]
    return [Prose(r.seen, title="Ce qu'elle y a lu", reading=True)]


@ATTACHMENTS.inspect("liens", title="Liens", subject=KIND, order=20,
                     description="Ce qu'elle sait qui s'appuie sur cette pièce — en plus de ses messages sources —, et "
                                 "les messages qui l'ont portée.")
def _links_tab(s: AttachmentsState, frame: Frame, ctx: InspectContext) -> list[Block]:
    store = ctx.store
    r = row(store, ctx.subject) if store is not None and valid_id(ctx.subject) else None
    if r is None:
        return [Note("Cette pièce n'est pas (ou plus) connue.", tone="muted")]
    tied = links(store, [r.id]).get(r.id, [])
    known = linked_knowledge(store, [i for i, _by in tied])
    items = tuple(Row((ITEM_LABELS.get(known[i].kind, known[i].kind) if i in known else "—",
                       Text(known[i].text, clamp=300) if i in known else Text("(plus active, ou oubliée)", "muted"),
                       BY_LABELS.get(by, by), Ref("event", str(i), f"n° {i}"))) for i, by in tied)
    carried = tuple(Row((When(at), Ref("event", str(seq), f"n° {seq}"), _place_of(room)))
                    for seq, at, room in carriers(store, r.id))
    return [Table(("ce que c'est", "ce qu'elle sait", Column("relié par", "fit"), Column("élément", "fit")), items,
                  title="Ce qu'elle sait qui va avec", empty="rien n'y est encore relié"),
            Table((Column("quand", "fit"), Column("message", "fit"), "où"), carried, title="Les messages qui l'ont "
                  "portée", empty="aucun message connu")]


@ATTACHMENTS.search(KIND)
def _search(s: AttachmentsState, frame: Frame, ctx: InspectContext, text: str, limit: int) -> list[Found]:
    store = ctx.store
    wanted = text.strip().lower().lstrip("#")
    found = by_prefix(store, wanted, limit) if len(wanted) >= 6 else []
    if not found:
        found = recent(store, words=[w for w in text.split() if w][:6], limit=limit)
    return [Found(r.id, r.name or "(sans nom)", f"{KIND_LABELS.get(r.kind, r.kind)}, {size_words(r.size)}")
            for r in found[:limit]]


@ATTACHMENTS.download(KIND)
async def _download(s: AttachmentsState, frame: Frame, ctx: InspectContext, key: str, name: str) -> Download | Note:
    """La pièce telle qu'elle est arrivée (l'opérateur seulement : la console)."""
    r = row(ctx.store, key) if ctx.store is not None and valid_id(key) else None
    port = ctx.ports.get(PORT)
    if r is None or port is None or r.gone:
        return Note("Cette pièce n'est plus disponible.", tone="warn")
    data = await port.read(r.id, MAX_SHARE_BYTES)
    if data is None:
        return Note("Cette pièce n'est plus disponible.", tone="warn")
    return Download(r.name or "piece", data)


# ── Retirer une pièce (ADR 0205) ──────────────────────────────────────────


class NoArgs(BaseModel):
    """Rien à remplir : la fiche (ou la ligne) dit quelle pièce."""


def _removable(s: AttachmentsState, frame: Frame, key: str) -> bool:
    """Une pièce lue dont les octets sont encore gardés."""
    return valid_id(key) and holder(s, key) is not None


@ATTACHMENTS.action("retirer", title="Retirer une pièce reçue", args=NoArgs, emits=[c.EXPIRED], subject=KIND,
                    available=_removable, danger=True, order=90, confirm=removal_question(),
                    description="Ses octets sont effacés : la pièce ne se télécharge plus, et elle ne peut plus la "
                                "regarder de nouveau. Ce qu'elle y a lu et ses liens restent ; sa ligne aussi, "
                                "« retirée par un opérateur ».")
def _remove(s: AttachmentsState, frame: Frame, args: NoArgs, ctx: ActionContext) -> Done:
    handle = holder(s, ctx.subject) if valid_id(ctx.subject) else None
    r = row(ctx.store, ctx.subject) if handle is not None and ctx.store is not None else None
    if handle is None or r is None or r.gone:
        raise Refused(GONE)
    # le même retrait que la rétention, à l'unité : la tranche et la ligne suivent, l'effet efface les octets
    draft = c.EXPIRED.draft(files=(r.id,), handle=handle, reason=c.OPERATOR, dedupe_key=f"piece-retiree:{r.id}")
    return Done(drafts=(draft,), message=f"« {r.name or 'pièce'} » retirée : ses octets sont effacés, ce qu'elle y "
                                         "a lu reste.")
