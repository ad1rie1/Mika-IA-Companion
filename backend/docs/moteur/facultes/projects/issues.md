# Les projets : les issues, reflet des tickets

Un projet qui a un dépôt distant reflète ses tickets en issues chez l'hôte, et ce qui y arrive revient en tickets
proposés. Le ticket du moteur fait foi. Entrée : `docs/moteur/facultes/projects.md`.

| | |
|---|---|
| Module | `faculties/projects/issues.py` (les capacités `projects.issue`, `projects.issue_state`, `projects.issue_note`, la demande `projects.issue_asked`, le processus `projects.issues`, l'outil `ticket_publish`) |
| Console | `faculties/projects/inspect_issues.py` |
| Décisions | 0275, 0278 |

## Les règles à ne pas casser

- **Ce qui part est une capacité dont les arguments ne portent que des numéros** : le texte se compose de la
  projection à l'aperçu et au départ (`issues.compose`), et l'accord l'épingle.
- **Ce qui ne part jamais sans accord**, quel que soit le réglage (`issues.reasons`) : un ticket au-dessus du niveau du
  projet, ouvert par un autre projet, d'un projet aux sujets hérités, ouvert par elle, ou qui nomme une personne du
  projet ; toute note qu'elle choisit elle-même.
- **Un ticket ne se publie qu'une fois** : l'issue porte un repère (`issues.ticket_mark`), et le ticket reçoit son
  numéro à sa lecture.
- **Ce qui vient de l'hôte est la donnée d'un inconnu** : ça ne lève aucune question, ne valide rien, n'éveille aucun
  objectif.
- **Le fil ne part pas** : seule une note choisie, qui dit dans son texte qui l'a écrite (`issues.note_body`).

## Aller et retour (ADR 0275, 0278)

- `Project.issues` : `never`, `ask` (le défaut) ou `always` ; en `always`, seuls partent d'eux-mêmes les tickets
  ouverts par une personne, sans nom de personne du projet.
- Le processus `projects.issues` relit les issues : une issue sans repère entre comme un ticket « proposé », en nombre
  borné ; un commentaire entre dans le fil de son ticket, une seule fois.
- Les fermetures se suivent dans les deux sens (`issues.verdict`) ; si les deux ont changé, le dernier changement
  l'emporte, et une note du fil le dit.
- Fermée chez l'hôte, l'issue ferme le ticket : traité, ou écarté si l'hôte la dit « non prévue » (`Issue.dropped`,
  que tout adaptateur de `RepoHost` remplit) ou si le ticket était encore proposé ; rouverte, elle le rouvre, proposé
  de nouveau s'il venait de l'hôte.
