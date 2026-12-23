# Le bastion SSH : le socle

Le serveur de Mika parle SSH lui-même : il se connecte aux machines de chacun, ouvre des commandes, des shells, des
fichiers, en garde la trace et masque les secrets. Cette fiche dit le socle ; ce que Mika en fait (ses outils, ses
accords, le rebond, les procédures) a la fiche de son plugin : `docs/moteur/plugins/bastion.md`. L'API par personne
et le terminal web, leur contrat : `docs/protocole-moi/serveurs.md` et `docs/protocole-moi/serveurs/terminal.md` ; la
console (Outils › Serveurs) : `docs/console/outils/serveurs.md`.

| | |
|---|---|
| Contrat | `contracts/bastion.py` : la ligne de droits (`BastionRule`, sorte `serveurs`), le masque (`masked`, `for_model`, `StreamMask`), les commandes sensibles (`sensitive`, la liste de départ `start_of`), le réseau local (`local_reach`), les références au coffre (`references`, `placements`, `substitute_command`, `substitute`) |
| Ports | `ports/ssh.py` (route, client, connexion, shell, fichiers) ; `ports/bastion.py` (la base, ses types, ses règles pures) |
| Adaptateurs | `adapters/ssh/` : `client.py` (asyncssh), `routes.py`, `recorder.py` ; `adapters/bastion/` : la base `bastion` |
| Le coffre | la sorte « Clé SSH » et la catégorie « Serveurs » : `docs/moteur/plugins/vault.md` |
| Fiche du domaine | `app/domains/bastion/` : la base, le dossier `bastion/`, le besoin du coffre ; ses mains (`hands.py`), le registre des sessions ouvertes (`sessions.py`), ses réglages (`options.py`, `settings.py`), l'entretien ; l'API et le terminal (`api/`, sur `reach.py`), ses parts du direct (`live.py`) et des partages (`sharing.py`), sa console (`console/`) |
| Extra | `ssh` (asyncssh, bcrypt) ; sans lui, se connecter lève `SshMissing` |
| Décisions | 0228, 0308, 0311, 0316, 0329, 0331, 0332, 0333, 0334, 0392 |

## Les règles à ne pas casser

- **Une route ne porte que des octets** (ADR 0331). Le protocole se joue toujours ici ; une route a la forme
  d'asyncio (`create_connection`). « Mika relaie » en est la troisième (`relais:<n>`, ADR 0392), depuis un autre
  réseau : `docs/moteur/relais.md`.
- **La route `serveur` suit l'ADR 0228** pour une adresse publique : le nom résolu une fois, toutes ses adresses
  jugées. Le réseau local ne passe que si l'appelant le permet (`local_ok`, tiré du réglage du serveur par
  `local_reach`) : tout, le serveur compris, pour un opérateur ou une machine qu'un opérateur a ouverte ; les adresses
  privées sans le serveur lui-même (sa boucle locale, ses adresses) quand le réseau est ouvert à tous les comptes ;
  rien quand il est fermé. Le port de Mika, jamais.
- **La clé d'hôte est jugée avant l'authentification** : aucune confirmée, ou une autre, et la connexion est refusée
  avec l'empreinte vue. La base la range « à confirmer » ou « changée » ; son propriétaire confirme, jamais elle ni
  un partage (ADR 0331). Une autre adresse ou un autre port remettent ses clés à confirmer.
- **Aucun secret dans la base, un écran ou le journal du serveur** : un compte cite une entrée du coffre par son
  numéro ; tout ce qui revient d'une machine passe par le masque avant d'être gardé, enregistré ou rendu. Un repère
  d'écran porte le nom d'une entrée, jamais sa valeur. Ce qu'on tape n'est pas enregistré. asyncssh, qui journalise
  chaque commande, se tait sous WARNING (au chargement du client et dans `configure_logging`).
- **Le masque juge ce que le modèle lira** (`for_model`, ADR 0332) : ce que `visible` retire, les séquences
  d'échappement et les retours à la ligne ne coupent pas une valeur ; il cherche ses formes (brute, sans ses blancs,
  URL, base64, hex, JSON, citations du shell, échappements Go et PHP, UTF-16) en un seul automate par jeu de valeurs,
  et masque l'original. Une valeur de moins de 4 caractères (à la lecture) ne se masque pas. Les transformations
  voulues (`rev`, découpe, calcul) ne sont pas couvertes : c'est un filet contre l'accident.
- **Le masque d'un flux retient la fin d'un morceau** (ce qui pourrait commencer une valeur, un jeton, un bloc de
  clé, le dernier mot). Qui relaie un terminal, au premier silence, laisse partir ce qui ne peut plus commencer une
  valeur (`settle`) et ne vide le reste (`flush`, `Recorder.pause`) qu'après un silence plus long : une valeur qui
  arrive lentement ne passe pas en deux moitiés. La liste des valeurs se relit en cours de session.
