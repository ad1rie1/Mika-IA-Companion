# § 4. Ce que le serveur envoie : les accords et le travail

Sous-fiche de `docs/protocole-chat/serveur.md` : les cartes d'accord, le sort d'une décision ou d'un avis, ses outils
en direct, ses fils de travail et l'effort de réflexion. Le code fait foi dans `adapters/web/hub.py`
(`push_approvals`, `activity`, `push_strands`, `push_efforts`), `adapters/web/protocol.py` (`tool_activity`,
`strands`, `efforts`) et `adapters/web/chat_session.py` (chaque `…_result`).

## Les règles à ne pas casser

- **Montre exactement la dernière liste `approvals` reçue**, et pars d'une liste vide à chaque connexion : une carte
  absente n'attend plus rien.
- **Ce qui partira se montre tel quel** : le `text` d'une carte, les `args` et le `result` d'un outil sont du texte
  brut, jamais interprétés.
- **`tool` n'est gardé nulle part** (ni historique, ni notification, ni serveur) : un client le garde en mémoire
  seulement, rien ne se rattrape.
- Chaque `…_result` revient à la connexion qui a envoyé la trame, et dit `forbidden` à qui n'a pas le droit.

## `approvals` (ADR 0064)

Les cartes d'accord de la personne : un appel qu'elle veut faire au dehors et qui attend **son** accord. À ses
connexions authentifiées, la liste entière : à chaque changement, après chaque décision, et à l'ouverture s'il y en a.

```json
{"type": "approvals", "items": [{"id": 905, "title": "Appeler « prevision » (meteo) : {\"ville\": \"Lyon\"}",
  "text": "Service : meteo\nOutil : prevision\nCe qui partira :\n…", "digest": "3f9c…", "blocked": "",
  "expires_at": 1790602215002, "capability": "mcp.call", "op": "", "draft": "", "choices": []}]}
```

- `text` : exactement ce qui partira ; `digest` : à rendre dans `approval` (§ 3).
- `blocked` non vide : ça ne peut pas partir tel quel (l'outil a changé, n'est plus servi, la carte a expiré) ; ne
  propose que « refuser ». `expires_at` (ms, ou `null`) : passé ce moment, la carte ne vaut plus.
- `capability` : ce qu'elle veut faire (`mcp.call`, `email.send`, `teams.send`…) ; `op` : son geste, pour un domaine
  qui en a plusieurs sous une capacité (`taper` : une commande dans ton shell, ADR 0343 ; vide sinon) ; `draft` : son
  brouillon d'un mail ou d'une réponse Teams (vide sinon), que le client web renvoie vers Mail ou Teams (ADR 0191).
- `choices` : ce que la carte peut décider d'autre qu'accepter ou refuser, à rendre comme `decision` d'`approval` —
  `["share"]` pour faire passer une entrée du coffre (`vault.pass`) : la partager durablement (ADR 0329) ; `[]` sinon.
- Pas de notification système pour une carte : la parole qui l'accompagne en fait une.

**`approval_result`** — `{"type": "approval_result", "id": 905, "status": "approved"}`. `status` : `approved`,
`rejected`, `unknown` (déjà décidée, ou inconnue), `changed` (relis la carte), `blocked`, `expired`, `forbidden` (pas
à toi de décider), `invalid` (un choix que la carte ne propose pas). Un choix fait (`share`) rend `approved`. Une liste
`approvals` à jour suit.

## `verdict_result` (ADR 0113)

`{"type": "verdict_result", "message_id": 812, "verdict": "ko", "comment": "…", "status": "ok"}`. `status` : `ok`,
`invalid` (pas une de ses réponses, ou oubliée), `forbidden` (pas une opératrice), `failed` (réessayer) ; `comment`
seulement avec `ok`.

## `tool` (ADR 0116)

Ses outils en direct pendant une réponse en mode pro, aux écrans regardés, d'opératrice authentifiée, de la personne
à qui elle répond :

```json
{"type": "tool", "episode": "01JB…", "reply_to": 811, "phase": "start", "call_id": "toolu_01…",
 "name": "memory_search", "args": "{\"query\": \"anniversaire de Léa\"}", "at": 1790601613001}
{"type": "tool", "episode": "01JB…", "reply_to": 811, "phase": "end", "call_id": "toolu_01…",
 "name": "memory_search", "args": "…", "ok": true, "result": "3 souvenirs : …", "duration_ms": 182, "at": 1790601613183}
```

| `phase` | Champs | Sens |
|---|---|---|
| `start` | `call_id`, `name`, `args` | un outil part |
| `end` | `call_id`, `name`, `args`, `ok`, `result`, `duration_ms` | il a fini (`ok` faux : échec ou appel refusé) ; un `end` **sans `start`** crée sa ligne |
| `note` | `text` | ce qu'elle a écrit entre deux appels |
| `done` | `outcome` | l'épisode est fini (`done`, `failed`, `timeout`, `abstained`, `superseded`, `preempted`, `cancelled`…) |

- `reply_to` : le message auquel elle répond, le `user_message_id` de la `speech` qui suivra (ou `null`). Une réponse
  supplantée peut être suivie d'un nouvel `episode`, au même `reply_to`.
- `args` (du JSON, en texte) et `result` sont bornés, coupés par `…[coupé]`. `strand` : le fil de travail (ADR 0164).
- `done` et la `speech` arrivent dans un ordre ou dans l'autre.

## `strands` (ADR 0164)

Ses fils de travail, à ses connexions d'opératrice : à l'ouverture (après le `history` initial, le visage et le
panneau), après un réglage et après chaque message écrit dans un fil. La liste entière, du plus récemment actif au plus
ancien, archivés compris :

```json
{"type": "strands", "items": [{"id": "s1mx4k2", "title": "Devis Intelligent Networks",
  "description": "Le commercial d'IN ; montants HT.", "archived": false, "count": 12,
  "first_at": 1790601612771, "last_at": 1790605212771, "opener": "liste moi les devis"}]}
```

`count` : ses messages (0 pour un fil seulement réglé) ; `opener` : le début de son premier message, de quoi le nommer
sans titre.

**`strand_result`** — `{"type": "strand_result", "id": "s1mx4k2", "status": "ok"}` ; `status` : `ok`, `invalid` (un
champ trop long), `forbidden`, `failed` (réessayer).

## `efforts` (ADR 0287)

L'effort de réflexion de ses réponses, le réglage entier, à ses connexions d'opératrice : à l'ouverture (après
`strands`) et après un réglage.

```json
{"type": "efforts", "conversation": "high", "strands": {"s1mx4k2": "max"}, "auto": {"chat": "medium", "pro": ""}}
```

- `conversation` : ce qu'elle a forcé pour toute sa conversation (vide : auto) ; `strands` : les fils qui ont le leur
  (absent : il suit la conversation).
- `auto` : ce que vaut « auto » en ce moment pour le rôle qui lui répond (`chat`) et pour le mode pro (`pro`) ; vide :
  le défaut du modèle. De quoi écrire « auto · moyen ».

**`effort_result`** — `{"type": "effort_result", "strand": "", "effort": "high", "status": "ok"}` ; `strand` vide :
toute la conversation ; `status` : `ok`, `invalid`, `forbidden`, `failed`.
