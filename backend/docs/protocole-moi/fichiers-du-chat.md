# § 14. Les fichiers du chat

Ce que « Fichiers », en haut du chat, et la visionneuse montrent (ADR 0312) : tout ce que tu as envoyé à Mika (tes
pièces, ADR 0215) et ce qu'elle t'a envoyé (ADR 0062), sur toute ta conversation, pas seulement les messages qu'un
écran a chargés. Le code fait foi dans `app/me/chat.py` ; la conversation elle-même reste sur `/ws`
(`docs/protocole-chat.md`).

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/chat/fichiers` | les fichiers de ta conversation, page par page, ou ceux d'un message |

## `GET /api/moi/chat/fichiers?q=&sorte=&de=&fil=&page=&par=`

→ `{"items", "total", "page", "pages", "per", "counts", "unavailable"}` : du plus récent au plus ancien (dans un
message, dans son ordre).

- **Le fil** : celui que le chat relit (ADR 0215), le fil avec elle sans ses fils de travail ; `fil` : un fil de
  travail (mode pro, ADR 0164 : seuls les messages de ton compte sur ce fil). Les plus anciens messages au-delà d'une
  borne ne se listent pas.
- **Chercher** : `q`, chaque mot dans le **nom** du fichier, sans casse ni accents — jamais dans son contenu ni dans
  ce que Mika en a lu ; `sorte` : `image`, `pdf`, `texte` (texte, Markdown, JSON…), `tableau` (CSV), `autre` ; `de` :
  `toi` ou `mika`. Une autre valeur : 400, `fields`.
- **Page par page** : `page` (à partir de 1 ; au-delà de la dernière, la dernière), `par` (60 au plus). `counts` :
  combien de chaque sorte (`""` : toutes) parmi ce que `q` et `de` gardent, pour les filtres de l'écran ;
  `unavailable` : ceux de la sélection qui ne se téléchargent plus.

## Un fichier

- `key` (sa clé dans la liste : son message et sa place — la même pièce renvoyée a le même `id` dans deux messages),
  `id`, `name` (celui de son message : la même pièce renvoyée sous un autre nom garde, là, le nouveau), `mime`, `size`
  (0 : pas encore connue), `sorte`, `from` (`toi`, `mika`), `at`, `message` (le numéro du message qui le porte),
  `index` (sa place, à partir de 0), `available`.
- Ce qui se télécharge porte `url` (`/files/<id>`, la règle de `docs/protocole-chat.md` : à ce compte seulement). Une
  pièce gardée se télécharge **dès que ses octets sont là**, sans attendre que Mika l'ait lue de près.
- Le reste porte `reason` : `retention` (trop vieux), `budget` (la place), `operator` (retiré par une opératrice),
  `missing` (ses octets perdus, ou retiré avant d'avoir été lu), `unkept` (un message d'avant, jamais gardé).
- `GET /files/<id>` reste un téléchargement (`attachment`, `nosniff`, bac à sable, sans cache) : un écran qui montre un
  fichier en lit les octets et ne l'ouvre jamais comme une page.

## Ceux d'un message

`?message=<numéro>` (avec `fil` s'il est dans un fil de travail) → `{"items"}`, sans page : ce qu'un écran demande d'une
pièce dont il n'a pas encore l'adresse (envoyée d'un autre appareil, ou avant un rechargement). Un message d'une autre
personne : rien, comme un message inconnu. Un numéro qui n'en est pas un : 400.
