# La faculté `transcript` : le fil de conversation

Le fil avec chacun (l'id d'un message est son `seq`), et les résumés des fils longs, écrits à sa place par un modèle
qui lit sa persona. Son opératrice y règle aussi son avis, les fils de travail du mode pro et l'effort de réflexion.

| | |
|---|---|
| Faculté | `faculties/transcript/` (la carte de ses modules est dans son `__init__.py`) |
| Contrat | `contracts/transcript.py` |
| Décisions | 0113, 0153, 0164, 0285, 0287, 0369, 0422, 0424, 0425 |

## Les règles à ne pas casser

- La première confirmation du transport reste sur la ligne de la parole visible, sans autre copie de ses mots
  (ADR 0422). Son numéro dans le journal départage deux événements à la même heure.
  Le fil exclut des citations les paroles protégées, y compris les anecdotes sans nom (ADR 0424).
  L’archive garde les messages en attente. L’historique relu par Mika, ses exemples et les résumés
  du fil privé attendent le reçu des messages suivis. Une ancienne ligne peut se relire sans reçu.
  Une reconstruction respecte l’oubli (ADR 0425).

- **Un message resté sans réponse le dit en mots** dans son repère (une panne, lu trop tard, un silence choisi),
  jamais par la cause technique.
- **L'avis de son opératrice n'est pas quelque chose qu'elle vit** : `transcript.judged` n'est pas public.
- **Le fil privé ne relit pas les fils de travail**, et un fil de travail ne relit que ses messages.
- **Un geste n'est pas un message** (ADR 0369) : une caresse (`perception.gesture`) n'entre pas dans la table du fil,
  que montrent les écrans. Seul l'historique du prompt la relit, à sa place parmi les messages de son fil privé
  (`history.gesture_rows`), lus au journal jusqu'à maintenant ; une réponse à un geste relit le fil jusqu'à lui. Une
  suite de gestes se relit en un seul (`fold_gestures` : le début du fil reste en cache) ; ceux d'avant l'oubli de
  l'adresse (`kernel.subject_forgotten`) ne se relisent plus.

## Ce que son opératrice règle depuis le chat

- Son avis (ADR 0113, action `transcript.juger`) : 👍/👎 et ce qu'elle aurait dû dire.
- Les fils de travail du mode pro (ADR 0164, action `transcript.regler_fil`, `transcript.strand_set`) : chaque
  message pro porte son fil (`strand`) et a un tour à lui, sous son titre et sa petite description. Sa mémoire les
  consolide comme le reste.
- L'effort de réflexion (ADR 0287, action `transcript.regler_effort`, `transcript.effort_set`) : pour toute sa
  conversation ou pour un fil ; « auto » le retire. Un fil sans le sien suit la conversation ; sans rien de forcé, le
  rôle décide (ADR 0285).
