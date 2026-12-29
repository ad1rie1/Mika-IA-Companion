# § 10. Carte : guider

De quoi guider quelqu'un qui conduit (ADR 0383) : ce qu'un trajet dit de ses manœuvres, ses limitations de vitesse, et
ce qu'on trouve devant soi. L'app Android s'en sert dans la voiture. Un trajet, des points : `docs/protocole-moi/carte.md`.

| Route | Ce qu'elle fait |
|---|---|
| `POST /api/moi/carte/guidage` | signaler ou retirer l'état du guidage en cours |
| `GET /api/moi/carte/itineraire?points=&mode=&avoid=&heading=` | le trajet, et de quoi guider |
| `GET /api/moi/carte/itineraire/limitations?points=&avoid=&heading=&leg=&at=` | ses limitations, une portion à la fois |
| `GET /api/moi/carte/itineraire/devant?points=&mode=&avoid=&heading=&cat=&kinds=&after=&limit=` | ce qu'on trouve devant soi |

## Partager un guidage (0403)

Une écriture authentifiée pour son propre compte. Corps JSON `{"status":"guiding"}`, avec une clé d'envoi
distincte par mise à jour. Le serveur date la réception. Il inscrit au journal `location.guidance` avec l'adresse
du compte, sa personne et le seul état. La réponse est `{"ok":true}`. Tout autre champ de contenu est refusé.

| État | Sens |
|---|---|
| `guiding` | Mesures récentes pendant un guidage réel. Renouvelé au plus une fois par minute, valable trois minutes. |
| `arrived` | Dernière étape atteinte. Pris en compte pendant trois heures au maximum. |
| `off` | Retrait ou interruption. Le guidage cesse de compter dès réception. |

Ce partage est indépendant de la trame `where`. Aucune file de reprise différée. Une perte de réseau laisse
expirer le dernier état reçu. L'expiration concerne son interprétation, le journal reste un historique.

## Les règles à ne pas casser

- **Le client suit la position lui-même.** Il ne l'envoie qu'en tête de `points`, au départ et quand il redemande un
  trajet ; rien de tout cela ne va au journal, et « Lui dire où je suis » (ADR 0119) n'en sait rien.
- **Les trois lectures parlent du même trajet** : `limitations` et `devant` se demandent avec les mêmes `points`, `avoid`
  et `heading` que le trajet suivi. Le serveur le garde un jour : il ne le recalcule pas.
- **Ce qu'on ne sait pas se tait** : un champ absent, une limitation à 0, un détour `null`. Un client n'invente rien à
  la place.
- Chacune compte dans la borne des itinéraires (429) ; un serveur d'itinéraires muet : 503, à redemander plus tard.

## Le trajet

- `heading` : le cap de la voiture au départ, de 0 (le nord) à 359, quand on roule déjà. Le trajet part dans ce sens :
  un recalcul ne commence pas par un demi-tour.
- Une consigne (`steps`) a toujours `text`, `distance_m`, `duration_s` (jusqu'à la suivante) et `at` : où elle se
  fait, un indice dans les points du tracé du tronçon.
- Quand on le sait : `kind`, sa sorte ; `roads`, les routes qu'elle fait prendre ; les panneaux, `toward` (des
  directions), `branch` (« A 41 ») et `exit_number` (« 16 ») ; `roundabout_exit`, la combientième sortie ; `alert`, ce
  qui se dit de loin, et `say`, au moment de la faire.
- `kind` : `start`, `arrive`, `arrive_right`, `arrive_left`, `straight`, `slight_right`, `right`, `sharp_right`,
  `uturn_right`, `uturn_left`, `sharp_left`, `left`, `slight_left`, `ramp`, `ramp_right`, `ramp_left`, `exit_right`,
  `exit_left`, `keep_straight`, `keep_right`, `keep_left`, `merge`, `merge_right`, `merge_left`, `roundabout`,
  `roundabout_exit`, `ferry`, `ferry_exit`.

## `GET /api/moi/carte/itineraire/limitations`

- En voiture seulement. `leg` (0 par défaut) : le tronçon ; `at` (0) : le point de son tracé d'où part la portion, une
  cinquantaine de kilomètres. Un tronçon ou un point que le trajet n'a pas : 400.
- → `{"leg", "from", "until", "limits": [[indice, km/h]…]}` : chacune vaut jusqu'à la suivante ; 0 : inconnue. `limits`
  vide : le serveur ne sait rien de cette portion.
- La portion d'après se demande avec `at` = `until`, en s'en approchant ; `until` au dernier point du tronçon : c'est
  fini.
- Elles viennent d'OpenStreetMap : ni les chantiers, ni la pluie, ni ce que dit un panneau lumineux.

## `GET /api/moi/carte/itineraire/devant`

- `cat` (une des catégories) ou `kinds` (jusqu'à 8 sortes d'OpenStreetMap : `fuel,charging_station`) ; au moins un des
  deux (400 sinon). `after` : à partir de tant de mètres du départ, là où est la voiture. `limit` : 1 à 10 (5).
- → `{"places": [lieu…]}`, dans l'ordre où on les croise, sur les 150 kilomètres qui suivent. Un lieu y a sa forme
  commune (`along_m` : depuis le départ du trajet) et `detour_s` : ce qu'y passer ajoute, en secondes, le temps sur
  place non compris.
- Le détour se mesure au serveur d'itinéraires : une station au bord de l'autoroute, mais de l'autre côté, demande une
  demi-heure. Il se compte entre les deux étapes où l'on croise le lieu : on ne saute jamais une étape du trajet pour y
  passer. Ce qui ajoute plus d'un quart d'heure, ou qu'on ne peut pas rejoindre, n'est pas rendu. `null` : la mesure
  n'a pas répondu, et le lieu peut être du mauvais côté.
