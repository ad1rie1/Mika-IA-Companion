"""La nuit du soi : le journal de la journée, les rêves, le réveil, et ce qu'il
en reste.

- **Le journal** : dès qu'elle s'endort, elle écrit (sa voix, persona complète)
  quelques phrases sur la journée vécue — à partir de ce qui s'est passé : qui
  lui a parlé et à quel moment, ce qu'elle a dit, à qui elle a écrit d'elle-même
  et si on lui a répondu, ce qu'elle a fait (mené à bout, bloqué, entrepris),
  ce qu'elle a promis, ce qu'elle a retenu, ce qui la travaille, comment son
  humeur a tourné. Rien d'inventé, aucun comptage, et jamais ses propres
  phrases à recopier (le ton de ses réponses, pas leurs mots). Un par journée
  vécue : la journée commence une heure avant son matin ; une nuit blanche
  (s'endormir à 6 h 30) appartient encore à la veille ; une nuit coupée par une
  conversation fait réécrire le journal en se rendormant. Une nuit manquée
  (serveur arrêté, modèle en panne) se rattrape au matin. « [SILENCE] » n'est
  pas un journal.
- **Ce qu'elle en raconterait** à n'importe qui (``shareable``) n'est plus écrit
  par un modèle : il est rendu d'après les faits qu'elle a le droit de dire —
  combien de gens et quand, ce qu'elle a fait de son côté, le ton de la journée,
  vague mais vrai (ADR 0053).
- **Les rêves** : en sommeil paradoxal, au plus deux par nuit, espacés, à
  partir de fragments des derniers jours — des souvenirs nés ou revécus
  (renforcés, repris en parlant) depuis trois jours — et d'une pensée qui
  insiste, chacun avec ce qu'il lui a fait ressentir. Un moment déjà rêvé ces
  dernières nuits n'y revient pas ; quand rien n'est neuf, un souvenir plus
  ancien : une vie routinière rêve encore (ADR 0058, 0390). C'est le modèle qui
  dit, en écrivant le rêve, ce qu'il lui laisse au réveil (peur, douceur,
  mélancolie…, ADR 0153), jamais s'il est étrange. Tirés au sort par
  cycle du corps (``body.rem``), d'un hasard dérivé de la nuit : le rejeu
  retombe sur les mêmes.
- **Le réveil** (``self.woke_with``) : elle se souvient — une ou deux fois par
  semaine — du rêve le plus vif ; ce qu'il lui laisse et ce que la nuit a
  apaisé se ressentent à ce moment-là, pas en pleine nuit.
- **Le fil d'hier** : son journal d'hier (ou d'avant-hier, dit comme tel), dans
  le prompt ; les autres y sont masqués (« quelqu'un ») pour qui ne peut pas
  entendre ce qui les concerne.
- **Le résidu** : le matin, le rêve dont elle s'est souvenue revient — une
  fois ; il s'efface dès qu'elle l'a eu en tête en parlant.
"""

from __future__ import annotations

import random
import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import replace
from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select

from mika.contracts import attention as attention_c
from mika.contracts import body as body_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import projects as projects_c
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.contracts import transcript as transcript_c
from mika.faculties.self import days as d_
from mika.faculties.self.faculty import SELF, SelfState, day_of, lived_date, night_of, starts_of
from mika.faculties.self.params import params
from mika.faculties.self.persona import persona_for
from mika.faculties.self.records import (
    ABANDONED,
    BLOCKED,
    DONE,
    MUSED,
    OPENED,
    REFLECTED,
    REMINDED,
    WORKED,
    Dream,
    Journal,
)
from mika.kernel.clock import DAY, HOUR, MINUTE
from mika.kernel.codec import h64
from mika.kernel.events import Content, VoiceProvenance
from mika.kernel.faculty import CatchUp, Zone
from mika.kernel.frame import Audience, Frame
from mika.kernel.language import SEMICOLON, quoted
from mika.kernel.prompt import SectionBody, readable
from mika.ports.llm import LLMRequest, Message
from mika.vocab import affect as A
from mika.vocab import causes, circadian, privacy
from mika.vocab.access import ROOM, STRANGER, situation
from mika.vocab.affect import Appraisal
from mika.vocab.episodes import CONVERSATIONAL, Kind, Tag
from mika.vocab.knowledge import Known, knowns
from mika.vocab.lineage import Lineage, admits, known_to, merged, of_message, requirement
from mika.vocab.people import clean_tokens, named_label, phone_label
from mika.vocab.phrasebook import family, phrase, phrases
from mika.vocab.privacy import Sensitivity
from mika.vocab.reading import untagged

KEEP_JOURNALS = 14
KEEP_DREAMS = 12
#: après son réveil, tant d'heures pendant lesquelles un rêve dont elle se souvient peut lui revenir
DREAM_LINGERS = 7 * HOUR
#: au-delà, un journal ne passe plus pour son « fil d'hier »
YESTERDAY_DAYS = 2
#: les rêves puisent dans ce qu'elle a vécu ou revécu depuis tant de temps
DREAM_LOOKBACK = 3 * DAY
#: parmi eux, elle rêve des plus importants, au plus tant
DREAM_POOL = 8
#: rien de neuf : un souvenir plus ancien, parmi tant des plus importants
DREAM_OLDER_POOL = 30
#: les souvenirs lus pour les trouver, au plus (ceux d'un moment déjà rêvé s'écartent ensuite)
DREAM_READ = 80
#: autant de souvenirs mêlés dans un rêve, au plus
DREAM_FRAGMENTS = 3
#: un moment rêvé ne revient pas dans un rêve avant tant de temps (parmi les ``KEEP_DREAMS`` qu'elle garde)
DREAM_AGAIN = 14 * DAY


# ── Réducteurs ────────────────────────────────────────────────────────────


@SELF.reducer(c.JOURNALED)
def _journaled(s: SelfState, e, cx) -> SelfState:
    d = e.data
    rev = s.journals[d.day].rev + 1 if d.day in s.journals else 0
    shareable = d.shareable.ref or "" if d.shareable is not None else ""
    journals = s.journals.set(d.day, Journal(d.day, d.text.ref or "", tuple(d.about), d.dominant, e.at, rev,
                                             shareable, d.lineage))
    if len(journals) > KEEP_JOURNALS:
        journals = type(journals)(sorted(journals.items())[-KEEP_JOURNALS:])
    return replace(s, journals=journals)


@SELF.reducer(c.DREAMT)
def _dreamt(s: SelfState, e, cx) -> SelfState:
    d = e.data
    dream = Dream(e.seq, d.night, d.text.ref or "", d.kind, d.vividness, d.emotion, tuple(d.about), d.sensitivity,
                  e.at, lineage=d.lineage, moments=d.moments or d.sources)
    return replace(s, dreams=(*s.dreams, dream)[-KEEP_DREAMS:])


