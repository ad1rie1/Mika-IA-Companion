# Les projets : les déclencheurs d'un objectif constant

Un objectif constant devient dû par un événement, pas seulement par sa cadence. Entrée :
`docs/moteur/facultes/projects.md`.

| | |
|---|---|
| Grammaire | `faculties/projects/triggers.py` (`SORTS`, `parse`, `refusal`) : pure |
| Jugement | `faculties/projects/tend.py` (le processus `projects.stirs`), l'événement `projects.stirred` |
| Échéance | `faculties/projects/rhythm.py` (`due_at`, `fallback_due`) |
| Décisions | 0265, 0268, 0271, 0272, 0280 |

## Les règles à ne pas casser

- **`SORTS` est le seul endroit qui dit les sortes connues** : en ajouter une, c'est y ajouter une ligne.
- **Les réducteurs ne jugent aucun droit** : ils notent ce qui arrive quand un objectif l'attend ; `projects.stirs`
  le juge devant ce qu'elle vit et l'écrit.
- **Entre projets, un déclenchement passe par le lien**, qui doit donner au moins les comptes rendus du projet lu ; un
  lien suspendu ne déclenche rien, ni alors ni plus tard. Jamais le projet lui-même : pas de boucle.
- **`project:<n>:commit` suit la base** que voit un lecteur, jamais le commit d'une branche de travail.

## Les sortes et le départ

- `project:<n>:commit`, `project:<n>:done`, `app:<nom>` (`forge.signaled`, `forge.raised`), `item:<liste>` (ce qui bouge
  dans le registre par un autre qu'elle), `wake:<nom>` (un réveil par API). Une cause ne se déclare pas : `ask:<n>`,
  la fermeture d'une demande à un autre projet.
- L'objectif garde ses causes ; un déclenchement attend que le travail se pose, si bien que des commits de suite ne
  font qu'un passage. L'agenda, la plage et les plafonds du projet valent toujours ; une exécution qui n'a pas eu lieu
  rend ses causes.
- Un constant sans cadence ne passe que sur événement, sauf celui qui attend `item:tickets` tant qu'un ticket a la
  main chez elle (`rhythm.fallback_due`). L'exécution lit ce qui l'amène dans `project_stirs`.
