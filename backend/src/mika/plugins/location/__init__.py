"""Le plugin ``location`` : où est la personne qui lui écrit, quand son téléphone le lui dit (ADR 0119).

- **Ce que le téléphone donne** : la personne l'a permis (un réglage coupé par défaut) et l'application est
  ouverte — jamais en fond. Ses coordonnées, le nom du lieu que le téléphone a trouvé, la précision, l'heure de la
  mesure (``location.located``, par le port) ; couper le réglage efface la dernière (``location.cleared``).
- **Aucune position ne déclenche de contact**. Le guidage partagé à part peut différer une initiative ordinaire.
  Elle **regarde** la position (``location_where``) quand la conversation s'y prête, en tête-à-tête avec cette
  personne, et seulement la position de cette personne — jamais celle d'une autre, jamais en salon.
- **Un regard se voit** : l'outil rend la référence de la position regardée (``ToolResult.attach``), que son message
  emporte ; l'écran en fait une petite bulle (« elle a regardé où tu es »).
- **L'oubli** : coordonnées et lieu sont des contenus (l'adresse et la personne pour sujets) ; oublier la personne
  les efface, et sa position disparaît de la tranche.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from pydantic import BaseModel

from mika.contracts import agency as agency_c
from mika.contracts import identity as identity_c
from mika.contracts import location as c
from mika.contracts import social as social_c
from mika.kernel.arbitration import Modulation, RowView
from mika.kernel.builtin import SUBJECT_FORGOTTEN
from mika.kernel.clock import HOUR, MINUTE
from mika.kernel.faculty import Faculty, ToolResult, Zone
from mika.kernel.frame import Audience, Frame
from mika.kernel.guards import Guard
from mika.kernel.prompt import SectionBody
from mika.kernel.state import FrozenDict
from mika.ports.preprocess import inert
from mika.vocab.days import ago_words
from mika.vocab.episodes import CONVERSATIONAL, Kind, is_work_target
from mika.vocab.people import is_identifiable
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import ChannelTrust, Sensitivity
from mika.vocab.rights import here_allowed

BUNDLE = c.BUNDLE
#: le nom du lieu, au plus, tel qu'elle le lit
LABEL_MAX = 200
MOTION_TTL = 2 * MINUTE
GUIDING_TTL = 3 * MINUTE
ARRIVAL_TTL = 3 * HOUR


@dataclass(frozen=True, slots=True)
class Fix:
    """La dernière position d'une adresse : ses contenus par référence (une tranche ne voit jamais de texte)."""

    seq: int
    handle: str
    person: str
    coords_ref: str
    label_ref: str
    accuracy_m: int
    fixed_at: int
    ahead: bool = False
    motion: c.Motion = ""


@dataclass(frozen=True, slots=True)
class Journey:
    person: str
    status: str
    since: int
    updated: int
    seq: int


@dataclass(frozen=True, slots=True)
class LocationState:
    #: la dernière position, par adresse
    fixes: FrozenDict[str, Fix] = field(default_factory=FrozenDict)
    journeys: FrozenDict[str, Journey] = field(default_factory=FrozenDict)


LOCATION = Faculty("location", state=LocationState, state_version=2, init=lambda p: LocationState())
LOCATION.bundle(BUNDLE, phrase("location.bundle"))
LOCATION.declare(*c.ALL)


@LOCATION.reducer(c.LOCATED)
def _located(s: LocationState, e, cx) -> LocationState:
    d = e.data
    label_ref = (d.label.ref or "") if d.label is not None else ""
    fix = Fix(e.seq, d.handle, d.person, d.coords.ref or "", label_ref, max(0, int(d.accuracy_m)),
              int(d.fixed_at), d.ahead, d.motion)
    previous = s.fixes.get(d.handle)
    if previous and previous.ahead == fix.ahead and previous.fixed_at > fix.fixed_at:
        return s
    return replace(s, fixes=s.fixes.set(d.handle, fix))


@LOCATION.reducer(c.CLEARED)
def _cleared(s: LocationState, e, cx) -> LocationState:
    return replace(s, fixes=s.fixes.delete(e.data.handle)) if e.data.handle in s.fixes else s


@LOCATION.reducer(c.GUIDANCE)
def _guidance(s: LocationState, e, cx) -> LocationState:
    d = e.data
    previous = s.journeys.get(d.handle)
    if d.status == "off":
        return replace(s, journeys=s.journeys.delete(d.handle)) if previous else s
    # Un point de vie du guidage ne change pas la situation sur laquelle elle a commencé à écrire.
    same = previous and previous.person == d.person and previous.status == d.status and _current(previous, e.at)
    since = previous.since if same else e.at
    journey = Journey(d.person, d.status, since, e.at, e.seq)
    return replace(s, journeys=s.journeys.set(d.handle, journey))


def _current(j: Journey, now: int) -> bool:
    return 0 <= now - j.updated < (GUIDING_TTL if j.status == "guiding" else ARRIVAL_TTL)


