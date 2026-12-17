# Ce que Mika reçoit

Ce que l'extension envoie au plugin Teams de Mika : les messages neufs, entiers, avec leur conversation, leurs
réactions, leurs citations, leurs images, et le profil (et la photo) de leurs auteurs. Comment elle les capte :
`docs/capter.md`.

| | |
|---|---|
| Ce qui part, sous quelle forme | `lib/signals.js` (le tri, les lots et leurs bornes) |
| La reconnaissance | `lib/extract.js` (le message, ses réactions, sa citation, ses images, les profils) |
| La file et les envois | `background.js` |
| Le serveur | `backend/src/mika/app/domains/teams/desk.py` ; ce qu'il en fait : `backend/docs/moteur/plugins/teams.md` |
| Décisions | 0069, 0251, 0258, 0298, 0300, 0305 |

| Route | Ce qu'elle fait |
|---|---|
| `POST /api/teams/inbox` | un lot de messages, leurs conversations et les profils de leurs auteurs |
| `POST /api/teams/image` | une image d'un message (ADR 0258) |
| `POST /api/teams/photo` | la photo de profil d'une personne (ADR 0300) |

Sous la clé du compte (`Authorization: Bearer mtk_…`), depuis l'extension, jamais une page web. Le serveur répond 401
à une clé refusée (429 après trop d'échecs d'une adresse), 403 si Teams est coupé chez lui, 400 à un corps illisible,
413 à un corps trop grand, 429 au-delà de sa cadence, 404 sans plugin Teams.

## Les règles à ne pas casser

- **Seulement ce qui est neuf** : rien d'avant l'installation, ni de plus de 24 heures (le navigateur fermé la nuit
  rattrape au matin) ; seul « Charger tout l'historique » envoie le passé (`docs/capter.md`). « Repartir de
  maintenant » oublie ce qui attend et ignore tout ce qui précède.
- **En pause, rien n'est mis de côté** : un message **écrit** pendant la pause ne part jamais, même capté après (chaque
  message est jugé à son heure) ; les noms vus pendant la pause ne sont pas gardés. Les issues de ce qu'elle avait déjà
  écrit sont encore rendues.
- **Une conversation exclue ne quitte jamais le navigateur**, ni ses messages, ni son nom ; ce qui attend est retiré.
  Une ligne de réglage l'exclut par un morceau de son nom ou de son identifiant ; un tête-à-tête, par le nom de la
  personne qu'on y a vue écrire. Tant que des exclusions sont réglées, un message dont on ne sait pas encore nommer la
  conversation attend un moment qu'on l'apprenne.
- **`own` se juge à l'identifiant exact** : l'auteur doit être toi (`8:orgid:<uuid>`), pas seulement le contenir.
- **Un message vu sans sa conversation** (Teams diffuse parfois ainsi un message qu'on vient d'envoyer) n'est ni
  passé ni noté vu : sa version complète passera.
- **Toute coupe de texte passe par `lib/text.js`** : jamais une moitié d'emoji (une seule faisait refuser un lot).

## Un lot : `POST /api/teams/inbox`

`{self, conversations, messages, profiles?, history?}` : `self`, ton identifiant ; une conversation `{id, title,
kind}` (`kind` : `dm`, `group`, `channel`, `meeting`, `other`) ; `history: true` pour un paquet de l'historique.

