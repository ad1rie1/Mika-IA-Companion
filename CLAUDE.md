# CLAUDE.md

Ce fichier guide Claude Code dans ce dépôt : comment y travailler, et où trouver le reste. Mika est une compagne IA.
Le dépôt contient son moteur psychologique (`backend/`, paquet Python `mika`) et ses clients : le web, Android et
deux extensions de navigateur.

**Les références** — elles font foi, pas ce fichier. La doc se lit par **cartes** et par **fiches** (ADR 0320) : on
lit la carte, courte, en entier ; puis la seule fiche du sujet qu'on touche ; puis les décisions qu'elle cite. On ne
lit pas un dossier de fiches « au cas où ».

- `backend/ARCHITECTURE.md` : la carte du moteur (les couches, le noyau en bref, une ligne par faculté et par
  plugin). Ses fiches sont sous `backend/docs/moteur/` : une par faculté (`facultes/`), une par plugin (`plugins/`),
  le noyau, la persistance, le démarrage, le dossier de données et l'environnement (`demarrage.md`), écrire une
  faculté ou un domaine, les gardes, les bancs, toutes les commandes (`commandes.md`) ;
- `backend/docs/decisions.md` : l'index des décisions, un titre par ligne (les « ADR » que le code cite par numéro).
  Une décision et son pourquoi : un fichier par numéro dans `backend/docs/decisions/` (`0073.md`), qu'on ouvre
  directement, sans lire l'index ;
- `backend/README.md` pour démarrer en local ; `backend/deploy/README.md` pour la mise en service ;
- dans `backend/docs/`, trois cartes : `protocole-chat.md` (`/ws`), `protocole-moi.md` (`/api/moi`, l'API par
  personne), `console-carte.md` (la console). Leurs fiches sont dans le dossier du même nom (`protocole-moi/`,
  `console/`) ;
- `.claude/rules/console.md` : les règles du thème et de la disposition de la console (ADR 0176), chargées dès qu'on
  touche un de ses fichiers ;
- `frontend/Web/README.md`, `frontend/Android/README.md`, `frontend/ExtensionChromeTeams/README.md`,
  `frontend/ExtensionChromeNavigateur/README.md`, `frontend/Assets/README.md`.

En cas de désaccord entre une doc et le code, le code fait foi : corriger la doc.

## Organisation du dépôt

| Chemin | Ce que c'est |
|---|---|
| `backend/` | Le moteur : paquet `mika`, Python ≥ 3.12. Il contient `src/mika/`, `tests/`, `persona/` (`mika.yaml`, `voix.yaml`), `deploy/` (unités systemd), `docs/` (décisions et protocoles), `tools/` (bancs de mesure du vrai modèle) et `examples/` (une app forgée). |
| `services/mika-images/` | Serveur d'images local : stable-diffusion.cpp `sd-server` (Vulkan) avec Qwen-Image 2.1, démarré à la demande par des unités systemd utilisateur. Les poids et le binaire sont dans `/mnt/games/mika-images`. Mika s'y branche comme fournisseur d'images (ADR 0061). |
| `services/mika-relaie/` | « Mika relaie » (Go) : le programme posé sur une machine d'un autre réseau, qui y prête à Mika une route SSH, des pings et des scans (ADR 0392, `backend/docs/moteur/relais.md`). Commencer par son `README.md`. |
| `frontend/Web/` | Le client web de tous les jours (Vite, TypeScript, ADR 0187) : chat et mode pro, Projets, Apps (les écrans des apps de la Forge), Mail, Teams, Agenda, Contacts, Carte, Téléphone, Outils, Paramètres, pour chaque personne qui a un compte, sur l'API par personne (`/api/moi`, `backend/docs/protocole-moi.md`). `maquette/` est la maquette validée. Commencer par son `README.md`. |
| `frontend/Android/` | L'app Android (Kotlin, Compose, paquet `fr.qwartz.mika`) : le chat, puis par un tiroir ce que fait le client web (ADR 0235), sur la même API par personne. Commencer par son `README.md` ; `maquette/` est la maquette validée. Côté serveur, voir les ADR 0062, 0067, 0077 et 0235. |
| `frontend/ExtensionChromeTeams/` | Extension Chrome MV3 « Mika · Teams » (JS sans build). Elle lit ce que Teams web reçoit déjà et pose dans Teams ce que Mika a écrit (ADR 0069). Tests : `npm test`. |
| `frontend/ExtensionChromeNavigateur/` | Extension Chrome MV3 « Mika · Navigateur » (JS sans build) : Mika ouvre et lit des pages dans le vrai Chrome de la personne, y remplit sur accord, et la personne y prend la main à distance (ADR 0402). Tests : `npm test`. |
| `frontend/Assets/` | L'art des clients (ADR 0319) : les modèles VRM (`models/`, la VRM achetée n'est jamais versionnée), l'atelier d'animation et ses mouvements, la mocap, les scripts Blender des portraits. Commencer par son `README.md`. |
| `README.md`, `discover/`, `getting-started.md` | La vitrine du dépôt, en anglais. Son pendant français, page pour page : `README.fr.md`, `decouvrir/`, `demarrer.md`. Les deux changent ensemble. |
| `scripts/ai_pipeline/` | Des agents auditent le dépôt, ouvrent des issues et les corrigent en PR, sur `backend/` et les clients. |
| `scripts/borne.sh` | La borne mémoire des commandes lourdes (voir plus bas). |
| `output/` | Captures de travail (aperçus de la console). Non versionné. |

