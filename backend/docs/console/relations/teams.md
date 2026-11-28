# La console : Teams

Ce qu'elle lit et pose dans Teams, compte par compte, par l'extension de chacun (ADR 0069).

| | |
|---|---|
| Adresses | `/admin/teams/conversations`, `/admin/teams/reponses`, `/admin/teams/extension` ; la roue `/admin/teams/parametres` ; la fiche d'une conversation (`conversation_teams`, `<compte>~<id>` pour celle d'un autre compte) |
| Dessin | `app/domains/teams/console/tabs.py`, `app/domains/teams/console/subject.py`, `app/domains/teams/console/settings.py` |
| Moteur | `docs/moteur/plugins/teams.md` |
| Décisions | 0069, 0186, 0206, 0231 |

## Les règles à ne pas casser

- **Un compte par personne** (ADR 0186) : chaque onglet commence par « Les comptes de » (tout le monde, toi, elle,
  chaque personne qui a un compte Teams : `?qui=`), puis « Comptes » s'il y en a plusieurs (`?compte=`).
- **Écrire dans une conversation** (ADR 0231) part aussitôt par l'extension de ce compte, sans sa signature, audité ;
  une note dit sous quel nom il part, la confirmation le redit. Teams coupé ou le compte décoché, la carte dit
  pourquoi rien ne part.
- **Ce qu'elle prépare et comment ça part** se règle dans le tableau de Teams, Réglages › Canaux
  (`?canal=teams:<clé>` pour un compte, `?canal=teams` sinon) ; l'accord se donne dans À valider › Réponses Teams.
- **Un compte décoché voit son extension refusée** ; supprimer un compte efface ce que son extension avait apporté.

## Les onglets

- **Conversations** : comme une messagerie — le dernier message, l'heure, une question sans réponse, une réponse en
  chemin ; sans extension, comment la brancher.
- **Réponses** : celles qui attendent ton accord d'abord, chacune en face du message auquel elle répond (« Examiner et
  décider »), puis ce que les autres sont devenues ; en pied, le lien vers son tableau dans Réglages › Canaux.
- **Extension** : où elle en est, ses chiffres (chacun vers son onglet), ton compte Teams, la brancher pas à pas ; un
  compte par ligne, ou le compte choisi — sa clé (« Nouvelle clé », « Retirer la clé »), le pas-à-pas, sa voix et sa
  signature, « Modifier ce compte ».

## La fiche d'une conversation

- Le fil en bulles, puis « Écrire dans cette conversation », sur tout compte ; ce qu'elle y a préparé ; « Lui
  demander une réponse ».

## Paramètres (la roue, ADR 0206)

- « Actif », puis ses comptes en cartes : à qui (un prénom, jamais une clé), actif ou non, son nom, son ton, sa
  signature ; chaque carte mène à « Son extension » et « Ses conversations » (`?compte=<clé>`). La clé d'un compte se
  crée dans l'onglet Extension.
