# § 13. Agenda : lire

Tes agendas, une période, une occurrence, chercher, les invitations qui t'attendent, ce que Mika propose d'écrire.
À qui est un agenda, ce qu'un niveau ouvre, « Occupé », les instants : `docs/protocole-moi/agenda.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/agenda/calendars` | tes agendas, et l'agenda de Mika en dernier |
| `GET /api/moi/agenda/period?start=&end=&calendars=` | les occurrences d'une période, ses dates à elle, ses propositions |
| `GET /api/moi/agenda/event?event=&occurrence=` | une occurrence, et ce qui l'attend |
| `GET /api/moi/agenda/search?q=&calendars=` | chercher |
| `GET /api/moi/agenda/invitations` | les invitations qui attendent ta réponse |
| `GET /api/moi/agenda/proposals` | ce que Mika propose d'écrire, qui attend un accord |

## `GET /api/moi/agenda/calendars`

- → `{"plugged", "zone", "calendars", "colors", "reminders"}` (`colors`, `reminders` : `[{"code", "label"}]`). Les
  tiens d'abord (le principal en tête), puis tes abonnements, ceux qu'on te partage, et l'agenda de Mika en dernier
  (`key` : `mika`, `kind` : `mika`, en lecture seule).
- Un agenda : `key` (`<compte>~<clé courte>`), `account`, `name` (le nom que tu lui as donné ici, sinon celui de son
  fournisseur), `provider_name` (son nom chez le fournisseur, quand tu lui en as donné un autre ; vide sinon),
  `about` (à quoi il sert, écrit pour Mika par son propriétaire, ADR 0328 ; un partage lit celui du propriétaire ;
  vide sans, et pour l'agenda de Mika).
- `kind` (`systeme`, `google`, `microsoft`, `caldav`, `ical`) et `kind_label` ; `level` (`proprietaire`, ou celui du
  partage) et `owner_name` (un agenda partagé) ; `group` (`mine`, `subscriptions`, `shared`, `mika`).
- `color` (ton choix, parmi `colors` ; vide : `provider_color`), `primary`, `hidden` (masqué : Mika ne s'en sert
  plus, la vue ne le montre pas), `enabled` (son compte est coché).
- `reminder` (« Mika te le rappelle » : `non`, `15`, `30`, `60`, `veille`) et `reminder_set` (ton choix ; vide :
  celui du serveur pour sa sorte).
- `writable`, `read_only` (le fournisseur ne le laisse pas écrire), `can` (`write`, `respond` — y répondre aboutit :
  son fournisseur transmet les réponses —, `settings`, `share`, `rights`, `remind`, `rename`, `describe`),
  `synced_at`.
- `provider_reminders` : les rappels de son fournisseur — `max` (combien un événement en garde ; 0 pour le système,
  où Mika rappelle, et pour un abonnement), `email` (il sait en envoyer par e-mail), `defaults` (ceux de l'agenda
  chez lui, les `defaultReminders` de Google).
- Pour un agenda à toi : `error` (la panne de la dernière synchronisation de son compte, en mots) et `shares`
  (`person`, `name`, `level`).

## `GET /api/moi/agenda/period`

- `start` et `end` : `AAAA-MM-JJ`, le dernier jour compris ; par défaut, la semaine qui commence aujourd'hui ; 100
  jours au plus (400 au-delà, `fields.end`). `calendars` : leurs clés séparées par des virgules, `mika` pour celui de
  Mika ; vide : tous sauf les masqués ; une clé qui n'est pas à toi : 404.
- → `{"start", "end", "zone", "items", "her", "proposals"}`. `items` : les occurrences, séries développées, dans
  l'ordre (un événement refusé n'y est pas).
- `her` : les dates de l'agenda de Mika dans la période, seulement ce qui te concerne (ce qu'elle t'a promis, ce que
  tu lui as raconté ; jamais ce qu'une autre lui a confié) — `ref` (l'élément de sa mémoire), `calendar` (`mika`),
  `kind` (`promesse`, `moment`, `chaque_annee`), `title`, `start`, `end`, `all_day`, `day`, `source` (d'où ça vient,
  en mots), `conversation`, `said_at`.
- `proposals` : ce que Mika propose d'ajouter dans ces agendas pendant la période (la forme de `…/proposals`), qu'un
  écran montre hachuré.

## Une occurrence

