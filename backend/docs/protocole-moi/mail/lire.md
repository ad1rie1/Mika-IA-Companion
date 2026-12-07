# § 3. Mail : lire

Les lectures du courrier. À qui est une boîte, ce que chaque partage ouvre et le champ `work` : la fiche d'entrée,
`docs/protocole-moi/mail.md`.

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

## `GET /api/moi/mail/boxes`

```json
{"plugged": true, "read_on_open": "3s", "microsoft_app": true,
 "boxes": [{"key": "pro", "name": "Atelier", "address": "atelier@example.test", "level": "proprietaire",
            "ready": true, "can_send": true, "enabled": true, "voice": "elle", "signature": "",
            "from": {"name": "Adrien Dupont", "address": "atelier@example.test"},
            "last_poll": 1790790000000, "error": "", "missing_folders": [], "drafts_waiting": 1, "owner_name": "",
            "common": false,
            "folders": [{"name": "INBOX", "label": "Réception", "role": "inbox", "polled": true, "total": 12,
                         "unseen": 3, "error": "", "given_up": 0}]}]}
```

- `read_on_open` : quand un mail ouvert devient lu (`jamais`, `aussitot`, `3s`, `10s`, ADR 0175 ; `aussitot` par
  défaut, ADR 0349) ; le client pose lui-même le geste `read`. `microsoft_app` : le serveur a une application Microsoft (ADR 0238), une boîte Microsoft
  s'ajoute sans `oauth_client_id`.
- `level` : `proprietaire`, ou le niveau d'un partage (`lire`, `preparer`, `servir`), avec le nom de son propriétaire
  (`owner_name`, vide pour une boîte à toi). `common` : une boîte « à toi », commune à ses propriétaires (elle ne se
  leur partage pas, § 9). `voice` : comment elle y écrit (`elle`, `assistante`, `proprietaire`). `drafts_waiting` :
  0 en lecture seule. `polled` : un dossier qu'elle relève.
