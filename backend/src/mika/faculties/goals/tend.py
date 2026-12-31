"""Les processus des buts : en ouvrir d'elle-même, et clore ce qui doit l'être.

**Ouvrir** (éveillée, au plus deux explorations à elle à la fois) :
- une pensée qui insiste — une inquiétude, une peine, une croyance à
  réviser (pas la colère d'une insulte) — encore vive après une demi-heure
  devient une exploration : repenser à ce qu'on lui a confié, y voir plus
  clair sur ce qu'elle croyait (une **réflexion** : une séance, sa tête et sa
  mémoire pour seuls outils — ADR 0053), en savoir plus sur ce qu'elle a
  remarqué ;
- une curiosité qui la tient, en journée, la fait **rêvasser** — d'abord à ce
  qui l'a touchée : ce qu'une amie lui a fait découvrir, un sujet de
  conversation qui l'a enthousiasmée (lu dans le fil : ce qu'elle a déclaré
  en répondant) ; ses centres d'intérêt de toujours en dernier (pas le même
  avant trois jours), et quand elle a où chercher (ses flux), elle va y
  fouiller. Pas plus de ``musings_per_day`` par jour : une personne ne rêvasse
  pas toutes les deux heures. Une rêverie se prouve en l'écrivant, et ne se
  raconte jamais comme une nouvelle (rien de neuf n'est arrivé). Le début de
  sa journée flotte un peu d'un jour à l'autre (une gigue tirée de la date :
  rejouable).
Le **titre** est le sien (« Repenser à ce qu'Adrien m'a confié ») ; ce qui l'a
fait naître (ses mots à lui, un titre d'article) est gardé à part et **cité**
au travail, jamais donné comme le but. Une exploration n'hérite de sa source
que la **lecture** (ses flux, la caméra) : jamais d'outil qui écrit ou envoie.
Ce qu'elle vient de clore ne se rouvre pas avant un jour (le même sujet :
une inquiétude redite par la même personne n'est pas une nouvelle affaire) ;
après un blocage, elle met six heures à entreprendre autre chose.

**Reprendre** : une attente nominative (« j'attends la réponse d'Adrien »)
se lève dès qu'Adrien écrit — enfin — sans attendre l'échéance.

**Clore** : un rappel dit (abouti) ou qui n'a pas pu l'être (échec) ; un but
à bout de pas, ou qui n'a rien conclu trois pas de suite (bloqué) ; une
exploration dont l'envie s'est usée (abandonnée), ou **devenue un projet**
(annulée, sans émotion : elle continue là-bas) ; un but dont le modèle ne
répond plus (échec, sans reproche). Un but suspendu par un opérateur est
figé : ni reprise d'attente, ni clôture, avant qu'il ne le reprenne.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from mika.contracts import attention as attention_c
from mika.contracts import body as body_c
from mika.contracts import expression as expression_c
from mika.contracts import forge as forge_c
from mika.contracts import goals as c
from mika.contracts import identity as identity_c
from mika.contracts import mcp as mcp_c
from mika.contracts import memory as memory_c
from mika.contracts import needs as needs_c
from mika.contracts import projects as projects_c
from mika.contracts import rss as rss_c
from mika.contracts import runtime as rt
from mika.contracts import self_ as self_c
from mika.contracts import social as social_c
from mika.contracts import transcript as transcript_c
from mika.contracts import web as web_c
from mika.faculties.goals.faculty import (
    AWAITED,
    CHECK_SOURCE,
    CURIOSITY_SOURCES,
    GOAL_PAUSED,
    GOAL_RESUMED,
    GOALS,
    PROMISE_SOURCE,
    REPAIR_SOURCE,
    Goal,
    GoalsState,
    budget,
    checks_this_week,
    curious_today,
    desire,
    live,
    musing,
    params,
    ready_to_undertake,
    subject_key,
    workable,
)
from mika.faculties.goals.tools import by_reflecting, closing
from mika.kernel.clock import DAY, HOUR, MINUTE, instant, local, within_daily_window
from mika.kernel.codec import h64
from mika.kernel.events import Content
from mika.kernel.faculty import CatchUp
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard, Superseded
from mika.kernel.language import english
from mika.ports.sql import alias_of
from mika.vocab import affect as A
from mika.vocab.interests import EXPLORE_WEIGHT, LIVED, InterestView, subject_of
from mika.vocab.people import is_identifiable
from mika.vocab.phrasebook import family, phrase
from mika.vocab.privacy import Sensitivity

SEEDING_ORIGINS = frozenset({attention_c.EXCHANGE, attention_c.REVISION, attention_c.SIGNAL})
#: une inquiétude, une peine, un doute, une frustration (quelque chose qui ne marche pas) donnent envie d'y voir clair,
#: entières ; les autres couleurs (la colère, le dégoût, la joie), à une part de leur intensité (``seed_other_share``,
#: ADR 0150)
SEEDING_EMOTIONS = frozenset({"sad", "anxious", "scared", "confused", "lonely", "melancholic", "thinking",
                              "surprised", "curious", "nostalgic", "frustrated"})
#: une exploration peut devenir un projet à elle (``start_project``) quand elle s'avère plus grosse qu'une envie ;
#: elle va voir sur le web comme elle le ferait en conversation (ADR 0105) — y repenser et rêvasser, non
#: (``REFLECT_BUNDLES``)
EXPLORE_BUNDLES = ("goals", "memory", "projects", mcp_c.WEB_BUNDLE)
#: repenser à ce qu'on lui a confié, à ce qu'elle croyait : sa tête et sa mémoire, rien d'autre — une réflexion ne
#: devient pas un projet (sonde réelle du 2026-10-03 : « je prépare un nouveau format de stream », inventé)
REFLECT_BUNDLES = ("goals", "memory")
#: les pensées dont le travail est d'y repenser (une séance : ``reflection_steps``)
REFLECTING_ORIGINS = frozenset({attention_c.EXCHANGE, attention_c.REVISION})
#: ce qu'elle déclare quand un sujet de conversation l'intéresse vraiment (assez pour en rêvasser après)
INTERESTED = frozenset({"curious", "excited"})
#: …au moins aussi fort
INTERESTED_FROM = 0.5
#: Une curiosité hérite seulement des sources qu'elle peut lire. La réparation des apps
#: passe par ses propres outils (REPAIR_BUNDLES).
READ_ONLY_SOURCES = frozenset({"rss", "camera"})
#: ce que ses apps lui signalent ne s'explore pas : leurs trouvailles se lisent dans l'app (et se racontent à qui son
#: projet concerne), leur panne a son propre chemin, direct (ADR 0104 — par une pensée, elle attendait un seuil et
#: devenait « en savoir plus »).
#: Ce qu'elle se dit elle-même d'un signal écrit par le code (``ThoughtReading.foreign`` faux : un lien qui change,
#: que c'est toujours elle qui écrit) non plus : rien à lire ailleurs — et l'exploration citait ses propres mots
#: comme venus d'ailleurs (audit des garde-fous, 2026-10-28). Ni ce qu'elle lit pour quelqu'un
#: (``ThoughtReading.errand``, ADR 0384) : le courrier d'un autre l'émeut parfois, elle n'enquête pas dessus sans
#: qu'on le lui demande
UNEXPLORED_SOURCES = frozenset({"forge"})
#: tenir une promesse de travail : de quoi se fabriquer un outil (la Forge) ou en faire un projet, et ses lectures
#: (ADR 0104)
PROMISE_BUNDLES = ("forge", *EXPLORE_BUNDLES)
#: réparer une de ses apps : la Forge, sa tête, sa mémoire (ADR 0104), et le web pour voir ce que la source est devenue
#: (ADR 0105)
REPAIR_BUNDLES = ("forge", "goals", "memory", mcp_c.WEB_BUNDLE)
ORIGINS = {attention_c.EXCHANGE: c.FROM_EXCHANGE, attention_c.REVISION: c.FROM_REVISION,
           attention_c.SIGNAL: c.FROM_SIGNAL}


def _busy(s: GoalsState, g: Goal) -> bool:
    return any(r.goal == g.id and r.purpose == "step" for r in s.running.values())


def _recently_closed(s: GoalsState, source: str, now: int, p: Any) -> bool:
    at = s.closed_sources.get(source)
    return at is not None and now - at < p.no_reopen_us


def _live_sources(s: GoalsState, now: int) -> set[str]:
    live_goals = [g for g in s.goals.values() if live(g, now) and g.source]
    return {g.source for g in live_goals} | {subject_key(g.source, g.about) for g in live_goals}


def _live_self(s: GoalsState, now: int) -> int:
    return sum(1 for g in s.goals.values() if live(g, now) and g.authority == c.SELF)


def inherited(source: str) -> tuple[str, ...]:
    """Les lots d'une exploration née d'un signal, sans emprunter les outils d'envoi de la source."""
    return tuple(sorted({*EXPLORE_BUNDLES, *({source} & READ_ONLY_SOURCES)}))


