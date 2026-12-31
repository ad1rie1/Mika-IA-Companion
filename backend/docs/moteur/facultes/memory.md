# La faculté `memory` : sa mémoire

Souvenirs, croyances, promesses, moments de la vie des autres, ce qu'elle a lu. Chaque conversation est relue par le
modèle ; ce qu'il en tire entre dans un index de vecteurs, et le rappel est hybride et filtré par ce que l'audience
peut entendre.

| | |
|---|---|
| Faculté | `faculties/memory/` (les modules par sous-sujet : plus bas, « Où va un sous-sujet ») |
| Contrat | `contracts/memory.py` : ses événements, tous publics ; ses vues ; ses mots |
| Porte commune | `vocab/knowledge.py`, `vocab/privacy.py` (`admissible`), `vocab/lineage.py` (`admits`) |
| Outils | `memory_search` (avec `ressenti`), `memory_promise_done` |
| Décisions | 0010, 0043–0055, 0074–0087, 0091, 0092, 0099, 0102, 0107, 0110, 0111, 0127, 0128, 0153, 0224, 0230, 0314, 0315, 0357, 0360, 0361, 0362, 0364, 0366, 0367, 0370, 0371, 0374, 0384, 0385, 0386, 0387, 0388, 0401, 0407, 0409, 0410, 0418 |

## Les règles à ne pas casser

- Une promesse datée choisie pour une initiative passe en tête des promesses autorisées pour cette personne.
  Elle reste due si sa référence manque ou si la relecture refuse le texte (ADR 0405).

- **Une seule porte** (ADR 0078, 0082) : hors de la faculté, ce qu'elle sait ne se lit que par les vues du contrat
  (`KNOWLEDGE_VIEW`…), chaque ligne avec sa filiation, sous le verdict commun. Ses mots (statuts, provenance
  `memory:<n>`, origines) sont au contrat : personne ne les récrit en clair.
- **Un secret explicite ne quitte jamais son confident** : jamais en salon, même devant qui l'a confié, sans laisser
  deviner qu'il existe. Le privé se tait sans mensonge.
- **Ce qui en dérive suit ses sources** (`withdrawals`) : un rêve, son journal, son récit, son portrait ne gardent que
  ce que leurs sources permettent. Le secret que Bob a confié sur Sam ne revient pas à Sam par un rêve.
- **Ses répliques ne deviennent pas des souvenirs** ; un souvenir à la première personne est toujours le sien.
- **Ce qui ne peut pas se dire n'étouffe pas le rappel** de ce qui peut se dire.
- **Qui a raison ne dépend pas de qui l'a entendu** : la personne concernée, un témoin de première main ou le même
  témoin qui se corrige remplacent une croyance ; une source moins sûre conteste seulement. Celle qui en précise une
  autre (`refines`) la remplace sans la démentir : ni confusion, ni doute, ni changement d'avis (ADR 0382).

## La consolidation (ADR 0111, 0153, 0224, 0409, 0410, 0411, 0413)

- Un retour sur une prise de nouvelles peut retrouver l'initiative qui a effectivement abordé le moment,
  même pour tenir une promesse. Son numéro permet de comparer un ancien intitulé autorisé hors du calendrier.
  Une hypothèse du récit intime ne revient qu'avec un retour pertinent. Les deux souvenirs dont elle dépend,
  leurs interprétations et les autorisations du récit doivent toujours être présents.
- Une réaction explicite à une parole de Mika porte aussi la référence de l’aspiration éventuellement
  montrée pendant sa rédaction. Le récit intime peut ainsi retrouver ce fil sans déduire du seul
  contexte que la conversation portait dessus (ADR 0417).
- Dans un retour privé sur une initiative libre, la personne peut préciser la fréquence qu’elle souhaite
  pour les suivantes. La relecture cite ses mots exacts. La durée court à partir du message reçu, même si
  la consolidation vient plus tard. `memory.pace_for` vérifie l’adresse et les droits. Le rappel peut
  retrouver ce retour à propos d’un autre sujet, dans le budget et avec le verdict habituels (ADR 0421).
- `motivations_shown` conserve au plus deux numéros de versions présents dans les fragments retenus
  du message de Mika. Une réaction explicite les transporte même quand elle renforce un souvenir existant.
  `memory.tried` donne au soi les essais dont les deux preuves et le motif sont encore valides (ADR 0418).
