"""Comment elle écrit depuis chaque boîte, et ce qu'elle voit de son courrier.

- **Sa voix** par compte (réglée par un opérateur : de confiance) : en son nom,
  en assistante, ou **à la place** de la personne qui s'occupe d'elle — à la
  première personne, sans évoquer sa nature, en laissant ``[À COMPLÉTER : …]``
  ce qu'elle ne sait pas plutôt que de l'inventer (un brouillon qui en
  contient ne part pas). Puis le ton, les consignes ; la signature est
  ajoutée à l'envoi.
- **Ce qu'elle voit** : ses mails non lus et ce qu'un opérateur a envoyé ;
  ses brouillons et ce qu'ils sont devenus ; pendant une tâche de rédaction,
  le mail et son fil, et ce qu'on a changé à ses derniers brouillons de cette
  boîte (les lignes retirées et ajoutées d'une retouche, les raisons d'un
  refus sur trente jours) : elle apprend d'une correction, pas seulement
  d'une consigne. **Tout ce qui vient d'un mail est cité** (un objet, un
  expéditeur, des destinataires : l'expéditeur les a choisis) — jamais dans
  une section de confiance. Seule sa voix, réglée par un opérateur, et ce
  qu'un opérateur lui demande d'y répondre le sont.
- **Pour qui** : ses propriétaires en privé, ou elle quand elle travaille ; un
  courrier est personnel (niveau « personnel », au titre de témoin : la
  propriétaire le reçoit, un salon jamais).
- **Quand** : en initiative ou au travail, elle a tout sous les yeux ; en
  réponse à quelqu'un, ce qui compte (important, ou qui attend une réponse) —
  la même règle que Teams, une sélection : jamais selon le ton de la personne
  (ce qu'elle en dit, et quand, est à elle).
- **Ce qui est l'objet de l'épisode** (le mail qu'elle annonce, celui auquel
  elle prépare une réponse) est cité comme le reste, donc coupé en premier
  quand la place manque — mais jamais sous son plancher : elle ne rédige pas
  la réponse à un mail qu'elle ne voit plus, n'annonce pas un mail absent de
  son prompt.
"""

from __future__ import annotations

import difflib
from collections.abc import Mapping
from typing import Any

from mika.contracts import email as c
from mika.contracts import identity as identity_c
from mika.kernel.clock import DAY
from mika.kernel.faculty import Zone
from mika.kernel.frame import Frame
from mika.kernel.prompt import SectionBody
from mika.plugins.email import (
    EMAIL,
    FAILED,
    GATHERED_TITLE,
    GONE,
    IMPORTANT,
    MENTION_FLOOR,
    MENTION_PROVENANCE,
    MENTION_TITLE,
    REFUSED,
    SENT_SHOWN_FOR,
    WAITING,
    DraftSeen,
    EmailState,
    SentSeen,
    announced,
    approver_name,
    boxes_here,
    keeper,
    keeper_name,
    name_of,
    params_of,
    task_mail,
    untold,
)
from mika.ports.mail import AccountInfo, Draft, Mail, split_ref
from mika.ports.preprocess import inert
from mika.vocab.access import SHARE_PREPARE, SHARE_READ
from mika.vocab.episodes import CONVERSATIONAL, WORKING, Kind
from mika.vocab.people import fold
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity

#: ce que dit une voix au plus (le ton, les consignes)
VOICE_MAX = 1500
THREAD_MAX = 3
OUTCOMES_SHOWN = 4
TALK = [*CONVERSATIONAL, *WORKING]
ALL = [*CONVERSATIONAL, *WORKING, Kind.TASK]
#: un courrier est personnel ; sa propriétaire le reçoit (témoin), un salon jamais
LEVEL = int(Sensitivity.PERSONAL)
#: le mail auquel elle prépare une réponse : ses en-têtes et le début de son texte restent, quoi qu'il arrive
TASK_MAIL_FLOOR = 1500
#: pendant une tâche de rédaction, ses dernières retouches et ses derniers refus (avec leur raison) dans cette boîte
EDITS_SHOWN = 3
#: ce que dit une retouche au plus (ses lignes retirées puis ajoutées)
EDIT_MAX = 400
#: un refus et sa raison lui servent encore à écrire pendant trente jours (« TES BROUILLONS » : deux)
REFUSALS_SHOWN_FOR = 30 * DAY


