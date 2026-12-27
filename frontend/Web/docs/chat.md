# L'écran Chat : la conversation avec Mika

Le fil avec elle, le champ, ses cartes d'accord, les fichiers échangés et, à droite, sa colonne. Pour une
opératrice, le mode pro en plus. C'est l'écran d'accueil (`#chat`).

| | |
|---|---|
| Code | `src/screens/chat/` (`chat.ts` tient les trames, l'état du fil et les gestes) |
| Modules purs | `src/ui/` (`chatSync`, `approvals`, `strands`, `verdicts`, `bubbles`, `messageNotes`…), `src/network/` (la session, `/ws`), `src/types/` (les trames) |
| API | `src/api/chat.ts` (les fichiers de la conversation) |
| Protocole | `backend/docs/protocole-chat.md` ; les fichiers : `backend/docs/protocole-moi/fichiers-du-chat.md` |
| Maquette | `maquette/ecrans/chat.js`, `maquette/ecrans/chat-fichiers.js` |
| Décisions | 0064, 0112, 0113, 0116, 0119, 0164, 0170, 0187, 0191, 0196, 0215, 0309, 0312, 0319, 0402 |

## Les règles à ne pas casser

- **Le comportement est dans les modules purs** de `ui/`, `network/` et `types/` (ADR 0319). L'app Android en tient
  les portages (`frontend/Android/app/src/main/java/fr/qwartz/mika/data/chat/ChatSync.kt`,
  `frontend/Android/app/src/main/java/fr/qwartz/mika/data/net/MikaSocket.kt`…) : un changement de leur comportement
  se reporte là-bas.
- **La réponse pro est échappée en entier** avant que `ui/proMarkdown.ts` pose ses balises.
- **Un brouillon de mail ou une réponse Teams se décide là où il partira** (ADR 0191) : sa carte d'accord n'est
  qu'un lien vers le brouillon même (`#mail/messages/brouillon/<id>`, `#teams/brouillons/<id>`), et « Tout accepter »
  ne la décide pas.
- **Un fichier n'est jamais rendu en HTML d'ailleurs ni exécuté** : la visionneuse lit ses octets ; un Markdown passe
  par le rendu échappé des pages de documentation (`screens/projets/docmd.ts`), un PDF ne se montre que s'il commence
  comme un PDF.
- **Les octets d'un fichier se lisent une fois par session** (`blobs.ts`) : le serveur les sert en pièce jointe, sans
  cache, à débit borné, et le fil, redessiné à chaque message, n'y pointe jamais ses vignettes. Un échec se retient.
- **Le fil reste d'un seul tenant** (`older.ts`) : ce qui revient se recoud au fil chargé ; une trame qui ne touche
  rien de ce qu'on a efface le plus ancien plutôt que de laisser un trou.
- **Ses notes de carte ne passent pas par `ui/messageNotes`**, qui ne garde que la bulle 📍 (`map/notes.ts`).

## Le fil et le champ

- L'historique et son rattrapage, les accusés, « Mika écrit… », ses bulles l'une après l'autre (ADR 0112), les repères
  de jour, la bulle de sa position (ADR 0119), la recherche dans les messages chargés.
- « Messages plus anciens » remonte la conversation page après page (`strand_history` à `id` vide, ADR 0215). En
  mémoire, ce qui est chargé n'a pas de borne (la recherche et Ctrl K en profitent) ; seul le cache du navigateur se
  limite aux derniers messages.
- Le champ (`composer.ts`) : pièces jointes (il en garde la copie : elles se revoient avant que le serveur ne les ait
  gardées), emojis, compteur, Entrée pour envoyer. Un autre écran y pose une phrase (`ChatScreen.prefill`), et le mode
  pro cède la place.
- Les toasts passent au-dessus du champ et de ses cartes (`--toast-bottom`, posée par le chat).
- À droite, sa colonne (ADR 0187) : Mika en grand, son humeur (les facettes de `emotion_blend`), ce à quoi elle
  repense, ce qu'elle a promis (`docs/cadre.md`).

## Les cartes d'accord (`approvals.ts`, ADR 0064, 0170)

- Au-dessus du champ ; leurs règles sont dans `ui/approvals.ts`.
- Un ajout à l'agenda (`agenda.write`, ADR 0309) montre l'événement qu'elle ajouterait (lu dans
  `GET …/agenda/proposals`) et « Modifier » ; ses boutons sont ceux de toute carte (`screens/agenda/chat.ts`).
