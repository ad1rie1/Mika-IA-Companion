# § 5. Téléphone

Ce que l'application du téléphone a lu dans tes notifications (ADR 0120, 0190), les réponses que Mika y propose, ta
dernière position, tes téléphones et l'application à télécharger. Le code fait foi dans `app/domains/phone/api.py` ; ce
que le moteur en fait : `docs/moteur/plugins/phone.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/phone/conversations` | tes conversations, la plus récente d'abord |
| `GET /api/moi/phone/thread` | le fil d'une conversation, et les réponses de Mika |
| `GET /api/moi/phone/position` | ta dernière position |
| `GET /api/moi/phone/phones` | tes téléphones |
| `GET /api/moi/phone/apk` | l'application Android |
| `POST /api/moi/phone/revoke` | révoquer un de tes téléphones |

- Tout est à toi seule : tes messages sont ceux de ton adresse ou de ta personne, ta position celle de ton téléphone,
  tes téléphones les jetons `mobile` de ton compte.
- Écrire soi-même depuis le web et « Préremplir » pour le téléphone (ADR 0189, 0191) n'ont pas de route : Mika y
  répond quand on lui en parle dans le chat, et le téléphone demande le geste.
- `counts.phone` (`GET /api/moi`) : ses réponses offertes au téléphone, qui attendent ton geste.

## Lire

**`GET /api/moi/phone/conversations[?size=]`** → `{"items"}` :

- `key` (`<appli>|<fil>`), `app`, `app_name`, `group`, `title` (le groupe, sinon qui écrit), `count`, `last_at` ;
- `last` : `id`, `at`, `own`, `sender`, `text` (coupé) ;
- `her` : `{"state", "id", "decided_at"}`, sa réponse en chemin ; sinon sa dernière réponse réglée, si elle suit le
  dernier message reçu ; sinon `null`. `decided_at` : 0 tant qu'elle n'est pas réglée.

**`GET /api/moi/phone/thread?conversation=[&size=]`** — `key`, `app`, `app_name`, `group`, `title` (le groupe ; vide
pour un tête-à-tête), `messages`, `more`, `offers`. Une conversation inconnue : 404.

- Un message : `id`, `at`, `own`, `sender`, `text`.
- `offers`, les réponses de Mika, la plus récente d'abord : `id`, `state`, `at`, `expires`, `decided_at`, `reason`,
  `reply_to`, `text`. `state` : `prepared`, `offered` (au téléphone), puis `sent`, `other`, `copied`, `ignored`,
  `failed` ou `expired`.

**`GET /api/moi/phone/position`** → `{"known": false}`, ou `known`, `coords` (`{"lat", "lon"}`), `label`, `accuracy_m`,
`at`. Elle se montre sur le fond de carte du § 10.

**`GET /api/moi/phone/phones`** → `{"items", "apk"}`. Un téléphone (un jeton `mobile` de ton compte, révoqués compris,
jamais son secret) : `id`, `label` (« Android · fabricant modèle », composé par l'application), `created_at`,
`last_used`, `revoked`, `push` (il a dit où le notifier). `apk` : l'application est déposée sur le serveur.

**`GET /api/moi/phone/apk`** — l'application, `mika.apk` (ADR 0190), à qui est connecté : sa session, ou un jeton de
son compte (celui de son téléphone, pour se mettre à jour), jamais par un lien public. Pas encore déposée (le fichier
`telephone/mika.apk` du dossier de données) : 404.

## Écrire

**`POST /api/moi/phone/revoke`** `{"id"}` — révoquer un de tes téléphones : son jeton ne vaut plus rien, ses
connexions se ferment, ses messages restent. Déjà révoqué : 409 ; pas le tien : 404.
