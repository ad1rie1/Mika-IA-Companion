# Les commandes

Tout se lance depuis `backend/`. Les options de chaque commande : `mika <commande> --help`.

```bash
.venv/bin/python -m pytest -q && .venv/bin/ruff check src tests && .venv/bin/lint-imports   # --slow : aussi les tests longs
.venv/bin/python -m mika sim run --report sim-reports      # voie rapide + rapport
.venv/bin/python -m mika --data data/v2 sim sonde --semaine 1 --out sonde   # une semaine avec le vrai modèle configuré
.venv/bin/python -m mika --data data/v2 serve --port 8001   # puis la console : /admin/
.venv/bin/python -m mika --data data/v2 replay --verify
.venv/bin/python -m mika --data data/v2 backup ARCHIVES --keep 14   # verify ARCHIVE, restore ARCHIVE
.venv/bin/python -m mika --data data/v2 profil reflechie    # appliquer un profil de personnalité (serveur arrêté)
.venv/bin/python -m mika.app.schema revision <base> "<message>"   # une révision Alembic
.venv/bin/python -m mika.vocab.phrasebook                 # contrôle de persona/voix.yaml
.venv/bin/python -m mika --help
```

Toutes les sous-commandes de `mika` : un module par famille dans `app/cli/`, et celle d'un domaine dans son dossier
(`app/domains/<nom>/cli.py`). `tests/architecture/test_docs_agree.py` confronte cette table à l'analyseur.

| Sous-commandes | Rôle |
|---|---|
| `serve` | Lance le serveur. `--port`, `--host`, `--origin URL` (répétable : remplace les origines de développement), `--cookie-secure`, `--behind-proxy`, `--reports DIR` (les rapports du simulateur, que lit Système › Simulations). |
| `replay --verify`, `rebuild <propriétaires…>`, `forget <sujet>` | Le journal et l'oubli. |
| `sim selftest\|run\|sonde` | Le simulateur. `--profil`, `--semaine 1\|2`, `--backend`. |
| `profil [nom]` | La personnalité. |
| `backup`, `verify`, `restore` | Sauvegarder et restaurer. |
| `llm show\|backend\|route\|effort\|remove\|context` | Les modèles. Fournisseurs : `claude`, `claude_code`, `codex`, `openai`, `ollama`, `ollama_cloud`. `effort` règle l'effort de réflexion d'un rôle (ADR 0285). |
| `images show\|backend\|route\|remove\|essai` | Les images. Fournisseurs : `openai`, `sdcpp`, `openai_compatible`. Rôles : `draw`, `edit`, `own`. |
| `claude-code check\|login` | Le moteur Claude Code. |
| `codex check\|login` | ChatGPT par Codex (ADR 0378) : sa version, sa connexion et un appel d'essai dans sa cage ; la connexion dans son dossier à part (`--device-auth` : par un code, sur un serveur sans navigateur). |
| `account <nom> [--operator] [--full-name]`, `token create\|list\|revoke` (`--client screen\|mobile\|tool`) | Les comptes et les jetons. La console en crée aussi, serveur en marche. |
| `secrets [--lever N…\|--tous]` | Les secrets que personne ne lui a demandés (ADR 0385) : la liste, serveur en marche ; les lever, serveur arrêté. |
| `identity link\|unlink`, `social closeness <personne> <niveau\|auto>`, `forge promote\|demote <app>` | Les identités, les relations, les apps forgées. |
| `mail`, `rss`, `stt` | Le courrier, les flux, la transcription. `mail remove` efface aussi le cache de la boîte : il tient le dossier de données et refuse serveur lancé (code 3, ADR 0339). |
| `mcp token\|serveurs\|essai` | MCP. `mcp token` imprime la ligne `claude mcp add` pour `/mcp/console` ; le jeton n'est montré qu'une fois. |
| `sensors token`, `teams key\|revoke\|purge\|status`, `wakeup list\|key\|revoke` | Les capteurs ; Teams, une clé par compte (`--compte`, ADR 0186), `purge` efface serveur arrêté ce que l'extension du compte a apporté ; les réveils par API. |
| `agenda google [<identifiant>] [--secret …] [--web] [--defaut]` | L'application Google du serveur, par laquelle se branchent les comptes Google Agenda (ADR 0309). [Guide Google Cloud](../../deploy/docs/google.md). |
| `coffre lister\|importer\|purger` | Le coffre de mots de passe (ADR 0329), sans jamais une valeur : les coffres et leurs entrées (ni valeur ni identifiant, `--personne`), un export KeePass, Bitwarden ou CSV dans le coffre d'une personne (le mot de passe d'un `.kdbx` se tape), l'historique au-delà de sa durée et les cartes échues. `importer` et `purger` : serveur arrêté. |
| `relais lister\|creer\|cle\|retirer\|attacher\|detacher` | Les relais de chacun (ADR 0392), serveur arrêté : en déclarer un, changer sa clé, le mettre sur une machine. `--zip FICHIER --serveur https://… --systeme windows` écrit un zip prêt à lancer ; sinon la clé s'affiche, une fois. |
| `console apercu --out DIR` | L'aperçu de la console. |
| `carte extraire\|polices\|lieux\|tourisme` | La carte (ADR 0193) : l'extrait d'une zone, ses polices et ses icônes, l'index des lieux (ADR 0194, 0244), les données touristiques (ADR 0245). Serveur en marche sans risque. Pas à pas : `deploy/README.md`. |

Codes de sortie : 0 en cas de succès, 1 en cas d'échec, 3 quand un autre processus tient le dossier de données.
