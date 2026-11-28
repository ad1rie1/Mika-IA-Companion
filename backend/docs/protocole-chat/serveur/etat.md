# § 4. Ce que le serveur envoie : son état et le direct

Sous-fiche de `docs/protocole-chat/serveur.md` : son visage entre deux tours, le panneau de sa vie intérieure, ce qui
a changé dans l'API par personne, `pong`. Le code fait foi dans `adapters/web/protocol.py` (`emotion_update`,
`inner_state`, `changed`) et `adapters/web/hub.py` (`push_face`, `refresh_panels`, `push_changed`).

## Les règles à ne pas casser

- **Visage et panneau ne vont qu'aux écrans qu'on regarde** (`here`), chacun avec son panneau ; une connexion
  absente n'en reçoit pas, ils repartent quand l'écran revient.
- **Le visage ne contredit pas ce qu'elle vient de dire** : un moment après une réplique, `emotion_update` ne pousse
  pas une autre émotion que celle de la `speech`.
- **`changed` ne dit jamais le contenu**, ni rien que la personne ne pourrait pas voir ; rien n'est rattrapé.

## `emotion_update`

Son visage, à l'ouverture, au retour au premier plan et quand il change : `person_id`, `emotion`,
`emotion_intensity`, `emotion_blend` (`[{"emotion", "weight"}]`) et `emotion_state`, comme dans `speech` :

```json
{"person": {"emotion": "grateful", "intensity": 0.3}, "global": {"emotion": "happy", "intensity": 0.5},
 "message": {"emotion": "happy", "intensity": 0.6, "blend": [{"emotion": "happy", "weight": 0.8}]}}
```

`person` : sa posture envers la personne ; `global` : son humeur ; `message` : le visage du message.

## `inner_state_update`

Le panneau de sa vie intérieure, `{"inner_state": {…}}`, à l'ouverture, après chaque parole et quand son état change
(elle s'endort, une action attend un accord) :

| Clé | Ce que c'est |
|---|---|
| `sleep_phase` (toujours là), `energy`, `circadian` | son sommeil, son énergie, son rythme |
| `night` | sa dernière nuit, du réveil au milieu de sa journée (absente sinon) : `{"slept_h": 7.5, "broken": 1, "short": false}`, heures dormies, réveils forcés, nuit courte |
| `drives`, `estime`, `ruminations` | ses besoins, son estime, ce qui lui trotte dans la tête |
| `today_journal` (avec son `title`), `last_dream`, `self_narrative` | sa journée, son dernier rêve, son récit |
| `identity` | qui elle a en face : `known_as`, `certainty`, `level`, `trust`, `pending_claims` |
| `person_profile`, `pending_commitments` | ce qu'elle sait de la personne, ce qu'elle lui a promis, si sa fiche lui est ouverte |
| `projects`, `pending_project_actions` | pour une propriétaire : ses projets, et les actions qui attendent son accord (`id`, `project_title`, `proposal`, `owner_label`, `kind_label`…) |
| `person_scope` | `false` : la trame ne parle de personne, garde les sections personnelles |

**Décider d'une action de projet** : `POST /api/projects/pending/<id>/approve` (ou `/reject`), corps `{"note": "…"}`
facultatif, avec la session et l'en-tête CSRF (jamais un jeton de client natif), opératrice seulement →
`{"ok": true, "status"}`. 401 sans compte ; 403 sans CSRF ou pas opératrice ; 400 une autre décision ; 404 une action
inconnue ou déjà décidée ; 409 (`status` : `changed`, `blocked`) quand ce qui partirait a changé : à décider depuis la
console.

## `changed` (ADR 0308)

Ce qui a changé dans ce que montrent les routes de l'API par personne, à chaque connexion authentifiée de la
personne, `here` faux compris :

```json
{"type": "changed", "changes": [{"topic": "mail", "boxes": ["pro"]}, {"topic": "me"}]}
```

L'écran relit la route qu'il montre ; ce qui change en rafale part regroupé. Les sujets, leurs clés et ce qu'on
relit : `docs/protocole-moi.md`, § 2 bis. À chaque ouverture, le client relit ce qu'il montre.

## `pong`

`{"type": "pong", "t": …}` : le `t` du `ping`, tel quel.
