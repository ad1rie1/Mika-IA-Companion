# § 3. Ce que le client envoie

Chaque trame qu'un client écrit sur `/ws` : ses champs, qui peut l'envoyer, ce qu'elle rend (§ 4,
`docs/protocole-chat/serveur.md`). Le code fait foi dans `adapters/web/chat_session.py` (`ChatSession.dispatch`, une
méthode par trame) et `adapters/web/protocol.py` (validations, bornes) ; ce que le moteur en fait :
`docs/moteur/chat.md`.

| Trame | Qui | Ce qu'elle rend |
|---|---|---|
| `ping`, `sync`, `chat` | toute connexion | `pong` ; `history` ; `ack` puis `speech` |
| `presence`, `read`, `where` | authentifiée | rien |
| `composing`, `gesture` | authentifiée et présente | rien |
| `approval` | authentifiée | `approval_result`, puis `approvals` |
| `strand_history` | authentifiée (`id` vide), opératrice (un fil de travail) | `history` |
| `verdict`, `strand`, `effort` | opératrice | `verdict_result` ; `strand_result` puis `strands` ; `effort_result` puis `efforts` |

## Les règles à ne pas casser

- **L'identité vient de la session ou du jeton**, jamais d'une trame : aucun champ ne désigne une autre personne.
  `identify`, qu'envoient d'anciens clients, est lue et ignorée.
