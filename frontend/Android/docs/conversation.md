# La conversation

Le chat avec Mika, l'écran d'accueil de l'app : le fil, le champ, ce qui attend ta décision au-dessus du champ, les
fichiers échangés, la recherche et, pour une opératrice, le mode pro et ses fils de travail. « Ce qu'elle fait »
s'ouvre depuis sa barre.

| | |
|---|---|
| L'écran | `app/src/main/java/fr/qwartz/mika/ui/chat/` (`ChatScreen`, `ChatViewModel`, `ChatParts`, `ChatItems`) |
| Le fil, sans écran | `app/src/main/java/fr/qwartz/mika/data/chat/` (`ChatSync`, `ChatEngine`, `ChatRepository`, `Strands`) ; la base Room : `app/src/main/java/fr/qwartz/mika/data/db/` |
| La socket | `app/src/main/java/fr/qwartz/mika/data/net/` (`MikaSocket`, `FrameCodec`, `MikaProtocol`) |
| Les accords | `app/src/main/java/fr/qwartz/mika/data/approvals/` (`Approvals`) ; `ChatTray` et `ApprovalCards` dans `ui/chat` |
| Les fichiers | `app/src/main/java/fr/qwartz/mika/data/files/`, `app/src/main/java/fr/qwartz/mika/share/`, `app/src/main/java/fr/qwartz/mika/ui/viewer/` |
| « Ce qu'elle fait » | `app/src/main/java/fr/qwartz/mika/ui/mind/`, `app/src/main/java/fr/qwartz/mika/data/mind/` |
| Protocole | `backend/docs/protocole-chat.md` ; les trames : `backend/docs/protocole-chat/client.md`, `backend/docs/protocole-chat/serveur.md`, `backend/docs/protocole-chat/serveur/travail.md` ; les fichiers : `backend/docs/protocole-chat/fichiers.md` |
| Maquette | `maquette/ecrans/chat.js` |
| Décisions | 0062, 0064, 0112, 0113, 0116, 0164, 0170, 0191, 0196, 0215, 0235 |

## Les règles à ne pas casser

- **Le fil et la socket sont des portages du client web** : `ChatSync` (la fusion du fil) vient de
  `frontend/Web/src/ui/chatSync.ts`, `MikaSocket` (reconnexion, battement, file d'envoi) de
  `frontend/Web/src/network/WebSocketClient.ts`. Un changement de leur comportement se fait des deux côtés.
- **Seul le bouton décide** : un « oui » tapé ne vaut jamais accord. Une carte montre exactement ce qui partira, en
  texte brut, et la décision part avec l'empreinte (`digest`) de la carte montrée. « Accepter » s'éteint sur une
  carte bloquée (la raison est dite), expirée, incomplète, hors ligne ou déjà décidée ; rien ne se met en file.
- **Un brouillon de mail ou une réponse Teams se décide là où il partira** (ADR 0191) : au-dessus du champ, ce n'est
  qu'un lien (`Route.MailDraft`, `Route.TeamsThread`), jamais ses boutons ; « Tout accepter » ne le prend jamais.
- **Un message tapé ne se perd pas** : la bulle et la file d'envoi s'écrivent ensemble en base ; il part au retour du
  réseau, même si l'app a été tuée entre-temps. Le brouillon du champ (texte et fichiers) survit à la fermeture.
- **Une réponse depuis une notification part toujours en message ordinaire**, jamais en mode pro.
- **Les cartes d'outils du mode pro ne se gardent jamais en base** : l'historique n'en garde que la ligne.
- **Une photo réduite perd son EXIF et sa position GPS** : `ImageCompressor` réécrit le JPEG depuis un `Bitmap`.

## Le fil

- Bulles, heures, séparateurs de date, état de chaque message (en attente, envoyé, lu, refusé avec « Réessayer »),
  gras et code mis en forme (`InlineMarkup`), « Mika écrit… ». Les bulles d'une même réponse viennent l'une après
  l'autre (ADR 0112) ; avec la 3D, chacune arrive quand sa bouche commence à la dire (`docs/mika-dans-le-chat.md`).
- Sous une réponse qui n'est pas venue (`no_reply`, `too_late`), « Le lui redemander » renvoie le même texte et les
  mêmes fichiers en nouveau message ; la bulle d'origine reste.
- La barre du haut : ☰ (le tiroir ; hors du chat, un point rose y dit qu'un accord attend ou qu'elle a écrit depuis
  ton dernier lu, `ChatCue`), son visage (quand sa fenêtre est rangée ou absente, `docs/mika-dans-le-chat.md`) et sa
  ligne d'état (`StatusLine`, qui ouvre « Ce qu'elle fait »), la loupe, ⋮ (Ce qu'elle fait, Fichiers échangés,
  Paramètres ; en mode pro, d'abord les fils de travail).
- Pour une opératrice, 👍/👎 sous ses réponses et ce qu'elle aurait dû dire (ADR 0113).

## Ses notes de carte (ADR 0196)

- `look`, `map`, `trip`, gardées avec le message (la colonne `notes`) : sous sa dernière bulle, chacune devient la
  miniature de la Carte (`MapNoteCard`), qui attend que la bulle soit dite ; un toucher l'ouvre dans la Carte (le
  voyage, Itinéraire pour un trajet, Explorer pour des lieux). `MapNotes` les valide.
