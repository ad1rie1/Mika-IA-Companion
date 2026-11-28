# Le plugin `imaging` : ses dessins

Elle dessine pour sa propriétaire ou une personne authentifiée, en tête-à-tête, par la passerelle d'images.

| | |
|---|---|
| Plugin | `plugins/imaging/` (`policy.py` : qui peut demander, et le plancher) |
| Port | `ports/imaging.py` |
| Adaptateur | `adapters/imaging/` (la passerelle : `gateway.py`, un serveur local, un service hébergé) |
| Domaine | `app/domains/imaging/` (ADR 0317) |
| Décisions | 0061, 0063, 0317 |

## Les règles à ne pas casser

- **Un plancher légal vaut pour tous**, sa propriétaire comprise, et ne se règle pas (`policy.py`).
- **Ni salon ni adresse sans compte** : l'outil n'y est pas offert.
- **Le dessin est un fichier de `shares`** : `imaging.drawn` dérive de `shares.ProducedFile`, qui lui donne son
  départ, sa rétention et son oubli.

## Le parcours

- `draw` lance ; un processus génère, dépose l'image dans `shares` et la regarde.
- `show_drawing` la joint au message suivant : une réponse, ou l'initiative due.