@SELF.reducer(rt.UTTERANCE)
def _uttered(s: SelfState, e, cx) -> SelfState:
    """Ce qu'elle dit : sa dernière parole (une nuit coupée fait réécrire le
    journal) ; un rêve montré dans le prompt de ce qu'elle a dit est revenu, il
    s'efface."""
    if e.data.visible:
        s = replace(s, spoke_at=e.at)
    ids = {int(p.split(":", 1)[1]) for p in e.data.provenance if p.startswith("dream:")}
    if not ids:
        return s
    return replace(s, dreams=tuple(replace(d, recalled=True) if d.id in ids else d for d in s.dreams))


@SELF.reducer(body_c.FELL_ASLEEP)
def _fell_asleep(s: SelfState, e, cx) -> SelfState:
    return replace(s, asleep_at=e.data.at)


@SELF.reducer(attention_c.DIGESTED)
def _digested(s: SelfState, e, cx) -> SelfState:
    """Ce que la nuit a apaisé : elle le sentira au réveil (compté jusque-là)."""
    calmed = sum(1 for i in e.data.items if i.emotion and i.after < i.before)
    return replace(s, eased=s.eased + calmed) if calmed else s


@SELF.reducer(c.WOKE_WITH)
def _woke(s: SelfState, e, cx) -> SelfState:
    d = e.data
    dreams = tuple(replace(x, remembered=True) if d.remembered and x.id == d.dream else x for x in s.dreams)
    return replace(s, woke_at=d.woke_at, woke_night=d.night, dreams=dreams, eased=0)


# ── Faits ─────────────────────────────────────────────────────────────────


@SELF.fact(c.YESTERDAY, reads=[body_c.RHYTHM])
def _yesterday(s: SelfState, cx) -> c.JournalReading | None:
    today = day_of(cx, cx.now)
    past = sorted(day for day in s.journals.keys() if day < today)
    if not past:
        return None
    j = s.journals[past[-1]]
    return c.JournalReading(j.day, j.text_ref, j.about, j.dominant, j.shareable_ref, j.lineage, j.masked)


@SELF.fact(c.DREAM_RESIDUE)
def _residue(s: SelfState, cx) -> c.DreamReading | None:
    """Le rêve dont elle s'est souvenue au réveil, dans les heures qui suivent."""
    if not s.woke_at or cx.now - s.woke_at > DREAM_LINGERS:
        return None
    d = next((d for d in s.dreams if d.night == s.woke_night and d.remembered), None)
    if d is None:
        return None
    return c.DreamReading(d.id, d.night, d.text_ref, d.kind, d.vividness, d.emotion, d.about, d.sensitivity,
                          d.recalled, d.lineage, d.masked)


@SELF.appraisal(c.WOKE_WITH)
def _woke_felt(e, cx) -> list[Appraisal] | None:
    """Ce que la nuit lui laisse, au réveil : la couleur du rêve (nette s'il
    s'en souvient, vague s'il l'a oublié), et le soulagement de ce qui s'est
    apaisé."""
    d = e.data
    out = []
    emotion = A.emotion_of(d.emotion)
    if d.dream and emotion is not None and d.vividness > 0:
        out.append(Appraisal(emotion, round((0.25 if d.remembered else 0.1) * d.vividness, 4),
                             reason=causes.DREAM if d.remembered else causes.DREAM_FORGOTTEN))
    if d.eased:
        out.append(Appraisal(A.Emotion.RELIEVED, min(0.3, 0.1 * d.eased), reason=causes.DIGESTION))
    return out or None


# ── Le réveil ─────────────────────────────────────────────────────────────


def recall_chance(dream: Dream, woke_at: int, recall: float, recent_us: int) -> float:
    """La chance de se souvenir d'un rêve au réveil : selon sa vivacité, le
    double s'il vient de finir ou si c'est un cauchemar."""
    fresh = woke_at - dream.at < recent_us or dream.kind == c.NIGHTMARE
    return min(1.0, recall * dream.vividness * (2.0 if fresh else 1.0))


@SELF.process("self.wake", wake_on=[*body_c.ALL], lane="night", catch_up=CatchUp.ONCE)
class Wake:
    """Au réveil qui finit sa nuit (pas un message qui la tire du sommeil le
    temps de répondre), ce qu'elle emporte de sa nuit.

    Tirée du sommeil puis restée debout, sa nuit finit au matin sans
    événement : le corps en dit l'instant (``body.night_waking_until``), qui
    est son échéance ; rendormie avant, l'endormissement la redemande. Le
    quantum par défaut n'est qu'un filet (ADR 0223, 0227)."""

    @staticmethod
    def _due(state: SelfState, frame: Frame) -> int:
        since = frame.get(body_c.AWAKE_SINCE)
        if not since or not state.asleep_at or since <= state.woke_at or since < state.asleep_at:
            return 0
        return since

    def next_due(self, state: SelfState, frame: Frame, last_run: int | None) -> int | None:
        if not self._due(state, frame):
            return None
        if frame.get(body_c.NIGHT_WAKING):
            return frame.get(body_c.NIGHT_WAKING_UNTIL)  # tirée du sommeil : sa nuit finit à cet instant
        return frame.now

    async def run(self, ctx: Any) -> None:
        frame: Frame = ctx.frame
        state: SelfState = ctx.state
        woke_at = self._due(state, frame)
        if not woke_at or frame.get(body_c.NIGHT_WAKING):
            return
        p = params(frame.env.params_of("self", frame.root))
        night = night_of(frame, state.asleep_at)
        tonight = [d for d in state.dreams if d.night == night]
        best = max(tonight, key=lambda d: (d.vividness, -d.id)) if tonight else None
        remembered = False
        if best is not None:
            chance = recall_chance(best, woke_at, p.dream_recall, p.dream_recent_us)
            remembered = random.Random(h64("souvenir de rêve", night)).random() < chance
        await ctx.emit(c.WOKE_WITH.draft(
            night=night, woke_at=woke_at, dream=best.id if best else 0, kind=best.kind if best else "",
            emotion=best.emotion if best else "", vividness=best.vividness if best else 0.0,
            remembered=remembered, eased=state.eased,
            dedupe_key=f"réveil:{woke_at}"))


# ── Le journal ────────────────────────────────────────────────────────────


#: ce que « [SILENCE] » et ses variantes ne sont pas : un journal
_SILENT = re.compile(r"^\W*silence\W*$", re.IGNORECASE)
#: tant d'essais par journée, au plus (un modèle qui s'obstine à se taire ne réessaie pas toute la nuit)
JOURNAL_TRIES = 4


def silent(text: str) -> bool:
    """Le modèle n'a rien écrit : vide, ou la sentinelle du silence."""
    return not text.strip() or bool(_SILENT.match(text.strip()))


def _names(frame: Frame, keys: set[str]) -> dict[str, str]:
    out = {}
    for k in sorted(keys):
        out[k] = named_label(k).title() if k.startswith("name:") else (
            phone_label(k) or frame.get(identity_c.IDENTITY(k)).name or "")
    return out


