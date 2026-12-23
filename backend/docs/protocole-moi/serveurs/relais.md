# § 17. Serveurs : les relais

« Mika relaie » (ADR 0392), un programme posé sur un autre réseau, y ouvre une route pour tes machines, y pinge et y
scanne. Le code fait foi dans `app/domains/bastion/api/relays.py` ; le programme et son protocole :
`docs/moteur/relais.md`. Le reste des serveurs : `docs/protocole-moi/serveurs.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/serveurs/relais` | tes relais, branchés ou non |
| `GET /api/moi/serveurs/relais/<n>` | un relais et ses dernières mesures |
| `POST /api/moi/serveurs/relais/creer` | en déclarer un ; rend sa clé, cette fois seulement |
| `POST …/relais/<n>/modifier`, `…/niveau`, `…/supprimer` | ce qui le décrit, le niveau de Mika, le retirer |
| `POST …/relais/<n>/cle` | une autre clé, rendue cette fois seulement |
| `POST …/relais/<n>/ping`, `…/scan` | lancer une mesure |
| `GET …/relais/<n>/mesures`, `…/mesures/<m>` | ses mesures ; une mesure et ce qui a répondu |

## Les règles à ne pas casser

- **À toi seul.** Un relais ne se partage pas : celui d'un autre est introuvable (404), même pour un opérateur.
- **Sa clé** (`relay_key`, `mkr_…`) n'est rendue qu'à la création et au changement, jamais en http hors du réseau local
  (403 `insecure_transport`). Une création redite avec la même clé d'envoi rend le même relais, `relay_key` vide.
- **Le mettre sur une machine** : `relais:<n>` dans ses `routes` (`machines/creer`, `machines/<n>/modifier`), à son
  propriétaire. Les routes valent dans leur ordre ; un relais débranché cède la place à la suivante. Un écran qui
  enregistre des routes renvoie celles qu'il ne montre pas.
- **Une mesure part tout de suite** et se relit : `ended` vaut 0 tant qu'elle court. Le direct (le sujet `serveurs`,
  sans clé) dit quand relire.
- **Ce qui a répondu vient d'un autre réseau** (`name`, `banner`) : du texte à montrer, jamais du HTML.

## Lire

- **`GET relais`** → `items` (`id`, `key` — sa clé pour le code —, `name`, `purpose`, `level` et `level_label`,
  `connected`, `since` — depuis quand —, `seen` — son dernier branchement, 0 : jamais —, ce que le programme a dit de lui
  ce jour-là : `hostname`, `system`, `version`, `networks`, `address` ; `machines` — celles qui passent par lui —,
  `created`, `updated`), `levels`, `secure` (faux : en http hors du réseau local, en déclarer un sera refusé).
- **`GET relais/<n>`** : la même forme, plus `measures` (les 20 dernières, sans leurs hôtes).
- **`…/mesures`** (`offset`, `limit` ≤ 100) → `items`, `more`. Une mesure : `id`, `relay`, `kind` (`ping`, `scan`) et
  `kind_label`, `who`, `for` (pour qui Mika l'a faite), `granted_by`, `grant`, `targets`, `ports` (en texte), `started`,
  `ended`, `open`, `tried` (les adresses essayées), `answered`, `stopped` et `stopped_label` (pourquoi elle n'est pas
  allée au bout : `relais_absent`, `relais_occupe`, `delai`, `coupee`, `panne` ; vide : elle a fini).
- **`…/mesures/<m>`** ajoute `hosts` : `address`, `host` (ce qui était demandé), `name`, `mac`, `ms`, `sent`,
  `received`, `method`, `why`, `ports` (`port`, `service`, `banner`).

## Écrire

- **`relais/creer`** : `name` ; `key`, `purpose`, `level` (`accord` par défaut) → `relay`, `relay_key`. On lance alors
  `mika-relaie <adresse de Mika> <clé>` sur l'autre machine.
- **`…/modifier`** : `name`, `key`, `purpose`. **`…/niveau`** : `level`. **`…/cle`** → `relay_key` ; le programme qui se
  servait de l'ancienne s'arrête. **`…/supprimer`** : ses mesures partent, ses machines perdent sa route (sans autre,
  la route serveur leur revient).
- **`…/ping`** : `hosts` (64 au plus, des adresses ou des noms), `count` (3 ; 10 au plus). **`…/scan`** : `targets` (des
  adresses, des noms, des réseaux privés ; vide : les réseaux du relais ; 1024 adresses au plus), `ports`
  (`22,80,8000-8100` ; vide : les services courants ; 1024 au plus) → `measure`. Un relais débranché : 409.
