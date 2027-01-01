# La faculté `self` : qui elle est, qui elle devient

Sa persona, le tempérament dont les autres facultés dérivent leurs paramètres, son caractère, l'estime de soi, son
récit, ses centres d'intérêt, ses nuits (journal, rêves, réveil).

| | |
|---|---|
| Faculté | `faculties/self/` (la carte de ses modules est dans son `__init__.py`) |
| Contrat | `contracts/self_.py` |
| Tempérament | `vocab/temperament.py` (la matrice, `PROFILES`) |
| Persona | `persona/mika.yaml` ; ses phrases dans `persona/voix.yaml` |
| Outil | `self_journal` |
| Décisions | 0019, 0036, 0043, 0047, 0053, 0070, 0087–0090, 0096, 0100, 0114, 0137–0139, 0141, 0152, 0153, 0226, 0363, 0366, 0372, 0374, 0390, 0391, 0401, 0406, 0407, 0408, 0409, 0410, 0413–0418, 0446, 0447 |

## Les règles à ne pas casser

- **Sa nature et son nom viennent de la persona**, jamais d'un prompt écrit en dur : une IA qui le sait, ou une
  personne incarnée, et rien ne lui parle alors d'IA.
- **Une seule maison par chose** (ADR 0138) : qui elle est s'écrit une fois, en prose, dans son portrait ; ce qui est
  vrai d'elle (`facts`) l'ancre ; ce qu'elle ressent et fait de ses émotions, c'est sa matrice qui le dit.
- **Rien d'autre que son caractère ne lui dit comment être** (ADR 0141) : le moteur l'informe (trois questions
  d'affilée, la journée de l'autre inconnue), son caractère tranche.
- **Ce qu'elle écrit pour elle se garde sans les marques de sa voix** (`vocab/reading.py`, `untagged`).
- **Ce qu'elle raconte de sa journée est tiré des faits**, jamais écrit par un modèle ; son récit ne porte jamais un
  prénom.

## La matrice et le caractère (ADR 0100, 0137, 0139, 0152)

- Des curseurs en familles, trois choix (sa réaction quand on la blesse, sa défense quand on la touche, de qui elle
  tombe amoureuse, ADR 0363), une précision facultative par trait. Son humeur de fond n'est jamais « amoureuse ». Chaque faculté à `derive=` en tire ses paramètres, exacts au milieu ; des profils préremplis
  s'appliquent puis s'ajustent.
- Son caractère est écrit par le modèle (`character.py`, `self.character_written`) d'après ses mesures et son
  portrait, et réécrit dès que l'un d'eux, son nom ou sa langue change, jamais autrement. Tant qu'il n'est pas écrit,
  sa persona ne dit rien de son caractère.

## Sa persona dans les prompts (ADR 0114, 0153)

- Complète (son portrait en tête) quand elle parle à quelqu'un, la nuit, quand elle se raconte ; compacte pour
  murmurer, travailler, écrire pour elle. Un appel hors du pipeline qui écrit pour elle la lit par `self.portrayed`.
- Son fil de référence (`reference_thread`) donne à l'autrice la forme d'un vrai fil de SMS, jamais son caractère ni
  ses sujets.

## Estime, récit, intérêts, nuits (ADR 0087–0090, 0226)

- Chaque intérêt peut garder six étapes de recherche (`Interest.path`, ADR 0406). Les observations et les
  changements de goût se relisent dans « Qui elle devient ». Le premier bilan documenté remplace le résumé
  repris d'un ancien journal. Une étape et ses lectures ne sont pas proposées à nouveau aux réflexions de la nuit.
  Un article lu pour un travail commandé reste hors de ces pistes. Dans une recherche née d'un signal public,
  la lecture peut donner une piste nouvelle, alors qu'un intérêt déjà constitué attend son propre bilan.
  En privé, sur un sujet explicite, elle peut retrouver ensemble son goût confirmé et sa question
  ouverte, sans les hypothèses ni ses réflexions de méthode (ADR 0407, 0408). La description entière de l'intérêt
  puis les mots d'un parcours ouvert peuvent retrouver le fil. Les textes consultés pour ce rapprochement
  restent soumis aux restrictions de personne et d'audience (ADR 0412). Son récit public peut
  évoquer les inflexions de ses lectures sur les sujets de sa persona, sans citer ses notes. Son journal
  reprend les changements du jour sans décompter les jours de silence. L'oubli d'une personne
  retire avec l'intérêt ce qui en est né. Aucun de ces textes ne modifie les traits de sa persona.

