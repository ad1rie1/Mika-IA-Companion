# § 11. Projets : son registre, les tickets et les listes de suivi

Le registre d'un projet : la liste de ses tickets et ses listes de suivi, un élément et son fil, le parcours d'un
ticket, et les gestes sur un élément (ADR 0290, 0293). Ce que tu as d'un projet, les refus, qui a écrit :
`docs/protocole-moi/projets.md` ; ce que le moteur en fait : `docs/moteur/facultes/projects/tracker.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/projets/<id>/elements[?list=&state=&status=&q=&page=&size=]` | une page d'une liste |
| `GET /api/moi/projets/<id>/element?list=&item=` | un élément, son fil, ce que tu peux en faire |
| `GET /api/moi/projets/<id>/element/historique?item=` | l'histoire des étapes d'un ticket |
| `POST /api/moi/projets/<id>/ticket` | ouvrir un ticket |
| `POST /api/moi/projets/<id>/ticket/trancher` | accepter, écarter, valider, refuser, fermer, rouvrir un ticket |
| `POST /api/moi/projets/<id>/ticket/modifier` | son titre, son texte, sa sorte, sa priorité |
| `POST /api/moi/projets/<id>/element/noter` | une note dans son fil |
| `POST /api/moi/projets/<id>/element/statut` | le statut d'un élément d'une liste de suivi |
| `POST /api/moi/projets/<id>/element/ajouter` | un élément de plus dans une liste de suivi |
| `POST /api/moi/projets/<id>/element/confier` | à qui est un élément d'une liste de suivi |

## Ses listes, sur la fiche (`lists`)

- Chaque liste : `name`, `title`, `tickets` (c'est la liste des tickets), `open` et `closed` (ses statuts,
  `[{"code", "label"}]` ; pour les tickets, leurs étapes), `counts` (par statut), `total`, `living` (encore ouverts),
  `actor`, `actor_label`.
- La liste des tickets dit ce qu'il faut pour en ouvrir un : `kinds` (`[{"code": "bug", "label": "défaut"}, …]`) et
  `priorities` (`[{"code": "low", "label": "basse"}, …]`), dans l'ordre du moteur, avec `kind_default` et
  `priority_default` ; et `journey` (`[{"code", "label", "count"}]` : ses tickets par étape du parcours).
- Une liste de suivi : `kinds`, `priorities` et `journey` vides ; `can` (`add`, `assign`, `why`) et `actors` (à qui
  un élément peut être : `self`, `owner`, avec leurs mots).

## `GET …/elements`

- `list` : par défaut `tickets` ; une liste inconnue : 404. `state` : `open`, `closed`, ou rien ; `status` : un
  statut de la liste (une étape, pour les tickets), 400 sinon ; `q` : 120 caractères, ne compare que ce que tu peux
  lire.
- → `{"list", "total", "page", "size", "items"}`, les derniers touchés d'abord.

```json
{"list": "tickets", "handle": "#4", "number": 4, "key": "plan-journal", "title": "Journaliser les refus",
 "veiled": "", "veiled_label": "", "status": "validation", "status_label": "en attente de validation",
 "open": true, "hand": "owner", "hand_label": "au propriétaire", "yours": true, "kind": "task",
 "kind_label": "tâche", "priority": "normal", "priority_label": "normale", "actor": "self", "actor_label": "elle",
 "author_kind": "person", "author": "Adrien Moreau", "outside": false, "objective": 0, "notes": 1, "at": 1790790000000,
 "updated_at": 1790790060000, "plan": 812, "issue": 0, "pull": 0, "step": "validation",
 "step_label": "Validation", "issue_state": "", "issue_state_label": ""}
```

- `status` d'un ticket, son étape fine : `proposed`, `unread`, `analysis`, `decision`, `validation`, `working`,
  `pr_pending`, `pr_ready`, `treated`, `dismissed`. `hand` : à qui est la main (`owner`, `self`) ; `yours` : à toi, et
  tu peux trancher.
