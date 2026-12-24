"""Ce qu'elle sait, en parlant, de ce qu'elle a demandé sur les machines, et ce qui la pousse à dire ce que c'est
devenu (ADR 0333) — sur le modèle des services extérieurs (ADR 0064).

- La section « CE QUE TU AS FAIT SUR SES MACHINES » (réponse et initiative, pour la personne en face) : ce qui
  attend encore un accord, ce qui tourne, et ce qui est revenu — fait, raté, refusé, expiré. Ce que la machine a
  écrit est lu dans la base du bastion (masqué, borné) et cité : une donnée. Ce que son prompt lui a montré quand elle
  a parlé est réputé dit (``bastion:<proposition>`` dans sa provenance).
- L'initiative due (``bastion_done``) : un acte fait après un accord (ou trop long pour sa réponse) se dit, vers là
  où la personne est maintenant — comme un service qui a rendu (``agency.OWED``) ; une garde l'annule si c'est déjà
  dit.
- La section « LE TERMINAL DE CE FIL » (ADR 0343, en réponse, dans le fil de travail lié à une machine) : la machine
  du fil, le terminal de la personne ouvert ou pas (son compte, depuis quand, « Un par un » ou « Tout accepter »),
  coupée ou pas, et ce qu'elle peut y faire. Lue de sa présence (``presence.presence``), le seul endroit qui la
  calcule.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from mika.contracts import identity as identity_c
from mika.contracts import presence as presence_c
from mika.contracts import runtime as rt
from mika.contracts.bastion import (
    CARDS,
    DONE_REASON,
    OP_PROCEDURE,
    OP_READ,
    OP_TYPE,
    OP_WRITE,
    PROVENANCE,
    UNTOLD,
)
from mika.kernel.arbitration import Candidate
from mika.kernel.clock import DAY, local
from mika.kernel.faculty import Zone
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard, floor
from mika.kernel.prompt import SectionBody
from mika.kernel.state import FrozenDict
from mika.plugins.bastion import BASTION, BastionState, Request
from mika.plugins.bastion.cards import NAME_SHOWN, name_of
from mika.plugins.bastion.exchange_words import mask_of
from mika.plugins.bastion.measures import measure_words
from mika.plugins.bastion.presence import presence
from mika.plugins.bastion.tools import FLOOR, failed_words, masker_of, outcome_lines
from mika.ports.bastion import USER_MAX
from mika.ports.exchanges import HTTP, TALK
from mika.ports.preprocess import cite, inert
from mika.ports.relays import PING, SCAN
from mika.vocab.episodes import CONVERSATIONAL, Kind, lent_point
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity

#: au plus tant de demandes dans la section
SHOWN_MAX = 4
#: ce que la section montre au plus de ce qu'un acte a donné
SHOWN_CHARS = 4_000
#: passé ce délai, ce qui est revenu ne se dit plus
TOO_LATE = DAY
#: la force de l'initiative due (comme un service qui a rendu après un accord)
EVIDENCE = 12.0


def _handles(frame: Frame) -> tuple[str, ...]:
    ep = frame.episode
    if ep is None or not ep.target:
        return ()
    person = frame.get(identity_c.PERSON(ep.target)) or ep.target
    return tuple(frame.get(identity_c.HANDLES(person)) or (ep.target,))


def _relevant(s: BastionState, frame: Frame) -> list[Request]:
    handles = set(_handles(frame))
    if not handles:
        return []
    # ce qu'un agent a demandé avec ses outils n'est pas d'elle (ADR 0394) : elle le relit dans l'historique
    out = [r for r in s.requests.values() if r.target in handles and r.capability in CARDS and not lent_point(r.request)
           and (r.status in (rt.WAITING, rt.APPROVED)
                or (r.status in rt.FINAL and not r.told and frame.now - r.done_at <= TOO_LATE))]
    return sorted(out, key=lambda r: r.proposal)[-SHOWN_MAX:]


@BASTION.enricher("servers", episodes=CONVERSATIONAL, deadline_ms=300)
async def _outcomes(s: BastionState, frame: Frame, ports: Mapping[str, Any]) -> dict[str, Any] | None:
    """Le nom des machines, et ce que chaque acte fini a donné, lu dans la base du bastion (masqué)."""
    store = ports.get("bastion")
    reqs = _relevant(s, frame)
    if store is None or not reqs:
        return None
    names: dict[int, str] = {}
    texts: dict[int, str] = {}
    for r in reqs:
        if r.relay:
            names[r.proposal], texts[r.proposal] = measure_words(store, r, SHOWN_CHARS, mask_of(ports, r.person))
            continue
        machine = store.machine(r.machine)
        names[r.proposal] = inert(machine.name, NAME_SHOWN) if machine is not None else "—"
        if r.status == rt.ANSWERED and (not r.background or r.op == OP_TYPE):
            mask = masker_of(ports.get("bastion_hands"), machine, (r.person,))  # relu avec le coffre, maintenant
            texts[r.proposal] = "\n".join(outcome_lines(store, r, SHOWN_CHARS, mask))
        elif r.status == rt.FAILED and machine is not None:
            texts[r.proposal] = failed_words(store, r, machine)
    return {"names": names, "texts": texts}


def what_words(op: str, machine: str) -> str:
    """Ce qu'elle a demandé, nommé par sa sorte et sa machine."""
    if op == OP_READ:
        return phrase("bastion.section.what_read", machine=machine)
    if op == OP_WRITE:
        return phrase("bastion.section.what_write", machine=machine)
    if op == OP_PROCEDURE:
        return phrase("bastion.section.what_procedure", machine=machine)
    if op == OP_TYPE:
        return phrase("bastion.section.what_type", machine=machine)
    if op == PING:
        return phrase("bastion.relays.section.ping", relay=machine)
    if op == SCAN:
        return phrase("bastion.relays.section.scan", relay=machine)
    if op == HTTP:
        return phrase("bastion.relays.section.http", relay=machine)
    if op == TALK:
        return phrase("bastion.relays.section.talk", relay=machine)
    return phrase("bastion.section.what_run", machine=machine)


