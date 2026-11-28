# § 11. Projets : le code d'un projet

Les vues de l'onglet Code (ADR 0288, 0292) : son dépôt en bref, ses fichiers, ses commits et leurs diffs, ses
branches, ses issues, sa CI. Ses pull requests : `docs/protocole-moi/projets/pulls.md`. Ce que tu as d'un projet,
les refus : `docs/protocole-moi/projets.md` ; ce que le moteur en fait : `docs/moteur/facultes/projects/atelier.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/projets/<id>/code` | le dépôt en bref |
| `GET /api/moi/projets/<id>/code/fichiers[?ref=&path=]` | un dossier, un niveau à la fois |
| `GET /api/moi/projets/<id>/code/fichier?path=[&ref=]` | un fichier |
| `GET /api/moi/projets/<id>/code/commits[?ref=&path=&page=&size=]` | l'histoire d'une branche, ou de toutes |
| `GET /api/moi/projets/<id>/code/commit?sha=[&path=&lines=]` | un commit, ses fichiers et leur diff |
| `GET /api/moi/projets/<id>/code/branches` | ses branches, la base d'abord |
| `GET /api/moi/projets/<id>/code/branche?name=` | une branche, ce qu'elle a d'avance |
| `GET /api/moi/projets/<id>/code/issues[?state=&page=&size=]` | les issues du dépôt |
| `GET /api/moi/projets/<id>/code/issue?number=` | une issue, ses échanges |
| `GET /api/moi/projets/<id>/code/ci` | les vérifications que le moteur suit |
| `GET /api/moi/projets/<id>/code/ci/commit?sha=` | les vérifications d'un commit, relues chez l'hôte |

## Les règles à ne pas casser

- **Toutes demandent le détail du projet** (403 sinon ; un projet que tu ne vois pas : 404). Le détail donne les
  titres et les états : ses commits, ses branches, ses pull requests, ses issues, sa CI.
- **Le contenu demande le droit sur ses fichiers** (`rights.files`, au niveau de ce que le projet écrit) : sans lui,
  l'arbre, un fichier et les commits d'un chemin répondent 403 (« Ce projet ne t'ouvre pas ses fichiers… »), et un
  commit, une branche ou une pull request se lisent sans leurs fichiers (`files: []`, `files_readable: false`,
  `files_why`).
- **Un fichier caché ne sort pas d'ici** (ADR 0292) : un segment qui commence par un point (`.env`, `.gitignore`,
  `.github/…`). Le nommer : 403 (`fields.path`), même à qui lit ses fichiers ; l'arbre ne le liste pas (`hidden` :
  combien il en tait) ; un diff dit son chemin et ses comptes, sans ses passages (`hidden: true`, `why`).
- **Tout texte de l'hôte est un objet `{"text", "outside": true}`** (ou `null`) : le titre et le texte d'une pull
  request ou d'une issue, une étiquette, le nom d'une vérification, la fin d'un journal, le compte qui a écrit
  là-bas (`account`). Un commit venu du dépôt distant porte `outside: true`.
- **Une issue qu'aucun ticket accepté ne reflète** est le texte d'un inconnu : son titre, ses étiquettes, son texte
  et ses échanges ne se servent qu'à qui peut la trancher (sinon `veiled`, `title: null`).
- **D'où vient chaque chose** : les pull requests, leur CI et leur relecture, du journal ; les fichiers, les commits,
  les branches et les diffs, du dépôt de l'atelier, à une référence (`ref` : une branche, ou l'identifiant d'un
  commit). Ce que l'hôte est seul à savoir se relit chez lui à la demande, borné par compte (429) ; s'il ne répond
  pas, `error` le dit et le reste est vide.
- **Un chemin** (`path`) est relatif à la racine du dépôt : absolu, ou qui remonte (`..`), il est refusé (400,
  `fields.path`) ; un lien symbolique se dit, il ne se suit pas. Une référence, un commit, un chemin ou un numéro
  inconnus : 404.

## Un commit, ce qui lui est lié

- **Un commit** (partout où il apparaît) : `sha`, `short`, `title`, `at`, `author_kind` (`self` : elle ; `other`),
  `author`, `outside`, `branch` (celle de la base, ou la branche de travail qui le porte), `base`, `merge` (une
  fusion), `files`, `insertions`, `deletions`, `objective` et `ticket` (0 : aucun), `url` (sa page chez l'hôte,
  composée ici).
