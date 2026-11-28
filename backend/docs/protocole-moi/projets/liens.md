# § 11. Projets : ses dépendances

Ce qu'un projet lit, qui le lit, et les demandes entre projets (ADR 0271, 0289, 0293) : la vue « Dépendances » de la
fiche (`links`), et le geste qui change ce qu'il lit. Ce que tu as d'un projet, les refus :
`docs/protocole-moi/projets.md` ; ce que le moteur en fait : `docs/moteur/facultes/projects/links.md`.

| Route | Ce qu'elle fait |
|---|---|
| `POST /api/moi/projets/<id>/liens` | ce qui change dans ce qu'il lit, lien par lien, et le mot d'un lien |

## Les règles à ne pas casser

- **Un projet lié ne dit son numéro et son titre que si tu le vois toi-même** : sinon `project: null`, `title: ""`,
  `visible: false`. Ce que le lien donne se dit, quel projet, non.
- **Un lien vers un projet que tu ne vois pas reste tel quel** : il ne se retire pas d'ici, et le nommer se refuse
  comme un projet inconnu (400, la même réponse).
- **Poser ce qu'il lit** est à son propriétaire (`links.can` ; 403 sinon).

## Sur la fiche : `links`

- `reads` (ce qu'il lit) : `project`, `title`, `visible`, `suspended`, `direct`, `gives` (ce que le lien donne
  maintenant : `see`, `detail`, `files`, `docs` — sa documentation, ADR 0289 —, `ask`, `ask_label`).
- `plan_asks` (ce que son plan demande à lire), `readers` (qui le lit, et ce qu'il en reçoit : `gives`), `asks` (ses
  demandes à d'autres projets) et `received` (celles qu'il a reçues).
- `can` (tu peux poser ses liens), `labels` (les mots de cette vue : `title`, `reads` — « Il dépend de » —,
  `readers` — « Dépendent de lui » —, `asks` — « Ses demandes »).
- `candidates` : ceux que tu peux lui faire lire (ceux qu'il peut se mettre à lire et que tu vois) — `project`,
  `title`, `visible`, `gives` (`see: false` : il ne donnerait rien pour l'instant) ; vide si tu ne poses pas ses liens.
- **Par lien**, sur `reads[]` : `since` (depuis quand), `why` (le mot de son propriétaire ; vide s'il n'en a pas, ou
  si tu ne vois pas le projet lu), `commit` (le commit que montre la vue de son atelier : `sha`, `short`, `title`, `at`
  — pour qui lit le détail du projet lu, quand le lien donne ses fichiers ; `null` sinon), `asks`, `ask_here`.
- `ask_here`, **« Lui demander quelque chose »** : peux-tu ouvrir un ticket chez ce projet, avec les droits que tu as
  sur lui (`can`, `why`, `born` — `open`, `proposed` —, `project`, et `route` : `ticket`, soit
  `POST /api/moi/projets/<project>/ticket`) ; un projet que tu ne vois pas : `can: false`, sans un mot.
- Sur `readers[]` : `since`, `why` (pour qui lit aussi le détail du projet lecteur : le mot est un texte de ce
  projet-là) et `asks` (ce qu'il lui a demandé).

## Une demande

- Dans `links.asks`, `links.received`, et `asks` de chaque lien, les plus récentes d'abord, bornées : `project` et
  `visible` (l'autre projet, nommé seulement si tu le vois), `direction` (`sent`, `received`), `from` (`project` : une
  demande du projet, ADR 0271 ; `you` : un ticket que tu as ouvert toi-même chez le projet lié).
- `number` (0 si tu ne vois pas le projet où vit le ticket), `title` (le titre du ticket, seulement si tu le lis
  là-bas ; sinon `""` et `veiled: true`), `status` et `status_label` (son étape fine), `step` et `step_label` (son
  étape du parcours), `at`, `closed_at`.
- Les demandes reçues sont celles que l'état du projet garde (ses tickets ouverts, les derniers touchés).

## `POST …/liens`

- `add?`, `remove?`, `direct_on?`, `direct_off?` (des listes de numéros de projets, bornées), `why?` et `why_for?`.
- **Ce qui change**, lien par lien : se mettre à lire (`add`), ne plus lire (`remove`), et pour un projet qu'il lit
  déjà, que ses demandes y entrent directement (`direct_on`) ou plus (`direct_off`).
- 400 : un projet que tu ne vois pas, inconnu, ou qu'il ne peut pas lire (la même réponse) ; rien à changer dans
  l'envoi ; le même projet ajouté et retiré ; `direct_on` sur un projet qu'il ne lit pas encore ; l'ancienne forme
  (`reads`, `direct` : toute la liste).
- 409 : rien de changé, ou la borne des projets lus.
- **Le mot d'un lien** (ADR 0293) : `why` dit pourquoi ce projet lit le projet `why_for` — un projet qu'il lit ou se
  met à lire, et que tu vois (400 sinon) ; sans `why_for`, le seul projet de `add`. Il se dit en posant le lien, ou
  seul, plus tard ; un lien retiré le perd.
