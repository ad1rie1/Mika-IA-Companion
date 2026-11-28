# Le plugin `camera` : ce qu'elle voit de la pièce

Quand l'image d'un appareil change, elle la fait décrire (rôle `caption`) et remarque ce qu'elle voit. `camera_look`
la fait regarder tout de suite.

| | |
|---|---|
| Plugin | `plugins/camera/` (l'outil `camera_look`) |
| Port | `ports/camera.py` (le port `camera`) |
| Adaptateur | `adapters/camera/` (le WebSocket `/ws/camera`) |
| Domaine | `app/domains/senses/` |
| Décisions | 0153 |

## Les règles à ne pas casser

- **`/ws/camera` est réservé aux opérateurs.**
- **Une image n'entre jamais dans le journal** : seulement ce qu'elle en a vu.
- **Ce qu'elle voit est personnel** : montré à ses propriétaires seulement, en privé, cité ; `camera_look` aussi.
- **Ce qu'elle voit dit aussi ce qu'il lui fait**, parmi toutes ses émotions et à sa persona, ou rien : aucune émotion
  posée d'office (ADR 0153).
