# Les notifications et la batterie

Fermée, l'app ne garde aucune connexion : les messages de Mika lui arrivent par Firebase, chiffrés pour ce téléphone
seul, et une notification de conversation les montre. Ouverte, elle tient la socket du chat.

| | |
|---|---|
| Qui veut la connexion | `app/src/main/java/fr/qwartz/mika/service/ConnectionManager.kt` ; le premier plan : `app/src/main/java/fr/qwartz/mika/core/AppForeground.kt` |
| Quand notifier | `app/src/main/java/fr/qwartz/mika/service/NotificationPolicy.kt` (pur) ; l'affichage : `MessageNotifier` ; les gestes : `NotificationActionReceiver`, `ReplySender`, `MikaConnectionService` |
| Firebase | `app/src/main/java/fr/qwartz/mika/push/` (`FirebasePush`, `MikaMessagingService`) ; `app/src/main/java/fr/qwartz/mika/data/push/` (`PushPayload`, `PushRegistrar`) |
| Protocole | `backend/docs/protocole-chat/notifier.md` (§ 5) ; `POST /auth/push` et la présence : `backend/docs/protocole-chat.md` § 1 et 2 |
| Mise en service | [Configurer Firebase, installer l'APK et tester les notifications](../../../backend/deploy/docs/telephone.md) |
| Décisions | 0062, 0077 |

## Les règles à ne pas casser

- **Fermée, aucune connexion** (ADR 0077) : ni service en arrière-plan, ni démarrage avec le téléphone. Une socket
  gardée se réveillait sans cesse et réessayait sans fin vers un serveur de la maison hors de portée en 4G. Seuls
  l'écran (un court moment encore après le second plan) et une réponse partie d'une notification la demandent.
- **Google ne transporte qu'un chiffré** : l'app tire une clé AES, gardée par le Keystore, et la donne au serveur avec
  son jeton Firebase (`POST /auth/push`) ; le serveur scelle chaque message, `PushPayload` l'ouvre.
- **La clé du compte de service Firebase est au serveur, jamais dans l'app** ; `app/google-services.json` n'est
  jamais versionné. Sans lui, l'app se construit et marche, sans notifications application fermée (la construction
  et Paramètres › Notifications › « Application fermée » le disent).
- **Rien n'est notifié quand la conversation est à l'écran** (`AppForeground.chatOnScreen`), mais l'app au premier
  plan ne suffit pas : dans Mail, Teams ou la Carte, sa parole se notifie.
- **Ni ses pensées à voix haute, ni la réponse à une question posée depuis un autre appareil, ni l'historique de la
  toute première connexion** ne se notifient (`NotificationPolicy.shouldNotify`).

## La présence et le lu

- Au premier plan, l'app annonce ta présence (l'en-tête `X-Mika-Presence`, puis des trames `presence`) ; en la
  quittant, ton absence, et la connexion se ferme un peu plus tard.
- « Lui dire quand j'ai lu » (Paramètres › Notifications, activé par défaut) : jusqu'à quel message tu as lu, trame
  `read`. Une seule valeur, ni l'heure où tu es en ligne ni le temps passé ; coupé, rien ne part.

## Application fermée

- Déclare chaque variante utilisée dans le même projet Firebase. **Mika (dev)** utilise
  `fr.qwartz.mika.debug` et **Mika** utilise `fr.qwartz.mika`. Après la dernière inscription, télécharge
  `google-services.json` dans `app/` et reconstruis l'APK. Le fichier est lu par `app/build.gradle.kts`.
  La clé du compte de service reste côté serveur.
- L'app redit son inscription aux ouvertures chez toi ; « Application fermée » dit où elle en est (active, en attente,
  serveur sans clé, version sans Firebase), avec « Réessayer ».
- Quand le téléphone a accès à Internet mais que le serveur est hors de portée, la notification peut
  arriver. Le message entre dans le fil à la prochaine connexion au serveur.

## Les notifications

- L'autorisation se demande une fois, à la première ouverture de la conversation.
- Une notification par conversation (`MessagingStyle`), avec « Répondre » et « Marquer comme lu » ; ses lignes sont
  en base, pour qu'un processus tué ne la vide pas. Un rattrapage donne une seule notification groupée ; ouvrir la
  conversation l'efface.
- **Répondre depuis la notification** écrit la réponse comme un message tapé et demande la connexion le temps de son
  accusé ; un service « d'un coup » garde le processus en vie jusque-là (`MikaConnectionService`). Hors de portée,
  elle attend dans la file d'envoi.
- Ses réponses proposées pour WhatsApp, Messenger ou Messages : `docs/position-et-messages.md`. Le canal « Agenda »
  (`AgendaNotifier`) : `docs/agenda.md`.