def _quote(text: str, n: int = 140) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _moments(frame: Frame, times: list[int]) -> str:
    """« le matin », « l'après-midi, puis le soir »."""
    profile = frame.get(body_c.RHYTHM)
    tz = frame.env.tz_of(frame.root)
    seen: list[str] = []
    for t in sorted(times):
        m = d_.moment(t, tz, profile)
        if m not in seen:
            seen.append(m)
    if len(seen) <= 1:
        return "".join(seen)
    return phrase("self.night.then", earlier=", ".join(seen[:-1]), last=seen[-1])


@SELF.process("self.journal", wake_on=[*body_c.ALL], lane="night", catch_up=CatchUp.ONCE, max_quantum_s=3600)
class Write:
    def __init__(self) -> None:
        self.retry_at = 0
        self.tries: dict[str, int] = {}

    def _due_day(self, state: SelfState, frame: Frame) -> str | None:
        asleep_since = frame.get(body_c.ASLEEP_SINCE)
        if asleep_since:
            day = night_of(frame, asleep_since)
            j = state.journals.get(day)
            if j is None:
                return None if self.tries.get(day, 0) >= JOURNAL_TRIES else day
            # une nuit coupée : elle a parlé, dans cette journée, depuis qu'elle l'a écrit
            if state.spoke_at > j.at and lived_date(frame, state.spoke_at).isoformat() == day \
                    and self.tries.get(f"{day}#{j.rev + 1}", 0) < JOURNAL_TRIES:
                return day
            return None
        # une nuit manquée (arrêt, panne) se rattrape au matin — le matin de sa journée, pas une heure du
        # matin où un message l'a tirée du sommeil
        local = frame.local()
        minute = local.hour * 60 + local.minute
        if frame.get(body_c.NIGHT_WAKING) or not starts_of(frame) <= minute < 12 * 60:
            return None
        yesterday = (lived_date(frame) - timedelta(days=1)).isoformat()
        if yesterday not in state.journals and state.journals and self.tries.get(yesterday, 0) < JOURNAL_TRIES:
            return yesterday
        return None

    def next_due(self, state: SelfState, frame: Frame, last_run: int | None) -> int | None:
        if self._due_day(state, frame) is None:
            return None
        return max(frame.now, self.retry_at)

    async def run(self, ctx: Any) -> None:
        frame: Frame = ctx.frame
        state: SelfState = ctx.state
        store = ctx.ports.get("store")
        day = self._due_day(state, frame)
        if day is None or store is None or ctx.llm is None:
            return
        rev = state.journals[day].rev + 1 if day in state.journals else 0
        key = f"{day}#{rev}" if rev else day
        self.tries[key] = self.tries.get(key, 0) + 1
        self.retry_at = frame.now + 30 * MINUTE  # un appel qui échoue réessaie plus tard dans la nuit
        notes, about, dominant, messages, lineage = notes_of(frame, store, state, date.fromisoformat(day))
        empty = "\n".join([phrase("self.night.notes.day", day=circadian.day_fr(date.fromisoformat(day))),
                           phrase("self.night.notes.nobody")])
        if not messages and not state.journals and notes == empty:
            # sa toute première journée, vide de tout (une vie qui commence le soir, une remise à zéro) : rien à
            # raconter. Un journal écrit sur du vide se remplissait d'une attente inventée, que ses réponses du
            # lendemain reprenaient (« je me demandais si quelqu'un allait se montrer », le 2026-10-14) ; un jour où
            # elle a écrit, fait, retenu ou pensé quelque chose garde le sien
            self.tries[key] = JOURNAL_TRIES
            self.retry_at = 0
            return
        persona = persona_for(frame, "full")
        request = LLMRequest(role="journal", call_id=f"{ctx.run_id}#{key}", persona=persona,
                             system_stable=persona.text + "\n\n" + phrase("self.night.journal_system"),
                             messages=(Message("user", notes),), max_tokens=500, lane="background", priority=4)
        response = await ctx.llm.call(request)
        text = untagged(response.text or "")  # sans balise de sa voix : gardé, montré dans la console, relu
        if silent(text):
            return
        # ce qu'elle raconterait de sa journée à n'importe qui : rendu d'après les faits qu'elle a le droit de dire,
        # sans modèle — un modèle comblait des notes maigres avec sa persona (sonde réelle du 2026-10-03 : « j'ai
        # bricolé un overlay pour mon stream », « on a refait le monde entre deux parties de jeux indé »), et ce qui
        # n'est pas dans les faits ne peut ni s'inventer ni s'ébruiter
        shareable = told_day(frame, store, state, date.fromisoformat(day))
        self.retry_at = 0
        await ctx.emit(c.JOURNALED.draft(
            day=day, text=Content.of(text[:2000], level=int(Sensitivity.PERSONAL)), about=about, dominant=dominant,
            messages=messages, lineage=lineage,
            voice=VoiceProvenance(call_id=request.call_id, persona_hash=persona.hash, role="journal",
                                  model=response.model),
            shareable=Content.of(shareable[:1200]) if shareable else None, dedupe_key=f"journal:{key}"))


