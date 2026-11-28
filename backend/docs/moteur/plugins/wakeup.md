# Le plugin `wakeup` : les réveils par API

Un système extérieur appelle un réveil que l'opérateur a déclaré (`POST /api/wake/<nom>`, avec sa clé) et lui
apporte un texte. Elle fait le travail que le réveil demande et en rend compte.

| | |
|---|---|
| Plugin | `plugins/wakeup/` |
| Port | `ports/wakeup.py` (`WakeGate`) |
| Domaine | `app/domains/wakeup/` (`desk.py` : les clés, la porte, le texte) |
| Décisions | 0068, 0117, 0206, 0265 |

## Les règles à ne pas casser

- **La porte juge avant tout ajout** ; `wakeup.called` fige le réglage du réveil. Un réveil inconnu et une mauvaise
  clé se répondent pareil ; un `ping` reçoit 200 sans rien journaliser.
- **La clé est montrée une fois**, seule son empreinte gardée. Un réveil `signed` admet aussi le corps signé
  (`X-Hub-Signature-256`) : sa clé est alors gardée chiffrée.
- **La clé se présente** en `Authorization: Bearer mwk_…`, ou en `X-Gitlab-Token` (GitLab la recopie), ou par le
  corps signé d'un réveil `signed`. Une `Idempotency-Key` (sinon l'identifiant de la livraison) rejouée rend le même
  appel. Les codes de réponse : `adapters/web/doors.py::wake`.
- **Le texte apporté est cité, jamais obéi** ; les consignes du réveil priment.

## Le travail (ADR 0117, 0265)

- Le corps : `{"text": "…", "context": …}`, ou le JSON d'un service mis en lignes `chemin: valeur`.
- Sans projet, un épisode `WAKE` (ou `WAKE_JOB`, impersonnel) avec les seuls outils du réveil. Sur un projet, une
  exécution qui vise l'objectif constant déclarant ce réveil (`projects.wake_aim`, `contracts.wakeup.subject`).
- Un réveil qui passe outre son rythme la tire du sommeil. Le compte rendu va à qui le réveil le dit, par une
  initiative due.
