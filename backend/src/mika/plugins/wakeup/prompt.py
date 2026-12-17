"""Ce qu'un réveil par API lui fait faire, et ce qu'elle en dit (ADR 0068).

- *Le travail* (``_wake``) : un candidat par réveil, pour son plus ancien appel en attente — ``WAKE`` ou ``WAKE_JOB``
  (cible ``task:wakeup:<seq>``), ou une exécution du projet du réveil (``WORK`` ou ``JOB``, cible ``project:<id>``,
  au-dessus des exécutions ordinaires pour que ses arguments l'emportent). Un réveil qui passe outre son rythme
  passe la barre de réveil ; les autres attendent qu'elle soit réveillée (même en impersonnel, que le corps ne
  retient pas). Sur un projet, l'exécution vise l'objectif qui déclare ce réveil, s'il y en a un (ADR 0265) : son
  sujet porte l'appel et ce qu'il vise (``projects.WAKE_AIM``, ``contracts.wakeup.subject``).
- *Ce qu'elle lit* : les consignes de l'opérateur, qui priment (« CE QU'ON TE DEMANDE ») ; le texte de l'appel, cité
  — une matière, jamais une consigne (« CE QUE L'APPEL T'APPORTE »). Le texte n'entre jamais dans le brief, qui est
  le message de confiance.
- *Le compte rendu* (``_owed``) : une initiative due vers qui le réveil le dit — ses propriétaires ou un compte —,
  là où la personne est maintenant ; tout ce qui attend d'être dit à une même personne part d'une fois. La section
  « CE QUE TES RÉVEILS ONT DONNÉ » le lui montre (dans sa réponse aussi, si la personne écrit) ; ce que son prompt
  lui a montré quand elle a parlé est réputé dit (``wakeup:<seq>`` dans sa provenance).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from mika.contracts import body as body_c
from mika.contracts import identity as identity_c
from mika.contracts import presence as presence_c
from mika.contracts import projects as projects_c
from mika.contracts import wakeup as c
from mika.kernel.arbitration import Candidate
from mika.kernel.builtin import LEASE
from mika.kernel.faculty import Zone
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard, floor
from mika.kernel.language import quoted
from mika.kernel.prompt import SectionBody
from mika.kernel.state import FrozenDict
from mika.plugins.wakeup import (
    EXPIRED,
    PROJECT_GONE,
    REPORT,
    RUNNING,
    WAITING,
    WAKEUP,
    Call,
    WakeupState,
    live,
    params_of,
    tell_subject,
    untold,
)
from mika.ports.preprocess import inert
from mika.vocab.episodes import (
    CONVERSATIONAL,
    PROJECT_KINDS,
    WAKE_KINDS,
    Kind,
    project_target,
    task_target,
    workshop,
)
from mika.vocab.phrasebook import family, phrase
from mika.vocab.privacy import Sensitivity

#: un appel qui attend qu'elle soit réveillée : au-dessus du seuil de ses épisodes, sous la barre de réveil
EVIDENCE = 12.0
#: sur un projet : au-dessus des exécutions ordinaires (12 au plus) — ses arguments l'emportent sur la ligne
PROJECT_EVIDENCE = 13.0
#: un réveil qui passe outre son rythme : au-dessus de la barre de réveil (comme un rappel urgent)
ROUSE_EVIDENCE = body_c.WAKE_BAR + 2.0
#: les épisodes qui traitent un appel
HANDLING = [*sorted(WAKE_KINDS), *sorted(PROJECT_KINDS)]
#: ce qu'une section montre d'un compte rendu, et de ce qu'il faudrait, au plus
REPORT_SHOWN = 1200
NEED_SHOWN = 200
#: au plus tant de comptes rendus dans la section (les suivants viendront à leur tour) : elle tient alors en entier
#: sous son plancher — une section coupée en partie compterait pour dite en entier
REPORTS_SHOWN = 2
REPORTS_FLOOR = 3600


def call_of_episode(s: WakeupState, frame: Frame) -> Call | None:
    """L'appel que traite cet épisode (en cours), sinon ``None``."""
    ep = frame.episode
    if ep is None or ep.kind not in (*WAKE_KINDS, *PROJECT_KINDS):
        return None
    n = c.call_of(ep.attrs.get("subject"))
    call = s.calls.get(n) if n is not None else None
    return call if call is not None and call.status == RUNNING else None


