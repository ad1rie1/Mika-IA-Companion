# Mika v2 en service

Ce qu'il faut pour la faire tourner sur une machine, la surveiller, la
sauvegarder et la restaurer. Les commandes supposent le dépôt dans
`/opt/mika`, les données dans `/var/lib/mika` et les archives dans
`/var/backups/mika` ; ajuste les unités si tu choisis d'autres chemins.

## Installer

Ce guide utilise Linux avec systemd, Python 3.12 ou plus et un compte de service dédié.
Installe d’abord les outils système avec la commande de ta distribution.

```bash
# Fedora
sudo dnf install git curl rsync python3 python3-pip bubblewrap passt iproute

# Debian ou Ubuntu avec Python 3.12 ou plus
sudo apt update
sudo apt install git curl rsync python3 python3-venv bubblewrap passt iproute2
```

Vérifie la version avec `python3 --version`. Sur une installation neuve, crée le compte et les dossiers,
puis installe le moteur. Pour une instance existante, suis la [mise à jour](docs/exploitation.md#mettre-à-jour).

```bash
sudo useradd --system --user-group --home-dir /var/lib/mika --shell /usr/sbin/nologin mika
sudo install -d -o mika -g mika -m 0700 /var/lib/mika /var/backups/mika
sudo install -d -o root -g root -m 0755 /etc/mika
sudo git clone https://github.com/ad1rie1/Mika-IA-Companion.git /opt/mika
cd /opt/mika/backend
sudo python3 -m venv .venv
sudo .venv/bin/pip install -e ".[llm,memory,documents,cartes,keepass,ssh]"
```

SQLite convient au démarrage. Si tu choisis [MariaDB](docs/mariadb.md), configure-la **avant le premier
démarrage**. Le changement de moteur de base de données ne migre pas les données existantes.

Pour le chat Web et [l’atelier 3D](../../frontend/Web/docs/apparence.md), suis la
[construction du site](docs/mandataire.md#construire-le-site) avec Node.js 24 et npm depuis une copie
accessible en écriture. `npm run build` produit le chat et l’éditeur. Pour la console seule,
`npm run atelier` suffit après `npm ci --include=dev`. Déploie aussi les fichiers de l’éditeur sur le serveur
dans `/opt/mika/backend/src/mika/inspector/static/dist/appearance/`.

Pour les zips de [« Mika relaie »](../../services/mika-relaie/README.md) (un relais posé sur un autre réseau), construis
les programmes par `services/mika-relaie/construire.sh` (Go 1.26), sur le serveur ou ailleurs, et pose-les dans
`/opt/mika/services/mika-relaie/dist/`.

Codex, la Forge, les ateliers des projets et les serveurs MCP lancés ici
tournent sous bubblewrap. Leur réseau, quand il est permis (la
recherche web, une commande approuvée d'un atelier), passe par `pasta` (paquet
`passt`) et `ip` ; les ateliers sont des dépôts `git`. **Aucun n'a de repli** :
sans eux, ces fonctions échouent. Bubblewrap doit pouvoir créer des espaces de
noms utilisateur sans être setuid (le cas sur Fedora ; sur Debian/Ubuntu,
vérifier `kernel.unprivileged_userns_clone=1` et, sur Ubuntu 24.04+, le profil
AppArmor de `bwrap`).

**Le jeton des dépôts git** (console, Connexions › Dépôts Git) sert à pousser, à
récupérer un dépôt privé et — pour un projet qui passe par des pull requests
(ADR 0274) — à ouvrir et relire une pull request sur GitHub. Il ne part que
vers les hôtes qu'il déclare. Les droits qu'il lui faut, sur les seuls dépôts
des projets : avec un jeton GitHub à portée fine, « Contents » et « Pull
requests » en « Read and write » (« Metadata » en lecture vient avec) ; avec un
jeton classique, `repo`. Rien de plus : elle ne fusionne jamais, et la
protection de la branche principale chez GitHub reste la tienne.

**Fusionner une pull request depuis Mika** (ADR 0288) est le geste d'une
personne — le propriétaire du projet, ou qui s'occupe d'elle —, depuis l'écran
Projets ou la console : jamais elle, ni aucun de ses outils. Ce geste part sous
ce même jeton et ne lui demande aucun droit de plus : « Contents » et « Pull
requests » en « Read and write » (un jeton classique : `repo`). La fusion est
une fusion ordinaire (un commit de fusion), et GitHub ne la fait que si le
commit au bout de la branche est encore celui que la personne a lu. Si la
branche principale est protégée, c'est le compte du jeton qui doit avoir le
droit d'y fusionner (une règle qui exige une relecture ou des vérifications
réussies s'applique à lui comme à tout autre) ; un dépôt qui interdit les
commits de fusion refuse — la pull request se fusionne alors chez GitHub. Pour
qu'elle ne puisse jamais fusionner depuis Mika, retire ce droit au jeton chez
GitHub : la demande est refusée, et le dit.

Pour un projet dont les tickets se reflètent en issues et dont les pull
requests attendent leur CI (ADR 0275), le même jeton demande en plus, à portée
fine : « Issues » en « Read and write » (lire les issues et leurs commentaires,
en ouvrir une, la fermer, la rouvrir, y publier une note), et, en lecture
seule, « Checks » et « Commit statuses » (l'état des vérifications d'un
commit ; l'un des deux suffit si la CI n'écrit que l'un) et « Actions » (la fin
du journal d'un échec). Un jeton classique `repo` les couvre. Le journal d'un
échec se télécharge à une adresse signée, hors de l'API de GitHub : elle est
lue sans le jeton. Sans ces droits, rien ne casse : les issues ne se lisent
pas, et des vérifications illisibles ne bloquent aucune pull request.

Le fichier facultatif `/etc/mika/mika.env` est lu par systemd et par la fonction shell ci-dessous.
Si tu en as besoin, crée-le avec `sudoedit /etc/mika/mika.env`, puis applique
`sudo chmod 600 /etc/mika/mika.env`. Garde-le sous le contrôle de root. Utilise des affectations
`NOM=valeur` compatibles avec les deux lecteurs et place les commentaires sur leur propre ligne.

```ini
# La clé qui chiffre les secrets rangés dans mind.db (clés d'API, jeton
# des dépôts git, mot de passe IMAP) et le coffre de chacun (vault, ADR 0329).
# Sans elle, un fichier secret.key est créé
# dans /var/lib/mika au premier démarrage — et il est sauvegardé avec le reste.
# Si tu la mets ici, sauvegarde-la à part : sans elle, les secrets sont perdus.
#MIKA_SECRET_KEY=...

# La langue de l'installation, des écrans à ce que le modèle lit : fr (par défaut) ou en (ADR 0380, 0381).
# Ce qui est déjà écrit garde sa langue ; la console reste en français.
#MIKA_LANGUAGE=en
```

Depuis `/opt/mika/backend`, installe les unités et active le serveur et les sauvegardes.

```bash
sudo cp deploy/mika.service deploy/mika-backup.service deploy/mika-backup.timer \
  deploy/mika-cartes.service deploy/mika-cartes.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now mika.service mika-backup.timer
sudo systemctl is-active mika.service
curl -fsS --retry 10 --retry-connrefused --retry-delay 2 http://127.0.0.1:8001/health
```

Au premier lancement, le moteur peut indiquer `degraded` tant qu’aucun modèle ne sert **répondre**.
En cas d’erreur, consulte `sudo journalctl -u mika -n 50`. Si tu utilises les [cartes de France](docs/cartes.md),
active leur mise à jour avec `sudo systemctl enable --now mika-cartes.timer`. Elle s’exécute le 1er et le 15
de chaque mois et télécharge plusieurs gigaoctets.

Le serveur écoute sur `127.0.0.1:8001`. Pour l'ouvrir au réseau, place un
mandataire TLS devant (Caddy, nginx) plutôt que de changer `--host` : un autre
hôte que la boucle locale, `0.0.0.0` ou `::` vide l'adresse du relais MCP, et
les appels de Claude Code échouent.

## Les commandes à la main

Les unités chargent `/etc/mika/mika.env` ; une commande lancée à la main
(`sudo -u mika … python -m mika`) ne le lit pas. Sur MariaDB, elle travaillerait
alors sur des fichiers SQLite neufs ; avec `MIKA_SECRET_KEY`, elle créerait un
nouveau `secret.key`. Lance-les donc sous l'utilisateur `mika`, **avec**
l'environnement du service :

```bash
mika() {
  sudo sh -c 'if [ -r /etc/mika/mika.env ]; then set -a; . /etc/mika/mika.env; set +a; fi
    export HF_HOME=/var/lib/mika/cache/huggingface
    cd /opt/mika/backend && exec runuser -u mika -- .venv/bin/python -m mika --data /var/lib/mika "$@"' sh "$@"
}
mika --help
```

Les commandes qui écrivent les réglages (`account`, `token create`, `llm`,
`mail`…) se lancent serveur arrêté. La suite de ce document suppose cette
fonction.

### Claude Code et Codex

Pour ces deux fournisseurs, vérifie que la commande est accessible à l’utilisateur du service. Utilise
la fonction `mika` ci-dessus pour que le test lise les réglages de la bonne instance. Chaque commande
`check` réalise un appel de test et utilise le quota du compte.

**Claude Code** utilise par défaut la connexion de l’utilisateur système `mika`. Lance
`sudo -H -u mika claude`, saisis `/login` puis quitte. Si tu as déclaré un dossier de configuration
dédié dans la fiche du fournisseur, utilise plutôt `mika claude-code login` puis `/login` dans cette session.
Vérifie ensuite avec `mika claude-code check`.

**ChatGPT par Codex** (ADR 0378) nécessite une installation système de la CLI et de son interpréteur
sous `/usr` ou `/usr/local`. Avec Node.js et npm installés sur le serveur, exécute
`sudo npm install -g @openai/codex`, puis `mika codex login --device-auth` et `mika codex check`.
Si nécessaire, active la connexion par code d’appareil dans les paramètres de sécurité du compte ChatGPT.
La session est conservée par défaut dans `/var/lib/mika/.config/mika/codex`. Après une restauration,
refais la connexion. Si plusieurs fournisseurs utilisent la même CLI, ajoute `--name` suivi du nom de la
fiche aux commandes `login` et `check`.

## Premier démarrage

1. Sur le serveur, ouvre la console [Mika](http://localhost:8001/admin/) avant d’exposer le site.
   Le premier compte créé est opérateur (ou
   `mika account <nom> --operator`, serveur arrêté, le mot de passe demandé sans écho). Depuis une autre machine
   que le serveur (derrière Caddy, avec `--behind-proxy`), la page demande le **code de premier démarrage** :
   `sudo journalctl -u mika -n 1 --grep "code de premier démarrage"` — tiré à chaque démarrage tant qu'aucun compte
   n'existe, pour que le premier arrivé sur le réseau ne devienne pas opérateur.
2. Dans **Réglages › Modèles de texte › Fournisseurs › Ajouter** (`/admin/reglages/fournisseurs`),
   ajoute un fournisseur (sa clé est
   chiffrée et jamais réaffichée ; « Charger la liste » propose ses modèles ; à l'enregistrement, la fenêtre du
   modèle est lue chez le fournisseur et borne le contexte, ADR 0136). Le premier déclaré sert « répondre »
   d'office. Dans **Qui sert quoi**, attribue explicitement un fournisseur aux deux rôles facultatifs si tu
   veux les activer. `polish` reprend les messages de Mika et `correct` active **Corriger** dans Mail et Teams.
   La même table règle l'effort de
   réflexion de chaque rôle (vide : celui de la fiche ; `mika llm effort low polish triage caption` fait de même).
   Tant qu'aucun modèle ne sert « répondre », `/health` dit `degraded` et elle ne peut pas parler.
3. Le reste se règle dans **Réglages** (« Tous les réglages » les liste) : sa personnalité (identité, parole,
   caractère, tempérament avec ce que pilote chaque curseur, ses autrices), la configuration des plugins (courrier,
   flux, Teams, réveils…), la transcription, les comptes opérateurs, et les **paramètres avancés** : une page par
   faculté, qui dit d'où vient chaque valeur, où une surcharge se pose, bornée et journalisée. Chaque
   enregistrement laisse une ligne dans **Réglages › Historique des réglages**. On lui écrit par une application
   dédiée (le client web de tous les jours, `frontend/Web` ; l'application Android), avec un compte : il n'y a pas de robot de messagerie (ADR 0060). Un client natif
   s'authentifie par un jeton de son compte (`mika token create <compte>`).
4. Ses boîtes aux lettres : **Courrier › Paramètres**, le bouton en haut à droite du courrier
   (`/admin/courrier/parametres`) — un
   enregistrement par boîte : serveurs IMAP/SMTP, dossiers relevés, et sa voix (en son nom, en assistante, ou à ta
   place ; ton, consignes, signature ; préparer des réponses d'elle-même). « Tester la connexion » sur la fiche de
   la boîte. Une fois la boîte enregistrée, « Charger la liste », sous « Dossiers relevés », lit ses dossiers sur
   le serveur : coche ceux où elle remarque ce qui arrive. « Synchroniser tous les dossiers » tient les autres à
   jour dans la console à chaque relève, sans qu'elle les remarque (ADR 0171). En ligne de commande, serveur arrêté : `mika mail set --compte perso --address … --imap-host …
   --user … --password … --smtp-host … --voix proprietaire --nom "Ton Nom"` (`mika mail show`,
   `mika mail remove --compte perso`). Rien de ce qu'elle rédige ne part sans ton accord (À valider › Courriers à
   envoyer).
   Pour Outlook.com, Hotmail et Microsoft 365, suis le [guide Microsoft](docs/microsoft.md).
   La connexion se fait par code d'appareil. Une boîte peut préciser son propre client avec `--client-id`.

Les pièces jointes qu'on lui envoie prennent au plus 2 Gio par personne par défaut (Réglages › Paramètres avancés,
page des pièces reçues, « Place par personne »).

## Configurer les services externes

Configure uniquement les services dont tu as besoin. Les autorisations de l’agenda et du courrier
se donnent ensuite par compte. Les réglages de la carte s’appliquent à l’instance.

| Guide | À préparer une fois par serveur | Comment vérifier |
|---|---|---|
| [Push Android avec Firebase](docs/telephone.md) | Déclarer les paquets Android, activer FCM et installer la clé du compte de service côté serveur | Programmer un rappel et vérifier la réception sur le téléphone verrouillé |
| [Google Agenda avec Google Cloud](docs/google.md) | Activer Calendar API, configurer le consentement et créer un client de bureau ou Web | Connecter un compte test et retrouver un événement connu |
| [Outlook et Microsoft 365 avec Entra](docs/microsoft.md) | Utiliser le client personnel fourni ou enregistrer une application publique pour le courrier et les agendas | Tester la connexion de la boîte et synchroniser le calendrier séparément |
| [OpenStreetMap](docs/cartes.md) | Préparer le fond de carte, les polices et l’index des lieux. Régler le calcul des itinéraires séparément | Rechercher un lieu sur la carte, puis calculer un trajet |
| [DATAtourisme](docs/cartes-tourisme-avis.md#datatourisme) | Coller la clé dans **Données touristiques (DATAtourisme)** ou définir `MIKA_DATATOURISME_API_KEY` | Réchauffer la zone d’essai et vérifier un événement |
| [Google Places](docs/cartes-tourisme-avis.md#google-places) | Vérifier les conditions applicables avant d’utiliser **Avis (Google)** ou `MIKA_GOOGLE_PLACES_API_KEY` | Garder Places désactivé sur une nouvelle installation soumise aux conditions EEE |

Les clés de la carte se règlent dans **Réglages › Tous les réglages › Carte et téléphone**.
Si tu préfères les variables du service, utilise `/etc/mika/mika.env` et relance `sudo systemctl restart mika`.
Les clés de la console ont priorité. Garde-les hors du client Web et de l’APK.

L'[aide au choix des agendas](docs/agendas.md) détaille les autres possibilités, dont CalDAV et iCal.
Pour un client Google Web, commence par [configurer l'adresse HTTPS](docs/mandataire.md).
Garde le JSON de la clé privée Firebase et le secret OAuth Google hors du dépôt et du site.
Le dépôt Android ne doit recevoir que le fichier local `google-services.json` destiné à la construction.

## Le reste, sujet par sujet

Chaque sujet a sa fiche dans `deploy/docs/` : n'ouvrir que celle dont on a besoin.

| Sujet | Ce qu'on y trouve | Fiche |
|---|---|---|
| Ses bases sur MariaDB (ADR 0101) | Ranger ses bases dans un serveur MariaDB, sur la même machine | [mariadb.md](docs/mariadb.md) |
| Le modèle de plongements (ADR 0109) | Choisir le modèle qui fait remonter ses souvenirs | [plongements.md](docs/plongements.md) |
| Derrière un mandataire TLS | Les options de `serve` pour une adresse en HTTPS, la configuration du mandataire | [mandataire.md](docs/mandataire.md) |
| Servir le client web de tous les jours | Construire `frontend/Web` en fichiers statiques, servis à côté du serveur | [mandataire.md](docs/mandataire.md) |
| L'application du téléphone (ADR 0190) | Déposer l'APK que le client web propose au téléchargement | [telephone.md](docs/telephone.md) |
| La carte de sa position (ADR 0193) | Extraire le fond de carte servi depuis la machine, ses polices et ses icônes | [cartes.md](docs/cartes.md) |
| Les lieux, les adresses et les itinéraires de l'écran Carte (ADR 0194, 0244) | L'index des lieux tiré d'OpenStreetMap, les adresses, les itinéraires | [cartes.md](docs/cartes.md) |
| Un Valhalla à toi, sur le portable | Construire et servir son propre service d'itinéraires | [cartes.md](docs/cartes.md) |
| Les données touristiques et les événements (DATAtourisme, ADR 0245) | La clé de DATAtourisme et son cache par zone | [Configurer DATAtourisme](docs/cartes-tourisme-avis.md#datatourisme) |
| Les avis (Google Places, ADR 0256) | Les limites d’utilisation, la clé et la facturation de Places API (New) | [Vérifier Google Places](docs/cartes-tourisme-avis.md#google-places) |
| Surveiller | `GET /health` et ce qu'il dit | [exploitation.md](docs/exploitation.md) |
| Sauvegarder | L'archive de chaque nuit, la faire à la main | [exploitation.md](docs/exploitation.md) |
| Restaurer | Rejouer une archive | [exploitation.md](docs/exploitation.md) |
| Mettre à jour | Sauvegarder, tirer le code, relancer | [exploitation.md](docs/exploitation.md) |
| Oublier quelqu'un | `mika forget`, serveur arrêté | [exploitation.md](docs/exploitation.md) |
