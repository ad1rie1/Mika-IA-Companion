# L'agenda : ce qu'elle voit venir

Ce qu'elle fait des agendas d'elle-même : rappeler un rendez-vous, préparer la réponse à une invitation, laisser
tomber ce qui n'a plus lieu d'être. La fiche d'entrée : `docs/moteur/plugins/agenda.md`.

| | |
|---|---|
| Veille | `plugins/agenda/watch.py` (le processus `agenda.watch`) |
| Rappels | `plugins/agenda/remind.py` |
| Invitations | `plugins/agenda/tasks.py` |
| Décisions | 0199, 0309 |

## Les règles à ne pas casser

- **Une fois par occurrence** : la clé d'un rappel porte son agenda, son événement, sa place dans une série et son
  début ; déplacé, c'est un autre. Jamais pour un rendez-vous refusé ou annulé.
- **Un plugin ne lui fait pas dire un texte** : un rappel dû propose une initiative due, que l'arbitre juge comme les
  autres ; elle compose elle-même, la consigne ne dit qu'un fait.
- **Le droit se lit devant la vraie audience** : un rappel ne part que si la ligne « quand elle te parle
  d'elle-même » laisse lire l'agenda devant l'adresse où la joindre (`rights.audience_at`).
- **Répondre à une invitation est toujours sur l'accord de la personne invitée**, quoi que dise le tableau.
- **Ni titre ni lieu au journal** : ils restent dans la base.

## La veille (`agenda.watch`)

- Elle relit la base à intervalle court, et à l'instant où quelque chose devient dû.
- Un rendez-vous proche, dans un agenda qu'elle sert et dont « Mika te le rappelle » le demande (sur l'événement,
  sinon sur l'agenda), devient `agenda.reminder_due` à son heure, pour la personne à qui est l'agenda. Un rappel qui
  n'a plus lieu d'être tombe (`agenda.reminder_dropped`).
- Une invitation qui attend sa réponse, là où la ligne « elle seule, au travail » laisse répondre (`rights.at_work`)
  et dont le compte sait répondre, devient `agenda.invitation_noticed` ; répondue, partie ou commencée,
  `agenda.invitation_settled`.
- Une proposition qui attend un accord tombe quand son rendez-vous commence, disparaît ou est annulé ; une réponse
  d'invitation, quand la personne a répondu elle-même : « Répondu autrement », comme pour Teams (ADR 0199). La carte
  du chat a une durée plus courte ; la proposition attend dans l'Agenda jusqu'au début du rendez-vous.

## Les rappels

- Un rappel dû, pas encore commencé, propose une initiative due (`agenda.REMIND`, dans `agency.OWED`) sur le sujet
  de cette occurrence (`agenda:rappel:<clé>`), gardé par le fait `agenda.reminder`. Les essais sont bornés ; un épisode
  devancé ou préempté ne compte pas.
- Sa preuve reste sous la barre de réveil : endormie, elle attend.
- « LE RENDEZ-VOUS QUE TU LUI RAPPELLES » (`agenda_reminder`) le montre, cité, relu devant sa vraie audience.

## Les invitations préparées

- Une invitation notée appelle une seule tâche (`task:agenda:<clé>`, raison `agenda.PREPARE`), bornée par jour.
- « L'INVITATION À LAQUELLE TU PRÉPARES UNE RÉPONSE » (`agenda_invitation`, cité) : l'invitation, et ce qui tombe en
  même temps dans les agendas de l'invitée que la ligne « au travail » laisse lire.
- Ses outils n'y lisent que ces agendas-là, et `agenda_respond` ne répond qu'à cette invitation
  (`tools.invitation_of`), sur l'accord de l'invitée (`tools.propose`).
