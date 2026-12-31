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
| Décisions | 0019, 0036, 0043, 0047, 0053, 0070, 0087–0090, 0096, 0100, 0114, 0137–0139, 0141, 0152, 0153, 0226, 0363, 0366, 0372, 0374, 0390, 0391, 0401, 0406, 0407, 0408, 0409, 0410, 0413–0418 |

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
- Son récit part de ce qui a marqué et se réécrit quand elle a changé. Il y en a deux (ADR 0391) : celui de tous
  (`narrative.py`), où personne n'est ; l'intime (`inner.py`), fait de ce qu'elle a vécu avec sa propriétaire, qui
  prend sa place dans son prompt devant qui sait déjà tout ce qu'il reprend (`company.py`, la même règle que son
  journal), et que les clients ne montrent jamais. En l'écrivant, elle dit celle de ses notes sur elle qu'elle ne
  dirait plus pareil, et pourquoi (`self.reconsidered`). La révision garde les droits de ce qu’elle a lu (ADR 0433).
  Une réponse interrompue ou un refus laisse le récit et les bilans à reprendre. Une interrogation provisoire sur ses
  réactions peut aussi revenir au récit intime suivant avec ses sources (ADR 0408). Pour les souvenirs déjà
  retenus avec sa propriétaire, Mika peut y confronter deux interprétations de ses propres gestes avec elle
  (ADR 0410). Une réaction nouvelle à un souvenir admis peut renouveler sa réflexion, à la date du retour.
  Un démenti masque les récits qui reprenaient la source jusqu'à réécriture (ADR 0411). La question reste hors des
  conversations et disparaît si Mika ne la renouvelle pas sur un vécu récent. Ses centres d'intérêt vivent
  (`self.interests`) : d'autres naissent la nuit de ses pistes, jugés par le modèle et bornés par le code.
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

Dans `faculties/self/aspirations.py`, un moment à deux ou une initiative privée remise et reliée à un
souvenir peut inspirer une aspiration libre (ADR 0438). Une reprise demande une version relue et une
expérience d’un jour local ultérieur. Une piste en pause peut être reconnue encore un horizon après
expiration, sans travail ni partage. Un abandon explicite termine le fil.
Le récit hérite des personnes et des restrictions des travaux relus. Au-delà du budget de sources,
il les laisse de côté. Le retrait d’une source atteint toutes les reprises qui en dépendent.

Le fait `self.aspirations_for` livre les références actives du même cercle. L’envie de confier quelque chose
se rédige à part. Le composeur ne va chercher que ces quelques mots, jamais l’ébauche. Un retour relié à
la version montrée ou à une version récente du même fil peut éclairer sa prochaine réflexion. À lui seul,
ce retour permet un abandon explicite. Le filtre de copie intégrale protège l’ébauche contre une reprise
littérale dans un autre champ. Il ne garantit pas la détection des paraphrases. Les numéros
attestent les occasions et les sources. C’est la voix qui juge le lien, la nouveauté et l’intérêt du projet.

Deux aspirations actives issues de souvenirs distincts peuvent en inspirer une troisième (ADR 0432).
Mika identifie les deux versions qu’elle vient de relire et formule en privé ce qu’elle cherche à travers
elles. L’atelier retrouve cette hypothèse au fil des reprises et conserve les droits des deux sources.
Les essais et les réactions restent attachés à leur propre fil. Aucune piste n’est évincée à l’atelier.

Un nouveau moment à deux, vécu un jour ultérieur, peut nourrir cette découverte et un premier essai.
Sans nouvel échange, deux bilans distincts des versions actuelles peuvent suffire si l’un vient d’arriver.
Mika sait quand ils viennent du même document et apprécie ce que chacun apporte. Une copie littérale
ne compte pas double. Reprendre le même cap reste possible dans son propre fil (ADR 0433).
L’intuition reste privée. À elle seule, elle ne déclenche aucun essai. Une lecture personnelle plus
récente peut lui donner sa première question (ADR 0434). Tant qu’un nouveau moment à deux ne l’a pas
nourrie, l’intuition expire au plus tard à la première des deux échéances d’origine.