def notes_of(frame: Frame, store: Any, state: SelfState,
             day: date) -> tuple[str, tuple[str, ...], str, int, Lineage]:
    """Ses notes de la journée : ce qui s'est passé, sans rien inventer et sans
    rien compter — ce qu'on lui a dit, ce qu'elle a dit, à qui elle a écrit
    d'elle-même et si on lui a répondu, ce qu'elle a fait, promis, retenu, ce
    qui la travaille, comment son humeur a tourné. Et leur filiation : son journal intime ne se montre que là où tout
    ce qu'il reprend peut se dire (une note secrète à elle, sans personne, ne se lit pas dans un salon)."""
    tz = frame.env.tz_of(frame.root)
    start, end = d_.day_window(day, tz, starts_of(frame))
    t = transcript_c.thread_table()
    rows = store.query_mind(select(t.c.at, t.c.person, t.c.role, t.c.kind, t.c.text, t.c.emotion)
                            .where(t.c.at >= start, t.c.at < end).order_by(t.c.id))
    told: dict[str, list[tuple[int, str]]] = {}
    # ce qu'elle a dit : quand, et sur quel ton — jamais ses phrases, qu'un modèle recopiait telles quelles dans son
    # journal (sonde réelle du 2026-10-03 : « Hey Sam ! Je viens de penser à toi… prendre… »)
    said: dict[str, list[tuple[int, str]]] = {}
    reached: dict[str, list[tuple[int, str]]] = {}
    heard_at: dict[str, list[int]] = {}
    felt: list[tuple[int, str]] = []
    for at, handle, role, kind, text, emotion in rows:
        person = frame.get(identity_c.PERSON(handle)) if handle else ""
        if role == "user":
            told.setdefault(person, []).append((at, _quote(text)))
            heard_at.setdefault(person, []).append(at)
            continue
        if emotion:
            felt.append((at, emotion))
        if not person:
            continue
        if kind == Kind.INITIATIVE:
            reached.setdefault(person, []).append((at, emotion or ""))
        else:
            said.setdefault(person, []).append((at, emotion or ""))
    people = set(told) | set(said) | set(reached)
    names = _names(frame, {p for p in people if p})

    def who(p: str) -> str:
        name = names.get(p)
        return quoted(name) if name else phrase("expression.person.someone")

    lines = [phrase("self.night.notes.day", day=circadian.day_fr(day))]
    if told:
        order = sorted(told, key=lambda p: (-len(told[p]), told[p][0][0]))
        for p in order[:4]:
            times = [t for t, _ in told[p]] + [t for t, _ in said.get(p, ())]
            lines.append(phrase("self.night.notes.told", who=who(p), moments=_moments(frame, times),
                                quotes=" / ".join(quoted(t) for _, t in told[p][-3:])))
            if said.get(p):
                feeling = _tone_of(said[p])
                lines.append(phrase("self.night.notes.replied_as", feeling=feeling) if feeling else
                             phrase("self.night.notes.replied"))
    elif reached:
        lines.append(phrase("self.night.notes.only_wrote"))
    else:
        lines.append(phrase("self.night.notes.nobody"))
    for p in sorted(reached, key=lambda p: reached[p][0][0])[:4]:
        first = reached[p][0][0]
        answered = any(t > first for t in heard_at.get(p, ()))
        moments = _moments(frame, [t for t, _ in reached[p]])
        lines.append(phrase("self.night.notes.wrote_answered", who=who(p), moments=moments) if answered else
                     phrase("self.night.notes.wrote_unanswered", who=who(p), moments=moments))
    lines += _deeds(frame, store, state, start, end)
    v = memory_c.KNOWLEDGE
    promised = knowns(store.query_mind(
        memory_c.select_known().where(v.c.kind == memory_c.PROMISE, v.c.born_at >= start, v.c.born_at < end)
        .order_by(v.c.id).limit(4)), memory_c.KNOWN_COLUMNS)
    if promised:
        lines.append(phrase("self.night.notes.promised", promises=SEMICOLON.join(
            quoted(_quote(k.text, 120))
            + (" " + phrase("self.night.notes.promised_to", who=who(k.recipient)) if k.recipient else "")
            for k in promised)))
        people |= {k.recipient for k in promised if k.recipient}
        names.update(_names(frame, {k.recipient for k in promised if k.recipient and k.recipient not in names}))
    souvenirs = knowns(store.query_mind(
        memory_c.select_known().where(v.c.kind == memory_c.EPISODE_MEMORY, v.c.born_at >= start, v.c.born_at < end,
                                      v.c.status == memory_c.ACTIVE_STATUS)
        .order_by(v.c.importance.desc(), v.c.id).limit(6)), memory_c.KNOWN_COLUMNS)
    if souvenirs:
        lines += [phrase("self.night.notes.kept")] + [f"- {clean_tokens(k.text)}" for k in souvenirs]
        # le journal dit qui il concerne : tous ceux dont il parle, pas seulement ceux qui lui ont parlé
        people |= {p for k in souvenirs for p in (*k.about, *k.told_by)}
    # ce qui la travaillait ce jour-là : une pensée née après (un journal écrit en retard, le lendemain matin) n'en
    # est pas — elle racontait la veille avec ce qu'elle avait lu le matin même (2026-10-23, ADR 0127)
    thoughts = [t for t in frame.get(attention_c.THOUGHTS) if t.intensity >= 0.2 and t.born_at < end][:3]
    thought_texts = store.content([t.text_ref for t in thoughts if t.text_ref])
    if thought_texts:
        lines += [phrase("self.night.notes.thoughts")] + [f"- {t}" for t in thought_texts.values()]
        people |= {p for t in thoughts if t.text_ref in thought_texts for p in t.about}
    # ce que chacun lui a dit (cité), à qui elle a parlé ou écrit, ce qu'elle a promis, retenu, ce qui la travaille :
    # sa filiation — quiconque ses notes nomment y a sa source (ADR 0372)
    lineage = merged(Lineage(requirements=tuple(of_message(None, p) for p in sorted({*told, *said, *reached}) if p)),
                     *(k.lineage for k in (*promised, *souvenirs)),
                     *(_thought_lineage(t) for t in thoughts if t.text_ref in thought_texts))
    mood = _mood_line(frame, felt)
    if mood:
        lines.append(mood)
    counts = Counter(e for _, e in felt)
    dominant = counts.most_common(1)[0][0] if counts else ""
    about = tuple(sorted(p for p in people if p))
    return "\n".join(lines), about, dominant, sum(len(v) for v in told.values()), lineage


#: « un peu lourde » : ce qui a pesé fait au moins la moitié de ce qui a été léger ; « bonne » : le lourd reste sous
#: le quart du léger
HEAVY_AGAINST_LIGHT, LIGHT_AGAINST_HEAVY = 0.5, 0.25
#: une valence au-delà de laquelle une émotion pèse, ou allège
WEIGHS = 0.15


def told_day(frame: Frame, store: Any, state: SelfState, day: date) -> str:
    """Ce qu'elle peut raconter de sa journée à n'importe qui, rendu d'après les faits qu'elle a le droit de dire
    — jamais écrit par un modèle (ADR 0053) : à partir de notes maigres, il comblait avec sa persona (sonde réelle du
    2026-10-03 : un overlay de stream, un débrief d'anime, « rien de spécial » le jour où le chat d'un ami est mort).
    Personne d'autre n'y figure : combien de gens elle a vus et à quels moments (jamais qui, ni de quoi, ni comment
    ils allaient), ce qu'elle a fait de son côté et qui ne concerne qu'elle (``doings_of``), et le ton de sa
    journée — vague mais vrai (« une journée un peu lourde »), jamais pourquoi. Le modèle de la conversation le dit
    avec ses mots quand on le lui demande."""
    tz = frame.env.tz_of(frame.root)
    start, end = d_.day_window(day, tz, starts_of(frame))
    t = transcript_c.thread_table()
    rows = store.query_mind(select(t.c.at, t.c.person, t.c.role, t.c.kind, t.c.emotion, t.c.emotion_intensity)
                            .where(t.c.at >= start, t.c.at < end).order_by(t.c.id))
    heard: dict[str, list[int]] = {}
    reached: dict[str, list[int]] = {}
    felt: list[tuple[str, float]] = []
    for at, handle, role, kind, emotion, intensity in rows:
        person = frame.get(identity_c.PERSON(handle)) if handle else ""
        if role == "user":
            if person:
                heard.setdefault(person, []).append(int(at))
            continue
        if emotion:
            felt.append((str(emotion), float(intensity) if intensity is not None else 0.5))
        if not person:
            continue
        # seule une initiative peut rester sans réponse ; une réponse (au matin, à un message de la nuit, d'avant le
        # début de cette journée vécue) est une discussion avec la personne — comme le range ``notes_of``
        if kind == Kind.INITIATIVE:
            reached.setdefault(person, []).append(int(at))
        else:
            heard.setdefault(person, []).append(int(at))
    lines: list[str] = []
    if heard:
        times = [t for p in heard for t in (*heard[p], *reached.get(p, ()))]
        # combien de gens, en toutes lettres (au-delà de la liste : « plusieurs »)
        counts = phrases("self.night.told.people")
        people = counts[len(heard) - 1] if len(heard) <= len(counts) else phrase("self.night.told.many")
        lines.append(phrase("self.night.told.met", people=people, moments=_moments(frame, times)))
    silent_to = [p for p in reached if p not in heard]
    if silent_to:
        lines.append(phrase("self.night.told.unanswered_one") if len(silent_to) == 1 else
                     phrase("self.night.told.unanswered_many"))
    if not heard and not silent_to:
        lines.append(phrase("self.night.told.nobody"))
    doings = doings_of(frame, store, state, start, end)
    lines += doings
    born = [(t.emotion, t.intensity) for t in frame.get(attention_c.THOUGHTS) if start <= t.born_at < end]
    tone = day_tone(felt + born, params(frame.env.params_of("self", frame.root)).heavy_day_from)
    if tone:
        lines.append(tone)
    elif not heard and not silent_to and not doings:
        lines.append(phrase("self.night.told.calm"))
    return " ".join(lines)


