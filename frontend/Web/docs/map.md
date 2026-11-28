# `src/map/` : ce que toute carte partage

Le fond de carte, la carte MapLibre, son plan dessiné de repli et les miniatures, pour l'écran Carte
(`docs/carte.md`), la Position du Téléphone (`docs/telephone.md`) et les notes de carte du chat (`docs/chat.md`).

| | |
|---|---|
| Code | `src/map/` |
| API | `src/api/carte.ts` (le fond, `GET /api/moi/carte/fond`) |
| Protocole | `backend/docs/protocole-moi/carte/fond.md` |
| Décisions | 0193, 0194, 0196, 0229 |

## Les règles à ne pas casser

- **Une carte ne joint que ce serveur** (ADR 0193) : tuiles, polices et icônes sont des chemins de l'API, demandés
  avec la session.
- **Ces chemins se posent sur l'adresse absolue du serveur** : MapLibre lit ses tuiles dans un travailleur né d'une
  adresse `blob:`, où un chemin seul ne se résout pas. Construit sans `VITE_BACKEND_ORIGIN`, le client prend
  l'adresse de la page.
- **Le nord reste en haut** : ni rotation ni inclinaison, donc pas de boussole.
- **Une carte qui ne se dessine pas** (pas de WebGL, MapLibre qui ne vient pas, ses tuiles en échec de suite) laisse
  le plan dessiné et sa note, sans réessayer à chaque dessin, jusqu'à une autre carte servie.
- **Le plan dessiné n'invente aucune rue** : un fond quadrillé, les tracés, les épingles et la position à leur place.
- **Les miniatures vivantes sont en nombre borné** (chacune tient un contexte WebGL) ; au-delà, le plan reste. Aucune
  ne demande d'itinéraire : un voyage s'y dessine en reliant ses arrêts.
- **Rien de la carte n'alourdit le premier chargement** : MapLibre, le style et la vue viennent à part, à la première
  carte qui paraît (`load.ts`) ; un chargement en échec le reste jusqu'au rechargement de la page.
- **L'app Android porte ce dossier** (`SceneMap`, `MiniMaps`, `LiveRefusal` :
  `frontend/Android/docs/carte-maplibre.md`) et tire son style de `mapstyle.ts` par
  `frontend/Android/tools/carte_style.mjs`, que rien ne lance d'office : un changement de leur comportement se reporte
  là-bas, puis `node frontend/Android/tools/carte_style.mjs --check`.

## Les modules

- `info.ts` : le fond servi (ADR 0229), lu une fois pour la page, relu quand un écran se relit et que sa copie a
  vieilli (`Cached`, aucune minuterie) ; une autre carte servie se repose sur celle qui est ouverte (`restyle`).
- `base.ts` : une carte MapLibre (l'adresse absolue, la session, les commandes en français, le thème qui suit).
- `live.ts` : le cycle de vie d'une carte vivante, le même pour la Carte et la Position du Téléphone ; seul le
  dernier montage demandé se pose. Ce qui est propre à chaque écran (sa scène, son cadrage, ses gestes) reste chez lui.
- `scene.ts` (ce qu'une carte montre et comment une vue la cadre), `drawn.ts` (son plan), `view.ts` (`MapView`, la
  même scène sur la vraie carte).
- `mapstyle.ts` : le style Protomaps, clair ou sombre, sans les points d'intérêt qui n'apprennent rien.
- `polyline.ts` : `decodePolyline6`, la même règle que `backend/src/mika/ports/maps.py`.
- `notes.ts`, `cards.ts`, `minis.ts` : les notes de carte d'un message (ADR 0196), leur miniature, les miniatures
  d'une liste qui défile ; ce qu'elles montrent se lit une fois pour la page, chat et écran Carte ensemble.
- `words.ts` : la seule table des libellés d'un trajet (distances, durées, ce qu'il évite, dates d'un voyage).
