# § 13. Agenda

Tes agendas — celui du système (« Mon agenda », sans rien régler), ceux que tu branches (Google Agenda, Outlook.com /
Microsoft 365, CalDAV, un abonnement iCal), ceux qu'on te partage — et « L'agenda de Mika », sa mémoire montrée comme
un agenda (ADR 0309). Le code fait foi dans `app/domains/agenda/api.py`, `app/domains/agenda/account_settings.py`
(Paramètres › Agendas) et `app/domains/agenda/reach.py` (ce que tu as de chaque agenda) ; les écritures sont les
actions du plugin (`plugins/agenda/actions.py`), auditées `moi.agenda.<action>`. Ce que le moteur en fait :
`docs/moteur/plugins/agenda.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/agenda/calendars` | tes agendas, et celui de Mika |
| `GET /api/moi/agenda/period` | les occurrences d'une période |
| `GET /api/moi/agenda/event` | une occurrence, et ce qui l'attend |
| `GET /api/moi/agenda/search` | chercher dans tes agendas |
| `GET /api/moi/agenda/invitations` | les invitations qui attendent ta réponse |
| `GET /api/moi/agenda/proposals` | ce que Mika propose d'y écrire |
| `POST /api/moi/agenda/event/create` | un événement |
| `POST /api/moi/agenda/event/edit` | le modifier |
| `POST /api/moi/agenda/event/delete` | le supprimer |
| `POST /api/moi/agenda/event/duplicate` | le copier |
| `POST /api/moi/agenda/event/respond` | répondre à une invitation |
| `POST /api/moi/agenda/event/remind` | « Mika te le rappelle » pour un événement |
| `POST /api/moi/agenda/proposal/accept` | accepter ce qu'elle propose, tel qu'il a été lu |
| `POST /api/moi/agenda/proposal/refuse` | le refuser |
| `POST /api/moi/agenda/proposal/edit` | l'ajouter avec tes changements |
| `GET /api/moi/agenda/accounts` | tes comptes d'agenda, et ce que le serveur sait brancher |
| `POST /api/moi/agenda/account/save` | brancher un compte, ou régler un des tiens |
| `POST /api/moi/agenda/account/try` | essayer un serveur CalDAV |
| `POST /api/moi/agenda/account/google/start` | commencer la connexion Google |
| `POST /api/moi/agenda/account/google/finish` | la finir en collant une adresse ou un code |
| `GET /api/moi/agenda/google/retour` | la redirection directe de Google |
| `POST /api/moi/agenda/account/microsoft/start` | connecter un compte Microsoft (un code d'appareil) |
| `POST /api/moi/agenda/account/sync` | synchroniser maintenant |
| `POST /api/moi/agenda/account/disconnect` | retirer la connexion Google ou Microsoft |
| `POST /api/moi/agenda/account/remove` | retirer un compte branché |
| `POST /api/moi/agenda/calendar/new` | un agenda de plus |
| `POST /api/moi/agenda/calendar/save` | régler un agenda |
| `GET /api/moi/agenda/rights` | le tableau de droits d'un agenda |
| `POST /api/moi/agenda/rights/save` | le régler, ou revenir à celui de départ |

| Sous-fiche | Ce qu'on y trouve |
|---|---|
| `docs/protocole-moi/agenda/lire.md` | tes agendas, une période, une occurrence, chercher, les invitations, ses propositions |
| `docs/protocole-moi/agenda/ecrire.md` | créer, modifier, supprimer, copier, répondre, « Mika te le rappelle » ; décider de ses propositions |
| `docs/protocole-moi/agenda/comptes.md` | Paramètres › Agendas : tes comptes, leur connexion, régler un agenda, le partager, son tableau de droits |

## Les règles à ne pas casser

- **À qui.** Un agenda est à toi quand son compte l'est : ton compte du système (`moi:<ta clé>`), un compte branché à
  ton nom, ou « à toi » si tu es une de ses propriétaires (la règle des boîtes, § 3). Un agenda qu'on te partage s'y
  ajoute, à son niveau (`level` : `lire`, `preparer`, `servir`) ; masqué par son propriétaire, ou sous un compte
  décoché, il ne t'est plus ouvert. Un agenda, un événement ou une proposition qui n'est pas à toi : 404.
- **Ce qu'un niveau ouvre.** Le tien, ou « s'en servir » : lire, créer, modifier, supprimer, copier, répondre aux
  invitations. « Lire » et « lire et préparer » : lire (écrire : 403 ; « lire et préparer » laisse Mika y préparer
  un ajout, que le propriétaire approuve).
- **À son propriétaire seulement** (403 sinon) : régler un agenda, le partager, son tableau de droits, « Mika te le
  rappelle » d'un événement.
- **Un événement privé d'une autre personne se lit « Occupé »** : son créneau seul (`masked`, sans titre, lieu,
  description, lien ni participants). Il ne se modifie, ne se supprime ni ne se répond (409 ; `can.respond` faux,
  `respond_why` dit pourquoi), ne se cherche pas, et sa copie n'emporte que son créneau. Ce que Mika propose d'en
  faire se lit de même pour qui n'en est ni propriétaire ni ne décide.
- **Les instants** sont en ms (UTC), avec le nom de leur fuseau (`zone`) ; une journée entière dit aussi ses jours
  (`first_day`, `last_day`, compris). Une période et ce qu'on écrit se lisent à l'heure du serveur (`zone` de
  `…/calendars`), sauf un fuseau donné ; une journée entière se lit par ses dates.

## Le direct (§ 2 bis)

- Tout ce qui change tes agendas — une synchronisation, une écriture (de toi, de Mika, d'un partage), une proposition
  de Mika et sa décision, une invitation, la connexion d'un compte, un réglage — part en `agenda`, avec les agendas
  touchés (`calendars`), à toi et à qui on les partage, à personne d'autre.
- L'agenda de Mika ne se pousse pas : il se relit à l'ouverture de l'écran.
