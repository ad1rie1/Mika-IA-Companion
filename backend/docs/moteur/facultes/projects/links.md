# Les projets : les liens de lecture et les demandes entre projets

Un projet en lit d'autres sans jamais y écrire : leurs comptes rendus, leurs décisions, une vue de leur atelier. Pour
leur demander quelque chose, il leur ouvre un ticket. Entrée : `docs/moteur/facultes/projects.md`.

| | |
|---|---|
| Liens | `faculties/projects/links.py` (`refusal`, `may_link`, `grant`, `views`), l'événement `projects.links_set` |
| Vue de l'atelier | `ports/workshop.py` (`view`), `faculties/projects/atelier.py` (`tidy_views`), le processus `projects.views` |
| Demandes | `faculties/projects/asks.py` (les règles), `faculties/projects/asks_tools.py` (`project_ask`) |
| Décisions | 0257, 0260, 0262, 0271, 0272 |

## Les règles à ne pas casser

- **Un projet n'écrit jamais dans un autre** : `ws_write` et `ws_edit` refusent la vue ; une demande est un ticket.
- **Les liens ne forment jamais de boucle**, en nombre borné : le réducteur ignore ce qui ne tient pas
  (`faculty.linked`), et `refusal` le redit à qui pose un lien.
- **Ce que donne un lien ne se garde pas** : il se relit dans les lignes d'accès du projet lu, pour le propriétaire du
  lecteur, à chaque exécution ; la vue, à chaque appel d'outil. Hors conversation, seule une ligne qui désigne ce
  propriétaire ouvre un lien, jamais la ligne par défaut.
- **La confidentialité suit le lien** (ADR 0262) : ce que le lecteur écrit prend au moins le niveau du projet lu.
- **Les personnes du projet lu ne vont jamais dans `about`** : elles se gardent dans `Project.read_about`, déclaré
  sujet de ce que le lecteur écrit, pour l'oubli seulement.

## Les liens et la vue (ADR 0257, 0260)

- Un projet lit ceux du même propriétaire, et ceux qu'un autre lui partage par une ligne d'accès. Le pose le
  propriétaire du lecteur (pour un projet à elle, qui s'occupe d'elle), sur la fiche, en confiant le projet ou en
  validant un plan.
- Un projet archivé, ou que ses lignes ne laissent plus voir, suspend le lien sans le retirer.
- La vue montre le dernier commit de la base du projet lu, jamais son dossier de travail, sous `liens/<n>/` ; rien
  n'en est dans l'atelier du lecteur ni dans une sauvegarde. Son ménage suit chaque changement de droit et se rejoue
  régulièrement (`projects.views`). Ce qu'elle montre décrit d'autres projets, jamais une consigne.

## Les demandes (ADR 0271, 0272)

- En exécution, `project_ask` ouvre un ticket chez un projet lu, si le lien donne au propriétaire du demandeur le
  pilotage sur accord ou en modification ; une même demande ne s'empile pas (`tracker.adding`).
- Le ticket naît « proposé », ou « non lu » en mode direct (réglé lien par lien, sous conditions : `asks.mode`). Il
  s'écrit au niveau le plus haut des deux projets.
- Le demandeur suit ses demandes (la section `project_asks`) ; une demande fermée réveille l'objectif qui l'a ouverte
  (`ask:<n>`, `docs/moteur/facultes/projects/triggers.md`).
