# « Mika relaie » : les relais

Un relais est un programme posé sur une machine d'un autre réseau (`services/mika-relaie/`, en Go). Il se branche de
lui-même au serveur et lui prête trois gestes depuis ce réseau : ouvrir une connexion TCP (la route `relais:<n>` d'une
machine du bastion, ou un échange de Mika avec un appareil), pinger, scanner. Les décisions : ADR 0392, et 0395 pour les
échanges. Le lancer, le construire :
`services/mika-relaie/README.md`. Le socle du bastion : `docs/moteur/bastion.md`.

| | |
|---|---|
| Port | `ports/relays.py` : `Relay`, `Measure`, ce qui se demande (`ping_targets`, `scan_targets`, `scan_ports`), par où joindre une machine (`way_to`) ; `ports/exchanges.py` : un échange (`Ask`, `Said`), jugé (`http_ask`, `talk_ask`), ce qu'elle fait seule (`alone_may`) |
| La base | `adapters/bastion/relays.py` (`RelayPart`, une part de `BastionStore`) : les relais, l'empreinte de leur clé, leurs mesures |
| Le fil | `adapters/ssh/relay.py` : `RelayLink` (les trames), `RelayTransport` (une connexion, vue d'asyncio), `RelayRoute` ; `adapters/ssh/exchange.py` : TLS, HTTP et telnet sur cette connexion |
| Le domaine | `app/domains/bastion/relays.py` (qui est branché), `relay_door.py` (la porte `/api/relais`), `relay_kit.py` (le zip à télécharger), `exchanges.py` (un échange, après le commit), `cli.py` (`mika relais`), ses pages de console (`docs/console/outils/serveurs.md`) ; ce qu'une personne en voit : `docs/protocole-moi/serveurs/relais.md` |
| Mika | `plugins/bastion/relays.py` (`relay_ping`, `relay_scan`, la capacité `bastion.measure`), `exchanges.py` (`relay_http`, `relay_talk`, la capacité `bastion.exchange`), `measures.py` et `exchange_words.py` (leurs mots), `inspect_relays.py` (ses vues, les gestes de l'opérateur) |

## Les règles à ne pas casser

- **Une route ne porte que des octets.** SSH se joue dans le serveur, sa clé d'hôte y est jugée : un relais menteur
  peut couper une connexion, pas la lire. `RelayTransport` a la forme d'un transport d'asyncio ; asyncssh ne voit pas
  la différence.
- **Un fil lent ne retient pas les autres.** Chaque sens d'une connexion a son crédit : on n'envoie que ce que l'autre
  bout a dit pouvoir recevoir. Une connexion qui ne se lit plus s'arrête seule.
- **La clé** passe dans l'en-tête `Authorization`, jamais dans l'adresse. La base n'en a que l'empreinte ; retirée ou
  changée, l'écriture validée ferme le fil (`Relays.watch`).
- **Le zip porte la clé** : il ne se fait qu'au moment où elle est tirée. Ce qui l'empêcherait (le programme pas
  construit, une adresse où la clé passerait en clair) se vérifie avant de déclarer le relais ou de changer sa clé
  (`ready`). Les programmes viennent du dossier `dist` de `services/mika-relaie/`, à construire sur le serveur ou à y copier. Le nom
  du fichier lu à côté du programme est écrit des deux côtés (`CONFIG`, `main.go::besideName`).
- **Un relais, un fil** : le dernier branché garde la place. L'autre reçoit 4409 et s'arrête, sinon les deux se
  chasseraient sans fin.
- **Une mesure s'inscrit avant de partir** et se ferme toujours : ce qui a répondu, ou pourquoi rien. Celles restées
  ouvertes se ferment au démarrage (`close_stale`).
- **Ce qu'un relais rend n'est pas sûr** : caractères imprimables, bornés, à l'entrée de la base ; inertes et masqués
  quand elle les lit.
- **Un échange se juge deux fois** (ADR 0395), quand elle le demande et au moment de partir. Sans carte, il ne fait que
  lire, et l'adresse jointe, celle que dit `opened`, doit être de ce réseau : sinon la connexion se ferme avant le
  premier octet. Un secret s'ouvre dans `app/domains/bastion/exchanges.py`, après cela.
- **Un certificat refusé ne reçoit rien** : il est jugé pendant la poignée de main, la requête ne part qu'ensuite. Seule
  son empreinte l'ouvre ; rien n'éteint la vérification.
- **Une réponse a trois bornes** : ce qu'on en lit (décompressé compris), ce que la base en garde, ce qu'elle en voit.
- **Le réseau local du serveur ne le concerne pas** : `local_ok` ne vaut que pour la route serveur.

## Le protocole

Une WebSocket sortante vers `/api/relais`, avec `Authorization: Bearer mkr_…`, sans compression ; une trame pèse 1 Mio
au plus. Une trame de texte est un objet JSON (`type`), une trame binaire porte les octets d'une connexion : son
numéro sur quatre octets (grand-boutiste), puis 32 Kio au plus. Les numéros sont donnés par le serveur.

| Sens | Trame | Ce qu'elle dit |
|---|---|---|
| relais → | `hello {version, hostname, system, networks}` | la première, dans les 10 s : qui il est, ses réseaux |
| ← serveur | `welcome {name, language}` | admis ; le programme garde alors son adresse et sa clé |
| ← serveur | `open {id, host, port}` | ouvrir une connexion TCP |
| relais → | `opened {id, host}` ou `failed {id, why}` | l'adresse jointe (`ip:port`), ou pourquoi pas |
| les deux | `credit {id, bytes}` | encore tant d'octets possibles (256 Kio au départ, dans chaque sens) |
| les deux | `close {id}` ; `abort` | plus rien à dire ; le serveur coupe net |
| ← serveur | `ping {id, hosts, count}`, `scan {id, hosts, ports}` | mesurer |
| relais → | `ping {id, host, address, sent, received, min_ms, avg_ms, max_ms, method, why}` | un hôte pingé |
| relais → | `host {id, address, name, mac, ms, method, ports: [{port, banner}]}` | un appareil trouvé |
| relais → | `done {id, tried, why}` | la mesure est finie (`busy` : trop de mesures ; `timeout`) |
| ← serveur | `stop {id}` | arrêter la mesure |

`why` d'une connexion : `refused` (trop de connexions), `unknown_host`, `closed_port`, `timeout`, `unreachable`.
`method` d'un hôte : `icmp`, `arp`, `tcp:<port>`. `arp` : muet, il vient seulement de donner son adresse matérielle
(`ms` vaut 0). Une adresse que le système connaissait d'avance ne prouve rien : le relais attend qu'il la redemande.

| Code | Le serveur ferme parce que | Le programme |
|---|---|---|
| 4401 | clé inconnue, retirée ou changée | s'arrête |
| 4403 | http hors du réseau local | s'arrête |
| 4409 | la même clé vient de se brancher ailleurs | s'arrête |
| 4400, 4408 | une trame illisible, une présentation trop tardive | réessaie |
| 4429 | trop d'échecs de cette adresse | réessaie |
| 1008 | une origine : une page web n'a rien à y faire | |
| 1001 | le serveur s'arrête | réessaie |

Il réessaie de plus en plus tard, une minute au plus. Un battement toutes les 20 s garde le fil ouvert à travers les
box et les mandataires.
