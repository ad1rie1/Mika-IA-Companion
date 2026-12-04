# § 17. Serveurs : le terminal

Un WebSocket, `/api/moi/serveurs/terminal` : une session SSH par connexion, un onglet du client (ADR 0331, 0333,
0334). Le code fait foi dans `app/domains/bastion/api/terminal.py`. Les routes, les droits : `docs/protocole-moi/serveurs.md`.

**Pourquoi un WebSocket à lui.** Un terminal est un flux d'octets interactif, par onglet : sur la connexion du chat
(`/ws`), un écran bavard retarderait ses trames, et fermer l'onglet ne fermerait pas la session. Il est sous
`/api/moi` parce que le domaine du bastion porte ses routes (ADR 0310).

## Se connecter

- Un navigateur, par sa session (cookie) et une `Origin` du client web ; le téléphone, par son jeton (`Authorization:
  Bearer mw_…`, sans `Origin`). Un autre client natif n'ouvre pas de terminal. Une origine étrangère : fermée (1008) ;
  personne, ou un cookie sans `Origin` (il ne vient pas d'un navigateur) : fermée (4401).
- **Jamais en clair sur Internet.** En `ws://` hors de la boucle locale et du réseau local, le serveur refuse avant
  d'accepter : **403** `{"error", "code": "insecure_transport"}` (un serveur sans réponse de refus ferme en 4403).
- Au plus huit terminaux par personne (`trop`) : la place se prend dès la connexion, ceux qui s'ouvrent encore
  compris. Le premier geste arrive dans les 30 s ; pendant qu'une connexion SSH se fait, ses trames attendent dans une
  file bornée (pleine, le serveur cesse de lire).

## Ce que le client envoie

| Trame | Ce qu'elle fait |
|---|---|
| `open` | `machine`, `account` (un de tes comptes ; seul, il peut manquer), `route` (vide : la route serveur), `cols`, `rows` |
| `host_key` | `machine`, `fingerprint` : confirmer la clé d'hôte montrée, telle quelle |
| `input` | `data` : ce que tu tapes, tel quel (jamais gardé) |
| `resize` | `cols`, `rows` (500 × 300 au plus) |
| `entries` | demander les entrées du coffre que tu peux injecter |
| `inject` | `entry` : le serveur tape sa valeur (sans Entrée) |
| `mika` | `cut` : vrai, « Couper Mika » ; faux, la lui rendre |
| `close` | fermer la session |

## Ce que le serveur envoie

- **`host_key`** : la clé d'hôte est inconnue ou a changé — `machine`, `state` et `state_label`, `algorithm`,
  `fingerprint` (celle vue), `expected` (la confirmée, quand elle a changé), `can_confirm`, `owner` (`{key, name}`).
  Son propriétaire seul la confirme (`host_key`, ADR 0331 : ses secrets ne partent que vers l'hôte qu'il a confirmé) ;
  rien ne va plus loin d'ici là (5 min). Pour un partage, `error` `cle_inconnue` ou `cle_changee` : « à confirmer
  par » lui.
- **`ready`** : la session est ouverte — `session`, `machine`, `account` (`id`, `user`), `route`, `via` (la machine du
  rebond), `cols`, `rows`, `host_key`, `mika` (`level`, `level_label`, `cut`).
- **`output`** : `data`, ce que la machine affiche, masqué (les secrets de ses comptes, les valeurs injectées).
- **`entries`** : `items` (`id`, `name`, `kind`, `kind_label`, `login`, `mine`, `owner`) — les tiennes et celles qu'on
  te partage pour t'en servir, un identifiant ou une clé d'API ; jamais une valeur.
- **`injected`** : `entry`, `name` : la valeur est partie. Elle ne passe jamais par le client ; son écho est masqué,
  l'enregistrement n'en garde que le nom.
- **`panel`** : `line`, ce que Mika fait sur cette session (son rebond) — `session` (la sienne), `machine`, `command`,
  `text`, `done`, `exit_status`, `output` (la fin, masquée), `grant` (`trente` : pendant 30 min accordées ; `carte`,
  `procedure`).
- **`accords`** : `items`, ses demandes d'accord qui passent par cette session (la forme de `GET …/accords`) ; envoyée
  à l'ouverture puis à chaque changement. On décide par `POST …/accords/<id>/decider`, ou dans le chat.
- **`mika`** : `level`, `level_label`, `cut`, après « Couper Mika ».
- **`error`** : `code`, `message` — `machine` (pas à toi), `compte`, `route` (une route refusée, le réseau local, un
  rebond sans compte), `cle_inconnue`, `cle_changee`, `injoignable`, `authentification`, `ssh_absent`, `trop`,
  `illisible` (la première trame n'ouvre rien), `entree` (elle ne s'injecte pas), `empreinte` (pas celle montrée),
  `absent` (les serveurs ne sont pas branchés). Avant `ready`, la connexion se ferme ensuite.
- **`closed`** : `session`, `reason` (`fin du shell`, `terminal fermé`, la raison du propriétaire, `compte
  déconnecté`, `jeton révoqué`, `machine supprimée`, `accès retiré`, `réseau local refermé`, `serveur arrêté`), `by`
  (`{key, name}` : qui l'a fermée, si ce n'est pas toi), `exit_status`. Puis la connexion se ferme (1000).

## Les règles à ne pas casser

- **L'écran s'enregistre, les frappes jamais.** Une commande se repère quand la ligne tapée revient à l'écran : rangée
  (`reperee`), masquée, marquée dans l'enregistrement ; rien sans écho (un mot de passe), rien dans l'écran alterné.
- **Mika et la session.** Tant qu'elle est ouverte, la session est tenue au registre des sessions ouvertes : Mika peut
  y rebondir selon son niveau sur la machine (ADR 0333) ; chaque commande paraît au panneau et en repère à l'écran.
  « Couper Mika » la lui retire et refuse ce qu'elle attendait par là ; la fermeture aussi.
- **Fermer** : le shell qui finit, `close`, le client parti, le propriétaire (`POST …/sessions/<s>/fermer`), un compte
  déconnecté, une session web expirée ou un jeton révoqué, la machine supprimée, l'accès qui tombe (un partage ou un
  compte retiré, le réseau local refermé), l'arrêt du serveur. L'accès se revérifie à chaque écriture de la base du
  bastion (l'API, la console, Mika), et la session web ou le jeton toutes les 10 s. La base la dit fermée (ses codes,
  qui, pourquoi) ; une session restée ouverte au démarrage se ferme.