def voice_text(info: AccountInfo, *, owner_fallback: str = "") -> str:
    """Comment écrire depuis cette boîte : sa voix, son ton, ses consignes (``owner_fallback`` : qui s'occupe
    d'elle quand le compte ne le nomme pas — par défaut, « la personne qui s'occupe de toi »)."""
    owner = info.display_name.strip() or owner_fallback or keeper()
    head = phrase("email.voice.head", name=inert(info.name, 80),
                  address=inert(info.address, 120) or phrase("email.voice.no_address"))
    if info.voice == "proprietaire":
        head += phrase("email.voice.owner", owner=owner)
    elif info.voice == "assistante":
        head += phrase("email.voice.assistant", owner=owner)
    else:
        head += phrase("email.voice.own")
    lines = [head]
    if info.tone.strip():
        lines.append(phrase("email.voice.tone", tone=info.tone.strip()[:VOICE_MAX]))
    if info.instructions.strip():
        lines.append(phrase("email.voice.instructions", instructions=info.instructions.strip()[:VOICE_MAX]))
    if info.signature.strip():
        lines.append(phrase("email.voice.signature"))
    return "\n".join(lines)


def _pending_work(s: EmailState, frame: Frame) -> bool:
    """Elle a de quoi écrire : un mail qui attend une réponse, une demande, un brouillon en cours."""
    return bool(s.asked) or any(d.state == WAITING for d in s.drafts.values()) \
        or any(m.needs_reply for m in frame.get(c.UNREAD)[:10])


def _recent_sent(s: EmailState, frame: Frame) -> list[tuple[str, SentSeen]]:
    return sorted(((k, m) for k, m in s.sent.items() if frame.now - m.at <= SENT_SHOWN_FOR),
                  key=lambda kv: -kv[1].seq)[:3]


def _outcomes(s: EmailState, frame: Frame) -> list[Any]:
    return sorted((d for d in s.drafts.values() if d.state == WAITING
                   or (d.state in (GONE, REFUSED, FAILED) and frame.now - (d.decided_at or d.at) <= SENT_SHOWN_FOR)),
                  key=lambda d: -d.proposal)[:OUTCOMES_SHOWN]


def _refused(s: EmailState, frame: Frame, box: str) -> list[DraftSeen]:
    """Ses brouillons de cette boîte refusés avec une raison, sur trente jours — sauf ceux que « TES
    BROUILLONS DE MAILS » montre déjà."""
    shown = {d.proposal for d in _outcomes(s, frame)}
    return sorted((d for d in s.drafts.values() if d.state == REFUSED and d.account == box
                   and (d.note_ref or d.note) and d.proposal not in shown
                   and frame.now - (d.decided_at or d.at) <= REFUSALS_SHOWN_FOR),
                  key=lambda d: -d.proposal)[:EDITS_SHOWN]


def _task_box(mail: str, found: Mail | None) -> str:
    """La boîte d'une tâche de rédaction : celle du mail, sinon celle que dit sa référence."""
    return found.account if found is not None else split_ref(mail)[0]


def _shown_unread(frame: Frame) -> list[c.MailView]:
    """Les mails non lus qu'elle a sous les yeux : tous (cinq) en initiative ou au travail ; en réponse à
    quelqu'un, ce qui compte — important, ou qui attend une réponse (la règle de Teams). Ceux qu'une initiative
    annonce ont leur propre section."""
    told = set(announced(frame))
    unread = [m for m in frame.get(c.UNREAD) if m.mail not in told]
    ep = frame.episode
    if ep is not None and ep.kind == Kind.REPLY:
        p = params_of(frame)
        unread = [m for m in unread if m.importance >= p.mention_from or m.needs_reply]
    return unread[:5]


def _thread(port: Any, mail: Mail) -> list[Mail]:
    """Ce à quoi ce mail répond (du plus récent au plus ancien), dans le cache."""
    out: list[Mail] = []
    parent = mail.in_reply_to
    while parent and len(out) < THREAD_MAX:
        ref = f"{mail.account}:{parent}" if mail.account else parent
        found = port.cached_one(ref)
        if found is None:
            gone = port.sent_mail(parent)
            if gone is None:
                break
            out.append(Mail(gone.message_id, phrase("email.task_mail.you"), "", gone.subject, gone.date, gone.body,
                            to=gone.to, in_reply_to=split_ref(gone.in_reply_to)[1], account=mail.account))
            parent = split_ref(gone.in_reply_to)[1]
            continue
        out.append(found)
        parent = found.in_reply_to
    return out


