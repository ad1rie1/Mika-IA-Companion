# Les projets : les pull requests, leurs vérifications, la fusion

Un projet au flux `pr` travaille une branche par travail et finit en pull request chez l'hôte. Elle la propose, la
suit, lit sa CI ; seule une personne la fusionne. Entrée : `docs/moteur/facultes/projects.md`.

| | |
|---|---|
| Forme | `faculties/projects/faculty.py` (`Project.flow`, `branch_of`, `sent_back`) |
| Pull requests | `faculties/projects/pulls.py` (`projects.pull_seen`, `checks_seen`, `base_seen`, le processus `projects.pulls`, la capacité `projects.pull_request`, l'outil `checks_log`) |
| Fusion | `faculties/projects/merge.py` (`projects.merge_asked`, `merge_answered`, `pull_write_asked`, `pull_write_answered`) |
| Actions | `faculties/projects/inspect_merge.py` (`projects.fusionner`, `projects.pull_modifier`, `projects.pull_commenter`) |
| Gardes | `tests/unit/test_project_merge.py`, `tests/unit/test_project_pulls.py` |
| Décisions | 0274, 0275, 0277, 0278, 0280, 0288, 0290, 0292 |

## Les règles à ne pas casser

- **Elle ne fusionne jamais** (ADR 0288) : aucun outil, aucune capacité, aucun processus. La seule porte est l'action
  `projects.fusionner`, réservée au propriétaire et à qui s'occupe d'elle (`tracker.settles`). Les gardes
  (`tests/unit/test_project_merge.py`) vérifient que `merge_asked` n'est écrit que par cette action, que
  `RepoHost.merge_pull` n'est appelé que par son effet, et que l'adaptateur n'a qu'un `PUT`.
- **La base ne reçoit que ce qui est récupéré du distant**, en ligne droite ; `report_run` n'enregistre jamais sur la
  base, et `projects.push` la refuse.
- **Le texte d'une pull request se compose de l'état**, à l'aperçu et au départ, jamais dans les arguments
  (`pulls.compose`) ; l'accord épingle le tout.
- **Une fusion ou une écriture chez l'hôte part après le commit du journal et n'est jamais rejouée** ; une réponse
  perdue se dit « on ne sait pas ». Une seule demande de fusion à la fois (`projects.merging`).
- **La fusion relit la CI** (ADR 0292) : une pull request fraîche dont l'hôte ne dit encore aucune vérification ne se
  fusionne pas (`merge.UNCHECKED`).
- **Un commit n'a qu'une forme au journal**, son identifiant complet ; seul l'affichage le raccourcit (ADR 0277).
- **Ce que l'hôte dit est le texte d'un inconnu**, cité dans la section non fiable `project_pull` ; seul qui a un rôle
  sur le dépôt y demande ou y lève des changements (ADR 0278). Une demande de changements arrive avec les remarques
  que sa relecture a posées sur des lignes du diff (« chemin:ligne — texte »), là où elle dit souvent tout.

## Le cycle (ADR 0274, 0275, 0280)

- `Project.flow` (`direct` ou `pr`) se décide quand le dépôt distant se règle : `pr` dès que l'hôte sait ouvrir une
  pull request (`RepoHost.writes`), puis réglable. L'atelier se place sur la branche de travail au départ de
  l'exécution (`Workshop.work_on`).
- `projects.pulls` propose `projects.pull_request` quand un travail conclu porte un commit que sa pull request n'a
  pas, la relit chez l'hôte, et pose `projects.pull_seen` et `projects.checks_seen`.
- Fusionnée : l'objectif est clos pour de bon, la base se récupère. Refusée, en conflit ou sa CI en échec : un
  ponctuel abouti se rouvre. En conflit, `ws_take_base` ramène la base dans la branche de travail, et `report_run`
  refuse « fait » tant qu'une marque de conflit reste. Un dépôt sans CI ne bloque rien.
- Une personne modifie ou commente la pull request par les actions (`RepoHost.edit_pull`, `RepoHost.remark`, un
  commentaire signé de qui l'écrit) ; aucun outil n'y mène.
