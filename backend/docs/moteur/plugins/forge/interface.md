# Les écrans d'une app (ADR 0322)

Une app de la Forge peut avoir des écrans pour les personnes qu'elle sert, dans leurs clients (le client web, l'app
Android), rubrique « Apps ». Ses vues, elles, restent à l'opérateur, dans la console. Ce que Mika lit pour les
écrire : `forge_help interface` et `forge_help composants` ; l'exemple livré : `examples/forge/vitrine/`. Les
routes : `docs/protocole-moi/apps.md`.

| | |
|---|---|
| Manifeste | `adapters/forge/manifest.py` (`interface` : `_interface`, `_screen`) |
| Jeux fermés | `ports/forge_kit.py` (couleurs, tons, icônes, navigations) |
| Port | `ports/forge.py` (`AppInterface`, `AppScreenSpec`, `AppScreenAction`, `ScreenField` ; `call(user=)`, `image`, `on_write`) |
| Le kit | `plugins/forge/kit.py` (le décodeur, ses tables, `described`) |
| Un écran, ses gestes | `plugins/forge/screens.py`, l'action `forge.agir` (`inspect.py`), `forge_test` (`tools.py`) |
| Ses droits | `plugins/forge/access.py` (`screen_reach`) |
| L'API, le direct | `app/domains/forge/` (`reach.py`, `api.py`, `live.py`) |

## Les règles à ne pas casser

- **Une app ne dessine rien.** Un écran est un JSON de blocs d'un vocabulaire fermé ; ni HTML, ni CSS, ni script. Le
  décodeur a le contrat de l'enveloppe des vues : jamais d'exception ni de rendu partiel, clés fermées, types exacts,
  bornes ; le premier défaut refuse l'écran entier et dit son chemin. Un client ne dessine que ce que le décodeur a
  rendu, chacun à sa façon, sans une ligne propre à une app.
- **Le décodeur et le mode d'emploi lisent les mêmes tables** (`BLOCK_SHAPES`, `CELL_SHAPES`, `SHAPES`) : un bloc
  ajouté au kit l'est aux deux, et aux deux clients.
- **Les jeux sont fermés** : une couleur parmi douze, un ton parmi six, une icône du jeu commun. Le rose de Mika n'est
  pas une couleur d'app ; l'indigo du client reste aux gestes de la personne (le bouton `primary`).
- **Un geste nomme une action de son écran**, ses arguments des champs qu'elle déclare ; l'hôte vérifie les données
  (`check_args`) avant d'appeler l'app, comme pour une vue. Il passe par `forge.agir`, en son nom, audité. Ses `args`
  sont fixés : les deux clients ne les montrent pas dans le formulaire et ne les réécrivent pas ; `initial` (un bloc
  `form`) préremplit. Un champ laissé vide arrive vide, jamais à son défaut, qui ne fait que préremplir.
- **Ce qui vient de la personne n'est pas garanti** : `data` et les paramètres d'un écran ne sont vérifiés que contre
  leurs déclarations, pas contre ce que l'écran a proposé. Ce qui est à chacun, l'app le vérifie contre `api.user` (le
  mode d'emploi le lui dit).
- **L'app sait qui regarde, rien d'autre** : `api.user` (`{"key", "name"}`) pendant un écran ou une action d'écran,
  `None` ailleurs. Un rendu gardé l'est pour une personne seule (la personne est dans la clé du cache de l'hôte).
- **Qui ouvre, qui se sert** : les lignes d'accès de son projet, sous `<app>_ecrans` (lire) et `<app>_gestes`
  (agir), lues comme en conversation, par le canal du client, en tête-à-tête. Un geste qui demanderait l'accord du
  propriétaire n'est offert qu'à lui. Une app qui a des secrets ne s'ouvre que promue. Pour qui ne peut que lire, le
  décodeur retire les gestes, après les avoir vérifiés.
- **Le client ne joint jamais un tiers** : une image qu'un écran nomme passe par une adresse signée de ce serveur ;
  l'hôte la va chercher comme les requêtes de l'app (Internet seulement), en reconnaît la sorte à ses premiers octets
  (jamais un SVG), la garde un jour.
- **Le direct** : une app qui écrit dans sa base le dit une fois l'appel fini (`on_write`), sauf pendant un écran (ses
  tables : annoncé, l'écran ouvert se relirait sans fin), et seule qui l'ouvre en
  est prévenue ; ce qui change la liste part à toutes.
- **Un écran qui ne se rend pas** n'est jamais compté contre l'app ; il va dans ses problèmes récents
  (`port.note`, ADR 0161), que son projet lit pour le réparer.

## Quand la place manque

C'est le client qui s'arrange, jamais l'app, qui rend le même JSON à tous. Les règles des deux clients (onglets qui
défilent, gestes sous un menu, table large en fiches, filtres en puces, formulaire en feuille) sont dans les fiches
« Apps » des deux clients (`frontend/Web/docs/apps.md`, `frontend/Android/docs/apps.md`). Sur un téléphone, la navigation est celle que l'app déclare (`nav`) ; la barre du haut
reste à Mika, et sa flèche sort de l'app.
