# Inscrire Mika dans Google Cloud pour Google Agenda

L’opérateur crée un client OAuth 2.0 pour son serveur. Chaque personne connecte ensuite son propre compte
Google depuis Mika. Tu peux publier le code sans inscrire d’application commune ni distribuer d’identifiants.

Ce parcours donne accès à **Google Agenda**. Il ne sert ni à se connecter à Mika ni à autoriser Gmail ou Drive.
La clé `MIKA_GOOGLE_PLACES_API_KEY` concerne les [avis sur la carte](cartes-tourisme-avis.md).
Les [notifications Android](telephone.md) utilisent Firebase. Ces deux configurations sont indépendantes.

## 1. Choisir le client et l’adresse de retour

| Installation de Mika | Type de client Google | URI de redirection à enregistrer |
| --- | --- | --- |
| Serveur HTTPS, recommandé pour un site | Application Web | `https://mika.example.org/api/moi/agenda/google/retour` |
| Essai sur ton poste en HTTP | Application de bureau | Aucune à saisir. Mika choisit un port local à chaque connexion. |

**En HTTPS**, remplace `mika.example.org` par le nom réel du site où tu ouvres le client web. Si tu utilises un
port non standard, conserve-le, par exemple `https://mika.example.org:8443/api/moi/agenda/google/retour`.
L’URI doit correspondre exactement à celle envoyée à Google, sans barre finale, paramètre ni fragment.

Mika prend l’origine du navigateur (`Origin`) ou, à défaut, celle de la requête. Le plus simple est de servir
l’interface et l’API à la même adresse HTTPS. Configure le [mandataire TLS](mandataire.md) pour relayer
`/api/*` au moteur, conserver l’hôte et le port publics et transmettre `X-Forwarded-Proto: https`.
Lance le moteur derrière ce mandataire local avec `--behind-proxy --origin https://mika.example.org`
(en adaptant aussi le port). L’adresse interne `127.0.0.1:8001` reste privée.

