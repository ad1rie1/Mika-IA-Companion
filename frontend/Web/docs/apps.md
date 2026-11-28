# L'écran Apps : les apps de la Forge qui ont des écrans pour toi

Les apps que Mika a écrites et qui t'offrent des écrans : les tiennes, puis celles qu'on t'ouvre. Une app ne dessine
rien : son écran est un JSON de blocs d'un vocabulaire fermé, vérifié par le serveur, que ce client dessine sans une
ligne propre à une app.

| | |
|---|---|
| Code | `src/screens/apps/` : `index.ts` (l'état, les lectures, les gestes, le direct), `view.ts` (l'accueil, la barre de titre d'une app, le panneau), `route.ts`, `wire.ts` (les gestes branchés sur la page, seul au DOM) |
| Le kit | `blocks.ts` (ses blocs), `kit.ts` (ses pièces : teintes, liens, boutons, cellules), `charts.ts` (courbes, anneaux, calendrier), `forms.ts` (formulaires, filtres) |
| API | `src/api/apps.ts` |
| Protocole | `backend/docs/protocole-moi/apps.md` (§ 15) ; le kit : `backend/docs/moteur/plugins/forge/interface.md` |
| Feuille | `src/styles/ecrans/apps.css` (le kit et la rubrique, repris de la maquette) |
| Maquette | `maquette/ecrans/apps.js`, `apps-kit.js` |
| Décisions | 0308, 0322 |
| Garde | `tools/appsKit.test.ts` : chaque bloc, chaque sorte de cellule et chaque icône que le serveur laisse passer, ce client sait les dessiner |

## Les règles à ne pas casser

- **Rien de l'app n'est posé en HTML brut** : chaque texte passe par `h()`, le Markdown réduit d'un bloc `text` ne
  fait que gras, italique, code, listes et liens http(s). Un lien du dehors s'ouvre à part, sans référent, seulement
  s'il est http(s) ; un lien `chat` préremplit le champ du chat, il n'envoie rien.
- **Une image ne vient que de ce serveur** (`isServedImage`) : l'adresse signée que le serveur a mise à la place de
  celle de l'app. Toute autre laisse un fond neutre.
- **Le client ne décide d'aucun droit** : sans `can.act`, l'écran vient sans gestes et n'en offre aucun (une case se
  voit, éteinte). Une action que l'écran ne déclare pas n'est pas offerte.
- **Un bloc que ce client ne connaît pas** (un serveur plus récent) montre l'encadré « mets-la à jour », jamais une
  page cassée ; une icône inconnue prend une icône neutre.
- **Quand la place manque, c'est le client qui s'arrange**, jamais l'app : sur un téléphone, deux gestes d'une ligne
  passent sous ⋯, une table de plus de quatre colonnes devient une fiche par ligne, les filtres passent en puces sur
  une rangée qui défile, le panneau d'un formulaire devient une feuille.
- **L'indigo reste à tes gestes** (le bouton principal) ; la couleur de l'app habille le reste.

## L'accueil (`#apps`)

- Entre Projets et Outils dans la barre du haut ; sur un téléphone, sous « Plus ».
- « Tes apps », puis « Partagées avec toi » (de qui, lecture seule ou non) ; chaque tuile : son icône, ses écrans,
  son projet, son état si elle ne tourne pas. Une recherche filtre les tuiles ; « Demander une app à Mika » ouvre le
  chat, une phrase à compléter.

## Une app (`#apps/<app>/<écran>[/<paramètres>]`)

- La barre de titre est à elle : toutes les apps, son nom (un menu : ses écrans par familles, les autres apps), ses
  écrans de navigation en onglets (un écran de détail allume son ancêtre et a son retour), ses gestes (deux, les
  autres sous ⋯), ⋯ (actualiser, son projet, la faire changer par Mika, à propos).
- Les paramètres de l'écran sont dans la route, encodés une fois de plus que le reste : une valeur qui porte `&`,
  `=` ou `/` revient telle quelle. Les filtres et les pages d'une liste changent la route.
- Un geste : une action qui a tout ce qu'il lui faut part tout de suite ; sinon (une valeur requise qui manque, une
  confirmation, `form`) son formulaire s'ouvre dans le panneau. Ses `args` sont fixés : le formulaire ne les montre
  pas et ils partent tels quels ; `initial` (un bloc `form`) préremplit ce qui se montre. Il rend l'écran relu, ou celui où l'app t'envoie ;
  un refus se dit sur le champ, une case refusée revient à son état.
- Une app arrêtée ou en panne le dit, avec pourquoi, son projet et « Demander à Mika ».

## Le direct

Le sujet `apps` : avec le nom de l'app, son écran ouvert se relit ; sans, la liste aussi. Une saisie en cours tient
(l'écran se redessine quand elle s'arrête), le panneau ouvert n'est jamais redessiné, et l'onglet choisi d'un bloc
`tabs` reste le même quand l'écran se relit.
