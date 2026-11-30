# § 13. Agenda : tes comptes, régler un agenda, ses droits

Paramètres › Agendas : tes comptes d'agenda et leur connexion, un agenda de plus, régler un agenda, le partager, et
son tableau de droits (Outils › Droits). Le code fait foi dans `app/domains/agenda/account_settings.py` (les comptes)
et `app/domains/agenda/api.py` (les droits) ; ce que le moteur en fait : `docs/moteur/plugins/agenda/droits.md` et
`docs/moteur/plugins/agenda/fournisseurs.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/agenda/accounts` | tes comptes, et ce que le serveur sait brancher |
| `POST /api/moi/agenda/account/save` | brancher un compte, ou régler un des tiens |
| `POST /api/moi/agenda/account/try` | essayer un serveur CalDAV, sans rien enregistrer |
| `POST /api/moi/agenda/account/google/start` | commencer la connexion Google |
| `POST /api/moi/agenda/account/google/finish` | la finir en collant une adresse ou un code |
| `GET /api/moi/agenda/google/retour` | la redirection directe de Google |
| `POST /api/moi/agenda/account/microsoft/start` | connecter Outlook.com / Microsoft 365 |
| `POST /api/moi/agenda/account/sync` | synchroniser maintenant |
| `POST /api/moi/agenda/account/disconnect` | retirer la connexion Google ou Microsoft |
| `POST /api/moi/agenda/account/remove` | retirer un compte branché |
| `POST /api/moi/agenda/calendar/new` | un agenda de plus |
| `POST /api/moi/agenda/calendar/save` | régler un agenda |
| `GET /api/moi/agenda/rights?calendar=` | son tableau de droits |
| `POST /api/moi/agenda/rights/save` | le régler, ou revenir à celui de départ |

## Les règles à ne pas casser

- **Un compte est à qui le branche** : à toi, ou « à toi » pour une propriétaire. Régler, connecter, synchroniser,
  retirer un compte, régler un agenda et son tableau de droits : son propriétaire seulement.
- **Un mot de passe n'est jamais rendu** (`secrets: {"password": true}` dit qu'il est gardé). Laissé vide, il reste ;
  le serveur CalDAV ou l'identifiant changent : le redonner (400, `fields.password`).
- **Pour qui n'est pas opératrice, un serveur sur Internet seulement** (400 sur `url` : ni cette machine — DavMail sur
  `localhost` —, ni le réseau privé) ; il est revérifié sur Internet à chaque connexion.
- **La clé d'un compte vient de son nom affiché** (sinon de sa sorte), jamais de son adresse.
- **Un partage dans Mika n'est pas un partage chez Google ou Microsoft.**

## `GET /api/moi/agenda/accounts`

