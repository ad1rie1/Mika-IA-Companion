# § 13. Agenda : écrire

Créer, modifier, supprimer, copier un événement, répondre à une invitation, « Mika te le rappelle », et décider de ce
que Mika propose. À qui est un agenda et ce qu'un niveau ouvre : `docs/protocole-moi/agenda.md` ; une occurrence et
une proposition : `docs/protocole-moi/agenda/lire.md`.

| Route | Ce qu'elle fait |
|---|---|
| `POST /api/moi/agenda/event/create` | un événement, parti tout de suite chez le fournisseur |
| `POST /api/moi/agenda/event/edit` | le modifier |
| `POST /api/moi/agenda/event/delete` | le supprimer |
| `POST /api/moi/agenda/event/duplicate` | une copie de cette occurrence |
| `POST /api/moi/agenda/event/respond` | répondre à une invitation |
| `POST /api/moi/agenda/event/remind` | « Mika te le rappelle » pour cet événement |
| `POST /api/moi/agenda/proposal/accept` | accepter ce qu'elle propose, tel qu'il a été lu |
| `POST /api/moi/agenda/proposal/refuse` | le refuser |
| `POST /api/moi/agenda/proposal/edit` | « Modifier » puis « Ajouter » un ajout qu'elle propose |

## Les règles à ne pas casser

- **Chaque geste est une action du plugin**, au nom de la personne, dédoublonnée par la clé d'envoi (§ 1). Une
  écriture rend `{"ok", "message", "deduped"}` ; une création, aussi `made` (`calendar`, `uid`, `event`).
- **Un champ texte a sa borne** (un titre, un lieu, une description, un lien, un mot) ; un champ refusé : 400 avec
  `fields`.
- **409, en mots, et la copie se relit** : ce que le fournisseur refuse (un conflit, un événement disparu, une
  invitation qu'on n'organise pas), un compte décoché, un agenda en lecture seule, une occurrence que la série ne
  donne plus (elle a changé depuis qu'on l'a lue).
- **« Mika te le rappelle » (`remind`) est au propriétaire** de l'agenda : d'un partage, 400 sur `remind`, avant
  toute écriture chez le fournisseur.
- **Une proposition** dont tu ne décides pas : 403 (dans un agenda que tu vois), sinon 404 ; déjà décidée : 404.

## Un événement

- `calendar`, `title`, `start`, `end?`, `all_day?`, `zone?`, `location?`, `description?`, `conference?`, `rule?`,
  `invite?`, `free?`, `private?`, `remind?`, `reminders?`.
- `start`, `end` : `AAAA-MM-JJTHH:MM` à l'heure de `zone` (un fuseau IANA ; vide : celui de l'agenda), ou `AAAA-MM-JJ`
  avec `all_day` (le dernier jour compris) ; `end` vide : une heure, ou un seul jour.
- `rule` : une répétition RFC 5545 (`FREQ` quotidienne à annuelle, `INTERVAL`, `COUNT` ou `UNTIL`, `BYDAY`…).
  `invite` : des adresses ; dans un agenda du système, une personne qui a un compte reçoit l'invitation dans le sien.
- `free` : « disponible ». `remind` : « Mika te le rappelle » (vide : le choix de l'agenda).
- `reminders` : les rappels du fournisseur, `[{"method": "notification" | "email", "minutes": n}]` (quatre semaines
  avant au plus). Absent ou `null` : ceux de l'agenda chez lui (Google, ses rappels par défaut ; Outlook, le sien ;
  CalDAV, aucun) ; une liste vide : aucun.
- Google en garde cinq ; Microsoft un seul, le plus tôt, une notification (un e-mail y devient une notification) ;
  CalDAV les écrit en VALARM (DISPLAY ou EMAIL). L'agenda du système n'en a pas : 400 (« Mika te le rappelle » s'en
  charge).

## Les routes

| Route | Corps | Ce que ça fait |
|---|---|---|
| `POST …/event/create` | les champs d'un événement | un événement (`agenda.creer`), parti tout de suite chez le fournisseur |
| `POST …/event/edit` | `event`, `occurrence?`, `scope?` (`un`, `suivants`, `tous`), et ce qui change parmi les champs d'un événement | le modifier (`agenda.modifier`) ; changer le moment demande `start` ; `invite` : toutes les adresses ; `all_day`, `free`, `private` : vrai ou faux ; `reminders` : tous ses rappels. Une invitation ne se modifie pas (409), sauf ses rappels du fournisseur |
| `POST …/event/delete` | `event`, `occurrence?`, `scope?` (`un` par défaut) | le supprimer (`agenda.supprimer`) ; supprimer une invitation, c'est la refuser |
| `POST …/event/duplicate` | `event`, `occurrence?`, `to?` (un agenda où tu écris ; vide : le même) | une copie de cette occurrence (`agenda.dupliquer`) ; dans le même agenda, son titre dit « (copie) ». Un agenda qu'on te partage en lecture se copie dans un des tiens |
| `POST …/event/respond` | `event`, `occurrence?`, `answer` (`oui`, `peut`, `non`), `comment?`, `scope?` (`un`, `tous` par défaut) | répondre (`agenda.repondre`) : la réponse repart par son fournisseur ; ce que Mika avait préparé tombe. Une invitation privée d'une autre : 409 ; un fournisseur qui ne transmet pas les réponses : 409, en mots |
| `POST …/event/remind` | `event`, `value` (vide, `non`, `15`, `30`, `60`, `veille`) | « Mika te le rappelle » pour cet événement (`agenda.rappel`), gardé sur ce serveur seulement ; son propriétaire (403 sinon) |
| `POST …/proposal/accept` | `proposal`, `seen` | l'accepter tel qu'il a été lu (`agenda.accepter`) : `seen`, le `digest` de son `preview` ; changé depuis : 409, relire |
| `POST …/proposal/refuse` | `proposal`, `note?` | le refuser (`agenda.refuser`) ; elle le saura |
| `POST …/proposal/edit` | `proposal`, `calendar?`, et les champs d'un événement | ta version s'écrit (`agenda.ajouter_modifie`), marquée « ajoutée par Mika » (la conversation de sa proposition) ; la proposition est retirée, et Mika apprend que tu l'as ajoutée avec tes changements. Une autre sorte de proposition : 409 |
