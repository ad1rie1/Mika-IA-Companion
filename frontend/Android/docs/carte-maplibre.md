# La carte, côté technique : MapLibre

Toutes les cartes de l'app (l'écran Carte, Téléphone › Position, les miniatures de la Carte et du chat) dessinent par
MapLibre Native le fond que sert ce serveur, et lui seul (ADR 0193, 0229). Ce que montre l'écran Carte :
`docs/carte.md`.

| | |
|---|---|
| Ce que toute carte partage | `app/src/main/java/fr/qwartz/mika/ui/map/` : `MapBase.kt` (`MapKit`, MapLibre réglé une fois ; `MapFondViewModel`, le fond ; `LiveRefusal`), `SceneMap.kt`, `LiveMap.kt` (le `MapView`), `ScenePlan.kt`, `PinImages.kt`, `MiniMaps.kt` |
| Sans écran | `app/src/main/java/fr/qwartz/mika/data/moi/carte/` : `MapHttp`, `CarteStyle`, `Scene`, `Polyline`, `MapGeo`, `CarteRules` |
| Le style | `tools/carte_style.mjs`, qui écrit `app/src/main/assets/carte/` et `app/src/test/resources/carte/styles-web.json` |
| Protocole | `backend/docs/protocole-moi/carte/fond.md` (`GET /api/moi/carte/fond`, les tuiles, les polices, les planches) |
| Décisions | 0193, 0194, 0229, 0235, 0295 |

## Les règles à ne pas casser

- **Rien ne part ailleurs que chez ce serveur.** Ni clé, ni télémétrie, ni tuiles par défaut : MapLibre ne reçoit que
  le style de l'app, en JSON, jamais une adresse de style. Ses requêtes passent par `MapHttp`, posé une fois pour le
  processus (`HttpRequestUtil.setOkHttpClient`) : le jeton vers le serveur de la session seulement
  (`BearerInterceptor`), toute autre adresse refusée sur place, sans un octet sur le réseau (`SameServerOnly`).
- **Aucune redirection ne se suit** (`followRedirects(false)`) : le filtre ne voit que la première adresse. Une 30x
  arrive à MapLibre telle quelle, une tuile en échec.
- **Logo, boussole et bouton des mentions coupés** (ils ouvriraient des liens) : l'app écrit la mention du serveur.
- **La variante OpenGL ES** (`org.maplibre.gl:android-sdk-opengl`) : depuis la 13, `android-sdk` est Vulkan. OpenGL
  ES se dessine sur tous les téléphones d'Android 10 et sur l'émulateur, en surface comme en texture.
- **Un échec reste à la carte où il s'est produit** (`LiveRefusal`, comme `live.ts` et `minis.ts` du web) : les
  autres cartes de la session n'en savent rien.
- **Le cache des tuiles de MapLibre n'est pas vidé à la déconnexion**, et c'est voulu : le fond est le même pour tous
  les comptes et ne porte ni jeton (il part dans l'en-tête) ni donnée personnelle ; sa seule trace, les zones vues.
- **En arrière-plan, rien** : la carte suit le cycle de vie de l'écran (`onStart` … `onDestroy` du `MapView`), ne
  dessine rien et ne relit pas le fond.

## Le fond servi

`GET /api/moi/carte/fond` dit s'il est prêt, sa sorte (vectorielle au schéma Protomaps, ou en images), ses zooms, sa
zone, sa mention, et ses chemins. Il se lit à la première carte montrée et se relit au retour d'une carte à l'écran,
pas plus souvent qu'une borne, sans minuterie (`MapFondViewModel`) : il ne change qu'avec les cartes refaites
(ADR 0295).

## Le style, tiré du web

- `tools/carte_style.mjs` importe `frontend/Web/src/map/mapstyle.ts` (Node 24 lit le TypeScript) et
  `@protomaps/basemaps` depuis `frontend/Web/node_modules`, et écrit les calques clairs et sombres (sans les points
  d'intérêt qui n'apprennent rien, `QUIET_POIS`) dans `style-clair.json` et `style-sombre.json`, versionnés.
- Au chargement, `CarteStyle` y pose ce que dit le serveur (ses tuiles, ses polices, sa planche `light` ou `dark`, ses
  zooms, sa zone, sa mention) et retire, comme le web, les noms sans polices et les icônes sans planche ; une carte en
  images reçoit un style raster simple.
- Cette moitié est récrite en Kotlin : l'outil écrit aussi le style complet que le web compose pour quelques cartes
  servies types (`styles-web.json`), et `CarteStyleTest` vérifie que `CarteStyle` compose le même.
- **Lancer `--check` après une mise à jour de `@protomaps/basemaps` (`npm install` dans `frontend/Web/`) ou une
  retouche de `mapstyle.ts`** : rien ne le lance d'office. S'il échoue, réécrire, puis lancer les tests JVM :
  `CarteStyleTest` échoue tant que `CarteStyle.kt` ne suit pas ce que le web a changé hors de ses calques.

  ```bash
  node frontend/Android/tools/carte_style.mjs           # réécrit les deux styles et leurs références
  node frontend/Android/tools/carte_style.mjs --check   # échoue si l'un d'eux a vieilli
  ```

## Ce qu'elle montre (`SceneMap`, porté de `frontend/Web/src/map/`)

- Une scène (`Scene`) : des épingles numérotées (roses pour ce que Mika a fait), des secondaires dessinées en images
  (`PinImages` : sans les polices du serveur), des tracés (`decodePolyline6`), ta position et sa précision.
- Cadrée sur ce qu'elle montre, en évitant ce que la recherche et la feuille couvrent ; le nord en haut, ni rotation
  ni inclinaison ; le thème suit l'app.
- **Les miniatures** (`MiniMaps`, porté de `minis.ts`) : d'abord le plan, puis une vraie carte non interactive (une
  vue de texture, le doigt laissé à la liste). Ce qu'elles montrent se lit une fois pour la session (`MiniStore`) ;
  un petit nombre de vraies cartes à la fois (`MiniSlots`), et une miniature sortie de la vue rend sa place.
- **Le plan revient** quand le fond n'est pas prêt (sa raison est dite), qu'il ne couvre pas la scène, que des tuiles
  échouent d'affilée, que MapLibre ne se charge pas ou que le style ne se lit pas (`LiveFailure`). Un écran se
  contente d'un point couvert (`liveWanted`) ; une miniature veut **tous** ses points, épingles et bouts de tracés
  (`miniWanted`). L'écran réessaie rouvert ou quand le fond change ; une miniature, quand sa liste renaît.
