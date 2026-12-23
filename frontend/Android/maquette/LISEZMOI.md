# Maquette de l'app Android, avec ce que fait le client web

L'app Android d'aujourd'hui (la conversation, « Ce qu'elle fait », les paramètres) à laquelle s'ajoutent les écrans du
frontend/Web : Mail, Teams, Carte, Téléphone, Outils, et les paramètres de la personne connectée. Elle sert à décider
de la place des boutons et des écrans **avant** d'écrire du Kotlin. Les données sont fictives et rien ne parle au
moteur. **Validée le 2026-11-17, en variante « Tiroir »** (« en mode tiroir je préfère ») : c'est la navigation de
l'app (ADR 0235). Les écarts de l'app avec elle, et pourquoi, sont dans `frontend/Android/README.md` (l'ADR 0233 l'emporte
sur Téléphone : ni onglet Notifications, ni sélecteur de téléphone). Ses écrans ne se retouchent plus ; son sprite
d'icônes (`index.html`) reste la source de celles de l'app (`tools/icones.py`) : une icône neuve s'y ajoute.

**Proposé le 2026-11-17** (Google Maps à la place de Tripadvisor depuis le 2026-11-20, ADR 0256 ; fait dans l'app,
lot L6 : `frontend/Android/README.md`, « Carte ») : la fiche d'un lieu (la note et les avis de Google Maps — sans
répartition ni sous-notes, chaque avis avec son auteur, son lien et sa date —, infos pratiques d'OpenStreetMap, ce qu'en
dit l'office de tourisme, photos) et un onglet Événements (DATAtourisme), dans `ecrans/carte-avis.js` :
`#carte/manger`, `#carte/fiche/atelier`, `#carte/fiche/reblochon`, `#carte/evenements`, `#carte/evenement/poulenc`.
Les événements sont les vrais, tirés de l'API DATAtourisme le 17 novembre ; les restaurants et leurs avis sont inventés.

**Proposé le 2026-11-21, pas encore validé** : l'effort de réflexion dans le chat, dans `ecrans/chat-effort.js`, posé
par-dessus l'écran Chat sans le retoucher. Le menu ⋮ gagne « Effort de réflexion · auto », qui ouvre une feuille (Auto,
ou forcé à un niveau) : pour toute la conversation, ou, en mode pro, pour le fil ouvert (aussi dans « Régler ce fil »).
Forcé, il se voit dans le champ, à côté de « Pro ». Routes : `#chat/effort`, `#chat/pro/effort`.

**Validé le 2026-11-22** (« je valide ta maquette ») : les Contacts (ADR 0298), l'écran Contacts du web validé le même jour
(`frontend/Web/maquette/ecrans/contacts.js`) adapté au téléphone, dans `ecrans/contacts.js` (ses styles : la section
« Contacts » de `maquette.css`). Il se pose par-dessus sans retoucher les écrans validés :

- une rubrique « Contacts » dans le tiroir, après Téléphone (sous « Plus » dans la variante barre), et la ligne
  « Contacts » de la feuille des boîtes de Mail y mène ;
- la liste : chercher par nom, e-mail ou numéro, Tous · Personnes · Organisations, d'où elle connaît chacun et combien,
  le dernier échange, « Lui présenter quelqu'un » ;
- la fiche en page : Écrire, Teams, Message ; ce qui l'identifie ; ce que Mika en sait, chaque fait oubliable après
  confirmation ; où vous vous croisez (vers Mail, Teams, Téléphone) ; « Oublier ce contact », ou pourquoi on ne le peut
  pas d'ici. Celle d'une organisation montre ses personnes, son domaine, son organisation Teams et ses adresses
  génériques ;
- dans Écrire, À, Cc et Cci proposent tous tes contacts, une ligne par adresse, une adresse générique marquée ; les
  destinataires choisis en puces.

