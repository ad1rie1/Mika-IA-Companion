# Le protocole du chat — `/ws`

Ce document est pour qui écrit un client de conversation : le client web (`frontend/Web/`), l'application Android
(`frontend/Android/`), un client natif quelconque. Cette carte dit comment se connecter (§ 1, § 2), puis nomme chaque
trame et la fiche qui la détaille : on n'ouvre que celle qu'on touche. Les numéros de section restent, le code des
clients les cite. Quand une fiche et le code ne disent pas la même chose, le code fait foi. Ce que le moteur fait
derrière : `docs/moteur/chat.md` ; les écrans de tous les jours passent par l'API par personne
(`docs/protocole-moi.md`).

| | |
|---|---|
| Les routes | `adapters/web/app.py` (`create_app` : `/ws`, `/files/…`), `adapters/web/auth_routes.py` (`/auth/*`), `adapters/web/doors.py` (`/api/phone/…`) |
| Le dialogue de `/ws` | `adapters/web/chat_session.py` (`ChatSession`) |
| Les trames, leurs bornes | `adapters/web/protocol.py` |
| Qui reçoit quoi | `adapters/web/hub.py` (`Hub`) |
| Sessions, jetons, CSRF | `adapters/web/session.py`, `adapters/web/accounts.py` |
| Les notifications | `adapters/web/push.py`, `adapters/push/seal.py` |
| Décisions | 0038, 0051, 0056, 0062, 0064, 0077, 0116, 0164, 0215, 0287, 0308, 0369 |

## 1. S'authentifier

Il n'y a pas de conversation anonyme : `serve` exige un compte. Les erreurs sont `{"error": "…"}`, dans la
langue de l'installation ; un corps JSON de ces routes fait 64 Kio au plus (413 au-delà).

**Un navigateur** a une session :

1. `GET /auth/whoami` plante le cookie lisible `csrftoken` et dit `{authenticated, auth_required, needs_bootstrap,
   bootstrap_code_required, language}`, plus `username`, `display_name`, `person_id`, `operator` une fois connecté.
   `language` (`fr`, `en`) : la langue de l'installation (`MIKA_LANGUAGE`, ADR 0380), celle des écrans et de tout ce que
   le serveur écrit (ADR 0381).
2. `POST /auth/login {username, password}`, avec l'en-tête `X-CSRFToken` (la valeur du cookie) : le cookie de
   session `sessionid` (`HttpOnly`). 401 : identifiants invalides ; 429 avec `Retry-After` : trop d'échecs, par nom et
   par adresse (comptés avec ceux de `POST /auth/token`).
3. `POST /auth/bootstrap {username, password}` crée le premier compte, opérateur, tant qu'il n'en existe aucun (409
   sinon ; 400 sans nom ou pour un mot de passe refusé). Depuis une autre machine que celle du serveur, il porte aussi
   `code`, le code de premier démarrage écrit au journal du serveur (`bootstrap_code_required`) : sans lui, 403.
4. `/ws` s'ouvre avec le cookie, depuis une origine déclarée (`--origin`) ; une origine inconnue est refusée avant
   l'ouverture (§ 2).
5. `GET` ou `POST /auth/logout` avec l'en-tête CSRF : la session ne vaut plus, ses connexions se ferment.

Un `POST` sans l'en-tête CSRF juste : 403.

**Un client natif** (application mobile, moteur de jeu) n'a ni cookie ni `Origin` : il présente un jeton,
`Authorization: Bearer mw_…`, **toujours sans en-tête `Origin`** (avec une, seule la session compte et le jeton est
ignoré).

| Route | Ce qu'elle fait |
|---|---|
| `POST /auth/token` | obtenir un jeton par identifiant et mot de passe |
| `GET /auth/whoami` | dire qui est ce jeton |
| `DELETE /auth/token` | rendre son jeton |
| `POST /auth/push` | dire où notifier le téléphone fermé (§ 5) |
| `DELETE /auth/push` | ne plus le notifier |