def line(r: Request, frame: Frame, names: Mapping[int, str], texts: Mapping[int, str]) -> str:
    """Où en est une demande : ses mots à elle ; ce que la machine a écrit, cité en dessous — une donnée."""
    what = what_words(r.op, names.get(r.proposal, "—"))
    if r.status == rt.WAITING:
        who = phrase("bastion.section.by_you") if r.decider == r.target \
            else phrase("bastion.section.by_owner", name=name_of(frame, r.owner))
        return "- " + phrase("bastion.section.waiting", what=what, who=who)
    if r.status == rt.APPROVED:
        return "- " + phrase("bastion.section.running", what=what)
    if r.status == rt.ANSWERED:
        if r.background and r.op == OP_TYPE:  # tapée dans son shell, elle y tourne encore
            return "- " + phrase("bastion.section.typed_running", what=what) + "\n" \
                + cite(texts.get(r.proposal, ""), SHOWN_CHARS)
        if r.background:
            return "- " + phrase("bastion.section.background", what=what, n=r.command)
        return "- " + phrase("bastion.section.done", what=what) + "\n" + cite(texts.get(r.proposal, ""), SHOWN_CHARS)
    if r.status == rt.FAILED:
        return "- " + (texts.get(r.proposal) or phrase("bastion.section.failed", what=what))
    if r.status == rt.EXPIRED:
        return "- " + phrase("bastion.section.expired", what=what)
    return "- " + phrase("bastion.section.refused", what=what)


@BASTION.section("servers", zone=Zone.VOLATILE, episodes=CONVERSATIONAL, trim_rank=20,
                 title=phrase("bastion.section.title"), reads=[identity_c.PERSON, identity_c.HANDLES])
