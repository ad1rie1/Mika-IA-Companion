"""La veille de l'attention : écrire les pensées nées, constater les attentes
comblées ou déçues, remarquer qui lui manque, y repenser par moments.

Les textes des pensées ne sont jamais inventés : ce qu'on lui a dit, entre
guillemets, ce qu'elle croyait et ce qu'elle croit maintenant, le nom de
quelqu'un qui lui manque. Une pensée née d'un échange porte ce que l'échange
voulait dire, pas une réplique isolée : parmi les messages d'où vient le souvenir
qu'elle en garde (ADR 0384), le plus nourri de la personne, et ce qu'elle
a dit autour — et, quand elle répondait à peine (« ouais », « bof »,
« laisse tomber »), c'est cela qui reste (ADR 0053).
"""

from __future__ import annotations

import json
import math
from typing import Any

from sqlalchemy import select

from mika.contracts import agency as agency_c
from mika.contracts import attention as c
from mika.contracts import body as body_c
from mika.contracts import goals as goals_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import needs as needs_c
from mika.contracts import others as others_c
from mika.contracts import presence as presence_c
from mika.contracts import projects as projects_c
from mika.contracts import runtime as rt
from mika.contracts import social as social_c
from mika.contracts import transcript as transcript_c
from mika.faculties.attention.faculty import (
    ATTENTION,
    DRIFT,
    RELATIONAL,
    REVISION_FRESH_US,
    AttentionState,
    Expectation,
    Heard,
    Pending,
    awaiting,
    due_at,
    envied_elsewhere,
    envy,
    habituation,
    params,
)
from mika.kernel.clock import DAY, HOUR, MINUTE, local_date_of_night, next_local
from mika.kernel.codec import h64
from mika.kernel.events import Content, Draft
from mika.kernel.faculty import CatchUp
from mika.kernel.frame import Frame
from mika.kernel.language import quoted
from mika.kernel.text import clipped
from mika.vocab.affect import Emotion
from mika.vocab.days import since_fr
from mika.vocab.knowledge import Known, knowns
from mika.vocab.lineage import Lineage, merged, requirement
from mika.vocab.people import is_identifiable
from mika.vocab.phrasebook import family, phrase
from mika.vocab.privacy import Sensitivity
from mika.vocab.words import elided, stems

EXCERPT = 160



def _known(store: Any, ids: tuple[int, ...]) -> dict[int, Known]:
    """Ce qu'elle sait, ou a cru (une croyance remplacée), par identifiant — par la porte de la mémoire."""
    if store is None or not ids:
        return {}
    rows = [*store.query_mind(memory_c.select_known().where(memory_c.KNOWLEDGE.c.id.in_(list(ids)))),
            *store.query_mind(memory_c.select_known(memory_c.FORMER).where(memory_c.FORMER.c.id.in_(list(ids))))]
    return {k.id: k for k in knowns(rows, memory_c.KNOWN_COLUMNS)}


def _name(frame: Frame, person: str) -> str:
    return frame.get(identity_c.IDENTITY(person)).name or phrase("attention.thought.someone")


#: l'échange d'où naît une pensée : dans les heures qui précèdent, depuis le dernier silence de trois quarts d'heure
GIST_LOOKBACK = 3 * HOUR
GIST_GAP = 45 * MINUTE
#: un message de plus de mots que cela (comptés entre les blancs) dit quelque chose : l'échange où il se trouve n'est
#: pas répondre à peine, même entouré de réponses brèves (« je crois que j'ai tout raté à mon entretien »)
LONG_WORDS = 8
#: ce qu'on cite de ses autres messages, avec le moment marquant
ALSO_SHOWN = 2
#: … seulement ceux qui disent plus que quelques mots (au-delà de ce nombre, comptés entre les blancs)
ALSO_WORDS = 4


def gist(frame: Frame, store: Any, q: Pending) -> tuple[int, str, list[tuple[int, str]]]:
    """L'échange d'où naît la pensée : le message marquant (son n°, son texte), et tous les messages de la personne
    dans cet échange, dans l'ordre — (n°, texte). Le message marquant : ``q.source``, ou, parmi ceux d'où vient le
    souvenir (``q.sources``), le plus nourri de la personne. Un échange : ses messages et ceux de Mika avec elle,
    depuis le dernier silence."""
    t = transcript_c.thread_table()
    rows = store.query_mind(select(t.c.id, t.c.at, t.c.role, t.c.text, t.c.room)
                            .where(t.c.id.in_(sorted({q.source, *q.sources}))).order_by(t.c.id))
    if q.sources:  # un souvenir se tire aussi de ce qu'elle a répondu : on cite la personne, jamais elle
        rows = sorted((r for r in rows if r[2] == "user"), key=lambda r: -len(str(r[3] or "").split()))
    if not rows:
        return q.source, "", []
    marked, marked_at, said, room = int(rows[0][0]), int(rows[0][1]), str(rows[0][3] or ""), rows[0][4]
    if not q.person:
        return marked, said, [(marked, said)]
    handles = list(frame.get(identity_c.HANDLES(q.person)) or (q.person,))
    rows = store.query_mind(
        select(t.c.id, t.c.at, t.c.role, t.c.text, t.c.room)
        .where(t.c.person.in_(handles), t.c.at >= marked_at - GIST_LOOKBACK, t.c.at <= frame.now).order_by(t.c.id))
    # le même fil seulement : ce qu'elle a dit en privé ne se mêle pas à une pensée née dans un salon (anodine)
    rows = [r[:4] for r in rows if r[4] == room]
    segment: list[tuple[int, int, str, str]] = []
    for row in rows:
        if segment and row[1] - segment[-1][1] > GIST_GAP:
            if any(r[0] == marked for r in segment):
                break
            segment = []
        segment.append((int(row[0]), int(row[1]), str(row[2]), str(row[3] or "")))
    theirs = [(i, t) for i, _at, role, t in segment if role == "user" and t.strip()]
    return marked, said, theirs if any(i == marked for i, _ in theirs) else [(marked, said)]