- Une estime qui a des causes (`self.touched`). Ce qu'elle sait d'elle (`self.knows`) : tenir parole, mener au bout,
  voir venir, dit en mots ; l'estime n'en bouge pas. Une réflexion (ADR 0096) ou une curiosité ordinaire
  (ADR 0366) menée au bout se lit dans son journal, sans toucher ni l'une ni l'autre.
- Son récit public (`narrative.py`) ne nomme personne. Le récit intime (`inner.py`, ADR 0391) le remplace devant qui
  connaît déjà ses sources (`company.py`). Les clients ne l’affichent jamais. Ses révisions motivées
  (`self.reconsidered`) héritent des droits des sources (ADR 0433). Un refus laisse le récit et les bilans à reprendre.
  Une réaction nouvelle peut rouvrir une question sur ses gestes (ADR 0408, 0410). La question reste hors conversation
  et tombe sans vécu récent. Un démenti suspend les récits concernés (ADR 0411).
- Elle peut comparer deux époques à partir de souvenirs directs ou des bilans de ses propres essais
  (`autobiography.py`, ADR 0446, 0447). Un constat ou un ressenti issu d’une comparaison, d’une lecture ou d’un
  objectif de projet peut lui revenir même après la fin de l’aspiration, sans nouvelle conversation.
  Chaque bilan garde ses limites. Deux impressions sur des pièces distinctes peuvent aussi lui suggérer une
  affinité. Deux constats sur ces mêmes créations peuvent en préciser le geste (ADR 0452, 0453).
  Sa lecture datée rejoint ses réponses et initiatives privées avec sa propriétaire. Les sources restent révocables.
  Ses centres d’intérêt (`self.interests`) se renouvellent la nuit à partir des pistes examinées par le modèle.
- Son journal a une version « à raconter », la seule montrée à qui n'en est pas le seul concerné ni ne sait déjà
  tout ce qu'il reprend (ADR 0372, `vocab.lineage.known_to` ; ce qu'elle a lu pour lui en est, ADR 0374 ;
  un sujet devenu délicat le ferme aux autres, pas à qui le lui a dit, ADR 0401) ;
  `self_journal` la
  relit, jamais devant une inconnue ni dans un salon. Le modèle dit lui-même ce que chaque
  rêve lui laisse (`[RÊVE: …]`) ; la couleur se pose au réveil (`self.woke_with`). Un moment déjà rêvé ne revient pas
  de sitôt (ADR 0390).

## Les essais dans une relation (ADR 0413, 0414, 0415)

Deux réactions explicites sur des souvenirs distincts peuvent justifier de reprendre le récit intime.
Quand la personne avait demandé des nouvelles, ce contexte accompagne aussi le retour dans le récit.
Mika peut y reconnaître une tendance chez elle et imaginer un essai. Les références aux retours permettent
de le revoir sans confondre l'intention et ce qu'elle a réellement fait. Le rappel contrôle les droits
avant de laisser cette piste éclairer un échange. Sa personnalité de départ reste indépendante.
Mika peut préciser quel indice changerait son choix. Si une réaction concerne une intervention où elle
avait cette piste sous les yeux, elle en retrouve la trace à la prochaine réflexion autorisée. Elle peut
confronter l'un des deux retours récents à un retour plus ancien déjà cité par cet essai, tant que les deux
sources d'origine restent accessibles. Avoir envisagé un geste ne prouve pas qu'elle l'a accompli.

