"""La faculté ``others`` : ce qu'elle devine des autres.

- **Le ton habituel** d'une personne se construit message après message (une
  moyenne lente, qui part d'une neutralité supposée : trois premiers messages
  ne font pas un caractère) ; **l'état du moment** suit ses derniers messages
  et s'efface vers l'habituel quand elle se tait (demi-vie).
- **La surprise** est l'écart entre le ton attendu (l'état du moment juste
  avant le message) et le ton lu, pondéré par ce qu'elle la connaît : on ne
  s'étonne pas d'une inconnue — la connaître demande des messages *et* un
  lien (une connaissance au moins : dix minutes d'insultes n'en font pas une). Nettement plus sombre que d'habitude, chez une
  amie ou une proche : elle s'inquiète (et l'attention en garde une pensée).
- **Ses délais de réponse** partent du reçu de l’initiative. Pour une question, Mika
  doit avoir reconnu une réponse dans le message. Une ouverture sans question
  mesure seulement le retour dans le fil privé.
- **Les heures où elle revient** : les attentes de contact comblées ou déçues, rangées
  par moment de la journée, font une probabilité (bêta, avec un a priori) ;
  l'écart à l'a priori, en log-odds borné, module ses initiatives vers elle à
  cette heure-là. Elle apprend quand écrire à Alice.
- **Prendre de ses nouvelles** : une amie ou une proche dont le dernier
  message l'a inquiétée, et qui n'a rien écrit de plus léger depuis — passé
  quelques heures (et pas trop), en journée, elle lui écrit. Une fois : lui
  écrire (cette prise de nouvelles, ou la pensée inquiète qui l'a poussée à
  lui écrire avant), ou un vrai message d'elle qui va mieux, éteint l'inquiétude.
- **Ce qu'une amie avait de prévu** : la veille au soir (ou le matin même,
  pour un moment l'après-midi), un mot pour l'encourager, si elle ne lui a pas
  déjà parlé ce soir-là. Quelques heures après, si elles n'ont pas reparlé
  de ce qui comptait pour elle (ADR 0404), « alors, ça s'est
  passé comment ? ». Une fois chacun (l'initiative qui le dit porte le moment
  pour sujet). Jamais ce qu'un tiers a raconté d'elle — sauf, sans rien en
  dire, une envie de prendre de ses nouvelles le lendemain de ce qu'un tiers
  lui a appris de dur (``memory.HEARD_OF``, ADR 0362). Avec insistance pour ce
  qui compte, si elle y pense pour l'ordinaire ; quand quelque chose de grave
  la touche ces jours-ci (``memory.hard_times`` : un deuil, une rupture),
  l'ordinaire se tait et ce qui compte passe après des nouvelles d'elle.
- **Ce qui se fête** (un anniversaire, un mariage) : ni « bonne chance » la
  veille, ses vœux le jour même, d'elle-même, une fois ; « comment ça s'est
  passé » le lendemain seulement si elle ne l'a pas souhaité (ADR 0052).
- **Les heures où elle écrit** : chaque message lu, rangé à son heure ; une
  fois assez de jours vus, on sait quand elle dort et quand elle passe.
- **« Bonne nuit »** : un message qui clôt la conversation se lit comme tel.

Tout se déduit du journal : les lectures de ton sont des jugements
enregistrés (``others.read``), le reste des événements publics des autres.

Ce module tient ce qu'elle apprend (son état, ses réducteurs, ses faits, ses
lectures). Ce qu'elle en fait d'elle-même — prendre des nouvelles, encourager,
demander comment ça s'est passé, souhaiter, penser à une date lourde, à l'heure
où l'on répond — est dans ``initiative.py`` ; ce qu'elle en met dans le prompt
(la section ``their_state``, les réponses de quelques mots), dans ``prompt.py``.
"""

from __future__ import annotations

import functools
import math
import re
import statistics
from dataclasses import dataclass, field, replace
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from mika.contracts import agency as agency_c
from mika.contracts import attention as attention_c
from mika.contracts import expression as expression_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import others as c
from mika.contracts import runtime as rt
from mika.contracts import social as social_c
from mika.contracts import transcript as transcript_c
from mika.faculties.others.farewell import closing
from mika.kernel.builtin import SUBJECT_FORGOTTEN
from mika.kernel.clock import DAY, HOUR, MINUTE, within_daily_window
from mika.kernel.events import Draft
from mika.kernel.faculty import Faculty
from mika.kernel.forms import Knob
from mika.kernel.frame import Frame
from mika.kernel.state import FrozenDict
from mika.vocab import causes, privacy
from mika.vocab.affect import Appraisal, Declared, Emotion, emotion_of, felt_pad
from mika.vocab.episodes import Kind
from mika.vocab.people import is_identifiable, key_concerns
from mika.vocab.reading import OTHER, Reading
from mika.vocab.temperament import Temperament, around, lerp, shift
from mika.vocab.words import SALUTATIONS, fold

#: Combien d'initiatives en cours on retient (des épisodes qui n'ont jamais parlé s'y oublient).
OPENINGS_KEPT = 16
#: Combien de réponses tardives on sait reconnaître.
MISSED_KEPT = 64
#: Les (jour, heure) où chacun a écrit, retenus au plus (distincts) : de quoi apprendre ses heures.
HOURS_KEPT = 96
#: Les moments dont elle a parlé d'elle-même (encourager, demander comment ça s'est passé), retenus au plus.
SPOKE_KEPT = 128


class OthersParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # son ton habituel, son état du moment
    usual_weight: Annotated[float, Knob(
        label="Poids d'un message dans le ton habituel", group="Ce qu'elle devine de son ton", lo=0.01, hi=0.5,
        step=0.01, help="Le ton habituel d'une personne bouge d'autant à chaque message. Plus haut : un mauvais "
                        "jour change vite ce qu'elle attend d'elle ; plus bas : il faut des semaines.")] = 0.08
    usual_prior: Annotated[int, Knob(
        label="Messages neutres supposés au départ", group="Ce qu'elle devine de son ton", lo=0, hi=20,
        help="Avant de la connaître, elle lui prête autant de messages neutres : trois premiers messages "
             "tristes ne font pas une personne triste.")] = 2
    recent_weight: Annotated[float, Knob(
        label="Poids d'un message dans l'état du moment", group="Ce qu'elle devine de son ton", lo=0.05, hi=1.0,
        step=0.05, help="L'état du moment qu'elle lui prête suit chaque message d'autant (1 : le dernier message "
                        "seul).")] = 0.5
    recent_half_life_us: Annotated[int, Knob(
        label="L'état du moment s'efface en", group="Ce qu'elle devine de son ton", lo=10 * MINUTE, hi=3 * DAY,
        help="Sans nouveau message, ce qu'elle lui prête revient vers son ton habituel avec cette demi-vie.")] = \
        3 * HOUR
    confident_after: Annotated[int, Knob(
        label="La connaître après (messages)", group="Ce qu'elle devine de son ton", lo=1, hi=100,
        help="Après tant de messages lus, elle sait assez de son ton pour s'étonner d'un écart et le dire.")] = 8
    notable_deviation: Annotated[float, Knob(
        label="Écart qui se remarque", group="Ce qu'elle devine de son ton", lo=0.05, hi=1.0, step=0.05,
        help="Un écart au ton habituel au moins aussi grand se dit dans le prompt (« ça ne lui ressemble pas »), "
             "seulement en privé.")] = 0.25
    # la surprise
    surprise_from: Annotated[float, Knob(
        label="Surprise à partir de", group="Surprise et inquiétude", lo=0.05, hi=2.0, step=0.05,
        help="Un écart entre le ton attendu et le ton lu (pondéré par ce qu'elle la connaît) au moins aussi grand "
             "la surprend.")] = 0.45
    surprise_gain: Annotated[float, Knob(
        label="Force de la surprise", group="Surprise et inquiétude", lo=0.0, hi=1.0, step=0.05,
        help="La surprise ressentie vaut l'écart multiplié par ce facteur (dérivé de la réactivité).")] = 0.5
    surprise_max: Annotated[float, Knob(
        label="Surprise au plus", group="Surprise et inquiétude", lo=0.0, hi=1.0, step=0.05,
        help="Une surprise ne dépasse jamais cette intensité : un étonnement, pas un choc.")] = 0.4
    concern_below: Annotated[float, Knob(
        label="Inquiétude : ton au plus", group="Surprise et inquiétude", lo=-1.0, hi=0.0, step=0.05,
        help="Elle s'inquiète pour une amie ou une proche dont le message est au moins aussi lourd…")] = -0.3
    concern_drop: Annotated[float, Knob(
        label="Inquiétude : plus sombre que d'habitude de", group="Surprise et inquiétude", lo=0.05, hi=2.0,
        step=0.05, help="… et plus sombre que ce qu'elle attendait d'elle d'au moins autant : un message lourd de "
                        "quelqu'un qui râle toujours ne l'inquiète pas.")] = 0.45
    concern_confidence: Annotated[float, Knob(
        label="Inquiétude : la connaître au moins", group="Surprise et inquiétude", lo=0.0, hi=1.0, step=0.05,
        help="La part de « la connaître » qu'il faut pour s'inquiéter d'un écart (1 : tous les messages "
             "ci-dessus).")] = 0.5
    worry_intensity: Annotated[float, Knob(
        label="Inquiétude ressentie", group="Surprise et inquiétude", lo=0.0, hi=1.0, step=0.05,
        help="L'intensité de l'inquiétude qu'elle ressent sur le moment (suit la contagion du tempérament).")] = 0.2
    # ses délais de réponse
    delay_samples: Annotated[int, Knob(
        label="Délais retenus", group="Ses délais de réponse", lo=3, hi=50,
        help="Les derniers délais de réponse retenus par personne et par canal ; le délai habituel est leur "
             "médiane.")] = 9
    delay_max_us: Annotated[int, Knob(
        label="Délai au-delà duquel ce n'est plus une réponse", group="Ses délais de réponse", lo=HOUR,
        hi=14 * DAY, help="Un message qui arrive plus tard n'est pas compté comme une réponse à son initiative.")] = \
        2 * DAY
    # les heures où elle revient
    receptivity_prior_answered: Annotated[float, Knob(
        label="Estimation initiale des initiatives suivies d’un retour", group="Les heures où elle revient", lo=0.1, hi=20, step=0.1,
        help="Nombre de retours supposés à cette heure avant les premières observations.")] = 2.0
    receptivity_prior_missed: Annotated[float, Knob(
        label="Estimation initiale des initiatives sans retour", group="Les heures où elle revient", lo=0.1, hi=20, step=0.1,
        help="Nombre de silences supposés. Une estimation élevée donne plus de poids à cette hypothèse.")] = 1.0
    receptivity_min_observations: Annotated[int, Knob(
        label="Observations avant d'en tenir compte", group="Les heures où elle revient", lo=1, hi=20,
        help="En deçà de tant d'initiatives à cette heure-là, rien ne change.")] = 2
    receptivity_max_shift: Annotated[float, Knob(
        label="Poids au plus", group="Les heures où elle revient", lo=0.0, hi=4.0, step=0.1,
        help="L'expérience rend une initiative à cette heure plus ou moins probable d'au plus tant (log-odds ; "
             "le seuil d'initiative est à 9).")] = 1.5
    # prendre de ses nouvelles
    checkin_after_us: Annotated[int, Knob(
        label="Prendre de ses nouvelles après", group="Prendre de ses nouvelles", lo=30 * MINUTE, hi=2 * DAY,
        help="Une amie dont le dernier message l'a inquiétée et qui n'a rien écrit depuis : passé ce délai, elle "
             "a envie de prendre de ses nouvelles.")] = 3 * HOUR
    checkin_jitter: Annotated[float, Knob(
        label="Variation de ce délai", group="Prendre de ses nouvelles", lo=0.0, hi=3.0, step=0.1,
        help="Le délai est allongé d'une part tirée au hasard, jusqu'à cette fraction (1 : de trois à six "
             "heures) : on n'écrit pas à heure fixe. Le tirage est enregistré avec l'inquiétude.")] = 1.0
    checkin_until_us: Annotated[int, Knob(
        label="… et jusqu'à", group="Prendre de ses nouvelles", lo=HOUR, hi=7 * DAY,
        help="Au-delà, l'inquiétude est passée (c'est le manque qui prendra le relais, à son rythme).")] = 30 * HOUR
    checkin_evidence_start: Annotated[float, Knob(
        label="Envie de prendre des nouvelles, au début", group="Prendre de ses nouvelles", lo=0.0, hi=12.0,
        step=0.5, help="Preuve d'initiative (log-odds) quand le délai ci-dessus vient de passer : elle y pense, "
                       "sans urgence. Elle monte ensuite jusqu'à la preuve pleine.")] = 2.0
    checkin_evidence: Annotated[float, Knob(
        label="Preuve d'une prise de nouvelles", group="Prendre de ses nouvelles", lo=0.0, hi=12.0, step=0.5,
        help="La preuve pleine (log-odds). Au-dessus du seuil d'initiative (9), elle écrit seule ; la retenue "
             "(rancune, pas deux messages de suite sans réponse) s'applique.")] = 9.5
    checkin_ramp_us: Annotated[int, Knob(
        label="L'envie monte en", group="Prendre de ses nouvelles", lo=MINUTE, hi=DAY,
        help="Le temps pour passer de l'envie du début à la preuve pleine : l'heure où elle écrit varie, comme "
             "chez quelqu'un qui y repense de plus en plus.")] = 3 * HOUR
    checkin_day_start_min: Annotated[int, Knob(
        label="Prendre des nouvelles : à partir de", group="Prendre de ses nouvelles", lo=0, hi=24 * 60,
        help="Heure locale (minutes depuis minuit) à partir de laquelle elle écrit pour prendre des nouvelles.")] = \
        9 * 60
    checkin_day_end_min: Annotated[int, Knob(
        label="Prendre des nouvelles : jusqu'à", group="Prendre de ses nouvelles", lo=0, hi=24 * 60,
        help="Heure locale après laquelle elle ne le fait plus (avant le début : la plage passe minuit).")] = 22 * 60
    # demander comment ça s'est passé
    followup_after_us: Annotated[int, Knob(
        label="Demander comment ça s'est passé après", group="Demander comment ça s'est passé", lo=0, hi=2 * DAY,
        help="Ce qu'une amie lui avait dit de prévu (un entretien, un examen) : passé l'heure dite (18 h pour un "
             "jour sans heure) et ce délai, elle a envie de savoir comment ça s'est passé — sauf si elles en ont "
             "déjà reparlé.")] = 2 * HOUR
    followup_until_us: Annotated[int, Knob(
        label="… et jusqu'à", group="Demander comment ça s'est passé", lo=HOUR, hi=7 * DAY,
        help="Au-delà, ce n'est plus d'actualité : elle n'y revient pas d'elle-même.")] = 36 * HOUR
    followup_evidence: Annotated[float, Knob(
        label="Preuve d'une telle question", group="Demander comment ça s'est passé", lo=0.0, hi=12.0, step=0.5,
        help="La preuve pleine (log-odds) pour un moment qui compte (un entretien, un examen) ; elle monte comme "
             "pour une prise de nouvelles. La retenue (pas deux messages de suite sans réponse) s'applique.")] = 9.5
    followup_minor_evidence: Annotated[float, Knob(
        label="… pour un moment ordinaire", group="Demander comment ça s'est passé", lo=0.0, hi=12.0, step=0.5,
        help="Pour un moment ordinaire (un rendez-vous de routine, une sortie) — ou pour ce qui compte quand "
             "quelque chose de grave la touche ces jours-ci, après des nouvelles d'elle —, elle le demande si elle "
             "y pense : sous le seuil d'initiative (9). Un moment ordinaire, ces jours-là, ne se demande pas du "
             "tout.")] = 6.0
    celebrate_evidence: Annotated[float, Knob(
        label="Souhaiter ce qui se fête : preuve", group="Demander comment ça s'est passé", lo=0.0, hi=12.0,
        step=0.5, help="Le jour d'un anniversaire, d'un mariage (ce que la personne lui avait annoncé), l'envie de "
                       "le lui souhaiter, une fois, dans ses heures pour prendre des nouvelles : plus forte qu'une "
                       "question (au-dessus du seuil d'initiative, 9, elle écrit seule). Chaque année quand la date "
                       "revient.")] = 10.0
    remembrance_evidence: Annotated[float, Knob(
        label="Un jour difficile : preuve", group="Demander comment ça s'est passé", lo=0.0, hi=12.0, step=0.5,
        help="Le jour où revient une date lourde qu'une proche lui a confiée (la date d'un deuil), l'envie de lui "
             "écrire un mot doux, une fois, dans ses heures pour prendre des nouvelles — si elles ne se sont pas "
             "déjà parlé ce jour-là. Selon la proximité (ci-dessous : une proche seulement, d'abord) ; au-dessus du "
             "seuil d'initiative (9), elle écrit seule.")] = 10.0
    cheer_evidence: Annotated[float, Knob(
        label="Encourager la veille : preuve", group="Demander comment ça s'est passé", lo=0.0, hi=12.0, step=0.5,
        help="La veille au soir (ou le matin même, pour un moment l'après-midi), l'envie de lui souhaiter bonne "
             "chance : plus faible que demander comment ça s'est passé — elle le fait si elle y pense. Monte depuis "
             "l'envie du début, comme une prise de nouvelles.")] = 6.0
    cheer_eve_start_min: Annotated[int, Knob(
        label="Encourager la veille : à partir de", group="Demander comment ça s'est passé", lo=0, hi=24 * 60,
        help="Heure locale (minutes depuis minuit) à partir de laquelle, la veille, elle peut lui souhaiter bonne "
             "chance (jusqu'à la fin de ses heures pour prendre des nouvelles). Si elles se sont parlé depuis, la "
             "conversation en était l'occasion.")] = 18 * 60
    care_by_closeness: Annotated[social_c.ByCloseness, Knob(
        label="Ses attentions, selon la proximité", group="Demander comment ça s'est passé",
        keys=social_c.KNOWN_NAMES,
        help="La force de ses attentions envers quelqu'un qu'elle connaît — l'encourager la veille, demander comment "
             "ça s'est passé, souhaiter ce qui se fête — à chaque cran de leur lien : la preuve de chaque envie en "
             "est multipliée, de 0 (jamais) à 1 (entière). Une connaissance à 0,5 : rarement.")] = {
        social_c.ACQUAINTANCE: 0.5, social_c.FRIEND: 1.0, social_c.CLOSE: 1.0}
    remembrance_by_closeness: Annotated[social_c.ByCloseness, Knob(
        label="Un jour difficile, selon la proximité", group="Demander comment ça s'est passé",
        keys=social_c.KNOWN_NAMES,
        help="Le mot doux le jour où revient une date lourde, à chaque cran de leur lien : sa preuve en est "
             "multipliée, de 0 (jamais) à 1 (entière). D'abord une proche seulement : une amie, ce jour-là, n'en "
             "reçoit rien d'elle-même (si elles se parlent, la conversation le lui dit).")] = {
        social_c.ACQUAINTANCE: 0.0, social_c.FRIEND: 0.0, social_c.CLOSE: 1.0}
    # les heures où elle écrit
    hours_min_days: Annotated[int, Knob(
        label="Ses heures : jours vus avant d'en tenir compte", group="Les heures où elle écrit", lo=2, hi=30,
        help="Après tant de jours où la personne a écrit, elle sait à quelles heures elle écrit (et quand elle "
             "dort) ; avant, elle lui prête une nuit ordinaire (ci-dessous).")] = 4
    assumed_night_start_min: Annotated[int, Knob(
        label="Nuit supposée : à partir de", group="Les heures où elle écrit", lo=0, hi=24 * 60,
        help="Avant de connaître ses heures, elle suppose que la personne dort à partir de cette heure locale…")] = \
        23 * 60
    assumed_night_end_min: Annotated[int, Knob(
        label="Nuit supposée : jusqu'à", group="Les heures où elle écrit", lo=0, hi=24 * 60,
        help="… et jusqu'à celle-ci : sa nuit n'est pas un silence.")] = 8 * 60
    receptivity_late_weight: Annotated[float, Knob(
        label="Un retour tardif compte pour", group="Les heures où elle revient", lo=0.0, hi=1.0, step=0.05,
        help="Une réponse arrivée après le délai attendu rattrape d'autant l'initiative restée sans réponse.")] = 0.5
    # ce qui la rassure, ce qui l'inquiète aussi
    relief_min_words: Annotated[int, Knob(
        label="Rassurée : un message d'au moins (mots)", group="Surprise et inquiétude", lo=1, hi=20,
        help="Un « ok » ne la rassure pas : un message plus léger d'au moins tant de mots, revenu à peu près à son "
             "ton habituel, éteint l'inquiétude (un message franchement joyeux aussi, quelle que soit sa "
             "longueur).")] = 3
    relief_margin: Annotated[float, Knob(
        label="Rassurée : ton habituel, à tant près", group="Surprise et inquiétude", lo=0.0, hi=1.0, step=0.05,
        help="Le message qui rassure est au plus aussi en dessous de son ton habituel.")] = 0.3
    relief_valence: Annotated[float, Knob(
        label="Rassurée : un message franchement léger dès", group="Surprise et inquiétude", lo=0.0, hi=1.0,
        step=0.05, help="Un message au moins aussi léger rassure, même court.")] = 0.3
    declared_concern_from: Annotated[float, Knob(
        label="S'inquiéter de sa propre réponse dès", group="Surprise et inquiétude", lo=0.1, hi=1.0, step=0.05,
        help="Quand elle répond à une amie triste, anxieuse ou effrayée au moins à ce point (sa balise d'émotion), "
             "c'est que le message l'a inquiétée — même si les mots ne le disaient pas : elle prendra de ses "
             "nouvelles. Pas chez quelqu'un dont c'est le ton habituel.")] = 0.6
    concern_by_closeness: Annotated[social_c.ByCloseness, Knob(
        label="S'inquiéter, selon la proximité", group="Surprise et inquiétude", keys=social_c.CLOSENESS_NAMES,
        help="Ce que garde son inquiétude pour quelqu'un à chaque cran de leur lien — ce qu'elle en ressent, et la "
             "preuve de l'envie de prendre de ses nouvelles : de 0 (jamais) à 1 (entière). Une connaissance à 0,5 "
             "l'inquiète un peu, et elle en prend rarement des nouvelles.")] = {
        social_c.STRANGER: 0.0, social_c.ACQUAINTANCE: 0.5, social_c.FRIEND: 1.0, social_c.CLOSE: 1.0}
    # ce qu'un tiers lui a appris de dur (ADR 0362) : une envie de prendre de ses nouvelles
    hearsay_after_us: Annotated[int, Knob(
        label="Appris d'un tiers : prendre de ses nouvelles après", group="Prendre de ses nouvelles", lo=HOUR,
        hi=3 * DAY,
        help="Quand un tiers lui a appris quelque chose de dur sur quelqu'un qui lui parle : passé ce délai (le "
             "lendemain), dans ses heures, elle a envie de prendre de ses nouvelles, sans dire pourquoi. Plus tôt, "
             "le moment même trahirait d'où ça vient.")] = 18 * HOUR
    hearsay_untied_share: Annotated[float, Knob(
        label="Appris d'un tiers : sans amie commune", group="Prendre de ses nouvelles", lo=0.0, hi=1.0, step=0.05,
        help="La part de cette envie quand celle qui le lui a dit n'est pas une amie à elle qui a un lien avec la "
             "personne : elle y pense moins, et écrit plus rarement d'elle-même (si la personne lui écrit, elle "
             "le sait quand même).")] = 0.5
    hearsay_rest_us: Annotated[int, Knob(
        label="Appris d'un tiers : pas deux fois en", group="Prendre de ses nouvelles", lo=HOUR, hi=14 * DAY,
        help="Une fois qu'elle a pris de ses nouvelles (ou qu'elles se sont parlé), ce qu'elle apprend encore "
             "d'un tiers pendant ce temps n'en refait pas une envie : une même confidence fait souvent plusieurs "
             "souvenirs.")] = 3 * DAY
    # la contagion : son ton du moment la colore un peu, selon leur proximité
    contagion_gain: Annotated[float, Knob(
        label="Contagion : force", group="Contagion", lo=0.0, hi=0.5, step=0.01,
        help="Le ton du moment de quelqu'un la colore d'autant (× l'intensité du ton × sa proximité, ci-dessous). "
             "Elle s'allège avec quelqu'un de joyeux, se tend avec quelqu'un de stressé.")] = 0.12
    contagion_from: Annotated[float, Knob(
        label="Contagion : un ton d'au moins", group="Contagion", lo=0.0, hi=1.0, step=0.05,
        help="Un message plus neutre que ça ne la colore pas.")] = 0.25
    contagion_cap: Annotated[float, Knob(
        label="Contagion : au plus, par fenêtre", group="Contagion", lo=0.0, hi=1.0, step=0.05,
        help="L'intensité cumulée qu'une même personne peut lui transmettre dans la fenêtre ci-dessous : une "
             "conversation agitée la colore, elle ne la submerge pas.")] = 0.3
    contagion_window_us: Annotated[int, Knob(
        label="Contagion : fenêtre", group="Contagion", lo=MINUTE, hi=DAY,
        help="La fenêtre du plafond ci-dessus.")] = 10 * MINUTE
    contagion_by_closeness: Annotated[social_c.ByCloseness, Knob(
        label="Contagion, selon la proximité", group="Contagion", keys=social_c.CLOSENESS_NAMES,
        help="La part de la contagion à chaque cran de leur lien (× la force ci-dessus), de 0 à 1 : rien d'une "
             "inconnue, la moitié d'une connaissance, l'essentiel d'une amie, tout d'une proche.")] = {
        social_c.STRANGER: 0.0, social_c.ACQUAINTANCE: 0.5, social_c.FRIEND: 0.8, social_c.CLOSE: 1.0}