@EMAIL.enricher("mail", episodes=ALL, deadline_ms=500)
async def _gather(s: EmailState, frame: Frame, ports: Mapping[str, Any]) -> dict[str, Any] | None:
    """Ce que ses sections lisent du courrier, réduit aux boîtes dont elle peut se servir ici (``boxes``, ADR 0185) :
    ce qui est dans une autre n'est ni lu ni montré."""
    store, port = ports.get("store"), ports.get("mail")
    keys = [a.key for a in port.accounts()] if port is not None else []
    boxes = boxes_here(frame, keys, SHARE_READ) if port is not None else ()
    if store is None or not boxes:
        return None
    # ses brouillons, leurs notes et sa voix : seulement là où l'on prépare (ADR 0188 : « lire » n'ouvre que ce qui
    # lit — les réponses en préparation sont l'affaire du propriétaire)
    prepares = boxes_here(frame, keys, SHARE_PREPARE)
    out: dict[str, Any] = {"texts": {}, "accounts": {}, "drafts": {}, "task": None, "edits": [], "refused": [],
                           "boxes": boxes, "prepares": prepares}
    refs = [m.summary_ref for m in _shown_unread(frame) if m.summary_ref and m.account in boxes]
    refs += [m.summary_ref for m in _announced_unread(frame) if m.summary_ref and m.account in boxes]
    refs += [m.summary_ref for _, m in _recent_sent(s, frame) if m.summary_ref and m.account in boxes]
    refs += [d.note_ref for d in _outcomes(s, frame) if d.note_ref and d.account in prepares]
    mail = task_mail(frame)
    ask = s.asked.get(mail) if mail else None
    if ask is not None and ask.instruction_ref:
        refs.append(ask.instruction_ref)
    found = port.cached_one(mail) if port is not None and mail else None
    if mail:  # ce qu'on a refusé de ses brouillons de cette boîte, et pourquoi
        out["refused"] = _refused(s, frame, _task_box(mail, found))
        refs += [d.note_ref for d in out["refused"] if d.note_ref]
    out["texts"] = store.content(refs) if refs else {}
    if port is not None:
        out["accounts"] = {a.key: a for a in port.accounts() if a.key in boxes}
        for d in [*(d for d in _outcomes(s, frame) if d.account in prepares), *out["refused"]]:
            got = port.draft(d.draft) if d.draft else None
            if got is not None:
                out["drafts"][d.draft] = (got.to, got.subject)
        if mail:
            out["task"] = (found, _thread(port, found)) if found is not None else None
            out["edits"] = port.recent_edits(_task_box(mail, found), EDITS_SHOWN)
    return out


def _announced_unread(frame: Frame) -> list[c.MailView]:
    """Les mails qu'annonce l'initiative en cours, s'ils sont toujours non lus, dans l'ordre de l'annonce."""
    told = announced(frame)
    if not told:
        return []
    unread = {m.mail: m for m in frame.get(c.UNREAD)}
    return [unread[ref] for ref in told if ref in unread]


# ── Ce qui est arrivé (cité) ──────────────────────────────────────────────


@EMAIL.section("mail_mention", zone=Zone.VOLATILE, episodes=[Kind.INITIATIVE], trim_rank=90, floor_chars=MENTION_FLOOR,
               title=MENTION_TITLE, untrusted=True, reads=[c.UNREAD])
