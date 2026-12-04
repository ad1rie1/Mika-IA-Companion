# Mika v2 en service

Ce qu'il faut pour la faire tourner sur une machine, la surveiller, la
sauvegarder et la restaurer. Les commandes supposent le dépôt dans
`/opt/mika`, les données dans `/var/lib/mika` et les archives dans
`/var/backups/mika` ; ajuste les unités si tu choisis d'autres chemins.

## Installer

```bash
sudo useradd --system --home /var/lib/mika --shell /usr/sbin/nologin mika
sudo install -d -o mika -g mika -m 0700 /var/lib/mika /var/backups/mika
sudo git clone <dépôt> /opt/mika
cd /opt/mika/backend
sudo python3 -m venv .venv                       # Python ≥ 3.12 ; développé et testé en 3.14 — garder la même
                                                 # version que le poste de développement (torch et les pilotes suivent
                                                 # les nouvelles versions de Python avec retard)
sudo .venv/bin/pip install -e ".[llm,memory,documents,cartes,keepass,ssh]"   # documents : les PDF ; cartes : pyosmium ;
                                                 # keepass : importer un .kdbx dans le coffre ; ssh : le bastion
                                                 # (asyncssh, bcrypt) ; + mariadb, plus bas
sudo dnf install bubblewrap passt iproute git   # ou apt install bubblewrap passt iproute2 git
```

