"""La faculté ``social`` : sa tranche, ses paramètres, ses réducteurs, ses faits."""

from __future__ import annotations

import statistics
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict

from mika.contracts import affect as affect_c
from mika.contracts import agency as agency_c
from mika.contracts import attention as attention_c
from mika.contracts import expression as expression_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import presence as presence_c
from mika.contracts import runtime as rt
from mika.contracts import social as c
from mika.kernel.builtin import BOOT, SUBJECT_FORGOTTEN
from mika.kernel.clock import DAY, HOUR, MINUTE
from mika.kernel.faculty import Faculty
from mika.kernel.forms import Knob
from mika.kernel.state import FrozenDict
from mika.vocab.episodes import Kind, goal_of
from mika.vocab.people import fold, is_identifiable, key_concerns
from mika.vocab.temperament import Temperament, around, lerp, shift

KEEP_DAYS = 64
#: Les dernières conversations dont on retient qui les a ouvertes.
STARTS_KEPT = 20
#: Qui a ouvert une conversation.
HER, THEM = "her", "them"
#: La section où elle a envie de savoir comment se passe la journée de quelqu'un (ADR 0137) : un énoncé qui l'a eue
#: sous les yeux compte pour ce jour-là.
THEIR_DAY = "their_day"
#: Les connexions vivantes retenues (au-delà, les plus anciennes s'oublient) ; les départs retenus (les plus récents).
LINKS_KEPT = 512
LEFT_KEPT = 512
_RANK = {level: i for i, level in enumerate(c.CLOSENESS_LEVELS)}


class SocialParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # le rythme d'une relation : l'écart médian entre les jours où la personne écrit
    rhythm_window_days: Annotated[int, Knob(
        label="Fenêtre du rythme (jours)", group="Rythme d'une relation", lo=7, hi=365,
        help="Seuls les jours de contact de cette fenêtre servent à mesurer l'écart habituel entre deux jours où "
             "la personne écrit (64 jours de contact distincts au plus sont gardés).")] = 90
    rhythm_min_days: Annotated[float, Knob(
        label="Rythme mesuré minimal (jours)", group="Rythme d'une relation", lo=0.5, hi=14, step=0.5,
        help="Le rythme mesuré n'est jamais plus court : une personne qui écrit tous les jours ne manque pas "
             "au bout de quelques heures.")] = 1.0
    rhythm_max_days: Annotated[float, Knob(
        label="Rythme mesuré maximal (jours)", group="Rythme d'une relation", lo=7, hi=180, step=1,
        help="Le rythme mesuré n'est jamais plus long : au-delà, même une relation espacée finit par lui "
             "manquer.")] = 30.0
    rhythm_min_gaps: Annotated[int, Knob(
        label="Écarts pour mesurer un rythme", group="Rythme d'une relation", lo=1, hi=20,
        help="Combien d'écarts entre jours de contact il faut dans la fenêtre pour mesurer un rythme ; en deçà, "
             "le rythme supposé selon la proximité s'applique.")] = 2
    fallback_close_days: Annotated[float, Knob(
        label="Rythme supposé : proche (jours)", group="Rythme d'une relation", lo=0.5, hi=30, step=0.5,
        help="L'écart habituel prêté à une personne proche tant que son rythme n'est pas mesurable.")] = 3.0
    fallback_friend_days: Annotated[float, Knob(
        label="Rythme supposé : amie (jours)", group="Rythme d'une relation", lo=1, hi=60, step=0.5,
        help="L'écart habituel prêté à une amie tant que son rythme n'est pas mesurable.")] = 7.0
    fallback_other_days: Annotated[float, Knob(
        label="Rythme supposé : les autres (jours)", group="Rythme d'une relation", lo=1, hi=90, step=0.5,
        help="Celui prêté à une connaissance ou une inconnue tant que son rythme n'est pas mesurable : leur "
             "silence se lit sur ce long rythme (fiche, silence ÷ rythme), et elle n'y reprend contact qu'au cran de "
             "leur lien (« Aller vers quelqu'un, selon la proximité »).")] = 14.0
    # la proximité naît de l'histoire vécue (jours distincts, messages reçus) et
    # de ce qu'elle a installé (le regard d'``affect`` : jamais amie d'une rancune)
    # s'être parlé deux jours différents…
    acquaintance_days: Annotated[int, Knob(
        label="Connaissance : jours de contact", group="Proximité vécue", lo=1, hi=30,
        help="S'être parlé tant de jours différents fait d'une inconnue une connaissance (ou assez de messages, "
             "ci-dessous).")] = 2
    # … ou longuement : dix minutes d'insultes ne font pas une connaissance
    acquaintance_messages: Annotated[int, Knob(
        label="Connaissance : messages reçus", group="Proximité vécue", lo=1, hi=500,
        help="… ou avoir reçu tant de messages d'elle, même en un seul jour.")] = 20
    friend_days: Annotated[int, Knob(
        label="Amie : jours de contact", group="Proximité vécue", lo=1, hi=60,
        help="Jours de contact distincts pour devenir amie (avec assez de messages, et sans rancune).")] = 3
    friend_messages: Annotated[int, Knob(
        label="Amie : messages reçus", group="Proximité vécue", lo=1, hi=1000,
        help="Messages reçus pour devenir amie (avec assez de jours de contact, et sans rancune).")] = 15
    close_days: Annotated[int, Knob(
        label="Proche : jours de contact", group="Proximité vécue", lo=1, hi=120,
        help="Jours de contact distincts pour devenir proche (avec assez de messages, sans rancune, de la "
             "chaleur installée ou de l'attachement — moins d'attachement pour une longue histoire —, et un mois "
             "d'histoire vécue au moins).")] = 7
    close_messages: Annotated[int, Knob(
        label="Proche : messages reçus", group="Proximité vécue", lo=1, hi=2000,
        help="Messages reçus pour devenir proche.")] = 50
    #: proche : de la chaleur installée, un attachement — jamais la seule assiduité (ADR 0058)
    close_regard: Annotated[float, Knob(
        label="Proche : chaleur installée", group="Proximité vécue", lo=0, hi=1, step=0.01,
        help="Le regard installé (affect : 0 au repos, 1 chaleur pleine) qu'il faut pour devenir proche — "
             "ou l'attachement ci-dessous. Des soirées chaleureuses ordinaires l'installent (de l'ordre de 0,25 en "
             "un mois) ; des échanges sans chaleur, non.")] = 0.1
    close_bond: Annotated[float, Knob(
        label="Proche : attachement", group="Proximité vécue", lo=0, hi=1, step=0.01,
        help="L'attachement (affect : nourri par ses déclarations chaleureuses ou tendres, lent, demi-vie de deux "
             "mois) qui suffit, à lui seul, pour être proche : une mauvaise passe qui assombrit le regard du moment "
             "n'éloigne pas quelqu'un à qui elle tient. Le mois d'histoire reste exigé.")] = 0.15
    #: la personne qui l'a installée : au moins ce niveau d'office (jamais « proche » : ça se vit)
    owner_floor: Annotated[str, Knob(
        label="Propriétaire : au moins", group="Proximité vécue",
        choices=((c.STRANGER, "comme tout le monde"), (c.ACQUAINTANCE, "connaissance"), (c.FRIEND, "amitié")),
        help="Sa propriétaire reconnue a d'office au moins ce niveau de proximité — dès l'amitié, son message de "
             "nuit la réveille (corps). Jamais « proche » d'office : ça se vit. Une proximité fixée par un "
             "opérateur l'emporte ; une rancune lourde lève ce plancher, comme elle défait une amitié.")] = c.FRIEND
    close_long_days: Annotated[int, Knob(
        label="Proche : longue histoire (jours)", group="Proximité vécue", lo=1, hi=365,
        help="Au-delà de tant de jours de contact, un attachement plus modeste (ci-dessous) suffit pour être "
             "proche : le temps approfondit ce qui est là, il ne le crée pas — l'assiduité seule, sans chaleur ni "
             "attachement, ne fait pas une intimité.")] = 60
    close_long_bond: Annotated[float, Knob(
        label="Proche : attachement d'une longue histoire", group="Proximité vécue", lo=0, hi=1, step=0.01,
        help="L'attachement (affect) qui suffit, avec une longue histoire, pour être proche. Une politesse sans "
             "chaleur, des mois durant, reste une amitié ; même réglé à zéro, il faut un attachement.")] = 0.08
    close_history_days: Annotated[int, Knob(
        label="Proche : histoire d'au moins (jours)", group="Proximité vécue", lo=1, hi=365,
        help="Entre leur premier et leur dernier jour de contact, il faut au moins tant de jours pour être "
             "proche : on ne le devient pas en une semaine, si intense soit-elle — ni pendant une absence (le "
             "temps vécu ensemble, pas le calendrier).")] = 30
    closeness_window_days: Annotated[int, Knob(
        label="Proximité : fenêtre glissante (jours)", group="Proximité vécue", lo=14, hi=730,
        help="La proximité se lit sur les jours de contact de cette fenêtre ; l'histoire plus ancienne ne la "
             "fait pas tomber plus d'un cran sous ce qu'elle a été — sauf une histoire courte que son silence a "
             "dépassée (ci-dessous).")] = 120
    closeness_silence_factor: Annotated[float, Knob(
        label="Proximité : long silence (× rythme)", group="Proximité vécue", lo=2, hi=50, step=0.5,
        help="Un silence d'au moins tant de fois son rythme (et d'au moins le minimum ci-dessous) fait "
             "descendre la proximité d'un cran — l'histoire la retient un cran sous ce qu'elle a été.")] = 8.0
    lasting_days: Annotated[int, Knob(
        label="Une longue amitié : jours de contact", group="Proximité vécue", lo=7, hi=365,
        help="Une proche d'au moins tant de jours de contact garde, quel que soit le silence, un plancher : amie. "
             "Une histoire plus courte, quand son silence a duré plus que toute leur histoire, redevient une "
             "connaissance — comme une amitié de trois semaines suivie de mois sans nouvelles.")] = 45
    closeness_silence_min_days: Annotated[int, Knob(
        label="Proximité : long silence d'au moins (jours)", group="Proximité vécue", lo=3, hi=365,
        help="En deçà, aucun silence ne fait descendre la proximité, quel que soit le rythme.")] = 21
    # reprendre contact : un silence d'une fois et demie son rythme
    owner_weight: Annotated[float, Knob(
        label="Ce que compte sa propriétaire", group="Sa propriétaire", lo=1.0, hi=2.0, step=0.05,
        help="Sa propriétaire compte pour elle plus que tout autre : son silence lui manque plus tôt (le seuil du "
             "manque divisé d'autant), sa compagnie la comble davantage, ce qu'elle ressent et ce qu'elle vit la "
             "touchent davantage. Une tendance, jamais une obligation. 1 : comme une autre proche.")] = 1.3
    # l'amour (ADR 0363)
    love_weight: Annotated[float, Knob(
        label="Ce que compte qui elle aime", group="Sa propriétaire", lo=0.0, hi=1.0, step=0.05,
        help="Amoureuse de quelqu'un, ce qu'il compte pour elle est multiplié par (1 + ceci × ce qu'elle a "
             "d'amoureuse, de 0 au seuil à 1 à l'amour plein) — par-dessus ce que compte sa propriétaire : le manque "
             "vient plus tôt, la jalousie pique plus, sa compagnie la comble davantage. 0 : l'amour n'y change "
             "rien.")] = 0.5
    recontact_factor: Annotated[float, Knob(
        label="Manque : silence ÷ rythme", group="Reprendre contact", lo=1, hi=10, step=0.1,
        help="Une amie ou un proche lui manque quand son silence dépasse tant de fois son rythme habituel : elle "
             "a envie de reprendre des nouvelles, et le manque nourrit ses pensées.")] = 1.5
    recontact_evidence: Annotated[float, Knob(
        label="Preuve d'une relance", group="Reprendre contact", lo=0, hi=12, step=0.5,
        help="Preuve d'initiative (log-odds) d'un manque. Au-dessus du seuil d'initiative (9 par défaut), une "
             "relance part seule ; plafonnée à 12 par l'arbitrage.")] = 10.5
    reach_out_by_closeness: Annotated[c.ByCloseness, Knob(
        label="Aller vers quelqu'un, selon la proximité", group="Reprendre contact", keys=c.KNOWN_NAMES,
        help="Ce que gardent ses envies d'aller vers quelqu'un qu'elle connaît — reprendre contact après un "
             "silence, chercher du réconfort, juste discuter — à chaque cran de leur lien : leur preuve en est "
             "multipliée, de 0 (jamais) à 1 (entière). Une connaissance à 0,5 : rarement.")] = {
        c.ACQUAINTANCE: 0.5, c.FRIEND: 1.0, c.CLOSE: 1.0}
    # longtemps après : une amie partie sans plus répondre, elle reprend de ses nouvelles une fois (ADR 0058)
    rekindle_after_us: Annotated[int, Knob(
        label="Longtemps après : un silence d'au moins", group="Reprendre des nouvelles, longtemps après",
        lo=14 * DAY, hi=365 * DAY,
        help="Une amie (ou quelqu'un qui l'a été) qui ne répond plus : passé ce silence, des deux côtés, elle peut "
             "prendre de ses nouvelles une fois, doucement — même après deux messages restés sans réponse. Pas "
             "de nouvelle tentative tant que la personne n'a pas écrit.")] = 90 * DAY
    rekindle_rhythms: Annotated[float, Knob(
        label="Longtemps après : au moins tant de fois son rythme", group="Reprendre des nouvelles, longtemps après",
        lo=2, hi=50, step=0.5,
        help="… et au moins ce multiple du rythme de la relation (une amie mensuelle n'est pas « longtemps » "
             "silencieuse au bout de trois mois).")] = 6.0
    rekindle_announced_us: Annotated[int, Knob(
        label="Après une date qu'elle avait annoncée", group="Reprendre des nouvelles, longtemps après",
        lo=HOUR, hi=14 * DAY,
        help="Si la personne lui avait annoncé un moment (un départ, un retour, un examen) qui est passé pendant son "
             "silence, elle peut en prendre des nouvelles dès ce délai après — sans attendre des mois.")] = DAY
    rekindle_min_us: Annotated[int, Knob(
        label="Après une date annoncée : pas avant", group="Reprendre des nouvelles, longtemps après",
        lo=3 * DAY, hi=90 * DAY,
        help="… mais jamais moins de ce silence depuis leur dernier échange : ce n'est pas une relance.")] \
        = 14 * DAY
    rekindle_evidence: Annotated[float, Knob(
        label="Preuve de cette prise de nouvelles", group="Reprendre des nouvelles, longtemps après",
        lo=0, hi=12, step=0.5,
        help="Preuve d'initiative (log-odds). Au-dessus du seuil (9), elle le fait dans la journée ; plafonnée à "
             "12 par l'arbitrage.")] = 10.0
    # chercher du réconfort : une humeur nettement sombre
    comfort_evidence: Annotated[float, Knob(
        label="Preuve d'une recherche de réconfort", group="Réconfort", lo=0, hi=12, step=0.5,
        help="Preuve d'initiative (log-odds) pour écrire, quand elle va mal, à la personne auprès de qui elle se "
             "sent le mieux ; plafonnée à 12 par l'arbitrage.")] = 10.0
    distress_valence: Annotated[float, Knob(
        label="Détresse : valence au plus", group="Réconfort", lo=-1, hi=0, step=0.05,
        help="Elle cherche du réconfort quand la valence de son humeur ressentie tombe à ce niveau ou "
             "plus bas (et que l'intensité suit).")] = -0.35
    distress_intensity: Annotated[float, Knob(
        label="Détresse : intensité au moins", group="Réconfort", lo=0, hi=1, step=0.05,
        help="L'intensité ressentie qu'il faut, avec la valence ci-dessus, pour parler de détresse.")] = 0.5
    comfort_spacing_us: Annotated[int, Knob(
        label="Espacement du réconfort", group="Réconfort", lo=30 * MINUTE, hi=3 * DAY,
        help="Pas deux recherches de réconfort plus rapprochées, ni vers quelqu'un à qui elle a écrit "
             "depuis moins longtemps : on va vers une personne, pas vers toutes à la suite.")] = 6 * HOUR
    # l'envie de discuter : une amie ou un proche joignable, plus silencieuse que d'habitude
    chat_after_us: Annotated[int, Knob(
        label="Envie de discuter : silence minimal", group="Envie de discuter", lo=30 * MINUTE, hi=3 * DAY,
        help="Il faut au moins ce silence (dans un sens comme dans l'autre) avec une amie ou un proche pour "
             "avoir envie de lui écrire sans raison particulière.")] = 4 * HOUR
    chat_ratio: Annotated[float, Knob(
        label="Envie de discuter : silence ÷ rythme", group="Envie de discuter", lo=0, hi=10, step=0.1,
        help="… et un silence d'au moins tant de fois son rythme habituel (au-delà du seuil de manque, c'est "
             "une relance).")] = 1.0
    chat_friend: Annotated[float, Knob(
        label="Envie de discuter : preuve (amie)", group="Envie de discuter", lo=0, hi=3.5, step=0.1,
        help="Preuve d'initiative (log-odds) de l'envie de discuter avec une amie : peu de chose seule, assez "
             "quand le besoin de compagnie s'y ajoute. Plafonnée à 3,5 chaleur comprise.")] = 1.5
    chat_close: Annotated[float, Knob(
        label="Envie de discuter : preuve (proche)", group="Envie de discuter", lo=0, hi=3.5, step=0.1,
        help="La même preuve envers un proche. Plafonnée à 3,5 chaleur comprise.")] = 2.5
    chat_warmth: Annotated[float, Knob(
        label="Envie de discuter : poids de la chaleur", group="Envie de discuter", lo=0, hi=3.5, step=0.1,
        help="S'ajoute à la preuve, multiplié par la chaleur installée envers la personne (0 à 1).")] = 1.0
    # ses heures pour écrire d'elle-même à quelqu'un d'absent (heure locale, minutes)
    day_start_min: Annotated[int, Knob(
        label="Écrire d'elle-même : à partir de", group="Heures d'initiative", lo=0, hi=24 * 60,
        help="Heure locale (10 h = 10:00) à partir de laquelle elle relance, cherche du réconfort ou écrit "
             "pour discuter. Les salutations n'en dépendent pas.")] = 10 * 60
    day_end_min: Annotated[int, Knob(
        label="Écrire d'elle-même : jusqu'à", group="Heures d'initiative", lo=0, hi=24 * 60,
        help="Heure locale après laquelle elle ne le fait plus. Avant le début, la plage passe minuit (un "
             "tempérament nocturne : de 18 h à 1 h).")] = 20 * 60 + 30
    # une rancune (hostilité installée) : ses initiatives reculent, et pas d'amitié naissante
    grudge: Annotated[float, Knob(
        label="Seuil de rancune", group="Retenue", lo=0.05, hi=1, step=0.05,
        help="À partir de cette hostilité installée (affect), ses initiatives ordinaires vers la personne reculent "
             "(ci-dessous) — même une salutation devient rare. Plus bas : la moindre contrariété l'éloigne.")] = 0.2
    grudge_shift: Annotated[float, Knob(
        label="Envers une rancune : recul", group="Retenue", lo=-12, hi=0, step=0.5,
        help="Ce que recule (log-odds) toute initiative ordinaire vers quelqu'un qu'elle garde en rancune — saluer, "
             "bavarder, prendre des nouvelles : −6, presque jamais ; 0, comme envers tout le monde. Ce qui est dû "
             "et ce qui prévient ont leur règle (ci-dessous). Si elle lui écrit quand même, la conversation lui dit "
             "ce qu'elle lui garde.")] = -6.0
    grudge_inform_shift: Annotated[float, Knob(
        label="Prévenir malgré une rancune", group="Retenue", lo=-6, hi=0, step=0.5,
        help="Une rancune n'arrête ni ce qui est dû (un rappel promis part à l'heure, tel quel) ni ce qui prévient "
             "(un mail important, un projet confié qui n'avance plus sans la personne) : elle ne fait que décaler "
             "l'annonce d'autant (log-odds) — elle prévient, sans se presser.")] = -2.0
    # saluer : une arrivée, pas une reconnexion
    away_us: Annotated[int, Knob(
        label="Une arrivée après une absence d'au moins", group="Saluer", lo=5 * MINUTE, hi=12 * HOUR,
        help="Une connexion n'est une arrivée (qu'elle salue) qu'après une absence d'au moins cette durée : un "
             "onglet rechargé, une connexion coupée quelques minutes, un redémarrage d'elle (qui était là y est "
             "compté parti à l'instant où elle revient) ne font pas revenir quelqu'un qui n'était pas parti.")] \
        = HOUR
    stranger_greeting: Annotated[float, Knob(
        label="Saluer une inconnue qui arrive", group="Saluer", lo=0.0, hi=15.0, step=0.5,
        help="La preuve (log-odds, seuil d'initiative : 9) pour saluer une inconnue ou une connaissance qui arrive ; "
             "une amie, une proche : 11 toujours. Dérivé de la timidité : 11 au milieu, moins chez une timide.")] = 11.0
    # sa journée : ce que vit une amie l'intéresse (ADR 0137)
    their_day_from_h: Annotated[float, Knob(
        label="Lui demander sa journée à partir de (heure)", group="Sa journée", lo=0.0, hi=24.0, step=0.25,
        help="À partir de cette heure, une fois par jour, elle a envie de savoir comment se passe la journée d'une "
             "amie ou d'une proche à qui elle parle en privé, et le lui demande — sauf si elle en a déjà parlé, ou "
             "quand quelque chose de grave la touche. 24 : jamais. Dérivé de l'intérêt pour les autres, sans "
             "coupure : jamais tout en bas, de plus en plus tôt ensuite (passé 23 h au plus bas, 21 h au milieu, "
             "midi au plus haut).")] = 21.0
    grudge_demote: Annotated[float, Knob(
        label="Rancune qui défait une amitié installée", group="Retenue", lo=0.05, hi=1, step=0.05,
        help="Une amitié installée (ci-dessous) n'est rétrogradée pour rancune qu'à partir de cette hostilité : "
             "une dispute n'efface pas un mois d'amitié. Une amitié naissante, elle, ne passe pas le seuil de "
             "rancune ordinaire.")] = 0.35
    friendship_settled_days: Annotated[int, Knob(
        label="Une amitié est installée après (jours de contact)", group="Retenue", lo=1, hi=120,
        help="Au-delà de tant de jours de contact distincts, l'amitié est installée : seule une rancune plus "
             "lourde la défait.")] = 7
    # qui ouvre leurs conversations : quand c'est presque toujours elle, elle le remarque
    conversation_gap_us: Annotated[int, Knob(
        label="Une nouvelle conversation après", group="Réciprocité", lo=10 * MINUTE, hi=2 * DAY,
        help="Un silence d'au moins tant sépare deux conversations : qui écrit après lui ouvre la suivante "
             "(une réponse à sa relance n'en ouvre pas).")] = 2 * HOUR
    reciprocity_min_starts: Annotated[int, Knob(
        label="Réciprocité : conversations comptées au moins", group="Réciprocité", lo=2, hi=20,
        help="En deçà de tant de conversations ouvertes (par l'une ou l'autre), elle ne juge pas qui écrit en "
             "premier.")] = 5
    one_sided_share: Annotated[float, Knob(
        label="C'est presque toujours elle : part au moins", group="Réciprocité", lo=0.5, hi=1, step=0.05,
        help="Quand elle a ouvert au moins cette part de leurs dernières conversations, elle le remarque : ses "
             "envies de relancer ou de discuter s'espacent, et une pensée lui reste.")] = 0.7
    one_sided_shift: Annotated[float, Knob(
        label="Relances quand c'est toujours elle", group="Réciprocité", lo=-10, hi=0, step=0.5,
        help="Ses relances, envies de discuter et pensées qui insistent vers cette personne deviennent moins "
             "probables d'autant (log-odds).")] = -2.0
    one_sided_spacing_us: Annotated[int, Knob(
        label="Le remarquer au plus une fois par", group="Réciprocité", lo=DAY, hi=60 * DAY,
        help="Elle ne s'en fait pas la remarque plus souvent.")] = 7 * DAY
    # profils : relus quand assez de nouveau est su, au plus une fois par jour
    profile_min_items: Annotated[int, Knob(
        label="Fiche : éléments nouveaux", group="Fiches", lo=1, hi=50,
        help="Sa fiche d'une personne n'est relue (appel au modèle) qu'après tant de souvenirs ou croyances "
             "nouveaux la concernant.")] = 3
    profile_interval_us: Annotated[int, Knob(
        label="Fiche : intervalle minimal", group="Fiches", lo=HOUR, hi=30 * DAY,
        help="Pas deux relectures de la même fiche plus rapprochées.")] = DAY
    profile_stale_after_us: Annotated[int, Knob(
        label="Fiche : réécrire après un changement, au plus tôt", group="Fiches", lo=MINUTE, hi=DAY,
        help="Quand un élément qu'une fiche reprenait devient secret ou est remplacé, la fiche se tait ou vieillit, et "
             "se réécrit sans le reprendre — au plus tôt tant après la précédente.")] = 10 * MINUTE
    profile_max_items: Annotated[int, Knob(
        label="Fiche : éléments relus", group="Fiches", lo=5, hi=200,
        help="Combien de ses souvenirs et croyances sur la personne (les plus importants) le modèle relit — "
             "seulement ce que la personne a dit elle-même, ou ce qu'elles ont vécu ensemble.")] = 30
    profile_per_run: Annotated[int, Knob(
        label="Fiches par passage", group="Fiches", lo=1, hi=10,
        help="Combien de fiches au plus une passe relit (les plus en retard d'abord) : les appels restent "
             "rares.")] = 2
    profile_retry_us: Annotated[int, Knob(
        label="Fiche : délai entre passes", group="Fiches", lo=MINUTE, hi=DAY,
        help="Délai avant la passe suivante quand d'autres fiches attendent ou qu'un appel a échoué : pas de "
             "rafale d'appels au modèle.")] = 30 * MINUTE


