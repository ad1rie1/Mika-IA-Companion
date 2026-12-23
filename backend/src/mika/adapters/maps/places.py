"""L'index des lieux (ADR 0194, 0244) : les points d'intérêt et les lieux habités, tirés une fois de l'extrait
OpenStreetMap de Geofabrik (``mika carte lieux``, ``adapters/maps/osm.py`` : le schéma 2, avec les attributs d'une
fiche) ou des tuiles de l'archive (ici : le schéma 1, sans détails), cherchés ensuite dans un fichier SQLite du
dossier de données — par le nom (texte intégral), autour d'un point, dans une zone, le long d'un trajet (arbre R),
filtrés (ouvert maintenant, terrasse, végétarien…, cuisine) ; la fiche d'un lieu (``place``). Rien ne sort : la
recherche ne joint personne.

**Construire** (``build``) : les tuiles du zoom le plus fin de l'archive (le 15 de Protomaps, où ``pois`` et
``places`` sont complets), chaque contenu décodé une fois, ses points nommés d'une sorte connue (``CATEGORIES``)
écrits par lots dans un fichier à côté (``….partiel``), qui ne prend la place de l'ancien qu'entier — le serveur
l'ouvre alors de lui-même. La mémoire reste bornée : des tableaux pour les entrées de l'archive, des lots de 10 000
lignes, une grille des villes (quelques dizaines de milliers) pour dire près de quoi est chaque lieu.

**Chercher** (``Places``) : une connexion en lecture seule par requête, dans un fil à part (la boucle ne s'arrête
pas) ; un fichier remplacé se lit à la requête suivante, celles en cours finissent sur l'ancien. Un index de schéma 1
se lit toujours : on y cherche, sans détails (un filtre n'y trouve rien, une fiche n'y a que sa ligne). Ouvert ou
fermé se juge à l'instant de la requête, à l'heure de Paris (``hours``)."""

from __future__ import annotations

import asyncio
import math
import os
import re
import sqlite3
import time
import unicodedata
import zlib
from array import array
from collections import Counter, OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pmtiles.tile import Compression, TileType, deserialize_header, tileid_to_zxy, zxy_to_tileid

from mika.adapters.maps import hours
from mika.adapters.maps import tags as osm_tags
from mika.adapters.maps.config import PlacesConfig
from mika.adapters.maps.geo import M_PER_DEG, box_around, meters_between, widened_box
from mika.adapters.maps.mvt import read_points
from mika.adapters.maps.tiles import BROKEN, DIR_MAX_BYTES, read_directory
from mika.adapters.maps.words import KIND, named, worded
from mika.ports.maps import MapsUnavailable, OsmFacts, PlaceDetail, PlaceHit

#: ce qu'une recherche lève quand l'index manque ou s'abîme : une personne (``app/domains/maps/api.py``) et le modèle (les outils
#: de voyage) le lisent, sans consigne d'exploitation — la console dit comment le refaire (``IndexInfo.reason``)
NOT_READY = "L'index des lieux n'est pas prêt."
DAMAGED = "L'index des lieux est illisible."

# ── ce qu'on garde ──
#: les lieux habités (calque ``places``, leur ``kind_detail``) : jamais une maison isolée ni une ferme
PLACE_KINDS = ("city", "town", "village", "hamlet", "suburb", "neighbourhood", "quarter", "locality")
#: les catégories, dans l'ordre des puces de l'écran : (id, libellé, sortes OpenStreetMap)
CATEGORIES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("manger", "Manger", ("restaurant", "cafe", "fast_food", "bar", "pub", "biergarten", "ice_cream", "food_court")),
    ("dormir", "Dormir", ("hotel", "motel", "guest_house", "hostel", "chalet", "apartment", "camp_site",
                          "caravan_site", "alpine_hut", "wilderness_hut")),
    ("voir", "À voir", ("attraction", "viewpoint", "museum", "gallery", "castle", "manor", "ruins",
                        "archaeological_site", "monument", "memorial", "artwork", "fort", "city_gate", "lighthouse",
                        "place_of_worship", "theme_park", "zoo", "aquarium", "fountain", "lavoir")),
    ("nature", "Nature", ("peak", "saddle", "volcano", "cave_entrance", "spring", "waterfall", "beach", "bay", "cape",
                          "glacier", "nature_reserve", "national_park", "park", "garden", "forest", "wood", "water",
                          "picnic_site")),
    ("route", "En route", ("fuel", "charging_station", "parking", "rest_area", "services", "toilets",
                           "drinking_water", "shelter")),
    ("courses", "Courses", ("supermarket", "convenience", "marketplace", "bakery", "pastry", "butcher", "greengrocer",
                            "deli", "cheese", "wine", "beverages", "mall", "department_store", "farm", "seafood",
                            "chocolate", "confectionery")),
    ("sante", "Santé", ("pharmacy", "hospital", "clinic", "doctors", "dentist", "veterinary")),
    ("sortir", "Sortir", ("cinema", "theatre", "arts_centre", "nightclub", "swimming_pool", "water_park",
                          "sports_centre", "stadium", "golf_course", "horse_riding", "library")),
    ("services", "Services", ("post_office", "atm", "bank", "townhall", "police", "laundry", "car_rental",
                              "bicycle_rental", "station", "bus_station", "ferry_terminal", "aerodrome", "airport")),
    ("villes", "Villes et lieux-dits", PLACE_KINDS),
)
TOWNS = "villes"
LABELS: tuple[tuple[str, str], ...] = tuple((key, worded(label)) for key, label, _kinds in CATEGORIES)
#: la catégorie de chaque sorte du calque ``pois``
POI_CATEGORY = {kind: key for key, _label, kinds in CATEGORIES if key != TOWNS for kind in kinds}
#: chaque sorte en français
KIND_FR = {
    "restaurant": "Restaurant", "cafe": "Café", "fast_food": "Restauration rapide", "bar": "Bar", "pub": "Pub",
    "biergarten": "Biergarten", "ice_cream": "Glacier", "food_court": "Aire de restauration",
    "hotel": "Hôtel", "motel": "Motel", "guest_house": "Chambre d'hôtes", "hostel": "Auberge de jeunesse",
    "chalet": "Chalet", "apartment": "Meublé de tourisme", "camp_site": "Camping",
    "caravan_site": "Aire de camping-cars", "alpine_hut": "Refuge", "wilderness_hut": "Cabane",
    "attraction": "Attraction", "viewpoint": "Point de vue", "museum": "Musée", "gallery": "Galerie",
    "castle": "Château", "manor": "Manoir", "ruins": "Ruines", "archaeological_site": "Site archéologique",
    "monument": "Monument", "memorial": "Mémorial", "artwork": "Œuvre d'art", "fort": "Fort",
    "city_gate": "Porte de ville", "lighthouse": "Phare", "place_of_worship": "Lieu de culte",
    "theme_park": "Parc d'attractions", "zoo": "Zoo", "aquarium": "Aquarium", "fountain": "Fontaine",
    "lavoir": "Lavoir",
    "peak": "Sommet", "saddle": "Col", "volcano": "Volcan", "cave_entrance": "Grotte", "spring": "Source",
    "waterfall": "Cascade", "beach": "Plage", "bay": "Baie", "cape": "Cap", "glacier": "Glacier",
    "nature_reserve": "Réserve naturelle", "national_park": "Parc national", "park": "Parc", "garden": "Jardin",
    "forest": "Forêt", "wood": "Bois", "water": "Plan d'eau", "picnic_site": "Aire de pique-nique",
    "fuel": "Station-service", "charging_station": "Borne de recharge", "parking": "Parking",
    "rest_area": "Aire de repos", "services": "Aire de services", "toilets": "Toilettes",
    "drinking_water": "Eau potable", "shelter": "Abri",
    "supermarket": "Supermarché", "convenience": "Épicerie", "marketplace": "Marché", "bakery": "Boulangerie",
    "pastry": "Pâtisserie", "butcher": "Boucherie", "greengrocer": "Primeur", "deli": "Traiteur",
    "cheese": "Fromagerie", "wine": "Caviste", "beverages": "Boissons", "mall": "Centre commercial",
    "department_store": "Grand magasin", "farm": "Vente à la ferme", "seafood": "Poissonnerie",
    "chocolate": "Chocolatier", "confectionery": "Confiserie",
    "pharmacy": "Pharmacie", "hospital": "Hôpital", "clinic": "Clinique", "doctors": "Médecin",
    "dentist": "Dentiste", "veterinary": "Vétérinaire",
    "cinema": "Cinéma", "theatre": "Théâtre", "arts_centre": "Centre culturel", "nightclub": "Boîte de nuit",
    "swimming_pool": "Piscine", "water_park": "Parc aquatique", "sports_centre": "Centre sportif",
    "stadium": "Stade", "golf_course": "Golf", "horse_riding": "Équitation", "library": "Bibliothèque",
    "post_office": "Bureau de poste", "atm": "Distributeur de billets", "bank": "Banque", "townhall": "Mairie",
    "police": "Police", "laundry": "Laverie", "car_rental": "Location de voitures",
    "bicycle_rental": "Location de vélos", "station": "Gare", "bus_station": "Gare routière",
    "ferry_terminal": "Gare maritime", "aerodrome": "Aérodrome", "airport": "Aéroport",
    "city": "Ville", "town": "Ville", "village": "Village", "hamlet": "Hameau", "suburb": "Quartier",
    "neighbourhood": "Quartier", "quarter": "Quartier", "locality": "Lieu-dit",
}
#: les lieux habités près desquels on dit qu'est un point d'intérêt ; un quartier, un hameau, un lieu-dit se disent
#: près d'une commune (``COMMUNES``) ; une ville, un village ne se disent près de rien
NEAR_KINDS = ("city", "town", "village", "suburb")
COMMUNES = ("city", "town", "village")
#: les communes qu'un début de leur nom suffit à nommer (ADR 0337)
CITIES = ("city", "town")
TOWN_RADIUS_M = 15_000

