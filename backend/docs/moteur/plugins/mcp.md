# Le plugin `mcp` : les outils venus d'ailleurs

Les outils des serveurs MCP que l'opérateur branche, à une adresse ou lancés ici sous bubblewrap. Le plugin dit ce
qu'est chaque outil pour elle ; rien ici ne parle à un serveur : le port `mcp` le fait.

| | |
|---|---|
| Plugin | `plugins/mcp/` (`calls.py` : l'appel sur accord ; `prompt.py` : ce qui revient) |
| Port | `ports/mcp.py` |
| Adaptateur | `adapters/mcp/` (`config.py` : `McpServer` ; `stdio.py`, sous bubblewrap ; `system.py`) |
| Domaine | `app/domains/tools/` |
| Protocole | `docs/protocole-moi.md` (§ 8) |
| Décisions | 0064, 0128, 0129, 0131, 0163, 0165, 0211, 0255 |

## Les règles à ne pas casser

- **Servis tels qu'approuvés, un par un, avec leur empreinte** : un outil nouveau ou changé ne sert que sur un choix
  (`decide`) ; un outil changé est suspendu.
- **Qui peut quoi** : des lignes d'accès lues de haut en bas, comme un pare-feu, puis une ligne par défaut
  (`McpServer.access`, `access_for`, sur `vocab.access`). Un service branché est fermé tant qu'aucune ligne ne
  l'ouvre ; jamais dans un salon ni avec une inconnue.
- **Rien ne sort sur accord avant l'accord** : l'outil propose l'appel (capacité `mcp.call`) et rend la main.
- **Ce qu'il rend est une donnée venue d'ailleurs** : désamorcée, citée, portant ce qu'elle en garde
  (`ToolResult.floor`). Elle la lit entière : seule la borne de l'épisode la coupe (ADR 0163).
- **La demande et son échéance sont communes** avec la Forge et Teams (ADR 0211) : la part pure est dans
  `contracts/runtime.py` (`proposal_args`, `arg_int`). Chaque plugin garde son processus d'échéance, qui n'attrape
  que `Superseded` ; les phrases sont dans le bloc `approvals` de `persona/voix.yaml`.

## L'appel

- Seule, il part dans la boucle. Sur accord, une carte va à la personne en face, à sa propriétaire ou à l'opérateur ;
  la réponse revient comme un contenu effaçable (`mcp.answered`).
- En mode pro (ADR 0165), la carte s'attend dans la boucle.
- Au travail (ADR 0255), la demande garde la cible de l'épisode (un projet, un but, une tâche) ; son issue revient
  au travail suivant sur cette cible (la section `work_services`).