def jitter_min(frame: Frame, p: Any) -> int:
    """Le flottement du jour (minutes, dans ±``seed_jitter_min``), tiré de la date : le même jour donne toujours le
    même, un rejeu le retrouve."""
    span = p.seed_jitter_min
    if span <= 0:
        return 0
    return int(h64("début de journée", frame.local().date().isoformat()) % (2 * span + 1)) - span


def _day_start(frame: Frame, p: Any) -> int:
    return (p.seed_day_start_min + jitter_min(frame, p)) % (24 * 60)


def _daytime(frame: Frame, p: Any) -> bool:
    t = frame.local()
    return within_daily_window(t.hour * 60 + t.minute, _day_start(frame, p), p.seed_day_end_min)


def _day_opens(frame: Frame, p: Any) -> int | None:
    """L'instant où sa journée d'exploration s'ouvre aujourd'hui, s'il est encore à venir."""
    t = frame.local()
    start = _day_start(frame, p)
    opens = datetime(t.year, t.month, t.day, tzinfo=t.tzinfo) + timedelta(minutes=start)
    at = instant(opens)
    return at if at > frame.now else None


def _sources(frame: Any) -> tuple[str, ...]:
    """Où elle peut aller chercher du neuf maintenant : ses flux, s'ils ont quelque chose, et le web, s'il est
    actif (ADR 0160)."""
    try:
        headlines = frame.get(rss_c.HEADLINES)
    except KeyError:  # une composition sans flux
        headlines = ()
    try:
        web = frame.get(web_c.AVAILABLE)
    except KeyError:  # une composition sans le web
        web = False
    return (*(("rss",) if headlines else ()), *((mcp_c.WEB_BUNDLE,) if web else ()))