# ── À qui le dire ─────────────────────────────────────────────────────────


def address_of(frame: Frame, person: str) -> str | None:
    """Où lui écrire : là où la personne est maintenant (connectée), sinon où on peut lui écrire absente."""
    return identity_c.reach_now(frame, person)


def _hears(frame: Frame, address: str) -> bool:
    """Peut-on lui dire un compte rendu (« personnel », elle en est la destinataire) à cette adresse ?"""
    channel = frame.get(identity_c.IDENTITY(address)).channel or "web"
    return frame.get(identity_c.DISCLOSURE((address, channel, False))).admits(Sensitivity.PERSONAL, witness=True)


def recipient(frame: Frame, call: Call) -> tuple[str, str] | None:
    """(personne, adresse) à qui dire ce que l'appel a donné — ou personne : aucune adresse, ou un compte qui
    ne peut pas l'entendre."""
    if call.notify == c.NOBODY:
        return None
    if call.notify == c.OWNERS:
        for person in frame.get(identity_c.OWNERS):
            address = address_of(frame, person)
            if address is not None:
                return person, address
        return None
    person = frame.get(identity_c.PERSON(call.notify)) or call.notify
    address = address_of(frame, person)
    if address is None:
        return None
    if not frame.get(identity_c.IS_OWNER(person)) and not _hears(frame, address):
        return None
    return person, address


def for_person(frame: Frame, call: Call, person: str) -> bool:
    """Ce compte rendu est-il pour cette personne ?"""
    if call.notify == c.OWNERS:
        return bool(frame.get(identity_c.IS_OWNER(person)))
    return call.notify != c.NOBODY and (frame.get(identity_c.PERSON(call.notify)) or call.notify) == person


def reader(frame: Frame, call: Call) -> str:
    """À qui ira le compte rendu, en mots."""
    if call.notify == c.NOBODY:
        return ""
    if call.notify == c.OWNERS:
        names = [n for n in (frame.get(identity_c.IDENTITY(o)).name for o in frame.get(identity_c.OWNERS)) if n]
        return quoted(inert(names[0], 60)) if len(names) == 1 else phrase("wakeup.reader.owners")
    name = frame.get(identity_c.IDENTITY(call.notify)).name
    return quoted(inert(name, 60)) if name else phrase("wakeup.reader.someone")


def _cut(text: str, limit: int) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _tellable(call: Call, frame: Frame, p: Any) -> bool:
    return (untold(call) and frame.now - call.done_at <= p.too_late_us and call.tell_tries < p.tell_tries
            and frame.now >= call.tell_after)


# ── Ce qu'elle lit ────────────────────────────────────────────────────────


def _reports(s: WakeupState, frame: Frame) -> list[Call]:
    """Les comptes rendus à dire à la personne de cet épisode, les plus récents."""
    ep = frame.episode
    if ep is None or not ep.target:
        return []
    person = frame.get(identity_c.PERSON(ep.target)) or ep.target
    p = params_of(frame)
    got = [x for x in s.calls.values() if untold(x) and frame.now - x.done_at <= p.too_late_us
           and for_person(frame, x, person)]
    return sorted(got, key=lambda x: x.seq)[-REPORTS_SHOWN:]


@WAKEUP.enricher("wakeup", episodes=[*HANDLING, *sorted(CONVERSATIONAL)], deadline_ms=300,
                 reads=[identity_c.PERSON, identity_c.IS_OWNER])
async def _texts(s: WakeupState, frame: Frame, ports: Mapping[str, Any]) -> dict[str, str] | None:
    store = ports.get("store")
    call = call_of_episode(s, frame)
    calls = [call] if call is not None else _reports(s, frame)
    refs = [r for x in calls for r in (x.text_ref, x.instructions_ref, x.report_ref, x.need_ref) if r]
    if store is None or not refs:
        return None
    return store.content(refs)


