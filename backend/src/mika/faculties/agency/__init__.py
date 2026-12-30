"""``agency`` : combien elle prend la parole d'elle-même.

- Un plafond quotidien (politique, pas caractère), compté à ce qu'elle a
  **dit** : un silence, une panne, une initiative supplantée ne consomment
  rien (ADR 0033). Une abstention laisse seulement une courte hésitation.
- Une période réfractaire après chaque initiative dite : parler d'elle-même
  rend la suivante bien moins probable sur le moment, et ça s'efface
  (exponentiellement) — sans jamais l'interdire. Sa durée est tirée à l'acte
  (±15 %, enregistrée : le rejeu retombe sur la même) — un métronome se
  reconnaît.
- **Être ignorée l'espace** : chaque initiative restée sans réponse (d'affilée,
  toutes personnes) allonge la période réfractaire (×2,5, jusqu'à six
  heures) ; envers la personne même, chacune abaisse l'envie de recommencer.
  Envers quelqu'un qui ne répond pas : plus d'initiative ordinaire tant qu'il
  n'a pas écrit, sauf des relances — combien, son tempérament le dit, chacune
  après un délai tiré au sort (autour d'un jour) — qui prennent de ses
  nouvelles, puis rien ; des mois plus tard, une prise de nouvelles, une seule
  (``ONCE_MORE``, ADR 0058).
- **Se raviser** : un murmure « sans suite » (elle allait écrire à quelqu'un,
  puis non) arrête l'initiative qu'il précédait.
- La salutation et le rappel promis ne sont pas concernés — saluer
  quelqu'un qui arrive, tenir parole, ce n'est pas « prendre la parole » ;
  prévenir (un mail important, un projet confié qui bloque) n'est pas
  relancer, et être ignorée n'y change rien : seule la période réfractaire de
  base et le plafond du jour s'y appliquent. Ce qui est dû, ce qui prévient et
  ce qui salue est déclaré une fois, dans le contrat (``agency.OWED``,
  ``INFORMS``, ``GREETS``).
- **La consigne dit une raison** : la plus forte (d'après les preuves de la
  ligne choisie), et au plus une seconde, « et aussi » — on écrit pour une
  raison, pas pour toutes (HUM-10).
- **« J'allais justement t'écrire »** : quand le message de quelqu'un arrive
  pendant qu'une initiative ordinaire vers cette adresse est en cours (partie,
  pas seulement envisagée), la réponse qui suit le sait, et pour quoi — jusqu'à
  sa parole suivante vers elle. L'initiative supplantée, elle, ne part jamais
  après coup (ADR 0040).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict

from mika.contracts import affect as affect_c
from mika.contracts import agency as c
from mika.contracts import attention as attention_c
from mika.contracts import expression as expression_c
from mika.contracts import identity as identity_c
from mika.contracts import needs as needs_c
from mika.contracts import others as others_c
from mika.contracts import presence as presence_c
from mika.contracts import runtime as rt
from mika.contracts import social as social_c
from mika.kernel.arbitration import Anyone, Candidate, Modulation, RowView
from mika.kernel.builtin import SUBJECT_FORGOTTEN
from mika.kernel.clock import DAY, HOUR, MINUTE, local
from mika.kernel.faculty import Faculty, Zone
from mika.kernel.forms import Knob
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard
from mika.kernel.language import quoted
from mika.kernel.state import FrozenDict
from mika.vocab import affect as A
from mika.vocab.days import when_fr
from mika.vocab.episodes import Kind
from mika.vocab.people import is_identifiable, is_internal
from mika.vocab.phrasebook import family, phrase
from mika.vocab.temperament import Temperament, around, shift

KEEP = 32
#: au plus tant d'épisodes en cours retenus (corrélation → raisons, adresse visée, départ)
OPENINGS_KEPT = 16
#: une initiative partie depuis plus longtemps n'est plus « en cours » (son échéance est de quelques minutes) : une
#: ouverture jamais réglée — un arrêt brutal pendant qu'elle composait — ne croise pas un message des jours après
OPEN_FOR = 10 * MINUTE
#: un message qui a croisé une initiative vers sa personne, la réponse le sait au plus tant de temps après…
CROSSED_SPAN = 30 * MINUTE
#: … et pour tant d'adresses au plus
CROSSED_KEPT = 64
#: les fins d'une réponse qui règlent son tour : elle a parlé, ou choisi de se taire (une panne la fait reprendre)
SETTLED = frozenset({"done", "abstained"})
#: les fins d'épisode qui laissent une hésitation (une abstention, une panne) ; une initiative supplantée —
#: la personne a écrit entre-temps — n'en laisse pas : c'est la réponse qui parle
HESITANT = frozenset({"abstained", "failed", "timeout"})
#: au-delà de tant de fois sa durée, la période réfractaire ne pèse plus rien (e^-3 du recul initial)
REFRACTORY_SPAN = 3
#: ce qui la concerne, elle — prendre de ses nouvelles parce qu'on s'inquiète, lui demander comment s'est passé ce
#: qu'elle avait de prévu, revenir sur ce qui pèse entre vous, lui rendre ce qu'on a fait de ce qui la concernait —
#: et tout ce qui la prévient (``c.INFORMS``) : ça n'attend pas que son dernier message ait trouvé sa réponse (mais
#: une initiative restée sans réponse, si — sauf pour prévenir). Ce qui vient de Mika (l'envie de parler, son
#: humeur, le manque) attend. Déclaré dans le contrat (``c.FOR_THEM``) : ``social`` le lit aussi.
ABOUT_THEM = c.INFORMS | c.FOR_THEM
#: ce qui ne relance pas même quelqu'un qui ne répond plus : lui souhaiter son anniversaire le jour même (un vœu
#: n'attend pas de réponse, et ne pas le faire se remarque plus que de le faire), un mot doux à une proche le jour
#: où revient la date d'un deuil
NOT_A_NUDGE = frozenset({others_c.CELEBRATE, others_c.REMEMBRANCE})


class AgencyParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    daily_cap: Annotated[int, Knob(
        label="Initiatives par jour", group="Plafond", lo=0, hi=50,
        help="Au-delà, plus aucune initiative ordinaire ce jour-là (heure locale). Ne compte que ce qu'elle a "
             "réellement dit ; saluer quelqu'un qui arrive et dire un rappel promis n'en font pas partie.")] = 5
    refractory_us: Annotated[int, Knob(
        label="Période réfractaire", group="Période réfractaire", lo=0, hi=6 * HOUR,
        help="Après chaque initiative dite, le recul s'efface avec ce temps caractéristique (tiré à ± la gigue, "
             "allongé par les initiatives ignorées) ; jamais une interdiction.")] = 30 * MINUTE
    refractory_shift: Annotated[float, Knob(
        label="Recul juste après une initiative", group="Période réfractaire", lo=-20, hi=0, step=0.5,
        help="Recul (log-odds) juste après une initiative, qui s'efface exponentiellement (divisé par e à chaque "
             "période).")] = -8.0
    jitter: Annotated[float, Knob(
        label="Gigue de la période", group="Période réfractaire", lo=0, hi=0.5, step=0.01,
        help="La durée est tirée à ± cette part à chaque initiative (enregistrée : le rejeu retombe sur la "
             "même) — un métronome se reconnaît.")] = 0.15
    hesitation_us: Annotated[int, Knob(
        label="Hésitation", group="Période réfractaire", lo=0, hi=2 * HOUR,
        help="Après une initiative à laquelle elle a renoncé (un silence, un murmure sans suite) ou qui n'a pas "
             "pu partir (une panne), la suivante est moins probable pendant cette durée ; rien n'est "
             "consommé.")] = 10 * MINUTE
    hesitation_max_us: Annotated[int, Knob(
        label="Hésitation la plus longue", group="Période réfractaire", lo=0, hi=24 * HOUR,
        help="Envers la même personne, chaque hésitation d'affilée (un silence, une panne) dure le double de la "
             "précédente, jusqu'à cette durée ; elle repart de zéro quand elle a fini par lui écrire.")] = 6 * HOUR
    hesitation_shift: Annotated[float, Knob(
        label="Recul d'une hésitation", group="Période réfractaire", lo=-10, hi=0, step=0.5,
        help="Recul (log-odds) juste après une hésitation, qui s'efface linéairement.")] = -4.0
    renounce_hold_us: Annotated[int, Knob(
        label="Après s'être ravisée", group="Période réfractaire", lo=0, hi=12 * HOUR,
        help="Elle allait écrire à quelqu'un et s'est ravisée (un murmure sans suite) : pas d'initiative "
             "ordinaire vers cette personne pendant cette durée.")] = HOUR
    ignored_backoff: Annotated[float, Knob(
        label="Allongement par initiative ignorée", group="Initiatives ignorées", lo=1, hi=5, step=0.1,
        help="Chaque initiative restée sans réponse d'affilée (toutes personnes) multiplie la période "
             "réfractaire par ce facteur (jusqu'au maximum ci-dessous) : être ignorée l'espace.")] = 2.5
    max_refractory_us: Annotated[int, Knob(
        label="Période réfractaire maximale", group="Initiatives ignorées", lo=10 * MINUTE, hi=2 * DAY,
        help="La période réfractaire, allongée par les initiatives ignorées, ne dépasse jamais cette "
             "durée.")] = 6 * 3600 * 1_000_000
    ignored_shift: Annotated[float, Knob(
        label="Recul par initiative ignorée", group="Initiatives ignorées", lo=-10, hi=0, step=0.5,
        help="Recul (log-odds) par initiative restée sans réponse vers la même personne (trois au plus "
             "comptées), en plus de la période réfractaire.")] = -2.0
    # ne pas harceler : envers une personne qui ne répond pas
    quiet_after_reply_us: Annotated[int, Knob(
        label="Après un message resté sans réponse", group="Ne pas harceler", lo=0, hi=2 * DAY,
        help="Quand son dernier message à quelqu'un (une réponse, une salutation) est resté sans réponse, pas "
             "d'initiative ordinaire vers cette personne pendant cette durée.")] = 4 * HOUR
    live_wait_us: Annotated[int, Knob(
        label="Pendant une conversation", group="Ne pas harceler", lo=0, hi=HOUR,
        help="Son dernier message à quelqu'un attend sa réponse depuis moins que ça : la conversation est en "
             "cours, elle attend qu'il réponde avant de lancer autre chose — même ce qui le regarde (partager ce "
             "qu'elle a fini, prendre de ses nouvelles). Seul ce qui prévient passe.")] = 15 * MINUTE
    farewell_quiet_us: Annotated[int, Knob(
        label="Après un au revoir", group="Ne pas harceler", lo=0, hi=DAY,
        help="Quand la personne a clos la conversation (« bonne nuit », « je file »), pas d'initiative ordinaire vers "
             "elle pendant cette durée, même si elle reste connectée — « t'es encore là ? » dix minutes après un au "
             "revoir ne se fait pas. Ce qui est dû ou prévient passe.")] = 4 * HOUR
    quiet_after_question_us: Annotated[int, Knob(
        label="Après une question restée sans réponse", group="Ne pas harceler", lo=0, hi=3 * DAY,
        help="Le même délai quand ce dernier message lui posait une question : on ne repose pas la question, "
             "on attend. Une prise de nouvelles après une inquiétude n'attend pas autant.")] = 12 * HOUR
    follow_up_min_us: Annotated[int, Knob(
        label="Relance douce : au plus tôt après", group="Ne pas harceler", lo=HOUR, hi=14 * DAY,
        help="Après une initiative restée sans réponse, plus rien vers la personne tant qu'elle n'a pas écrit — "
             "sauf une relance douce, selon leur proximité (ci-dessous), autour de ce délai (tiré au sort, à ± la "
             "part du hasard)…")] = DAY
    follow_up_rhythms: Annotated[float, Knob(
        label="Relance douce : au moins tant de fois son rythme", group="Ne pas harceler", lo=1, hi=10, step=0.5,
        help="… ni avant ce multiple du rythme habituel de la relation (on n'écrit pas deux fois en deux jours à "
             "quelqu'un qui écrit une fois par semaine).")] = 1.0
    follow_up_jitter: Annotated[float, Knob(
        label="Relance : part du hasard", group="Ne pas harceler", lo=0, hi=0.8, step=0.05,
        help="Le délai d'une relance est tiré au sort à chaque message resté sans réponse, à ± cette part "
             "(enregistré : le rejeu retombe sur le même) — « tous les jours à la même heure » se "
             "reconnaît.")] = 0.4
    follow_ups: Annotated[int, Knob(
        label="Relances avant de laisser tomber", group="Ne pas harceler", lo=0, hi=3,
        help="Combien de fois elle relance quelqu'un qui ne lui répond pas (chacune prend de ses nouvelles, la "
             "suivante dit ce que ce silence lui fait), avant de ne plus rien lui écrire tant qu'il ne revient "
             "pas.")] = 1
    follow_up_by_closeness: Annotated[social_c.ByCloseness, Knob(
        label="Relance douce, selon la proximité", group="Ne pas harceler", keys=social_c.CLOSENESS_NAMES,
        help="Ce que garde l'envie de relancer à chaque cran de leur lien, de 0 (jamais) à 1 (entière) : le délai "
             "d'une relance en est divisé — une connaissance à 0,5 attend deux fois plus longtemps qu'une amie.")] = {
        social_c.STRANGER: 0.0, social_c.ACQUAINTANCE: 0.5, social_c.FRIEND: 1.0, social_c.CLOSE: 1.0}


@dataclass(frozen=True, slots=True)
class AgencyState:
    #: Instants des initiatives ordinaires dites (hors salutations et rappels), les plus récentes.
    initiatives: tuple[int, ...] = field(default_factory=tuple)
    #: la durée réfractaire tirée à la dernière initiative (avant l'allongement par les ignorées)
    refractory_us: int = 0
    murmured_at: int = 0
    #: les initiatives et murmures en cours : corrélation → (raisons, adresse visée par une initiative — vide pour un
    #: murmure —, départ) ; on compte à l'énoncé, pas au départ
    openings: FrozenDict[str, tuple[str, str, int]] = field(default_factory=FrozenDict)
    hesitated_at: int = 0
    #: les adresses auxquelles elle allait écrire, puis s'est ravisée (adresse → quand)
    renounced: FrozenDict[str, int] = field(default_factory=FrozenDict)
    #: envers qui elle a hésité d'affilée (une abstention, une panne) : adresse → (quand, combien de fois)
    hesitations: FrozenDict[str, tuple[int, int]] = field(default_factory=FrozenDict)
    #: qui lui a écrit pendant qu'elle était en train de lui écrire d'elle-même : adresse → (quand son message est
    #: arrivé, les raisons de l'initiative) — jusqu'à sa parole suivante vers elle, ou ``CROSSED_SPAN``
    crossed: FrozenDict[str, tuple[int, str]] = field(default_factory=FrozenDict)
    #: le délai de la prochaine relance envers chaque adresse, tiré à sa dernière initiative : (quand, la part du
    #: délai de base — 1,0 : tel quel) ; les ``DRAWS_KEPT`` plus récents
    follow_up_draws: FrozenDict[str, tuple[int, float]] = field(default_factory=FrozenDict)


#: v4 : une ouverture garde l'adresse visée et son départ, et un message qui croise une initiative en cours vers sa
#: personne est retenu (``crossed``) — la tranche se reconstruit depuis la genèse. v5 : le délai de la relance est
#: tiré à chaque initiative (``follow_up_draws``).
def derive(t: Temperament, overrides: Any = None) -> AgencyParams:
    """L'impulsivité (ADR 0100) : impulsive, elle reprend la parole plus tôt après une initiative et hésite moins
    longtemps ; la sociabilité : sociable, elle prend la parole plus souvent dans la journée et relance plus tôt qui
    ne répond pas ; sociable ou blessée par le silence des autres (la peur de l'abandon), elle relance davantage avant
    de laisser tomber — jusqu'à trois fois ; ni l'un ni l'autre, elle ne relance pas. Au milieu, les valeurs d'avant
    (30 min, 10 min, 5 par jour, une relance après un jour)."""
    insists = max(t.sociability, t.abandonment)
    values: dict[str, Any] = {"refractory_us": round(around(t.impulsivity, 30 * MINUTE, 0.5)),
                              "hesitation_us": round(around(t.impulsivity, 10 * MINUTE, 0.5)),
                              "daily_cap": max(1, round(around(t.sociability, 5, 1.6))),
                              "follow_up_min_us": round(around(t.sociability, DAY, 0.5)),
                              "follow_ups": max(0, min(3, round(shift(insists, 1.0, 2.0))))}
    values.update(dict(overrides or {}))
    return AgencyParams(**values)


AGENCY = Faculty("agency", state=AgencyState, init=lambda p: AgencyState(), params=AgencyParams, derive=derive,
                 # 6 : le tirage de la relance est daté, pour garder les plus récents (audit du 2026-10-26)
                 state_version=7)  # la prise de parole suivie date du reçu
#: les adresses dont on garde les hésitations, au plus
HESITATIONS_KEPT = 64
#: les adresses dont on garde le délai tiré de la prochaine relance, au plus (les plus récentes)
DRAWS_KEPT = 64


def params(p: AgencyParams | None) -> AgencyParams:
    return p if p is not None else AgencyParams()


def _uncounted(reasons: Any) -> bool:
    """Saluer qui arrive, dire un rappel promis : ce n'est pas « prendre la
    parole » — ni le plafond ni la période réfractaire ne s'y appliquent
    (``c.NOT_SPEAKING_UP``)."""
    return bool(c.NOT_SPEAKING_UP & set(reasons))


def murmur_reason(reason: str) -> tuple[str, str]:
    """(sorte de murmure, adresse visée) d'après la raison d'un épisode de murmure."""
    tag, _, target = reason.partition(":")
    return tag, target


@AGENCY.reducer(rt.EPISODE_STARTED)
def _started(s: AgencyState, e, cx) -> AgencyState:
    d = e.data
    if d.kind == Kind.MURMUR:
        s = replace(s, murmured_at=e.at)
    elif d.kind != Kind.INITIATIVE:
        return s
    target = (d.target or "") if d.kind == Kind.INITIATIVE else ""
    openings = s.openings.set(e.correlation, (d.reason, target, e.at))
    if len(openings) > OPENINGS_KEPT:  # des épisodes jamais réglés : les identifiants sont chronologiques
        openings = FrozenDict(sorted(openings.items())[-OPENINGS_KEPT:])
    return replace(s, openings=openings)


@AGENCY.reducer(rt.PERCEPTION_RECEIVED)
def _heard(s: AgencyState, e, cx) -> AgencyState:
    """Un message qui lui parle, arrivé pendant qu'une initiative ordinaire vers cette adresse était en cours : leurs
    messages se sont croisés — la réponse le saura (``crossed``). Saluer qui arrive, tenir parole ne comptent pas :
    ce n'était pas « prendre la parole »."""
    d = e.data
    if not d.addressed:
        return s
    held = s.crossed.get(d.handle)
    if held is not None and e.at - held[0] < CROSSED_SPAN:
        return s  # une rafale : c'est le premier message qui a croisé le sien
    found = [(at, reason) for reason, target, at in s.openings.values()
             if target == d.handle and e.at - at < OPEN_FOR and not _uncounted(reason.split(","))]
    if not found:
        return s
    _at, reason = max(found)
    fresh = FrozenDict((k, v) for k, v in s.crossed.items() if e.at - v[0] < CROSSED_SPAN)
    crossed = fresh.set(d.handle, (e.at, reason))
    if len(crossed) > CROSSED_KEPT:
        crossed = FrozenDict(sorted(crossed.items(), key=lambda kv: kv[1][0])[-CROSSED_KEPT:])
    return replace(s, crossed=crossed)


@AGENCY.reducer(rt.UTTERANCE)
def _said(s: AgencyState, e, cx) -> AgencyState:
    """Une initiative dite compte (et ouvre la période réfractaire) ; un murmure
    sans suite la fait se raviser. Une parole vers quelqu'un efface le message
    qui avait croisé son initiative : c'est passé."""
    d = e.data
    if d.visible and d.target and d.target in s.crossed and d.kind in (Kind.INITIATIVE, Kind.REPLY):
        s = replace(s, crossed=s.crossed.delete(d.target))
    if d.kind not in (Kind.INITIATIVE, Kind.MURMUR) or e.correlation not in s.openings:
        return s
    reason = s.openings[e.correlation][0]
    s = replace(s, openings=s.openings.delete(e.correlation))
    if d.kind == Kind.MURMUR:
        tag, target = murmur_reason(reason)
        if tag == expression_c.MURMUR_ADRIFT and target:
            return replace(s, renounced=s.renounced.set(target, e.at), hesitated_at=e.at)
        return s
    if not d.visible or d.tracked or not c.spoke_up(reason.split(",")):
        return s
    return _counted(s, d.target, e.at, cx)


@AGENCY.reducer(expression_c.HANDED_OVER, reads=[attention_c.OUTGOING])
def _accepted(s: AgencyState, e, cx) -> AgencyState:
    msg = cx.facts.get(attention_c.OUTGOING(e.data.utterance))
    if not msg or msg.reply or e.data.utterance >= e.seq or not c.spoke_up(msg.reasons):
        return s
    return _counted(s, msg.address, e.at, cx)


def _counted(s: AgencyState, target: str | None, at: int, cx: Any) -> AgencyState:
    if target and target in s.hesitations:
        s = replace(s, hesitations=s.hesitations.delete(target))  # elle a fini par lui écrire : tout repart
    p = params(cx.params)
    kept = tuple(t for t in s.initiatives if at - t < DAY)
    jittered = round(p.refractory_us * (1.0 + p.jitter * (2.0 * cx.rng.random() - 1.0)))
    s = replace(s, initiatives=(*kept, at)[-KEEP:], refractory_us=jittered)
    if not target:
        return s
    # le délai de la prochaine relance envers elle, s'il ne répond pas : daté, pour ne garder que les plus récents
    # (``FrozenDict`` itère par clé, pas par insertion — audit du 2026-10-26)
    draws = s.follow_up_draws.set(target, (at, round(1.0 + p.follow_up_jitter * (2.0 * cx.rng.random() - 1.0), 4)))
    if len(draws) > DRAWS_KEPT:
        recent = sorted(draws.items(), key=lambda kv: (kv[1][0], kv[0]))[-DRAWS_KEPT:]
        draws = FrozenDict(recent)
    return replace(s, follow_up_draws=draws)


@AGENCY.reducer(rt.EPISODE_ENDED)
def _ended(s: AgencyState, e, cx) -> AgencyState:
    """Une initiative ordinaire qui finit sans avoir rien dit : rien de consommé ;
    une abstention ou une panne laisse une courte hésitation. Une réponse qui
    règle son tour, même en silence, efface le message qui avait croisé son
    initiative."""
    d = e.data
    if d.kind == Kind.REPLY and d.target and d.target in s.crossed and d.outcome in SETTLED:
        s = replace(s, crossed=s.crossed.delete(d.target))
    opened = s.openings.get(e.correlation)
    if opened is None:
        return s
    reason = opened[0]
    s = replace(s, openings=s.openings.delete(e.correlation))
    if e.data.kind != Kind.INITIATIVE or _uncounted(reason.split(",")) or e.data.outcome not in HESITANT:
        return s
    target = e.data.target
    if not target:
        return replace(s, hesitated_at=e.at)
    # d'affilée envers la même personne, chaque hésitation dure le double de la précédente : une envie de lui écrire
    # qui finit toujours en silence (ou en panne) ne se remet pas en route toutes les dix minutes (audit L2 du
    # 2026-10-03 : quatre cents essais par jour vers une amie, tous en abstention)
    _at, n = s.hesitations.get(target, (0, 0))
    hesitations = s.hesitations.set(target, (e.at, n + 1))
    if len(hesitations) > HESITATIONS_KEPT:
        hesitations = FrozenDict(sorted(hesitations.items(), key=lambda kv: kv[1][0])[-HESITATIONS_KEPT:])
    return replace(s, hesitated_at=e.at, hesitations=hesitations)


def length(s: AgencyState, p: AgencyParams, ignored: int) -> int:
    """La période réfractaire : tirée à l'acte, allongée par les ignorées d'affilée."""
    base = s.refractory_us or p.refractory_us
    return min(p.max_refractory_us, round(base * p.ignored_backoff ** max(0, ignored)))


def reading(s: AgencyState, now: int, p: AgencyParams, tz: Any, ignored: int = 0) -> c.AgencyReading:
    today = local(now, tz).date()
    count = sum(1 for t in s.initiatives if local(t, tz).date() == today)
    last = s.initiatives[-1] if s.initiatives else 0
    until = last + REFRACTORY_SPAN * length(s, p, ignored) if last else 0
    base = last + REFRACTORY_SPAN * length(s, p, 0) if last else 0
    return c.AgencyReading(count, last, until, s.murmured_at, s.hesitated_at, base, 1 + p.follow_ups)


@AGENCY.fact(c.AGENCY, reads=[attention_c.IGNORED])
def _agency(s: AgencyState, cx) -> c.AgencyReading:
    return reading(s, cx.now, params(cx.params), cx.tz, cx.facts.get(attention_c.IGNORED))


@AGENCY.fact(c.INTENT, reads=[identity_c.PERSON, attention_c.AWAITING])
def _intent(s: AgencyState, cx, correlation: str) -> c.Intent:
    opening = s.openings.get(correlation)
    if not opening:
        return c.Intent()
    reason, target, _ = opening
    reasons = frozenset(filter(None, reason.split(",")))
    waiting = False
    if reasons & c.GREETS and is_identifiable(target):
        person = cx.facts.get(identity_c.PERSON(target))
        waiting = cx.facts.get(attention_c.AWAITING(person)).initiatives > 0
    return c.Intent(reasons, waiting)


@AGENCY.fact(c.RENOUNCED)
def _renounced(s: AgencyState, cx, handle: str) -> int:
    return s.renounced.get(handle, 0)


@AGENCY.propose(kinds=[Kind.INITIATIVE], reasons={c.SECOND_THOUGHTS: (0.0, 0.0)},
                reads=[presence_c.PRESENT, c.RENOUNCED])
def _second_thoughts(s: AgencyState, frame: Frame) -> list[Candidate]:
    """Vers chaque adresse présente (là où un murmure peut se dire), sans preuve :
    la garde « elle s'est ravisée » — un murmure sans suite arrête l'initiative
    qu'il précédait (elle est devancée avant de partir)."""
    return [Candidate(Kind.INITIATIVE, handle, c.SECOND_THOUGHTS, 0.0,
                      guards=(Guard("se raviser", reads=(c.RENOUNCED(handle),)),))
            for handle in frame.get(presence_c.PRESENT) if not is_internal(handle)]


@AGENCY.modulate(kinds=[Kind.INITIATIVE], reads=[c.AGENCY, c.RENOUNCED, attention_c.AWAITING, identity_c.PERSON,
                                                 social_c.CLOSENESS, social_c.CONTACT])
def _budget(s: AgencyState, frame: Frame, row: RowView) -> Modulation:
    if _uncounted(row.reasons) and not _greets_the_silent(frame, row.target, row.reasons):
        return Modulation()
    return restraint(frame, None if row.target in (Anyone.ANY, Anyone.NONE) else row.target, row.reasons)


def _greets_the_silent(frame: Frame, target: str, reasons: Any) -> bool:
    """Saluer quelqu'un qui arrive alors que ce qu'elle lui a écrit d'elle-même est resté sans réponse : ce n'est
    plus saluer, c'est relancer — la retenue s'y applique (une relance douce, puis plus rien). Sans cela, chaque
    ouverture de son application lui valait un « hello ! » et une nouvelle de plus, sous son message resté sans
    réponse (2026-10-19, sur le portable). Tenir parole, non : ça ne relance pas."""
    if not c.GREETS & set(reasons) or c.OWED & set(reasons) or not is_identifiable(target):
        return False
    return frame.get(attention_c.AWAITING(frame.get(identity_c.PERSON(target)))).initiatives > 0


@AGENCY.modulate(kinds=[Kind.INITIATIVE], reads=[presence_c.PRESENT, identity_c.PERSON, others_c.HOURS])
def _reachable(s: AgencyState, frame: Frame, row: RowView) -> Modulation:
    """Joignable maintenant : quelqu'un qui n'est pas là, pendant sa nuit (une nuit supposée, que ses heures apprises
    ouvrent seulement : une noctambule se lit à 1 h, une amie du soir reste joignable l'après-midi), on ne lui écrit
    pas — son téléphone sonnerait dans la nuit.
    Une règle pour toutes les initiatives (une inquiétude, le manque, un moment à encourager, un vœu). Ce qui est dû
    (un rappel promis, une parole à tenir) ou prévient (un mail important, un projet qui l'attend) passe outre ;
    quelqu'un de présent est joignable, évidemment."""
    target = row.target
    if target in (Anyone.ANY, Anyone.NONE) or not is_identifiable(target) or (c.OWED | c.INFORMS) & set(row.reasons):
        return Modulation()
    if target in frame.get(presence_c.PRESENT):
        return Modulation()
    hours = frame.get(others_c.HOURS(frame.get(identity_c.PERSON(target))))
    return Modulation() if (hours.awake or hours.active)[frame.local().hour] else Modulation(veto=c.NOT_REACHABLE)


@AGENCY.modulate(kinds=[Kind.INITIATIVE], reads=[presence_c.COMPOSING])
def _composing(s: AgencyState, frame: Frame, row: RowView) -> Modulation:
    """Elle ne prend pas d'elle-même la parole vers quelqu'un qui est en train de lui écrire : elle attend son
    message, et y répondra. Saluer, tenir parole, prévenir attendent aussi — la saisie est bornée
    (``presence.COMPOSING_MAX_US``), ce n'est qu'un instant."""
    if row.target in (Anyone.ANY, Anyone.NONE) or frame.get(presence_c.COMPOSING(row.target)) is None:
        return Modulation()
    return Modulation(veto=c.COMPOSING)


def follow_up_after(frame: Frame, target: str, person: str, p: AgencyParams) -> int:
    """Le délai avant une relance : un jour (selon sa sociabilité), ou le rythme de la relation s'il est plus long —
    tiré au sort autour, à sa dernière initiative (± ``follow_up_jitter``, ADR 0118)."""
    rhythm = frame.get(social_c.CONTACT(person)).rhythm_days
    draw = frame.state("agency").follow_up_draws.get(target, (0, 1.0))[1]
    return round(draw * max(p.follow_up_min_us, round(p.follow_up_rhythms * rhythm * DAY)))


def harassing(frame: Frame, target: str, reasons: Any, p: AgencyParams) -> str | None:
    """Ne pas harceler (ADR 0033) : après une initiative restée sans réponse,
    plus d'initiative ordinaire vers la personne tant qu'elle n'a pas écrit —
    sauf des relances (``follow_ups``, selon son tempérament), chacune après un
    délai tiré au sort (compté depuis la lecture quand son application la dit ;
    jamais avant qu'elle l'ait lue), au cran de leur lien (``follow_up_by_closeness``,
    ADR 0150 : une connaissance plus tard qu'une amie, jamais une inconnue) ; après la
    dernière, plus rien — sinon, des mois plus tard, prendre de ses nouvelles
    une seule fois (``ONCE_MORE``, ADR 0058). Si son dernier message (réponse comprise) attend
    encore, quelques heures de retenue — davantage s'il posait une question ;
    ce qui concerne la personne elle-même (``ABOUT_THEM``) n'attend pas la fin
    de cette retenue-là ; ce qui vient de Mika (l'envie de parler, son humeur,
    le manque), si. Les premières minutes (``live_wait_us``), la conversation est
    en cours : rien ne part qu'il n'ait répondu, pas même ce qui le regarde.
    Prévenir passe outre (``INFORMS``) — sauf ce qui attend qu'on lui ait
    répondu (``WAITS_FOR_AN_ANSWER`` : ce qu'une app a trouvé).
    Rend le veto, ou ``None``."""
    if not is_identifiable(target) or NOT_A_NUDGE & set(reasons):
        return None  # souhaiter un anniversaire, un mot doux un jour difficile : ce n'est pas relancer
    person = frame.get(identity_c.PERSON(target))
    mine = frame.get(attention_c.AWAITING(person))
    informs = c.INFORMS & set(reasons)
    if informs and informs <= c.WAITS_FOR_AN_ANSWER and mine.news_sent:
        return c.UNANSWERED
    if informs and not (mine.initiatives and informs <= c.WAITS_FOR_AN_ANSWER):
        return None  # prévenir n'est pas relancer — ce qu'une app a trouvé attend, lui, qu'on lui ait répondu
    gives_up = 1 + p.follow_ups
    if c.ONCE_MORE & set(reasons):
        # des mois plus tard, une prise de nouvelles, une seule : dite, elle compte une initiative de plus (ADR 0058)
        return None if mine.initiatives <= gives_up else c.UNANSWERED
    if mine.initiatives >= gives_up:
        return c.UNANSWERED  # elle a relancé autant que son tempérament le lui permet : elle laisse tomber
    if mine.initiatives:
        if mine.unseen:
            return c.UNANSWERED  # elle ne l'a pas encore lu (son application le dit) : on ne relance pas
        # au cran de leur lien (ADR 0150) : une connaissance, plus tard qu'une amie ; une inconnue, jamais
        share = p.follow_up_by_closeness.get(frame.get(social_c.CLOSENESS(person)), 0.0)
        # le délai d'une relance se compte depuis la lecture, quand on la sait
        since = frame.now - max(mine.last_initiative_at, mine.seen_at)
        if share > 0 and since * share >= follow_up_after(frame, target, person, p):
            return None  # une relance (la consigne le lui dit : prendre de ses nouvelles)
        return c.UNANSWERED
    if mine.closed_at and frame.now - mine.closed_at < p.farewell_quiet_us:
        return c.FAREWELL  # on s'est quittées : pas de « t'es encore là ? »
    # Une annonce ou un salut laisse aussi le temps de lire, sans faire naître une attente de réponse.
    recent = mine.unanswered or (mine.owed and mine.last_out > mine.last_in)
    if recent and frame.now - mine.last_out < p.live_wait_us:
        # elle vient de lui répondre : pas un pavé sur autre chose dix secondes après (2026-10-16, sur le PC)
        return c.AWAITING_REPLY
    if recent and not ABOUT_THEM & set(reasons):
        quiet = p.quiet_after_question_us if mine.asked and not mine.owed else p.quiet_after_reply_us
        if frame.now - mine.last_out < quiet:
            return c.AWAITING_REPLY
    return None


def restraint(frame: Frame, target: str | None = None, reasons: Any = ()) -> Modulation:
    """Ce que le budget fait à une initiative ordinaire à l'instant : le
    plafond du jour, la retenue envers quelqu'un qui ne répond pas, la période
    réfractaire, une hésitation, et — envers cette personne — les initiatives
    restées sans réponse."""
    p = params(frame.env.params_of("agency", frame.root))
    r = frame.get(c.AGENCY)
    if r.initiatives_today >= p.daily_cap:
        return Modulation(veto=c.DAILY_CAP)
    # prévenir de ce qui ne peut pas attendre : être ignorée n'y change rien (ni l'allongement, ni l'envie moindre,
    # ni s'être ravisée de lui écrire pour autre chose) — le plafond et la période de base, si (ADR 0044, 0047)
    informs = bool(c.INFORMS & set(reasons))
    if target:
        renounced = frame.get(c.RENOUNCED(target))
        if renounced and frame.now - renounced < p.renounce_hold_us and not informs:
            return Modulation(veto=c.CHANGED_MIND)
        veto = harassing(frame, target, reasons, p)
        if veto is not None:
            return Modulation(veto=veto)
    shift = 0.0
    if target and is_identifiable(target) and not informs and not c.ONCE_MORE & set(reasons):
        mine = frame.get(attention_c.AWAITING(frame.get(identity_c.PERSON(target))))
        shift += p.ignored_shift * min(3, mine.ignored)
    until = (r.base_until or r.refractory_until) if informs else r.refractory_until
    if r.last_initiative_at and until > frame.now:
        tau = max(1, (until - r.last_initiative_at) / REFRACTORY_SPAN)
        shift += p.refractory_shift * math.exp(-(frame.now - r.last_initiative_at) / tau)
    if r.hesitated_at and p.hesitation_us and frame.now - r.hesitated_at < p.hesitation_us:
        shift += p.hesitation_shift * (1.0 - (frame.now - r.hesitated_at) / p.hesitation_us)
    if target and not informs:
        at, n = frame.state("agency").hesitations.get(target, (0, 0))
        span = hesitation_span(n, p)
        if n >= 2 and frame.now - at < span:
            # la première hésitation, c'est la courte d'au-dessus ; à partir de la deuxième, envers elle, ça dure
            return Modulation(veto=c.HESITATING)
    return Modulation(shift=shift) if shift else Modulation()


def hesitation_span(n: int, p: AgencyParams) -> int:
    """Combien de temps elle laisse passer après sa n-ième hésitation d'affilée envers quelqu'un : la courte
    hésitation, doublée à chaque fois, bornée."""
    if n <= 0 or not p.hesitation_us:
        return 0
    return min(p.hesitation_max_us, p.hesitation_us * 2 ** min(n - 1, 20))


# ── Ce qui s'est croisé ───────────────────────────────────────────────────


def crossed_motive(reasons: Any) -> str | None:
    """Sans les poids de la décision, ne pas inventer une raison dominante entre deux élans."""
    words = family("agency.crossed.motive")
    motives = set(reasons) - c.CARRIERS - c.TALK_SUPPORT
    specific = motives - {needs_c.NEED_SOCIAL, needs_c.NEED_EXPRESSION}
    choices = specific or motives
    return words.get(next(iter(choices))) if len(choices) == 1 else None


@AGENCY.section("crossed", zone=Zone.VOLATILE, episodes=[Kind.REPLY], trim_rank=50)
def _crossed(s: AgencyState, frame: Frame, enrich: Mapping[str, Any]) -> str | None:
    """« J'allais justement t'écrire » : le message auquel elle répond est arrivé pendant qu'elle était en train
    d'écrire d'elle-même à cette personne. Un fait, pas une consigne : elle en dispose. Le motif (prendre de ses
    nouvelles…) ne se dit que là où sa fiche est ouverte ; en salon, seulement qu'elle allait lui écrire."""
    ep, aud = frame.episode, frame.audience
    if ep is None or not ep.target:
        return None
    got = s.crossed.get(ep.target)
    if got is None or frame.now - got[0] >= CROSSED_SPAN:
        return None
    motive = crossed_motive(got[1].split(",")) if aud is not None and aud.private_ok else None
    return phrase("agency.crossed.with_motive", motive=motive) if motive else phrase("agency.crossed.plain")


# ── La consigne d'une initiative ──────────────────────────────────────────


def _name(frame: Frame, person: str) -> str:
    name = identity_c.person_name(frame, person)
    return quoted(name) if name else phrase("expression.person.unnamed")


def _checking_in(frame: Frame, target: str, reasons: Any) -> bool:
    """Elle relance quelqu'un qui n'a pas répondu à ce qu'elle lui a écrit d'elle-même (``c.checking_in``) : ce
    message-là prend de ses nouvelles (« ça va ? tu fais quoi ? »), il ne lui apporte rien de nouveau."""
    if not is_identifiable(target):
        return False
    return c.checking_in(reasons, frame.get(attention_c.AWAITING(frame.get(identity_c.PERSON(target)))).initiatives)


def holding_back(frame: Frame, target: str, reasons: Any) -> str | None:
    """Ce qu'elle sait avant d'écrire à quelqu'un qui ne lui a pas répondu : ce qui
    est resté sans réponse, depuis quand, et, pour une première relance, l'envie de
    prendre de ses nouvelles. Des faits : comment elle le prend, c'est son caractère
    (ADR 0154)."""
    if not is_identifiable(target) or (_uncounted(reasons) and not _greets_the_silent(frame, target, reasons)):
        return None
    person = frame.get(identity_c.PERSON(target))
    mine = frame.get(attention_c.AWAITING(person))
    tz = frame.env.tz_of(frame.root)
    who = _name(frame, person)
    if mine.initiatives:
        when = when_fr(mine.last_initiative_at, frame.now, tz)
        if not _checking_in(frame, target, reasons):
            return phrase("agency.brief.nudge", who=who, when=when)
        # la première relance prend de ses nouvelles ; les suivantes disent combien sont restés sans réponse
        said = phrase("agency.brief.check_in", who=who, when=when) if mine.initiatives == 1 else \
            phrase("agency.brief.check_in_again", who=who, when=when, count=mine.initiatives)
        if mine.initiatives + 1 >= frame.get(c.AGENCY).gives_up_after:
            said = f"{said} {phrase('agency.brief.last_follow_up', who=who)}"
        return said
    if mine.unanswered:
        when = when_fr(mine.last_out, frame.now, tz)
        if mine.asked:
            return phrase("agency.brief.unanswered_question", who=who, when=when)
        return phrase("agency.brief.unanswered", who=who, when=when)
    return None


def _overflow(frame: Frame, reasons: Any) -> str | None:
    """Une humeur qui déborde (une raison « pour quiconque est là », dont la
    consigne ne voyage pas avec la ligne) : la dire telle qu'elle est."""
    if affect_c.MOOD_OVERFLOW not in reasons:
        return None
    felt = A.FR.get(frame.get(affect_c.MOOD).felt, "")
    return phrase("affect.overflow.brief", feeling=felt) if felt else phrase("affect.overflow.brief_unnamed")


def _urge(frame: Frame, target: str | None, reasons: Any) -> str | None:
    """Quand ce sont ses envies qui la poussent : de quoi parler, ou rien."""
    if not {needs_c.NEED_SOCIAL, needs_c.NEED_EXPRESSION} & set(reasons):
        return None
    social = needs_c.NEED_SOCIAL in reasons
    if social and needs_c.NEED_EXPRESSION in reasons:
        want = phrase("agency.brief.want_both")
    else:
        want = phrase("agency.brief.want_company") if social else phrase("agency.brief.want_to_say")
    matter = frame.get(needs_c.MATTER(target)) if target else None
    if matter is not None:
        # la section où elle la trouve, sous son titre (``needs``)
        return phrase("agency.brief.from_matter", want=want, section=phrase("needs.matter.title"))
    return phrase("agency.brief.no_matter", want=want)


#: une seconde raison ne se dit (« et aussi ») que si elle pèse au moins cette part de la plus forte
SECOND_REASON_SHARE = 0.5


def _weights(req: Any) -> tuple[dict[str, float], set[str]]:
    """Ce que pèse chaque faculté dans la ligne choisie (la somme de ses preuves), et celles qui y portent ce qui
    est dû ou ce qui prévient (``OWED``, ``INFORMS``) : ce qu'on ne tait jamais au profit d'une autre raison."""
    selected = getattr(req, "selected", None)
    out: dict[str, float] = {}
    firm: set[str] = set()
    for source, reason, evidence in getattr(selected, "parts", ()) or ():
        out[source] = out.get(source, 0.0) + float(evidence)
        if reason in c.OWED | c.INFORMS:
            firm.add(source)
    return out, firm


def motives(frame: Frame, req: Any) -> list[str]:
    """Ce qui la pousse à écrire, la raison la plus forte d'abord, et au plus une seconde : on écrit pour une
    raison, pas pour toutes — trois consignes côte à côte donnent un message qui veut tout faire (« coucou, ça va
    pas fort, j'ai rêvassé sur le café, bref »), ou qui récite ses motifs (HUM-10). La force d'une raison, c'est
    ce que sa faculté a apporté de preuves à la ligne choisie."""
    ep = frame.episode
    args = ep.attrs.get("args") if ep is not None else None
    reasons, subject = c.reasons_and_subject(ep.attrs if ep else {})
    target = ep.target if ep is not None else None
    weights, firm = _weights(req)
    # (tenir parole ou prévenir, poids, ordre, consigne)
    found: list[tuple[bool, float, int, str]] = []
    if args:
        for i, (key, value) in enumerate(args.items()):
            owner = str(key)[len("brief:"):]
            if str(key).startswith("brief:") and value:
                found.append((owner in firm, weights.get(owner, 0.0), i, str(value)))
    # La section « matter » s'efface avec l'envie dès que la ligne a déjà son sujet.
    focused = c.has_topic(subject, reasons)
    urge = None if focused else _urge(frame, target, reasons)
    extras = ((_overflow(frame, reasons), affect_c.OWNER), (urge, needs_c.OWNER))
    for i, (extra, owner) in enumerate(extras, start=len(found)):
        if extra is not None:
            found.append((False, weights.get(owner, 0.0), i, extra))
    found.sort(key=lambda f: (not f[0], -f[1], f[2]))
    if not found:
        return []
    if not weights:  # une initiative que l'arbitre n'a pas choisie (aucune preuve à comparer) : tout se dit
        return [text for _f, _w, _i, text in found]
    # ce qui est dû ou prévient se dit toujours ; sinon, la plus forte, et une seconde si elle pèse assez
    kept = [f for f in found if f[0]] or [found[0]]
    rest = [f for f in found if f not in kept]
    if len(kept) == 1 and rest and rest[0][1] >= SECOND_REASON_SHARE * max(kept[0][1], 1e-9):
        kept.append(rest[0])
    return [text if n == 0 else phrase("agency.brief.also", motive=_continued(text))
            for n, (_f, _w, _i, text) in enumerate(kept)]


#: les premiers mots qui se mettent en minuscule à la suite d'« Et aussi : » (jamais un nom)
_LOWERED = frozenset({"tu", "ton", "ta", "tes", "ce", "cette", "ça", "il", "elle", "un", "une", "le", "la", "les",
                      "quelque", "quelqu'un", "personne"})


def _continued(text: str) -> str:
    head = text.split(" ", 1)[0]
    return text[:1].lower() + text[1:] if head.lower() in _LOWERED else text


def brief(frame: Frame, req: Any) -> str:
    """Le dernier tour d'une initiative : personne ne lui a écrit, c'est elle
    qui parle — et pourquoi : la raison la plus forte, au plus une seconde ;
    quand ce sont ses envies, de quoi parler ; et si la personne ne lui a pas
    répondu, ce qui est resté sans réponse, dit comme un fait (ADR 0154) — ou,
    si c'est une relance, seulement l'envie de prendre de ses nouvelles."""
    ep = frame.episode
    reasons, subject = c.reasons_and_subject(ep.attrs if ep else {})
    target = ep.target if ep is not None else None
    # elle prend de ses nouvelles : ce qui la poussait (une nouvelle, un récit, l'envie de parler) se tait
    checking = bool(target) and _checking_in(frame, target, reasons)
    lines = [] if checking else [f"- {m}" for m in motives(frame, req)]
    if not lines and not checking:
        lines.append(f"- {phrase('agency.brief.nothing')}")
    held = holding_back(frame, target, reasons) if target else None
    if held is not None:
        lines.append(f"- {held}")
    why = "\n".join(lines)
    opening = phrase("agency.brief.opening_to", who=_name(frame, frame.get(identity_c.PERSON(target)))) \
        if target and is_identifiable(target) else phrase("agency.brief.opening")
    free = not checking and c.voluntary_talk(reasons, subject)
    choice = phrase("agency.brief.timing") if free else phrase("agency.brief.silence")
    return (f"{opening}\n{phrase('agency.brief.pushing')}\n{why}\n"
            f"{phrase('expression.answer.before_asking')}\n{choice}")


def task_brief(frame: Frame, req: Any) -> str:
    """Le tour d'une tâche silencieuse (``Kind.TASK``) : personne ne lit ce qu'elle
    écrit ici ; ce qu'elle a à faire est dit par la faculté qui la lui confie."""
    lines: list[str] = []
    ep = frame.episode
    args = ep.attrs.get("args") if ep is not None else None
    if args:
        for key, value in args.items():
            if str(key).startswith("brief:") and value:
                lines.append(f"- {value}")
    what = "\n".join(lines) if lines else f"- {phrase('agency.task.anything')}"
    return f"{phrase('agency.task.opening')}\n{phrase('agency.task.todo')}\n{what}\n{phrase('agency.task.done')}"


# ── Inspection ────────────────────────────────────────────────────────────

from mika.faculties.agency import inspect as _inspect  # noqa: E402,F401 — contributions : sa vue

# ── L'oubli d'une personne, l'expiration d'une inconnue de passage (audit du 2026-10-26) ──────────────


def _without_addresses(s: AgencyState, gone: set[str]) -> AgencyState:
    def drop(k: object) -> bool:
        return k in gone

    return replace(s, hesitations=s.hesitations.without(drop), renounced=s.renounced.without(drop),
                   crossed=s.crossed.without(drop), follow_up_draws=s.follow_up_draws.without(drop))


@AGENCY.reducer(identity_c.EXPIRED)
def _stranger_expired(s: AgencyState, e, cx) -> AgencyState:
    """Une inconnue de passage oubliée : plus d'hésitation, de relance ni de message croisé envers son adresse."""
    return _without_addresses(s, {e.data.handle, e.data.person})


@AGENCY.reducer(SUBJECT_FORGOTTEN, reads=[identity_c.HANDLES])
def _person_forgotten(s: AgencyState, e, cx) -> AgencyState:
    subject = e.data.subject
    return _without_addresses(s, {subject, *cx.facts.get(identity_c.HANDLES(subject))})
