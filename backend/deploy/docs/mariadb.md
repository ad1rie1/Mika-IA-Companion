# Ses bases sur MariaDB (ADR 0101)

Sans réglage, ses bases sont des fichiers SQLite dans `/var/lib/mika`. Pour
les ranger dans un serveur MariaDB 11.8 — **sur la même machine, par son
socket** (ses lectures restent synchrones : un serveur distant ajouterait un
aller-retour à chacune) — et **dédié à Mika** (son compte crée les comptes
des apps de la Forge : sous MariaDB, ce droit vaut administration) :

```bash
sudo dnf install mariadb-server            # ou apt install mariadb-server
cd /opt/mika/backend
sudo .venv/bin/pip install -e ".[llm,memory,documents,cartes,keepass,ssh,mariadb]"
```

`/etc/my.cnf.d/mika.cnf` (Debian : `/etc/mysql/mariadb.conf.d/90-mika.cnf`) :

```ini
[mariadb]
# l'oubli (ADR 0073) : la place libérée par une suppression est remise à zéro ;
# et ne jamais activer log_bin (le journal binaire garderait ce qui a été effacé)
innodb_immediate_scrub_data_uncompressed = ON
# chaque validation sur le disque (l'équivalent de synchronous=FULL)
innodb_flush_log_at_trx_commit = 1
# de la marge pour un gros instantané ou un long mail
max_allowed_packet = 64M
# une valeur trop longue est refusée, jamais coupée (le défaut, dit ici pour qu'il reste)
sql_mode = STRICT_TRANS_TABLES,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION
character-set-server = utf8mb4
collation-server = utf8mb4_nopad_bin
# elle passe par le socket : rien n'écoute sur le réseau (le pare-feu d'un poste Fedora
# Workstation ouvre 1025-65535 au réseau local)
bind-address = 127.0.0.1
```

Puis son compte, sans mot de passe (`unix_socket` : c'est l'utilisateur
système `mika` qui se connecte) — tous les droits sur ses bases (`mika_…`),
de quoi y donner les siens à chaque app forgée, et créer leurs comptes :

```bash
sudo systemctl enable --now mariadb
sudo mariadb <<'SQL'
CREATE USER 'mika'@'localhost' IDENTIFIED VIA unix_socket;
GRANT ALL PRIVILEGES ON `mika\_%`.* TO 'mika'@'localhost' WITH GRANT OPTION;
GRANT CREATE USER ON *.* TO 'mika'@'localhost';
SQL
```

Et dans `/etc/mika/mika.env` (le chemin du socket : `/var/lib/mysql/mysql.sock`
sur Fedora, `/run/mysqld/mysqld.sock` sur Debian) :

```ini
MIKA_DATABASE_URL=mariadb+pymysql://mika@localhost/?unix_socket=/var/lib/mysql/mysql.sock
# le début du nom de ses bases (mika_mind, mika_views…)
#MIKA_DATABASE_PREFIX=mika_
```

Au démarrage, ses bases sont créées (`mika_mind`, `mika_views`, `mika_mail`,
`mika_feeds`, `mika_teams`, `mika_contacts`, `mika_agenda`) et passées à leur dernière révision ; chaque app
forgée a la sienne (`mika_forge_<app>`), et un compte du même nom qui n'a de
droits que sur elle. Rien n'est repris des fichiers SQLite d'avant : elle
repart d'une base vide.
