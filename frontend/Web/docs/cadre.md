# Le cadre et Mika : ce qui entoure tous les écrans

Le cadre (`src/shell/`) : la barre du haut, la barre de titre et les onglets de chaque écran, la barre du bas d'un
téléphone, les routes, la palette Ctrl K, menus, fenêtres et toasts, le thème, les pastilles. Mika (`src/mika/`) : ce
qu'on sait d'elle, son visage, sa VRM. Et la connexion (`src/main.ts`, `src/login/`).

| | |
|---|---|
| Le cadre | `src/shell/` : `shell.ts` (le port typé de `maquette/maquette.js`, `Shell.register`), `router.ts`, `palette.ts`, `float.ts`, `theme.ts`, `icons.ts`, `dom.ts`, `counts.ts`, `ages.ts` |
| Mika | `src/mika/` : `state.ts` (pli des trames, pur), `store.ts`, `view.ts` et `labels.ts` (ses facettes, « Ce qu'elle fait »), `work.ts`, `face.ts`, `portraits.ts`, `corner.ts`, `vrm.ts` |
| La connexion | `src/main.ts`, `src/login/`, `src/network/api.ts` |
| Protocole | `backend/docs/protocole-chat.md` (§ 1, § 2 : s'authentifier, ouvrir la connexion) ; `backend/docs/protocole-moi.md` (§ 2) |
| Maquette | `maquette/maquette.js`, `maquette/maquette.css`, `maquette/mika-vrm.js` |
| Décisions | 0065, 0187, 0252, 0306, 0309, 0319 |

## Les règles à ne pas casser

- **Mika n'a qu'un élément** (`#mika-corner`) : son visage dans la pastille du haut, ou en grand dans la colonne du
  chat (`[data-mika-scene]`). Le cadre la gare avant de redessiner un écran et la reloge après (`corner.park()`,
  `corner.lodge()`), comme la maquette.
- **Sa VRM ne se charge que si son coin se voit** (`mika/view.ts::startVrmWhenShown`) : sur un téléphone
  (`MOBILE_QUERY`), son portrait paraît seul, sans charger three ni le modèle ; une fenêtre qui s'élargit la lance,
  une fois.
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
- Ses portraits pré-rendus (ADR 0065) et sa VRM (la sienne, sinon le modèle libre, ADR 0252) sont lus ailleurs : le
  README, « Ce qui est lu ailleurs, jamais copié ». Sans VRM, son portrait ; sans portraits, ses ronds.
- `login/` : la carte de connexion, et celle du premier compte (`needs_bootstrap`, avec le code de premier démarrage
  quand le serveur le demande).