- Le fragment privé qui présente l'essai cite son récit d'origine. Une réaction à la parole qui a vu ce
  fragment en garde le numéro, même si elle renforce un souvenir existant. Ce lien revient à la réflexion
  de Mika tant que les deux sources de l'essai sont encore admises (ADR 0414).
  L'inscription et le message d'origine distinguent une reprise tardive d'une réaction nouvelle.
  Le rappel vérifie la dernière réaction de chaque souvenir et cherche parmi les essais encore admis
  jusqu'à en trouver un pertinent (ADR 0415).
  L'arbitrage utilise le même contrôle des deux preuves. Il ne lit aucun texte et s'en tient au motif et au
  sujet exacts. L'élan facultatif est une valeur numérique du journal. Les mots de l'essai restent effaçables.

- Dans un fil privé, la relecture peut proposer une hypothèse sur l'effet d'une intervention. La réaction entière
  et les deux numéros sont vérifiés. La dernière intervention peut servir de contexte à la fenêtre suivante.
  Le reçu du canal doit précéder la réaction pour une parole suivie. Un détour peut renseigner le rythme
  du contact sans attribuer le retour à l’envie écartée (ADR 0424).
  Une même remarque peut éclairer à la fois une préférence et l'effet d'un geste précis. Seul un retour
  explicite rattaché à ce geste dans un souvenir peut nourrir un essai.
  Les échanges relayés, professionnels ou secrets restent exclus. Un renforcement peut ajouter une observation
  différente. Des réactions distinctes restent identifiables même avec un résumé commun dans une seule
  extraction. Les 64 références récentes suivent l'ordre des réactions. Leur texte reste effaçable.
- Lors d'une reprise, `retry.py` vérifie les sources déjà inscrites, masque les messages protégés ou démentis
  et filtre les renforcements répétés. Le téléphone passe par ce même contrôle. Le contexte seul ne constitue
  jamais une preuve nouvelle. Une citation mixte conserve les messages du passage en cours.
- Le rappel et la recherche volontaire rattachent jusqu'à deux observations aux souvenirs autorisés pour la
  même personne. Une initiative privilégie son fil, puis les moments de première main de même motif dont les
  intitulés se recoupent par les mots ou le sens. L’index sémantique compare seulement les moments autorisés.
  Les gardes ne comptent pas. Le modèle juge la pertinence de la comparaison.
  Les engagements dus et annonces restent exclus. Rétractation et oubli retirent les références.
- Entre réponse et initiative privées, les sources du dernier tour remis peuvent rester candidates.
  Le rappel revérifie les droits de première main et garde ses plafonds (ADR 0441).

- **Un souvenir dit s'il a été vécu** (`Remembered.lived`) : dit dans une conversation, pas lu ailleurs. L'attention
  s'en sert : c'est la relecture qui dit ce qui lui reste d'un échange (ADR 0384).
- La relecture (`consolidation.py`) lit sa persona compacte (`self.portrayed`) : ce qu'elle garde d'elle se juge à ce
  qui est vrai d'elle. Sa mémoire est prête avant sa première réponse.
- Ce qu'elle sait déjà lui est montré par `shown.py`, ce que le code en garde décidé par `kept.py` ; les mêmes pour ce
  qu'on lui montre d'un téléphone (`relayed.py`). Elle voit d'abord ce qui se rapproche de la conversation (ce
  qu'une correction ou une discrétion doit pouvoir désigner), puis ce qui dit un lien de ses personnes (ADR 0357).
- **Elle relit un téléphone par morceaux, et ne se répète pas** (ADR 0386) : elle y voit ce que cette conversation
  lui a déjà appris, souvenirs compris — au-delà de l'anodin, seulement ce que la personne qui l'a reçue et une autre
  de cette conversation savent toutes deux (`shown.may_show`).
- Une extraction invalide va dans une file durable, reprenable dans la console, sans bloquer le curseur ; ses deux
  sources (son fil, ce qui est relayé) y entrent par une seule mise en file (`consolidation.deferral`). Un texte un
  peu plus long que demandé n'est pas invalide : il se garde entier (`extraction.prose`, ADR 0382).
