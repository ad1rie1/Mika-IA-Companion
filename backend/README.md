# Mika v2 — démarrer en local

Ce qu'il faut pour la faire tourner sur ta machine et lui parler, pas à pas.
La carte de l'architecture est dans `ARCHITECTURE.md` (ses fiches dans `docs/moteur/`), l'index de ses décisions
dans `docs/decisions.md`, et l'installation en service (systemd, MariaDB, sauvegardes, mandataire TLS) dans
`deploy/README.md`.

## 1. Installer

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -e ".[llm,memory]"     # + documents (lire les PDF), dev (les tests), mariadb, cartes (OSM), ssh (le bastion)
```

Seule l'installation éditable (`-e`) est prise en charge : sa persona et sa voix
(`persona/`) sont lues à côté de `src/` (`src/mika/app/paths.py`,
`src/mika/vocab/phrasebook.py`), et une roue ne les emporte pas.

Bubblewrap (`dnf install bubblewrap`, `apt install bubblewrap`) n'est utile
qu'à ce qui exécute du code : la Forge, les ateliers de ses projets et ses établis.

## 2. Lancer

```bash
.venv/bin/python -m mika serve
```

Elle écoute sur `http://127.0.0.1:8001` ; sa vie est rangée dans `./data/v2`
(relatif au dossier courant ; `--data <dossier>` pour un autre). Un seul
serveur par dossier : un second est refusé.

## 3. La console : ton compte, puis un modèle

Ouvre `http://127.0.0.1:8001/` (qui mène à `/admin/`).

Pour utiliser [l'éditeur 3D](../frontend/Web/docs/apparence.md) sans lancer le chat web, exécute
`npm ci` puis `npm run atelier` dans `frontend/Web/`. L'onglet se trouve dans **Réglages › Personnage › Apparence**.

1. **Le compte opérateur.** Sans aucun compte, la page de connexion le crée :
   le premier compte est opérateur — il ouvre la console et le chat. Depuis
   une autre machine que celle du serveur, la page demande le **code de premier
   démarrage** écrit dans le journal du serveur au lancement (le premier arrivé
   sur le réseau ne devient pas opérateur). (En ligne de commande, serveur
   arrêté : `mika account <nom> --operator`, le mot de passe est demandé sans
   écho.)
2. **Un fournisseur de modèles.** Réglages › Modèles de texte › Ajouter :
   son type (Claude, Claude Code, Codex, compatible OpenAI, Ollama, Ollama Cloud), le
   modèle, la clé s'il en faut une. **Le premier fournisseur déclaré la fait
   parler** : il sert « répondre » d'office, et les autres rôles (rêver,
   retenir, trier le courrier…) y retombent. « Qui sert quoi » n'est à toucher
   que pour confier un rôle à un autre fournisseur — sauf la seconde passe
   (`polish`, qui récrit ses messages comme une autrice) : elle ne se fait que
   si un fournisseur lui est confié.

Les budgets se règlent sur la fiche de chaque fournisseur, dans « Budgets » :
contexte total (messages, outils et réserve de réponse compris), plafond de
sortie, caractères par jeton. Le comptage est une estimation, pas le tokenizer
exact du modèle. Un appel en échec est journalisé et propagé : rien ne bascule
vers un autre fournisseur (ADR 0073).

Tant qu'aucun modèle ne sert « répondre », chaque message reste sans réponse ;
l'accueil de la console le dit, et `/health` aussi.

## 4. Les clients

Le client de tous les jours est `frontend/Web/` (ADR 0187) : le chat avec Mika, et
pour chaque personne qui a un compte, ses Outils, Mail, Teams, Téléphone, Carte et
Paramètres (`frontend/Web/README.md`).

```bash
cd frontend/Web
npm install
npm run dev        # http://localhost:4173
```

Il vise `http://localhost:8001` par défaut ; pour une autre adresse,
`VITE_BACKEND_ORIGIN` dans son `.env.local` (voir son `.env.example`). Le serveur
admet d'office les origines de développement (les ports 3000 et 4173 de
`localhost` et de `127.0.0.1`) ; servi d'ailleurs, ajoute `--origin <adresse du
client>` à `serve`. Garde le même nom d'hôte que le serveur (`localhost` avec
`localhost`) : le cookie de session est `SameSite=Lax`.

Connecte-toi avec le compte créé à l'étape 3, et parle-lui.

## Services facultatifs

| Service | Configuration du serveur | Côté utilisateur |
|---|---|---|
| [Notifications push Android](deploy/docs/telephone.md) | Créer le projet Firebase et installer la clé du compte de service | Installer l'APK du même projet et autoriser les notifications |
| [Google Agenda](deploy/docs/google.md) | Inscrire un client OAuth Google et le renseigner dans Agendas › Paramètres | Ouvrir Paramètres › Agendas et se connecter à Google |
| [Courrier et agendas Microsoft](deploy/docs/microsoft.md) | Garder le client fourni pour Outlook.com ou inscrire le sien dans Entra | Autoriser séparément le courrier et les agendas par code d'appareil |

Pour héberger le site, configure [HTTPS et le client web](deploy/docs/mandataire.md) avant de déclarer
l'adresse de retour de Google.

## Et ensuite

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
- **L'accueil de la console** (`/admin/`) dit ce qui attend ton attention ;
  « Pourquoi a-t-elle dit ça ? » s'ouvre depuis chacune de ses paroles. La carte
  de la console est dans `docs/console-carte.md`.
- **Tout se règle aussi en ligne de commande** : `python -m mika --help`.
- **Des variables à toi, sans les retaper** : la commande lit le `.env` du dossier
  où tu la lances (`NOM=valeur` par ligne, les commentaires en `#`), sans jamais
  écraser une variable déjà posée — par exemple `MIKA_GOOGLE_PLACES_API_KEY`, la
  clé des avis de la carte (ADR 0256 ; droits 0600, il est ignoré par git).
- **Les tests** : `pip install -e ".[dev]"`, puis `python -m pytest -q` (les tests
  longs — scénarios complets, vies de plusieurs semaines, performances — sont
  écartés par défaut : `--slow` les ajoute, `-m slow` ne lance qu'eux). `--mariadb`
  (avec `pip install -e ".[mariadb]"`) rejoue la suite sur des bases jetables d'un
  serveur MariaDB — `MIKA_TEST_MARIADB`, sinon le serveur local par son socket,
  sous ton utilisateur — et ajoute la même vie simulée vécue sur les deux moteurs
  (ADR 0101).