def doings_of(frame: Frame, store: Any, state: SelfState, start: int, end: int) -> list[str]:
    """Ce qu'elle a fait de son côté, cette journée-là, qui ne concerne qu'elle : ce qu'elle a entrepris, mené à
    bout, laissé tomber, ses projets, ses rêveries (par leur titre)."""
    return _deeds(frame, store, state, start, end, public=True)


def day_tone(felt: list[tuple[str, float]], heavy_from: float) -> str:
    """Le ton d'une journée, vague mais vrai, d'après ce qu'elle a ressenti (ses émotions déclarées en parlant, ses
    pensées nées ce jour-là, chacune de son intensité) : « un peu lourde » dès que ce qui a pesé compte — même
    entre deux sourires ; « bonne » quand le léger domine nettement ; « en demi-teinte » entre les deux ; rien
    sinon. Jamais pourquoi."""
    heavy = light = 0.0
    for name, intensity in felt:
        e = A.emotion_of(name)
        if e is None:
            continue
        v = A.valence(e)
        if v <= -WEIGHS:
            heavy += intensity
        elif v >= WEIGHS:
            light += intensity
    if heavy >= heavy_from and heavy >= HEAVY_AGAINST_LIGHT * light:
        return phrase("self.night.told.heavy")
    if light >= heavy_from and heavy < LIGHT_AGAINST_HEAVY * light:
        return phrase("self.night.told.good")
    if heavy >= heavy_from / 2 and light >= heavy_from / 2:
        return phrase("self.night.told.mixed")
    return ""


def _deeds(frame: Frame, store: Any, state: SelfState, start: int, end: int, *, public: bool = False) -> list[str]:
    """Ce qu'elle a fait de son côté, cette journée-là. ``public`` : seulement ce qui ne concerne qu'elle (pas un
    but né de ce qu'on lui a confié, pas le projet de quelqu'un nommé)."""
    deeds = [x for x in state.deeds if start <= x.at < end
             and not (public and (x.about or x.sensitivity > Sensitivity.ANODYNE))]
    if not deeds:
        return []
    titles = store.content(sorted({x.title_ref for x in deeds if x.title_ref}))
    projects = {pv.id: pv.title_ref for pv in frame.get(projects_c.LIVE)
                if not (public and (pv.about or pv.sensitivity > Sensitivity.ANODYNE))}
    project_titles = store.content(sorted({r for r in projects.values() if r}))
    parts: list[str] = []
    worked: set[int] = set()
    # le verbe devant le titre d'un but (« tu as mené à bout « … » »)
    verbs = family("self.night.deeds.verb")
    mused = [titles.get(x.title_ref, "") for x in deeds if x.what == MUSED]
    for x in deeds:
        title = titles.get(x.title_ref, "")
        if x.what == MUSED:
            continue  # ses rêveries : une seule mention, à la fin (rien n'est arrivé, ce n'est pas un acte)
        if x.what == WORKED:
            if x.project in worked:
                continue
            worked.add(x.project)
            name = project_titles.get(projects.get(x.project, ""), "")
            parts.append(phrase("self.night.deeds.worked_on", title=_quote(name, 80)) if name else
                         phrase("self.night.deeds.worked"))
            continue
        if not title:
            continue
        verb = verbs.get(x.what) if x.what in (OPENED, DONE, BLOCKED, ABANDONED, REMINDED, REFLECTED) else None
        if verb:
            parts.append(f"{verb} {quoted(_quote(title, 100))}")
    # le même acte sous le même titre (trois explorations de ses flux menées à bout) : une fois, avec le compte —
    # sinon la liste répétait six fois la même phrase (2026-10-22, ADR 0127)
    counts = Counter(parts)
    parts = [part if counts[part] == 1 else phrase("self.night.deeds.times", deed=part, n=counts[part])
             for part in dict.fromkeys(parts)]
    lines = [phrase("self.night.deeds.header", deeds=SEMICOLON.join(parts[:6]))] if parts else []
    named = [t for t in mused if t]
    if named and len(mused) > 1:
        lines.append(phrase("self.night.deeds.mused_often", title=_quote(named[0], 100)))
    elif named:
        lines.append(phrase("self.night.deeds.mused_once", title=_quote(named[0], 100)))
    return lines


def _tone_of(said: list[tuple[int, str]]) -> str:
    """Le ton de ses réponses (ce qu'elle a déclaré en parlant) — pas ses mots : « triste » (``""`` : aucun)."""
    counts = Counter(e for _, e in said if e)
    e = A.emotion_of(counts.most_common(1)[0][0]) if counts else None
    return A.FR[e] if e is not None else ""


def _mood_line(frame: Frame, felt: list[tuple[int, str]]) -> str:
    """Comment son humeur a tourné, d'un moment de la journée à l'autre (ce
    qu'elle a déclaré en parlant)."""
    if not felt:
        return ""
    profile = frame.get(body_c.RHYTHM)
    tz = frame.env.tz_of(frame.root)
    by_moment: dict[str, Counter[str]] = {}
    order: list[str] = []
    for t, e in sorted(felt):
        m = d_.moment(t, tz, profile)
        if m not in by_moment:
            by_moment[m] = Counter()
            order.append(m)
        by_moment[m][e] += 1

    def word(e: str) -> str:
        em = A.emotion_of(e)
        return A.FR.get(em, e) if em is not None else e

    if len(order) == 1:
        return phrase("self.night.notes.mood_once", feeling=word(by_moment[order[0]].most_common(1)[0][0]))
    parts = [phrase("self.night.notes.mood_turn", moment=m, feeling=word(by_moment[m].most_common(1)[0][0]))
             for m in order]
    return phrase("self.night.notes.mood_turns", turns=SEMICOLON.join(parts))