def derive(t: Temperament, overrides: Any = None) -> OthersParams:
    """La réactivité règle la force de la surprise (au milieu : 0,5) ; l'empathie, combien elle s'inquiète pour une
    amie et dès quand (ADR 0100 — au milieu, les valeurs d'avant)."""
    values: dict[str, Any] = {"surprise_gain": round(lerp(0.3, 0.7, t.reactivity), 3),
                              "worry_intensity": around(t.empathy, 0.2, 2.0),
                              "concern_drop": around(t.empathy, 0.45, 1 / 1.5),
                              "declared_concern_from": shift(t.empathy, 0.6, -0.2)}
    values.update(dict(overrides or {}))
    return OthersParams(**values)


@dataclass(frozen=True, slots=True)
class Model:
    """Ce qu'elle devine du ton d'une personne."""

    observed: int = 0
    usual_valence: float = 0.0
    usual_arousal: float = 0.3
    recent_valence: float = 0.0  # à ``last_at``
    recent_arousal: float = 0.3
    last_at: int = 0
    last_message: int = 0
    #: ce que le modèle a senti de son dernier message lu, en facettes (ADR 0093)
    last_felt: tuple[tuple[str, float], ...] = ()


@dataclass(frozen=True, slots=True)
class Occasion:
    """La version du moment au départ. Une précision reçue pendant l'appel doit déjà pouvoir la remplacer."""

    person: str
    thread: int
    item: int = 0
    when: int = 0
    guidance: int = 0

    @classmethod
    def follow_up(cls, person: str, ev: memory_c.LifeEvent) -> Occasion:
        return cls(person, ev.key, ev.id, ev.when, ev.guidance_source)


