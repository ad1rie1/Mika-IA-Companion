# Mika — le client de tous les jours (`frontend/Web`)

Le client web de chaque personne qui a un compte (ADR 0187) : le chat avec Mika (et le mode pro pour une
opératrice), puis Projets, Apps, Outils, Mail, Teams, Téléphone, Agenda, Contacts, Coffre, Serveurs, Carte et Paramètres. Il a
la forme de la maquette validée (`maquette/`, à ne pas modifier) et parle au moteur par le protocole du chat
(`backend/docs/protocole-chat.md`) et par l'API par personne (`backend/docs/protocole-moi.md`) : chaque écran ne
montre que ce qui est à la personne connectée, ou qu'on lui partage (ADR 0188). La console des opérateurs est
ailleurs (`backend/docs/console-carte.md`) ; l'app Android montre les mêmes écrans sur la même API
(`frontend/Android/README.md`, ADR 0235).

Cette page dit ce qui vaut pour tout le client et où est la fiche de chaque écran. Dans ces pages, un chemin du
client part de `frontend/Web/src/` (`screens/mail/`), sauf ceux qui commencent par `src/`, `maquette/`, `tools/` ou
`docs/`, qui partent de `frontend/Web/` ; un chemin qui commence par `backend/` ou `frontend/` part de la racine du
dépôt.

## Le lancer, le tester, le construire

Utilise Node.js 24 LTS (ou la branche 22 à partir de 22.12) et npm. Commence par
[lancer le moteur, créer le compte opérateur et choisir un modèle](../../backend/README.md).
Laisse le moteur en marche et ouvre un second terminal à la racine du dépôt.

```bash
cd frontend/Web
npm ci
npm run dev
```