- Une carte du coffre (`vault.pass`, `vault.link`, `vault.use`, ADR 0329) prend la forme de sa maquette ; « Tout
  accepter » ne l'accepte jamais d'office (`screens/coffre/chat.ts`, `docs/coffre.md`).
- Une demande du bastion (`bastion.run`, `bastion.sensitive`, ADR 0333) : Refuser, Accorder, et « Accorder 30 min »
  (la décision `trente`) seulement si la carte le propose, jamais pour une commande sensible ; « Tout accepter » ne
  l'accepte jamais d'office (`screens/serveurs/chat.ts`, `docs/serveurs.md`).
- Sur un téléphone, plusieurs liens se replient sous une ligne qui les déplie, et la bande des cartes défile au-delà
  d'une hauteur : le fil reste lisible.

## Ce qui l'arrête dans ton navigateur (ADR 0402)

- Une carte au-dessus du champ, avant ses demandes d'accord : « Prendre la main » pour un contrôle ou une connexion,
  « Autoriser » pour un site pas permis. Les mêmes sont dans Paramètres › Navigateur (`screens/navigateur/stuck.ts`).
- **La fenêtre « Prendre la main »** (`screens/navigateur/window.ts` ; ce qui se calcule, dans `hand.ts`) dessine
  l'onglet et y porte la souris, le doigt et le clavier. Une image ne s'affiche que si son onglet est celui qu'on tient,
  et les gestes le nomment : un clic ne tombe jamais dans la page d'avant. La fermer rend la main.
- **Ce qu'elle voudrait y faire** (`browser.act`, `browser.sensitive`) : la page, chaque geste et chaque valeur, dépliés
  d'emblée — c'est ça qu'on accorde (`screens/navigateur/card.ts`). « Accorder 30 min » (`trente`) seulement si la carte
  le propose, jamais pour ce qui engage ; « Tout accepter » n'en prend aucune.
- « C'est fait, dis-le à Mika » envoie un message ordinaire dans le fil ; il n'existe que depuis le Chat.

## Les fichiers (ADR 0312)

- Dans les bulles : une image en vignette, un document en carte, barré une fois retiré. La visionneuse
  (`viewer.ts`) : image, PDF, texte et Markdown (rendu ou source), CSV en tableau, son ; « Enregistrer », « Dans la
  conversation », ← →.
- « Fichiers », en haut (`panel.ts`) : tous ceux de la conversation, lus au serveur page par page, cherchés, triés
  par sorte et par qui, en liste ou en vignettes.
- Une pièce dont le fil n'a pas l'adresse la demande au serveur (`?message=`) ; le fil relu la donne aux pièces déjà
  affichées (`chatSync.enrich`). Sa sorte suit la règle du serveur (`backend/src/mika/app/me/chat.py::sorte_of`).

## Ses notes de carte (ADR 0196)

- `look`, `map`, `trip` (`backend/docs/protocole-chat.md` § 4), gardées avec le message : chacune devient une
  miniature sous ses bulles, qui s'ouvre dans l'écran Carte (`docs/map.md`). Une sorte inconnue s'ignore ; une note
  vidée (un regard oublié, un voyage supprimé) ne montre rien.

## Ses notes du coffre (ADR 0329)

- `vault`, `vault_code` : une ligne au-dessus de sa bulle, une carte dessous (le mot de passe, le code 2FA), lue à ta
  session ; la note se garde avec le message, jamais ce que la carte montre (`screens/coffre/chat.ts`,
  `docs/coffre.md`).

## Pour une opératrice

- « Pro » (ADR 0116) : ses outils en direct, une bulle en Markdown ; les fils de travail et leurs commandes
  (`strands.ts`, ADR 0164 ; un chemin en tête, `/var/log/…`, est un message, et une commande inconnue garde ce qui est
  tapé). Une carte du bastion `op: "taper"` dit qu'elle tape dans ton shell (`docs/serveurs.md`). Le fil d'une machine se parle aussi depuis son terminal, sur la même connexion (ADR 0343,
  `docs/serveurs.md`) : un fil relu pour lui n'éteint pas « Mika écrit… », une réponse dans un fil qu'on ne regarde
  pas le fait relire à son ouverture, et « Ouvrir dans le Chat » y mène (`ChatScreen.openStrand`).
- 👍/👎 et ce qu'elle aurait dû dire (ADR 0113) ; « pourquoi ? » mène à « Pourquoi a-t-elle dit ça ? » dans la
  console. « Tout accepter » (ADR 0170), retenu par l'onglet du navigateur seulement.