@dataclass(frozen=True, slots=True)
class Invitation:
    """Une invitation transmise et le tour privé qu'elle est en train de lire. Aucun texte."""
    seq: int
    since: int
    channel: str
    asked: bool
    turn: int = 0
    received: int = 0

    @property
    def mark(self) -> str:
        return f"question:{self.seq}:{self.turn}"


@dataclass(frozen=True, slots=True)
class Attempt:
    occasion: Occasion
    at: int


@dataclass(frozen=True, slots=True)
class OthersState:
    people: FrozenDict[str, Model] = field(default_factory=FrozenDict)
    #: L'attention peut déjà être apaisée alors que sa question reste sans réponse.
    awaiting: FrozenDict[str, Invitation] = field(default_factory=FrozenDict)
    #: « personne|classe » → derniers délais de réponse (µs)
    delays: FrozenDict[str, tuple[int, ...]] = field(default_factory=FrozenDict)
    #: « personne|moment » → (comblées, sans réponse)
    answers: FrozenDict[str, tuple[float, float]] = field(default_factory=FrozenDict)
    #: les attentes déçues (« personne:depuis ») : une réponse tardive les rattrape
    missed: tuple[str, ...] = ()
    #: personne → (message qui l'a inquiétée, quand, à partir de quand prendre de ses nouvelles)
    concerns: FrozenDict[str, tuple[int, int, int]] = field(default_factory=FrozenDict)
    #: personne → (début de la fenêtre, contagion déjà reçue dans la fenêtre)
    contagion: FrozenDict[str, tuple[int, float]] = field(default_factory=FrozenDict)
    #: personne → quand son envie d'avoir de ses nouvelles, née de ce qu'un tiers lui a appris, a été comblée
    #: (ADR 0362)
    hearsay_done: FrozenDict[str, int] = field(default_factory=FrozenDict)
    #: personne → les (jour local, heure locale) où elle a écrit, distincts, les plus récents
    hours: FrozenDict[str, tuple[tuple[int, int], ...]] = field(default_factory=FrozenDict)
    #: les initiatives en cours qui portent sur un moment de la vie de quelqu'un (corrélation → moment)
    moments: FrozenDict[str, Occasion] = field(default_factory=FrozenDict)
    waiting: FrozenDict[int, Occasion] = field(default_factory=FrozenDict)
    #: Parole → occasion réservée avant reçu. Fil → initiative transmise, distincte du suivi en mémoire.
    sending: FrozenDict[int, Attempt] = field(default_factory=FrozenDict)
    spoke: FrozenDict[int, Attempt] = field(default_factory=FrozenDict)

    def tried_since(self, thread: int, since: int) -> bool:
        told = self.spoke.get(thread)
        return bool(told and told.at >= since) or any(
            t.occasion.thread == thread and t.at >= since for t in self.sending.values())


#: v2 : ce qui rassure se juge à la lecture ; sa propre réponse peut l'inquiéter ; la contagion.
#: v3 : les heures où chacun écrit ; encourager la veille, demander après — une fois chacun.
#: v4 : ce qu'elle a dit d'un moment se range sous son fil (reporté, redit, revenu : le même, ADR 0079).
#: v5 : ce qu'elle a senti du dernier message (``last_felt``, ADR 0093) ; les heures apprises sur le message reçu.
#: v6 : sa peine en répondant au premier message d'une amie n'inquiète pas plus que lui ; son ton se lit sous toutes
#: ses adresses (ADR 0094).
#: v7 : l'envie de prendre des nouvelles de qui un tiers lui a appris quelque chose de dur (``hearsay_done``, ADR 0362).
#: v8 : les délais appris suivent les réponses réellement attendues (ADR 0405).
#: v9 : version du moment sur laquelle elle a choisi d'attendre (ADR 0413).
#: v10 : réception de l’initiative (ADR 0425). v11 : question, retour privé et occasion de suivi (ADR 0454).
OTHERS = Faculty("others", state=OthersState, init=lambda p: OthersState(), params=OthersParams, derive=derive,
                 state_version=11)
