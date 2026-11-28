# § 11. Projets : son plan, le piloter, ses accords

Répondre à son plan, lui donner une consigne, le lancer, le mettre en pause, et décider de ce qui attend un accord
(ADR 0145, 0290, 0293). Ce que tu as d'un projet, les refus : `docs/protocole-moi/projets.md` ; son plan sur la fiche
(`plan`) : `docs/protocole-moi/projets/lire.md` ; ce que le moteur en fait : `docs/moteur/facultes/projects/framing.md`.

| Route | Ce qu'elle fait |
|---|---|
| `POST /api/moi/projets/<id>/plan` | valider son plan, ou le lui faire reprendre |
| `POST /api/moi/projets/<id>/piloter` | une consigne, « vas-y maintenant », la pause, la reprise |
| `GET /api/moi/projets/accords[?project=]` | ce qui attend ton accord |
| `POST /api/moi/projets/<id>/accord` | l'accepter ou le refuser, sur ce que tu as lu |

## Les règles à ne pas casser

- **Un accord porte le condensé lu** : `seen` renvoie le `digest` de `…/accords`. Ce qui partirait a changé depuis,
  ou ne peut pas partir tel quel : 409, rien ne part.
- **Sur accord du propriétaire**, piloter répond 403 : la demande se fait dans le chat, où elle la propose à qui
  s'occupe d'elle.
- L'action de projet du chat (`POST /api/projects/pending/<id>/approve`, `docs/protocole-chat.md`, § 4) reste celle
  des opératrices ; celle d'ici porte le condensé lu et suit la personne.

## Les gestes

| Route | Corps | Qui | Ce que ça fait |
|---|---|---|---|
| `POST …/plan` | `verdict` (`approve`, `revise`), `words?` | qui a demandé le projet, ou qui s'occupe d'elle | valider son plan (ce qu'il demandait à lire se pose si c'est son propriétaire), ou le lui faire reprendre avec `words` (exigés) ; plus de plan qui attend : 409 |
| `POST …/piloter` | `what` (`instruct`, `now`, `pause`, `resume`), `text?`, `objective?` | qui le pilote en modification | une consigne (`text`), « vas-y maintenant » (sur `objective`, s'il est nommé ; inconnu : 404), la pause, la reprise |
| `POST …/accord` | `proposal`, `decision` (`accept`, `refuse`), `seen`, `note?` | qui s'occupe d'elle | → `{"ok", "message", "deduped", "status"}` (`approved`, `rejected`). Accepter exige `seen` (400 sans) ; déjà décidé, ou pas de ce projet : 404 ; un accord qui n'est pas le tien : 403. Audité `moi.projet_accord` |

## `GET /api/moi/projets/accords`

- Ce qui attend **ton** accord (rien pour qui ne peut pas le donner), borné ; `project` : celui d'un seul projet.
- → `{"items": [{"id", "project", "project_title", "capability", "label", "summary", "text", "digest", "blocked",
  "at", "concerns", "where", "where_url", "asked_by_kind", "asked_by", "why"}]}`.
- `text` : exactement ce qui partirait ; `digest` : son condensé, à renvoyer pour l'accepter tel qu'il a été lu ;
  `blocked` : pourquoi il ne peut pas partir tel quel.
- `concerns` (ADR 0293) : `objective` (0 : aucun), `ticket` (le ticket en une ligne, `null` sinon), `issue` et `pull`
  (leurs numéros chez l'hôte ; 0 : aucun).
- `where` : où cela part, en mots (chez l'hôte en issue ou en pull request, vers son dépôt distant, sur le réseau
  depuis son atelier, dans ce projet) ; `where_url` : sa page chez l'hôte, composée ici (vide sinon).
- `asked_by_kind` et `asked_by` : qui l'a demandé (elle, ou la personne dont elle porte la demande), selon la règle
  des noms. `why` : les mots de cette personne, pour un pilotage demandé ; vide ailleurs (la raison d'une commande
  réseau est dans `summary`).
