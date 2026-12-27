"""Ce qu'elle sait, en parlant, de ce qu'elle a demandé dans le navigateur de la personne (ADR 0402), et ce qui la pousse
à y revenir.

- La section « CE QUE TU FAIS DANS SON NAVIGATEUR » : ce qui attend sa carte, ce qui se fait, ce qui est revenu, et
  le site accordé pour 30 minutes. La page n'y est pas : elle relit l'onglet.
- L'initiative due (``browser_done``) : des gestes accordés une fois sa réponse partie se disent à la personne, là où elle
  est. Ses outils du navigateur lui servent alors aussi (``tools.in_talk``) : elle lit la page et continue ce qu'on lui a
  demandé. Refusés ou expirés, la personne l'a décidé elle-même : rien à lui apprendre.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from mika.contracts import browser as c
from mika.contracts import identity as identity_c
from mika.contracts import presence as presence_c
from mika.contracts import runtime as rt
from mika.kernel.arbitration import Candidate
from mika.kernel.clock import local
from mika.kernel.faculty import Zone
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard, floor
from mika.kernel.prompt import SectionBody
from mika.kernel.state import FrozenDict
from mika.plugins.browser import BROWSER, TOO_LATE, BrowserState, Request
from mika.plugins.browser.acts import why_failed
from mika.plugins.browser.tools import EPISODES, FLOOR
from mika.ports.preprocess import inert
from mika.vocab.episodes import Kind
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity

#: au plus tant de demandes dans la section
SHOWN_MAX = 4
#: la force de l'initiative due (comme un acte sur une machine)
EVIDENCE = 12.0


def _line(r: Request) -> str:
    site = inert(r.site, 120)
    if r.status == rt.WAITING:
        return phrase("browser.section.waiting", site=site)
    if r.status == rt.APPROVED:
        return phrase("browser.section.running", site=site)
    if r.status == rt.ANSWERED:
        return phrase("browser.section.done", site=site, tab=r.tab)
    if r.status == rt.FAILED:
        return phrase("browser.section.failed", site=site, why=why_failed(r.why))
    if r.status == rt.EXPIRED:
        return phrase("browser.section.expired", site=site)
    return phrase("browser.section.refused", site=site)


@BROWSER.section("browser_acts", zone=Zone.VOLATILE, episodes=EPISODES, trim_rank=30,
                 title=phrase("browser.section.title"))
def _section(s: BrowserState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    person = c.person_here(frame)
    if not person:
        return None
    asked = [r for r in s.requests.values() if r.person == person
             and (r.status in (rt.WAITING, rt.APPROVED) or (not r.told and frame.now - r.done_at <= TOO_LATE))]
    asked = sorted(asked, key=lambda r: r.proposal)[-SHOWN_MAX:]
    lines = [_line(r) for r in asked]
    tz = frame.env.tz_of(frame.root)
    until = {g.site: g.until for g in sorted(s.grants.values(), key=lambda g: g.until)
             if g.person == person and g.until > frame.now}
    lines += [phrase("browser.section.granted", site=inert(site, 120), until=local(t, tz).strftime("%H:%M"))
              for site, t in until.items()]
    if not lines:
        return None
    told = tuple(f"{c.PROVENANCE}{r.proposal}" for r in asked if r.status in rt.FINAL)
    return SectionBody("\n".join("- " + line for line in lines), level=int(Sensitivity.PERSONAL), witness=True,
                       provenance=told, floor=FLOOR)


def _untold(proposal: int) -> Guard:
    """L'initiative ne vaut que tant que ce n'est pas dit (sa réponse l'a emporté : plus rien à faire)."""
    return Guard(c.UNTOLD.name, predicate=lambda view, n=proposal: view.get(c.UNTOLD(n)) is True)


def _address(frame: Frame, r: Request) -> str:
    """Où le dire : là où la personne est maintenant (connectée, sinon joignable), sinon d'où venait la demande."""
    person = frame.get(identity_c.PERSON(r.target)) or r.target
    return identity_c.reach_now(frame, person, handles=frame.get(identity_c.HANDLES(person)) or (r.target,)) or r.target


@BROWSER.propose(kinds=[Kind.INITIATIVE], reasons={c.DONE_REASON: (0.0, 17.0)},
                 reads=[c.UNTOLD, identity_c.PERSON, identity_c.HANDLES, identity_c.REACHABLE, presence_c.PRESENT])
def _owed(s: BrowserState, frame: Frame) -> list[Candidate]:
    out = []
    for r in sorted(s.requests.values(), key=lambda r: (r.done_at, r.proposal)):
        if not r.owed(frame.now):
            continue
        address = _address(frame, r)
        brief = phrase("browser.brief.done", tab=r.tab) if r.status == rt.ANSWERED \
            else phrase("browser.brief.failed", tab=r.tab)
        out.append(Candidate(
            Kind.INITIATIVE, address, c.DONE_REASON, EVIDENCE, resources=frozenset({floor(address)}),
            guards=(_untold(r.proposal),),
            args=FrozenDict({"brief:browser": brief, "subject": f"{c.PROVENANCE}{r.proposal}", "bundles": f"{c.BUNDLE},memory"})))
    return out
