"""Ce qu'on trouve devant soi sur un trajet (ADR 0383) : les lieux de l'index tout près de la route qui reste, chacun
avec ce qu'y passer ajoute. Être près ne suffit pas : une station à cent mètres de l'autoroute, de l'autre côté, demande
d'aller faire demi-tour à la sortie suivante. Seul le serveur d'itinéraires le sait : on le lui demande."""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Callable, Iterator, Sequence
from dataclasses import replace
from itertools import groupby, pairwise

from mika.adapters.maps.geo import meters_between
from mika.adapters.maps.places import Places
from mika.adapters.maps.routing import DETOURS_AT_ONCE, Router
from mika.ports.maps import AheadHit, MapsUnavailable, PlaceHit, decode_polyline6

#: on cherche tout près de la route (en mètres), et pas plus loin devant : au-delà, on redemandera en roulant
CORRIDOR_M = 500
SPAN_M = 150_000.0
#: le détour se mesure d'un peu avant l'arrêt à un peu après : de quoi trouver la sortie, puis revenir sur la route
BEFORE_M, BEYOND_M = 3_000.0, 15_000.0
#: au-delà de tant de secondes, un lieu n'est pas sur la route
DETOUR_MAX_S = 15 * 60
#: tant de lieux au plus, mesurés en tant de demandes au plus au serveur d'itinéraires
FOUND_MAX = 2 * DETOURS_AT_ONCE
ASKED_MAX = 3


async def ahead(places: Places, router: Router, points: Sequence[tuple[float, float]], *, mode: str,
                avoid: frozenset[str], heading: int | None, after_m: int, category: str, kinds: frozenset[str],
                limit: int) -> list[AheadHit]:
    route = await router.route(points, mode=mode, avoid=avoid, heading=heading)
    line: list[tuple[float, float]] = []
    ends: list[int] = []  # le dernier point de chaque tronçon : là où est son étape
    for leg in route.legs:
        line += decode_polyline6(leg.shape)
        ends.append(len(line) - 1)
    walked = [0.0]
    for a, b in pairwise(line):
        walked.append(walked[-1] + meters_between(*a, *b))

    def at(metres: float) -> int:
        return min(len(line) - 1, bisect_left(walked, metres))

    first, last = at(after_m), at(after_m + SPAN_M)
    if first >= last:
        return []
    hits = [replace(h, along_m=round(walked[first] + (h.along_m or 0)))
            for h in await places.along(line[first:last + 1], corridor_m=CORRIDOR_M, category=category, kinds=kinds,
                                        limit=FOUND_MAX)]
    found: list[AheadHit] = []
    for leg, together in list(_batches(hits, lambda h: bisect_left(ends, at(h.along_m or 0))))[:ASKED_MAX]:
        if len(found) >= limit:
            break
        # jamais par-dessus une étape : le détour compterait l'aller et le retour jusqu'à elle
        start = max(first, ends[leg - 1] + 1 if leg else 0, at((together[0].along_m or 0) - BEFORE_M))
        end = min(ends[leg], at((together[-1].along_m or 0) + BEYOND_M))
        found += await _measured(router, together, line[start], line[end], mode, avoid)
    return found[:limit]


def _batches(hits: list[PlaceHit], leg_of: Callable[[PlaceHit], int]) -> Iterator[tuple[int, list[PlaceHit]]]:
    """Les lieux d'un même tronçon ensemble, autant qu'une demande en admet."""
    for leg, same in groupby(hits, leg_of):
        together = list(same)
        for k in range(0, len(together), DETOURS_AT_ONCE):
            yield leg, together[k:k + DETOURS_AT_ONCE]


async def _measured(router: Router, hits: list[PlaceHit], start: tuple[float, float], end: tuple[float, float],
                    mode: str, avoid: frozenset[str]) -> list[AheadHit]:
    """Ces lieux avec leur détour entre ``start`` et ``end`` ; sans ceux qui en demandent trop. Le serveur ne répond
    pas : tous, sans leur détour."""
    try:
        detours = await router.detours(start, [(h.lat, h.lon) for h in hits], end, mode=mode, avoid=avoid)
    except MapsUnavailable:
        return [AheadHit(h) for h in hits]
    return [AheadHit(h, extra) for h, extra in zip(hits, detours, strict=True)
            if extra is not None and extra <= DETOUR_MAX_S]
