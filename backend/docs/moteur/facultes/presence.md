# La faculté `presence` : qui est là

Les connexions vivantes, et qui est en train de lui écrire.

| | |
|---|---|
| Faculté | `faculties/presence/` |
| Contrat | `contracts/presence.py` |
| Lue par | `app/composition.py` (l'attente d'une réponse), `faculties/agency/` (les initiatives) |

## Les règles à ne pas casser

- **Volatile** : sa tranche ne se rejoue pas du journal, les adaptateurs la reconstruisent au démarrage. Rien de ce qui
  doit durer n'y vit.
- **On ne répond pas à la moitié d'une pensée.** Tant qu'une personne écrit (le fait `presence.composing`, borné dans
  le temps), la réponse à son message d'avant attend la suite, et aucune initiative ne part vers elle.