@dataclass(frozen=True, slots=True)
class Contact:
    days: tuple[int, ...] = ()  # jours locaux (ordinaux) où la personne a écrit
    inbound: int = 0
    first_in: int = 0
    last_in: int = 0
    last_out: int = 0
    unanswered: int = 0  # ses initiatives depuis le dernier message de la personne
    #: messages reçus chacun de ces jours (en parallèle de ``days``)
    counts: tuple[int, ...] = ()
    #: jours de contact distincts depuis le début (``days`` n'en garde que les derniers), et le premier
    total_days: int = 0
    first_day: int = 0
    #: le dernier échange (dans un sens ou dans l'autre) ; le début de la conversation en cours ;
    #: et le dernier message de la personne avant elle
    last_activity: int = 0
    since: int = 0
    previous: int = 0
    #: qui a ouvert leurs dernières conversations : ``(jour, HER | THEM)``
    starts: tuple[tuple[int, str], ...] = ()


@dataclass(frozen=True, slots=True)
class Profile:
    summary_ref: str
    tone: str = ""  # en clair, profil d'avant la version 2
    interests: tuple[str, ...] = ()
    sensitive: tuple[str, ...] = ()
    revised_at: int = 0
    upto: int = 0
    mentions_at: int = 0  # combien d'éléments de mémoire la concernaient à la relecture
    #: les contenus, gardés à part (vides : aucun, ou profil d'avant la version 2)
    tone_ref: str = ""
    interests_ref: str = ""
    sensitive_ref: str = ""
    #: ce qu'il reprenait (des éléments de mémoire) ; l'un a changé : il se réécrit sans se recopier ; l'un est devenu
    #: secret : il se tait d'ici là (ADR 0082)
    sources: tuple[int, ...] = ()
    stale: bool = False
    masked: bool = False
    #: ce qui revient chez elle (ADR 0377) : une tendance par ligne, gardée à part ; pour chacune, dans le même
    #: ordre, les éléments de mémoire qui la montrent
    recurring_ref: str = ""
    recurring_sources: tuple[tuple[int, ...], ...] = ()


KnownRelation = c.KnownRelation
RELATION_CACHE_CAP = 2048


def relation_cache(relations, recalled=frozenset()):
    if sum(len(edges) for edges in relations.values()) <= RELATION_CACHE_CAP:
        return relations
    rows = [(subject, key, edge) for subject, edges in relations.items() for key, edge in edges.items()]
    rows.sort(key=lambda row: ((row[0], row[1]) in recalled, row[2].at, row[2].item, row[0], row[1]))
    kept = {}
    for subject, key, edge in rows[-RELATION_CACHE_CAP:]:
        kept.setdefault(subject, {})[key] = edge
    return FrozenDict((subject, FrozenDict(edges)) for subject, edges in kept.items())


@dataclass(frozen=True, slots=True)
class SocialState:
    greeted: FrozenDict[str, int] = field(default_factory=FrozenDict)
    contacts: FrozenDict[str, Contact] = field(default_factory=FrozenDict)
    histories: FrozenDict[str, c.History] = field(default_factory=FrozenDict)
    comparisons: FrozenDict[str, c.Comparison] = field(default_factory=FrozenDict)
    # Dernier départ réellement modifié, avec les réactions décisives et le sujet retenu.
    choices: FrozenDict[str, tuple[int, tuple[int, ...], int]] = field(default_factory=FrozenDict)
    profiles: FrozenDict[str, Profile] = field(default_factory=FrozenDict)
    declared: FrozenDict[str, str] = field(default_factory=FrozenDict)  # proximité déclarée par un opérateur
    mentions: FrozenDict[str, int] = field(default_factory=FrozenDict)  # éléments de mémoire la concernant
    comforted_at: int = 0  # la dernière fois qu'elle est allée chercher du réconfort
    #: quand elle a remarqué, pour la dernière fois, que c'est toujours elle qui écrit à cette personne
    noticed: FrozenDict[str, int] = field(default_factory=FrozenDict)
    #: les connexions vivantes qu'elle a vues passer (connexion → adresse) : la présence, elle, ne survit pas à un
    #: redémarrage ; il faut savoir qui était là quand elle s'est arrêtée
    links: FrozenDict[str, str] = field(default_factory=FrozenDict)
    #: quand chaque adresse a quitté ses écrans pour la dernière fois (sa dernière connexion fermée) ; à un
    #: redémarrage, qui était là y est compté parti à l'instant où elle revient — ce n'est pas lui qui est parti
    left: FrozenDict[str, int] = field(default_factory=FrozenDict)
    #: Liens dirigés et attribués : sujet → (autre, sorte, informateur) → dernière preuve.
    relations: FrozenDict[str, FrozenDict[str, KnownRelation]] = field(default_factory=FrozenDict)
    #: quand elle a repris des nouvelles de quelqu'un, longtemps après (une fois par silence)
    rekindled: FrozenDict[str, int] = field(default_factory=FrozenDict)
    #: le dernier cran de chaque lien qu'elle a ressenti ou tenu pour acquis, et quand : personne → (niveau, instant)
    felt_levels: FrozenDict[str, tuple[str, int]] = field(default_factory=FrozenDict)
    #: quand elle a relevé ses liens pour la première fois (0 : jamais — le premier passage les relève sans les vivre)
    bonds_since: int = 0
    #: le dernier jour (ordinal local) où elle a voulu savoir comment se passait la journée de chacun (ADR 0137)
    asked_day: FrozenDict[str, int] = field(default_factory=FrozenDict)


