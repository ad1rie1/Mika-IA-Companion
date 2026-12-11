# § 4. Ce que le serveur envoie

Chaque trame que le serveur écrit sur `/ws`, ses champs et qui la reçoit. Le code fait foi dans
`adapters/web/protocol.py` (les trames), `adapters/web/hub.py` (`Hub` : qui reçoit quoi) et
`adapters/web/chat_session.py` (les réponses aux trames du client) ; ce que le moteur en fait : `docs/moteur/chat.md`.

Cette fiche détaille la conversation : `ack`, `speech`, `history`. Le reste a ses sous-fiches :

| Sous-fiche | Ses trames |
|---|---|
| `docs/protocole-chat/serveur/travail.md` | `approvals`, `approval_result`, `verdict_result`, `tool`, `strands`, `strand_result`, `efforts`, `effort_result` |
| `docs/protocole-chat/serveur/etat.md` | `emotion_update`, `inner_state_update`, `changed`, `pong` |

## Les règles à ne pas casser

- **Une trame ou un champ inconnus s'ignorent.** Les instants sont en ms ; le fil s'ordonne par `id`, jamais par `ts`.
- **Ce qu'elle dit à quelqu'un ne part qu'aux connexions de cette personne**, absentes comprises ; une pensée à voix
  haute, seulement aux écrans qu'on regarde. Une personne sans connexion rattrape par `sync`.
- **Une seule voix** : `speak` n'est vrai que pour un écran regardé de la personne (celui qui a demandé, sinon le plus
  récemment actif).
- Un `ack` revient à la connexion qui a envoyé le `chat` ; le second (`no_reply`), à toutes celles de la personne.

## `ack`

```json
{"type": "ack", "client_msg_id": "c1mx3k2-7", "status": "accepted",
 "rejected_attachments": [{"name": "film.mp4", "reason": "too_large"}]}
```

Le sort d'un `chat`, une fois par message (deux pour `no_reply`) ; `rejected_attachments` s'il a écarté une pièce.

| `status` | Sens |
|---|---|
| `accepted` | reçu (y compris un renvoi) |
| `rate_limited`, `overloaded` | non reçu : trop vite, ou trop de messages en attente (sur la connexion, ou dans tout le serveur) |
| `too_long`, `empty`, `attachments_rejected` | non reçu : le message lui-même (`rejected_attachments[].reason` : `too_many`, `too_large`, `invalid`) |
| `no_reply` | **second** accusé d'un message reçu : la réponse ne viendra pas ; `reason` : `no_model`, `unreachable`, `timeout`, `too_late`, `error` ; pour une opératrice, `detail` (la cause en clair) et `href` (où la réparer) |

Un statut inconnu est un refus. `no_reply` suit une `speech` sans texte ; la bulle reste « envoyée », une note dit
« Mika n'a pas pu répondre — réessaie ».

## `speech`

```json
{"type": "speech", "text": "Avec plaisir [LAUGH] !", "emotion": "happy", "emotion_intensity": 0.6,
 "emotion_blend": [{"emotion": "happy", "weight": 0.8}], "emotion_state": {}, "source": "reply",
 "person_id": "user_3", "speak": false, "voice_reason": "…", "voice_persona": "speaking",
 "voice_profile": {"pitch": 1.0, "rate": 1.0, "gain": 1.0}, "mode": "",
 "message_id": 812, "user_message_id": 811, "client_msg_id": "c1mx3k2-7",
 "attachments": [{"id": "9f2c…", "name": "courses.md", "kind": "file", "mime": "text/markdown", "size": 312,
                  "url": "/files/9f2c…", "available": true}]}
```

- `text` porte des jetons de voix (`[SIGH]`, `[LAUGH]`, `[BREATH]`, `[PAUSE:400]`), qu'un client sans voix retire.
  Une **ligne vide** sépare deux bulles (ADR 0112) : un seul message côté serveur, des bulles montrées l'une après
  l'autre à l'arrivée (« Mika écrit… » entre deux), ses fichiers sous la dernière.
- **Texte vide** : « Mika écrit… » cesse, la bulle de la personne reçoit son identifiant. Elle a choisi de se taire,
  sauf `voice_reason: "asleep"` (elle répondra à son réveil) ou un `ack` `no_reply` qui suit.
- `emotion`, `emotion_intensity`, `emotion_blend` (toujours une liste), `emotion_state` : le visage du message, sous la
  forme d'`emotion_update`. Une émotion est l'un des noms que connaissent les clients : jamais `in_love`, qui y sort
  en `love` (ADR 0363), dans toutes les trames et l'historique.
- `voice_reason` : le serveur pose `silence`, `asleep`, `other_tab` (un autre écran parle), `pro` et
  `error_fallback_muted` ; toute autre valeur est informative. `voice_profile` n'est jamais nul.