OTHERS.declare(*c.ALL)


def params(p: OthersParams | None) -> OthersParams:
    return p if p is not None else OthersParams()


def channel_class(channel: str) -> str:
    """Par messagerie, on lit quand on y pense ; à l'écran, on répond en minutes."""
    return c.MESSAGE if privacy.is_messaging(channel) else c.SCREEN


def band_of(hour: int) -> str:
    """Le moment de la journée d'une heure locale."""
    if hour < 6:
        return c.NIGHT
    if hour < 12:
        return c.MORNING
    if hour < 18:
        return c.AFTERNOON
    return c.EVENING


def current(m: Model, now: int, p: OthersParams) -> tuple[float, float]:
    """L'état du moment qu'elle lui prête : les derniers messages, effacés vers
    l'habituel avec le temps."""
    if not m.observed:
        return m.usual_valence, m.usual_arousal
    fade = 0.5 ** (max(0, now - m.last_at) / p.recent_half_life_us)
    return (m.usual_valence + (m.recent_valence - m.usual_valence) * fade,
            m.usual_arousal + (m.recent_arousal - m.usual_arousal) * fade)


def confidence(m: Model, p: OthersParams, closeness: str = social_c.ACQUAINTANCE) -> float:
    """Ce qu'elle la connaît : assez de messages lus, et un lien. Une inconnue,
    même bavarde, ne lui a encore rien appris de ce qui lui ressemble."""
    if closeness == social_c.STRANGER:
        return 0.0
    return min(1.0, m.observed / p.confident_after)


def learn(m: Model, valence: float, arousal: float, message: int, felt: tuple[tuple[str, float], ...], at: int,
          p: OthersParams) -> Model:
    """Un message de plus : l'habituel bouge un peu (moyenne qui part d'une
    neutralité supposée), l'état du moment beaucoup."""
    now_v, now_a = current(m, at, p)
    weight = max(p.usual_weight, 1.0 / (m.observed + 1 + p.usual_prior))
    return Model(
        observed=m.observed + 1,
        usual_valence=round(m.usual_valence + weight * (valence - m.usual_valence), 5),
        usual_arousal=round(m.usual_arousal + weight * (arousal - m.usual_arousal), 5),
        recent_valence=round(now_v + p.recent_weight * (valence - now_v), 5),
        recent_arousal=round(now_a + p.recent_weight * (arousal - now_a), 5),
        last_at=at, last_message=message, last_felt=felt,
    )


def heard(s: OthersState) -> set[str]:
    """Celles qui lui ont écrit : chaque message reçu note son heure (``hours``) — et celles dont elle a lu le ton
    (le journal d'avant l'ADR 0093 ne notait les heures qu'avec la lecture). Ce qu'elle sent de quelqu'un n'est pas
    une condition pour penser à elle."""
    return set(s.hours.keys()) | set(s.people.keys())


def model_of(s: OthersState, person: str, handles: Any) -> Model | None:
    """Ce qu'elle devine de son ton, appris sous toutes les adresses de la personne (``identity.HANDLES``) : une
    adresse reliée depuis à elle n'emporte pas ce qu'elle en avait appris. L'habituel se réunit au poids des messages
    lus ; l'état du moment est celui du dernier message, par quelque adresse qu'il soit arrivé."""
    parts = [s.people[k] for k in sorted({person, *handles}) if k in s.people]
    if len(parts) <= 1:
        return parts[0] if parts else None
    observed = sum(m.observed for m in parts)
    latest = max(parts, key=lambda m: (m.last_at, m.last_message))
    if not observed:
        return latest
    return replace(latest, observed=observed,
                   usual_valence=round(sum(m.usual_valence * m.observed for m in parts) / observed, 5),
                   usual_arousal=round(sum(m.usual_arousal * m.observed for m in parts) / observed, 5))


def reading(s: OthersState, person: str, now: int, p: OthersParams,
            closeness: str = social_c.ACQUAINTANCE) -> c.MindReading:
    m = s.people.get(person) or Model()
    v, a = current(m, now, p)
    return c.MindReading(person, m.observed, round(m.usual_valence, 3), round(m.usual_arousal, 3), round(v, 3),
                         round(a, 3), round(v - m.usual_valence, 3), round(confidence(m, p, closeness), 3),
                         m.last_at, m.last_message, m.last_felt)


def _logit(x: float) -> float:
    x = min(1 - 1e-6, max(1e-6, x))
    return math.log(x / (1 - x))


def receptivity(s: OthersState, person: str, band: str, p: OthersParams) -> tuple[float, float, float, float]:
    """(comblées, sans réponse, probabilité estimée, décalage en log-odds) pour
    une initiative vers cette personne à ce moment de la journée."""
    answered, missed = s.answers.get(f"{person}|{band}", (0.0, 0.0))
    a0, m0 = p.receptivity_prior_answered, p.receptivity_prior_missed
    estimate = (answered + a0) / (answered + missed + a0 + m0)
    if answered + missed < p.receptivity_min_observations:
        return answered, missed, estimate, 0.0
    shift = _logit(estimate) - _logit(a0 / (a0 + m0))
    bound = p.receptivity_max_shift
    return answered, missed, estimate, round(max(-bound, min(bound, shift)), 4)


# ── Ce qu'elle a senti de la personne (ADR 0093) ─────────────────────────


def _their_words(ports: Any, d: Any) -> str:
    """Les messages auxquels elle répond (leur forme compte : « ok » ne rassure pas), lus dans le fil ; vide si on ne
    peut pas les lire."""
    store = (ports or {}).get("store")
    ids = tuple(getattr(d, "answers", ()) or ()) or ((d.reply_to,) if d.reply_to is not None else ())
    if store is None or not ids:
        return ""
    t = transcript_c.thread_table()
    try:
        rows = store.query_mind(select(t.c.text).where(t.c.id.in_(list(ids))).order_by(t.c.id))
    except Exception:  # noqa: BLE001 — une lecture manquée : ni « bref », ni rassurant par sa longueur
        return ""
    return " ".join(str(r[0] or "") for r in rows)


def brief(text: str) -> bool:
    """Deux mots au plus, ni question ni bonjour : sa forme, pas son sens (« ok », « bof »)."""
    tokens = re.findall(r"\w+", fold(text))
    return bool(tokens) and len(tokens) <= 2 and not text.strip().endswith("?") and tokens[0] not in SALUTATIONS


@OTHERS.interpret(rt.UTTERANCE)
def _read(s: OthersState, frame: Frame, ev: Any, ports: Any) -> list[Draft[Any]]:
    """Ce qu'elle a senti de la personne en lui répondant : le jugement du modèle qui a lu son message (sa balise
    ``[EN_FACE: …]`` : des facettes, un événement grave) — jamais une lecture des mots par le code (ADR 0093). Ce
    qu'elle en attendait, la surprise, l'inquiétude pour une amie, la contagion s'en tirent. Sans balise, rien ne se
    lit. Ce qui la rassure tient compte de ce qu'elle sait de grave dans sa vie (``memory.hard_times``)."""
    d = ev.data
    if d.kind != Kind.REPLY or not d.target or d.reply_to is None or not is_identifiable(d.target):
        return []
    their = Reading.decode(d.annotation(expression_c.READING_ANNOTATION))
    if their is None:
        return []
    p = params(frame.env.params_of("others", frame.root))
    person = frame.get(identity_c.PERSON(d.target))
    valence, arousal = felt_pad(their.felt)
    text = _their_words(ports, d)
    m = model_of(s, person, frame.get(identity_c.HANDLES(person))) or Model()
    expected, _ = current(m, ev.at, p)
    level = frame.get(social_c.CLOSENESS(person))
    known = confidence(m, p, level)
    # ce que garde son inquiétude au cran de leur lien (ADR 0150) : une amie entière, une connaissance un peu
    share = p.concern_by_closeness.get(level, 0.0)
    grave = bool(their.grave)
    # un événement grave inquiète venant de quelqu'un qui compte, quel que soit son ton habituel ; un message lourd,
    # seulement s'il tranche avec ce qu'elle attendait d'elle
    concern = share > 0 and (grave or (known >= p.concern_confidence and valence <= p.concern_below
                                       and expected - valence >= p.concern_drop))
    contagion, emotion = _contagion(s, person, their.felt, valence, level, ev.at, p,
                                    frame.get(social_c.WEIGHT(person)))
    hard = frame.get(memory_c.HARD_TIMES(person)) > 0
    return [c.READ.draft(person=person, handle=d.target, message=d.reply_to, valence=valence, arousal=arousal,
                         felt=their.felt, expected=round(expected, 3), confidence=round(known, 3),
                         surprise=round(abs(valence - expected) * known, 3), concern=concern,
                         concern_share=round(share, 3) if concern else 1.0,
                         public=bool(getattr(d, "room", None)), grave=grave,
                         grave_kind=their.grave if their.grave != OTHER else "",
                         relief=reassuring(m, valence, text, p, hard=hard), contagion=contagion,
                         contagion_emotion=emotion, brief=brief(text), after_reply=True)]


