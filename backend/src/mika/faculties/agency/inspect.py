"""Ce que l'initiative montre à un opérateur : son budget du jour, sa période
réfractaire, ce qu'elle a dit d'elle-même et si on lui a répondu.

Lecture seule : la lecture est celle du fait (même instant) ; ses prises de
parole sont relues dans le fil de conversation.
"""

from __future__ import annotations

from sqlalchemy import func, select

from mika.contracts import agency as c
from mika.contracts import attention as attention_c
from mika.contracts import identity as identity_c
from mika.contracts import transcript as transcript_c
from mika.faculties.agency import AGENCY, AgencyParams, AgencyState, length, params, restraint
from mika.kernel.clock import HOUR, MINUTE, local
from mika.kernel.frame import Frame
from mika.kernel.inspect import (
    Block,
    Cell,
    Column,
    Disclosure,
    Entry,
    Fields,
    InspectContext,
    Meter,
    Pager,
    Ref,
    Stat,
    Stats,
    Table,
    Text,
    Timeline,
    When,
    num_fr,
)
from mika.vocab.episodes import Kind
from mika.vocab.people import is_identifiable

#: ses prises de parole d'elle-même, relues dans le fil, par page (tout l'historique)
SPOKEN_PAGE = 25
EXCERPT = 160


#: ses retenues, en mots (la console les nomme aussi : ``app/console.py``)
VETO_FR = {c.DAILY_CAP: "le plafond du jour est atteint", c.UNANSWERED: "une initiative est restée sans réponse",
           c.AWAITING_REPLY: "elle attend sa réponse (elle a écrit en dernier)", c.CHANGED_MIND: "elle s'est ravisée",
           c.QUIET_REQUESTED: "la personne a demandé un moment de calme",
           c.HESITATING: "elle hésite encore (ses derniers essais ont fini en silence)"}


def _name(frame: Frame, handle: str) -> str:
    if not handle:
        return "quiconque était là"
    return identity_c.person_name(frame, handle) or handle  # la clé, au survol ou dans le lien


def _restraint_fr(frame: Frame) -> str:
    m = restraint(frame)
    if m.veto == c.DAILY_CAP:
        return "retenues : le plafond du jour est atteint"
    if m.veto is not None:
        return f"retenues : {VETO_FR.get(m.veto, m.veto)}"
    return f"plus rares (décalage {num_fr(m.shift, 1, signed=True)})" if m.shift else "libres"


def _handles(frame: Frame, handle: str) -> tuple[str, ...]:
    """Toutes les adresses de la personne derrière cette adresse : elle peut
    répondre d'ailleurs (un compte extérieur après le navigateur)."""
    if not handle:
        return ()
    person = frame.get(identity_c.PERSON(handle)) or handle
    return tuple(sorted({handle, *frame.get(identity_c.HANDLES(person))}))


def _spoken(frame: Frame, ctx: InspectContext) -> tuple[list[tuple[int, str, str | None, int]], Pager]:
    """Une page de ce qu'elle a dit d'elle-même (salutations et rappels compris),
    et quand la personne lui a écrit depuis, de n'importe laquelle de ses
    adresses (0 : pas encore) : (instant, adresse, texte, réponse) ; ``?avant=`` :
    la suite, plus ancienne."""
    pager = Pager(param="avant", size=SPOKEN_PAGE)
    if ctx.store is None:
        return [], pager
    t = transcript_c.thread_table()
    before = ctx.int_param("avant", 0)
    query = select(t.c.id, t.c.at, t.c.person, t.c.text).where(t.c.role == "assistant",
                                                                t.c.kind == str(Kind.INITIATIVE))
    if before:
        query = query.where(t.c.id < before)
    rows = ctx.store.query_mind(query.order_by(t.c.id.desc()).limit(SPOKEN_PAGE + 1))
    page = rows[:SPOKEN_PAGE]
    if len(rows) > SPOKEN_PAGE:
        pager = Pager(param="avant", size=SPOKEN_PAGE, older=(("avant", str(page[-1][0])),))
    out = []
    for n, at, person, text in page:
        handles = _handles(frame, str(person or ""))
        answered = 0
        if handles:
            got = ctx.store.query_mind(select(func.min(t.c.at)).where(t.c.role == "user", t.c.person.in_(handles),
                                                                       t.c.id > n))
            answered = int(got[0][0] or 0) if got else 0
        out.append((int(at), str(person or ""), text, answered))
    return out, pager