def conclusion(call: Call) -> str:
    """Comment conclure : ``report_wake``, ou ``report_run`` sur un projet."""
    if call.project:
        return phrase("wakeup.order.conclude_project")
    return phrase("wakeup.order.conclude", tool=REPORT)


@WAKEUP.section("wake_order", zone=Zone.VOLATILE, episodes=HANDLING, trim_rank=95, title=phrase("wakeup.order.title"),
                reads=[identity_c.IDENTITY, identity_c.OWNERS])
def _order(s: WakeupState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    call = call_of_episode(s, frame)
    if call is None:
        return None
    texts = enrich.get("wakeup") or {}
    what = phrase("wakeup.order.label", label=inert(call.label, 300)) if call.label else ""
    lines = [phrase("wakeup.order.head", endpoint=inert(call.endpoint, 40), label=what)]
    instructions = texts.get(call.instructions_ref, "").strip() if call.instructions_ref else ""
    if instructions:
        lines.append(phrase("wakeup.order.instructions") + "\n" + instructions)
    else:
        lines.append(phrase("wakeup.order.no_instructions"))
    lines.append(phrase("wakeup.order.cited"))
    who = reader(frame, call)
    lines.append(phrase("wakeup.order.reader", who=who) if who else phrase("wakeup.order.no_reader"))
    lines.append(conclusion(call))
    return SectionBody("\n".join(lines), provenance=(c.subject(call.seq),))


@WAKEUP.section("wake_text", zone=Zone.VOLATILE, episodes=HANDLING, trim_rank=80, floor_chars=1200,
                title=phrase("wakeup.text.title"), untrusted=True)
def _text(s: WakeupState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    call = call_of_episode(s, frame)
    if call is None:
        return None
    text = (enrich.get("wakeup") or {}).get(call.text_ref, "") if call.text_ref else ""
    return SectionBody(text or phrase("wakeup.text.forgotten"), level=int(Sensitivity.PERSONAL))


def report_line(call: Call, texts: Mapping[str, str]) -> str:
    what = phrase("wakeup.reports.what_label", endpoint=inert(call.endpoint, 40), label=inert(call.label, 120)) \
        if call.label else phrase("wakeup.reports.what", endpoint=inert(call.endpoint, 40))
    # le projet archivé : la raison gardée au journal est ``PROJECT_GONE`` (sa phrase dite est dans sa voix)
    outcome = phrase("wakeup.reports.project_gone") if call.status == EXPIRED and call.reason else \
        family("wakeup.reports.outcome").get(call.status, call.status)
    head = "- " + phrase("wakeup.reports.line", what=what, outcome=outcome)
    said = texts.get(call.report_ref, "") if call.report_ref else ""
    if said.strip():
        head += phrase("wakeup.reports.report", report=_cut(said, REPORT_SHOWN))
    need = texts.get(call.need_ref, "") if call.need_ref else ""
    if need.strip():
        head += phrase("wakeup.reports.need", need=_cut(need, NEED_SHOWN))
    return head


@WAKEUP.section("wake_reports", zone=Zone.VOLATILE, episodes=CONVERSATIONAL, trim_rank=20,
                floor_chars=REPORTS_FLOOR, title=phrase("wakeup.reports.title"), untrusted=True,
                reads=[identity_c.PERSON, identity_c.IS_OWNER])
def _reports_section(s: WakeupState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    calls = _reports(s, frame)
    if not calls:
        return None
    texts = enrich.get("wakeup") or {}
    return SectionBody(phrase("wakeup.reports.head") + "\n" + "\n".join(report_line(x, texts) for x in calls),
                       level=int(Sensitivity.PERSONAL), witness=True,
                       provenance=tuple(c.subject(x.seq) for x in calls))


# ── Les candidats ─────────────────────────────────────────────────────────


def _awake(frame: Frame) -> bool:
    return frame.get(body_c.SLEEP) is body_c.SleepPhase.AWAKE and not frame.get(body_c.NIGHT_WAKING)


def _project_active(project: int) -> Guard:
    return Guard("projet actif", predicate=lambda view, n=project: view.get(projects_c.STATUS(n)) == projects_c.ACTIVE)


def _blocked(call: Call, frame: Frame) -> str:
    """Ce qui retient cet appel par lui-même (vide : rien) — sans regarder les autres appels."""
    if call.expires_at and frame.now >= call.expires_at:
        return "il a expiré"
    if frame.now < call.retry_at:
        return f"il repart après {'une panne' if call.tries else 'une fin sans suite'}, dans un instant"
    if not call.rouse and not _awake(frame):
        return "elle dort : il attend son réveil (ce réveil ne passe pas outre son rythme)"
    if call.project:
        status = frame.get(projects_c.STATUS(call.project))
        if status != projects_c.ACTIVE:
            return PROJECT_GONE if status in ("", projects_c.ARCHIVED) else "son projet est en pause"
        if frame.get(LEASE(projects_c.run_lease(call.project))) is not None:
            return "une exécution de son projet est en cours"
        if frame.get(projects_c.OUTGOING(call.project)):
            return "quelque chose sort de l'atelier de son projet (une commande, un envoi)"
    return ""


def plan(s: WakeupState, frame: Frame) -> dict[int, str]:
    """Pour chaque appel en attente, pourquoi il attend encore (vide : il part). Un à la fois par réveil, le plus
    ancien d'abord ; et un seul par projet — deux candidats sur la même ligne mêleraient leurs gardes (l'annulation
    de l'un ferait tomber l'autre). Le proposeur et la console lisent ce même plan."""
    running = {x.endpoint for x in s.calls.values() if x.status == RUNNING}
    heads: set[str] = set()
    projects: set[int] = set()
    out: dict[int, str] = {}
    for call in sorted((x for x in s.calls.values() if x.status == WAITING), key=lambda x: x.seq):
        if call.endpoint in running:
            out[call.seq] = "un autre appel de ce réveil est en cours"
            continue
        if call.endpoint in heads:
            out[call.seq] = "un appel plus ancien de ce réveil passe d'abord"
            continue
        heads.add(call.endpoint)
        reason = _blocked(call, frame)
        if not reason and call.project in projects:
            reason = "un appel plus ancien sur le même projet passe d'abord"
        if not reason and call.project:
            projects.add(call.project)
        out[call.seq] = reason
    return out


def why_waiting(call: Call, s: WakeupState, frame: Frame) -> str:
    """Pourquoi cet appel attend encore, en mots (vide : il peut partir — son corps ou le plafond des exécutions d'un
    projet peuvent encore le retenir un moment)."""
    return plan(s, frame).get(call.seq, "") if call.status == WAITING else ""


@WAKEUP.propose(kinds=HANDLING, reasons={c.WAKE: (0.0, ROUSE_EVIDENCE)},
                reads=[c.STATUS, body_c.SLEEP, body_c.NIGHT_WAKING, projects_c.STATUS, projects_c.OUTGOING, LEASE,
                       projects_c.WAKE_AIM])
def _wake(s: WakeupState, frame: Frame) -> list[Candidate]:
    """Chaque appel que le plan laisse partir. Sur un projet, l'exécution vise l'objectif qui déclare ce réveil,
    s'il y en a un (ADR 0265) : son sujet le porte, à la suite de l'appel."""
    out = []
    for n, reason in plan(s, frame).items():
        if reason:
            continue
        call = s.calls[n]
        guards: tuple[Guard, ...] = (live(call.seq),)
        aim = ""
        if call.project:
            kind, target = (Kind.JOB if call.plain else Kind.WORK), project_target(call.project)
            bundles = ("projects", "workshop", *call.bundles)
            evidence = ROUSE_EVIDENCE if call.rouse else PROJECT_EVIDENCE
            resource = projects_c.run_lease(call.project)
            guards += (_project_active(call.project),)
            aim = frame.get(projects_c.WAKE_AIM((call.project, call.endpoint))) or ""
        else:
            kind, target = (Kind.WAKE_JOB if call.plain else Kind.WAKE), task_target(c.OWNER, str(call.seq))
            bundles = ("wakeup", *call.bundles)
            evidence = ROUSE_EVIDENCE if call.rouse else EVIDENCE
            resource = workshop(f"reveil-{call.endpoint}")
        out.append(Candidate(kind, target, c.WAKE, evidence, resources=frozenset({resource}), guards=guards,
                             args=FrozenDict({"bundles": ",".join(dict.fromkeys(bundles)),
                                              "subject": c.subject(call.seq, aim), c.NOTIFY_ARG: call.notify})))
    return out


def _any_untold(calls: tuple[int, ...]) -> Guard:
    """L'initiative ne vaut que tant qu'il reste quelque chose à dire (sa réponse l'a emporté : plus rien à faire)."""
    return Guard("compte rendu d'un réveil",
                 predicate=lambda view, ns=calls: any(view.get(c.UNTOLD(n)) is True for n in ns))


def tell_brief(calls: list[Call]) -> str:
    if all(x.plain for x in calls):
        return phrase("wakeup.tell.plain")
    if len(calls) == 1:
        return phrase("wakeup.tell.one")
    return phrase("wakeup.tell.many")


@WAKEUP.propose(kinds=[Kind.INITIATIVE], reasons={c.DONE: (0.0, ROUSE_EVIDENCE)},
                reads=[c.UNTOLD, identity_c.PERSON, identity_c.HANDLES, identity_c.REACHABLE, identity_c.OWNERS,
                       identity_c.IS_OWNER, identity_c.IDENTITY, identity_c.DISCLOSURE, presence_c.PRESENT])
def _owed(s: WakeupState, frame: Frame) -> list[Candidate]:
    """Ce que des réveils ont donné se dit à qui ils le disent, là où la personne est maintenant : une initiative
    par personne, pour tout ce qui l'attend."""
    p = params_of(frame)
    groups: dict[tuple[str, str], list[Call]] = {}
    for call in sorted(s.calls.values(), key=lambda x: x.seq):
        if not _tellable(call, frame, p):
            continue
        got = recipient(frame, call)
        if got is not None:
            groups.setdefault(got, []).append(call)
    out = []
    for (_person, address), calls in groups.items():
        seqs = tuple(x.seq for x in calls)
        evidence = ROUSE_EVIDENCE if any(x.rouse for x in calls) else EVIDENCE
        out.append(Candidate(Kind.INITIATIVE, address, c.DONE, evidence, resources=frozenset({floor(address)}),
                             guards=(_any_untold(seqs),),
                             args=FrozenDict({f"brief:{c.OWNER}": tell_brief(calls), "subject": tell_subject(seqs)})))
    return out


# ── Les briefs ────────────────────────────────────────────────────────────


def wake_brief(frame: Frame, req: Any) -> str:
    """Le tour d'un réveil sans projet : personne ne lit ce qu'elle écrit ici."""
    ep = frame.episode
    if ep is not None and ep.kind == Kind.WAKE_JOB:
        return phrase("wakeup.brief.plain", tool=REPORT)
    return phrase("wakeup.brief.own", tool=REPORT)


def project_brief(frame: Frame, req: Any) -> str:
    """Le tour d'un réveil sur un projet : une exécution de ce projet, qui traite l'appel."""
    plain = frame.episode is not None and frame.episode.kind == Kind.JOB
    head = phrase("wakeup.brief.project_plain") if plain else phrase("wakeup.brief.project_own")
    return phrase("wakeup.brief.project", head=head)


def or_wake(brief: Callable[[Frame, Any], str]) -> Callable[[Frame, Any], str]:
    """Le brief d'une exécution de projet, ou celui d'un réveil quand c'est un réveil qui la lance (son sujet)."""

    def chosen(frame: Frame, req: Any) -> str:
        ep = frame.episode
        if ep is not None and c.call_of(ep.attrs.get("subject")) is not None:
            return project_brief(frame, req)
        return brief(frame, req)

    return chosen