@OTHERS.interpret(rt.PERCEPTION_RECEIVED)
def _farewell(s: OthersState, frame: Frame, ev: Any, ports: Any) -> list[Draft[Any]]:
    """« Bonne nuit », « à demain » : elle clôt la conversation — reconnu à l'arrivée du message, à sa forme (ce
    n'est pas une émotion), pour que la clôture vaille même si elle ne répond pas."""
    d = ev.data
    if not d.addressed or d.room or not is_identifiable(d.handle) or not closing(d.text.text or ""):
        return []
    return [c.FAREWELL.draft(person=frame.get(identity_c.PERSON(d.handle)), handle=d.handle, message=ev.seq)]


def reassuring(m: Model, valence: float, text: str, p: OthersParams, *, hard: bool = False) -> bool:
    """Ce message la rassure-t-il sur une inquiétude ? Pas un « ok » : un message
    plus léger, assez long, revenu à peu près à son ton habituel — ou franchement
    léger, quelle que soit sa longueur. Quand quelque chose de grave la touche ces
    jours-ci (un deuil), ou pour un « bonne nuit », seulement franchement léger :
    « je vais essayer de dormir », le soir où son chat est mort, ne rassure de rien
    (sonde réelle du 2026-10-03 : le lendemain, pas de nouvelles prises)."""
    if valence <= p.concern_below:
        return False
    if valence >= p.relief_valence:
        return True
    if hard or closing(text):
        return False
    return len(text.split()) >= p.relief_min_words and valence >= m.usual_valence - p.relief_margin


def _contagion(s: OthersState, person: str, felt: tuple[tuple[str, float], ...], valence: float, level: str,
               at: int, p: OthersParams, weight: float = 1.0) -> tuple[float, str]:
    """Ce que ce qu'elle ressent lui transmet : sa facette la plus forte, telle que le modèle l'a lue (une amie
    furieuse contre son patron lui laisse un peu de colère, pas de l'anxiété), à une petite intensité proportionnée
    à leur proximité (sa propriétaire, davantage : ``weight``), plafonnée par fenêtre."""
    if not felt or abs(valence) < p.contagion_from:
        return 0.0, ""
    raw = p.contagion_gain * abs(valence) * p.contagion_by_closeness.get(level, 0.0) * weight
    start, used = s.contagion.get(person, (at, 0.0))
    if at - start >= p.contagion_window_us:
        used = 0.0
    intensity = round(max(0.0, min(raw, p.contagion_cap - used)), 3)
    if intensity < 0.01:
        return 0.0, ""
    return intensity, felt[0][0]


# ── Réducteurs ────────────────────────────────────────────────────────────


@OTHERS.reducer(c.READ)
def _learned(s: OthersState, e, cx) -> OthersState:
    d = e.data
    p = params(cx.params)
    m = learn(s.people.get(d.person) or Model(), d.valence, d.arousal, d.message, tuple(d.felt), e.at, p)
    s = replace(s, people=s.people.set(d.person, m))
    if d.contagion > 0:
        start, used = s.contagion.get(d.person, (e.at, 0.0))
        if e.at - start >= p.contagion_window_us:
            start, used = e.at, 0.0
        s = replace(s, contagion=s.contagion.set(d.person, (start, round(used + d.contagion, 4))))
    if d.concern:
        opens = e.at + round(p.checkin_after_us * (1.0 + p.checkin_jitter * cx.rng.random()))
        return replace(s, concerns=s.concerns.set(d.person, (d.message, e.at, opens)))
    # elle va mieux : plus d'inquiétude — un vrai message plus léger, pas un « ok » (lecture d'avant ce
    # jugement : n'importe quel message pas lourd)
    relieved = d.relief if d.relief is not None else d.valence > p.concern_below
    # lu en lui répondant (ADR 0093) : sa réponse inquiète à ce même message vient d'ouvrir l'inquiétude — la lecture
    # de ce message ne la referme pas, seul un message d'après le peut
    opened_here = d.person in s.concerns and s.concerns[d.person][0] == d.message
    if d.person in s.concerns and relieved and not opened_here:
        return replace(s, concerns=s.concerns.delete(d.person))
    return s


@OTHERS.reducer(rt.EPISODE_STARTED, reads=[memory_c.MOMENT_THREAD, memory_c.LIFE_EVENTS, identity_c.PERSON])
def _reaching_out(s: OthersState, e, cx) -> OthersState:
    d = e.data
    if d.kind != Kind.INITIATIVE or not d.target:
        return s
    moment = memory_c.moment_of(d.subject)
    if moment is None:
        return s
    # rangé sous le fil du moment : reporté ou redit, c'est le même (un journal d'avant nommait son numéro)
    thread = cx.facts.get(memory_c.MOMENT_THREAD(moment)) or moment
    person = cx.facts.get(identity_c.PERSON(d.target)) or d.target
    occasion = Occasion(person, thread)
    if c.FOLLOW_UP in d.reason.split(","):
        ev = next((v for v in cx.facts.get(memory_c.LIFE_EVENTS(person)) if v.key == thread), None)
        if ev:
            occasion = Occasion.follow_up(person, ev)
    moments = s.moments.set(e.correlation, occasion)
    if len(moments) > OPENINGS_KEPT:
        moments = FrozenDict(sorted(moments.items())[-OPENINGS_KEPT:])
    return replace(s, moments=moments)


@OTHERS.reducer(rt.EPISODE_ENDED)
def _left_open(s: OthersState, e, cx) -> OthersState:
    """Attendre une évolution est son choix, sans attribuer un refus à l'autre ni marquer le sujet abordé."""
    picked = s.moments.get(e.correlation)
    if picked is None:
        return s
    waiting = s.waiting
    if picked.item and e.data.outcome == "abstained" and e.data.wait_for_change:
        waiting = waiting.set(picked.thread, picked)
        if len(waiting) > SPOKE_KEPT:
            waiting = FrozenDict(sorted(waiting.items())[-SPOKE_KEPT:])
    return replace(s, moments=s.moments.delete(e.correlation), waiting=waiting)


#: Ce qu'elle déclare en répondant et qui dit qu'elle s'inquiète pour la personne.
WORRIED = frozenset({Emotion.SAD, Emotion.ANXIOUS, Emotion.SCARED})


