# § 11. Projets : sa documentation

Un espace à part de son dépôt (ADR 0289, 0292) : des pages en Markdown rangées en dossiers, et des images, qui se
lisent et s'écrivent ici et par MCP. **Enregistrer une page n'est pas un commit** : c'est une version de plus dans cet
espace. Ce que tu as d'un projet, qui a écrit : `docs/protocole-moi/projets.md` ; ce que le moteur en fait :
`docs/moteur/facultes/projects/docs.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/projets/<id>/documentation` | l'espace : ses pages, ses dossiers, ses images |
| `GET /api/moi/projets/<id>/documentation/page?path=` | une page |
| `GET /api/moi/projets/<id>/documentation/historique?path=` | ses versions |
| `GET /api/moi/projets/<id>/documentation/version?path=&n=` | une version gardée |
| `GET /api/moi/projets/<id>/documentation/chercher?q=` | chercher dans ses pages |
| `GET /api/moi/projets/<id>/documentation/images` | ses images |
| `GET /api/moi/projets/<id>/documentation/image?name=` | les octets d'une image |
| `POST /api/moi/projets/<id>/documentation/page/enregistrer` | une version de plus |
| `POST /api/moi/projets/<id>/documentation/page/revenir` | revenir à une version gardée |
| `POST /api/moi/projets/<id>/documentation/page/deplacer` | la renommer ou la déplacer |
| `POST /api/moi/projets/<id>/documentation/page/supprimer` | la supprimer, ses versions avec |
| `POST /api/moi/projets/<id>/documentation/image/televerser` | une image de plus |
| `POST /api/moi/projets/<id>/documentation/image/retirer` | retirer une image |

## Les règles à ne pas casser