#: l'intérêt pour les autres au milieu du curseur : 21 h
_MIDDLE = 0.5


def their_day_from(inquisitiveness: float) -> float:
    """L'heure à partir de laquelle elle demande sa journée à une amie (ADR 0137, sans coupure depuis l'ADR 0150) :
    24 (jamais) tout en bas, passé 23 h au plus bas que permet la console (0,1), 21 h au milieu, puis de plus en plus
    tôt, jusqu'à midi au plus haut (0,9)."""
    if inquisitiveness <= _MIDDLE:
        return round(lerp(24.0, 21.0, inquisitiveness / _MIDDLE), 2)
    return round(lerp(21.0, 12.0, (inquisitiveness - _MIDDLE) / (0.9 - _MIDDLE)), 2)


def derive(t: Temperament, overrides: Any = None) -> SocialParams:
    """L'optimisme recule le seuil de la détresse : une optimiste tient plus
    longtemps avant d'aller chercher du réconfort (au milieu : −0,35, la valeur
    d'avant). L'attachement à sa propriétaire (ADR 0100) dit combien elle compte plus qu'une proche — jamais moins
    (au milieu : 1,3, la valeur d'avant). La timidité (ADR 0100) : timide, elle salue moins une inconnue ou une
    connaissance qui arrive ; ouverte, davantage. L'intérêt pour les autres (ADR 0137) : au-dessus du milieu, elle
    demande sa journée à une amie, d'autant plus tôt. Les surcharges sont posées par ``runtime/params.py``."""
    values: dict[str, Any] = {"distress_valence": round(lerp(-0.2, -0.5, t.optimism), 3),
                              "owner_weight": max(1.0, around(t.devotion, 1.3, 1.3)),
                              # la timidité : saluer une inconnue qui arrive (au milieu : 11, la valeur d'avant)
                              "stranger_greeting": shift(t.shyness, 11.0, -4.0),
                              "their_day_from_h": their_day_from(t.inquisitiveness)}
    values.update(dict(overrides or {}))
    return SocialParams(**values)


#: v2 : messages par jour, histoire totale, conversations ouvertes, contenus des profils à part.
#: ``ignored_shift`` est retiré : ne pas harceler quelqu'un qui ne répond pas est la retenue d'``agency``
#: (ADR 0033) ; d'anciens réglages qui le portent se relisent sans lui.
#: v3 : qui était là, et quand chacun est parti (une reconnexion, un redémarrage d'elle ne sont pas des arrivées).
#: v4 : qui a un lien avec qui, et les prises de nouvelles longtemps après (ADR 0058).
#: v5 : une ouverture qui ne regarde que la personne (``agency.FOR_THEM`` : s'inquiéter d'elle, lui souhaiter, lui
#: demander comment ça s'est passé) n'est plus comptée comme « elle a écrit la première » — ``starts`` se recalcule.
#: v6 : le dernier cran ressenti de chaque lien (``bond_shifted``, ``bond_noted``).
#: v11 : un lien suit chaque témoignage de la croyance d'où il vient, et passe à la gardée d'une jointure (ADR 0080).
#: v12 : un portrait suit ce qu'il reprenait : devenu secret, il se tait ; changé, il se réécrit (ADR 0082).
#: v13 : … devenu une confidence (un sujet délicat, ``memory.delicate``), aussi (ADR 0099).
#: v14 : le jour où elle a voulu savoir comment se passait la journée de chacun (``asked_day``, ADR 0137).
#: v16 : une fiche garde ce qui revient chez la personne, et les éléments qui le montrent (ADR 0377).
#: v17 : la réciprocité et les initiatives sans réponse suivent l'intention commune (ADR 0405).
#: v20 : rapprochements entre une histoire et les sujets disponibles (ADR 0445).
SOCIAL = Faculty("social", state=SocialState, init=lambda p: SocialState(), params=SocialParams, derive=derive,
                 state_version=20, retired_params=("ignored_shift", "tie_room_max"))
SOCIAL.declare(*c.ALL)


def params(p: SocialParams | None) -> SocialParams:
    return p if p is not None else SocialParams()


# ── Réducteurs ────────────────────────────────────────────────────────────


@SOCIAL.reducer(rt.EPISODE_STARTED, reads=[identity_c.PERSON])
def _started(s: SocialState, e, cx) -> SocialState:
    d = e.data
    reasons = d.reason.split(",")
    if d.kind != Kind.INITIATIVE or not d.target:
        return s
    if d.choice_sources:
        person = cx.facts.get(identity_c.PERSON(d.target))
        reading = s.comparisons.get(person)
        if reading:
            reactions = tuple(r for seq, r in d.choice_sources if seq == reading.seq)
            if reactions:
                s = replace(s, choices=s.choices.set(person, (e.seq, reactions, goal_of(d.subject) or 0)))
    if c.COMFORT in reasons:
        s = replace(s, comforted_at=e.at)  # on va vers une personne, pas vers toutes à la suite
    if c.GREETING in reasons:
        s = replace(s, greeted=s.greeted.set(cx.facts.get(identity_c.PERSON(d.target)), e.at))
    return s


def _active(ct: Contact, at: int, gap: int) -> tuple[Contact, bool]:
    """Un échange de plus : après un long silence, il ouvre une nouvelle
    conversation, et l'on retient quand la personne avait écrit pour la
    dernière fois avant elle. Rend aussi si cet échange en ouvre une."""
    opens = not ct.last_activity or at - ct.last_activity >= gap
    if not opens:
        return replace(ct, last_activity=max(ct.last_activity, at)), False
    return replace(ct, last_activity=max(ct.last_activity, at), previous=ct.last_in, since=at), True


def _opened(ct: Contact, day: int, who: str) -> Contact:
    if (day, who) in ct.starts:
        return ct  # un jour compte une fois, de chaque côté
    return replace(ct, starts=(*ct.starts, (day, who))[-STARTS_KEPT:])


def _for_them(reasons: Any) -> bool:
    """Une initiative qui ne regarde que la personne (``agency.FOR_THEM``) : s'inquiéter d'elle, l'encourager, lui
    souhaiter son anniversaire, lui demander comment ça s'est passé. On ne tient pas ses comptes quand on prend soin
    de quelqu'un : elle n'entre pas dans « qui écrit la première »."""
    motives = set(reasons) - agency_c.CARRIERS - {""}
    return bool(motives) and motives <= agency_c.FOR_THEM


@SOCIAL.reducer(rt.PERCEPTION_RECEIVED, reads=[identity_c.PERSON])
def _received(s: SocialState, e, cx) -> SocialState:
    d = e.data
    if not d.addressed or not is_identifiable(d.handle):
        return s  # entendu dans un groupe sans lui être adressé : ce n'est pas un contact
    p = params(cx.params)
    person = cx.facts.get(identity_c.PERSON(d.handle))
    ct = s.contacts.get(person) or Contact()
    day = cx.local(e.at).date().toordinal()
    if ct.days and ct.days[-1] == day:
        days, counts, total = ct.days, (*ct.counts[:-1], (ct.counts[-1] if ct.counts else 0) + 1), ct.total_days
    else:
        days, counts = (*ct.days, day)[-KEEP_DAYS:], (*ct.counts, 1)[-KEEP_DAYS:]
        total = max(ct.total_days, len(ct.days)) + 1
    answering = ct.unanswered > 0
    ct, opens = _active(ct, e.at, p.conversation_gap_us)
    if opens and not answering:
        ct = _opened(ct, day, THEM)  # elle (ou il) a écrit la première, sans répondre à une relance
    ct = replace(ct, days=days, counts=counts, total_days=total, first_day=ct.first_day or day,
                 inbound=ct.inbound + 1, first_in=ct.first_in or e.at, last_in=e.at, unanswered=0)
    return replace(s, contacts=s.contacts.set(person, ct))


@SOCIAL.reducer(rt.UTTERANCE, reads=[identity_c.PERSON, agency_c.INTENT])
def _uttered(s: SocialState, e, cx) -> SocialState:
    d = e.data
    if not d.visible or not d.target or not is_identifiable(d.target) or d.tracked:
        return s
    person = cx.facts.get(identity_c.PERSON(d.target))
    intent = cx.facts.get(agency_c.INTENT(e.correlation)) if d.kind == Kind.INITIATIVE else None
    reasons = intent.reasons if intent else frozenset()
    speaking_up = intent is not None and intent.expects_reply(d.annotation(expression_c.QUESTION_ANNOTATION) is not None)
    return _contacted(s, e.at, cx, person, reasons, speaking_up, d.sections)


@SOCIAL.reducer(expression_c.HANDED_OVER, reads=[attention_c.OUTGOING])
def _accepted(s: SocialState, e, cx) -> SocialState:
    msg = cx.facts.get(attention_c.OUTGOING(e.data.utterance))
    if not msg or e.data.utterance >= e.seq:
        return s
    return _contacted(s, e.at, cx, msg.person, msg.reasons, msg.expects, msg.sections)


