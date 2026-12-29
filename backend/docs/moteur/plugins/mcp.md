# Le plugin `mcp` : les outils venus d'ailleurs

Les outils des serveurs MCP que l'opérateur branche, à une adresse ou lancés ici sous bubblewrap. Le plugin dit ce
qu'est chaque outil pour elle ; rien ici ne parle à un serveur : le port `mcp` le fait.

| | |
|---|---|
| Plugin | `plugins/mcp/` (`calls.py` : l'appel sur accord ; `prompt.py` : ce qui revient ; `files.py` : un PDF rendu tel quel) |
| Port | `ports/mcp.py` |
| Adaptateur | `adapters/mcp/` (`config.py` : `McpServer` ; `stdio.py`, sous bubblewrap ; `system.py`) |
| Domaine | `app/domains/tools/` (ce qu'un service prend dans le coffre : `vault.py`) |
| Protocole | `docs/protocole-moi.md` (§ 8) |
| Décisions | 0064, 0128, 0129, 0131, 0163, 0165, 0211, 0255, 0329, 0347, 0406 |

## Les règles à ne pas casser

- Une consultation `web.read` pendant une exploration porte une référence de document commune aux extraits
  et au lien du flux. Elle sert à compter les lectures distinctes. La référence de l'appel conserve séparément
  ses arguments, notamment la position de lecture (ADR 0406).
- **Servis tels qu'approuvés, un par un, avec leur empreinte** : un outil nouveau ou changé ne sert que sur un choix
  (`decide`) ; un outil changé est suspendu.
- **Qui peut quoi** : des lignes d'accès lues de haut en bas, comme un pare-feu, puis une ligne par défaut
  (`McpServer.access`, `access_for`, sur `vocab.access`). Un service branché est fermé tant qu'aucune ligne ne
  l'ouvre ; jamais dans un salon ni avec une inconnue.
- **Rien ne sort sur accord avant l'accord** : l'outil propose l'appel (capacité `mcp.call`) et rend la main.
- **Ce qu'il rend est une donnée venue d'ailleurs** : désamorcée, citée, portant ce qu'elle en garde
  (`ToolResult.floor`). Elle la lit entière : seule la borne de l'épisode la coupe (ADR 0163).
- **Seul un serveur du système rend un fichier** (ADR 0347) : un PDF en ressource `blob` devient un `ToolFile`, que
  `files.py` passe au prétraitement et garde comme une pièce reçue (`mcp.fetched`, réduit par `attachments`) ; elle en
  lit la fenêtre demandée. Un appel sur accord ne rend que du texte : le fichier n'y est pas gardé.
- **La demande et son échéance sont communes** avec la Forge et Teams (ADR 0211) : la part pure est dans
  `contracts/runtime.py` (`proposal_args`, `arg_int`). Chaque plugin garde son processus d'échéance, qui n'attrape
  que `Superseded` ; les phrases sont dans le bloc `approvals` de `persona/voix.yaml`.
- **Un secret peut être pris dans le coffre** (ADR 0329, `McpServer.vault`) : le jeton, un en-tête ou une variable,
  une entrée du coffre de qui a branché le service. La fiche n'en garde que la référence, choisie pour l'hôte de son
  adresse : une adresse qui mène ailleurs ne l'emporte pas (la fiche la refuse, d'où qu'on la règle). Le hub l'ouvre
  au moment de se connecter, quel que soit le niveau de Mika, si l'entrée est encore dans ce coffre et accepte le
  service (son lien, posé quand on la choisit, que le propriétaire peut retirer). Chaque connexion s'inscrit à son historique
  (`mcp:<nom>`) ; une entrée partie ou retirée fait échouer la connexion, son état le dit ; une valeur changée rouvre
  la session. Ce que le service rend (ses résultats, ses erreurs) la masque (`adapters/vault/masks.py`) : il va au
  prompt. Retirer le service le retire de ses entrées.

## L'appel

- Seule, il part dans la boucle. Sur accord, une carte va à la personne en face, à sa propriétaire ou à l'opérateur ;
  la réponse revient comme un contenu effaçable (`mcp.answered`).
- En mode pro (ADR 0165), la carte s'attend dans la boucle.
- Au travail (ADR 0255), la demande garde la cible de l'épisode (un projet, un but, une tâche) ; son issue revient
  au travail suivant sur cette cible (la section `work_services`).
