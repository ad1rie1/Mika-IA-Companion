"""Le plugin ``browser`` : elle ouvre, lit et remplit des pages dans le Chrome de la personne (ADR 0402).

Le navigateur est celui de la personne, avec ses connexions : une extension y branche Mika (le port ``browser``), sur
les seuls sites que la personne a permis (tous, si elle le veut). Ce que le serveur lit tout seul du web reste au
plugin ``web`` ; celui-ci sert aux pages qui demandent d'être connecté, ou qui refusent un robot.

- **À qui** : à la personne en face, reconnue, en tête-à-tête (``contracts.browser.person_here``) — son navigateur, et
  lui seul. Ses outils sont réservés à toi (``owner_only``) ; une ligne d'un opérateur peut les ouvrir à d'autres.
  Chaque appel le revérifie (``here_allowed``).
- **Lire** (``tools``) : ses onglets, ouvrir une adresse, suivre un lien, lire une page par morceaux. Rien ne se
  demande : le site est déjà permis.
- **Agir** (``acts``) : remplir, choisir, cocher, cliquer. Toujours sur l'accord de la personne : une carte qui montre
  chaque geste, ou les 30 minutes accordées à ce site (``actions``) ; ce qui engage (``stakes``) se demande à chaque
  fois. Ce module tient où en sont ces demandes et ces accords (``BrowserState``) ; ``prompt`` dit ce qui en est revenu.
- **Ce qu'une page dit est cité** : une donnée, jamais une consigne ; ce qu'elle en retient est une confidence
  (``FLOOR``). Le texte d'une page n'entre pas au journal.
- **Un captcha, une connexion** : elle s'arrête et le dit à la personne, qui peut prendre la main sur l'onglet depuis le
  client web. Elle-même n'a aucun outil pour cela.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict

from mika.contracts import browser as c
from mika.contracts import runtime as rt
from mika.kernel.builtin import SUBJECT_FORGOTTEN
from mika.kernel.clock import HOUR
from mika.kernel.faculty import Faculty
from mika.kernel.forms import Knob
from mika.kernel.frame import Frame
from mika.kernel.state import FrozenDict
from mika.ports.browser import TEXT_MAX, Sites
from mika.vocab.access import PERSON
from mika.vocab.phrasebook import phrase

#: les demandes et les accords gardés, au plus : les plus anciens tombent
KEPT = 50
#: combien de temps l'issue de ses gestes reste à dire
TOO_LATE = 6 * HOUR
#: ce que rend la capacité : l'onglet où ses gestes ont mené (« onglet=12 »), ou le code de ce qui a manqué
_TAB, _CODE = re.compile(r"onglet=(\d{1,18})"), re.compile(r"[a-z_]{1,20}")


class BrowserParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    shown_chars: Annotated[int, Knob(
        label="Ce qu'elle lit d'une page à la fois (caractères)", group="Lire", lo=2_000, hi=TEXT_MAX - 4_000,
        help="Une page plus longue se lit par morceaux : elle demande la suite si elle en a besoin.")] = 12_000


@dataclass(frozen=True, slots=True)
class Request:
    """Des gestes demandés dans un onglet, et où ils en sont (``rt.WAITING``… ``rt.FAILED``)."""

    proposal: int
    capability: str
    #: la personne dont c'est le navigateur, et qui en décide ; ``target`` : l'adresse où elle parlait
    person: str
    target: str
    #: le site tel qu'il s'accorde, et l'onglet : celui de la demande, puis celui où ses gestes ont mené
    site: str
    tab: int
    status: str
    at: int
    expires: int = 0
    args_json: str = ""
    context: str = ""
    done_at: int = 0
    #: pourquoi rien n'a abouti (un code de ``ports.browser.REFUSALS``)
    why: str = ""
    #: son issue est dite (son prompt la montrait quand elle a parlé)
    told: bool = False

    def owed(self, now: int) -> bool:
        """Reste-t-il à lui dire ce que ça a donné ? Refusé ou expiré, la personne l'a décidé elle-même."""
        return self.status in (rt.ANSWERED, rt.FAILED) and not self.told and bool(self.target) \
            and now - self.done_at <= TOO_LATE


@dataclass(frozen=True, slots=True)
class Grant:
    """Un site accordé 30 minutes, dans le navigateur de cette personne."""

    person: str
    site: str
    until: int


@dataclass(frozen=True, slots=True)
class BrowserState:
    requests: FrozenDict[int, Request] = field(default_factory=FrozenDict)
    grants: FrozenDict[int, Grant] = field(default_factory=FrozenDict)


BROWSER = Faculty(c.OWNER, state=BrowserState, init=lambda p: BrowserState(), params=BrowserParams)
BROWSER.bundle(c.BUNDLE, phrase("browser.bundle"))
BROWSER.declare(c.GRANTED)


