"""Chercher une ville par son nom (ADR 0337) : la commune que le texte nomme vient en tête, où qu'elle soit — ni la
distance, ni la zone de la carte, ni l'ordre choisi ne la font descendre. Son nom même, ou le début du nom d'une
ville ; jamais un hameau, un lieu-dit ni un quartier qui le portent, ni un village dont le nom ne fait que commencer
pareil. L'index seul, puis le desk (ce que lisent l'écran et les outils de Mika)."""

from __future__ import annotations

import pytest

from mika.adapters.maps import places as pl
from mika.adapters.maps.config import PlacesConfig, RoutingConfig
from mika.adapters.maps.desk import MapsDesk
from mika.ports.maps import PlaceHit
from tests.fixtures import tourism as tf

LILLE = (50.6371, 3.0638)
#: autour de la Grand-Place de Lille, ouest, sud, est, nord
LILLE_ZONE = (3.05, 50.63, 3.08, 50.645)

ROWS = (
    ("r1", "Strasbourg", "city", "villes", 48.5846, 7.7507),  # à 400 km de Lille
    ("n2", "Le Strasbourg", "bar", "manger", 50.6370, 3.0640),
    ("n3", "Strasbourg", "bicycle_rental", "services", 50.6380, 3.0650),
    ("n4", "Brasserie Strasbourg", "restaurant", "manger", 50.6360, 3.0620),
    ("n5", "Lakanal-Strasbourg", "suburb", "villes", 47.3826, 0.6804),  # un quartier de Tours
    ("n6", "Strasbourgeoise", "village", "villes", 49.0, 2.0),  # un village : seulement son nom entier
    ("n7", "Saint-Malo", "town", "villes", 48.6495, -2.0260),
    ("n8", "Saint-Malo-de-Phily", "village", "villes", 47.8767, -1.7882),
    ("n9", "Le Mans", "city", "villes", 48.0074, 0.1968),
    ("n10", "La Boulangerie", "locality", "villes", 49.5, 2.5),  # un lieu-dit
    ("n11", "Boulangerie Paul", "bakery", "courses", 50.6390, 3.0710),
)


@pytest.fixture
def places(tmp_path) -> pl.Places:
    tf.write_index(tmp_path / "cartes" / "lieux.db", ROWS)
    return pl.Places(tmp_path, lambda: PlacesConfig())


def _names(hits: list[PlaceHit]) -> list[str]:
    return [h.name for h in hits]


async def test_the_town_named_comes_first_wherever_it_is(places, monkeypatch):
    # tout près, assez de lieux pour ne jamais chercher plus loin : la ville vient quand même
    monkeypatch.setattr(pl, "TEXT_RADII_KM", (1,))
    got = await places.search("strasbourg", near=LILLE, limit=3)
    assert got[0].name == "Strasbourg" and got[0].kind == "city" and 390_000 < got[0].distance_m < 420_000
    assert len(got) == 3 and all(h.distance_m < 1_000 for h in got[1:])
    framed = await places.search("strasb", bbox=LILLE_ZONE, limit=5)  # hors de la zone de la carte, le début du nom
    assert framed[0].name == "Strasbourg" and framed[0].kind == "city" and framed[0].distance_m is None
    assert "Strasbourgeoise" not in _names(framed[:1]) and "Lakanal-Strasbourg" not in _names(framed[:1])


async def test_only_a_commune_leads_by_its_name_or_a_city_by_its_beginning(places):
    assert _names(await places.search("saint-malo", near=LILLE, limit=5))[0] == "Saint-Malo"
    assert _names(await places.search("Saint Malo", near=LILLE, limit=5))[0] == "Saint-Malo"
    assert _names(await places.search("mans", near=LILLE, limit=5))[0] == "Le Mans"  # sans son article
    assert _names(await places.search("boulangerie", near=LILLE, limit=5))[0] == "Boulangerie Paul"  # pas le lieu-dit
    assert _names(await places.search("strasbourgeoise", near=LILLE, limit=5))[0] == "Strasbourgeoise"
    # une catégorie qui n'est pas celle des villes : aucune ville en tête
    assert "villes" not in {h.category for h in await places.search("strasbourg", near=LILLE, category="manger")}
    assert pl.town_key("L'Haÿ-les-Roses") == "hay les roses" and pl.town_key("Le Mans") == "mans"


async def test_the_desk_keeps_the_town_first_whatever_the_order(tmp_path):
    tf.write_index(tmp_path / "cartes" / "lieux.db", ROWS)
    desk = MapsDesk(tmp_path, PlacesConfig, RoutingConfig)
    try:
        by_distance = await desk.search("strasbourg", near=LILLE, limit=4)
        assert by_distance[0].name == "Strasbourg" and by_distance[0].kind == "city"
        assert [h.distance_m for h in by_distance[1:]] == sorted(h.distance_m for h in by_distance[1:])
        by_rating = await desk.search("strasbourg", near=LILLE, limit=4, sort="rating")
        assert by_rating[0].kind == "city"
        # « 4 et plus » écarte ce qui n'a pas de note, la ville comprise
        assert "city" not in {h.kind for h in await desk.search("strasbourg", near=LILLE, min_rating=4.0)}
    finally:
        await desk.close()