- **`POST /auth/token`** `{"username", "password", "label", "client"}`. `label` : le nom de l'appareil
  (« Android · Google Pixel 8 »). `client` : `mobile` pour une application qui reçoit hors ligne (une messagerie :
  Mika peut y écrire à la personne absente), `screen` (le défaut) pour un écran ou un moteur, `tool` pour un outil
  branché par MCP (ADR 0289 : il n'ouvre que `/mcp/moi`, `docs/protocole-moi.md` § 11, ni ce chat ni l'API).
- Réponse 200, `Cache-Control: no-store` : les champs de `whoami`, plus `token`, `token_id` et `client`. Le jeton
  n'est montré qu'une fois : garde-le chiffré. Erreurs : 400 (champ manquant, `client` inconnu), 401 (identifiants
  invalides), 403 (une `Origin` : un navigateur), 429 avec `Retry-After`.
- **`GET /auth/whoami`** avec le jeton : les mêmes champs, plus `client` et `token_id` ; `authenticated: false` pour un
  jeton inconnu ou révoqué.
- **`DELETE /auth/token`** : le jeton ne vaut plus rien, ses connexions se ferment en 4401 → `{"ok": true}` ; 401 pour
  un jeton déjà invalide.
- Un jeton dure jusqu'à ce qu'on le rende ou qu'un opérateur le révoque (Console › Comptes, `mika token revoke <id>`).
  Un compte désactivé rend muets tous ses jetons ; un jeton obtenu par mot de passe tombe aussi quand le mot de passe
  change. Au-delà d'un plafond de jetons obtenus par connexion, le moins récemment utilisé est révoqué.
  `mika token create <compte> --client mobile|screen|tool --label …` en donne un sans mot de passe (serveur arrêté).
