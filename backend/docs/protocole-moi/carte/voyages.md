# § 10. Carte : tes voyages

Tes voyages (ADR 0194, 0195) : leurs jours, leurs arrêts, leur trajet, les lieux sur la route, leur GPX. Le meilleur
ordre des arrêts et les lieux le long d'un trajet se demandent sur un voyage seulement. Un lieu, les bornes par
compte : `docs/protocole-moi/carte.md` ; ce que Mika en fait en conversation : `docs/moteur/plugins/trips.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/voyages` | tes voyages, le plus récemment changé d'abord |
| `POST /api/moi/voyages` | en créer un |
| `GET /api/moi/voyages/<id>` | un voyage, ses jours et ses arrêts |
| `POST /api/moi/voyages/<id>` | le modifier |
| `POST /api/moi/voyages/<id>/supprimer` | le supprimer, ses arrêts avec |
| `POST /api/moi/voyages/<id>/arrets` | un arrêt de plus |
| `POST /api/moi/voyages/<id>/arrets/<arrêt>` | le déplacer, le noter, ou les deux |
| `POST /api/moi/voyages/<id>/arrets/<arrêt>/retirer` | le retirer |
| `GET /api/moi/voyages/<id>/trajet` | ses tronçons, rangés par jour |
| `POST /api/moi/voyages/<id>/ordre` | le meilleur ordre d'un jour, appliqué |
| `GET /api/moi/voyages/<id>/sur-la-route?cat=&day=&corridor=&limit=` | les lieux le long de son trajet |
| `GET /api/moi/voyages/<id>/gpx` | le voyage en GPX |

## Les règles à ne pas casser

- **Un voyage est à toi seule** : celui d'une autre personne n'existe pas (404). Un opérateur peut en supprimer un
  depuis la console (ta fiche, onglet Voyages, ADR 0204) : il quitte ta liste, et le relire répond 404.
- **Chaque écriture est une action du plugin `trips`**, en ton nom (`by` : ton adresse), auditée `moi.<action>`,
  dédoublonnée par la clé d'envoi (§ 1 : une création redite rend le même `id`). Elle rend `{"ok", "message",
  "deduped"}` ; un refus de l'action : 400 avec ses `fields`.
- **Un voyage changé entre la lecture et l'écriture** : 409 (« La situation a changé… »), renvoie.
- Un arrêt que Mika a ajouté porte `"by": "mika"` (rose), un des tiens `"toi"` ; tu le retires comme un autre.
- Les identifiants d'un voyage et d'un arrêt sont des nombres (le `seq` de leur création), en chaînes.

## Lire

- **`GET …/voyages`** → `{"trips": [{"id", "title", "start", "mode", "avoid", "days", "stops", "updated", "mika"}]}` :
  `start` (`AAAA-MM-JJ`, ou vide), `days` et `stops` (combien), `mika` (elle l'a préparé avec toi).
- **`GET …/voyages/<id>`** → `{"id", "title", "start", "mode", "avoid", "updated", "mika", "days": [{"n", "date",
  "stops": [{"id", "name", "kind", "lat", "lon", "note", "by"}]}]}` : du jour 1 au dernier qui a un arrêt (un jour
  vide entre deux compris) ; `date` : celle du jour, si le voyage en a une.
- **`GET …/trajet`** → `{"days": [{"n", "distance_m", "duration_s", "legs": [{"from", "to", "distance_m",
  "duration_s", "shape", "steps"}]}], "distance_m", "duration_s", "has_toll", "has_highway", "has_ferry",
  "provider"}` : les tronçons d'un arrêt au suivant, rangés au jour de leur arrivée (`from`, `to` : les arrêts). Sans
  itinéraires : 503.
- **`GET …/sur-la-route`** → `{"places": [lieu…], "route"}` : les lieux à moins de `corridor` mètres (200 à 50 000 ;
  5 000) du trajet de tout le voyage (`day` 0, par défaut) ou d'un jour (depuis le dernier arrêt de la veille), dans
  l'ordre où on les croise. `cat` : une catégorie ; `limit` : 1 à 50 (20). `route` faux : sans itinéraires, le long des
  arrêts reliés à vol d'oiseau. L'index des lieux pas prêt : 503.
- **`GET …/gpx`** → le voyage en GPX 1.1 (`application/gpx+xml`, en pièce jointe `voyage-<id>.gpx`,
  `Cache-Control: no-store`) : ses arrêts dans l'ordre, et le tracé quand les itinéraires le calculent (sinon, ou en
  panne, ses arrêts seuls).

## Écrire

| Route | Corps | Ce que ça fait |
|---|---|---|
| `POST …/voyages` | `title`, `start?`, `mode?`, `avoid?` | → `{"ok", "message", "deduped", "id"}`. Un titre de 120 caractères, une date `AAAA-MM-JJ` d'une année de 1900 à 2200 (400 sinon) ; 50 voyages au plus (409 au-delà) |
| `POST …/voyages/<id>` | `title?`, `start?`, `mode?`, `avoid?` | ce que le corps nomme, seulement : `start` vide, plus de date ; un titre vide, ou rien de nommé : 400 |
| `POST …/voyages/<id>/supprimer` | — | le supprimer, ses arrêts avec |
| `POST …/voyages/<id>/arrets` | `name`, `lat`, `lon`, `kind?`, `day`, `index?`, `note?` | → `{"ok", "message", "deduped", "id"}` : un arrêt au jour `day` (1 à 30), à la place `index` de ce jour (0 : la première ; −1, par défaut : à la fin) ; `lat`, `lon` : des nombres ; `note` : 500 caractères ; 60 arrêts au plus (409) |
| `POST …/arrets/<arrêt>` | `day` et `index?`, et/ou `note` | le déplacer, le noter (`note` vide : plus de note), ou les deux ; ni l'un ni l'autre : 400. Tout se lit avant le premier geste : un paramètre refusé ne laisse rien à moitié fait |
| `POST …/arrets/<arrêt>/retirer` | — | le retirer |
| `POST …/voyages/<id>/ordre` | `day` | → `{"ok", "message", "deduped", "order"}` : le meilleur ordre de ce jour, appliqué (son premier et son dernier arrêt restent à leur place). Moins de trois arrêts : rien à faire ; plus de 20 : 400 (`fields.day`) ; un arrêt sans ses coordonnées : 409 ; un ordre illisible du serveur d'itinéraires : 502, rien n'est appliqué |