Ce qui exécute du code (la Forge, les ateliers de ses projets, les serveurs MCP
lancés ici) tourne sous bubblewrap ; leur réseau, quand il est permis (la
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

`/etc/mika/mika.env` (facultatif, droits 0600) — une affectation `NOM=valeur`
par ligne, les commentaires sur leur propre ligne (systemd ne coupe pas un
commentaire en fin de ligne : il le garderait dans la valeur) :

```ini
# La clé qui chiffre les secrets rangés dans mind.db (clés d'API, jeton
# des dépôts git, mot de passe IMAP) et le coffre de chacun (vault, ADR 0329).
# Sans elle, un fichier secret.key est créé
# dans /var/lib/mika au premier démarrage — et il est sauvegardé avec le reste.
# Si tu la mets ici, sauvegarde-la à part : sans elle, les secrets sont perdus.
#MIKA_SECRET_KEY=...
```

Puis :

```bash
sudo cp deploy/mika.service deploy/mika-backup.service deploy/mika-backup.timer \
  deploy/mika-cartes.service deploy/mika-cartes.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now mika.service mika-backup.timer mika-cartes.timer   # cartes : toutes les deux semaines
```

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

**Claude Code comme fournisseur** : la CLI `claude` installée pour
l'utilisateur `mika`, puis `mika claude-code login` (le login de la CLI, jamais
un jeton) et `mika claude-code check` (un appel d'essai).

## Premier démarrage

1. Ouvre la console (`http://localhost:8001/`) ou le frontend : le premier compte créé est opérateur (ou
   `mika account <nom> --operator`, serveur arrêté, le mot de passe demandé sans écho). Depuis une autre machine
   que le serveur (derrière Caddy, avec `--behind-proxy`), la page demande le **code de premier démarrage** :
   `journalctl -u mika | grep "code de premier démarrage"` — tiré à chaque démarrage tant qu'aucun compte
   n'existe, pour que le premier arrivé sur le réseau ne devienne pas opérateur.
2. **Réglages › Modèles de texte** (`/admin/reglages/fournisseurs`) : ajoute un fournisseur (sa clé est
   chiffrée et jamais réaffichée ; « Charger la liste » propose ses modèles ; à l'enregistrement, la fenêtre du
   modèle est lue chez le fournisseur et borne le contexte, ADR 0136). Le premier déclaré sert « répondre »
   d'office, et les autres rôles y retombent — sauf la seconde passe (`polish`, l'autrice qui récrit ses messages),
   qui ne se fait que si un fournisseur lui est confié dans « Qui sert quoi ». La même table règle l'effort de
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
   Une boîte **Hotmail ou Outlook.com** refuse les mots de passe : elle entre par ton compte Microsoft (ADR 0166).
   Mika livre l'application Microsoft par laquelle elle entre (ADR 0238) : rien à inscrire. Pour la remplacer par
   celle de ton instance (inscrite dans Microsoft Entra : comptes Microsoft personnels acceptés, aucune URI de
   redirection, « Autoriser les flux de clients publics »), donne son identifiant (client ID) dans la console,
   Courrier › Paramètres › Compte Microsoft, ou par `mika mail application <client ID>` (`mika mail application`
   la montre, `--defaut` revient à celle livrée). Ajouter une boîte ne demande que son adresse et son nom (le client web,
   l'application Android) ; dans la console : Connexion « par un compte Microsoft », serveur IMAP
   `outlook.office365.com` (993, SSL), SMTP `smtp-mail.outlook.com` (587, STARTTLS), utilisateur = l'adresse,
   l'application laissée vide. Enfin, sur la fiche de la boîte, « Se connecter à Microsoft » : un code à
   entrer sur la page de Microsoft qu'elle indique. En ligne de commande : `mika mail set --compte hotmail --auth
   microsoft --imap-host outlook.office365.com --smtp-host smtp-mail.outlook.com …`, puis la connexion depuis la
   console. Une boîte peut encore déclarer sa propre application (`--client-id`), qui passe devant.

Les pièces jointes qu'on lui envoie prennent au plus 2 Gio par personne par défaut (Réglages › Paramètres avancés,
page des pièces reçues, « Place par personne »).

## Le reste, sujet par sujet

Chaque sujet a sa fiche dans `deploy/docs/` : n'ouvrir que celle dont on a besoin.

| Sujet | Ce qu'on y trouve | Fiche |
|---|---|---|
| Ses bases sur MariaDB (ADR 0101) | Ranger ses bases dans un serveur MariaDB, sur la même machine | `deploy/docs/mariadb.md` |
| Le modèle de plongements (ADR 0109) | Choisir le modèle qui fait remonter ses souvenirs | `deploy/docs/plongements.md` |
| Derrière un mandataire TLS | Les options de `serve` pour une adresse en HTTPS, la configuration du mandataire | `deploy/docs/mandataire.md` |
| Servir le client web de tous les jours | Construire `frontend/Web` en fichiers statiques, servis à côté du serveur | `deploy/docs/mandataire.md` |
| Notifications du téléphone (Firebase) | Notifier l'application fermée par Firebase, chiffré pour son seul téléphone | `deploy/docs/telephone.md` |
| L'application du téléphone (ADR 0190) | Déposer l'APK que le client web propose au téléchargement | `deploy/docs/telephone.md` |
| La carte de sa position (ADR 0193) | Extraire le fond de carte servi depuis la machine, ses polices et ses icônes | `deploy/docs/cartes.md` |
| Les lieux, les adresses et les itinéraires de l'écran Carte (ADR 0194, 0244) | L'index des lieux tiré d'OpenStreetMap, les adresses, les itinéraires | `deploy/docs/cartes.md` |
| Un Valhalla à toi, sur le portable | Construire et servir son propre service d'itinéraires | `deploy/docs/cartes.md` |
| Les données touristiques et les événements (DATAtourisme, ADR 0245) | La clé de DATAtourisme, son cache par cases | `deploy/docs/cartes-tourisme-avis.md` |
| Les avis (Google Places, ADR 0256) | La clé de l'API Places de Google, son cache par cases | `deploy/docs/cartes-tourisme-avis.md` |
| Les agendas Google et Outlook (ADR 0309) | L'application Google du serveur ; Outlook entre par celle que Mika livre | `deploy/docs/agendas.md` |
| Surveiller | `GET /health` et ce qu'il dit | `deploy/docs/exploitation.md` |
| Sauvegarder | L'archive de chaque nuit, la faire à la main | `deploy/docs/exploitation.md` |
| Restaurer | Rejouer une archive | `deploy/docs/exploitation.md` |
| Mettre à jour | Sauvegarder, tirer le code, relancer | `deploy/docs/exploitation.md` |
| Oublier quelqu'un | `mika forget`, serveur arrêté | `deploy/docs/exploitation.md` |
