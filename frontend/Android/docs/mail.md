# L'écran Mail : tes boîtes et ce qu'elle en fait

Une rubrique du tiroir (ADR 0235) : tes boîtes et celles qu'on te partage, à leur niveau (lire, préparer, s'en servir),
la liste, la liseuse, ses brouillons, écrire. Les pages de Paramètres › Boîtes mail vivent dans le même paquet.

| | |
|---|---|
| Code | `app/src/main/java/fr/qwartz/mika/ui/mail/` : `MailListScreen.kt` et la feuille des boîtes (`MailBoxesSheet.kt`), `MailReaderScreen.kt` et le cadre HTML (`MailFrame.kt`), `MailDraftsScreen.kt`, `MailComposeScreen.kt`, `RecipientSuggestions.kt`, les modèles (`MailViewModels.kt`), les réglages (`BoxPages.kt`) |
| Données | `app/src/main/java/fr/qwartz/mika/data/moi/mail/` (`MailApi`, `MailRules`, `UnsentMail`, `MailSettingsRules`) ; les destinataires : `app/src/main/java/fr/qwartz/mika/data/moi/contacts/RecipientSuggester.kt` |
| Avec Teams | « Où elle en est » (ADR 0306) et « Corriger » (ADR 0307) : `docs/teams.md` |
| Protocole | `backend/docs/protocole-moi/mail.md` (§ 3) et ses sous-fiches ; les réglages : `backend/docs/protocole-moi/parametres.md` |
| Le web | `frontend/Web/docs/mail.md` |
| Maquette | `maquette/ecrans/mail.js` ; les destinataires : `maquette/ecrans/contacts.js` |
| Décisions | 0200, 0242, 0243, 0298, 0302, 0306, 0307, 0308 |

## Les règles à ne pas casser

- **Une boîte qu'on ne te partage qu'en lecture reste hors de « toutes les réceptions »** ; elle s'ouvre en la
  nommant (ADR 0200).
- **Ton non-lu (le point indigo) reste à part de ce qu'elle en a fait** : en rose (réponse attendue, son brouillon,
  « lu par Mika »), et en gris où en est son tri (`triage`).
- **Ranger se voit aussitôt** (ADR 0302) : une relecture d'ici la réponse ne le défait pas ; refusé, la liste se relit
  et le refus se dit. Une sélection en cours retient le direct, relu dès qu'elle se vide. Sous « Suivis » et « Réponse
  attendue », la vue traverse les dossiers (`spansFolders`) : un mail rangé ailleurs y reste, sa ligne ne part pas.
- **Le mail HTML s'affiche dans une WebView sans script ni réseau** (`/mail/frame`, ADR 0242), qui ne navigue jamais :
  les images distantes restent sous un bandeau, un cadre qui ne se charge pas rend son texte. Un lien web demande
  d'abord, en nommant son hôte réel (`MailFramePage.linkHost` : la forme ASCII d'un nom international, ce qui suit un
  « nom@ ») ; un lien `mailto:` ouvre Écrire ici, ses destinataires, sa copie, son objet et son texte posés
  (`parseMailto`), ou la messagerie de l'appareil si aucune de tes boîtes ne peut envoyer.
- **Un brouillon d'elle part tel qu'il a été lu** (son `digest`) ; « [À COMPLÉTER » bloque l'envoi. Ta réponse
  repartie de son brouillon passe par lui s'il attend encore ; parti, approuvé ou en échec entre-temps, rien ne part et
  l'écran le dit.
- **Le mail commencé ne se perd pas** : une notification touchée ou un partage vers Mika remplacent la pile sans
  demander ; ce qui était écrit attend en mémoire, le temps de la session (`UnsentMails`), et revient à la même
  écriture (même mode, même mail, même brouillon). Effacé à l'envoi, à l'abandon confirmé, à la déconnexion. Android
  tue l'application en arrière-plan : ce qui était écrit revient avec l'état sauvé de l'écran (`SavedMail`), ses
  pièces par l'adresse de leur document (l'accès du sélecteur tient jusqu'au redémarrage).
- **Un envoi garde sa clé tant qu'on ne sait pas s'il est parti** : une coupure, ou une panne du serveur ou d'une
  passerelle (5xx, `MoiError.outcomeUnknown`) ; le redire ne le refait pas. Un refus (4xx) la consomme : neuve. Elle
  suit ce qui part (`SendKey.of`) : retouché, c'est un autre mail, avec sa clé. Envoyer un de ses brouillons (« Ses
  brouillons ») suit la même règle, par son empreinte.