def _contacted(s: SocialState, at: int, cx: Any, person: str, reasons: tuple[str, ...] | frozenset[str],
               speaking_up: bool, sections: tuple[str, ...]) -> SocialState:
    p = params(cx.params)
    ct = s.contacts.get(person) or Contact()
    ct, opens = _active(ct, at, p.conversation_gap_us)
    if speaking_up and opens and not _for_them(reasons):
        # c'est elle qui écrit la première — sauf pour prendre soin de la personne, qui ne se compte pas
        ct = _opened(ct, cx.local(at).date().toordinal(), HER)
    ct = replace(ct, last_out=at, unanswered=ct.unanswered + (1 if speaking_up else 0))
    if c.REKINDLE in reasons:
        s = replace(s, rekindled=s.rekindled.set(person, at))  # une fois par silence
    if THEIR_DAY in sections:
        # elle avait envie de savoir sa journée, et elle a parlé : pas deux fois le même jour, qu'elle l'ait demandé
        # ou que la personne en ait déjà parlé
        s = replace(s, asked_day=s.asked_day.set(person, cx.local(at).date().toordinal()))
    return replace(s, contacts=s.contacts.set(person, ct))


def _kept_left(left: FrozenDict[str, int]) -> FrozenDict[str, int]:
    if len(left) <= LEFT_KEPT:
        return left
    return FrozenDict(sorted(left.items(), key=lambda kv: (kv[1], kv[0]))[-LEFT_KEPT:])


@SOCIAL.reducer(presence_c.CONNECTED)
def _connected(s: SocialState, e, cx) -> SocialState:
    links = s.links.set(e.data.connection, e.data.handle)
    if len(links) > LINKS_KEPT:  # des connexions jamais fermées (un transport qui ne le dit pas) : on les oublie
        links = FrozenDict(sorted(links.items())[-LINKS_KEPT:])
    return replace(s, links=links)


@SOCIAL.reducer(presence_c.DISCONNECTED)
def _disconnected(s: SocialState, e, cx) -> SocialState:
    """Une connexion se ferme : quand c'était la dernière de l'adresse, elle est partie à cet instant."""
    handle = s.links.get(e.data.connection)
    if handle is None:
        return s
    links = s.links.delete(e.data.connection)
    if handle in links.values():
        return replace(s, links=links)  # encore là par un autre écran
    return replace(s, links=links, left=_kept_left(s.left.set(handle, e.at)))


@SOCIAL.reducer(BOOT)
def _rebooted(s: SocialState, e, cx) -> SocialState:
    """Elle redémarre : les connexions d'avant sont tombées avec elle (sans un mot, si elle s'est arrêtée
    brutalement). Qui était là ne l'a pas quittée : il est compté parti à l'instant où elle revient, si bien que
    son écran qui se reconnecte n'est pas une arrivée."""
    if not s.links:
        return s
    left = s.left
    for handle in sorted(set(s.links.values())):
        left = left.set(handle, e.at)
    return replace(s, links=FrozenDict(), left=_kept_left(left))


@SOCIAL.reducer(memory_c.REMEMBERED, memory_c.BELIEVED)
def _mentioned(s: SocialState, e, cx) -> SocialState:
    mentions = s.mentions
    for person in e.data.about:
        mentions = mentions.set(person, mentions.get(person, 0) + 1)
    return replace(s, mentions=mentions)


@SOCIAL.reducer(memory_c.REMEMBERED, memory_c.BELIEVED, memory_c.EVENT_NOTED, memory_c.REINFORCED,
                memory_c.ATTESTED, memory_c.JOINED, memory_c.RETRACTED, memory_c.CONFRONTED, memory_c.UNSEALED,
                reads=[identity_c.PERSON])
def _knit(s: SocialState, e, cx) -> SocialState:
    """Liens explicitement déclarés, orientés et sourcés. Une cooccurrence ne crée aucun lien. Un témoignage de plus
    (``memory.attested``) ajoute le lien tel que ce témoin l'a dit ; une discrétion demandée rend secret ce qu'en a
    dit qui la demande (tout, quand c'est la personne concernée) ; une croyance jointe la nuit passe ses liens à la
    gardée (ADR 0080) ; une croyance démentie, ou écartée la nuit par une plus sûre, perd les siens (ADR 0357) ; un
    secret levé rouvre les siens (ADR 0385)."""
    d = e.data
    relations = s.relations
    if e.type.name == memory_c.UNSEALED.name:
        for subject, edges in relations.items():
            if any(v.item in d.items and v.secret for v in edges.values()):
                relations = relations.set(subject, FrozenDict(
                    (k, replace(v, secret=False) if v.item in d.items else v) for k, v in edges.items()))
        return s if relations is s.relations else replace(s, relations=relations)
    if e.type.name in (memory_c.RETRACTED.name, memory_c.CONFRONTED.name):
        gone = set(c.untied(e.type.name, d, e.seq))
        for subject, edges in relations.items():
            remaining = FrozenDict((k, v) for k, v in edges.items() if v.item not in gone)
            if len(remaining) != len(edges):
                relations = relations.set(subject, remaining) if remaining else relations.delete(subject)
        return s if relations is s.relations else replace(s, relations=relations)
    if e.type.name == memory_c.JOINED.name:
        for keep, drop in d.pairs:
            relations = FrozenDict((subject, FrozenDict((k, replace(v, item=keep) if v.item == drop else v)
                                                        for k, v in edges.items()))
                                   for subject, edges in relations.items())
        return replace(s, relations=relation_cache(relations))
    if e.type.name == memory_c.ATTESTED.name and memory_c.closes(d):
        closed = set(d.told_by)
        for subject, edges in relations.items():
            if any(v.item == d.item and not v.secret and (d.everyone or set(v.told_by) & closed)
                   for v in edges.values()):
                relations = relations.set(subject, FrozenDict(
                    (k, replace(v, secret=True) if v.item == d.item and (d.everyone or set(v.told_by) & closed)
                     else v) for k, v in edges.items()))
    replaced = getattr(d, "replaces", None)
    if replaced is not None:
        for subject, edges in relations.items():
            remaining = FrozenDict((k, v) for k, v in edges.items() if v.item != replaced)
            if len(remaining) != len(edges):
                relations = relations.set(subject, remaining) if remaining else relations.delete(subject)
    if e.type.name == memory_c.REINFORCED.name and memory_c.closes(d):
        # la croyance d'où vient le lien devient un secret : un lien secret n'ouvre plus rien (``_ties``)
        for subject, edges in relations.items():
            if any(v.item == d.item and not v.secret for v in edges.values()):
                relations = relations.set(subject, FrozenDict(
                    (k, replace(v, secret=True) if v.item == d.item else v) for k, v in edges.items()))
    for relation in getattr(d, "relations", ()):
        subject, other = relation.subject, relation.other
        if subject == other or not is_identifiable(subject) or not is_identifiable(other):
            continue
        status = "uncertain" if getattr(d, "knowledge_kind", "claim") == "hypothesis" else relation.status
        subjects = tuple(sorted({*d.about, *([d.holder] if getattr(d, "holder", None) else [])}))
        # la croyance d'où vient le lien : celle qu'un témoignage redit, ou celle qui naît
        item = d.item if e.type.name == memory_c.ATTESTED.name else e.seq
        edge = KnownRelation(other, relation.kind, status, item, e.at,
                             tuple(d.told_by), tuple(d.sources), d.secret, subjects)
        key = c.relation_key(other, relation.kind, d.told_by)
        mine = relations.get(subject) or FrozenDict()
        relations = relations.delete(subject).set(subject, mine.delete(key).set(key, edge))
    return replace(s, relations=relation_cache(relations))


@SOCIAL.reducer(c.RELATIONS_RECALLED)
def _relations_recalled(s: SocialState, e, cx) -> SocialState:
    relations = s.relations
    for subject, key, edge in e.data.edges:
        mine = relations.get(subject) or FrozenDict()
        relations = relations.delete(subject).set(subject, mine.delete(key).set(key, edge))
    return replace(s, relations=relation_cache(relations, frozenset((subject, key) for subject, key, _ in e.data.edges)))


def _without_person(s: SocialState, subject: str, *, link_too: bool) -> SocialState:
    """Ce qu'on a appris d'elle s'en va : ses liens dans le graphe, le compte de ce que la mémoire en tient. Avec
    ``link_too`` (une inconnue de passage qui expire), son lien aussi — contact, salutations, profil, proximité
    déclarée, ce qu'on a remarqué — ; à l'oubli d'une personne qui a un compte, le lien reste (sa proximité, son
    rythme), son profil se montre oublié (audit du 2026-10-26)."""
    relations = FrozenDict((who, FrozenDict((key, edge) for key, edge in edges.items()
                                           if subject not in (edge.other, *edge.about, *edge.told_by)))
                           for who, edges in s.relations.items() if who != subject)

    def drop(k: object) -> bool:
        return key_concerns(k, subject)

    s = replace(s, relations=FrozenDict((who, edges) for who, edges in relations.items() if edges),
                mentions=s.mentions.without(drop), histories=s.histories.without(drop),
                comparisons=s.comparisons.without(drop), choices=s.choices.without(drop))
    if not link_too:
        return s
    return replace(s, contacts=s.contacts.without(drop), greeted=s.greeted.without(drop),
                   profiles=s.profiles.without(drop), declared=s.declared.without(drop),
                   noticed=s.noticed.without(drop), rekindled=s.rekindled.without(drop),
                   felt_levels=s.felt_levels.without(drop), asked_day=s.asked_day.without(drop))


@SOCIAL.reducer(SUBJECT_FORGOTTEN)
def _forget_relations(s: SocialState, e, cx) -> SocialState:
    return _without_person(s, e.data.subject, link_too=False)


@SOCIAL.reducer(identity_c.EXPIRED)
def _stranger_expired(s: SocialState, e, cx) -> SocialState:
    return _without_person(s, e.data.person, link_too=True)


