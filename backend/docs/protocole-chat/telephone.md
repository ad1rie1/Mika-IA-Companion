# § 5 bis. Les messages du téléphone

Si tu le permets (« Lui montrer mes messages », coupé par défaut), l'application lit les notifications de WhatsApp,
Messenger et Messages et les pousse au serveur, puis lui rend le sort des réponses que Mika a proposées
(`phone_draft`, § 5). ADR 0120. Le code fait foi dans `adapters/web/doors.py` et `app/domains/phone/desk.py`
(`PhoneDesk`) ; ce que le moteur en fait : `docs/moteur/plugins/phone.md` ; ce que le web en montre :
`docs/protocole-moi/telephone.md`.

| Route | Ce qu'elle fait |
|---|---|
| `POST /api/phone/inbox` | les messages lus dans les notifications |
| `POST /api/phone/settled` | le sort des réponses proposées |

Sous le jeton de l'application (`mw_…`, client `mobile`, sans `Origin`), pour une propriétaire seulement. Réponse
`{"ok": true, …}`, sinon `{"error"}` : 400 (corps illisible), 401 (pas de jeton valable), 403 (une `Origin`, un jeton
qui n'est pas `mobile`, un compte qui n'est pas propriétaire, ou le réglage coupé), 404 (pas branché sur ce serveur),
413 (plus de 2 Mio), 429 avec `Retry-After` (trop de requêtes, ou pas encore prête).

## `POST /api/phone/inbox`

```json
{"messages": [{"id": "<hex, 8 à 64>", "app": "whatsapp", "thread": "<hex>", "title": "", "group": false,
               "sender": "<hex>", "name": "Léa", "text": "Tu viens samedi ?", "time": 1791000000000,
               "own": false}]}
```

- 200 messages au plus. `app` : `whatsapp`, `whatsapp_business`, `messenger` (ADR 0299), `messages` ou
  `samsung_messages`.
- `id`, `thread` et `sender` : des empreintes calculées par le téléphone, en hexadécimal ; `sender` est vide quand
  c'est toi qui as écrit (`own`). `title` : le nom du groupe ; `time` en ms.
- Un message illisible (une clé qui n'est pas en hexadécimal, une appli inconnue, un texte vide, une date
  invraisemblable) est écarté seul. Un même `id` renvoyé est « connu », jamais réécrit.
- → `{"ok": true, "accepted", "known", "dropped"}`.

## `POST /api/phone/settled`

`{"items": [{"id": 1234, "result": "sent", "reason": ""}]}`

- `result` : `sent` (sa réponse est partie), `other` (tu as écrit autre chose), `copied` (l'action « Répondre »
  n'existait plus : le texte a été copié), `ignored` ou `failed` ; `reason` : un code (`no_action`, `send_error`).
- Seul le premier sort compte. → `{"ok": true, "settled", "unknown"}`.
