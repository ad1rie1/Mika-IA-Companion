# Quand Teams change, et les tests

Microsoft modifie son client sans prévenir. Cette fiche dit ce que montre le diagnostic, quel fichier adapter selon ce
qui casse, ce qui n'a été éprouvé qu'à la main, et ce que gardent les tests (`npm test` : `node --test`, sans
dépendance).

| | |
|---|---|
| Le diagnostic | « Diagnostic de l'onglet Teams », dans la fenêtre de l'extension (`options.html`, `options.js`) ; ses comptes, dans `page/capture.js` |
| Les tests | `tests/`, un `*.test.js` par sujet ; `tests/worker-fixture.js` (la vraie commande d'envoi relevée) n'est pas un test |
| Décisions | 0251, 0300, 0301 |

## Les règles à ne pas casser

- **Le diagnostic ne montre aucun contenu** : des comptes, des oui ou non, des dates ; d'une commande écartée, ses
  chemins et leurs types, jamais une valeur ; de l'authentification du service de chat, qu'elle existe, jamais sa
  valeur.
- **La zone de saisie reste la voie sûre** : quand le worker ou le service de chat ne marchent plus, tout part par
  elle, et le journal de l'extension dit par où chaque envoi est parti.

## Ce que dit le diagnostic

- le worker de Teams (écouté ou non, ses réponses, les messages qu'on en a tirés), la base locale (les synchros, les
  conversations suivies et relues), le réseau (les réponses et trames lues) ;
- si ton identité a été trouvée (pour reconnaître tes messages et les mentions), combien de profils ont été lus ;
- les photos de profil (demandées, envoyées, écartées, en échec), et combien de fois aucun avatar n'était encore
  affiché : sans lui, la page ne sait pas l'adresse des photos (ouvrir la liste des conversations) ;
- **zone de saisie trouvée**, **conversation active connue**, **envoi par le worker possible** (et la date du modèle :
  sans modèle, envoyer une fois un message à la main), **envoi par le service de chat possible**, et ce qui a été placé
  ou envoyé depuis l'ouverture, par quelle voie ;
- les commandes de la page à son worker : combien, combien lues comme modèle, combien écartées et pourquoi ; pour
  l'envoi par le worker, les refus, les silences et les réponses arrivées trop tard.

## Quoi adapter

| Ce qui casse | Où |
|---|---|
| le réseau et la base locale ne donnent plus de messages | le format des messages : `lib/extract.js` |
| la zone de saisie ou la conversation active ne sont plus trouvées | les sélecteurs de `page/capture.js`, la lecture de l'historique de navigation dans `lib/page.js` |
| les envois de la page ne donnent plus de modèle, ou le worker refuse ou se tait | la commande `autoSendMessage` : `P.workerSendTemplate`, `P.workerSendCommand` (`lib/page.js`) |

## Ce qui n'est éprouvé qu'à la main

- L'envoi par le worker a été sondé à la main sur le vrai Teams, conversation fermée ; la vraie commande relevée est
  dans le banc (`tests/worker-fixture.js`, `realSend`), et le modèle qu'on en tire, rejoué, est parti.
- Le premier envoi après l'installation passe par la zone de saisie : c'est lui qui apprend le modèle.
- La zone de saisie a été éprouvée dans Teams ; l'historique de navigation et le service de chat, sur une page de
  banc. Les sélecteurs de la zone et du bouton, et la requête au service de chat, restent à recalibrer si Teams change.

## Les tests

| Fichier | Ce qu'il garde |
|---|---|
| `tests/text.test.js` | la coupe des textes (un emoji à la frontière, une moitié de paire seule), la clé d'une version |
| `tests/extract.test.js` | la reconnaissance : service de chat, WebSocket, base locale, pièce jointe, suppression, modification, HTML de Teams, images, citation à part |
| `tests/signals.test.js` | ce qui part : nouveauté, pause à l'heure du message, exclusions, soi exact, lots bornés et recoupés, attente après une panne, adresse de Mika |
| `tests/outbox.test.js` | la boîte d'envoi : un brouillon placé une fois, la réclamation, un envoi jamais refait, les issues sûres, douteuses, gardées, refusées |
| `tests/page.test.js` | ce que lit la page : authentification et hôtes, corps d'un envoi, identifiant client, conversation ouverte, curseurs, adresse d'une photo |
| `tests/reactions.test.js`, `tests/profiles.test.js` | les réactions et l'empreinte d'une photo ; les profils joints aux lots |
| `tests/relay.test.js` | le relais seul, comme Chrome le charge : sources, curseurs, demandes au service, historique, modèle vérifié |
| `tests/background.test.js` | le service tel quel, avec de fausses API de Chrome, `fetch` et `WebSocket` : curseurs, historique, refus de Mika, boîte en direct, pause, photos, modèle gardé |
| `tests/worker-send.test.js` | l'envoi par le worker, sans la page : le modèle et ses refus, la commande refaite, le numéro de requête, la réponse |
| `tests/language.test.js` | les deux langues : celle que Mika dit, aucun texte français sans son anglais, la fenêtre entière rendue en anglais |
| `tests/capture.test.js` | le script de la page tel quel, avec un faux `Worker` : la commande de la page intacte, l'envoi par le worker, le silence jamais renvoyé, le refus qui passe la main |
