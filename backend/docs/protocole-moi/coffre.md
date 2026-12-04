# § 16. Coffre

Tes mots de passe, tes clés d'API, tes notes sécurisées et tes clés SSH, rangés par catégorie, et ce qu'on te
partage (ADR 0329, 0332).
Le code fait foi dans `app/domains/vault/api/` (`read.py`, `values.py`, `write.py`, `lending.py`, `importing.py`) et
`app/domains/vault/reach.py` (ce que tu as du coffre, ce que tu peux en faire). Ce que Mika en fait (ses outils, faire
passer, les accords) : `docs/moteur/plugins/vault.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/coffre` | le résumé : tes catégories, les compteurs des vues, la santé, ce que les écrans proposent |
| `GET /api/moi/coffre/entrees` | une vue de ton coffre, cherchée, triée, par pages |
| `GET /api/moi/coffre/entrees/<n>` | une entrée, sans aucune valeur |
| `GET /api/moi/coffre/entrees/<n>/partages` | l'onglet Partages : partages, cartes, apps et services ; ou ce qui te la donne |
| `GET /api/moi/coffre/entrees/<n>/historique` | l'onglet Historique, filtré, par pages |
| `POST /api/moi/coffre/entrees/<n>/reveler` | révéler ou copier une valeur (la seule porte qui en rend une) |
| `POST /api/moi/coffre/entrees/<n>/code` | le code 2FA du moment |
| `POST /api/moi/coffre/entrees/creer` | une entrée neuve |
| `POST /api/moi/coffre/cles-ssh/generer`, `…/cles-ssh/importer` | une clé SSH neuve (Ed25519 ou RSA 4096), ou importée (ADR 0332) |
| `POST /api/moi/coffre/entrees/<n>/modifier` | la modifier (la valeur ancienne part en version) |
| `POST /api/moi/coffre/entrees/<n>/supprimer` | la supprimer, avec ses versions et son historique |
| `POST /api/moi/coffre/entrees/<n>/dupliquer` | une copie dans ton coffre, scellé à scellé |
| `POST /api/moi/coffre/entrees/<n>/favori`, `…/deplacer`, `…/niveau`, `…/restaurer` | favori, catégorie, niveau de Mika, une version |
| `POST /api/moi/coffre/entrees/<n>/partager` | la partager (`utiliser`, `modifier`), ou retirer |
| `POST /api/moi/coffre/entrees/<n>/carte` | la tendre à quelqu'un, sans partage durable |
| `POST /api/moi/coffre/entrees/<n>/liens/<lien>/retirer` | retirer une app ou un service |
| `POST /api/moi/coffre/categories/creer`, `…/<n>/regler`, `…/<n>/supprimer`, `…/<n>/partager` | tes catégories |
| `POST /api/moi/coffre/categories/ordre` | les ranger d'un geste |
| `POST /api/moi/coffre/partages/<n>/quitter` | « Ne plus la recevoir » |
| `GET /api/moi/coffre/cartes` | les cartes en cours : données, reçues |
| `GET /api/moi/coffre/cartes/<ref>` | une carte du chat, sans valeur |
| `POST /api/moi/coffre/cartes/<ref>/reveler`, `…/code`, `…/retirer` | la révéler, son code 2FA, la retirer |
| `GET /api/moi/coffre/generer` | un mot de passe neuf, et sa force |
| `POST /api/moi/coffre/import/apercu`, `…/import/appliquer` | importer un export : l'aperçu, puis le plan |

## Les règles à ne pas casser