```json
{"event": 42, "occurrence": "20261125T130000Z", "uid": "…", "calendar": "moi:user_1~mon-agenda",
 "title": "Point hebdo", "masked": false, "start": 1795957200000, "end": 1795959000000, "all_day": false,
 "first_day": "", "last_day": "", "zone": "Europe/Paris", "location": "", "description": "", "conference": "",
 "status": "confirme", "busy": true, "private": false, "recurring": true, "rule": "FREQ=WEEKLY",
 "organizer": {"address": "claire@lumen.fr", "name": "Claire", "person": "", "response": "", "optional": false,
               "me": false},
 "participants": [{"…": "…"}], "response": "oui", "invitation": false, "organized": false,
 "added": {"by": "elle", "conversation": "chat:user_1:812", "at": 1795900000000}, "remind": "", "forgotten": false,
 "reminders": [{"method": "notification", "minutes": 10}], "reminders_default": false,
 "can": {"edit": false, "delete": true, "respond": true, "duplicate": true, "remind": true}, "respond_why": ""}
```

- `event` et `occurrence` la désignent dans les écritures (`occurrence` vide : un événement simple, ou la série
  entière).
- `response` : la réponse du compte de l'agenda (`attente`, `oui`, `peut`, `non` ; vide : il n'est pas invité) ;
  `invitation` : elle attend ta réponse ; `organized` : faux pour une invitation, qui ne se modifie que chez qui
  l'organise.
- `added` : ce que Mika y a mis, et la conversation où elle l'a fait (`null` sinon). `remind` : « Mika te le
  rappelle » pour cet événement (vide : le choix de l'agenda).
- `reminders` : les rappels de son fournisseur, chacun `method` (`notification`, `email`) et `minutes` avant ;
  `reminders_default` : il suit ceux de son agenda (Google, `useDefault`), que `reminders` redit alors.
- `can.respond` : une réponse d'ici atteindrait l'organisatrice — tu peux écrire dans cet agenda, l'invitation n'est
  pas le privé d'une autre, et son fournisseur transmet les réponses (un serveur CalDAV sans planification, RFC 6638,
  ne les transmet pas). Sinon `respond_why` dit pourquoi, en une ligne, qu'un écran montre à la place des boutons.

## `GET /api/moi/agenda/event`

- → une occurrence (la même forme), plus `calendar_name`, `proposals` (ce que Mika propose sur cet événement) et
  `prepared` (la réponse qu'elle a préparée à cette invitation, ou `null`).
- Une série demandée sans `occurrence` (la fiche qu'un écran ouvre après l'avoir créée) désigne sa première : ce
  qu'on en supprime ou change demande sa portée. Une `occurrence` qui ne se lit pas : 400 (`fields.occurrence`).

## `GET /api/moi/agenda/search`

- `q` : 2 à 120 caractères, sans casse ni accents, dans les titres, lieux, descriptions et participants, de 90 jours
  derrière à un an devant ; `calendars` comme pour une période.
- → `{"q", "items", "her", "more"}` : les plus proches d'aujourd'hui d'abord, bornés (`more` : il y en avait
  davantage). Un événement privé d'une autre ne se cherche pas.

## `GET /api/moi/agenda/invitations`

- → `{"items"}` : les invitations qui attendent ta réponse, dans tes agendas et ceux qu'on te partage pour t'en
  servir, la plus proche d'abord (la prochaine occurrence d'une série), chacune avec `calendar_name` et `prepared`.

## `GET /api/moi/agenda/proposals`

- → `{"items"}` : ce que Mika propose d'écrire et qui attend un accord, dans un agenda à toi, partagé pour préparer ou
  s'en servir, ou dont tu décides. Une réponse préparée à laquelle tu as répondu toi-même entre-temps n'y est plus.
- Une proposition : `id`, `op` (`ajouter`, `modifier`, `supprimer`, `repondre`), `calendar`, `summary` (ce qu'elle
  propose, dans ses mots), `at`, `starts` (le début du rendez-vous : passé, elle tombe), `decides` (c'est toi qui
  décides ; sinon le propriétaire de l'agenda, ou qui s'occupe de Mika), `conversation` (où elle l'a proposé).
- `invitation` (une réponse préparée : la clé de l'invitation), `target` (`event`, `uid`, `occurrence` ; `null` pour
  un ajout), `draft` (un ajout : `title`, `start`, `end`, `all_day`, `zone`, `location`, `description`, `rule`,
  `invite` ; `null` sinon), `change`, `scope`, `answer` et `comment` (une réponse), `remind`.
- À qui décide seulement : `why` (pourquoi cette réponse) et `preview` (ce qui partirait : `text`, `digest`,
  `blocked` ; un événement privé y est nommé à son propriétaire, « Occupé » pour un autre).
- Sur un événement privé, qui n'en est ni propriétaire ni ne décide lit `summary` avec « Occupé » à la place du
  titre, sans `change`, `answer` ni `comment`.