# ── le fichier ──
#: le schéma 1 (ADR 0194), tiré des tuiles : le nom, la sorte, la catégorie, la position, l'importance, la commune
SCHEMA_VERSION = "1"
_TABLES = """
CREATE VIRTUAL TABLE place_text USING fts5(name, town, content='place', content_rowid='id',
                                           tokenize='unicode61 remove_diacritics 2');
CREATE VIRTUAL TABLE place_box USING rtree(id, lat0, lat1, lon0, lon1);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
SCHEMA = """
CREATE TABLE place (id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, category TEXT NOT NULL,
                    lat REAL NOT NULL, lon REAL NOT NULL, weight INTEGER NOT NULL, town TEXT NOT NULL DEFAULT '');
""" + _TABLES
#: le schéma 2 (ADR 0244), tiré de l'extrait OpenStreetMap : en plus, l'objet d'OpenStreetMap (``n123``, ``w45``,
#: ``r6``), les filtres qu'il vérifie (des bits, ``tags.FEATURE_RULES``), sa cuisine rangée (« french;regional »), ses
#: horaires tels quels, et les attributs de sa fiche (JSON, ``tags.KEPT``)
DETAILED_VERSION = "2"
DETAILED_SCHEMA = """
CREATE TABLE place (id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, category TEXT NOT NULL,
                    lat REAL NOT NULL, lon REAL NOT NULL, weight INTEGER NOT NULL, town TEXT NOT NULL DEFAULT '',
                    osm TEXT NOT NULL DEFAULT '', features INTEGER NOT NULL DEFAULT 0,
                    cuisine TEXT NOT NULL DEFAULT '', hours TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '');
""" + _TABLES
#: posé une fois les lieux écrits : les plus importants d'abord, dans une grande zone (la France entière, de loin)
RANK_INDEX = "CREATE INDEX place_weight ON place(weight)"
#: une fiche par son objet d'OpenStreetMap (schéma 2)
OSM_INDEX = "CREATE INDEX place_osm ON place(osm)"
BATCH = 10_000
SAY_EVERY = 50_000
#: les contenus décodés gardés (l'océan, les terres vides : des tuiles qui partagent le leur, sans suite)
CONTENTS_KEPT = 256
LAYERS = ("pois", "places")
KEYS = frozenset({"name", "name:fr", "kind", "kind_detail", "min_zoom", "population_rank"})
NAME_MAX = 200
#: une tuile plus grosse ne se lit pas (compressée, puis ouverte) : celles de Protomaps font quelques centaines de Ko
BUILD_TILE_MAX = 16 * 1024 * 1024
BUILD_PLAIN_MAX = 64 * 1024 * 1024
#: deux points d'une tuile plus proches que cette part de son côté (au zoom 15, une centaine de mètres) : un même lieu
#: s'ils ont le même nom et la même catégorie
SAME_PLACE = 0.1

# ── chercher ──
LIMIT_MAX = 50
WORDS_MAX = 8
#: les mots qui ne disent rien d'un nom (« Lac de la Forêt ») : écartés quand il en reste d'autres
STOPWORDS = frozenset({"le", "la", "les", "l", "de", "du", "des", "d", "et", "à", "a", "au", "aux", "en", "sur",
                       "sous", "un", "une", "the", "of"})
#: une zone plus grande que tant de degrés carrés se lit par ordre d'importance, pas par l'arbre R (qui y
#: énumérerait des millions de lieux)
WIDE_DEG2 = 1.0
#: bm25 : le nom pèse plus que la ville
BM25 = "bm25(place_text, 10.0, 2.0)"
#: les rayons essayés autour d'un point (km) : d'abord tout près
NEAR_RADII_KM = (1, 5, 25, 100, 400)
TEXT_RADII_KM = (3, 20, 100, 500)
TEXT_CANDIDATES = 300
#: un texte qui nomme une ville la met en tête, où qu'elle soit (ADR 0337) : au plus tant de lieux habités, lus parmi
#: tant de candidats (les plus importants) ; un texte plus court ne nomme rien
TOWNS_LEAD = 3
TOWN_CANDIDATES = 200
TOWN_NAME_MIN = 3
#: l'article qu'un nom de ville porte devant lui (« Le Mans », « L'Haÿ-les-Roses ») : on peut le taire
TOWN_ARTICLES = ("le ", "la ", "les ", "l ")
#: le long d'un trajet : sa ligne simplifiée à tant de points, et au plus tant de lieux lus par tronçon
ALONG_POINTS = 300
ALONG_PER_SEGMENT = 200
#: un tronçon se cherche par morceaux d'au plus deux couloirs de long : chaque boîte reste de la taille du couloir
#: (une boîte grande comme un tronçon de 200 km ne rendrait que ses lieux les plus importants, souvent loin de la
#: route) ; au plus tant de boîtes pour tout le trajet (au-delà, les morceaux s'allongent)
ALONG_BOXES_MAX = 1_500
#: ouest, sud, est, nord : partout
WORLD = (-180.0, -90.0, 180.0, 90.0)


def _kind_name(kind: str) -> str:
    """La sorte d'un lieu, en mots ; une sorte qu'on ne connaît pas : sa clé, lisible."""
    name = named(kind, KIND_FR, KIND)
    return name[:1].upper() + name[1:]


class BuildFailed(Exception):
    """L'index ne s'est pas construit : dit en mots ; celui en place reste tel quel."""


@dataclass(frozen=True, slots=True)
class Built:
    path: Path
    count: int
    #: les tuiles parcourues (du zoom le plus fin) et celles qui ne se lisaient pas
    tiles: int
    broken: int
    zoom: int
    categories: dict[str, int]
    #: les sortes nommées laissées de côté, les plus fréquentes d'abord (pour régler ``CATEGORIES``)
    skipped: list[tuple[str, int]]
    seconds: float


# ── construire ──

def _clean(text: object) -> str:
    """Un nom tel qu'on le range : sur une ligne, sans caractère invisible, borné."""
    flat = " ".join(str(text).split())
    if not flat.isprintable():
        flat = "".join(ch for ch in flat if ch.isprintable())
    return flat[:NAME_MAX]


