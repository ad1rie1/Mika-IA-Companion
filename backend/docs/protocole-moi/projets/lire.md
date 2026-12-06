# § 11. Projets : tes projets, « À faire », la fiche d'un projet

Tes projets, ce qui t'y attend, et la fiche d'un projet (ADR 0282, 0293). Ce que tu as d'un projet, les refus, qui a
écrit : `docs/protocole-moi/projets.md` ; ce que le moteur en fait : `docs/moteur/facultes/projects/glance.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/projets[?size=]` | tes projets, ceux où quelque chose t'attend d'abord, et la première page d'« À faire » |
| `GET /api/moi/projets/a-faire[?page=&size=]` | « À faire » pour tous tes projets → `{"total", "page", "size", "items"}` |
| `GET /api/moi/projets/<id>` | la fiche d'un projet |

## `GET /api/moi/projets`

```json
{"projects": [{"id": 3, "title": "Outils réseau", "status": "active", "status_label": "actif", "mine": true,
               "hers": true, "owner_name": "", "steer": "modification", "steer_label": "modification",
               "detail": true, "where": "Le squelette est posé.", "last_run": 1790790000000, "plan": "planned",
               "plan_label": "validé", "waiting": 2, "card": {"…": "…"}}],
 "todo": [{"project": 3, "project_title": "Outils réseau", "kind": "ticket", "kind_label": "ticket",
           "what": "validation", "about": "#4 Journaliser les refus — son plan attend ta validation",
           "since": 1790790000000, "mine": true, "can": true, "why": "", "waits_for": "", "objective": 0,
           "number": 4, "key": "", "veiled": "", "outside": false,
           "gesture": {"route": "ticket/trancher", "args": {"item": "#4", "verdict": "validate", "plan": 812},
                       "label": "Valider ou refuser son plan", "where": "ici", "url": ""}}],
 "todo_total": 7, "create": {"can": true, "why": ""}}
```

- `status` : `active`, `paused`. `hers` : un projet à Mika ; `owner_name` : son propriétaire, quand ce n'est pas toi.
- Vides sans le détail : `where` (où il en est, son dernier compte rendu), `last_run`, `plan` (`""` sans plan,
  `to_frame`, `proposed`, `planned`) et `plan_label`. `waiting` : ce qui t'attend, toi, dans ce projet.
- `card` (ADR 0293), pour qui lit son détail (`null` sinon) : de quoi remplir la carte d'un projet sans lire sa
  fiche — `objectives` (ses ponctuels dans l'ordre du plan : `total`, `done`, `doing` — au moins une exécution —,
  `todo`, `blocked`, et `states` : `[{"id", "state", "state_label"}]`, un segment par objectif), `pulls_open`,
  `tickets_open`, `reads` et `readers` (`project`, `title`, `visible` ; un projet que tu ne vois pas : `null`, `""`,
  `false`), `led_by` (par qui il est mené : son nom à elle), `last_activity`.
- `create` : peux-tu lui confier un projet d'ici (`POST …/projets/nouveau/creer` : qui s'occupe d'elle), sinon
  pourquoi.

## Une attente (`todo`)

- `kind`, dans l'ordre où s'en occuper (celui du serveur) : `approval` (un accord), `plan`, `need` (elle a besoin de
  toi), `stalled` (arrêté par ses pannes), `blocked` (un objectif bloqué), `ticket`, `checkpoint` (un point d'arrêt
  dit prêt), `review` (ses relectures l'ont refusé deux fois), `item` (un élément d'une liste à ta charge).
- `what` : la capacité d'un accord ; ce qu'un ticket attend (`accept`, `question`, `dismissal`, `validation`,
  `merge`, `stuck`) ; le nom de la liste d'un élément. `about` : de quoi il s'agit, en une ligne.
- `mine` : c'est toi qu'on attend (« À faire » ne rend que celles-là ; la fiche les rend toutes). Une attente est
  comptée pour qui peut la régler (`todo.awaits`) : la personne nommée, sinon le propriétaire du projet — sauf un
  accord, qui n'attend que qui s'occupe d'elle, même dans un projet confié à un autre (son propriétaire le voit
  attendre sur la fiche, `mine: false`). La console dit de même.
- `waits_for` : qui elle attend — la personne nommée ; pour un accord, qui s'occupe d'elle, par son prénom ; vide :
  le propriétaire du projet. `veiled` : un élément que tu ne peux pas lire (ni titre ni clé).
- `can` : tu peux le faire ici, la garde de la route dite d'avance. `why` : vide quand `can` ; sinon la raison, en
  mots, mot pour mot le refus que la route rendrait (403), ou que le geste se fait ailleurs.
