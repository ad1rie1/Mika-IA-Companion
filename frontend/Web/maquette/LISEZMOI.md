# Maquette du client web

Le client web de tous les jours d'une personne connectée : le chat avec Mika (et le mode pro), ses outils, son
courrier, son Teams, son téléphone et ses paramètres. Pas de monde 3D : Mika est au bout de la barre du haut, et en
grand dans le chat. Cette page est la **maquette validée** (le 2026-11-04) : les données sont fictives et rien ne
parle au moteur. Le vrai client est `frontend/Web/` (son `README.md`), sur l'API par personne (ADR 0187).
L'écran **Carte** (lieux, itinéraires, voyages, et sa carte dans le chat) s'y est ajouté le même soir, validé lui aussi.
L'écran **Projets** s'y est ajouté le 2026-11-21 (`ecrans/projets2*.js`, d'après
`output/chaines-de-travail/web/MAQUETTE-V2.md`) : un atelier en trois zones sur toute la largeur (la liste, le contenu
en volets, un panneau latéral), où tout se modifie sur place, avec le code, la documentation et son éditeur, le fil
d'activité et le schéma des dépendances. **Validée le même jour**, au troisième tour (« ok mieux ! go là-dessus »,
« sers-toi de la maquette comme référence ») : le vrai écran en reprend la structure, les classes et la feuille de
style (ADR 0291). Sa première maquette, rejetée, est retirée.
**Proposé le 2026-11-21, pas encore validé** : l'effort de réflexion dans le champ du chat (`ecrans/chat.js`,
`chat.css`). Une pastille « Effort · auto » à côté de « Pro » ouvre son menu : Auto, ou forcé à un niveau, pour toute
la conversation et, en mode pro, pour le fil ouvert (un fil en auto suit la conversation ; la conversation en auto suit
le réglage de la console, ADR 0285). Il se règle aussi dans la fenêtre « Le fil » et par `/effort` ; un fil forcé le
dit dans la liste des fils. `?effort=1` ouvre le menu d'emblée.

**Validé le 2026-11-22** (« nikel la maquette ») : l'écran **Contacts** (`ecrans/contacts.js`, `contacts.css`, ADR 0298) — tous ceux que Mika connaît pour toi, vus dans ton Teams, tes boîtes, ton téléphone ou dont tu lui as parlé, et leurs organisations : ce qui les identifie, ce que Mika en sait, où vous vous croisez. Il remplace l'onglet Contacts du courrier.

**Validé le 2026-11-22** (« oui ») (ADR 0300) : les **photos de profil** de Teams à la place des initiales, partout où une personne a un avatar (fil Teams, conversations, participants, Contacts, Mail) — seulement pour qui Teams montre une photo, un proche vu au téléphone garde ses initiales ; et les **réactions** sous un message (déjà dans la maquette validée) : la tienne en couleur, qui a réagi au survol. Les portraits sont dessinés (pas de vraies photos ici). `ecrans/teams-photos.js` et `.css`, chargés avant les écrans ; `?photos=0` pour comparer avec les initiales. Routes : `#teams/discussions/lumen`, `#teams/discussions/marc`, `#contacts/claire`.

**Proposé le 2026-11-23, pas encore validé** : l'écran **Agenda** (`ecrans/agenda.js`, `agenda.css`, `agenda-donnees.js`,
d'après `output/agenda/CONCEPTION.md`) — tous tes agendas en un écran, comme Google Agenda ou Outlook : Créer, le
mini-mois et les agendas groupés à gauche (Mes agendas · Partagés avec moi · Abonnements · L'agenda de Mika, chacun sa
couleur, son fournisseur, son menu ⋯) ; Jour · Semaine · Mois · Planning, les chevauchements, la ligne de l'heure ; la fiche
d'un événement dans un volet (récurrence, lieu vers la Carte, visio, participants et leur réponse, rappels, « Mika te le
rappelle », « Ce que Mika en sait », Modifier · Dupliquer · Supprimer · Demander à Mika) ; créer et modifier (et la question
d'un événement récurrent) ; partager un agenda (Lire · Lire et préparer · S'en servir) ; les invitations et la réponse que
Mika prépare ; ce qu'elle propose d'ajouter, hachuré de rose ; son agenda à elle, tiré de sa mémoire, en lecture seule.
Posés par-dessus les écrans validés, sans les retoucher : **Paramètres › Agendas** (`ecrans/agenda-parametres.js` : les
comptes, leur fiche, « Brancher un agenda » par sorte), **Outils › Droits** (`ecrans/agenda-droits.js` : un tableau par
agenda) et le **chat** (`ecrans/agenda-chat.js` : la carte « Ajouter à ton agenda » et un de ses rappels). Pour faire tenir
une dixième rubrique, `agenda.css` replie les libellés de la barre du haut un peu plus tôt, et sur un téléphone la barre
du bas passe à huit entrées : Carte, Outils et Réglages sous « Plus ». L'écran se passe le lundi 23 novembre 2026 à 14:20.