## Règles de travail

**Le code et le dépôt**

- **Langue.** Les identifiants de code sont en anglais. Les prompts, l'interface, la documentation et les décisions
  sont en français.
- **Commits.** L'utilisateur committe lui-même (souvent des commits « update »).
- **Sessions parallèles.** D'autres sessions Claude travaillent parfois dans le même arbre. Avant de toucher un fichier
  partagé, regarder `git status` et `git log`. Ne jamais indexer un fichier qu'on n'a pas modifié.
- **Avis et relectures.** Pour donner un avis, relire ou vérifier qu'une chose est adaptée, on lit et on juge. On ne
  lance ni pytest, ni serveur, ni installation.

**La cohérence**

- **Une source par sujet.** Le moteur se décrit dans sa carte et ses fiches (`backend/ARCHITECTURE.md`,
  `backend/docs/moteur/`), ses protocoles dans `docs/`, chaque client dans son `README.md`. Ne pas recopier ailleurs
  ce qu'ils disent : y renvoyer.
- **La doc suit le code, dans le même lot.** Un changement qui modifie ce qu'une doc décrit la met à jour en même
  temps. `tests/architecture/test_docs_agree.py` confronte la doc au code (trames du chat, sous-commandes de la CLI,
  chemins cités, numéros d'ADR et leurs renvois, taille des pages).
- **Une page reste courte** (ADR 0320). Une fiche dit ce que le code ne dit pas à qui ouvre un seul fichier : le
  rôle, les règles à ne pas casser, ce qui traverse plusieurs modules, les points d'entrée. Ni les valeurs des
  constantes, ni les noms internes, ni l'histoire des lots. 20 ko au plus par page, 5 ko par décision, 400 caractères
  par ligne : au-delà, la page se coupe par sous-sujet.
- **Une décision, un fichier.** Une règle qu'on ne doit ni casser ni reproposer s'écrit dans un fichier de
  `docs/decisions/`, au numéro suivant (`NNNN.md`), sous la forme des autres, avec sa ligne dans l'index
  `docs/decisions.md` (et « Révisée par » sur celles qu'elle change). Pas de décision prise seulement dans le code.

**Les tests de `backend`**

- **L'interpréteur.** Les tests passent par `backend/.venv/bin/python -m pytest`, lancé depuis `backend/`. Le Python
  du système n'a pas le paquet.
- **Ordre de lancement.** D'abord les fichiers touchés, puis la suite par défaut, qui écarte les tests longs.
- **Les tests longs.** `--slow` les ajoute ; `-m slow` ne lance qu'eux ; nommer un fichier lance aussi les siens.
  `--slow` ne se lance que dans deux cas, et une seule fois : quand le changement touche ce qu'exercent les tests longs
  (scénarios complets du simulateur, vies de plusieurs semaines, performances, panne et rejeu), ou avant de rendre un
  gros lot. Ne pas relancer la suite complète pour confirmer.
- **Marquer un test lent.** Un test de plus de ~3 s reçoit `@pytest.mark.slow`. Si tout le fichier est long, poser
  `pytestmark = pytest.mark.slow`. Pour les trouver : `--durations=0 --durations-min=3`. Ne jamais marquer lent un test
  rapide pour le cacher. Ne jamais supprimer ni sauter un test long pour gagner du temps.
- **`--mariadb`** rejoue la suite sur des bases jetables du serveur MariaDB local ; le marqueur `sqlite_only` en
  écarte un test.
- **Volumes.** La suite compte environ 5 570 cas (`--slow` compris). Mesure du 2026-11-14 : ~28 min pour la suite
  entière, au-delà des 25 min de la borne ; le processus de pytest plafonne vers 750 Mo. Avec `--slow`, poser
  `BORNE_TEMPS=45m`, et écrire la sortie dans un fichier : tuée par la borne, elle ne laisse aucun résumé.
- **`/tmp` est un tmpfs.** Les `tmp_path` y restent en mémoire et comptent dans la borne. Gardés tous, ils pesaient
  1,7 Go à la fin de la suite et l'ont fait tuer. `pyproject.toml` ne garde donc que ceux d'un test en échec
  (`tmp_path_retention_policy = "failed"`) : ne pas revenir sur ce réglage.

**La mémoire de la machine (30 Go)**

- Toute suite complète, tout simulateur et toute sonde passent par `scripts/borne.sh` (depuis `backend/` :
  `../scripts/borne.sh .venv/bin/python -m pytest -q`).
- Ce wrapper (`systemd-run --user --scope`) fixe un plafond de 3 Go sans swap et une durée de 25 min ; seule la
  commande est tuée au-delà (code 137 ou 124). Les deux se règlent par `BORNE_MEM` et `BORNE_TEMPS`.
- Une seule suite complète à la fois sur toute la machine, et au plus deux agents en même temps. En 2026-10, onze agents
  en parallèle ont provoqué un OOM qui a emporté VS Code.

**Les pièges du travail**

- **Assertions sur le source.** Ne jamais tester avec `inspect.getsource(...)` puis `in` : cela trouve aussi les
  commentaires, qui nomment justement ce qu'il ne faut pas faire. Passer par l'AST (`ast.parse`, `lineno`).
- **Mutation.** Après avoir restauré le code muté, faire `touch` sur le fichier et supprimer son `.pyc`. Sinon le
  bytecode muté survit.
- **Un seul serveur par dossier.** Un serveur par dossier de données (verrou `mika.lock`). Ne jamais effacer
  `mika.lock`. Ne jamais tuer un processus par un motif qui figure aussi dans sa propre ligne de commande.
- **Sondes et `/tmp`.** Pas de `/tmp` pour les sondes : il est vidé au redémarrage. Chauffer les plongements avant de
  juger un rappel.

**Les fournisseurs de modèles**

- **Claude Code comme moteur.** On lance la CLI `claude -p` avec son propre login. `setup-token` et
  `CLAUDE_CODE_OAUTH_TOKEN` sont interdits : le sous-processus ne reçoit jamais ce jeton.
- **ChatGPT par Codex** (ADR 0378). `codex app-server` avec le login ChatGPT, dans sa cage. Ni `OPENAI_API_KEY`, ni
  `CODEX_API_KEY`, ni `CODEX_ACCESS_TOKEN` : Mika ne lit jamais le fichier de login de Codex.
- **Pas de repli entre fournisseurs LLM.** Un appel en échec est journalisé et propagé, sans basculer ailleurs
  (ADR 0073).
- **Dimensionnement.** Prompts et contexte se conçoivent pour l'API Claude hébergée. Ollama en local est la roue de
  secours, jamais ce qui fixe la taille.

## Commandes

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -e ".[llm,memory,dev]"   # + documents (PDF), mariadb (PyMySQL)
.venv/bin/python -m mika serve                       # http://127.0.0.1:8001 ; données dans ./data/v2
.venv/bin/python -m pytest -q                        # --slow, -m slow, --mariadb
.venv/bin/ruff check src tests && .venv/bin/lint-imports
.venv/bin/python -m mika sim run --report sim-reports                   # voie rapide du simulateur
.venv/bin/python -m mika --data data/v2 sim sonde --semaine 1 --out sonde   # une semaine, vrai modèle
.venv/bin/python -m mika --help
```

Toutes les sous-commandes et les codes de sortie : `backend/docs/moteur/commandes.md`. Le client
web : `frontend/Web/README.md` (`npm run dev` sur le port 4173 ; `npm run build` passe par `tsc`, la vraie barrière).

## Le moteur en bref

Mika est une psyché à **journal d'événements** : tout ce qui lui arrive s'ajoute au journal, et l'état de chaque
faculté s'en déduit par des fonctions pures. On peut donc rejouer sa vie, l'expliquer et la simuler.

```
app                         composition et processus : serveur, CLI, port d'entrée, console dessinée, /api/moi… ; app/domains : un dossier par domaine
inspector | sim             la console, le simulateur
runtime                     le Mind générique : ajouts, épisodes, voies, arbitre, ordonnanceur, effets, projections, santé
faculties | plugins | adapters
contracts                   le contrat public de chaque propriétaire, ses fonctions pures, le port d'entrée : rien qui agit
ports                       les interfaces que les adaptateurs implémentent et leurs types, les bases du cœur
vocab                       types de valeur partagés par au moins trois propriétaires, ou lus sans nommer le leur
kernel                      machinerie générique, sans un mot du domaine
```

Ce qui fait échouer un changement :

- **`lint-imports`** : une couche n'importe que celles du dessous ; une faculté n'importe ni une autre faculté ni un
  plugin, et l'inverse non plus (la liste d'indépendance de `pyproject.toml` les nomme un à un : tout dossier neuf de
  `faculties/` ou de `plugins/` s'y inscrit) ; les adaptateurs n'importent ni facultés, ni plugins, ni runtime ;
  facultés et plugins n'importent ni adaptateurs ni runtime ; ni le runtime ni l'inspecteur n'importent une faculté ou
  un plugin ; le runtime n'importe aucun adaptateur, l'inspecteur pas le simulateur.
- **`ruff`** : pas d'import dans une fonction ; pas de `except Exception` aveugle (sauf `runtime/boundary.py`,
  `adapters/**`, `sim/**` ; ailleurs, seulement avec `# noqa: BLE001` et sa raison) ; ni l'heure, ni le hasard, ni un
  identifiant lus directement (sauf `adapters/**`, `sim/**`, `plugins/web/server.py`, ADR 0066, et les deux modules
  d'`app` que nomme `pyproject.toml` ; ailleurs dans `app`, seulement avec `# noqa: TID251` et sa raison) : le temps
  vient de `kernel.clock`, le hasard du rng de l'événement, les identifiants de l'`IdGen` injecté.
- **Les gardes d'architecture** (`tests/architecture/`, leur table dans `backend/docs/moteur/gardes.md`), dont :
  - `Mind.append` est le seul point d'écriture ;
  - une charge utile ne porte jamais un état recalculé ;
  - un réducteur est pur et total ;
  - les facultés se lisent par des faits déclarés ;
  - tout texte gardé est un `Content` qui déclare ses `subjects=` (l'oubli doit l'atteindre) ;
  - ses phrases sont dans `persona/voix.yaml`, jamais en dur, et son nom vient de sa persona ;
  - l'installation parle français ou anglais (`MIKA_LANGUAGE`, ADR 0380 et 0381) : une phrase neuve de `voix.yaml` va
    aussi dans `voix.en.yaml`, et une phrase du code qu'un client montre ou que le modèle lit a sa traduction dans
    `backend/src/mika/lang/en/` (`backend/docs/moteur/voix.md`) ;
  - ce qui sort de la machine est une capacité, après le commit ;
  - le cadre d'`app` ne nomme aucun domaine : ce qu'`app` sait du courrier, de Teams, de l'agenda… vit dans
    `app/domains/<nom>/`, et sa fiche (`Domain`) dit ce qu'il apporte (ADR 0310) ;
  - un nom privé (`_nom`) ne se lit pas d'un autre module : ce qu'un autre module lit porte un nom public, une
    aide partagée a un module à elle (ADR 0314) ;
  - dans les projets, un sous-sujet garde ses événements, leurs réducteurs et sa projection dans son module,
    pas dans `faculty.py` (ADR 0313) ; la mémoire réduit les siens dans `faculty.py` seul (ADR 0315) ;
  - les droits d'une ressource sont à son propriétaire : son type de ligne au contrat, son calcul dans son plugin
    ou sa faculté, ses tableaux réglés dans les réglages de son domaine (ADR 0316). La garde en tient deux points :
    `Rights` n'a aucun champ au nom d'un domaine, `vocab/access.py` ne déclare aucune ligne d'un seul domaine ; un
    calcul ajouté à `vocab/rights.py` ou un tableau rangé par `app/settings.py` ne tiennent qu'à la règle.

La composition (facultés, plugins, politiques d'épisode, arbitrage, modes) est dans `app/composition.py`. Pour écrire
ou ajouter une faculté : `backend/docs/moteur/ecrire-une-faculte.md` ; pour ajouter un domaine (son dossier, sa
fiche, ses parts) : `backend/docs/moteur/ecrire-un-domaine.md`.

## Tester

- **Où ils sont** : `tests/unit/` (le gros), `contract/` (les adaptateurs), `protocol/`, `scenarios/` (déterminisme,
  voie rapide, deux moteurs), `property/`, `architecture/`, `browser/console.cjs` (Playwright).
- **Leur nom** : un fichier de tests se nomme d'après ce qu'il garde, jamais d'après l'audit ou le jalon qui l'a fait
  naître.
- **Les montages** :
  - `conftest.make_mind(tmp, faculties, clock=…)` donne un Mind nu ;
  - `tests/fixtures/mika.py::build(tmp, respond)` donne le vrai Kernel composé, avec `boot`, `connect`, `befriend`,
    `said`. La seconde passe (ADR 0114) y est coupée par défaut : `polish=True` ;
  - `tests/fixtures/harness.py` donne des facultés jouets.
- **Les bancs de mesure** (`tools/`) mesurent le vrai modèle par la CLI Claude Code : la lecture `[EN_FACE]`, le
  tempérament, la conversation (ADR 0112), le travail sur un projet (ADR 0145), le profil (ADR 0156). Comment les
  lancer et ce que chacun mesure : `backend/docs/moteur/bancs.md`. Tout changement de sa voix se mesure au banc de
  conversation. Une mesure réelle du banc de travail ou du banc du profil coûte des dizaines à des centaines
  d'appels Opus : la demander d'abord.
- **La sonde** (`sim sonde --semaine 1|2`) fait vivre une semaine au vrai modèle configuré ; elle refuse `claude_code`.
  Après une sonde réelle, on corrige tout ce qu'elle montre, puis on revalide en réel.

## À savoir

- **`--data` est relatif au dossier courant.** Lancé ailleurs, un nouveau `data/v2` vide naît. Un second serveur sur le
  même dossier sort avec le code 3.
- **Les commandes CLI qui écrivent les réglages** (`account`, `token create`, `llm`, `mail`…) ne prennent pas le verrou.
  La doc dit de les lancer serveur arrêté ; rien ne l'impose (`token revoke` marche serveur lancé). Seul `mail remove`
  le prend (il efface aussi le cache de la boîte, ADR 0339) : serveur lancé, il sort avec le code 3.
- **Les opérateurs.** `mika account` sans `--operator` ne crée jamais d'opérateur. Seul le premier compte créé par le
  web (`/auth/bootstrap`) l'est d'office.
- **`serve --host`** autre que la boucle locale, `0.0.0.0` ou `::` vide l'adresse du relais MCP : les appels Claude Code
  échouent.
- **Claude Code.** Une boucle d'outils ne reprend pas après un redémarrage. Le plafond de quota vaut pour les appels de
  fond.
- **En service** : code dans `/opt/mika/backend`, données dans `/var/lib/mika`, environnement dans
  `/etc/mika/mika.env`, unités `mika.service`, `mika-backup.timer` et `mika-cartes.timer` (les cartes, toutes les deux
  semaines, ADR 0295). Une commande lancée à la main
  (`sudo -u mika … python -m mika`) ne lit pas `mika.env` : passer par la fonction `mika` de `deploy/README.md`, sinon,
  avec MariaDB ou `MIKA_SECRET_KEY`, elle crée des fichiers SQLite ou un nouveau `secret.key`. La restauration
  travaille dans le dossier de données même (ADR 0125).

## Les clients

- **Web** (`frontend/Web/`) : lire son `README.md`. `npm test` (vitest) et `npm run build` (`tsc`, puis Vite).
- **Android** (`frontend/Android/`) : la conversation (fichiers dans les deux sens, Mika en 3D native avec Filament,
  portraits pré-rendus en repli), puis par le tiroir Projets (ADR 0296), Apps (ADR 0322), Mail, Teams, Carte (MapLibre),
  Téléphone, Outils et Paramètres (ADR 0235). Lire son `README.md` ; les icônes et le style de la carte se tirent de la maquette et
  du web par `frontend/Android/tools/icones.py` et `frontend/Android/tools/carte_style.mjs` (`--check`).
- **Extensions** (`frontend/ExtensionChromeTeams/`, `frontend/ExtensionChromeNavigateur/`) : lire leur `README.md`.
