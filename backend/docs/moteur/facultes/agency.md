# La faculté `agency` : quand elle prend la parole

Elle n'émet aucun événement. Le budget d'initiatives, la période réfractaire, les vetos ; une raison par initiative ;
se raviser. Elle module les candidats que juge l'arbitre.

| | |
|---|---|
| Faculté | `faculties/agency/` |
| Contrat | `contracts/agency.py` (les motifs, déclarés une fois) |
| Garde | `tests/architecture/test_initiative_reasons_are_classed.py` |
| Décisions | 0033, 0044, 0047, 0048, 0054, 0058, 0094, 0115, 0118, 0150, 0154, 0405, 0418, 0421, 0423, 0425 |

## Les règles à ne pas casser

- En privé, le reçu du canal déclenche le décompte et la période réfractaire des initiatives suivies.
  Une confirmation en double ou une attente déjà annulée ne les relance pas (ADR 0425).
- **Le sens du dernier échange** (ADR 0423) reste à son appréciation. Avant une initiative libre,
  elle peut mettre ses envies en regard de ce que la personne a confié, corrigé ou souhaité approfondir.
  L’absence d’un nouveau message ne révèle pas ce que la personne attend d’elle.

- **Le rythme que la personne a demandé** (ADR 0421) module une conversation libre, même sur un autre sujet.
  Une pause explicite encore valable la bloque. Les rappels dus, les alertes et les réponses restent disponibles.
  La garde de composition compare la demande autorisée au début et à la fin de la rédaction. Une autre
  écriture en mémoire, même chez cette personne, ne suffit pas à interrompre la parole.

- **Une expérience peut nuancer une envie déjà présente** (ADR 0415, 0418). Avant le tirage, la mémoire
  vérifie les preuves de l’essai. Le soi choisit le dernier essai autorisé, même neutre. Seuls un motif et un sujet
  identiques à ceux d'un geste spontané comptent ici. Une simple ressemblance reste du ressort du rappel.
  La nuance est facultative, sans cumul, sans création d'initiative et sans pouvoir lever un veto.
- **Une conversation libre peut lui faire envie et la faire hésiter** (ADR 0416). Pour les seuls besoins
  présents dans cette proposition, le soi compare leurs motivations atténuées et l’essai pertinent.
  Le plus fort élan moins la plus forte réserve, borné par la preuve et par une unité, compte une fois.
  Une reprise de contact libre et une découverte personnelle peuvent y participer. Une situation
  suggérée, une relance et un service attendu écartent les motivations générales.
  Dans une conversation libre ou pour partager une découverte, elle peut préférer attendre même si
  elle a quelque chose à raconter. Elle juge le moment selon ses envies et les échanges réels.
  Quand les deux besoins sont présents, la consigne les nomme ensemble. Une aspiration peut alimenter
  la conversation après le tirage sans ajouter de poids, de droit à parler ni de sujet imposé (ADR 0417).

- **Leur histoire peut départager des sujets** (ADR 0445). Le soi intègre l’élan ou la réserve du lien
  dans la préférence du sujet, avec le même plafond que les autres influences. Une émotion qui déborde
  peut accompagner une découverte ou une envie de converser sans lui imposer un sujet. L’arbitre calcule aussi
  le premier sujet sans cette nuance. Si le choix change, le départ garde les références qui ont fait
  la différence, y compris du côté du sujet écarté. Leur validité reste requise jusqu’à l’envoi.
- **Un sujet par initiative.** `FOCUS` fixe les rangs. À rang égal, chaque sujet se mesure avec
  ses soutiens et la préférence liée à son vécu. Une découverte peut céder la place à la conversation libre
  si elle avait déjà de quoi partir. Une seule ligne par destinataire passe au tirage (ADR 0419).
  L’attention conserve l’intention du fil privé ordinaire jusqu’au reçu, commun au lien et à la mesure
  des délais (ADR 0424). Le budget de rédaction reste consommé même si le canal échoue.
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
- Si les messages se croisent, la réponse le sait et l’initiative supplantée ne part jamais après coup.
  Une raison précise se dit si elle est identifiable sans ambiguïté. Les besoins qui la soutiennent
  ne la remplacent pas.
- Ce qu'une app trouve attend sa réponse, sauf l'urgent (`forge.APP_ALERT`).