- `from` : le « De » de ce qu'on écrit soi-même depuis cette boîte (ADR 0339), quelle que soit `voice` — le nom réglé
  pour la boîte (`name` vide : l'adresse seule). Ses brouillons à elle montrent le leur (leur `from`).
- `last_poll` : son dernier rangement, par le direct ou par sa relève. `error` : la panne du direct pour une boîte
  qu'il observe, sinon celle de sa relève ; une connexion coupée qui se refait n'en est pas une. Un dossier relevé
  en panne ou disparu y est nommé, tant qu'il le reste : les autres se relèvent quand même (ADR 0339).
- `missing_folders` : les dossiers relevés que le serveur n'a plus (supprimés ou renommés ailleurs). Le `error` d'un
  dossier dit ce qui l'empêche d'être relu (absent, ou refusé à l'ouverture) ; vide, il va bien. `given_up` : les
  mails que le serveur a refusé de rendre à chaque essai, abandonnés (ADR 0339).

## `GET /api/moi/mail/messages`

`?box=&folder=&q=&state=&page=&size=` → `{"total", "page", "size", "items"}`.

- `box` vide : toutes tes boîtes, sauf celles qu'on ne te partage qu'en lecture ; `folder` vide : tous ; `q` : le
  texte cherché ; `size` : 100 au plus.
- `state` : vide, `unread`, `flagged`, `noticed` (ceux qu'elle a remarqués) ou `needs_reply` (ceux qu'elle juge
  appeler une réponse et que personne n'a encore lus, ni elle, ni toi, ni un autre client : seule la liste le dit,
  ni `her.read` ni `seen`). Autre chose : 400.

```json
{"ref": "pro:<projet@example.test>", "box": "pro", "folder": "INBOX",
 "from": {"name": "Léa Martin", "address": "lea@example.test"}, "to": [{"name": "", "address": "…"}],
 "subject": "…", "snippet": "…", "date": 1790790060000, "seen": false, "flagged": false,
 "answered": false, "attachments": 1, "html": true, "bulk": false,
 "her": {"noticed": true, "important": true, "needs_reply": true, "read": false, "how": "",
         "draft": "", "asked": false, "alert": false, "filed": ""},
 "triage": "read"}
```

- `seen` est ton non-lu : le drapeau du serveur. `her` (`null` : rien) dit ce qu'elle en a fait, à part : remarqué,
  important, réponse attendue, lu de son côté (`read`, `how`), un brouillon qui attend (`draft`), une réponse
  demandée (`asked`), et ce que les consignes de tri de la boîte en ont fait (ADR 0243) : `alert` (te prévenir),
  `filed` (le dossier où elles l'ont rangé, tant qu'il y est ; vide sinon).
- `triage` (ADR 0240) : `read` (le modèle l'a lu), `guessed` (le repli seul : son importance devinée, jamais une
  réponse attendue), `bulk` (un envoi en masse, jamais montré au modèle), `waiting` (relevé, pas encore trié : au
  relevé suivant) ; vide sinon (un dossier qu'elle ne relève pas, un mail d'avant sa boîte).

## `GET /api/moi/mail/message?ref=`

Le mail entier : les champs d'une ligne, plus

- `cc`, `reply_to`, `in_reply_to`, `body` (le texte) ; `complete` faux : la copie gardée n'en est qu'une partie, rendue
  telle quelle parce que le serveur n'a pas répondu ;
- `sent` (parti de ta boîte : un envoi qu'elle sait, ou rangé dans « Envoyés ») et `received` (une copie reçue
  ailleurs, en copie à soi : on y répond) ;
- `attachments` (`[{"part": "0", "name", "mime", "size"}]`) ;
- `images` (`{"remote", "shown"}`) : des images distantes, et si elles se montrent d'office pour cet expéditeur — la
  liste du serveur, qui ne vaut que pour une de ses propriétaires (`owner` de `GET /api/moi`) ;
- `her.summary` (ce qu'elle en a retenu) et, au premier niveau, `work` (la fiche d'entrée).

Un mail que la boîte n'a plus : 404 ; un serveur muet sans copie gardée : 502.

## `GET /api/moi/mail/work?ref=`

`{"work", "asked", "draft"}` (`draft` : son brouillon qui attend, dès qu'il est arrivé ; `""` sinon) : ce qu'on relit
quand `mail.work` le nomme (§ 2 bis), sans relire le mail ni joindre son serveur.

## `GET /api/moi/mail/frame?ref=[&images=1]`

- Le HTML du mail, purgé, dans son document isolé (ADR 0169), à poser dans un
  `<iframe sandbox="allow-popups allow-popups-to-escape-sandbox allow-same-origin">`.
- Sa politique (`Content-Security-Policy`) ne laisse rien s'exécuter ni se charger du dehors, et ne se laisse poser
  que par les origines du client.
- Ses images distantes avec `images=1` (cette fois), ou d'office (`images.shown`). Un mail sans HTML : 404.

## `GET /api/moi/mail/file?ref=&part=`

Une pièce jointe (`part` : son numéro dans `attachments`), toujours en téléchargement (`attachment`, `nosniff`, bac à
sable), sous une sorte sûre seulement. Inconnue, ou plus sur le serveur : 404 ; un serveur muet : 502.

## `GET /api/moi/mail/drafts`

`{"items"}` : ses brouillons dans tes boîtes (ADR 0191), et dans celles qu'on te partage pour préparer ou t'en servir,
le plus récent d'abord.

```json
{"id": "d1", "box": "pro", "state": "attend", "at": 1790790000000, "decided_at": 0, "by": "",
 "note": "", "in_reply_to": "pro:<projet@example.test>", "asked": false, "voice": "elle",
 "decides": true, "original": {"subject": "Maquettes du projet", "from": "Léa Martin"},
 "from": {"name": "Mika", "address": "atelier@example.test"},
 "to": "lea@example.test", "to_people": [{"name": "Léa Martin", "address": "lea@example.test"}],
 "cc": "", "subject": "Re: Maquettes", "body": "…", "quote": true, "edited": false, "to_fill": false,
 "preview": {"sender": "…", "to": "…", "cc": "", "subject": "…", "text": "…", "digest": "…", "blocked": ""}}
```

- `state` : `attend` (ta décision), `approuve`, `parti`, `refuse`, `echec`. `decides` faux : une boîte qu'on te
  partage, son propriétaire décide. `asked` : on le lui avait demandé (sinon, d'elle-même).
- `note` : ce qu'a dit qui a décidé, sur une boîte à toi seulement (celle d'un refus par son propriétaire ne se lit
  pas par un partage).
- `from` : son « De » tel qu'il partira (dans la voix de la boîte), de la forme de `box.from` ; `null` : un
  brouillon qui n'est plus gardé.
- `to` est le texte qu'on retouche ; `to_people`, ses destinataires à leur nom quand la boîte les connaît.
  `original` : le mail auquel il répond (`null` : un mail nouveau, ou plus dans la boîte). `to_fill` : il reste un
  `[À COMPLÉTER`.
- `preview`, seulement quand il attend, est exactement ce qui partira ; son `digest` se renvoie pour l'envoyer tel
  qu'il a été lu ; `blocked` dit pourquoi il ne peut pas partir tel quel ; son `sender` se lit tel quel (le nom
  décodé, « Nom <adresse> »).

## `GET /api/moi/mail/sent[?box=]`

`{"items"}` : ce qui est parti de tes boîtes, le plus récent d'abord — `ref`, `box`, `to`, `cc` (des personnes,
`{"name", "address"}`, à leur nom quand la boîte le connaît), `subject`, `snippet`, `date`, `by` (vide : elle, après
un accord), `draft`, `attachments` (combien), `refused` (ses destinataires visibles que le serveur d'envoi a
refusés : il ne leur est pas parvenu ; une copie cachée refusée n'y est jamais, ADR 0339).

## `GET /api/moi/mail/contacts?q=[&box=&size=]`

`{"items"}` : les correspondants du courrier relevé, pour proposer des destinataires — `address`, `name`, `received`,
`sent`, `last`. Un correspondant de plusieurs boîtes est une seule ligne : ses mails comptés dans toutes, son dernier
échange, le premier nom connu. L'annuaire entier : § 12.
