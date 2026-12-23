# L'écran Serveurs : tes machines, où Mika peut aller

Tes machines et celles qu'on te partage (ADR 0331–0334) : les déclarer, s'y connecter depuis le navigateur sans taper
de mot de passe (le serveur de Mika s'y connecte pour toi), relire chaque session, valider ce que Mika propose. Trois
onglets : Machines (la liste, « À voir », la fiche d'une machine), Sessions (et le lecteur), Terminal.

| | |
|---|---|
| Code | `src/screens/serveurs/` : `index.ts` (la route, les lectures, le direct, les gestes), `view.ts` (le dessin, pur), `words.ts` (mots et routes, pur), `terminal.ts` (un onglet, un WebSocket), `player.ts` (le lecteur), `xterm.ts` (xterm.js, chargé à part), `dialogs.ts` (les fenêtres), `settings.ts` (Paramètres › Serveurs), `chat.ts` (le chat) |
| Le chat du terminal | `strand.ts` (trames, citation, invite de mot de passe, pur), `strandView.ts` (le dessin, pur), `strandPanel.ts` (le fil de chaque machine), `strand.test.ts`, `strandPanel.test.ts` |
| API | `src/api/servers.ts` ; les clés SSH, `src/api/vault.ts` |
| Protocole | `backend/docs/protocole-moi/serveurs.md` (§ 17), le terminal : `backend/docs/protocole-moi/serveurs/terminal.md` |
| Le moteur | `backend/docs/moteur/bastion.md`, `backend/docs/moteur/plugins/bastion.md` |
| Maquette | `maquette/ecrans/serveurs.js`, `serveurs-terminal.js`, `serveurs-terminal-chat.js`, `serveurs-ailleurs.js`, `serveurs.css` |
| Styles | `src/styles/ecrans/serveurs.css` ; le chat du terminal, `serveurs-chat.css` |
| Décisions | 0308, 0331, 0332, 0333, 0334, 0343, 0392 |

## Les règles à ne pas casser

- **Aucun secret ne passe par le navigateur.** Un compte nomme son entrée du coffre ; « Injecter » demande au serveur de
  taper la valeur dans la session (la trame ne porte que le numéro de l'entrée) ; une clé SSH générée ou importée est
  scellée au coffre, la page n'en garde rien (le champ de la clé privée, et la phrase de passe d'une clé générée,
  s'effacent à la fermeture de la fenêtre).
- **Les frappes partent telles quelles et ne sont gardées nulle part** ; l'écran enregistré est ce que la machine a
  renvoyé, masqué par le serveur.
- **Le terminal exige https, ou le réseau local.** Le résumé le dit d'avance (`secure`) : la liste porte un bandeau, et
  « Se connecter » le redit au lieu d'ouvrir. Un refus du serveur (403 `insecure_transport`, que le navigateur voit
  comme une fermeture 1006) se dit en mots dans la bande de l'onglet.
- **Seul le propriétaire de la machine décide d'une demande de Mika.** « Accorder 30 min » ne paraît que si la demande
  le propose (`choices`) : jamais sur une commande sensible (ADR 0333). « Tout accepter » du chat ne la décide jamais.
- **Une session ouverte d'une autre personne se relit jusqu'à sa dernière minute enregistrée** (ADR 0334), sur ta
  machine ; tu peux la fermer, elle le voit. Pas de regard en direct.
- **Le rose n'est qu'à Mika** : son niveau, ses sessions, ses rebonds, ses propositions, la ligne qu'elle tape.
- **Dans le chat du terminal, seuls les boutons de sa carte décident** (ADR 0343) : un « oui » tapé dans le fil ne vaut
  pas accord, une commande sensible attend sa carte même en « Tout accepter ». Elle ne tape jamais un secret : quand ton
  shell demande un mot de passe pendant sa commande, l'injecter est ton geste.
- **Un message du panneau porte la session de son onglet** (`terminal`, ADR 0343) : elle n'a prise que sur elle, et
  l'état de chaque onglet (ses cartes, son attente, « Tout accepter ») est le sien. Une session fermée n'en donne aucune.
- **Injecter d'un clic, seulement pour le `sudo` de sa commande** : sa commande commence par `sudo` et la ligne est
  l'invite `[sudo]` du compte de la session ; l'entrée, la seule dont l'identifiant est ce compte, jamais « la seule du
  coffre ». Toute autre invite (un `ssh` vers ailleurs, un `read -p`) : la ligne telle quelle et sa commande, le menu
  Injecter, sans bouton primaire. Injecté (sans Entrée) : « appuie sur Entrée », plus d'Injecter jusqu'à la sortie
  suivante.

## Les routes

- `#serveurs/machines[/<n>[/<onglet>[/<procédure>]]]` : l'onglet `apercu` (par défaut), `sessions`, `procedures`,
  `acces` ; `#serveurs/sessions[/<s>[/<seconde>|/t<instant>]]`, le lecteur (une commande trouvée l'ouvre à son
  instant, un peu avant) ; `#serveurs/terminal[/<n>[/<k>]]`, le k-ième terminal ouvert sur la machine n
  (`words.ts::readRoute`). Une machine sans terminal ouvert en ouvre un, comme la maquette.
- Après le Coffre dans la barre du haut ; sur un téléphone, sous « Plus ».

## Ce qui s'y fait

- **Machines** : la liste (son adresse et son système tels que sa dernière connexion les a dits — rien n'y est lancé
  pour le savoir —, qui y est connecté, la dernière session, ses procédures, le niveau de Mika, l'accès et, sur les
  tiennes, à qui tu la partages),
  filtrée et cherchée ici ; « À voir » : un accord qui attend (vers le terminal s'il passe par ta session, sinon le
  chat), une procédure proposée, une clé d'hôte à confirmer. Déclarer une machine : ses comptes (une entrée du coffre,
  « réservé aux personnes »), ses routes (par le serveur, rebond par une de tes machines, par un de tes relais), le
  niveau de Mika ; une
  adresse locale prévient selon le réglage de l'opérateur (`local`).
- **La fiche** : Aperçu (ce qu'elle propose, la clé d'hôte, les sessions ouvertes, « Ce qui s'y passe » commande par
  commande), Sessions (la liste par jour, le filtre « qui », la recherche dans les commandes gardées), Procédures (les
  valider — sur l'empreinte lue, `seen`, et le compte sur lequel elle partirait —, « Valider et lancer », « Lancer »,
  l'heure fixe, retirer la validation ; leurs lancements), Accès (comptes, routes, clé d'hôte, niveau de Mika,
  commandes sensibles de la machine, partages, « Ne plus la recevoir »).
- **À son propriétaire seul** (ADR 0331, `can.address`, `can.host_key`, `can.people_only`) : son adresse, son port, ses
  routes, sa clé d'hôte et « réservé aux personnes » d'un compte. Qui l'administre les voit fermés, et la clé « à
  confirmer par » le propriétaire.
- **Par un relais** (« Mika relaie », ADR 0392) : on choisit lequel des siens, rien d'autre — un opérateur les crée et les
  règle dans la console. Sans relais, la ligne n'apparaît pas. Un relais neuf passe devant le serveur dans l'ordre des
  routes (`words.ts::routesToSave`) : débranché, il lui cède la place. Une route que l'écran ne montre pas reste.
- **Le terminal** : un onglet par session, chacun son WebSocket et son xterm, gardés quand on change d'écran ; la clé
  d'hôte à confirmer ou changée (par son propriétaire) ; Injecter ; le panneau « Mika » (ses rebonds, ses demandes,
  « Couper Mika ») ; les lignes du serveur sans caractère de contrôle (`sysLine`) ; le
  plein écran (Échap en sort). Au plus huit terminaux par personne, dit le serveur. Une commande de Mika accordée
  pendant 30 min porte l'étiquette « 30 min », au panneau comme dans le lecteur.
