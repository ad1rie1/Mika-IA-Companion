# L'écran Serveurs : tes machines, leur terminal, et ce que Mika y fait

Une rubrique du tiroir après le Coffre (ADR 0331), sans pastille : l'API par personne ne compte rien pour Serveurs, et
les demandes de Mika arrivent en cartes, dans le chat et dans le terminal. Tes machines et celles qu'on te partage, un
terminal SSH par le serveur de Mika (le bastion), ce qui s'y est passé, et ce que Mika a le droit d'y faire.

| | |
|---|---|
| Code | `app/src/main/java/fr/qwartz/mika/ui/servers/` : `ServersScreen.kt` (la rubrique, `Route.Servers`), `MachineScreen.kt` (une machine, `Route.ServerMachine`), `MachineFormScreen.kt`, `ProcedureScreen.kt`, `TerminalScreen.kt` et `TerminalParts.kt` (`Route.ServerTerminal`), `TermView.kt` (l'écran du terminal), `PlayerScreen.kt` (`Route.ServerSession`), `ServersSheets.kt`, `ServersUi.kt` |
| Données | `app/src/main/java/fr/qwartz/mika/data/moi/servers/` (`ServersApi`, `ServersRules` et `ServersForms` purs, `TerminalFrames` et `TerminalKeys`, `Terminals` : le registre des terminaux, `Cast` : l'écran enregistré) |
| L'émulateur | xterm.js, le même que le web, copié dans `app/src/main/assets/terminal/` par `tools/xterm.py` (`--check` dit si la copie a vieilli) ; la page qui le montre, `terminal.html` et `terminal.js`, est écrite à la main |
| Ailleurs | le chat : `ServersChat.kt` (le dossier des écrans), branché dans `app/src/main/java/fr/qwartz/mika/ui/chat/ApprovalCards.kt` ; le Coffre : `app/src/main/java/fr/qwartz/mika/ui/vault/VaultSsh.kt` ; Paramètres › Serveurs : `ServersSettingsPages.kt` (le dossier des écrans) ; Paramètres › Partages : `app/src/main/java/fr/qwartz/mika/ui/settings/SharesPage.kt` |
| Protocole | `backend/docs/protocole-moi/serveurs.md`, son terminal `backend/docs/protocole-moi/serveurs/terminal.md`, les clés SSH de `backend/docs/protocole-moi/coffre.md` |
| Le web | `frontend/Web/docs/serveurs.md` |
| Maquette | `maquette/ecrans/serveurs.js`, `maquette/ecrans/serveurs-terminal.js`, `maquette/ecrans/serveurs-ailleurs.js` |
| Décisions | 0331, 0332, 0333, 0334, 0392 ; 0329 (le Coffre), 0308 (le direct), 0077 (rien d'ouvert en arrière-plan) |

## Les règles à ne pas casser

- **Aucun secret ne passe par le téléphone.** Un compte d'une machine, c'est un identifiant et une entrée du coffre,
  jamais un mot de passe tapé ici. Injecter une entrée dans le terminal : le serveur tape la valeur, le téléphone n'en
  voit que le nom. Une clé SSH se génère sur le serveur et sa clé privée n'en revient jamais ; importer une clé envoie
  le texte de son fichier une fois, dans le corps, en `https` ou sur le réseau local seulement (le serveur refuse
  sinon, `insecure_transport`), puis l'écran l'oublie. Le formulaire d'une clé SSH au Coffre n'envoie ni clé ni sites.
- **Le texte des autres ne réécrit jamais un écran** (`ServersWords.clean`) : un nom de machine, un compte, la raison
  d'une fermeture, un repère, les lignes grises du terminal perdent leurs caractères de contrôle. Une machine ne peut
  pas écrire une fausse « clé d'hôte vérifiée ». Seule la sortie du shell passe telle quelle, dans l'émulateur.
- **Ce qui est au propriétaire reste au propriétaire** : l'adresse, le port, les routes, « réservé aux personnes » sur
  un compte, confirmer ou oublier la clé d'hôte, « Retirer la machine ». Un bouton n'existe que si `can` le permet, et
  un formulaire n'envoie que ce qui a changé (`ServersForms.changeBody`, `accountPlan`) : un administrateur ne peut
  rien envoyer d'autre, même par erreur.
- **Une clé d'hôte se confirme telle que le serveur la montre, et par son propriétaire seul** (`can_confirm`) ; sinon
  le terminal dit qui peut la confirmer, et attend.
- **Une demande de Mika se décide telle qu'elle a été lue** (son `digest`). « Accorder 30 min » n'existe que si la
  carte le propose (`choices`), jamais pour une commande sensible. « Tout accepter » ne prend jamais une carte du
  bastion (`ChatTray.oneByOne`).
- **Un terminal vit au niveau de l'app** (`Terminals`, dans `AppGraph`), pas d'un écran : tourner le téléphone, passer
  à la fiche, revenir, ouvrir un second terminal ne ferme rien ; l'écran rejoue ce qu'il a affiché, gardé en mémoire et
  borné. Le serveur en permet huit par personne, web compris : l'app n'en ouvre pas plus. Les frappes ne se gardent
  nulle part. L'app partie en arrière-plan plus de deux minutes, ou la déconnexion, ferme tout (ADR 0077) ; un terminal
  fermé reste lisible jusqu'à ce qu'on l'oublie.
- **La WebView du terminal est fermée** : elle ne charge que ses propres fichiers, servis par l'app sous une adresse
  `https` fictive ; ni réseau, ni navigation, ni fichiers. Elle ne prend aucune frappe : la saisie est native
  (`TermInputView`), pour le clavier du téléphone comme pour un clavier physique.
- **Le lecteur lit tout l'écran avant de jouer**, page après page, puis avance en mémoire : rien n'est relu du serveur
  pendant la lecture (sa boucle est inscrite à `TimedLoopsTest`).

## Les écrans

- **La rubrique** : Machines · Sessions. Machines : la puce Toutes · À toi · Partagées, « À voir » (une clé d'hôte à
  confirmer, une procédure proposée, une demande de Mika ; une machine à toi jamais jointe y est d'office), tes sessions
  ouvertes. Sessions : ouvertes d'abord puis par jour, la puce « qui », chercher dans les commandes. Le direct
  (`serveurs`) relit sans bruit.
- **Une machine** : Aperçu · Accès · Procédures · Sessions. Accès : ses comptes, ses routes, sa clé d'hôte, ses
  commandes sensibles, ses partages. ⋮ : Modifier, Partager, Ne plus la recevoir (une machine reçue), Retirer.
- **Déclarer ou modifier** en plein écran : chaque compte prend une entrée du coffre (« Serveurs » d'abord), ou une
  clé générée sur place. Une adresse locale par la route serveur se dit selon le réglage du serveur.
- **Par un relais** (« Mika relaie », ADR 0392), sur la fiche et dans le formulaire : on choisit lequel des siens, rien
  d'autre — un opérateur les crée et les règle dans la console. Sans relais, la ligne n'apparaît pas. Un relais neuf
  passe devant le serveur (`ServersForms.routesToSave`, comme le web) ; une route que l'écran ne montre pas reste.
- **Une procédure** en page : ses commandes, le compte sur lequel elle partirait ; Valider (telle qu'on l'a lue),
  Valider et lancer, Lancer, son heure, Refuser une proposition de Mika.
- **Le terminal** : la barre de touches de la maquette (Échap, Tab, Ctrl et Alt qui restent appuyés, `~ | / - :`, les
  flèches ; un appui long sur une flèche : Début, Fin, Page préc., Page suiv.), injecter une entrée du coffre, changer
  de compte, « Tes terminaux » ; le panneau de Mika (ce qu'elle lance sur ta session, ses demandes, Couper Mika).
- **Le lecteur** : la frise et ses repères, la vitesse, sauter les silences ; Télécharger (l'asciicast, ou les
  commandes en texte sans écran gardé) ; « Actualiser » une session encore ouverte ; fermer celle d'une autre personne
  sur ta machine.
- **Le chat** : la carte d'une demande `bastion.run` ou `bastion.sensitive` (où, sous quel compte, la commande telle
  qu'elle partirait), Refuser · Accorder 30 min · Accorder ; une commande sensible n'a que Refuser et Accorder.
- **Le Coffre** : la sorte « Clé SSH » (sa clé publique et son empreinte, chacune avec Copier ; sa clé privée scellée ;
  les machines qui s'en servent) ; Générer et Importer au ⋮ et sous la catégorie « Serveurs ».
- **Paramètres › Serveurs** : tes clés SSH, les commandes sensibles (en lecture : l'opérateur règle la liste de départ
  dans la console ; une machine qui s'en écarte mène à son onglet Accès), ce que le bastion garde et la place prise.
- **Paramètres › Partages** : « Machine « vps » », Se connecter ou Administrer ; le lien mène à la fiche, onglet Accès.

## Ce que l'API ne donne pas encore

- Une pastille au tiroir : `/api/moi` ne compte rien pour Serveurs.
- Reprendre ici une session ouverte depuis le web : le serveur ne rattache pas un second terminal à une session, et
  l'origine `terminal` ne dit pas d'où elle a été ouverte.
- Dans le fil du chat, la ligne « Mika a voulu lancer une commande sur … » et son lien vers la session ; sur la carte,
  la règle qui rend une commande sensible et « ce que ça fait » au-delà de son texte.
- Au Coffre, l'origine d'une clé SSH (générée ou importée), et les machines qui se servent d'un mot de passe rangé dans
  « Serveurs » (seules les clés SSH disent qui s'en sert).

## Ce qui diffère du web

- Pas de sélection au doigt dans l'écran du terminal : une commande se copie depuis la recherche ou le lecteur.
- La barre de touches et l'appui long sur les flèches sont d'ici.
