# L'agenda : ses droits, ses outils, écrire

Ce qu'elle fait des agendas en conversation : qui peut quoi sur chaque agenda, ses outils, ses écritures et ce
qu'elle en sait en parlant. La fiche d'entrée : `docs/moteur/plugins/agenda.md`.

| | |
|---|---|
| Droits | `plugins/agenda/rights.py` ; la ligne : `contracts/agenda.py` (`AgendaRule`, ADR 0316) |
| Outils | `plugins/agenda/tools.py` (la famille `agenda`) ; le temps : `plugins/agenda/when.py` |
| Ce qu'elle sait | `plugins/agenda/prompt.py` |
| Réglages | `app/domains/agenda/settings.py` (`AgendaSettings`) |
| Décisions | 0133, 0134, 0309, 0316 |

## Les règles à ne pas casser

- **Deux portes, puis le tableau** : le propriétaire ou le partage (`reach`), puis le tableau de l'agenda, serré par
  le canal et par le plafond de qui est en face (`agenda_allowance`, sur `vocab.rights`). Rien dans un salon ni pour
  une inconnue ; jamais un agenda masqué ni sous un compte décoché.
- **La ligne par défaut est fermée.** Sans réglage, le tableau est celui que donnent son propriétaire et ses partages
  (`table_of`, `default_lines`).
- **Un partage ajoute la ligne de la personne** (`share_line`) et reste un plafond : « lire » n'écrit pas, « lire et
  préparer » ne répond pas.
- **Ce que ses outils rendent vient du dehors** : cité (`outside`).
- **Un partage retiré ou baissé entre-temps bloque l'accord** ; un événement changé ailleurs le refuse.

## Le tableau de chaque agenda

- Des lignes Qui × Par où × Quand : lire ; ajouter, modifier, supprimer (non, avec accord, seule) ; répondre aux
  invitations (non, avec accord) ; ce qu'elle en garde.
- Réglé, il est rangé dans les réglages de l'agenda (`AgendaSettings.save_agenda_table`) et lu à chaque épisode sous
  sa sorte (`RIGHTS_SORT`). Partager un agenda (`AgendaSettings.share_calendar`) y pose ou y retire la ligne de la
  personne.
- La page Réglages › Droits le lit (`@AGENDA.rights(RIGHTS_SORT)`), où un opérateur le règle.

## Ses outils

- `agenda_list`, `agenda_events`, `agenda_read`, `agenda_free` lisent (aussi d'elle-même). `agenda_list` dit sous
  chaque agenda à quoi il sert, quand son propriétaire l'a écrit pour elle (ADR 0328) ; `agenda_events` le dit en
  tête, pour les agendas où tombent les rendez-vous lus. Un partage lit la description du propriétaire.
  `agenda_events` tient un rendez-vous en une ligne ; `agenda_read` le lit en entier par sa référence (sa note citée,
  le lien de la visio, qui l'organise, la réponse de chaque invité), un privé d'une autre personne toujours
  « Occupé ». `agenda_free` cherche, sans agenda nommé, dans les agendas de la personne en face (ceux qu'on lui
  partage seulement si elle n'a qu'eux). `agenda_create`, `agenda_edit` (cet événement, celui-ci et les suivants, tous), `agenda_delete`,
  `agenda_respond` écrivent. Un nom que portent deux agendas se refuse en donnant leurs références.
- Offerts à qui a un agenda à soi ou qu'on lui partage (`rights.offered`), réduits aux agendas que les deux portes
  laissent ici.
- `agenda_create` et `agenda_edit` invitent des adresses (une personne qui a un compte, dans un agenda du système,
  par sa clé) et posent « Mika te le rappelle » sur l'événement, gardé dans la base seulement (`AgendaPort.remind`) :
  ni une synchronisation ni un fournisseur n'y touchent.
- Ils écrivent aussi une répétition : en mots (fréquence, intervalle, jours de la semaine, fin) ou en règle RFC 5545,
  rendue par `when.repeat_rule` dans la seule forme que l'écran accepte (`when.checked_rule`). `agenda_edit` la pose,
  la change ou l'arrête pour la série ou à partir d'une fois, jamais pour une seule ; ce qu'il ne redit pas de la
  règle de la série reste.

## Écrire (la capacité `agenda.write`)

- L'outil propose avec un aperçu (`tools.preview`). Seule, l'écriture part aussitôt et l'outil attend qu'elle soit
  faite ; avec accord, la carte va à la personne en face ; pour un partage « lire et préparer », au propriétaire
  (`rights.approval`).
- Exécutée, ce qu'elle ajoute porte sa marque (`AddedBy`, `BY_HER`) et la copie se relit. Un refus du fournisseur se
  dit en mots.
- Ce qu'elle a proposé et ce que c'est devenu est dans sa tranche (`AgendaState.writes`) et au journal
  (`agenda.written`, des contenus, la personne en face pour sujet).

## Ce qu'elle en sait en parlant

- « SA JOURNÉE DANS SES AGENDAS » (`agenda_day`) : en tête-à-tête, ses agendas à elle que le tableau laisse lire,
  aujourd'hui et demain, cité ; l'agenda de chaque rendez-vous quand elle en a plusieurs, puis, une fois, à quoi
  servent ceux du jour qu'elle a décrits (ADR 0328) ; proposer d'ajouter un rendez-vous décidé dans la conversation,
  sans insister.
- « CE QUE TU AS PROPOSÉ DANS SES AGENDAS » (`agenda_writes`) : ce qui attend, ce qui est fait, refusé, raté ou tombé ;
  dit une fois.