def _section(s: BastionState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    reqs = _relevant(s, frame)
    if not reqs:
        return None
    got = enrich.get("servers") or {}
    names, texts = got.get("names") or {}, got.get("texts") or {}
    lines = [line(r, frame, names, texts) for r in reqs]
    told = tuple(f"{PROVENANCE}{r.proposal}" for r in reqs if r.status in rt.FINAL)
    shown = any(r.status == rt.ANSWERED for r in reqs)
    return SectionBody(phrase("bastion.section.head") + "\n" + "\n".join(lines), level=int(Sensitivity.PERSONAL),
                       witness=True, provenance=told, floor=FLOOR if shown else 0)


# ── le terminal du fil (ADR 0343) ──


@BASTION.enricher("terminal", episodes=[Kind.REPLY], deadline_ms=300)
async def _terminal(s: BastionState, frame: Frame, ports: Mapping[str, Any]) -> dict[str, Any] | None:
    """La machine du fil pro où elle répond, et le terminal de la personne dessus (sa présence)."""
    got = presence(frame, ports)
    if got is None:
        return None
    held = got.held
    since = local(held.since, frame.env.tz_of(frame.root)).strftime("%d/%m %H:%M") if held and held.since else "—"
    return {"machine": inert(got.machine.name, NAME_SHOWN), "key": got.machine.key, "open": held is not None,
            "cut": got.cut is not None, "user": inert(held.user, USER_MAX) if held else "", "since": since,
            "trust": bool(held and held.trust), "types": got.types, "terminal": bool(got.terminal)}


@BASTION.section("terminal", zone=Zone.VOLATILE, episodes=[Kind.REPLY], trim_rank=60,
                 title=phrase("bastion.terminal.section.title"))
def _terminal_section(s: BastionState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    got = enrich.get("terminal")
    if not got:
        return None
    lines = [phrase("bastion.terminal.section.strand", machine=got["machine"], key=got["key"])]
    if not got["terminal"]:  # le Chat, le téléphone : rien ne change (ADR 0333)
        lines.append(phrase("bastion.terminal.section.elsewhere"))
        return SectionBody("\n".join(lines), level=int(Sensitivity.PERSONAL), witness=True)
    lines.append(phrase("bastion.terminal.section.from_terminal"))
    if got["open"]:
        mode = phrase("bastion.terminal.section.trust") if got["trust"] \
            else phrase("bastion.terminal.section.one_by_one")
        lines.append(phrase("bastion.terminal.section.open", user=got["user"], since=got["since"], mode=mode))
        if not got["types"]:
            lines.append(phrase("bastion.terminal.section.people_only"))
    elif got["cut"]:
        lines.append(phrase("bastion.terminal.section.cut"))
    else:
        lines.append(phrase("bastion.terminal.section.closed"))
    if got["open"]:
        lines.append(phrase("bastion.terminal.section.how"))
    # le terminal de la personne en face, qui y figure elle-même : entendu au niveau « témoin »
    return SectionBody("\n".join(lines), level=int(Sensitivity.PERSONAL), witness=True)


def _untold(proposal: int) -> Guard:
    """L'épisode ne vaut que tant que ce n'est pas dit (sa réponse l'a emporté : plus rien à faire)."""
    return Guard("acte sur une machine", predicate=lambda view, n=proposal: view.get(UNTOLD(n)) is True)


def _address(frame: Frame, r: Request) -> str:
    """Où le dire : là où la personne est maintenant (connectée, sinon joignable), sinon d'où venait la demande."""
    person = frame.get(identity_c.PERSON(r.target)) or r.target
    return identity_c.reach_now(frame, person, handles=frame.get(identity_c.HANDLES(person)) or (r.target,)) or r.target


@BASTION.propose(kinds=[Kind.INITIATIVE], reasons={DONE_REASON: (0.0, 17.0)},
                 reads=[UNTOLD, identity_c.PERSON, identity_c.HANDLES, identity_c.REACHABLE, presence_c.PRESENT])
def _owed(s: BastionState, frame: Frame) -> list[Candidate]:
    out = []
    for r in sorted(s.requests.values(), key=lambda r: (r.done_at, r.proposal)):
        if r.status not in (rt.ANSWERED, rt.FAILED) or r.told or not r.target or r.capability not in CARDS \
                or lent_point(r.request) \
                or frame.now - r.done_at > TOO_LATE:
            continue
        address = _address(frame, r)
        brief = phrase("bastion.brief.done") if r.status == rt.ANSWERED else phrase("bastion.brief.failed")
        out.append(Candidate(
            Kind.INITIATIVE, address, DONE_REASON, EVIDENCE, resources=frozenset({floor(address)}),
            guards=(_untold(r.proposal),),
            args=FrozenDict({"brief:bastion": brief, "subject": f"{PROVENANCE}{r.proposal}"})))
    return out


__all__ = ["EVIDENCE", "SHOWN_CHARS", "SHOWN_MAX", "TOO_LATE", "line", "what_words"]