- **`POST /auth/push`**, avec un jeton `mobile` : `{"token": "<jeton Firebase du téléphone>", "key": "<32 octets,
  base64>"}` → `{"ok": true, "available": true|false}` (`available` : le serveur a une clé Firebase ; sinon rien ne
  partira), `Cache-Control: no-store`. 400 (jeton Firebase manquant ou avec des espaces, clé qui n'est pas 32 octets
  en base64), 401 (jeton invalide), 403 (une `Origin`, ou un jeton qui n'est pas `mobile`). Le redire ne coûte rien ;
  un même jeton Firebase quitte tout autre jeton de l'application.
- **`DELETE /auth/push`** retire l'inscription ; rendre ou révoquer le jeton de l'application la retire aussi.

## 2. Ouvrir la connexion

`ws(s)://<serveur>/ws`. En-têtes d'un client natif :

| En-tête | Valeur | Rôle |
|---|---|---|
| `Authorization` | `Bearer mw_…` | le compte |
| `X-Mika-Presence` | `here` (défaut) ou `away` | quelqu'un regarde-t-il l'écran ? |

- **Présente** (`here`, ou rien) : le serveur annonce la personne et envoie de lui-même, dans l'ordre, un `history`
  `initial`, un `emotion_update`, un `inner_state_update`, les `approvals` s'il y en a ; pour une opératrice, `strands`
  puis `efforts`. Le client envoie ensuite `sync` seulement s'il a déjà un curseur.
- **Absente** (`away` : l'application en arrière-plan, qui ne fait que recevoir) : personne n'est annoncé, rien n'est
  envoyé de lui-même, ni fil, ni visage, ni panneau. Le client envoie **toujours** `sync` (son curseur, ou `0`). Ce
  qui est adressé à la personne arrive quand même (sa parole, sans voix ; les accusés ; les rattrapages).
- L'application Android n'ouvre une connexion absente que le temps d'envoyer une réponse écrite dans une
  notification : fermée, elle ne garde rien d'ouvert (la batterie) et reçoit par Firebase (§ 5, ADR 0077).

| Code de fermeture | Sens | Que faire |
|---|---|---|
| 4401 | jeton ou session invalide, révoqué, ou droits changés (aussi juste après l'ouverture) | ne pas réessayer en boucle : `GET /auth/whoami` ; `authenticated: false` → l'écran de connexion ; `true` → se reconnecter |
| poignée de main refusée (HTTP 403) | origine inconnue (un navigateur), ou client natif sans jeton | terminal |
| 1009 | trame trop grande (§ 3, `chat`) | — |
| autre | réseau ; 1011 : le serveur n'a pas eu le pong de ses propres pings | se reconnecter, à intervalle croissant et plafonné, remis à zéro à l'ouverture |

Une connexion silencieuse peut être morte sans le dire (un portable en veille, un mandataire). Le client envoie `ping`
toutes les 20 s, et se reconnecte quand ses pings restent sans réponse (deux pongs manqués au premier plan). Le
serveur tient pour vivante une connexion qui lui a envoyé une trame depuis peu : c'est ce qui décide d'une
notification (§ 5). Deux précautions :

- juger sur le ping, pas sur le silence : un onglet caché, que le navigateur ne réveille plus qu'une fois par minute,
  reçoit son `pong` et ne doit pas être coupé pour son seul silence ;
- compter le délai du ping une fois la montée finie : tant qu'un `chat` et ses fichiers montent, le `pong` attend
  derrière eux et ce silence ne prouve rien. Le serveur laisse de même au pong de ses pings WebSocket le temps de
  monter la plus grande trame avant de fermer (1011).

## 3. Ce que le client envoie

Chaque trame, ses champs, qui peut l'envoyer et ce qu'elle rend : `docs/protocole-chat/client.md`. L'identité vient
toujours de la session ou du jeton : il n'y a pas de trame pour se présenter. « Opératrice » : une connexion
authentifiée d'un compte opérateur.

| Trame | Champs | Ce qu'elle dit | Qui |
|---|---|---|---|
| `ping` | `t` | la connexion vit ; → `pong` | toute connexion |
| `sync` | `after_id` | le dernier message affiché ; → `history` (rattrapage) | toute connexion |
| `chat` | `message`, `client_msg_id`, `attachments?`, `mode?`, `strand?` | un message, ses pièces jointes ; le mode pro et son fil de travail | toute connexion |
| `presence` | `here` | l'application passe au premier plan, ou le quitte | authentifiée |
| `composing` | `on` | la personne commence à écrire, ou cesse | authentifiée et présente |
| `gesture` | `gesture`, `seconds` | une caresse sur sa tête, quand elle finit (ADR 0369) | authentifiée et présente |
| `read` | `up_to` | jusqu'où elle a lu son fil, si elle l'a permis | authentifiée |
| `where` | `lat`, `lon`, `accuracy?`, `label?`, `age_ms?` — ou `off` | où elle est, si elle l'a permis (ADR 0119) | authentifiée |
| `approval` | `id`, `decision`, `digest` | décider d'une carte d'accord (ADR 0064) | authentifiée |
| `verdict` | `message_id`, `verdict`, `comment?` | juger une de ses réponses (ADR 0113) | opératrice |
| `strand` | `id`, `title`, `description`, `archived` | régler un fil de travail (ADR 0164) | opératrice |
| `strand_history` | `id`, `before?` | relire un fil par pages : le fil avec elle (ADR 0215), ou un fil de travail | authentifiée ; opératrice pour un fil de travail |
| `effort` | `effort`, `strand?` | forcer l'effort de réflexion de ses réponses, ou le rendre à « auto » (ADR 0287) | opératrice |

## 4. Ce que le serveur envoie

Chaque trame, ses champs et les connexions qui la reçoivent. Une trame inconnue s'ignore ; les instants sont en
millisecondes.

La conversation, détaillée dans `docs/protocole-chat/serveur.md` :

| Trame | Ce qu'elle dit |
|---|---|
| **`ack`** | le sort d'un message : reçu, refusé (et pourquoi), ou reçu sans réponse possible (`no_reply`) |
| **`speech`** | sa parole (ses bulles, sa voix, ses fichiers, ses `notes`), une pensée à voix haute, ou une trame sans texte |
| **`history`** | un morceau du fil : à l'ouverture, en rattrapage, ou la page d'un fil relu |

Les accords et le travail, détaillés dans `docs/protocole-chat/serveur/travail.md` :

| Trame | Ce qu'elle dit |
|---|---|
| **`approvals`** | les cartes d'accord de la personne, la liste entière (ADR 0064) |
| **`approval_result`** | le sort d'une décision |
| **`verdict_result`** | le sort d'un avis (ADR 0113) |
| **`tool`** | ses outils en direct pendant une réponse en mode pro, jamais gardés (ADR 0116) |
| **`strands`** | ses fils de travail, la liste entière (ADR 0164) |
| **`strand_result`** | le sort d'un réglage de fil |
| **`efforts`** | l'effort de réflexion forcé, et ce que vaut « auto » (ADR 0287) |
| **`effort_result`** | le sort d'un réglage d'effort |

Son état et le direct, détaillés dans `docs/protocole-chat/serveur/etat.md` :

| Trame | Ce qu'elle dit |
|---|---|
| **`emotion_update`** | son visage entre deux tours, vers un écran regardé |
| **`inner_state_update`** | le panneau de sa vie intérieure (et la route qui décide d'une action de projet) |
| **`changed`** | ce qui a changé dans ce que montre l'API par personne, jamais le contenu (ADR 0308) |
| **`pong`** | la réponse à `ping`, avec son `t` |

## 5. Notifier

Quand notifier une parole, et ce qui part par Firebase : `docs/protocole-chat/notifier.md`.

- **Par la connexion** (l'application ouverte, ou quittée depuis peu) : le client notifie une parole de Mika dans le
  fil, quand l'application n'est pas au premier plan, sauf la réponse à une question posée d'un autre appareil.
- **Par Firebase** (l'application fermée, ADR 0077) : le serveur envoie à chaque téléphone inscrit (`POST /auth/push`)
  qui ne la regarde pas un message de données chiffré pour lui seul ; son clair est une parole (`speech`) ou une
  réponse qu'elle propose d'envoyer à ta place (`phone_draft`). Dédoublonne par `id`.

## 5 bis. Les messages du téléphone (ADR 0120)

Les notifications de WhatsApp, Messenger et Messages que l'application lit, si tu le permets, et le sort des réponses
qu'elle propose : `docs/protocole-chat/telephone.md`. Sous le jeton `mobile` de l'application, pour une propriétaire
seulement.

| Route | Ce qu'elle fait |
|---|---|
| `POST /api/phone/inbox` | les messages lus dans les notifications |
| `POST /api/phone/settled` | le sort des réponses proposées (`sent`, `other`, `copied`, `ignored`, `failed`) |

## 6. Les fichiers

Une entrée d'`attachments` et le téléchargement : `docs/protocole-chat/fichiers.md`.

- Un fichier qu'elle envoie porte `id`, `name`, `kind`, `mime`, `size`, `url` (`/files/<id>`) et `available` ; une
  pièce de la personne, `name` et `kind`, et les mêmes champs une fois gardée (ADR 0106, 0215).
- `GET /files/<id>`, avec le jeton ou la session : en pièce jointe, sous un type sûr ; 404 pour un fichier inconnu
  **ou** qui n'est pas à toi, 410 pour un fichier retiré.
- Tous les fichiers d'une conversation, page par page : `docs/protocole-moi/fichiers-du-chat.md`.

## 7. Derrière un mandataire

Le mandataire doit laisser passer `Authorization` et `X-Mika-Presence` à la mise à niveau WebSocket. Les pings du
client tiennent dans n'importe quel délai de lecture ; ce qui dimensionne le mandataire, c'est la console :
`deploy/README.md`.
