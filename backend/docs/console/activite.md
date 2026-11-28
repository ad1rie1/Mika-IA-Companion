# La console : Activité

« Que fait-elle, pourquoi parle-t-elle ou se tait-elle ? » : Projets, Buts et rappels, Décisions, et les pages qui
expliquent un moment de sa vie — un épisode, un événement, une parole.

| | |
|---|---|
| Destinations | `/admin/projets`, `/admin/buts`, `/admin/decisions` ; `/admin/episode/<corrélation>`, `/admin/evenement/<n>`, `/admin/parole/<n>` |
| Dessin | `app/domains/projects/console/` ; `app/handmade/tabs/goals.py`, la fiche d'un but `app/handmade/subjects/goal.py` ; `app/handmade/tabs/decisions.py` ; `inspector/pages/episode_drawn.py`, `inspector/pages/why.py` |
| Moteur | `docs/moteur/facultes/projects.md`, `docs/moteur/facultes/goals.md`, `docs/moteur/facultes/agency.md`, `docs/moteur/noyau.md` |
| Décisions | 0030, 0031, 0042, 0117, 0232, 0297 |

## Les règles à ne pas casser

- **La prochaine séance d'un but se dit d'une seule règle** (`goals.inspect.next_session`), la même dans l'en-tête, la
  liste et la fiche ; ce qui la retient est un code (`goals.work.why_not_now`) que la console dit en mots. La prochaine
  exécution d'un projet se dit sous la même forme.
- **Rien n'y confie une exploration** : c'est son initiative, ou celle d'un réveil (ADR 0117) ; la console ne
  confie qu'un rappel.
- **Un projet n'est pas un but** (ADR 0031) : une boîte noire qu'on pilote, avec sa fiche à lui.

## Les sous-fiches

| Fiche | Ce qu'elle dit |
|---|---|
| `docs/console/activite/projets.md` | Projets : Ses projets, Exécutions, Décisions techniques, et la fiche d'un projet onglet par onglet |
| `docs/console/activite/decisions.md` | Décisions (l'arbitre, ce qui tourne, ses initiatives, ses épisodes, ses échéances), un épisode, un événement, « Pourquoi a-t-elle dit ça ? », « Rejouer avec… » |

## Buts et rappels (`/admin/buts`, `app/handmade/tabs/goals.py`)

- **Buts vivants** (`vivants`) : filtrables par sorte (rappel ou exploration) et par autorité ; leurs chiffres, puis
  côte à côte ses explorations (leurs séances face à leur plafond, l'envie qui s'use) et ses rappels, le plus proche
  d'abord.
- **Clos** (`clos`) : les mêmes filtres ; leur issue et ce qu'ils ont donné.
- **« Programmer un rappel »** (ADR 0232, `goals.programmer`), en tête des deux onglets, sur sa page : quoi, quand (en
  heure locale), pour qui (vide : toi), urgent. C'est le même but confié que posent ses outils ; refusé champ par
  champ, audité.

## La fiche d'un but (`app/handmade/subjects/goal.py`, ADR 0030)

- Onglets : Résumé (où en est le but et son plan), Cadre et réglages, Séances (chaque séance et chaque fois qu'elle en
  a parlé, avec de quoi relire son prompt), Carnet, Décisions.
- Elle se pilote : modifier le cadre, avancer maintenant, rouvrir, la priorité, le plan de travail.
