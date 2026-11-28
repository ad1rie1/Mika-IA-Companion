# Les projets : le cadrage et ce que relit une exécution

Un projet naît d'un plan : une séance de cadrage l'écrit, qui l'a demandé y répond, puis chaque exécution relit la
demande, le plan et sa mémoire de travail. Entrée : `docs/moteur/facultes/projects.md`.

| | |
|---|---|
| Le plan | `faculties/projects/framing_tools.py` (`project_plan`) |
| La réponse | `faculties/projects/steer.py` (`project_steer` : `approve`, `revise`) |
| L'ordre du travail | `faculties/projects/rhythm.py` (`pick`) |
| Les sections | `faculties/projects/prompt.py` ; leur ordre dans `app/composition.py` |
| Décisions | 0145, 0161, 0253, 0280 |

## Les règles à ne pas casser

- **Un projet demandé garde la conversation qui l'a demandé**, ses messages et les siens tels quels, et qui l'a
  demandé ; il naît à cadrer (son statut reste « actif »).
- **Le plan conclut la séance** : `project_plan` arrête la boucle ; ce qui ne va pas est refusé en mots, rien ne
  s'écrit.
- **Un plan qui pose des questions sur un projet demandé attend la réponse** de qui l'a demandé ; sinon il vaut
  d'office. Ses questions restent, avec leur réponse, sous les yeux de chaque exécution.
- **Les objectifs vivants deviennent ceux du plan** ; ceux qu'il ne garde pas sont retirés, sauf une réparation d'app.

## Le cadrage (ADR 0145, 0161)

- La séance est une exécution sans objectif (sujet `frame:<id>`). Le plan dit le but, ce que la personne verra,
  l'approche, les étapes ordonnées (critère, dépendance ; la dernière vérifie le tout), quelques questions. Des
  séances sans plan d'affilée mettent le projet en pause.
- Une exploration née d'une promesse de travail qui ouvre un projet l'ouvre de même, demandé par qui a reçu la
  promesse (ADR 0161).
- La réponse passe par `project_steer` ou par la console ; elle la demande d'elle-même (initiative `project_plan`).

## Le travail (ADR 0253, 0280)

- `pick` suit l'ordre du plan (ce qu'on ajoute hors du plan d'abord) et ses dépendances. Le premier passage d'un
  constant vient une cadence après qu'il a pu commencer, ou tout de suite s'il le dit (`Objective.at_once`).
- Chaque exécution relit le dernier compte rendu de l'objectif visé en entier, puis ses comptes rendus et notes
  d'avant, puis ceux du reste du projet, les siens d'abord.
- Ses sections, dans l'ordre : `project`, `project_pull`, `project_review`, `project_stirs`, `project_items`,
  `project_tickets`, `project_asks`, `project_links`, `project_docs`. Ce qu'elles citent du dehors est une donnée.