- **Aucune valeur hors de `reveler`, `code` et d'une carte.** Une liste, une fiche, un onglet, une carte lue en `GET`
  ne portent jamais la valeur, les notes, la graine du code 2FA, un champ scellé ni une ancienne valeur. Un champ en plus
  non scellé est en clair dans la fiche (c'est ainsi qu'on l'a rangé) ; l'identifiant aussi.
- **Ouvrir est un `POST`**, à ta session : le jeton CSRF d'un navigateur, ou le jeton du téléphone (ADR 0235). Chaque
  ouverture s'inscrit à l'historique de l'entrée : qui, par où (`web`, `android`), quoi (`revelee`, `copiee`, `code`).
  Au plus `reveals_per_h` ouvertures par heure et par personne (un réglage, 20 par défaut : révéler, copier, un code,
  une carte) ; au-delà, 429. L'écran masque la valeur après `hide_after_s` et vide le presse-papier quand il le peut ;
  sur Android, l'empreinte ou le code du téléphone d'abord.
- **Jamais en clair sur Internet** (sa décision du 2026-12-02). En http, ce qui rend ou reçoit une valeur — `reveler`,
  `code`, `cartes/<ref>/reveler` et `…/code`, `generer`, `creer` et `modifier` quand le corps porte `secret`,
  `generate`, `notes`, `totp` ou `fields`, l'import, une clé SSH importée ou générée avec une phrase de passe — répond **403** `{"error", "code": "insecure_transport"}` si la
  requête ne vient ni de la boucle locale ni du réseau local (privé, lien local, 100.64/10 ; une IPv6 de tunnel ou
  traduite — 6to4, Teredo, NAT64 — vient d'Internet, quoi qu'elle embarque). En https, tout passe.
  Derrière un mandataire déclaré (`serve --behind-proxy`, `deploy/docs/mandataire.md`), le schéma et l'adresse sont
  ceux qu'il transmet (`X-Forwarded-Proto`, `X-Forwarded-For`) : Caddy en https n'est pas refusé. Le résumé le dit
  d'avance (`secure`).
- **À qui.** Une entrée est à son propriétaire (`mine`). Une entrée ou une catégorie qu'on te partage paraît à son
  niveau (`access`) : `utiliser` (révéler, copier, le code 2FA), `modifier` (en plus, changer son contenu : le nom,
  l'identifiant, la valeur, les notes, le code 2FA, les champs ; ses versions). Une entrée ni à toi ni partagée : 404.
- **Au propriétaire seulement** (403 pour un partage) : la clé pour le code, la catégorie, le favori, les sites (là où
  une app peut l'envoyer), le niveau de Mika, supprimer, partager, tendre une carte, retirer une app. Un partage ne se
  repartage pas, et le niveau de Mika reste celui du propriétaire, même pour toi.
- **Une carte** ne s'ouvre que par `…/cartes/<ref>`, jamais par les routes d'une entrée : `c<n>` (ou `<n>`), la carte
  n, à son seul destinataire tant qu'elle vaut (échue ou d'une autre : 404) ; `e<n>`, l'entrée n, à qui l'a déjà. Une
  carte du code (`code`) n'ouvre que le code 2FA (révéler : 403). Ce sont les `ref` des notes `vault` et `vault_code`
  d'une parole (`docs/protocole-chat/serveur.md`).
- **Les numéros** (`<n>`) sont ceux de la base ; les instants, en ms.

## Lire

- **`GET coffre`** → `categories` (dans leur ordre : `id`, `name`, `icon`, `color`, `level` et `level_label` — ce que
  Mika fait de ses entrées —, `position`, `count`, `shares` : `id`, `person`, `name`, `level`), `counts` (`all`,
  `favorites`, `uncategorized`, `received`, `sharing`, `review`), `health` (combien de `faible`, `reutilise`, `ancien`,
  `2fa`, `doublon`), `levels`, `share_levels`, `kinds`, `sources` (celles que le serveur permet), `keepass` (il lit un
  `.kdbx`), `generator` (ses bornes), `hide_after_s`, `card_hours`, `reveals_per_h`, `history_days` (ce que garde
  l'historique d'une entrée), `secure` (faux : ce transport ne porte aucune valeur, voir plus haut). Un coffre neuf (ni
  catégorie ni entrée) reçoit ses catégories de départ à sa première lecture.
- **`GET coffre/entrees`** : `vue` (`tout`, `favoris`, `categorie` avec `categorie` — 0 : hors catégorie —, `recus`,
  `partages`, `sante`), `q` (120 caractères ; le nom, la clé, l'identifiant, un site, sans casse ni accents), `tri`
  (`nom` ; `change` : la valeur la plus récemment changée d'abord), `offset`, `limit` (200 au plus) →
  `{"view", "items", "total", "offset", "limit", "more"}`. `sante` : les entrées à revoir, la plus grave d'abord ;
  `recus` : ce qu'on te partage, puis ce que tes cartes te tendent.
- **Une entrée dans une liste** : `id`, `key`, `kind` (`login`, `cle`, `note`, `ssh`) et `kind_label`, `name`, `icon` (le nom
  de son icône, vide : ses initiales ; ADR 0330), `category`
  (0 pour une entrée d'un autre), `category_name`, `category_icon`, `category_color`, `login`, `sites`, `has_totp`,
  `has_secret`, `has_notes`, `favorite`, `level` et `level_label` (ce que Mika en fait), `level_own` (son niveau à
  elle ; vide : celui de sa catégorie), `strength`, `created`, `updated`, `changed` (sa valeur), `revision`,
  `versions`, `health`, `twin` (`{id, name}` : le doublon qu'un import a laissé à revoir), `mine`, `access`
  (`proprietaire`, `utiliser`, `modifier`, `carte`), `shared` (tu la partages, ou une carte est en cours),
  `recipients` (la tienne : à qui elle est partagée ou tendue, `{person, name, card}`), `owner` et `owner_name` (une
  entrée d'un autre), `card` (`{ref, expires, code}` : une carte reçue). Une carte reçue ne dit rien de la catégorie
  de son propriétaire (`category_name`, `…_icon`, `…_color` vides) ; un partage, si. Une clé SSH a `ssh` : `public_key` (une ligne
  d'`authorized_keys`, à copier sur la machine), `fingerprint` (`SHA256:…`), `type`, `has_passphrase` ; sinon `null`.
- **`GET coffre/entrees/<n>`** : la même forme, plus `fields` (`id`, `name`, `sealed`, `value` des seuls champs non
  scellés), `versions_list` (`id`, `number`, `set_at`, `replaced_at` ; à qui peut la changer), `reused_with` (les
  autres entrées qui ont la même valeur), `can` (`reveal`, `notes`, `code`, `edit`, `delete`, `favorite`, `move`,
  `level`, `share`, `card`, `versions`, `restore`, `history`, `quit`) et `counts` (`shares`, `history`).
- **`…/partages`** : la tienne → `mine`, `shares` (`id`, `person`, `name`, `level`, `category` : `{id, name}` quand le
  partage vient de sa catégorie), `cards` (`ref`, `person`, `name`, `expires`, `code`), `links` (`id`, `kind` :
  `app` ou `mcp`, `name`, `uses` : combien de fois sa valeur est partie par lui, `used` : la dernière, 0 : jamais) ;
  une entrée qu'on te partage → `owner` (`person`, `name`), `level`, `received` (ce qui te la donne : `id`, `level`,
  `category`, chacun se quitte).
- **`…/historique`** : `filtre` (vide, `elle` — Mika et les services —, `personnes`, `changements`), `offset`, `limit`
  → `items` (`at`, `who`, `who_kind` : `moi`, `personne`, `elle`, `service`, `oubliee` ; `who_name`, `via`, `app`, `action`,
  `host`, `outcome` : `ok`, `refuse`, `attente` ; `detail`, `group`, `about` : la personne d'un partage ou d'une
  carte), `total`, `more`. Une entrée qu'on te partage : tes seuls gestes. Gardé `history_days` jours (un an par
  défaut). Une personne oubliée : son coffre part en entier ; dans le tien, ses gestes restent (`who_kind`
  `oubliee`, `about` « une personne oubliée »).
- **`GET coffre/cartes`** → `given` (tes cartes en cours) et `received` (ce qu'on te tend, en entrées). **`GET
  coffre/cartes/<ref>`** → une entrée (la même forme), plus `ref`, `fields`, `can` ; une carte du code ne dit ni
  l'identifiant, ni les sites, ni les champs.

## Ouvrir

- **`…/reveler`** : `part` (`secret` par défaut, `notes`, `field` avec `field`, `version` avec `version`), `action`
  (`revelee`, `copiee`) → `{"value", "hide_after_s"}`. Une part absente : 409 ; un champ ou une version d'une autre
  entrée : 404 ; une valeur qui ne s'ouvre plus (la clé du serveur a changé) : 409.
- **`…/code`** → `{"code", "remaining", "period"}` (les secondes qui lui restent) ; sans code 2FA : 409.
- **`GET coffre/generer`** : `kind` (`caracteres` : `length`, `upper`, `digits`, `symbols` ; `phrase` : `words`,
  `separator`, `upper`, `digits`) → `{"value", "strength"}`, rien n'est gardé. Hors des bornes : 400.

## Écrire

- **`…/creer`** : `kind`, `name`, `key` (vide : tirée du nom), `category`, `login`, `secret` ou `generate` (`true`, ou
  une recette : le serveur la tire), `sites`, `notes`, `totp` (une adresse `otpauth://` ou une clé en base32),
  `fields` (`name`, `value`, `sealed`), `favorite`, `level`, `icon` → `{"ok", "message", "entry"}`. Redite avec la même clé
  d'envoi, elle ne refait rien.
- **`…/modifier`** : seuls les champs présents changent ; `secret` ou `generate` : une valeur neuve, l'ancienne va aux
  dix versions ; `notes`, `totp` vides les retirent ; `fields` remplace la liste (un `id` sans `value` garde la
  sienne) ; `twin: 0` : ce n'est plus un doublon. **`…/favori`** (`favorite`), **`…/deplacer`** (`category`),
  **`…/niveau`** (`level` ; vide : celui de la catégorie), **`…/restaurer`** (`version`). **`…/dupliquer`** (au
  propriétaire) → `{"ok", "message", "entry"}` : « … (copie) », une clé neuve, ses valeurs copiées sur le serveur sans
  s'ouvrir ; ni ses versions, ni ses partages, ni ses apps, ni son historique.
- **Une catégorie** : `name`, `icon`, `color`, `level` (créer : « Le connaît » par défaut), `position`. La supprimer
  laisse ses entrées hors catégorie (invisibles à Mika sans leur propre niveau) et retire ses partages.
  **`categories/ordre`** (`order` : les numéros de tes catégories, dans l'ordre voulu ; celles qu'il ne nomme pas
  suivent) → `{"ok", "message", "categories"}` ; une catégorie d'un autre : 404.
- **Une clé SSH** ne se tape pas (`creer` et `modifier` la refusent) : **`cles-ssh/generer`** (`name` ; `kind` —
  `ed25519` par défaut, `rsa` : 4096 bits —, `passphrase` — facultative, dans le corps seul : la clé est chiffrée avec,
  la phrase scellée à côté —, `key`, `category` — absente : « Serveurs », née au premier besoin ; 0 : hors catégorie
  —, `login` — `root` : invisible à Mika —, `comment`, celui de sa clé publique, `level`) ou **`cles-ssh/importer`**
  (en plus `private_key`, le texte de son fichier, et `passphrase` s'il en faut une, dans le corps seul) →
  `{"ok", "message", "entry"}`. Importée : Ed25519, RSA (2048 bits au moins) ou ECDSA ; illisible, d'une sorte refusée
  ou une phrase fausse : 400 en mots. Ni sa clé privée ni sa phrase de passe ne ressortent par aucune de ces routes ;
  la clé se révèle comme toute valeur (`reveler`), à qui peut la révéler.
- **Un refus du coffre** (un nom vide, une clé déjà prise, un site illisible) : 400 en mots.

## Partager

- **`…/partager`** (une entrée, une catégorie entière : ce qu'on y range ensuite l'est aussi) : `person` (une personne
  qui a un compte, pas toi), `level` (`utiliser`, `modifier` ; vide : retirer).
- **`…/carte`** : `person`, `code` (son seul code 2FA) → `{"ok", "message", "ref"}` ; elle vaut `card_hours`, et paraît
  dans `recus` chez qui la reçoit. **`cartes/<ref>/retirer`** : son propriétaire, ou qui l'a reçue.
- **`partages/<n>/quitter`** : qui reçoit un partage le quitte ; son propriétaire le voit dans l'historique.

## Importer

- Deux envois du même fichier en `multipart/form-data` (`file` ; `password` pour un `.kdbx`), lus sur le serveur et
  jamais gardés. **`…/apercu`** → `source`, `source_label`, `total`, `groups` (`name`, `count`, `totp`, `suggestion` :
  `{category}` une des tiennes au même nom, sinon `{create}`), `duplicates` (`index`, `entry`, `name`, `imported`),
  `totp`, `skipped`. **`…/appliquer`**, avec `plan` (un JSON : `groups` — son nom → `{category}`, `{create}` ou
  `{skip: true}`, absent : hors catégorie —, `duplicates` : `montrer`, `ignorer`, `garder`, `level` : invisible par
  défaut) → `created`, `categories`, `duplicates`, `skipped`.
- 20 Mo au plus (413) ; une source que le serveur ne permet pas : 403 ; un `.kdbx` sans `pykeepass` : 503 ; un fichier
  illisible ou un mauvais mot de passe : 400 ; au plus 10 lectures par dix minutes (429).

## Le direct (§ 2 bis)

- Toute écriture du coffre — une entrée, une catégorie, un partage, une carte, une ouverture (son historique) — part en
  `coffre`, avec les entrées touchées (`entries`), à qui les voit (les tiennes, celles qu'on te partage, celles de tes
  cartes) et à personne d'autre. Celle qui en perd l'accès (un partage retiré, une entrée supprimée) reçoit `coffre`
  sans clé : elle relit tout son coffre.