def _worried_reply(s: OthersState, e: Any, cx: Any) -> OthersState:
    """Elle répond à une amie avec de la tristesse, de l'anxiété ou de la peur :
    le message l'a inquiétée, même si les mots ne le disaient pas (« ma mère est
    partie ce matin »). Pas chez quelqu'un dont c'est le ton habituel, ni une
    inquiétude déjà là."""
    d = e.data
    declared = Declared.decode(d.annotation(expression_c.EMOTION_ANNOTATION))
    p = params(cx.params)
    # une de ses facettes suffit : « triste 0,5, attendrie 0,3 » s'inquiète aussi (ADR 0093)
    if declared is None or not any(Emotion(e) in WORRIED and x >= p.declared_concern_from for e, x in declared.all):
        return s
    person = cx.facts.get(identity_c.PERSON(d.target))
    if person in s.concerns or p.concern_by_closeness.get(cx.facts.get(social_c.CLOSENESS(person)), 0.0) <= 0:
        return s
    m = model_of(s, person, cx.facts.get(identity_c.HANDLES(person)))
    if m is not None and m.usual_valence <= p.concern_below:
        return s  # elle râle toujours : sa propre peine pour elle ne dit rien de neuf
    their = Reading.decode(d.annotation(expression_c.READING_ANNOTATION))
    if m is None and their is not None and felt_pad(their.felt)[0] <= p.concern_below:
        # son ton encore inconnu, ce message se lit lourd de lui-même : sa lecture en décide (une inquiétude s'il
        # est grave, ADR 0093) — sa peine ne dit rien de plus que lui
        return s
    opens = e.at + round(p.checkin_after_us * (1.0 + p.checkin_jitter * cx.rng.random()))
    return replace(s, concerns=s.concerns.set(person, (d.reply_to or e.seq, e.at, opens)))


#: Ce qui, dans une initiative vers elle, est déjà prendre de ses nouvelles : la prise de nouvelles (inquiète, ou
#: après ce qu'un tiers lui a appris), ou la pensée qui pèse entre elles (« tu repenses à votre dernier échange…
#: prendre de ses nouvelles ») — plusieurs chemins vers le même geste ; le premier qui part éteint l'inquiétude et
#: l'envie, l'autre n'en refait pas un second.
REACHED = frozenset({c.CHECK_IN, c.CHECK_IN_HEARD, attention_c.THOUGHT})


def heard_of(frame_get: Any, person: str) -> memory_c.HeardOf | None:
    """Ce que des tiers lui ont appris de dur sur cette personne ces derniers jours (``memory.HEARD_OF``, ADR 0362).
    Qui l'appelle déclare ``memory.HEARD_OF``."""
    return next((h for h in frame_get(memory_c.HEARD_OF) if h.person == person), None)


def hearsay_open(s: OthersState, heard: memory_c.HeardOf | None, p: OthersParams) -> tuple[int, tuple[str, ...]] | None:
    """Son envie d'avoir des nouvelles de la personne, ouverte : (depuis quand, qui le lui a dit), ou ``None``. Ne
    compte que ce qu'elle a appris après l'avoir comblée, et pas juste après (``hearsay_rest_us`` : une même
    confidence fait plusieurs souvenirs)."""
    if heard is None:
        return None
    done = s.hearsay_done.get(heard.person, 0)
    marks = [(at, told) for at, told in heard.marks if not done or at > done + p.hearsay_rest_us]
    if not marks:
        return None
    return marks[0][0], tuple(sorted({t for _, told in marks for t in told}))


def _hearsay_met(s: OthersState, person: str, at: int, cx: Any) -> OthersState:
    """Elle a pris de ses nouvelles, ou elles se sont parlé en privé : son envie ouverte est comblée."""
    if hearsay_open(s, heard_of(cx.facts.get, person), params(cx.params)) is None:
        return s
    return replace(s, hearsay_done=s.hearsay_done.set(person, at))


def _sent(s: OthersState, moment: Occasion, at: int) -> OthersState:
    spoke = s.spoke.set(moment.thread, Attempt(moment, at))
    if len(spoke) > SPOKE_KEPT:
        spoke = FrozenDict(sorted(spoke.items())[-SPOKE_KEPT:])
    return replace(s, spoke=spoke)


def _learn_delay(s: OthersState, person: str, invitation: Invitation, at: int, p: OthersParams) -> OthersState:
    s = replace(s, awaiting=s.awaiting.delete(person))
    delay = at - invitation.since
    if not 0 <= delay <= p.delay_max_us:
        return s
    key = f"{person}|{invitation.channel}"
    samples = (*s.delays.get(key, ()), delay)[-p.delay_samples:]
    return replace(s, delays=s.delays.set(key, samples))


@OTHERS.reducer(rt.UTTERANCE, reads=[identity_c.PERSON, identity_c.HANDLES, social_c.CLOSENESS, memory_c.HEARD_OF,
                                    agency_c.INTENT])
def _wrote(s: OthersState, e, cx) -> OthersState:
    d = e.data
    if d.kind == Kind.REPLY and d.visible and d.target and is_identifiable(d.target) and d.room is None:
        person = cx.facts.get(identity_c.PERSON(d.target))
        invitation = s.awaiting.get(person)
        if (invitation and invitation.asked and invitation.turn and invitation.turn == d.reply_to
                and not (d.mode or d.strand or d.unkept) and invitation.mark in d.provenance):
            reading = Reading.decode(d.annotation(expression_c.READING_ANNOTATION))
            if reading and reading.answered:
                s = _learn_delay(s, person, invitation, invitation.received, params(cx.params))
        if not d.tracked:
            s = _hearsay_met(s, person, e.at, cx)
        return _worried_reply(s, e, cx)
    moment = s.moments.get(e.correlation)
    if moment is not None:
        s = replace(s, moments=s.moments.delete(e.correlation))
        if d.visible and d.tracked:
            sending = s.sending.set(e.seq, Attempt(moment, e.at))
            if len(sending) > SPOKE_KEPT:
                sending = FrozenDict(sorted(sending.items())[-SPOKE_KEPT:])
            s = replace(s, sending=sending)
        elif d.visible:
            s = _sent(s, moment, e.at)
    if d.kind != Kind.INITIATIVE or not d.visible or not d.target or not is_identifiable(d.target) or d.tracked:
        return s
    intent = cx.facts.get(agency_c.INTENT(e.correlation))
    person = cx.facts.get(identity_c.PERSON(d.target))
    asked = d.annotation(expression_c.QUESTION_ANNOTATION) is not None
    return _contacted(s, e.seq, e.at, cx, person, intent.reasons, intent.expects_reply(asked), asked, d.channel)


@OTHERS.reducer(expression_c.HANDED_OVER, reads=[attention_c.OUTGOING, memory_c.HEARD_OF])
def _accepted(s: OthersState, e, cx) -> OthersState:
    seq = e.data.utterance
    msg = cx.facts.get(attention_c.OUTGOING(seq))
    if seq >= e.seq:
        return s
    attempt = s.sending.get(seq)
    if attempt:
        s = replace(s, sending=s.sending.delete(seq))
    if not msg:
        return s
    if s.sending:
        s = replace(s, sending=s.sending.without(lambda k: k < seq and s.sending[k].occasion.person == msg.person))
    if msg.reply:
        return _hearsay_met(s, msg.person, e.at, cx)
    if attempt and attempt.occasion.person == msg.person:
        s = _sent(s, attempt.occasion, e.at)
    return _contacted(s, seq, e.at, cx, msg.person, msg.reasons, msg.expects, msg.asked, msg.channel)


def _contacted(s: OthersState, seq: int, at: int, cx: Any, person: str, reasons: tuple[str, ...] | frozenset[str],
               expects: bool, asked: bool, channel: str | None) -> OthersState:
    if REACHED.intersection(reasons):
        s = replace(s, concerns=s.concerns.delete(person))
        s = _hearsay_met(s, person, at, cx)
    if not expects:
        return s
    return replace(s, awaiting=s.awaiting.set(person, Invitation(seq, at, channel_class(channel), asked)))


