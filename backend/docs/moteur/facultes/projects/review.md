# Les projets : la relecture indépendante

Avant que le travail conclu d'un objectif sorte, une autre exécution le relit, sans ce que la première en a dit. Son
verdict décide de ce qui part. Entrée : `docs/moteur/facultes/projects.md`.

| | |
|---|---|
| Module | `faculties/projects/review.py` (`projects.review_asked`, `projects.reviewed`, le processus `projects.reviews`, les outils `review_*`) |
| Lectures | `faculties/projects/faculty.py` (`rereads`, `review_holds`, `handed_over`, `unreviewed`, `push_reviewed`) |
| Mode | `app/composition.py` (`modes()` : le mode et le rôle `review`) |
| Console | `faculties/projects/inspect_reviews.py` |
| Décisions | 0276, 0277 |

## Les règles à ne pas casser

- **Rien de l'exécution qui a travaillé** : ni comptes rendus, ni carnet, ni mémoire (`prompt.episode_project` ne rend
  rien pour un sujet `review:`).
- **Aucun outil qui écrit** : son lot `project_review` est le seul que son candidat demande, aucun projet ne le
  choisit, et ses outils se refusent hors d'une relecture.
- **L'atelier n'est ni lu ni écrit** : elle travaille dans une copie jetable du commit épinglé (`Workshop.checkout`),
  effacée à la fin.
- **Une demande est un fait** (`projects.review_asked`) : jamais deux pour un commit.
- **Le verdict vaut pour ce commit seul** (`review_holds`). « Bon » se refuse quand le diff ne se lit pas, et une
  relecture en panne ne vaut jamais « bon ».
- **Tout ce qui part a été lu** : le diff part de la base de la branche, ou du dernier commit que le distant possède.

## Le cycle (ADR 0276, 0277)

- `Project.reread` : `never`, `out` (le défaut : avant de sortir) ou `each` (à chaque « fait »). En pull request,
  `pulls.py` la demande ; ailleurs, `projects.reviews`.
- Elle part avant toute autre exécution du projet, `Kind.JOB` quel que soit son mode, sujet
  `review:<projet>:<objectif>` ; elle lit `review`, puis `review_said` et `review_diff`, non fiables.
- Bon : la pull request ou l'envoi part. Sinon l'objectif se rouvre, et l'exécution suivante lit les constats dans
  `project_review`. Après des refus de suite, la main est au propriétaire.
