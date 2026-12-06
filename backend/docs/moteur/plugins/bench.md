# Le plugin `bench` : son établi

Un dossier en cage par personne, hors de tout projet, où elle ouvre ce qu'on lui envoie et que la lecture de près ne
sait pas lire (un modèle 3D, une archive, un format rare) : elle y pose la copie d'une pièce, la regarde, écrit un
script, lance un programme dessus.

| | |
|---|---|
| Plugin | `plugins/bench/` (ses outils, la capacité `bench.network`, l'échéance de ses cartes, le ménage) |
| Contrat | `contracts/bench.py` (`BUNDLE`, `NETWORK`, `person_here` : à qui est l'établi ici) |
| Port | `ports/bench.py` (`BenchPort` ; le numéro d'un dossier, le nom d'une pièce posée, `recus/`, `reseau/`) |
| Adaptateur | `adapters/bench/` (`BwrapBench`, sur la cage de l'atelier : `adapters/workshop/`) |
| Domaine | `app/domains/bench/` (le câblage, le dossier `etablis/`) |
| Décisions | 0335 |

Ses outils (la famille `bench`, en tête-à-tête, quand elle répond) : `bench_list`, `bench_read`, `bench_write`,
`bench_run` (sans réseau), `bench_network` (sur la carte de la personne). Deux outils y posent une pièce, chez le
propriétaire de la pièce et rangés dans la même famille : `email_to_bench` (`plugins/email/tools.py`) et
`attachment_to_bench` (`faculties/attachments/tools.py`).

## Les règles à ne pas casser

- **L'établi est à la personne en face**, reconnue, en tête-à-tête (`person_here`) : ni une inconnue, ni un salon,
  ni un travail. Ses outils sont réservés à toi (`owner_only`) ; une ligne d'un opérateur peut les ouvrir à d'autres.
  Chaque outil le revérifie (`here_allowed`), poser une pièce compris.
- **Poser une pièce, c'est pouvoir la lire ici** : un mail des boîtes de qui est en face (`Boxes`), une pièce du chat
  que le verdict de sa mémoire laisse rouvrir (`_piece`). La pièce elle-même ne bouge pas : l'établi en a une copie.
- **Ce qui en revient est cité** : un fichier posé vient d'ailleurs, ce qu'un programme en tire aussi.
- **La cage est celle de l'atelier** (`docs/moteur/cage.md`) : aucun réseau ; une commande avec le réseau ne part que
  sur la carte de la personne, qui épingle la commande entière, l'établi tel qu'il était (`BenchPort.fingerprint`) et
  qui décide ; la capacité le revérifie avant de lancer. En mode pro, l'outil attend la décision (ADR 0165) ;
  ailleurs il rend la main, et la section `bench_network` dit ensuite où en est la commande. Ce qu'elle a rendu reste
  dans l'établi (`reseau/`).
- **Un exécutable reçu ne se lance jamais** (`executable_kind`, son contenu d'abord) : posé avec un avertissement
  (`executable_note`) ; rien de l'établi ne s'exécute (`cage.exec_lock`, Landlock), et aucun interpréteur
  (`RUNNERS`) ne reçoit un exécutable posé. Ce n'est pas la cage qui retient un script copié sous un autre nom : c'est
  la règle qu'elle lit à la pose.
- **L'issue revient** : hors du mode pro, une initiative due (`bench_done`, dans `OWED`) dit à la personne ce qu'a
  donné une commande acceptée, tant que ce n'est pas dit (`bench.untold`, la provenance `bench-net:`).
- **Une commande à la fois** : pendant qu'une commande tourne (ou que l'établi se vide), le serveur n'y lit ni n'y
  écrit (`BenchBusy`) — un programme ne peut pas changer un chemin pendant que le serveur le suit.
- **Rien de l'établi ne va au journal**, seules ses cartes. Un établi inutilisé depuis `idle_us` se vide entier
  (`bench.sweep`) ; oublier une personne efface son établi et vide chaque établi où une pièce venue d'elle a été
  posée (`put(…, subjects=)`, `BenchPort.forget`) ; la sauvegarde ne le prend pas.
