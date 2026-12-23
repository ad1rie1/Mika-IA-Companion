# Le paquet `app` : la composition et le processus

La couche du haut, la seule qui peut tout importer. Un module y vit pour l'une de deux raisons : il fait le processus
(le serveur, la ligne de commande, le dossier de données), ou il relie des couches que les règles d'import séparent.
La couture se fait ici, et nulle part plus bas.

| | |
|---|---|
| Les domaines | `app/domains/` : `docs/moteur/ecrire-un-domaine.md` |
| Gardes | `tests/architecture/test_frame_names_no_domain.py`, `test_changes_signalled.py`, `test_secrets_stay_out_of_the_journal.py` |
| Décisions | 0057, 0070, 0101, 0103, 0109, 0121, 0124, 0177, 0187, 0197, 0206, 0213, 0238, 0310, 0316, 0317, 0318 |

## Les règles à ne pas casser

- **Le cadre ne nomme aucun domaine** (ADR 0310) : ce qu'`app` sait du courrier, de Teams, de l'agenda… vit dans
  `app/domains/<nom>/`, et le reste d'`app` parcourt `DOMAINS` (`app/domains/__init__.py`).
- **Les réglages n'écrivent que par leur porte** (`app/settings.py`) : lire, écrire en le disant (`on_saved`),
  sceller. Un champ secret d'une part se scelle par `_sealed` et se rouvre par `_opened`, jamais à la main.
- **Un réglage d'exploitation n'est pas un paramètre** : il vit dans `mind.db` hors du journal ; ce que ses plugins en
  reçoivent (`inputs`) est journalisé, sans secret (ADR 0311, `docs/moteur/ecrire-un-domaine.md`, point 8).
- **Ce que plusieurs domaines règlent ensemble est une part du cadre**, que chacun prend par `Settings.of` : les
  applications par lesquelles on se connecte à Microsoft et à Google (`app/connections.py`, ADR 0318). Aucun domaine
  ne l'emprunte à un autre.

## Le cadre, module par module