- `voice_persona: "inner"` : une pensée à voix haute, hors du fil (`message_id`, `user_message_id`, `client_msg_id`
  nuls) ; à l'écran regardé seulement, **jamais en notification**.
- `source: "error"` sans identifiant : un texte de repli de la machine, pas une parole d'elle.
- `user_message_id`, `client_msg_id` rattachent la réponse au dernier message de la rafale ; les autres arrivent par
  le `history` qui la précède.
- `attachments` : ses fichiers (§ 6), toujours présent, souvent vide.
- `mode` : `"pro"` ou `""` sur une parole, absent d'une trame sans texte ou de repli. Une réponse pro (ADR 0116) a
  `speak` faux et `voice_reason: "pro"` ; son texte est du **Markdown** et forme **une seule bulle**.
- `strand` (absent hors d'un fil de travail, ADR 0164) : le fil où elle répond ; le client l'y range.
- `notes` (absente s'il n'y en a pas, ADR 0119, 0196) : ce qu'elle a fait en l'écrivant, chacune `{"kind", "text",
  "at"}` (`at` en ms) et `ref` quand il y a quelque chose à ouvrir :

| `kind` | Elle a… | `text` | `ref` |
|---|---|---|---|
| `location` | regardé où tu étais | le lieu, ou des coordonnées ; `at` : la mesure | — |
| `look` | cherché des lieux, un trajet | ce qu'elle a cherché | son `seq` : `GET /api/moi/carte/regards/<ref>` (`docs/protocole-moi.md`, § 10) |
| `map` | montré une carte | son titre | son `seq`, la même route |
| `trip` | créé ou changé un voyage | son titre ; `at` : son dernier changement | `GET /api/moi/voyages/<ref>` |
| `vault` | passé une entrée du coffre (ADR 0329) | son nom ; `at` : quand | `e<n>` (l'entrée, à qui l'a) ou `c<n>` (une carte, tant qu'elle vaut) : `GET /api/moi/coffre/cartes/<ref>` |
| `vault_code` | passé le code 2FA du moment | le nom de l'entrée | la même route ; le code se calcule à l'ouverture |

Oublié (un regard, un voyage, une personne) : `text` vide et pas de `ref` ; une carte du coffre échue : pas de `ref`. Une entrée passée sur l'accord de son propriétaire n'a de note qu'une fois acceptée. Le client compose la bulle (« 📍 Mika a
regardé où tu es · … ») juste avant la réponse, une carte miniature pour `look`, `map` et `trip` ; une sorte inconnue
s'ignore, une liste illisible ne fait jamais perdre le message.

## `history`

```json
{"type": "history", "mode": "catchup", "last_id": 812, "truncated": false, "life": "a41f…", "reset": false,
 "messages": [{"id": 811, "role": "user", "text": "regarde ça", "ts": 1790601612771, "source": "mobile",
               "emotion": "", "emotion_intensity": 0.0, "attachments": [{"name": "photo.jpg", "kind": "image"}]}]}
```

- `mode` : `initial` (à l'ouverture, ou avec `reset`) ; `catchup` (la réponse à `sync` ; ou, juste avant la `speech`
  qui y répond, les messages d'une rafale et la question d'un tour posé d'un autre appareil) ; `strand` (la réponse à
  `strand_history`, avec `strand`, vide pour le fil avec elle, et `more` : il en reste ; son `last_id` n'est pas un
  curseur).
- `initial` et `catchup` portent tout le compte, fils de travail compris : un seul curseur rattrape tout.
- `truncated` : le rattrapage ne porte que les derniers messages ; dis-le.
- `life` : l'empreinte de sa vie. Si elle change, ou si `reset` est vrai, vide ce que tu montres (sauf tes messages en
  partance) avant de fusionner, et repars du `last_id` de ce fil. Le curseur est le plus grand `id` **affiché**.
- Une ligne : `id`, `role` (`user`, `assistant`), `text`, `ts`, `source`, `emotion`, `emotion_intensity`,
  `attachments` (§ 6). Le `text` de Mika est sans jetons de voix ; ses lignes portent `notes` comme la `speech`.
- En plus : `verdict` (`ok`, `ko`) et `verdict_note`, une ligne d'elle jugée, **pour une opératrice seulement**
  (ADR 0113) ; `mode: "pro"` (ADR 0116) et, sur une ligne d'elle, `tools` (`[{"name", "ok"}]`, ses outils dans
  l'ordre, leurs noms seulement) ; `strand`, une ligne d'un fil de travail.

**L'adoption** : une ligne `user` que tu montres déjà, sans `id` (tapée sur cet appareil), s'adopte au lieu de
s'ajouter : la plus ancienne de tes bulles sans identifiant au même texte reçoit l'`id`. Sans adoption, les messages
d'une rafale s'affichent deux fois.
