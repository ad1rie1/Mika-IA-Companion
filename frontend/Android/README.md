# Mika pour Android

Le client de tous les jours sur un téléphone (ADR 0235), pour chaque personne qui a un compte chez Mika : d'abord la
conversation (on lui écrit, on lui envoie des photos et des fichiers, elle répond et, comme dans une vraie
messagerie, elle peut écrire la première quand l'application est fermée), puis, par le tiroir, ce que fait le client
web `frontend/Web/` : Projets, Apps, Mail, Teams, Agenda, Carte, Téléphone, Contacts, Coffre, Serveurs, Outils et Paramètres. On voit aussi ce
qu'elle fait : sa ligne d'état sous son nom, son visage au bout de chaque barre du haut, l'écran « Ce qu'elle fait »,
et Mika en 3D derrière la conversation.

Kotlin, Jetpack Compose, paquet `fr.qwartz.mika`, Android 10 ou plus récent. Le serveur est `backend/`
(`python -m mika serve`). La conversation passe par `backend/docs/protocole-chat.md`, le reste par l'API par personne,
`backend/docs/protocole-moi.md`. La maquette validée des écrans est dans `maquette/` (`maquette/LISEZMOI.md`).

Ici : la construire, l'installer, la tester, la brancher, ses règles communes et la carte de son code. Le reste est
dans ses fiches (en bas), à n'ouvrir que pour le sujet qu'on touche.

## Construire

Sur cette machine : le JDK 25 (`/usr/lib/jvm/java-25-openjdk`) et le SDK Android dans `~/Android/Sdk` (le fichier
`local.properties`, non versionné, pointe dessus).

```bash
(cd frontend/Web && npm ci)
cd frontend/Android
export JAVA_HOME=/usr/lib/jvm/java-25-openjdk
export ANDROID_HOME=~/Android/Sdk
./gradlew assembleDebug
```

- Pour les notifications application fermée, suis [la procédure Firebase](../../backend/deploy/docs/telephone.md)
  avant la construction. Seul `app/google-services.json` va dans le projet Android. Garde la clé privée du compte
  de service sur le serveur. Sans Firebase, la messagerie reste disponible à l'ouverture de l'application.
- Gradle utilise Node.js et les dépendances de `frontend/Web` pour embarquer le modèle libre et le lecteur de
  l'[atelier](../Web/docs/apparence.md). Relance `npm ci` après un changement du fichier de verrouillage.
  Pour utiliser aussi le modèle privé avec Filament, suis [la préparation facultative](docs/mika-dans-le-chat.md#le-modèle-et-le-repli).
- L'APK de débogage est `app/build/outputs/apk/debug/app-debug.apk`. Il s'installe à côté d'une version « release »
  (identifiant `fr.qwartz.mika.debug`, nom « Mika (dev) »). `./gradlew assembleRelease` donne une version minifiée,
  signée avec la clé de débogage : rien n'est publié sur un magasin.
- La machine est partagée et une construction prend environ 2 Gio : lance-la seule, sans démon, à travers la borne
  du dépôt (depuis `frontend/Android/` : `BORNE_MEM=5G BORNE_TEMPS=40m ../../scripts/borne.sh ./gradlew --no-daemon …`).

## Installer

Téléphone en mode développeur avec le débogage USB activé, ou émulateur démarré :

```bash
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

## Tester

```bash
./gradlew testDebugUnitTest          # les tests JVM, sans émulateur
./gradlew lintDebug
./gradlew assembleDebugAndroidTest   # compile les tests instrumentés
./gradlew connectedDebugAndroidTest  # les lance sur un émulateur ou un téléphone branché
node tools/carte_style.mjs --check   # après une mise à jour de @protomaps/basemaps ou de mapstyle.ts
python3 tools/icones.py --check      # les icônes, tirées de la maquette, sont à jour
```

Ce que garde chaque famille de tests, et leurs règles : `docs/tests.md`.

## Se connecter au serveur

L'adresse se saisit à l'écran de connexion (`http://` est ajouté si tu l'omets), avec le nom d'utilisateur et le mot
de passe du compte web. Le mot de passe sert une fois : le serveur rend un jeton propre à ce téléphone, gardé chiffré
par le Keystore, qui vaut jusqu'à ce que tu te déconnectes ou qu'on le révoque.

| Situation | Côté serveur | Adresse dans l'app |
|---|---|---|
| Émulateur sur cette machine | `python -m mika serve` | `http://10.0.2.2:8001` |
| Téléphone en USB | `python -m mika serve` puis `adb reverse tcp:8001 tcp:8001` | `http://localhost:8001` |
| Téléphone sur le Wi-Fi de la maison | `python -m mika serve --host 0.0.0.0` | `http://192.168.x.y:8001` |
| Tailscale | `--host 0.0.0.0` | `http://machine.xxx.ts.net:8001` |
| Hors de chez toi | un mandataire TLS devant (`backend/deploy/README.md`) | `https://mika.example.org` |

- Ne donne pas à `--host` l'adresse Tailscale : une adresse autre que la boucle locale, `0.0.0.0` ou `::` coupe les
  appels de Claude Code (le relais MCP, `relay_base` dans `backend/src/mika/app/server.py`).
- En `http://` hors de Tailscale, l'écran de connexion prévient : le mot de passe et les messages passent en clair.
  Préfère `https://` dès que tu sors de chez toi.
- Un mandataire doit laisser passer `Authorization` et `X-Mika-Presence` à la mise à niveau WebSocket, et ne pas
  couper une connexion silencieuse avant 120 s (`backend/docs/protocole-chat.md` § 7).
- « Ce serveur ne propose pas encore la connexion par jeton » : il est trop ancien pour l'app, mets Mika à jour.
- En version de débogage, « Utiliser un jeton (dev) » accepte un jeton créé à la main (serveur arrêté) :
  `python -m mika token create <compte> --client mobile --label android`.

## Se déconnecter, révoquer un téléphone

- **Se déconnecter** (Paramètres) rend le jeton au serveur et efface du téléphone les messages, les fichiers, les
  vignettes et les notifications ; la file des messages du téléphone se vide, sa position s'efface chez Mika, et
  « Lui dire où je suis » et « Lui montrer mes messages » reviennent à zéro (Firebase oublie aussi ce téléphone). L'adresse et le nom restent
  pré-remplis. Une déconnexion commencée va au bout, même si l'écran qui l'a déclenchée se ferme.
- **Révoquer un téléphone perdu** : depuis un autre de tes téléphones ou le web (Paramètres › Téléphones), dans la
  console (Réglages › Comptes, la page du compte : son jeton porte le nom « Android · fabricant modèle »), ou
  `python -m mika token revoke <id>`. Il est déconnecté à sa prochaine connexion (« Ta session a expiré ou a été
  révoquée — reconnecte-toi. ») et efface ce qu'il gardait.
- **Changer le mot de passe** (Paramètres › Compte, ici ou sur le web) révoque aussi les jetons obtenus avec l'ancien ;
  changé depuis ce téléphone, il se déconnecte aussitôt, en rendant son jeton, et l'écran de connexion dit pourquoi.
- **Révoquer ne défait pas ce que le téléphone a fait** : il écrit comme une session du web (ADR 0235). Une clé
  d'extension Teams qu'il a créée, un partage donné, un service branché, un réglage changé restent : après une perte,
  revois-les dans Paramètres (Comptes Teams, Partages, Services MCP, Boîtes mail).

## Les règles communes

- **Le protocole ne se recopie pas ici** : il est dans `backend/docs/protocole-chat.md` et
  `backend/docs/protocole-moi.md`, et leurs fiches ; une fiche de l'app y renvoie par son §.
- **Rien n'est recalculé côté app** : un écran montre la décision du serveur (droits, niveaux, ce qui attend), et un
  bouton n'existe que si le serveur le permet.
- **Fermée, l'app ne garde aucune connexion** (ADR 0077) : ses messages arrivent par Firebase, chiffrés pour ce
  téléphone ; la position ne se lit qu'au premier plan, les messages du téléphone partent par une file.
- **Ce qui fait sortir des données du téléphone est coupé par défaut** (« Lui dire où je suis », « Lui montrer mes
  messages ») et revient à zéro à la déconnexion : un autre compte n'en hérite jamais.
- **Rien ne se relit à intervalles** : ce qui change est poussé par le direct (`docs/direct.md`, `TimedLoopsTest`).
- **Pas de son** : ni messages vocaux, ni lecture à voix haute ; l'app ne lit ni `speak` ni `voice_profile`, et ôte du
  texte affiché les jetons de voix (`ChatSync`) ; la bouche de Mika en 3D suit le texte (`docs/mika-dans-le-chat.md`).
- **Les couches** : `core`, `data` et `service` ne voient jamais les écrans (`LayersTest`). Le fil, la socket et la
  carte sont des portages du web : un changement de leur comportement se fait des deux côtés
  (`docs/organisation.md`).
- **La maquette validée** (`maquette/`) ne se retouche plus ; son sprite reste la source des icônes
  (`tools/icones.py`).
- **Jamais versionnés** : `app/google-services.json`, la clé d'un compte de service Firebase, le modèle 3D privé et les
  portraits (sous licence de l'acheteur), `local.properties`.

## La carte du code

Les paquets, sous `app/src/main/java/fr/qwartz/mika/` :

| Paquet | Ce qu'il tient |
|---|---|
| `core` | le graphe de l'app (`AppGraph`), les horloges, le premier plan (`AppForeground`), le réseau, la localisation, les cibles des notifications (`DeepLinks`) |
| `data/net` | la socket du chat (`MikaSocket`), les trames (`FrameCodec`, `Topics`), l'adresse du serveur |
| `data/db` | Room : les messages, la file d'envoi, les petites valeurs |
| `data/chat` | le fil (`ChatSync`, `ChatEngine`, `ChatRepository`), les fils de travail (`Strands`) |
| `data/approvals` | les cartes d'accord et leurs règles |
| `data/mind` | l'état de Mika, ses libellés, sa ligne d'état |
| `data/auth` | le jeton chiffré, la connexion, ses erreurs en français |
| `data/files` | les pièces jointes, leur réduction, le brouillon, les partages reçus, les fichiers de Mika |
| `data/location` | « Lui dire où je suis » : ce qui part, le nom du lieu |
| `data/phone` | « Lui montrer mes messages » : le tri, les clés opaques, la file, les réponses proposées |
| `data/push` | ouvrir un message Firebase scellé, dire au serveur où notifier |
| `data/settings` | les réglages de l'app (`SettingsStore`) |
| `data/avatar` | la scène de Mika, ses portraits, la place de sa fenêtre dans le chat |
| `data/moi` | l'API par personne, le direct (`Live`), et un sous-paquet par domaine (`mail`, `teams`, `agenda`, `carte`, `phone`, `contacts`, `vault`, `servers`, `tools`, `settings`, `projects`, `apps`) |
| `service` | qui veut la connexion, les notifications, la réponse depuis une notification, le lecteur des notifications du téléphone |
| `push` | Firebase : le jeton et la réception |
| `share` | « Partager vers Mika », le raccourci de conversation |
| `avatar3d` | Mika en 3D avec le lecteur local du modèle libre ou Filament pour le modèle privé |
| `ui` | la racine (`MikaRoot`), la navigation (`Route`, `Navigation.kt`) |
| `ui/shell`, `ui/components`, `ui/theme` | le cadre des rubriques ; ce que les écrans partagent ; le thème |
| `ui/chat`, `ui/mind`, `ui/viewer`, `ui/login`, `ui/avatar` | la conversation ; « Ce qu'elle fait » ; la visionneuse ; la connexion ; les portraits |
| `ui/map` | ce qui sert à toute carte (MapLibre) |
| `ui/projects`, `ui/apps`, `ui/mail`, `ui/teams`, `ui/agenda`, `ui/carte`, `ui/phone`, `ui/contacts`, `ui/vault`, `ui/servers`, `ui/tools`, `ui/settings` | une rubrique du tiroir chacun, et les pages de Paramètres de son domaine |

Et autour :

| Dossier | Ce qu'il tient |
|---|---|
| `app/src/debug/` | les studios (Mika sans serveur ni compte) |
| `app/src/test/`, `app/src/androidTest/` | les tests JVM, les tests instrumentés |
| `app/src/main/assets/` | le style de la carte (`carte/`), l'émulateur du terminal (`terminal/`, xterm.js) ; le modèle 3D et les portraits (non versionnés) |
| `app/src/main/res/` | les mots (`values/strings.xml`), les icônes (`drawable/ic_m_*.xml`) |
| `app/schemas/` | les schémas de la base Room |
| `tools/` | `vrm_mobile.py` (le modèle 3D), `carte_style.mjs` (le style de la carte), `icones.py` (les icônes), `kit_exemples.py` (les écrans de la vitrine des apps, tels que le serveur les rend), `xterm.py` (l'émulateur du terminal, copié du web) |
| `maquette/` | la maquette validée |
| `avatar-lab/` | le labo des portraits, une page à ouvrir dans un navigateur |

## Les fiches

| Sujet | Ce qu'on y trouve | Fiche |
|---|---|---|
| La conversation | Le fil, les cartes d'accord et « Tout accepter », ses notes de carte, le mode pro et les fils de travail, Rechercher, les fichiers envoyés, partagés et échangés, « Ce qu'elle fait » | `docs/conversation.md` |
| Mika dans le chat | Sa fenêtre flottante, l'apparence de la console, Filament et `vrm_mobile.py`, les mouvements, les portraits et les studios | `docs/mika-dans-le-chat.md` |
| Les notifications et la batterie | Aucune connexion fermée, la présence, Firebase chiffré, quand notifier, répondre depuis une notification | `docs/notifications.md` |
| Sa position, tes messages | « Lui dire où je suis » et sa bulle 📍, « Lui montrer mes messages », ses réponses proposées et leurs gestes | `docs/position-et-messages.md` |
| Le direct | La trame `changed`, le service `Live`, ce que chaque écran relit, rien à intervalles | `docs/direct.md` |
| La carte, côté technique | MapLibre, rien que ce serveur, le style tiré du web, les miniatures, le retour au plan | `docs/carte-maplibre.md` |
| Les tests | Les lancer, leurs règles (fausses API, faux serveur, gardes), ce que garde chaque famille | `docs/tests.md` |
| L'organisation du code | Les couches, l'API par personne, où se range un écran, une page de Paramètres, une icône | `docs/organisation.md` |

Les écrans du tiroir :

| Sujet | Ce qu'on y trouve | Fiche |
|---|---|---|
| Projets | La rubrique après le chat et sa pastille (ce qui t'attend) : l'écran Projets du web en largeur de téléphone, une liste puis son détail en page, un volet « Infos », les formulaires en feuille (ADR 0296) | `docs/projets.md` |
| Apps | Les apps de la Forge qui ont des écrans : leur liste, une app en page sous la barre de Mika, ses trois navigations, le kit dessiné en Compose, ce que le téléphone fait quand la place manque (ADR 0322) | `docs/apps.md` |
| Mail | Tes boîtes et celles qu'on te partage, à leur niveau : les réceptions, les boîtes et leurs dossiers, « Ses brouillons », les filtres, la liseuse, écrire | `docs/mail.md` |
| Teams | Tes comptes Teams et ceux qu'on te partage : les discussions, un fil, « Ses brouillons » quand une de ses réponses attend ta décision | `docs/teams.md` |
| Agenda | Tes agendas et « L'agenda de Mika », en lecture seule ; sa pastille : tes invitations et ce qu'elle propose (ADR 0309) | `docs/agenda.md` |
| Carte | Explorer, Événements, Itinéraire, Voyages ; le plan dessiné quand la carte ne se dessine pas ; les trois sources d'un lieu (ADR 0193 à 0196, 0259) | `docs/carte.md` |
| Téléphone | Messages et Position ; l'état de tes téléphones sous le titre, pas un sélecteur (ADR 0233) | `docs/telephone.md` |
| Contacts | Ceux que Mika connaît pour toi et leurs organisations, le dernier vu d'abord (ADR 0298) | `docs/contacts.md` |
| Coffre | Tes mots de passe : la liste, une entrée et ses onglets, l'empreinte avant d'ouvrir, les captures bloquées, ses cartes dans le chat, le jeton d'un service MCP (ADR 0329) | `docs/coffre.md` |
| Serveurs | Tes machines et celles qu'on te partage : leur fiche, un terminal SSH par le bastion, le lecteur des sessions enregistrées, les demandes de Mika en cartes, les clés SSH du Coffre (ADR 0331 à 0334) | `docs/serveurs.md` |
| Outils | Droits, Services, Accords : chaque case est la décision même du moteur, pour toi (ADR 0208, 0209) | `docs/outils.md` |
| Paramètres | La page racine en groupes, chaque ligne disant où en est ce qu'elle règle ; une seule barre « Enregistrer » | `docs/parametres.md` |