def explored_title(t: attention_c.ThoughtReading, name: str) -> str:
    """Le titre d'une exploration née d'une pensée : **ses** mots, jamais ceux qu'on lui a dits ou qu'elle a lus
    (ceux-là sont gardés à part, et cités)."""
    if t.origin == attention_c.SIGNAL:
        return family("goals.title.noticed_in").get(t.bundle) or phrase("goals.title.noticed")
    if t.origin == attention_c.REVISION:
        return phrase("goals.title.revision")
    if t.about:
        return phrase("goals.title.confided", name=name) if name else phrase("goals.title.confided_unnamed")
    return phrase("goals.title.thought")


def inquiry_expected(view: Any, goal: Goal) -> bool:
    """Le sujet reste demandé et aucun des accès prévus à l'ouverture n'a été retiré."""
    if goal.project_trial:
        return goal.id in view.get(self_c.AWAITED_PROJECTS) and goal.bundles == ("goals", "projects")
    return (goal.id in view.get(self_c.AWAITED_READINGS)
            and set(goal.bundles) - {"goals"} <= set(_sources(view)))


def _eligible(s: GoalsState, view: Any, now: int, p: Any) -> tuple[InterestView, ...]:
    busy = _live_sources(s, now)
    return tuple(i for i in view.get(self_c.INTERESTS) if i.follow and i.source not in busy
                 and (not (last := s.explored.get(i.source)) or now - last >= p.interest_rest_us))


@GOALS.fact(c.RESEARCH_TOPICS, reads=[self_c.INTERESTS, rss_c.HEADLINES, web_c.AVAILABLE])
def _topics(s: GoalsState, cx) -> tuple[InterestView, ...]:
    """La même offre qu'au tirage. Ni rêverie sans source, ni sujet venu de quelqu'un."""
    return _local_topics(s, cx) if _sources(cx.facts) else ()


@GOALS.fact(c.LOCAL_TOPICS, reads=[self_c.INTERESTS])
def _local_topics(s: GoalsState, cx) -> tuple[InterestView, ...]:
    p = params(cx.params)
    if not p.musings_per_day or not p.live_self_max or not p.steps_per_hour:
        return ()
    return tuple(i for i in _eligible(s, cx.facts, cx.now, p) if not i.about and i.born_seq)


@GOALS.process("goals.seed", wake_on=[attention_c.THOUGHT_BORN, attention_c.DWELT, needs_c.FELT, self_c.INQUIRED,
                                      *body_c.ALL,
                                      memory_c.PROMISE_NOTICED, *c.ALL], catch_up=CatchUp.ONCE,
               max_quantum_s=1800, priority=60)
