# § 10. Carte : les fiches, les événements, les photos

Ce que les sources disent d'un lieu ou d'un événement, lu par ce serveur (ADR 0244, 0245, 0256, 0259) : l'index
d'OpenStreetMap, la base des données touristiques (DATAtourisme, l'office de tourisme), le cache des avis de Google
Places. Ce qui manque ou est vieux se lit en direct à l'ouverture d'une fiche, si le quota le permet ; sinon on montre
ce qu'on avait, et une `note` le dit en mots. Un lieu, « ici », les bornes par compte : `docs/protocole-moi/carte.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/carte/lieu/<id>` | la fiche d'un lieu |
| `POST /api/moi/carte/lieu/<id>/actualiser` | « Actualiser » : la relire tout de suite |
| `GET /api/moi/carte/evenements?near=&bbox=&radius=&start=&end=&themes=&q=&free=&limit=` | les événements à venir |
| `GET /api/moi/carte/evenement/<id>` | la fiche d'un événement |
| `GET /api/moi/carte/photo/<ref>` | une photo relayée |

## Les règles à ne pas casser : ce qu'un client montre avec (ADR 0256, 0269)

- « Google Maps » et le lien `reviews.url`, avec la note et les avis ; l'auteur de chaque avis (`author`, lien
  `author_url`).
- Le crédit de chaque photo (`credit`, lien `credit_url`) à côté d'elle, avec sa `licence`, dans la bande d'une fiche
  comme dans la visionneuse.
- L'`attribution` de l'office de tourisme (son auteur et sa date) avec ce qu'il en dit, et celle d'une fiche
  d'événement ; « © les contributeurs d'OpenStreetMap » sous ce qui vient d'OpenStreetMap ; la `note` d'une partie
  quand elle n'est pas vide.
- Dans une liste, la vignette d'un lieu ou d'un événement montre `photo_credit` (lié à `photo_credit_url`) et
  `photo_licence` sur sa ligne, lisibles, jamais dans le seul texte alternatif ; sans `photo_credit`, pas de vignette.
- « Google Maps » se lit dès qu'un lieu d'une liste a une note, quelle que soit la couverture, dans un regard de Mika
  aussi.

## `GET /api/moi/carte/lieu/<id>`