- Un message : `id`, `conv`, `author`, `author_id`, `time`, `text` (entier, borné), `own` (c'est **ton** message : les
  tiens partent aussi, Mika a besoin des deux voix et voit ainsi qu'une réponse préparée est partie), `mentions_me` ;
  et s'il y a lieu `deleted: true` (texte vide), `images` (leur nombre), `reactions`, `quote`.
- Un message modifié repart sous le même identifiant ; supprimé, il part comme une suppression et plus aucun de ses
  textes ne repart. Les doublons se jugent par version (`docs/capter.md`).
- Le texte est celui du HTML de Teams : une réponse citée sur une ligne (« … »), un tableau en lignes aux cellules
  séparées par « | », un emoji en caractère, une image en « [image] », une pièce jointe en « [pièce jointe : nom] »
  (« [attachment: name] » si Mika parle anglais : traduit au départ, car la version d'un message se calcule sur le
  texte français, et changer de langue ne doit pas le renvoyer).
- Les lots sont bornés (messages, conversations, octets en UTF-8) ; un 413 les fait recouper. Un identifiant d'une
  forme que le serveur refuse est écarté avant de partir ; un message illisible pour lui est écarté seul.
- Mika injoignable : nouvel essai de plus en plus espacé (`Retry-After` suivi). Un même lot refusé plusieurs fois de
  suite par la même erreur 5xx est écarté et noté, pour ne pas bloquer la file.
- Réponse : `{"ok": true, "accepted", "known", "twins", "dropped"}`, et `profiles` si le lot en portait.

## Les réactions (ADR 0300)

`reactions: [{key, count, mine, by}]` : la clé de Teams (`like`, `heart`, `1f44f_clappinghands`…), combien l'ont
posée, si c'est la tienne, les premiers à l'avoir posée (`by` borné, `count` entier). Lues dans
`properties.emotions`, à défaut le seul compte (`annotationsSummary.emotions`). Une source qui n'en dit rien n'envoie
pas `reactions` ; `[]` dit qu'il n'y en a plus. Des réactions qui changent font repartir le message, sous le même
identifiant : Mika met les siennes à jour sans en faire un message neuf.

## Les citations reçues (ADR 0305)

Une réponse qui cite un message (le bloc `<blockquote itemtype="http://schema.skype.com/Reply">` devant son texte)
part avec `quote: {message, author_id, author, at, preview}`, et son texte ne la reprend plus. Lue par `X.quoteIn`,
vérifiée par `MikaTeamsText.quoteOf`, revérifiée par le relais ; illisible, elle reste dans le texte, en ligne.

## Les images (ADR 0258)

- Seulement celles du service d'images de Teams (`https://….asm.skype.com/v1/objects/<id>/views/…`), avec leur rang
  parmi les « [image] » du texte : aucune autre adresse n'est jamais ouverte. Le message part avec leur nombre, et
  Mika l'attend le temps de les regarder.
- La page les télécharge par leur vue d'origine (`imgo`), avec les cookies du navigateur ; PNG, JPEG, GIF ou WebP, de
  taille bornée. Le service les trie comme leur message (exclusions, pauses, fenêtre de 24 h).
- `POST /api/teams/image` `{conv, id, image, position, type, data}` (`data` en base64), une fois le message chez
  Mika : 202 (gardée), 404 (son message n'y est pas encore : retentée un peu plus tard), 400 (pas une image de ce
  type). L'historique envoie les images de chaque paquet juste après lui : Mika les garde toutes, et ne regarde
  d'elle-même que celles d'un message de moins de 24 h (ADR 0323).

## Les profils et leurs photos (ADR 0298, 0300)

- Teams garde dans le navigateur le profil des personnes croisées (la base `Teams:profiles`). Chaque lot porte, dans
  `profiles`, celui des auteurs et des mentionnés de ses messages : `{id, name, email, title, company, department,
  tenant, phones, avatar}`. `email` : l'e-mail, ou l'identifiant de connexion s'il en a la forme, jamais celui d'un
  invité (`…#ext#@…`) ; `avatar` : l'empreinte de sa photo (`avatarETag`), s'il en a une.
- Un profil ne part qu'avec un message qui part lui-même, et une fois tant qu'il ne change pas ; un profil qui n'a pas
  tenu dans un lot n'est pas marqué parti. Mika en tire son annuaire.
- **Sa photo** : quand un profil vient de partir et pas encore l'empreinte de sa photo, le service la demande à
  l'onglet, qui la télécharge par l'adresse que Teams donne à ses avatars (sa base lue sur un avatar déjà affiché :
  `lib/page.js`, `avatarBase`, `photoUrl`) ; 64 px, JPEG, PNG ou WebP.
- `POST /api/teams/photo` `{person, etag, type, data}`, seulement à la demande, hors pause : 202, 404 (une personne que
  Mika ne connaît pas, ou une autre empreinte) et 400 la règlent pour cette empreinte ; une coupure, un 403, un 429 ou
  un 5xx la font redemander. Charger l'historique les renvoie toutes. Les photos de groupe ne partent pas.