- **Une entrée qui n'est pas une adresse reste tapée, se dit, et rien ne part** (`splitAddresses`) ; les adresses à
  côté deviennent des puces. Au plus 100 adresses par champ, sans coupe du champ qu'on tape.
- **Un ordre de retour ne referme que l'écran où son geste a commencé** ; une écriture quittée avant d'avoir chargé,
  ou « Préremplir » qui répond tard, ne pose rien dans celle ouverte ensuite.

## Lire et ranger

- Le titre est la vue et ouvre une feuille : toutes les réceptions, chaque boîte et ses dossiers, « Ses brouillons »,
  « Régler les boîtes ». Des puces filtrent, la loupe cherche, « Relever maintenant » est dans le menu.
- La suite se lit en fin de liste : jusqu'à une borne, la liste se relit d'un coup depuis le début ; au-delà, la page
  de la première ligne pas encore lue. Un mail rangé entre-temps ne fait rien sauter. Au-delà de la borne, le direct
  relit la tête et garde la suite déjà lue, sans ce qui en est sorti (`headMerged`).
- Dans la corbeille, ni la liseuse ni la sélection n'offrent « Corbeille ».
- « De » montre ce que la boîte annonce pour ce qu'on écrit soi-même (`from`, quelle que soit sa voix ; sinon son
  adresse) ; ce qui part par un brouillon d'elle (le retoucher, ta réponse qui le reprend sans pièce ni copie cachée),
  sa voix (`draftSender` : son `from`, sinon son aperçu).
- **Glisser une ligne** la met à la corbeille (`trash`) là où la sélection la rangerait (ni dans une boîte qu'on te
  partage sans t'en servir, ni dans la Corbeille, ni sur « Envoyés ») ; refusée, elle revient ; « Annuler » la remet
  dans son dossier (`move`).
- Ses pièces : Enregistrer dans Téléchargements/Mika, ou « Ouvrir avec… », depuis le serveur de la session seulement
  (`DownloadStore`).
- Quitter un mail commencé demande confirmation, sauf pendant son envoi : on sort, l'envoi va au bout, son sort se dit
  en toast où qu'on soit.

## Les destinataires proposés (ADR 0298)

- Taper dans À, Cc ou Cci propose **tous tes contacts** (`GET /contacts?q=`), une ligne par adresse ; une adresse
  générique (noreply@, support@…) vient marquée, après les personnes.
- L'annuaire pas branché (503) ou absent d'un serveur d'avant (404) : tes correspondants (`mail/contacts?q=`).
- `RecipientSuggester` et `proposals` (`ContactsRules.kt`) servent aussi aux participants de l'Agenda. « Écrire »
  depuis Contacts ouvre un mail nouveau, son adresse posée (`Route.MailCompose(to, toName)`) ; un lien `mailto:`, ses
  adresses en en-tête (`to`, `cc`), son objet et son texte (`subject`, `body`).
- Les préréglages de Gmail, Microsoft et DavMail coupent « Copier les envois dans Envoyés » : leur serveur le fait.
- « Ton nom » d'une boîte se montre quelle que soit sa voix : ce que tu écris part sous ce nom (`boxShownFields`).

## Ce qui diffère du web

- Comme le web pour la liste, la liseuse, ses brouillons et écrire : `frontend/Web/docs/mail.md`.
- Propre au téléphone : glisser pour la corbeille, la feuille des boîtes sous le titre, les pièces dans
  Téléchargements, le mail commencé qui attend en mémoire, l'hôte d'un lien dit avant le navigateur.
- Les destinataires viennent de tout l'annuaire ; le web les tire encore de tes correspondants du courrier.
- Pas fait : régler « Lu à l'ouverture » (commun à toutes les boîtes, dès l'ouverture par défaut, ADR 0349 ; l'API par
  personne ne le règle pas).
