# § 10. Carte, lieux, itinéraires et voyages

Ce que montrent l'écran Carte et toutes les cartes des clients : le fond de carte, les lieux, les adresses, les
itinéraires, les fiches, les événements, les photos, et tes voyages (ADR 0193, 0194, 0195, 0196, 0229, 0259). Le code
fait foi dans `app/domains/maps/api.py` ; ce que le moteur fait derrière (les sources, leurs caches, leurs quotas) :
`docs/moteur/carte.md`, et pour les voyages `docs/moteur/plugins/trips.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/carte` | ce qui est branché, les catégories, les filtres et les thèmes |
| `GET /api/moi/carte/lieux` | des lieux de l'index, filtrés et rangés |
| `GET /api/moi/carte/adresses` | une adresse |
| `GET /api/moi/carte/itineraire` | un trajet entre des points |
| `POST /api/moi/carte/guidage` | état du guidage partagé volontairement, décrit dans `docs/protocole-moi/carte/guider.md` |
| `GET /api/moi/carte/itineraire/limitations` | ses limitations de vitesse, par portions |
| `GET /api/moi/carte/itineraire/devant` | ce qu'on trouve devant soi, avec le détour |
| `GET /api/moi/carte/regards/<seq>` | ce qu'elle a cherché ou montré pour toi |
| `GET /api/moi/carte/lieu/<id>` | la fiche d'un lieu |
| `POST /api/moi/carte/lieu/<id>/actualiser` | sa fiche relue tout de suite chez ses sources |
| `GET /api/moi/carte/evenements` | les événements à venir autour d'un point, dans une zone |
| `GET /api/moi/carte/evenement/<id>` | la fiche d'un événement |
| `GET /api/moi/carte/photo/<ref>` | une photo relayée |
| `GET /api/moi/carte/fond` | ce que le client sait du fond de carte |
| `GET /api/moi/carte/fond/tiles/{z}/{x}/{y}` | une tuile |
| `GET /api/moi/carte/fond/fonts/{pile}/{plage}.pbf` | une plage de glyphes |
| `GET /api/moi/carte/fond/sprites/v4/{planche}.json` (et `.png`) | les icônes |
| `GET /api/moi/voyages` | tes voyages |
| `POST /api/moi/voyages` | en créer un |
| `GET /api/moi/voyages/<id>` | un voyage, ses jours et ses arrêts |
| `POST /api/moi/voyages/<id>` | le modifier |
| `POST /api/moi/voyages/<id>/supprimer` | le supprimer |
| `POST /api/moi/voyages/<id>/arrets` | un arrêt de plus |
| `POST /api/moi/voyages/<id>/arrets/<arrêt>` | le déplacer, le noter |
| `POST /api/moi/voyages/<id>/arrets/<arrêt>/retirer` | le retirer |
| `GET /api/moi/voyages/<id>/trajet` | ses tronçons, jour par jour |
| `POST /api/moi/voyages/<id>/ordre` | le meilleur ordre d'un jour, appliqué |
| `GET /api/moi/voyages/<id>/sur-la-route` | les lieux le long de son trajet |
| `GET /api/moi/voyages/<id>/gpx` | le voyage en GPX |

| Sous-fiche | Ce qu'on y trouve |
|---|---|
| `docs/protocole-moi/carte/lieux.md` | ce qui est branché ; chercher un lieu, une adresse, un trajet ; ses regards |
| `docs/protocole-moi/carte/guider.md` | un trajet pour guider : ses manœuvres, ses limitations, ce qu'on trouve devant soi |
| `docs/protocole-moi/carte/fiches.md` | la fiche d'un lieu et « Actualiser », les événements, les photos, ce qu'un client doit citer |
| `docs/protocole-moi/carte/fond.md` | le fond de carte : ce qu'il est, ses tuiles, ses polices, ses icônes |
| `docs/protocole-moi/carte/voyages.md` | tes voyages, leurs arrêts, leur trajet, les lieux sur la route, leur GPX |

## Les règles à ne pas casser

- **Le navigateur ne parle qu'à ce serveur** (ADR 0229). Une liste de lieux ne lit que l'index local
  (`cartes/lieux.db`) et les caches ; une adresse n'envoie que le texte cherché (à la Géoplateforme de l'IGN) ; un
  itinéraire, que ses points (au serveur Valhalla réglé) ; jamais ta position.
