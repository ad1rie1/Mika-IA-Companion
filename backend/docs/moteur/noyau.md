# Le noyau : le journal, les épisodes, l'arbitre

Tout ce qui lui arrive s'ajoute au journal, et l'état de chaque faculté s'en déduit par des réducteurs purs. Le
runtime le fait vivre : il arbitre ce qu'elle entreprend, compose et livre les épisodes, fait partir les effets
après le commit. Le prompt et les outils : `docs/moteur/prompt.md` ; les modèles : `docs/moteur/modeles.md`.

| | |
|---|---|
| Journal | `kernel/events.py`, `kernel/facts.py`, `runtime/mind.py` (`Mind.append`, `Mind.rebuild`) |
| Démarrage | `runtime/bootstrap.py` (`Kernel.boot`, puis `live`) |
| Épisodes | `runtime/pipeline.py`, `runtime/lanes.py`, `runtime/second_pass.py`, `runtime/reply_text.py` |
| Arbitre | `kernel/arbitration.py`, `runtime/arbiter.py` ; seuils, politiques et modes dans `app/composition.py` |
| Temps et effets | `runtime/scheduler.py`, `runtime/effects.py`, `runtime/decisions.py` |
| Réglages et gestes | `runtime/params.py`, `runtime/operations.py` |
| Décisions | 0009, 0014, 0015, 0017, 0021, 0024, 0040, 0054, 0112, 0114, 0116, 0124, 0140, 0149, 0203, 0223, 0234, 0276, 0306, 0321, 0336, 0369 |

## Les règles à ne pas casser

- **`Mind.append` est le seul point d'écriture** : dédoublonnage, validation, garde, estampille, réducteurs, une
  transaction qui va au bout (ADR 0021), publication.
- **Une charge utile ne porte jamais un état recalculé** : des observations, des intentions, des deltas, des tirages
  enregistrés. Rejouer le journal redonne l'état vivant.
