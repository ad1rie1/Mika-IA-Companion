"""De quoi guider en voiture (ADR 0383) : ce qu'un trajet dit de chaque manœuvre, les limitations de vitesse par
portions, et ce qu'on trouve devant soi avec le détour que cela demande vraiment. Les réponses ont la forme de celles
du vrai service (``valhalla1.openstreetmap.de``, le 2026-12-23)."""

from __future__ import annotations

import json

import httpx
import pytest

from mika.adapters.maps import ahead as ahead_m
from mika.adapters.maps import routing as rt
from mika.adapters.maps.config import FOSSGIS, RoutingConfig
from mika.adapters.maps.pace import Pace
from mika.ports.maps import MANEUVERS, MapsUnavailable, PlaceHit, decode_polyline6, encode_polyline6

#: une route droite vers le sud : un point tous les 1,1 km environ, 111 km en tout
ROAD = [(46.0 - i * 0.01, 6.0) for i in range(101)]
ENDS = [ROAD[0], ROAD[-1]]
EXIT = {"type": 20, "instruction": "Prenez la sortie 16 à droite sur A 41 vers Annecy.", "time": 20.0, "length": 0.4,
        "begin_shape_index": 42, "street_names": ["A 41", "E 712", "A 41", "Autoroute Alpine", "Une de trop"],
        "sign": {"exit_number_elements": [{"text": "16"}], "exit_branch_elements": [{"text": "A 41"}, {"text": "A 43"}],
                 "exit_toward_elements": [{"text": "Annecy"}, {"text": "Chambéry\u200b"}, {"texte": "illisible"}]},
        "verbal_transition_alert_instruction": "Prenez la sortie 16 à droite.",
        "verbal_pre_transition_instruction": "Prenez la sortie 16 à droite sur A 41 vers Annecy."}


def route(maneuvers: list[dict], line: list[tuple[float, float]] | None = None) -> dict:
    summary = {"length": 111.0, "time": 4000.0}
    return {"trip": {"legs": [{"summary": summary, "shape": encode_polyline6(line or ROAD), "maneuvers": maneuvers}],
                     "summary": summary}}


