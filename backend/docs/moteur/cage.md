# La cage : ce qui tourne hors de son processus

L'atelier d'un projet, l'établi de chaque personne, les apps de la Forge et les serveurs MCP lancés ici tournent sous
bubblewrap.

| | |
|---|---|
| Cage | `adapters/cage.py` (les lignes de commande, le réseau à part, `read_only`, `exec_lock`) |
| Qui s'en sert | `adapters/workshop/` (et `adapters/bench/`, qui s'appuie sur lui), `adapters/forge/`, `adapters/mcp/stdio.py` |
| Adresses | `adapters/addresses.py` |
| Décisions | 0039, 0228, 0260, 0335, 0398 |

## Les règles à ne pas casser

- **Sans repli** : sans bubblewrap, ou sans `pasta` pour le réseau, rien ne se lance. Tout est délié, aucune
  capacité, `--disable-userns`, l'environnement reconstruit.
- **Le réseau, selon ce qui tourne** : ce que le modèle lance dans l'atelier n'en a pas, sauf une commande réseau
  approuvée (`ws_network`, `bench_network`), qui reçoit un réseau à part (pasta), jamais celui de l'hôte ; les git de l'atelier
  lui-même (pousser, récupérer vers l'adresse réglée) passent par celui de l'hôte ; une app de la Forge n'en a
  jamais, l'hôte fait ses requêtes (`api.http`) ; un serveur MCP n'en a pas, ou un réseau à part si sa fiche le
  déclare (`McpServer.network`).
- **Tout est borné** (mémoire, CPU, fichiers, sortie, processus : `few`) ; un délai se tient en tuant le processus. Le
  `/tmp` d'une app est en mémoire, et borné lui aussi.
- **Internet seulement, vérifié à chaque saut** (ADR 0228), pour ce que le modèle, une app ou un serveur MCP fait
  joindre : ni la machine ni le réseau local, même déguisés en
  IPv6. La règle d'`adapters/addresses.py` vaut aussi pour les flux et les serveurs que fait joindre `/api/moi`.
- **Un projet lu se voit en lecture seule** sous `liens/<n>/` (ADR 0260), jamais pour une commande réseau.
- **Le verrou d'exécution** (`exec_lock`, l'établi, ADR 0335) : une règle Landlock posée dans la cage avant la
  commande ; seuls les programmes du système s'exécutent, rien du dossier, même rendu exécutable. Sans Landlock, rien
  ne se lance là où il est demandé.

L'atelier : `docs/moteur/facultes/projects/atelier.md` ; l'établi : `docs/moteur/plugins/bench.md` ; les apps :
`docs/moteur/plugins/forge.md`.