**En local**, le moteur peut rester sur le port 8001 et le client web sur 4173. Le retour Google vise
`http://127.0.0.1:<port>/`, avec un port aléatoire de 49152 à 65535. Mika n’y lance aucun serveur.
Inutile d’ouvrir un port ou de déclarer cette adresse comme URI d’un client Web.
Google détaille la [création des clients](https://developers.google.com/workspace/guides/create-credentials)
et la [correspondance des URI de redirection](https://developers.google.com/identity/protocols/oauth2/web-server).

## 2. Créer le projet et définir son audience

Choisis le parcours qui correspond aux comptes à connecter.

- **Ton seul compte Google** peut utiliser la [configuration personnelle](https://console.cloud.google.com/auth/overview/personal).
  L’assistant crée le projet et le client en une fois. Lis l’étape 3 avant de valider, puis vérifie que l’API est
  activée. Seul le créateur pourra autoriser l’application, sans expiration de test à sept jours.
  Ce choix est définitif pour le projet. Si tu veux ajouter d’autres comptes, crée un autre projet.
- **Plusieurs comptes ou un futur service public** passent par un projet classique dans
  [Google Cloud](https://console.cloud.google.com/). Pour un déploiement public, sépare les projets de test
  et de production. Suis les étapes ci-dessous.

Dans chaque projet, ouvre **API et services › Bibliothèque**, recherche **Google Calendar API** et clique sur
**Activer**. Vérifie que le sélecteur de projet affiche toujours le bon projet.

Pour un projet classique, ouvre **Google Auth Platform**.

1. Dans **Branding › Commencer**, indique le nom de l’application, une adresse d’assistance et une adresse
   de contact suivie. Lis les règles d’utilisation des données avant de confirmer la création.
2. Choisis l’audience **Externe** pour des comptes Google personnels ou plusieurs organisations.
   **Interne** convient uniquement aux membres de l’organisation Google Workspace ou Cloud Identity qui
   possède le projet. Son administrateur peut devoir autoriser l’accès.
3. En mode **Externe › En test**, ouvre **Audience › Utilisateurs tests › Ajouter des utilisateurs**.
   Ajoute chaque adresse Google à connecter, y compris la tienne. La limite est de 100 testeurs.
   Pour Agenda, l’autorisation et le jeton de renouvellement expirent **sept jours après le consentement**.
4. Dans **Accès aux données › Ajouter ou supprimer des champs d’application**, sélectionne le champ
   `https://www.googleapis.com/auth/calendar`, puis mets à jour et enregistre.

Ce [champ d’application Google Agenda](https://developers.google.com/workspace/calendar/api/auth)
autorise la lecture, la modification, le partage et la suppression définitive des agendas accessibles,
dans les limites des droits du compte. Le connecteur vérifie ce champ exact. Les variantes
`calendar.readonly` et `calendar.events` seules ne suffisent pas. Les droits réglés dans Mika ne réduisent
pas la portée du jeton Google.

Voir [l’écran de consentement](https://developers.google.com/workspace/guides/configure-oauth-consent)
et [les règles d’audience](https://support.google.com/cloud/answer/15549945).

## 3. Créer les identifiants OAuth

Dans **Google Auth Platform › Clients › Créer un client**, choisis le type retenu à l’étape 1 et donne-lui un nom.
Avec l’assistant personnel, fais ce choix directement dans l’assistant.

- Pour une **Application Web**, ajoute l’URI complète dans **URI de redirection autorisés**.
  Le serveur Python échange le code. Tu peux laisser **Origines JavaScript autorisées** vide pour ce flux.
- Pour une **Application de bureau**, garde le retour en boucle locale. Le client OAuth du serveur suffit
  aussi lorsque la connexion est lancée depuis l’application Android de Mika.

**Usage par une IA.** Google propose la case *Use this client for an AI-powered agent* pour les actions ou
lectures effectuées par un agent. Réserve un client ainsi déclaré à cet usage. Pour une application qui combine
actions humaines directes et actions d’un agent, Google demande deux clients distincts.
**Mika ne sait actuellement enregistrer qu’un client Google par serveur.** Créer deux clients dans Google Cloud
ne suffit donc pas à séparer les flux. Avant de proposer les deux usages ensemble, il faut adapter le connecteur.
Voir les [consignes Google sur les clients OAuth et les agents](https://support.google.com/cloud/answer/15549257).

Clique sur **Créer** et conserve immédiatement **l’identifiant du client** (finissant par
`.apps.googleusercontent.com`) et **le secret du client** dans un gestionnaire de secrets.
Si tu télécharges le JSON, garde-le hors du dépôt et des répertoires servis par le site.
Google ne réaffiche ensuite qu’une partie du secret. Mika attend les deux valeurs, même en mode bureau.

## 4. Enregistrer le client sur le serveur

Dans la console opérateur, ouvre **Agendas › Paramètres** (roue dentée) **› Application Google**,
à l’adresse `/admin/agendas/parametres#google`.

1. Renseigne **Identifiant client** et **Secret client**.
2. Coche **Un client « Application Web » (retour direct)** uniquement pour le client Web.
3. Clique sur **Enregistrer**. Vérifie que la mention **réglée** apparaît.

Le retour automatique exige à la fois un site HTTPS et un client Web déclaré comme tel dans Mika.
Si tu gardes un client de bureau sur un site HTTPS, laisse la case décochée et colle l’adresse de retour
à chaque nouvelle connexion Google.

Le secret est chiffré dans les réglages du serveur. Aucun fichier JSON ni variable d’environnement OAuth
Google n’est lu pour l’agenda. Ne mets jamais le secret dans le code ou dans une variable `VITE_*`.

Pour utiliser la ligne de commande, arrête d’abord le serveur et utilise le même dossier de données et le même
environnement que le service. La [fonction mika du guide d’installation](../README.md) les reprend pour
`mika agenda google`, qui affiche le type, l’identifiant et le format du retour en masquant le secret.

Pour une installation locale, voici une variante sous Bash depuis le dossier `backend/`.
La saisie masquée évite d’inscrire le secret dans l’historique. Préfère la console sur une machine partagée,
car les arguments du processus peuvent être visibles. Évite de passer le secret à `sudo`, qui peut les journaliser.

```bash
read -r -p "Identifiant du client Google : " client_id
read -r -s -p "Secret du client Google : " client_secret
printf '\n'
.venv/bin/python -m mika agenda google "$client_id" --secret "$client_secret" --web
unset client_secret client_id
.venv/bin/python -m mika agenda google
```

Omets `--web` pour un client de bureau. Relance le serveur après la configuration en ligne de commande.
Un changement d’identifiant demande de reconnecter les comptes.

## 5. Connecter un agenda et vérifier le résultat

1. Dans ton espace personnel, ouvre **Paramètres › Agendas › Brancher un agenda › Google Agenda**.
   Clique sur **Se connecter à Google** et choisis le compte autorisé.
2. Vérifie l’application et les droits demandés. Pour poursuivre, accorde l’accès à l’agenda.
   Mika utilise OAuth 2.0 avec PKCE et demande un accès hors connexion afin de synchroniser les événements
   lorsque le navigateur est fermé. Le serveur chiffre le jeton de renouvellement de chaque compte.
3. Termine dans les **15 minutes**, avec le même compte Mika qui a commencé la connexion.
   - **Web avec session ouverte** — Google revient sur la page « Google Agenda est connecté ». Ferme l’onglet.
   - **Bureau** — le navigateur indique que `127.0.0.1` est inaccessible. Copie l’adresse entière depuis la
     barre d’adresse, colle-la dans le champ de Mika et clique sur **Valider**.
   - **Android sans session web** — si la page « Encore une étape » apparaît, colle son adresse complète dans
     l’application qui a lancé la connexion. Cette adresse contient un code confidentiel.
4. Attends la première synchronisation. Dans **Choisis tes agendas**, décoche ceux que Mika ne doit pas
   utiliser, puis clique sur **Terminé**. Tu peux [modifier cette sélection](agendas.md#vérifier-la-connexion) ensuite.
   Vérifie un rendez-vous connu dans l’Agenda. Au besoin, ouvre **Plus › Synchroniser maintenant** sur le compte.
   Vérifie les actions autorisées dans **Outils › Droits**.

Pour retirer la connexion, ouvre **Régler › Déconnecter** sur le compte. Si Google était injoignable,
vérifie aussi les [connexions de ton compte Google](https://myaccount.google.com/connections).

## 6. Ouvrir le service au public

**Publier l’application** dans **Audience** fait passer le projet externe en production. La validation
par Google est une démarche distincte. L’exception pour un usage personnel ou un cercle de proches ne couvre
pas un service ouvert au public.

1. Vérifie la séparation des usages humain et IA décrite à l’étape 3. Évalue aussi si le connecteur peut
   demander des droits plus restreints. Une modification des champs exige d’adapter le code.
2. Prépare une page d’accueil publique et une politique de confidentialité. Décris la synchronisation, les
   données conservées, leur suppression et les éventuels transferts à un fournisseur de modèle.
   Vérifie la propriété des domaines utilisés et ajoute les liens dans **Branding**.
3. Dans le projet de production, publie l’application et fais valider puis publier son identité visuelle.
   Dans le **Centre de validation**, soumets l’accès au champ sensible `calendar`. Justifie chaque usage et
   explique pourquoi une portée plus étroite ne convient pas. Prépare une vidéo YouTube non répertoriée
   montrant en anglais le consentement, le client et les fonctions qui utilisent l’accès.
4. Suis la décision dans le Centre de validation avant d’ouvrir les connexions au public.

Consulte la [procédure de validation des accès sensibles](https://developers.google.com/identity/protocols/oauth2/production-readiness/sensitive-scope-verification)
et les [règles Google Workspace sur les données](https://developers.google.com/workspace/workspace-api-user-data-developer-policy).

## Dépannage

| Symptôme | Vérification |
| --- | --- |
| `redirect_uri_mismatch` | Compare protocole, hôte, port, chemin et barre finale avec l’URI enregistrée sur le bon client. Vérifie la case Web dans Mika. |
| `invalid_client` | Reprends l’identifiant et le secret du même client. Si le secret est perdu, ajoute un secret chez Google, remplace-le dans Mika, teste puis désactive l’ancien. |
| `access_denied`, `org_internal` ou `client_user_mismatch` | Vérifie le compte choisi, l’audience, la liste des testeurs et les règles de l’organisation. |
| Retour périmé ou refusé | Recommence après un redémarrage, une nouvelle tentative ou 15 minutes. Utilise le même compte Mika et la dernière adresse reçue. |
| `invalid_grant` ou « à reconnecter » | Vérifie notamment le mode test, la révocation de l’accès et le changement de client, puis reconnecte le compte. |
| Google refuse la synchronisation | Vérifie que Calendar API est active dans le projet du client et que la case d’accès à l’agenda a été accordée. |