## Ses essais privés (ADR 0426 et 0428)

Dans `faculties/self/experiments.py`, Mika choisit une question et un délai. Éveillée et disponible,
elle peut écrire deux variantes ou retravailler un écrit privé de ce fil (ADR 0436). Elle retrouve
son ébauche, ses écrits récents de cette version et le texte qu’elle a choisi de garder, même après
une reprise. Le moteur fournit l’original exact. Un second appel compare les deux textes sur pièces.
Mika peut préférer l’ancien, garder le nouveau ou libérer son choix. Les écrits restent privés.
La comparaison ne prouve ni leur valeur ni leur réception.

Quand un intérêt apporte un article ou une page admissible, le même premier appel peut choisir une
relecture locale et formuler une attente. Seuls les titres sont proposés, à tour de rôle entre
les intérêts disponibles, en commençant par leurs lectures les plus récentes. Le second appel confronte
l’attente à l’extrait déjà conservé. Un passage unique vérifiable étaye le constat. L’impression rejoint
le récit intime, l’attente et l’extrait restent dans l’atelier. Le parcours des intérêts garde les lectures
d’origine. La relecture ne renforce pas le goût et ne sollicite aucun service de recherche.

Dans `faculties/self/inquiries.py`, une aspiration peut aussi attendre une lecture nouvelle (ADR 0429).
Mika désigne un sujet du tirage ordinaire et choisit combien de temps attendre. L’attente reste liée
à la question, à sa version et à la personne concernée. L’exploration connaît le sujet seul. Au retour,
l’atelier confronte les nouveaux extraits à l’attente dans le second appel déjà prévu. La réservation
de ce second appel survit au redémarrage. Un bilan refusé, une source déjà connue du parcours ou
une attente devenue caduque ne donnent aucune impression.

Chaque version reçoit des essais, échecs compris. Zéro suspend l’atelier. À la relecture d’un bilan neuf,
Mika peut céder un essai libre d’une piste en pause à une autre qui a épuisé sa part (ADR 0435).
Ce transfert motivé reste local, survit au redémarrage et ne prolonge aucun fil.
Mika peut aussi préciser le motif privé de son aspiration et, si elle est en pause, poser une nouvelle
question sur son budget restant (ADR 0439). Ce motif peut exister dès la naissance du fil.
Le second appel distingue ce que Mika retire de l’essai et ce qui motive son choix (ADR 0430).
Une limite observée peut suffire à changer de question ou à s’arrêter sans conclure. Avant le choix de
l’essai suivant, elle retrouve les questions, méthodes, impressions éventuelles et bilans récents de ce fil.
La reprise conserve ces éléments. Une proposition de projet suit les précautions de l’ADR 0438.

Les bilans et impressions peuvent alimenter le récit intime sans attendre de nouveau message. Plusieurs
essais peuvent avoir eu lieu entre deux récits. Seuls ceux présentés comptent comme relus.
Même après expiration du fil, reprendre un récit antérieur conserve ses restrictions
et ses personnes. Si ses sources supplémentaires dépassent le budget d’une relecture, son texte reste
de côté. Les variantes restent hors de ce récit. Ni le portrait commun ni les goûts publiés ne sont modifiés par l’atelier.

Une question en pause peut retrouver une occasion (ADR 0431). Lors du récit intime, Mika revoit la question
avec le bilan. Un moment à deux peut remonter même si les souvenirs plus marquants masquaient le nouveau.
Pour lancer un essai à partir de ce moment, elle dit en privé ce qu’il rend possible. L’atelier retrouve ce
motif en choisissant la méthode. La reprise conserve les droits des deux moments.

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