- **Le chat du terminal** (ADR 0343, une opératrice ; les autres gardent le panneau d'avant) : le panneau « Mika » est
  le fil de travail de la machine, en mode pro, le même pour tous ses onglets et dans la liste des fils du Chat. À
  `ready`, le fil que dit le serveur, sinon celui que la page avait, sinon un neuf, lié par `POST …/fil` et titré du
  nom de la machine. Un serveur qui ne dit pas `strand`, ou un refus définitif du lien (`invisible`, `pro_only`), rend
  le panneau d'avant ; une autre erreur se dit, et le lien se refait à l'envoi. Un autre appareil qui lie un autre fil :
  le panneau le suit et dit que l'ancien reste dans le Chat. Il passe par la connexion du chat (`main.ts` la donne à
  l'écran par `bind`) : `sendChat(…, "pro", strand, terminal)`, `strand_history` et la trame `strand`, espacés et
  redemandés sans réponse ; une autre vie (`life`, `reset`) vide le fil, qui se relit.
- **Au terminal** : la ligne qu'elle tape marquée « Mika » (`typing`, des décorations xterm), « Elle attend ton
  invite » et « Annuler sa commande » (`cancel_typing`, le numéro de la demande), « Mika a lu ton écran » (`read`),
  « Un par un » / « Tout accepter » (`trust`, pour la session ; lui rendre la main repasse en « Un par un »), « Demander
  à Mika » sur une sélection (elle part en bloc de code avant ta question), Injecter quand le `sudo` de sa commande
  demande ton mot de passe. Un refus pose « Refusé à HH:MM » dans le fil ; un autre onglet qui attend ton geste porte
  un badge. Le menu du fil : Ouvrir dans le Chat, Renommer et décrire, Nouveau fil pour cette machine, Couper Mika.
  Sur un téléphone, le fil couvre le terminal ; après Injecter, un bouton « Entrée » tape Entrée dans ta session.
  Le fil garde sa lecture : il ne descend que si tu étais en bas, et ne se redessine pas sous une sélection.
- **Le lecteur** : l'écran lu page par page puis rejoué dans un xterm en lecture seule (lecture, vitesse, sauter les
  silences, la frise et « Repéré », espace pour lecture et pause), qui, machine, compte, par où, quand, la garde ;
  « Télécharger (.cast) » écrit ce qui a été lu. Sans écran gardé, ses commandes et leurs sorties masquées.