La date du retour situe le geste. Son inscription et les retours encore en attente indiquent ce qui reste
à examiner, même après une reprise tardive. Le récit privilégie les réactions liées aux essais, puis la
diversité des souvenirs. Plusieurs pistes peuvent rester ouvertes, chacune avec ses restrictions d'origine.
Un changement de sujet les laisse en sommeil. Si Mika en relit une et ses deux preuves, elle peut la
réviser ou y renoncer explicitement. Les retraits et l'oubli atteignent aussi les pistes en sommeil.
Mika peut indiquer si cet essai change son envie de parler dans les mêmes circonstances. La mémoire
contrôle encore les preuves. Le soi pèse cette nuance avec les motivations admissibles (ADR 0418). Si l'essai porte sur la formulation ou dépend du contexte, elle peut
laisser cette nuance neutre.

## Ses motivations dans une relation (ADR 0416)

Le même appel peut décrire ce qui évolue dans son envie de compagnie ou de partager un peu d'elle.
La création cite un nouveau souvenir à deux, actif et sans confidence, parmi les moments présentés.
Une révision peut aussi citer un retour explicite inédit associé à la version encore active du même
besoin. Un retour tardif à une version remplacée ne rouvre pas sa remplaçante à lui seul (ADR 0418).
Le récit peut reprendre une motivation encore vivante, avec ses droits d'origine. Les références héritées
des motivations tiennent dans une fenêtre supplémentaire de souvenirs. Si cette place manque, le récit
écarte la relecture entière et conserve les droits du texte précédent. Même si la voix hésite
autant qu'elle a envie, les deux intensités et le texte effaçable continuent d'exister ensemble.

Dans `faculties/self/motivations.py`, chaque ressenti s'atténue sur la durée choisie par Mika. Un champ
absent ou invalide laisse vieillir la version précédente. Deux intensités nulles sur un nouveau vécu
l'abandonnent. L'oubli et le retrait des sources valent aussi pour les ressentis des récits précédents.
Le fait `self.motivations_for` ne livre que des références encore actives. Les mots restent privés.
Pour arbitrer les suggestions, `self.preferences` transmet l'inclination de chaque besoin autorisé
pour cette personne. La préférence pour un sujet et le décalage du moment de parole restent séparés (ADR 0419).

La demande de rythme de l’interlocuteur peut nuancer le moment de parler même hors du cercle des
propriétaires. Elle ne donne aucun accès au récit intime. Elle participe au même calcul que les envies
et l’essai, sans s’ajouter à un effet de même sens. Elle ne favorise aucun sujet. Une pause temporaire
suspend la préférence précédente sans prolonger sa durée (ADR 0421).

## Ses aspirations (ADR 0417)

Dans `aspirations.py`, une aspiration peut naître d’un moment partagé, d’une initiative privée remise
et reliée à un souvenir (ADR 0438), ou de son propre travail vérifié par `encounters.py` (ADR 0450).
Une reprise demande une version relue et un vécu d’un jour local ultérieur. Après expiration, une pause ou une question issue d’un bilan
reste reconnaissable un horizon de plus, sans relance ni partage (ADR 0441). Un abandon termine le fil.
Le récit hérite des personnes et des restrictions des travaux relus. Au-delà du budget de sources,
il les laisse de côté. Le retrait d’une source atteint toutes les reprises qui en dépendent.

`self.aspirations_for` donne les références actives du même cercle. L’envie de confier quelque chose
se rédige à part. Le composeur ne va chercher que ces quelques mots, jamais l’ébauche. Un retour relié à
la version montrée ou à une version récente du même fil peut éclairer sa prochaine réflexion. À lui seul,
ce retour permet un abandon explicite. Le filtre de copie intégrale protège l’ébauche contre une reprise
littérale dans un autre champ. Il ne garantit pas la détection des paraphrases. Les numéros
attestent les occasions et les sources. C’est la voix qui juge le lien, la nouveauté et l’intérêt du projet.

Deux aspirations indépendantes peuvent en inspirer une troisième (ADR 0432). Mika précise leur lien.
Chaque fil garde ses droits, ses essais et ses réactions. Aucune piste n’est évincée.