@SOCIAL.reducer(c.PROFILE_REVISED)
def _profiled(s: SocialState, e, cx) -> SocialState:
    d = e.data
    profile = Profile(summary_ref=d.summary.ref or "", tone=d.legacy_tone, interests=tuple(d.legacy_interests),
                      sensitive=tuple(d.legacy_sensitive), revised_at=e.at, upto=d.upto,
                      mentions_at=s.mentions.get(d.person, 0), tone_ref=d.tone.ref or "" if d.tone else "",
                      interests_ref=d.interests.ref or "" if d.interests else "",
                      sensitive_ref=d.sensitive.ref or "" if d.sensitive else "", sources=tuple(d.sources),
                      recurring_ref=d.recurring.ref or "" if d.recurring else "",
                      recurring_sources=tuple(tuple(src) for src in d.recurring_sources))
    return replace(s, profiles=s.profiles.set(d.person, profile))


@SOCIAL.reducer(*memory_c.WITHDRAWING)
def _portrait_sources(s: SocialState, e, cx) -> SocialState:
    """Un portrait suit ce qu'il reprenait (ADR 0082) : un élément devenu secret, ou une confidence (un sujet délicat,
    ADR 0099), le fait taire tout de suite (il se réécrit sans lui) ; remplacé, contesté, il se réécrit sans recopier
    l'ancien."""
    gone = memory_c.withdrawals(e.type.name, e.data, e.seq)
    changed = {w.item for w in gone
               if w.reason in (*memory_c.PRIVATE_REASONS, memory_c.SUPERSEDED, memory_c.CONTESTED)}
    private = {w.item for w in gone if w.reason in memory_c.PRIVATE_REASONS}
    if not changed:
        return s
    profiles = s.profiles
    for person, pr in s.profiles.items():
        hit = set(pr.sources) & changed
        if hit:
            profiles = profiles.set(person, replace(pr, stale=True, masked=pr.masked or bool(hit & private)))
    return s if profiles is s.profiles else replace(s, profiles=profiles)


@SOCIAL.reducer(c.CLOSENESS_SET)
def _declared(s: SocialState, e, cx) -> SocialState:
    d = e.data
    if d.closeness not in c.CLOSENESS_LEVELS:
        return replace(s, declared=s.declared.delete(d.person))
    return replace(s, declared=s.declared.set(d.person, d.closeness))


@SOCIAL.reducer(c.ONE_SIDED)
def _noticed(s: SocialState, e, cx) -> SocialState:
    about = e.data.about
    return replace(s, noticed=s.noticed.set(about[0], e.at)) if about else s


def _felt(s: SocialState, person: str, level: str, at: int) -> SocialState:
    s = replace(s, bonds_since=s.bonds_since or at)
    if not person or level not in c.CLOSENESS_LEVELS:
        return s
    return replace(s, felt_levels=s.felt_levels.set(person, (level, at)))


@SOCIAL.reducer(c.BOND_SHIFTED)
def _shifted(s: SocialState, e, cx) -> SocialState:
    """Un lien qui a changé de cran, remarqué : c'est ce cran qu'elle ressent désormais."""
    return _felt(s, e.data.person, e.data.after, e.at)


@SOCIAL.reducer(c.BOND_NOTED)
def _bond_noted(s: SocialState, e, cx) -> SocialState:
    """Un cran tenu pour acquis sans le vivre (la mise en service, une proximité fixée, le plancher d'une
    propriétaire) : c'est de lui que se mesurera le prochain changement."""
    return _felt(s, e.data.person, e.data.level, e.at)


# ── Lectures ──────────────────────────────────────────────────────────────


def grudging(hostility: float, p: SocialParams) -> bool:
    """Une rancune : une hostilité **installée** qui atteint le seuil. Sans
    hostilité du tout, il n'y a rien à garder contre personne — même un seuil
    à zéro (une surcharge passée, un réglage extrême) ne coupe pas les ponts
    avec tout le monde."""
    return hostility > 0.0 and hostility >= p.grudge


def estranged(hostility: float, p: SocialParams, settled: bool = False) -> bool:
    """Une rancune qui empêche l'amitié : le seuil ordinaire pour une amitié
    naissante ; une rancune plus lourde pour défaire une amitié installée (une
    dispute ne suffit pas)."""
    return hostility > 0.0 and hostility >= (p.grudge_demote if settled else p.grudge)


#: les critères d'un niveau de proximité (``Criterion.key``)
DAYS, MESSAGES, HISTORY, REGARD, BOND, GRUDGE = "days", "messages", "history", "regard", "bond", "grudge"


@dataclass(frozen=True, slots=True)
class Criterion:
    """Un critère d'un niveau de proximité, tel que le calcul l'a lu : la valeur, le seuil, s'il est tenu.
    ``either`` : il suffit à la place du critère précédent (« ou »). L'hostilité (``GRUDGE``) se tient sous son
    seuil ; les autres, au seuil ou au-dessus."""

    key: str
    value: float
    threshold: float
    held: bool
    either: bool = False


@dataclass(frozen=True, slots=True)
class LevelTrace:
    """Le rang qu'atteint une histoire (``days`` jours de contact, ``messages`` messages reçus), et les critères de
    chaque niveau, par rang (une inconnue n'en a aucun) : le rang est le plus haut dont les critères tiennent."""

    rank: int
    days: int
    messages: int
    criteria: tuple[tuple[Criterion, ...], ...]


def _holds(criteria: tuple[Criterion, ...]) -> bool:
    """Tous les critères, chacun ou celui qui suffit à sa place (``either``)."""
    groups: list[bool] = []
    for cr in criteria:
        if cr.either and groups:
            groups[-1] = groups[-1] or cr.held
        else:
            groups.append(cr.held)
    return all(groups)


def _friendly(hostility: float, p: SocialParams, settled: bool) -> Criterion:
    """Sans rancune (``estranged``) : sous le seuil ordinaire, ou sous celui, plus lourd, d'une amitié installée."""
    return Criterion(GRUDGE, hostility, p.grudge_demote if settled else p.grudge, not estranged(hostility, p, settled))


def _level(days: int, messages: int, history: int, regard: float, p: SocialParams, friendly: Criterion,
           bond: float = 0.0) -> LevelTrace:
    # l'attachement suffisant : plus modeste après une longue histoire, jamais nul (il en faut un)
    bar = min(p.close_bond, p.close_long_bond) if days >= p.close_long_days else p.close_bond
    criteria = (
        (),
        (Criterion(DAYS, days, p.acquaintance_days, days >= p.acquaintance_days),
         Criterion(MESSAGES, messages, p.acquaintance_messages, messages >= p.acquaintance_messages, either=True)),
        (friendly, Criterion(DAYS, days, p.friend_days, days >= p.friend_days),
         Criterion(MESSAGES, messages, p.friend_messages, messages >= p.friend_messages)),
        (friendly, Criterion(DAYS, days, p.close_days, days >= p.close_days),
         Criterion(MESSAGES, messages, p.close_messages, messages >= p.close_messages),
         Criterion(HISTORY, history, p.close_history_days, history >= p.close_history_days),
         Criterion(REGARD, regard, p.close_regard, regard >= p.close_regard),
         Criterion(BOND, bond, bar, bond > 0.0 and bond >= bar, either=True)),
    )
    rank = max(i for i, level in enumerate(criteria) if _holds(level))
    return LevelTrace(rank, days, messages, criteria)


def _counts(ct: Contact) -> tuple[int, ...]:
    if len(ct.counts) == len(ct.days):
        return ct.counts
    base, extra = divmod(ct.inbound, len(ct.days))  # sans décompte par jour : les messages répartis également
    return tuple(base + (1 if i < extra else 0) for i in range(len(ct.days)))


def span(ct: Contact) -> int:
    """Le temps vécu ensemble, en jours : de leur premier à leur dernier jour de contact — jamais le calendrier
    (une absence ne rend pas leur histoire plus longue)."""
    return ct.days[-1] - (ct.first_day or ct.days[0]) if ct.days else 0


def known(ct: Contact | None, regard: float, p: SocialParams, hostility: float = 0.0, bond: float = 0.0) -> str:
    """Ce qu'elles ont été l'une pour l'autre, sur toute leur histoire (sans le silence ni la fenêtre)."""
    if ct is None or not ct.days:
        return c.STRANGER
    total = max(ct.total_days, len(ct.days))
    friendly = _friendly(hostility, p, total >= p.friendship_settled_days)
    return c.CLOSENESS_LEVELS[_level(total, ct.inbound, span(ct), regard, p, friendly, bond).rank]


@dataclass(frozen=True, slots=True)
class ClosenessTrace:
    """Pourquoi ce niveau : le calcul de la proximité pas à pas (``lived``, puis le fait ``CLOSENESS``). Le niveau
    est celui de la trace — le fait le rend, la console l'explique : l'un ne peut pas contredire l'autre."""

    level: str
    #: fixée par un opérateur : elle l'emporte, rien d'autre n'est calculé
    declared: bool = False
    #: sur la fenêtre glissante (ce que le calcul lit) et sur toute leur histoire (d'où vient le plancher)
    window: LevelTrace | None = None
    everything: LevelTrace | None = None
    #: le temps vécu ensemble ; les jours depuis leur dernier jour de contact ; le rythme qu'elles avaient ; le
    #: silence qui fait perdre un cran, et s'il est atteint
    history: int = 0
    silent: int = 0
    rhythm_days: float = 0.0
    silence_bar: float = 0.0
    lost: bool = False
    #: le plancher d'histoire (un rang) ; une amitié courte que son silence a dépassée (connaissance au plus)
    floor: int = 0
    short: bool = False
    #: le niveau vécu, avant le plancher de la propriétaire ; l'hostilité lue
    lived_level: str = c.STRANGER
    hostility: float = 0.0
    #: l'affect a été lu (pas pour qui n'a pas l'histoire d'une amie : il n'y changerait rien)
    affect: bool = True
    #: une propriétaire sous son plancher (``owner_floored`` a tranché)
    owner: bool = False