Ouvre [le chat](http://localhost:4173) et utilise le compte de la [console](http://localhost:8001/admin/).
Le moteur écoute par défaut sur `http://localhost:8001`. Garde le même nom d'hôte pour les deux pages afin que
le navigateur retrouve les cookies de session et de protection CSRF.

| Depuis `frontend/Web/` | Résultat |
|---|---|
| `npm run atelier` | Reconstruit uniquement l'éditeur 3D de la console. |
| `npm test` | Lance les tests de `src/` et les contrôles de `tools/` décrits dans [la structure](docs/structure.md). |
| `npm run build` | Vérifie les types, construit l'atelier dans le moteur puis produit le chat dans `dist/`. |
| `npm run preview` | Affiche le dernier build sur le port 4173. Arrête d'abord `npm run dev` pour libérer ce port. |

### Changer d'adresse

- **Moteur sur un autre port.** Copie [`.env.example`](.env.example) en `.env.local`, indique par exemple
  `VITE_BACKEND_ORIGIN=http://localhost:8010` pour un moteur lancé avec `serve --port 8010`, puis relance Vite.
  Saisis l'origine sans barre finale. Les variables `VITE_*` sont lisibles dans le navigateur, garde les secrets
  sur le serveur.
- **Client sur une autre origine.** Par défaut le moteur accepte en HTTP les ports 3000 et 4173 de
  `localhost` et de `127.0.0.1`. L'option `serve --origin <origine du client>` remplace cette liste.
  Répète `--origin` pour chaque origine à conserver.
- **Chat et moteur derrière le même domaine HTTPS.** Construis le chat avec `VITE_BACKEND_ORIGIN=` vide
  pour joindre le moteur via le domaine de la page. Suis [le guide HTTPS](../../backend/deploy/docs/mandataire.md)
  pour le routage et les fichiers à servir.

### Changer de langue

`MIKA_LANGUAGE=en` dans le `.env` du moteur (`backend/.env`), puis relance le moteur : l'interface passe en anglais
au rechargement suivant, sans reconstruire le client. `fr` ou rien, en français (ADR 0380). Les textes que le serveur
écrit, et Mika elle-même, suivent la même variable (ADR 0381).

Pour une capture, `?vrm=0` coupe la VRM (portrait seul) et `?theme=dark` ou `?theme=light` force le thème
sans le retenir.

## Personnaliser Mika

L'[atelier 3D](docs/apparence.md) se trouve dans la console, sous **Réglages › Personnage › Apparence**.
Il est aussi construit par `npm run dev` et `npm run build`. En présence d'un profil actif, le chat web lit
`/ext/models/mika-libre.vrm` et applique le même profil. À la désactivation, il retrouve le choix de modèle ci-dessous.
Le [chat Android](../Android/docs/mika-dans-le-chat.md) applique ce profil au modèle libre embarqué dans l'APK.
Les modifications de l'éditeur demandent de relancer `npm run atelier` puis de recharger la page de la console.

## Connecter ses comptes

Les guides [Google Agenda](../../backend/deploy/docs/google.md) et
[Microsoft Entra pour Outlook et le courrier](../../backend/deploy/docs/microsoft.md) distinguent les
réglages de l'opérateur des autorisations à donner dans ton espace. Les secrets restent sur le serveur.
Consulte [le guide HTTPS](../../backend/deploy/docs/mandataire.md) pour héberger le client sur ton domaine.

## Les règles de tous les écrans

- **À chacun ce qui est à lui** (ADR 0187, 0188). Jamais la ressource d'une autre, jamais une règle recopiée : un
  droit, une case, un bouton viennent du serveur (`can`, `rights`), et le client ne recalcule rien. Ce qu'un niveau de
  partage ne permet pas n'est pas offert.
- **Ce que l'API ne sert pas ne s'invente pas** ; ce qu'elle ne fait pas encore, l'écran le dit au lieu de le
  feindre. Un geste refusé se dit sur place, avec les mots du serveur.
- **Un écran naît d'une maquette validée** (ADR 0291), et le rendu reprend ses classes et ses adresses ; `maquette/`
  ne se modifie pas.
- **La forme** (ADR 0187) : la navigation en haut (une barre en bas sur un téléphone), du blanc à filets, toute la
  largeur, l'indigo pour ce que tu fais, le rose pour ce que fait Mika ; un seul verbe pour lui demander d'écrire,
  « Préremplir avec Mika ». Chaque écran vaut en clair et en sombre, et sur un téléphone.
- **Rien du serveur n'est posé en HTML brut** : tout texte passe par `h()` (`shell/dom.ts`) ; un texte venu d'ailleurs
  est cité, échappé ; un lien vers le dehors ne s'ouvre que s'il est http ou https, dans un autre onglet, sans
  référent.
- **Tout texte qui se lit passe par `tr`** et a son anglais (ADR 0380, `docs/structure.md`).
- **Une écriture passe par `sendJson` ou `sendForm`** (`api/moi.ts`), les seuls chemins qui portent le jeton CSRF.
- **Ce qui est commun n'importe aucun écran**, et aucun écran de domaine n'importe Paramètres
  (`tools/layers.test.ts`, `docs/structure.md`).
- **Mika n'a qu'un élément**, que le cadre gare et reloge d'un écran à l'autre ; on ne la déplace pas
  (`docs/cadre.md`).

## Le direct

Rien ne se relit à intervalles (ADR 0308) : le serveur pousse sur `/ws` une trame `changed` qui dit quoi a changé
(`backend/docs/protocole-moi.md`, § 2 bis, la seule source des sujets), et l'écran relit la route qu'il montre.

- `live/live.ts` est le seul à lire la trame ; un écran s'y abonne au sujet de ce qu'il montre.
- Une lecture à la fois ; un écran au second plan, ou l'onglet caché, se relit à son retour ; à chaque ouverture de
  la connexion, ce qui est affiché se relit une fois (rien n'est rattrapé).
- Ce qui ne doit pas sauter sous les doigts tient : une sélection, une saisie, le défilement.
- Toute minuterie qui relit est nommée, avec sa raison, dans `tools/timers.test.ts`, qui échoue sur toute autre.
- Le détail : `docs/direct.md`.

## Ce qui est lu ailleurs, jamais copié

`tools/extAssets.ts` sert en développement et en aperçu, sous des adresses stables, des fichiers qui restent où ils
sont :

| Adresse | Fichiers |
|---|---|
| `/ext/fonts/…` | `backend/src/mika/inspector/static/fonts/` (Inter, Inter Display) |
| `/ext/avatar/…` | `frontend/Android/app/src/main/assets/avatar/` (ses portraits et `manifest.json`, sous licence, non versionnés) |
| `/ext/models/…` | `frontend/Assets/models/` (`default.vrm`, la sienne, non versionnée ; sinon `mika-libre.vrm`, le modèle libre du dépôt, ADR 0252) |
| `/ext/motions/…` | `frontend/Assets/atelier/motions/` (les mouvements de l'atelier, `*.json.gz`, versionnés, ADR 0338) |
| `/ext/animations/manifest.json` | `frontend/Assets/animations/manifest.json` (leurs poids, leurs durées, leurs fondus) |

- En production, sers ces chemins à côté de `dist/`. Le chat utilise toujours `/ext/models/mika-libre.vrm`
  quand un profil de l'atelier est actif. `VITE_MIKA_VRM_URL` remplace la recherche de modèle uniquement
  sans profil actif. `VITE_MIKA_AVATAR_URL` change le dossier des portraits. Ces deux variables se règlent
  avant la construction du chat.
- En développement et en aperçu, les fichiers VRM du dossier `frontend/Assets/models/` sont téléchargeables
  via `/ext/models/`. Garde les modèles privés hors des répertoires exposés sur Internet.
- Sans police, la page prend celle du système ; sans portraits, ses ronds restent à leur couleur ; sans aucune des
  deux VRM, son portrait reste ; sans mouvements, sa VRM garde une attente procédurale et tout son visage.
- Une carte ne joint que ce serveur (`docs/map.md`). Une photo d'un lieu ou d'un profil Teams ne vient que de lui
  (`api/carte.ts::photoUrl`, `api/teams.ts::teamsPhotoUrl`).
- Les seules adresses du dehors dans le code sont des liens qu'on ouvre soi-même (`screens/carte/sources.ts::outLink`)
  et les espaces de noms XML (SVG, GPX) : aucune requête ne les joint.

## La carte de `src/`

| Dossier | Ce qu'il tient |
|---|---|
| `src/start.ts` | Le tout début : la langue de l'installation, les feuilles de style, puis `main.ts` |
| `src/lang/` | La langue de l'interface : `tr`, le catalogue anglais, un fichier par écran (ADR 0380, `docs/structure.md`) |
| `src/main.ts` | L'application : `whoami()`, puis la connexion ou l'application ; le direct branché sur chaque connexion (`docs/cadre.md`) |
| `src/login/` | La carte de connexion, et celle du premier compte |
| `src/network/`, `src/types/`, `src/ui/` | Les modules purs du chat et de la connexion, repris de l'ancien client en 3D (ADR 0319) et portés dans l'app Android : la session et `/ws`, les trames, le fil, les accords, les fils de travail, les bulles |
| `src/api/` | Un client typé par domaine de `/api/moi`, sur `api/moi.ts` |
| `src/live/` | Le direct (`docs/direct.md`) |
| `src/shell/` | Le cadre, porté de `maquette/maquette.js` : barres, routes, palette, menus, fenêtres, toasts, thème, pastilles, âges (`docs/cadre.md`) |
| `src/mika/` | Ce qu'on sait d'elle, son visage, ses portraits, sa VRM (`docs/cadre.md`) |
| `src/map/` | Ce que toute carte partage : le fond, MapLibre, le plan dessiné, les miniatures (`docs/map.md`) |
| `src/shared/` | Ce que plusieurs écrans partagent : lectures gardées, dates et textes, écrire un message, destinataires, le kit des réglages, règles d'envoi, partages (`docs/structure.md`) |
| `src/screens/` | Un dossier par écran ; les pages de réglages d'un domaine sont dans le sien |
| `src/styles/` | `base.css` et `chat.css` portés de la maquette, `ecrans/` pour chaque écran, `app.css` pour ce qu'elle ne montrait pas |
| `tools/` | `extAssets.ts` (le greffon de Vite qui sert `/ext/`) et les gardes : couches, minuteries, fenêtres, paquets déclarés, feuilles, traductions |

## Les écrans et leurs fiches

| Écran | Ce qu'il fait | Fiche |
|---|---|---|
| Chat | Le fil, le champ, les cartes d'accord, les fichiers et leur visionneuse, ses notes de carte en miniatures, sa colonne ; le mode pro, 👍/👎, « Tout accepter » pour une opératrice | `docs/chat.md` |
| Projets | « À faire », la grille, la fiche d'un projet (objectifs et diagramme, tickets, activité, dépendances, listes, réglages), son code (fichiers, commits, pull requests, CI) et sa documentation (l'éditeur Milkdown) | `docs/projets.md` |
| Apps | Les apps de la Forge qui ont des écrans pour toi : leur accueil, chaque app dessinée par le kit (ADR 0322), ses gestes, son direct | `docs/apps.md` |
| Mail | Tes boîtes et celles qu'on te partage, la liste et la liseuse, ce que son tri en a fait, ranger, écrire, « Préremplir », « Corriger », ses brouillons ; Paramètres › Comptes mail | `docs/mail.md` |
| Teams | Tes discussions et leur fil, réactions, photos, « Citer », écrire par l'extension, « Préremplir », ses réponses ; Paramètres › Teams | `docs/teams.md` |
| Téléphone | Les conversations lues par l'application, ses propositions, ta position sur la carte ; Paramètres › Téléphones | `docs/telephone.md` |
| Agenda | Tous tes agendas et celui de Mika, les vues, la fiche et la fenêtre d'un événement, les invitations, ce qu'elle propose, partager ; Paramètres › Agendas, Outils › « Tes agendas » | `docs/agenda.md` |
| Contacts | Ceux que Mika connaît pour toi, leur fiche, ce qu'elle en sait, les oublier | `docs/contacts.md` |
| Coffre | Tes mots de passe, clés d'API et notes sécurisées, ce qu'on te partage : révéler, copier, le code 2FA, écrire, les catégories, partager, l'historique, importer ; ses cartes dans le chat | `docs/coffre.md` |
| Serveurs | Tes machines et celles qu'on te partage : « À voir », la fiche (Aperçu, Sessions, Procédures, Accès), le terminal (xterm.js, chargé à part) et, pour une opératrice, le fil de travail de la machine à côté, qui n'a prise que sur la session de son onglet (ADR 0343), le lecteur des sessions enregistrées ; ses cartes dans le chat ; Paramètres › Serveurs | `docs/serveurs.md` |
| Carte | Explorer et la fiche d'un lieu, Événements, Itinéraire, Voyages ; ce que le client ménage du serveur | `docs/carte.md` |
| Outils | La matrice de tes droits, outil par outil, ses services ; Paramètres › Services MCP | `docs/outils.md` |
| Paramètres | Le cadre des pages de réglages, ses routes d'action, Compte et Partages | `docs/parametres.md` |
| Le cadre et Mika | Les barres du haut et du bas, les routes, la palette Ctrl K, les pastilles, son élément unique, sa VRM, la connexion | `docs/cadre.md` |
| Le direct | La trame `changed` reçue, ce qu'un écran relit et quand, les minuteries admises, les âges | `docs/direct.md` |
| Les cartes | Ce que toute carte partage (`src/map/`) : le fond, MapLibre, le plan dessiné, les miniatures | `docs/map.md` |
| Ranger le code | Les couches, où va un morceau neuf, les gardes de `tools/` | `docs/structure.md` |