**Validé le 2026-11-26** (« je valide la maquette », ADR 0312) : les **fichiers du chat** (`ecrans/chat-fichiers.js`, `chat-fichiers.css`),
posés par-dessus l'écran Chat validé sans le retoucher. Dans le fil, tes pièces se montrent comme les siennes (une image
en vignette, un document en carte avec sa sorte, son nom et sa taille, « plus disponible » une fois retiré) ; un clic
ouvre la **visionneuse** : une image en grand, un PDF dans le lecteur du navigateur, un texte ou un Markdown (rendu ou
source), un CSV en tableau ; les autres sortes se disent et s'enregistrent ; ← et → parcourent les fichiers, « Dans la
conversation » remonte au message. **Fichiers** (en haut à droite) liste tous les fichiers de la conversation, pas
seulement les messages chargés : chercher par nom, par sorte et par qui l'a envoyé, en liste ou en vignettes, page par
page. `?panneau=1` ouvre Fichiers, `?grille=1` en vignettes, `?voir=<id>` la visionneuse.

**Validé le 2026-11-28** (« je valide la version web ») : l'écran **Apps** (`ecrans/apps.js`, `apps.css`, d'après
`output/apps-forge/CONCEPTION.md`) — les apps de la Forge qui ont une interface pour toi. Une rubrique de plus, entre
Projets et Outils (sous « Plus » sur un téléphone). L'accueil liste tes apps, puis celles qu'on te partage, avec
l'icône et la couleur que chacune a choisies ; une app s'ouvre sur toute la largeur : son nom et ses écrans dans la
barre de titre, ses gestes à droite, un formulaire dans un panneau. Ce que l'app montre n'est écrit nulle part dans
l'écran : c'est un JSON de blocs, que dessine le **kit** (`ecrans/apps-kit.js`, `apps-kit.css`, `apps-icones.js`) —
23 blocs, 12 couleurs, un jeu fermé d'icônes. Six apps d'exemple (`ecrans/apps-donnees.js`) : une liste de courses
partagée (cocher, ajouter, des recettes, les dépenses), un suivi de course à pied (chiffres, courbes, calendrier,
objectifs), la veille Hacker News du dépôt en lecteur de nouvelles (une pépite en tête, un fil à lire, ses sujets),
un budget partagé en lecture seule (aucun geste n'est offert), une app en panne, et **« Rando Cassel »**
(`ecrans/apps-donnees-rando.js`), une app volontairement lourde pour les cas limites : huit écrans, trois écrans de
détail dont un qu'on atteint par deux chemins, six filtres, quatre gestes dans la barre de titre, un formulaire de
quinze champs, une table de huit colonnes. Et la **vitrine**, qui montre chaque bloc, ses options et le JSON qui le
donne (`?json=1` les déplie tous). `?vide=1` montre la rubrique sans app ; `_geste=<action>` dans une route ouvre
son formulaire. Le nom de l'app, dans la barre de titre, liste ses écrans puis les autres apps.

**Proposé le 2026-11-30, pas encore validé** (ADR 0328) : **« À quoi il sert »**, la description d'un agenda écrite
pour Mika (`ecrans/agenda-description.js`, `agenda-description.css`), posée par-dessus Paramètres › Agendas et l'écran
Agenda sans les retoucher. Dans « Ses agendas » d'un compte, un champ sous le nom de chaque agenda (300 caractères),
enregistré comme le nom, et une ligne qui dit ce que Mika en fait ; dans l'Agenda, le menu ⋯ d'un agenda montre sa
description (la tienne, avec « Modifier » ; celle de Léa sur son agenda partagé, en lecture). `?desc=0` montre les
écrans sans elle. Routes : `#parametres/agendas/google` (onglet « Ses agendas »), `#agenda/semaine` (le ⋯ de « Perso »,
de « Agenda de Léa »).

**Validé le 2026-12-01** (« pour une v1 c'est pas mal », puis « oui je valide ») : le **Coffre** (`ecrans/coffre.js`, `coffre.css`, `coffre-donnees.js`,
d'après `output/coffre/CONCEPTION.md`) — tes mots de passe, tes clés d'API et tes notes sécurisées, une rubrique après
Contacts (sous « Plus » sur un téléphone). Trois zones comme KeePass : les catégories (chacune avec ce que Mika peut en
faire), la liste, la fiche en onglets **Fiche · Partages · Historique**. Dans la fiche : révéler (30 s), copier, le code
2FA et son anneau, les sites où il peut partir, les champs en plus, et **Pour Mika** — Invisible · Le connaît · Sur ton
accord · S'en sert seule, et ce que le niveau choisi veut dire, rien de plus (il a fait retirer le reste : la clé pour le
code, « Qui s'en sert », l'extension, les règles fines). Les apps et services qui s'en servent sont dans l'onglet Partages. Créer et
modifier, générer, régler une catégorie (et la partager), importer (KeePass, Bitwarden, CSV), « À revoir » (faibles,
réutilisés, anciens). Posés par-dessus les écrans validés, sans les retoucher (`ecrans/coffre-ailleurs.js`) : le
**chat** (`#chat/coffre` : la carte « mot de passe » qu'elle te fait passer, le code 2FA, et les cartes d'accord ;
`?carte=usage` pour l'accord d'un usage) et **Paramètres › Services MCP › Factures** (le jeton pris dans le Coffre).

**Validé le 2026-12-02** (ADR 0330) : dans le **Coffre**, l'**icône d'une entrée** et le **glisser-déposer** (`ecrans/coffre.js`, `coffre.css`). Une entrée prend une icône d'un jeu fermé (celles du cadre et du kit des apps, par thème), dans la couleur de sa catégorie, à la place de ses initiales ; on la choisit par le rond à gauche du nom dans le formulaire, ou en cliquant le grand rond de la fiche. Une entrée à toi se glisse de la liste sur une catégorie, « Hors catégorie » ou Favoris : la colonne montre où la déposer, son pied dit ce que ça change (ce que Mika en fera, qui la verra ou ne la verra plus), un toast offre « Annuler ». Une catégorie se glisse entre les autres pour les ranger. Sur un téléphone, rien ne glisse. États figés : `?glisser=edf>famille` (cible vide : Hors catégorie), `?ranger=dev>famille`, `?icones=free` (le formulaire, le jeu ouvert), `?choix=edf` (le choix depuis la fiche).

**Proposé le 2026-12-02, pas encore validé** : l'écran **Serveurs** (`ecrans/serveurs.js`, `serveurs-terminal.js`,
`serveurs.css`, `serveurs-donnees.js`, d'après `output/bastion/CONCEPTION.md` et le monde commun
`output/bastion/MONDE.md`) — le bastion SSH, une rubrique après Coffre (sous « Plus » sur un téléphone). Mika ne mesure
rien d'elle-même : aucun état mesuré à l'écran, aucune alerte (retirées le 2026-12-02). Trois onglets : **Machines** (la
liste pleine largeur : à quoi elle sert, les sessions ouvertes et qui est connecté, la dernière session, les procédures
à valider, le niveau de Mika, les partages ; « À voir » en tête), **Sessions** (toutes, par jour, et la recherche « qui
a lancé… ? » qui saute au bon moment de l'enregistrement), **Terminal** (sessions en onglets, sombre ; en haut la
machine, le compte, « par le serveur » à la place du futur sélecteur de route, **Injecter** et la présence de Mika ; le
panneau « Mika » qui se replie, son canal, la carte d'accord, **Couper Mika** ; la première connexion du `pi` et son
empreinte). La fiche d'une machine en onglets **Aperçu · Sessions · Procédures · Accès**, le **lecteur** d'une session
(frise, vitesse, silences sautés), déclarer et modifier une machine, générer une clé SSH. Posés par-dessus les écrans
validés, sans les retoucher (`ecrans/serveurs-ailleurs.js`) : le **chat** (`#chat/serveurs` : ta question de 13:04, ses
deux commandes accordées et sa réponse de 13:07, son rebond, la carte d'une commande ; `?pro=1` ses commandes en direct,
`?direct=1` la boucle qui attend la carte), le **Coffre** (catégorie « Serveurs », la sorte « Clé SSH ») et **Paramètres
› Serveurs** (clés SSH, commandes sensibles, garde). États figés : `?vide=1`, `?declarer=1`, `?modifier=vps`,
`?generer=1|2`, `?cherche=apt upgrade` ; au terminal `?panneau=0`, `?coupee=1`, `?accord=accorde|trente|refuse` (vaut
aussi pour le chat), `?injecter=1`, `?plein=1`, `?confirmee=1` ; dans Paramètres `?sous=sensibles|garde`.