Deux icônes neuves dans le sprite (`contacts`, `user-plus`), que `tools/icones.py` a tirées dans l'app
(`ic_m_contacts`, `ic_m_user_plus`) ; l'app en a fait l'écran (`frontend/Android/README.md`, « Contacts »). Routes : `#contacts`, `#contacts/tiroir` (le tiroir ouvert), `#contacts/claire`,
`#contacts/sophie` (deux adresses), `#contacts/lea`, `#contacts/ines` (seulement racontée), `#contacts/maman` (oubli
refusé), `#contacts/lumen` (une organisation), `#contacts/claire/fait/1` et `#contacts/claire/oublier` (les feuilles
ouvertes), `#mail/ecrire/a/<adresse>`, `#mail/ecrire/suggestions`.

**Proposé le 2026-11-23, pas encore validé** : l'Agenda (`output/agenda/CONCEPTION.md`), l'écran Agenda de la maquette
web (`frontend/Web/maquette/ecrans/agenda*.js`) avec les codes d'un agenda de téléphone (Google Agenda, Samsung Calendar),
sur les mêmes données fictives, lues dans `frontend/Web/maquette/ecrans/agenda-donnees.js`. Il se pose par-dessus sans
retoucher les écrans validés :

- une rubrique « Agenda » dans le tiroir, après Teams, avec ce qui attend ta décision (sous « Plus » dans la variante
  barre) ;
- la barre du haut : le mois en titre, qui déplie le mini-mois ; chercher ; « Aujourd'hui » (l'icône au numéro du jour) ;
  ⋮, qui porte les cinq vues (Planning · Jour · 3 jours · Semaine · Mois), « Agendas à afficher » (une feuille, groupée
  et cochée) et les invitations ; on balaie pour changer de période ; la ligne de l'heure ; le bouton + ;
- « À décider » en tête des vues : la proposition de Mika (Refuser · Modifier · Ajouter) et les deux invitations, avec
  la réponse qu'elle a préparée ;
- la fiche d'un événement en page ; le formulaire en plein écran (la date dans un calendrier, l'heure dans une liste) ;
  la question d'un événement récurrent ; partager un agenda (une feuille) ; la page des invitations ; la notification
  d'un rappel ou d'une invitation, dans le volet du téléphone dessiné ;
