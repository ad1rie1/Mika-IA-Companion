# L'écran Apps : les apps de la Forge qui ont des écrans

Une rubrique du tiroir après Projets (ADR 0322), sans pastille : les apps que Mika a écrites et qui ont des écrans pour
toi — les tiennes, puis celles qu'on te partage. Une app ne dessine rien : le serveur rend chaque écran en JSON d'un
vocabulaire fermé de blocs (le kit), et l'app Android le dessine en Compose, avec un seul moteur de rendu, sans une
ligne propre à une app.

| | |
|---|---|
| Code | `app/src/main/java/fr/qwartz/mika/ui/apps/` : `AppsScreen.kt` (la liste, `Route.Apps`), `AppPageScreen.kt` (une app, `Route.AppPage` : sa barre, ses navigations, ses feuilles), `AppsViewModels.kt`, le kit (`KitLayout.kt`, `KitContent.kt`, `KitCharts.kt`, `KitImages.kt`, `KitForms.kt`, `KitParts.kt`), `AppIcons.kt` |
| Données | `app/src/main/java/fr/qwartz/mika/data/moi/apps/` : `AppsApi`, `Kit` (les blocs en classes scellées), `KitDecoder`, `AppsRules` (la place qui manque, les gestes, les formulaires, les liens), `KitText` (les nombres, les instants, le Markdown réduit, les courbes) |
| Protocole | `backend/docs/protocole-moi/apps.md` (§ 15) ; le kit : `backend/docs/moteur/plugins/forge/interface.md` |
| Le studio | `app/src/debug/java/fr/qwartz/mika/studio/AppsStudioActivity.kt` : la vitrine du serveur sans serveur ni compte, en trois navigations, en lecture seule, en panne |
| Maquette | `maquette/ecrans/apps.js`, `maquette/ecrans/apps.css` (le kit de la maquette web : `frontend/Web/maquette/ecrans/apps-kit.js`) |
| Décisions | 0322, 0308 |

## Les règles à ne pas casser

- **L'app Android ne dessine que ce que le serveur a rendu.** Un bloc ou une cellule d'une sorte qu'elle ne connaît pas
  (un serveur plus récent) devient un encadré « mets-la à jour », jamais un plantage ; un champ inconnu se tait.
- **La barre du haut est à Mika, jamais à l'app** : sa flèche sort de l'app (vers ce qui y menait) ou remonte d'un écran
  de détail (son `back`, sinon son parent), son visage y reste. Les écrans d'une app au sommet de la pile forment un
  tout (`BackStack.within`) : un onglet les remplace, un détail s'empile, la flèche en sort.
- **C'est l'app Android qui s'arrange quand la place manque** (`AppsRules`) : la navigation que l'app déclare (`nav` :
  onglets qui défilent, barre du bas à cinq destinations sinon quatre et « Plus », tiroir à groupes ouvert par sa ligne
  « ☰ »), le geste principal en bouton flottant et les autres sous ⋮, ceux d'une ligne sous ⋯ dès qu'il y en a deux, une
  table de plus de quatre colonnes en une fiche par ligne, les filtres en puces sur une rangée qui défile, une colonne
  de côté dessous, un formulaire en feuille.
- **L'indigo reste aux gestes de la personne** (le bouton `primary`, le bouton flottant) ; la couleur de l'app habille
  le reste. Le rose reste à Mika (« Demander à Mika »).
- **Aucun geste pour qui ne peut que lire** : le serveur les retire de l'écran ; rien ne s'offre sans `can.act`.
- **Les `args` d'un geste sont fixés** (`AppsRules.asked`) : sa feuille ou son bloc `form` ne montrent pas ces champs
  et ne les réécrivent pas ; `initial` (un bloc `form`) préremplit ce qui se montre.
- **Un geste ne part qu'une fois**, avec sa clé d'envoi ; il rend l'écran relu, ou l'écran où l'app t'envoie (`go`). Une
  action à confirmer, ou à qui il manque un champ requis, ouvre son formulaire ; un refus s'écrit sous son champ.
- **Une image ne vient que de ce serveur** (`/api/moi/apps/<app>/image`, signée), chargée sous le jeton ; toute autre
  adresse ne se charge pas. Un lien du dehors ne s'ouvre que s'il est http(s) ; un lien vers le chat le préremplit,
  rien ne part.
- **Le direct** (`apps`) : une app nommée relit son écran ouvert, sans clé la liste ; une saisie en cours et le
  défilement tiennent. Rien ne se relit à intervalles.

## Les icônes

Les 135 noms du jeu fermé (`KitSets.ICONS`) sont dans le sprite de la maquette, tirés en vecteurs par `tools/icones.py`
et nommés un à un dans `AppIcons` (`AppIconsTest` vérifie le jeu entier).

## Les tests

`KitDecoderTest` lit chaque écran de la vitrine tel que le vrai kit du serveur le rend (`app/src/test/resources/apps/`,
refaits par `tools/kit_exemples.py`, qui refait aussi ceux du studio) ; `AppsRulesTest`,
`KitTextTest`, `AppsApiTest` (contre un faux serveur), `AppsModelTest` (contre `FakeAppsApi`), `AppIconsTest`.