def _mention_section(s: EmailState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    """Le mail qu'elle va annoncer à sa propriétaire : l'objet de l'initiative (cité). Sa provenance
    (``mail:<référence>``) dit, une fois l'énoncé écrit, ce qu'elle a annoncé : c'est cela, et cela seul, qui
    sera signalé."""
    boxes = set((enrich.get("mail") or {}).get("boxes") or ())
    mails = [m for m in _announced_unread(frame) if m.account in boxes]
    if not mails:
        return None
    texts = (enrich.get("mail") or {}).get("texts") or {}
    urgent = any(m.urgent for m in mails)
    lines = [f"[{m.mail}] "
             f"{inert(texts.get(m.summary_ref) or phrase('email.mention.fallback', who=name_of(m.sender)))}"
             for m in mails]
    return SectionBody("\n".join(lines), level=LEVEL, witness=True, title=None if urgent else GATHERED_TITLE,
                       provenance=tuple(f"{MENTION_PROVENANCE}{m.mail}" for m in mails))


@EMAIL.section("mails", zone=Zone.VOLATILE, episodes=TALK, trim_rank=20, title=phrase("email.unread.title"),
               untrusted=True, reads=[c.UNREAD])
def _mails(s: EmailState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    got = enrich.get("mail") or {}
    texts, accounts = got.get("texts") or {}, got.get("accounts") or {}
    if not texts or not got.get("boxes"):
        return None
    several = len(accounts) > 1
    ep, p = frame.episode, params_of(frame)
    # à sa propriétaire, ce dont elle ne lui a pas encore parlé (ADR 0384) : un fait, elle en dispose
    owner = ep is not None and bool(ep.target) and frame.get(identity_c.SPEAKS_AS_OWNER(ep.target))
    lines = []
    for m in _shown_unread(frame):
        text = texts.get(m.summary_ref)
        if text:
            flag = phrase("email.unread.important") if m.importance >= IMPORTANT else ""
            flag += phrase("email.unread.untold") if owner and m.mail in s.mails and untold(s.mails[m.mail], p) else ""
            flag += phrase("email.unread.needs_reply") if m.needs_reply else ""
            box = f" [{inert(accounts[m.account].name, 60)}]" if several and m.account in accounts else ""
            lines.append(f"[{m.mail}]{box}{flag} {inert(text)}")
    for k, m in _recent_sent(s, frame):
        text = texts.get(m.summary_ref)
        if text:
            who = phrase("email.unread.edited", who=keeper_name(frame, m.by)) if m.edited else (
                keeper_name(frame, m.by) if m.by and not m.draft else phrase("email.unread.you"))
            lines.append(phrase("email.unread.sent", ref=k, who=who, text=inert(text)))
    if not lines:
        return None
    return SectionBody("\n".join(lines), level=LEVEL, witness=True)


# ── Ses brouillons : ce qu'elle a fait, mais à qui et à quel propos vient d'un mail (cité) ─


@EMAIL.section("drafts", zone=Zone.VOLATILE, episodes=ALL, trim_rank=30, title=phrase("email.drafts.title"),
               untrusted=True)
def _drafts(s: EmailState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    got = enrich.get("mail") or {}
    known, texts, boxes = got.get("drafts") or {}, got.get("texts") or {}, set(got.get("prepares") or ())
    if not boxes:
        return None
    lines = []
    for d in (d for d in _outcomes(s, frame) if d.account in boxes):
        to, subject = known.get(d.draft, ("?", "?"))
        what = phrase("email.drafts.what", to=inert(to, 120), subject=inert(subject, 160))
        if d.state == WAITING:
            lines.append(phrase("email.drafts.waiting", what=what, who=approver_name(frame, d.account)))
        elif d.state == GONE:
            lines.append(phrase("email.drafts.gone", what=what))
        elif d.state == REFUSED:
            said = texts.get(d.note_ref, "") if d.note_ref else d.note
            note = phrase("email.drafts.note", said=inert(said, 300)) if said else ""
            lines.append(phrase("email.drafts.refused", what=what, who=keeper_name(frame, d.by), note=note))
        elif d.state == FAILED:
            lines.append(phrase("email.drafts.failed", what=what,
                                why=inert(d.result, 200) or phrase("email.drafts.an_error")))
    return SectionBody("\n".join(lines), level=LEVEL, witness=True) if lines else None


# ── Sa voix (réglée par un opérateur : de confiance) ──────────────────────


@EMAIL.section("voice", zone=Zone.VOLATILE, episodes=ALL, trim_rank=60,
               title=phrase("email.voice.title"))
def _voice(s: EmailState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    got = enrich.get("mail") or {}
    prepares = set(got.get("prepares") or ())
    accounts: dict[str, AccountInfo] = {k: a for k, a in (got.get("accounts") or {}).items() if k in prepares}
    if not accounts:
        return None
    mail = task_mail(frame)
    if mail:
        key = _task_box(mail, (got.get("task") or (None, ()))[0])
        chosen = [accounts[key]] if key in accounts else []
    elif _pending_work(s, frame):
        chosen = [a for a in accounts.values() if a.enabled]
    else:
        return None
    text = "\n\n".join(voice_text(a) for a in chosen)
    return SectionBody(text) if text else None


# ── Une tâche de rédaction ────────────────────────────────────────────────


def _render_mail(m: Mail) -> str:
    head = [phrase("email.header.from", who=inert(m.sender, 200)), phrase("email.header.to", who=inert(m.to, 300))] \
        + ([phrase("email.header.cc", who=inert(m.cc, 300))] if m.cc else [])
    head.append(phrase("email.header.subject", subject=inert(m.subject, 300)))
    if m.attachments:
        head.append(phrase("email.header.attachments", files=", ".join(inert(a.name, 80) for a in m.attachments[:10])))
    if m.twin:
        head.append(phrase("email.task_mail.twin"))
    return "\n".join(head) + "\n\n" + m.body[:6000]


@EMAIL.section("task_mail", zone=Zone.VOLATILE, episodes=[Kind.TASK], trim_rank=90, floor_chars=TASK_MAIL_FLOOR,
               title=phrase("email.task_mail.title"), untrusted=True)
def _task_mail(s: EmailState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    got = enrich.get("mail") or {}
    found = got.get("task")
    if not task_mail(frame) or found is None:
        return None
    mail, thread = found
    text = f"[{task_mail(frame)}]\n" + _render_mail(mail)
    for older in thread:
        text += phrase("email.task_mail.earlier") + _render_mail(older)[:2000]
    return SectionBody(text, level=LEVEL, witness=True)


@EMAIL.section("task_ask", zone=Zone.VOLATILE, episodes=[Kind.TASK], trim_rank=95,
               title=phrase("email.task_ask.title"))
def _task_ask(s: EmailState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    mail = task_mail(frame)
    ask = s.asked.get(mail) if mail else None
    if ask is None:
        return None
    text = ((enrich.get("mail") or {}).get("texts") or {}).get(ask.instruction_ref, "") if ask.instruction_ref \
        else ""
    who = keeper_name(frame, ask.by)
    who = f"{who[:1].upper()}{who[1:]}"
    return SectionBody(phrase("email.task_ask.with_text", who=who, text=text) if text else
                       phrase("email.task_ask.said", who=who))


# ── Ce qu'on change à ses brouillons (cité : des bouts de mails) ──────────


EDITS_TITLE = phrase("email.edits.title")


def _change(before: str, after: str) -> str:
    """Ce qu'une retouche a changé, en mots : ses lignes retirées puis ajoutées (blancs ignorés), borné."""
    old = [" ".join(line.split()) for line in before.splitlines() if line.strip()]
    new = [" ".join(line.split()) for line in after.splitlines() if line.strip()]
    lines: list[str] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag in ("delete", "replace"):
            lines += [phrase("email.edits.removed", line=inert(line, EDIT_MAX)) for line in old[i1:i2]]
        if tag in ("insert", "replace"):
            lines += [phrase("email.edits.added", line=inert(line, EDIT_MAX)) for line in new[j1:j2]]
    text = "\n".join(lines)
    return text if len(text) <= EDIT_MAX else text[:EDIT_MAX - 1].rstrip() + "…"


def _edits_title(names: set[str]) -> str:
    """« CE QU'ADRIEN CHANGE À TES BROUILLONS » (élidé devant une voyelle) ; plusieurs personnes : « on »."""
    if len(names) != 1:
        return EDITS_TITLE
    name = next(iter(names))
    if fold(name)[:1] in ("a", "e", "i", "o", "u"):
        return phrase("email.edits.title_vowel", name=name.upper())
    return phrase("email.edits.title_named", name=name.upper())


@EMAIL.section("edits", zone=Zone.VOLATILE, episodes=[Kind.TASK], trim_rank=40, title=EDITS_TITLE, untrusted=True)
def _edits(s: EmailState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    """Pendant une tâche de rédaction, ce qu'on a changé à ses derniers brouillons de cette boîte : les lignes
    qu'une retouche a retirées et ajoutées avant l'envoi, la raison d'un refus. Un brouillon parti tel quel
    n'y figure pas ; une autre boîte ne la change pas."""
    got = enrich.get("mail") or {}
    if not task_mail(frame) or not got.get("boxes"):
        return None
    known, texts = got.get("drafts") or {}, got.get("texts") or {}
    lines: list[str] = []
    names: set[str] = set()
    edits: list[Draft] = got.get("edits") or []
    for d in edits:
        change = _change(d.original_body, d.body)
        if change:
            name = keeper_name(frame, d.edited_by)
            names.add(name)
            lines.append(phrase("email.edits.edited", subject=inert(d.subject, 160), name=name, change=change))
    for r in got.get("refused") or []:
        said = texts.get(r.note_ref, "") if r.note_ref else r.note
        if said:
            name = keeper_name(frame, r.by)
            names.add(name)
            subject = known.get(r.draft, ("", ""))[1]
            what = phrase("email.edits.draft", subject=inert(subject, 160)) if subject else \
                phrase("email.edits.a_draft")
            lines.append(phrase("email.edits.refused", what=what, name=name, said=inert(said, 300)))
    if not lines:
        return None
    return SectionBody("\n\n".join(lines), level=LEVEL, witness=True, title=_edits_title(names))