- Paramètres › Agendas (une ligne après Comptes Teams) : les comptes, la page d'un compte et d'un agenda, « Brancher un
  agenda » par sorte (système, Google et l'adresse à coller, Microsoft et son code, CalDAV, iCal) ; Outils › Droits :
  un groupe « Tes agendas », et le tableau de chacun en cartes ; dans le chat, la carte « Ajouter à ton agenda » et un
  rappel d'elle.

Fichiers : `ecrans/agenda.js` (l'écran, ses vues, ses feuilles, la fiche, le volet), `agenda-edition.js` (le formulaire),
`agenda-parametres.js`, `agenda-droits.js`, `agenda-chat.js`, `agenda.css` ; et `agenda-crochet.js`, chargé juste après
`maquette.js`, qui garde la vue d'origine de chaque écran (`A.vue(id)`) pour que l'Agenda ajoute ses routes à
Paramètres, Outils et au chat. Onze icônes neuves dans le sprite : `agenda` (celle du web), `today` (le numéro du jour
s'écrit par-dessus), `repeat`, `video`, `server`, `eye-off` (celles du web), et les cinq vues `view-list`, `view-day`,
`view-3`, `view-week`, `view-month` ; `tools/icones.py` ne les a pas encore tirées dans l'app. Routes : `#agenda`,
`#agenda/jour`, `/3jours`, `/semaine`, `/mois`, `/mois-deplie`, `/agendas`, `/agendas/<agenda>`, `/tiroir`,
`/chercher/<mot>`, `/invitations`, `/evenement/<id>` (et `/mot`, `/rappel`, `/supprimer`), `/nouveau`,
`/modifier/<id>` (et `/question`), `/dupliquer/<id>`, `/partager/<agenda>`, `/notification` ; `#parametres/agendas`
(`/<compte>`, `/<compte>/<agenda>`, `/brancher`, `/brancher/<sorte>`, `/brancher/google/coller`,
`/brancher/google/sans-appli`, `/brancher/microsoft/code`, `/brancher/caldav/trouves`…) ; `#outils/droits/<agenda>` ;
`#chat/agenda`. Captures : `output/agenda/maquette-android/` (refaites par `captures.cjs`).

**Validé le 2026-11-28** (« je valide l'app android ») : les Apps (`output/apps-forge/CONCEPTION.md`), l'écran Apps de la
maquette web (`frontend/Web/maquette/ecrans/apps*.js`) avec les codes d'un téléphone, sur les mêmes apps d'exemple et
le même kit, lus là où ils sont : une app rend le même JSON aux deux clients, chacun le dessine à sa façon. Il se pose
par-dessus sans retoucher les écrans validés :

- une rubrique « Apps » dans le tiroir (après Projets dans l'app ; ici après Chat, la maquette n'a pas l'écran
  Projets), sous « Plus » dans la variante barre ;
- la liste des apps : les tiennes, puis celles qu'on te partage, chacune avec son icône, sa couleur, son projet, avec
  qui elle est partagée, ou qu'elle est en panne ; le bouton rose « Demander à Mika » ;
- la barre du haut est à Mika, jamais à l'app : sa flèche sort de l'app (ou remonte d'un écran de détail), le visage
  de Mika y reste. Tout ce qui est dessous est à l'app ;
- la navigation d'une app est celle qu'elle déclare (`nav`) : des onglets qui défilent (le défaut ; toucher son nom
  montre tous ses écrans en feuille), une barre du bas (« Course à pied » ; cinq destinations au plus, sinon quatre et
  « Plus »), ou un tiroir à elle (« Rando Cassel »), ouvert par la ligne « ☰ <l'écran ouvert> » posée sous la barre du
  haut, avec ses écrans par groupes et, en bas, « Toutes les apps » et « Retour au chat avec Mika » ;
  `_nav=tabs|bar|menu` dans une route force l'une des trois, pour comparer la même app ;
- une app en page : son icône, son nom et le sous-titre de l'écran en haut, le geste principal de l'écran en bouton
  flottant, tous les autres sous ⋮, en tête du menu,
  avant le reste (actualiser, tous les écrans, qui peut l'ouvrir, demander à Mika de la modifier, à propos) ; un écran
  de détail s'ouvre en page, avec son retour et, sous son titre, d'où l'on vient ;
- les cas limites, avec l'app « Rando Cassel » (huit écrans, six filtres, quatre gestes, quinze champs, une table de
  huit colonnes) : les filtres en puces sur une rangée qui défile, les gestes d'une ligne sous ⋯ dès qu'il y en a
  deux, une table de plus de quatre colonnes en une fiche par ligne, un long formulaire qui défile dans sa feuille ;
- un formulaire s'ouvre en feuille, avec les champs du téléphone ; une app partagée en lecture seule le dit sous les
  onglets et n'offre aucun geste ;
- le kit en Material : des cartes en surface teintée sans filet, des coins de 16, des boutons en pilule, deux tuiles
  de chiffres par rangée, la colonne de côté passée dessous.

Fichiers : `ecrans/apps.js`, `ecrans/apps.css` (les variables que le kit attend, et ce qui est propre au téléphone).
Les icônes du kit et trois du cadre (`tag`, `filter`, `upload`) sont dans le sprite (posées au moment du code, les
tracés d'`apps-icones.js`, qui ne pose plus que ce qui manquerait), et de là dans l'app par `tools/icones.py`. Routes : `#apps`, `#apps/tiroir`, `#apps/courses/liste` (et `/liste/_geste=ajouter`, `/recettes`,
`/recette/id=ratatouille`, `/depenses`), `#apps/course/bord` (et `/bord/_geste=noter`, `/sorties`, `/objectifs`),
`#apps/veille/une` (et `/gardees`, `/sujets`), `#apps/rando/accueil` (et `/sorties`, `/sorties/_geste=_menu` son
tiroir, `/sorties/_nav=bar` en barre du bas, `/sorties/_nav=tabs` en onglets, `/sorties/_nav=tabs&_geste=_ecrans` la
feuille des écrans, `/sorties/_geste=_plus` le menu ⋮, `/sorties/_geste=proposer`, `/sortie/id=monts`, `/adherents`,
`/adherent/id=4&de=monts`, `/cotisations/_geste=_ligne` le menu d'une ligne, `/materiel`, `/covoiturage`, `/comptes`,
`/compte/id=audomarois`, `/reglages`), `#apps/budget/mois` (lecture seule), `#apps/meteo` (en panne), `#apps/vitrine/page` (et
`/listes`, `/chiffres`, `/textes`, `/gestes`, `/couleurs`). Captures : `output/apps-forge/android/` (refaites par
`captures.cjs`).

**Proposé le 2026-11-30, pas encore validé** (ADR 0328) : **« À quoi il sert »**, la description d'un agenda écrite
pour Mika, dans `ecrans/agenda-description.js` : celle du web en pages de téléphone, posée par-dessus Paramètres ›
Agendas sans le retoucher. La page d'un agenda gagne, sous son nom, un champ « À quoi il sert, pour Mika » (300
caractères) et une ligne qui dit ce que Mika en fait ; « Partagé avec toi » montre ce que Léa a écrit pour son agenda,
en lecture. `?desc=0` montre les pages sans elle. Routes : `#parametres/agendas/google/perso`,
`#parametres/agendas/systeme/mon` (vide), `#parametres/agendas`.

**Proposé le 2026-12-01, pas encore validé** : le **Coffre** (`output/coffre/CONCEPTION.md`), l'écran Coffre du web validé
le même jour (`frontend/Web/maquette/ecrans/coffre*.js`) sur un téléphone, sur les mêmes données, lues dans
`frontend/Web/maquette/ecrans/coffre-donnees.js`. Il se pose par-dessus sans retoucher les écrans validés :

- une rubrique « Coffre » dans le tiroir, après Contacts (sous « Plus » dans la variante barre), sans pastille : ses
  demandes d'accord sont dans le chat ;
- la liste : chercher ; Tout, Favoris et chaque catégorie en puces, à sa couleur ; toucher le titre ouvre la feuille de
  tout le coffre (la colonne du web : chaque catégorie avec ce que Mika peut en faire et avec qui elle est partagée,
  Partagées avec moi, Que tu partages, À revoir) ; en tête de « Tout », À revoir et Partagées avec moi, chacune sa page ;
  ⋮ porte Générer, Importer, Nouvelle catégorie, Trier ; le bouton flottant, Nouvelle entrée ;
- la fiche en page, en onglets Fiche · Partages · Historique : révéler (30 s), copier, le code 2FA et son anneau, les
  sites, les champs en plus ; **Pour Mika** ne montre que les quatre niveaux (en tuiles deux par deux) et ce que celui
  choisi veut dire, comme sur le web ; les apps et services qui s'en servent sont dans Partages, avec « Retirer » ;
- les fenêtres du web deviennent des pages en plein écran (créer et modifier une entrée, avec « Scanner le QR code » du
  code 2FA et « Sa clé dans le code » ; régler une catégorie ; importer, en deux pages) ou des feuilles (générer,
  partager ou faire passer, les versions, déplacer, trier) ;
- dans le chat, la carte « mot de passe » que Mika te fait passer, celle du code 2FA, et les cartes d'accord au-dessus du
  champ (faire passer à quelqu'un qui n'a pas l'entrée, une app qui la demande la première fois, l'accord d'un usage) ;
  Paramètres › Services MCP gagne le service « Factures », dont le jeton est pris dans le Coffre.

Le service de saisie automatique d'Android (remplir tes mots de passe dans les autres apps) viendra plus tard, avec
l'extension : il n'est pas dessiné. Fichiers : `ecrans/coffre.js` (la liste, la fiche, les feuilles, les formulaires,
l'import), `coffre-ailleurs.js` (le chat et Services MCP), `coffre.css`. Une icône neuve dans le sprite : `qr` (celle du
web) ; la rubrique garde `key`, déjà là ; `tools/icones.py` ne l'a pas encore tirée dans l'app. Routes : `#coffre`,
`#coffre/tiroir`, `/vues` (la feuille du titre), `/favoris`, `/cat-<catégorie>`, `/sante`, `/recus`, `/partages`,
`#coffre/<vue>/<entrée>` et ses onglets `/partages`, `/historique` (par exemple `#coffre/tout/edf`,
`#coffre/cat-dev/github`, `#coffre/cat-famille/portail`, `#coffre/sante/leboncoin`, `#coffre/recus/disney`), ses
feuilles `/versions`, `/partager`, `/deplacer`, `/supprimer` (`#coffre/cat-famille/wifi/partages/partager`) ;
`#coffre/generer`, `/nouvelle`, `/modifier/<entrée>` (`/modifier/leboncoin/generer`), `/categorie/<catégorie>`,
`/categorie/nouvelle`, `/importer`, `/importer/apercu` ; `#chat/coffre`, `#chat/coffre/usage` ; `#parametres/mcp`,
`#parametres/mcp/factures` (`/changer`). Captures : `output/coffre/maquette-android/captures/` (refaites par
`output/coffre/maquette-android/tools/captures.cjs`).

**Validé le 2026-12-04** (ADR 0331 à 0334) : **Serveurs**, le bastion SSH, l'écran du web proposé le
même jour sur un téléphone, sur le monde de `output/bastion/MONDE.md` lu dans `frontend/Web/maquette/ecrans/serveurs-donnees.js`.
Une rubrique dans le tiroir après le Coffre (sous « Plus » dans la variante barre), sa pastille pour la procédure à
valider. Pas de veille ni d'alerte. Deux écarts du web corrigés, les ADR faisant foi : la session encore ouverte de Léa
se relit jusqu'à sa dernière minute enregistrée ; la carte d'une commande sensible n'offre que Refuser ou Accorder.

- la liste (onglets Machines · Sessions, puces Toutes · À toi · Partagées, « À voir ») ; la fiche en page, en onglets
  Aperçu · Sessions · Procédures · Accès : `#serveurs`, `/vide`, `/tiroir`, `/sessions` (`/cherche/<texte>`),
  `#serveurs/machine/<machine>[/sessions|procedures[/<procédure>]|acces[/partager]]` (machines `vps`, `nas`, `build`,
  `pi`, `nuc-lea` ; procédures `vps/procedures/purger`, `nas/procedures/maj`), `#serveurs/declarer`,
  `/modifier/<machine>`, `/cle/generer|generee|importer` ;
- le terminal, une page à lui : `#serveurs/terminal/<machine>[/<état>…]`, états mika (le panneau), clavier, paysage,
  injecter, terminaux, compte, couper, fermer, accorde | trente | refuse, coupee ; `#serveurs/terminal/pi` (la clé
  d'hôte à confirmer), `/pi/confirmee` ;
- le lecteur : `#serveurs/session/<session>[/<seconde>][/repere|infos|lecture]`, dont `nas-1350` (Léa, en cours,
  `/fermer`) et `vps-hier-2241/53` ;
- ailleurs : `#chat/serveurs[/accorde|trente|refuse|coupee|sensible]`, `#coffre/cat-serveurs` (la sorte Clé SSH :
  `/nas-mika`, `/vps-sudo`, `/vps-root`), `#parametres/serveurs[/sensibles]`.

Fichiers : `ecrans/serveurs.js` (la liste, la fiche, les formulaires), `serveurs-terminal.js` (le terminal, le lecteur),
`serveurs-ailleurs.js` (le chat, le Coffre, Paramètres), `serveurs.css`. Icônes neuves dans le sprite : `fingerprint`,
`scissors`, `skip-back`, `keyboard`, `rotate`. Captures : `output/bastion/maquette-android/captures/` (refaites par
`output/bastion/maquette-android/captures.cjs`).

**Validé le 2026-12-06, la fenêtre (ADR 0340)** : **Mika dans le chat, à sa place**, dans `ecrans/chat-portrait.js`
(et `.css`), posé par-dessus le chat sans le retoucher. Avant, elle tenait tout le fond et le fil n'avait qu'une bande
de 255 dp sous son menton (`#chat/reel`, aux proportions de l'app). Des trois variantes proposées, il a choisi sa
fenêtre flottante, qu'on glisse, agrandit ou range (`#chat/fenetre`, `/grande`, `/ecrit`, `/rangee`) ; restent pour
mémoire la scène en haut qui se replie (`#chat/scene`, `/historique`, `/ecrit`, `/accord`, `/nuit`) et le fond allégé
(`#chat/fond`, `/ecrit`). Captures : `output/portrait/captures/` (refaites par `output/portrait/captures.cjs`).

**Validé le 2026-12-07 (« go »)** (ADR 0357, 0358) : les **liens entre personnes** sur la fiche d'un contact, le
bloc du web validé le même jour (`frontend/Web/maquette/ecrans/contacts-liens.js`) adapté au téléphone, dans
`ecrans/contacts-liens.js` (`contacts-liens.css`), posé par-dessus l'écran Contacts sans le retoucher. **« Son
entourage »**, en rose comme « Ce que Mika en sait » et juste avant : une entrée par phrase qu'elle garde et qui dit un
lien, avec en tête qui elle relie à la personne (un appui ouvre sa fiche) et la sorte du lien ; « fini » ou
« incertain » en pointillé. Sans croix : le « × » proposé sur une entrée a été écarté (ADR 0358). Seulement ce que
tu lui as dit ou montré toi-même.
`?liens=0` montre la fiche sans. Routes : `#contacts/lea`, `#contacts/maman`, `#contacts/marc`, `#contacts/julien`,
`#contacts/claire`, `#contacts/ines`.

## L'ouvrir

```bash
python3 -m http.server 8792 --bind 127.0.0.1     # depuis la racine du dépôt
# puis http://127.0.0.1:8792/frontend/Android/maquette/
```

Sur un ordinateur, le téléphone (un S25, 384 × 832 dp) est à droite et le panneau à gauche :

- **Variantes à comparer** : la navigation par barre du bas (Chat · Mail · Teams · Carte · Plus) ou par tiroir (le
  chat en plein écran, comme aujourd'hui) ; le thème.
- **Cet écran** : ce qu'il montre et ce qu'il reste **à trancher** (les questions de placement).
- **Tous les écrans** : un lien par écran.

Ouverte sur une fenêtre de 760 px ou moins, la maquette prend tout l'écran, sans le cadre ni le panneau.

Paramètres d'adresse : `?theme=dark|light`, `?nav=barre|tiroir`, puis la route après `#` (`#chat`, `#chat/accord`,
`#chat/pro`, `#mail`, `#mail/lire/m-claire`, `#mail/brouillon/d-lefevre`, `#teams/d/claire`, `#carte`,
`#carte/voyage/alpes`, `#telephone/c/rando`, `#outils`, `#plus`, `#parametres`, `#mika`, `#contacts`, `#coffre`…).

## Ce qu'elle lit ailleurs, sans le copier

- les personnes, l'état de Mika et ses portraits : `frontend/Web/maquette/donnees.js` ;
- le fond de carte (la France simplifiée, © OpenStreetMap) : `frontend/Web/maquette/ecrans/carte-fond.js` ;
- les agendas, leurs comptes et leurs événements (proposé) : `frontend/Web/maquette/ecrans/agenda-donnees.js` ;
- les apps d'exemple, le kit qui les dessine, sa feuille et ses icônes (proposé) : `frontend/Web/maquette/ecrans/apps-donnees.js`,
  `apps-donnees-rando.js`, `apps-kit.js`, `apps-kit.css`, `apps-icones.js` ;
- les entrées du Coffre, ses catégories et leur historique (proposé) : `frontend/Web/maquette/ecrans/coffre-donnees.js` ;
- les machines, les sessions et les procédures de Serveurs (proposé) : `frontend/Web/maquette/ecrans/serveurs-donnees.js` ;
- les portraits pré-rendus : `app/src/main/assets/avatar/` (sous licence, non versionnés ; sans eux, un rond coloré) ;
- la police Inter de la console, si Roboto manque.

## Les fichiers

| Fichier | Rôle |
|---|---|
| `index.html` | le panneau, le cadre du téléphone, les icônes |
| `maquette.css` | les jetons (clair, sombre) et les composants Material 3 |
| `maquette.js` | le moteur : routes, barre du haut, barre du bas ou tiroir, feuilles, menus, fenêtres, son visage, le panneau |
| `ecrans/<écran>.js` | un écran chacun : chat (avec la recherche, les fichiers et « Ce qu'elle fait »), mail, teams, carte, telephone, outils, plus (avec Paramètres) |
| `ecrans/chat-effort.js`, `ecrans/carte-avis.js`, `ecrans/contacts.js` | des propositions posées par-dessus les écrans validés, sans les retoucher |
| `ecrans/contacts-liens.js`, `contacts-liens.css` | « Son entourage » (validé le 2026-12-07, ADR 0358), posé de même sur la fiche d'un contact |
| `ecrans/agenda*.js`, `ecrans/agenda.css` | l'Agenda (proposé), posé de même ; `agenda-crochet.js` garde les vues d'origine |
| `ecrans/coffre.js`, `coffre-ailleurs.js`, `coffre.css` | le Coffre (proposé), posé de même ; `coffre-ailleurs.js` le pose sur le chat et Paramètres › Services MCP |
| `ecrans/serveurs.js`, `serveurs-terminal.js`, `serveurs-ailleurs.js`, `serveurs.css` | Serveurs (proposé), posé de même ; `serveurs-ailleurs.js` le pose sur le chat, le Coffre et Paramètres |

**Validé le 2026-12-23** (« nikel ») : la carte dans la voiture, par Android Auto, dans `auto/index.html` (une
page à part : un écran de voiture de 1280 × 720, pas un téléphone). On y choisit un lieu ou un arrêt, puis Mika guide
(le mode GPS, demandé le même jour) ou passe la destination à une autre appli. Les cartes, les listes et les boutons y
imitent les gabarits qu'Android Auto dessine : on n'en choisit que les mots, les icônes et l'ordre ; la carte, la
vitesse, la limitation et le nom de la rue sont à nous. Les fonds (`auto/fonds/`) sont de vrais rendus du style de l'app
sur les tuiles de France, avec de vrais trajets ; pendant la conduite, un style plus contrasté, sans commerces. Les
restaurants et leurs notes sont inventés. L'app en a fait ses écrans ; ses écarts et pourquoi : `docs/voiture.md`.
Routes, suivies au besoin de `/nuit` :

- choisir : `#accueil`, `#autour`, `#manger`, `#fiche`, `#mika`, `#menthon`, `#voyages`, `#voyage`, `#chercher` ;
- le mode GPS : `#libre` (sans destination), `#trajet` (le départ), `#rondpoint`, `#guidage` (un virage), `#autoroute`,
  `#surroute`, `#recalcul`, `#arrivee` ;
- à part : `#ailleurs` (une autre appli guide), `#coupe` (le serveur ne répond pas).