Un seul bilan neuf peut aussi lui inspirer un autre cap (ADR 0448). Mika cite son constat ou son
impression et en donne le motif. Elle peut lui consacrer un essai local pris sur la piste d’origine.
Sans nouveau moment partagé, le nouveau fil hérite de son échéance et vit des seuls essais cédés.

Le récit peut aussi réexaminer une fois son souhait avec les bilans cités (ADR 0449).
Seul un bilan peut fonder ce nouveau cap. Une idée tardive ne crée aucun crédit.

Un nouveau moment à deux, vécu un jour ultérieur, peut donner un premier essai au rapprochement.
Sans nouvel échange, deux bilans distincts des versions actuelles peuvent suffire si l’un vient d’arriver.
Mika sait quand ils viennent du même document et apprécie ce que chacun apporte. Une copie littérale
ne compte pas double. Reprendre le même cap reste possible dans son propre fil (ADR 0433).
L’intuition reste privée. À elle seule, elle ne déclenche aucun essai. Une lecture personnelle plus
récente peut lui donner sa première question (ADR 0434). Tant qu’un nouveau moment à deux ne l’a pas
nourrie, l’intuition expire au plus tard à la première des deux échéances d’origine.

## Ses essais privés (ADR 0426 et 0428)

Dans `experiments.py`, Mika choisit sa question et son délai. Elle peut écrire, dessiner ou calculer
deux variantes et garder celle qu’elle préfère (ADR 0436, 0451). Elle retrouve son ébauche, les
créations récentes et la version retenue. Un second appel compare les pièces. Pour un programme,
`studio.py` produit les grilles ou les nombres. Le bilan doit citer une différence entre sorties.
Les images PNG sont facultatives selon les capacités du modèle du récit. Programmes et pièces restent privés.

Mika peut choisir une lecture locale parmi les titres proposés à tour de rôle par intérêt, les plus
récents d’abord. Elle confronte son attente à l’extrait conservé et cite un passage unique vérifiable.
Le passage reste privé. Cette relecture laisse ses goûts et ses intérêts intacts.

Pour un projet local (ADR 0437, 0438, 0440), elle relit en privé ses souvenirs à l’origine du fil,
sa proposition éventuelle, son attente, le compte rendu et des extraits du dépôt à la clôture.
Seul le rapport ou un fichier peut étayer son bilan. Le projet ignore les motifs et les souvenirs.

Dans `faculties/self/inquiries.py`, une aspiration peut aussi attendre une lecture nouvelle (ADR 0429).
Mika désigne un sujet du tirage ordinaire et choisit combien de temps attendre. L’attente reste liée
à la question, à sa version et à la personne concernée. L’exploration connaît le sujet seul. Au retour,
l’atelier confronte les nouveaux extraits à l’attente dans le second appel déjà prévu. La réservation
de ce second appel survit au redémarrage. Un bilan refusé, une source déjà connue du parcours ou
une attente devenue caduque ne donnent aucune impression.

Chaque version ordinaire reçoit des essais, échecs compris. Zéro suspend l’atelier. Décliner les voies proposées
suspend la question sans nouvel appel. Sur un bilan neuf, Mika peut céder un essai libre d’une piste en
pause à une autre épuisée, même pendant son dernier horizon. Le transfert motivé reste local (ADR 0435, 0441).
Mika peut aussi préciser le motif privé de son aspiration et, si elle est en pause, poser une nouvelle
question sur son budget restant (ADR 0439). Ce motif peut exister dès la naissance du fil.
Choix et bilan retrouvent les mêmes souvenirs autorisés. Mika peut distinguer son hypothèse, son
constat sur les pièces citées et les limites de sa démarche. Si elle diffère, elle peut garder
une intuition et ce qui la retient. Le récit et le prochain essai retrouvent ces nuances avec les
questions, méthodes et bilans récents. Aucune conclusion n’est certifiée (ADR 0430, 0442).

Plusieurs essais peuvent nourrir un récit intime sans nouvelle conversation. Seuls les bilans
présentés comptent comme relus.
Même après expiration du fil, reprendre un récit antérieur conserve ses restrictions
et ses personnes. Si ses sources supplémentaires dépassent le budget d’une relecture, son texte reste
de côté. Les variantes restent hors de ce récit. Ni le portrait commun ni les goûts publiés ne sont modifiés par l’atelier.