- Une sorte inconnue s'ignore, une note vidée (un regard oublié, un voyage supprimé) ne montre rien, leur nombre par
  message est borné. Un voyage que la note dit changé depuis sa lecture se relit. Les miniatures :
  `docs/carte-maplibre.md`.
- La bulle 📍 n'en est pas une (`LookedNote`) : `docs/position-et-messages.md`.
- Ses notes du coffre (`vault`, `vault_code`, ADR 0329) : une ligne rose au-dessus de sa bulle, la carte « mot de
  passe » ou celle du code 2FA sous sa dernière bulle, lues à ta session (une carte de 24 h qu'on te tend arrive
  ainsi) ; révéler et copier demandent l'empreinte, comme « Faire passer » et « Partager durablement » sur une carte
  d'accord du coffre. La note ne garde que le nom et la référence : `docs/coffre.md`.

## Le mode pro (ADR 0116), pour une opératrice

- La pastille « Pro » du champ (retenue sur le téléphone) envoie en mode pro (`chat.mode`). Ses outils en direct
  (trames `tool`) tiennent dans une carte qui se replie au-dessus de la réponse, une seule bulle en Markdown
  (`ProMarkdown`).
- Pastille allumée, le travail prend l'écran : Mika quitte le fond, réponses et cartes prennent toute la largeur.

## Les fils de travail (ADR 0164)

- Pastille allumée, la conversation devient un client à plusieurs fils, chacun son contexte : Mika n'y relit que les
  messages du fil, sous son titre et sa description. Le fil avec elle est caché ; pastille éteinte, il revient.
- La barre au-dessus du fil dit le fil ouvert (toucher son nom le règle) ; « Fils » ouvre la liste (archivés à part),
  « Nouveau » un fil neuf. Le fil ouvert est retenu sur le téléphone.