- **Un réducteur est pur et total** (s'il lève, sa tranche est `tainted`). Il lit les faits des autres *d'avant*
  l'événement, les paramètres de cet instant, un hasard dérivé de l'événement.
- **Les facultés ne se lisent que par des faits déclarés** : une lecture non déclarée lève `UndeclaredRead`.
- **Tout texte libre est un `Content`** effaçable, qui déclare qui il concerne (`subjects=`, ADR 0024).
- **Rien ne sort avant le commit**, et un épisode supplanté ne livre rien. Un épisode se règle une seule fois
  (`episode.ended`).

## Le journal

- Un type d'événement est à un propriétaire, qui seul l'émet ; les autres ne le réduisent que s'il est `public`. Il
  a une version, que `kernel/events.py` sait monter (*upcasters*).
- Une tranche immuable par faculté ; une tranche dont la version change se reconstruit depuis la genèse, par
  clôture de lecture.
- Un épisode écrit **sous garde** (faits lus inchangés, prédicat, baux) ou il est `Superseded`. Une réponse
  préempte l'initiative ou le pas qui n'écrit pas encore : il se règle `preempted`, sans commit.
- Le reste de ce qu'une faculté apporte (évaluations, préludes, interprètes, projections, vues) :
  `docs/moteur/ecrire-une-faculte.md`.

## L'arbitre (ADR 0015, 0149, 0306)

- Des preuves en log-odds par (type d'épisode, cible), des modulations ou des vetos, un déclenchement de Poisson
  indépendant de la cadence. « Prendre la parole » et « Se mettre au travail » (`RuntimeParams`) y modulent ses
  initiatives et son travail seule, jamais un réveil par API.
- Un épisode porte sur un seul **sujet**. La politique `focus` compare les sujets du premier rang avec leurs
  soutiens et leurs préférences. Seule la ligne retenue fournit ses gardes, ses vetos et son taux au tirage (ADR 0419).
  Pour les autres types, seuls les arguments du sujet le plus fort
  passent. Ce candidat peut apporter ce que sa parole emportera (`attach` : des
  références opaques, comme `ToolResult.attach`) — une carte du coffre qu'elle fait passer (ADR 0329) — si elle parle.
- `Candidate.includes_any` précise les soutiens déjà comptés dans la preuve. L'arbitre partage entre les cibles
  la seule hausse d'intensité apportée par les soutiens effectivement ajoutés à chacune.
- Après ajout des soutiens, la politique `carriers` écarte les lignes qui ne portent que des gardes ou des
  ressources. Une présence seule ne donne aucune probabilité de prise de parole (ADR 0412).
- `Candidate.accompanies` relie explicitement un sujet à un motif sans sujet. Une réflexion sur une confidence
  peut ainsi accompagner la prise de nouvelles correspondante. Une seule réflexion est retenue.
- Une ligne **attendue** (`Candidate.awaited` : quelqu'un a demandé ce travail) part au premier plan, même endormie,
  et supplante ce qu'elle fait d'elle-même sur la même ressource (`gave_way`) ; sinon elle attend sous le veto `busy`.
- Une incarnation peut demander un avis binaire à `runtime.quick.consult` après classement de deux gestes libres
  du même type. Elle prépare elle-même les seuls faits à partager et conserve la décision dans son journal.
  Un veto, une tâche attendue ou une ressource réservée exclut la consultation. Une réponse incertaine, absente
  ou tardive laisse le choix initial intact. L’adaptateur facultatif `adapters.jev` interroge la boucle locale.
  La conversation personnelle n’active pas cet adaptateur.

## Les épisodes (ADR 0009)

- Admission, baux, enrichissements, composition, appel (une seule boucle d'outils), analyse, seconde passe,
  relecture facultative (`EpisodePolicy.review`), prélude, commit gardé et règlement.
  Les politiques sont dans `app/composition.py::policies()`, les types dans `vocab/episodes.py`.
- Jamais un silence déguisé ni la redite de son dernier message, sauf avec un fichier (`runtime/reply_text.py`).
- Lors d'une abstention, la réponse exacte `[SILENCE] [WAIT]` signale un choix d'attendre du nouveau.
  La faculté qui suit le sujet décide de la portée de cette indication (ADR 0413).
- **Une réponse à un geste** (`Kernel.gesture`, ADR 0369) : une caresse ouvre une réponse sans message, au premier
  plan, où elle peut se taire. Endormie, elle ne la sent pas : rien au journal (`feels_gesture`). Pas deux fois de suite
  (`gesture_quiet_s`), ni quand la personne écrit (`answers_gesture`). Elle prend le tour de la personne dans les voies :
  une réponse qui attend son tour l'absorbe (elle lira le geste), une réponse en cours la fait attendre, un message la
  remplace tant qu'elle attend, puis la supplante (sa garde : le tour vide), jamais depuis une autre voie (le mode pro).
- **Une réponse par tour** (`runtime/lanes.py`) : une rafale de messages au même endroit n'a qu'une réponse, au
  dernier. Jamais deux réponses à la même personne à la fois, ni deux initiatives. Un fil de travail du mode pro est
  un tour à lui, avec sa parole (`floor(personne, fil)`) : sa longue réponse ne retient ni la conversation ni les
  autres fils.
- **Sa portée** (`KernelDeps.scope`, `EpisodeScope`) : ce qu'un épisode tient en plus de sa politique, lu par la
  composition au départ — des lots en main. Un bail qu'il ne connaît qu'en route, un outil le prend
  (`ToolContext.hold`) et l'épisode le garde jusqu'à son règlement : jamais sur un épisode en train d'écrire
  (`committing`). Le fil pro dans un projet tient ainsi l'atelier (ADR 0336).
- Un épisode en cours tient où il en est (`EpisodeRunner.step_of`) : `/api/moi` le rend à qui attend.

## La seconde passe et les autrices (ADR 0112, 0114, 0124, 0140)

- Ses réponses et ses initiatives sont récrites par l'autrice de leur flux (rôle `polish`), qui écrit la suite du
  fil depuis le premier jet. Sans modèle pour `polish` (pas de repli) ou sans autrice, pas de seconde passe.
- Une récriture qui perd un nombre ou un lien du premier jet est écartée (`runtime/kept_facts.py`).
- **La forme n'a qu'une maison, les codes de l'autrice** : quand une seconde passe suit, le premier jet n'en reçoit
  rien. Le détail : `docs/moteur/facultes/expression.md`.

## Les modes (ADR 0116, 0276, 0336)

- Un mode (`EpisodeMode`, `app/composition.py::modes()`) plie la politique d'un type. Le mode pro : un travail
  demandé dans le chat par une opératrice, sans portrait, tempérament ni seconde passe, sa boucle montrée en direct.
- Un mode peut être **sans limite** (`unbounded`, ADR 0336) : ni plafond de tours ni plafond d'appels par outil
  (sauf un outil qui conclut). La boucle conclut alors avec ce qu'elle a (`runtime/tools.py`) : avant que ce qu'elle
  ajoute et qui ne s'abrège pas remplisse la place que son prompt de départ laissait dans la fenêtre (`CONTEXT_FULL`,
  mesurée comme la passerelle, entière quand le fournisseur tient le fil : `carries`), avant l'échéance de l'épisode
  (`DEADLINE_NEAR`), et après des tours d'affilée sans un appel réussi (`FUTILE`). Un mode peut avoir sa voie
  (`lane`) et admettre des lots (`bundles`).
- Un mode se demande par le candidat choisi, jamais par l'arbitre : la relecture d'un travail de projet (`review`).

## Le temps (ADR 0223, 0234)

- Chaque processus déclare sa prochaine échéance, et le temps seul le réévalue à son rythme : aucun ne compte sur la
  cadence d'un autre. Un retard donne une exécution avec `missed`.
- Un échec, ou un passage sans progrès, recule le processus ; une rafale le retient. La console devance la fin d'un
  recul (`Scheduler.retry_now`), jamais celle d'une rafale.
- Un processus déclare la voie vide ou `night` (exclusive) ; toute autre est refusée au démarrage. Ses appels de
  modèle prennent la voie `model` (bornée).

## Les effets (ADR 0040, 0054)

- La file de sortie a deux voies, `delivery` (la parole) et `capability` (un effet lent : la parole n'attend pas
  derrière un `git push`, ni derrière le dossier d'un projet qui s'efface). Une parole trop vieille ne part plus
  (`stale`) ; une ligne abandonnée ne retient pas les suivantes. Les livraisons d'une personne partent dans l'ordre,
  sans attendre celles d'une autre.
- **Ce qui peut durer des minutes déclare ses places** (`slots=`, à la capacité ou à l'effet) : `WORKS` pour un long
  travail d'ici (une commande en cage, un `git push`, un ménage), `REMOTE` pour ce qui attend une autre machine (SSH, un
  scan, un service extérieur). Sans rien dire, il prend celles des envois courts, et un mail attendrait derrière lui.
- Une capacité (`@f.capability(preview=…)`) part tout de suite ou après accord ; l'accord porte sur l'aperçu lu, et
  un aperçu changé le fait refuser (`runtime/decisions.py`).

## Paramètres et gestes (ADR 0203)

- Un paramètre vient de défaut ← tempérament ← réglage ← surcharge, avec un `Knob` borné. Un paramètre retiré
  (`Faculty.retired_params`) se lit sans effet.
- **Un seul chemin pour les gestes** (`runtime/operations.py`) : console, espace d'une personne, ligne de commande.
  Le début de la clé d'audit dit d'où il vient (`origin` : nue, `moi.…`, `cli.…`).
- Une proposition déjà décidée ailleurs refuse le geste, sauf un refus qui ne valait que tant qu'elle attendait
  (`Decision.if_pending`).
- **Une action qui écrit hors de la machine avant de rendre donne de quoi le défaire** (`Done.undo`, ADR 0321) : le
  runtime le défait s'il refuse le geste avant que rien ne s'écrive.
- **Une action qui efface le dit, et le noyau efface** (`Done.erase`, ADR 0341) : les contenus d'événements du
  journal, dans la transaction même de l'ajout (`Mind.append(erase=…)` : tout ou rien, rien si la garde refuse), puis
  les traces d'épisodes. Aucune faculté n'écrit dans le magasin elle-même.