def _int(value: object, default: int) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int | float) and math.isfinite(value):
        return int(value)
    return default


def _pread(fd: int, offset: int, length: int) -> bytes:
    data = os.pread(fd, length, offset)
    if len(data) != length:
        raise ValueError("l'archive est tronquée")
    return data


def _latlon(z: int, x: float, y: float) -> tuple[float, float]:
    n = 1 << z
    lon = x / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * y / n))))
    return round(lat, 6), round(lon, 6)


def _zoom_entries(fd: int, h: Mapping[str, Any], zoom: int) -> tuple[array, array, array, array]:
    """Les entrées du zoom ``zoom`` (identifiant, suite, où est le contenu, sa longueur), dans l'ordre des
    identifiants : la racine, puis les feuilles qui touchent ce zoom, chacune lue une fois et lâchée."""
    lo, hi = zxy_to_tileid(zoom, 0, 0), zxy_to_tileid(zoom + 1, 0, 0)
    ids, runs, offsets, lengths = array("Q"), array("I"), array("Q"), array("I")

    def walk(offset: int, length: int, end: int, depth: int) -> None:
        if not 0 < length <= DIR_MAX_BYTES:
            raise ValueError("un répertoire hors des bornes")
        found = read_directory(_pread(fd, offset, length))
        for i in range(len(found)):
            tile_id, run = found.ids[i], found.runs[i]
            if run == 0:  # une feuille : les identifiants de la sienne à la suivante
                stop = found.ids[i + 1] if i + 1 < len(found) else end
                if tile_id < hi and stop > lo and depth < 3:
                    walk(h["leaf_directory_offset"] + found.offsets[i], found.lengths[i], stop, depth + 1)
                continue
            first, last = max(tile_id, lo), min(tile_id + run, hi)
            if first < last:
                ids.append(first)
                runs.append(last - first)
                offsets.append(found.offsets[i])
                lengths.append(found.lengths[i])

    walk(h["root_offset"], h["root_length"], 1 << 64, 0)
    return ids, runs, offsets, lengths


def _open_tile(raw: bytes, compression: Compression) -> bytes:
    if compression is Compression.NONE:
        return raw
    unzip = zlib.decompressobj(wbits=31)
    plain = unzip.decompress(raw, BUILD_PLAIN_MAX)
    if not unzip.eof:
        raise ValueError("une tuile tronquée ou démesurée")
    return plain


class _Rows:
    """Ce qu'un contenu de tuile apporte à l'index : ses points gardés, en fractions de la tuile."""

    def __init__(self, skipped: Counter[str]) -> None:
        self.skipped = skipped

    def accept(self, layer: str, props: Mapping[str, object]) -> bool:
        name = props.get("name:fr") or props.get("name")
        if not isinstance(name, str) or not name.strip():
            return False
        if layer == "pois":
            kind = props.get("kind")
            if kind in POI_CATEGORY:
                return True
            self.skipped[f"pois:{kind}"] += 1
            return False
        kind = props.get("kind_detail") or props.get("kind")
        if kind in PLACE_KINDS:
            return True
        self.skipped[f"places:{kind}"] += 1
        return False

    def of(self, plain: bytes) -> list[tuple[float, float, str, str, str, int]]:
        out = []
        #: un lieu cartographié deux fois (son point et son bâtiment : « Musée de l'Hospice Comtesse » et « … de
        #: l'hospice comtesse ») ne compte qu'une : même nom, même catégorie, à quelques dizaines de mètres
        seen: dict[tuple[str, str], list[tuple[float, float]]] = {}
        for p in read_points(plain, LAYERS, keys=KEYS, accept=self.accept):
            props = p.props
            name = _clean(props.get("name:fr") or props.get("name"))
            if not name:
                continue
            reach = max(0, min(17, 17 - _int(props.get("min_zoom"), 15)))
            if p.layer == "pois":
                kind = str(props["kind"])
                category, weight = POI_CATEGORY[kind], reach
            else:
                kind = str(props.get("kind_detail") or props.get("kind"))
                category, weight = TOWNS, reach + max(0, min(20, _int(props.get("population_rank"), 0)))
            u, v = p.x / p.extent, p.y / p.extent
            twins = seen.setdefault((name.casefold(), category), [])
            if any(abs(u - a) < SAME_PLACE and abs(v - b) < SAME_PLACE for a, b in twins):
                continue
            twins.append((u, v))
            out.append((u, v, name, kind, category, weight))
        return out


def build(archive: Path, out: Path, say: Callable[[str], None] = lambda _text: None) -> Built:
    """L'index des lieux de cette archive PMTiles (vectorielle, au schéma Protomaps), écrit dans ``out``."""
    started = time.monotonic()
    try:
        fd = os.open(archive, os.O_RDONLY)
    except OSError:
        raise BuildFailed(f"l'archive {archive.name} n'est pas là") from None
    partial = out.with_name(out.name + ".partiel")
    db: sqlite3.Connection | None = None
    try:
        try:
            h = deserialize_header(_pread(fd, 0, 127))
        except BROKEN:
            raise BuildFailed("ce n'est pas une archive PMTiles (version 3) lisible") from None
        if h["tile_type"] is not TileType.MVT:
            raise BuildFailed("ses tuiles ne sont pas vectorielles : aucun lieu à y lire")
        if h["tile_compression"] not in (Compression.GZIP, Compression.NONE):
            raise BuildFailed("ses tuiles sont compressées autrement qu'en gzip : refais-la avec mika carte extraire")
        if h["internal_compression"] is not Compression.GZIP:
            raise BuildFailed("ses répertoires sont rangés autrement qu'en gzip : refais-la avec mika carte extraire")
        zoom = h["max_zoom"]
        try:
            ids, runs, offsets, lengths = _zoom_entries(fd, h, zoom)
        except BROKEN:
            raise BuildFailed("un répertoire de l'archive est abîmé") from None
        total = sum(runs)
        say(f"{total} tuiles au zoom {zoom}" + ("" if zoom >= 15 else
            " (le plus fin de l'archive : sous le 15, des lieux manquent)"))
        partial.unlink(missing_ok=True)
        db = sqlite3.connect(partial)
        db.execute("PRAGMA journal_mode=OFF")
        db.execute("PRAGMA synchronous=OFF")
        db.execute("PRAGMA cache_size=-65536")
        db.executescript(SCHEMA)
        skipped: Counter[str] = Counter()
        rows = _Rows(skipped)
        kept: OrderedDict[int, list[tuple[float, float, str, str, str, int]]] = OrderedDict()
        places: list[tuple[int, str, str, str, float, float, int]] = []
        categories: Counter[str] = Counter()
        count = broken = done = 0
        next_say = SAY_EVERY
        data_at = h["tile_data_offset"]
        for k in range(len(ids)):
            offset, length = offsets[k], lengths[k]
            found = kept.get(offset)
            if found is None:
                try:
                    if length > BUILD_TILE_MAX:
                        raise ValueError("une tuile démesurée")
                    found = rows.of(_open_tile(_pread(fd, data_at + offset, length), h["tile_compression"]))
                except (ValueError, zlib.error, OSError):
                    broken += 1
                    found = []
                kept[offset] = found
                if len(kept) > CONTENTS_KEPT:
                    kept.popitem(last=False)
            else:
                kept.move_to_end(offset)
            if found:
                for t in range(runs[k]):  # une suite partage son contenu : ses points dans chacune de ses tuiles
                    z, x, y = tileid_to_zxy(ids[k] + t)
                    for u, v, name, kind, category, weight in found:
                        lat, lon = _latlon(z, x + u, y + v)
                        count += 1
                        places.append((count, name, kind, category, lat, lon, weight))
                        categories[category] += 1
                if len(places) >= BATCH:
                    _write(db, places)
            done += runs[k]
            if done >= next_say:
                say(f"{done} tuiles sur {total} : {count} lieux")
                next_say += SAY_EVERY
        _write(db, places)
        say(f"{done} tuiles lues : {count} lieux ; près de quelle ville est chacun…")
        towns(db)
        bounds = (h["min_lon_e7"] / 1e7, h["min_lat_e7"] / 1e7, h["max_lon_e7"] / 1e7, h["max_lat_e7"] / 1e7)
        seal(db, partial, out, say, [("version", SCHEMA_VERSION), ("source", archive.name), ("count", str(count)),
                                     ("zoom", str(zoom)), ("bounds", ",".join(f"{v:.5f}" for v in bounds))])
        db = None
    except sqlite3.Error as exc:
        raise BuildFailed(f"l'index ne s'écrit pas ({exc})") from None
    except OSError as exc:
        raise BuildFailed(f"l'archive ne se lit plus ({exc.strerror or exc})") from None
    finally:
        os.close(fd)
        if db is not None:
            db.close()
        partial.unlink(missing_ok=True)
    return Built(out, count, done, broken, zoom, dict(categories), skipped.most_common(25),
                 round(time.monotonic() - started, 1))


