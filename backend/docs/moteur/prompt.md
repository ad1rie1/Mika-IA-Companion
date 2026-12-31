# Le prompt et les outils

Ce qu'un épisode envoie au modèle : les sections que déclarent les facultés, dans un ordre unique, coupées au
budget ; puis une seule boucle d'outils, que la même porte offre partout.

| | |
|---|---|
| Composeur | `kernel/prompt.py` (`Composer`, `ChatPrompt`, `Fragment`, `cited`, `neutral`) |
| Ordre de lecture | `app/composition.py` (`READING`) |
| Outils | `runtime/tools.py` (la boucle), `runtime/tool_offer.py` (`offer`, `judge`, `deferred`) |
| Décisions | 0022, 0041, 0054, 0122, 0123, 0128, 0151, 0154, 0198, 0239, 0263, 0336, 0346, 0418 |

## Les règles à ne pas casser

- **Une section a sa place dans `READING`** (ADR 0151) : le registre refuse une section absente de cet ordre.
- **Ce qui vient d'ailleurs est cité** (ADR 0022, 0154) : une section qui en est faite (`untrusted`) l'est en entier
  et se coupe en premier ; une section à elle ne cite que le texte rendu par un service, une app ou un signal.
- **La neutralisation ne s'écrit qu'ici** (`neutral`, `cited`, `visible`, ADR 0198) : les ports (`inert`, `cite`)
  et `vocab` (`neutralize`) l'appellent.
- **Le cache tient au prompt** : l'historique se coupe avec hystérésis, et la coupe se mémorise par fil.
- **Une seule porte offre les outils** (`offer`) : un réglage restreint, jamais il n'offre ce que le code n'offre pas.

## Le composeur

- Trois zones (stable, historique, volatile), un rang de coupe et un plancher par section, filtrées par la
  divulgation. L'ordre : persona, zone stable, historique, son état, le moment, la personne, sa parole en dernier.
- Le fil porte des repères de temps perçus et, en salon, « Nom : » ; son résumé est épinglé (ADR 0041).
- Ce que le fil montre déjà ne se redit pas (`Fragment.covered_by`, ADR 0263).
- En initiative privée, l'essai lié au souvenir peut revenir juste avant le choix de parler (`own_choice`,
  ADR 0414). Ce fragment indivisible tombe avant les souvenirs si la place manque.
- Lors d'une conversation libre avec sa propriétaire authentifiée, `motivations` peut présenter les
  raisons encore pertinentes avec leur ancienneté dans un seul fragment. Les références retenues permettent de revérifier
  chaque motivation pendant la rédaction et jusqu'à l'envoi (ADR 0416). Cela vaut aussi pour les reprises
  de contact libres et les découvertes. Seules les références conservées voyagent avec la réaction (ADR 0418).
- En conversation sans sujet imposé, `aspirations` peut offrir un fragment distinct, choisi par Mika pour cette
  conversation. La garde vérifie sa version et ses droits jusqu’à l’envoi. Seule une parole visible qui
  a gardé ce fragment épuise cette occasion de partager (ADR 0417).
- Sur une réponse ou une initiative, la provenance des fragments conservés protège le tour pendant
  la rédaction et à la publication. Le retrait d'un retour montré ou d'une preuve de l'essai
  supplante le message en préparation (ADR 0415).
- Les outils connaissent les sources déjà présentées. Après la boucle d’outils, le moteur vérifie aussi
  les nouvelles sources déclarées avant de publier. Une recherche de souvenirs peut ainsi retrouver une
  impression ancienne sans doubler une lecture déjà présente (ADR 0444).
- `ChatPrompt.bodies` garde le texte de chaque section : la seconde passe y lit qui est l'autre.
- Cinq textes du composeur restent en dur, exprès : `docs/moteur/voix.md`.

## Les outils

- Les lots hors du socle d'un épisode sont **à la demande** : le modèle les cherche dans un catalogue d'une ligne
  par lot, sans que leur déclaration pèse (ADR 0239). Un fournisseur qui ne sait pas différer (`defers_tools=False`)
  reçoit tout.
- Un outil peut clore la boucle (`ToolSpec.ends_loop`, ADR 0054) ; le tour de clôture part `tool_choice="none"`.
- **Ceux qui ne font que lire partent ensemble** (ADR 0346) : dans un même message du modèle, une suite d'appels
  qui n'agissent pas, ne concluent pas et ne se déclarent pas seuls (`ToolSpec.alone`) s'exécute en même temps ; les
  autres passent seuls, à leur rang. Résultats et trace dans l'ordre du modèle ; ce qu'un appel du lot écrit dans
  sa vie attend ceux d'avant lui (`ToolContext.in_turn`) : le journal garde l'ordre du modèle.
- Un outil peut dire **où il a prise** (`ToolSpec.here`, `@f.tool(here=…)`, ADR 0336) : une condition sur
  (audience, sorte d'épisode, cadre) qui s'ajoute aux droits sans les remplacer. Hors de là, il ne sert pas à ce
  moment, comme hors de ses sortes d'épisode : l'atelier d'un projet n'a prise qu'en exécution ou dans un fil pro.
  L'offre se fixe au départ de l'épisode : un outil qui doit servir après un geste fait en route (entrer dans un
  projet) est offert dès le départ et résout sa cible à l'appel.
- Ce qu'un outil venu d'ailleurs rend (`ToolSpec.outside`, `@f.tool(outside=True)`) entre dans le fil cité, borné
  par la politique de l'épisode. Ce qu'il vaut (`ToolResult.floor`, `unkept`, ADR 0128), l'énoncé le garde.
- Des outils dynamiques : `Faculty.tool_source`, `Registry.set_dynamic`. La place d'un outil (en main ou à la
  demande, `Rights.in_hand`) se règle sur sa fiche. Les droits : `docs/moteur/droits.md`.
- Le runtime nomme `forge_write` et `start_project` (`runtime/tool_offer.py::means`), exception connue aux couches.
