# Ce que Mika écrit

Comment ce que Mika écrit dans Teams arrive à l'extension et part : la connexion en direct, le relevé de sa boîte
d'envoi, le brouillon placé ou le message envoyé, l'issue rendue. Comment la page pose un texte ou rejoue un envoi :
`docs/capter.md`.

| | |
|---|---|
| La boîte d'envoi vue d'ici | `lib/outbox.js` (les éléments, les marques, les issues) |
| La connexion, le relevé, la réclamation | `background.js` |
| Les trois voies d'envoi | `page/capture.js` ; ce qui se calcule sans la page : `lib/page.js` |
| Le serveur | `backend/src/mika/adapters/web/doors.py` (`/api/teams/live`), `backend/src/mika/app/domains/teams/desk.py` |
| Décisions | 0069, 0132, 0251, 0301, 0305, 0308 |

| Route | Ce qu'elle fait |
|---|---|
| `/api/teams/live` (WebSocket) | la boîte d'envoi, poussée dès qu'elle change |
| `GET /api/teams/outbox` | relever la boîte d'envoi : le filet |
| `POST /api/teams/outbox/<id>` | rendre une issue : `sending`, `placed`, `sent` ou `failed` |

## Les règles à ne pas casser

- **Un geste irréversible n'est jamais refait** : un placement, une réclamation ou un envoi est marqué avant d'être
  fait (`box.marks`, qui survit à l'arrêt du service et à une liste du serveur en retard).
- **Une issue n'est dite que si elle est sûre** ; une issue douteuse n'est ni dite ni retentée, Mika la tranche.
- **Un message à envoyer est d'abord réclamé** (`sending`) : un seul navigateur l'obtient, une seule fois ; après un
  409, il n'est jamais envoyé d'ici.
- **Jamais deux envois** : on ne passe à la voie suivante que sur un « rien n'est parti » sûr.
- **L'extension ne décide rien** : le mode et la signature se règlent chez Mika, le texte se pose tel qu'il arrive.
  Elle ne change jamais de conversation d'elle-même, et refuse d'écrire dans une conversation exclue (revérifié juste
  avant de placer ou d'envoyer).

## La connexion en direct (ADR 0251, 0308)

- Tant qu'un onglet Teams est ouvert, le service tient une WebSocket sur `/api/teams/live`. Il se présente aussitôt
  par un message `hello`, sa clé dans `key` (jamais dans l'adresse). Admis comme un relevé (la clé, l'état de Teams et
  du compte, la cadence), il reçoit la trame `outbox` tout de suite puis à chaque changement, et `ping` quand rien ne
  change (les deux trames : `README.md`, « La connexion en direct »).
- Ce qu'il envoie ensuite (ses signes de vie, qui gardent aussi le service éveillé) est lu et ignoré ; les issues
  restent en HTTP.
- Coupée, la connexion reprend de plus en plus espacée ; le délai ne se remet à zéro qu'à la première boîte reçue :
  Mika accepte chaque connexion avant de la refuser, une ouverture ne prouve rien.
- Fermetures : 4400 (rien de lisible), 4401 (clé refusée, ou retirée en route), 4403 (une page web, Teams ou ce compte
  coupés), 4404 (pas de Teams), 4408 (pas présentée à temps), 4409 (remplacée par une connexion plus récente de la
  même clé), 4429 (trop d'échecs, ou trop de connexions pas encore présentées, de cette adresse). Après 4401, 4403,
  4404 ou 4409, l'extension n'y revient qu'une minute plus tard.
- Le relevé (`GET /api/teams/outbox`) continue à intervalle régulier et juste après chaque envoi.
- La trame et le relevé disent aussi la langue de Mika (`language`) : l'extension prend la sienne là (`README.md`).

## Un élément de la boîte

`{id, conversation, title, kind, mode, status, text, created_at, expires_at, quote}` ; `mode` : `draft` ou `send` ;
`status` : `queued` ou `placed`.

- **`draft`**, un brouillon (le mode par défaut chez Mika) : c'est toi qui l'envoies. Une notification dit « Mika a
  préparé une réponse pour Alice » ; un clic ouvre l'onglet Teams sur la conversation (un canal ou une réunion n'ont
  pas de lien direct). Quand cette conversation est ouverte, l'onglet visible, la zone de saisie vide et que tu
  n'écris pas ailleurs, le texte s'y place, une fois dans ce navigateur, même effacé ; passé son échéance, plus rien.
- **`send`** (tu as approuvé chez elle, ou elle est autonome) : réclamé, puis envoyé seul, par la première voie qui
  s'offre.
- La fenêtre de l'extension montre ce qui attend (« Ouvrir dans Teams ») et les dernières issues, en extrait.

## Les trois voies d'envoi (ADR 0301)

Toutes avec le même identifiant client, tiré de celui de l'élément : Teams reconnaît un message à lui.

1. **Le worker de Teams**, pour un tête-à-tête (`…@unq.gbl.spaces`) ou un groupe (`…@thread.v2`), pas un canal ni une
   réunion : la conversation n'a pas besoin d'être ouverte. L'extension rejoue la commande `autoSendMessage` d'après
   un **modèle** appris lors d'un vrai envoi de la page ; le worker envoie avec sa propre connexion, aucun jeton n'est
   lu ni touché. Il faut qu'un message soit parti une fois de la page depuis l'installation.
2. **Le service de chat**, avec l'authentification que le client Teams utilise pour ses requêtes, vue sur un hôte de
   Teams et gardée dans la mémoire de l'onglet (jamais transmise ni journalisée) ; aujourd'hui presque jamais vue.
3. **La zone de saisie** de la conversation ouverte : le texte y est placé puis envoyé.

On passe à la voie suivante sur une erreur explicite du worker (l'élément ne repasse plus par lui dans cet onglet) ou
un 401 ou 403 du service de chat. Une conversation pas ouverte, quand il ne reste que la zone : « rien n'a commencé ».

## Les issues : `POST /api/teams/outbox/<id>`

`{result, reason?, message_id?, text?}` : `sending` (la réclamation), `placed` (un brouillon posé), `sent` (avec
l'identifiant du message et son texte), `failed` (avec sa raison, écrite dans la langue de Mika : elle la lira).

| Ce qui s'est passé | L'issue |
|---|---|
| le worker répond `success` sans erreur, le service de chat 2xx, ou la zone de saisie se vide après « Envoyer » | **envoyé** |
| le service refuse le message (une 4xx autre que 408 et 429), la conversation est exclue, ou l'échéance passe avant tout début d'envoi | **échec** |
| pas d'onglet Teams, onglet sans le script, page qui n'a pas pris la demande, conversation pas ouverte, zone occupée | **rien n'a commencé** : la réclamation reste ici, on réessaie bientôt, puis au relevé suivant |
| le worker muet, ou qui répond erreurs **et** résultat ; un 5xx, 408, 429, une coupure, trop long ; le texte resté dans la zone ; l'onglet fermé ou muet après avoir pris la demande ; le service arrêté au milieu | **douteux** : ni dit, ni **jamais** retenté ; noté « issue incertaine » |

- Mika tranche un douteux : « envoyé » si ton message apparaît dans la conversation, « échec incertain » à l'échéance.
- Les issues partent avant chaque relevé, même en pause (pas après une clé refusée), et restent gardées tant que Mika
  ne les a pas reçues, même quand elle ne liste plus l'élément. 404 ou 409 : oubliée ici ; une autre 4xx (hors 401,
  403, 408, 429) est redite de plus en plus espacée, puis abandonnée et notée au journal.

## La citation (ADR 0305)

`quote` : `{"message", "author_id", "author", "at", "preview"}` (le message cité, son auteur, l'heure en ms, un
extrait), ou `null`. Mika l'y met dans un groupe, et dans un tête-à-tête si d'autres messages ont suivi. Vérifiée par
le service (`MikaTeamsText.quoteOf`), revérifiée par le relais, elle part comme Teams l'écrit : un bloc
`<blockquote itemtype="http://schema.skype.com/Reply" itemid="<message>">` avant le texte (`P.quoteHtml`) et, par le
worker, l'entrée `computed.quotedMessages`. Par la zone de saisie, le message part sans citation. Un envoi de la page
qui cite n'est jamais pris pour modèle.