| Module | Ce qu'il fait | Pourquoi dans `app` |
|---|---|---|
| `app/composition.py` | Les facultés et les plugins, les politiques d'épisode, les modes, l'arbitrage, l'ordre du prompt (`READING`) | La seule racine qui nomme tout le monde |
| `app/server.py` | Le processus : `build` (le noyau réel, ses ports, le web, la console, l'API par personne), `serve`, `Live` | Il assemble toutes les couches |
| `app/wiring.py` | `Wiring`, ce que `build` passe au câblage de chaque domaine : `wire` avant le noyau, `bind` après | Le serveur construit ce qu'apporte un domaine sans le nommer |
| `app/mindport.py` | `KernelPort`, le port d'entrée (`contracts/entry.py::MindPort`) que voit l'adaptateur web ; il mêle les méthodes des domaines (`PortPart`) aux siennes, et réunit les bulles de ses messages que chacun dit (`PortPart.notes`) | Il lit des facultés, qu'un adaptateur ne peut pas importer |
| `app/settings.py` | La porte des réglages, et ceux du cadre : fournisseurs de modèles, persona, droits, autrices, jetons des appareils et de la console | Il range les configurations des adaptateurs et des plugins |
| `app/connections.py` | Les applications Microsoft et Google de l'instance (`ConnectionSettings`) ; les jetons restent chez chaque domaine | Le courrier et l'agenda s'en servent sans se connaître |
| `app/settings_sections/` | Les rubriques de réglages du cadre, un module par rubrique (ADR 0197, 0206) | Un enregistrement recharge le service vivant |
| `app/console.py`, `app/console_menu.py` | La carte de la console (destinations, libellés, noms des sections, raisons, vetos, processus, effets) et son menu | L'inspecteur n'importe aucune faculté |
| `app/handmade/` | Les pages dessinées (ADR 0121, 0177) : `docs/moteur/console.md` | Elles croisent les facultés ; la composition les donne (`InspectorDeps`) |
| `app/constellation.py`, `app/constellation_layout.py` | Sa mémoire en une boule de points, et ce qui la parcourt (ADR 0103) | Elle lit la faculté `memory` |
| `app/me/` | Le cadre de l'API par personne : `docs/moteur/api-moi.md` | Elle passe par `runtime.operations`, les réglages et les ports |
| `app/cli/` | `python -m mika …`, un module par famille ; `common.py` : qui opère, un noyau relu hors ligne | Les commandes ouvrent le noyau, les réglages et les adaptateurs |
| `app/schema.py`, `app/migrations/` | Le schéma de ses bases et leurs révisions, un dossier par base (ADR 0101) | Il réunit des entités de plusieurs couches |
| `app/backup.py`, `app/backup_server.py` | Sauvegarder, vérifier, restaurer, fichiers et bases MariaDB | Une sauvegarde rejoue sa copie au vrai noyau |
| `app/preview/` | `mika console apercu` : la console en HTML sur une vie fictive, sans serveur | Il compose une Mika entière, ports simulés |
| `app/genesis.py` | La couture du jumeau (ADR 0070) : `docs/moteur/sante-genese-simulateur.md` | Il écrit les événements de la mémoire hors de la faculté |
| `app/persona.py`, `app/authors.py` | Sa persona lue pour un humain (ADR 0057) ; ses autrices et leurs flux (ADR 0124) | Ils lisent les réglages et la faculté `self` |
| `app/logs.py`, `app/datadir.py`, `app/embeddings.py`, `app/paths.py`, `app/envfile.py` | Journaux aux secrets masqués, et sans les paramètres des adresses demandées (un trajet y laisserait ses points) ; `mika.lock` ; le modèle de plongements (ADR 0109) ; les chemins de l'installation ; le `.env` | Le serveur et la ligne de commande les partagent |

## Les réglages (ADR 0310, 0316)

- Les réglages d'un domaine sont une classe de son dossier (`SettingsPart`, prise par `Settings.of`) ; une page du
  cadre qui croise les domaines les prend par son nom (`Settings.named`).
- Les tableaux de droits des ressources d'un domaine sont dans ses réglages : la porte les tire de chaque domaine à
  son ouverture, et quand une part le lui demande (`Settings.reread_rights`). Deux domaines qui disent la même sorte
  sont refusés.
- Deux enregistrements qui se croisent ne s'effacent pas : on relit puis réécrit d'un tenant sous `Settings.writing`.

## Ce qu'un domaine met dans `app`, et pourquoi

- **Une porte HTTP** (`app/domains/<nom>/desk.py` : Teams, le téléphone, les réveils) : la clé, la cadence, la forme
  du lot, puis l'ajout au journal. Un plugin n'écrit au journal que par ses décorateurs, et l'adaptateur web n'importe
  aucun plugin ; les issues sont dans `ports/gate.py` (ADR 0213).
- **Un port de réglages** (`app/domains/forge/store.py`, `app/domains/tools/store.py`) : il relie un adaptateur (l'hôte
  de la Forge, le client MCP) aux réglages.
- **Un pont** (`app/domains/agenda/her.py`) : ce qu'`app` lit chez une faculté pour un plugin qui ne la connaît pas.
- **Ce qui reste au cadre** : la passerelle des modèles et le registre des appels (ADR 0317), se connecter à
  Microsoft ou Google (ADR 0318), Ses outils, les points de prêt, le relais MCP de Claude Code, la console en MCP, la
  transcription, les notifications du téléphone, les droits lus à chaque épisode, la vie fictive de l'aperçu.

## Un sujet, plusieurs paquets

Aucun n'est un reste : chacun est à sa couche. Teams : ses événements dans `contracts/teams.py`, son interface dans
`ports/teams.py`, son monde dans `adapters/teams/`, le plugin et sa console dans `plugins/teams/`, sa porte, son API
et ses pages dans `app/domains/teams/`, ses révisions dans `app/migrations/teams/`. L'annuaire, le téléphone et les
réveils se découpent de même.
