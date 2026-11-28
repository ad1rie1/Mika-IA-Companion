# L'écran Teams : tes discussions, et ce qu'elle y prépare

Une rubrique du tiroir (ADR 0235) : tes comptes Teams et ceux qu'on te partage, à leur niveau, leurs discussions lues
par l'extension « Mika · Teams », ses réponses et « Ses brouillons ». Cette fiche tient aussi « Où elle en est » et
« Corriger », que Mail partage.

| | |
|---|---|
| Code | `app/src/main/java/fr/qwartz/mika/ui/teams/` : `TeamsListScreen.kt`, `TeamsThreadScreen.kt` et son modèle `TeamsThreadViewModel.kt`, `TeamsRepliesScreen.kt` (ses brouillons), les réglages (`TeamsPages.kt`) |
| Données | `app/src/main/java/fr/qwartz/mika/data/moi/teams/` (`TeamsApi`, `TeamsRules`, `TeamsSettingsRules`) |
| Avec Mail | « Où elle en est » : `app/src/main/java/fr/qwartz/mika/data/moi/Work.kt` (pur), `app/src/main/java/fr/qwartz/mika/ui/components/WorkLine.kt` ; « Corriger » : `app/src/main/java/fr/qwartz/mika/data/moi/Correct.kt` (pur, `correctClient`), `app/src/main/java/fr/qwartz/mika/ui/shell/Correct.kt` |
| Protocole | `backend/docs/protocole-moi/teams.md` (§ 4) ; « Corriger » : `backend/docs/protocole-moi.md` (§ 2) ; les réglages : `backend/docs/protocole-moi/parametres.md` |
| Le web | `frontend/Web/docs/teams.md` ; l'extension : `frontend/ExtensionChromeTeams/README.md` |
| Maquette | `maquette/ecrans/teams.js` |
| Décisions | 0199, 0235, 0305, 0306, 0307, 0308 |

## Les règles à ne pas casser

- **Pas de « nouvelle discussion »** : l'extension ne sait que répondre.
- **Sur un compte qu'on te partage**, les messages de son propriétaire sont à gauche, à son nom, et « Toi » ne se dit
  que sur un compte à toi ; ce qui part y part sous le nom de la personne du compte, et sa réponse attend l'accord de
  son propriétaire. Un compte partagé en lecture n'a pas de champ (en lecture et préparation, « Préremplir » seul).
- **Ta réponse dans une discussion rend sans objet celle qu'elle y avait préparée** (ADR 0199).
- **Sa réponse part telle qu'elle a été lue** (son `digest`) ; chaque envoi a sa clé.
- **Le fil se relit sans bruit** quand le direct le nomme : ce que tu tapes et ce que tu cites restent. Le texte tapé
  survit par discussion, le temps que l'app reste ouverte.
- **« Citer » n'existe que là où le serveur cite** (ADR 0305) : un tête-à-tête ou un groupe, sur un compte où tu
  écris, sur un message du fil (pas un des tiens en attente). C'est le serveur qui cite dans Teams.

## La liste et le fil

- Le compte est en sous-titre ; le titre ouvre une feuille : un compte ou tous, « Ses brouillons », « Régler les
  comptes Teams ». « Ses brouillons » paraît en bandeau rose quand l'une de ses réponses attend ta décision.
- Un fil : tes messages en attente avec leur état (en file, posé, pas parti : « Le réécrire ») ; ses réponses en carte
  rose au-dessus du champ (refuser, retoucher, envoyer ; ⋮ lui demande de la reprendre). Une extension muette, Teams
  coupé ou le compte décoché se disent au-dessus du champ ; ⋮ : « Comment ça part » (Outils).
- **La citation**, calquée sur « Citer » de Teams mobile (sans maquette, à sa demande) : un appui long ouvre la feuille
  du message (`MessageSheet`), la carte se pose au-dessus du champ (`CitingCard`), l'envoi part avec `reply_to`.
  Refusé, elle reste avec ton texte. Un message qui en cite un autre le montre en haut de sa bulle (`QuoteInBubble`) ;
  un appui mène au message cité s'il est dans le fil chargé (`jumpTo`). Les règles : `citable`, `quoteTarget`…
  (`TeamsRules.kt`).
- Ses brouillons : une carte par réponse ; la toucher ouvre sa discussion, celle qui attend se décide aussi d'ici.

## Où elle en est (ADR 0306, 0308)

- Une réponse qu'elle prépare, demandée (✦ « Préremplir avec Mika ») ou d'elle-même, se suit sur **une seule ligne**
  au-dessus du champ : son visage, l'étape, son chrono. Dans Mail, la même ligne finit « Ce qu'elle en sait » dans la
  liseuse et se pose au-dessus du texte dans « Écrire ».
- `/teams/work` (ou `/mail/work`) se relit chaque fois que le direct dit une étape (`teams.work`, `mail.work`), et une
  fois au retour de l'app au premier plan ; jamais à intervalles. Sa réponse arrivée, le fil se relit ; sinon seule la
  ligne se redessine, ni le fil, ni le champ.
- Le chrono est un affichage d'ici. TalkBack dit l'étape quand elle change, jamais le chrono. Un serveur d'avant, sans
  `work`, garde « Elle s'y met… » sans chrono.

## Corriger (ADR 0307)

- Les fautes de ce que tu écris, sans changer tes mots (`POST /api/moi/correct`) : ✓ à côté de ✦ dans un fil ;
  « Corriger » au-dessus du clavier dans toute écriture de Mail.
- Le texte corrigé remplace le tien aussitôt ; « Annuler » te le rend tant que le champ contient encore le texte
  corrigé. Les corrections écartées parce qu'elles touchaient aux mots se comptent (`refused`).
- Si tu as continué d'écrire pendant l'appel, rien n'est posé ; une autre discussion ou écriture ouverte entre-temps,
  ou l'écran quitté, n'en reçoit rien.
- Le serveur ne répond qu'à la fin : l'appel passe par un client à part, plus patient que celui des appels courts
  (`correctClient`). Sans modèle au rôle `correct` (`correct` de `GET /api/moi`), le bouton reste atténué et, touché,
  dit pourquoi. Un refus (413, 422, 429, 502) se dit tel quel.

## Ce qui diffère du web

- Comme le web pour le fil, ses réponses, « Préremplir » et « Corriger » : `frontend/Web/docs/teams.md`.
- Pas encore dans l'app : les images d'un message, ses réactions et les photos de profil, que l'API sert (ADR 0258,
  0300) ; les initiales restent. Pas de non-lus : l'API ne les dit pas.
- « Citer » s'ouvre par un appui long, pas au survol. Tes messages en attente ne disent pas ce qu'ils citent
  (`pending` ne le porte pas).