@OTHERS.reducer(rt.PERCEPTION_RECEIVED, reads=[identity_c.PERSON])
def _answered(s: OthersState, e, cx) -> OthersState:
    """L'heure du retour suffit à la disponibilité. Le sens d'une réponse se lit dans le tour privé."""
    d = e.data
    if not d.addressed or not is_identifiable(d.handle):
        return s
    person = cx.facts.get(identity_c.PERSON(d.handle))
    moment = cx.local(e.at)
    seen = (moment.date().toordinal(), moment.hour)
    pairs = s.hours.get(person, ())
    if seen not in pairs:
        s = replace(s, hours=s.hours.set(person, (*pairs, seen)[-HOURS_KEPT:]))
    if s.sending:  # comme l'attention, invalider tout reçu devenu tardif
        s = replace(s, sending=s.sending.without(lambda k: s.sending[k].occasion.person == person))
    if d.room or d.mode or d.strand:
        return s
    # Après un échange privé, seule la mémoire dira si le suivi a vraiment eu lieu.
    # Une attente explicite, un encouragement ou des vœux restent indépendants de ce retour.
    if s.spoke:
        s = replace(s, spoke=s.spoke.without(lambda k: s.spoke[k].occasion.person == person
                                             and bool(s.spoke[k].occasion.item)))
    pending = s.awaiting.get(person)
    if not pending:
        return s
    p = params(cx.params)
    if not pending.asked:
        return _learn_delay(s, person, pending, e.at, p)
    if not 0 <= e.at - pending.since <= p.delay_max_us:
        return replace(s, awaiting=s.awaiting.delete(person))
    return replace(s, awaiting=s.awaiting.set(person, replace(pending, turn=e.seq, received=e.at)))


@OTHERS.reducer(attention_c.EXPECTATION_MET, attention_c.EXPECTATION_MISSED)
def _outcome(s: OthersState, e, cx) -> OthersState:
    """La disponibilité à cette heure vient de la reprise du contact, même sur un autre sujet."""
    d = e.data
    if d.kind != attention_c.REPLY:
        return s
    p = params(cx.params)
    band = band_of(cx.local(d.since).hour)
    key = f"{d.person}|{band}"
    answered, missed = s.answers.get(key, (0.0, 0.0))
    mark = f"{d.person}:{d.since}"
    if e.type.name == attention_c.EXPECTATION_MISSED.name:
        return replace(s, answers=s.answers.set(key, (answered, missed + 1.0)),
                       missed=(*s.missed, mark)[-MISSED_KEPT:])
    if mark in s.missed:  # tardive : la moitié du chemin
        w = p.receptivity_late_weight
        return replace(s, answers=s.answers.set(key, (answered + w, max(0.0, missed - w))),
                       missed=tuple(x for x in s.missed if x != mark))
    return replace(s, answers=s.answers.set(key, (answered + 1.0, missed)))


# ── Faits ─────────────────────────────────────────────────────────────────


@OTHERS.fact(c.MIND, reads=[social_c.CLOSENESS, identity_c.HANDLES])
def _mind(s: OthersState, cx, person: str) -> c.MindReading:
    m = model_of(s, person, cx.facts.get(identity_c.HANDLES(person)))  # une adresse reliée apporte ce qu'elle a appris
    if m is not None and m is not s.people.get(person):
        s = replace(s, people=s.people.set(person, m))
    return reading(s, person, cx.now, params(cx.params), cx.facts.get(social_c.CLOSENESS(person)))


@OTHERS.fact(c.REPLY_DELAY)
def _reply_delay(s: OthersState, cx, arg: tuple[str, str]) -> c.DelayReading:
    person, channel = arg
    samples = s.delays.get(f"{person}|{channel_class(channel)}", ())
    return c.DelayReading(len(samples), int(statistics.median(samples)) if samples else 0)


@functools.lru_cache(maxsize=16)
def assumed_night(start_min: int, end_min: int) -> tuple[bool, ...]:
    """Les 24 heures d'une nuit supposée (vrai : la nuit), d'après ses bornes (minutes depuis minuit)."""
    return tuple(within_daily_window(h * 60 + 30, start_min, end_min) for h in range(24))


def hours_reading(pairs: tuple[tuple[int, int], ...], p: OthersParams) -> c.HoursReading:
    """Les heures où elle écrit : une heure est « à elle » quand elle a écrit à cette heure-là, ou juste à côté,
    un jour au moins ; son heure habituelle, celle où elle a écrit le plus de jours. Tant que trop peu de jours
    sont vus, une nuit ordinaire (supposée) — jamais rien d'appris sur trois messages."""
    days = len({day for day, _h in pairs})
    night = assumed_night(p.assumed_night_start_min, p.assumed_night_end_min)
    if days < p.hours_min_days:
        day = tuple(not n for n in night)
        return c.HoursReading(days, day, False, None, day)
    counts = [0] * 24
    for _day, h in set(pairs):
        counts[h % 24] += 1
    active = tuple(counts[(h - 1) % 24] + counts[h] + counts[(h + 1) % 24] > 0 for h in range(24))
    usual = max(range(24), key=lambda h: (counts[h], -h))
    # quelqu'un qui écrit le soir n'est pas injoignable l'après-midi : ses heures ouvrent sa nuit, jamais ne ferment
    # la journée
    return c.HoursReading(days, active, True, usual, tuple(a or not n for a, n in zip(active, night, strict=True)))


@OTHERS.fact(c.CHECK_IN_AT)
def _check_in_at(s: OthersState, cx, person: str) -> int:
    concern = s.concerns.get(person)
    return concern[2] if concern is not None else 0


@OTHERS.fact(c.HOURS)
def _hours(s: OthersState, cx, person: str) -> c.HoursReading:
    return hours_reading(s.hours.get(person, ()), params(cx.params))


# ── Ce que ses lectures lui font ressentir ────────────────────────────────


@OTHERS.appraisal(c.READ)
def _read_felt(e, cx) -> list[Appraisal]:
    d = e.data
    p = params(cx.params)
    out: list[Appraisal] = []
    if d.surprise >= p.surprise_from:
        out.append(Appraisal(Emotion.SURPRISED, min(p.surprise_max, d.surprise * p.surprise_gain),
                             reason=causes.SURPRISED, relational=True))  # suit la contagion (ADR 0100)
    if d.concern:
        # s'inquiéter pour quelqu'un suit la contagion du tempérament ; c'est pour elle qu'elle s'inquiète : sa
        # posture envers elle le porte aussi
        worry = p.worry_intensity * d.concern_share  # au cran de leur lien (ADR 0150)
        out.append(Appraisal(Emotion.ANXIOUS, worry, reason=causes.WORRIED, relational=True))
        out.append(Appraisal(Emotion.ANXIOUS, worry, toward=d.person, reason=causes.WORRIED,
                             relational=True))
    emotion = emotion_of(d.contagion_emotion) if d.contagion > 0 else None
    if emotion is not None:
        # son ton du moment la colore un peu : un nombre et une émotion, jamais un mot du message — son humeur à elle,
        # pas sa posture envers la personne (une amie furieuse contre son patron ne la met pas en colère contre elle)
        out.append(Appraisal(emotion, d.contagion, reason=causes.CONTAGION, relational=True))
    return out


# ── L'oubli d'une personne, l'expiration d'une inconnue de passage (audit du 2026-10-26) ──────────────


def _without_person(s: OthersState, person: str) -> OthersState:
    def drop(k: object) -> bool:
        return key_concerns(k, person)

    return replace(s, people=s.people.without(drop), hours=s.hours.without(drop), concerns=s.concerns.without(drop),
                   contagion=s.contagion.without(drop), awaiting=s.awaiting.without(drop),
                   delays=s.delays.without(drop), answers=s.answers.without(drop),
                   hearsay_done=s.hearsay_done.without(drop),
                   moments=s.moments.without(lambda key: s.moments[key].person == person),
                   waiting=s.waiting.without(lambda key: s.waiting[key].person == person),
                   sending=s.sending.without(lambda k: s.sending[k].occasion.person == person),
                   spoke=s.spoke.without(lambda k: s.spoke[k].occasion.person == person))


@OTHERS.reducer(identity_c.EXPIRED)
def _stranger_expired(s: OthersState, e, cx) -> OthersState:
    """Une inconnue de passage oubliée : ce qu'elle sentait d'elle, ses heures, ses délais s'en vont."""
    return _without_person(s, e.data.person)


@OTHERS.reducer(SUBJECT_FORGOTTEN)
def _person_forgotten(s: OthersState, e, cx) -> OthersState:
    return _without_person(s, e.data.subject)