- **La lire** : le détail du projet, et sa documentation — ouverte d'office à qui le projet appartient ; à une autre
  personne quand une ligne d'accès qui la désigne la donne (la colonne « documentation », fermée tant qu'on ne la
  coche pas), hors de toute conversation et par ce client, au niveau de ce que le projet écrit. Sans elle, toutes ces
  routes répondent 403 (« Ce projet ne t'ouvre pas sa documentation… ») ; un projet que tu ne vois pas, 404.
- **L'écrire** : la lire, et piloter le projet en modification, en être le propriétaire, ou s'occuper d'elle. Sinon
  403 (« Tu lis la documentation de ce projet sans pouvoir l'écrire… »). `rights.write` et `can.write` le disent
  d'avance.
- **Rien n'est écrasé** : une écriture nomme la version lue (`base`) ; changée depuis, 409.
- **Un chemin** (`path`) est relatif à l'espace et finit par `.md` : des segments en minuscules, chiffres, points et
  tirets, séparés par `/`, bornés en profondeur et en longueur. Absolu, qui remonte (`..`), ou écrit autrement : 400
  (`fields.path`) — rien n'est corrigé. Une image a un nom simple (`schema-reseau.png`) ; une page la cite par
  `images/<nom>`.
- **Les bornes** sont servies (`limits`) : `page_chars`, `pages`, `versions` (gardées par page), `path_chars`,
  `depth`, `word_chars`, `image_bytes`, `images`, `space_bytes`, `image_kinds` (PNG, JPEG, GIF, WebP : pas de SVG).
- **Qui a écrit** une version ou ajouté une image : `author_kind` et `author` (la règle des noms), plus `via` — `run`
  (elle, pendant une exécution), `web` (une personne, dans le navigateur ou l'application), `mcp` (un outil, au nom de
  cette personne), `console` —, `via_label` et `tool` (par MCP, le nom du jeton que l'outil présentait : servi à sa
  personne et à qui a le droit de la nommer seulement, vide sinon).
- Chaque geste passe par une action de la faculté (`projects.doc_ecrire`, `doc_deplacer`, `doc_supprimer`,
  `doc_image`, `doc_image_retirer`), auditée `moi.projects.doc_…`.

## Lire

- **`…/documentation`** : `project`, `rights` (`read`, `write`), `limits`, `pages`, `folders` (ses dossiers, déduits
  des chemins), `images` (les plus récentes d'abord), `space_used` (octets).
- Une page de l'arbre : `path`, `name`, `folder`, `title` (son premier titre de niveau 1, sinon le nom du fichier),
  `version`, `at`, `created_at`, `chars`, `images` (celles qu'elle cite), et qui l'a écrite en dernier.
- Une image : `name`, `path`, `size`, `mime`, `at`, `used_by` (les pages qui la citent), et qui l'a ajoutée.
- **`…/page`** : la ligne de l'arbre, plus `text` (son Markdown), `forgotten` (son texte a été oublié) et
  `can.write`. Inconnue : 404.
- **`…/historique`** : `path`, `version` (la dernière), `kept`, `versions` (de la plus récente à la plus ancienne :
  `n`, `at`, `word` — le mot sur ce qui a changé —, `restored` — la version reprise, 0 sinon —, `chars`, `current`, et
  qui l'a écrite).
- **`…/version`** : la même ligne, plus `path`, `text` et `forgotten`. Plus gardée, ou inconnue : 404.
- **`…/chercher`** : `{"q", "items"}`, les pages dont le chemin ou le texte contient ces mots (ni casse ni accents ;
  `q` de 120 caractères), bornées, les dernières écrites d'abord, chacune avec `excerpt`, le passage.
- **`…/images`** : `{"items", "space_used", "limits"}`.
- **`…/image`** : ses octets, servis comme une image et rien d'autre (`Cache-Control: no-store`, `nosniff`,
  `Content-Security-Policy: default-src 'none'; sandbox`), **à qui peut lire la documentation seulement**. Inconnue,
  ou ses octets oubliés : 404.

## Écrire

| Route | Corps | Ce que ça fait |
|---|---|---|
| `POST …/page/enregistrer` | `path`, `text`, `word?`, `base` | **une version de plus**, avec son mot → `{"ok", "message", "deduped", "path", "version"}`. `base` nomme la version lue ; `0` crée la page. Sans `base` : 400 ; une page qui existe avec `base: 0`, le même texte, trop de pages : 409 |
| `POST …/page/revenir` | `path`, `version`, `base` | son texte redevient celui de la page, **dans une version de plus** (`restored`, le mot « Retour à la version N ») : rien n'est perdu. Version plus gardée : 404 ; son texte oublié : 409 ; la page a changé depuis `base` : 409 |
| `POST …/page/deplacer` | `path`, `to` | un autre chemin : ses versions la suivent, les liens des autres pages ne sont pas réécrits. Un chemin pris, une page inconnue : 409 |
| `POST …/page/supprimer` | `path` | supprimer la page et ses versions |
| `POST …/image/televerser` | `multipart/form-data` : un fichier, `name?` | → `{"ok", "message", "deduped", "name", "path"}` (voir ci-dessous) |
| `POST …/image/retirer` | `name` | ses octets s'effacent ; les pages qui la citent la montrent introuvable |

- **Une page changée depuis ta lecture** : 409, en mots (« Cette page a changé depuis ta lecture : elle en est à la
  version N, écrite … » — par qui, selon la règle des noms, jamais le nom de son jeton) ; relire, puis reprendre.
- **Un envoi redit avec la même clé d'envoi** (une coupure, puis le client réessaie) se reconnaît même si la page en
  est à la version qu'il a lui-même écrite : `deduped`, pas un conflit.
- Un corps JSON est borné (§ 1) : **une longue page s'envoie en `multipart/form-data`** (les mêmes champs).
- **Une image** : son nom est celui du fichier, replié en un nom simple, à l'extension que disent ses octets ; pris,
  il reçoit un numéro (`schema-2.png`). Une image retirée se remet sous le même nom. Redit avec la même clé d'envoi :
  la même réponse (`deduped`).
- Pas une image qu'on garde, trop lourde, trop d'images ou d'octets déjà, ou une image que l'espace n'a pas gardée (un
  nom pris au même instant) : 409.

## Par MCP : `/mcp/moi/`

- La même documentation se lit et s'écrit par MCP, sans rien régler, sous les mêmes droits : `POST /mcp/moi/` avec un
  jeton de compte (`Authorization: Bearer mw_…`). Pas de jeton, ou un jeton qui ne vaut rien : 401.
- Le jeton d'un outil (client `tool`) se crée par `mika token create <compte> --client tool`, dans la console, ou par
  `POST /auth/token` avec `"client": "tool"`, et n'ouvre que ce point. Il se rend lui-même par `DELETE /auth/token`,
  et ne s'élague pas avec les connexions d'un compte.
- Ses outils : `doc_lister` (sans `projet` : les projets dont la documentation t'est ouverte ; avec : ses pages et ses
  images), `doc_lire` (`projet`, `chemin`, `version?`), `doc_chercher` (`projet`, `mots`), `doc_ecrire` (`projet`,
  `chemin`, `texte`, `mot?`, `base`), `doc_image` (`projet`, `nom`, `base64`). Ils rendent le JSON des routes d'ici.
- **Sa porte** (ADR 0292) : un nombre d'appels d'outil par minute et par compte — chaque appel compte, aussi dans un
  lot (borné : au-delà, le lot entier est refusé) ; l'appel de trop répond « Trop d'appels d'affilée… », la requête
  suivante 429. Et un nombre d'écritures (une page, une image) par projet sur vingt-quatre heures, tous comptes
  confondus.
