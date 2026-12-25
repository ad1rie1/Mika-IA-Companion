# Le plugin `forge` : ses apps

Les petites apps qu'elle écrit, essaie et fait tourner, chacune dans un projet, hors de son processus.

| | |
|---|---|
| Plugin | `plugins/forge/` (`tools.py`, `access.py`, `calls.py`, `install.py`, `guide.py` ; ses écrans : `kit.py`, `screens.py`) |
| Port | `ports/forge.py` (`ForgePort`) |
| Adaptateur | `adapters/forge/` (l'hôte, sous bubblewrap ; une base par app : `bases.py` ; le coffre dans ses requêtes : `vault.py`) |
| Domaine | `app/domains/forge/` (le coffre vu de ses apps : `vault.py`) |
| Exemples | `examples/forge/veille_hn/`, `examples/forge/vitrine/` (ses écrans) |
| Décisions | 0005, 0023, 0039, 0101, 0104, 0105, 0128, 0133, 0161, 0322, 0329, 0344, 0384, 0396, 0398 |

## Les règles à ne pas casser

- **Hors processus, sous bubblewrap, sans réseau à elle** : l'hôte fait partir ses requêtes (`api.http`,
  `adapters/forge/http.py`), vers tout Internet, jamais la machine ni le réseau local (ADR 0105, 0228).
- **La confiance d'un opérateur vaut pour l'app** (ADR 0105) : une version qui touche des secrets sans validation, ou
  une promotion, est mise de côté et proposée (capacité `forge.install`) ; validée une fois, ses versions suivantes
  s'installent seules. Une app qui a des secrets ne sert en conversation que promue.
- **Influence bornée** : ce qu'une app lui signale attend dans sa file ; une panne passe par l'attention, dosée ; son
  contexte est une section citée, en zone volatile, coupée en premier.
- **Une preuve est un essai réussi** (`forge_test`, ADR 0161), jamais sa ligne de contexte ni un événement inventé.
- **Une base par app**, que l'hôte interroge pour elle sous un utilisateur qui n'a de droits que sur elle (Mika :
  `forge_db_*`). L'app n'a ni mot de passe ni socket.

## Une app suit son projet (ADR 0396)

| Son projet est… | L'app… |
|---|---|
| actif | tourne ; en panne, son projet la répare (`projects.apps`) |
| en pause | tourne encore ; en panne, elle le dit à la personne du projet (`unattended`) |
| archivé | s'arrête avec lui (`App.closed`), et repart s'il est rendu |
| archivé, et l'app est rallumée ou réécrite | devient autonome : sans projet, avec ses propres lignes d'accès |

- **C'est la Forge qui lit le projet** (`projects.archived`, `projects.restored`), jamais l'inverse : le projet ne
  sait rien de ses apps en s'archivant.
- **Une app autonome garde la personne de son ancien projet** (`App.kin`) : ce qu'elle trouve se dit à elle, jamais au
  premier propriétaire venu. Venue du projet qu'une personne avait confié, elle ne s'ouvre d'abord qu'à cette personne
  et à Mika seule (`access.vital`).
- Une app sans projet, autonome comprise, est réparée par une exploration (`faculties/goals/tend.py`).

## Ce qui l'arrête, et ce qui ne l'arrête pas (ADR 0398)

- **Un bug, cinq fois de suite**, met l'app hors service (`outcomes`, `ForgeParams.breaker`). Un service planifié et
  `on_event` ont chacun leur compte ; un service cassé n'arrête pas les autres.
- **Un dehors en panne n'est pas un bug** (`http.outage` : rien ne répond, un 5xx, un 408, un 429) : rien ne se compte,
  l'app continue d'essayer. S'il dure (`ForgeParams.outage_us`), elle est mise hors service, puis réessaie d'elle-même
  (`PROBE_US`) et repart seule au premier succès. C'est la dernière requête de l'appel qui dit d'où vient l'échec.
- **Écrire, revenir, vider, effacer attendent l'appel en cours** (`ForgeHost._settled`) : le tuer comptait contre elle.
- **Revenir en arrière remonte** : une version née d'un retour sait d'où vient son code (`from`, dans `version.json`).
- **Un résultat coupé dit qu'il l'est** (`calls.value_shown`), sinon une liste coupée se lit comme une liste entière.

## La file de signaux d'une app (ADR 0105, 0384)

- Elle la lit par lots, en tâche silencieuse, sous un quota du jour, et conclut par `forge_signals_done` : ce qu'elle
  dira à quelqu'un (`tell`), ce qu'elle note dans le carnet de l'app (`keep`, cité à la lecture suivante), ou rien.
