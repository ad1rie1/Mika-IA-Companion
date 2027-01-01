# Mika v2 — démarrer en local

Ce qu'il faut pour la faire tourner sur ta machine et lui parler, pas à pas.
Consulte aussi [l'architecture](ARCHITECTURE.md), [les décisions](docs/decisions.md) et
[l'installation sur un serveur](deploy/README.md) (systemd, MariaDB, sauvegardes, HTTPS).

## 1. Installer

Utilise Python 3.12 ou plus. Pour le chat Web et l'atelier 3D, prévois Node.js 24 LTS
(ou la branche 22 à partir de 22.12) et npm. Depuis la racine du dépôt sous Linux, lance ces commandes.

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -e ".[llm,memory]"
```

Garde l'option `-e` pour que le moteur trouve la persona et la voix dans `persona/`, à côté de `src/`.
Tu peux ajouter des options entre les crochets selon tes besoins, par exemple `documents` pour les PDF,
`keepass` pour les fichiers KDBX, `mariadb`, `cartes` pour OpenStreetMap ou `ssh` pour le bastion.

Codex, la Forge, les ateliers de code et les serveurs MCP lancés localement utilisent Bubblewrap.
Codex et les ateliers qui accèdent au réseau demandent aussi `pasta` (paquet `passt`) et `ip`
(`iproute2` sur Debian et Ubuntu, `iproute` sur Fedora). Les [prérequis système](deploy/README.md#installer)
détaillent l'installation de ces outils.

## 2. Lancer

```bash
.venv/bin/python -m mika serve
```

Le serveur écoute sur `127.0.0.1:8001` et garde ses données dans `./data/v2`, relatif au dossier courant.
Un seul serveur peut ouvrir ce dossier. Pour en choisir un autre, place `--data <dossier>` avant `serve`
et reprends le même dossier pour toutes les commandes du moteur.

## 3. Créer le compte et configurer un modèle

1. Ouvre [la console](http://localhost:8001/admin/) et crée le premier compte. Il est opérateur et donne
   accès à la console et au chat. Sur une installation accessible à distance, la page demande aussi le
   **code de premier démarrage** affiché dans le journal du serveur.
2. Ouvre **Réglages › Modèles de texte › Fournisseurs › Ajouter**. Donne un nom au fournisseur,
   choisis son type et prépare sa connexion à l'aide du tableau. Pour une CLI, connecte-toi d'abord
   comme indiqué ci-dessous.
3. Clique sur **Charger la liste**, sélectionne un modèle et enregistre la fiche.
   Le premier fournisseur déclaré sert automatiquement le rôle **répondre**.

| Type | Connexion |
|---|---|
| Ollama (local) | Démarre Ollama et vérifie avec `ollama list` qu'un modèle est installé. L'hôte par défaut est `http://localhost:11434` sur la machine du moteur. |
| Ollama Cloud | Renseigne ta clé d'API Ollama. L'hôte par défaut est `https://ollama.com`. |
| Claude (Anthropic) | Renseigne la clé d'API Anthropic et, si nécessaire, l'identifiant de l'espace de travail. |
| OpenAI ou serveur compatible | Pour OpenAI (Responses), renseigne la clé et laisse l'adresse vide. Pour un serveur compatible (Chat Completions), indique son adresse dans **Options avancées › Adresse du serveur**, par exemple `http://localhost:8080/v1`. En changeant de service, saisis sa clé ou efface l'ancienne. |
| Claude Code | Utilise la connexion de la CLI `claude` ou choisis la connexion par clé d'API. |
| ChatGPT par Codex | Utilise la connexion ChatGPT dédiée à Mika, avec la CLI `codex`. |

### Connexion de Codex ou de Claude Code

Exécute uniquement les commandes du fournisseur choisi, depuis `backend/`, avec le compte système
qui lance Mika. Les commandes `check` font un appel d'essai qui peut consommer du quota.

**Codex.** Installe la CLI `@openai/codex` et Node.js dans un emplacement système visible depuis Bubblewrap
(`/usr/bin` ou `/usr/local/bin`). Mika utilise son propre dossier de connexion, par défaut
`~/.config/mika/codex` ou `$XDG_CONFIG_HOME/mika/codex` si la variable est définie. Garde ce dossier séparé de
`~/.codex`. Sans navigateur sur la machine, ajoute `--device-auth` à la commande `login`.

```bash
.venv/bin/python -m mika codex login
.venv/bin/python -m mika codex check
```

**Claude Code.** Pour la connexion habituelle, lance `claude`, saisis `/login` si nécessaire et quitte la CLI.
Si tu as renseigné **Options avancées › Dossier de la CLI** sur une fiche enregistrée, utilise
`.venv/bin/python -m mika claude-code login` pour ouvrir ce dossier. Vérifie la connexion avec
`.venv/bin/python -m mika claude-code check`.

Si tu as plusieurs fournisseurs du même type, ajoute `--name <nom>` à `login` ou `check` pour viser la bonne fiche.

### Vérifier le modèle

Dans **Qui sert quoi**, vérifie le fournisseur de **répondre**. Deux rôles facultatifs demandent
une affectation explicite, même pour réutiliser ce fournisseur. **Rendre naturel** (`polish`) active la
seconde passe sur ses messages et **Corriger les fautes** (`correct`) active la correction dans Mail et Teams.

La rubrique **Budgets** permet de régler le contexte total, la limite de sortie et le nombre estimé de
caractères par jeton. Un appel en échec reste associé à son fournisseur (ADR 0073).
Sur [la page de santé](http://localhost:8001/health), regarde `checks.llm`. La valeur `degraded` peut
indiquer qu'aucun modèle ne sert **répondre** ou qu'un fournisseur est en difficulté.

## 4. Ouvrir le chat Web

Laisse le serveur en marche. Dans un second terminal, pars de la racine du dépôt.

```bash
cd frontend/Web
npm ci
npm run dev
```

Ouvre [le chat](http://localhost:4173), connecte-toi avec le compte de l'étape 3 et envoie un message.
Le client vise `http://localhost:8001` par défaut. Pour changer l'adresse, suis le
[guide du client Web](../frontend/Web/README.md).

La commande `npm run dev` prépare aussi [l'atelier 3D](../frontend/Web/docs/apparence.md) de la console,
dans **Réglages › Personnage › Apparence**. Pour construire uniquement l'éditeur après `npm ci`,
lance `npm run atelier` dans `frontend/Web/`.

### Passer en anglais

Le moteur et les clients sont en français par défaut. Pour l'anglais, ajoute cette ligne au fichier `.env` de
`backend/`, relance le serveur, puis recharge la page. Rien n'est à reconstruire.

```bash
MIKA_LANGUAGE=en
```

Les valeurs admises sont `fr` et `en`. Le choix vaut pour toute l'installation : les écrans, les textes du serveur, et
tout ce que le modèle lit, voix et persona comprises (ADR 0380, 0381). Il se pose de préférence avant la première
conversation : ce qui est déjà écrit (ses souvenirs, ses messages) garde sa langue. La console et les journaux
techniques restent en français.

## Services facultatifs

| Service | Configuration du serveur | Côté utilisateur |
|---|---|---|
| [Notifications push Android](deploy/docs/telephone.md) | Créer le projet Firebase et installer la clé du compte de service | Installer l'APK du même projet et autoriser les notifications |
| [Google Agenda](deploy/docs/google.md) | Inscrire un client OAuth Google et le renseigner dans Agendas › Paramètres | Ouvrir Paramètres › Agendas et se connecter à Google |
| [Courrier et agendas Microsoft](deploy/docs/microsoft.md) | Garder le client fourni pour Outlook.com ou inscrire le sien dans Entra | Autoriser séparément le courrier et les agendas par code d'appareil |
| [OpenStreetMap](deploy/docs/cartes.md) | Charger les tuiles, les polices et l’index des lieux, puis choisir un moteur d’itinéraires | Chercher un lieu et préparer un trajet dans Carte |
| [DATAtourisme](deploy/docs/cartes-tourisme-avis.md#datatourisme) | Renseigner la clé dans **Données touristiques** ou définir `MIKA_DATATOURISME_API_KEY` | Consulter les visites et les événements de la zone |
| [Google Places](deploy/docs/cartes-tourisme-avis.md#google-places) | Vérifier les conditions avant de renseigner la clé dans **Avis (Google)** ou `MIKA_GOOGLE_PLACES_API_KEY` | Laisser les avis Google désactivés pour une nouvelle installation sous les conditions EEE |

Les réglages de la carte se trouvent dans **Réglages › Tous les réglages › Carte et téléphone**.
Une clé saisie dans la console prime sur celle de l’environnement. Pour un essai local, le moteur lancé
depuis `backend/` lit aussi les variables du fichier `.env` de ce dossier. Les clés restent sur le serveur.

Pour héberger le site, configure [HTTPS et le client web](deploy/docs/mandataire.md) avant de déclarer
l'adresse de retour de Google.

## Et ensuite

Pour les commandes ci-dessous, reviens dans `backend/` et active l'environnement avec
`source .venv/bin/activate`. Pour créer un compte opérateur depuis le terminal, arrête le serveur
et lance `python -m mika account <nom> --operator`. Le terminal demande le mot de passe sans l'afficher.

- **Lui écrire** se fait par une application dédiée (`frontend/Web/`, l'application
  Android de `frontend/Android/`), avec un compte ; il n'y a pas de Telegram
  (ADR 0060). Un client natif s'authentifie par un jeton de son compte :
  l'application Android l'obtient elle-même par identifiant et mot de passe
  (`POST /auth/token`), un écran le reçoit de la console (Réglages › Comptes, la
  page de son compte, « Nouveau jeton », montré une seule fois) ou en ligne de
  commande (`python -m mika token create <compte> --label …`).
  L'application Android est une messagerie : Mika peut y écrire la première,
  application fermée comprise (une notification Firebase), et on peut s'y envoyer
  des fichiers (ADR 0062, 0077, `docs/protocole-chat.md`).
- **L'espace de chacun** : dans `frontend/Web/`, chaque personne qui a un compte
  retrouve ce qui est à elle, ou qu'on lui partage — ses boîtes, ses comptes
  Teams, ses téléphones, ses voyages, ses services MCP, ses partages — et lit ce
  que Mika peut faire pour elle (Outils), par l'API par personne
  (`docs/protocole-moi.md`) ; une opératrice y a aussi le mode pro du chat. Le
  servir en production : `deploy/README.md`.
- **Lui donner une vie importée** (un rejeu d'archives) : `mika.app.genesis` ajoute
  souvenirs, croyances et moments à l'instant courant d'un noyau démarré, et coupe
  sa vie spontanée le temps du rejeu ; sa nature (`nature: incarnee` dans la
  persona) et son nom ne viennent que de sa persona (ADR 0070).
- **La faire agir depuis un script ou un webhook** : déclare un réveil
  (Connexions extérieures › Réveils par API), génère sa clé sur sa fiche, puis
  `POST /api/wake/<nom>` avec `Authorization: Bearer <clé>` et `{"text": "…"}`,
  ou le JSON d'un service tel quel (ADR 0068, 0117).
- **Lui faire lire Teams, et y répondre à ta place** : installe l'extension de
  `frontend/ExtensionChromeTeams/` dans le navigateur où tu ouvres Teams, génère sa clé
  (dans `frontend/Web/`, Paramètres › Teams ; dans la console, Relations & échanges
  › Teams ; ou `python -m mika teams key`) et colle-la dans
  l'extension. Ses réponses sont posées dans Teams pour que tu les envoies, ou
  partent après ton accord, ou seules — selon le mode (ADR 0069).
- **Lui prêter ton navigateur** : l'extension de `frontend/ExtensionChromeNavigateur/`,
  puis sa clé et les sites où Mika peut aller dans Paramètres › Navigateur du
  client web. Une page qui l'arrête se débloque de là, même à distance (ADR 0402).
- **L'accueil de la console** (`/admin/`) dit ce qui attend ton attention ;
  « Pourquoi a-t-elle dit ça ? » s'ouvre depuis chacune de ses paroles. La carte
  de la console est dans `docs/console-carte.md`.
- **Tout se règle aussi en ligne de commande** : `python -m mika --help`.
- **Des variables à toi, sans les retaper** : la commande lit le `.env` du dossier
  où tu la lances (`NOM=valeur` par ligne, les commentaires en `#`), sans jamais
  écraser une variable déjà posée, par exemple `MIKA_DATATOURISME_API_KEY`.
  Git ignore ce fichier. Limite ses droits à `0600`.
- **Les tests** : `pip install -e ".[dev]"`, puis `python -m pytest -q` (les tests
  longs — scénarios complets, vies de plusieurs semaines, performances — sont
  écartés par défaut : `--slow` les ajoute, `-m slow` ne lance qu'eux). `--mariadb`
  (avec `pip install -e ".[mariadb]"`) rejoue la suite sur des bases jetables d'un
  serveur MariaDB — `MIKA_TEST_MARIADB`, sinon le serveur local par son socket,
  sous ton utilisateur — et ajoute la même vie simulée vécue sur les deux moteurs
  (ADR 0101).
