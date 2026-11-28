# § 10. Carte : le fond de carte

Le fond de toutes les cartes des clients (Téléphone › Position, l'écran Carte, les miniatures du chat), servi par ce
serveur seul, à qui est connecté : il n'est à personne (ADR 0193, 0229). D'où viennent ses tuiles se règle dans la
console (Réglages › Carte et téléphone › Carte de sa position) ; ce que fait le moteur : `docs/moteur/carte.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/carte/fond` | ce que le client sait de la carte : prête ou non, ses chemins |
| `GET /api/moi/carte/fond/tiles/{z}/{x}/{y}` | une tuile |
| `GET /api/moi/carte/fond/fonts/{pile}/{plage}.pbf` | une plage de glyphes |
| `GET /api/moi/carte/fond/sprites/v4/{planche}.json` (et `.png`, `@2x`) | les icônes |

## Les règles à ne pas casser

- **Le client ne pose aucune adresse du dehors** : `tiles`, `glyphs` et `sprite` sont des chemins de cette API, à
  poser sur l'adresse du serveur.
- **Le navigateur garde ces réponses un jour** (`Cache-Control: private, max-age=86400`), sous une adresse qui porte
  la version de la source (`?v=<version>`, ou `~<version>/` avant `v4` pour les icônes). `<version>` (douze chiffres
  hexadécimaux) change avec la source : il ne ressert jamais d'une carte ce qu'il gardait d'une autre. Les routes
  l'acceptent et l'ignorent.

## `GET /api/moi/carte/fond`

- `ready`, `reason`, `kind` (`vecteur` : au schéma Protomaps ; `image`), `minzoom`, `maxzoom`, `bounds` (ouest, sud,
  est, nord ; `null` : partout), `attribution`.
- Les chemins : `tiles` (`…/tiles/{z}/{x}/{y}?v=<version>`), `glyphs` (`…/fonts/{fontstack}/{range}.pbf?v=<version>` ;
  `null` sans polices : une carte sans noms), `sprite` (`…/sprites/~<version>/v4`, la planche suit : `/light`,
  `/dark` ; `null` sans icônes).
- Pas prête : `reason`, en mots, et le client garde son plan dessiné. Aucune carte réglée se dit à tous ; d'une carte
  réglée qui ne se lit pas, une personne lit « La carte n'est pas encore prête sur ce serveur. », une opératrice ce
  qui ne va pas (un fichier absent, un serveur injoignable, une archive à refaire).
- Le fond pas branché du tout : `{"ready": false, "reason"}` seuls.

## Les tuiles, les polices, les icônes

- **Une tuile**, telle que l'archive la garde (`Content-Encoding: gzip` pour Protomaps : le navigateur l'ouvre).
  Aucune là (hors de la zone, hors des zooms) : 204, une tuile vide. Aucune carte réglée : 404. La carte ne se lit
  pas : 503, dit à chacun comme `reason`.
- **Une plage de glyphes** (`application/x-protobuf`), de la première police de la pile qui est là ; **une planche
  d'icônes** (`.json` ou `.png`, `@2x` compris, précédée ou non de `~<version>/`). Rien en dehors de leur dossier :
  404 ; aucune carte réglée : 404.
