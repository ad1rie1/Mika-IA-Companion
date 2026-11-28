# Les projets : sa documentation

Un espace à part de l'atelier : des pages en Markdown rangées en dossiers, et des images. Enregistrer une page n'est
pas un commit. Entrée : `docs/moteur/facultes/projects.md`.

| | |
|---|---|
| Module | `faculties/projects/docs.py` (les règles, les événements `projects.doc_*`, la projection) |
| Ses outils | `faculties/projects/docs_tools.py` (`doc_list`, `doc_read`, `doc_search`, `doc_write`, la section `project_docs`) |
| Console | `faculties/projects/inspect_docs.py` |
| Pour une personne | `app/domains/projects/api/docs.py` ; par MCP, `app/domains/projects/docs_mcp.py` (`/mcp/moi`) |
| Décisions | 0289 |

## Les règles à ne pas casser

- **Rien ne s'écrase** : une écriture nomme la version lue et ne vaut que si la page y est encore (`docs.stepped`, la
  même règle pour le réducteur et la projection).
- **Fermée par défaut** : la lire demande la colonne « documentation » d'une ligne d'accès ou d'un lien ; l'écrire, en
  plus, le pilotage en modification. Les mêmes droits en exécution, à l'écran et par MCP.
- **Le texte d'une page lui revient cité, comme une donnée.**
- **L'état reste borné** (`Project.docs`) ; le texte d'une version se relit dans les contenus du journal, les octets
  des images sont au port `project_docs`.
