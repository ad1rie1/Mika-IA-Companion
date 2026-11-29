# La santé, la genèse, le simulateur

Ce que le noyau dit de son état, une vie qu'on lui importe, une vie qu'on lui fait vivre sur un temps virtuel.

| | |
|---|---|
| Santé | `runtime/health.py` ; la route `/health` dans `adapters/web/app.py` |
| Genèse | `app/genesis.py` |
| Simulateur | `sim/` (`scenarios.py`, `sonde.py`, `selftest.py`) ; la commande dans `app/cli/sim.py` |
| Décisions | 0007, 0043, 0048, 0054, 0057, 0070, 0127, 0325 |

## La santé

- `/health` est public : des noms et des états seulement. 503 tant qu'elle n'est pas prête ; « dégradé » quand le
  fournisseur qui la fait répondre échoue, ou qu'aucun ne sert `reply`.
- Le contrôle `llm` ne lit pas que « répondre » (ADR 0325) : il se dégrade aussi quand un compte n'a plus de crédit
  (chez qui, depuis quand, le recharger), quand un quota retient le fond (ADR 0127), et quand tous les appels d'un
  fournisseur échouent d'affilée, quel que soit le rôle, même si personne ne lui a écrit. Ce qu'il lit de la
  passerelle : `docs/moteur/modeles.md`.
- Un contrôle par sujet (journal, tranches, processus, llm, voies…). Celui du journal dit aussi les trous de séquence
  (`mika replay --verify` les liste) et les lectures du magasin qui ont retenu la boucle.

## La genèse (ADR 0070)

- Un pilote extérieur, sur un noyau démarré (souvent sur horloge virtuelle), lui donne ce que ses archives disent
  d'elle : `remember`, `believe`, `note_event` émettent les événements de sa mémoire, au nom de `memory`, avec
  `origin=GENESIS`, par `Mind.append` : l'exception à « écrit par sa voix ou dérivé des faits ».
- Ses clés de personne sont vérifiées : l'oubli les atteint. `begin_fast_forward` et `end_fast_forward` coupent sa
  vie spontanée le temps du rejeu, par des surcharges journalisées.

## Le simulateur (ADR 0007)

- Le vrai noyau sur temps virtuel, des interlocuteurs, des pannes, des mesures, et un modèle factice qui répète tout
  secret qu'on lui montre (`CANARI-…`) : une fuite se voit.
- La voie rapide (`mika sim run`) : les scénarios S01 à S23 (il n'y a pas de S14). On valide par cibles d'intention,
  et on casse exprès ce qu'un test garde pour vérifier qu'il n'est pas vide.
- **La sonde** (`mika sim sonde --semaine 1|2`, ADR 0043, 0048, 0054) fait vivre une semaine au vrai modèle
  configuré, pour voir ce que la doublure ne montre pas. Elle refuse Claude Code, dont le relais d'outils ne vit que
  dans le serveur.