def mostly_curt(texts: list[str]) -> bool:
    """La personne répondait à peine, sur l'échange passé d'où naît la pensée (tous ses messages de l'échange,
    ``gist``) : au moins trois messages, les deux tiers brefs (``others_c.few_words`` : « ouais », « bof », « je sais
    pas » — un bonjour ou une question n'en est pas un), aucun au-delà de ``LONG_WORDS`` mots. La même règle d'un
    message bref que la conversation en cours, sur une autre fenêtre (``others/prompt.py::curt_run``)."""
    return (len(texts) >= 3 and 3 * sum(1 for t in texts if others_c.few_words(t)) >= 2 * len(texts)
            and max(len(t.split()) for t in texts) <= LONG_WORDS)


def _also(lines: list[tuple[int, str]]) -> str:
    """Ses autres messages de l'échange, les plus nourris (dans l'ordre où ils sont venus) : la matière autour."""
    fuller = sorted(sorted(lines, key=lambda x: (-len(x[1].split()), x[0]))[:ALSO_SHOWN])
    fuller = [x for x in fuller if len(x[1].split()) > ALSO_WORDS]
    return phrase("attention.thought.also", quotes=", ".join(quoted(clipped(t, 120)) for _i, t in fuller)) if fuller \
        else ""


def ripe(q: Pending, frame: Frame, p: Any) -> int:
    """Quand une pensée en attente peut naître : tout de suite, sauf celle d'un échange — quand la personne n'a plus
    rien écrit depuis ``exchange_settle_us`` (relue en cours de route, la conversation peut encore changer de sens)."""
    if q.origin in (c.REVISION, c.EXCHANGE) and frame.now - q.at > REVISION_FRESH_US:
        return NEVER  # une révision, un échange d'il y a longtemps (rejoués par une reconstruction) ne naissent plus
    if q.origin != c.EXCHANGE or not q.person:
        return q.at
    return max(q.at, identity_c.last_heard(frame, q.person) + p.exchange_settle_us)


#: jamais (une pensée en attente qui ne naîtra plus)
NEVER = 2**62


def met(state: AttentionState, frame: Frame) -> list[str]:
    """Les attentes comblées — et les réponses venues en retard (``late:…``),
    qui comptent encore tant qu'elles arrivent dans trois fois le délai attendu :
    elle n'est plus ignorée. Plus tard, la personne écrit, mais ce n'est plus
    une réponse. Une promesse ne se comble pas quand la personne écrit : quand
    elle est tenue (``memory``)."""
    out = [k for k, x in state.expectations.items()
           if x.kind in (c.REPLY, c.RETURN) and identity_c.last_heard(frame, x.person) > x.since]
    out += [f"late:{person}" for person, late in state.late.items()
            if late.since < identity_c.last_heard(frame, person) <= late.until]
    return out


def absence_of(x: Expectation, frame: Frame) -> float | None:
    """Ce qu'a duré l'absence de quelqu'un qui revient, en multiples du rythme de leur relation : de son dernier
    message quand l'attente est née à celui qui la ramène — constaté au moment où elle revient. ``None`` quand on
    ne le sait pas (elle n'avait jamais écrit)."""
    back = identity_c.last_heard(frame, x.person)
    if not x.last_in or x.rhythm_days <= 0 or back <= x.last_in:
        return None
    return round((back - x.last_in) / (max(0.5, x.rhythm_days) * DAY), 3)


def here(frame: Frame) -> dict[str, int]:
    """Les personnes connectées en ce moment (devant un écran), et depuis quand
    sans interruption."""
    out: dict[str, int] = {}
    for h in frame.get(presence_c.PRESENT):
        person, since = frame.get(identity_c.PERSON(h)) or h, frame.get(presence_c.SINCE(h))
        if since is not None:
            out[person] = min(since, out.get(person, since))
    return out


def left_hanging(state: AttentionState, p: Any, present: dict[str, int]) -> list[tuple[int, str]]:
    """Les questions qu'elle a posées et qui attendent encore leur réponse, sans
    qu'elle l'ait encore ressenti : (quand ça se ressentira, personne). Seulement
    envers quelqu'un qui est resté là depuis, sans répondre : une conversation
    que l'autre a quittée (on se reparlera demain), quelqu'un qui revient le
    lendemain, un message lu quand on y pense, ne laissent pas de question en
    suspens."""
    return sorted((ex.last_out + p.question_unanswered_us, person) for person, ex in state.exchanges.items()
                  if ex.unanswered and ex.asked and not ex.owed and not ex.felt and not ex.initiatives
                  and present.get(person, ex.last_out + 1) <= ex.last_out)


#: une amie ne « revient » pas le jour même où elle est passée : son heure habituelle se cherche après ce délai
_EXPECTED_AFTER_US = 12 * HOUR


