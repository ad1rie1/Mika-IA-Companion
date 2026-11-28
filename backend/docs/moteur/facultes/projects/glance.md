# Les projets : à qui la main, d'un coup d'œil, l'écran d'une personne

Ce qui attend une personne, ce qu'un projet montre sans qu'on lise sa fiche, et comment l'écran et la console le
lisent sans rien recalculer. Entrée : `docs/moteur/facultes/projects.md`.

| | |
|---|---|
| À qui la main | `faculties/projects/todo.py` (`of_project`, `everywhere`, `for_person`, `awaits`) : pur |
| D'un coup d'œil | `faculties/projects/glance.py`, `faculties/projects/diagram.py` : purs |
| Le code, le fil | `faculties/projects/inspect_code.py`, `faculties/projects/feed.py` |
| API par personne | `app/domains/projects/api/` (`projects.py`, `activity.py`, `code.py`, `manage.py`) |
| Console | `app/domains/projects/console/` |
| Décisions | 0281, 0286, 0290, 0293, 0297 |

## Les règles à ne pas casser

- **Une lecture a une maison, et personne ne la recalcule à côté** : l'API et la console lisent `todo`, `glance`,
  `diagram`, `feed`, `inspect_code` et les règles pures des sous-sujets (`tickets.journey`, `tracker.passages`,
  `work.coming`, `pulls.pull_stage`…).
- **Rien n'y écrit ni n'y dessine** : `todo` ne lit que l'état et le fait `runtime.PENDING_EFFECTS` ; une attente porte
  la référence du texte qui la dit, jamais le texte.
- **Chaque geste de l'écran passe par une action de la console**, après une règle pure de qui peut le faire
  (`tracker.frames`, `tracker.settles`, `milestones.undoing`).
- **L'API dit ce que chacun a le droit d'en lire ; la console voit tout.** Chaque texte se compare au niveau que son
  contenu porte au journal.

## À qui la main (ADR 0281, 0286)

- Ce qui attend une personne, dans l'ordre où s'en occuper (`todo.ORDER`) : un effet proposé, un plan sans réponse,
  une demande d'aide, un projet arrêté, les tickets dont la main est au propriétaire, un point d'arrêt prêt…
- Une attente compte pour qui peut la régler (`todo.awaits`) : la personne nommée, sinon le propriétaire ; un accord
  n'attend que qui s'occupe d'elle. Chacune dit son geste (`todo.Gesture`).

## L'écran d'une personne (ADR 0290, 0293)

- Les gestes qui manquaient sont chacun chez leur sujet (`actions.py`, `decisions.py`, `inspect_milestones.py`,
  `inspect_tracker.py`).
- Son activité (le fil, ses exécutions et leurs pas, lus dans `runtime/traces.py`) se relit du journal, sans état de
  plus ; ce qu'un pas visait ne se dit qu'avec le droit sur les fichiers.
