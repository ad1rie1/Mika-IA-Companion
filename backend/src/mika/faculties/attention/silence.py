"""Ce que lui fait quelqu'un qui ne lui répond pas (ADR 0393) : c'est le modèle qui le dit, d'après son caractère, ce que
la personne est pour elle, ce qu'elle lui avait écrit et le temps passé. Souvent rien : les gens travaillent, dorment,
oublient. Le code, lui, ne fait que constater le silence — l'attente déçue d'une initiative, ou une question laissée
en suspens par quelqu'un qui est resté là.

Une fois par silence, un petit appel, éveillée. Une réponse arrivée avant l'efface sans que rien soit demandé ;
arrivée pendant l'appel, sans que rien soit ressenti. Un modèle en panne ne lui fait rien ressentir : le silence
attend la reprise un jour, puis se tait."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from mika.contracts import attention as c
from mika.contracts import body as body_c
from mika.contracts import expression as expression_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import others as others_c
from mika.contracts import presence as presence_c
from mika.contracts import runtime as rt
from mika.contracts import self_ as self_c
from mika.contracts import social as social_c
from mika.contracts import transcript as transcript_c
from mika.faculties.attention.faculty import ATTENTION, AttentionState, params
from mika.kernel.clock import DAY, HOUR, MINUTE
from mika.kernel.events import Content, Draft
from mika.kernel.facts import FactView
from mika.kernel.faculty import CatchUp, schema_of
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard, Superseded
from mika.kernel.text import clipped
from mika.ports.llm import LLMRequest, LLMResponse, Message, ToolDecl
from mika.vocab import affect as A
from mika.vocab.days import when_fr
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity

TOOL_NAME = "record_silence"
#: ce qu'un silence lui fait, au plus ; les derniers messages de leur fil montrés, et ce qu'on montre de chacun
FELT_MAX, LINES_SHOWN, LINE_CHARS = 2, 8, 240
#: un silence que rien n'a pu juger (un fournisseur en panne) ne se ressent plus après ; entre deux essais
STALE_AFTER_US, RETRY_US = DAY, 30 * MINUTE


@dataclass(frozen=True, slots=True)
class Silence:
    person: str
    due: int  # quand il se constate
    question: bool  # une question laissée en suspens par quelqu'un qui est resté là ; sinon, son initiative
    source: int | None = None  # l'attente déçue


def here(frame: Frame) -> dict[str, int]:
    """Les personnes connectées en ce moment (devant un écran), et depuis quand
    sans interruption."""
    out: dict[str, int] = {}
    for h in frame.get(presence_c.PRESENT):
        person, since = frame.get(identity_c.PERSON(h)) or h, frame.get(presence_c.SINCE(h))
        if since is not None:
            out[person] = min(since, out.get(person, since))
    return out


def silences(state: AttentionState, p: Any, present: dict[str, int], now: int) -> list[Silence]:
    """Les silences qu'elle n'a pas encore ressentis, du plus ancien au plus récent : une initiative dont la réponse
    n'est pas venue dans le délai attendu ; une question restée sans réponse alors que la personne est restée là
    depuis — une conversation que l'autre a quittée (on se reparlera demain), quelqu'un qui revient le lendemain, un
    message lu quand on y pense, ne laissent pas de question en suspens."""
    out = [Silence(person, late.missed_at, False, late.missed or None) for person, late in state.late.items()
           if (ex := state.exchanges.get(person)) is not None and ex.unanswered and late.missed_at > ex.felt_at]
    waited = {x.person for x in out}
    out += [Silence(person, ex.last_out + p.question_unanswered_us, True) for person, ex in state.exchanges.items()
            if person not in waited and ex.unanswered and ex.asked and not ex.owed and not ex.felt
            and not ex.initiatives and present.get(person, ex.last_out + 1) <= ex.last_out]
    return sorted((x for x in out if now - x.due <= STALE_AFTER_US), key=lambda x: (x.due, x.person))


# ── Ce que le modèle lit et répond ────────────────────────────────────────


#: les mots qu'il peut dire : ses émotions, et seulement elles — « déçue », « vexée » n'en sont pas, et se perdraient ;
#: « amoureuse » ne se dit que d'elle-même (ADR 0363)
_WORDS = ", ".join(A.FR[e] for e in A.Emotion if e is not A.Emotion.NEUTRAL and e not in A.DECLARED_ONLY)


class XFelt(BaseModel):
    model_config = ConfigDict(extra="ignore")
    emotion: str = Field(description=phrase("attention.silence.fields.emotion", emotions=_WORDS))
    intensite: float = Field(description=phrase("attention.silence.fields.intensite"))
    envers: bool = Field(default=False, description=phrase("attention.silence.fields.envers"))


class Judged(BaseModel):
    ressenti: list[XFelt] = Field(default_factory=list, description=phrase("attention.silence.fields.ressenti"))


def tool() -> ToolDecl:
    return ToolDecl(TOOL_NAME, phrase("attention.silence.tool"), schema_of(Judged))


def parse(response: LLMResponse) -> tuple[A.Facet, ...]:
    """Ce que ce silence lui fait, d'après le modèle : deux émotions au plus, ou rien — comme quand il ne répond pas
    par l'outil. Rien n'est deviné dans son texte."""
    if (response.truncated_tool_call or response.stop in ("refusal", "max_tokens")
            or len(response.tool_calls) != 1 or response.tool_calls[0].name != TOOL_NAME):
        return ()
    raw = response.tool_calls[0].args.get("ressenti")
    return A.facets(raw)[:FELT_MAX] if raw else ()


def directed(response: LLMResponse) -> tuple[str, ...]:
    """Une intensité ne désigne personne. Une attribution exige un accord explicite et univoque."""
    if len(response.tool_calls) != 1 or response.tool_calls[0].name != TOOL_NAME:
        return ()
    raw = response.tool_calls[0].args.get("ressenti")
    if not isinstance(raw, (tuple, list)):
        return ()
    mentions = [(name, v.get("envers") is True) for v in raw if isinstance(v, Mapping)
                for name, _ in A.facets([v])]
    return tuple(name for name, marked in mentions if marked and sum(n == name for n, _ in mentions) == 1)


def observed(x: Silence, state: AttentionState, frame: Frame, p: Any) -> bool:
    ex = state.exchanges[x.person]
    return (ex.elsewhere_at >= ex.last_out + max(1, p.envy_after_us) and ex.elsewhere_at <= frame.now
            and ex.envied_at < ex.last_out and not 0 < ex.seen_upto < ex.initiative_seq
            and (ex.asked or ex.initiatives > 0 or not p.envy_asked_only)
            and p.envy_by_closeness.get(frame.get(social_c.CLOSENESS(x.person)), 0.0) > 0)


def _bond(frame: Frame, person: str) -> str:
    if frame.get(identity_c.IS_OWNER(person)):
        return phrase("attention.silence.bond.owner")
    return phrase(f"attention.silence.bond.{frame.get(social_c.CLOSENESS(person))}")


def _lines(frame: Frame, store: Any, person: str, who: str, her: str) -> list[str]:
    """La fin de leur fil privé, du plus ancien au plus récent."""
    if store is None:
        return []
    t = transcript_c.thread_table()
    handles = list(frame.get(identity_c.HANDLES(person)) or (person,))
    rows = store.query_mind(select(t.c.at, t.c.role, t.c.text)
                            .where(*transcript_c.thread_where(t, handles=handles), t.c.mode.is_(None),
                                   t.c.restricted.is_not(True))
                            .order_by(t.c.id.desc()).limit(LINES_SHOWN))
    tz = frame.env.tz_of(frame.root)
    return [phrase("attention.silence.line", when=when_fr(int(at), frame.now, tz), who=who if role == "user" else her,
                   text=clipped(" ".join(str(text).split()), LINE_CHARS))
            for at, role, text in reversed(rows) if str(text or "").strip()]


def prompt_of(x: Silence, state: AttentionState, frame: Frame, store: Any) -> str:
    """Les faits, sans rien dire de ce qu'ils devraient lui faire."""
    ex = state.exchanges[x.person]
    her = self_c.name_of(frame.get(self_c.PERSONA))
    who = frame.get(identity_c.IDENTITY(x.person)).name or phrase("attention.thought.someone")
    when = when_fr(ex.last_out, frame.now, frame.env.tz_of(frame.root))
    facts = [phrase("attention.silence.who", who=who, bond=_bond(frame, x.person))]
    lines = _lines(frame, store, x.person, who, her)
    if lines:
        facts += ["", phrase("attention.silence.thread"), *lines, ""]
    facts.append(phrase("attention.silence.asked", name=her, who=who, when=when) if ex.asked
                 else phrase("attention.silence.wrote", name=her, who=who, when=when))
    if x.question:
        facts.append(phrase("attention.silence.stayed", who=who))
    elif ex.seen_at:
        facts.append(phrase("attention.silence.seen", who=who))
    if observed(x, state, frame, params(frame.env.params_of("attention", frame.root))):
        facts.append(phrase("attention.silence.elsewhere", who=who))
    if ex.initiatives > 1:
        facts.append(phrase("attention.silence.again", count=ex.initiatives, name=her))
    if not x.question:
        facts += _usual(frame, x.person, who)
    return "\n".join(facts)