def missing_tranche(silence_us: int, usual_days: float) -> int:
    """Le stade d'un silence, compté en doublements de son rythme : 0 jusqu'à quatre fois son rythme (le premier
    manque), puis 1 jusqu'à huit fois, 2 jusqu'à seize… — une pensée par stade, de plus en plus espacées."""
    ratio = silence_us / (max(0.5, usual_days) * DAY)
    return max(0, math.floor(math.log2(ratio)) - 1) if ratio >= 1 else 0


def expected_back(frame: Frame, person: str, p: Any) -> int | None:
    """Quand une amie ou une proche qui écrit presque chaque jour, à peu près à la même heure, passera sans doute :
    son heure habituelle, le jour d'après son dernier message. ``None`` pour qui n'a pas ce rythme-là."""
    if not is_identifiable(person):
        return None
    ct = frame.get(social_c.CONTACT(person))
    if not ct.last_in or not ct.measured or ct.rhythm_days > p.alone_daily_rhythm_days:
        return None
    # la proximité se lit en dernier : son calcul est le plus cher, et la plupart n'ont pas ce rythme-là
    if frame.get(social_c.CLOSENESS(person)) not in (social_c.FRIEND, social_c.CLOSE):
        return None
    hours = frame.get(others_c.HOURS(person))
    if not hours.learned or hours.usual is None:
        return None
    return next_local(ct.last_in + _EXPECTED_AFTER_US, hours.usual, 0, frame.env.tz_of(frame.root))


# ── Les souvenirs qui reviennent (ADR 0098) ─────────────────────────────

#: les souvenirs parmi lesquels l'un peut revenir (les plus importants d'abord)
REMINISCE_POOL = 200
#: parmi eux, ceux qui peuvent revenir sans raison (un souvenir mineur et lointain ne revient pas de lui-même)
REMINISCE_UNCUED = 20


def reminisce_due(state: AttentionState, frame: Frame, p: Any, tried_at: int = 0) -> int | None:
    """Quand un souvenir pourrait lui revenir — éveillée, l'appelant le vérifie : pas plus de ``reminisce_per_day``
    par jour, espacés, après un moment où rien ne se passe (``needs.idle_since`` : ni message, ni parole) ; une
    tentative sans souvenir attend l'espacement suivant."""
    if p.reminisce_per_day <= 0:
        return None
    day = [t for t, _item in state.reminisced if frame.now - t < DAY]
    if len(day) >= p.reminisce_per_day:
        return min(day) + DAY
    last = max((t for t, _item in state.reminisced), default=0)
    return max(last + p.reminisce_spacing_us, tried_at + p.reminisce_spacing_us,
               frame.get(needs_c.NEEDS).idle_since + p.reminisce_idle_us)


def _years_ago(frame: Frame, at: int) -> int:
    """Combien d'années tout rond depuis ce jour-là (0 : ce n'est pas son anniversaire aujourd'hui)."""
    then, today = frame.local(at).date(), frame.local().date()
    return today.year - then.year if (then.month, then.day) == (today.month, today.day) else 0


def _lived(store: Any, pool: list[Known]) -> list[Known]:
    """Parmi ses souvenirs, ceux qui peuvent lui revenir (ADR 0384) : d'abord ce qu'elle a vécu avec quelqu'un — né
    d'une conversation, ou d'y avoir repensé — ; à défaut, ce dont le journal ne dit pas d'où il vient (son passé
    d'avant). Jamais ce qu'elle n'a fait que lire (un titre de sa veille, un message reçu par un autre), repensé une
    nuit : neuf pensées sur cinquante en étaient des copies."""
    wanted = sorted({i for k in pool for i in k.sources})
    if not wanted:
        return pool
    t = transcript_c.thread_table()
    talked = {int(r[0]) for r in store.query_mind(select(t.c.id).where(t.c.id.in_(wanted)))}
    rethought = {e.seq for e in store.get_events([i for i in wanted if i not in talked])
                 if e.type == c.THOUGHT_BORN.name and json.loads(e.data).get("origin") != c.SIGNAL}
    return [k for k in pool if {*k.sources} & (talked | rethought)] or [k for k in pool if not k.sources]