**Proposé le 2026-12-23, pas encore validé** (ADR 0392) : dans **Serveurs**, une machine peut passer **par un relais**
(sa fiche, Accès › Routes, et son formulaire) : on choisit lequel des siens, rien d'autre. Un opérateur les crée et les
règle dans la console. Sans relais, la ligne n'apparaît pas. État figé : `?relais=1` (une machine jointe par « Le bureau »).

**Proposé et validé le 2026-12-06** (ADR 0343) : le **chat du terminal** (`ecrans/serveurs-terminal-chat.js`,
`serveurs-terminal-chat.css`), posé par-dessus le terminal de Serveurs sans le retoucher. Le panneau « Mika » devient
une conversation en mode pro : le fil de travail de la machine, le même à chaque terminal ouvert dessus et dans la
liste des fils du Chat. Ses choix du jour : elle lit ton écran quand ta question l'exige (le fil et la barre d'état le
disent) ; une sélection offre « Demander à Mika » ; ce que tu lui demandes, elle le tape dans ton shell, à une invite
libre, ses frappes marquées « Mika » ; « Un par un » met une carte avant chaque commande, « Tout accepter » les laisse
partir ; dans ton terminal ouvert, ta présence suffit (le niveau de la machine vaut quand elle agit sans toi) ; une
commande sensible attend toujours sa carte. Sur un téléphone, le fil couvre le terminal. États figés :
`?carte=attente|tape|refuse`, `?mode=tout`, `?sensible=1`, `?sudo=1`, `?occupe=1`, `?selection=1`, `?coupee=1`,
`?chat=0` (le panneau validé, pour comparer). Routes : `#serveurs/terminal/vps`, `#serveurs/terminal/pi` (`?confirmee=1`).

