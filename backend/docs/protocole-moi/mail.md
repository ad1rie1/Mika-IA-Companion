# § 3. Mail

Tes boîtes, leurs dossiers et leurs messages, ce que Mika en a fait, ses brouillons à décider, tes envois et tes
correspondants ; écrire, répondre, transférer, ranger, lui demander une réponse. Le code fait foi dans
`app/domains/mail/api.py` ; régler une boîte est au § 7 (`docs/protocole-moi/parametres.md`) ; ce que le moteur en
fait : `docs/moteur/plugins/email.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/mail/boxes` | tes boîtes, leurs dossiers et leurs compteurs |
| `GET /api/moi/mail/messages` | une page de messages, filtrée |
| `GET /api/moi/mail/message` | un mail entier |
| `GET /api/moi/mail/work` | où elle en est d'une réponse à ce mail |
| `GET /api/moi/mail/frame` | le HTML d'un mail, dans son document isolé |
| `GET /api/moi/mail/file` | une pièce jointe, en téléchargement |
| `GET /api/moi/mail/drafts` | ses brouillons dans tes boîtes |
| `GET /api/moi/mail/sent` | ce qui est parti de tes boîtes |
| `GET /api/moi/mail/contacts` | tes correspondants, pour proposer des destinataires |
| `POST /api/moi/mail/send` | un mail nouveau |
| `POST /api/moi/mail/reply` | une réponse |
| `POST /api/moi/mail/forward` | un transfert |
| `POST /api/moi/mail/tidy` | ranger des mails sur le serveur |
| `POST /api/moi/mail/prefill` | « Préremplir avec Mika » |
| `POST /api/moi/mail/draft/send` | envoyer un de ses brouillons tel qu'il a été lu |
| `POST /api/moi/mail/draft/edit` | le retoucher |
| `POST /api/moi/mail/draft/refuse` | le refuser |
| `POST /api/moi/mail/draft/redo` | le refuser, et qu'elle en écrive un autre |
| `POST /api/moi/mail/images` | les images distantes d'un expéditeur : toujours, ou plus |
| `POST /api/moi/mail/poll` | relever sans attendre |

| Sous-fiche | Ce qu'on y trouve |
|---|---|
| `docs/protocole-moi/mail/lire.md` | les `GET` : boîtes, messages, le mail entier, son HTML et ses pièces, brouillons, envois, correspondants |
| `docs/protocole-moi/mail/ecrire.md` | les `POST` : écrire, répondre, transférer, ranger, préremplir, décider de ses brouillons, joindre des fichiers |

## À qui est une boîte (ADR 0185, 0188, 0200)

- Une boîte est à toi quand elle est à ton nom (`personne:<clé>`), ou « à toi » et que tu es une de ses
  propriétaires ; celles de Mika restent à la console. Une boîte qu'on te partage (§ 9) s'y ajoute, à son niveau.
- Un mail (`ref` : `boîte:Message-ID`, ou la référence de l'adaptateur), un brouillon, un envoi sont à la boîte
  qu'ils désignent : hors de tes boîtes, rien n'existe (404).
- Un partage `lire` lit ; `preparer` ouvre aussi « Préremplir » ; `servir`, aussi écrire, répondre, transférer,
  ranger, relever, joindre. En dessous : 403, qui dit ce que ton partage ouvre. Décider de ses brouillons et régler
  la boîte restent à son propriétaire (403).
- Une boîte qu'on ne te partage qu'en lecture n'entre dans aucune vue commune (`messages`, `sent`, `contacts` sans
  `box`, ni `counts`) : elle se lit en la nommant (`box`). Ses brouillons, `her.draft`, `her.asked` et `work` y
  restent vides : les réponses en préparation sont l'affaire de son propriétaire.
- Le courrier pas branché : 503.

## Où elle en est : `work` (ADR 0306)

- Dans le mail entier (`GET …/mail/message`, au premier niveau), dans `GET …/mail/work` et dans le fil d'une
  conversation Teams (§ 4) : une réponse qu'elle y prépare, demandée ou d'elle-même.
- `{"step", "label", "since", "started"}`, sinon `null`. `step` : `waiting` (demandée, pas encore commencée),
  `thinking` (elle compose) ou `tool` (un de ses outils tourne ; `label` : son libellé, « Relire une de tes
  conversations Teams »). `since` : le début de l'étape ; `started` : celui du travail (pour `waiting`, la demande).
- Rien n'en est gardé : chaque étape qui commence est poussée (`mail.work`, `teams.work`, § 2 bis) ; le client relit
  alors `work` et fait courir le chrono entre deux étapes.