def reminiscence(state: AttentionState, frame: Frame, store: Any, p: Any) -> Draft[Any] | None:
    """Un souvenir qui lui revient de lui-même, de ce qu'elle a vécu (``_lived``) : ce qui s'est passé il y a un an
    jour pour jour d'abord, sinon l'un de ses souvenirs qui comptent, sans raison. Un peu ancien, jamais un qui vient
    de revenir. Ses mots à elle, son émotion d'alors (jugée à la relecture, jamais devinée) ; sa filiation le suit : il ne se redit que devant qui ses
    sources le permettent. Il dit de quand il date (ADR 0364) : « personne ne m'a parlé depuis trois jours », revenu
    sans son âge, se lisait comme vrai ce soir."""
    if store is None:
        return None
    v = memory_c.KNOWLEDGE
    rows = store.query_mind(memory_c.select_known()
                            .where(v.c.kind == memory_c.EPISODE_MEMORY, v.c.born_at <= frame.now - p.reminisce_min_age_us)
                            .order_by(v.c.importance.desc(), v.c.id.desc()).limit(REMINISCE_POOL))
    recent = {item for _t, item in state.reminisced}
    pool = _lived(store, [k for k in knowns(rows, memory_c.KNOWN_COLUMNS) if k.id not in recent and k.text.strip()])
    if not pool:
        return None
    years = {k.id: _years_ago(frame, k.born_at) for k in pool}
    if anniversary := [k for k in pool if years[k.id]]:
        k = anniversary[0]
        ago = family("attention.thought.reminisce.years")[{1: "one", 2: "two", 3: "three"}.get(years[k.id], "many")]
        text = phrase("attention.thought.reminisce.anniversary", years=ago, text=clipped(k.text, 200))
        weight = 1.0
    else:
        options = pool[:REMINISCE_UNCUED]
        pick = (h64("souvenir", frame.local().date().isoformat(), len(state.reminisced)) % 10_000) / 10_000 * \
            sum(max(0.05, k.importance) for k in options)
        k = options[-1]
        for option in options:
            pick -= max(0.05, option.importance)
            if pick <= 0:
                k = option
                break
        text = phrase("attention.thought.reminisce.plain", age=memory_c.age_words(k.born_at, frame.now),
                      text=clipped(k.text, 200))
        weight = 0.5 + 0.5 * min(1.0, max(0.0, k.importance))
    emotion = Emotion(k.emotion) if k.emotion in {e.value for e in Emotion} else Emotion.THINKING
    return c.THOUGHT_BORN.draft(text=Content.of(text, level=k.sensitivity), emotion=emotion.value,
                                intensity=round(p.reminisce_intensity * weight, 3), origin=c.REMINISCENCE,
                                about=tuple(k.about), sensitivity=k.sensitivity, source=k.id, lineage=k.lineage,
                                dedupe_key=f"souvenir:{k.id}:{frame.local().date().isoformat()}")


def alone_due(state: AttentionState, p: Any, frame: Frame | None = None) -> int | None:
    """Quand la prochaine pensée de solitude viendra : un jour sans que
    personne ne lui écrive, puis une de plus par jour de silence ; ``None``
    tant que personne ne lui a jamais écrit. Une amie qui passe presque chaque
    jour à la même heure, on l'attend : pas avant cette heure-là, plus une marge
    (c'est quand elle ne vient pas qu'on se sent seule)."""
    if not state.last_contact or p.alone_after_us <= 0:
        return None
    due = max(state.last_contact, state.alone_at) + p.alone_after_us
    if frame is None:
        return due
    # seules ses amies peuvent être attendues : les inconnues de passage ne coûtent rien ici (ADR 0058)
    circle = set(frame.get(social_c.CIRCLE))
    expected = [t for person in sorted(circle.intersection(state.exchanges))
                if (t := expected_back(frame, person, p)) is not None]
    if expected:
        due = max(due, min(expected) + p.alone_margin_us)
    return due


@ATTENTION.process("attention.watch", wake_on=[rt.PERCEPTION_RECEIVED, rt.UTTERANCE, rt.EPISODE_STARTED,
                                               memory_c.REMEMBERED, memory_c.BELIEVED, memory_c.PROMISE_NOTICED,
                                               memory_c.PROMISE_RESOLVED, goals_c.GOAL_CLOSED,
                                               projects_c.OBJECTIVE_CLOSED, others_c.READ,
                                               *c.ALL, *body_c.ALL, *presence_c.ALL],
                   wake_on_shapes=[c.Signal, c.WroteElsewhere],
                   catch_up=CatchUp.ONCE, max_quantum_s=1800, priority=30)
