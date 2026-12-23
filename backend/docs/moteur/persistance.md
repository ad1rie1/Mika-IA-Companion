# La persistance : les bases, la sauvegarde, l'oubli

SQLAlchemy et Alembic, sur SQLite (les tests, le simulateur, le jumeau) comme sur MariaDB (sa vie en service).

| | |
|---|---|
| Cibles et moteurs | `adapters/database.py` (`Target`), `app/schema.py` (`targets`, `migrate_data`, `SchemaDrift`) |
| Entités | `ports/sql.py` (`MindBase`, `ViewsBase`, `database`, `Key`, `Prepared`), `ports/journal.py` |
| Révisions | `app/migrations/<base>/` ; `python -m mika.app.schema revision <base> "<message>"` |
| Projections | `runtime/projections.py` (`projection_table`, `create_view`) |
| Sauvegarde | `app/backup.py`, `app/backup_server.py` (MariaDB) ; `mika backup`, `verify`, `restore` |
| Décisions | 0024, 0045, 0054, 0059, 0062, 0073, 0101, 0106, 0125, 0212, 0289, 0310, 0329, 0331 |

## Les règles à ne pas casser

- **Rien ne s'ouvre avant les migrations**, puis chaque base est vérifiée : ce qu'on ne sait pas compléter seul
  refuse le démarrage en le nommant (`SchemaDrift`), jamais une base marquée à jour sans l'être.
- **Une projection n'est pas une migration** : ses tables (`projection_table`) portent leur version dans leur nom et
  évoluent par une reconstruction, construite à côté (`nom@version`) puis basculée.
- **Le même SQL sur les deux moteurs** : `test_sql_portable.py` refuse ce que MariaDB lirait autrement ;
  `tests/scenarios/test_engines_agree.py` vit la même vie sur les deux.
- **L'oubli atteint tout** ce qui nomme le sujet, et une projection reconstruite ne le fait pas revenir.
- **La lecture du magasin, un fil à la fois** : la boucle et les fils à part (`asyncio.to_thread`, le courrier en
  direct) lisent sur la même connexion, par `Kept.run` (`adapters/database.py`), qui les fait passer un à un — une
  connexion PyMySQL ne se partage pas — et annule après une erreur la transaction restée invalide. Ne jamais rendre
  la connexion nue à un appelant (`tests/unit/test_store_reads_across_threads.py`, avec `--mariadb`).
- **Changer le repli d'un texte, c'est réécrire ce qui est gardé replié** (`kernel/text.py::fold`, ADR 0212).

## Les bases

- `mind` : journal, contenus, instantanés, file de sortie, projections T0, comptes, réglages. Sa vie, sauvegardée.
- `views` : projections différées, vecteurs, registre des appels, traces, séries. Jetable.
- Une base par domaine qui a son monde (`mail`, `feeds`, `teams`, `contacts`, `agenda`, `vault`, `bastion`), déclarée par sa
  fiche (`Base`) : schéma, migrations et sauvegarde la prennent de là sans la nommer (ADR 0310).
- `vault`, le coffre (ADR 0329) : rien de lisible pour une valeur scellée — l'adaptateur reçoit le sceau des réglages
  (`ports/vault.py::Sealer`) et scelle avant d'écrire ; une archive garde la base telle quelle, scellée, et la clé
  suit les règles de celle des réglages.
- `bastion`, les serveurs de chacun (ADR 0331–0334) : aucun secret — un compte cite une entrée du coffre, une commande
  s'y range masquée, un relais par la seule empreinte de sa clé (ADR 0392) ; ses écrans vont sous `bastion/`. Sa garde et son oubli : `docs/moteur/bastion.md`.
- Une table stable est une entité du paquet qui la possède (`MindBase`, `ViewsBase`, ou `database("mail")` dans
  `adapters/mail/models.py`). Une clé est une `Key(n)`, bornée.
- Un événement qu'une projection différée n'a pas su appliquer va en quarantaine (`projector_quarantine`), avec la
  nature de la cause, jamais son texte.
- Hors des bases et du journal, sauvegardés avec `mind` : `partages/` (ADR 0062), `pieces/` (ADR 0106),
  `documentation/` (ADR 0289). Le dossier entier : `docs/moteur/demarrage.md`.

## Sauvegarder et restaurer (ADR 0024, 0045, 0125)

- Une sauvegarde rejoue sa copie au vrai noyau et en garde l'empreinte ; une restauration la revérifie avant de
  toucher au dossier, sous son verrou, et met l'ancien contenu de côté.
- Sur MariaDB, une copie SQL de chaque base (`mariadb-dump`), vérifiée dans une base de travail.

## L'oubli (ADR 0024, 0045, 0073)

- L'oubli d'un sujet (console ou `mika forget`) emporte ses textes, ses archives, ses caches, ses alias, et ce
  qu'une projection lui avait rattaché. Un nom oublié (`name:…`) devient un jeton opaque dans le journal.
- Les tranches qui rangent quelque chose sous sa clé le retirent (`kernel.subject_forgotten`). Son adresse reste,
  déliée, et son lien aussi ; un compte qui existe garde son fil.
- Sur des années, le rappel et l'index des vecteurs restent en temps borné (ADR 0054, 0059).
- Un effacement ciblé n'est pas un oubli (ADR 0341, un projet supprimé). Il efface les contenus d'événements
  nommés, dans la transaction de l'ajout qui le demande (`AppendBatch.erase`, par l'intervalle de leurs références
  sur la clé primaire), puis les traces de leurs épisodes, rien d'autre ; les enveloppes restent.
