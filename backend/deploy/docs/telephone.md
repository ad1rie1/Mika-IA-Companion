# Le téléphone

## Notifications du téléphone (Firebase)

L'application Android fermée ne garde aucune connexion (la batterie) : ce que Mika
écrit à la personne lui arrive par Firebase Cloud Messaging, **chiffré pour son seul
téléphone** (Google ne transporte qu'un chiffré, ADR 0077). Sans cette mise en place,
tout marche, mais l'application ne reçoit que ce qu'elle trouve en s'ouvrant.

1. Dans la [console Firebase](https://console.firebase.google.com/), crée un projet
   (Google Analytics inutile), puis ajoute-lui une application **Android** par paquet
   que tu installes : `fr.qwartz.mika` (version « release ») et `fr.qwartz.mika.debug`
   (version de débogage). Pas besoin d'empreinte SHA.
2. Télécharge `google-services.json` (il décrit les deux applications) et pose-le dans
   `frontend/Android/app/` — il n'est jamais versionné. Reconstruis et réinstalle
   l'application : sans lui, la construction le dit (« Firebase : pas d'identifiants… »).
3. Paramètres du projet › **Comptes de service** › « Générer une nouvelle clé
   privée » : un fichier JSON. Deux façons de le donner au serveur :
   - le poser dans le dossier de données, à côté de `secret.key`, sous le nom
     `firebase-service-account.json` :
     `sudo install -o mika -g mika -m 600 <fichier>.json /var/lib/mika/firebase-service-account.json`.
     Il est relu à chaque envoi (pas de redémarrage) et la sauvegarde l'emporte ;
   - ou le coller tel quel dans la console de Mika, **Réglages › Tous les réglages › Carte et téléphone ›
     Notifications du téléphone** : chiffré (`secret.key` ou `MIKA_SECRET_KEY`), jamais réaffiché. Collé, il passe
     devant le fichier.

   La page dit d'où vient la clé, le projet, combien de téléphones sont notifiables, ce
   qui est parti et le dernier échec. Ne laisse jamais ce fichier dans le dépôt.
4. Ouvre l'application une fois **chez toi** (le serveur doit être joignable) : elle
   dit au serveur où la notifier. Paramètres › Notifications › « Application fermée »
   dit où elle en est.

Le serveur doit pouvoir joindre `oauth2.googleapis.com` et `fcm.googleapis.com` en
HTTPS sortant. Hors de chez toi, la notification arrive (elle passe par Google), mais
répondre demande que le serveur soit joignable : une réponse écrite hors de portée
attend dans la file d'envoi et part à la prochaine ouverture chez toi.

## L'application du téléphone (ADR 0190)

Le client web (`frontend/Web`) propose l'application Android au téléchargement (Paramètres › Téléphones), à qui est connecté (sa
session, ou un jeton de son compte, celui de son téléphone par exemple), jamais par un lien public : elle est servie depuis le dossier de données.
Construite (`frontend/Android/`, son `README.md`), on la dépose sous ce nom :

```bash
sudo install -d -o mika -g mika -m 700 /var/lib/mika/telephone
sudo install -o mika -g mika -m 640 app-release.apk /var/lib/mika/telephone/mika.apk
```

Sans ce fichier, la page dit qu'elle n'est pas encore déposée (`GET /api/moi/phone/apk` : 404).

L'extension de Teams, elle, ne se dépose pas (ADR 0246) : le serveur la zippe à la demande depuis
`/opt/mika/frontend/ExtensionChromeTeams`, le dossier du dépôt à côté de lui, que l'utilisateur `mika` doit pouvoir lire. Elle
suit donc chaque mise à jour du code ; Paramètres › Teams › L'extension la propose (`GET /api/moi/teams/extension`).
