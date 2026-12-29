# Sa position et tes messages

Deux réglages du téléphone, coupés par défaut : « Lui dire où je suis » (ADR 0119) donne à Mika la position du
téléphone ; « Lui montrer mes messages » (ADR 0120) lui fait lire les notifications de WhatsApp, Messenger et Messages,
et lui permet de proposer une réponse. Ce que montre l'écran Téléphone : `docs/telephone.md`.

| | |
|---|---|
| La position | `app/src/main/java/fr/qwartz/mika/core/LocationMonitor.kt` (la localisation, le `Geocoder`) ; `app/src/main/java/fr/qwartz/mika/data/location/` (`WhereShare`, `PlaceLabel`) ; le réglage : `app/src/main/java/fr/qwartz/mika/ui/components/WhereSwitch.kt` ; la bulle : `app/src/main/java/fr/qwartz/mika/ui/chat/LookedNote.kt` |
| Les messages | `app/src/main/java/fr/qwartz/mika/service/PhoneListenerService.kt` (le lecteur) ; `app/src/main/java/fr/qwartz/mika/data/phone/` (`PhoneApp`, `PhoneReading`, `PhoneKeys`, `PhoneQueue`, `PhoneOutbox`, `PhoneDrafts`, `ReplyRegistry`, `PhoneHere`) |
| Ses réponses proposées | `app/src/main/java/fr/qwartz/mika/service/PhoneDraftNotifier.kt` (la notification, et les gestes d'elle ou de l'écran Téléphone) |
| Protocole | la trame `where` : `backend/docs/protocole-chat/client.md` ; les messages : `backend/docs/protocole-chat/telephone.md` (§ 5 bis) ; les propositions : `backend/docs/protocole-chat/notifier.md` |
| Décisions | 0077, 0119, 0120, 0299, 0403 |

## Les règles à ne pas casser

- **Seulement application au premier plan** (ADR 0077) : la localisation s'arrête dès que l'app passe en
  arrière-plan, même si la connexion reste ouverte un moment ou s'ouvre pour une réponse depuis une notification.
  Jamais `ACCESS_BACKGROUND_LOCATION`, ni service, ni notification permanente.
- **La voiture est à part** (ADR 0383) : sa carte lit la position par un autre chemin (`DriveLocation`), et un guidage la
  tient par un service visible. L'envoi de son état se règle séparément (`docs/voiture.md`).
- **Ses messages ne tiennent aucune connexion** : une file sur le téléphone, envoyée quand le serveur répond.
- **On lit des applis cochées, jamais une liste d'exclusions** : ni la banque, ni les codes. Les groupes seulement
  si « Les groupes aussi » est coché.
- **La conversation et l'expéditeur ne partent qu'en clés opaques** (`PhoneKeys`, un condensé SHA-256 de l'appli et
  de l'identifiant de la notification) ; le nom affiché et le texte partent en clair.
- **Le geste vaut accord** : « Envoyer » sur la notification d'une proposition, ou sur l'écran Téléphone.
- **Couper un réglage efface** : sa dernière position chez Mika (`where` `off`) ; la file des messages et les
  actions « Répondre » gardées. **Se déconnecter** vide aussi la file, les propositions et les actions gardées, et
  remet les deux réglages à zéro (`SettingsStore.clearProfile`) : un autre compte n'en hérite jamais.

## « Lui dire où je suis » (ADR 0119)

- Dans Paramètres › Position et dans Téléphone › Position : le même réglage, la même demande (`WhereSwitch`).
- L'autorisation se demande en l'activant, précise ou approximative. Refusée, le réglage reste coupé et le dit, avec
  un lien vers les réglages du téléphone ; retirée plus tard, rien ne part et la position s'efface chez Mika.
- **Couper le réglage** envoie `where` `off` : sa dernière position s'efface chez Mika. **Se déconnecter** l'efface
  aussi, tant que la connexion l'entend encore (`MikaSocket.withdrawWhere`, appelé par `ConnectionManager.shutdown`).
- Les mesures sont espacées en temps et, sauf accord en initiative, en distance (`LocationMonitor`). Cet accord
  permet de recevoir deux mesures même à l'arrêt, chacune avec le nom du lieu trouvé par le
  téléphone. La trame `where` (coordonnées exactes, précision, lieu, âge compté au départ) est redite à chaque
  ouverture de la connexion.
- **En tête-à-tête**, elle peut regarder la position pour répondre. Dans Paramètres › Position, « Vérifier avant
  de m’écrire » permet aussi de vérifier une position récente avant de prendre des nouvelles. Coupé par défaut,
  ce choix s'efface quand le partage est coupé ou à la déconnexion. Une bulle 📍 apparaît dans les `notes` du
  message quand elle a regardé le lieu. Aucun regard en salon.
- Téléphone › Position la montre sur le fond de ton serveur : `docs/carte-maplibre.md`.

## « Lui montrer mes messages » (ADR 0120)

- Dans Paramètres › Ses messages. L'accès aux notifications s'accorde dans Android (« Accès aux notifications ») : le
  bouton y mène, l'interrupteur s'allume au retour s'il a été accordé.
- Les applis (`PhoneApp`) : WhatsApp et WhatsApp Business, Messenger (`com.facebook.orca`, ADR 0299), Messages de
  Google et de Samsung. Le lecteur lit le `MessagingStyle` de chaque notification (la conversation, qui écrit, le
  texte, l'heure, si c'est toi) ; le tri est pur (`PhoneReading`).
- `POST /api/phone/inbox`, par lots, sous le jeton de l'app (`PhoneApi`). En 4G, les messages attendent dans une file
  bornée (`PhoneQueue`, les plus anciens tombent) et repartent au retour du réseau, à l'ouverture ou au message
  suivant, après un délai qui suit l'échec (`PhoneOutbox`). Paramètres › Ses messages dit combien attendent, ou si le
  serveur refuse (seule sa propriétaire peut lui montrer ses messages).

## Ses réponses proposées

- Par Firebase, scellées comme ses paroles (`phone_draft`) : « Répondre à Léa (WhatsApp) ? », le texte entier,
  **Envoyer**, **Écrire autre chose**, **Ignorer** (balayer vaut « Ignorer ») ; marche aussi en 4G. Sans geste, elle
  expire.
- « Envoyer » passe par l'action « Répondre » de la notification de l'appli, gardée en mémoire seulement
  (`ReplyRegistry`) ; disparue, le texte est copié et l'appli s'ouvre pour le coller. Le sort repart au serveur
  (`POST /api/phone/settled`) par la même file.
- **Depuis l'écran Téléphone**, les mêmes gestes (`sendHere`, `ignoreHere`) : la proposition se reconnaît à son
  identifiant, le même chez le serveur et dans Firebase, et sa conversation à sa clé (`<appli>|<fil>`). Ton propre
  message part par la même action (`replyHere`), sans passer par le serveur.
- **L'action gardée ne sert depuis l'écran que pour le fil montré** (`PhoneHere.canDeliver`, par le nom que sa
  notification donnait à la conversation) : une clé se calcule sur chaque téléphone, et l'identifiant local d'une
  appli de SMS peut donner la même à deux conversations de deux téléphones du compte.