def lived_trace(ct: Contact | None, regard: float, p: SocialParams, hostility: float = 0.0,
                now_day: int | None = None, bond: float = 0.0) -> ClosenessTrace:
    """``lived``, pas à pas."""
    if ct is None or not ct.days:
        return ClosenessTrace(c.STRANGER, hostility=hostility)
    last = ct.days[-1]
    today = last if now_day is None else max(now_day, last)
    total = max(ct.total_days, len(ct.days))
    friendly = _friendly(hostility, p, total >= p.friendship_settled_days)
    history = span(ct)
    everything = _level(total, ct.inbound, history, regard, p, friendly, bond)
    recent = [(day, n) for day, n in zip(ct.days, _counts(ct), strict=True) if today - day < p.closeness_window_days]
    window = _level(len(recent), sum(n for _d, n in recent), history, regard, p, friendly, bond)
    rhythm_days, _measured = rhythm(ct, last, c.CLOSENESS_LEVELS[everything.rank], p)  # le rythme qu'elles avaient
    silent = today - last
    bar = max(p.closeness_silence_min_days, p.closeness_silence_factor * rhythm_days)
    lost = silent >= bar
    floor = everything.rank - 1
    short = silent > history and total < p.lasting_days
    if short:
        floor = min(floor, _RANK[c.ACQUAINTANCE])  # une amitié plus courte que son silence
    level = c.CLOSENESS_LEVELS[max(_RANK[c.STRANGER], window.rank - (1 if lost else 0), floor)]
    return ClosenessTrace(level, window=window, everything=everything, history=history, silent=silent,
                          rhythm_days=rhythm_days, silence_bar=bar, lost=lost, floor=floor, short=short,
                          lived_level=level, hostility=hostility)


def lived(ct: Contact | None, regard: float, p: SocialParams, hostility: float = 0.0,
          now_day: int | None = None, bond: float = 0.0) -> str:
    """Ce que leur histoire a fait d'elles : on devient amies en passant du
    temps ensemble, sans rancune — pas en le disant (ni parce qu'un modèle
    l'a jugé) ; proches, avec de la chaleur installée ou de l'attachement (un
    attachement plus modeste suffit à une longue histoire : le temps approfondit,
    il ne crée pas — l'assiduité seule ne fait pas une intimité), et un mois
    d'histoire **vécue** au moins (dix soirées chaleureuses d'affilée font une
    amie à qui elle tient, pas encore une proche ; dix jours de silence n'y
    ajoutent rien).

    Ce qui compte, c'est leur histoire **récente** (une fenêtre glissante) ;
    un long silence (plusieurs fois son rythme) la fait descendre d'un cran ;
    une longue amitié (``lasting_days``) ne la laisse jamais tomber plus d'un
    cran sous ce qu'elle a été — une amitié courte que le silence a dépassée
    (il dure plus que toute leur histoire) redevient une connaissance. Une
    dispute ne défait pas une amitié : seule une rancune lourde
    (``grudge_demote``) le fait (ADR 0058). Le calcul pas à pas : ``lived_trace``."""
    return lived_trace(ct, regard, p, hostility, now_day, bond).level


#: au plus l'amitié d'office : « proche » se vit
_OWNER_FLOORS = (c.STRANGER, c.ACQUAINTANCE, c.FRIEND)


def owner_floored(level: str, p: SocialParams, hostility: float = 0.0) -> str:
    """Sa propriétaire reconnue : au moins ``owner_floor`` (une amitié d'office
    au plus), sauf rancune lourde — celle qui défait une amitié installée."""
    floor = p.owner_floor if p.owner_floor in _OWNER_FLOORS else c.STRANGER
    if estranged(hostility, p, settled=True) or _RANK.get(level, 0) >= _RANK[floor]:
        return level
    return floor


def closeness(s: SocialState, person: str, regard: float, p: SocialParams, hostility: float = 0.0,
              now_day: int | None = None, bond: float = 0.0) -> str:
    """Déclarée par un opérateur, sinon vécue."""
    declared = s.declared.get(person)
    return declared if declared is not None else lived(s.contacts.get(person), regard, p, hostility, now_day, bond)


def rhythm(ct: Contact, now_day: int, level: str, p: SocialParams) -> tuple[float, bool]:
    """L'écart habituel entre deux jours de contact : mesuré sur leur
    histoire récente, sinon un repli selon la proximité."""
    recent = [d for d in ct.days if now_day - d <= p.rhythm_window_days]
    gaps = [b - a for a, b in zip(recent, recent[1:], strict=False)]
    if len(gaps) >= p.rhythm_min_gaps:
        value = float(statistics.median(gaps))
        return max(p.rhythm_min_days, min(p.rhythm_max_days, value)), True
    fallback = {c.CLOSE: p.fallback_close_days, c.FRIEND: p.fallback_friend_days}.get(level, p.fallback_other_days)
    return fallback, False


def reciprocity(ct: Contact, p: SocialParams) -> tuple[int, int, bool]:
    """(ouvertes par elle, par la personne, presque toujours elle ?)"""
    her = sum(1 for _d, who in ct.starts if who == HER)
    them = sum(1 for _d, who in ct.starts if who == THEM)
    total = her + them
    return her, them, total >= p.reciprocity_min_starts and her / total >= p.one_sided_share


def _union(parts: list[Contact]) -> Contact:
    """Une histoire vécue sous plusieurs adresses d'une même personne, réunie : ses jours de contact (et les
    messages de chacun), ses premiers et derniers échanges, qui a ouvert leurs conversations."""
    if len(parts) == 1:
        return parts[0]
    per_day: dict[int, int] = {}
    for ct in parts:
        for day, n in zip(ct.days, _counts(ct), strict=True):
            per_day[day] = per_day.get(day, 0) + n
    days = sorted(per_day)[-KEEP_DAYS:]
    shared = sum(len(ct.days) for ct in parts) - len(per_day)  # des jours vécus sous deux adresses à la fois
    last_in = max(ct.last_in for ct in parts)
    latest = max(parts, key=lambda ct: (ct.last_activity, ct.last_in, ct.since, ct.previous))
    return Contact(
        days=tuple(days), counts=tuple(per_day[d] for d in days), inbound=sum(ct.inbound for ct in parts),
        first_in=min((ct.first_in for ct in parts if ct.first_in), default=0), last_in=last_in,
        last_out=max(ct.last_out for ct in parts),
        # ses initiatives restées sans réponse depuis le dernier message de la personne, par quelque adresse
        unanswered=sum(ct.unanswered for ct in parts if ct.last_out > last_in),
        total_days=sum(max(ct.total_days, len(ct.days)) for ct in parts) - shared,
        first_day=min((ct.first_day or ct.days[0] for ct in parts if ct.days), default=0),
        last_activity=latest.last_activity, since=latest.since, previous=latest.previous,
        starts=tuple(sorted({st for ct in parts for st in ct.starts}))[-STARTS_KEPT:],
    )


def contact_of(s: SocialState, person: str, handles: Any) -> Contact | None:
    """Leur histoire, sous toutes les adresses de la personne (``identity.HANDLES``)."""
    parts = [s.contacts[k] for k in sorted({person, *handles}) if k in s.contacts]
    return _union(parts) if parts else None


def felt_of(s: SocialState, person: str, handles: Any) -> tuple[str, int] | None:
    """Le dernier cran de ce lien qu'elle a ressenti, et quand — sous toutes les adresses de la personne (le plus
    récent : une adresse reliée apporte son histoire) ; ``None`` : jamais relevé."""
    found = [(s.felt_levels[k][1], k) for k in sorted({person, *handles}) if k in s.felt_levels]
    return s.felt_levels[max(found)[1]] if found else None


def gathered(s: SocialState, person: str, handles: Any) -> SocialState:
    """La tranche vue depuis une personne : ce qu'elle a vécu sous ses autres adresses — reliées depuis à elle, par
    un opérateur ou un recoupement — se réunit sous sa clé. Les réducteurs rangent l'histoire sous la personne que
    l'adresse désignait au moment de l'événement ; une liaison ne la déplace pas, la lecture la rassemble (délier
    rend à chaque adresse la sienne). Sans autre adresse vécue, la tranche telle quelle."""
    others = sorted(k for k in set(handles) - {person}
                    if k in s.contacts or k in s.greeted or k in s.rekindled or k in s.noticed or k in s.felt_levels)
    if not others:
        return s

    def latest(d: FrozenDict[str, int]) -> FrozenDict[str, int]:
        at = max((d[k] for k in (person, *others) if k in d), default=None)
        return d if at is None else d.set(person, at)

    ct = contact_of(s, person, others)
    contacts = s.contacts if ct is None else s.contacts.set(person, ct)
    felt = felt_of(s, person, others)
    felt_levels = s.felt_levels if felt is None else s.felt_levels.set(person, felt)
    return replace(s, contacts=contacts, greeted=latest(s.greeted), rekindled=latest(s.rekindled),
                   noticed=latest(s.noticed), felt_levels=felt_levels)


def contact_reading(s: SocialState, person: str, now: int, now_day: int, level: str,
                    p: SocialParams) -> c.ContactReading:
    ct = s.contacts.get(person) or Contact()
    days, measured = rhythm(ct, now_day, level, p)
    usual = rhythm(ct, ct.days[-1], level, p)[0] if ct.days else days
    ratio = (now - ct.last_in) / (days * DAY) if ct.last_in else 0.0
    her, them, one_sided = reciprocity(ct, p)
    return c.ContactReading(person, max(ct.total_days, len(ct.days)), ct.inbound, ct.first_in, ct.last_in,
                            ct.last_out, days, measured, ct.unanswered, max(0.0, ratio), previous=ct.previous,
                            since=ct.since, her_starts=her, their_starts=them, one_sided=one_sided, usual_days=usual)


def _could_be_friends(ct: Contact, p: SocialParams) -> bool:
    """Assez d'histoire pour avoir pu être une amie (jours de contact et messages) : en deçà, une connaissance au
    plus, quoi que l'affect en dise — la proximité ne dépasse jamais ce que l'histoire permet."""
    return max(ct.total_days, len(ct.days)) >= p.friend_days and ct.inbound >= p.friend_messages


def _could_be_acquainted(ct: Contact, p: SocialParams) -> bool:
    """Assez d'histoire pour avoir pu être une connaissance (jours de contact, ou messages) : en deçà, une inconnue."""
    return max(ct.total_days, len(ct.days)) >= p.acquaintance_days or ct.inbound >= p.acquaintance_messages


