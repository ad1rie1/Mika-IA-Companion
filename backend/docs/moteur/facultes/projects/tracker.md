# Les projets : le registre et le parcours d'un ticket

Ce qui se suit en série se tient dans le journal : la liste `tickets`, d'office, et des listes de suivi. Un ticket
suit un parcours dont l'étape se déduit de ses faits. Entrée : `docs/moteur/facultes/projects.md`.

| | |
|---|---|
| Registre | `faculties/projects/tracker.py` (`projects.list_set`, `item_added`, `item_changed`, `item_noted`, la projection) |
| Ses outils | `faculties/projects/tracker_tools.py` (`items_*` en exécution ; `project_items`, `project_item` en conversation, une opération ou plusieurs) |
| Parcours | `faculties/projects/tickets.py` (`stage`, `hand`) : pur ; `faculties/projects/triage.py` (`ticket_step`, le processus `projects.tickets`) |
| Console | `faculties/projects/inspect_tracker.py` (les onglets « Tickets » et « Suivi ») |
| Décisions | 0268, 0270, 0272, 0274, 0280, 0348 |

## Les règles à ne pas casser

- **Une étape se déduit, elle ne s'écrit pas** : `tickets.stage` la tire des faits du ticket, en un seul endroit ;
  `tickets.hand` dit à qui est la main.
- **Un seul endroit écrit un ajout** (`tracker.adding`, sous une clé de dédoublonnage), **un seul une validation**
  (`tracker.validating`). Le réducteur et la projection appliquent les mêmes règles pures.
- **Un changement dit le statut que voyait qui l'écrit** : il ne vaut que si l'élément l'a encore.
- **L'état reste borné** (`Project.board`) ; le reste se lit dans la projection (`tracker.Items`).
- **Un élément garde le niveau de ses textes** (ADR 0272) : ils ne se disent qu'à qui entend ce niveau, et ce qui
  s'écrit ensuite sur lui en hérite, avec ses sujets.
- **Une validation nomme le plan lu** et ne vaut que si c'est encore le sien ; par elle, seulement pour un petit
  ticket qui n'a jamais dépassé sa borne (`tickets.self_validates`).
- **L'oubli d'une personne** vide les textes des éléments qui la concernent ; l'élément et son statut restent.
- **Un lot ne cache pas un refus** (ADR 0348) : `project_item` prend plusieurs opérations sur un même projet ;
  chacune relit le projet et les droits de la personne en face, passe par les gardes d'un appel simple, et la
  réponse dit pour chacune « fait » ou « pas fait » et pourquoi. Un refus n'arrête ni n'annule les autres.

## Le parcours (ADR 0270, 0274, 0280)

- Proposé, non lu, en analyse, en attente de décision, en attente de validation, validé ; sur un projet au flux `pr`,
  en attente de PR puis PR prête ; traité, écarté.
- En exécution, `ticket_step` le prend, pose sa question, écrit son plan, y répond et le ferme, ou propose de
  l'écarter. Le propriétaire valide ou refuse le plan ; la validation fait naître un objectif ponctuel tiré du plan.
- Le processus `projects.tickets` fait naître une fois par projet le constant « Traiter les tickets »
  (`item:tickets`) au premier ticket dont elle a la main, et suit l'objectif né d'un ticket (abouti, bloqué, retiré).
  Un objectif dont le ticket attend le propriétaire ne part pas (`rhythm.held_back`).
- Sur un projet qui ne fait valider que ce qui n'est pas petit (action `tickets_regler`), un ticket pris comme petit
  est validé par elle ; à chaque compte rendu, `triage.small_gate` mesure ce qu'elle a enregistré
  (`tickets.oversize`) : au-delà de la borne, le « fait » ne s'écrit pas et seul le propriétaire valide.
- Un élément qui bouge par un autre qu'elle éveille l'objectif qui attend sa liste (`item:<liste>`). L'exécution lit
  le registre dans `project_items` et `project_tickets`, ce qu'une personne y a écrit cité comme une donnée.