**Validé le 2026-12-07 (« go »)** (ADR 0357, 0358) : les **liens entre personnes** sur la fiche d'un contact
(`ecrans/contacts-liens.js`, `contacts-liens.css`), posés par-dessus l'écran Contacts sans le retoucher. Sous « Ce qui
l'identifie », **« Son entourage »** : une entrée par phrase que Mika garde et qui dit un lien, avec en tête qui elle
relie à la personne (un clic ouvre sa fiche) et la sorte du lien — famille, en couple, amitié, travail, connaissance,
en froid ; « fini » ou « incertain » en pointillé. Un lien n'a pas de mots à lui : ni rôle, ni champ à remplir, c'est
la phrase qui dit qui est le fils et d'où ils se connaissent. Sans croix : le « ✕ » proposé sur une entrée a été
écarté (ADR 0358). Seulement ce que tu lui as dit ou montré toi-même. Une phrase qui dit un lien paraît là, et plus dans « Ce que Mika en sait ». `?liens=0` montre
la fiche sans. Routes : `#contacts/lea` (cinq liens, deux états), `#contacts/maman` et `#contacts/marc` (une phrase
qui relie à deux personnes), `#contacts/julien`, `#contacts/claire`, `#contacts/ines`.

## L'ouvrir

- **Avec la VRM** (servie en HTTP, depuis la racine du dépôt) :

  ```bash
  python3 -m http.server 8791 --bind 127.0.0.1
  # puis http://127.0.0.1:8791/frontend/Web/maquette/
  ```

- **Sans serveur** : ouvrir `index.html` dans le navigateur. Les modules étant refusés en `file://`, Mika garde son
  portrait pré-rendu, qui cligne des yeux.

Le fond de l'écran Carte (`ecrans/carte-fond.js`) est la France tirée des tuiles Protomaps, puis simplifiée : données © OpenStreetMap (ODbL). Le vrai écran montre la carte vectorielle que le serveur sert (ADR 0193).