- `actor` : `self`, `owner`, ou `person` (une personne nommée : `actor_label` dit son nom).
- `veiled` : pourquoi ses textes ne se lisent pas — `proposed` (proposé par un autre projet ou venu de l'hôte : il se
  lit quand son propriétaire l'a accepté, et par qui peut le trancher), `level` (d'un niveau que tu n'entends pas) ;
  alors `title` et `key` sont vides.
- `plan` : le numéro de son plan (0 : aucun). `issue_state` (`open`, `closed`, ou vide) : ce que l'hôte a dit en
  dernier de son issue.

## Le parcours d'un ticket (ADR 0293)

- **Six étapes** : `unread` (non lu), `analysis` (en analyse), `validation`, `pull` (pull request), `merge`
  (fusion), `treated` (traité). `step` et `step_label`, sur chaque ligne : son étape du parcours (vide : écarté, ou
  pas un ticket).
- Chaque étape fine tombe dans l'une des six : proposé, non lu ; sa question posée, en analyse ; validé, en cours,
  pull request (ou traité s'il ne passe pas par une pull request) ; pull request en cours, pull request ; prête à
  fusionner, fusion.
- **Un ticket qui ne produit pas de code saute `pull` et `merge`** (un projet au flux direct, une réponse dans son
  fil) : le parcours le dit (`through_pull: false`, `skips`, `skips_label`).
- **Un ticket en une ligne** (sur un objectif, un accord) : `number`, `handle`, `title` (vide s'il ne se lit pas),
  `veiled`, `veiled_label`, `status`, `status_label`, `step`, `step_label`, `open`.

## `GET …/element`

- `item` : `#n` pour un ticket, sa clé sinon. → les champs d'une ligne, plus `body`, `link`, `thread`, `plan_text`
  (le plan à lire avant de le valider), `small`, `statuses` (ceux de sa liste ; vide pour un ticket), `journey`,
  `linked`, `can`.
- `thread` : son fil, ses dernières notes — `seq`, `at`, `author_kind`, `author`, `kind` (`note`, `change` : ce qui
  a été dit d'un changement, `question`, `plan`), `kind_label`, `text`, `outside`.
- `journey` (un ticket ; `null` sinon) : `steps` (les six, chacune `code`, `label`, `state` — `done`, `current`,
  `todo`, `skipped` — et `state_label`), `current` et `current_label`, `fine` et `fine_label` (son étape fine),
  `through_pull`, `skips`, `skips_label`, `ended` (vide, `treated`, `dismissed`) et `ended_label`. Fermé, une étape
  n'est passée que si un fait le dit.
- `linked` : l'objectif qui le tient (`id`, `text`, `status`, `status_label`), sa `pull` et ses `checks`, comme sur
  la fiche ; `null` chacun.
- `can` : `note`, `status`, `assign` (un élément d'une liste de suivi), `accept`, `dismiss`, `dismiss_needs_reason`,
  `validate`, `refuse`, `modify`, `close` (le fermer comme traité), `reopen`.
- Un élément que tu ne peux pas lire rend ses faits, sans texte ni fil.

## `GET …/element/historique`

- → `{"item", "cut", "items"}`, de la plus ancienne à la plus récente, rejouée de son journal par les règles de
  l'état : `seq`, `at`, `status` et `status_label` (l'étape où il entre), `was` et `was_label` (celle qu'il quitte ;
  vide : sa naissance), `step`, `step_label`, `author_kind`, `author`, `outside`.
- Des faits, aucun texte : un ticket que tu ne peux pas lire la rend aussi, sans un nom. `cut` : trop d'événements
  pour tout rejouer. Un élément qui n'est pas un ticket : 400.

## Les gestes

| Route | Corps | Qui | Ce que ça fait |
|---|---|---|---|
| `POST …/ticket` | `title`, `text?`, `kind?` (`bug`, `task`, `idea`, `question`), `priority?` (`low`, `normal`, `high`, `urgent`) | qui le pilote, sur accord ou en modification | → `{"ok", "message", "deduped", "number", "proposed"}` ; sur accord il naît **proposé** (son propriétaire l'accepte ou l'écarte) ; le même titre : 400 ; trop de tickets ouverts : 409 |
| `POST …/element/noter` | `list`, `item`, `text` | qui le pilote, sur accord ou en modification | une note dans son fil ; sur un ticket qui pose une question, elle y répond (il repasse en analyse). Un élément que tu ne peux pas lire : 403 |
| `POST …/ticket/trancher` | `item`, `verdict`, `reason?`, `plan?` | le propriétaire du projet, ou qui s'occupe d'elle | voir ci-dessous ; un ticket qui n'attend pas ce verdict : 409 |
| `POST …/ticket/modifier` | `item`, et ce qui change parmi `title`, `text`, `kind`, `priority` | qui le pilote en modification | un ticket que tu peux lire ; son étape ne change pas |
| `POST …/element/statut` | `list`, `item`, `status`, `note?` | qui le pilote en modification | le statut d'un élément d'une liste de suivi (un ticket : 409) ; un statut qui n'est pas de la liste : 400 ; déjà ce statut : 409 |
| `POST …/element/ajouter` | `list`, `title`, `key?`, `text?`, `status?`, `actor?` (`self`, `owner`), `link?` | qui le pilote en modification | → `{"ok", "message", "deduped", "list", "key"}` ; un ticket s'ouvre par `…/ticket` (400) ; la même clé : 400 ; une liste inconnue : 404 |
| `POST …/element/confier` | `list`, `item`, `actor` (`self` : à elle, `owner` : au propriétaire) | qui le pilote en modification | à qui est un élément d'une liste de suivi (la main sur un ticket se déduit de son étape : 409) ; déjà à lui : 409 |

`…/ticket/trancher`, son `verdict` :

- `accept` : accepter un ticket proposé. `dismiss` : l'écarter (`reason` exigée, sauf pour confirmer qu'elle
  l'écarte).
- `validate` : valider son plan **en nommant le plan lu** (`plan` : son numéro, exigé, 400 sans lui ; un plan
  réécrit depuis : 409, relire) ; un objectif le porte, et `reason` devient sa consigne. `refuse` : le refuser
  (`reason` exigée).
- `done` : le fermer comme traité ; `reopen` : le rouvrir. Un élément qui n'est pas un ticket : 400.