def _excerpt(text: str | None) -> str:
    if text is None:
        return "(oublié)"
    return text if len(text) <= EXCERPT else text[:EXCERPT - 1] + "…"


def _entry(frame: Frame, ctx: InspectContext, at: int, handle: str, text: str | None, answered: int) -> Entry:
    person = frame.get(identity_c.PERSON(handle)) if handle else ""
    name = _name(frame, person)
    href = Ref.subject("person", person, name) if is_identifiable(person) else None
    if not handle:
        tone, meta = "muted", "à personne en particulier"
    elif answered:
        tone, meta = "ok", f"répondue — {ctx.when(answered)}"
    else:
        tone, meta = "warn", "sans réponse pour l'instant"
    return Entry(at, f"à {name}", _excerpt(text), tone=tone, href=href, meta=meta)


def _stretch(s: AgencyState, p: AgencyParams, ignored: int) -> float:
    """La période réfractaire allongée par les initiatives ignorées d'affilée."""
    return length(s, p, ignored)


@AGENCY.inspect("initiatives", title="Initiatives", section="decisions", order=50,
                description="Combien elle prend la parole d'elle-même, ce qui la retient, et si on lui répond.")
def _inspect(s: AgencyState, frame: Frame, ctx: InspectContext) -> list[Block]:
    p = params(frame.env.params_of("agency", frame.root))
    r = frame.get(c.AGENCY)
    ignored = frame.get(attention_c.IGNORED)
    now = frame.now
    capped = r.initiatives_today >= p.daily_cap
    refractory: Cell
    if r.refractory_until > now:
        refractory, refractory_sub = When(r.refractory_until), "son recul s'estompe jusque-là"
    elif r.refractory_until:
        refractory, refractory_sub = Text("terminée", kind="muted"), f"depuis {ctx.when(r.refractory_until)}"
    else:
        refractory, refractory_sub = Text("—", kind="muted"), "aucune initiative encore"
    stretch = _stretch(s, p, ignored)
    tz = frame.env.tz_of(frame.root)
    today = frame.local().date()
    counted = tuple((When(t), "oui" if local(t, tz).date() == today else "non") for t in reversed(s.initiatives))
    spoken, spoken_pager = _spoken(frame, ctx)
    return [
        Stats((
            Stat("aujourd'hui", Meter(r.initiatives_today / max(1, p.daily_cap), f"{r.initiatives_today} / {p.daily_cap}",
                                      tone="warn" if capped else ""),
                 sub="plafond atteint" if capped else "initiatives ordinaires comptées", tone="warn" if capped else ""),
            Stat("période réfractaire", refractory, sub=refractory_sub),
            Stat("ignorées d'affilée", ignored, tone="warn" if ignored else "",
                 sub=f"période allongée à {stretch / MINUTE:.0f} min" if ignored else "on lui répond"),
            Stat("initiatives ordinaires", _restraint_fr(frame), sub="saluer, dire un rappel promis : hors budget"),
        ), title="Son budget"),
        Timeline(tuple(_entry(frame, ctx, *row) for row in spoken), title="Ce qu'elle a dit d'elle-même",
                 empty="elle n'a encore rien dit d'elle-même", pager=spoken_pager),
        Fields((
            ("dernière initiative comptée", ctx.when(r.last_initiative_at) if r.last_initiative_at else "—"),
            ("durée tirée à la dernière", f"{(s.refractory_us or p.refractory_us) / MINUTE:.0f} min"),
            ("allongement par ignorée", f"×{num_fr(p.ignored_backoff)}, au plus {p.max_refractory_us / HOUR:.0f} h"),
            ("prévenir (un mail important, un projet qui bloque)",
             "période de base seulement — être ignorée n'y change rien"),
            ("dernier murmure", ctx.when(r.murmured_at) if r.murmured_at else "—"),
            ("dernière hésitation", ctx.when(r.hesitated_at) if r.hesitated_at else "—"),
        ), title="En détail", columns=2),
        Disclosure("Initiatives comptées (dernières 24 h)", (
            Table((Column("quand", "fit"), "aujourd'hui"), counted, title="Initiatives comptées",
                  empty="aucune initiative comptée"),)),
    ]