def _same_silence(view: FactView, x: Silence, since: int) -> bool:
    now = view.get(c.AWAITING(x.person))
    return now.unanswered and now.last_out == since


def _usual(frame: Frame, person: str, who: str) -> list[str]:
    """Le délai de réponse habituel de la personne, quand elle l'a appris."""
    known = [d.median_us for channel in ("web", "external")
             if (d := frame.get(others_c.REPLY_DELAY((person, channel)))).samples >= 3]
    if not known:
        return []
    hours = max(known) / HOUR
    if hours < 1:
        return [phrase("attention.silence.usual.fast", who=who)]
    if hours < 12:
        return [phrase("attention.silence.usual.hours", who=who, hours=max(1, round(hours)))]
    return [phrase("attention.silence.usual.slow", who=who)]


# ── Quand elle le ressent ─────────────────────────────────────────────────


@ATTENTION.process("attention.silence", wake_on=[c.EXPECTATION_MISSED, rt.PERCEPTION_RECEIVED, rt.UTTERANCE, expression_c.HANDED_OVER,
                                                 *body_c.ALL, *presence_c.ALL],
                   catch_up=CatchUp.ONCE, max_quantum_s=1800)
class Hush:
    def __init__(self) -> None:
        self.retry_at = 0

    def next_due(self, state: AttentionState, frame: Frame, last_run: int | None) -> int | None:
        p = params(frame.env.params_of("attention", frame.root))
        if p.silence_weight <= 0 or frame.get(body_c.SLEEP) is not body_c.SleepPhase.AWAKE:
            return None
        waiting = silences(state, p, here(frame), frame.now)
        return max(frame.now, waiting[0].due, self.retry_at) if waiting else None

    async def run(self, ctx: Any) -> None:
        frame: Frame = ctx.frame
        state: AttentionState = ctx.state
        p = params(frame.env.params_of("attention", frame.root))
        if ctx.llm is None or p.silence_weight <= 0 or frame.get(body_c.SLEEP) is not body_c.SleepPhase.AWAKE:
            return
        x = next((x for x in silences(state, p, here(frame), frame.now) if x.due <= frame.now), None)
        if x is None:
            return
        self.retry_at = frame.now + RETRY_US  # si l'appel lève : pas de rafale
        her = self_c.name_of(frame.get(self_c.PERSONA))
        request = LLMRequest(role="interpret", call_id=f"{ctx.run_id}#0",
                             system_stable=phrase("attention.silence.system", name=her, tool=TOOL_NAME,
                                                  portrait=frame.get(self_c.PORTRAYED("compact"))),
                             messages=(Message("user", prompt_of(x, state, frame, ctx.ports.get("store"))),),
                             tools=(tool(),), max_tokens=300, lane="background", priority=3)
        response = await ctx.llm.call(request)
        self.retry_at = 0
        since = state.exchanges[x.person].last_out
        felt = parse(response)
        # Le tempérament peut pondérer un ressenti nommé, jamais le créer.
        if any(name == A.Emotion.JEALOUS for name, _ in felt):
            link = p.envy_by_closeness.get(frame.get(social_c.CLOSENESS(x.person)), 0.0)
            seen = state.exchanges[x.person].envied_at >= since  # journal antérieur à 0460
            gain = 0 if seen else min(1.0, p.envy_intensity * link * frame.get(social_c.WEIGHT(x.person)))
            felt = A.facets([(name, v * gain if name == A.Emotion.JEALOUS else v) for name, v in felt])
        try:
            await ctx.emit(*self._felt(x, state, frame, p, felt, request.call_id, response.model, directed(response)),
                           guard=Guard("toujours sans réponse", reads=(memory_c.WITHDRAWAL_SEQ,
                                                                        c.AWAITING(x.person), body_c.SLEEP,
                                                                        social_c.CLOSENESS(x.person)),
                                       predicate=lambda view: _same_silence(view, x, since)))
        except Superseded:
            return  # la réponse est arrivée pendant qu'elle se le demandait

    @staticmethod
    def _felt(x: Silence, state: AttentionState, frame: Frame, p: Any, felt: tuple[A.Facet, ...], call_id: str,
              model: str, toward: tuple[str, ...] = ()) -> list[Draft[Any]]:
        ex = state.exchanges[x.person]
        mark = f"{x.person}:{ex.last_out}:{x.due}"
        out: list[Draft[Any]] = [c.SILENCE_FELT.draft(person=x.person, since=ex.last_out, question=x.question,
                                                      felt=felt, call_id=call_id, model=model,
                                                      elsewhere=observed(x, state, frame, p),
                                                      toward=tuple(name for name, _ in felt if name in toward),
                                                      dedupe_key=f"silence:{mark}")]
        intensity = round(felt[0][1] * p.silence_weight, 3) if felt else 0.0
        if intensity < p.fade_below or intensity <= 0:
            return out
        # ce n'est pas une confidence, mais ça concerne la personne ; le texte dit le fait, l'émotion est la sienne
        who = frame.get(identity_c.IDENTITY(x.person)).name or phrase("attention.thought.someone")
        said = (phrase("attention.thought.unanswered_question", who=who) if x.question
                else phrase("attention.thought.unanswered", who=who))
        level = int(Sensitivity.PERSONAL)
        out.append(c.THOUGHT_BORN.draft(text=Content.of(said, level=level), emotion=felt[0][0],
                                        intensity=intensity, origin=c.UNANSWERED, about=(x.person,), sensitivity=level,
                                        source=x.source, dedupe_key=f"pensée:silence:{mark}"))
        return out
