# La faculté `others` : ce qu'elle devine des autres

Ce qu'elle sent des gens en leur répondant, ce qu'elle apprend d'eux (leur ton, leurs délais, leurs heures),
l'inquiétude, et les motifs d'initiative qui en naissent.

| | |
|---|---|
| Faculté | `faculties/others/` (les motifs dans `initiative.py`) |
| Contrat | `contracts/others.py` |
| Banc | `tools/banc_lecture/` mesure la lecture de la personne |
| Décisions | 0028, 0035, 0043, 0046, 0052, 0054, 0093, 0094, 0150, 0154, 0360, 0362 |

## Les règles à ne pas casser

- Pour une initiative privée suivie, la mesure du délai de réponse commence à la confirmation
  du transport. Une parole refusée ne renseigne pas sur les habitudes de la personne (ADR 0424).
  Un retour adressé apaise l’attente sociale. Pour dater la réponse à une question, Mika vérifie dans
  son tour privé si la personne répond au point demandé. Seule la section réellement lue associe
  l’initiative et le message reçu à ce jugement facultatif (ADR 0454).

- **Ce qu'elle sent des gens, c'est le modèle qui le lit** en leur répondant (`[EN_FACE: …]` : des facettes, un geste
  envers elle, un événement grave), jamais une liste de mots.
- **Les heures d'une personne ouvrent sa nuit à elle, jamais ne ferment sa journée** (`others.hours`).
- **Un motif d'initiative se dit comme un fait** (ADR 0154), jamais sur la foi d'un tiers — sauf l'envie de prendre
  des nouvelles de quelqu'un dont un tiers lui a appris quelque chose de dur, qui ne dit ni quoi, ni qui, ni qu'il y
  a quelque chose (ADR 0362) ; ce qu'elle en fait, son caractère le dit.

## Ce qu'elle en fait

- Seule une initiative visible qui attend une réponse ouvre une mesure du délai (`agency.intent`, ADR 0405).

- L'inquiétude, née aussi de sa propre réponse, la pousse à prendre des nouvelles (`others.check_in_at`).
- Ce qu'un tiers lui apprend de dur sur une personne qui lui parle (`memory.HEARD_OF`) lui donne envie de prendre de
  ses nouvelles le lendemain (`check_in_heard`), entière d'une amie liée à la personne, la moitié sinon ; jamais
  murmurée. Si la personne écrit d'abord, sa réponse en privé le sait, une fois (`heard_of`) (ADR 0362).
- Les motifs : prendre des nouvelles (`check_in`), un moment prévu, la veille (`cheer`), comment il s'est passé
  (`follow_up`), un jour qui se fête (`celebrate`), la date d'un deuil d'une proche (`remembrance`). Un suivi est
  gradué par l'importance et se tait les jours durs. Un moment d'un proche que la personne a raconté est un des
  siens (ADR 0360) : « alors, ta mère ? » ; sa consigne dit alors « dans la vie de Sam », pas « pour Sam »
  (`others.initiative.*_close`).
- Les suivis admissibles se comparent avec l'essai relatif à chaque sujet. À force égale,
  l'importance puis la date départagent les moments (ADR 0419).
- Pour un moment important annoncé à l'avance, un message sur un autre sujet diffère le suivi. L'initiative
  garde son fil et vérifie que le moment reste d'actualité avant l'envoi (ADR 0404).
  Une personne qui veut reprendre elle-même le sujet peut le préciser après l'annonce, puis changer d'avis.
  La mémoire porte la consigne sur cette seule occurrence (ADR 0412).
  Mika peut aussi décider d'attendre du nouveau. Seule la version du moment qu'elle examinait est écartée
  du suivi. Elle peut encore se raviser après une abstention ordinaire (ADR 0413).
  Une prise de nouvelles en cours de transmission réserve son occasion. Après un détour, un échange
  privé peut rendre l’occasion disponible dans sa fenêtre si la mémoire la dit encore ouverte (ADR 0454).
- Ses attentions suivent des tables par proximité (`social.ByCloseness`, ADR 0150) : une amie entière, une
  connaissance un peu, une inconnue rien.
- Un au revoir se reconnaît à sa forme, à l'arrivée du message (`others.farewell`). Trois réponses d'un mot : faire
  court.
