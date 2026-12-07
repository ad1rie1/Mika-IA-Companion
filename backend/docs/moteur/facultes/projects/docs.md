# Les projets : sa documentation

Un espace à part de l'atelier : des pages en Markdown rangées en dossiers, et des images. Enregistrer une page n'est
pas un commit. Entrée : `docs/moteur/facultes/projects.md`.

| | |
|---|---|
| Module | `faculties/projects/docs.py` (les règles, les événements `projects.doc_*`, la projection) |
| Ses outils | `faculties/projects/docs_tools.py` (`doc_list`, `doc_read`, `doc_search`, `doc_write`, `doc_move`, `doc_remove`, la section `project_docs`) |
| Console | `faculties/projects/inspect_docs.py` |
| Pour une personne | `app/domains/projects/api/docs.py` ; par MCP, `app/domains/projects/docs_mcp.py` (`/mcp/moi`) |
| Décisions | 0289, 0348 |

## Les règles à ne pas casser

- **Rien ne s'écrase** : une écriture nomme la version lue et ne vaut que si la page y est encore (`docs.stepped`, la
  même règle pour le réducteur et la projection). Un retrait peut la nommer aussi (`docs.removable`) : le sien la
  nomme toujours, et une version écrite depuis ne part pas avec lui ; celui de l'écran et de la console vaut sans
  condition.
- **Ce qu'une personne a écrit ne se perd pas par elle** (ADR 0348) : écrire garde l'ancienne version, déplacer se
  défait, mais retirer emporte les versions. Elle ne retire donc qu'une page dont toutes les versions gardées sont
  d'elle ; une page où une personne a écrit, elle la déplace.
- **Fermée par défaut** : la lire demande la colonne « documentation » d'une ligne d'accès ou d'un lien ; l'écrire, en
  plus, le pilotage en modification. Les mêmes droits en exécution, à l'écran et par MCP.
- **Le texte d'une page lui revient cité, comme une donnée.**
- **L'état reste borné** (`Project.docs`) ; le texte d'une version se relit dans les contenus du journal, les octets
  des images sont au port `project_docs`.
