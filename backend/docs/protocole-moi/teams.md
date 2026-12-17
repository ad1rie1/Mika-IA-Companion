# § 4. Teams

Tes comptes Teams, leurs conversations et leurs fils, les réponses que Mika y prépare ; écrire toi-même, lui demander
une réponse, décider des siennes. Tout passe par l'extension de navigateur de chaque compte (ADR 0069). Le code fait
foi dans `app/domains/teams/api.py` ; régler un compte et la clé de son extension est au § 7
(`docs/protocole-moi/parametres.md`) ; ce que le moteur en fait : `docs/moteur/plugins/teams.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/teams/accounts` | tes comptes, et l'extension à télécharger |
| `GET /api/moi/teams/extension` | l'extension de navigateur, en zip |
| `GET /api/moi/teams/image` | les octets d'une image d'un message |
| `GET /api/moi/teams/photo` | la photo de profil d'une personne |
| `GET /api/moi/teams/conversations` | tes conversations, la plus récente d'abord |
| `GET /api/moi/teams/thread` | le fil d'une conversation |
| `GET /api/moi/teams/work` | où elle en est d'une réponse dans cette conversation |
| `GET /api/moi/teams/replies` | ses réponses dans tes comptes |
| `POST /api/moi/teams/send` | ton message |
| `POST /api/moi/teams/prefill` | « Préremplir avec Mika » |
| `POST /api/moi/teams/reply/send` | envoyer une de ses réponses telle qu'elle a été lue |
| `POST /api/moi/teams/reply/edit` | la retoucher |
| `POST /api/moi/teams/reply/refuse` | la refuser |
| `POST /api/moi/teams/reply/redo` | la refuser, et qu'elle en écrive une autre |

## À qui est un compte (ADR 0186, 0188)

- Un compte est à toi quand il est à ton nom (`personne:<clé>`), ou « à toi » et que tu es une de ses
  propriétaires ; un compte qu'on te partage (§ 9) s'y ajoute, à son niveau. Ceux de Mika restent à la console.
- Une conversation se désigne par sa clé (`<compte>~<identifiant>`, l'identifiant seul pour le compte `principal`),
  un message par sa référence (`ref`). Hors de tes comptes, rien n'existe (404).
- Un partage `lire` lit ; `preparer` ouvre aussi « Préremplir » ; `servir`, aussi écrire. En dessous : 403. Décider
  de ses réponses reste au propriétaire. En lecture seule, ses réponses, `her`, `under_way`, `asked` et `work` restent
  vides ou faux.
- Teams pas branché : 503.

## Lire

**`GET /api/moi/teams/accounts`** → `{"plugged", "enabled", "extension", "accounts"}`. `enabled` : Teams actif ;
`extension` : `{"version"}` (elle se télécharge), `null` si elle n'est pas à côté du serveur. Par compte :

- `key`, `name`, `level`, `owner_name` (un compte partagé), `enabled`, `self_name` (ton nom dans Teams),
  `drafts_waiting` (0 en lecture seule), `common` (un compte « à toi », commun à ses propriétaires) ;
- `last_batch` (le dernier lot de son extension) et `last_seen` (la dernière fois qu'elle s'est manifestée : un relevé,
  la connexion en direct, un lot ; jamais plus tôt que `last_batch`) : c'est sur `last_seen` qu'on juge si elle est là ;
- `extension_key` : `{"hint", "created_at"}`, jamais la clé ; `null` sans clé, ou pour un compte qui ne t'est que
  partagé.

**`GET /api/moi/teams/extension`** — l'extension en zip, `mika-teams-<version>.zip` (ADR 0246), à qui est connecté (sa
session, ou un jeton de son compte), jamais par un lien public. Faite à la demande depuis
`frontend/ExtensionChromeTeams/` ; elle crée un dossier `mika-teams`, à charger « non empaquetée ». Pas de dossier, ou
un manifeste illisible : 404.

**`GET /api/moi/teams/image?message=&image=`** — les octets d'une image d'un message (ADR 0258), sous son type
(`image/png`, `image/jpeg`, `image/gif`, `image/webp`), à qui peut lire son compte. Gardée un jour dans le navigateur
(`Cache-Control: private`). Inconnue : 404.