- **Les commandes sensibles sont un filet**, pas une garantie : la vraie limite est le compte qu'on donne. Chaque
  machine part de la liste de départ du serveur (réglée par l'opérateur, la liste par défaut sinon) et son
  propriétaire y ajoute ou en retire.
- **Pas de veille, pas d'alerte** (ADR 0333) : la base tient, elle ne surveille rien. Ce qu'elle sait d'une machine
  vient de la connexion même, jamais d'une commande lancée pour le savoir : sa bannière SSH et l'adresse jointe,
  gardées une fois sa clé d'hôte confirmée (`saw_host_key`), d'où l'écran lit son système (`system_of` : la
  distribution quand la bannière la nomme, Debian ou Ubuntu ; sinon son serveur SSH).
- **Les références au coffre** (`⟦coffre:<entrée>⟧`) se remplacent au moment d'envoyer, après le niveau de Mika
  sur l'entrée, **jamais dans la ligne de commande** (ADR 0332) : un préambule lit leurs valeurs sur l'entrée
  standard, envoyées en tête, et chaque référence devient un seul mot cité, quoi que contienne la valeur
  (`substitute_command` ; le compte doit avoir un shell POSIX). Refusée avant tout (`placements`) : derrière une
  barre oblique inverse, dans un document en ligne, une valeur sur plusieurs lignes ou trop courte pour le masque,
  et une référence dans l'entrée standard d'une commande qui y lit du code (`reads_code`). Dans un fichier et en
  entrée standard, la valeur part telle quelle. Leurs valeurs rejoignent le masque de ce qui revient.

## Ce que la base garde

Les machines (routes permises, niveau de Mika, ouverture du réseau local), leurs comptes, leurs clés d'hôte, leurs
partages (Se connecter, Administrer), leurs commandes sensibles ajoutées ou retirées, les sessions et leurs commandes
(masquées, bornées ; une commande de Mika dit comment elle a été accordée : carte, procédure, 30 min), les procédures (proposées, validées par une personne ; une commande changée se revalide), les relais et leurs
mesures (gardées comme une session). Les
écrans vont sous le dossier `bastion/` (`AAAA/MM/<session>.cast.gz`, asciicast v2 compressé, relisible en cours).
`footprint` dit la place qu'elles prennent (les sessions, les écrans et leur poids), pour une personne ou pour tout
le serveur. `purge` retire les sessions et les écrans passé la garde que l'opérateur a réglée (par défaut un an après leur fin,
et 90 jours) — l'entretien la lit à chaque passage ; `forget` emporte, en une seule écriture, les
machines d'une personne et laisse ses sessions chez les autres sous « une personne oubliée » ; ses tableaux de droits
s'oublient ensuite par le port `bastion_tableaux` (`wiring.TablesForgetting`) : celui d'une machine partie s'en va,
une ligne ne la nomme plus, et part si elle ne nommait qu'elle.

## Ses mains et le registre

Les mains (`app/domains/bastion/hands.py`, `BastionHands`) sont le seul endroit où un secret s'ouvre pour une
machine : après le commit d'un acte que le plugin a jugé, elles relisent la machine, le compte et chaque référence à
son niveau, ouvrent le secret au dernier moment, choisissent la route (serveur, relais, rebond, ou la session d'une personne),
rangent la session et ses commandes masquées (la session se ferme même si son écran ne s'ouvre pas), et rendent un
`Outcome` sans jamais lever. Le client ne lit ni n'écrit qu'un fichier ordinaire, dans le délai de l'acte, et garde
le mode et le propriétaire d'un fichier réécrit ; une commande interrompue (« Couper Mika », délai) reçoit TERM puis
KILL. `masker(machine, personnes)` rend le masque de ce qu'elle relit de la base. Le registre des sessions
ouvertes (`OpenSessions`, en mémoire : `sessions.py`) tient la connexion de chaque terminal ouvert, le temps qu'il
l'est : c'est par lui seul qu'elle rebondit, qu'elle lit l'écran de la personne et tape dans son shell (ADR 0343 :
`screen`, `type`, « Tout accepter » par `trust`), et « Couper Mika » l'en retire.

## Le terminal et le direct

Le terminal web (`app/domains/bastion/api/terminal.py`) se connecte par les mêmes mains (`Hands.connect` : le secret
ouvert au nom de la personne, son usage à l'historique de l'entrée), tient sa session au registre, l'enregistre et la
ferme ; le registre des terminaux ouverts (`Terminals`, le port `bastion_terminals`) est ce que ferment le
propriétaire, un compte ou un jeton révoqué, une machine supprimée et l'arrêt du serveur (avant les mains). Au
démarrage, une session que la base dit encore ouverte se ferme : rien ne la tient plus. La base dit chacune de ses
écritures (ADR 0308) : le sujet `serveurs`, les machines touchées, poussé à leur propriétaire et à qui elles sont
partagées ; ce que Mika y demande et y fait aussi (`live.py`).

## Pour s'y brancher

- `AsyncSshClient().connect(Target, Login, route, host_key=…)` ; `connection.through("rebond:<n>")` donne la route
  d'un rebond. `Login` porte le secret le temps de la connexion : l'ouvrir du coffre au dernier moment
  (`unseal_ssh_key`, `unseal`).
- `connection.run(…, hide=valeurs)` masque, borne et rend ; `on_output` reçoit chaque morceau masqué.
- `Recorder(path, …)` : `output`, `resize`, `command`, `injected(nom, valeurs)` (le masque d'abord), `pause`, `close`.
