# Le démarrage, le dossier de données, l'environnement

Comment `mika serve` démarre, ce que garde le dossier de données, quelles variables il lit. La mise en service :
`deploy/README.md` ; en local : `README.md`.

| | |
|---|---|
| Serveur | `app/server.py` (`serve`, `build`) ; le noyau : `runtime/bootstrap.py` (`boot`, `live`, `recover`) |
| Verrou, persona, `.env` | `app/datadir.py`, `app/persona.py`, `app/envfile.py` |
| Ses dossiers | `app/backup.py` (ceux du cadre), `Place` dans la fiche de chaque domaine |
| Décisions | 0057, 0101, 0109, 0125, 0245, 0250, 0256, 0310 |

## Les règles à ne pas casser

- **Un seul serveur par dossier** : le verrou se prend avant d'ouvrir quoi que ce soit ; un second processus sort
  avec le code 3. Ne jamais effacer `mika.lock`.
- **`--data` est relatif au dossier courant** (lancer depuis `backend/`) ; la persona et `voix.yaml` se trouvent,
  eux, depuis l'installation.
- **Deux temps** : `Kernel.boot()` relit sa vie et sa configuration avant que rien ne vive ; `live()` ne démarre les
  voies et les reprises qu'une fois les modèles et les écrans branchés.
- **Seul `serve` sert pour de bon** (`build(serving=True)`) : un domaine n'y joint le dehors de lui-même (le
  courrier en direct) que là, jamais dans un test ni dans l'aperçu.
- **uvicorn est forcé en `loop="asyncio"`** : uvloop casse pasta.

## L'ordre

1. Le verrou ; la persona (celle de la console prime sur `persona/mika.yaml` ; illisible, elle se dit en français et
   elle repart sur la dernière gardée, ADR 0057).
2. `build` : chaque base migrée **avant toute ouverture**, le noyau, le câblage de chaque domaine (`wire`, `bind`).
3. `Kernel.boot()` : rejeu, invariants de composition, ports, outils, configuration journalisée.
4. Réglages, comptes, modèles, direct, constellation, puis le `start` de chaque domaine, dans l'ordre de `DOMAINS` ;
   les plongements, chargés pendant ce temps, sont attendus un moment.
5. `live()` : les voies, puis `recover()` (épisodes ouverts clos `interrupted`, un tour sans réponse repris une
   fois), puis l'ordonnanceur, la file de sortie et les projections.

## Le dossier de données (ADR 0125, 0310)

- Les bases (`docs/moteur/persistance.md`), `secret.key` (sauf si `MIKA_SECRET_KEY` est posé), `mika.lock`,
  `sauvegardes.json`, l'éventuel `firebase-service-account.json`.
- Ceux du cadre : `partages/`, `pieces/` (0700), `cache/` (jamais archivé). Ceux des domaines, déclarés par leur
  fiche avec ce que la sauvegarde en fait : `forge/`, `ateliers/`, `documentation/`, `mcp/`, `telephone/`,
  `cartes/` (`docs/moteur/carte.md`), `bastion/` (0700 : les écrans des sessions SSH, `docs/moteur/bastion.md`),
  `etablis/` (0700, jamais archivé : ses établis, `docs/moteur/plugins/bench.md`).
- Après une restauration, l'ancien contenu attend dans `.avant-restauration-…`.

## L'environnement (ADR 0250)

- `mika` lit d'abord le `.env` du dossier courant, **sans écraser une variable déjà posée** (en service, celles de
  `/etc/mika/mika.env`). `MIKA_ENV_FILE` en nomme un autre ; vide, aucun : les tests ne lisent jamais celui
  de qui les lance.
- `MIKA_LANGUAGE` (`fr`, `en` : la langue de l'installation, de ce que le modèle lit aux écrans des clients, ADR 0380 et
  0381 ; lue dès l'import, donc `src/mika/__main__.py` charge le `.env` avant tout autre module) ;
  `MIKA_SECRET_KEY` ; `MIKA_DATABASE_URL` et `MIKA_DATABASE_PREFIX` (MariaDB, ADR 0101) ; `MIKA_VOIX` (une autre
  voix, pour un jumeau) ; `MIKA_EMBEDDINGS_MODEL` et `MIKA_EMBEDDINGS_DEVICE` (ADR 0109) ; `MIKA_WEB_*` (le plugin
  web) ; `MIKA_DATATOURISME_API_KEY`, `MIKA_GOOGLE_PLACES_API_KEY` (la carte, quand la console n'a pas de clé) ;
  `MIKA_TEST_MARIADB` (les tests).