# ── Les rêves ─────────────────────────────────────────────────────────────

#: ce que chaque sorte de rêve lui laisse au réveil
FEELING_OF = {c.NIGHTMARE: A.Emotion.SCARED, c.PLEASANT: A.Emotion.DREAMY, c.MELANCHOLIC: A.Emotion.MELANCHOLIC,
              c.MIXED: A.Emotion.CONFUSED, c.MUNDANE: A.Emotion.DREAMY}
#: la sorte du rêve, que le modèle écrit en dernière ligne (« [RÊVE: melancholic] », « [DREAM: …] » en
#: anglais) : le format, lu par le code
_KIND = re.compile(r"\[\s*(?:r[eê]ve|dream)\s*:\s*([^\]]*)\]", re.IGNORECASE)


def dream_of(text: str) -> tuple[str, str, str]:
    """Le rêve tel que le modèle l'a écrit : son texte sans la balise, sa sorte — celle que dit la balise (ADR 0153 :
    ni seuil ni moyenne ne la choisissent) ; absente ou inconnue, un rêve banal, la plus neutre — et ce qu'il lui
    laisse au réveil. Une balise que sa voix y aurait ajoutée par habitude (une émotion, un jeton de voix) est retirée
    aussi, après la sienne : le rêve se garde et se raconte sans."""
    said = [k.strip().lower() for k in _KIND.findall(text)]
    kind = said[-1] if said and said[-1] in c.DREAM_KINDS else c.MUNDANE
    return untagged(_KIND.sub("", text)), kind, FEELING_OF[kind].value


def felt_words(emotion: str | None, intensity: float = 1.0) -> str:
    """Ce qu'un fragment lui a fait ressentir, en mots (« tristesse », « un peu d'inquiétude ») ; rien sans émotion."""
    found = A.emotion_of(emotion) if emotion else None
    if found is None or found is A.Emotion.NEUTRAL:
        return ""
    return A.NOUN[found] if intensity >= 0.5 else phrase("self.night.dream.light", what=A.partitive(found))


def vividness_of(rng: random.Random, kind: str, emotions: list[str]) -> float:
    """La plupart des rêves sont pâles (bêta(2, 4) : 0,33 en moyenne) ; ce qui
    est chargé d'émotion l'est davantage, un cauchemar plus encore."""
    values = [abs(A.valence(e)) for e in (A.emotion_of(x) for x in emotions) if e is not None]
    charge = sum(values) / len(values) if values else 0.0
    bonus = 0.3 * charge + (0.15 if kind == c.NIGHTMARE else 0.0)
    return round(max(0.05, min(1.0, rng.betavariate(2, 4) + bonus)), 3)


@SELF.process("self.dream", wake_on=[*body_c.ALL, c.DREAMT], lane="night", catch_up=CatchUp.SKIP)
class Dreaming:
    """En sommeil paradoxal : peut-être un rêve (un tirage par cycle du corps).

    Le sommeil paradoxal se lit de l'instant, aucun événement ne l'annonce :
    le corps dit la phase en cours ou la prochaine (``body.rem`` : le cycle
    qu'elle clôt, son début, sa fin), et son début est l'échéance — ou la fin
    de l'écart qui suit le dernier rêve, ou la fin de la phase quand son
    cycle est déjà tiré, où ``body.rem`` dit la suivante. Le quantum par
    défaut n'est qu'un filet (ADR 0223, 0227). Les cycles sont ceux du corps,
    à son réglage (``cycle_us``) : réglés autrement que 90 min, chaque phase
    garde son tirage, sans en perdre ni en recevoir deux."""

    PER_NIGHT = 2
    SPACING = 45 * MINUTE

    def __init__(self) -> None:
        self.tried: set[tuple[str, int]] = set()

    def _sleep(self, state: SelfState, frame: Frame) -> tuple[body_c.RemWindow, str, list[Dream]] | None:
        """Sa phase paradoxale en cours ou la prochaine, la nuit qu'elle dort et ses rêves de cette nuit ; ``None``
        éveillée, ou sans plus aucune phase dans ce sommeil."""
        asleep_since = frame.get(body_c.ASLEEP_SINCE)
        rem: body_c.RemWindow | None = frame.get(body_c.REM)
        if not asleep_since or rem is None:
            return None
        night = night_of(frame, asleep_since)
        return rem, night, [d for d in state.dreams if d.night == night]

    def _moment(self, state: SelfState, frame: Frame) -> tuple[str, int] | None:
        got = self._sleep(state, frame)
        if got is None:
            return None
        rem, night, tonight = got
        if not rem.start <= frame.now < rem.end:
            return None
        if len(tonight) >= self.PER_NIGHT or (tonight and frame.now - tonight[-1].at < self.SPACING):
            return None
        if (night, rem.cycle) in self.tried:
            return None
        return night, rem.cycle

    def next_due(self, state: SelfState, frame: Frame, last_run: int | None) -> int | None:
        got = self._sleep(state, frame)
        if got is None:
            return None
        rem, night, tonight = got
        if len(tonight) >= self.PER_NIGHT:
            return None  # ses rêves de la nuit : un endormissement redemande l'échéance
        if (night, rem.cycle) in self.tried:
            return rem.end  # à sa fin, ``body.rem`` dit la phase suivante
        at = max(rem.start, tonight[-1].at + self.SPACING) if tonight else rem.start
        return at if at < rem.end else rem.end

    async def run(self, ctx: Any) -> None:
        frame: Frame = ctx.frame
        moment = self._moment(ctx.state, frame)
        store = ctx.ports.get("store")
        if moment is None or store is None or ctx.llm is None:
            return
        self.tried.add(moment)
        night, cycle = moment
        p = params(frame.env.params_of("self", frame.root))
        rng = random.Random(h64("rêve", night, cycle))
        if rng.random() >= p.dream_chance:
            return
        dreamt = {m for d in ctx.state.dreams if frame.now - d.at < DREAM_AGAIN for m in d.moments}
        picked = _fresh_memories(store, frame.now, rng, dreamt)
        moments = {m for k in picked for m in _memory_moments(k)}
        # une pensée née d'un souvenir déjà choisi dirait deux fois la même chose
        thoughts = [t for t in frame.get(attention_c.THOUGHTS)
                    if t.intensity >= 0.3 and not _thought_moments(t) & (dreamt | moments)][:1]
        moments |= {m for t in thoughts for m in _thought_moments(t)}
        texts = store.content([t.text_ref for t in thoughts if t.text_ref])
        if not picked and not texts:
            return  # rien à rêver
        emotions = [k.emotion for k in picked if k.emotion]
        about: set[str] = {a for t in thoughts for a in t.about}
        sensitivity = max([k.sensitivity for k in picked] + [t.sensitivity for t in thoughts] + [1])
        for k in picked:
            about |= set(k.about)
        # rêvé de ce qu'elle sait, il n'est pas plus libre que ce qu'elle sait : le secret que Bob a confié sur
        # Sam ne se raconte pas à Sam parce qu'elle en a rêvé (audit du 2026-10-09)
        lineage = merged(*(k.lineage for k in picked), *(_thought_lineage(t) for t in thoughts if t.text_ref in texts))
        # ce que chaque fragment lui a fait : une information — la sorte du rêve, c'est le modèle qui la dit
        fragments = [_fragment(clean_tokens(k.text), felt_words(k.emotion)) for k in picked] + \
            [_fragment(phrase("self.night.dream.worrying", thought=texts[t.text_ref]),
                       felt_words(t.emotion, t.intensity)) for t in thoughts if texts.get(t.text_ref)]
        kinds = ", ".join(f"{kind} ({phrase(f'self.night.dream.tone.{kind}')})" for kind in c.DREAM_KINDS)
        persona = persona_for(frame, "full")
        request = LLMRequest(role="dream", call_id=f"{ctx.run_id}#{night}:{cycle}", persona=persona,
                             system_stable=persona.text + "\n\n" + phrase("self.night.dream.system", kinds=kinds),
                             messages=(Message("user", phrase("self.night.dream.fragments") + "\n"
                                               + "\n".join(fragments)),), max_tokens=400,
                             lane="background", priority=5)
        response = await ctx.llm.call(request)
        text, kind, emotion = dream_of((response.text or "").strip())
        if silent(text):
            return
        vividness = vividness_of(rng, kind, emotions + [t.emotion for t in thoughts])
        await ctx.emit(c.DREAMT.draft(
            night=night, text=Content.of(text[:2000], level=sensitivity), kind=kind, vividness=vividness,
            emotion=emotion, about=tuple(sorted(about)), sensitivity=sensitivity,
            sources=tuple(k.id for k in picked), moments=tuple(sorted(moments)), lineage=lineage,
            voice=VoiceProvenance(call_id=request.call_id, persona_hash=persona.hash, role="dream",
                                  model=response.model),
            dedupe_key=f"rêve:{night}:{cycle}"))