**`GET /api/moi/teams/photo?account=&person=`** (ou `conversation=` à la place d'`account`) — la photo de profil d'une
personne (ADR 0300 : 64 px, `image/jpeg`, `image/png` ou `image/webp`), gardée seulement pour une personne que ce
compte a vue, à qui peut lire ce compte. Gardée un jour (`Cache-Control: private`, `nosniff`), son adresse change avec
elle (`v`). Inconnue, sans photo, ou un compte qui n'est pas à toi : 404. On n'écrit pas son adresse : les réponses la
donnent (`photo`), là où une personne paraît.

**`GET /api/moi/teams/conversations[?account=&q=&size=]`** → `{"items"}`, la plus récente d'abord :

- `key`, `account`, `kind` (`dm`, `group`, `channel`, `meeting`, `other`), `last_at`, `messages` ;
- `title` : pour un tête-à-tête (`dm`, ou un identifiant en `@unq.gbl.spaces`), l'autre personne, la dernière à y
  avoir écrit, sinon ce que Teams en dit ; pour toute autre, le nom de Teams, vide sans titre — jamais le nom de qui
  y a parlé en dernier. `q` cherche dans le titre et l'identifiant ;
- `photo` : celle de l'autre personne d'un tête-à-tête, même quand le dernier message est de toi ; vide pour toute
  autre conversation, ou sans photo ;
- `last` : son dernier message, comme un message du fil, texte coupé ;
- `her` : `{"state", "draft"}`, une réponse de Mika en chemin, sinon `null` (aussi pour une réponse à laquelle on a
  répondu autrement).

**`GET /api/moi/teams/thread?conversation=[&before=&size=]`** — le fil, les plus récents (`before` : avant cet
instant) : `key`, `account`, `title`, `kind`, `photo` (comme dans la liste), `messages`, `more`, `replies` (ses
réponses ici, comme `…/teams/replies`), `pending`, `under_way` (une réponse d'elle en chemin), `asked` (une réponse
demandée, dont ses essais ne sont pas épuisés, sur un compte coché de Teams actif) et `work`
(`docs/protocole-moi/mail.md`).

- Un message : `ref`, `author`, `author_id`, `at`, `text`, `own` (écrit par la personne du compte : toi, ou son
  propriétaire sur un compte partagé), `mentions_me`, `photo` (celle de son auteur, vide sans photo).
- `images` (ADR 0258) : `id`, `position` (son rang parmi les « [image] » du texte), `mime`, `seen` (ce que Mika y a
  vu ; vide tant qu'elle ne l'a pas regardée).
- `reactions` (ADR 0300), dans l'ordre de Teams : `key` (la clé de Teams : `like`, `heart`, `1f44f_clappinghands`…),
  `emoji` (vide : inconnu, montrer la clé), `count`, `mine` (la personne du compte en est), `names` (qui l'a posée,
  sous le nom que le compte lui connaît, dix au plus, sans la personne du compte).
- `quote` (ADR 0305) : le message qu'il cite, ou `null` — `author`, `author_id`, `preview`, `at`, `ref` (vide : il
  n'est pas chez elle) ; `text` ne le reprend pas.
- `pending` : ce que tu as écrit toi-même (ADR 0189) et qui n'est pas encore revenu dans le fil — `id`, `body`, `at`,
  `by`, `reason`, `state` : `en_file`, `envoi`, `pose`, `parti` (l'extension l'a envoyé, son jumeau n'est pas encore
  revenu, ADR 0251 ; au bout du fil seulement, sans `before`), puis, pendant un jour, `inutilise` (l'extension ne l'a
  pas pris à temps) ou `echec`.

**`GET /api/moi/teams/work?conversation=`** → `{"work", "asked", "under_way"}`, comme dans le fil : ce qu'on relit
quand `teams.work` le nomme (§ 2 bis), sans relire le fil.

**`GET /api/moi/teams/replies`** → `{"items"}` — ses réponses dans tes comptes et ceux qu'on te partage pour préparer
(ADR 0191), la plus récente d'abord :

- `id`, `account`, `conversation`, `title`, `in_reply_to`, `mode`, `at`, `decided_at`, `by`, `asked`, `edited`,
  `expires`, `body`, `sent_text` (ce qui est vraiment parti), `to_fill` ;
- `state` : `attend` (ta décision), `approuve`, `en_file`, `pose` (dans Teams), `parti`, `inutilise`, `refuse`,
  `expire`, `echec` ;
- `note` : ce qu'a dit qui l'a refusée, sur un compte à toi seulement ;
- `answered` : la personne du compte a répondu autrement dans la discussion, elle ne partira pas (ADR 0199) ;
- `preview`, tant qu'elle attend : `text` (signature comprise), `digest`, `blocked`.

## Écrire

Une écriture réussie rend `{"ok", "message", "deduped"}` (§ 1). Rien ne part sans l'extension du compte ouverte dans un
navigateur : la file attend, puis ce qui n'est pas parti à temps ne part plus (`inutilise`).

- **`send`** : `conversation`, `body`, `reply_to?` (ADR 0189). Ton message, en file pour l'extension du compte, qui
  l'envoie sous le nom de sa personne (la tienne, ou celle du propriétaire d'un compte partagé), sans signature ni
  accord. `reply_to` : la `ref` du message que tu cites (ADR 0305), cité dans Teams comme par « Citer ». Demande
  `servir` ; un `[À COMPLÉTER` : 400. Ses réponses qui attendaient dans cette discussion ne partiront plus
  (`answered`, ADR 0199), et une réponse demandée avant ne se prépare plus.
- **`prefill`** : `message`, `instruction?` (ADR 0306). Elle s'y met tout de suite, même endormie, et prépare une
  réponse à ce message, selon le mode du compte → `{"asked": true, "draft": ""}` ; une réponse en chemin :
  `{"draft": "<id>"}` ; déjà demandée : `asked` et `already`. Teams coupé ou ce compte décoché : 409. Demande `preparer`.
- **`reply/send`** : `id`, `seen` (le `digest` de son aperçu) : l'envoyer telle qu'elle a été lue. Une réponse à
  laquelle on a répondu autrement, ou bloquée par un `[À COMPLÉTER` : 409.
- **`reply/edit`** : `id`, `body`. Ta version remplace la sienne ; elle accepte un texte à compléter (la réponse reste
  alors bloquée).
- **`reply/refuse`** : `id`, `note?`. Elle ne partira pas ; elle le saura.
- **`reply/redo`** : `id`, `instruction`. La refuser, et qu'elle en écrive une autre.
- Les quatre gestes d'une réponse sont à son propriétaire seulement : 403 par un partage, 404 pour une inconnue.
