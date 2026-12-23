# La carte : les tuiles, les lieux, les données touristiques, les avis

Le fond de carte de tous les écrans, l'index des lieux, les adresses, les itinéraires, les événements et les avis,
servis par ce serveur. Ce qu'elle en fait en conversation : `docs/moteur/plugins/trips.md` ; où est la personne :
`docs/moteur/plugins/location.md`.

| | |
|---|---|
| Adaptateur | `adapters/maps/` (`desk.py` : `MapsDesk` ; `tiles.py` : `MapTiles` ; un module par source) |
| Port | `ports/maps.py` (le port `maps` : `PlaceDetail`, `FEATURES`, `MapsNotFound`) |
| Domaine | `app/domains/maps/` (réglages, câblage, API, console, `warm_points.py`, `mika carte`) |
| Protocole | `docs/protocole-moi.md` (§ 10) |
| Exploitation | `deploy/README.md` (extraire la carte, l'index des lieux, les départements) |
| Décisions | 0193, 0194, 0195, 0196, 0229, 0244, 0245, 0250, 0256, 0259, 0269, 0337, 0383 |

## Les règles à ne pas casser

- **Tout passe par ce serveur** (ADR 0229) : le navigateur ne joint aucune adresse du dehors, et rien de la personne
  ne sort (un agent à lui, aucun cookie gardé). Vers l'IGN, seul le texte cherché part ; vers DATAtourisme et
  Google, une case de la grille, jamais la position.
- **Une liste ne lit que les caches.** Seule la fiche d'un lieu, ses événements, « Actualiser » et le préchargement
  font appeler un service, et toujours par le limiteur.
- **Le limiteur partagé compte tout service payé** (`adapters/maps/quota.py`) : des bornes par période, une réserve
  que le fond laisse au direct, un recul sur un 429, ses compteurs dans `cartes/quotas.db`.
- **Chez Google, le masque `X-Goog-FieldMask` décide du prix** : une recherche à proximité ne demande jamais un champ
  « Atmosphere ».
- **Le cache de Google est un choix de l'opérateur** (ADR 0256) : la mention « Google Maps », le lien du lieu,
  l'auteur et le lien de chaque avis et de chaque photo restent toujours avec.
- **Un lieu de Google sans pendant dans l'index ne se montre nulle part** ; ce que dit sa fiche complète
  OpenStreetMap, jamais à sa place (`ReviewFacts.facts`).
- **L'adaptateur n'importe aucun plugin** : les positions du réchauffage lui viennent de
  `app/domains/maps/warm_points.py`, qui les lit dans la tranche de `location`.
- Les réglages (`PlacesConfig`, `RoutingConfig`, `TourismConfig`, `ReviewsConfig`, `WarmConfig`) se relisent à
  chaque usage ; une clé scellée dans la console prime sur sa variable d'environnement.

## Les tuiles (ADR 0193, 0229)

- Une archive PMTiles de `cartes/` (`mika carte extraire`, ses polices et icônes par `mika carte polices`), ou un
  serveur relayé, lu en flux et borné. Un fichier remplacé se rouvre.
- Les adresses des tuiles portent la version de la source (`MapInfo.version`) : le navigateur ne ressert rien d'une
  autre carte.

## Les lieux, les adresses, les itinéraires (ADR 0194, 0244)

- Un index local, `cartes/lieux.db`, tiré par `mika carte lieux` de l'extrait OpenStreetMap
  (`adapters/maps/osm.py`, l'extra `cartes`), ou des tuiles du zoom le plus fin, sans détails.
- La recherche se filtre (ouvert maintenant : `adapters/maps/hours.py` ; `FEATURES` ; la cuisine) ; `place(id)` rend
  la fiche, une partie par source (`PlaceDetail`).
- **Une commune que le texte nomme vient en tête, partout** (ADR 0337, `places.towns_first`) : l'index la cherche hors
  du rayon et de la zone, et le desk la garde en tête quand il mêle les lieux touristiques et range par distance ou
  par note. Son nom même, ou le début du nom d'une ville ; jamais un hameau, un lieu-dit ni un quartier.
- Les adresses de la Géoplateforme de l'IGN ; les itinéraires d'un Valhalla, public ou le tien, et le GPX d'un
  voyage. Par défaut, ni adresses ni itinéraires.

## Guider (ADR 0383)

- `routing.py` traduit les manœuvres de Valhalla dans les mots du port (`ports.maps.MANEUVERS`) : un client ne connaît
  pas Valhalla. Le guidage lui-même est dans l'app Android ; ici, rien ne suit personne.
- **Les limitations se lisent le long du tracé qu'on a rendu**, jamais par un trajet recalculé : si le serveur suit un
  autre tracé que celui qu'on lui envoie, ses indices ne valent rien, et on n'en rend aucune.
- **« Devant soi » (`ahead.py`) mesure le détour de chaque lieu** par une matrice, entre les deux étapes où on le croise,
  jamais par-dessus l'une d'elles. Elle part par paquets : le serveur public refuse plus de cent paires. Le suivant ne
  part que si les précédents ne suffisent pas.

## Les données touristiques et les événements (ADR 0245, 0259, 0269)

- Un **cache par cases** de DATAtourisme, `cartes/tourisme.db` (`adapters/maps/tourism.py`, le client
  `datatourisme.py`, la lecture d'une case `tourism_cells.py`, la grille `cells.py`).
- Une case jamais vue qu'on ouvre se lit en direct si le quota le permet ; sinon `tourism_coverage` dit pourquoi.
- En option, des départements entiers, chaque nuit et par `mika carte tourisme` (`tourism_sync.py`, sous un verrou).
- Ce qui est neuf se rapproche de l'index des lieux (`tourism.same_place` ; une règle changée rejuge tout). Le lieu
  d'un événement n'est qu'un lieu qui accueille du public. Un lieu sans pendant devient `t:<uuid>`, jamais en double.

## Les avis (ADR 0250, 0256)

- Un cache de l'API Places (New), `cartes/avis.db` (`adapters/maps/reviews.py`, le client `google_places.py`), lu
  case par case et par sorte (`reviews_cells.py`).
- `place_refresh` relit tout d'un lieu, borné pour tout le serveur ; `preload` précharge une case et ses voisines en
  fond, quand le téléphone donne sa position (`KernelPort.locate`) ou qu'une personne cherche autour d'elle.
- Comptés au mois de Google (`Limiter(month_zone=…)`), dès qu'un appel part.

## Le reste

- **Le réchauffage du soir** (`adapters/maps/warm.py`) passe autour des dernières positions et des points fixes ;
  chaque source (`WarmSource`) planifie sur son budget de fond.
- **Les photos** passent par le relais (`adapters/maps/photos.py`) : une référence `p:<hash>` que seule une source
  connaît, un hôte public jugé à chaque saut (`guarded_transport`), les octets vérifiés, jamais servie après la fin de
  ses droits.
- **`cartes/` n'est jamais archivé**, sauf `cartes/quotas.db` : une restauration ne le pose que là où il n'y en a pas.
- L'API (`app/domains/maps/api.py`) borne par compte ce qui peut faire appeler un service compté ; « ici » est la
  dernière position de son téléphone, la sienne seule.