- → `{"plugged", "accounts", "google", "microsoft_app", "kinds", "services", "colors", "reminders", "max"}`.
- `accounts` : ton compte du système d'abord (`system` vrai), puis ceux que tu as branchés — `key`, `kind`,
  `kind_label`, `label`, `system`, `address`, `enabled`, `url` (CalDAV : l'adresse du serveur), `url_set` (un
  abonnement ne rend jamais son adresse, qui ouvre l'agenda à qui la connaît), `username`, `secrets`,
  `oauth_client_id`, `oauth_tenant` (Microsoft), `synced_at`, `tried_at`, `failures`, `error` (la dernière panne, en
  mots).
- Et `signin` (Google et Microsoft : `state` — `connectee`, `en_attente`, `a_faire` —, `code` et `url` du code
  d'appareil, `until`, `error` ; `null` sinon), `abilities` (`write` ; `calendars` : y créer un agenda) et `calendars`
  (ses agendas, comme dans `…/agenda/calendars`).
- `google` : `app` (l'application Google du serveur est réglée), `direct` (elle revient seule au serveur).
  `microsoft_app` : celle de Microsoft l'est. `kinds` : les sortes à brancher, `[{"code", "label"}]`. `services` :
  les aides CalDAV (`key`, `name`, `url`, `help`). `max` : combien de comptes tu peux brancher (`null` : une
  opératrice).

## Brancher, connecter, retirer

| Route | Corps | Ce que ça fait |
|---|---|---|
| `POST …/account/save` | `account?`, `kind` (sans `account`), `values` | brancher un compte → `{"ok", "message", "account"}`, ou régler un des tiens (ci-dessous). Audité `moi.agenda_compte` |
| `POST …/account/try` | `url`, `username`, `password` (ou `account` : un compte CalDAV à toi, son mot de passe gardé) | → `{"ok", "message", "calendars"}` (`local`, `name`, `color`, `writable`, `primary`, `selected`) ; un refus du serveur : `ok` faux et ses mots. Un autre compte que CalDAV : 409 ; CalDAV pas branché ici : 503. Borné par compte (429) |
| `POST …/account/google/start` | `account` | → `{"ok", "url", "until", "direct"}` : l'adresse de consentement à ouvrir. Sans application Google réglée sur le serveur : 409 (« L'application Google de ce serveur n'est pas réglée… ») |
| `POST …/account/google/finish` | `account`, `text` | la finir en collant l'adresse de la page qui n'a pas pu s'ouvrir (`http://127.0.0.1…`), celle de la page de retour du serveur, ou son code : connecté, il se synchronise. Une adresse qui ne vient pas d'une connexion commencée par toi, ou expirée, une case non cochée : 400 (`fields.text`). Audité `moi.agenda_connexion` |
| `GET …/agenda/google/retour` | — | la redirection directe de Google (une application « Web » du serveur, à son origine HTTPS). Avec une session, le parcours finit ici, pour qui l'a commencé. Sans session (le navigateur du téléphone) : une page « Encore une étape » dit de coller son adresse dans l'application (`…/google/finish`) |
| `POST …/account/microsoft/start` | `account` | → `{"ok", "code", "url", "until", "state", "error"}` : un code à entrer chez Microsoft ; la fin de l'attente est poussée (`agenda`), puis `…/account/sync` |
| `POST …/account/sync` | `account` | synchroniser maintenant (`agenda.synchroniser` : relu dans les secondes qui suivent, même quand Mika dort) ; un compte Google ou Microsoft connecté retrouve d'abord son adresse |
| `POST …/account/disconnect` | `account` | Google ou Microsoft : la connexion retirée (chez Google aussi) et oubliée ; le compte reste, à reconnecter. Un autre : 409. Audité `moi.agenda_deconnexion` |
| `POST …/account/remove` | `account` | retirer un compte branché : ses agendas et leur copie partent ; ton agenda du système reste (409). Audité `moi.agenda_compte_retire` |

- **`…/account/save`** : `kind` (pour brancher) : `google`, `microsoft`, `caldav`, `ical` ; `values` : `label`,
  `enabled`, `url`, `username`, `password`, `address`, `oauth_client_id`, `oauth_tenant`. Un champ inconnu, un CalDAV
  ou un abonnement sans adresse : 400 ; trop de comptes, ou un compte réglé ailleurs entre-temps : 409.
- Un CalDAV ou un abonnement se synchronise aussitôt. Une création redite avec la même clé d'envoi ne refait rien.
- **Google, sans session** : le `state` seul ne finit rien — un parcours commencé par une personne et consenti par
  une autre rattacherait l'agenda Google de la seconde au compte de la première.

## Un agenda : en créer, le régler, le partager

| Route | Corps | Ce que ça fait |
|---|---|---|
| `POST …/calendar/new` | `name`, `account?` (vide : ton compte du système) | un agenda de plus (`agenda.nouvel_agenda`) → `made.calendar` ; un compte qui ne le sait pas : 409 |
| `POST …/calendar/save` | `calendar`, et ce qui change parmi `name`, `about` (voir dessous), `color` (vide, ou une de `colors` : le rose est à Mika), `hidden` (masqué : Mika ne s'en sert plus), `reminder` (vide, `non`, `15`, `30`, `60`, `veille`), `followed` (synchronisé ; `null` : ce que le fournisseur coche) | le régler ; rien à changer : 409. Audité `moi.agenda_reglage` |

- **Son nom** (`agenda.renommer`, audité `moi.agenda.renommer`) : un agenda du système change de nom pour de bon (un
  nom vide : 400). Un agenda branché prend un nom à lui, ici seulement : ni Google, ni Microsoft, ni le serveur CalDAV
  ne sont touchés, sa synchronisation ne le change pas, et un nom vide (ou le sien) lui rend celui de son fournisseur.
  Ce nom est celui que voient aussi ses outils et la console.
- **À quoi il sert** (`about`, `agenda.decrire`, audité `moi.agenda.decrire`, ADR 0328) : écrit pour Mika par son
  propriétaire seul, 300 caractères au plus sans les blancs du bord (au-delà : 400, `fields.about`) ; vide l'efface. Il
  reste ici, rien ne part chez le fournisseur ; un partage le lit dans `about`, sans pouvoir le changer.
- **Le partager** : `POST /api/moi/shares/set` avec `kind: "agenda"` et la clé de l'agenda (§ 9,
  `docs/protocole-moi/partages.md`), à une personne qui a un compte. Son tableau de droits reçoit la ligne de la
  personne : lire ; lire et préparer (Mika y écrit sur l'accord du propriétaire) ; s'en servir (elle y écrit et
  répond, sur l'accord de la personne).

## Son tableau de droits (Outils › Droits)

- **`GET …/agenda/rights?calendar=`** → `{"calendar", "set", "lines", "default"}` : réglé (`set`), sinon celui que
  son propriétaire et ses partages donnent.
- Une ligne : `who`, `canal`, `when`, `read`, `write` (`non`, `accord`, `seule`), `respond` (`non`, `accord`), `keep`
  (`rien`, `prive`, `perso`, `public`), et `words` (chacune en mots).
- **`POST …/agenda/rights/save`** : `{"calendar", "lines", "default"}` (30 lignes au plus ; `words` ignoré), ou
  `{"calendar", "reset": true}` (le tableau de départ). Une ligne refusée : 400 avec `fields`. Audité
  `moi.agenda_droits`.
- Le propriétaire et le partage restent la première porte : une ligne n'ouvre jamais un agenda à qui n'en est ni le
  propriétaire ni ne le reçoit en partage.
