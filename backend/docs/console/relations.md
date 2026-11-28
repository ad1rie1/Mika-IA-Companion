# La console : Relations & échanges

« Qui connaît-elle, qu'a-t-on dit ? » : six destinations, Personnes, Conversations, Courrier, Teams, Agendas et
Identités. Dans la barre du haut, la rubrique s'appelle « Échanges » (`MenuGroup.short`).

| | |
|---|---|
| Destinations | `/admin/personnes`, `/admin/fil`, `/admin/courrier`, `/admin/teams`, `/admin/agendas`, `/admin/identites` |
| Dessin | `app/handmade/tabs/people.py`, `app/handmade/tabs/threads.py`, `app/handmade/tabs/identities.py`, la fiche d'une personne `app/handmade/person/` ; Courrier, Teams, Agendas et l'Annuaire chez leur domaine (`console/` de `app/domains/mail/`, `app/domains/teams/`, `app/domains/agenda/`, `app/domains/contacts/`) |
| Moteur | `docs/moteur/facultes/identity.md`, `docs/moteur/facultes/transcript.md`, `docs/moteur/facultes/social.md` |
| Décisions | 0113, 0180, 0181, 0185, 0186, 0188, 0206, 0210, 0298, 0310 |

## Les règles à ne pas casser

- **« Moyen de communication »**, jamais « adresse », pour une identité qui parle pour une personne (un compte, un
  téléphone, un compte extérieur) ; les clés techniques restent (l'onglet `adresses`, le paramètre `handle`).
- **Les identités à confirmer et les noms à relier ne se décident que dans la file** À valider (ADR 0180) : pas
  d'onglet ici. Courrier › Ses brouillons et Teams › Réponses restent dans leur destination pour retoucher un texte.
- **Une boîte, un compte Teams, un agenda est à quelqu'un** : chacune de ces destinations commence par « Les boîtes
  de », « Les comptes de », « Les agendas de » (`?qui=`, ADR 0185, 0186, 0309).
- **Les réglages de Courrier, Teams et Agendas sont derrière leur roue** (`/admin/<destination>/parametres`, ADR 0173,
  0206), pas dans un onglet.
- **Rien ne s'y donne** : un partage se donne par son propriétaire, la console ne fait que le retirer (ADR 0188, 0210).

## Les sous-fiches

| Fiche | Ce qu'elle dit |
|---|---|
| `docs/console/relations/personnes.md` | Personnes (Vue d'ensemble, Annuaire, Liens, Présents), la fiche d'une personne et ses onglets, la fiche d'un contact |
| `docs/console/relations/courrier.md` | Le Courrier : la boîte et sa liseuse, ses brouillons, les fiches d'une boîte, d'un mail, d'un brouillon, Paramètres |
| `docs/console/relations/teams.md` | Teams : Conversations, Réponses, Extension, la fiche d'une conversation, Paramètres |
| `docs/console/relations/agendas.md` | Les Agendas : la semaine de tous, les comptes, ce qu'elle en fait, l'agenda de Mika, la fiche d'un agenda, Paramètres |

## Conversations (`/admin/fil`, `app/handmade/tabs/threads.py`, ADR 0181)

- **Par personne** (`conversations`) : comme une messagerie, une ligne par personne, tous ses moyens de communication
  réunis, la plus récente d'abord — ce qu'elle est pour elle, le dernier message, les questions qui attendent, combien
  de messages et par où. Un filtre par nom ou moyen de communication, un par mot dit (les conversations où il l'a été).
- La ligne mène à l'onglet Échanges de sa fiche (au fil du moyen de communication pour une inconnue de passage). Pas
  de fil de tous les messages : on lit une conversation à la fois.
- **Questions sans réponse** (`questions`) : chacune avec depuis combien de temps elle attend, son message source et
  leur conversation.
- **Ses réponses jugées** (`jugees`) : les avis de l'opératrice sur ses réponses (ADR 0113).

## Identités (`/admin/identites`, `app/handmade/tabs/identities.py`)

- **Moyens de communication** (`annuaire`) : une ligne par moyen — par où, ce que le canal prouve, pour qui il parle,
  ce qu'il ouvre en privé et en public ; un bandeau quand une revendication attend (il mène à la file) ; la recherche,
  et la confiance du canal en bouton à choix.
- **Règles de divulgation** (`politique`) : ce que chaque canal peut prouver sur une même échelle de certitude, le poids
  des preuves pour et contre, les rangs de proximité, les propriétaires.
- **La fiche d'un moyen de communication** (`/admin/fiche/handle/<clé>`, `app/handmade/subjects/handle.py`) : En bref
  (par où, ce que le canal prouve, si elle peut lui écrire d'elle-même, son dernier message ; qui écrit d'ici ; ce que
  ça ouvre), Fil en bulles, Preuves, Revendication (pas pour un compte authentifié) ; Verdict et Ses autres moyens de
  communication sous « Le détail ».