class Watch:
    def __init__(self) -> None:
        self.missing_at = 0
        #: la dernière fois qu'elle a laissé venir un souvenir (même sans qu'aucun vienne)
        self.reminisce_at = 0

    def next_due(self, state: AttentionState, frame: Frame, last_run: int | None) -> int | None:
        p = params(frame.env.params_of("attention", frame.root))
        if state.signals or met(state, frame) or any(ripe(q, frame, p) <= frame.now for q in state.pending):
            return frame.now
        # une initiative pas encore lue attend la lecture (``presence.read`` réveille la veille), au plus sa retenue
        times = [t for x in state.expectations.values()
                 if (t := due_at(x, state.exchanges.get(x.person), p)) is not None]
        times += [ripe(q, frame, p) for q in state.pending]
        if frame.get(body_c.SLEEP) is body_c.SleepPhase.AWAKE:
            if seen_elsewhere(state, frame, p):  # vu écrire aux autres : tout de suite, pas au prochain tour
                return frame.now
            thoughts = frame.get(c.THOUGHTS)
            if thoughts and thoughts[0].intensity >= p.dwell_from:
                times.append(state.dwelt_at + p.dwell_every_us)
            times.append(self.missing_at + p.missing_check_us)
            alone = alone_due(state, p, frame)
            if alone is not None:
                times.append(alone)
            times += [t for t, _person in left_hanging(state, p, here(frame))[:1]]
            if (back := reminisce_due(state, frame, p, self.reminisce_at)) is not None:
                times.append(back)
        return max(frame.now, min(times)) if times else None

    async def run(self, ctx: Any) -> None:
        frame: Frame = ctx.frame
        state: AttentionState = ctx.state
        p = params(frame.env.params_of("attention", frame.root))
        store = ctx.ports.get("store")
        drafts: list[Draft[Any]] = []
        for q in [q for q in state.pending if ripe(q, frame, p) <= frame.now][:6]:
            drafts.append(self._thought(q, frame, store))
        drafts += self._signals(state, frame, store, p)
        met_keys = set(met(state, frame))
        for person, late in sorted(state.late.items()):
            if f"late:{person}" in met_keys:
                drafts.append(c.EXPECTATION_MET.draft(kind=c.REPLY, person=person, since=late.since,
                                                      dedupe_key=f"attente:tardive:{person}:{late.since}"))
        for key, x in sorted(state.expectations.items()):
            mark = f"attente:{x.kind}:{x.person}:{x.since}" + (f":{x.ref}" if x.ref is not None else "")
            if key in met_keys:
                absence = absence_of(x, frame) if x.kind == c.RETURN else None
                drafts.append(c.EXPECTATION_MET.draft(kind=x.kind, person=x.person, since=x.since, ref=x.ref,
                                                      absence=absence, dedupe_key=mark))
            elif (when := due_at(x, state.exchanges.get(x.person), p)) is not None and when <= frame.now:
                drafts.append(c.EXPECTATION_MISSED.draft(kind=x.kind, person=x.person, since=x.since, ref=x.ref,
                                                         dedupe_key=mark))
        awake = frame.get(body_c.SLEEP) is body_c.SleepPhase.AWAKE
        if awake and frame.now - self.missing_at >= p.missing_check_us:
            self.missing_at = frame.now
            drafts += self._missing(state, frame, p)
        alone = alone_due(state, p, frame)
        if awake and alone is not None and alone <= frame.now:
            drafts.append(self._alone(state, frame, p))
        if awake:
            drafts += seen_elsewhere(state, frame, p)
            pending = {q.person for q in state.pending if q.origin == c.UNANSWERED}
            for due, person in left_hanging(state, p, here(frame)):
                if due <= frame.now and person not in pending:
                    drafts.append(self._hanging(state, frame, person, p))
        back = reminisce_due(state, frame, p, self.reminisce_at) if awake else None
        if back is not None and back <= frame.now:
            self.reminisce_at = frame.now
            if (remembered := reminiscence(state, frame, store, p)) is not None:
                drafts.append(remembered)
        thoughts = frame.get(c.THOUGHTS)
        if awake and thoughts and thoughts[0].intensity >= p.dwell_from \
                and frame.now - state.dwelt_at >= p.dwell_every_us:
            t = thoughts[0]
            drafts.append(c.DWELT.draft(thought=t.id, emotion=t.emotion, intensity=t.intensity, origin=t.origin))
        if drafts:
            await ctx.emit(*drafts)

    def _thought(self, q: Pending, frame: Frame, store: Any) -> Draft[Any]:
        mark = f"pensée:{q.origin}:{q.source}"
        if q.origin == c.PROMISE:
            return self._broken_promise(q, frame, store, mark)
        if q.origin == c.BLOCKED:
            title = store.content([q.ref]).get(q.ref) if store is not None and q.ref else None
            text = phrase("attention.thought.blocked", title=clipped(title, 200)) if title else \
                phrase("attention.thought.blocked_vague")
            return c.THOUGHT_BORN.draft(text=Content.of(text, level=q.sensitivity), emotion=q.emotion,
                                        intensity=q.intensity, origin=q.origin, about=q.about,
                                        sensitivity=q.sensitivity, source=q.source, dedupe_key=mark)
        if q.origin == c.REVISION:
            known = _known(store, (q.extra or -1, q.source))
            old, new = known.get(q.extra or -1), known.get(q.source)
            # changer d'avis elle-même n'est pas une confusion — sur elle comme sur quelqu'un (ADR 0361) ; revenir à
            # ce qu'elle croyait a ses mots (ADR 0081)
            if not old or not new:
                text = phrase("attention.thought.revision_vague")
            elif new.about_self or new.origin in memory_c.OWN:
                text = phrase("attention.thought.changed_mind", old=clipped(old.text, 120), new=clipped(new.text, 120))
            elif new.id < old.id:
                text = phrase("attention.thought.revision_back", old=clipped(old.text, 120), new=clipped(new.text, 120))
            else:
                text = phrase("attention.thought.revision", old=clipped(old.text, 120), new=clipped(new.text, 120))
            about: tuple[str, ...] = tuple(sorted({*old.about, *new.about})) if old and new else ()
            sens = max((x.sensitivity for x in (old, new) if x), default=int(Sensitivity.PERSONAL))
            # les deux croyances y sont, mot pour mot : elle ne se redit que là où l'une et l'autre peuvent se dire
            # (audit du 2026-10-09 : la révision d'un secret que Bob avait confié sur Sam se racontait à Sam)
            lineage = merged(old.lineage, new.lineage) if old and new else None
            return c.THOUGHT_BORN.draft(text=Content.of(text, level=sens), emotion=q.emotion, intensity=q.intensity,
                                        origin=q.origin, about=about, sensitivity=sens, source=q.source,
                                        sources=tuple(i for i in (q.extra, q.source) if i is not None),
                                        lineage=lineage, dedupe_key=mark)
        who = _name(frame, q.person) if q.person else phrase("attention.thought.someone")
        if q.origin == c.REMORSE:
            # être dure avec quelqu'un se regrette ; ça la concerne, sans rien dire de ce qui a été dit
            sens = int(Sensitivity.PERSONAL)
            return c.THOUGHT_BORN.draft(text=Content.of(phrase("attention.thought.remorse", who=who), level=sens),
                                        emotion=q.emotion, intensity=q.intensity, origin=q.origin,
                                        about=(q.person,) if q.person else (), sensitivity=sens, source=q.source,
                                        dedupe_key=mark)
        if q.origin == c.LIE:
            # avoir menti lui pèse ; ça concerne la personne, sans rien dire de ce qu'elle cachait
            sens = int(Sensitivity.PERSONAL)
            return c.THOUGHT_BORN.draft(text=Content.of(phrase("attention.thought.lie", who=who), level=sens),
                                        emotion=q.emotion, intensity=q.intensity, origin=q.origin,
                                        about=(q.person,) if q.person else (), sensitivity=sens, source=q.source,
                                        dedupe_key=mark)
        if q.origin == c.UNANSWERED:
            # être ignorée se ressent ; ce n'est pas une confidence, mais ça concerne la personne
            sens = int(Sensitivity.PERSONAL)
            return c.THOUGHT_BORN.draft(text=Content.of(phrase("attention.thought.unanswered", who=who), level=sens),
                                        emotion=q.emotion, intensity=q.intensity, origin=q.origin,
                                        about=(q.person,) if q.person else (), sensitivity=sens, source=q.source,
                                        dedupe_key=mark)
        marked, said, theirs = gist(frame, store, q) if store is not None else (q.source, "", [])
        lines = [x for x in theirs if x[0] != marked]
        if said and mostly_curt([t for _i, t in theirs]):
            # ce que l'échange voulait dire, pas une réplique isolée (sonde réelle du 2026-10-03 : « Sam m'a dit :
            # « laisse tomber » », d'où une réflexion qui cherchait ce qu'il fallait laisser tomber — il répondait à
            # peine, sans envie de parler)
            text = phrase("attention.thought.curt", who=who,
                          quotes=", ".join(quoted(clipped(t, 90)) for _i, t in theirs[-6:]))
        elif q.origin == c.CONCERN:
            text = (phrase("attention.thought.concern", who=who, said=clipped(said, EXCERPT)) if said else
                    phrase("attention.thought.concern_hidden", who=who)) + _also(lines)
        else:
            text = (phrase("attention.thought.said", who=who, said=clipped(said, EXCERPT)) if said else
                    phrase("attention.thought.exchange_hidden", who=who)) + _also(lines)
        sens = int(Sensitivity.ANODYNE if q.public else Sensitivity.PERSONAL)
        return c.THOUGHT_BORN.draft(text=Content.of(text, level=sens), emotion=q.emotion, intensity=q.intensity,
                                    origin=q.origin, about=(q.person,) if q.person else (), sensitivity=sens,
                                    source=q.source,
                                    sources=tuple(sorted({q.source, *q.sources, *(i for i, _ in theirs)})),
                                    dedupe_key=mark)

    def _broken_promise(self, q: Pending, frame: Frame, store: Any, mark: str) -> Draft[Any]:
        """« J'avais promis à Alice… » : le texte de la promesse, jamais inventé ;
        sa sensibilité, celle de la promesse."""
        promise = _known(store, (q.source,)).get(q.source) if q.source is not None else None
        who = _name(frame, q.person) if q.person else phrase("attention.thought.someone")
        sens = max(int(Sensitivity.ANODYNE), promise.sensitivity) if promise else int(Sensitivity.PERSONAL)
        text = (phrase("attention.thought.promise", who=who, text=clipped(promise.text, 200))
                if promise else phrase("attention.thought.promise_vague", who=who))
        return c.THOUGHT_BORN.draft(text=Content.of(text, level=sens), emotion=q.emotion, intensity=q.intensity,
                                    origin=q.origin, about=(q.person,) if q.person else (), sensitivity=sens,
                                    source=q.source, lineage=promise.lineage if promise else None, dedupe_key=mark)

    def _signals(self, state: AttentionState, frame: Frame, store: Any, p: Any) -> list[Draft[Any]]:
        """Remarquer ce que les sources signalent : l'émotion dosée par source,
        l'habituation ; ce qui est assez pertinent devient une pensée — et, de ce qu'elle lit pour quelqu'un,
        seulement ce qui la touche nettement."""
        out: list[Draft[Any]] = []
        extra: list[Heard] = []
        batch = state.signals[:10]
        texts = store.content([x.summary_ref for x in batch if x.summary_ref]) if store is not None else {}
        for x in batch:
            weight, room = habituation(state, x.source, x.kind, frame.now, p, tuple(extra))
            intensity = round(min(x.intensity * weight, room), 4) if x.emotion else 0.0
            out.append(c.NOTICED.draft(signal=x.seq, source=x.source, kind=x.kind, weight=round(weight, 4),
                                       emotion=x.emotion, intensity=intensity, dedupe_key=f"remarqué:{x.seq}"))
            extra.append(Heard(frame.now, x.source, x.kind, intensity))
            text = texts.get(x.summary_ref)
            if x.errand:
                # ce qu'elle lit pour quelqu'un (sa boîte, son compte) reste une tâche : il ne lui reste en tête que
                # s'il l'a touchée nettement, à cette mesure, jamais par sa seule importance pour l'autre (ADR 0366) ;
                # effleurée (0,2 à 0,4), presque chaque mail devenait une pensée (ADR 0384)
                stays = bool(x.emotion) and x.intensity >= p.errand_thought_from
                strength = x.intensity * weight
            else:
                stays = x.pertinence * weight >= p.signal_thought_from
                strength = x.pertinence * weight * p.signal_thought_factor
            if text and stays:
                level = x.sensitivity
                out.append(c.THOUGHT_BORN.draft(
                    # sans émotion dite par la source, la pensée reste sans couleur : « curieuse » d'office
                    # colorait son humeur de ce que personne n'avait jugé (ADR 0366)
                    text=Content.of(clipped(text, 240), level=level), emotion=x.emotion or Emotion.THINKING.value,
                    intensity=round(min(p.signal_thought_max, strength), 3),
                    origin=c.SIGNAL, about=x.about, sensitivity=level, source=x.seq, bundle=x.bundle,
                    # lu pour quelqu'un : cette personne le sait déjà, la pensée la garde pour témoin (ADR 0374)
                    lineage=Lineage(requirements=(requirement(None, x.about, level, heard_by=x.read_for),))
                    if x.read_for else None,
                    foreign=x.foreign, errand=x.errand, dedupe_key=f"pensée:signal:{x.seq}"))
        return out

    def _missing(self, state: AttentionState, frame: Frame, p: Any) -> list[Draft[Any]]:
        """Une amie qui manque et à qui elle n'écrit pas : une pensée. Joignable, et tant qu'elle peut encore lui
        écrire, elle lui écrirait — c'est ``social``. Mais une amie qui ne répond plus (ses relances restées sans réponse :
        ``agency`` ne la laisse plus écrire), ou qui n'est plus qu'un souvenir d'amitié, ne disparaît pas de sa vie
        intérieure : elle y repense, de plus en plus rarement — quand son silence atteint quatre fois son rythme,
        puis huit, seize… —, chaque fois un peu moins fort (ADR 0058)."""
        present = set(frame.get(presence_c.PRESENT))
        already = {a for t in frame.get(c.THOUGHTS) if t.origin == c.MISSING for a in t.about}
        out: list[Draft[Any]] = []
        for person, _ratio in frame.get(social_c.MISSED):
            if person in already:
                continue
            handles = frame.get(identity_c.HANDLES(person))
            if any(h in present for h in handles) or self._can_write(state, frame, person):
                continue
            reading = frame.get(social_c.CONTACT(person))
            if not reading.last_in:
                continue
            tranche = missing_tranche(frame.now - reading.last_in, reading.usual_days or reading.rhythm_days)
            before = state.missing.get(person, 0)
            if before > reading.last_in and \
                    missing_tranche(before - reading.last_in, reading.usual_days or reading.rhythm_days) >= tranche:
                continue  # déjà pensé à elle à ce stade de son silence
            name = _name(frame, person)
            text = (phrase("attention.thought.wondering", name=name) if tranche >= 2 else
                    phrase("attention.thought.missing", of_name=elided(name, "de")))
            intensity = round(max(p.fade_below + 0.05, p.missing_intensity * p.missing_fading ** tranche), 3)
            out.append(c.THOUGHT_BORN.draft(
                text=Content.of(text, level=int(Sensitivity.ANODYNE)), emotion=Emotion.NOSTALGIC.value,
                intensity=intensity, origin=c.MISSING, about=(person,),
                sensitivity=int(Sensitivity.ANODYNE), source=None,
                dedupe_key=f"manque:{person}:{reading.last_in}:{tranche}"))
            break  # un manque à la fois
        return out

    @staticmethod
    def _can_write(state: AttentionState, frame: Frame, person: str) -> bool:
        """Elle peut encore lui écrire d'elle-même : joignable, une amie aujourd'hui, et pas déjà heurtée à son
        silence (``agency.AgencyReading.gives_up_after`` initiatives sans réponse)."""
        if not frame.get(identity_c.REACHABLE(person)):
            return False
        if frame.get(social_c.CLOSENESS(person)) not in (social_c.FRIEND, social_c.CLOSE):
            return False
        return awaiting(state, person).initiatives < frame.get(agency_c.AGENCY).gives_up_after


    def _hanging(self, state: AttentionState, frame: Frame, person: str, p: Any) -> Draft[Any]:
        """Sa question est restée sans réponse : elle le ressent, un peu (sans
        lui réécrire pour autant)."""
        ex = state.exchanges[person]
        sens = int(Sensitivity.PERSONAL)
        return c.THOUGHT_BORN.draft(
            text=Content.of(phrase("attention.thought.unanswered_question", who=_name(frame, person)), level=sens),
            emotion=Emotion.SAD.value, intensity=round(p.unanswered_intensity * 0.8, 3), origin=c.UNANSWERED,
            about=(person,), sensitivity=sens, source=None, dedupe_key=f"question:{person}:{ex.last_out}")

    def _alone(self, state: AttentionState, frame: Frame, p: Any) -> Draft[Any]:
        """Personne ne lui a écrit depuis plus d'un jour : une pensée de solitude,
        une par jour de silence (le texte dit depuis quand, en jours du calendrier)."""
        since = since_fr(state.last_contact, frame.now, frame.env.tz_of(frame.root))
        sens = int(Sensitivity.ANODYNE)
        return c.THOUGHT_BORN.draft(text=Content.of(phrase("attention.thought.alone", since=since), level=sens),
                                    emotion=Emotion.LONELY.value, intensity=p.alone_intensity, origin=c.ALONE,
                                    about=(), sensitivity=sens, source=None,
                                    dedupe_key=f"seule:{state.last_contact}:{max(state.alone_at, state.last_contact)}")