class Seed:
    def __init__(self) -> None:
        #: sa curiosité n'a rien trouvé à ouvrir : elle ne recherche pas avant cet instant
        self.idle_until = 0
        #: les promesses dont le texte s'est effacé (oubliées avec quelqu'un) : il n'y a plus rien à tenir
        self.unreadable: set[int] = set()

    def _owed(self, s: GoalsState, frame: Frame) -> memory_c.PendingPromise | None:
        """Une promesse de travail faite à qui s'occupe d'elle et que rien n'a mise en route — ni exploration
        vivante, ni close depuis : la plus ancienne d'abord (ADR 0104). Une promesse à une amie reste une promesse
        (elle la tient en le lui disant), pas un travail qu'on lui donne. Une promesse sous condition (« une fois que
        tu m'auras donné le domaine ») n'a rien à mettre en route : ce qu'elle attend n'est pas arrivé (ADR 0401)."""
        busy = _live_sources(s, frame.now)
        owed: dict[int, memory_c.PendingPromise] = {}
        # un projet à elle, ouvert pour cette personne peu avant que la promesse soit relevée : le travail est déjà
        # en route (sonde du 12 octobre : le filet ouvrait une exploration qui bâtissait l'app hors du projet)
        started = [(p.created_at, p.about) for p in frame.get(projects_c.LIVE) if p.authority == projects_c.SELF]
        for owner in frame.get(identity_c.OWNERS):
            for pr in frame.get(memory_c.PROMISES_TO(owner)) or ():
                source = f"{PROMISE_SOURCE}{pr.id}"
                underway = any(owner in about and 0 <= pr.at - at <= DAY for at, about in started)
                if pr.work and not pr.conditional and pr.text_ref and pr.id not in self.unreadable and source not in busy \
                        and source not in s.explored and not underway:
                    owed[pr.id] = pr
        return min(owed.values(), key=lambda pr: (pr.at, pr.id), default=None)

    def _broken(self, s: GoalsState, frame: Frame) -> forge_c.AppView | None:
        """Une de ses apps en panne qui ne vit dans aucun projet (un projet répare les siennes) et qu'aucun opérateur
        n'a arrêtée, dont cette panne-là n'a pas encore été prise en main (ADR 0104)."""
        busy = _live_sources(s, frame.now)
        for a in frame.get(forge_c.APPS) or ():
            source = f"{REPAIR_SOURCE}{a.name}@{a.version}"
            if forge_c.failure(a) and not a.held and not a.project and source not in busy and source not in s.explored:
                return a
        return None

    async def _keep(self, ctx: Any, frame: Frame, p: Any, pr: memory_c.PendingPromise) -> bool:
        """Mettre une promesse de travail en route : une exploration qui a de quoi se fabriquer un outil."""
        store = ctx.ports.get("store")
        text = store.content([pr.text_ref]).get(pr.text_ref) if store is not None else None
        if not text:
            self.unreadable.add(pr.id)
            return False
        owner = frame.get(identity_c.PERSON(pr.to)) or pr.to
        name = identity_c.person_name(frame, owner)
        level = max(int(Sensitivity.PERSONAL), pr.sensitivity)
        source = f"{PROMISE_SOURCE}{pr.id}"
        title = phrase("goals.title.promised", name=name) if name else phrase("goals.title.promised_unnamed")
        await ctx.emit(c.GOAL_OPENED.draft(
            kind=c.EXPLORATION, authority=c.SELF, title=Content.of(title, level=level),
            details=Content.of(text, level=level), owner=owner, about=(owner,),
            bundles=tuple(sorted({*PROMISE_BUNDLES, *_sources(frame)})), max_steps=p.exploration_steps,
            source=source, sensitivity=level, desire=0.8, origin=c.FROM_PROMISE, origin_at=pr.at,
            dedupe_key=f"but:{source}"))
        return True

    def _thoughts(self, s: GoalsState, frame: Frame, p: Any) -> list[attention_c.ThoughtReading]:
        busy = _live_sources(s, frame.now)
        return [t for t in frame.get(attention_c.THOUGHTS)
                if t.origin in SEEDING_ORIGINS
                and t.intensity * (1.0 if t.emotion in SEEDING_EMOTIONS else p.seed_other_share) >= p.seed_thought_from
                and not (t.origin == attention_c.SIGNAL
                         and (t.bundle in UNEXPLORED_SOURCES or not t.foreign or t.errand))
                and not {f"thought:{t.id}", subject_key(f"thought:{t.id}", t.about)} & busy
                and not _recently_closed(s, subject_key(f"thought:{t.id}", t.about), frame.now, p)]

    def _curious(self, s: GoalsState, frame: Frame, p: Any, *, anytime: bool = False) -> bool:
        """Sa curiosité la tient, en journée, ne lui a pas déjà fait ouvrir assez de choses aujourd'hui, et pas
        à l'instant : ses rêveries s'espacent sur la journée."""
        if frame.get(needs_c.NEEDS).curiosity < p.seed_curiosity_from:
            return False
        if not anytime and not _daytime(frame, p):
            return False
        return not capped(s, frame, p) and (anytime or frame.now >= spaced_until(s, p))

    def _interest(self, s: GoalsState, frame: Frame, p: Any, requested: tuple[int, ...] = ()) -> InterestView | None:
        choices = _eligible(s, frame, frame.now, p)
        # Mika a déjà choisi ces sujets. Ils se départagent au même tirage et dans le créneau ordinaire.
        if requested:
            choices = tuple(i for i in choices if not i.about and i.topic in requested) or choices
        options: list[tuple[float, InterestView]] = []
        for interest in choices:
            last = s.explored.get(interest.source, 0)
            # ce qu'elle a délaissé l'attire davantage (jamais exploré : comme une semaine), sans ordre fixe — un
            # tourniquet sur la liste de sa persona, un sujet par jour dans l'ordre, se reconnaît (sonde du 2026-10-02)
            # ; ce qui la passionne en ce moment, deux fois plus, ce qui s'est endormi, quatre fois moins (ADR 0089)
            idle_days = (frame.now - last) / DAY if last else 7.0
            options.append(((1.0 + min(7.0, idle_days)) * EXPLORE_WEIGHT[interest.level] * interest.follow, interest))
        if not options:
            return None
        hour = frame.local().replace(minute=0, second=0, microsecond=0).isoformat()
        pick = random.Random(h64("intérêt", hour)).random() * sum(w for w, _i in options)
        for weight, interest in options:
            pick -= weight
            if pick <= 0:
                return interest
        return options[-1][1]

    def _check(self, s: GoalsState, frame: Frame, p: Any) -> memory_c.LifeEvent | None:
        """Un moment du monde qui lui tient à cœur, passé sans qu'elle sache comment il a tourné, pas encore vérifié,
        tant qu'il lui reste des vérifications cette semaine (ADR 0086)."""
        if p.checks_per_week <= 0 or checks_this_week(s, frame.now) >= p.checks_per_week or not _daytime(frame, p):
            return None
        busy = _live_sources(s, frame.now)
        return next((ev for ev in frame.get(memory_c.TO_CHECK) or ()
                     if f"{CHECK_SOURCE}{ev.key}" not in s.explored and f"{CHECK_SOURCE}{ev.key}" not in busy), None)

    def next_due(self, s: GoalsState, frame: Frame, last_run: int | None) -> int | None:
        p = params(frame.env.params_of("goals", frame.root))
        if frame.get(body_c.SLEEP) is not body_c.SleepPhase.AWAKE or _live_self(s, frame.now) >= p.live_self_max:
            return None
        if self._owed(s, frame) is not None or self._broken(s, frame) is not None:
            # ce qu'elle a promis, et son app qui ne marche plus, ne font pas la queue derrière ses envies
            return frame.now
        times = [t.born_at + p.seed_thought_age_us for t in self._thoughts(s, frame, p)]
        if self._check(s, frame, p) is not None:
            times.append(frame.now)
        if self._curious(s, frame, p, anytime=True):
            if _daytime(frame, p):
                times.append(max(frame.now, self.idle_until, spaced_until(s, p)))
            elif opens := _day_opens(frame, p):
                times.append(max(opens, spaced_until(s, p)))  # sa journée s'ouvre plus tard : elle s'y mettra alors
        if not times:
            return None
        return max(frame.now, min(times), ready_to_undertake(s, p))

    async def run(self, ctx: Any) -> None:
        frame: Frame = ctx.frame
        s: GoalsState = ctx.state
        p = params(frame.env.params_of("goals", frame.root))
        if frame.get(body_c.SLEEP) is not body_c.SleepPhase.AWAKE or _live_self(s, frame.now) >= p.live_self_max:
            return
        owed = self._owed(s, frame)
        if owed is not None and await self._keep(ctx, frame, p, owed):
            return
        broken = self._broken(s, frame)
        if broken is not None:
            source = f"{REPAIR_SOURCE}{broken.name}@{broken.version}"
            await ctx.emit(c.GOAL_OPENED.draft(
                kind=c.EXPLORATION, authority=c.SELF, title=Content.of(phrase("goals.title.repair",
                                                                              title=broken.title), level=0),
                details=Content.of(forge_c.failure(broken), level=0), bundles=REPAIR_BUNDLES,
                max_steps=p.exploration_steps,
                source=source, sensitivity=0, desire=0.8, origin=c.FROM_REPAIR, origin_at=frame.now,
                dedupe_key=f"but:{source}"))
            return
        if frame.now < ready_to_undertake(s, p):
            return  # une chose à la fois, et plus lentement après un échec
        store = ctx.ports.get("store")
        for t in self._thoughts(s, frame, p):
            if frame.now - t.born_at < p.seed_thought_age_us:
                continue
            text = store.content([t.text_ref]).get(t.text_ref) if store is not None and t.text_ref else None
            if not text:
                continue
            source = f"thought:{t.id}"
            # y repenser se fait en une séance, sa tête et sa mémoire pour seuls outils ; une curiosité née d'un
            # signal, elle, va lire ailleurs
            reflecting = t.origin in REFLECTING_ORIGINS
            owner = t.about[0] if t.about else None
            await ctx.emit(c.GOAL_OPENED.draft(
                kind=c.EXPLORATION, authority=c.SELF,
                title=Content.of(explored_title(t, identity_c.person_name(frame, owner or "")), level=t.sensitivity),
                details=Content.of(text, level=t.sensitivity), owner=owner, about=t.about,
                bundles=REFLECT_BUNDLES if reflecting else inherited(t.bundle),
                max_steps=p.reflection_steps if reflecting else p.exploration_steps, source=source,
                sensitivity=t.sensitivity, desire=round(min(1.0, 0.4 + t.intensity), 4),
                origin=ORIGINS.get(t.origin, t.origin), origin_at=t.born_at, lineage=t.lineage,
                dedupe_key=f"but:{source}"))
            return
        check = self._check(s, frame, p)
        text = store.content([check.text_ref]).get(check.text_ref) if check is not None and store is not None \
            and check.text_ref else None
        if check is not None and text:
            # aller voir comment ça a tourné, dans ce qu'elle peut lire : ce qu'elle y lira, la nuit le constatera
            source = f"{CHECK_SOURCE}{check.key}"
            await ctx.emit(c.GOAL_OPENED.draft(
                kind=c.EXPLORATION, authority=c.SELF, title=Content.of(phrase("goals.title.check", text=text), level=0),
                details=Content.of(text, level=0), bundles=tuple(sorted({*EXPLORE_BUNDLES, *_sources(frame)})),
                max_steps=p.check_steps, source=source, sensitivity=0, origin=c.FROM_CHECK, origin_at=frame.now,
                desire=round(min(1.0, 0.4 + check.importance / 2), 4), dedupe_key=f"but:{source}"))
            return
        if not self._curious(s, frame, p):
            return
        # ce qui l'a touchée d'abord (ce qu'une amie lui a fait découvrir, un sujet qui l'a enthousiasmée), ses
        # centres d'intérêt de toujours en dernier (sonde réelle du 2026-10-03 : cuisine, café, bidouille en
        # tourniquet, sans lien avec la city pop dont Inès venait de lui parler)
        talk = next(iter(talk_subjects(s, frame, store, p)), None)
        if talk is not None:
            await ctx.emit(_talk_musing(frame, talk, p))
            return
        advertised = _sources(frame)
        sources = tuple(b for b in advertised if (ctx.ports.get("feeds") is not None if b == "rss"
                                                   else web_c.can_research(ctx.ports.get("mcp"))))
        projects = frame.get(self_c.PROJECT_TOPICS)
        if not sources and not projects and not p.muse_on_interests:
            # sans flux ni web, un centre d'intérêt n'a nulle part où chercher du neuf : elle n'en fait rien plutôt
            # que de rêvasser autour (ADR 0160)
            self.idle_until = frame.now + HOUR
            return
        requested = frame.get(self_c.REQUESTED_TOPICS) if sources else projects
        view = self._interest(s, frame, p, requested)
        texts = store.content([r for r in (view.label_ref, view.detail_ref) if r]) \
            if view is not None and view.origin == LIVED and store is not None else {}
        # un intérêt vécu se dit par son sujet (le sien, dit par elle) ; oublié, il n'a plus rien à explorer
        interest = (view.line or texts.get(view.label_ref) or "") if view is not None else ""
        if not interest or not (sources or p.muse_on_interests or view.topic in projects):
            self.idle_until = frame.now + HOUR  # rien à rêvasser : elle ne recherche pas à chaque événement
            return
        source = view.source
        day = frame.local().date().isoformat()
        # Aucune raison privée, aucune ébauche, aucun identifiant de l’atelier ne passe dans le but.
        subject = of_words(lowered(subject_of(interest)))
        inquiry = view.topic in requested
        trial = view.topic in projects
        if trial:
            title = phrase("goals.title.interest_project", subject=subject)
            bundles = ("goals", "projects")
        elif sources:
            title = phrase("goals.title.interest_search", subject=subject)
            bundles = ("goals", *sources) if inquiry else tuple(sorted({*EXPLORE_BUNDLES, *sources}))
        else:
            title = phrase("goals.title.interest_muse", subject=subject)
            bundles = REFLECT_BUNDLES
        draft = c.GOAL_OPENED.draft(
            kind=c.EXPLORATION, authority=c.SELF, title=Content.of(title, level=0),
            details=None if inquiry else Content.of(texts.get(view.detail_ref) or interest, level=0), about=view.about,
            bundles=bundles,
            reading_only=inquiry and not trial, project_trial=trial,
            max_steps=p.exploration_steps if sources or trial else p.musing_steps, source=source, sensitivity=0,
            origin=c.FROM_INTEREST, origin_at=frame.now, musing=not sources and not trial,
            desire=round(min(1.0, frame.get(needs_c.NEEDS).curiosity), 4), dedupe_key=f"but:{source}:{day}")
        if inquiry:
            options = c.LOCAL_TOPICS if trial else c.RESEARCH_TOPICS
            guard = Guard("exploration choisie", reads=(self_c.REQUESTED_TOPICS, self_c.PROJECT_TOPICS, options),
                          predicate=lambda v: view in v.get(options) and (trial or _sources(v) == advertised))
            try:
                await ctx.emit(draft, guard=guard)
            except Superseded:
                return
        else:
            await ctx.emit(draft)


