# 15. Les apps de la Forge (ADR 0322)

Les apps que Mika a écrites et qui ont des écrans pour les personnes : celles que tu peux ouvrir, l'écran d'une app
rendu pour toi, un geste depuis cet écran, les images qu'il nomme. Ce qu'une app peut montrer (le kit) est décrit
dans `docs/moteur/plugins/forge/interface.md` ; ici, ce que les routes rendent. Le code : `app/domains/forge/api.py`,
sur `app/domains/forge/reach.py`.

## Qui voit quoi

- Une app s'ouvre à qui les lignes d'accès de son projet l'ouvrent, par le canal de son client (le chat web, l'app du
  téléphone), sous deux noms : `<app>_ecrans` (l'ouvrir) et `<app>_gestes` (s'en servir). Une app sans projet n'est
  qu'à ses propriétaires. Une app qui a des secrets ne s'ouvre que promue.
- Une app qui ne t'est pas ouverte n'existe pas : 404, la même réponse qu'une app inconnue.
- Un geste qui demanderait l'accord du propriétaire n'est offert qu'au propriétaire : pour les autres, l'écran vient
  sans ses gestes (`can.act` faux) et `POST` répond 403.
- L'app sait qui regarde ou agit (`api.user` : la clé de ta personne — celle de ton compte, `user_N`, tant que rien ne
  l'a reliée — et ton nom), rien d'autre. `data` et les paramètres viennent de toi : l'app vérifie ce qu'ils nomment.

## `GET /api/moi/apps`

```json
{"items": [{"name": "courses", "title": "Courses", "description": "…", "icon": "cart", "color": "green",
            "nav": "tabs", "first": "liste", "screens": [{"key": "liste", "label": "Liste", "icon": "list-check"},
            {"key": "recette", "label": "Recette", "parent": "liste"}], "mine": true, "owner": "",
            "project": {"id": 12, "title": "Maison"}, "can": {"act": true}, "state": "ok", "why": "", "version": 4}]}
```

- Les tiennes d'abord (`mine`), puis celles qu'on t'ouvre, par titre ; `owner` : le prénom de qui elle est, quand ce
  n'est pas toi (vide sinon, ou si on ne le dit pas).
- `screens` : ses écrans ; ceux qui ont un `parent` sont des écrans de détail, hors de la navigation. `group` : sa
  famille dans le menu de l'app. `nav` : sa navigation sur un téléphone (`tabs`, `bar`, `menu`). `first` : l'écran
  qui s'ouvre.
- `project` : son projet, seulement si tu le vois (une app ouverte n'ouvre pas son projet) ; `null` sinon.
- `state` : `ok`, `disabled` (éteinte), `held` (mise de côté), `broken` (en panne) ; `why` le dit en mots (le détail
  de la panne, à une opératrice seulement).

## `GET /api/moi/apps/<app>/<écran>?<paramètres>`

```json
{"app": "courses", "screen": "liste", "page": {"ui": 1, "subtitle": "12 à prendre", "actions": […], "blocks": […]},
 "params": [{"key": "rayon", "label": "Rayon", "kind": "select", "choices": [["Frais", "Frais"]], "default": "",
             "value": "Frais"}],
 "actions": {"ajouter": {"key": "ajouter", "label": "Ajouter", "icon": "plus", "submit": "Ajouter",
                         "fields": [{"key": "nom", "type": "text", "label": "Article", "required": true}]}},
 "notes": [], "can": {"act": true}}
```

- `page` : l'écran décodé et normalisé par le kit (seuls les champs qu'il déclare), sans ses gestes si `can.act` est
  faux. Ses images sont des adresses de ce serveur (plus bas).
- `params` : les paramètres que l'écran déclare (des filtres : `search`, `select`, `int`, `bool`), avec leur valeur
  vérifiée ; `notes` : ce qui a été corrigé (une valeur inconnue retombe sur le défaut). 20 paramètres au plus, 200
  caractères chacun (400 au-delà), `page` et `page_<nom>` compris.
- `actions` : les actions de cet écran, leurs champs tels que le client les montre (`type` : `text`, `textarea`,
  `int`, `number`, `bool`, `select`, `email`, `url`, `lines`, `date` ; et `unit`, `group`, `placeholder`, `wide`,
  `confirm`, `danger`). Vide pour qui ne peut que lire.
- Un écran qui ne se rend pas (lent, trop gros, invalide, une erreur de l'app) : 502 ; son détail à une opératrice
  seulement. Il est dans le journal de l'app, que son projet lit. Une app arrêtée : 409. Un écran inconnu : 404.
- 240 lectures par minute et par compte (429 au-delà) ; un écran se garde deux secondes, pour toi seule.

## `POST /api/moi/apps/<app>/<écran>/<action>`

```json
{"values": {"nom": "Lait"}, "params": {"rayon": "Frais"}, "confirmer": true}
```

- `values` : les champs de l'action (les autres sont ignorés) ; `params` : ceux de l'écran ouvert, pour le relire ;
  `confirmer` : vrai si l'action demande une confirmation. Une case à cocher envoie ses `args`, et `on` (son nouvel
  état) si l'action déclare un champ `on`.
- Le geste passe par l'action de la console (`forge.agir`), en ton nom : audité `moi.forge.agir`, dédoublonné par la
  clé d'envoi (`Idempotency-Key`, `deduped`). Un champ refusé : 400 et `fields` ; une confirmation manquante : 400 et
  `fields.confirmer`.
- Réponse : `{"ok": true, "message", "tone", "deduped", "go", "screen"}`. `go` : l'écran où l'app t'envoie
  (`{"screen", "params"}`) ; sinon `screen` : l'écran relu, comme `GET` le rend (`null` s'il ne se relit pas). Un geste
  qui a échoué chez l'app : `tone` `danger`, son détail à une opératrice seulement.
- 60 gestes par minute et par compte (429 au-delà). Lecture seule : 403. Une app arrêtée : 409.

## Les images : `GET /api/moi/apps/<app>/image?u=<adresse>&s=<signature>`

- Le client ne joint jamais un tiers : chaque image qu'un écran nomme y est remplacée par cette adresse, signée pour
  ton compte, cette app et cette adresse (le temps que le serveur tourne). Une adresse qu'aucun écran ne t'a donnée :
  404.
- Le serveur va chercher l'image comme les requêtes de l'app (Internet seulement, vérifié à chaque saut), 2 Mo au
  plus, et n'en sert que si ses premiers octets disent PNG, JPEG, WebP ou GIF (jamais un SVG) : avec cette sorte,
  `nosniff`, gardée un jour (`Cache-Control: private`). 300 par minute et par compte.

## Le direct

Le sujet `apps` (§ 2 bis) : une app a écrit dans sa base (un geste, un service qui a tourné ; jamais un écran), à qui
l'ouvre — l'écran de cette app se relit ; sans clé, la liste a changé (une version, une app allumée ou éteinte, ses
accès ou ceux de son projet), à toutes.
