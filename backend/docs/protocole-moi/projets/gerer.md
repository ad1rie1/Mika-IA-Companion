# § 11. Projets : le confier, ses réglages, l'archiver, le supprimer, ses décisions

Lui confier un projet, régler son cadre, l'archiver, le restaurer ou le supprimer, et ses décisions techniques (ADR
0290, 0292, 0341).
Ce que tu as d'un projet, les refus : `docs/protocole-moi/projets.md` ; ce que le moteur en fait :
`docs/moteur/facultes/projects/access.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/projets/nouveau` | de quoi remplir « Nouveau projet » |
| `POST /api/moi/projets/nouveau/creer` | lui confier un projet |
| `GET /api/moi/projets/archives` | les projets archivés que tu peux restaurer |
| `GET /api/moi/projets/<id>/reglages` | ses réglages, en sections |
| `POST /api/moi/projets/<id>/reglages/enregistrer` | enregistrer une section |
| `POST /api/moi/projets/<id>/archiver` | l'archiver |
| `POST /api/moi/projets/<id>/restaurer` | restaurer un projet archivé |
| `POST /api/moi/projets/<id>/supprimer` | supprimer un projet archivé, pour de bon |
| `GET /api/moi/projets/<id>/decisions[?status=]` | ses décisions techniques |
| `GET /api/moi/projets/<id>/decision?number=` | une décision |
| `POST /api/moi/projets/<id>/decision/ajouter` | en consigner une |
| `POST /api/moi/projets/<id>/decision/modifier` | changer ses textes |
| `POST /api/moi/projets/<id>/decision/statut` | la retirer, ou la remettre en vigueur |

## Les règles à ne pas casser

- **Son cadre** (ses réglages, ses outils, son dépôt, l'archiver, le restaurer) : qui le pilote en modification **et**
  en est le propriétaire, ou qui s'occupe d'elle (`rights.frame`). Qui ne fait que le piloter : 403 (« Seul le
  propriétaire du projet… change son cadre »).
- **Ce qui ouvre autre chose que le projet est à qui s'occupe d'elle**, même pour son propriétaire (ADR 0292) : ses
  outils autres que sa mémoire et le web (`tool_email`, `tool_camera`, `tool_rss`, `tool_forge`, `tool_forge_apps`,
  chaque `service_…`), `approval` (l'accord de ce qui sort), `issues` (la publication en issues), et tout son dépôt
  distant (`remote`, `branch`, `auto_push`, `flow`).
- Changer un tel champ sans s'occuper d'elle : 403 (« Ce réglage ouvre autre chose que ce projet… »), avec `fields` ;
  rien d'autre de l'envoi n'est enregistré. Chaque champ le dit d'avance (`can`, `why`).
- **Ses décisions** : les lire demande son détail ; les changer, de le piloter en modification (`rights.edit`).
- **Un champ** n'a pas de libellé écrit par le client : ce sont les champs des actions de la console, décrits par
  elles.

## Un champ (`fields`)

- `name`, `label`, `help`, `kind` (`text`, `textarea`, `select`, `bool`, `int`…), `required`, `choices`
  (`[{"code", "label"}]`), `value` (sa valeur actuelle), `min`, `max`, `only` (les valeurs d'un autre champ qui le
  rendent utile : `[{"field", "values"}]`), `can` (la garde de l'enregistrement, dite d'avance) et `why` (sinon
  pourquoi, en mots).

## Le projet

| Route | Corps | Qui | Ce que ça rend ou fait |
|---|---|---|---|
| `GET …/nouveau` | — | toute personne | `{"can", "why", "fields"}` |
| `POST …/nouveau/creer` | `title`, `request?` (ce que tu veux), `mode?`, `schedule?`, `schedule_rule?` | qui s'occupe d'elle | → `{"ok", "message", "deduped", "project"}` : il naît **à cadrer**, pour elle, avec tes mots ; elle pose ses questions, puis propose un plan |
| `GET …/archives` | — | toute personne | `{"items": [{"id", "title", "archived_at", "owner_name", "delete"}]}` : les tiens ; tous, pour qui s'occupe d'elle — sous ce que tu en aurais une fois restaurés (tes lignes d'accès, ton niveau). `owner_name` : vide pour le tien, et pour qui n'a pas le droit de connaître ce nom. `delete` : `{"can", "why"}`, le supprimer, dit d'avance |
| `GET …/<id>/reglages` | — | qui lit son détail | `{"project", "can", "why", "renamable", "archive": {"can", "why"}, "sections"}` (ci-dessous) |
| `POST …/<id>/reglages/enregistrer` | `section`, `values` (les champs qui changent, par leur nom) | son cadre ; un champ réservé : qui s'occupe d'elle | le reste garde sa valeur. Une section inconnue, un champ d'une autre section, ou d'une forme fausse : 400 (`fields`) ; un champ réservé : 403 (`fields`) ; rien de changé : 409 |
| `POST …/<id>/archiver` | — | son cadre | il ne travaille plus, rien n'est effacé ; il n'existe plus dans cette API, sauf dans `…/archives` |
| `POST …/<id>/restaurer` | — | son cadre, tel que tu l'aurais une fois le projet restauré | un projet archivé revient, en pause ; celui que tu ne pourrais pas régler : 404 |
| `POST …/<id>/supprimer` | — | comme restaurer | un projet archivé s'efface pour de bon : son atelier, sa documentation, son registre et ses textes (ADR 0341) ; 409 tant qu'il travaille ou qu'une app de la Forge y vit (`why`) ; 404 comme restaurer |

- **`sections`** : `name` (`general`, `rythme`, `accords`, `depot`, `outils`), `title`, `summary` (la section en une
  ligne), `can` et `why` (au moins un de ses champs se change), `fields`. `renamable` : un projet qu'elle a ouvert
  d'elle-même ne se renomme pas.
- L'adresse du dépôt distant n'est servie qu'à qui le projet est ; **les services branchés sur l'instance
  (`service_…`) ne sont servis qu'à qui peut les cocher** — les autres ne voient que ceux que le projet a.
- Une section que deux actions se partagent (« Accords et relecture ») s'enregistre en entier sous une seule clé
  d'envoi. Un projet qui n'est pour personne le reste.

## Ses décisions techniques

| Route | Corps | Ce que ça rend ou fait |
|---|---|---|
| `GET …/decisions` | `status` : `active` (en vigueur, par défaut), `withdrawn`, `superseded`, `all` | `{"total", "in_force", "can", "why", "items"}`, les plus récentes d'abord : `number`, `title`, `choice`, `status`, `status_label`, `author_kind` (`self`, `person`), `author`, `at`, `replaces`, `replaced_by`, `objective`, `can` (`modify`, `replace`, `withdraw`, `restore`, `why`) |
| `GET …/decision?number=` | — | la même ligne, plus `context`, `options` (les options écartées) et `reason` ; inconnue : 404 |
| `POST …/decision/ajouter` | `title`, `choice`, `reason?`, `context?`, `options?`, `replaces?` (la décision en vigueur qu'elle remplace) | → `{"ok", "message", "deduped", "number"}` ; l'ancienne reste lisible, remplacée |
| `POST …/decision/modifier` | `number`, et ce qui change parmi ces textes (vide : un texte facultatif est retiré) | une décision remplacée ne se modifie pas (409) |
| `POST …/decision/statut` | `number`, `status` (`withdrawn` : la retirer, `active` : la remettre en vigueur) | — |

L'écran les range sous Documentation ; elles ont leurs routes à elles, pas celles de
`docs/protocole-moi/projets/documentation.md`.