def closeness_trace(s: SocialState, person: str, p: SocialParams, today: int,
                    get: Callable[[Any], Any]) -> ClosenessTrace:
    """Déclarée, sinon vécue ; le plancher d'une propriétaire — pas à pas. ``get`` lit les faits (``cx.facts.get``
    pour le fait, ``frame.get`` pour la console). Ce qui coûte (l'affect, la propriété) ne se lit que quand ça peut
    changer quelque chose : une inconnue sans histoire n'a ni chaleur ni rancune à peser."""
    declared = s.declared.get(person)
    if declared is not None:
        return ClosenessTrace(declared, declared=True)
    ct = contact_of(s, person, get(identity_c.HANDLES(person)))  # une adresse reliée apporte son histoire
    floor = p.owner_floor if p.owner_floor in _OWNER_FLOORS else c.STRANGER
    if ct is None or not ct.days or not _could_be_friends(ct, p):
        # une connaissance au plus : ni la chaleur, ni l'attachement, ni la rancune n'y changent rien
        trace = replace(lived_trace(ct, 0.0, p, 0.0, today), affect=False)
        if _RANK[trace.level] >= _RANK[floor] or not get(identity_c.IS_OWNER(person)):
            return trace
        hostility = get(affect_c.HOSTILITY(person))
        return replace(trace, level=owner_floored(trace.level, p, hostility), hostility=hostility, owner=True)
    hostility = get(affect_c.HOSTILITY(person))
    trace = lived_trace(ct, get(affect_c.REGARD(person)), p, hostility, today, get(affect_c.BOND(person)))
    if _RANK[trace.level] < _RANK[floor] and get(identity_c.IS_OWNER(person)):
        return replace(trace, level=owner_floored(trace.level, p, hostility), owner=True)
    return trace


@SOCIAL.fact(c.CLOSENESS, reads=[affect_c.REGARD, affect_c.HOSTILITY, affect_c.BOND, identity_c.IS_OWNER,
                                  identity_c.HANDLES])
def _closeness(s: SocialState, cx, person: str) -> str:
    """Déclarée, sinon vécue ; le plancher d'une propriétaire (``closeness_trace``, que la console déroule)."""
    return closeness_trace(s, person, params(cx.params), cx.local(cx.now).date().toordinal(), cx.facts.get).level


@SOCIAL.fact(c.CONTACT, reads=[c.CLOSENESS, identity_c.HANDLES])
def _contact(s: SocialState, cx, person: str) -> c.ContactReading:
    return contact_reading(gathered(s, person, cx.facts.get(identity_c.HANDLES(person))), person, cx.now, cx.local(cx.now).date().toordinal(), cx.facts.get(c.CLOSENESS(person)),
                           params(cx.params))


@SOCIAL.fact(c.CIRCLE, reads=[identity_c.OWNERS, identity_c.PERSON])
def _circle(s: SocialState, cx) -> tuple[str, ...]:
    """Celles qui sont — ou ont pu être — des amies ou des proches : un tri bon marché, sans affect ni calcul de
    proximité, pour que ce qui ne regarde que les amies ne pèse pas le prix de toutes les inconnues de passage
    (une amie a eu assez de jours de contact et de messages ; une proximité déclarée ; une propriétaire, amie
    d'office). Toute amie ou proche d'aujourd'hui en est (``CLOSENESS`` ne dépasse jamais l'histoire). Des
    personnes telles qu'elles valent maintenant : une adresse reliée depuis à quelqu'un n'y figure plus pour
    elle-même, son histoire compte pour la personne (elle ne lui manque pas pendant qu'elle écrit par une autre)."""
    p = params(cx.params)

    def person_of(key: str) -> str:
        return cx.facts.get(identity_c.PERSON(key)) or key

    out = {person_of(person) for person, level in s.declared.items() if level in (c.FRIEND, c.CLOSE)}
    lived_by: dict[str, list[Contact]] = {}
    for key, ct in sorted(s.contacts.items()):
        lived_by.setdefault(person_of(key), []).append(ct)
    out |= {person for person, parts in lived_by.items()
            if person not in s.declared and _could_be_friends(_union(parts), p)}
    if p.owner_floor == c.FRIEND:
        out |= {o for o in cx.facts.get(identity_c.OWNERS) if o not in s.declared}
    return tuple(sorted(out))


@SOCIAL.fact(c.KNOWN, reads=[identity_c.OWNERS, identity_c.PERSON])
def _known(s: SocialState, cx) -> tuple[str, ...]:
    """Celles qui sont — ou ont pu être — au moins des connaissances (ADR 0150) : le tri de ``CIRCLE``, un cran plus
    bas — assez de jours de contact ou de messages pour une connaissance, une proximité déclarée au-dessus de
    l'inconnue, une propriétaire au plancher d'une connaissance ou plus. Toute connaissance, amie ou proche
    d'aujourd'hui en est."""
    p = params(cx.params)

    def person_of(key: str) -> str:
        return cx.facts.get(identity_c.PERSON(key)) or key

    out = {person_of(person) for person, level in s.declared.items() if level != c.STRANGER}
    lived_by: dict[str, list[Contact]] = {}
    for key, ct in sorted(s.contacts.items()):
        lived_by.setdefault(person_of(key), []).append(ct)
    out |= {person for person, parts in lived_by.items()
            if person not in s.declared and _could_be_acquainted(_union(parts), p)}
    if p.owner_floor != c.STRANGER:
        out |= {o for o in cx.facts.get(identity_c.OWNERS) if o not in s.declared}
    return tuple(sorted(out))


def been_friends(s: SocialState, person: str, p: SocialParams, hostility: float, owner: bool) -> bool:
    """A-t-elle été une amie (ou une proche) — sur toute leur histoire, pas seulement aujourd'hui ? Une amitié
    qu'une rancune lourde a défaite, non."""
    declared = s.declared.get(person)
    if declared is not None:
        return declared in (c.FRIEND, c.CLOSE)
    if _RANK[known(s.contacts.get(person), 0.0, p, hostility)] >= _RANK[c.FRIEND]:
        return True
    return owner and p.owner_floor == c.FRIEND and not estranged(hostility, p, settled=True)


@SOCIAL.fact(c.TIES, reads=[identity_c.PERSON])
def _ties(s: SocialState, cx, person: str) -> tuple[str, ...]:
    """Les personnes avec qui elle a un lien (ADR 0058), telles qu'elles valent maintenant : une adresse reliée
    depuis à quelqu'un, un nom qu'un opérateur a relié à une personne parlent pour elle."""
    out: set[str] = set()
    for key, edges in s.relations.items():
        subject = cx.facts.get(identity_c.PERSON(key)) or key
        for edge in edges.values():
            tellers = {cx.facts.get(identity_c.PERSON(k)) or k for k in edge.told_by}
            other = cx.facts.get(identity_c.PERSON(edge.other)) or edge.other
            # Alice nomme Bob comme son ami : Bob est dans l'entourage déclaré d'Alice.
            # Cela ne prouve pas que Bob lui accorde la même place.
            if (other == person and edge.status == "active" and edge.kind != "hostile" and not edge.secret
                    and subject in tellers and not subject.startswith("name:")):
                out.add(subject)
    out.discard(person)
    return tuple(sorted(out))


@SOCIAL.fact(c.SENSITIVE)
def _sensitive(s: SocialState, cx, person: str) -> tuple[str, ...]:
    profile = s.profiles.get(person)
    return tuple(fold(t) for t in profile.sensitive) if profile else ()


@SOCIAL.fact(c.DELICATE_PEOPLE)
def _delicate_people(s: SocialState, cx) -> tuple[str, ...]:
    return tuple(sorted(person for person, profile in s.profiles.items()
                        if profile.sensitive or profile.sensitive_ref))


@SOCIAL.fact(c.SENSITIVE_REF)
def _sensitive_ref(s: SocialState, cx, person: str) -> str:
    profile = s.profiles.get(person)
    return profile.sensitive_ref if profile else ""


@SOCIAL.fact(c.INTERESTS_REF)
def _interests_ref(s: SocialState, cx, person: str) -> str:
    profile = s.profiles.get(person)
    return profile.interests_ref if profile and not profile.masked else ""


@SOCIAL.fact(c.WEIGHT, reads=[identity_c.IS_OWNER, affect_c.IN_LOVE])
def _weight(s: SocialState, cx, person: str) -> float:
    """Sa propriétaire plus que tout autre (``owner_weight``) ; qui elle aime, davantage encore (``love_weight``,
    ADR 0363). L'amour se lit chez l'affect, qui ne le tire jamais de ce poids : pas de boucle."""
    p = params(cx.params)
    base = p.owner_weight if cx.facts.get(identity_c.IS_OWNER(person)) else 1.0
    return base * (1.0 + p.love_weight * cx.facts.get(affect_c.IN_LOVE(person)))


@SOCIAL.fact(c.MISSED, reads=[c.CIRCLE, c.CONTACT, c.WEIGHT, affect_c.HOSTILITY, identity_c.IS_OWNER,
                              identity_c.HANDLES])
def _missed(s: SocialState, cx) -> tuple[tuple[str, float], ...]:
    """Celles qui lui manquent : des amies ou des proches — d'aujourd'hui ou d'avant, une amie partie sans plus
    donner de nouvelles manque encore (ADR 0058) — dont le silence dépasse son seuil ; sa propriétaire, plus tôt
    (``WEIGHT``)."""
    p = params(cx.params)
    out = []
    for person in cx.facts.get(c.CIRCLE):
        if not is_identifiable(person) or person.startswith("name:"):
            continue
        view = gathered(s, person, cx.facts.get(identity_c.HANDLES(person)))
        if person not in view.contacts:
            continue
        ratio = cx.facts.get(c.CONTACT(person)).silence_ratio
        if ratio < p.recontact_factor / cx.facts.get(c.WEIGHT(person)):
            continue
        hostility = cx.facts.get(affect_c.HOSTILITY(person))
        if been_friends(view, person, p, hostility, bool(cx.facts.get(identity_c.IS_OWNER(person)))):
            out.append((person, round(ratio, 3)))
    return tuple(sorted(out, key=lambda x: (-x[1], x[0])))
