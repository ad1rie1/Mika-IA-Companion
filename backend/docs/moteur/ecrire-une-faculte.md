# Écrire une faculté

Une faculté se déclare dans `kernel/faculty.py` : `Faculty(name, state, init, state_version, params, …)`. Tout le
reste s'inscrit par décorateurs. Un plugin a la même forme.

## Ses décorateurs

| Pour | Décorateurs |
|---|---|
| Ses événements | `F.declare(*contracts.x.ALL)`, ou `F.event(...)` en ligne |
| Réduire et lire | `@f.reducer`, `@f.fact` |
| Le prompt | `@f.section`, `@f.enricher`, `@f.prelude`, `@f.interpret` |
| L'arbitre | `@f.propose` (les preuves), `@f.modulate` (les modulations et les vetos) |
| Les ressentis | `@f.appraisal`, `@f.feels` |
| Le temps | `@f.process` |
| Les outils | `@f.tool`, `f.bundle`, `@f.tool_source` (des outils dynamiques) |
| Les droits | `@f.rights` : un type de règles (ADR 0133) |
| Les effets | `@f.capability`, `@f.effect`, `projector` |
| La console | `@f.inspect`, `@f.subject`, `@f.search`, `@f.download`, `@f.action`, `@f.vital`, `@f.series` |
| La cohérence | `@f.invariant` |

Ce que leur signature ne dit pas :

- **Une section** a aussi sa place dans `READING` (`app/composition.py`), l'ordre du prompt.
- **Un processus** sans voie n'attend le passage d'aucun autre ; `lane="night"` est le travail de la nuit, un passage
  à la fois. Ses appels de modèle prennent toujours la voie `model`. Son quantum est le retard qu'il tolère sur une
  échéance que le temps seul fait venir ; un processus ne compte jamais sur la cadence d'un autre (ADR 0223).
- **Un outil** prend sa `description` (la consigne au modèle) et son `label` (ce qu'il fait, pour la personne qui
  lit ses droits ; exigé, ADR 0208) dans `persona/voix.yaml`. `needs` nomme le port sans lequel il n'est pas offert.
  `owned` l'offre à qui a la ressource, même quand sa famille ne l'ouvre pas (ADR 0185).
- **Un onglet de fiche** (`@f.inspect`) ne se montre que s'il a quelque chose à dire.
- **Une action** (`@f.action`) qui écrit hors de la machine avant de rendre donne de quoi le défaire (`Done.undo`,
  ADR 0321) : le runtime le défait s'il refuse le geste.
- **Les droits d'une sorte de ressource** : `docs/moteur/ecrire-un-domaine.md`, point 10 (ADR 0316).

## En ajouter une

Les gardes exigent tout ce qui suit (`docs/moteur/gardes.md`).

1. `faculties/<nom>/` : une tranche gelée, des `Params` dont chaque champ porte un `Knob` borné, et `Faculty(...)`.
   Les `Params` vivent dans le module de la faculté ou dans `params.py`, jamais sous un autre nom.
2. `contracts/<nom>.py` : ce que d'autres doivent lire, et les événements qu'elle déclare, même privés.
3. Ses contributions, par décorateurs. Ce qu'elle montre à la console vit dans `inspect.py` : un morceau à part
   dans `inspect_<sujet>.py`, beaucoup de vues dans un paquet `inspect/`. Ses actions d'opérateur vont à côté de
   leurs vues, ou dans `actions.py`. Le `__init__.py` de son paquet importe lui-même chaque module à contributions,
   et `inspect.py` en dernier : c'est cet import qui les inscrit. Un module qui ne tiendrait qu'à l'import d'un
   voisin cesserait de s'inscrire le jour où ce voisin change.
4. L'inscrire dans `app/composition.py` **et** dans la liste d'indépendance d'import-linter (`pyproject.toml`).
5. Nommer ses sections, raisons, vetos, processus, événements, effets et enrichisseurs : dans `app/console.py`,
   ou, si elle est à un domaine, dans les libellés de sa fiche (`Domain.labels`).
6. Mettre ses phrases dans `persona/voix.yaml`, jamais en dur.
7. Déclarer les `subjects=` de tout événement qui porte du texte.

Au démarrage, sa tranche se reconstruit depuis le journal, et elle apparaît seule dans la console : ses vues, ses
onglets de fiche, ses actions, ses paramètres.

## Ce qu'elle range ailleurs que chez elle

Quatre classements sont tenus pour tous par un seul module, dans une liste qui nomme ses membres. Un propriétaire
qui en a l'usage s'y inscrit.

- **Une raison d'initiative** : sa sorte dans `contracts/agency.py` (due, qui prévient, qui salue, qui ne regarde
  que la personne, une seule fois longtemps après). Une raison qu'aucune sorte ne nomme est ordinaire : le plafond
  du jour, la période réfractaire et la rancune s'y appliquent. Elle le dit alors dans `ORDINARY`.
- **La source d'un signal** : ce qu'une exploration née de lui en garde (`faculties/goals/tend.py`). Ses mots pour
  la console sont dans la fiche du domaine qui la pose (`labels["sources"]`).
- **Une cause d'humeur** : son code dans `vocab/causes.py`, et sa phrase (ADR 0095).
- **Une clé qui porte un nom en clair**, que l'oubli d'un nom doit atteindre, ou la source d'une lecture : son
  préfixe dans `vocab/people.py` (ADR 0085).