def seal(db: sqlite3.Connection, partial: Path, out: Path, say: Callable[[str], None],
         meta: list[tuple[str, str]], *, more: Sequence[str] = ()) -> None:
    """Finir un index écrit dans ``partial`` : le texte intégral, l'ordre d'importance (et ``more``), ses
    statistiques, ce qu'il dit de lui (``meta``, plus ``built``) ; puis il prend la place de ``out``, entier. Ferme
    ``db``."""
    say("l'index du texte…")
    db.execute("INSERT INTO place_text(place_text) VALUES ('rebuild')")
    db.execute("INSERT INTO place_text(place_text) VALUES ('optimize')")
    db.execute(RANK_INDEX)
    for sql in more:
        db.execute(sql)
    db.execute("ANALYZE")
    built = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    db.executemany("INSERT INTO meta(key, value) VALUES (?, ?)", [*meta, ("built", built)])
    db.commit()
    db.close()
    with partial.open("rb") as f:
        os.fsync(f.fileno())
    os.replace(partial, out)


def _write(db: sqlite3.Connection, places: list[tuple[int, str, str, str, float, float, int]]) -> None:
    if not places:
        return
    db.executemany("INSERT INTO place(id, name, kind, category, lat, lon, weight) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   places)
    db.executemany("INSERT INTO place_box(id, lat0, lat1, lon0, lon1) VALUES (?, ?, ?, ?, ?)",
                   [(p[0], p[4], p[4], p[5], p[5]) for p in places])
    db.commit()
    places.clear()


#: la grille des villes : des cases de tant de degrés
CELL_DEG = 0.05


class _Grid:
    """Les lieux habités, rangés par cases : le plus proche d'un point, à moins de ``TOWN_RADIUS_M``."""

    def __init__(self, towns: Sequence[tuple[str, str, float, float]], kinds: Sequence[str]) -> None:
        self.cells: dict[tuple[int, int], list[tuple[float, float, str]]] = {}
        for name, kind, lat, lon in towns:
            if kind in kinds:
                self.cells.setdefault((math.floor(lat / CELL_DEG), math.floor(lon / CELL_DEG)), []).append(
                    (lat, lon, name))

    def nearest(self, lat: float, lon: float, *, besides: str = "") -> str:
        ci, cj = math.floor(lat / CELL_DEG), math.floor(lon / CELL_DEG)
        cos = max(0.05, math.cos(math.radians(lat)))
        step = CELL_DEG * M_PER_DEG * cos  # au moins tant de mètres entre ce point et le dehors de l'anneau k
        best, best_d2 = "", float(TOWN_RADIUS_M) ** 2
        k = 0
        while True:
            for di in range(-k, k + 1):
                for dj in range(-k, k + 1):
                    if max(abs(di), abs(dj)) != k:
                        continue  # seulement l'anneau k
                    for t_lat, t_lon, name in self.cells.get((ci + di, cj + dj), ()):
                        if name == besides:
                            continue
                        dy = (t_lat - lat) * M_PER_DEG
                        dx = (t_lon - lon) * M_PER_DEG * cos
                        d2 = dx * dx + dy * dy
                        if d2 < best_d2:
                            best, best_d2 = name, d2
            reach = k * step
            if reach * reach >= best_d2 or reach >= TOWN_RADIUS_M:
                return best
            k += 1


def towns(db: sqlite3.Connection) -> None:
    """``town`` : la ville, le village (ou le quartier) le plus proche de chaque lieu, à moins de 15 km."""
    found = db.execute(f"SELECT name, kind, lat, lon FROM place WHERE category = '{TOWNS}' AND kind IN "
                       f"({', '.join(repr(k) for k in NEAR_KINDS)})").fetchall()
    near, communes = _Grid(found, NEAR_KINDS), _Grid(found, COMMUNES)
    last = 0
    while True:
        batch = db.execute("SELECT id, name, kind, category, lat, lon FROM place WHERE id > ? ORDER BY id LIMIT ?",
                           (last, BATCH)).fetchall()
        if not batch:
            return
        updates = []
        for pid, name, kind, category, lat, lon in batch:
            if category != TOWNS:
                town = near.nearest(lat, lon)
            elif kind in COMMUNES:
                town = ""  # une ville, un village : près de rien
            else:
                town = communes.nearest(lat, lon, besides=name)
            if town:
                updates.append((town, pid))
        db.executemany("UPDATE place SET town = ? WHERE id = ?", updates)
        db.commit()
        last = batch[-1][0]


# ── chercher ──

def search_words(text: str) -> list[str]:
    """Les mots cherchés : des lettres et des chiffres seulement (ni guillemets ni opérateurs : une requête du texte
    intégral ne lève jamais) ; « le », « de »… et une lettre seule ne comptent que s'ils sont tout ce qu'on cherche."""
    words = [w[:40] for w in re.findall(r"[^\W_]+", text.lower())][:WORDS_MAX * 3]
    meaningful = [w for w in words if w not in STOPWORDS and len(w) > 1]
    return (meaningful or words)[:WORDS_MAX]


def match_query(words: Sequence[str]) -> str:
    """La requête du texte intégral : tous les mots (ET), chacun en début de mot — sauf un mot de deux lettres, exact
    (« ay » ne cherche pas tout ce qui commence par « ay »)."""
    return " ".join(f'"{w}"' if len(w) <= 2 else f'"{w}"*' for w in words)


def town_key(text: str) -> str:
    """Un nom de ville tel qu'on le compare : sans accents ni casse, la ponctuation en espaces, sans son article de tête
    (« Le Mans » → « mans », « Saint-Malo » → « saint malo »)."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    key = " ".join(re.sub(r"[\W_]+", " ", plain.casefold()).split())
    for article in TOWN_ARTICLES:
        if key.startswith(article):
            return key[len(article):]
    return key


def names_town(hit: PlaceHit, text: str) -> bool:
    """Ce lieu est-il une commune que ce texte nomme : son nom même (« saint malo », « mouzeil »), ou, pour une ville,
    son début (« strasb », « mans ») ? Ni un hameau, ni un lieu-dit, ni un quartier : « boulangerie » ne nomme pas
    le lieu-dit « La Boulangerie » à 100 km."""
    key = town_key(text)
    if hit.category != TOWNS or hit.kind not in COMMUNES or len(key) < TOWN_NAME_MIN:
        return False
    name = town_key(hit.name)
    return name == key or (hit.kind in CITIES and name.startswith(key))


def towns_first(hits: Sequence[PlaceHit], text: str) -> tuple[list[PlaceHit], list[PlaceHit]]:
    """Les villes que ce texte nomme (``TOWNS_LEAD`` au plus, dans leur ordre), et le reste, dans le sien."""
    lead = [h for h in hits if names_town(h, text)][:TOWNS_LEAD]
    ids = {h.id for h in lead}
    return lead, [h for h in hits if h.id not in ids]


#: ce qu'une ligne de l'index donne : ses colonnes lues, selon le schéma (le 2 en ajoute quatre)
COLUMNS = "p.id, p.name, p.kind, p.category, p.lat, p.lon, p.weight, p.town"
DETAIL_COLUMNS = ", p.osm, p.features, p.cuisine, p.hours"
HOURS_AT = 11
#: un filtre qui se juge après la requête (ouvert maintenant) lit plus de candidats, au plus tant
CANDIDATES_MAX = 2_000
OSM_ID = re.compile(r"^([nwr])(\d{1,15})$")
ROW_ID = re.compile(r"^l(\d{1,15})$")
OSM_PAGES = {"n": "node", "w": "way", "r": "relation"}
WIKIDATA = re.compile(r"^Q\d{1,12}$")


@dataclass(frozen=True, slots=True)
class _Ask:
    """Une recherche : le schéma de l'index (les colonnes lues), ce qui la filtre, l'instant (pour les horaires)."""

    detailed: bool
    at: datetime
    category: str = ""
    features: int = 0
    cuisine: str = ""
    open_now: bool = False
    kinds: tuple[str, ...] = ()

    @property
    def columns(self) -> str:
        return COLUMNS + (DETAIL_COLUMNS if self.detailed else "")

    def where(self) -> tuple[str, list[Any]]:
        """Ce que la requête filtre elle-même : `` AND …`` et ses paramètres."""
        sql, params = "", []
        if self.category:
            sql += " AND p.category = ?"
            params.append(self.category)
        if self.kinds:
            sql += f" AND p.kind IN ({', '.join('?' * len(self.kinds))})"
            params += self.kinds
        if self.features:
            sql += " AND (p.features & ?) = ?"
            params += [self.features, self.features]
        if self.cuisine:
            sql += " AND instr(';' || p.cuisine || ';', ?) > 0"
            params.append(f";{self.cuisine};")
        if self.open_now:
            sql += " AND p.hours != ''"
        return sql, params

    def widen(self, n: int) -> int:
        """Combien de candidats lire pour en garder ``n`` après le filtre des horaires."""
        return min(CANDIDATES_MAX, 8 * n + 200) if self.open_now else n

    def keeps(self, row: Sequence[Any]) -> bool:
        return not self.open_now or hours.state_at(row[HOURS_AT], self.at)[0] == hours.OPEN


def _hit(row: Sequence[Any], ask: _Ask, *, distance_m: float | None = None,
         along_m: float | None = None) -> PlaceHit:
    pid, name, kind, category, lat, lon, _weight, town = row[:8]
    more: dict[str, Any] = {}
    if ask.detailed:
        osm, features, cuisine, raw_hours = row[8:12]
        state, text = hours.state_at(raw_hours, ask.at) if raw_hours else ("", "")
        more = {"osm": osm, "open_state": state, "open_text": text, "cuisine": osm_tags.cuisine_fr(cuisine),
                "tags": osm_tags.features_named(int(features or 0))}
    return PlaceHit(id=f"l{pid}", name=name, kind=kind, kind_fr=_kind_name(kind),
                    category=category, lat=lat, lon=lon, town=town,
                    distance_m=None if distance_m is None else round(distance_m),
                    along_m=None if along_m is None else round(along_m), **more)


def _in_box(conn: sqlite3.Connection, box: tuple[float, float, float, float], ask: _Ask, *, limit: int,
            closest_to: tuple[float, float] | None = None, tree: bool = False) -> list[tuple[Any, ...]]:
    """Ce qui est dans la boîte (par l'arbre R) : les plus importants d'abord, ou les plus proches de ``closest_to``
    (une distance approchée, l'ordre exact se refait ensuite) ; au plus ``limit``. ``tree`` : toujours par l'arbre
    R, même pour une boîte plus grande que ``WIDE_DEG2`` (un morceau de trajet près des pôles)."""
    w, s, e, n = box
    where, filters = ask.where()
    if closest_to is None and not tree and (e - w) * (n - s) > WIDE_DEG2:
        # une grande zone : les plus importants d'abord, sans énumérer tout ce qu'elle contient
        sql = (f"SELECT {ask.columns} FROM place p INDEXED BY place_weight "
               f"WHERE p.lat BETWEEN ? AND ? AND p.lon BETWEEN ? AND ?{where} ORDER BY p.weight DESC LIMIT ?")
        return conn.execute(sql, [s, n, w, e, *filters, limit]).fetchall()
    sql = (f"SELECT {ask.columns} FROM place_box b JOIN place p ON p.id = b.id "
           f"WHERE b.lat0 <= ? AND b.lat1 >= ? AND b.lon0 <= ? AND b.lon1 >= ?{where}")
    params: list[Any] = [n, s, e, w, *filters]
    if closest_to is None:
        sql += " ORDER BY p.weight DESC LIMIT ?"
    else:
        lat, lon = closest_to
        cos2 = math.cos(math.radians(lat)) ** 2
        sql += " ORDER BY (p.lat - ?) * (p.lat - ?) + (p.lon - ?) * (p.lon - ?) * ? LIMIT ?"
        params += [lat, lat, lon, lon, cos2]
    params.append(limit)
    return conn.execute(sql, params).fetchall()


def _around(conn: sqlite3.Connection, lat: float, lon: float, radius_m: float, ask: _Ask,
            limit: int) -> list[PlaceHit]:
    near = []
    for row in _in_box(conn, box_around(lat, lon, radius_m), ask, limit=ask.widen(3 * limit + 50), closest_to=(lat, lon)):
        d = meters_between(lat, lon, row[4], row[5])
        if d <= radius_m and ask.keeps(row):
            near.append((d, -row[6], row))
    near.sort(key=lambda t: (t[0], t[1]))
    return [_hit(row, ask, distance_m=d) for d, _w, row in near[:limit]]


def _nearest(conn: sqlite3.Connection, lat: float, lon: float, ask: _Ask, limit: int) -> list[PlaceHit]:
    """Les plus proches, de plus en plus loin jusqu'à en avoir assez."""
    found: list[PlaceHit] = []
    for km in NEAR_RADII_KM:
        found = _around(conn, lat, lon, km * 1000, ask, limit)
        if len(found) >= limit:
            break
    return found


def _towns(conn: sqlite3.Connection, words: list[str], text: str, near: tuple[float, float] | None,
           bbox: tuple[float, float, float, float] | None, ask: _Ask) -> list[PlaceHit]:
    """Les villes que ce texte nomme (``names_town``), partout : une ville ne se cherche pas qu'autour de soi ni dans
    la zone de la carte. Les plus importantes d'abord, puis les plus proches (du point, sinon du centre de la zone)."""
    if len(town_key(text)) < TOWN_NAME_MIN or ask.category not in ("", TOWNS) or ask.features or ask.cuisine \
            or ask.open_now:
        return []
    sql = f"SELECT {ask.columns} FROM place_text JOIN place p ON p.id = place_text.rowid " \
          "WHERE place_text MATCH ? AND p.category = ? ORDER BY p.weight DESC LIMIT ?"
    try:
        rows = conn.execute(sql, [f"name : ({match_query(words)})", TOWNS, TOWN_CANDIDATES]).fetchall()
    except sqlite3.OperationalError:  # une requête illisible malgré tout : aucune ville
        return []
    center = near
    if center is None and bbox is not None:
        center = ((bbox[1] + bbox[3]) / 2, (bbox[0] + bbox[2]) / 2)
    named = []
    for row in rows:
        hit = _hit(row, ask, distance_m=meters_between(near[0], near[1], row[4], row[5]) if near else None)
        if names_town(hit, text):
            away = meters_between(center[0], center[1], row[4], row[5]) if center else 0.0
            named.append((-row[6], away, hit))
    named.sort(key=lambda t: (t[0], t[1]))
    return [hit for _w, _d, hit in named[:TOWNS_LEAD]]


def _text(conn: sqlite3.Connection, words: list[str], near: tuple[float, float] | None,
          bbox: tuple[float, float, float, float] | None, ask: _Ask, limit: int, text: str = "") -> list[PlaceHit]:
    """Par le texte : d'abord les villes qu'il nomme, où qu'elles soient (``_towns``, ADR 0337) ; puis chaque mot (en
    début de mot) dans le nom ou la ville, rangé par la pertinence, l'importance du lieu et la distance au point donné.
    Autour d'un point : d'abord tout près, puis de plus en plus loin."""
    lead = _towns(conn, words, text, near, bbox, ask)
    led = {h.id for h in lead}
    match = match_query(words)
    boxes: list[tuple[float, float, float, float] | None]
    if bbox is not None:
        boxes = [bbox]
    elif near is not None:
        boxes = [box_around(near[0], near[1], km * 1000) for km in TEXT_RADII_KM] + [None]
    else:
        boxes = [None]
    where, filters = ask.where()
    #: ce qu'ont trouvé les zones déjà lues : gardé quand on élargit (le plus proche ne se perd pas parmi les
    #: meilleurs textes d'une zone plus grande)
    found: dict[int, tuple[Any, ...]] = {}
    for box in boxes:
        sql = f"SELECT {ask.columns}, {BM25} FROM place_text JOIN place p ON p.id = place_text.rowid " \
              f"WHERE place_text MATCH ?{where}"
        params: list[Any] = [match, *filters]
        if box is not None:
            sql += " AND p.lat BETWEEN ? AND ? AND p.lon BETWEEN ? AND ?"
            params += [box[1], box[3], box[0], box[2]]
        sql += f" ORDER BY {BM25} LIMIT ?"
        params.append(ask.widen(TEXT_CANDIDATES))
        try:
            for row in conn.execute(sql, params).fetchall():
                if ask.keeps(row):
                    found.setdefault(row[0], row)
        except sqlite3.OperationalError:  # une requête illisible malgré tout : rien trouvé, jamais une erreur
            return lead[:limit]
        if len(found) >= limit:
            break
    rows = [row for row in found.values() if f"l{row[0]}" not in led]
    best = max((-row[-1] for row in rows), default=0.0) or 1.0
    scored = []
    for row in rows:
        d = meters_between(near[0], near[1], row[4], row[5]) if near is not None else None
        score = 3.0 * (-row[-1] / best) + 0.1 * row[6] - (0.8 * math.log1p(d / 1000) if d is not None else 0.0)
        scored.append((score, d, row))
    scored.sort(key=lambda t: -t[0])
    return [*lead, *(_hit(row[:-1], ask, distance_m=d) for _s, d, row in scored)][:limit]


def _project(points: Sequence[tuple[float, float]], lat0: float) -> list[tuple[float, float]]:
    cos = math.cos(math.radians(lat0))
    return [(lon * M_PER_DEG * cos, lat * M_PER_DEG) for lat, lon in points]


def _segment(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> tuple[float, float]:
    """La distance d'un point à un segment, et où il s'y projette (0 au début, 1 à la fin)."""
    vx, vy = bx - ax, by - ay
    span = vx * vx + vy * vy
    t = 0.0 if span == 0 else max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / span))
    dx, dy = px - (ax + t * vx), py - (ay + t * vy)
    return math.hypot(dx, dy), t


def simplify(line: Sequence[tuple[float, float]], tolerance_m: float, most: int = ALONG_POINTS) -> list[int]:
    """Les indices des points d'une ligne (lat, lon) qu'on garde (Douglas-Peucker, à ``tolerance_m`` près) : au plus
    ``most``, la tolérance doublée tant qu'il en faut moins."""
    if len(line) <= 2:
        return list(range(len(line)))
    xy = _project(line, sum(p[0] for p in line) / len(line))
    while True:
        keep = {0, len(line) - 1}
        stack = [(0, len(line) - 1)]
        while stack:
            a, b = stack.pop()
            far, far_d = -1, tolerance_m
            for i in range(a + 1, b):
                d, _t = _segment(*xy[i], *xy[a], *xy[b])
                if d > far_d:
                    far, far_d = i, d
            if far >= 0:
                keep.add(far)
                stack += [(a, far), (far, b)]
        if len(keep) <= most:
            return sorted(keep)
        tolerance_m *= 2


def _along(conn: sqlite3.Connection, line: Sequence[tuple[float, float]], corridor_m: float, ask: _Ask,
           limit: int) -> list[PlaceHit]:
    """Le long d'une ligne : pour chaque tronçon de la ligne simplifiée, ce qui est dans sa boîte élargie du couloir ;
    la distance exacte à la ligne, et où on le croise ; puis les meilleurs, répartis sur le trajet, dans l'ordre."""
    # d'abord les points trop proches les uns des autres (un tracé en compte des dizaines de milliers) ; la distance
    # parcourue se mesure sur ce qui reste (assez dense pour suivre la route), pas sur la ligne simplifiée
    thin = [line[0]]
    walked = [0.0]
    step = max(10.0, corridor_m / 20)
    for p in line[1:]:
        d = meters_between(*thin[-1], *p)
        if d >= step or p is line[-1]:
            thin.append(p)
            walked.append(walked[-1] + d)
    kept_at = simplify(thin, max(25.0, corridor_m / 5))
    kept = [thin[i] for i in kept_at]
    cumulative = [walked[i] for i in kept_at]
    if len(kept) == 1:
        return _around(conn, kept[0][0], kept[0][1], corridor_m, ask, limit)
    lat0 = sum(p[0] for p in kept) / len(kept)
    xy = _project(kept, lat0)
    best: dict[int, tuple[float, float, tuple[Any, ...]]] = {}
    lengths = [meters_between(*kept[i], *kept[i + 1]) for i in range(len(kept) - 1)]
    piece_m = max(2.0 * corridor_m, 1_000.0, sum(lengths) / ALONG_BOXES_MAX)
    for i in range(len(kept) - 1):
        (a_lat, a_lon), (b_lat, b_lon) = kept[i], kept[i + 1]
        pieces = max(1, math.ceil(lengths[i] / piece_m))
        for k in range(pieces):
            # un morceau du tronçon, sa boîte élargie du couloir : petite, elle se lit par l'arbre R
            t0, t1 = k / pieces, (k + 1) / pieces
            lat_a, lon_a = a_lat + (b_lat - a_lat) * t0, a_lon + (b_lon - a_lon) * t0
            lat_b, lon_b = a_lat + (b_lat - a_lat) * t1, a_lon + (b_lon - a_lon) * t1
            box = widened_box(min(lat_a, lat_b), min(lon_a, lon_b), max(lat_a, lat_b), max(lon_a, lon_b), corridor_m)
            for row in _in_box(conn, box, ask, limit=ALONG_PER_SEGMENT, tree=True):
                px, py = _project([(row[4], row[5])], lat0)[0]
                d, t = _segment(px, py, *xy[i], *xy[i + 1])
                if d <= corridor_m and (row[0] not in best or d < best[row[0]][0]):
                    best[row[0]] = (d, cumulative[i] + t * (cumulative[i + 1] - cumulative[i]), row)
    if not best:
        return []
    # répartis : le meilleur de chaque part du trajet, puis les meilleurs qui restent
    total = cumulative[-1] or 1.0

    def merit(item: tuple[float, float, tuple[Any, ...]]) -> float:
        return item[2][6] - 2.0 * item[0] / max(corridor_m, 1.0)

    ranked = sorted(best.values(), key=merit, reverse=True)
    chosen: dict[int, tuple[float, float, tuple[Any, ...]]] = {}
    parts: set[int] = set()
    for item in ranked:
        part = min(limit - 1, int(item[1] / total * limit))
        if part not in parts:
            parts.add(part)
            chosen[item[2][0]] = item
    for item in ranked:
        if len(chosen) >= limit:
            break
        chosen.setdefault(item[2][0], item)
    ordered = sorted(chosen.values(), key=lambda item: item[1])[:limit]
    return [_hit(row, ask, distance_m=d, along_m=at) for d, at, row in ordered]


@dataclass(frozen=True, slots=True)
class IndexInfo:
    ready: bool
    reason: str = ""
    count: int = 0
    built: str = ""
    source: str = ""
    zoom: int = 0
    bounds: tuple[float, float, float, float] | None = None
    size: int = 0
    #: 1 : tiré des tuiles, sans détails ; 2 : tiré de l'extrait OpenStreetMap (ADR 0244)
    schema: int = 0
    #: la date de l'extrait OpenStreetMap (ISO 8601), pour le schéma 2
    extract: str = ""


def utc_now() -> datetime:
    return datetime.now(UTC)


class Places:
    """L'index réglé (``config`` relu à chaque fois : la console le change sans redémarrer), dans ``data`` ; ``now``,
    l'instant où l'on juge des horaires."""

    def __init__(self, data: Path, config: Callable[[], PlacesConfig],
                 now: Callable[[], datetime] = utc_now) -> None:
        self.data = data
        self.config = config
        self.now = now
        self._info: tuple[tuple[object, ...], IndexInfo] | None = None

    def _file(self) -> tuple[Path, tuple[str, int, int]] | None:
        path = self.data / self.config().index
        try:
            st = path.stat()
        except OSError:
            return None
        return path, (str(path), st.st_mtime_ns, st.st_size)

    def info(self) -> IndexInfo:
        """Ce que l'index dit de lui (relu quand le fichier change)."""
        found = self._file()
        if found is None:
            return IndexInfo(False, f"L'index des lieux n'est pas construit ({self.config().index}) : mika carte "
                                    "lieux (deploy/README.md, « La carte de sa position »).")
        path, key = found
        if self._info is not None and self._info[0] == key:
            return self._info[1]
        try:
            conn = _connect(path)
            try:
                meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
            finally:
                conn.close()
            if meta.get("version") not in (SCHEMA_VERSION, DETAILED_VERSION):
                raise ValueError("une autre version")
            w, s, e, n = (float(v) for v in meta.get("bounds", "").split(","))
            got = IndexInfo(True, count=int(meta.get("count", "0")), built=meta.get("built", ""),
                            source=meta.get("source", ""), zoom=int(meta.get("zoom", "0")), bounds=(w, s, e, n),
                            size=key[2], schema=int(meta["version"]), extract=meta.get("extract", ""))
        except (sqlite3.Error, ValueError):
            got = IndexInfo(False, "L'index des lieux est illisible : refais-le (mika carte lieux).")
        self._info = (key, got)
        return got

    def ready(self) -> bool:
        return self.info().ready

    def detailed(self) -> bool:
        """L'index connaît les attributs d'une fiche (schéma 2) : horaires, filtres, cuisine."""
        info = self.info()
        return info.ready and info.schema >= 2

    def _ready_path(self) -> Path:
        found = self._file()
        if found is None or not self.info().ready:
            raise MapsUnavailable(DAMAGED if found is not None else NOT_READY)
        return found[0]

    async def _run(self, fn: Callable[[sqlite3.Connection], Any]) -> Any:
        path = self._ready_path()

        def run() -> Any:
            conn = _connect(path)
            try:
                return fn(conn)
            finally:
                conn.close()

        try:
            return await asyncio.to_thread(run)
        except sqlite3.DatabaseError:
            raise MapsUnavailable(DAMAGED) from None

    def _ask(self, category: str = "", *, open_now: bool = False, features: frozenset[str] = frozenset(),
             cuisine: str = "") -> _Ask | None:
        """La recherche demandée ; ``None`` quand l'index ne peut rien y trouver (des filtres sur un index sans
        détails). Un filtre inconnu lève ``ValueError``."""
        mask = osm_tags.mask_of(frozenset(features))
        key = osm_tags.cuisine_key(cuisine) if cuisine.strip() else ""
        detailed = self.detailed()
        if not detailed and (mask or key or open_now):
            return None
        return _Ask(detailed, self.now(), category, mask, key, bool(open_now))

    async def search(self, text: str, *, near: tuple[float, float] | None = None,
                     bbox: tuple[float, float, float, float] | None = None, category: str = "",
                     limit: int = 20, open_now: bool = False, features: frozenset[str] = frozenset(),
                     cuisine: str = "") -> list[PlaceHit]:
        limit = max(1, min(LIMIT_MAX, int(limit)))
        if category and category not in dict(LABELS):
            return []
        if bbox is not None:
            w, s, e, n = bbox
            if not (w < e and s < n):
                raise ValueError("une zone : ouest < est, sud < nord")
        self._ready_path()
        ask = self._ask(category, open_now=open_now, features=features, cuisine=cuisine)
        if ask is None:
            return []
        words = search_words(text or "")
        if words:
            return await self._run(lambda conn: _text(conn, words, near, bbox, ask, limit, text))
        if bbox is not None:
            if near is None:
                def inside(conn: sqlite3.Connection) -> list[PlaceHit]:
                    rows = _in_box(conn, bbox, ask, limit=ask.widen(limit))
                    return [_hit(r, ask) for r in rows if ask.keeps(r)][:limit]

                return await self._run(inside)

            def framed(conn: sqlite3.Connection) -> list[PlaceHit]:
                rows = _in_box(conn, bbox, ask, limit=ask.widen(3 * limit + 50), closest_to=near)
                ranked = sorted((meters_between(near[0], near[1], r[4], r[5]), r) for r in rows if ask.keeps(r))
                return [_hit(r, ask, distance_m=d) for d, r in ranked[:limit]]

            return await self._run(framed)
        if near is not None:
            return await self._run(lambda conn: _nearest(conn, near[0], near[1], ask, limit))

        def anywhere(conn: sqlite3.Connection) -> list[PlaceHit]:
            rows = _in_box(conn, WORLD, ask, limit=ask.widen(limit))
            return [_hit(r, ask) for r in rows if ask.keeps(r)][:limit]

        return await self._run(anywhere)

    async def around(self, lat: float, lon: float, radius_m: float, category: str = "",
                     limit: int = 20, *, open_now: bool = False, features: frozenset[str] = frozenset(),
                     cuisine: str = "") -> list[PlaceHit]:
        limit = max(1, min(LIMIT_MAX, int(limit)))
        radius_m = max(1.0, min(500_000.0, float(radius_m)))
        self._ready_path()
        ask = self._ask(category, open_now=open_now, features=features, cuisine=cuisine)
        if ask is None:
            return []
        return await self._run(lambda conn: _around(conn, lat, lon, radius_m, ask, limit))

    async def hits(self, ids: Sequence[str], *, near: tuple[float, float] | None = None, category: str = "",
                   open_now: bool = False, features: frozenset[str] = frozenset(),
                   cuisine: str = "") -> list[PlaceHit]:
        """Des lieux de l'index par leurs identifiants (leur objet d'OpenStreetMap, ou leur ligne ``l<n>``), aux
        filtres de ``search`` — ceux qu'ils ne vérifient pas, ou que l'index n'a pas, manquent ; avec leur distance à
        ``near``. Le cache des avis s'en sert pour qu'un tri par note trouve aussi les mieux notés un peu plus loin
        (ADR 0250)."""
        if category and category not in dict(LABELS):
            return []
        self._ready_path()
        ask = self._ask(category, open_now=open_now, features=features, cuisine=cuisine)
        if ask is None:
            return []
        osm = [i for i in dict.fromkeys(ids) if OSM_ID.match(i)] if ask.detailed else []
        rows = [int(m.group(1)) for i in dict.fromkeys(ids) if (m := ROW_ID.match(i))]
        if not osm and not rows:
            return []
        where, filters = ask.where()

        def read(conn: sqlite3.Connection) -> list[PlaceHit]:
            found: dict[int, tuple[Any, ...]] = {}
            for column, values in (("p.osm", osm), ("p.id", rows)):
                for k in range(0, len(values), 500):
                    part = values[k:k + 500]
                    sql = f"SELECT {ask.columns} FROM place p WHERE {column} IN ({', '.join('?' * len(part))}){where}"
                    for row in conn.execute(sql, [*part, *filters]).fetchall():
                        if ask.keeps(row):
                            found.setdefault(row[0], row)
            out = [_hit(r, ask, distance_m=meters_between(near[0], near[1], r[4], r[5]) if near is not None else None)
                   for r in found.values()]
            return sorted(out, key=lambda h: h.distance_m or 0) if near is not None else out

        return await self._run(read)

    async def along(self, line: Sequence[tuple[float, float]], *, corridor_m: int = 10_000, category: str = "",
                    limit: int = 20, kinds: frozenset[str] = frozenset()) -> list[PlaceHit]:
        limit = max(1, min(LIMIT_MAX, int(limit)))
        corridor = max(100.0, min(50_000.0, float(corridor_m)))
        points = [(float(a), float(b)) for a, b in line if math.isfinite(a) and math.isfinite(b)]
        if category and category not in dict(LABELS):
            return []
        if not points:
            return []
        self._ready_path()
        ask = _Ask(self.detailed(), self.now(), category, kinds=tuple(sorted(kinds)))
        return await self._run(lambda conn: _along(conn, points, corridor, ask, limit))

    async def place(self, place_id: str) -> PlaceDetail | None:
        """La fiche d'un lieu, par sa ligne (``l<n>``) ou, dans un index de schéma 2, son objet d'OpenStreetMap
        (``n123``, ``w45``, ``r6``) ; ``None`` s'il n'y est pas. Un index sans détails : sa ligne seule."""
        key = str(place_id or "").strip()
        by_row, by_osm = ROW_ID.match(key), OSM_ID.match(key)
        if by_row is None and by_osm is None:
            return None
        self._ready_path()
        ask = _Ask(self.detailed(), self.now())
        info = self.info()
        columns = ask.columns + (", p.tags" if ask.detailed else "")

        def read(conn: sqlite3.Connection) -> tuple[Any, ...] | None:
            if by_row is not None:
                return conn.execute(f"SELECT {columns} FROM place p WHERE p.id = ?", (int(by_row.group(1)),)).fetchone()
            if not ask.detailed:
                return None
            return conn.execute(f"SELECT {columns} FROM place p WHERE p.osm = ? ORDER BY p.id LIMIT 1",
                                (key,)).fetchone()

        row = await self._run(read)
        if row is None:
            return None
        if not ask.detailed:
            return PlaceDetail(_hit(row, ask))
        return PlaceDetail(_hit(row[:-1], ask), _osm_facts(row[8], row[HOURS_AT], row[-1], ask.at, info.extract))

    def summary(self) -> dict[str, object]:
        info = self.info()
        return {"ready": info.ready, "count": info.count, "built": info.built}

    def describe(self) -> list[tuple[str, str]]:
        info = self.info()
        index = self.config().index
        if not info.ready:
            return [("Index des lieux", f"{index} : {info.reason}")]
        if info.schema >= 2:
            origin = f"tirés de {info.source} (OpenStreetMap" + \
                (f", extrait du {when_fr(info.extract).removeprefix('le ')})" if info.extract else ")")
            facts = [("Index des lieux", f"{index} : {_count_fr(info.count)} lieux, {origin}"),
                     ("Détails", "cuisine, horaires, téléphone, site, terrasse, végétarien, accessibilité… : les "
                                 "filtres et la fiche d'un lieu")]
        else:
            facts = [("Index des lieux", f"{index} : {_count_fr(info.count)} lieux, tirés de {info.source} (zoom "
                                         f"{info.zoom})"),
                     ("Détails", "aucun (tiré des tuiles) : ni horaires ni filtres ; refais-le depuis l'extrait "
                                 "OpenStreetMap (mika carte lieux --depuis cartes/france-latest.osm.pbf)")]
        facts.append(("Construit", when_fr(info.built)))
        if info.bounds is not None:
            w, s, e, n = info.bounds
            facts.append(("Zone (ouest, sud → est, nord)", f"{w:.2f}, {s:.2f} → {e:.2f}, {n:.2f}"))
        facts.append(("Taille", f"{max(1, round(info.size / 1e6))} Mo"))
        return facts


def _osm_facts(osm: str, raw_hours: str, kept: str, at: datetime, extract: str) -> OsmFacts:
    """La partie OpenStreetMap d'une fiche : ses attributs en français, ses horaires lisibles."""
    tags = osm_tags.read_kept(kept)
    found = OSM_ID.match(osm or "")
    url = f"https://www.openstreetmap.org/{OSM_PAGES[found.group(1)]}/{found.group(2)}" if found else ""
    week = hours.week_fr(raw_hours, at) if raw_hours else ""
    wikidata = tags.get("wikidata", "")
    return OsmFacts(id=osm or "", url=url, address=osm_tags.address(tags), phone=osm_tags.phone(tags),
                    website=osm_tags.website(tags), email=osm_tags.email(tags), hours=raw_hours or "",
                    hours_text=week, facts=osm_tags.facts(tags, week),
                    wikidata=wikidata if WIKIDATA.match(wikidata) else "",
                    wikipedia=osm_tags.wikipedia_url(tags.get("wikipedia", "")), extract=extract)


def _connect(path: Path) -> sqlite3.Connection:
    """En lecture seule : la recherche ne change jamais l'index."""
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def _count_fr(n: int) -> str:
    return f"{n:,}".replace(",", " ")


MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
          "novembre", "décembre")


def when_fr(iso: str) -> str:
    try:
        at = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return iso or "inconnu"
    return f"le {at.day} {MONTHS[at.month - 1]} {at.year}"
