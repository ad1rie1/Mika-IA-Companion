# Le téléphone

## Notifications du téléphone (Firebase)

Quand l'application est fermée, Mika te prévient par Firebase Cloud Messaging (FCM).
Le serveur chiffre le contenu en AES-256-GCM pour chaque téléphone avant de l'envoyer à Google
([ADR 0077](../../docs/decisions/0077.md)). Le téléphone le déchiffre sans avoir à joindre Mika.
Le serveur peut donc rester chez toi, sans port ouvert sur Internet. Sans Firebase, tu retrouves ses
messages en rouvrant l'application.

Il faut **un même projet Firebase** des deux côtés et **deux fichiers différents**.

| Fichier | Destination | À quoi il sert |
|---|---|---|
| `google-services.json` | Dans `frontend/Android/`, sous `app/google-services.json`, avant de construire l'APK | Identifie le projet et les applications Android. Ce fichier est ignoré par Git. |
| Clé JSON d'un compte de service | Uniquement sur le serveur Mika, dans la console ou dans le dossier de données | Autorise l'envoi via l'API FCM HTTP v1. **Clé privée**, à garder hors du dépôt, de l'APK et des journaux. |

### 1. Déclarer les applications dans Firebase

1. Dans la [console Firebase](https://console.firebase.google.com/), ouvre ou crée ton projet.
   Google Analytics est facultatif. Note l'**ID du projet** dans **Paramètres du projet › Général**.
2. Dans **Vue d'ensemble du projet › Ajouter une application › Android**, indique le nom de paquet exact,
   puis choisis **Enregistrer l'application**. L'empreinte SHA n'est pas nécessaire pour cet usage.
   Répète l'opération si tu installes les deux variantes.

   | Application installée | Variante Gradle | Nom de paquet Android |
   |---|---|---|
   | Mika (dev) | `debug` | `fr.qwartz.mika.debug` |
   | Mika | `release` | `fr.qwartz.mika` |

3. Après la dernière inscription, télécharge à nouveau **google-services.json** depuis
   **Paramètres du projet › Général › Vos applications**. Dans `frontend/Android/`, place-le dans
   `app/google-services.json`, sans suffixe tel que `(1)`. Chaque variante installée doit avoir son
   `package_name` dans le tableau `client` du fichier.
4. Dans [Google Cloud](https://console.cloud.google.com/), sélectionne **le même ID de projet**.
   Dans **API et services › Bibliothèque**, cherche **Firebase Cloud Messaging API** (`fcm.googleapis.com`)
   et active-la si nécessaire. Pour l'envoi, Mika utilise [FCM HTTP v1](https://firebase.google.com/docs/cloud-messaging/send/v1-api?hl=fr).

Le [guide Android de Firebase](https://firebase.google.com/docs/android/setup?hl=fr) décrit aussi l'ajout du SDK.
Dans Mika, le SDK et le service de réception sont déjà installés. Le [script Gradle](../../../frontend/Android/app/build.gradle.kts)
lit lui-même le JSON et prépare les ressources. Inutile d'ajouter le greffon Google Services.

### 2. Autoriser Mika à envoyer les notifications

Dans Google Cloud, sur ce projet, crée de préférence un compte de service réservé à Mika.

1. Ouvre **IAM et administration › Comptes de service › Créer un compte de service**. Nomme-le par exemple `mika-fcm`.
2. À l'étape des autorisations, accorde-lui sur ce projet le rôle **Firebase Cloud Messaging API Admin**
   (`roles/firebasecloudmessaging.admin`). Il inclut [le droit d'envoi](https://docs.cloud.google.com/iam/docs/roles-permissions/firebasecloudmessaging)
   `cloudmessaging.messages.create`. Le compte n'a besoin d'aucun rôle général de propriétaire ou d'éditeur du projet.
3. Ouvre ce compte, puis **Clés › Ajouter une clé › Créer une clé › JSON › Créer**.
   Garde le [fichier téléchargé](https://docs.cloud.google.com/iam/docs/keys-create-delete?hl=fr) en lieu sûr.
   Si ton organisation interdit les clés privées, vois avec son administrateur avant de poursuivre.
   Cette version de Mika attend une clé JSON et ne lit pas `GOOGLE_APPLICATION_CREDENTIALS`.

Si tu disposes déjà d'une clé du même projet créée dans **Firebase › Paramètres du projet › Comptes de service
› Générer une nouvelle clé privée**, elle convient aussi si le compte a le droit d'envoi.
Le fichier contient `type` égal à `service_account`, `project_id`, `client_email` et une `private_key` RSA.

### 3. Installer la clé côté serveur

Choisis **une** des méthodes suivantes. La console a priorité sur le fichier.

- **Dans la console de Mika**, en local ou en HTTPS, connecte-toi comme opérateur. Ouvre **Réglages › Tous les
  réglages › Carte et téléphone › Notifications du téléphone** (`/admin/reglages/notifications`). Colle le JSON
  entier dans **Clé du compte de service** et enregistre. Mika le chiffre avec `MIKA_SECRET_KEY` ou `secret.key`
  et ne le réaffiche pas. Un champ laissé vide conserve la valeur existante.
- **Par fichier**, transfère la clé sur le serveur par un canal sécurisé. Avec le service systemd du dépôt,
  remplace le premier chemin ci-dessous par celui de ta clé. Pour une installation différente, adapte le
  propriétaire et le répertoire passé à `--data` (`data/v2` par défaut, relatif au dossier de lancement).

  ```bash
  sudo install -o mika -g mika -m 600 /chemin/prive/cle-fcm.json /var/lib/mika/firebase-service-account.json
  ```

Recharge la page **Notifications du téléphone**. **Clé** indique la source retenue et **Projet Firebase** doit
afficher l'ID relevé à l'étape 1. Mika relit la configuration à chaque envoi, sans redémarrage.
Le serveur doit joindre `oauth2.googleapis.com` et `fcm.googleapis.com` en HTTPS sortant (TCP 443).

La sauvegarde inclut `firebase-service-account.json` s'il existe. [Chiffre les archives et conserve la clé de Mika
à part](exploitation.md#sauvegarder). Pour une rotation, installe la nouvelle clé, vérifie un envoi après
renouvellement du jeton OAuth (il peut rester en cache environ une heure), puis révoque l'ancienne clé dans Google Cloud.
En cas de fuite, révoque immédiatement la clé exposée.

### 4. Construire, installer et inscrire le téléphone

Utilise un téléphone Android 10 ou plus récent avec les services Google Play et le Play Store, ou un
émulateur avec les API Google. L'APK final est pour les téléphones (`arm64-v8a`) ; pour un émulateur `x86_64`, prends la
version de débogage, ou ajoute `-Pemulateur` à la construction de la version finale.
Prépare le JDK, le SDK Android (plate-forme 37), `adb`, Node.js et npm comme dans le
[guide Android de Mika](../../../frontend/Android/README.md#construire). Active le débogage USB et accepte la
connexion sur le téléphone. Pour les deux variantes, pars de la racine du dépôt. Gradle a besoin des
dépendances Web, dont Vite, pour construire le lecteur 3D intégré à l'APK.

```bash
(cd frontend/Web && npm ci --include=dev)
cd frontend/Android
adb devices
```

Quand l'appareil est indiqué comme `device`, reste dans `frontend/Android/` et choisis la variante déclarée
à l'étape 1. Pour **Mika (dev)**, lance les commandes suivantes.

```bash
./gradlew --no-daemon assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

Pour **Mika**, utilise ces commandes depuis `frontend/Android/`.

```bash
./gradlew --no-daemon assembleRelease
adb install -r app/build/outputs/apk/release/app-release.apk
```

La variante `release` du dépôt est signée avec la clé de débogage pour une installation directe.
Pour distribuer l'APK à d'autres personnes, prévois une signature de publication et une copie du dépôt
sans les [portraits ni le modèle privés](../../../frontend/Android/README.md#construire).
Si Gradle annonce « Firebase : pas d'identifiants pour… », regarde **le paquet indiqué**.
L'APK peut se construire sans Firebase. Si l'avertissement vise ta variante, corrige le fichier, reconstruis et réinstalle.
Si tu proposes le téléchargement depuis Mika, remplace aussi [l'APK servi](#lapplication-du-téléphone-adr-0190).

1. Ouvre l'application et connecte-toi à ton compte quand le serveur est joignable.
   Privilégie [HTTPS](mandataire.md). Pour un essai en USB avec Mika sur le poste, exécute
   `adb reverse tcp:8001 tcp:8001` et indique `http://localhost:8001` dans l'application.
2. Autorise les notifications à l'ouverture de la conversation. Depuis Android 13, cette
   [autorisation](https://firebase.google.com/docs/cloud-messaging/android/get-started?hl=fr) est demandée explicitement.
   Dans **Paramètres › Notifications**, vérifie **Messages de Mika › Autorisées** et **Application fermée**.
3. L'application obtient son jeton FCM et crée une clé de chiffrement propre au téléphone. Elle les transmet à Mika
   avec sa session mobile (`POST /auth/push`). Rien à copier à la main. Dans **Notifications**, la ligne
   **Application fermée** commence par « Ses messages t'arrivent par Firebase ». Sur la page principale
   des paramètres, le résumé indique **application fermée : active**. Dans la console,
   **Téléphones notifiables** doit compter au moins un appareil.

### 5. Vérifier un envoi réel

L'état « active » correspond à la dernière inscription réussie avec une clé lisible côté serveur.
Un envoi réel vérifie en plus les droits Google, le réseau et l'affichage sur Android.

1. Note les compteurs de la page **Notifications du téléphone**. Ils apparaissent après le premier essai d'envoi.
   Depuis le téléphone, demande par exemple « Rappelle-moi dans cinq minutes de vérifier les notifications ».
   Vérifie que Mika a bien programmé le rappel.
2. Reviens à l'accueil Android et verrouille l'écran. Garde Internet sur le téléphone. Évite **Forcer l'arrêt**.
   Pour isoler le test, tu peux passer en 4G ou 5G si Mika n'est joignable qu'en Wi-Fi.
3. À l'échéance, vérifie la notification sur le téléphone. Recharge la page **Notifications du téléphone** de la
   console et compare **Depuis le démarrage** avant et après l'essai. « Envoyée » signifie que FCM a accepté le
   message. Seule la réception sur le téléphone confirme toute la chaîne.

Une réponse à une question posée dans le navigateur ne déclenche normalement aucune notification sur le téléphone.
Un essai envoyé depuis la console Firebase ne vérifie ni la clé du serveur ni le
[message chiffré de Mika](../../docs/protocole-chat/notifier.md). Lorsque le serveur est hors de portée, la notification
peut arriver. Le fil se synchronise et les réponses en attente partent à la prochaine connexion à Mika.

### En cas de problème

| Ce que tu vois | Vérification |
|---|---|
| « Exécute npm ci dans frontend/Web » | Depuis la racine du dépôt, lance `(cd frontend/Web && npm ci --include=dev)`, puis relance Gradle dans `frontend/Android/`. |
| « Cette version de l'application est construite sans Firebase » | Reprends les étapes 1 et 4. Vérifie le nom du fichier et le paquet exact de l'APK installé. |
| « Firebase n'a pas donné de jeton » | Vérifie les services Google Play et l'accès Internet du téléphone. Sur un réseau filtré, vérifie les [connexions sortantes FCM](https://firebase.google.com/docs/cloud-messaging/network-configuration?hl=fr), notamment TCP 443 et 5228 à 5230. |
| « Pas encore actives » ou « Le serveur n'a pas encore de clé » | Vérifie la connexion à Mika, la clé retenue dans la console et les droits de lecture du fichier. Touche **Réessayer** lorsqu'il est proposé. |
| `401` ou `403` sur `/auth/push` | Reconnecte l'application. Si tu as utilisé un jeton manuel, il doit être de type `mobile`. Le mandataire doit transmettre `Authorization`. |
| « Dernier échec » avec `invalid_grant`, `401` ou `403` côté Google | Vérifie l'heure du serveur, la validité de la clé, l'activation de l'API et le rôle du compte de service. |
| `SENDER_ID_MISMATCH` | Compare l'ID du projet de l'APK à celui de la clé serveur. Corrige le côté qui utilise le mauvais projet. |
| `UNREGISTERED` ou téléphone oublié | Mika retire le jeton FCM périmé. Rouvre l'application avec le serveur joignable. L'inscription peut être mise en cache 15 minutes. |
| Envoi accepté, rien à l'écran | Vérifie le canal Android **Messages de Mika**, l'autorisation et le mode Ne pas déranger. Recommence avec le chat fermé et un nouveau rappel. |

Consulte aussi les [codes d'erreur FCM](https://firebase.google.com/docs/cloud-messaging/error-codes?hl=fr)
et, pour le service systemd, `sudo journalctl -u mika --since "15 minutes ago" --grep 'notifications :'`.
Pour arrêter les envois vers un téléphone, déconnecte-le ou révoque sa session dans **Paramètres › Téléphones**.
Pour les couper sur tout le serveur, efface la clé dans la console et retire aussi le fichier s'il existe.
Sinon, il reprend le relais.

## L'application du téléphone (ADR 0190)

Dans **Paramètres › Téléphones**, le client web propose l'APK aux personnes connectées avec une session
ou un jeton de leur compte. Le serveur lit l'APK dans le dossier de données. Après la construction,
transfère `app-release.apk` sur le serveur et lance ces commandes depuis le dossier qui le contient.

```bash
sudo install -d -o mika -g mika -m 700 /var/lib/mika/telephone
sudo install -o mika -g mika -m 640 app-release.apk /var/lib/mika/telephone/mika.apk
```

Sans ce fichier, la page dit qu'elle n'est pas encore déposée (`GET /api/moi/phone/apk` : 404).

L'extension de Teams, elle, ne se dépose pas (ADR 0246) : le serveur la zippe à la demande depuis
`/opt/mika/frontend/ExtensionChromeTeams`, le dossier du dépôt à côté de lui, que l'utilisateur `mika` doit pouvoir lire. Elle
suit donc chaque mise à jour du code ; Paramètres › Teams › L'extension la propose (`GET /api/moi/teams/extension`). Celle du navigateur
(`/opt/mika/frontend/ExtensionChromeNavigateur`, ADR 0402) aussi, dans Paramètres › Navigateur.