# ── Ce que la personne écrit recoupe ce qui la concerne ───────────────────


@ATTENTION.interpret(rt.PERCEPTION_RECEIVED)
def _touches(state: AttentionState, frame: Frame, ev: Any, ports: Any) -> list[Draft[Any]]:
    """Ce qu'elle vient d'écrire recoupe-t-il le sujet d'une inquiétude, d'un
    échange qui a marqué, la concernant ? (des mots qui portent un sujet en
    commun, son nom mis à part) — « ok », « oui » ne recoupent rien."""
    d = ev.data
    if not d.addressed or not is_identifiable(d.handle) or not d.text.text:
        return []
    person = frame.get(identity_c.PERSON(d.handle))
    thoughts = [t for t in frame.get(c.THOUGHTS) if t.origin in RELATIONAL and person in t.about and t.text_ref]
    store = ports.get("store") if ports else None
    if not thoughts or store is None:
        return []
    texts = store.content([t.text_ref for t in thoughts])
    said = stems(d.text.text) - stems(_name(frame, person))
    hit = tuple(t.id for t in thoughts if said & stems(_subject(texts.get(t.text_ref) or "")))
    return [c.TOUCHED.draft(person=person, thoughts=hit)] if hit else []


@ATTENTION.interpret(rt.PERCEPTION_RECEIVED)
def _elsewhere(state: AttentionState, frame: Frame, ev: Any, ports: Any) -> list[Draft[Any]]:
    """Quelqu'un qui compte, dont elle attend la réponse, écrit aux autres (dans un salon, sans s'adresser à elle) :
    de la jalousie, selon son tempérament (ADR 0100). Ce qu'elle perçoit, jamais ce que dit le message."""
    d = ev.data
    if d.addressed or not is_identifiable(d.handle):
        return []
    person = frame.get(identity_c.PERSON(d.handle))
    felt = envy(state, person, frame.get(social_c.CLOSENESS(person)), frame.get(social_c.WEIGHT(person)),
                params(frame.env.params_of("attention", frame.root)))
    return [c.ENVIED.draft(person=person, intensity=felt)] if felt > 0 else []


