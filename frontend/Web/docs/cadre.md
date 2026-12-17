# Le cadre et Mika : ce qui entoure tous les écrans

Le cadre (`src/shell/`) : la barre du haut, la barre de titre et les onglets de chaque écran, la barre du bas d'un
téléphone, les routes, la palette Ctrl K, menus, fenêtres et toasts, le thème, les pastilles. Mika (`src/mika/`) : ce
qu'on sait d'elle, son visage, sa VRM. Et la connexion (`src/main.ts`, `src/login/`).

| | |
|---|---|
| Le cadre | `src/shell/` : `shell.ts` (le port typé de `maquette/maquette.js`, `Shell.register`), `router.ts`, `palette.ts`, `float.ts`, `theme.ts`, `icons.ts`, `dom.ts`, `counts.ts`, `ages.ts` |
| Mika | `src/mika/` : `state.ts` (pli des trames, pur), `store.ts` (et ses signaux), `view.ts` et `labels.ts` (ses facettes, « Ce qu'elle fait »), `work.ts`, `face.ts`, `portraits.ts`, `corner.ts`, `greeting.ts`, `vrm.ts` ; `avatar/` (son visage et son corps, purs) |
| Le démarrage et la connexion | `src/start.ts`, `src/lang/choice.ts` (la langue), puis `src/main.ts`, `src/login/`, `src/network/api.ts` |
| Protocole | `backend/docs/protocole-chat.md` (§ 1, § 2 : s'authentifier, ouvrir la connexion) ; `backend/docs/protocole-moi.md` (§ 2) |
| Maquette | `maquette/maquette.js`, `maquette/maquette.css`, `maquette/mika-vrm.js` |
| Décisions | 0065, 0067, 0187, 0252, 0306, 0309, 0319, 0338, 0350, 0352, 0353, 0354, 0369, 0380 |

## Les règles à ne pas casser

- **La langue se pose avant l'application** (`start.ts`, ADR 0380) : les écrans calculent leurs libellés à leur
  chargement, `main.ts` ne s'importe donc jamais en tête. Elle vient de `whoami`, jamais du navigateur ; différente de
  celle qu'on avait retenue, la page se recharge une fois au démarrage (`lang/choice.ts::heard`).
- **Mika n'a qu'un élément** (`#mika-corner`) : son visage dans la pastille du haut, ou en grand dans la colonne du
  chat (`[data-mika-scene]`). Le cadre la gare avant de redessiner un écran et la reloge après (`corner.park()`,
  `corner.lodge()`), comme la maquette.
- **Sa VRM ne se charge que si son coin se voit** (`mika/view.ts::startVrmWhenShown`) : sur un téléphone
  (`MOBILE_QUERY`), son portrait paraît seul, sans charger three ni le modèle ; une fenêtre qui s'élargit la lance,
  une fois.
- **Son visage et son corps ont un jumeau** (ADR 0338) : chaque module de `src/mika/avatar/` porte en tête le module
  Kotlin d'Android qui fait la même chose (`frontend/Android/app/src/main/java/fr/qwartz/mika/avatar3d/`). Une
  règle changée d'un côté se change de l'autre, dans le même lot. Une parole déclenche un geste, une humeur qui
  dérive ne change que la posture (ADR 0067).
- **Chaque bulle d'elle garde son visage** (`StoredMessage.face`, `view.ts::messageFace`) : l'émotion qu'elle avait
  en l'écrivant, pas son humeur du moment.
- **Une fermeture de `/ws` en 4401** (session révoquée, déconnexion, droits changés) repasse par `whoami`, et ne
  montre la connexion que si la session ne vaut plus (`main.ts`).
- **Les pastilles et le nom du compte viennent de `GET /api/moi`** (`counts.ts`) : relus au démarrage, quand le
  direct dit `me`, à chaque ouverture de la connexion et après un geste (`refreshCounts`).
- **Sur un téléphone, un bouton de la barre de titre réduit à son icône garde son nom** (`title` et `aria-label`,
  posés par le cadre) ; seule la barre de titre réduit ses boutons (`tools/styles.test.ts`).

## Le cadre

- Écrire un écran : `shell.register({ id, title, icon, tabs, actions, render, search, count })`, le mode d'emploi en
  tête de `shell.ts` ; un écran qui dessine sa propre barre de titre pose `noHead`.
- Les routes : `#<écran>[/<onglet>[/<objet>]]` (`router.ts`, pur) ; l'accueil est le chat.
- La barre du haut : les douze rubriques dans l'ordre de la maquette, « Rechercher partout », la pastille de Mika,
  le thème, le compte. Ses replis sur un écran large sont dans les feuilles des écrans qui lui ont ajouté une rubrique
  (`src/styles/ecrans/agenda.css`, `src/styles/ecrans/apps.css`, puis `src/styles/ecrans/coffre.css`, la dernière).
- La barre du bas d'un téléphone (`TABBAR_ORDER`) en garde huit : Apps, le Coffre, Carte, Outils et Réglages passent
  sous « Plus » (`TABBAR_PLUS`, ADR 0309, 0322, 0329).
- La palette (Ctrl K, `palette.ts`) : un écran, un onglet, un fil de travail, ce que chaque écran déclare (`search`),
  ou un mot dans le texte des messages chargés ; choisir un message ouvre son fil et l'y montre, surligné un instant.
- Le menu du compte change le thème et déconnecte ; pour une opératrice, il ouvre la console. Le thème se pose avant
  le premier rendu (`index.html`, la même clé que `theme.ts`).
- Une photo de profil qui ne vient pas laisse ses initiales (`dom.ts::keepInitialsOnBrokenPhotos`).

## Mika et la connexion

- Sa pastille (ce qu'elle fait, son humeur) ouvre « Ce qu'elle fait » : les lignes que `mika/view.ts` écrit, que la
  colonne du chat reprend telles quelles.
- `work.ts` (ADR 0306) : où elle en est d'une réponse qu'elle prépare, la ligne et son chrono, pour Mail et Teams.
- Ses portraits pré-rendus (ADR 0065), sa VRM (la sienne, sinon le modèle libre, ADR 0252) et les mouvements de
  l'atelier sont lus ailleurs : le README, « Ce qui est lu ailleurs, jamais copié ». Sans VRM, son portrait ; sans
  portraits, ses ronds ; sans mouvements, une attente procédurale, son visage entier.
- `login/` : la carte de connexion, et celle du premier compte (`needs_bootstrap`, avec le code de premier démarrage
  quand le serveur le demande).

## Ce qu'elle vit sous tes yeux (ADR 0338)

Le chat et les trames écrivent dans le store des signaux (`store.ts::MikaCue`) ; le portrait et la VRM les jouent.

| Signal | D'où | Ce qu'elle fait |
|---|---|---|
| `felt` | une `speech` (`said`), un `emotion_update` (une dérive) | le visage montre l'émotion et son mélange ; une réplique peut porter un geste, une dérive une posture (`src/mika/avatar/gestures.ts` ; d'où viennent les gestes : ADR 0353) |
| `say` | chaque bulle de sa réponse, quand elle paraît (ni une pensée, ni le mode pro, ni le secours d'un échec) | la bouche prononce la bulle, la tête bat ses temps forts, elle prend son souffle avant chaque proposition, `[LAUGH]` devient un rire (un mouvement) et `[SIGH]` un soupir (son souffle) ; sa VRM sous tes yeux, la bulle suivante attend qu'elle ait fini (`src/mika/avatar/utterance.ts`) |
| `read` | ton message envoyé | elle se tait (le reste de sa réponse se montre d'un coup), le lit, les yeux baissés, puis hoche la tête |
| `listen` | ta frappe | elle te regarde, sans détourner les yeux |
| `greet` | le retour sur la page (`greeting.ts`) | un coucou à la mesure de ton absence, un hochement si elle est blessée, fâchée ou fatiguée ; le portrait « wave » |

« Mika écrit… » lui fait lever les yeux de côté, puis, si cela dure, porter la main au menton.
`src/mika/avatar/director.ts` rassemble tout cela et rend, à chaque image, la pose, le port de tête, le regard et
les poids du visage ; `vrm.ts` ne fait que les poser. Par-dessus le mouvement, sa tête se tourne vers toi
(`src/mika/avatar/attention.ts`, mesurée dans la tête que le mouvement a posée), et la caméra suit sa tête sans
tout reprendre : un buste étroit ne perd pas son visage quand une attente se balance. Un VRM 0.x regarde −Z : la
pose se calcule dans le repère d'un VRM 1.0 et passe à la fin.

Rien ne saute (ADR 0350) : un mouvement qui en interrompt un autre part de la pose affichée, un fondu s'allonge quand
le bras a un long chemin à faire (`animator.ts`), la tête bat les temps forts par des ressorts (`spring.ts`), et une
bouche que l'émotion ouvre, un rire par exemple, se referme en sourire quand elle se tait (`faceDriver.ts`).

Elle ne s'arrête jamais tout à fait (ADR 0352) : `src/mika/avatar/overlays.ts` pose sur le mouvement son souffle
(jamais deux cycles pareils, une prise d'air pour parler, les soupirs) et la vie de son corps (une dérive lente, des
changements d'appui, de petites réinstallations ; presque rien endormie). `vrm.ts` les compose avant l'attention et
le port de tête, dans l'ordre d'Android.

On peut lui caresser la tête (ADR 0354) : le pointeur qui va et vient sur le dessus de sa tête (`vrm.ts` le mesure
depuis sa tête, le curseur devient une main), et `src/mika/avatar/petting.ts` dit si c'est une caresse et comment
elle la prend, d'après l'humeur de son visage : les yeux fermés et la tête sous la main, apaisée, ou la tête
retirée. Ce n'est pas un signal du store, et ni un geste ni une parole n'en sont interrompus. Elle le sait
(ADR 0369) : la caresse finie, le metteur en scène en donne la durée au chat, qui envoie la trame `gesture` sans la
mettre en file ; le serveur la lui fait savoir, et elle peut y répondre ou se taire.
