# § 7. Paramètres

Ton compte (ton nom, ton mot de passe), tes boîtes, tes comptes Teams et comment part ce que Mika prépare depuis
chacun (ADR 0207). Le code fait foi dans `app/me/settings.py`, `app/domains/mail/account_settings.py` et
`app/domains/teams/account_settings.py`. Tes téléphones sont au § 5, tes agendas (Paramètres › Agendas) au § 13.

| Route | Ce qu'elle fait |
|---|---|
| `POST /api/moi/account/name` | ton nom |
| `POST /api/moi/account/password` | ton mot de passe |
| `GET /api/moi/mail/box` | les réglages d'une de tes boîtes |
| `POST /api/moi/mail/box/save` | une boîte nouvelle, ou la régler |
| `POST /api/moi/mail/box/remove` | la retirer |
| `POST /api/moi/mail/box/test` | essayer sa connexion |
| `POST /api/moi/mail/box/microsoft` | connecter une boîte Microsoft |
| `GET /api/moi/teams/account` | les réglages d'un de tes comptes Teams |
| `POST /api/moi/teams/account/save` | un compte nouveau, ou le régler |
| `POST /api/moi/teams/account/key` | une clé neuve pour son extension |
| `POST /api/moi/teams/account/revoke` | retirer la clé de son extension |
| `POST /api/moi/teams/account/remove` | retirer le compte |
| `POST /api/moi/rules` | comment part ce qu'elle prépare depuis un de tes comptes |

## Les règles à ne pas casser (ADR 0185, 0186, 0188)

- **Ce que tu branches est à toi** : à ton nom, ou « à toi » si tu es une de ses propriétaires, jamais à quelqu'un
  d'autre. Le partager est une délégation (§ 9) : régler une ressource partagée reste à son propriétaire (403).
- **Un secret ne repart jamais.** Laissé vide, il reste celui qui est gardé. Si la connexion change (serveur, port,
  sécurité, utilisateur, authentification), il faut le redonner (400 sur son champ) : il ne part jamais vers un autre
  hôte. L'envoi sans mot de passe à lui se sert de celui de la lecture : changer le serveur d'envoi demande alors
  `smtp_password`, ou `password` dans le même envoi. Retirer un serveur (une boîte qui ne fait que lire) ne redemande
  rien.
- **Des serveurs sur Internet seulement**, pour qui n'est pas opératrice : ni la machine, ni son réseau privé (400 sur
  le champ de l'hôte). Cela se juge sur un serveur neuf, ou dont on change le port ou la sécurité : une boîte réglée
  par une opératrice sur la machine (DavMail) se règle encore, tant qu'on n'en change pas la cible. Une boîte Microsoft
  ne joint que les serveurs de Microsoft (`…office365.com`, `…outlook.com`, 400 sinon).
- **Une clé ne sert jamais deux fois.** Une boîte ou un compte nouveau reçoit une clé tirée de son nom et d'un
  suffixe au hasard : ce qu'une boîte retirée avait gardé ne se rouvre pas.
- **Les bornes** (§ 1) : un nombre de boîtes et de comptes Teams, pour qui n'est pas opératrice (409) ; une création
  redite avec la même clé d'envoi ne refait rien. Une boîte réglée ailleurs entre-temps : 409 ; une ressource
  retirée entre-temps : 404.

## Ton compte

- **`account/name`** : `name`. Le nom sous lequel elle te connaît. Vide : 400.
- **`account/password`** : `current`, `password`. Toutes tes sessions se ferment, et tes jetons obtenus par connexion
  (tes téléphones) sont révoqués → `{"relogin": true}`. `current` faux : 400 sur son champ. Des essais faux bornés
  par minute, comptés dès leur arrivée : 429.

## Une boîte

- **`GET mail/box?box=`** → `box`, `values` (sans secret), `secrets` (`{"password": true}` : un secret est gardé),
  `ready`, `can_send`, `microsoft`, `signin` (une connexion Microsoft : `state`, `code`, `url`, `until`, `error` ;
  `null` sinon), `rules` (la règle de son canal, ci-dessous).
- **`mail/box/save`** : `box?`, `values`. Sans `box`, une boîte nouvelle ; avec, la régler (les bornes de la console).
  → `box`, `ready`. Un champ qui ne se règle pas ici : 400.
- `values` : `label`, `address`, `enabled`, `auth` (`password` ou `microsoft`), `imap_host`, `imap_port`, `imap_ssl`,
  `user`, `password`, `folders`, `sync_all`, `keep_all` (tout garder en local, ADR 0249), `since_days`,
  `oauth_client_id`, `oauth_tenant`, `smtp_host`, `smtp_port`, `smtp_security`, `smtp_user`, `smtp_password`,
  `save_sent`, `voice`, `display_name`, `sender_name`, `tone`, `instructions`, `signature`, `triage_instructions` (ses
  consignes de tri, ADR 0243).
- **`mail/box/remove`** : `box`. Elle n'est plus relevée ; ce qu'elle en a appris reste.
- **`mail/box/test`** : `box`. Essayer sa connexion ; borné avec les relèves (429, § 1).
- **`mail/box/microsoft`** : `box`. Connecter une boîte Microsoft (ADR 0166) : un code à entrer chez Microsoft ;
  `GET …/mail/box` dit où en est la connexion (`signin`).

## Un compte Teams

- **`GET teams/account?account=`** → `account`, `values` (`label`, `enabled`, `display_name`, `tone`, `instructions`,
  `sign`, `signature`), `extension_key` (`{"hint", "created_at"}`, jamais la clé), `rules` (la règle de son canal).
- **`teams/account/save`** : `account?`, `values`. Sans `account`, un compte nouveau ; avec, le régler → `account`.
- **`teams/account/key`** : `account`. Une clé neuve pour son extension, rendue **cette fois seulement** (`key`) ;
  l'ancienne ne vaut plus.
- **`teams/account/revoke`** : `account`. Retirer la clé : son extension est refusée jusqu'à une clé neuve. Pas de
  clé : 409.
- **`teams/account/remove`** : `account`. Sa clé part avec lui, et ce que son extension avait apporté (conversations,
  messages, brouillons) s'efface.

## Comment ça part (ADR 0207)

- La propriétaire d'une boîte ou d'un compte Teams règle la règle de son canal (`courrier:<clé>`, `teams:<clé>`) :
  pour chaque ligne et pour la ligne par défaut, préparer d'elle-même et comment ça part. Qui écrit, quand, l'ordre
  et le nombre des lignes restent à la console.
- `rules`, dans `GET …/mail/box` et `GET …/teams/account` : `canal`, `set` (le compte a la sienne), `common` (sinon,
  celle de tout son canal, réglée dans la console ; ni l'une ni l'autre : sa règle de départ), `version` (son
  empreinte), `lines` et `default` (`who`, `when`, `prepare`, `reply` — `seule`, `accord`, `brouillon`, `non` —,
  `reply_words`).
- **`rules`** : `canal`, `version`, `lines` (`[{"prepare", "reply"}]`, une par ligne), `default` (`{"prepare",
  "reply"}`). Enregistrée, la règle est celle du compte.
- Ses refus : un autre canal, un autre champ, ou `brouillon` sur une ligne du courrier qui ne l'avait pas : 400 ; une
  ressource qu'on te partage : 403 ; ni à toi ni partagée : 404 ; une `version` qui n'est plus celle d'aujourd'hui, ou
  un autre nombre de lignes : 409.
