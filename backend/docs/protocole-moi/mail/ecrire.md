# § 3. Mail : écrire

Les écritures du courrier. À qui est une boîte et ce que chaque partage ouvre : la fiche d'entrée,
`docs/protocole-moi/mail.md`. Une écriture réussie rend `{"ok", "message", "deduped"}`, plus ce que la route
ajoute (§ 1).

| Route | Ce qu'elle fait |
|---|---|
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

## Écrire, répondre, transférer

- **`send`** : `box`, `to`, `cc?`, `bcc?`, `subject`, `body`, `files?`. Il part tout de suite, et elle le sait
  (`email.sent`).
- **`reply`** : `ref`, `to`, `cc?`, `bcc?`, `subject`, `body`, `quote`, `files?`. Depuis la boîte du mail reçu ; à un
  mail parti de ta boîte sans copie reçue (`sent` sans `received`) : 409, on le transfère.
- Une réponse refuse dans le même geste ses brouillons qui attendaient pour ce mail, quel que soit qui répond, et une
  réponse demandée (« Préremplir ») ne se propose plus : rien ne part deux fois. C'est la seule fois où un partage
  touche aux brouillons du propriétaire (ADR 0188).
- **`forward`** : `ref`, `to`, `cc?`, `bcc?`, `subject`, `body?`, `attachments` (ses pièces avec), `files?` (en plus).
- Les trois demandent `servir`. Une boîte qui ne peut pas envoyer (sa connexion pas prête) : 409.
- **Les destinataires** (ADR 0339) : `to`, `cc` et `bcc` séparent leurs adresses par des virgules (une virgule
  entre guillemets fait partie d'un nom). Chacun : 20 000 caractères et 100 adresses au plus, jamais coupé. Une
  entrée qui n'est pas une adresse est refusée en la nommant : 400, `fields: {"to": "pas une adresse : « Paul »"}`.
- Le corps JSON de ces trois routes et de `draft/edit` peut dépasser les 64 Kio d'une écriture ordinaire : il tient
  ses champs pleins même échappés (`\uXXXX`), environ 485 Kio (413 au-delà).
- Le mail part au nom de la boîte (`from` de la boîte, § lire), jamais sous celui de Mika ; la signature de la boîte
  ne s'y ajoute que si elle écrit à ta place (`voice` : `proprietaire`).
- Un destinataire que le serveur d'envoi refuse ne fait pas échouer l'envoi : le mail part pour les autres, la
  réponse le dit dans `message` et le nomme dans `refused` (`[]` sinon), et elle le sait. Une copie cachée refusée
  n'est dite que dans `message`, cette fois-là : ni `refused`, ni les envois, ni sa vie ne la gardent. Tous les
  destinataires visibles (`to`, `cc`) refusés : 409, rien n'est parti, pas même vers les copies cachées.

## Joindre des fichiers (ADR 0214)

- `send`, `reply` et `forward` reçoivent aussi un `multipart/form-data` : les mêmes champs (un booléen vrai vaut `1`,
  `nonce` compris ; une fin de ligne CRLF compte comme le `\n` du JSON), chaque fichier sous `files`.
- Le corps entier tient en 51 Mio (413 au-delà). Un mandataire placé devant le serveur doit laisser passer autant
  (nginx : `client_max_body_size 52m`), sinon il répond lui-même 413, hors JSON.
- Les pièces : 25 Mo chacune, dix, 50 Mo en tout (400, `fields: {"files": "…"}`). Un transfert auquel on ajoute des
  fichiers compte aussi celles qu'il reprend (409) ; sans ajout, il se transfère tel quel.
- Une pièce partie se lit dans le mail envoyé (`…/mail/message`, `…/mail/file`). `bcc` va dans l'enveloppe : ni le
  serveur de Mika ni le journal ne le gardent, seule la copie rangée dans « Envoyés » le porte.

## Ranger

- **`tidy`** : `refs` (100 au plus), `gesture`, `folder?`. Sur le serveur : `read`, `unread`, `archive`, `flag`,
  `unflag`, `trash` ; ou `move` (ADR 0200), vers `folder`, un dossier de leur boîte, pour des mails d'une même boîte
  (400 sinon) → `moved` : ce qui y est déjà y reste.
- Archiver, la corbeille et `move` rangent toute la sélection en une action par boîte ; un refus partiel se dit dans
  `message` (ADR 0302). Tous demandent `servir`.
- **`poll`** : `box`, une boîte que tu peux relever (`servir`). La relève passe sur toutes les boîtes prêtes du
  serveur : une demande suffit. Bornée avec les tests d'une boîte (429, § 1).
- **`images`** : `ref`, `shown`. Les images distantes de cet expéditeur, toujours ou plus jamais, pour tout le
  serveur : réservé à une de ses propriétaires (403). Les autres les chargent cette fois (`…/mail/frame?images=1`).

## Préremplir, décider de ses brouillons (ADR 0191, 0306)

- **`prefill`** : `ref`, `instruction?`. Elle s'y met tout de suite, même endormie, et écrit une réponse dans ses
  brouillons → `{"asked": true, "draft": ""}` ; un brouillon qui attend déjà : `{"draft": "<id>"}` ; une demande en
  cours : `asked` et `already` vrais. Où elle en est : `work`. Demande `preparer`.
- Jamais pour un mail parti de ta boîte (`sent`, même revenu en copie) : 409, on y répond soi-même.
- **`draft/send`** : `id`, `seen` (le `digest` de son aperçu) : l'envoyer tel qu'il a été lu. Un `[À COMPLÉTER` le
  bloque.
- **`draft/edit`** : `id`, `to`, `cc?`, `subject`, `body`, `quote`. Ta version remplace la sienne (la sienne est
  gardée : elle apprendra).
- **`draft/refuse`** : `id`, `note?`. Il ne partira pas ; elle le saura.
- **`draft/redo`** : `id`, `instruction`. Le refuser, et qu'elle en écrive un autre.
- Ces quatre gestes sont à son propriétaire seulement : 403 par un partage, 404 pour un brouillon inconnu.
