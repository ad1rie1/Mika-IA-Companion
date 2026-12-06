# § 11. Projets : l'activité d'un projet

Son fil, ses comptes par jour et ses totaux, ses exécutions pas à pas, son carnet, le diagramme de ses objectifs, tous
relus du journal (ADR 0290, 0292, 0293). Ce que tu as d'un projet, les refus, qui a écrit :
`docs/protocole-moi/projets.md` ; ce que le moteur en fait : `docs/moteur/facultes/projects.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/projets/<id>/activite[?kind=&objective=&ticket=&before=&size=]` | son fil, du plus récent au plus ancien |
| `GET /api/moi/projets/<id>/activite/jours` | les trente derniers jours, sorte par sorte |
| `GET /api/moi/projets/<id>/activite/totaux[?objective=&ticket=]` | les totaux, sur toute son histoire |
| `GET /api/moi/projets/<id>/executions[?before=&size=]` | ses exécutions |
| `GET /api/moi/projets/<id>/execution?id=` | une exécution, pas à pas |
| `GET /api/moi/projets/<id>/carnet[?objective=&before=&size=]` | ses notes |
| `GET /api/moi/projets/<id>/diagramme` | de quoi dessiner ses objectifs dans le temps |

## Les règles à ne pas casser

- **Ces lectures demandent son détail, au niveau de ce que le projet écrit** (`rights.work` ; 403 sinon).
- **Chaque texte se compare en plus au niveau où il a été écrit** (ADR 0292) : le compte rendu, la demande ou la note
  d'un objectif né d'un ticket plus confidentiel ne se sert pas à qui n'entend pas ce niveau, même quand ce ticket
  n'est plus là pour le dire. La ligne porte alors `veiled: true` et, à la place du texte, « Un texte d'un niveau que
  tu n'entends pas ici. ».
- **Une page se suit par un curseur** : `next`, à renvoyer dans `before` (0 : il n'y a plus rien).
- **De vraies dates seulement** : 0 veut dire « pas encore arrivé » ; le moteur n'estime aucune durée.

## `GET …/activite`

- → `{"kinds": [{"code", "label"}], "size", "next", "items"}`. `kind` : `run` (une exécution), `commit` (le commit
  qu'elle a laissé), `pull` (ce qui arrive à une pull request : l'hôte relu, ses vérifications, une fusion, ce qui
  est parti), `ticket`, `gesture` (**ce qu'une personne a fait**, quel que soit l'objet).
- `objective` : ce qui le concerne ; `ticket` (son numéro) : ce qui arrive à ce ticket, et aux objectifs nés de lui
  (leurs exécutions, leurs commits, leur pull request).

```json
{"seq": 4120, "at": 1790790000000, "kind": "run", "kind_label": "exécution", "what": "report",
 "title": "Le journal des refus est écrit et testé.", "sub": "", "objective": 2, "ticket": 0, "pull": 0,
 "sha": "cdd07ae46e31…", "verdict": "continue", "verdict_label": "continuer", "run": "ep-…",
 "author_kind": "self", "author": "Mika", "outside": false, "veiled": false}
```

- `title` : pour une exécution, son compte rendu ; sinon ce qui s'est passé, en mots. `sub` : ce qui a été écrit (une
  consigne, le texte d'un objectif), ou la branche d'un commit. `run` : l'exécution à ouvrir (`…/execution?id=`).
- `outside` : ce que dit l'hôte, ou un autre projet. Le titre d'un ticket n'est dit que si tu peux le lire ; le
  message d'un commit se lit dans `…/code/commit?sha=`.

## Les comptes

- **`…/activite/jours`** : `days` (du plus ancien au plus récent : `day`, puis un compte par sorte — `run`, `commit`,
  `pull`, `ticket`, `gesture` — et `total`), `totals`, `total`, `kinds`, `by` (qui a fait quoi : `[{"who": "self" |
  "you" | "others", "label", "count"}]`), `cut` (trop d'événements : les jours les plus anciens sont incomplets).
- **`…/activite/totaux`** (ADR 0293), pour ce filtre : `kinds` (`code`, `label`, `count`), `totals` (par sorte),
  `total`, `cut` (le compte est incomplet), `notes` (les notes de son carnet) et `notes_cut`, `runs` (ses exécutions).

## Ses exécutions

- **`…/executions`** → `{"total", "size", "next", "sorts", "items"}` : `id`, `at`, `sort` (`frame` : cadrage, `run` :
  travail, `review` : relecture), `sort_label`, `objective` (`id`, `text`, `kind`, `ticket`, `status`,
  `status_label` ; `null` pour un cadrage), `running`, `outcome`, `outcome_label`, `seconds` (sa durée), `verdict`
  (`continue`, `done`, `blocked`, `wait`, ou vide), `verdict_label`, `proven`, `summary`, `commit`, `branch`, `asked`
  (elle a demandé quelque chose), `veiled`, `cause` (une panne — `failed`, `timeout` — : sa cause en mots ; vide
  sinon).
- **`…/execution`** : la même ligne, plus `report` (son compte rendu entier), `need` (ce qu'elle a demandé), et **ce
  qu'elle a fait pas à pas** : `steps` (bornés ; `steps_cut` au-delà), `steps_kept` (faux : sa trace n'est plus
  gardée), `steps_aims`, `steps_aims_why`. Inconnue : 404.
- Un pas : `tool`, `label` (l'outil, en mots), `aim` (ce qu'il visait, en une ligne : un chemin, une commande, une
  recherche, une adresse — jamais un texte qu'il portait), `ok`, `ran`, `ms`, `acts` (il change quelque chose),
  `outside` (**ce que cet outil rend vient d'ailleurs**). Jamais ce qu'un outil a rendu.
- **`aim` ne se dit qu'avec le droit sur les fichiers du projet** (`rights.files`, ADR 0292 : c'est l'arbre du dépôt
  par morceaux) : sans lui, `aim` est vide partout, `steps_aims` est faux et `steps_aims_why` dit pourquoi. Un pas qui
  vise un projet lié ne dit `aim` qu'à qui lit aussi les fichiers de ce projet-là.

## Son carnet, son diagramme

- **`…/carnet`** → `{"size", "next", "total", "total_cut", "items"}`, les plus récentes d'abord : `seq`, `at`,
  `text`, `veiled`, `objective` (celui qu'elle visait en l'écrivant : `id`, `text`, `kind`, `ticket`, `status`,
  `status_label` ; ou `null`), `run`. `total` : combien, pour ce filtre ; `total_cut` : le compte est incomplet.
- **`…/diagramme`**, dans l'ordre du plan : `now`, `from` (la première date), `cut`, `objectives` — `id`, `text`,
  `kind`, `status`, `status_label`, `after` (**l'objectif dont il dépend**), `rank`, `ticket`, `added_at`,
  `started_at` (sa première exécution), `last_run`, `closed_at`, `runs`, `reached` et `milestones_total`, `passes`
  (**les passages d'une mission**, bornés), `milestones`.
- Un jalon du diagramme : `id`, `text`, `status`, `status_label`, `check`, `check_label`, `ready`, `added_at`,
  `started_at` (**quand elle s'y est mise** : le départ de la première exécution après le jalon d'avant),
  `ready_at`, `reached_at`, `runs` (les exécutions qu'il a prises).