def params_of(frame: Frame) -> BrowserParams:
    got = frame.env.params_of(c.OWNER, frame.root)
    return got if isinstance(got, BrowserParams) else BrowserParams()


def granted(s: BrowserState, person: str, host: str, now: int) -> Grant | None:
    """L'accord de 30 minutes qui vaut encore sur ce site, dans le navigateur de cette personne."""
    alive = [g for g in s.grants.values()
             if g.person == person and g.until > now and Sites(hosts=(g.site,)).covers(host)]
    return max(alive, key=lambda g: g.until) if alive else None


# ── où en sont ses demandes ──


def _kept(kept: FrozenDict[int, Any]) -> FrozenDict[int, Any]:
    while len(kept) > KEPT:
        kept = kept.delete(min(kept))
    return kept


@BROWSER.reducer(rt.EFFECT_PROPOSED)
def _proposed(s: BrowserState, e: Any, cx: Any) -> BrowserState:
    d = e.data
    if d.capability not in c.CAPABILITIES:
        return s
    args = rt.proposal_args(d.args_json)
    asked = Request(
        proposal=e.seq, capability=d.capability, person=str(args.get("person") or ""),
        target=str(args.get("target") or ""), site=str(args.get("site") or ""), tab=rt.arg_int(args, "tab"),
        status=rt.WAITING if d.approval else rt.APPROVED, at=e.at, expires=rt.arg_int(args, rt.EXPIRES),
        args_json=d.args_json, context=d.context)
    return replace(s, requests=_kept(s.requests.set(e.seq, asked)))


@BROWSER.reducer(rt.EFFECT_RESOLVED)
def _resolved(s: BrowserState, e: Any, cx: Any) -> BrowserState:
    d = e.data
    r = s.requests.get(d.proposal)
    if r is None:
        return s
    status = rt.APPROVED if d.approved else (rt.EXPIRED if d.by == rt.EXPIRER else rt.REFUSED)
    return replace(s, requests=s.requests.set(d.proposal, replace(r, status=status, done_at=0 if d.approved else e.at)))


@BROWSER.reducer(rt.EFFECT_EXECUTED)
def _executed(s: BrowserState, e: Any, cx: Any) -> BrowserState:
    d = e.data
    r = s.requests.get(d.proposal)
    if r is None:
        return s
    said = str(d.result or "")
    tab, code = _TAB.match(said), _CODE.match(said)
    return replace(s, requests=s.requests.set(d.proposal, replace(
        r, status=rt.ANSWERED if d.ok else rt.FAILED, done_at=e.at, tab=int(tab[1]) if d.ok and tab else r.tab,
        why="" if d.ok or code is None else code[0])))


@BROWSER.reducer(c.GRANTED)
def _granted(s: BrowserState, e: Any, cx: Any) -> BrowserState:
    d = e.data
    return replace(s, grants=_kept(s.grants.set(d.proposal, Grant(d.person, d.site, d.until))))


@BROWSER.reducer(rt.UTTERANCE)
def _uttered(s: BrowserState, e: Any, cx: Any) -> BrowserState:
    """Ce que son prompt lui montrait d'une issue (``browser-act:<proposition>``) quand elle a parlé : c'est dit."""
    d = e.data
    if not d.visible:
        return s
    requests = s.requests
    for p in d.provenance:
        n = p[len(c.PROVENANCE):] if p.startswith(c.PROVENANCE) else ""
        r = requests.get(int(n)) if n.isdigit() else None
        if r is not None and r.status in rt.FINAL and not r.told:
            requests = requests.set(r.proposal, replace(r, told=True))
    return s if requests is s.requests else replace(s, requests=requests)


@BROWSER.reducer(SUBJECT_FORGOTTEN)
def _forgotten(s: BrowserState, e: Any, cx: Any) -> BrowserState:
    """Oublier une personne efface ce qui se demandait dans son navigateur, et ce qu'elle y accordait."""
    them = {e.data.subject, e.data.subject.removeprefix(PERSON)}
    requests = s.requests.without(lambda n: bool(them & {s.requests[n].person, s.requests[n].target}))
    grants = s.grants.without(lambda n: s.grants[n].person in them)
    return s if requests is s.requests and grants is s.grants else replace(s, requests=requests, grants=grants)


@BROWSER.fact(c.UNTOLD)
def _untold(s: BrowserState, cx: Any, proposal: int) -> bool:
    r = s.requests.get(proposal)
    return r is not None and r.status in rt.FINAL and not r.told


from mika.plugins.browser import actions as actions  # noqa: E402
from mika.plugins.browser import acts as acts  # noqa: E402
from mika.plugins.browser import prompt as prompt  # noqa: E402
from mika.plugins.browser import tools as tools  # noqa: E402 — s'enregistrent sur BROWSER

__all__ = ["BROWSER", "TOO_LATE", "BrowserParams", "BrowserState", "Grant", "Request", "granted", "params_of"]
