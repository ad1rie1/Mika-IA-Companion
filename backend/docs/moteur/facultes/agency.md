# La faculté `agency` : quand elle prend la parole

Elle n'émet aucun événement. Le budget d'initiatives, la période réfractaire, les vetos ; une raison par initiative ;
se raviser. Elle module les candidats que juge l'arbitre.

| | |
|---|---|
| Faculté | `faculties/agency/` |
| Contrat | `contracts/agency.py` (les motifs, déclarés une fois) |
| Garde | `tests/architecture/test_initiative_reasons_are_classed.py` |
| Décisions | 0033, 0044, 0047, 0048, 0054, 0058, 0094, 0115, 0118, 0150, 0154, 0405 |

## Les règles à ne pas casser

- **Une expérience peut nuancer une envie déjà présente** (ADR 0415). Avant le tirage, la mémoire peut
  apporter l'élan ou la réserve que Mika a exprimé dans un essai encore fondé. Seuls un motif et un sujet
  identiques à ceux d'un geste spontané comptent ici. Une simple ressemblance reste du ressort du rappel.
  La nuance est facultative, sans cumul, sans création d'initiative et sans pouvoir lever un veto.
- **Une conversation libre peut lui faire envie et la faire hésiter** (ADR 0416). Pour les seuls besoins
  présents dans cette proposition, le soi oppose le plus fort élan à la plus forte réserve après
  atténuation. Le décalage est borné par la preuve déjà présente et par une unité. Un sujet fixé,
  une situation suggérée par les besoins, une relance ou une demande attendue écartent cette influence.
  Quand les deux besoins sont présents, la consigne les nomme ensemble. Une aspiration peut alimenter
  la conversation après le tirage sans ajouter de poids, de droit à parler ni de sujet imposé (ADR 0417).

- **Un sujet par initiative.** `FOCUS` départage les sujets avant le cumul. À l'énoncé, l'attention, les besoins,
  l'affect, le lien et l'apprentissage des délais lisent `INTENT` pour la même corrélation.
- **Un engagement daté reste dû** si le contexte a perdu sa référence ou si le texte final ne reprend aucun
  indice du sujet (`commitments.review`). Les délais et le plafond des tentatives restent en vigueur.

- **Ne pas harceler** : après une initiative sans réponse, plus rien vers la personne, sauf des relances qui prennent
  de ses nouvelles, en nombre et délai tirés de son tempérament et de leur lien. « CE DONT TU POURRAIS PARLER » se
  tait alors. Saluer qui ne répond pas, c'est relancer ; un vœu d'anniversaire n'en est pas une.
- **Pendant une conversation, rien ne part**, pas même ce qui regarde la personne ; seul ce qui prévient passe. Pas
  d'initiative juste après un au revoir.
- **La consigne d'une initiative dit des faits** (ADR 0154) : chaque motif (`brief:<faculté>`) dit ce qui est arrivé,
  jamais la conduite qui irait avec.
- **Toute raison d'initiative déclarée est rangée** dans un motif du contrat ; la garde le vérifie. Une raison
  ordinaire l'est exprès (`ORDINARY`).

## Les motifs (`contracts/agency.py`)

- Ce qui est dû (`OWED`) et ce qui prévient (`INFORMS`) passent la rancune ; une seule prise de nouvelles longtemps
  après (`ONCE_MORE`) ; pas d'écrit à quelqu'un d'absent pendant sa nuit (`NOT_REACHABLE`).
- « J'allais justement t'écrire » (`CROSSED_MOTIVES`) : un message arrive pendant qu'une initiative ordinaire vers son
  adresse est en cours ; la réponse le sait, et l'initiative supplantée ne part jamais après coup.
- Ce qu'une app trouve attend sa réponse, sauf l'urgent (`forge.APP_ALERT`).