- `reason` : pour `stalled`, pourquoi il s'est arrêté, en mots (combien de pannes d'affilée et la cause de la
  dernière, ou son cadrage resté sans plan) ; vide sinon. Ses pannes une à une : `…/executions` (leur `cause`).

## Le geste d'une attente (`gesture`)

- `where` : `ici` (`POST /api/moi/projets/<project>/<route>` avec `args`, à compléter : une raison, un statut…),
  `console` (rien ici ne le fait), `hote` (chez l'hôte du dépôt : une pull request prête dont le numéro n'est pas
  encore connu). `label` : le geste, en mots.
- `url` : pour une pull request à fusionner, sa page chez l'hôte, composée par le serveur de l'adresse du dépôt et
  de son numéro, jamais prise dans un texte de l'hôte ; vide sinon, sans dépôt distant, ou pour un ticket que tu ne
  lis pas.
- Les routes : un accord → `accord` (`proposal`) ; un plan → `plan` ; `need`, `review` → `piloter`
  (`what: "instruct"`) ; `stalled` → `piloter` (`what: "resume"`) ; un point d'arrêt → `jalon` (`objective`,
  `milestone`) ; un élément → `element/statut` (`list`, `item`).
- Un objectif bloqué, ou un ticket `stuck` → `objectif/statut` (`status: "open"`) ; une question → `element/noter` ;
  `accept`, `dismissal`, `validation` → `ticket/trancher` (`item`, `verdict`, `plan`).
- Une pull request à fusionner → `code/pull/fusionner` (`args: {"number"}`), à compléter du commit lu (`head`, que
  rend `GET …/code/pull` : `docs/protocole-moi/projets/pulls.md`).

## `GET /api/moi/projets/<id>` : la fiche

- Qui ne fait que le voir reçoit `project`, `rights` et `todo` (ce qui est à sa charge), rien d'autre.
- `project` : la ligne de la liste, sans `card`, plus `description`.
- `rights` : ce que tu peux faire par les routes d'ici — `steer`, `steer_label`, `detail`, `ticket` (en ouvrir un),
  `ticket_born` (`open`, `proposed`, ou vide), `note`, `status` (changer un statut), `settle` (trancher), `plan` (y
  répondre), `pilot` (consigne, lancer, pause, reprise), `links` (poser ce qu'il lit), `approve` (donner un accord).
- Et `files` (lire ses fichiers et ses diffs), `merge` (fusionner ses pull requests), `frame` (changer son cadre),
  `edit` (ses objectifs, ses jalons, ses tickets, ses décisions), `pull_write` (écrire chez l'hôte sur une pull
  request), `work` (lire son activité).
- `todo` : ce qui attend dans ce projet (borné), le tien (`mine`) et celui du propriétaire.
- Avec le détail : `missions`, `objectives` et `forms` (`docs/protocole-moi/projets/jalons.md`), `lists`
  (`docs/protocole-moi/projets/registre.md`), `links` (`docs/protocole-moi/projets/liens.md`), et ce qui suit.
- `next` (ADR 0293), son prochain passage : `at` (0 : rien n'est daté ; le moteur n'estime rien), `state` (`due` :
  daté, `running` : une exécution en cours, `paused`, `on_demand`, `idle` : rien de prévu) et `state_label`, `sort`
  (`frame` : sa séance de cadrage, `review` : une relecture, `run` : du travail ; vide) et `sort_label`, `objective`
  (`id`, `text`, `kind` ; `null`).
- `rhythm` : `schedule` (son agenda en mots), `window` (sa plage en mots), `summary` (les deux en une phrase, celle
  de `…/reglages`).
- `instructions` : ses consignes en attente, données depuis le départ de sa dernière exécution, les plus récentes
  d'abord — `seq`, `at`, `text`, `veiled` (d'un niveau que tu n'entends pas : le texte n'est pas servi),
  `author_kind`, `author`.
- `plan` : `state`, `state_label`, `text`, `questions`, `at`, `version`, `asked_by`.
- `repo` : `has_remote`, `remote` (son adresse, pour un projet à toi seulement), `branch`, `flow` (`direct`, `pr`),
  `flow_label`, `auto_push`, `last_commit`, `remote_ok`, `remote_at`, `remote_line` (venue d'ailleurs), et `commit` :
  son dernier commit dans le dépôt de l'atelier (`sha`, `short`, `title`, `at`, `author_kind`, `author`, `outside`,
  `branch` ; `null` sans dépôt).