- **C'est un travail** : rien n'en devient une pensée, sauf ce qu'elle dit l'avoir touchée, et nettement. L'émotion
  qu'une app déclare à `api.signal` reste au journal et ne compte pas.
- **Le lien d'un signal est à part** (`api.signal(…, url=…)`, `adapters/forge/signals.py`, ADR 0398) : entier, ou
  retiré avec un mot dans le journal de l'app. Le texte seul est borné.

## Ses outils et leurs accès (ADR 0133)

- Écrire et régler ses apps (`forge_*`) : le minimum vital de la famille `forge`, toi et elle seule.
- Les outils d'une app (`<app>_<outil>`, `<app>_pages`) suivent les lignes d'accès de son projet : « lecture » pour
  un outil qui le déclare (`lit: true`), « action » sinon (`app_level`). Sans projet, l'app a ses propres lignes,
  nées de son minimum vital (`access.vital`).
- Sur accord, l'appel est proposé (capacité `forge.call`) ; ce qu'il rend revient comme un contenu (`forge.answered`)
  et porte ce qu'elle en garde (`vocab.access.KEEP_FLOORS`, ADR 0128).

## Ses écrans, pour les personnes (ADR 0322)

Une app peut déclarer une `interface` : des écrans que les personnes qu'elle sert ouvrent dans leurs clients, un JSON
de blocs du kit que chaque client dessine. Ses règles, son kit, ses droits et son direct :
`docs/moteur/plugins/forge/interface.md` ; ses routes : `docs/protocole-moi/apps.md`.

## Le coffre : un mot de passe sans le voir (ADR 0329)

Ce que Mika lit pour s'en servir : `forge_help coffre`.

- **Une référence, jamais la valeur.** `api.password`, `api.totp` et `api.credentials` rendent une référence tirée au
  hasard pour l'appel (`coffre.<clé>.<partie>.<hasard>`) ; `api.login` rend l'identifiant. L'hôte remplace la
  référence au moment d'envoyer (`api.http`), dans le chemin ou la requête de l'adresse (jamais le nom de l'hôte,
  qui part en clair), un en-tête, le corps ou l'authentification Basic, encodée pour chaque endroit — **en https
  seulement**, redirections comprises. La valeur n'entre pas dans la cage : l'app ne reçoit qu'une référence, et ce
  qui revient est masqué (ci-dessous) — au mieux : une valeur que le site rend transformée ne se reconnaît plus.
- **Ce qui décide vit dans `app`** (`app/domains/forge/vault.py`, le port `ports.vault.AppVault`) : l'adaptateur ne lit
  ni la vie de Mika ni un plugin. L'hôte l'appelle depuis le fil de l'appel, sur la boucle du serveur.
- **Dans quel coffre** : celui de la personne qui a confié le projet de l'app. Une app sans projet, ou d'un projet à
  elle, n'a pas de coffre (Mika n'en a pas encore à elle).
- **Ce qui fait partir une valeur** : l'app acceptée sur l'entrée par son propriétaire (`vault.link`, demandé à la
  première requête, qui ne part pas), et qu'aucun opérateur n'a privée de sa confiance (ADR 0105) ; pour une personne
  (son écran, son outil en tête-à-tête : `ForgeHost.call(person=…)`), une entrée qu'elle a, à son niveau devant elle ;
  le niveau quand elle travaille seule (`plugins.vault.rights.at_work`) — « Le
  connaît » ne donne que l'identifiant, « Sur ton accord » demande chaque usage (`vault.use`), repris une seule fois
  dans l'heure, pour la même requête vers le même hôte ; l'hôte visé, un site de l'entrée, revérifié à chaque
  redirection. Une entrée invisible est introuvable, comme une clé absente. Refusée ou sans réponse, une app n'est
  pas redemandée avant le lendemain, un usage avant une heure.
- **Ce qui revient est masqué** (`adapters/vault/masks.py`) : la réponse, ses en-têtes, son adresse, une erreur, sous
  les formes brute, encodée pour une adresse, en base64, échappée pour du JSON ou du HTML — à chaque appel, les
  valeurs de toutes les entrées où l'app figure (`AppVault.hidden`, ouvertes sans ligne d'historique : rien ne part),
  même après un redémarrage. Une valeur de moins de 4 caractères ne se masque pas ; une réponse coupée à 5 Mo peut
  couper une forme en deux.
- **L'historique de l'entrée** dit chaque envoi (l'app, l'hôte), chaque refus et chaque accord ; le lien de l'app
  compte ses envois. « Envoyée » dit que la valeur est sortie du coffre vers cet hôte, pas que le site l'a reçue (une
  panne réseau ensuite ne la retire pas). Une app effacée ne figure plus sur aucune entrée.