La VRM (`frontend/Web/public/models/default.vrm`), les portraits (`frontend/Android/app/src/main/assets/avatar/`) et
la police Inter (`backend/src/mika/inspector/static/fonts/`) sont lus là où ils sont : rien n'est copié ici. La VRM et
les portraits sont sous licence et ne sont pas versionnés.

Paramètres d'adresse utiles pour les captures : `?theme=dark|light`, `?vrm=0` (portrait seul), `?pro=1` (chat en
mode pro), `?notes=1` (panneau des notes ouvert), et la route après `#` :

| Écran | Routes |
|---|---|
| Chat | `#chat` (le bouton Pro du champ passe en mode pro), `#chat/fichiers` (tes pièces et les siennes ; `?voir=f-devis`, `f-tableau`, `f-notes`, `f-comp`, `f-budget`, `f-vacances`) |
| Projets | `#projets/a-faire` (et `/a-faire/3/ticket-4`, `/3/pr-11`…), `#projets/projets`, puis la fiche `#projets/projets/3` et ses onglets : `/objectifs/o2` (et `/rendus`, `/modifier`), `/objectifs/m1`, `/objectifs/diagramme/avancement` et `/objectifs/diagramme/temps` (et `/o2`, `/o2/3` pour un jalon), `/tickets/4` (et `/description`, `/plan`, `/fil`, `/historique`, `/modifier`), `/code/fichiers/<branche>/<chemin>`, `/code/commits/<empreinte>`, `/code/pulls/11` (et `/commits`, `/fichiers`, `/echanges`, `/modifier`), `/code/branches/<branche>`, `/code/issues/9` (et `/echanges`), `/code/ci/57` (et `/journal`), `/documentation/pages/<page>` (et `/modifier/<page>`, `/historique/<page>`, `/images/<image>`, `/decisions/3`, `/decisions/3/options`, `/decisions/3/modifier`), `/activite` (le fil ; et `/executions/61`, `/carnet`), `/dependances/lit-7` (le schéma ; et `/demandes/d3`), `/reglages/general` (« Modifier le projet » ; et `/rythme`, `/accords`, `/depot`, `/outils`) ; `#projets/projets/5/listes/entreprises` (un projet qui a des listes) |
| Apps | `#apps` (toutes les apps ; `?vide=1` sans aucune), `#apps/courses/liste` (et `/recettes`, `/recette/id=ratatouille`, `/depenses`), `#apps/course/bord` (et `/sorties`, `/objectifs`, `/bord/_geste=noter` : le formulaire ouvert), `#apps/veille/une` (et `/gardees`, `/sujets`, `/activite`), `#apps/rando/accueil` (et `/sorties`, `/sorties/_geste=proposer`, `/sortie/id=monts`, `/adherents`, `/adherent/id=4&de=monts`, `/cotisations`, `/materiel`, `/covoiturage`, `/comptes`, `/compte/id=audomarois`, `/reglages`), `#apps/budget/mois` (partagée en lecture seule ; `/annee`), `#apps/meteo` (en panne), `#apps/vitrine/page` (et `/listes`, `/chiffres`, `/textes`, `/gestes`, `/couleurs`) |
| Outils | `#outils/droits` (la matrice des droits, ressource par ressource), `#outils/services`, `#outils/accords` |
| Mail | `#mail/messages`, `#mail/messages/m-claire`, `#mail/messages/d-lefevre` |
| Teams | `#teams/discussions/lumen`, `#teams/discussions/claire`, `#teams/brouillons` |
| Téléphone | `#telephone/messages/julien`, `#telephone/notifications`, `#telephone/position` (le sélecteur en haut passe d'un téléphone à l'autre) |
| Contacts | `#contacts/claire` (une collègue vue dans Teams et au courrier), `#contacts/lea` (qui parle aussi à Mika), `#contacts/ines` (dont tu lui as seulement parlé), `#contacts/lumen` (une organisation) |
| Agenda | `#agenda` (Semaine ; Planning sur un téléphone), `#agenda/jour`, `#agenda/semaine`, `#agenda/mois`, `#agenda/planning`, `#agenda/evenement/<id>` (`revue-budget`, `point-lumen@2026-11-23` une occurrence, `inv-afterwork` une invitation, `prop-diner` ce que Mika propose, `dentiste` ajouté par Mika, `mika-relire` son agenda, `lea-diner` partagé avec toi), `#agenda/nouveau`, `#agenda/modifier/<id>` (`escalade@2026-11-26` pose la question du récurrent), `#agenda/partager/<agenda>` (`famille`, `perso`, `lea`), `#agenda/invitations` ; et `#chat/agenda` |
| Carte | `#carte/explorer`, `#carte/itineraire`, `#carte/voyages`, `#carte/voyages/alpes` (et sa carte dans le chat, en bas de `#chat`) |
| Paramètres | `#parametres/compte`, `#parametres/comptes-mail/pro`, `#parametres/teams`, `#parametres/telephones`, `#parametres/partages`, `#parametres/mcp/factures` ; `#parametres/agendas`, `#parametres/agendas/<compte>` (`systeme`, `lumen`, `google`, `outlook` en erreur, `feries`), `#parametres/agendas/brancher` et `/systeme`, `/google` (`/google/sans-appli` : l'application Google n'est pas réglée), `/microsoft`, `/caldav`, `/ical` |
| Outils › Droits d'un agenda | `#outils/droits/ag-<agenda>` (`mon`, `travail`, `perso`, `famille`, `feries`, `lea`) |
| Coffre | `#coffre/<vue>/<entrée>/<onglet>` — vue : `tout`, `favoris`, `cat-<catégorie>` (`perso`, `famille`, `travail`, `banque`, `achats`, `social`, `dev`), `recus`, `partages`, `sante` ; onglet : `partages`, `historique`. Par exemple `#coffre/tout/edf`, `#coffre/cat-perso/edf/historique`, `#coffre/cat-famille/wifi/partages`, `#coffre/cat-dev/github` (code 2FA), `#coffre/sante/leboncoin`, `#coffre/recus/disney` ; et `#chat/coffre`, `#parametres/mcp/factures` |
| Serveurs | `#serveurs/machines` (la liste), `#serveurs/machines/<machine>/<onglet>` — machine : `nas`, `vps` (une procédure à valider, Mika y rebondit), `build` (par rebond), `pi` (clé d'hôte à confirmer), `nuc-lea` (de Léa) ; onglet : `sessions`, `procedures` (`/purger`, la proposée), `acces`. `#serveurs/sessions` (et `?cherche=apt upgrade`), le lecteur `#serveurs/sessions/<session>[/<seconde>]` (`vps-hier-2241`, `build-hier-1820`, `nas-0300`, `vps-1305`), `#serveurs/terminal/vps`, `#serveurs/terminal/pi` ; et `#chat/serveurs`, `#coffre/cat-serveurs/nas-mika`, `#parametres/serveurs` |

## Les notes

Le bouton **Notes**, en haut, ouvre pour chaque écran la liste de ce que le moteur sait déjà faire (« Existe »), de
ce qui est en chantier (« En cours ») et de ce qui manque ou reste à décider, avec les fichiers du moteur. C'est là,
et pas dans l'interface, que la maquette dit ce qui n'existe pas encore.

## Le thème

- Fond blanc et filets, sans aplat gris en clair ; sombre complet. Inter, Inter Display pour les titres.
- La navigation est en haut ; sur un téléphone, elle passe en barre du bas, comme sur Android (huit entrées depuis
  l'écran Projets ; Paramètres s'y dit « Réglages »).
- Chaque écran a une barre de titre : son nom, ses onglets, puis ses actions à droite.
- Un écran tient dans la fenêtre ; chaque liste défile dans son cadre.
- Deux couleurs portent un sens : **l'indigo** de l'app Android pour ce que tu fais, **le rose** de Mika pour ce
  qu'elle fait (ce qu'elle a lu, ce qu'elle propose, ce qu'elle a rédigé).