def seen_elsewhere(state: AttentionState, frame: Frame, p: Any) -> list[Draft[Any]]:
    """Quelqu'un dont elle attend la réponse écrit aux autres là où elle le voit passer (Teams, un mail ; ADR 0365) :
    la même jalousie qu'en salon, une fois par attente, au cran de leur lien. Ni ce qui est écrit, ni à qui."""
    out: list[Draft[Any]] = []
    for person in envied_elsewhere(state, p):
        ex = state.exchanges[person]
        felt = envy(state, person, frame.get(social_c.CLOSENESS(person)), frame.get(social_c.WEIGHT(person)), p)
        if felt > 0:
            out.append(c.ENVIED.draft(person=person, intensity=felt, source=ex.elsewhere_from,
                                      dedupe_key=f"jalousie:{person}:{ex.last_out}"))
    return out


def _subject(text: str) -> str:
    """Le sujet d'une pensée née d'un message : ses mots à elle, entre guillemets
    — pas le gabarit autour (« … n'avait pas l'air comme d'habitude »), qu'un
    « comme d'habitude » recouperait sans rien dire du sujet."""
    for opening, closing in (("«", "»"), ("“", "”")):
        if opening in text and closing in text:
            return text.split(opening, 1)[1].rsplit(closing, 1)[0]
    return ""


