# § 11. Projets : ses objectifs et ses jalons

Ses missions (ses objectifs constants), ses objectifs ponctuels et leurs jalons, tels que la fiche les montre, et ce
qu'on en fait (ADR 0290, 0293). Ce que tu as d'un projet, les refus : `docs/protocole-moi/projets.md` ; ce que le
moteur en fait : `docs/moteur/facultes/projects/milestones.md`.

| Route | Ce qu'elle fait |
|---|---|
| `POST /api/moi/projets/<id>/objectif` | ajouter un objectif, ou une mission |
| `POST /api/moi/projets/<id>/objectif/modifier` | ce qui change d'un objectif |
| `POST /api/moi/projets/<id>/objectif/statut` | le rouvrir, le dire terminé, le retirer |
| `POST /api/moi/projets/<id>/jalon/ajouter` | un jalon de plus sur un objectif ponctuel |
| `POST /api/moi/projets/<id>/jalon/modifier` | changer un jalon ouvert |
| `POST /api/moi/projets/<id>/jalon/retirer` | retirer un jalon ouvert |
| `POST /api/moi/projets/<id>/jalon` | valider ou refuser un point d'arrêt dit prêt |

## Les règles à ne pas casser

- **Les ajouter, les modifier, les retirer** : qui le pilote en modification (`rights.edit`). **Trancher un point
  d'arrêt** : le propriétaire du projet, ou qui s'occupe d'elle.
- **Un jalon atteint ou retiré ne bouge plus** (409).
- **Un point d'arrêt, un jalon posé par une personne, fixé par un plan validé ou refusé par le propriétaire ne se
  modifie ni ne se retire que par qui tranche** (403 sinon, dit dans `can.why`).
- Chaque objectif et chaque mission dit ce que tu peux en faire, la garde de sa route dite d'avance : `can` —
  `modify`, `reopen`, `done`, `drop`, `milestone` (lui ajouter un jalon), `why` ; chaque jalon, `can` — `modify`,
  `drop`, `why`.

## Sur la fiche : `missions`, `objectives`, `forms`

- **`missions`** : `id`, `text`, `status`, `status_label`, `cadence_hours` (0 : la cadence par défaut),
  `cadence_label`, `on` (ce qui la déclenche : `[{"key", "label"}]`), `only_on_event`, `last_run`, `passes`,
  `each_pass` (ce que chaque passage doit faire), `need`, `can`.
- **`objectives`** (ses ponctuels, les ouverts d'abord, bornés) : `id`, `text`, `status` (`open`, `blocked`, `done`),
  `status_label`, `done_when`, `ticket` (celui dont il est né), `need`, `note`, `result`, `runs`, `last_run`,
  `closed_at`, `branch`, `tickets` (ceux qui lui sont liés, chacun en une ligne), `can`, et ce qui suit.
- `milestones` : `id`, `text`, `check` (`prose`, `command`, `owner` : un point d'arrêt, `item`), `check_label`,
  `status` (`open`, `reached`, `dropped`), `status_label`, `ready` (un point d'arrêt qui attend), `ready_at`,
  `reached_at`, `refused_at`, `how`, `proof` (venu d'ailleurs), `reason`, `commit`, `can`.
- Et `started` (elle s'y est mise : une exécution est partie depuis que le jalon d'avant est atteint), `item_list`,
  `item` (sa clé), `item_status`, `item_status_label` (ce qui le lie à un élément du registre ; vides sinon), et
  `command` (sa commande telle qu'on la taperait — **seulement avec le droit sur ses fichiers**, vide sinon).
- `pull` (`null` sans pull request) : `number`, `title`, `url`, `state` (`open`, `merged`, `closed`), `state_label`,
  `words` (où elle en est, en une ligne), `changes_asked`, `conflicts`, `at`, `awaits_accord` (la proposition qui
  attend, 0 sinon), `said` (le dernier mot de l'hôte, venu d'ailleurs).
- `checks` (`null` sans CI lue) : `state` (`pending`, `passed`, `failed`), `state_label`, `sha`, `at`, `said` (la fin
  du journal, venue d'ailleurs).
- `review` (`null` : pas encore relu) : `ok`, `label`, `at`, `text`, `refused` (combien de fois de suite),
  `handed_over` (la main est au propriétaire), `last_refusal`.
- **`forms`** : de quoi remplir les formulaires d'un objectif et d'un jalon — `can`, `why` ; `triggers` (ce qui peut
  déclencher une mission, à renvoyer tel quel dans `on` : `key`, `label`, `sort` — `project`, `app`, `item`, `wake` —,
  `sort_label`, `project` et `title` pour un projet dont il dépend) ; `triggers_max` ; `checks` (les façons de
  vérifier un jalon : `code`, `label`, `help`, et `fields` — `name`, `label`, `help`, `required`).
- `triggers` ne nomme que les projets qu'il lit **et que tu vois**, ses apps, ses listes, ceux que ses missions ont
  déjà ; les réveils de l'instance ne sont servis qu'à qui s'occupe d'elle.

## Les gestes

| Route | Corps | Ce que ça fait |
|---|---|---|
| `POST …/objectif` | `text`, `kind?` (`once`, `constant` : une mission), `done_when?` (« fini quand »), et pour une mission `cadence_hours?`, `on?` (au plus `forms.triggers_max`), `only_on_event?`, `at_once?` (premier passage tout de suite), `each_pass?` (une ligne par chose) | → `{"ok", "message", "deduped", "objective"}` ; un déclencheur refusé : 400 (`fields.on`) |
| `POST …/objectif/modifier` | `objective`, et les mêmes champs : ceux qui changent | le reste garde sa valeur ; rien de changé : 409 ; un objectif retiré : 404 |
| `POST …/objectif/statut` | `objective`, `status` (`open` : le rouvrir, `done` : le dire terminé, `dropped` : le retirer) | une mission ne se dit pas terminée (409) |
| `POST …/jalon/ajouter` | `objective`, `text`, `check?` (`prose`, `command`, `owner`, `item`), `command?`, `item_list?`, `item?`, `item_status?` | un jalon de plus sur un objectif ponctuel ouvert (le nombre de jalons vivants est borné) |
| `POST …/jalon/modifier` | `objective`, `milestone`, ce qui change parmi `text`, `check`, `command`, `item_list`, `item`, `item_status`, et `reason?` | un jalon encore ouvert |
| `POST …/jalon/retirer` | `objective`, `milestone`, `reason?` | il reste lisible, retiré |
| `POST …/jalon` | `objective`, `milestone`, `verdict` (`validate`, `refuse`), `reason?` | un point d'arrêt dit prêt : validé, il est atteint et elle reprend ; refusé (`reason` exigée), il lui revient. Un jalon qui n'attend pas : 409 |