- **Ce qui n'est pas branché répond 503, en mots.** Une personne lit que ce n'est pas prêt (« La recherche de lieux
  n'est pas encore prête sur ce serveur. », de même pour les adresses et les itinéraires) ; une opératrice, ce qui
  manque et où le régler (« Les itinéraires ne sont pas réglés : Réglages › Carte et téléphone › Itinéraires. »).
- Un index des lieux abîmé se dit sans consigne d'exploitation (« L'index des lieux est illisible. ») ; un service qui
  ne répond pas, ou aucun chemin entre deux points : 503 aussi, son message dit lequel.
- **Un paramètre hors de ses bornes est refusé** (400, `fields`), jamais ramené dedans ; un nombre qui n'est pas
  entier (`2.9`, `Infinity`) aussi.
- **Ce qui peut faire appeler un service du dehors est borné par compte** (429, en mots) :
  - les demandes au serveur d'itinéraires (un trajet, ses limitations, ce qu'on trouve devant soi, un ordre, les lieux le long d'un trajet calculé, les tronçons
    d'un voyage, un GPX tracé) : une borne, que les GPX qu'un opérateur tire de la console usent aussi (ADR 0204) ;
  - les adresses cherchées : une borne à part, plus large ;
  - les fiches et les recherches d'événements (ensemble), les photos, les « Actualiser » : chacune la sienne
    (ADR 0259). Une liste de lieux, qui ne lit que les caches, ne compte pas.

## Les formes communes

- **Des points** : `latitude,longitude`, séparés par `;`. **Une zone** (`bbox`) : `ouest,sud,est,nord`, avec
  ouest < est et sud < nord.
- **Un lieu** (une liste, une adresse, le long d'un trajet, un regard, la ligne d'une fiche) a toujours `id`, `name`,
  `kind` (la sorte OpenStreetMap, `camp_site` ; `address`), `kind_fr` (« Camping »), `category` (`manger`,
  `dormir`… ; `adresse`), `lat`, `lon`, `town`, `distance_m` (depuis `near`, ou jusqu'au trajet) et `along_m` (le long
  d'un trajet : où on le croise depuis le départ ; sinon `null`).
- Son `id` : `l<n>` (l'index, qui change à chaque reconstruction : un arrêt garde son nom et ses coordonnées), `a:<n>`
  (une adresse de cette réponse), `t:<uuid>` (un lieu des données touristiques sans pendant dans l'index).
- **Seulement quand on les sait** (absents sinon, ADR 0244) : `osm` (son objet OpenStreetMap, `n123`, `w45`, `r6`,
  stable d'une reconstruction à l'autre), `open_state` (`open`, `closed`, `unknown` : des horaires qu'on ne comprend
  pas) et `open_text` (« Ouvert · ferme à 22:30 », à l'instant de la réponse), `cuisine`, `tags` (ceux qu'il vérifie
  parmi `features`).
- Quand le cache des avis les sait (Google Places, ADR 0256) : `rating` (sur 5), `reviews` (leur nombre), `price`
  (« €€ ») et `photo` (`p:<hash>`) ; avec `photo`, ce qu'il faut en citer (ADR 0269) : `photo_source` (`google`,
  `datatourisme`), `photo_credit`, `photo_credit_url` et `photo_licence` (une photo de l'office de tourisme).

## « Ici » et le préchargement (ADR 0119, 0250, 0256)

- `near=ici` : ta dernière position, celle que ton téléphone a donnée (l'application ouverte, si tu l'as permis), la
  tienne seule, jamais celle d'une autre personne. Aucune (jamais donnée, effacée, oubliée) : 409, `fields.near`.
- Quand ton téléphone donne sa position, et quand tu cherches autour de toi (`near=ici`, ou `here=1` avec ta propre
  position), les avis de ta case et des cases voisines se lisent en fond : seules les cases partent vers Google, la
  réponse n'attend pas. Borné par compte ; au-delà, rien, sans le dire.
- Un point de la carte qu'on regarde n'est pas toi : il ne précharge rien.
