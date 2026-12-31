"""Les vues d'inspection du soi : l'estime (maintenant, vers où elle va, sa
courbe), le récit d'elle-même, la persona et le tempérament ; ses nuits
(journaux, rêves). Et la mesure de l'estime, échantillonnée pour les courbes.

Lecture seule, bornée ; un texte effacé par l'oubli se montre comme tel.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from typing import Any

from sqlalchemy import select

from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import self_ as c
from mika.faculties.self.character import current as character_of
from mika.faculties.self.esteem import ACHIEVED, HEARD, IGNORED, PROMISE, STUCK, doubt_cause, esteem
from mika.faculties.self.faculty import SELF, SelfState, lived_date
from mika.faculties.self.inner import keeper_of
from mika.faculties.self.inspect_evolution import evolution
from mika.faculties.self.inspect_timeline import Milestone
from mika.faculties.self.interests import fresh_leads, glow, level
from mika.faculties.self.lines import KNOWN_LINES
from mika.faculties.self.model import (
    FINISHED,
    FINISHING,
    FORESIGHT,
    KEPT,
    PROMISES,
    SLIPPED,
    STRUGGLED,
    knows,
)
from mika.faculties.self.narrative import changes_since
from mika.faculties.self.night import told_day
from mika.faculties.self.params import SelfParams, params
from mika.faculties.self.records import Dream, Journal, Mark
from mika.kernel import forms
from mika.kernel.clock import DAY, HOUR
from mika.kernel.frame import Frame
from mika.kernel.inspect import (
    Badge,
    Block,
    Cell,
    Chart,
    Column,
    Disclosure,
    Entry,
    Fields,
    Grid,
    InspectContext,
    Meter,
    Note,
    Pager,
    Prose,
    Ref,
    Row,
    Series,
    Stat,
    Stats,
    Table,
    Text,
    Timeline,
    When,
    agree,
    num_fr,
    pct_fr,
    plural,
    relative_fr,
    short_day_fr,
)
from mika.kernel.text import clipped
from mika.vocab import temperament as T
from mika.vocab.affect import emotion_cell
from mika.vocab.interests import ASLEEP, PERSONA, PRESENT, VIVID, subject_of
from mika.vocab.people import named_label

FORGOTTEN = "(oublié)"
CLAMP = 200
#: la chronologie montre les plus récentes ; toutes ses nuits se lisent par pages
RECENT = 14
#: l'aperçu en tête de page (le reste se lit dans l'historique paginé, dessous)
PREVIEW = 4
PAGE = 14
#: la courbe de l'estime
CURVE_DAYS = 7

TEMPERAMENT_FR = {
    "reactivity": ("réactivité", "à quel point un mot la touche : masse, amortissement, gain des impulsions"),
    "resilience": ("résilience", "les constantes de temps de l'humeur et des postures, la guérison des rancunes"),
    "contagion": ("contagion", "ce que ses relations font à son humeur générale (0 = cloisonnée)"),
    "optimism": ("optimisme", "la valence du repos, les seuils d'ennui et de détresse"),
    "sociability": ("sociabilité", "l'horizon du besoin social, le rythme des relances"),
    "curiosity": ("curiosité", "l'horizon de la curiosité, le seuil d'ouverture d'une exploration"),
    "perseverance": ("persévérance", "le budget de séances, la demi-vie de l'envie, les échecs avant blocage"),
    "chronotype": ("chronotype", "le décalage du rythme circadien (0 = lève-tôt, 1 = oiseau de nuit)"),
}
DREAM_FR = {c.NIGHTMARE: "cauchemar", c.PLEASANT: "doux", c.MELANCHOLIC: "mélancolique", c.MIXED: "mêlé",
            c.MUNDANE: "banal", c.ASSOCIATIVE: "étrange"}
DREAM_TONE = {c.NIGHTMARE: "danger", c.PLEASANT: "ok", c.MELANCHOLIC: "warn", c.MIXED: "info",
              c.MUNDANE: "muted", c.ASSOCIATIVE: "info"}
#: la sorte d'une entrée de ses nuits et « souvenu au réveil » d'un rêve : la clé de leur étiquette (``journal``,
#: ``dream`` ; ``yes``, ``no``), que lit l'onglet dessiné (``app/handmade/tabs/thoughts.py``), jamais ses mots
JOURNAL_KIND = "journal"
DREAM_KIND = "dream"
JOURNAL_ENTRY = Badge("journal", key=JOURNAL_KIND)
KEPT_ON_WAKING = Badge("oui", "info", key="yes")
LOST_ON_WAKING = Badge("non", "muted", key="no")
CAUSE_FR = {IGNORED: "une initiative restée sans réponse", HEARD: "une réponse après des initiatives ignorées",
            ACHIEVED: "quelque chose mené à bout", STUCK: "un blocage", PROMISE: "une promesse non tenue",
            c.THANKED: "un merci", c.COMPLIMENTED: "un compliment", c.INSULTED: "une insulte",
            c.APOLOGIZED: "des excuses", c.DISAPPOINTED: "une déception"}


def feeling(name: str) -> str:
    cell = emotion_cell(name)
    return cell if isinstance(cell, str) else cell.text


def names(frame: Frame, keys: Sequence[str]) -> str:
    out = [named_label(k).title() if k.startswith("name:") else (frame.get(identity_c.IDENTITY(k)).name or k) for k in keys]
    return ", ".join(out) or "personne"


def _p(frame: Frame) -> SelfParams:
    return params(frame.env.params_of("self", frame.root))


# ── L'estime, mesurée ─────────────────────────────────────────────────────


@SELF.series("estime", label="Estime", unit="%", lo=0, hi=1)
def _esteem_series(s: SelfState, frame: Frame) -> float:
    return round(esteem(s, frame.now, _p(frame)), 4)


def _word(value: float, p: SelfParams) -> tuple[str, str]:
    if value < p.doubt_below:
        return "elle doute un peu d'elle", "warn"
    if value > p.assured_above:
        return "sûre d'elle", "ok"
    return "ni doute ni assurance", ""


def _trend(s: SelfState, value: float, p: SelfParams) -> str:
    """Où va son estime : vers son niveau de repos (``esteem_rest``, dérivé de son tempérament), dit en %."""
    if not s.esteem_at:
        return "au repos : jamais bousculée"
    rest = p.esteem_rest
    if abs(value - rest) < 0.005:
        return "revenue au repos"
    return f"remonte vers {pct_fr(rest)}" if value < rest else f"redescend vers {pct_fr(rest)}"


# ── Soi ───────────────────────────────────────────────────────────────────


def _esteem(s: SelfState, frame: Frame, ctx: InspectContext) -> list[Block]:
    p = _p(frame)
    now = esteem(s, frame.now, p)
    word, tone = _word(now, p)
    since = frame.now - CURVE_DAYS * DAY
    points = tuple(ctx.series("self.estime", since))
    curve = Chart((Series("Estime", points, 1),), title=f"L'estime sur {CURVE_DAYS} jours", unit="%", y=(0.0, 1.0),
                  zero=0.5, since=since, until=frame.now,
                  empty="pas encore de mesure (une toutes les dix minutes)")
    lived = s.souvenirs - s.narrated_souvenirs
    stats = Stats((
        Stat("Estime", Meter(now, pct_fr(now), tone), f"{word} · {_trend(s, now, p)}", tone,
             trend=Chart((Series("Estime", points, 1),), kind="spark", unit="%", y=(0.0, 1.0)) if points else None),
        Stat("Au dernier coup", pct_fr(s.esteem) if s.esteem_at else "—",
             relative_fr(s.esteem_at, frame.now) if s.esteem_at else "jamais bousculée"),
        Stat("Son récit", When(s.narrated_at) if s.narrated_at else "jamais",
             f"{plural(lived, 'souvenir vécu', 'souvenirs vécus')} depuis"),
        Stat("La persona", s.revisions, agree(s.revisions, "révision", "révisions")),
    ))
    rules = Fields((
        ("demi-vie du retour au repos", f"{num_fr(p.esteem_half_life_us / HOUR)} h"),
        ("bornes", f"{pct_fr(p.esteem_min)} – {pct_fr(p.esteem_max)}"),
        ("elle doute sous", pct_fr(p.doubt_below)),
        ("sûre d'elle au-dessus de", pct_fr(p.assured_above)),
        ("ce qui la bouscule", f"une initiative ignorée {num_fr(p.ignored_knock, 2, signed=True)}, une réponse qui "
                               f"rompt la série {num_fr(p.heard_again_knock, 2, signed=True)}, un but bloqué "
                               f"{num_fr(p.stuck_knock, 2, signed=True)}, une promesse non tenue "
                               f"{num_fr(p.broken_promise_knock, 2, signed=True)}"),
        ("ce qu'elle mène à bout", f"{num_fr(p.achieved_base, 2, signed=True)} à "
                                   f"{num_fr(p.achieved_base + p.achieved_effort, 2, signed=True)} "
                                   f"selon l'effort (plein à {p.achieved_full_steps} séances, s'il est prouvé), "
                                   f"au plus {num_fr(p.achieved_daily_cap, 2, signed=True)} par jour"),
        ("ce qu'on lui dit d'elle", f"un merci ou un compliment {num_fr(p.thanked_knock, 3, signed=True)}, une "
                                    f"insulte qui la vise {num_fr(p.insulted_knock, 3, signed=True)} (une amitié : "
                                    f"en entier ; une connaissance : × "
                                    f"{num_fr(p.acquaintance_weight, 2)} ; pas encore de lien : × "
                                    f"{num_fr(p.stranger_weight, 2)}), au plus {num_fr(p.social_daily_cap, 2)} par "
                                    "personne et par jour"),
        ("des excuses", f"lui rendent {pct_fr(p.apology_mend)} de ce que les mots de cette personne lui avaient "
                        "coûté ce jour-là — une fois par jour, et seulement s'il y avait de quoi pardonner"),
        ("une rêverie", "n'est pas une réussite : elle ne la relève pas"),
    ), title="L'estime", columns=2)
    knocks = Table((Column("quand", "fit"), Column("pourquoi"), Column("coup", "fit")),
                   tuple((When(k.at), CAUSE_FR.get(k.cause, k.cause), num_fr(k.delta, 3, signed=True))
                         for k in reversed(s.knocks)),
                   title="Les derniers coups", empty="jamais bousculée")
    cause = doubt_cause(s, frame.now, p) if now < p.doubt_below else ""
    blocks: list[Block] = [stats, curve, rules, knocks]
    if cause:
        blocks.insert(1, Note(f"Elle doute un peu d'elle : {cause}.", tone="warn"))
    return blocks


def _narrative(s: SelfState, frame: Frame, ctx: InspectContext) -> list[Block]:
    p = _p(frame)
    souvenirs = plural(s.souvenirs - s.narrated_souvenirs, "souvenir", "souvenirs")
    worth = plural(p.narrative_min_souvenirs, "vaut", "valent")
    defining = plural(s.self_beliefs - s.narrated_self_beliefs, "note sur elle qui la définit",
                      "notes sur elle qui la définissent")
    changed = plural(s.changes - s.narrated_changes, "changement d'avis", "changements d'avis")
    lived = plural(s.lived - s.narrated_lived, "moment vécu", "moments vécus")
    facts = Fields((
        ("écrit", When(s.narrated_at) if s.narrated_at else "jamais"),
        ("ce qui a changé depuis", f"{num_fr(changes_since(s, frame, p))} (il en faut {num_fr(p.narrative_min_changes)} "
                                   f"pour le réécrire, au plus une fois toutes les "
                                   f"{num_fr(p.narrative_every_us / HOUR)} h)"),
        ("dont", f"{souvenirs} ({worth} un changement), {defining}, {changed}, {lived} à travers quelqu'un ; "
                 "ce qu'elle sait d'elle et ce qui la passionne comptent double"),
        ("en ce moment", "réécriture attendue : une de ses sources a changé" if s.narrative_stale else "à jour"),
        *_inner_facts(s, frame),
    ), title="Son récit d'elle-même")
    personal = s.inner.text_ref if s.inner.keeper and s.inner.keeper == keeper_of(frame) and not s.inner.masked else ""
    refs = [r for r in (s.narrative_ref, personal) if r]
    if not refs:
        empty = "Son récit est suspendu." if s.inner.text_ref else "Elle ne s'est pas encore racontée."
        return [facts, Note(empty, tone="muted")]
    texts = ctx.store.content(refs)
    titles = {s.narrative_ref: "« Je suis quelqu'un qui… »", s.inner.text_ref: "Son récit intime"}
    return [facts, *(Prose(texts.get(r) or FORGOTTEN, title=titles[r]) for r in refs)]


def _inner_facts(s: SelfState, frame: Frame) -> tuple[tuple[str, Any], ...]:
    """Son récit intime (ADR 0391) : quand, devant qui il lui revient, où il en est."""
    if not s.inner.text_ref:
        return (("son récit intime", "jamais écrit : elle n'a encore rien vécu qui ne puisse se dire à tous"),)
    if not s.inner.keeper or s.inner.keeper != keeper_of(frame):
        return (("son récit intime", "suspendu après un changement de personne de référence"),)
    keeper = frame.get(identity_c.IDENTITY(s.inner.keeper)).name
    state = "suspendu jusqu’à réécriture après le retrait d’une source" if s.inner.masked else \
        "réécriture attendue : une de ses sources a changé" if s.inner.stale else "à jour"
    return (("son récit intime, écrit", When(s.inner.at)),
            ("il lui revient", f"en privé, devant {keeper or 'sa propriétaire'}, qui sait déjà ce qu'il reprend ; "
                               "devant les autres, celui de tous"),
            ("où il en est", state))


#: Sa nature, telle que la console la dit (les choix du champ de la persona).
NATURE_FR = {c.AI: "une IA qui le sait", c.EMBODIED: "une personne (incarnée)"}


def _lines(values: Sequence[str]) -> Cell:
    return Text(" · ".join(values), clamp=CLAMP) if values else Text("—", kind="muted")


def _persona(s: SelfState) -> list[Block]:
    doc = s.persona
    t = doc.temperament
    persona = Fields((
        ("nom", doc.name),
        ("nature", NATURE_FR.get(doc.nature, doc.nature)),
        ("description", Text(doc.description, clamp=CLAMP) if doc.description else Text("—", kind="muted")),
        ("portrait", Text(doc.portrait, clamp=CLAMP) if doc.portrait.strip() else Text("—", kind="muted")),
        # le caractère que le modèle écrit d'elle (ADR 0139)
        ("caractère écrit par le modèle", Text(text, clamp=CLAMP)
         if (text := character_of(s)) else Text("pas encore écrit", kind="muted")),
        ("fil de référence (autrice)", Text(doc.reference_thread, clamp=CLAMP) if doc.reference_thread.strip()
         else Text("—", kind="muted")),
        ("langue", doc.language),
        ("fuseau", doc.timezone),
        ("ce qui est vrai d'elle", _lines(doc.facts)),
        ("centres d'intérêt", _lines(doc.interests)),
        ("salutations (seuls leurs premiers mots lui sont montrés)", _lines(doc.greetings)),
        ("exemples en conversation (montrés seulement quand elle parle à quelqu'un)", _lines(doc.samples)),
    ), title="La persona", columns=2)
    rows: list[tuple[Cell, ...]] = []
    knobs = {f.path: f for f in forms.describe(type(t))}
    for name in T.SLIDERS:
        knob = knobs.get(name)
        label, drives = TEMPERAMENT_FR.get(name, ((knob.label if knob else name).lower(),
                                                  knob.help if knob else "—"))
        value = float(getattr(t, name))
        rows.append((label, Meter(value, num_fr(value, 2)), Text(drives, kind="muted", clamp=CLAMP)))
    rows.append(("humeur de fond", emotion_cell(t.background), Text("l'humeur vers laquelle son repos penche et "
                                                                     "avec laquelle elle résonne", kind="muted")))
    key = T.profile_of(t)
    temperament = Table((Column("curseur"), Column("valeur"), Column("ce qu'il pilote")), tuple(rows),
                        title="Le tempérament (0,5 = comme la plupart des gens) — profil : "
                              + (T.PROFILES[key].label if key else "ajusté à la main"))
    labels = dict(T.NOTE_KEYS)
    character = Fields((
        ("quand on la blesse", dict(T.REACTIONS).get(t.reaction, t.reaction) or Text("—", kind="muted")),
        ("quand on la touche", dict(T.DEFENSES).get(t.defense, t.defense) or Text("—", kind="muted")),
        ("tombe amoureuse de", dict(T.LOVES_FOR).get(t.love_for, t.love_for)),
        *((f"précision · {labels.get(k, k).lower()}", Text(note, clamp=CLAMP)) for k, note in sorted(t.notes.items())),
    ), title="Quand on la blesse, quand on la touche", columns=2)
    return [persona, temperament, character]


@SELF.inspect("soi", title="Estime et récit", section="vie", order=50,
              description="Son estime d'elle-même (lente, elle revient vers son repos), le récit qu'elle fait d'elle, "
                          "sa persona et son tempérament.")
def _inspect_self(s: SelfState, frame: Frame, ctx: InspectContext) -> list[Block]:
    # un écran large : l'estime (sa courbe et ses derniers coups côte à côte, ses règles), le récit à côté de ses
    # faits, la persona ; le tempérament, détaillé dans Réglages, replié (ADR 0176)
    *head, curve, rules, knocks = _esteem(s, frame, ctx)
    persona, temperament, character = _persona(s)
    return [*head, Grid((curve, knocks)), rules, Grid(tuple(_narrative(s, frame, ctx))), persona, character,
            Disclosure(temperament.title, (replace(temperament, title=""),))]


# ── Qui elle devient (ADR 0088) ───────────────────────────────────────────

#: les sortes de notes sur elle, telles que la console les dit
SELF_KIND_FR = {"preference": "un goût", "opinion": "un avis", "claim": "un fait de sa vie",
                "hypothesis": "une hypothèse", "prediction": "un pronostic"}
SHOWN = 30


def _count(marks: Sequence[Mark], domain: str, outcome: str) -> int:
    return sum(1 for m in marks if m.domain == domain and m.outcome == outcome)


def _said(known: Sequence[str], *codes: str) -> Cell:
    lines = [KNOWN_LINES[k]() for k in codes if k in known]
    return Text(" ".join(lines)) if lines else Text("rien : pas de tendance nette", kind="muted")


def _knowing(s: SelfState, frame: Frame) -> Table:
    p = _p(frame)
    recent = [m for m in s.record if m.at >= frame.now - p.know_window_us]
    seen = [m.value for m in s.record if m.domain == FORESIGHT and m.at >= frame.now - p.foresight_window_us]
    known = knows(s.record, frame.now, p)
    days = num_fr(p.know_window_us / DAY)
    gap = f", écart moyen {num_fr(sum(seen) / len(seen), 2)}" if seen else ""
    rows = (
        ("tenir parole", f"{plural(_count(recent, PROMISES, KEPT), 'tenue', 'tenues')}, "
                         f"{plural(_count(recent, PROMISES, SLIPPED), 'laissée', 'laissées')} filer, sur {days} j",
         Text(f"« tient parole » dès {p.know_kept_from} tenues sans aucune laissée filer ; « laisse filer » dès "
              f"{p.know_slipped_from}, et plus que de tenues", kind="muted"),
         _said(known, c.PROMISES_KEPT, c.PROMISES_SLIP)),
        ("mener au bout", f"{plural(_count(recent, FINISHING, FINISHED), 'abouti', 'aboutis')}, "
                          f"{plural(_count(recent, FINISHING, STRUGGLED), 'bloqué', 'bloqués')}, sur {days} j",
         Text(f"« mène au bout » dès {p.know_done_from} aboutis pour au plus moitié de blocages ; « bloque » dès "
              f"{p.know_stuck_from}, et plus que d'aboutis", kind="muted"),
         _said(known, c.FINISHING_DONE, c.FINISHING_STRUGGLE)),
        ("voir venir", f"{plural(len(seen), 'moment', 'moments')}{gap}, sur {num_fr(p.foresight_window_us / DAY)} j",
         Text(f"au moins {p.foresight_min} moments ; « juste » sous {num_fr(p.foresight_right_below, 2)}, « à côté » "
              f"dès {num_fr(p.foresight_off_above, 2)} (dates officielles et issues inconnues exclues)", kind="muted"),
         _said(known, c.FORESIGHT_RIGHT, c.FORESIGHT_OFF)),
    )
    return Table((Column("ce qu'elle sait d'elle"), Column("ses marques"), Column("les seuils"),
                  Column("ce que son prompt en dit")), rows,
                 title="Tenir parole, mener au bout, voir venir (des tendances : son estime n'en dépend pas)")


def _changes(frame: Frame, ctx: InspectContext) -> Table:
    v = memory_c.SELF_CHANGES
    rows = ctx.store.query_mind(
        select(v.c.was, v.c.was_text, v.c.text, v.c.knowledge_kind, v.c.secret, v.c.changed_at)
        .order_by(v.c.changed_at.desc(), v.c.item.desc(), v.c.was.desc()).limit(SHOWN))
    return Table((Column("avant"), Column("maintenant"), Column("sorte"), Column("quand")), tuple(
        (Text(clipped(was_text, CLAMP)) if not secret else Badge("à taire", tone="warn"),
         Text(clipped(text, CLAMP)) if not secret else Badge("à taire", tone="warn"),
         SELF_KIND_FR.get(kind, kind), When(at)) for _was, was_text, text, kind, secret, at in rows),
        title="Ses changements d'avis sur elle-même", empty="Elle n'a pas encore changé d'avis sur elle-même.")


def _defining(frame: Frame, ctx: InspectContext) -> Table:
    v = memory_c.KNOWLEDGE
    rows = ctx.store.query_mind(
        select(v.c.text, v.c.knowledge_kind, v.c.born_at, v.c.secret)
        .where(v.c.kind == memory_c.BELIEF, v.c.about_self >= 2).order_by(v.c.born_at.desc(), v.c.id.desc())
        .limit(SHOWN))
    return Table((Column("ce qui la définit"), Column("sorte"), Column("depuis")), tuple(
        (Text(clipped(text, CLAMP)) if not secret else Badge("à taire", tone="warn"), SELF_KIND_FR.get(kind, kind),
         When(at)) for text, kind, at, secret in rows),
        title="Ses goûts, ses avis, ce qui est vrai de sa vie (ce qu'elle a dit d'elle, qui tient des mois)",
        empty="Elle n'a encore rien dit d'elle qui la définisse.")


LEVEL_FR = {VIVID: ("vif", "ok"), PRESENT: ("présent", ""), ASLEEP: ("endormi", "muted")}
PATH_FR = {"pursue": "à creuser", "settle": "éclairci", "pause": "en pause", "drop": "piste abandonnée"}
TASTE_FR = {"try": "première impression", "confirm": "confirmé", "revise": "avis révisé", "withdraw": "retiré"}


def _passions(s: SelfState, frame: Frame, ctx: InspectContext, points: list[Milestone]) -> list[Block]:
    p = _p(frame)
    refs = [i.label_ref for i in s.interests.values() if i.label_ref]
    refs += [r for i in s.interests.values() for step in i.path
             for r in (step.result_ref, step.question_ref, step.hypothesis_ref, step.taste_ref, step.reflection_ref,
                       step.hope_ref, step.lesson_ref) if r]
    texts = ctx.store.content(list(dict.fromkeys(refs)))
    rows: list[tuple[Cell, ...]] = []
    path: list[tuple[Cell, ...]] = []
    for i in sorted(s.interests.values(), key=lambda i: (-glow(i, frame.now, p), i.key)):
        g = glow(i, frame.now, p)
        word, tone = LEVEL_FR[level(g, p)]
        label = subject_of(i.line) if i.line else texts.get(i.label_ref) or FORGOTTEN
        origin = "sa persona" if i.origin == PERSONA else f"née le {frame.local(i.born_at):%d/%m}"
        rows.append((Text(clipped(label, CLAMP)), origin, Badge(word, tone=tone), Meter(g, pct_fr(g)),
                     When(i.fed_at) if i.fed_at else "jamais", str(i.feeds)))
        for step in reversed(i.path):
            disposition = PATH_FR[step.direction]
            if step.direction == "pursue" and not step.open_question(frame.now):
                disposition = "question passée"
            if step.horizon_days:
                disposition += f" · {step.horizon_days} j"
            if step.pull is not None:
                disposition += f" · ×{step.pull:g} au départ".replace(".", ",")
            change = TASTE_FR.get(step.change, "")
            if step.taste_ref:
                change = change or ("confirmé" if step.confirmed else "à éprouver")
                change += " · " + (texts.get(step.taste_ref) or FORGOTTEN)
            notes = [texts[step.reflection_ref]] if texts.get(step.reflection_ref) else []
            if hope := texts.get(step.hope_ref):
                notes.append("Attente · " + hope)
            if step.retract_lesson:
                notes.append("Interprétation retirée")
                if step.withdrawal_readings:
                    notes.append("Lectures du retrait · " + ", ".join(f"#{seq}" for seq, _ in step.withdrawal_readings))
            elif lesson := texts.get(step.lesson_ref):
                notes.append("Interprétation · " + lesson)
            read = step.readings[-1][0]
            if not i.about and label != FORGOTTEN and (observation := texts.get(step.result_ref)):
                points.append(Milestone(step.at, read, Badge("Découverte", "info", "interieur"), label,
                                        change if texts.get(step.taste_ref) else observation, section="gouts"))
            path.append((Text(label), When(step.at), Ref("event", str(read), f"#{read}"),
                         Text(clipped(texts.get(step.result_ref) or FORGOTTEN, CLAMP)),
                         disposition, Text(texts.get(step.question_ref) or "—"), Text(texts.get(step.hypothesis_ref) or "—"),
                         Text("\n".join(notes) or "—"), Text(change or "—")))
    table = Table((Column("sujet"), Column("d'où"), Column("niveau"), Column("vivacité"), Column("nourri"),
                   Column("fois")), tuple(rows), title="Ce qui la passionne",
                  empty="Aucun centre d'intérêt : sa persona n'en a pas encore.")
    leads = Fields((
        ("pistes en attente", f"{len(fresh_leads(s))} (sur {len(s.leads)} gardées ; il en faut {p.birth_min_leads} "
                              f"neuves sur {p.birth_min_days} journées pour qu'elle y réfléchisse la nuit)"),
        ("dernière réflexion", s.reflected_night or "jamais"),
        ("dernière naissance", When(s.last_birth_at) if s.last_birth_at else "jamais"),
    ), title="Ses pistes")
    if not path:
        return [table, leads]
    history = Table((Column("sujet"), Column("quand"), Column("dernière lecture"), Column("observation"), Column("suite"),
                     Column("question"), Column("hypothèse"), Column("recul"), Column("goût")), tuple(path),
                    title="Comment ses goûts évoluent")
    return [table, history, leads]


@SELF.inspect("devenir", title="Qui elle devient", section="vie", order=55,
              description="Ses aspirations, ses expériences et ce qui la fait changer d’avis sur elle-même.")
def _inspect_becoming(s: SelfState, frame: Frame, ctx: InspectContext) -> list[Block]:
    points: list[Milestone] = []
    passions = _passions(s, frame, ctx, points)
    return [_knowing(s, frame), *passions, _changes(frame, ctx), _defining(frame, ctx),
            *evolution(s, frame, ctx, points)]


# ── Nuits ─────────────────────────────────────────────────────────────────


def _remembered(d: Dream) -> str:
    if not d.remembered:
        return "oublié au réveil"
    return "souvenu au réveil, déjà raconté" if d.recalled else "souvenu au réveil"


def _day_fr(key: str) -> str:
    """Une journée de ses nuits, de sa clé (« 2026-10-20 ») à ses mots : « lun. 20 oct. » ; telle quelle si ce n'est
    pas une date. La colonne « nuit » de l'historique garde la clé : l'onglet dessiné y range ses nuits."""
    try:
        return short_day_fr(date.fromisoformat(key))
    except ValueError:
        return key


def _dream_title(d: Dream) -> str:
    return f"Rêve {DREAM_FR.get(d.kind, d.kind)} de la nuit du {_day_fr(d.night)}"


def _timeline(journals: Sequence[Journal], dreams: Sequence[Dream], frame: Frame, texts: dict[str, str]) -> Timeline:
    entries = [Entry(j.at, f"Journal du {_day_fr(j.day)}",
                     clipped(texts[j.text_ref], CLAMP) if j.text_ref in texts else FORGOTTEN,
                     meta=f"dominante : {feeling(j.dominant)} · concerne : {names(frame, j.about)}")
               for j in journals]
    entries += [Entry(d.at, _dream_title(d), clipped(texts[d.text_ref], CLAMP) if d.text_ref in texts else FORGOTTEN,
                      tone=DREAM_TONE.get(d.kind, ""), href=Ref("event", str(d.id), f"n° {d.id}"),
                      meta=f"vivacité {pct_fr(d.vividness)} · {_remembered(d)} · couleur : {feeling(d.emotion)}")
                for d in dreams]
    entries.sort(key=lambda e: -e.at)
    return Timeline(tuple(entries[:PREVIEW]), title="Ses dernières nuits, en bref",
                    empty="pas encore de nuit racontée")


def _history(s: SelfState, frame: Frame, ctx: InspectContext) -> Table:
    """Toutes ses nuits, lues dans le journal (la tranche n'en garde que les
    dernières) : par pages de quatorze, des plus récentes aux plus anciennes."""
    before = ctx.int_param("avant", 0) or None
    found = ctx.events([c.JOURNALED, c.DREAMT], PAGE + 1, before=before)  # un de plus : y a-t-il une suite ?
    events = found[:PAGE]
    remembered = {d.id: d.remembered for d in s.dreams}
    rows = []
    for e in events:
        d = e.data
        text = d.text.text
        cell = Text(text, clamp=CLAMP) if text else Text(FORGOTTEN, kind="muted")
        if e.type.name == c.DREAMT.name:
            back = remembered.get(e.seq)
            cells: tuple[Cell, ...] = (
                Ref("event", str(e.seq), f"#{e.seq}"), When(e.at),
                Badge(f"rêve {DREAM_FR.get(d.kind, d.kind)}", DREAM_TONE.get(d.kind, ""), key=DREAM_KIND), d.night,
                cell, emotion_cell(d.emotion) if d.emotion else None, Meter(d.vividness, pct_fr(d.vividness)),
                Text("plus suivi", kind="muted") if back is None else KEPT_ON_WAKING if back else LOST_ON_WAKING,
                names(frame, d.about))
        else:
            cells = (Ref("event", str(e.seq), f"#{e.seq}"), When(e.at), JOURNAL_ENTRY, d.day, cell,
                     emotion_cell(d.dominant) if d.dominant else None, None, None, names(frame, d.about))
        detail: tuple[Block, ...] = (Prose(text or FORGOTTEN, title="En entier"),)
        told = getattr(d, "shareable", None)
        if told is not None and told.text:
            detail += (Prose(told.text, title="Ce qu'elle en raconterait à quelqu'un d'autre"),)
        rows.append(Row(cells, detail=detail))
    pager = Pager(param="avant", size=PAGE, older=(("avant", str(events[-1].seq)),)) if len(found) > PAGE \
        else Pager(param="avant", size=PAGE)
    return Table((Column("n°", "fit", detail=True), Column("écrit", "fit", detail=True), Column("sorte", "fit", role="badge"), Column("nuit", "fit"),
                  Column("texte", role="body"), Column("couleur", detail=True), Column("vivacité", detail=True), Column("souvenu au réveil", "fit"),
                  Column("concerne")), tuple(rows), title="Toutes ses nuits",
                 empty="plus rien avant" if before else "pas encore de nuit racontée", pager=pager, layout="list")


@SELF.inspect("nuits", title="Journal et rêves", section="pensees", order=40,
              description="Le journal qu'elle écrit la nuit, un par journée vécue, ce qu'elle en raconte à n'importe "
                          "qui (rendu d'après les faits, sans modèle), et ses rêves (deux par nuit au plus) : ce qui "
                          "revient au réveil peut se dire le matin.")
def _inspect_nights(s: SelfState, frame: Frame, ctx: InspectContext) -> list[Block]:
    if ctx.int_param("avant", 0):  # en feuilletant l'historique, l'aperçu ne se répète pas
        return [_history(s, frame, ctx)]
    journals = [j for _, j in sorted(s.journals.items(), reverse=True)][:RECENT]
    dreams = sorted(s.dreams, key=lambda d: -d.id)[:RECENT]
    texts = ctx.store.content(sorted({r for r in (*(j.text_ref for j in journals), *(d.text_ref for d in dreams))
                                      if r}))
    blocks: list[Block] = []
    if journals:
        latest = journals[0]
        blocks.append(Prose(texts.get(latest.text_ref) or FORGOTTEN,
                            title=f"Journal du {_day_fr(latest.day)}, en entier", reading=True))
        told = ctx.store.content([latest.shareable_ref]).get(latest.shareable_ref) if latest.shareable_ref else None
        if told:
            blocks.append(Prose(told, title=f"Ce qu'elle en raconte à n'importe qui ({_day_fr(latest.day)})",
                                reading=True))
    # ce qu'elle dira de sa journée en cours, d'après les faits (sans modèle) : ce qui sera dit demain
    today = lived_date(frame)
    blocks.append(Prose(told_day(frame, ctx.store, s, today) or "—",
                        title=f"Sa journée en cours, telle qu'elle pourra la raconter ({short_day_fr(today)})",
                        reading=True))
    return [*blocks, _timeline(journals, dreams, frame, texts), _history(s, frame, ctx)]