- Les similarités de l'index sont centrées sur le fond du modèle, pour que les seuils valent pour tout modèle ; une
  comparaison entre souvenirs passe `document=True`.

## La confidentialité (ADR 0091, 0092)

- Ce qui peut se dire ici, élément par élément, se juge dans `hearing.py` (le verdict, le témoin auquel l'attribuer,
  ce que cette audience peut entendre) ; le rappel, les outils, la nuit et la console le lisent de là.
- La personne qu'une clé désigne maintenant, et celle qu'une mention désigne présumément, se lisent par
  `contracts.identity.resolvers`.
- Ce qui touche un sujet délicat d'une personne devient une confidence, pour toutes les facultés (`memory.delicate`) :
  à l'arrivée d'un élément, quand son portrait change, et quand le registre lui relie une clé de plus (ADR 0351) ; ce
  qui en était tiré se ferme aux autres, pas à qui le lui a dit (`vocab.lineage.confided`, ADR 0401).
- **Nommer exige un lien** (ADR 0092) : la vie de quelqu'un ne se dit nommément, au-delà de l'anodin, qu'à qui a un
  lien déclaré par la personne ou était là. Compte comme raconté ce que sa réponse a repris, pas ce que montrait son
  prompt.
- **Montré ferme les portes, raconté se dit** (ADR 0367) : `memory_told` garde à part la dernière fois que sa
  réponse a repris le fond d'un élément (`said_at`). Un récit suivi attend le reçu, même après fusion
  (ADR 0425). Le rappel le signale en tête à tête, sauf pour ce que la personne sait déjà.
- **Raconter sans nommer** (ADR 0091, `veiled.py`) : à qui n'a aucun lien connu, une version sans nom écrite par la
  relecture. Jamais pour un secret ni pour la vie de sa propriétaire, et seulement en réponse.
- **D'où vient un secret** (ADR 0385, `secret_from`, `secrets.py`) : demandé, lu à un service, ou deviné. Seul un
  secret demandé en ferme d'autres par ressemblance (`secrets.kept_secrets`) ; ce qu'elle lit à un service ne ferme
  que son propre témoignage (`contracts.memory.closes`). Toute écriture d'un secret dit sa raison (`c.sealed`).
  Ceux que personne n'a demandés se lèvent par `mika secrets` (`memory.unsealed`).

## Croyances, vie des autres, ressenti (ADR 0075, 0080, 0081, 0083, 0086, 0107, 0360)

- Une croyance est une proposition et ses témoignages (`testimonies.py`, `memory.attested`) ; elle l'attribue à un
  témoin que l'audience entend. La discrétion demandée par la personne concernée ferme tout.
- Les moments de la vie des autres (`life.py`) gardent leur fil (`memory.moment_thread`) ; quand quelque chose de
  grave la touche, même raconté par un tiers, le banal se tait (`memory.hard_times`) ; ce qu'un tiers lui apprend de
  dur, même sans être marquant, est gardé à part et résolu à la lecture (`memory.heard_of`, pour `others`, ADR
  0362) ; une détresse se dit le lendemain, comme un fait, même
  sans moment noté (`memory.distressed`, ADR 0327). Ce qu'elle voit venir est `memory.ahead` ; comment un
  moment a tourné, `memory.resolved`. Une tâche n'est pas un moment de sa vie. Le moment d'un proche de qui le
  raconte est aussi le sien : la relecture la met dans ses personnes, pas pour quelqu'un de plus loin ; ce qu'elle en
  ressent se dit sous son nom ; une autre personne concernée qui le raconte de sa bouche garde le sien (ADR 0360).
  Une situation qui dure se suit tant qu'on en parle, pas depuis son début ; passé le délai elle se tait sans
  être finie, et revient dès que la personne en reparle (ADR 0364).
  Les initiatives de `needs` et d'`others` consultent le même fil. Le rappel indique lequel a motivé l'initiative
  parmi les moments admissibles pour son audience (ADR 0404).
  Une date explicite restreint la reprise en mots aux occurrences compatibles de la phrase. La relecture
  distingue le report d'un événement de sa répétition. Une consigne privée pour ce moment est inscrite avec lui ou
  par `memory.moment_guided`, avec la référence du message. La personne peut la modifier sans changer le résultat
  ni l'état de la conversation sur le sujet. L'archive et la tranche comparent les mêmes sources (ADR 0412).