Une pause ou une question sans essai disponible peut retrouver une occasion (ADR 0431, 0441).
Un souvenir discret peut remonter avec le bilan. Mika dit en privé ce que ce moment rend possible.
En reprenant une question ouverte, elle peut la garder ou la reformuler. L’atelier retrouve le motif,
les souvenirs de départ et les nouveaux, avec leurs droits.

Une autre voie passe par les lectures personnelles des intérêts. Le récit présente chaque titre une fois
avec les pistes possibles. Mika peut passer ou choisir une seule piste. Elle garde la question en pause
ou en formule une première pour l’intuition, en écartant les documents déjà étudiés par les deux fils.
Sa question et son attente réservent ce seul texte. La disparition du document ou du droit de lecture
ne donne lieu à aucun essai de remplacement. Seul un bilan sur un passage vérifié peut ouvrir une suite,
dans les limites de temps et d’essais disponibles.

La fréquence de ses explorations et les projets interrompus lui donnent des repères. Une période
sans lecture ne suffit pas à lui attribuer une perte de goût. Mika apprécie elle-même la portée de ces indices.
Quand son doute nomme déjà plusieurs blocages ou promesses manquées, la même tendance ne lui revient
pas une seconde fois dans le bilan. Elle peut le confronter au récit qui lui revient devant cette personne.

## Où le code influence encore son jugement (ADR 0408, 0409, 0410)

| Mécanisme | Ce qu'il règle | Limite à surveiller |
|---|---|---|
| Choix du sujet dans `faculties/self/model.py` | En privé, un sujet explicite ou deux thèmes de sa persona sans personne associée. La question et le goût restent distincts. | Les mots communs et quelques tournures reconnues peuvent manquer une allusion ou confondre deux sujets. |
| Rappel de ses propos dans `faculties/memory/recall.py` | Le vocabulaire de la demande et les plongements servent à retrouver ses mots. | Mesurer sur des paraphrases les oublis et les rappels hors sujet. Une déclaration rappelée reste une impression. |
| Expérience personnelle dans `faculties/goals/evolution.py` | Écarte certaines formulations qui lui attribuent l'expérience physique d'un auteur. | Des formulations inédites peuvent passer. Distinguer une source lue d'une action effectuée reste indispensable. |
| Naissance et tirage des intérêts dans `faculties/self/interests.py` et `faculties/goals/tend.py` | La fréquence, le repos et les budgets bornent les occasions d'explorer. | Une envie courte peut s'estomper avant la prochaine occasion. Une lecture fréquente ne mesure pas sa satisfaction. |
| Effet de ses choix | La recherche associe une attente à un essai ultérieur du même parcours. En conversation, la relecture peut relier une réponse au retour explicite qui suit. | Ces indices permettent de revisiter une décision. Le modèle peut se tromper sur le lien de cause à effet. |
| Récit intime dans `faculties/self/inner.py` | Le vécu récent permet de remettre un doute en perspective. | Les numéros attestent la présence des souvenirs. La pertinence de leur lien et les conséquences de la réaction restent à apprécier. |
| Suivi dans `faculties/memory/life.py` et `faculties/others/initiative.py` | Des délais et l'ancienneté du dernier échange déterminent quelles prises de nouvelles peuvent concourir. | L'écoulement du temps ne dit ni comment une situation s'est terminée ni si une relance serait bienvenue. |
| Silence et répétitions dans `faculties/attention/silence.py` et `faculties/expression/habits.py` | Le code constate une attente sans réponse ou relève une habitude de formulation. | Le sens d'un silence et l'intérêt de poser une nouvelle question relèvent du modèle. |
| Trajets dans `plugins/location/__init__.py` | Le partage autorisé et la fraîcheur des indices bornent le contexte accessible (ADR 0403). | Une position seule ne prouve aucune arrivée. Ces contrôles ne doivent pas devenir des préférences apprises. |
