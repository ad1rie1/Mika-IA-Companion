# Le plugin `web` : chercher et lire des pages

Un plugin système sans outil à lui : actif, il apporte au client MCP son propre serveur (`server.py`), dont les
outils (`mcp_web_search`, `mcp_web_read`…) sont approuvés d'office.

| | |
|---|---|
| Plugin | `plugins/web/` |
| Adaptateur | `adapters/mcp/system.py` |
| Domaine | `app/domains/tools/` (`system.py` : ses lignes d'accès par défaut) |
| Décisions | 0066, 0131, 0160, 0347 |

## Les règles à ne pas casser

- **Le module ne parle à aucun serveur** : il dit ce que ses paramètres veulent ; la composition le donne au client.
- **Une seule définition des outils** pour ce qui est annoncé et ce que le serveur liste : l'accord d'office porte
  exactement sur ce qu'il dira.
- **Dans la cage, réseau isolé** : Internet, jamais cette machine ni le réseau local. Ses outils passent par les gardes
  de tout outil venu d'ailleurs (`docs/moteur/plugins/mcp.md`).
- **Ses bornes se règlent dans les paramètres du plugin**, jamais dans Ses outils › Paramètres.
- **Un PDF, le serveur le rend tel quel** (ADR 0347) : il n'en lit rien (la bibliothèque standard seule). `read` rend
  ses octets, une ressource MCP bornée à la taille que l'extraction de Mika accepte, et la fenêtre demandée dans son
  `_meta` ; le plugin `mcp` en extrait le texte et le garde comme une pièce reçue (`docs/moteur/plugins/mcp.md`).
  Tout autre binaire reste refusé.