- **Ce qui ne se suit pas ne répond rien** : du JSON illisible, un type inconnu, un champ hors de ses valeurs (une
  décision, un niveau d'effort, un fil mal nommé). Une trame d'opératrice (`verdict`, `strand`, `effort`) venue d'un
  autre compte rend `forbidden` ; `strand_history` sur un fil de travail, elle, ne rend rien.
- **Les débits** : 20 `chat` par 10 s (au-delà, `rate_limited`) ; 12 par 10 s pour `sync`, `read`, `where`,
  `approval`, `verdict`, `strand`, `strand_history` et `effort` réunis (au-delà, jetées sans réponse).
- **Jamais en file** : `ping`, `composing`, `read` et `where` disent l'état du moment, on ne les garde pas pour plus
  tard. Toute trame reçue, même illisible, prouve que la connexion vit (§ 2).

## `chat`

```json
{"type": "chat", "message": "regarde ça", "client_msg_id": "c1mx3k2-7",
 "attachments": [{"name": "photo.jpg", "type": "image/jpeg", "data": "<base64>"}]}
```

- `message` : 2 000 caractères au plus (`too_long` au-delà, jamais coupé) ; vide et sans pièce, `empty`.
- `client_msg_id` : 64 caractères au plus ; le serveur dédoublonne par lui (un renvoi rend `accepted`, sans seconde
  réponse). À la reconnexion, renvoie tout message non accusé, 4 au plus en vol (chaque accusé fait partir le
  suivant). Sans lui, une réponse impossible arrive en `speech` de repli, pas en second `ack`.
- `attachments` (clé absente s'il n'y en a pas) : 5 au plus, 5 Mio chacun ; `type` : le type MIME ; `data` : du
  base64 **sans retour à la ligne** (un préfixe `data:…;base64,` est toléré). Une pièce écartée se dit dans
  `rejected_attachments` de l'`ack`. Une trame entière ne dépasse pas ~34 Mio (sinon 1009 ; OkHttp n'en envoie pas
  plus de 16 Mio d'un coup).
- Les pièces sont décrites, transcrites ou lues, puis **gardées** (ADR 0106) ; l'envoi ne rend pas de clé, le fil relu
  donne de quoi reprendre sa copie (§ 6, ADR 0215).
- `mode` (absent d'ordinaire) : `"pro"` demande une réponse de travail (ADR 0116), pour une opératrice seulement ;
  ailleurs, ou une autre valeur, le message est ordinaire, sans erreur.
- `strand` (absent d'ordinaire, ADR 0164) : le fil de travail, un identifiant que le client choisit (1 à 40 lettres,
  chiffres, `_` ou `-`), propre au compte ; seulement avec `mode: "pro"`, sinon (ou invalide) le fil avec elle.
- `terminal` (absent d'ordinaire, ADR 0343) : le numéro de la session du terminal d'où part le message (le panneau
  « Mika » du terminal web) ; seulement avec `mode: "pro"` et un `strand`, sinon ignoré. Rien n'en est cru : il ne
  donne à Mika l'écran et le shell de ce terminal que s'il est ouvert, à toi, sur la machine liée au fil, et pas
  coupé (`docs/protocole-moi/serveurs/terminal.md`).
- Un renvoi garde son `mode`, son `strand` et son `terminal`. Au plus 8 `chat` attendent sur une connexion : au-delà, `overloaded`
  (les derniers d'une rafale, jamais les premiers). L'envoi clôt la saisie (`composing`).

**Le mode pro** (ADR 0116) : une réponse de travail, sans seconde passe ni tempérament, en Markdown s'il le faut ; ses
outils se voient en direct (`tool`). Le dernier message d'une rafale décide du mode.

**Les fils de travail** (ADR 0164) : chacun son contexte ; Mika n'y relit que ce fil, sous son titre et sa
description, et y répond. Deux fils sont deux tours : l'un ne supplante pas la réponse qui s'écrit dans l'autre. Ouvrir
un fil, c'est choisir un identifiant neuf et y écrire (`/clear` dans le client web) ; un fil se range en l'archivant.

## `sync`, `presence`, `composing`, `read`

- **`sync`** — `after_id` : le plus grand identifiant **affiché** ; `0` : les derniers messages. → un `history`
  `catchup`, borné (`truncated`) ; un curseur au-delà de la tête du fil → un `history` `initial` avec `reset`. Quand
  l'envoyer : § 2.
- **`presence`** — `here` : l'application passe au premier plan (`true`) ou le quitte. Revenir vaut tout de suite (un
  visage et un panneau frais suivent) ; partir, après un court délai (prendre une photo n'écrit rien). Le dernier état
  voulu s'applique toujours.
- **`composing`** — `on` : le début d'une saisie (au premier caractère) et sa fin (le champ vidé, ou quelques
  secondes sans frappe), sur une transition seulement, jamais une frappe. Tant que la personne écrit, la réponse à son
  message d'avant attend la suite (une réponse au tour entier) et Mika ne lui écrit pas d'elle-même ; au-delà d'un
  plafond, le serveur tient la saisie pour finie. Rien ne s'affiche en retour.
- **`read`** — `up_to` : le plus grand identifiant que la personne a vu (à l'écran, ou « Marquer comme lu » sur une
  notification), si elle l'a permis (« Lui dire quand j'ai lu », activé par défaut). À l'ouverture (après `sync`) et
  à chaque avance ; une valeur qui n'avance pas, ou hors de son fil, est ignorée.

## `where` (ADR 0119)

```json
{"type": "where", "lat": 45.764043, "lon": 4.835659, "accuracy": 12, "label": "Rue de la République, Lyon",
 "age_ms": 1500}
```

- Si la personne l'a permis (« Lui dire où je suis », coupé par défaut), et **au premier plan seulement**.
- `lat`, `lon` : finis et dans leurs bornes, sinon la trame est ignorée ; `accuracy` en mètres (absente ou 0 :
  inconnue) ; `label` : le lieu trouvé par le téléphone (une ligne, 200 caractères au plus) ; `age_ms` : l'âge de la
  mesure **à l'envoi** (trop vieille, ignorée).
- À l'ouverture et à chaque déplacement. À accord égal, le serveur ignore les mesures antérieures à la dernière
  et ne réécrit une position identique que lorsque la précédente a au moins cinq minutes ou pour confirmer
  une stabilité expressément autorisée.
- `ahead: true` autorise aussi la consultation privée avant une initiative (0403), seulement pour une position
  de moins de cinq minutes. Absent ou faux, l'accord reste limité aux réponses. Entre deux mesures autorisées
  et fiables, le serveur peut reconnaître un déplacement rapide et différer le contact pendant deux minutes.
  Deux mesures précises proches et espacées d'au moins 90 secondes peuvent aussi indiquer un arrêt. Celui-ci
  n'appuie une arrivée probable que si le lieu correspond à la destination confirmée. Le téléphone ne déclare
  lui-même ni déplacement ni arrivée dans cette trame.
- `{"type": "where", "off": true}` : elle ne le permet plus, sa dernière position s'efface (à redire à chaque
  ouverture tant que le réglage est coupé).
- Mika ne la regarde qu'en tête-à-tête avec elle ; chaque regard se voit dans le fil (`notes` de la `speech`).

## `gesture` (ADR 0369)

```json
{"type": "gesture", "gesture": "pet", "seconds": 4.5}
```

- La personne a caressé sa tête sur cet écran (ADR 0354) : le client le dit **quand la caresse finit**, une fois par
  caresse, avec sa durée en secondes. `gesture` : `pet`, le seul geste ; un autre, ou une durée qui n'est pas un
  nombre positif, est ignoré ; une durée trop longue est bornée. Au plus quelques gestes par minute et par connexion.
- Ce n'est pas un message : rien ne revient, le fil ne la montre pas. Mika la relit dans son fil, et peut y répondre
  tout de suite : sa réponse arrive comme une parole (`speech`, sans `reply_to`), ou rien si elle se tait. Endormie,
  elle ne la sent pas : la trame est sans effet.

## `approval`, `verdict`

- **`approval`** (ADR 0064) — `id`, `decision` (`accept` ou `refuse`), `digest` : **celui de la carte affichée** ;
  le serveur refuse un accord sur autre chose que ce qui a été montré (`changed`). Refuser n'exige pas d'empreinte. Un
  client peut accepter de lui-même pour une opératrice qui l'a choisi (« Tout accepter », ADR 0170) : la même trame,
  une décision à la fois. `decision` peut aussi être un des `choices` de la carte (`docs/protocole-chat/serveur/
  travail.md`) : `share` pour une demande `vault.pass` (ADR 0329) — son propriétaire partage durablement l'entrée à la
  personne (Utiliser) au lieu d'une carte de 24 h ; empreinte exigée ; un choix que la carte ne propose pas : `invalid`.
  « Tout accepter » ne décide jamais une carte du coffre.
- **`verdict`** (ADR 0113) — `message_id` (une de ses réponses), `verdict` (`ok`, `ko`, vide pour retirer l'avis),
  `comment` (ce qu'elle aurait dû dire ; 2 000 caractères au plus). Le dernier avis vaut ; il passe par l'action
  `transcript.juger` de la console, auditée sous `moi.transcript.juger`.

## `strand`, `strand_history`, `effort`

- **`strand`** (ADR 0164) — le réglage entier d'un fil : `id`, `title` (120 caractères au plus), `description`
  (2 000 au plus, relue en tête du fil à chaque message), vides permis, `archived`. Le dernier vaut ; un fil peut se
  régler avant son premier message.
- **`strand_history`** — les messages d'un fil avant `before` (absent : les plus récents), par pages. `id` vide
  (ADR 0215) : le fil avec elle, ta conversation, jamais celle d'un autre compte ; un `id` : un fil de travail,
  opératrice seulement. → un `history` de mode `strand`.
- **`effort`** (ADR 0287) — `effort` : `low`, `medium`, `high`, `xhigh` ou `max`, vide pour « auto » ; `strand` : un
  fil de travail, absent ou vide pour toute sa conversation. Un fil en auto suit la conversation, la conversation en
  auto suit le rôle qui répond (ADR 0285). Il vaut pour la réponse à ses messages et sa boucle d'outils ; jamais pour
  ce qu'elle écrit d'elle-même, la seconde passe ou ses travaux de fond. Par l'action `transcript.regler_effort`,
  auditée sous `moi.transcript.regler_effort`.

## `ping`

`t` (libre, d'ordinaire l'heure en ms) → `pong` avec le même `t`, même pendant qu'un `chat` se traite.
