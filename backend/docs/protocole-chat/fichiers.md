# § 6. Les fichiers

Les fichiers d'un message, les siens et ceux de la personne, et leur téléchargement. Le code fait foi dans
`adapters/web/protocol.py` (`shared_item` : une entrée d'`attachments`) et `adapters/web/app.py` (`/files/…`). Tous
les fichiers d'une conversation, page par page : `docs/protocole-moi/fichiers-du-chat.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /files/<id>` | télécharger un fichier d'un message |

## Les règles à ne pas casser

- **Pas à toi, c'est inconnu** : un fichier d'une autre personne répond le même 404 qu'un fichier qui n'existe pas.
- **Rien ne s'exécute dans une page** : un fichier part en pièce jointe, sous un type sûr seulement.
- **Retiré n'est pas oublié** : retiré, il reste dans le fil, `available` faux ; ceux d'une personne qu'on fait
  oublier disparaissent avec ses lignes du fil.

## Une entrée d'`attachments`

| Champ | Sens |
|---|---|
| `id` | 32 caractères hexadécimaux |
| `name`, `mime`, `size` | le nom, le type déclaré (`text/markdown`… : il choisit l'application qui l'ouvrira), la taille en octets |
| `kind` | `image` ou `file` ; pour une pièce de la personne, aussi `audio` |
| `url` | `/files/<id>`, relatif au serveur |
| `available` | faux une fois retiré : par la rétention (l'âge, ou un volume par personne) ou par un opérateur (ADR 0205) |

- Un fichier de Mika porte tous ces champs. Une trame sans texte et une pensée à voix haute portent `attachments: []`.
- Une pièce **de la personne** porte `name` et `kind` ; gardée (ADR 0106), elle porte aussi les autres champs, sa
  propre copie (ADR 0215), dès que ses octets sont gardés, avant que Mika l'ait lue de près (ADR 0312) : `size` vaut 0
  jusqu'à cette lecture. Une pièce jamais gardée n'a que son nom. L'ADR 0106 (« elle ne renvoie jamais une pièce
  reçue ») vise ses outils, pas cette copie.

## `GET /files/<id>`

Avec le jeton (ou la session d'un navigateur), pour un fichier parti avec un de ses messages dans le fil de ce compte,
ou une pièce que ce compte lui a envoyée. 200 en pièce jointe : `Content-Disposition: attachment; filename*=UTF-8''…`,
`X-Content-Type-Options: nosniff`, `Cache-Control: no-store`, `Content-Security-Policy: sandbox; default-src 'none'` ;
le type n'est annoncé que parmi des types sûrs (texte, Markdown, CSV, JSON, PNG, JPEG, WebP, GIF, PDF), sinon
`application/octet-stream`.

- 401 : pas de compte (y compris un jeton posé à côté d'une `Origin`, sans cookie).
- 404 : un fichier inconnu **ou** pas à toi ; un identifiant mal formé, avant même de regarder le compte.
- 410 : un fichier retiré, ou dont les octets manquent. 429 : trop de téléchargements (`Retry-After`).
