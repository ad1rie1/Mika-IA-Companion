# Les projets : qui peut quoi

Qui voit un projet, qui le pilote, qui reçoit ses fichiers et lit sa documentation, ce qu'elle fait des outils de ses
apps : des lignes d'accès journalisées, lues comme celles d'un service. Entrée : `docs/moteur/facultes/projects.md`.

| | |
|---|---|
| Règles | `faculties/projects/access.py` (`allowance`, `sees`, `reads`, `steering`, `keeps`, `beyond`) |
| Moteur commun | `vocab/access.py`, `vocab/rights.py` (`project_allowance`) |
| Défaut | `contracts/projects.py` (`UNSET` : un projet jamais réglé) |
| Pilotage | `faculties/projects/steer.py` (`project_steer`, la capacité `projects.steer`) |
| Console | `faculties/projects/inspect_access.py` (l'onglet « Accès », l'action `projects.acces`) |
| Décisions | 0133, 0134, 0292 |

## Les règles à ne pas casser

- **Les lignes se lisent de haut en bas, puis la ligne par défaut**, après le tableau du canal et sous le plafond de
  qui est en face. Chaque changement est journalisé (`projects.access_set`).
- **Piloter ne touche jamais le cadre.**
- **Ce qui ouvre autre chose que le projet lui-même est réservé à qui s'occupe d'elle** (ADR 0292, `keeps`,
  `beyond`) : ses lots autres que sa mémoire et le web, l'accord de ce qui sort, pour qui il est, son dépôt distant,
  la publication en issues. La garde est dans les actions (`actions.reserved_field`), pour la console comme pour l'API.
- **Qui change le cadre** : son propriétaire, ou qui s'occupe d'elle (`tracker.frames`).

## Une ligne et ce qu'elle ouvre (ADR 0133)

- Qui, par où (un canal), quand ; le voir, le piloter (lecture seule, accord du propriétaire, modification, aucun),
  ses fichiers, sa documentation, ses apps (un outil qui lit, un outil qui agit).
- Jamais réglé : toi et elle, tout ; qui l'a confié le voit, le pilote sur ton accord et en reçoit les fichiers ; les
  autres l'entendent selon sa confidentialité, en lecture seule.
- Le voir décide de « TES PROJETS » (`sees`) ; la lecture seule, du détail qu'elle en donne (`reads`).
- En modification, le geste s'écrit au nom de la personne. Sur accord, la demande est gardée (`projects.steer_asked`)
  et proposée dans la console (capacité `projects.steer`) ; le geste s'écrit une fois accepté.
