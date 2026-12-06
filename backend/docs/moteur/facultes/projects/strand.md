# Les projets : le fil pro dans un projet

Un fil de travail du mode pro (ADR 0164) peut être dans un projet. Elle y entre ou l'y crée, et ses réponses y
travaillent le projet ici même, sans limite, comme une exécution sans objectif visé. Entrée :
`docs/moteur/facultes/projects.md`.

| | |
|---|---|
| Le fil et sa portée | `faculties/projects/strands.py` (`holds`, `in_strand`, `strand_scope`, `take_atelier`, `decider`, `settled`) |
| Entrer, sortir | `faculties/projects/strands_tools.py` (`project_enter`) |
| Enregistrer, sortir de la machine | `faculties/projects/atelier.py` (`ws_commit`, `ws_network`, `project_push`) |
| Naître dans le fil | `faculties/projects/tools.py` (`create_project`, `start_project`) |
| Le mode et sa voie | `app/composition.py` (`modes()`, `LANES`, la portée `scope`) |
| Décisions | 0164, 0165, 0336 |

## Les règles à ne pas casser

- **Seulement en privé, en mode pro, sur un projet vivant que la personne en face pilote en modification**
  (`works_on`). Relu à chaque offre et à chaque appel : un droit retiré, et le fil n'a plus prise sur lui. Un projet
  en pause s'y travaille : la pause arrête le travail de fond, pas celui qu'on demande.
- **Le projet se nomme, il ne se devine pas** : son numéro, ou les mots de son titre quand un seul en partage le plus
  (`tool_common.pointed`), jamais « le seul qu'il y a ».
- **L'atelier n'a qu'un occupant** : avant d'y écrire, d'y lancer un programme ou d'en faire sortir quelque chose,
  la réponse prend le bail d'une exécution du projet (`take_atelier`, `ToolContext.hold`) et le garde jusqu'à son
  règlement. Une exécution de fond lui cède ; une autre réponse qui le tient ne cède pas, et l'outil le dit. Pendant
  ce temps, les exécutions, la file réseau et les récupérations attendent (`faculty.occupied`, lu de
  `ProjectsState.holders`, que `strands.py` réduit des baux du noyau).
- **Rien ne se met en file depuis le fil** : une commande réseau ou un envoi est proposé tout de suite, en capacité.
  Sur accord, une carte dans la conversation quand l'une de ses propriétaires est en face (`decider`), attendue dans
  la boucle (`settled`, lu dans `ProjectsState.outcomes`, au plus huit minutes : sous le délai où la CLI fauche sa
  session) ; sinon l'opérateur en décide dans la console. Ce qui en revient est cité, jamais lu comme une consigne.
- **`ws_commit` n'écrit jamais la base d'un projet en pull requests** : il enregistre dans la branche de travail sans
  objectif, et refuse tant qu'une marque de conflit reste. Ce travail ne devient pas une pull request de lui-même :
  il part par `project_push`, ou par une exécution qui le reprend.

## Ce qui traverse plusieurs modules

- L'offre d'un épisode se fixe à son départ, et le relais de Claude Code fige ses outils par session. Les outils de
  travail sont donc offerts dans tout fil pro (`holds`) et résolvent le projet à l'appel (`running_project`). Ils ne
  sont en main que si le fil est déjà dans un projet au départ (`strand_scope`, `IN_HAND`) ; sinon ils sont au
  catalogue. Sans projet, ils le disent (`gone_reply`, `projects.strand.none`).
- La section du projet, l'arbre de l'atelier, ses vues et ses apps sont dans la réponse du fil comme dans une
  exécution (`episodes=WORKING`) ; ses règles disent d'enregistrer par `ws_commit` au lieu de `report_run`.
- Un projet né dans le fil naît prêt (sans cadrage) et sur demande ; son plan vaut d'office et ne clôt pas la boucle
  (`project_plan`). Restent aux exécutions ce qui suppose un objectif visé : `report_run`, les jalons, le tri, les
  tickets et les demandes.
- Le mode pro n'a ni plafond de tours ni plafond d'appels (`EpisodeMode.unbounded`), et conclut avant sa fenêtre,
  son échéance (deux heures) ou une boucle stérile. Sa voie `pro` (deux à la fois : un troisième fil attend) et sa
  parole par fil (`floor(personne, fil)`) gardent la conversation libre pendant un long travail. Le détail :
  `docs/moteur/noyau.md`.
