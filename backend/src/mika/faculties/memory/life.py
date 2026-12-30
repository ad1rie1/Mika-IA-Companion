"""La vie des autres : leurs moments, repris, et le temps d'un moment.

**Un moment repris.** Ce qu'une amie lui avait dit de prévu (« jeudi, mon
entretien chez Ubisoft »), ou ce qui dure dans sa vie (« Moustache est
malade »), est *repris* quand l'une ou l'autre en reparle en mots, une fois le
moment passé (une situation : une fois apprise) : elle lui demande « alors, cet
entretien ? », ou la personne lui raconte d'elle-même « l'entretien s'est bien
passé ». C'est un jugement enregistré (``memory.moment_followed``) — un
radical propre au moment en commun, son prénom mis à part —, jamais « elle l'avait
sous les yeux » : une initiative partie pour autre chose, qui l'avait en bas de
son état sans en parler, ne l'éteint plus (audit HUM-1). Les mots de la
personne se jugent à leur arrivée (un interprète : sa réponse le sait déjà),
les siens après coup (``memory.follow``, qui relit ce qu'elle a dit).

**Quand un moment s'ouvre.** Un moment « jour entier » (« le véto, ce
midi ») a pour instant la fin d'après-midi de ce jour-là ; mais ce que la
personne en raconte **ce jour-là** (« le véto dit insuffisance rénale ») le
reprend déjà — sinon, le lendemain, elle lui demandait comment ça s'était passé
(sonde réelle du 2026-10-03). Un moment qui se fête (un anniversaire) s'ouvre
au début de sa journée, pour l'une comme pour l'autre : ses vœux (« joyeux
anniversaire ! ») le reprennent. Une date qui revient chaque année se juge à
son occurrence de cette année : ses vœux de l'an dernier ne la reprennent pas.

**Comment un moment a tourné.** ``resolution`` l'écrit d'une seule façon,
avec ce qu'elle en attendait et de qui elle l'apprend (ADR 0086) : la
consolidation et la relecture de la nuit le disent pareil.

**Le temps d'un moment.** Ce module dit aussi, pour tous ceux qui le lisent — le rappel et ses sections, ce que le
code garde d'une relecture, les promesses —, depuis quand un moment passé peut être repris (``opens_at``), s'il peut
encore l'être (``open_moment`` ; une situation qui dure se suit tant qu'on en parle : ``still_followed``), si deux
instants tombent le même jour (``same_day``), si elles viennent d'en reparler ou si la personne vient de le dire
fini (``followed_lately``, ``ended_lately``), s'il se passe aujourd'hui
(``happens_today``) et quand il est, dit comme on le dit (``moment_when``). Le moment tel qu'il se présente à un
instant — sa prochaine occurrence, sa fin — est dans ``faculty.py`` (``occurrence``, ``over``, ``events_at``,
``day_of``), que lisent aussi les faits.

Ses promesses — les tenir au moment dit, les laisser filer — sont dans ``promises.py``, qui lit d'ici ``same_task``
(deux phrases qui parlent de la même chose à faire) et ``same_day``.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from sqlalchemy import select

from mika.contracts import expression as expression_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as c
from mika.contracts import runtime as rt
from mika.contracts import self_ as self_c
from mika.contracts import transcript as transcript_c
from mika.faculties.memory import likelihood as lk
from mika.faculties.memory import timespan
from mika.faculties.memory.faculty import MEMORY, MemoryState, day_of, events_at
from mika.faculties.memory.lines import when_words
from mika.faculties.memory.params import MemoryParams, params
from mika.kernel.clock import DAY, HOUR, local
from mika.kernel.events import Draft
from mika.kernel.faculty import CatchUp
from mika.kernel.frame import Frame
from mika.kernel.language import english
from mika.vocab.affect import facets_valence
from mika.vocab.days import mentioned_days
from mika.vocab.episodes import Kind
from mika.vocab.people import is_identifiable
from mika.vocab.words import fold, stems, takes_up

#: des vœux (replié, sans accents) : « joyeux anniv ! », « bon anniversaire », « félicitations », « tous mes vœux »
_WISHES = re.compile(r"\b(?:joyeux|joyeuse|bon|bonne|happy)\s+(?:anniv\w*|fete|birthday|mariage|noel)\b|"
                     r"\bfelicit\w*|\bcongrat\w*|\bhappy\s+(?:\w+\s+)?(?:bday|anniversary|christmas|new year|wedding)\b|"
                     r"\b(?:all the best|best wishes|many happy returns)\b|\b(?:tous\s+)?mes\s+(?:meilleurs\s+)?voeux\b|\bjoyeux\s+\d+\s+ans\b")
#: un moment dont elles viennent de reparler (``moment_followed`` : en mots, pas seulement montré) reste sous ses
#: yeux le temps de la conversation — sans la consigne de demander, c'est fait
FOLLOWED_KEEP_US = 2 * HOUR
#: les mots d'une tâche, de sa date, du rappel lui-même (des radicaux) : deux tâches ne se ressemblent pas pour
#: avoir le même jour ou le même verbe
_TASK_STEMS = frozenset({"rappel", "penser", "oublie", "noubli", "prendr", "lundi", "mardi", "mercre", "jeudi",
                         "vendre", "samedi", "dimanc", "demain", "matin", "soir", "soiree", "heure", "heures",
                         "aprem", "midi", "rendez"}
                        | (set(stems("remind reminder remember forget think take make call book monday tuesday "
                                     "wednesday thursday friday saturday sunday tomorrow tonight today morning "
                                     "afternoon evening hour hours oclock appointment")) if english() else set()))


def wishes(said: str) -> bool:
    """Des vœux : « joyeux anniversaire ! », « bon anniv », « félicitations »."""
    return bool(_WISHES.search(fold(said)))


def takes_up_moment(ev: c.LifeEvent, moment: str, said: str, names: Iterable[str] = ()) -> bool:
    """Ce qui est dit reprend-il ce moment ? Pour un moment qui se fête, des vœux suffisent (« bon anniv ! »
    n'a pas le radical d'« anniversaire »)."""
    return takes_up(moment, said, names) or (ev.festive and wishes(said))


def _taken_up(moments: Sequence[c.LifeEvent], texts: Mapping[str, str], said: str,
              names: Iterable[str], at: int, frame: Frame, *, hers: bool = False) -> list[c.LifeEvent]:
    """Un mot commun à deux fils ne suffit à reprendre ni l'un ni l'autre. Avec deux rendez-vous, « le
    rendez-vous chez le dentiste » laisse celui du garage ouvert. On peut aussi nommer les deux."""
    if not moments:
        return []
    tz = frame.env.tz_of(frame.root)
    ignore = {st for name in names if name for st in stems(name)}
    topics = {m.id: stems(texts.get(m.text_ref) or "") - ignore for m in moments}
    found = set()
    # La date qualifie sa phrase, à l'heure où elle a été dite, même lors d'une relecture tardive.
    # Plusieurs dates dans une seule phrase restent à départager par la consolidation.
    for sentence in re.split(r"[.!?;\n]+", said):
        heard = stems(sentence)
        if not heard and not wishes(sentence):
            continue
        days = mentioned_days(sentence, at, tz)
        hits = {m.id: heard & topics[m.id] for m in moments
                if m.ongoing or not days or days == {local(m.when, tz).date()}}
        count = Counter(st for match in hits.values() for st in match)
        unique = {m.id for m in moments if m.id in hits and (
            any(count[st] == 1 for st in hits[m.id]) or (m.festive and wishes(sentence)))}
        if hers and not unique and not days:
            # Deux occurrences du même sujet se disputent les mêmes mots. Sa question peut répondre à
            # l'unique demande du jour, même si elle tenait une promesse plutôt que de suivre le moment.
            tied = [m for m in moments if hits.get(m.id)]
            asked = [m for m in tied if m.guidance_source and not m.wait_for_news and not m.ongoing
                     and local(m.when, tz).date() == local(at, tz).date()]
            if len(asked) == 1 and all(topics[m.id] == topics[asked[0].id] for m in tied):
                unique.add(asked[0].id)
        found.update(unique)
    return [m for m in moments if m.id in found]


def same_task(a: str, b: str, names: Iterable[str] = ()) -> bool:
    """Deux phrases qui parlent de la même chose à faire (« lui rappeler de prendre rendez-vous chez le
    dentiste » et « prendre rdv chez le dentiste ») : au moins la moitié des mots du sujet le plus court, hors du
    rappel, du jour, des verbes de tous les jours — et des prénoms (``names``), qui disent pour qui, pas quoi. Un mot
    croisé par hasard dans une longue phrase ne suffit pas (ADR 0382 : « secouer Sam : la porte coulissante »
    avait pris la place de « construire pour Sam l'app Python »)."""
    aside = _TASK_STEMS | {st for n in names if n for st in stems(n)}
    mine, theirs = stems(a) - aside, stems(b) - aside
    common = len(mine & theirs)
    return common > 0 and 2 * common >= min(len(mine), len(theirs))


def opens_at(ev: c.LifeEvent, frame: Frame, *, theirs: bool) -> int:
    """Depuis quand un moment passé peut être repris en mots. Une situation : depuis qu'elle dure. Un moment qui
    se fête : dès le début de sa journée (ses vœux le reprennent). Un moment « jour entier », par ce que la
    personne en dit : dès le début de sa journée aussi (« le véto dit insuffisance rénale », à 13 h, raconte le
    rendez-vous de midi — sa date, 18 h, n'est qu'une fin d'après-midi de convention). Sinon : son heure."""
    if ev.ongoing:
        return ev.when
    if ev.festive or (theirs and ev.all_day):
        return min(ev.when, day_of(ev.when, frame.env.tz_of(frame.root)))
    return ev.when


def still_followed(ev: c.LifeEvent, now: int, p: MemoryParams) -> bool:
    """Une situation qui dure se suit tant qu'on en parle (ADR 0364) : ``situation_days`` après la dernière fois
    qu'il en a été question (``spoken_at`` : notée, ou reprise en mots par l'une ou l'autre) — jamais après son
    début : « mon père est en chimio depuis deux mois », dit aujourd'hui, commence à se suivre aujourd'hui. Passé
    ce délai elle se tait, sans être finie."""
    return ev.when <= now <= ev.spoken_at + round(p.situation_days * DAY)


def open_moment(ev: c.LifeEvent, now: int, p: MemoryParams, opens: int | None = None, *,
                theirs: bool = False) -> bool:
    """Un moment dont on peut encore reparler : ouvert (``opens``, son heure par défaut), passé depuis peu et pas
    encore repris ; une situation en cours, que la personne n'a pas dite finie, pas reprise ces derniers jours.
    ``theirs`` : par ce que la personne en dit elle-même — une situation qui s'était tue (``still_followed``) se
    reprend alors quand même : qu'elle en reparle la fait suivre de nouveau."""
    if ev.ongoing:
        if ev.ended_at or ev.when > now or not (theirs or still_followed(ev, now, p)):
            return False
        return not ev.followed_at or now - ev.followed_at >= round(p.situation_reask_days * DAY)
    start = ev.when if opens is None else opens
    return not ev.followed_at and start <= now <= ev.when + round(p.event_recent_days * DAY)


def same_day(frame: Frame, a: int | None, b: int | None) -> bool:
    """Le même jour (heure locale) — ou l'un des deux sans date : rien ne les distingue."""
    return a is None or b is None or frame.local(a).date() == frame.local(b).date()


def followed_lately(ev: c.LifeEvent, now: int) -> bool:
    """Elles viennent d'en reparler (en mots) : le moment reste sous ses yeux, sans la consigne de demander."""
    return bool(ev.followed_at) and now - ev.followed_at < FOLLOWED_KEEP_US


def ended_lately(ev: c.LifeEvent, now: int) -> bool:
    """La personne vient de dire que cette situation est finie : elle reste sous ses yeux le temps de la
    conversation, au passé — plus jamais « en ce moment »."""
    return bool(ev.ended_at) and now - ev.ended_at < FOLLOWED_KEEP_US


def happens_today(ev: c.LifeEvent, frame: Frame) -> bool:
    return frame.local(ev.when).date() == frame.local().date()


def moment_when(ev: c.LifeEvent, frame: Frame) -> str:
    """Quand, comme on le dit : une période (« en novembre », ADR 0084), sinon le jour (« jeudi », « demain »)."""
    if ev.vague:
        return timespan.period_words(ev.when, ev.ends, ev.precision, frame.now, frame.env.tz_of(frame.root))
    return when_words(ev.when, frame, all_day=ev.all_day)


def names_between(frame: Frame, person: str) -> tuple[str, ...]:
    """Les prénoms qui ne disent rien d'un sujet entre elles deux : le sien, celui de la personne."""
    return (frame.get(identity_c.IDENTITY(person)).name, self_c.name_of(frame.get(self_c.PERSONA)))


def _concerns(frame: Frame, ev: c.LifeEvent, person: str) -> bool:
    """Ce moment est-il de la vie de cette personne ? Une clé notée alors (une adresse, un nom) parle pour elle
    quand elle lui a été reliée depuis — comme pour ``LIFE_EVENTS`` (ADR 0035, 0048)."""
    resolve, _ = identity_c.resolvers(frame.get)
    return any(k == person or resolve(k) == person for k in ev.about)


# ── Ce que la personne en dit elle-même : jugé à l'arrivée du message ─────


@MEMORY.interpret(rt.PERCEPTION_RECEIVED)
def _told_about(s: MemoryState, frame: Frame, ev: Any, ports: Any) -> list[Draft[Any]]:
    """La personne parle elle-même d'un moment de sa vie, une fois passé (« l'entretien s'est super bien passé »)
    : elles en ont reparlé — sa réponse le sait déjà."""
    resolve, _ = identity_c.resolvers(frame.get)
    d = ev.data
    text = d.text.text or ""
    if not d.addressed or not is_identifiable(d.handle) or not text.strip() or not s.events:
        return []
    p = params(frame.env.params_of("memory", frame.root))
    person = resolve(d.handle)
    # ce qui se fête n'est « repris » que par ses vœux à elle : « c'est mon anniv aujourd'hui ! » ne le lui souhaite pas
    mine = [e for e in events_at(s, ev.at, frame.env.tz_of(frame.root), p)
            if _concerns(frame, e, person) and e.id < ev.seq and not e.festive
            and open_moment(e, ev.at, p, opens_at(e, frame, theirs=True), theirs=True)]
    store = ports.get("store") if ports else None
    if not mine or store is None:
        return []
    texts = store.content([e.text_ref for e in mine if e.text_ref])
    names = names_between(frame, person)
    return [c.MOMENT_FOLLOWED.draft(event=e.id, by=person, thread=e.key, occurrence=e.when,
                                    dedupe_key=f"repris:{e.id}:{ev.seq}")
            for e in sorted(_taken_up(mine, texts, text, names, ev.at, frame), key=lambda e: e.id)]


# ── Ce qu'elle en a dit : relu après coup ─────────────────────────────────


@MEMORY.process("memory.follow", wake_on=[rt.UTTERANCE, expression_c.HANDED_OVER, c.EVENT_NOTED, c.MOMENT_FOLLOWED],
                catch_up=CatchUp.ONCE, max_quantum_s=600)
class Follow:
    """Relit ce qu'elle a dit depuis la dernière fois : ce qui reprend un moment de la vie de la personne à qui
    elle parlait (« alors, cet entretien ? ») le dit repris."""

    def __init__(self) -> None:
        #: le dernier message du fil relu (le fil est rejouable : après un redémarrage, on relit, sans doublon)
        self.upto = 0

    def next_due(self, state: MemoryState, frame: Frame, last_run: int | None) -> int | None:
        p = params(frame.env.params_of("memory", frame.root))
        if not any(open_moment(e, frame.now, p, opens_at(e, frame, theirs=False))
                   for e in events_at(state, frame.now, frame.env.tz_of(frame.root), p)):
            return None
        return frame.now if frame.get(transcript_c.HEAD) > self.upto else None

    async def run(self, ctx: Any) -> None:
        frame: Frame = ctx.frame
        state: MemoryState = ctx.state
        store = ctx.ports.get("store")
        head = frame.get(transcript_c.HEAD)
        p = params(frame.env.params_of("memory", frame.root))
        events = events_at(state, frame.now, frame.env.tz_of(frame.root), p)
        opens = {e.id: opens_at(e, frame, theirs=False) for e in events}
        moments = [e for e in events if open_moment(e, frame.now, p, opens[e.id])]
        if store is None or not moments:
            self.upto = head
            return
        since = min(opens[e.id] for e in moments)
        t = transcript_c.thread_table()
        # Le curseur suit la transmission, même si d'autres messages ont dépassé le brouillon entre-temps.
        fresh = ((t.c.tracked.is_(True) & t.c.handed_seq.between(self.upto + 1, head))
                 | (t.c.tracked.is_not(True) & t.c.id.between(self.upto + 1, head)))
        rows = store.query_mind(select(t.c.id, t.c.at, t.c.person, t.c.text, t.c.kind)
                                .where(fresh, t.c.role == "assistant", t.c.restricted.is_not(True), t.c.at >= since,
                                       t.c.room.is_(None), t.c.strand.is_(None), t.c.mode.is_(None))
                                .order_by(t.c.id))
        texts = store.content([e.text_ref for e in moments if e.text_ref])
        drafts: list[Draft[Any]] = []
        done: set[int] = set()
        resolve, _ = identity_c.resolvers(frame.get)
        for seq, at, handle, said, kind in rows:
            person = resolve(handle)
            names = names_between(frame, person)
            mine = [e for e in moments if _concerns(frame, e, person) and int(seq) >= e.id and int(at) >= opens[e.id]]
            for e in _taken_up(mine, texts, str(said or ""), names, int(at), frame, hers=True):
                if e.id in done:
                    continue
                done.add(e.id)
                drafts.append(c.MOMENT_FOLLOWED.draft(event=e.id, thread=e.key, occurrence=e.when,
                                                      action=int(seq) if kind == Kind.INITIATIVE else 0,
                                                      dedupe_key=f"repris:{e.id}:{seq}"))
        self.upto = head
        if drafts:
            await ctx.emit(*drafts)


# ── Comment un moment a tourné ────────────────────────────────────────────


def resolution(ev: c.LifeEvent, outcome: str, by: str, sources: Sequence[int], call_id: str) -> Draft[Any]:
    """Comment ce moment a tourné, avec ce qu'elle en attendait et de qui elle en apprend (ADR 0086) — une seule
    façon, pour la consolidation et la relecture de la nuit."""
    return c.RESOLVED.draft(
        event=ev.id, thread=ev.key, outcome=outcome, by=by, likelihood=ev.likelihood, importance=ev.importance,
        surprise=lk.surprise(outcome, ev.likelihood, ev.importance) if outcome != c.UNKNOWN else 0.0,
        nature=lk.nature_of(ev), teller=ev.told_by[0] if ev.told_by else "", shared=ev.shared,
        valence=round(facets_valence(ev.empathy or ev.felt), 3), about=ev.about, sources=tuple(sources),
        call_id=call_id, dedupe_key=f"issue:{ev.key}:{ev.when}")