@LOCATION.reducer(SUBJECT_FORGOTTEN)
def _forgotten(s: LocationState, e, cx) -> LocationState:
    """Oublier une personne (ou une de ses adresses) efface sa position : ses contenus, déjà, par leurs sujets."""
    who = e.data.subject
    gone = [h for h, f in s.fixes.items() if who in (f.handle, f.person)]
    fixes = s.fixes
    for h in gone:
        fixes = fixes.delete(h)
    journeys = s.journeys
    for handle, journey in s.journeys.items():
        if who in (handle, journey.person):
            journeys = journeys.delete(handle)
    return replace(s, fixes=fixes, journeys=journeys) if gone or journeys is not s.journeys else s


def known(s: LocationState | None, handle: str) -> bool:
    """Le téléphone de cette adresse lui a dit où elle était, et rien ne l'a effacé depuis."""
    return s is not None and handle in s.fixes


def _last(s: LocationState | None, get: Callable[[Any], Any], target: str) -> Fix | None:
    if s is None or not s.fixes:
        return None
    person = get(identity_c.PERSON(target)) or target
    mine = [f for f in s.fixes.values() if f.handle == target or (get(identity_c.PERSON(f.handle)) or f.handle) == person]
    return max(mine, key=lambda f: (f.fixed_at, f.seq)) if mine else None


def last_for(s: LocationState | None, frame: Frame, target: str) -> Fix | None:
    """La dernière position de la personne qui écrit par ``target`` : celle de cette adresse, ou d'une autre adresse
    de la même personne (un téléphone et un navigateur liés) — jamais celle de quelqu'un d'autre."""
    return _last(s, frame.get, target)


@LOCATION.fact(c.FIX, reads=[identity_c.PERSON])
def _fix(s: LocationState, cx, handle: str) -> c.FixReading | None:
    """``location.fix`` : ce que ``last_for`` rend, pour un autre propriétaire qui ne lit pas cette tranche."""
    fix = _last(s, cx.facts.get, handle)
    return c.FixReading(fix.seq, fix.coords_ref, fix.label_ref, fix.fixed_at, fix.ahead) if fix is not None else None


def offered(audience: Any) -> bool:
    """Seulement en tête-à-tête, avec quelqu'un qui a un compte : jamais dans un salon, jamais à un inconnu."""
    return bool(getattr(audience, "persons", ())) and not audience.public and not getattr(audience, "room", None) \
        and audience.trust == ChannelTrust.AUTHENTICATED.value


def _last_journey(s: LocationState, get: Callable[[Any], Any], handle: str) -> Journey | None:
    if not s.journeys:
        return None
    person = get(identity_c.PERSON(handle)) or handle
    return max((j for h, j in s.journeys.items() if h == handle or (get(identity_c.PERSON(h)) or h) == person),
               key=lambda j: j.seq, default=None)


@LOCATION.fact(c.JOURNEY_CHANGE, reads=[identity_c.PERSON])
def _journey_change(s: LocationState, cx, handle: str) -> tuple:
    """Un départ peut avoir lieu pendant que la parole attend son tour, avant même la composition du message."""
    last = _last_journey(s, cx.facts.get, handle)
    fix = _last(s, cx.facts.get, handle)
    return (last.status if last else "", last.since if last else 0, fix.motion if fix and fix.ahead else "")


@LOCATION.fact(c.JOURNEY, reads=[identity_c.PERSON])
def _journey(s: LocationState, cx, handle: str) -> c.JourneyReading | None:
    last = _last_journey(s, cx.facts.get, handle)
    if last and last.status == "guiding" and _current(last, cx.now):
        return c.JourneyReading(last.status, last.since)
    fix = _last(s, cx.facts.get, handle)
    if (fix and fix.ahead and fix.motion == "moving" and 0 <= cx.now - fix.fixed_at < MOTION_TTL
            and (not last or fix.fixed_at > last.updated)):
        return c.JourneyReading("moving", fix.fixed_at)
    return c.JourneyReading(last.status, last.since) if last and _current(last, cx.now) else None


@LOCATION.modulate(kinds=[Kind.INITIATIVE], reads=[c.JOURNEY])
def _let_drive(s: LocationState, frame: Frame, row: RowView) -> Modulation:
    """Les alertes et ce qu'elle doit restent dus. Un guidage en cours fait attendre le reste."""
    if row.target in ("any", "none") or not is_identifiable(row.target) or (
        agency_c.OWED | (agency_c.INFORMS - agency_c.WAITS_FOR_AN_ANSWER)
    ).intersection(row.reasons):
        return Modulation()
    journey = frame.get(c.JOURNEY(row.target))
    return Modulation(veto=c.ON_THE_ROAD) if journey and journey.status in ("guiding", "moving") else Modulation()


def _fresh(fix: c.FixReading | None, now: int) -> bool:
    return fix is not None and 0 <= now - fix.fixed_at < c.FIX_TTL


def _proactive(fix: c.FixReading | None, now: int) -> bool:
    return bool(fix and fix.ahead and _fresh(fix, now))


