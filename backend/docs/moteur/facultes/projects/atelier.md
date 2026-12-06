# Les projets : l'atelier et son dépôt distant

Chaque projet a un atelier, un dossier à lui avec son dépôt git, distant compris. Elle y agit librement ; ce qui en
sort se propose. Entrée : `docs/moteur/facultes/projects.md`.

| | |
|---|---|
| Atelier | `faculties/projects/atelier.py` (les outils `ws_*`, les capacités `projects.networked`, `projects.push`, `projects.pull`) |
| Envoi | `faculties/projects/remote.py` (`propose_push`) |
| Port | `ports/workshop.py` (`Workshop`, `RepoHost`) |
| Adaptateur | `adapters/workshop/github.py` (le port `repo_host`) |
| Décisions | 0104, 0183, 0274, 0275, 0277, 0288, 0344 |

## Les règles à ne pas casser

- **Ce qui sort de la machine ne part jamais d'un outil** : une commande réseau (`ws_network`), un envoi, une
  récupération se proposent, et attendent l'accord selon le projet.
- **Ce qu'on approuve est ce qui partira** : la commande entière, ou le commit épinglé ; si l'atelier a changé
  entre-temps, rien ne part. Un seul envoi attend un accord à la fois.
- **L'atelier n'a qu'un occupant** : aucune exécution ne part pendant qu'une commande, un envoi ou une récupération
  sont en route.
- **Le jeton ne passe que par l'environnement de git**, et ne part vers l'API de GitHub que si `github.com` est parmi
  ses hôtes.
- **Rien ne part sans un verdict favorable pour ce commit** quand le projet demande une relecture
  (`faculty.push_reviewed`).
- **Ses outils de fichiers ont la forme de ceux de la Forge** (ADR 0344, `vocab/textedit.py`) : lire par lignes
  numérotées et par morceaux, retoucher par une liste de fragments exacts, tous ou aucun, et voir ce qui a changé
  avec un peu autour. `ws_search` cherche par `git grep` dans la cage, fichiers nouveaux compris, jamais dans ce que
  git ignore ; il dit combien il a trouvé quand il en montre moins, et une recherche arrêtée en route le dit.
- **Dans la cage, le dépôt se lit et ne s'écrit pas.** Enregistrer passe par le compte rendu ou `ws_commit` (des
  chemins au choix) ; revenir à la version enregistrée d'un fichier, par `ws_restore`, que l'adaptateur fait hors de
  la cage. Un `git` de `ws_run` qui a voulu écrire apprend ces outils.
- **Une sortie coupée le dit** : ce qu'elle lit d'une commande garde son début et sa fin, dit ce qui manque entre les
  deux et comment tout lire (`ports/workshop.py::describe`) ; jamais une fin seule qui se ferait passer pour entière.

## L'hôte (ADR 0183, 0274, 0275, 0288)

- La console lit l'hôte d'un distant GitHub (la branche, ses commits, les issues et pull requests ouvertes, l'écart) ;
  cette lecture ne va ni au journal ni sous ses yeux.
- L'hôte s'écrit de peu de façons : ouvrir et relire une pull request, ouvrir, fermer ou rouvrir une issue, y
  commenter. La seule fusion est le geste d'une personne (`docs/moteur/facultes/projects/pulls.md`).
- L'écran d'une personne lit le dépôt à une référence (`Workshop.ref_tree`, `ref_file`, `history`, `diff_of`…), dans
  les objets de git, jamais dans l'arbre de travail ; un chemin ne remonte pas, un lien symbolique n'est pas suivi.
