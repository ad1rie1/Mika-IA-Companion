# La faculté `body` : son rythme et son sommeil

Un rythme circadien et un sommeil à deux processus : une pression qui monte pendant la veille, et le rythme qui règle
les seuils d'endormissement et de réveil.

| | |
|---|---|
| Faculté | `faculties/body/` |
| Contrat | `contracts/body.py` |
| Décisions | 0016, 0036, 0068, 0102, 0227 |

## Les règles à ne pas casser

- **La nuit, seule une amie, une proche ou l'urgent la réveille** (`body.roused`) : les autres attendent son réveil
  et reçoivent une réponse par personne (`body.reply_wait`, que lit la composition).
- **Une nuit coupée n'allège jamais plus qu'une nuit entière** ; un message qui la tire du sommeil réveille aussi son
  humeur.
- **Un réveil par API qui passe outre son rythme** la tire du sommeil (`body.roused`).

## Ce que `self` en lit (ADR 0227)

- Son sommeil paradoxal en cours ou le prochain (`body.rem`), pour le rêve ; la fin d'une nuit coupée
  (`body.night_waking_until`), pour le réveil. Le rêve et le réveil en font leur échéance, un instant.
