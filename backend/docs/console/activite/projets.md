# La console : Projets

Ce qu'elle mène, pas à pas. Un projet est une boîte noire qu'on pilote, distincte d'un but (ADR 0031, 0133) : trois
listes, puis la fiche d'un projet, calquée sur l'écran Projets du client web (ADR 0297).

| | |
|---|---|
| Adresses | `/admin/projets/tous`, `/admin/projets/toutes_executions`, `/admin/projets/toutes_decisions` ; la fiche `/admin/fiche/project/<n°>` (son onglet : `?onglet=`) ; ses images `/admin/image/project/<n°>`, l'aperçu de l'éditeur `/admin/apercu/project/<n°>` |
| Dessin | `app/domains/projects/console/` : `tabs.py` (les listes), `subject.py` (l'en-tête, Vue d'ensemble, Administration), `goals.py`, `diagram.py`, `tickets.py`, `code.py`, `git.py`, `docs.py`, `activity.py`, `links.py`, leurs aides dans `zones.py` |
| Moteur | `docs/moteur/facultes/projects.md` et ses sous-fiches (`docs/moteur/facultes/projects/`) |
| Gardes | `tests/protocol/test_project_fiche_tabs.py` (chaque action et l'onglet qui la porte), `tests/protocol/test_drawn_fiches.py` (ce que la fiche lit à côté de sa vue, ADR 0218) |
| Décisions | 0031, 0133, 0183, 0257, 0268, 0270, 0271, 0272, 0275, 0276, 0280, 0281, 0288, 0289, 0290, 0292, 0293, 0297 |

## Les règles à ne pas casser

- **Les mêmes sources que l'API par personne** : ce que la fiche montre en barres vient de `faculties/projects/glance.py`,
  le diagramme de `faculties/projects/diagram.py`, le fil de `faculties/projects/feed.py`, « À faire » de
  `faculties/projects/todo.py`. Pas de calcul à part dans la console.
- **Chaque geste est une action déclarée**, dont la console prépare le formulaire pour l'objet choisi. Un geste porte
  l'état que la page a lu — le plan par son numéro (ADR 0272), le lien par ce qu'il lit, la fusion par le commit de
  tête : changé entre-temps, il est refusé et rien n'est défait.
- **Tout texte de l'hôte, tout contenu de fichier et tout diff est rendu en texte brut.** Un Markdown rendu ne charge
  aucune image d'ailleurs et ne mène qu'à une autre page de l'espace ; aucun script.
- **L'en-tête ne porte que les actions du projet** : jamais un formulaire d'onglet ni une action de ligne.
- **Ce qui sort de la machine attend dans À valider** avec son aperçu : une pull request proposée, une issue ou une
  note publiée chez l'hôte, un envoi au dépôt distant.
- Les adresses des onglets d'avant mènent à ce qui les a remplacés sans exécuter leur vue (`moved`) : `fichiers` à
  Code, `decisions` à Documentation › Décisions, `carnet` à Activité › Carnet ; `acces` à Administration › Accès.

## Les listes (`tabs.py`)

- **Ses projets** (`tous`, ADR 0281). Le filtre Origine distingue ses projets personnels des projets confiés,
  indépendamment du mode d’exécution. La barre d’avancement porte sur tous les projets de la sélection, pages
  suivantes comprises. Elle compte les objectifs ponctuels terminés, ouverts et bloqués. Les objectifs retirés
  et les missions récurrentes restent hors du calcul. Le lien « Qui elle devient » revient à ses aspirations.
- « À faire » regroupe ce qui t’attend pour l’origine choisie, dans l’ordre où
  s'en occuper (ses mots : `faculties/projects/inspect_todo.py`), chaque ligne menant là où elle se règle ; puis une
  rangée par projet (où il en est, mode et état, ce qui t'y attend, objectifs, prochaine et dernière exécution, pour
  qui ; le reste se déplie) ; enfin les dépendances entre projets.
- « Créer un projet » est l'action de la barre de titre et a sa page (objectifs, mode, outils, rythme, liberté, dépôt).
- **Exécutions** (`toutes_executions`) : ce qui tourne, puis le fil jour par jour — projet, objectif, verdict et
  preuve, compte rendu, commit —, chacune vers son épisode.
- **Décisions techniques** (`toutes_decisions`) : rangées par projet, filtrables par statut ; une remplacée s'estompe.

## La fiche d'un projet (`subject.py`)

- **En-tête** : son nom, son état, son mode et pour qui ; « Lancer maintenant » (ou « Reprendre »), « Donner une
  consigne », le reste sous « ⋯ » (pause, archiver, restaurer).
- **Onglets** : Vue d'ensemble, Objectifs, Tickets, Code (`git`), Documentation, Activité, Dépendances, Listes
  (seulement s'il a une liste de suivi ; son adresse marche toujours), Administration. Objectifs et Tickets disent
  leur compte.
- **Les trois zones** — une liste, le contenu en volets, un panneau — valent pour un onglet en liste et détail. Un
  choix d'élément est une adresse (`?objectif=`, `?element=`, `?vue=`), un volet un sous-onglet ; sur un téléphone, la
  liste puis le détail.

## Vue d'ensemble

- Une grille de cartes, chacune vers son onglet, chaque fait dit une fois : où il en est ; ce qui attend quelqu'un
  (un accord, son plan, une demande d'aide, ses pannes, un objectif bloqué, les tickets à toi, un point d'arrêt dit
  prêt…) ; le prochain passage et ses missions ; ses objectifs et leurs jalons ; son code (dépôt, pull requests,
  vérifications) ; ses tickets par étape ; ses dépendances ; ses dernières exécutions. Son plan, seulement s'il attend.

## Objectifs (`goals.py`, `diagram.py`, ADR 0275, 0276, 0280)

- **En liste** : à gauche « Ajouter un objectif », le filtre (`?objectifs=`), une ligne par objectif (en cours,
  missions, terminés, retirés), son plan (« Lui faire écrire un plan », « Demander une révision ») ; au centre
  l'objectif choisi (`?objectif=<n°>`), « Lancer maintenant », « Modifier », ses volets Jalons et Comptes rendus (avec
  « Sa relecture ») ; à droite ce qui le dit fini, sa branche et sa pull request, ses tickets, « Gérer ».
- Un jalon dit prêt se tranche sur sa ligne : « Valider le jalon » ou « Refuser » avec ta raison (`projects.jalon_trancher`).
- Les formulaires ne montrent que ce qui vaut pour sa sorte : « Fini quand » pour un ponctuel ; cadence et
  déclencheurs pour une mission, qui ne se coche pas.
- **En diagramme** (`?vue=diagramme`) : « Avancement » ou « Dans le temps » (`?mode=temps`, `?echelle=`), dessiné côté
  serveur en SVG ; choisir une ligne ouvre l'objectif ou le jalon dans le panneau.

## Tickets et Listes (`tickets.py`, ADR 0268, 0270, 0272, 0293)

- **Tickets** : la recherche (`?q=`), « Nouveau ticket », les filtres (`?filtre=`), une ligne par ticket ; le ticket
  choisi (`?element=#<n°>`) avec les gestes que son étape ouvre — « Accepter le ticket », « Valider le plan »,
  « Refuser », « Écarter », « Fermer », « Rouvrir » — et ses volets Description, Plan, Fil, Historique.
- À droite, son parcours en six étapes, « En bref », « Ce qui est lié » (son objectif, sa pull request, son issue) ;
  « Publier en issue chez l'hôte », « Publier une note de son fil » (une demande, dans À valider).
- **Listes** : une colonne par statut (ou `?vue=tableau`), chaque élément en carte ; le panneau : « Changer son
  statut », « Le confier », son fil ; « Ajouter », « Régler » ; un projet sans liste propose d'en créer une.

## Code (`code.py`, `git.py`, ADR 0183, 0288, 0292)

- Ses sous-onglets en adresses (`?vue=`) : Fichiers (une branche, l'arborescence, le fichier, « Déposer un fichier »),
  Commits (le diff, unifié ou côte à côte), Pull requests (Résumé, Commits, Fichiers, Échanges ; « Fusionner »,
  `projects.fusionner`), Branches, Issues (`projects.ticket_trancher`), CI.
- L'atelier face au distant (`git.py`) : les deux côte à côte, l'écart, « Pousser », « Récupérer », « Relire » ; puis
  Non enregistré, Sur le distant, Échanges, Réglages du distant.

## Documentation (`docs.py`, ADR 0289)

- **Pages** (`?page=<chemin>`, `?q=`) : l'arborescence, la page rendue par le moteur, son panneau (sommaire, dernière
  modification, versions, images) ; une version (`?version=<n>`) et « Revenir à cette version ».
- **L'éditeur** (`?modifier=1`, `?nouvelle=1`) : « Écrire | Aperçu | Les deux », une image à téléverser. Enregistrer
  nomme la version lue : un conflit se dit seulement si la page a bougé ; refusé, l'éditeur revient avec le texte tapé.
- **Images** (`?vue=images`) ; **Décisions** (`?vue=decisions`) : « Nouvelle décision », « La remplacer par une
  autre », « Retirer la décision », « Remettre en vigueur ».

## Activité (`activity.py`, ADR 0290)

- **Fil** : jour par jour ses exécutions, commits, pull requests, tickets et les gestes des personnes (`?sorte=`,
  `?objectif=`) ; le panneau : trente jours en barres, le prochain passage, qui a fait quoi.
- **Exécutions** (`?vue=executions`, `?execution=<corrélation>`) : son compte rendu, sa trace, son verdict ; ses volets
  Prompt, Outils, Appels, Décision sont les onglets de son épisode. **Carnet** (`?vue=carnet`) : notes, consignes, ce
  qui sort de la machine.

## Dépendances (`links.py`, ADR 0257, 0271, 0293)

- **Schéma** : « Il dépend de » et « Dépendent de lui », chaque lien avec son pourquoi, ce qu'il donne, le commit de sa
  vue, ses demandes ; un lien choisi (`?lien=<n°>`) : « Changer ce mot », « Lui demander quelque chose », « Ne plus le
  lire » ; « Ajouter une dépendance » (`?ajouter=1`). Chaque geste est `projects.liens`.
- **Demandes** (`?vue=demandes`) : celles qu'il a envoyées et reçues, avec leur ticket et à qui la main.

## Administration (`subject.py`)

- En sous-onglets, dans le gabarit du paramétrage : ses réglages (`projects.modifier`, dont la relecture
  indépendante et qui valide un plan), ses outils et services (`projects.outils`), **Accès** (ADR 0133 : des lignes
  lues de haut en bas, la dernière, obligatoire, le comportement par défaut ; `projects.acces`), ses tickets et ses
  issues (`projects.tickets_regler`), « Sous le capot » (ses identifiants, ce qui retient son exécution, ses plafonds,
  ses pannes).
