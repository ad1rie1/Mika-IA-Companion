# § 10. Carte : chercher un lieu, une adresse, un trajet

Ce qui est branché ; chercher dans l'index des lieux, une adresse, un trajet ; et ce qu'elle a cherché ou montré pour
toi (ADR 0194, 0196, 0244, 0259). Un lieu, des points, une zone, « ici » : `docs/protocole-moi/carte.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/carte` | ce qui est branché, les catégories, les filtres et les thèmes |
| `GET /api/moi/carte/lieux?q=&cat=&near=&bbox=&limit=&open_now=&features=&cuisine=&min_rating=&sort=&here=` | des lieux de l'index |
| `GET /api/moi/carte/adresses?q=&limit=` | une adresse |
| `GET /api/moi/carte/itineraire?points=&mode=&avoid=` | un trajet |
| `GET /api/moi/carte/regards/<seq>` | un de ses regards, ou une de ses cartes |

## `GET /api/moi/carte`

- `{"places": {"ready", "count", "built"}, "addresses": {"ready"}, "routing": {"ready", "provider", "modes",
  "avoid"}, "categories", "tourism": {"ready", "places", "events", "synced"}, "features", "sorts", "themes"}`.
  Toujours 200 : sans carte branchée, tout y est `ready: false`.
- `built` : quand l'index a été construit (ms). `provider` : qui calcule les trajets, en mots (vide sans itinéraires).
  `modes` : `voiture`, `velo`, `pied`. `avoid` : `peages`, `autoroutes`, `ferries`.
- `tourism` : la base des données touristiques ; `synced`, sa dernière lecture (ms, celle d'une case ou d'un
  département, la plus récente ; 0 : jamais lue).
- `categories` (dans l'ordre de l'écran), `features` (`terrasse`, `vegetarien`, `vegan`, `accessible`, `emporter`,
  `livraison`), `sorts` (`distance`, `rating`), `themes` (`concerts`, `spectacles`, `expositions`, `marches`, `fetes`,
  `sport`, `enfants`, `visites`, `conferences`) : chacun `[{"id", "label"}]`.

## `GET /api/moi/carte/lieux`

- Par le nom (`q`, 200 caractères), d'une catégorie (`cat`, une de `categories`), près d'un point (`near` :
  `latitude,longitude`, ou `ici` ; les plus proches d'abord), dans une zone (`bbox`). Au moins un de `q`, `near`,
  `bbox` (400 sinon). `limit` : 1 à 50 (20).
- La commune que `q` nomme (son nom, ou le début du nom d'une ville ; trois au plus) vient en tête, où qu'elle soit :
  hors de `near` et de `bbox`, avant l'ordre de `sort` (ADR 0337). Un filtre de `features`, `cuisine`, `open_now` ou
  `min_rating` l'écarte comme les autres lieux qui n'y répondent pas.
- Ses filtres (ADR 0244, 0259) : `open_now=1` (ouvert à l'instant, d'après ses horaires), `features=terrasse,vegan`
  (tous ceux-là), `cuisine` (40 caractères : « italian » ou « italienne »), `min_rating` (0 à 5, « 4.5 » : écarte les
  lieux sans note), `sort` (`distance`, par défaut ; `rating` : les mieux notés d'abord, ceux sans note à la fin).
- → `{"places": [lieu…], "reviews"?, "here"?}`.
- `reviews` (avec `near` ou `bbox`) : ce que le cache des avis sait de l'endroit, `{"ready", "cells", "loaded",
  "oldest", "note"}` — `oldest` : la lecture la plus ancienne (ms ; 0 : aucune), `note` : ce qu'il faut en dire, en
  mots (la ligne « notes Google lues le … »).
- `here` (avec `near=ici`) : `{"lat", "lon", "label", "at"}`. Chercher autour de toi (`near=ici`, ou `here=1` avec ta
  propre position) précharge les avis de ta case.

## `GET /api/moi/carte/adresses`

- `q` : 3 à 200 caractères ; `limit` : 1 à 10 (5). → `{"places": [lieu…]}`, des lieux `a:<n>` (`kind` : `address`,
  `category` : `adresse`).

## `GET /api/moi/carte/itineraire`

- `points` : de 2 à 20 ; `mode` (`voiture` par défaut) ; `avoid` : `peages,autoroutes`.
- → `{"distance_m", "duration_s", "legs": [{"distance_m", "duration_s", "shape", "steps": [{"text", "distance_m",
  "duration_s", "at"…}]}], "has_toll", "has_highway", "has_ferry", "provider"}`.
- `shape` : le tracé d'un tronçon, en polyline à six décimales ; `steps` : ses consignes, en français. Ce qu'elles
  portent de plus pour guider, et `heading` : `docs/protocole-moi/carte/guider.md`.

## `GET /api/moi/carte/regards/<seq>`

- Ce qu'elle a cherché (`"kind": "look"`) ou montré (`"kind": "map"`) pour toi : la note d'un de ses messages
  (`docs/protocole-chat.md`, § 4). → `{"kind", "title", "what", "places": [lieu…], "route", "trip", "at"}`.
- `what` (un regard) : `lieux`, `trajet` ou `evenements` ; vide pour une carte. Un regard d'événements a `events` :
  `[{"id", "name", "start", "end", "when_text", "place", "lat", "lon"}]`, et `places` vide. La fiche qu'elle a lue
  est un regard de `lieux` d'un seul lieu, ou d'`evenements` d'un seul.
- `route` : le trajet résumé, `{"mode", "distance_m", "duration_s", "shape"}` (un regard y ajoute `avoid`) ; une carte
  qui relie ses lieux sans tracé calculé : `{"mode"}` seul ; sinon `null`. `trip` : le voyage qu'elle montrait, s'il
  est encore là (vide sinon).
- Un lieu d'un regard ou d'une carte n'a jamais `open_state`, `open_text`, ni le crédit de sa photo (un client n'en
  montre pas la vignette) ; son `id` y est entier (`t:<uuid>` compris : sa fiche se rouvre).
- Pour quelqu'un d'autre, oublié, ou ni un regard ni une carte : 404.