def capped(s: GoalsState, frame: Frame, p: Any) -> bool:
    """Sa curiosité lui a déjà fait ouvrir assez de choses aujourd'hui (``musings_per_day``)."""
    tz = frame.env.tz_of(frame.root)
    day = frame.local().date().isoformat()
    return curious_today(s, day, lambda t: local(t, tz).date().isoformat()) >= p.musings_per_day


def spaced_until(s: GoalsState, p: Any) -> int:
    """Pas avant cet instant : ses rêveries s'étalent sur sa journée (deux par jour : une le matin, une
    l'après-midi), plutôt que deux d'affilée puis plus rien jusqu'au lendemain."""
    last = max((at for source, at in s.explored.items() if source.startswith(CURIOSITY_SOURCES)), default=0)
    if not last or p.musings_per_day <= 0:
        return 0
    span = (p.seed_day_end_min - p.seed_day_start_min) % (24 * 60) or 24 * 60
    return last + max(p.seed_spacing_us, span * MINUTE // p.musings_per_day)


@dataclass(frozen=True, slots=True)
class Talk:
    """Un sujet de conversation qui l'a intéressée : le message de la personne, et ce qui en fait une graine."""

    message: int
    at: int
    person: str
    text: str
    public: bool
    interest: float
    #: une amie ou une proche
    close: bool


def talk_subjects(s: GoalsState, frame: Frame, store: Any, p: Any) -> list[Talk]:
    """Ce qui l'a intéressée en répondant. À intensité égale, la proximité puis la date départagent."""
    if store is None or p.talk_lookback_us <= 0:
        return []
    a, u = alias_of(transcript_c.thread_table(), "a"), alias_of(transcript_c.thread_table(), "u")
    # départagé par la réponse : deux paroles qui répondent au même message, la première dit ce qu'elle a ressenti
    # en le lisant (sur les deux moteurs) ; un échange en mode pro est un travail, pas une graine (ADR 0116)
    rows = store.query_mind(
        select(u.c.id, u.c.at, u.c.person, u.c.room, u.c.text, a.c.emotion, a.c.emotion_intensity)
        .select_from(a.join(u, u.c.id == a.c.reply_to))
        .where(a.c.role == "assistant", a.c.at >= frame.now - p.talk_lookback_us, u.c.role == "user",
               u.c.mode.is_(None), a.c.mode.is_(None), u.c.strand.is_(None), a.c.strand.is_(None),
               transcript_c.conveyed(a), a.c.restricted.is_not(True))
        .order_by(u.c.id.desc(), a.c.id).limit(60))
    busy = _live_sources(s, frame.now)
    seen: set[int] = set()
    out: list[Talk] = []
    for mid, at, handle, room, text, emotion, intensity in rows:
        source = f"talk:{mid}"
        if mid in seen or source in s.explored or source in busy or _recently_closed(s, source, frame.now, p):
            continue
        seen.add(mid)
        if not handle or not is_identifiable(handle):
            continue
        said = str(text or "").strip()
        felt = A.emotion_of(emotion or "")
        strength = float(intensity or 0)
        if not said or felt not in INTERESTED or strength < INTERESTED_FROM:
            continue
        person = frame.get(identity_c.PERSON(handle))
        close = frame.get(social_c.CLOSENESS(person)) in (social_c.FRIEND, social_c.CLOSE)
        out.append(Talk(int(mid), int(at), person, said, room is not None, strength, close))
    return sorted(out, key=lambda x: (-x.interest, not x.close, -x.at))


def _talk_musing(frame: Frame, talk: Talk, p: Any) -> Any:
    """Rêvasser à ce dont on lui a parlé : le titre est le sien, ce qu'on lui a dit est gardé à part (cité au
    travail) ; ce que la personne a dit la concerne — un message privé est personnel."""
    name = identity_c.person_name(frame, talk.person)
    level = int(Sensitivity.ANODYNE if talk.public else Sensitivity.PERSONAL)
    title = phrase("goals.title.talk", name=name) if name else phrase("goals.title.talk_unnamed")
    return c.GOAL_OPENED.draft(
        kind=c.EXPLORATION, authority=c.SELF, title=Content.of(title, level=level),
        details=Content.of(talk.text[:600], level=level), owner=talk.person, about=(talk.person,),
        bundles=REFLECT_BUNDLES, max_steps=p.musing_steps, source=f"talk:{talk.message}", sensitivity=level,
        origin=c.FROM_TALK, origin_at=talk.at, musing=True,
        desire=round(min(1.0, frame.get(needs_c.NEEDS).curiosity), 4), dedupe_key=f"but:talk:{talk.message}")


#: une voyelle élide « de » (pas un h : « de Hollow Knight »)
_VOWELS = "aeiouàâäéèêëîïôöùûüœæ"


def of_words(words: str) -> str:
    """« de » devant un sujet, à la française : « du gaming », « de la cuisine », « des jeux rétro », « de l'art »,
    « d'Outer Wilds », « de Zelda » — en anglais, le sujet seul (la phrase qui le reçoit dit le reste)."""
    if english():
        return words
    head, _, rest = words.partition(" ")
    low = head.lower()
    if low == "le" and rest:
        return f"du {rest}"
    if low == "les" and rest:
        return f"des {rest}"
    if low in ("la", "l'") or low.startswith("l'"):
        return f"de {words}"
    if words[:1].lower() in _VOWELS and words[:1]:
        return f"d'{words}"
    return f"de {words}"


def lowered(words: str) -> str:
    """« Les jeux rétro » au milieu d'une phrase : « les jeux rétro » (un nom propre garde sa majuscule)."""
    if len(words) > 1 and words[0].isupper() and words[1:2].islower():
        first = words.split(" ", 1)[0]
        if first.lower() in ("le", "la", "les", "l'", "un", "une", "des", "du", "de", "the", "a", "an", "some"):
            return words[0].lower() + words[1:]
    return words


def answered(s: GoalsState, frame: Frame) -> list[Goal]:
    """Les buts en attente nominative dont la personne a écrit depuis."""
    out = []
    for g in sorted(s.goals.values(), key=lambda g: g.id):
        if g.status != c.WAITING or g.paused_at or not g.wait_for or g.waiting_until <= frame.now:
            continue
        if identity_c.last_heard(frame, g.wait_for) > g.waiting_since:
            out.append(g)
    return out


def closures(s: GoalsState, frame: Frame) -> list[tuple[Goal, str, str]]:
    """Ce qui doit se clore maintenant : (but, statut, raison). Un but suspendu
    est figé : rien ne le clôt (ni l'heure passée, ni l'envie) avant sa reprise."""
    p = params(frame.env.params_of("goals", frame.root))
    now = frame.now
    out: list[tuple[Goal, str, str]] = []
    for g in sorted(s.goals.values(), key=lambda g: g.id):
        if g.kind == c.PROJECT and live(g, now):  # même suspendu : il n'a plus de faculté pour le reprendre
            out.append((g, c.CANCELLED, "les projets ont désormais leur faculté à part (ADR 0031)"))
            continue
        if not workable(g, now):
            continue
        if g.kind == c.EXPLORATION and g.became and not _busy(s, g):  # elle continue là-bas, sans émotion
            out.append((g, c.CANCELLED, f"devenue un projet (n° {g.became})"))
            continue
        if g.kind == c.REMINDER:
            if g.delivered:
                out.append((g, c.ACHIEVED, "rappel dit"))
            elif g.attempts >= p.remind_attempts:
                out.append((g, c.FAILED, f"pas pu le dire ({g.attempts} tentatives)"))
            elif g.due is not None and now - g.due > p.remind_too_late_us:
                out.append((g, c.FAILED, "transmission non confirmée" if g.spoken else "trop tard pour le dire"))
            continue
        if _busy(s, g):
            continue
        if (g.reading_only or g.project_trial) and not inquiry_expected(frame, g):
            out.append((g, c.CANCELLED, "exploration sans suite" if g.project_trial else "lecture sans suite"))
        elif g.failures >= p.failures_before_failed:
            out.append((g, c.FAILED, "le modèle ne répond pas"))
        elif musing(g) and (g.silent >= p.silent_before_blocked or g.steps >= budget(g, p)
                            or desire(g, now, p) < p.abandon_below):
            # rêvasser ne se rate pas : une rêverie qui ne donne rien, ou dont l'envie passe, se dissipe — sans
            # « je bloque », sans frustration ni mélancolie
            out.append((g, c.ABANDONED, c.DISSIPATED))
        elif by_reflecting(g) and (g.silent >= p.silent_before_blocked or g.steps >= budget(g, p)
                                or desire(g, now, p) < p.abandon_below):
            # repenser à ce qu'on lui a confié ne se rate pas non plus (ADR 0053) : une réflexion qui n'a rien donné en
            # sa séance en reste là, comme une rêverie qui se dissipe — sans « Je bloque sur : Repenser à ce que Sam
            # m'a confié », ni frustration ; la pensée d'où elle venait, elle, demeure
            out.append((g, c.ABANDONED, c.LET_GO))
        elif g.silent >= p.silent_before_blocked:
            out.append((g, c.STUCK, f"{g.silent} séances de suite sans rien conclure"))
        elif g.steps >= budget(g, p):
            out.append((g, c.STUCK, "à bout de séances sans en venir à bout"))
        elif g.kind == c.EXPLORATION and desire(g, now, p) < p.abandon_below:
            out.append((g, c.ABANDONED, "l'envie s'est usée"))
    return out


def _worn_out_at(g: Goal, p: Any) -> int | None:
    """L'instant où l'envie d'une exploration passe sous le seuil d'abandon."""
    if g.kind != c.EXPLORATION or g.desire <= p.abandon_below:
        return None if g.kind != c.EXPLORATION else g.desire_at
    if p.abandon_below <= 0.0:
        return None  # sans seuil, l'envie ne s'use jamais : rien à planifier (et pas de division par zéro)
    return g.desire_at + math.ceil(p.desire_half_life_us * math.log2(g.desire / p.abandon_below))


@GOALS.process("goals.tend", wake_on=[*c.ALL, GOAL_PAUSED, GOAL_RESUMED, rt.EPISODE_STARTED, rt.EPISODE_ENDED,
                                      rt.UTTERANCE, expression_c.HANDED_OVER, rt.PERCEPTION_RECEIVED],
               catch_up=CatchUp.ONCE, max_quantum_s=3600, priority=40)
class Tend:
    def next_due(self, s: GoalsState, frame: Frame, last_run: int | None) -> int | None:
        if closures(s, frame) or answered(s, frame):
            return frame.now
        p = params(frame.env.params_of("goals", frame.root))
        times = []
        for g in s.goals.values():
            if not workable(g, frame.now):
                continue
            worn = _worn_out_at(g, p)
            if worn is not None:
                times.append(worn)
            if g.kind == c.REMINDER and g.due is not None and not g.delivered:
                times.append(g.due + p.remind_too_late_us + 1)
        return max(frame.now, min(times)) if times else None

    async def run(self, ctx: Any) -> None:
        frame: Frame = ctx.frame
        released = [AWAITED.draft(goal=g.id, person=g.wait_for or "", dedupe_key=f"attente:{g.id}:{g.waiting_since}")
                    for g in answered(ctx.state, frame)]
        if released:
            await ctx.emit(*released)
            frame = ctx.frame
        todo = closures(ctx.frame.state("goals"), frame)
        if not todo:
            return
        drafts = [closing(ctx, g, status, reason=reason) for g, status, reason in todo]
        # une clé par état du but : rouvert puis reclos, il a changé depuis (la réouverture repose l'ancre de
        # l'envie, puis les séances avancent) ; la même clé serait dédoublonnée, rien ne s'écrirait, et le but
        # resterait vivant pour toujours sans plus aucune séance possible
        drafts = [replace(d, dedupe_key=f"clôture:{g.id}:{g.steps}:{g.silent}:{g.failures}:{g.desire_at}")
                  for d, (g, _, _) in zip(drafts, todo, strict=True)]
        # un ancien projet se clôt même suspendu ; les autres, tant qu'ils sont actifs ou en attente
        live_now = tuple((g.id, c.LIVE_STATUSES if g.kind == c.PROJECT else (c.ACTIVE, c.WAITING))
                         for g, _, _ in todo)
        try:
            await ctx.emit(*drafts, guard=Guard("buts vivants", predicate=lambda view, ids=live_now: all(
                view.get(c.STATUS(i)) in allowed for i, allowed in ids)))
        except Superseded:
            return  # Une séance a clos un but entre-temps. Le prochain passage relit les autres.