## Ailleurs que l'écran

- **Le chat** (`chat.ts`) : les cartes `bastion.run` et `bastion.sensitive` (Refuser, Accorder 30 min si proposé,
  Accorder) ; la décision `trente` part par la trame `approval`. Une commande à taper dans ton shell (`op: "taper"`,
  ADR 0343) a les mots de sa carte du terminal : « Taper la commande », jamais « 30 min » ; de même dans « À voir ».
  Activité et la recherche disent « tapée dans le shell » d'une commande passée en « Tout accepter » (`confiance`).
- **Paramètres › Serveurs** (`settings.ts`) : tes clés SSH (générer — Ed25519 ou RSA 4096, une phrase de passe au
  choix —, importer, copier la clé publique, les comptes qui s'en servent ; en http hors du réseau local, `secure`
  faux : ni import ni phrase de passe, rien de secret ne part en clair) ; la liste de départ des commandes
  sensibles, la garde et le réseau local **en lecture** — l'opérateur les règle dans la console — avec ce que chacune
  de tes machines ajoute ou retire, vers son onglet Accès, et la place que prennent tes sessions et tes écrans.
- **Paramètres › Partages** : tes machines partagées parmi le reste (sorte `serveurs`) ; « Ouvrir » mène à la fiche ›
  Accès, où elles se partagent.
- **Le Coffre** : la sorte « Clé SSH » (la clé publique et l'empreinte se copient, la clé privée jamais ; elle ne se
  crée pas à la main) et les machines qui s'en servent (`docs/coffre.md`).

## Le direct

- Le sujet `serveurs` (des numéros de machine) relit la liste, les demandes, la fiche nommée et son onglet ; un écran
  au second plan se relit à son retour. Le terminal et le lecteur ne relisent rien : le premier vit sur son WebSocket,
  le second se relit d'un geste (« Relire la suite »). Le fil d'une machine vit sur la connexion du chat.
- La lecture du lecteur avance par pas de 100 ms sans rien relire (`tools/timers.test.ts`) ; la recherche dans les
  commandes part après une pause de la saisie.