def initiative_guard(frame: Frame, target: str | None, audience: Audience | None) -> Guard | None:
    """Comparer la situation de cette personne, sans invalider chaque message au moindre point de vie du téléphone."""
    if not target or not offered(audience) or target not in audience.persons:
        return None

    def situation(view):
        journey = view.get(c.JOURNEY(target))
        fix = view.get(c.FIX(target))
        return (journey.status if journey else None, journey.since if journey and journey.status == "arrived" else None,
                _proactive(fix, view.now))

    before = situation(frame.view)
    return Guard("trajet", reads=(c.JOURNEY_CHANGE(target),), predicate=lambda view: situation(view) == before)


def _available(audience: Any, kind: str, frame: Frame | None) -> bool:
    target = frame.episode.target if frame and frame.episode else None
    if kind == Kind.REPLY:
        # Hors épisode la console décrit les droits. Dans le fil, rien à relire sans point partagé.
        if frame is None or frame.episode is None:
            return True
        return bool(target and offered(audience) and target in audience.persons and frame.get(c.FIX(target)))
    return bool(kind == Kind.INITIATIVE and target and target in audience.persons
                and _proactive(frame.get(c.FIX(target)), frame.now) and not frame.get(c.JOURNEY(target)))


@LOCATION.section("journey", zone=Zone.VOLATILE, episodes=CONVERSATIONAL, trim_rank=80,
                  title=phrase("location.journey.title"), untrusted=True,
                  reads=[c.JOURNEY, c.FIX, social_c.CLOSENESS, identity_c.PERSON])
def _situation(s: LocationState, frame: Frame, enrich: Any) -> SectionBody | None:
    """Seulement l'état partagé ou la disponibilité d'une mesure. Lire le lieu exige toujours un regard visible."""
    target = frame.episode.target if frame.episode else None
    if (not target or is_work_target(target) or not offered(frame.audience) or target not in frame.audience.persons
            or not here_allowed(frame, BUNDLE, c.WHERE_TOOL)):
        return None
    journey = frame.get(c.JOURNEY(target))
    if journey and journey.status == "guiding":
        line = phrase("location.journey.guiding")
    elif journey and journey.status == "moving":
        line = phrase("location.journey.moving")
    elif journey:
        line = phrase("location.journey.arrived", ago=ago_words(frame.now - journey.since))
    else:
        fix = frame.get(c.FIX(target))
        if not fix or (frame.episode.kind == Kind.INITIATIVE and not fix.ahead):
            return None
        line = phrase("location.journey.fresh") if _fresh(fix, frame.now) else phrase("location.journey.stale")
    return SectionBody(line, level=int(Sensitivity.PERSONAL), witness=True)


def _coords(text: str) -> str:
    lat, _, lon = text.partition(",")
    return f"{lat.strip()}, {lon.strip()}" if lon else text


class WhereArgs(BaseModel):
    pass


@LOCATION.tool("location_where", description=phrase("location.tools.where.description"),
               label=phrase("location.tools.where.label"), args=WhereArgs,
               bundle=BUNDLE, episodes=CONVERSATIONAL, max_calls_per_episode=2, owner_only=True, when=offered,
               here=_available)
async def location_where(args: WhereArgs, ctx: Any) -> Any:
    frame: Frame = ctx.frame
    ep, aud = frame.episode, frame.audience
    target = ep.target if ep is not None else None
    if not target or is_work_target(target) or aud is None or not offered(aud) or target not in aud.persons:
        return ToolResult(ok=False, content=phrase("location.tools.where.not_here"))
    if not _available(aud, ep.kind, frame):
        return ToolResult(ok=ep.kind == Kind.REPLY, content=phrase("location.tools.where.unknown"))
    fix = last_for(ctx.state, frame, target)
    store = ctx.ports.get("store")
    texts = store.content([r for r in (fix.coords_ref, fix.label_ref) if r]) if fix is not None and store else {}
    coords = texts.get(fix.coords_ref) if fix is not None else None
    if fix is None or not coords:  # jamais dite, effacée, ou oubliée
        return ToolResult(content=phrase("location.tools.where.unknown"))
    label = inert(texts.get(fix.label_ref) or "", LABEL_MAX)
    accuracy = phrase("location.tools.where.accuracy", n=fix.accuracy_m) if fix.accuracy_m \
        else phrase("location.tools.where.accuracy_unknown")
    place = label or phrase("location.tools.where.unnamed")
    result = phrase("location.tools.where.result", place=place, coords=_coords(coords),
                    accuracy=accuracy, ago=ago_words(frame.now - fix.fixed_at))
    if not 0 <= frame.now - fix.fixed_at < c.FIX_TTL:
        result += " " + phrase("location.journey.stale")
    elif fix.motion == "steady" and frame.now - fix.fixed_at < MOTION_TTL:
        result += " " + phrase("location.journey.steady")
    return ToolResult(content=result, attach=(c.note_ref(fix.seq),))


from mika.plugins.location import inspect as inspect  # noqa: E402 — s'enregistre sur LOCATION

__all__ = ["LOCATION", "Fix", "LocationState", "initiative_guard", "known", "last_for"]
