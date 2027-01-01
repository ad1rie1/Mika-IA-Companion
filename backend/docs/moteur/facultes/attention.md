# La faculté `attention` : ce qu'elle remarque et ce qui l'occupe

Les signaux remarqués (habituation, dosage), ses pensées, ce qu'elle attend de chacun, la digestion nocturne.

| | |
|---|---|
| Faculté | `faculties/attention/` |
| Contrat | `contracts/attention.py` |
| Outil | `attention_thoughts` |
| Décisions | 0043, 0046, 0053, 0058, 0076, 0086, 0098, 0100, 0150, 0154, 0364, 0365, 0366, 0374, 0384, 0388, 0393, 0401, 0455, 0456 |

## Les règles à ne pas casser

- Dans le fil privé ordinaire, le reçu ouvre les attentes et compte les initiatives (ADR 0424).
  Le fait `attention.outgoing` garde le destinataire et les indications nécessaires aux lecteurs du reçu.
  Un tour reçu entre-temps écarte les attentes en transit, même à heure égale. La lecture reste distincte.
  Les remords pour une réponse dure et la gêne d’avoir menti attendent aussi la transmission (ADR 0425).

- **D'un signal venu d'ailleurs, seul le texte est cité ; ce qu'elle en ressent est à elle** (« CE QUE TU AS
  REMARQUÉ ») ; une pensée née d'elle-même va avec ses pensées (ADR 0154).
- **Ce qu'elle lit pour quelqu'un reste une tâche** (`Signal.errand`, que la source pose) : un tel signal ne
  devient une pensée que si la source dit qu'il l'a touchée nettement, jamais par sa seule importance pour
  l'autre, et cette pensée ne s'explore pas (`Thought.errand`, ADR 0384). Une pensée née d'un signal sans émotion
  reste sans couleur (ADR 0366).
- **Ce qui la marque dans un échange, la relecture le dit** (`memory.remembered`, un souvenir `lived`), pas la balise
  de ses réponses (ADR 0384). Un seul juge : rien d'autre ne fait naître une pensée d'échange.
- **Celui pour qui elle le lit le sait déjà** (`Signal.read_for`) : la pensée née d'un tel signal le garde pour
  témoin dans sa filiation — ni confident, ni sujet. Devant lui, ce qui la reprend (son journal) n'apprend rien
  de personne ; devant les autres, la règle d'avant juge (ADR 0374).
- **Une conversation close n'attend rien** (`attention.awaiting`) ; solitude et attente se mesurent au rythme de la
  personne.
- **Ce que lui fait un silence, le modèle le dit** (`attention.silence`, ADR 0393) : le code constate et donne des
  faits, sans dire ce qu'ils devraient lui faire ; le plus souvent, rien. Un appel par silence, éveillée ; une réponse
  arrivée avant l'écriture l'annule (une garde le vérifie). La peur de l'abandon en règle le poids, pas l'émotion.
- **Un souvenir qui revient seul n'est jamais à lui seul une raison d'écrire** (origine `reminiscence`). Il vient
  d'abord de ce qu'elle a vécu avec quelqu'un, jamais d'une veille ni d'un message lu au téléphone (ADR 0384). Il dit
  son âge, et la nuit ne le renforce pas (ADR 0364, 0388).
- **« J'ai menti à X » est une gêne devant X seulement**, sans relance.

## Ce qui retient son attention avant de parler

En privé, entre la composition et la rédaction, `faculties/attention/focus.py` propose une lecture
quand plusieurs éléments concrets sont disponibles. La voix peut retenir une émotion, une pensée,
un souvenir ou une situation personnelle, ou rester sur le fil. Le contenu déjà admis reste accessible.
Les informations sensibles exclues, les rubriques rognées et les souvenirs sans source ne sont pas
proposés. Un rappel dû, un salon et un fil de travail suivent leur circuit habituel.

Mika distingue le premier plan immédiat et ce qui continue de l’occuper (ADR 0456). Un repère
encore vivant peut à lui seul justifier la lecture. Elle peut le laisser retomber, le raviver
si quelque chose de nouveau la touche, ou le laisser s’estomper au rythme de ses pensées.
Le repère reste propre à son interlocuteur et ne se manifeste que si les mêmes sources sont
rendues à nouveau. Une humeur seule ne laisse aucun repère. Rien ici ne provoque une relance.

Le rôle `focus` utilise le modèle de réponse par défaut. Le réglage **Attention sélective** borne
la durée de cet appel additionnel. Zéro le désactive. La trace d’épisode, dans l’onglet **Prompt**,
localise le premier plan dans les lignes affichées. L’absence de choix explicite, une indisponibilité
et une décision de rester sur le fil se distinguent. Aucun choix ne vaut divulgation ni engagement.

## Ses pensées et ses attentes

- Une pensée née d'un échange naît quand il s'est posé, de son moment le plus marquant : une par personne et par ton
  (ce qui pèse, ce qui réjouit). Elle remplace l'inquiétude née sur le moment de la même conversation. Des excuses sincères
  (`self.touched`) allègent celle d'une dispute, qui ne pousse plus à en reparler.
- Une initiative qui informe sans rien demander n'attend pas de réponse (`agency.intent`, ADR 0384 et 0405).
  Le délai de lecture reste en vigueur. `news_sent` retient la prochaine nouvelle ordinaire jusqu'au prochain
  message de la personne, sans nourrir les pensées de silence.
- Une amie silencieuse lui manque encore, de plus en plus rarement.
- Le moment qui approche le plus, d'une personne qui compte ou du monde, se ressent une fois par jour : espoir ou
  inquiétude (`attention.anticipated`).
- La jalousie : quelqu'un qu'elle attend et qui écrit aux autres la pique (`attention.envied`, ADR 0100), au cran de
  leur lien, comme le remords et l'envie de reparler d'un bel échange (ADR 0150). Dans un salon où elle est, ou vu
  passer ailleurs : une source (Teams, le courrier) déclare un événement public de la forme `WroteElsewhere` (qui,
  quand ; jamais quoi ni à qui) et garantit que la personne a écrit elle-même — l'attention ne vérifie rien. La
  veille ne s'en pique que pour une vraie attente, un moment après son dernier message, une fois par attente,
  éveillée (sinon au réveil) ; `attention.envied` dit d'où elle l'a vu (`source`, ADR 0365).
