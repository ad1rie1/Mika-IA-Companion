# La faculté `expression` : comment ce qu'elle ressent sort d'elle

Elle confirme les paroles acceptées par le canal. Elle lit les balises de la réponse et les retire du texte livré ; elle tient le style,
ce qu'elle se répète, la seconde passe de l'autrice, le murmure et la livraison.

| | |
|---|---|
| Faculté | `faculties/expression/` (la carte de ses modules est dans son `__init__.py`) |
| Balises | `faculties/expression/tags.py` |
| Décisions | 0043, 0054, 0076, 0093, 0112, 0114, 0140, 0154, 0368, 0422, 0423, 0424, 0425 |

## Les règles à ne pas casser

- Le fil ordinaire garde aussi les confirmations des réponses et des initiatives libres, même sans sujet
  attesté. La relecture des entrées en matière fournit les extraits récemment transmis pour comparer le fond
  de ses récits (ADR 0422). Cette comparaison reste réservée au choix d'une initiative libre en privé.
  La même lecture situe le dernier message reçu et sa réponse confirmée, sans recopier les mots de l’autre
  ni déduire une réaction de la seule proximité de deux messages (ADR 0423).

- Quand le canal accepte une parole privée suivie, `expression.handed_over` en garde la référence
  et celle du sujet si la relecture l’a établi (ADR 0425). Le canal web peut assurer la mise à disposition dans l’historique.
  Aucune confirmation de lecture de la personne n’en découle (ADR 0419).

- Les initiatives privées se comparent aussi entre elles sur le fil autorisé. Les réponses intermédiaires
  ne masquent plus une formulation revenue à l'identique. La remarque suit les habitudes jusque dans la
  seconde passe sans imposer de formulation (ADR 0413).

- **Les balises ne partent jamais vers la personne** : l'émotion en facettes (`[EMOTION: sad 0.6, love 0.3]`), la
  lecture de la personne (`[EN_FACE: …]`), la marque de mensonge (`[MENSONGE: …]`, qui ne garde que la place du
  passage faux), la citation d'une découverte racontée (seules les bornes restent, ADR 0424).
- **Une maison par règle de parole** (ADR 0154) : le style dit le rôle et le protocole ; la forme (longueur, registre,
  émojis, la façon d'une question) est aux codes de l'autrice (« COMMENT TU ÉCRIS ICI » ou la seconde passe,
  ADR 0140) ; « TA RÉPONSE » dit de réagir en personne ; ses questions sont à son caractère.
- **Ses redites sont des faits** dans « CE QUE TU TE RÉPÈTES » (ouvertures de deux mots, d'un mot plein ou d'un
  émoji, formules, part de ses messages qui portent un émoji, trois questions d'affilée, ce qu'elle vient de dire
  d'elle), relevées sur le fil que relit son historique. Pas de relecture par des regex.
- **L'autrice lit ce qu'elle se répète** (ADR 0368) : ses redites passent à la seconde passe, dans le message et
  jamais dans la consigne. Sans elles, elle n'a que le fil à imiter. Ni son humeur ni sa posture : le brouillon les
  porte déjà.
- Un changement de sa voix se mesure au banc `tools/banc_conversation/` (ADR 0112).

## Le reste

- Le murmure : un prélude, à la personne visée ou en voix intérieure. La seconde passe (`polish.py`, ADR 0114) : une
  autrice écrit la suite du fil depuis son premier jet. La livraison part vers les transports par la file de sortie.
