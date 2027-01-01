# La faculté `goals` : ce qu'elle se propose de faire ensuite

Rappels, explorations, rêveries, réflexions, tâches : une autorité, des pas silencieux conclus par un verdict, un plan
de travail que l'opérateur pilote. Les projets sont une faculté à part (`docs/moteur/facultes/projects.md`).

| | |
|---|---|
| Faculté | `faculties/goals/` |
| Contrat | `contracts/goals.py` (les sortes, les autorités) |
| Outils | `report_step` (clôt la boucle), `goal_*` |
| Décisions | 0020, 0030, 0043, 0047, 0053, 0054, 0089, 0094, 0096, 0097, 0150, 0160, 0366, 0384, 0401, 0405, 0406, 0407, 0408, 0409, 0410, 0418, 0422, 0423 |

## Les règles à ne pas casser

- **Entre deux échanges privés** (ADR 0422), une initiative libre rapproche ses mots transmis de ses
  démarches personnelles récentes. Une lecture effective ou un bilan date son travail.
  Le début de séance règle seulement l’espacement. D'une recherche personnelle bloquée ou abandonnée sans
  bilan, elle retrouve le titre et la date de l'arrêt. Le motif reste hors de la comparaison (ADR 0427).
  Elle retrouve aussi la place de la personne dans ce fil (ADR 0423). Une précision reçue pendant
  la rédaction sur une des adresses confirmées peut rendre l’initiative caduque.
  Seule la découverte choisie reçoit un repère de clôture. Son résultat reste dans la section du sujet.

- Un rappel reporté, annulé, déjà dit ou périmé pendant la rédaction ne part plus. La parole visible
  portant la preuve du sujet suspend les initiatives. Le canal confirme la transmission par le numéro de
  la parole et celui du but. Le même suivi vaut pour les découvertes. En cas de détour, la parole part
  et le partage reste sans confirmation (ADR 0419).

- **« Fini » n'est cru qu'avec une preuve** : un outil qui a réellement produit quelque chose pendant ce but.
- **Un but garde la filiation de la pensée d'où il est né** (`faculties/goals/faculty.py`, `audible`).
- **Une rêverie n'est jamais une nouvelle** : elle se vit d'un trait, se dissipe sans affect, naît de ce qu'on lui a
  dit, en nombre borné par jour. Pour retrouver les sujets qui l'ont intéressée, elle relit sa propre
  réaction transmise. L'intensité départage ces sujets, puis la proximité et la date (ADR 0427).
- **Une découverte personnelle** (`discovery`, ADR 0418) suit la part active des deux besoins de parole
  (`needs.talk_drive`). Le noyau ne les rajoute pas. Les découvertes admissibles se comparent sans cumul.
  Pour le choix du sujet, la même admissibilité et le même destinataire bornent le rapprochement avec
  l’histoire commune. Un résultat complet y entre seulement s’il peut se dire en entier (ADR 0445).
  À force égale, la plus notable l'emporte (ADR 0419). En initiative, une découverte terminée sort aussi de la liste de fond.
  Le supplément lié à la découverte diminue avec l’âge, plus lentement si elle y tient.
  Un détour ou un silence lui laisse cette possibilité et son envie revient progressivement (ADR 0424).
  Seul le récit du résultat, attesté dans les mots transmis, confirme le partage d'une découverte.
  Un bilan explicitement écarté reste absent des deux sections de conversation.
  Les résultats attendus et les anciens partages gardent leur motif `share` et leurs règles de suivi.
- **Une réflexion ne « bloque » jamais** : elle tient en une séance et apaise quand elle est menée au bout, sans être
  un exploit.
- **Une curiosité ordinaire menée au bout n'est pas un exploit non plus** (ADR 0366) : une exploration à elle,
  qu'elle juge elle-même ordinaire à sa dernière séance, ne donne ni fierté ni estime. La règle est une fonction
  du contrat (`routine`) : la fierté, l'estime et ce qu'elle sait d'elle la lisent, aucune ne la recopie.

## Ce qui la fait entreprendre (ADR 0160)

- Une recherche sur un intérêt demande un flux consultable ou des outils de recherche et de lecture
  disponibles. Si elle reste bloquée sans travail attesté, le diagnostic reste local (ADR 0438).
- Pour une aspiration, le sujet public peut être accompagné d’un objectif autonome filtré, cité pendant
  la seule séance autorisée à envisager le projet. La question et l’attente restent privées. La suite
  dépend du résultat effectif du projet et de sa relecture (ADR 0437 et 0438).
- Quand Mika attend une nouvelle lecture, elle peut orienter un créneau de curiosité vers un intérêt
  disponible sans tiers (ADR 0429). Le tirage garde le repos du sujet, les plafonds et la priorité des
  autres engagements. La séance documentaire se limite au suivi du but et aux sources disponibles.
  Si l’attente disparaît, la garde annule la séance. Le bilan ne crée ni initiative de partage du but
  ni projet. Les preuves d’une lecture admise alimentent le parcours de l’intérêt comme d’habitude.
- `report_step.evolution` peut enrichir la clôture d'une exploration personnelle après une lecture effective.
  `faculties/goals/evolution.py` vérifie la provenance. À la clôture, le but libère ses références de travail.
  La reprise lit ensemble le bilan et la question du même intérêt dans `self.interests` (ADR 0406). Les dates
  d'ouverture des buts restent nécessaires au délai de repos et au plafond quotidien.
  Elle peut comparer jusqu'à trois essais successifs, même si la question est restée la même, et reconsidérer
  sa dernière impression sur sa démarche (ADR 0408). Elle choisit la suite et peut préciser pour combien de
  temps. Son envie de reprendre une piste infléchit le tirage des sujets puis s'estompe. Le bilan distingue
  ce qu'elle a lu de ce qu'elle a fait (ADR 0407).
  Dans le même bilan, elle peut préciser ce qu'elle attend de la suite (`hope`). Une nouvelle source
  peut l'amener à évaluer son choix précédent (`lesson`). À la recherche suivante, elle peut tenir compte
  de cette expérience, la nuancer ou la retirer (`retract_lesson`), même si le résultat se répète. Le prochain
  choix spontané respecte toujours le repos indiqué. Après expiration, seul le bilan suivant peut réexaminer
  volontairement l'attente (`revisit`) à la lumière d'un document nouveau. Ces notes restent hors du chat
  (ADR 0409 et 0410). Un retrait sans étape supplémentaire conserve ses propres références de lecture.
  Ces documents sont déjà connus pour les essais suivants du parcours (ADR 0411).

- Une pensée qui la préoccupe ou l'intrigue fait entreprendre à son intensité ; une autre couleur, à une part. Née de
  ce qu'elle lisait pour quelqu'un (`errand`), elle n'ouvre pas d'exploration (ADR 0384).
- Une promesse de travail à sa propriétaire ouvre une exploration ; sous condition, non : ce qu'elle attend n'est pas
  arrivé (ADR 0401).
- Ce qu'elle explore suit la vivacité de ses intérêts. Sans flux ni web, un centre d'intérêt n'ouvre rien (le web
  compte par le fait `web.available`).
- Ce qu'elle a pensé de ce qu'une amie lui a confié se dit en prenant de ses nouvelles, pas juste après.