- Une date garde sa précision (`timespan.py`), la vraisemblance dépend d'où ça vient (`likelihood.py`).
- Un élément porte ce que la personne en ressent et ce qu'elle-même en ressent, jugé par la relecture, jamais deviné ;
  cela ne se dit que là où le témoignage qui l'a dit s'entend.
- **Une période se rappelle** (ADR 0371) : « la semaine dernière », « octobre dernier », « il y a deux mois »
  (`vocab.days.window_of`) ramènent ce qui est né à ce moment-là (`recall.born_within`) et ses échanges de ce
  temps-là ; `memory_search` prend une période (`quand`). Un mois nommé seul n'est une période que dans l'outil.
- **Ce qui lui revient dit ce qu'il en reste** (ADR 0370, `salience.sharpness`, `lines.faded`) : un souvenir qui
  date, une croyance dont elle n'est pas ou plus sûre le disent en fin de ligne, au rappel comme dans
  `memory_search` ; un ressenti de plus d'un mois se dit au passé. C'est la même usure que celle qui endort
  (`salience.remaining`) : un seul calcul, jamais une seconde horloge. Un fait, pas une consigne d'hésiter.

## Qui est quelqu'un pour qui (ADR 0357)

- Un lien entre deux personnes n'a pas de texte à lui : ses mots sont la croyance qui le porte. Le graphe de
  `social` n'en est que l'index (`docs/moteur/facultes/social.md`).
- Dans le rappel (`recall.tied_beliefs`), ce qui dit un lien de qui parle (les siens, dits par lui) ou d'une personne
  nommée ne dort pas, et quelques-uns reviennent d'office ; ce qui concerne deux personnes nommées ensemble passe
  devant (`recall.between_named`) ; les uns et les autres en plus du plafond. Tout passe par le verdict : revenir
  d'office n'ouvre rien, et d'une même paire revient le dernier dit qui peut se dire ici.
- Rien ne revient d'office dans le dos de qui parle (`recall.behind_their_back`) : ce qui le concerne — pour le
  verdict, le registre ou une présomption — sans qu'il l'ait dit ni entendu.
- Une personne nommée se retrouve par le registre, dans le rappel (`recall.registered`) comme dans la relecture
  (`shown.known_beliefs`) ; ce qui revient d'elle se relit entier, avec ses témoignages (`hearing.items_by_id`) —
  sans eux, le ressenti qu'un témoin a confié passerait par un autre.

## Ce qu'elle lit, la nuit (ADR 0085, 0110, 0127, 0128)

- Ses lectures (`rss.read`, `mcp.consulted` quand l'accès garde ce qu'elle lit comme un savoir) sont relues la nuit
  par lots bornés (`reread.py`). Le rappel récent les date de l'ouverture du document (ADR 0407).
  Ce qu'elle a lu pour quelqu'un porte son nom : seules les nouvelles et les faits
  publics en restent. Elle juge ce que chaque croyance pèse, et une anodine s'efface bien plus vite qu'une importante
  (`salience.belief_half_life`, ADR 0387).
- La nuit (`night.py`) réunit les croyances notées deux fois avec les mêmes mots (`memory.joined`) ; elle ne fond pas
  deux souvenirs (ADR 0386). La relecture de ses lectures confronte deux témoins (`memory.confronted`).
- Une pensée restée forte, digérée la nuit, renforce le souvenir d'où elle vient (`night.origin_memory`) ; elle n'en
  écrit pas de copie, et sans souvenir d'origine elle ne laisse rien (ADR 0388).

## Elle, ses avis, ses promesses, ses mensonges (ADR 0046, 0076, 0087, 0361)

- Un goût exprimé en conversation reste une impression, même répété. Il revient si le sujet le justifie.
  Le parcours de ses recherches garde la responsabilité de la confirmation (ADR 0407).
- Rien de ce qu'elle dit en mentant ne devient une note sur elle. Ce qu'elle dit en
  nommant quelqu'un n'en est pas une, ni « l'avis » de qui lui parle ; son pronostic sur quelqu'un qu'elle connaît
  non plus (ADR 0361).
