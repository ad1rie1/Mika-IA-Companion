# Comment elle capte, comment elle écrit

Où l'extension lit les messages dans la page de Teams, comment elle charge l'historique, comment elle reconnaît un
message et ses versions, et comment la page pose un texte ou rejoue un envoi. Ce qui part ensuite :
`docs/recevoir.md`, `docs/ecrire.md`.

| | |
|---|---|
| Dans la page (monde `MAIN`, avant le client Teams) | `page/capture.js`, avec `lib/text.js`, `lib/extract.js`, `lib/page.js` |
| Le relais (monde isolé) | `content/relay.js` |
| Le service | `background.js`, avec `lib/signals.js` (ce qui part) et `lib/outbox.js` (ce qu'elle écrit) |
| Décisions | 0251, 0298, 0300, 0301 |

## Les règles à ne pas casser

- **La page et le relais ne partagent aucun fichier** : Chrome n'injecte un même fichier qu'une fois par cadre, quel
  que soit le monde ; `lib/text.js`, chargé dans la page, n'arrivait jamais au relais, et chaque lot y tombait sans
  bruit. Le relais a sa propre copie de `cut` (`tests/relay.test.js` le garde, et le fait tourner seul).
- **Un message se reconnaît à sa forme**, pas à une adresse (`lib/extract.js`) : un contenu, une date, et un type, un
  auteur ou une conversation, la forme du service de chat depuis Skype. Frappes, activité du fil et appels sont
  écartés.
- **Rien n'est créé ni modifié chez Teams** : les bases IndexedDB s'ouvrent sans version et se referment aussitôt ; le
  HTML se lit sans `DOMParser` et ne s'écrit jamais par `innerHTML` (les Trusted Types de la page les interdisent).
- **Un curseur ne passe jamais devant un lot perdu** : il ne part qu'avec le dernier lot qu'il couvre, et les lots
  partent l'un après l'autre.
- **Tout l'état vit dans `chrome.storage.local`** (`unlimitedStorage`) : un service MV3 peut être arrêté à tout moment.
- **Un placement, une réclamation ou un envoi est marqué avant d'être fait** (`lib/outbox.js`), pour ne jamais l'être
  deux fois.

## Les trois sources (ADR 0251)

- **Le worker de Teams** : le Teams d'aujourd'hui fait vivre son service de chat, sa connexion en direct et sa base
  dans un worker, dont la page ne voit que les réponses JSON. `Worker` est enveloppé comme `WebSocket` : une réponse
  qui parle d'un message (`"content"` et `"messagetype"`) est lue, et une synchro ciblée suit.
- **La base IndexedDB du client**, par synchro ciblée : les fiches de conversation (le magasin `conversations`) sont
  relues à chaque signe (le worker parle d'un message, le titre de l'onglet change) et à intervalle régulier. Pour une
  fiche qui a bougé (`P.conversationMarker`), seuls ses fils livrés depuis son curseur, moins un recouvrement, sont
  relus (l'index `latestDeliveryTimeByConversationId` de `replychains`) ; sans curseur, les dernières 24 h.
- **Le réseau** : les réponses JSON (`fetch`, `XMLHttpRequest`) qui ressemblent au service de chat, et les trames des
  WebSockets de la page, lues après Teams (`socket.constructor === WebSocket` reste vrai). Teams n'y passe plus ses
  messages.

Les curseurs (le plus tard livré qu'on ait lu, la marque de la fiche) sont gardés par le service : un onglet rouvert ne
relit que ce qui a changé. Une fiche en avance sur ses fils (Teams les range en deux fois) est retentée un moment avant
d'en prendre la marque ; le recouvrement grandit avec le temps écoulé. Les fiches passent de la plus active à la moins
active, par tours courts. Un lot que le service n'a pas reçu fait reprendre à la page les curseurs du service.

## L'historique

« Charger tout l'historique » (Réglages › L'historique, pour une première mise en service) :

- l'onglet lit toute sa base, conversation par conversation, par pages (une transaction chacune : Teams écrit entre
  deux), garde les messages les plus récents de chacune et les envoie au service par paquets, chacun attendu ;
- le service les trie : les exclusions et toutes les pauses gardées valent, une conversation qu'on ne sait pas nommer
  ne part pas s'il y a des exclusions ; ni fenêtre de 24 h, ni « avant l'activation », ni « déjà vu » ;
- Mika les range marqués `history` : ce qui a plus de 24 h, elle le garde déjà lu, sans le prendre pour du neuf ;
- une pause arrête le chargement ; chaque chargement a son identifiant (les paquets d'un chargement d'avant ne
  comptent plus) ; sans nouvelles de l'onglet, il est tenu pour interrompu et peut être relancé ;
- le relancer ne range rien deux fois : Mika reconnaît un message à son identifiant, et écarte le même sous un autre.

## Les versions

Les sources se dédoublonnent par **version** : l'identifiant du message, un condensé de son texte et, quand la source
les dit, de ses réactions (ADR 0300). Un message modifié, ou dont les réactions changent, repasse ; une version plus
ancienne qu'une déjà vue (un cache en retard) ne revient pas, ni le texte d'un message supprimé. Sans version dite, on
ne saurait trancher : il ne repart pas. Le service garde la plus récente version vue de chaque message (`ranks`).

## Écrire dans la page

Ce qui se calcule sans la page est dans `lib/page.js`, et s'y teste ; `page/capture.js` agit.

- **La conversation ouverte** se lit dans l'historique de navigation que Teams range dans le `sessionStorage`
  (`tmp.session.<uuid>-mainWindowNavHistory`), sinon dans l'adresse de la page.
- **La zone de saisie** (ses sélecteurs `data-tid`, puis `role="textbox"` : `page/capture.js`) est un CKEditor 5 dont
  l'instance est sur l'élément (`ckeditorInstance`) : le texte entre dans son modèle, là où Teams lit ce qu'il envoie,
  par ses commandes (`insertText`, `shiftEnter`), une à la fois ; vide ou pas se lit dans ce modèle (`getData()`). Une
  frappe simulée (`document.execCommand("insertText")`) n'y entrait pas toujours, et la zone vidée au clic passait pour
  un envoi : elle ne sert plus qu'à un éditeur sans instance.
- **Le bouton** « Envoyer » : `sendMessageCommands-send`, puis deux replis (`page/capture.js`).

## L'envoi par le worker de Teams (ADR 0301)

- `Worker.prototype.postMessage` est enveloppé : ce que la page passe à un worker de Teams (pas celui de la
  télémétrie) part tel quel. Une commande en texte JSON est lue au passage sans être décodée (`P.workerCommandHead`) :
  le worker qui la reçoit, le plus haut numéro de requête, la fenêtre.
- **Le modèle** (`P.workerSendTemplate`) : une commande `autoSendMessage`, vidée de tout ce qui vient du message (son
  contenu, ses identifiants, sa conversation). Elle est écartée si ce n'est pas une création, ni un tête-à-tête ni un
  groupe, si le message cite, transfère ou joint quelque chose, ou s'il en reste une trace ; le refus nomme les clés en
  cause. Une option de la requête (`include…`, un booléen) n'est pas un contenu. Le modèle retient la forme du contenu
  (les balises autour du texte, une ligne par `<br>` ou par `<p>`).
- Le relais le revérifie (`sendTemplate`), le service le garde et le rend à l'onglet suivant (`sendTemplates`) ; il ne
  quitte jamais le navigateur.
- **Envoyer** (`P.workerSendCommand`) : la commande refaite pour la conversation, avec un identifiant client stable, un
  `requestId` bien au-dessus du compteur de la page (jamais celui d'une requête à elle) et le texte échappé dans la
  forme lue ; elle part par le `postMessage` d'origine, et la réponse est celle qui porte ce `requestId`
  (`P.workerReplyOutcome`).

## L'envoi par le service de chat

`POST <base>/v1/users/ME/conversations/<id>/messages` (`RichText/Html`, texte échappé, `<br>` entre les lignes, un
`clientmessageid` stable tiré de l'identifiant de l'élément), avec l'en-tête d'authentification vu sur les requêtes du
client vers `…/v1/users/ME/conversations`, seulement si elle allait vers un hôte de Teams (la liste : `lib/page.js`).

## Le relais et le service

- `content/relay.js` relaie entre la page et `background.js`, en ne laissant passer que des formes connues et bornées.
  Tant que la page n'a pas dit « commencé », rien n'est parti ; une fois dit, une réponse qui manque laisse l'issue
  douteuse (la page ne commence pas une demande arrivée après l'échéance qu'on lui donne).
- `background.js` décide de ce qui part (`lib/signals.js`), tient la file, relève la boîte d'envoi et suit chaque
  élément (`lib/outbox.js`).
