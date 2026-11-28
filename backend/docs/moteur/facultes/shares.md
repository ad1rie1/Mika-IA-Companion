# La faculté `shares` : les fichiers qu'elle envoie

Un texte qu'elle écrit en parlant, ou un fichier de l'atelier d'un projet, envoyé en privé à qui elle parle. À ne pas
confondre avec le partage d'une ressource (`app/me/sharing.py`).

| | |
|---|---|
| Faculté | `faculties/shares/` |
| Port | `ports/shares.py` (`ShareStore`) |
| Outils | `share_text`, `project_files`, `share_project_file`, `reread_sent_file` |
| Décisions | 0062, 0205 |

## Les règles à ne pas casser

- **En privé, à une personne authentifiée** ; un fichier de projet, seulement à qui a le droit de le voir.
- **Les octets restent hors du journal** ; la fiche y est (`shares.shared`, le nom en `Content`), rattachée à sa
  parole par référence. L'oubli les efface.
- Retirés à l'échéance ou au-delà d'un volume (`shares.expired`) ; un opérateur en retire un à l'unité (action
  `shares.retirer`, ADR 0205) : le même événement, ses octets s'effacent, sa ligne reste.
