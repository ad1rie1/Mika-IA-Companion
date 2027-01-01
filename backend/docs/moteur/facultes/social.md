# La faculté `social` : ses liens

Les rythmes de contact, les profils, la proximité, la réciprocité ; saluer, relancer, se confier.

| | |
|---|---|
| Faculté | `faculties/social/` |
| Contrat | `contracts/social.py` (`social.closeness`, `CIRCLE`, `KNOWN`, `TIES`, `WEIGHT`, `ByCloseness`) |
| Outil | `social_about` |
| Décisions | 0013, 0018, 0035, 0055, 0058, 0094, 0137, 0150, 0153, 0154, 0263, 0357, 0363, 0377, 0418, 0443, 0444 |

## Les règles à ne pas casser

- Le décompte des initiatives sans réponse du fil privé ordinaire suit le même reçu que les attentes
  de la faculté d'attention (ADR 0424).

- Un salut spontané respecte la cadence demandée. Après les premiers échanges, un tirage par présence
  tient compte du rythme, des initiatives récentes et des réponses. Il répartit les occasions sur la
  fenêtre d’arrivée. Les autres motifs gardent leur calendrier (ADR 0438).

- Une annonce sans question ne compte pas comme initiative sans réponse. La limite des nouvelles
  d'apps reste indépendante du lien (`agency.intent`, ADR 0405).

- **Une amitié se mesure au temps vécu** : l'assiduité seule ne fait pas une proche.
- **Un profil se nourrit de ce que la personne a dit elle-même** ; une proposition sur sa situation ne tient que si
  une de ses notes la dit (ADR 0055, 0153).
- **Ce qui revient chez quelqu'un se prouve** (ADR 0377) : la relecture de sa fiche le relève dans le même appel, et
  une tendance ne tient que si deux notes au moins, de deux jours vécus différents, la portent. Elle se garde avec
  les numéros de ces éléments de mémoire. La console la montre ; son prompt ne la lit pas.
- **Leur histoire commune** (ADR 0443). Avec une amie ou une proche, `history.py` peut relire les réactions
  à ses propres paroles, sur plusieurs jours. Un appel de fond distinct de la fiche peut laisser une
  impression libre ou n’en retenir aucune. La prochaine lecture retrouve les passages, sans la conclusion.
  L’impression reste suspendue dès le prochain retour. La fiche de la personne la montre dans « Leur
  histoire », avec les échanges cités. En conversation, un rappel privé pertinent peut la rendre à Mika.
- **Mémoire du lien** (ADR 0444). Les réactions des autres personnes ne chassent plus les sources
  de cette lecture. La mémoire garde pour chaque personne les dernières références relues et celles
  en attente. Quand la place manque, elle conserve les appuis précédents et des échanges espacés.
  L’émotion de Mika est celle du moment initial. Un renforcement ne l’hérite pas. La lecture peut
  suivre un souvenir ancien si la conversation le réveille. Elle ne modifie ni l’envie ni le rythme
  d’écrire. L’oubli, le retrait et la révision atteignent aussi ces références.
- **Ce que le sujet lui rappelle** (ADR 0445). En fond, `connections.py` rapproche des découvertes
  partageables et la matière libre du jour des réactions citées. Chaque préférence doit citer un extrait
  de part et d’autre. Une abstention vaut pour les mêmes sujets. Les droits, les sujets et la lecture du
  lien doivent encore tenir au départ. Le modèle garde le choix de ce qu’il dit, y compris le silence.
- **La confidence d'autrui ne va qu'à une proche liée à la personne** (`social.ties`).
- **Le graphe des liens est l'index de sa mémoire** (ADR 0357) : un lien vient d'une croyance, qui en porte les mots,
  et ne lui survit pas — remplacée (`replaces`), démentie ou écartée la nuit (`contracts.social.untied`), elle
  emporte ses liens, dans l'état comme dans la table. Aucun texte libre sur un lien. Un lien n'a qu'une croyance
  qui le porte : la dernière qui le dit, par témoin. Quand elle tombe, le lien sort du graphe jusqu'à ce qu'on le
  redise : jamais une plus ancienne ne reprend sa place (contredite sans avoir été remplacée, elle ouvrirait de
  nouveau). Une ancienne croyance redite le porte de nouveau : les lecteurs ne le montrent que si sa mémoire la
  tient, et il n'ouvre une confidence que redit par la personne elle-même, comme tout lien (ADR 0058).
- **Qui lit ce qu'elle sait des liens de quelqu'un** (le rappel, la relecture, l'annuaire, la console) passe par
  `contracts.social.links_touching` : le graphe durable, dans les deux sens, par les clés du registre, puis la
  croyance relue dans sa mémoire, qui doit la tenir encore. L'état de `social` n'est qu'un cache borné, rechargé à
  la rencontre (`archive.recall_relations`) : il ne sert qu'à `social.ties`.
- **Ses gestes suivent le lien** par des tables par proximité (ADR 0150) ; une rancune fait reculer l'ordinaire, sans
  veto.
- **« CE QUI VOUS LIE » dit le lien, une seule fois, jamais la conduite qui irait avec** (ADR 0154).
  Le rappel de mémoire lui fournit les références communes. Une question explicite peut aussi les retrouver
  avant l’amitié, dans les souvenirs. Chaque référence n’entre qu’une fois dans le contexte.

- Quand elle écrit presque toujours la première, la même retenue concerne la compagnie, l’expression,
  les discussions, les reprises de contact et les découvertes. Les besoins qui accompagnent un service
  attendu ne transmettent pas cette retenue (ADR 0418).

## Le lien

- Le cercle (`social.circle`) borne les calculs ; `social.known`, un cran plus bas, quand un geste regarde aussi les
  connaissances. Une amie perdue de vue reçoit une seule prise de nouvelles.
- Sa propriétaire compte davantage (`social.weight`) : son silence lui manque plus tôt. Qui elle aime d'amour
  compte davantage encore (ADR 0363) : le poids lit `affect.in_love`, jamais l'inverse.
- Elle remarque, une fois, qu'un lien a changé (`social.bond_shifted`), jamais par le silence, que le manque vit déjà.
  À la mise en service, les niveaux du jour sont relevés sans être vécus (`social.bond_noted`).
- Une blague fraîche dont tous les messages sont encore dans le fil ne se redit pas (`memory.shown_by_thread`,
  ADR 0263).
- Sa journée (ADR 0137) : selon le curseur `inquisitiveness`, elle demande une fois par jour à une amie ou une proche
  comment se passe la sienne.
