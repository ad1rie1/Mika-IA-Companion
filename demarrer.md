<p align="center"><a href="README.fr.md">← Mika</a>　·　<b>Français</b>　/　<a href="getting-started.md">English</a></p>

<p align="center"><img src=".github/readme/mika-joyeuse.webp" width="116" alt="Mika sourit"></p>

# Premiers pas avec Mika

**Tu as déjà un compte ?** Ouvre le lien fourni par la personne qui héberge Mika. Connecte-toi et choisis **Chat**.

**Tu veux l’héberger chez toi ?** Commence par [installer Mika sur Linux](#installer-mika-sur-linux).
Les adresses `localhost` de ce guide fonctionnent sur le PC où tu la lances.

## 🚀 L'essayer

Essaie de lui parler d’un projet qui te tient à cœur. Voici un premier échange à tenter sans connecter aucun service.

> J’aimerais voir une pluie d’étoiles filantes pour la première fois. Qu’est-ce que tu emporterais pour passer la nuit dehors ?

Puis précise ce qui change la donne.

> On y va à vélo. Tu peux me faire une liste pour un seul sac à dos et me l’envoyer dans un fichier texte ?

Tu peux ouvrir le fichier directement dans le chat. Si tu as déjà ton compte, tu peux aussi [continuer sur Android](#retrouver-mika-sur-android).

## Installer Mika sur Linux

Prépare **Git**, **Python 3.12 ou plus** avec `venv`, **Node.js 24** (ou la version 22 à partir de 22.12) et **npm**.
Pour que Mika réponde, choisis un modèle de langage. Tu peux utiliser un modèle installé avec Ollama ou la clé d’un fournisseur comme Anthropic.

### 1. Lancer Mika

Dans un terminal, télécharge le projet et démarre le serveur. Si tu as déjà le projet, ouvre son dossier et commence à `cd backend`.

```bash
git clone https://github.com/ad1rie1/Mika-IA-Companion.git
cd Mika-IA-Companion
cd backend
python3 -m venv .venv
.venv/bin/pip install -e ".[llm,memory]"
.venv/bin/python -m mika serve
```

Laisse ce terminal ouvert. Mika conserve tes données dans `backend/data/v2`.

### 2. Créer ton compte et choisir un modèle

1. Ouvre [la console](http://localhost:8001/admin/). Le premier compte créé sur le serveur peut gérer les réglages de Mika.
2. Va dans **Réglages › Modèles de texte › Fournisseurs › Ajouter**. Donne un nom au fournisseur et choisis son type.
3. Pour Ollama, démarre-le et vérifie avec `ollama list` qu’un modèle est disponible. Pour un service en ligne, saisis sa clé. Si tu utilises Claude Code ou Codex, suis les [étapes de connexion](backend/README.md#connexion-de-codex-ou-de-claude-code).
4. Clique sur **Charger la liste**, choisis le modèle et enregistre. Mika utilisera ce premier fournisseur pour te répondre.

### 3. Ouvrir le chat

Ouvre un **second terminal** dans le dossier `Mika-IA-Companion` et garde les deux terminaux ouverts.

```bash
cd frontend/Web
npm ci
npm run dev
```

Ouvre [le chat](http://localhost:4173), connecte-toi avec le même compte et [écris à Mika](#-lessayer).
Si elle reste silencieuse, consulte [l’état du serveur](http://localhost:8001/health).
Dans **Réglages › Modèles de texte › Qui sert quoi**, vérifie qu’un modèle est associé à **répondre**.

Pour relancer Mika une autre fois, reprends la dernière commande de chaque terminal depuis son dossier respectif.

## Retrouver Mika sur Android

Sur Android 10 ou plus récent, suis le [guide de construction et d’installation](frontend/Android/README.md#construire).
Dans l’application, saisis l’adresse du serveur et les mêmes identifiants que sur le Web.
Pour tester sur un téléphone branché en USB, consulte les [adresses de connexion](frontend/Android/README.md#se-connecter-au-serveur).

Tu peux discuter dès que l’application est ouverte. Pour recevoir les messages de Mika quand elle est fermée,
[configure les notifications](#connecter-ses-services).

## Lui donner ton style

Dans la console, ouvre **Réglages › Personnage › Apparence**. Essaie une coiffure, change sa tenue et regarde-la
bouger avec l’un des 21 mouvements fournis. **Comparer** te permet de revoir son apparence actuelle.
**Appliquer au chat** change son avatar pour tous les comptes sur le Web et Android.

---

## Pour la personne qui héberge Mika

Pour ouvrir Mika à d’autres appareils, suis le [guide de déploiement](backend/deploy/README.md) et
[configure HTTPS](backend/deploy/docs/mandataire.md). Garde les clés et secrets de connexion sur le serveur, hors du dépôt.

L’[installation avancée](backend/README.md#1-installer) explique comment ajouter les options `ssh` pour le bastion
et `keepass` pour importer une copie d’un coffre KeePass. Pour relier Mika à Teams Web, suis le
[guide de l’extension Chrome](frontend/ExtensionChromeTeams/README.md).

L’[atelier 3D](frontend/Web/docs/apparence.md) utilise le modèle libre. Ses [21 mouvements](frontend/Assets/animations/README.md)
se régénèrent en local sans compte Mixamo. Sans profil actif, tu peux placer ton propre modèle dans
`frontend/Assets/models/default.vrm` pour un essai local. Git ignore ce fichier, mais les navigateurs peuvent le télécharger si le serveur le propose.

### Connecter ses services

Chaque service est facultatif. Les guides expliquent aussi comment vérifier la connexion.

| Si tu veux… | Ce qu’il faut préparer |
|---|---|
| [Recevoir les notifications Android](backend/deploy/docs/telephone.md) | Une application Firebase par variante Android et un compte de service côté serveur. |
| [Synchroniser Google Agenda](backend/deploy/docs/google.md) | Un client OAuth de bureau pour un essai local ou un client Web pour un retour direct en HTTPS. Mika accepte un seul client par serveur. Vérifie les [conditions d’usage avec une IA](backend/deploy/docs/google.md#3-créer-les-identifiants-oauth). |
| [Connecter Outlook, Hotmail ou Microsoft 365](backend/deploy/docs/microsoft.md) | Le client fourni pour un compte personnel ou l’identifiant d’une application Microsoft Entra. Pour un agenda professionnel, [configure d’abord l’annuaire via l’API de Mika](backend/deploy/docs/microsoft.md#agendas). L’assistant de création utilise l’annuaire des comptes personnels. |

### Configurer la carte

Dans **Réglages › Tous les réglages › Carte et téléphone**, commence par le fond de carte. Les deux clés d’API sont facultatives.

| Si tu veux… | Où aller |
|---|---|
| [Charger OpenStreetMap](backend/deploy/docs/cartes.md) | Dans **Carte de sa position**, choisis le fond. Règle la recherche dans **Lieux et adresses** et le calcul des trajets dans **Itinéraires**. Tu peux commencer par la zone de Nantes. |
| [Trouver des visites et des événements](backend/deploy/docs/cartes-tourisme-avis.md#datatourisme) | Colle la clé dans **Données touristiques (DATAtourisme)** ou définis `MIKA_DATATOURISME_API_KEY` sur le serveur. |
| [Afficher les notes, horaires et avis Google](backend/deploy/docs/cartes-tourisme-avis.md#google-places) | Si ton contrat le permet, colle la clé Places API (New) dans **Avis (Google)** ou définis `MIKA_GOOGLE_PLACES_API_KEY` sur le serveur. |

**Pour une nouvelle installation avec facturation dans l’Espace économique européen, laisse Google Places désactivé.**
Mika associe les avis à la carte et les conserve en cache. Les [conditions Google, § 15](https://cloud.google.com/terms/maps-platform/eea/maps-service-terms)
restreignent ces usages. OpenStreetMap et DATAtourisme fonctionnent sans cette clé.

Pour contribuer au code, ouvre la [documentation du moteur](backend/ARCHITECTURE.md), du [Web](frontend/Web/README.md) ou d’[Android](frontend/Android/README.md).

[← Retour à la présentation de Mika](README.fr.md)