# ── La nuit ───────────────────────────────────────────────────────────────


@ATTENTION.process("attention.digest", wake_on=[*body_c.ALL], lane="night", catch_up=CatchUp.ONCE,
                   max_quantum_s=3600)
class Digest:
    """Une fois par nuit, après trois heures de sommeil : les pensées de la
    veille s'allègent des deux tiers ; leur couleur se calme."""

    def _night(self, state: AttentionState, frame: Frame) -> str | None:
        since = frame.get(body_c.ASLEEP_SINCE)
        if not since:
            return None
        night = local_date_of_night(since, frame.env.tz_of(frame.root), 5).isoformat()
        return None if night == state.digested_night else night

    def next_due(self, state: AttentionState, frame: Frame, last_run: int | None) -> int | None:
        if self._night(state, frame) is None:
            return None
        p = params(frame.env.params_of("attention", frame.root))
        return max(frame.now, frame.get(body_c.ASLEEP_SINCE) + p.digest_after_sleep_us)

    async def run(self, ctx: Any) -> None:
        frame: Frame = ctx.frame
        state: AttentionState = ctx.state
        night = self._night(state, frame)
        if night is None:
            return
        p = params(frame.env.params_of("attention", frame.root))
        items = []
        for t in frame.get(c.THOUGHTS):
            if frame.now - t.born_at < p.digest_min_age_us:
                continue  # trop récente pour être digérée cette nuit
            items.append(c.DigestedThought(
                thought=t.id, before=t.intensity, after=round(t.intensity * p.digest_factor, 4),
                emotion=DRIFT.get(t.emotion, t.emotion),
                # un souvenir revenu de lui-même ne s'en renforce pas : il reviendrait de plus en plus (ADR 0364, 0388)
                reflective=t.intensity >= p.reflective_from and t.origin != c.REMINISCENCE,
                text_ref=t.text_ref, about=t.about, sensitivity=t.sensitivity))
        await ctx.emit(c.DIGESTED.draft(night=night, items=tuple(items), dedupe_key=f"digestion:{night}"))