- Mika a une place fixe, qui ne couvre rien, et qu'on ne déplace pas : son visage (sa VRM, sinon les portraits
  d'Android) au bout de la barre du haut, sur chaque écran et en mode pro, avec son nom et ce qu'elle fait ; dans le
  chat ordinaire, en grand, dans une colonne à droite (son humeur, ce à quoi elle repense, ce qu'elle a promis). Un
  clic sur son visage ou sur son nom ouvre « Ce qu'elle fait ».
- Ctrl K cherche partout : un mail, une personne, une discussion, un outil, un réglage.

## Les fichiers

| Fichier | Rôle |
|---|---|
| `index.html` | le cadre : la barre du haut (son visage au bout), les icônes, la palette |
| `maquette.css` | les jetons (clair, sombre) et les composants communs |
| `maquette.js` | le moteur : routes, barre de titre, la place de Mika (la barre, la colonne du chat), palette, menus, fenêtres, toasts |
| `donnees.js` | qui est connecté, les personnes, l'état de Mika et le fil rouge entre les écrans |
| `mika-vrm.js` | sa VRM (module, HTTP seulement) : son visage dans la barre, son buste dans le chat |
| `ecrans/<écran>.js` et `.css` | un écran chacun : chat, outils, mail, teams, telephone, carte, parametres (et `carte-fond.js`, le fond de France, généré) |
| `ecrans/agenda.js`, `agenda.css`, `agenda-donnees.js` | l'écran Agenda (proposé le 2026-11-23) et ses données d'exemple ; `agenda-parametres.js`, `agenda-droits.js`, `agenda-chat.js` le posent sur Paramètres, Outils › Droits et le chat |
| `ecrans/coffre.js`, `coffre.css`, `coffre-donnees.js` | le Coffre (proposé le 2026-12-01) et ses données d'exemple ; `coffre-ailleurs.js` le pose sur le chat et Paramètres › Services MCP |
| `ecrans/serveurs.js`, `serveurs-terminal.js`, `serveurs.css`, `serveurs-donnees.js` | Serveurs (proposé le 2026-12-02) : la liste, la fiche, les sessions ; le terminal et le lecteur ; le monde fictif de `output/bastion/MONDE.md` ; `serveurs-ailleurs.js` le pose sur le chat, le Coffre et Paramètres |
| `ecrans/serveurs-terminal-chat.js`, `.css` | le chat du terminal (validé le 2026-12-06, ADR 0343) : le fil de la machine dans le panneau « Mika », ses commandes tapées dans ton shell, ses cartes |
| `ecrans/contacts-liens.js`, `contacts-liens.css` | « Son entourage » (validé le 2026-12-07, ADR 0358), posé sur la fiche d'un contact |
| `ecrans/agenda-description.js`, `agenda-description.css` | « À quoi il sert » (proposé le 2026-11-30, ADR 0328), posé sur Paramètres › Agendas et l'Agenda |
| `ecrans/projets2.js`, `-travail.js`, `-diagramme.js`, `-code.js`, `-doc.js`, `-suite.js` | l'écran Projets, seconde maquette : le socle (les trois zones, les formulaires, le panneau qui s'ouvre), « À faire », la grille et la Vue d'ensemble ; Objectifs, Tickets et « Modifier le projet » ; le diagramme des objectifs (leur avancement, ou leur place dans le temps) ; Code ; Documentation (Pages, Images, Décisions, et le petit rendu Markdown de la lecture) ; Activité, Dépendances, Listes |
| `ecrans/projets2.css`, `projets2-zones.css` | ses styles : le cadre et les morceaux partagés ; les trois zones, les formulaires et les vues refaites (l'éditeur à nos couleurs, le graphique, le schéma) |
| `ecrans/projets2-donnees.js` | ses données d'exemple, inventées : un projet « Outils réseau » complet (dépôt, commits et diffs, pull requests, tickets, espace de documentation, décisions…) ; les gestes les modifient en mémoire |
| `ecrans/apps.js`, `apps.css` | l'écran Apps (validé le 2026-11-28) : l'accueil, la barre de titre d'une app, le panneau d'un formulaire, et la vitrine avec son JSON |
| `ecrans/apps-kit.js`, `apps-kit.css`, `apps-icones.js` | le kit d'interface, lu aussi par la maquette Android : le rendu de chaque bloc, ses graphiques, ses formulaires, ses gestes ; sa feuille, qui ne connaît que des variables que chaque client lui donne ; son jeu d'icônes, posé dans la page au chargement |
| `ecrans/apps-donnees.js`, `apps-donnees-rando.js` | les apps d'exemple, inventées : ce que chacune déclare et ce que ses écrans rendraient ; les gestes les modifient en mémoire. Le second fichier est l'app des cas limites |
| `vendor/milkdown-crepe.js`, `.css` | l'éditeur de la documentation : Milkdown, son éditeur Crepe (`@milkdown/crepe`, MIT), en un seul paquet pour navigateur (il expose `window.MikaEditeur`). Fabriqué hors du dépôt : `output/chaines-de-travail/web/v2/editeur/` (`sh empaqueter.sh`). Rien n'est ajouté au `package.json` de `frontend/Web/` : la dépendance du vrai client se décidera au moment du code |

L'API d'un écran est décrite en tête de `maquette.js`.