class Valhalla:
    """Le serveur : ``/route`` rend la route droite, les deux autres ce qu'on leur a donné à rendre."""

    def __init__(self, **answers: object) -> None:
        self.answers = {"/route": route([EXIT]), **{f"/{k}": v for k, v in answers.items()}}
        self.asked: list[tuple[str, dict]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.asked.append((request.url.path, body))
        got = self.answers[request.url.path]
        got = got(body) if callable(got) else got
        return got if isinstance(got, httpx.Response) else httpx.Response(200, json=got)

    def router(self) -> rt.Router:
        return rt.Router(lambda: RoutingConfig(source=FOSSGIS), transport=httpx.MockTransport(self),
                         pace=Pace(1000.0))


# ── les manœuvres ──


async def test_a_maneuver_says_its_kind_its_place_its_signs_and_what_to_say():
    step = (await Valhalla().router().route(ENDS)).legs[0].steps[0]
    assert (step.kind, step.at, step.exit_number, step.branch) == ("exit_right", 42, "16", "A 41")
    assert step.roads == ("A 41", "E 712", "Autoroute Alpine")  # sans double, les premiers
    assert step.toward == ("Annecy", "Chambéry")  # rendus inertes ; un élément illisible n'y est pas
    assert step.alert == "Prenez la sortie 16 à droite." and step.say.endswith("vers Annecy.")


async def test_what_the_server_does_not_say_or_says_wrong_stays_empty():
    bare = {"type": 99, "instruction": "Continuez.", "begin_shape_index": -3, "roundabout_exit_count": True,
            "street_names": "A 41", "sign": ["?"], "verbal_pre_transition_instruction": 4}
    step = (await Valhalla(route=route([bare])).router().route(ENDS)).legs[0].steps[0]
    assert (step.text, step.kind, step.at, step.roads, step.toward, step.say) == ("Continuez.", "", 0, (), (), "")
    assert step.roundabout_exit == 0


def test_every_kind_is_one_of_the_port():
    assert set(rt.MANEUVER.values()) == set(MANEUVERS)


async def test_a_heading_leaves_with_the_first_point_only():
    server = Valhalla()
    r = server.router()
    await r.route(ENDS, heading=180)
    await r.route(ENDS)  # sans cap : un autre trajet
    first, second = (body["locations"] for _path, body in server.asked)
    assert first[0]["heading"] == 180 and "heading" not in first[1] and "heading" not in second[0]
    with pytest.raises(ValueError):
        await r.route(ENDS, heading=360)


# ── les limitations ──


def traced(limits: list[object]):
    """``/trace_attributes`` : une arête par limitation, d'égale longueur, sur le tracé qu'on lui envoie."""
    def answer(body: dict) -> dict:
        n = len(decode_polyline6(body["encoded_polyline"]))
        size = max(1, n // len(limits))
        edges = [{"begin_shape_index": i * size, "end_shape_index": (i + 1) * size,
                  **({} if limit is None else {"speed_limit": limit})} for i, limit in enumerate(limits)]
        # le vrai serveur rend souvent un point de plus au bout, et une dernière arête qui en part
        line = decode_polyline6(body["encoded_polyline"])
        edges.append({"begin_shape_index": n - 1, "end_shape_index": n, "speed_limit": 30})
        return {"shape": encode_polyline6([*line, line[-1]]), "edges": edges}
    return answer


async def test_limits_come_by_portions_along_the_route_s_own_line():
    server = Valhalla(trace_attributes=traced([90, 90, None, 50]))
    r = server.router()
    first = await r.speed_limits(ENDS)
    size = (first.end + 1) // 4
    assert first.start == 0 and 45 <= first.end <= 46  # cinquante kilomètres, à 1,1 km le point
    assert first.limits == ((0, 90), (2 * size, 0), (3 * size, 50))  # là où elles changent ; 0 : inconnue
    second = await r.speed_limits(ENDS, start=first.end)
    assert second.start == first.end and second.limits[0] == (first.end, 90)  # rapportées au tracé entier
    last = await r.speed_limits(ENDS, start=second.end)
    assert last.end == len(ROAD) - 1
    assert (await r.speed_limits(ENDS, start=last.end)).limits == ()  # au bout : plus rien à demander
    assert [path for path, _body in server.asked].count("/route") == 1  # le trajet, lui, ne repart pas
    asked = server.asked[1][1]
    assert asked["shape_match"] == "edge_walk" and asked["costing"] == "auto"
    assert decode_polyline6(asked["encoded_polyline"]) == ROAD[:first.end + 1]
    for wrong in ({"leg": 1}, {"start": len(ROAD)}):
        with pytest.raises(ValueError):
            await r.speed_limits(ENDS, **wrong)


@pytest.mark.parametrize("said", [255, 3, 131, "unlimited", True])
async def test_an_absurd_limit_is_unknown(said):
    got = await Valhalla(trace_attributes=traced([said])).router().speed_limits(ENDS)
    assert got.limits == ((0, 0),)


async def test_a_line_the_server_does_not_follow_has_no_limits():
    aside = [(lat, lon + 0.001) for lat, lon in ROAD]
    for line in (ROAD[:3], aside):  # plus court, ou à côté
        other = {"shape": encode_polyline6(line), "edges": [{"begin_shape_index": 0, "speed_limit": 50}]}
        assert (await Valhalla(trace_attributes=other).router().speed_limits(ENDS)).limits == ()
    refused = httpx.Response(400, json={"error_code": 443, "error": "Exact route match algorithm failed"})
    got = await Valhalla(trace_attributes=refused).router().speed_limits(ENDS)
    assert got.limits == () and got.end > 0  # la suite se demande quand même
    with pytest.raises(MapsUnavailable):  # muet : ce n'est pas « aucune limitation », on redemandera
        await Valhalla(trace_attributes=httpx.Response(503)).router().speed_limits(ENDS)


# ── devant soi ──


def station(i: int, metres_along: int) -> PlaceHit:
    return PlaceHit(f"l{i}", f"Station {i}", "fuel", "Station-service", "route", 45.9, 6.001, distance_m=80,
                    along_m=metres_along)


class Index:
    """L'index des lieux : ce qu'on lui a demandé, et ce qu'il trouve."""

    def __init__(self, hits: list[PlaceHit]) -> None:
        self.hits, self.asked = hits, []

    async def along(self, line, **how):
        self.asked.append((list(line), how))
        return self.hits


def matrix(extra: list[float | None]):
    """``/sources_to_targets`` : du départ à l'arrivée, 1000 s ; par chaque arrêt, autant de plus (``None`` : on ne
    peut pas le rejoindre)."""
    left = list(extra)

    def answer(body: dict) -> dict:
        n = len(body["targets"]) - 1
        mine = [left.pop(0) for _ in range(n)]
        rows = [[{"time": 5.0} for _ in range(n + 1)] for _ in range(n + 1)]
        rows[0][n] = {"time": 1000.0}
        for i, more in enumerate(mine):
            rows[0][i] = {"time": None if more is None else 400.0}
            rows[i + 1][n] = {"time": 600.0 + (more or 0)}
        return {"sources_to_targets": rows}
    return answer


async def look(server: Valhalla, index: Index, **how):
    asked = {"mode": "voiture", "avoid": frozenset(), "heading": None, "after_m": 0, "category": "",
             "kinds": frozenset({"fuel"}), "limit": 5, **how}
    return await ahead_m.ahead(index, server.router(), ENDS, **asked)


async def test_what_is_ahead_comes_with_its_real_detour_and_the_wrong_side_of_the_road_goes():
    server = Valhalla(sources_to_targets=matrix([60, 1994, None, 238]))
    index = Index([station(i, 10_000 * i) for i in range(1, 5)])
    got = await look(server, index, after_m=20_000)
    assert [(h.hit.name, h.detour_s) for h in got] == [("Station 1", 60), ("Station 4", 238)]
    line, how = index.asked[0]
    assert how["kinds"] == frozenset({"fuel"}) and how["corridor_m"] == ahead_m.CORRIDOR_M
    assert line[0] == ROAD[18]  # ce qui est derrière ne se cherche pas
    assert 29_000 < got[0].hit.along_m < 31_100  # depuis le départ du trajet, pas depuis soi
    body = server.asked[-1][1]
    assert len(body["sources"]) == len(body["targets"]) == 5
    assert body["sources"][0]["lat"] > body["targets"][-1]["lat"]  # d'un peu avant le premier à un peu après le dernier


async def test_a_detour_never_starts_behind_the_car():
    server = Valhalla(sources_to_targets=matrix([30]))
    await look(server, Index([station(1, 200)]), after_m=20_000)
    assert server.asked[-1][1]["sources"][0]["lat"] == ROAD[18][0]


async def test_a_detour_is_never_measured_across_a_stop_of_the_trip():
    """Une étape au bout d'un aller-retour : mesuré d'un côté à l'autre, passer par là paraîtrait en faire tout le
    chemin, et la station qui y mène disparaîtrait."""
    summary = {"length": 55.0, "time": 2000.0}
    halves = [{"summary": summary, "shape": encode_polyline6(part), "maneuvers": [EXIT | {"begin_shape_index": 1}]}
              for part in (ROAD[:51], ROAD[50:])]
    server = Valhalla(route={"trip": {"legs": halves, "summary": summary}}, sources_to_targets=matrix([60, 90, 30]))
    stop_m = 55_600  # l'étape, entre la deuxième et la troisième
    index = Index([station(1, stop_m - 5_000), station(2, stop_m - 1_000), station(3, stop_m + 2_000)])
    got = await ahead_m.ahead(index, server.router(), [ROAD[0], ROAD[50], ROAD[-1]], mode="voiture", avoid=frozenset(),
                              heading=None, after_m=0, category="", kinds=frozenset({"fuel"}), limit=5)
    assert [(h.hit.name, h.detour_s) for h in got] == [("Station 1", 60), ("Station 2", 90), ("Station 3", 30)]
    before, after = (body for path, body in server.asked if path == "/sources_to_targets")
    assert before["targets"][-1]["lat"] == ROAD[50][0] == after["sources"][0]["lat"]


async def test_the_second_batch_leaves_only_when_the_first_is_not_enough():
    many = [station(i, 2_000 * i) for i in range(rt.DETOURS_AT_ONCE * 2)]
    enough = Valhalla(sources_to_targets=matrix([10] * 18))
    assert len(await look(enough, Index(many))) == 5 and len(enough.asked) == 2  # le trajet, un paquet
    scarce = Valhalla(sources_to_targets=matrix([5000] * rt.DETOURS_AT_ONCE + [10] * rt.DETOURS_AT_ONCE))
    assert len(await look(scarce, Index(many))) == 5 and len(scarce.asked) == 3
    for _path, body in scarce.asked[1:]:  # ce qu'admet le serveur public : cent paires
        assert len(body["sources"]) * len(body["targets"]) <= 100


async def test_without_the_matrix_the_places_come_without_a_detour():
    got = await look(Valhalla(sources_to_targets=httpx.Response(503)), Index([station(1, 4_000)]))
    assert [(h.hit.name, h.detour_s) for h in got] == [("Station 1", None)]


async def test_at_the_end_of_the_route_nothing_is_ahead():
    index = Index([station(1, 0)])
    assert await look(Valhalla(), index, after_m=500_000) == [] and index.asked == []