- **Ce qui est lié** (`objective`, `ticket`, `pull`, `checks`, chacun ou `null`) : l'objectif (`id`, `text`, `kind`,
  `status`, `status_label`) ; son ticket (`number`, `handle`, `title`, `veiled`, `veiled_label`, `status` — son
  étape —, `status_label`, `open`, `hand`, `hand_label`, `yours`) ; sa pull request en bref (`number`, `title`,
  `state`, `state_label`, `url`, `branch`, `checks`, `review`) ; ses vérifications (`state`, `state_label`, `sha`,
  `at`).

## Un diff

- Dans `…/code/commit` et `…/code/pull` ; ses comptes seuls dans `…/code/branche`. `files`, et pour chacun `path`,
  `status` (`added`, `modified`, `deleted`), `status_label`, `insertions`, `deletions`, `binary`, `cut`, `hidden`,
  `why`, et `hunks`.
- `hunks` : ses passages — `header`, et `lines` : `kind` (`" "`, `"+"`, `"-"`), `old` et `new` (ses numéros avant et
  après, 0 quand la ligne n'y est pas), `text` (borné) — de quoi l'afficher unifié ou côte à côte. Un fichier binaire
  n'a pas de passages.
- Et `insertions`, `deletions`, `cut` et `cut_label`, `files_readable`, `files_why`.
- Borné à `lines` lignes en tout (la borne du serveur au plus) : le fichier où la borne tombe est coupé, les suivants
  gardent leurs seuls comptes (`cut: true`), et chacun se relit seul par `path=`.

## Les vues

- **`…/code`** : `has_repo`, `base`, `current` (la branche où l'atelier se trouve), `remote` (`has`, `web` : sa page
  chez l'hôte, `branch`, `flow`, `by_pulls`, `synced_at`), `rights` (`files`, `merge`), `counts` (`commits`,
  `branches`, `pulls_open`, `pulls_ready`, `issues_open`, `checks_failed`), `last_commit`.
- **`…/code/fichiers`** (droit sur les fichiers) : un dossier à une référence (par défaut la base) — `ref`, `path`,
  `parent` (`null` à la racine), `readme` (le chemin de son README, ou vide), `hidden`, `items` (les dossiers
  d'abord, bornés : `path`, `name`, `kind` — `dir`, `file`, `link`, `module` —, `kind_label`, `size`), `last_commit`.
- **`…/code/fichier`** (droit sur les fichiers) : `ref`, `sha` (le commit lu), `path`, `name`, `kind`, `kind_label`,
  `size`, `readable` ; `text` et `lines` s'il se lit, sinon `binary`, `too_big` et `why`, en mots (un lien symbolique
  et un sous-module se disent aussi, sans contenu) ; `last_commit`, `history` (ses derniers commits),
  `history_total`, `url`.
- **`…/code/commits`** : `{"ref", "total", "page", "size", "items"}`, du plus récent ; sans `ref`, toutes les
  branches. `path` : ceux qui ont touché ce chemin (droit sur les fichiers).
- **`…/code/commit`** : `commit` (plus `body`, son message entier, et `parents`), son diff face à son premier parent,
  `linked`.
- **`…/code/branches`** : `{"base", "items"}` — `name`, `base`, `current`, `ahead` et `behind` (son avance et son
  retard sur la base), `head` (son dernier commit), et ce qui lui est lié (`objective`, `ticket`, `pull`, `checks`).
- **`…/code/branche`** : `branch` (la même ligne), `commits` (ceux qu'elle a d'avance), ses fichiers changés avec
  leurs comptes, sans leurs passages.
- **`…/code/issues`** : relues chez l'hôte (les dernières touchées), et celles que ses tickets connaissent ;
  `state` : `open`, `closed`. → `{"total", "page", "size", "error", "items"}` — `number`, `url`, `title`, `veiled`,
  `veiled_label`, `state` (vide si l'hôte ne l'a pas dite), `state_label`, `dropped`, `labels`, `comments`, `at`,
  `from_here`, `account`, `ticket` (celui qui la reflète, et son étape).
- **`…/code/issue`** : la même ligne, plus `body` et `talk` (ses échanges), pour qui peut la lire ; `error`.
- **`…/code/ci`** : `{"items"}`, par commit (celui de chaque pull request), les plus récentes d'abord, bornées —
  `sha`, `state` (`none`, `pending`, `passed`, `failed`), `state_label`, `at`, `said` (la fin du journal d'un échec),
  `commit`, `branch`, `objective`, `pull`.
- **`…/code/ci/commit`** : un commit de ce dépôt (inconnu : 404 ; sans dépôt distant lisible : 409) — `sha`,
  `state`, `state_label`, `at`, `read_at`, `runs` (une à une, bornées : `name`, `state`, `state_label`, `started`,
  `at`, `seconds`), `failed`, `log` (`name`, `tail` : la fin du journal de la première en échec ; ou `null`),
  `error`, `commit`, `linked`.
