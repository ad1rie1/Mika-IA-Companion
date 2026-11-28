# La console : l'Accueil

Ce que l'opératrice regarde en ouvrant la console : ce qui l'attend, comment elle va, sa journée. Elle se relit seule.

| | |
|---|---|
| Adresse | `/admin/` (et `/admin/accueil`) ; le fragment relu, `/admin/_accueil` (`handmade/live.js`) |
| Dessin | `app/handmade/home.py`, sur les onglets `accueil.*` (`inspector/pages/home.py`) et les lectures d'En ce moment |
| Décisions | 0121, 0219 |

## Les règles à ne pas casser

- **Une ligne par page où décider** : la même panne, dite par le badge d'une page et par un contrôle de santé, ne fait
  qu'une ligne (la plus grave, puis la plus précise) ; deux pannes distinctes restent deux lignes.
- **Un contrôle de santé mène à la page où regarder** (`DESTINATIONS`, `inspector/pages/diagnostics.py`), la santé
  générale s'il n'en a pas.
- **La file À valider se compte une fois**, par un total qui dit ce qu'il compte (`UI.attention_items(distinct=True)`).
- **Chaque badge dit ce qu'il compte** : `Builtin.badge` rend `(n, indice)` (ADR 0219).

## Ses trois parties

- **Ce qui t'attend** : chaque onglet qui demande une action, puis les réponses en échec, l'absence de modèle, les
  processus en échec d'affilée, les anomalies, la sauvegarde à faire, les contrôles de santé en défaut ; chaque ligne
  mène à sa page et dit pourquoi.
- **Comment elle va** : son humeur, son corps, ses besoins, qui est là. **Sa journée** : ses chiffres et ses derniers
  épisodes ; les courbes sont sur En ce moment.
