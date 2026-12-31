# La faculté `projects` : ses projets

Des boîtes noires qu'on pilote : des objectifs ponctuels ou constants à cadence, menés par des exécutions, dans un
atelier git par projet. Cette fiche est l'entrée ; chaque sous-sujet a la sienne (la table plus bas).

| | |
|---|---|
| Faculté | `faculties/projects/` |
| Contrat | `contracts/projects.py` (ses vues et ses mots ; aucun événement de sous-sujet) |
| Port | `ports/workshop.py` (`Workshop`, l'atelier ; `RepoHost`, l'hôte du distant) |
| Domaine | `app/domains/projects/` (réglages, console, API par personne, MCP de la documentation) |
| Protocole | `docs/protocole-moi.md` ; la console : `docs/console-carte.md` |
| Décisions | 0031, 0039, 0104, 0142, 0143, 0144, 0162, 0254, 0255, 0313, 0324, 0336, 0341 |

## Les règles à ne pas casser

- **« Fait » sans preuve n'est pas fait** pour un ponctuel : il faut un commit non vide pendant l'objectif, ou un
  outil qui produit (un brouillon de mail, une app forgée) ou vérifie (un jalon dont `milestone_reach` a réussi la
  commande, ADR 0324). Lancer `ls` elle-même, noter ou dire un jalon de sa parole ne prouve rien.
- **Ce qui sort de la machine ne part jamais d'un outil** : cela se propose en capacité, et l'accord épingle l'aperçu.
- **Elle ne fusionne jamais** ; seule une personne fusionne une pull request.
- **Un projet n'écrit jamais dans un autre** : il le lit par un lien, et lui ouvre un ticket.
- **Le cadre confié ne se modifie pas par elle** : `project_steer` ajoute un objectif ou une consigne, s'y met, met en
  pause, reprend, jamais plus.
- **Un projet où vit une app ne se clôt pas seul.**
- **L'écran et la console ne recalculent rien à côté** : ils lisent les règles pures des sous-sujets.

## Le projet et ses exécutions (ADR 0031, 0142, 0143, 0162)

- Deux sortes d'exécution : `WORK` dans son mode à elle (rôle `project`), `JOB` impersonnel (rôle `job`, sans persona
  ni affect). Le budget : 24 tours, 15 minutes ; `report_run` arrête la boucle, et au plafond sans verdict elle est
  muette, pas en panne.
- Un fil de travail du mode pro peut aussi être dans un projet et le travailler ici même, sans limite (ADR 0336) :
  `docs/moteur/facultes/projects/strand.md`.
- Des exécutions sans verdict d'affilée bloquent l'objectif ; des pannes d'affilée mettent le projet en pause. Arrêté,
  un projet à elle se dit une fois à une propriétaire (initiative `need`, sujet `stalled:<id>`).
- Elle ouvre ses projets elle-même (`start_project`, ses envies à elle bornées en nombre) et les clôt, en
  conversation ou dans un pas sur un but, jamais pendant une exécution (découragée, celle-ci conclut « blocked ») ;
  `create_project` reste à la propriétaire. Un projet à elle s'outille (`project_equip`) et répare la panne de ses
  apps (`docs/moteur/plugins/forge.md`) ; un opérateur lui branche un service MCP (`docs/moteur/plugins/mcp.md`).
- Dans un pas, l'ouverture et l'archivage vérifient la même exploration au moment d'écrire. Elle doit
  encore être active, disposer du lot de projets, sans projet issu d'elle ni filiation impossible à transmettre.
  Les personnes concernées, y compris le titulaire du but, restent protégées (ADR 0427).
- Lors d’un essai personnel local, la clôture indique le dernier commit de l’objectif, s’il existe.
  Le bilan privé vérifie le cadre et cette version avant de relire les fichiers du projet (ADR 0440).
  Une clôture ancienne sans version permet encore de relire le compte rendu.
- Archivé, un projet se supprime (ADR 0341, `faculties/projects/deletion.py`) : `projects.deleted` le sort de l'état
  et en détache les autres (`faculty.detached`). Ses projections retirent ses lignes en lisant le même événement.
  L'action déclare ce qu'efface son ajout (`Done.erase`), et un effet efface son atelier sur disque.
  Un nouveau lieu qui garde un projet doit lire `projects.deleted`, sinon il le garde.

## Ses sous-fiches

| Sous-sujet | Fiche |
|---|---|
| Le cadrage, l'ordre du travail, ce que relit une exécution | `docs/moteur/facultes/projects/framing.md` |
| Le fil pro dans un projet : y entrer, y travailler, enregistrer | `docs/moteur/facultes/projects/strand.md` |
| Qui peut quoi : lignes d'accès, pilotage, ce qui est réservé | `docs/moteur/facultes/projects/access.md` |
| L'atelier, son dépôt distant, l'hôte | `docs/moteur/facultes/projects/atelier.md` |
| Les liens de lecture, la vue de l'atelier lu, les demandes entre projets | `docs/moteur/facultes/projects/links.md` |
| Les déclencheurs d'un objectif constant | `docs/moteur/facultes/projects/triggers.md` |
| Le registre et le parcours d'un ticket | `docs/moteur/facultes/projects/tracker.md` |
| Sa documentation | `docs/moteur/facultes/projects/docs.md` |
| Les jalons | `docs/moteur/facultes/projects/milestones.md` |
| Les pull requests, leurs vérifications, la fusion | `docs/moteur/facultes/projects/pulls.md` |
| Les issues, reflet des tickets | `docs/moteur/facultes/projects/issues.md` |
| La relecture indépendante | `docs/moteur/facultes/projects/review.md` |
| À qui la main, d'un coup d'œil, l'écran d'une personne | `docs/moteur/facultes/projects/glance.md` |

## Ses mots

Une même chose y porte plusieurs noms :

- **mission** = objectif constant (`CONSTANT`) ; l'autre sorte est l'objectif ponctuel (`ONCE`) ;
- **registre** = `tracker` = `Project.board` : les tickets et les listes de suivi (à l'écran, l'onglet « Listes ») ;
- **lien de lecture** = `Project.reads`, et ce qu'il garde, `Project.ties` ; à l'écran, « Dépendances » ;
- **demande** d'un projet à un autre = un ticket qu'il ouvre chez le projet qu'il lit (`faculties/projects/asks.py`).

## Où va un sous-sujet (ADR 0313)

Ce qu'un projet tient en plus de lui-même a son module dans `faculties/projects/` : ses charges utiles, ses
événements, leurs réducteurs et sa projection y vivent, comme le registre (`tracker.py`) et la documentation
(`docs.py`) ; ses outils et sa section du prompt dans `<sujet>_tools.py` (`docs_tools.py` ; ceux du registre dans
`tracker_tools.py`, sa section du prompt encore dans `prompt.py`) ; ses vues, ses mots et ses actions de console dans
`inspect_<sujet>.py`. `faculty.py` garde le projet lui-même : la tranche, les formes que `Project` et `Objective`
embarquent, les lectures que tous en font, les événements du projet et de ses objectifs. Les sous-sujets nés avant
cette règle, dont les événements et les réducteurs étaient dans `faculty.py`, en sont tous sortis : les jalons
(`milestones.py`), les décisions techniques (`decisions.py`), les pull requests et leurs vérifications (`pulls.py`),
la fusion (`merge.py`), les issues (`issues.py`) et la relecture (`review.py`). Une garde le tient :
`tests/architecture/test_project_events_stay_with_their_subject.py`.