- Un avis né d'une lecture tient aussi longtemps, sans la définir (`FROM_READING`) : repris en parlant, ou à la place
  d'un avis qui la définissait, il la définit. Ce qu'elle revoit d'elle en écrivant son récit intime
  (`self.reconsidered`) remplace ou précise l'ancienne note (`hindsight.py`, ADR 0391). Elle reste privée et suit
  les personnes et les sources du contexte entier, y compris celles qu’elle n’a pas citées (ADR 0433).
- Son avis sur quelqu'un est une croyance d'une origine à elle, dont le contrat tient la forme : une opinion sur une
  seule personne, sans porteur ni lien, jamais sur elle ; préliminaire, le secret de qui l'a fait naître ; forgé, au
  moins personnel. Aucun témoignage, aucune jointure ni la parole d'un autre ne le rouvrent ou ne le remplacent ;
  seul son avis remplace son avis, et le revoir, c'est changer d'avis. Il se dit « ton avis » ; il n'est ni ce qu'elle
  sait sans pouvoir le dire, ni la vie de la personne, ni ce qu'on lui a confié, ni un secret qu'on lui a demandé de
  garder, ni une preuve de qui l'on est (ADR 0361).
- La relecture l'écrit dans sa liste « avis » (`kept.py`) : forgé si la personne jugée a parlé dans la conversation,
  préliminaire sinon, au nom de qui l'a fait naître ; rien d'un mensonge ni d'une conversation lue sur un téléphone.
  Elle voit à part ses avis nés de ce que ses personnes lui ont dit, hors salon (`shown.py`), et en change par
  « remplace ». Le souvenir qui reprend un avis fermé en suit le secret (ADR 0361).
- Quand on nomme quelqu'un, son avis sur lui revient (`recall.her_views`) : un par personne, le dernier qui peut se
  dire ici, même endormi, en plus de ce que le rappel en garde ; jamais par les liens d'office. Né des mots d'un
  autre, il se dit « ton impression, née de tes échanges avec… », jamais « … te l'a dit » (ADR 0361).
- À l'essai, une exception à 0082 : quand la personne jugée lui écrit en privé, qu'elle n'en a qu'un avis
  préliminaire vécu mal (son ressenti, jugé par la relecture) et peu de messages d'elle, elle reste un peu sur la
  réserve (`recall.reserve`, `reserve_messages`) : une ligne sans contenu, sans source, sans même dire qu'on lui a
  parlé d'elle. Son avis forgé l'éteint ; la console le dit par la même règle (`recall.wary`) (ADR 0361).
- Un rappel identifié dans la réponse citée peut porter une promesse reformulée. Deux heures précises
  distinctes séparent deux tâches. La promesse dite attend la confirmation du canal. Le retour après
  une diversion reste associé à la parole, sans créditer le sujet écarté (ADR 0419).
- Une promesse datée se tient le jour dit (`promises.py`). Sous condition, elle n'est jamais en retard et s'éteint sans
  avoir été manquée ; un rappel programmé ne remplace que celle qui dit la même chose (ADR 0382). Un mensonge pour botter en touche se garde, étiqueté,
  devant la personne seulement (`lies.py`). L'oubli emporte promesses et temps durs.

## Où va un sous-sujet (ADR 0315)

La mémoire a son modèle, qui n'est pas celui des projets : ses événements sont publics, donc tous au contrat
(`contracts/memory.py`) ; leurs réducteurs, ses faits et son appréciation sont dans `faculty.py`, seul ; ses
projections dans `projections.py` (`life_archive.py` pour l'archive de sa vie). Ce qu'un sous-sujet a de propre — ses
règles pures, son processus, son interprète, sa section — vit dans son module (`consolidation.py`, `night.py`,
`reread.py`, `life.py`, `promises.py`, `veiled.py`…) ; ses outils sont dans `tools.py`, ses vues dans `inspect.py`,
ses actions dans `actions.py`. Ce que plusieurs de ses modules partagent a un module à soi (ADR 0314) : les colonnes
d'une ligne de `memory_items` (`tables.py`), le verdict d'un élément (`hearing.py`), les mots d'une ligne que le rappel,
ses sections et ses outils écrivent — ce qui en fait douter, ce qu'on en ressent, un jour dit comme on le dit
(`lines.py`). Une garde le tient : `tests/architecture/test_memory_reduces_in_one_place.py`.