def _memory_moments(k: Known) -> set[int]:
    """Le moment qu'un souvenir raconte : lui, et les messages d'où il vient (deux souvenirs du même échange n'en
    font qu'un)."""
    return {k.id, *k.sources}


def _thought_moments(t: attention_c.ThoughtReading) -> set[int]:
    """Le moment d'où vient une pensée : elle, et ce qu'elle cite — un message, un souvenir."""
    cited = set(t.lineage.sources) if t.lineage is not None else set()
    return {t.id, *cited, *([t.source] if t.source is not None else [])}


def _fresh_memories(store: Any, now: int, rng: random.Random, dreamt: set[int]) -> list[Known]:
    """De quoi rêver sans se répéter (ADR 0390) : au plus trois moments de ces derniers jours — nés, ou revécus
    (``touched_at`` vaut au moins ``born_at``) — qu'elle n'a pas déjà rêvés ; aucun, et c'est un souvenir plus ancien."""
    v = memory_c.KNOWLEDGE
    lived = memory_c.select_known().where(v.c.kind == memory_c.EPISODE_MEMORY, v.c.status == memory_c.ACTIVE_STATUS,
                                          v.c.id.not_in(sorted(dreamt))).order_by(v.c.importance.desc(), v.c.id.desc())
    recent = lived.where(v.c.touched_at >= now - DREAM_LOOKBACK)
    for query, pool, taken in ((recent, DREAM_POOL, DREAM_FRAGMENTS), (lived, DREAM_OLDER_POOL, 1)):
        seen, fresh = set(dreamt), list[Known]()
        for k in knowns(store.query_mind(query.limit(DREAM_READ)), memory_c.KNOWN_COLUMNS):
            if not _memory_moments(k) & seen and len(fresh) < pool:
                fresh.append(k)
                seen |= _memory_moments(k)
        if fresh:
            return rng.sample(fresh, k=min(taken, len(fresh)))
    return []


def _fragment(text: str, felt: str) -> str:
    """Un fragment du rêve, une puce, avec ce qu'il lui a fait ressentir quand c'est dit."""
    return "- " + (phrase("self.night.dream.felt", text=text, feeling=felt) if felt else text)


def _thought_lineage(t: Any) -> Lineage:
    """Ce qu'exige une pensée : sa filiation si elle en a une, sinon ses personnes et sa sensibilité."""
    if t.lineage is not None:
        return t.lineage
    return Lineage(requirements=(requirement(None, tuple(t.about), int(t.sensitivity)),))


def dream_hearable(d: c.DreamReading, person: str | None, aud: Audience | None, frame: Frame) -> bool:
    """Un rêve peut-il se raconter devant cette audience ? Ce que ses sources permettent ; un rêve d'avant, la règle
    de ses personnes."""
    if d.masked:
        return False  # une de ses sources est devenue secrète depuis (ADR 0082)
    return hearable(d.about, d.sensitivity, person, aud) if d.lineage is None else says(d.lineage, person, aud, frame)


def says(lineage: Lineage, person: str | None, aud: Audience | None, frame: Frame) -> bool:
    """Ses sources permettent-elles de le dire devant cette audience ?"""
    if aud is None:
        return False
    resolve, presumed = identity_c.resolvers(frame.get)
    return admits(lineage, person, aud, resolve=resolve, presumed=presumed).ok


# ── Ce qui en reste dans le prompt ────────────────────────────────────────


def hearable(about: tuple[str, ...], sensitivity: int, interlocutor: str | None, aud: Audience | None) -> bool:
    """Les règles de la mémoire (``vocab.privacy.hearable``)."""
    if aud is None:
        return not about and sensitivity <= Sensitivity.ANODYNE
    return privacy.hearable(about, sensitivity, interlocutor, aud.level, aud.witness_level, aud.private_ok,
                            tied_level=aud.tied_level, ties=aud.ties, untied_level=aud.untied)


@SELF.enricher("night", episodes=CONVERSATIONAL, deadline_ms=400)
async def _night_texts(s: SelfState, frame: Frame, ports: Mapping[str, Any]) -> dict[str, str] | None:
    store = ports.get("store")
    if store is None:
        return None
    refs = []
    y = frame.get(c.YESTERDAY)
    if y is not None:
        refs += [y.text_ref, y.shareable_ref]
    d = frame.get(c.DREAM_RESIDUE)
    if d is not None:
        refs.append(d.text_ref)
    return store.content([r for r in refs if r]) if refs else None