- Les commandes du champ (`Strands.parse`) : `/clear` ou `/nouveau` (un fil neuf, rien d'effacé), `/renommer`,
  `/description`, `/archiver`, `/desarchiver`, `/aide` ; `//` en tête envoie le message avec un seul `/`.
- Chaque message garde son fil (`chat.strand`) ; un fil dont le serveur a plus de messages les demande
  (`strand_history`). L'écran : `StrandParts`.

## Ce qui attend ta décision (ADR 0064, 0170 ; ADR 0235, point 4)

- Une seule ligne rose au-dessus du champ (`ChatTray`, pur ; dessinée par `ApprovalCards`) : combien d'accords et de
  brouillons, et l'échéance de l'accord le plus proche. Repliée, elle se déplie seule quand un accord arrive pour la
  première fois : une liste redite à la reconnexion ne la rouvre pas.
- Dépliée : les cartes d'accord (« Accepter », « Refuser », le sort dit un instant), puis ses brouillons en liens. Un
  brouillon se reconnaît à la carte (`capability` `email.send` avec `draft`, ou `teams.send`) et aux pastilles
  (`counts.mail`, `counts.teams` de `GET /api/moi`), sans compter deux fois le même ; la ligne relit `mail/drafts` et
  `teams/replies` pour les nommer.
- **« Tout accepter »** (ADR 0170), en mode pro pour une opératrice, au-dessus de deux accords ou plus : chaque accord
  qu'« Accepter » permettrait, un à la fois (chacun attend sa réponse), avec l'empreinte de la carte montrée ; une
  carte changée entre-temps reste à la personne. Jamais une carte du coffre (`vault.*`), du bastion (`bastion.*`) ni du
  navigateur (`browser.*`, ADR 0402) : elles se décident une à une. Une demande du bastion peut proposer « Accorder
  30 min » (`trente`, `docs/serveurs.md`) ; celle du navigateur a ici la carte ordinaire, « Accorder 30 min » est sur
  le web.
- La trame `approvals` est la liste entière et remplace la précédente ; chaque connexion repart d'une liste vide.

## Rechercher (`Route.Search`)

- Le Ctrl K du client web devenu un écran : la loupe du chat (la conversation d'abord) ou « Rechercher partout » du
  tiroir. Des puces (Tout, Conversation, Mail, Teams, Écrans), les résultats groupés et classés (`SearchRules`, pur).
- La conversation : les messages gardés sur ce téléphone, sans accents ni casse, le passage surligné ; pour une
  opératrice, ses fils de travail et leurs messages. Mail (`mail/messages?q=`) et Teams (`teams/conversations?q=`) au
  serveur, après une pause de frappe ; une recherche dépassée s'abandonne.
- Toucher un message ramène au chat (dans son fil en mode pro), qui s'y porte et le surligne ; un mail, une
  discussion, une page s'ouvrent par-dessus la recherche, une rubrique à sa place.

## Les fichiers

- **Envoyer** : Photos, Appareil photo, Fichier. Les bornes d'un message sont celles du serveur (`MikaProtocol`,
  `AttachmentPolicy`) ; une photo trop lourde est réduite en JPEG (`ImagePlan`).
- **« Partager vers Mika »** depuis n'importe quelle application (`ShareActivity`, `ShareParser`) : le texte et les
  fichiers arrivent dans le champ ; partagés sans session, ils attendent la connexion. Le raccourci de conversation :
  `Shortcuts`.
- **Ses fichiers** : une image en vignette (touchée, la visionneuse `ImageViewerScreen`), une puce sinon ;
  « Enregistrer » (dans Téléchargements/Mika, `DownloadStore`) ou « Ouvrir avec… » (`FileActions`).
- **Fichiers échangés** (`Route.Files`, ADR 0215), par ⋮ : les siens et les tiens, **lus dans les messages gardés sur
  ce téléphone** (fils de travail compris), là où le web lit le serveur page par page (ADR 0312) ; « Voir dans la
  conversation » en plus.
- Tes pièces se reprennent par `/files/<id>` comme les siennes : le fil relu leur donne `id`, `url`, `available`
  (`ChatSync`). D'ici là, une pièce envoyée d'ici montre sa copie (« sur ce téléphone seulement ») ; une pièce que le
  serveur ne garde plus dit « plus disponible » (`ExchangedFiles`).

## « Ce qu'elle fait »

- Son humeur, son corps, son estime de soi, ce à quoi elle repense, son rêve, son journal, qui elle est devenue, ce
  qu'elle sait de toi (si ta fiche t'est ouverte), ses promesses, ses besoins, ses projets si tu es propriétaire.
- L'état s'assemble trame après trame (`inner_state_update`, `emotion_update`, l'émotion des `speech` : `MindState`)
  et se garde en base ; l'écran dessine des cartes déjà mises en mots (`MindCards`), et tait celles sans données.