- `<id>` : `l<n>`, son objet OpenStreetMap (`n123`, `w45`, `r6`) ou `t:<uuid>`. Une autre forme, ou un lieu qui n'est
  pas là : 404 (rien n'est demandé).
- → `{"place": lieu, "osm", "tourism", "reviews", "events": [événement…]}` ; chaque partie `null` quand sa source ne
  sait rien du lieu. Ouvert ou fermé à l'instant : `place.open_state` et `place.open_text`.
- `osm` : `id`, `url` (sa page sur openstreetmap.org), `address`, `phone`, `website`, `email`, `hours` (le texte
  d'`opening_hours`), `hours_text` (la semaine en clair), `facts` (`[{"label", "value"}]`, seulement ce qui est
  renseigné), `wikidata`, `wikipedia`, `extract` (la date de l'extrait), `attribution` et `licence_url`.
- `tourism` : `id` (`t:<uuid>`), `description` (en paragraphes), `labels`, `prices`, `contacts` (`[{"label",
  "value"}]`), `author` (qui l'a écrite), `updated` (`AAAA-MM-JJ`), `url`, `photos`, `attribution` (« DATAtourisme ·
  Hello Lille, mis à jour le 5 décembre 2023 »), `licence` et `licence_url`.
- `reviews` : `source` (`google`), `source_label` (« Google Maps »), `found` (faux : Google n'a rien de ce lieu, ou on
  n'a pas pu chercher ; `note` dit lequel), `id`, `rating`, `count`, `price` (« €€ »), `price_range` (« 20–40 € »),
  `summary`, `facts` (ce que Google dit et qu'OpenStreetMap ne dit pas), `url`, `cached` (sa lecture, ms), `note`.
- `reviews.reviews` (cinq au plus) : `rating`, `text` (en paragraphes), `author`, `author_url`, `at` (ms), `relative`
  (« il y a un mois »), `language` ; `reviews.photos` : des photos.
- `events` : les événements à venir qui s'y tiennent ou tout près.

## `POST /api/moi/carte/lieu/<id>/actualiser`

- Sa fiche relue tout de suite chez Google (avis et photos) et chez DATAtourisme, quel que soit son âge ; une source
  relue il y a moins de dix minutes ne repart pas (ADR 0269). → `{"ok", "message", …la fiche}`.
- `message`, à montrer tel quel : « Fiche relue. », « Relue il y a 4 min : elle est à jour (…) », « Rien à relire pour
  ce lieu : … ».
- Ce qui n'a pas pu se relire (un quota, celui du jour de tout le serveur compris ; la clé ; le réseau ; une fiche
  illisible, gardée telle qu'on l'avait), ou rien de réglé : 503, en mots. Ce qui l'a pu est gardé : relis la fiche.
- Borné par compte, les refus compris (429).

## `GET /api/moi/carte/evenements`

- Près d'un point (`near` : `latitude,longitude` ou `ici`, à moins de `radius` mètres : 500 à 100 000, 20 000) ou dans
  une zone (`bbox`) ; au moins un de `near`, `bbox`, `q` (400 sinon).
- Du `start` au `end` (`AAAA-MM-JJ`, à l'heure de Paris ; par défaut, d'aujourd'hui à trente jours). Un an au plus,
  compté depuis `start` ou aujourd'hui : au-delà, ou un `end` déjà passé, 400 avec `fields.end`.
- `themes` (`concerts,fetes`), `q` (dans son nom ou son résumé), `free=1` (gratuits seulement), `limit` : 1 à 50 (30).
  Les plus tôt d'abord, puis les plus proches.
- → `{"events": [événement…], "coverage", "here"?}`. `coverage` : ce que la base sait de l'endroit, au même rayon,
  `{"ready", "cells", "loaded", "oldest", "note"}` ; une zone lue en partie, trop grande, ou un quota atteint se
  disent dans `note`.

## `GET /api/moi/carte/evenement/<id>`

- `<id>` : `e:<uuid>` ; inconnu : 404.
- → `{"event": événement, "description", "dates": [{"start", "end", "text", "days"}], "more_dates", "prices",
  "contacts": [{"label", "value"}], "address", "town", "venue", "venue_place", "author", "updated", "url",
  "photos": [photo…], "merged", "attribution", "licence", "licence_url"}`.
- `dates` : toutes ses dates à venir, la prochaine d'abord (bornées, `more_dates` en plus) ; `start` : sa prochaine
  séance, `end` : la fin de l'occurrence (pour une période, son dernier jour).
- `venue` : le lieu nommé où il se tient, s'il est rapproché (`venue_place` : son identifiant, pour `…/lieu/<id>`) ;
  `merged` : combien de fiches de DATAtourisme il réunit.

## `GET /api/moi/carte/photo/<ref>`

- `<ref>` : `p:<32 chiffres hexadécimaux>`. → ses octets, `Content-Type` `image/jpeg`, `image/png`, `image/webp` ou
  `image/gif`, avec `Cache-Control: private, max-age=86400`, `X-Content-Type-Options: nosniff` et
  `Content-Security-Policy: default-src 'none'; sandbox`.
- Une référence qu'aucune source ne connaît, dont les droits ont pris fin, ou d'une autre forme : 404, et rien ne
  part. Sa source muette, ou le cache de la carte qui ne s'écrit pas : 503, en mots. Ce qu'elle rend n'est pas une
  de ces images : 502.
- La première fois, une photo de Google coûte un appel compté : un client ne charge que celles qu'il montre.

## Un événement, une photo

- **Un événement** (une liste, une fiche de lieu, un regard) a tous ses champs, toujours : `id` (`e:<uuid>`), `name`,
  `start` et `end`, `when_text`, `place`, `lat`, `lon`, `distance_m` (depuis `near`, sinon `null`), `themes`, `free`
  (`true`, `false`, `null` : on ne sait pas), `price` (ses tarifs en clair, ou vide), `photo` (`p:<hash>`, ou vide),
  et `photo_source`, `photo_credit`, `photo_credit_url`, `photo_licence` (vides sans photo).
- `start`, `end` : sa prochaine séance dans la période, en ISO 8601 (une date, ou une date et une heure à l'heure de
  Paris, « 2026-11-21T10:00+01:00 ») ; `end` finit la séance, jamais une période (que dit `dates[].end`).
- `when_text` : « ven. 20 nov. · 19:00–20:30 », « du mar. au dim. · 13:00–19:00 » ; `place` : où, en mots (le lieu
  nommé, ou l'adresse, et la commune).
- **Une photo** : `ref`, `path` (le chemin de `…/photo/<ref>` sur ce serveur, jamais une adresse du dehors), `source`
  (`datatourisme`, `google`), `credit` et `credit_url`, `licence`, `caption`, `width`, `height`.
