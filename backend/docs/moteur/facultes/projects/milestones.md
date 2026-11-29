# Les projets : les jalons

Un objectif ponctuel dit où il en est, et « fait » se vérifie : des jalons, chacun avec sa vérification. Un constant
n'en a pas : il a sa liste de passage. Entrée : `docs/moteur/facultes/projects.md`.

| | |
|---|---|
| Forme | `faculties/projects/faculty.py` (`Milestone`, `Objective.milestones`) |
| Module | `faculties/projects/milestones.py` (`projects.milestone_added`, `milestone_changed`, `milestone_stepped`, `milestone_guard`, `undoing`) |
| Ses outils | `faculties/projects/milestones_tools.py` (`project_milestones`, `milestone_reach`, `project_milestone`) |
| Console | `faculties/projects/inspect_milestones.py` (les actions `jalon_*`) |
| Décisions | 0273, 0277, 0278, 0324 |

## Les règles à ne pas casser

- **Un jalon atteint ne se défait ni ne se révise** : `milestone_stepped` est la seule règle.
- **En exécution, elle ne défait pas ce qui n'est pas à elle seule** (ADR 0278, `milestone_guard`, pure, que lisent
  le réducteur et l'outil) : un jalon qu'un autre a posé, un point d'arrêt, un jalon refusé, celui d'un plan qu'une
  personne a validé. Une personne ne défait un jalon tenu que si elle tranche (`milestones.undoing`).
- **`report_run` refuse « fait » tant qu'un jalon reste ouvert**, avant tout commit. Un jalon que sa commande a
  vérifié pendant l'exécution prouve « fait » sans commit (ADR 0324) ; sa parole, non.
- **Un objectif qui a des jalons bloque** après des exécutions d'affilée sans nouveau jalon atteint
  (`Objective.stale`) ; le compte ne repart qu'à la toute première pose.

## Poser, atteindre, lire (ADR 0273, 0277)

- Le plan pose les jalons grossiers ; la première exécution les affine ; ensuite une révision garde sa raison.
- `milestone_reach` dit un jalon atteint et comment : `command` (l'outil lance la commande sans réseau ; réussie, sa
  sortie bornée est la preuve du jalon, et l'outil déclare une preuve, `ToolResult.proof` — la seule des quatre),
  `owner` (un point d'arrêt qui retient l'objectif jusqu'à ce que le propriétaire tranche), `item` (un élément du
  registre dans un statut donné), `prose` (sa parole).
- `milestones.cited` les rend avec leur preuve et leur commit pour une pull request ; une relecture lit
  `milestones.cited_for_review`, qui sépare ce qu'une vérification a établi de ce que l'exécution en a écrit.
