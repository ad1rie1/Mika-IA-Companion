# La faculté `affect` : son humeur et sa posture envers chacun

Elle n'émet aucun événement : elle réduit ceux des autres et reçoit les évaluations qu'ils déclarent. Trois échelles :
le moment, le fond de la journée, la relation (une ancre qui guérit, un attachement lent, `affect.bond`).

| | |
|---|---|
| Faculté | `faculties/affect/` |
| Contrat | `contracts/affect.py` ; les causes dans `vocab/causes.py` |
| Décisions | 0032, 0047, 0093, 0094, 0095, 0102, 0107, 0373 |

## Les règles à ne pas casser

- **Chaque cause se dit** : un code (`vocab/causes.py`) et une phrase ; une cause passée se dit au passé.
- **Triste à cause de quelqu'un n'est pas triste avec lui** : une déception lue par le modèle (`[EN_FACE: … | geste :
  décevant]`) la blesse comme des mots qui blessent.
- **L'écran montre son visage tel qu'elle le laisse voir** (masque, défense, repli), pas sa balise brute ; une défense
  n'est pas masquée deux fois.

## Envers chacun

- Les impulsions visent un point depuis le repos ; humeur et posture visent le mélange de ses facettes déclarées.
- Sa seconde facette déclarée, le prompt la dit telle quelle, comme son visage (ADR 0373) : la position mêlée de
  deux facettes contraires ne ressemble à aucune, et lui prêtait une émotion qu'elle n'avait pas déclarée.
- Ce qu'une personne lui fait vivre (ne pas répondre, un lien qui change, l'inquiétude pour elle) colore sa posture
  envers elle, toutes ses adresses réunies. Sa propriétaire la touche davantage (`social.weight`).
- Des excuses sincères (`self.touched`) pardonnent, selon la proximité.
