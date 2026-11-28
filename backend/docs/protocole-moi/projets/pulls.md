# § 11. Projets : ses pull requests

Ses pull requests, ce que l'hôte en dit, les fusionner, et y écrire chez l'hôte (ADR 0288, 0290, 0292). Un commit,
ce qui est lié, un diff, les textes de l'hôte : `docs/protocole-moi/projets/code.md` ; ce que le moteur en fait :
`docs/moteur/facultes/projects/pulls.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/projets/<id>/code/pulls[?page=&size=]` | ses pull requests, les prêtes d'abord |
| `GET /api/moi/projets/<id>/code/pull?number=[&path=&lines=]` | une pull request, ses commits, son diff |
| `GET /api/moi/projets/<id>/code/pull/hote?number=` | ce que l'hôte en dit maintenant |
| `POST /api/moi/projets/<id>/code/pull/fusionner` | la fusionner |
| `POST /api/moi/projets/<id>/code/pull/modifier` | son titre, son texte, chez l'hôte |
| `POST /api/moi/projets/<id>/code/pull/commenter` | un commentaire, chez l'hôte |

## Les règles à ne pas casser

- **Fusionner et écrire chez l'hôte sont le geste d'une personne** : le propriétaire du projet, ou qui s'occupe
  d'elle (`rights.merge`, `rights.pull_write` ; 403 sinon). Mika ne fusionne jamais, n'écrit jamais ainsi, et aucun
  de ses outils ne le peut.
- **Fusionner nomme le commit lu** (`head`, que rend `…/code/pull`) : si la branche a bougé depuis, dans l'atelier ou
  chez l'hôte, rien ne part (409). Le client demande une confirmation avant d'envoyer.
- **La lecture de l'hôte est bornée par compte** (429) ; sans dépôt distant lisible, `…/pull/hote` répond 409.

## `GET …/code/pulls`

- → `{"total", "page", "size", "items"}` : les prêtes d'abord, puis les ouvertes, les proposées, les fusionnées et
  les fermées.
- Une ligne : `number`, `title`, `state` (`proposed` : elle attend un accord avant de partir ; `open` ; `ready` :
  prête à fusionner ; `merged` ; `closed`), `state_label`, `url`, `branch`, `base`, `at`, `checks`, `review`,
  `conflicts`, `changes_asked`, `awaits_accord`, `unsent`, `objective`, `ticket`, `merge`.
- `review` : `ok`, `asked`, `label`, `at`, `commit`, `refused`, `handed_over` ; ou `null`.

## Peux-tu la fusionner : `merge`

- `can` (la garde de la route, dite d'avance), `why` (en mots : ce n'est pas à toi, ou ce qui retient la pull
  request — pas ouverte, en conflit, des changements demandés, des vérifications en cours ou en échec, un commit pas
  encore envoyé, une fusion déjà demandée, un commit tout juste parti dont l'hôte n'a pas encore dit les
  vérifications).
- `asked` (une fusion est en route : demandée, ou faite et pas encore relue chez l'hôte), `asked_at`, `asked_by`,
  `refused` (pourquoi la dernière demande n'a pas abouti, en mots) et `refused_at`.

## `GET …/code/pull`

- `number`, ou `objective` pour celle qui n'a pas encore de numéro ; inconnue : 404.
- → `pull` : la ligne de la liste, plus `head` (**le commit au bout de sa branche : celui à nommer pour la
  fusionner**), `fork` (d'où elle s'écarte de la base), `done_when`, `result`, `milestones` (les jalons de son
  objectif et leurs preuves, comme sur la fiche), `review` (plus `by`, `text` : ses constats, `last_refusal`),
  `checks` (plus `said` : la fin du journal d'un échec), `said` (le dernier mot de l'hôte).
- Et `commits` (ceux de sa branche), et son diff (`docs/protocole-moi/projets/code.md`, « Un diff »).

## `GET …/code/pull/hote`

- → `number`, `title`, `body`, `head`, `mergeable`, `state`, `at`, `read_at`, `talk`, `checks` (comme
  `…/code/ci/commit`), `error`. L'hôte en panne, ou une autre pull request sur sa branche : `error`, et le reste vide.
- `talk` : ses commentaires et le texte de ses relectures, du plus ancien au plus récent, bornés — `id`, `at`,
  `account`, `text`, `outside`, `from_here` (publié d'ici, sous le compte du jeton).

## Les gestes

| Route | Corps | Ce que ça fait |
|---|---|---|
| `POST …/code/pull/fusionner` | `number`, `head` | → `{"ok", "message", "deduped", "asked": true, "number"}` : la fusion est demandée chez l'hôte ; le moteur relit ensuite la pull request et l'apprend comme toute fusion (l'objectif clos, son ticket traité). `head` absent ou pas un commit entier : 400 |
| `POST …/code/pull/modifier` | `number`, `title?`, `body?` | un champ vide ne change pas ; les deux vides : 400 |
| `POST …/code/pull/commenter` | `number`, `text` | un commentaire, parti du compte du jeton : son texte dit qui l'écrit, par son nom |

- **Fusionner, 409, en mots**, et rien ne part : la branche a bougé, l'hôte la dit impossible à fusionner, elle n'est
  pas prête ; au moment de fusionner (ADR 0292), les vérifications du commit de tête, relues chez l'hôte, sont en
  cours, en échec ou illisibles, ou la base où elle entre n'est pas la branche du projet ; de deux demandes parties
  ensemble, la seconde.
- Entre la demande et la relecture, `merge.asked` est vrai ; un refus de l'hôte se lit dans `merge.refused`. Une
  réponse de l'hôte perdue après l'envoi s'y lit comme « on ne sait pas si la fusion a eu lieu » — jamais « n'a pas
  eu lieu » —, et l'hôte se relit aussitôt. L'action est celle de la console (`projects.fusionner`), auditée
  `moi.projects.fusionner`.
- **Modifier, commenter** rendent `{"ok", "message", "deduped", "asked": true, "number"}` : la demande est posée au
  journal, puis elle part chez l'hôte. Le résultat se lit dans le fil d'activité (« parti chez l'hôte », ou pourquoi
  non) et, pour ce qui est parti, dans `…/code/pull/hote`. Une pull request qui n'est pas ouverte chez l'hôte : 409 ;
  inconnue : 404.