def _when_written(frame: Frame, day: str) -> tuple[str, str] | None:
    """(« sur ta journée d'hier », « d'hier ») ; d'avant-hier ; au-delà, ce n'est plus son fil d'hier."""
    gap = (lived_date(frame) - date.fromisoformat(day)).days
    if gap == 1:
        return phrase("self.night.yesterday.on_yesterday"), phrase("self.night.yesterday.of_yesterday")
    if gap == YESTERDAY_DAYS:
        return phrase("self.night.yesterday.on_day_before"), phrase("self.night.yesterday.of_day_before")
    return None


def journal_ref(reading: c.JournalReading, person: str | None, aud: Audience | None, frame: Frame | None = None) -> str:
    """Quelle version du journal peut se montrer à cette personne (``""`` : aucune). Son journal intime parle de
    tout le monde, et ce qu'on lui a dit ou confié y est mêlé : il ne se montre qu'en privé à qui en est le seul
    concerné (ou quand il ne parle de personne) — ou à qui sait déjà tout ce qu'il reprend (ADR 0372) : une journée
    passée avec lui, où il lui a parlé d'Elo et d'Arthur, reste la sienne devant lui. Devant les autres, c'est sa
    journée à elle, sans personne d'autre — masquer des prénoms ne protège rien (« il m'a demandé de ne rien dire à
    Chloé », lu à Chloé) ; un journal ancien sans version partageable ne se montre à personne d'autre. Une seule
    règle, pour le prompt et le panneau de la personne. Un journal qui garde sa filiation ne montre sa version
    intime que là où tout ce qu'il reprend peut se dire (une note secrète à elle ne parle de personne, et ne se lit
    pas pour autant dans un salon)."""
    private = aud is not None and aud.private_ok
    alone = not reading.about or (person is not None and private and set(reading.about) <= {person})
    if reading.lineage is None:
        intimate = alone  # un journal d'avant la filiation : la règle de ses personnes
    elif frame is None:
        intimate = False
    else:
        # ce que la personne sait déjà ne lui apprend rien de personne : qui le lui a dit tranche, pas la liste de
        # ceux dont il parle
        known = alone or (person is not None and private and known_to(
            reading.lineage, reading.about, person, resolve=identity_c.resolvers(frame.get)[0]))
        intimate = known and says(reading.lineage, person, aud, frame)
    return reading.text_ref if intimate and not reading.masked else reading.shareable_ref


def _journal_text(frame: Frame, reading: c.JournalReading, texts: Mapping[str, str]) -> str | None:
    """Le journal tel qu'elle peut l'avoir en tête devant cette audience (``journal_ref``)."""
    ep, aud = frame.episode, frame.audience
    person = frame.get(identity_c.PERSON(ep.target)) if ep is not None and ep.target else None
    ref = journal_ref(reading, person, aud, frame)
    return texts.get(ref) if ref else None


@SELF.section("yesterday", zone=Zone.VOLATILE, episodes=CONVERSATIONAL, trim_rank=35,
              title=phrase("self.night.yesterday.title"),
              reads=[c.YESTERDAY, identity_c.PERSON, identity_c.PRESUMED, identity_c.IDENTITY, body_c.RHYTHM])
def _yesterday_section(s: SelfState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    y = frame.get(c.YESTERDAY)
    texts = enrich.get("night") or {}
    written = _when_written(frame, y.day) if y is not None else None
    text = _journal_text(frame, y, texts) if y is not None and written is not None else None
    if not text or y is None or written is None:
        return None
    when, day = written
    if text == texts.get(y.text_ref):
        return SectionBody(phrase("self.night.yesterday.written", when=when, text=text))
    return SectionBody(phrase("self.night.yesterday.shareable", day=day, text=text))


@SELF.section("dream", zone=Zone.VOLATILE, episodes=CONVERSATIONAL, trim_rank=30, tags=[Tag.AFFECTIVE],
              title=phrase("self.night.residue.title"),
              reads=[c.DREAM_RESIDUE, identity_c.PERSON, identity_c.PRESUMED])
def _dream_section(s: SelfState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    d = frame.get(c.DREAM_RESIDUE)
    if d is None or d.recalled:
        return None
    text = (enrich.get("night") or {}).get(d.text_ref)
    ep, aud = frame.episode, frame.audience
    person = frame.get(identity_c.PERSON(ep.target)) if ep is not None and ep.target else None
    if not text or not dream_hearable(d, person, aud, frame):
        return None
    word = phrase("self.night.residue.nightmare") if d.kind == c.NIGHTMARE else phrase("self.night.residue.dream")
    return SectionBody(phrase("self.night.residue.text", what=word, text=text), provenance=(f"dream:{d.id}",))


# ── Outil : relire son journal d'un jour passé (celui d'hier est déjà en tête) ──

SELF.bundle("self", phrase("self.night.journal_tool.bundle"))


class JournalArgs(BaseModel):
    days_ago: int = Field(ge=2, le=KEEP_JOURNALS, description=phrase("self.night.journal_tool.days_ago"))


def in_known_company(audience: Any) -> bool:
    """Ni à une inconnue, ni dans un salon : son journal ne se relit que devant toi ou quelqu'un de reconnu.

    La condition déclarée de ``self_journal`` (ADR 0148, 0226) : relire son journal est un outil qui lit, et le
    plafond d'une inconnue et d'un salon, qui ferme toute action, ne le fermerait pas : elle le ferme. Toi, un compte
    et le travail restent ouverts, comme leur plafond ; l'offre et le gestionnaire la jugent tous deux."""
    return situation(audience) not in (STRANGER, ROOM)


# Il ne fait que relire : la colonne « lecture » de ses droits (ADR 0226) ; sa condition le garde d'une inconnue et
# d'un salon, et ce qu'il rend passe par la version « à raconter » pour qui n'est pas seul concerné.
@SELF.tool("self_journal", description=phrase("self.night.journal_tool.description"),
           label=phrase("self.night.journal_tool.label"), args=JournalArgs,
           bundle="self", episodes=CONVERSATIONAL, when=in_known_company)
async def self_journal(args: JournalArgs, ctx: Any) -> str:
    frame: Frame = ctx.frame
    s: SelfState = ctx.state
    day = (lived_date(frame) - timedelta(days=args.days_ago)).isoformat()
    j = s.journals.get(day)
    store = ctx.ports.get("store")
    nothing = phrase("self.night.journal_tool.nothing", day=circadian.day_fr(date.fromisoformat(day)))
    if not in_known_company(frame.audience) or j is None or store is None or not j.text_ref:
        return nothing
    reading = c.JournalReading(j.day, j.text_ref, j.about, j.dominant, j.shareable_ref, j.lineage, j.masked)
    text = _journal_text(frame, reading, store.content([r for r in (j.text_ref, j.shareable_ref) if r]))
    if not text:
        return nothing
    body = SectionBody(phrase("self.night.journal_tool.read", day=circadian.day_fr(date.fromisoformat(day)),
                              text=text))
    return readable(body, frame.audience) or phrase("self.night.journal_tool.nothing_then")
