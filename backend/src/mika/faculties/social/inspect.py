"""Ce que ``social`` montre à un opérateur : ses liens, un par personne, et
l'onglet « Lien » de la fiche d'une personne.

Lecture seule. La proximité et le rythme sont ceux que la faculté lit (faits
``CLOSENESS`` et ``CONTACT``) ; « Pourquoi ce niveau » déroule la trace du
calcul même qui fait la proximité (``closeness_trace``), jamais un calcul à
part ; « Son histoire, cran par cran » lit le journal (``bond_shifted``,
``bond_noted``). Un profil dont le texte a été oublié s'affiche comme oublié.
La seule écriture — fixer la proximité — est une action d'opérateur
(``actions.py``), dans la barre de titre de la fiche, ouverte sur la proximité
en vigueur.

D'où vient une proximité (``closeness_origin``) et le rythme de leurs échanges
(``rhythm_of``) se lisent ici, à l'état : les cellules les disent en mots, et la
page Liens (``app/handmade/tabs/people.py``) les lit par ces fonctions, jamais
dans le texte d'une cellule.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from mika.contracts import identity as identity_c
from mika.contracts import social as c
from mika.faculties.social.faculty import (
    BOND,
    DAYS,
    GRUDGE,
    HISTORY,
    MESSAGES,
    REGARD,
    SOCIAL,
    ClosenessTrace,
    Criterion,
    SocialParams,
    SocialState,
    closeness_trace,
    params,
)
from mika.faculties.social.profile import lines_of
from mika.faculties.social.sections import refs_of
from mika.kernel.frame import Frame
from mika.kernel.inspect import (
    Badge,
    Block,
    Cell,
    Column,
    Entry,
    Fields,
    InspectContext,
    Meter,
    Note,
    Prose,
    Ref,
    Row,
    Stat,
    Stats,
    Table,
    Text,
    Timeline,
    When,
    paginate,
    plural,
)
from mika.vocab.people import is_identifiable, named_label

#: Au plus tant de personnes par page ; un résumé replié au-delà de tant de caractères.
PAGE = 50
SUMMARY_CHARS = 300
#: La proximité « automatique » (vécue) dans les formulaires : aucune déclaration.
AUTO = "auto"

#: Sans genre imposé : la console parle aussi d'Adrien.
CLOSENESS_FR = {c.STRANGER: "pas encore de lien", c.ACQUAINTANCE: "connaissance", c.FRIEND: "amitié",
                c.CLOSE: "proche"}
CLOSENESS_TONE = {c.STRANGER: "muted", c.ACQUAINTANCE: "", c.FRIEND: "info", c.CLOSE: "ok"}
#: les liens qu'on lui a racontés (``memory.Relation``), et ce qu'ils sont devenus : les mots de la console et de la
#: fiche d'un contact (ADR 0358)
RELATION_FR = {"friend": "amitié", "family": "famille", "partner": "en couple", "colleague": "travail",
               "acquaintance": "connaissance", "hostile": "en froid"}
RELATION_STATUS_FR = {"ended": "fini", "uncertain": "incertain"}
FORGOTTEN = "(oublié)"
#: d'où vient sa proximité (``closeness_origin``) : fixée par un opérateur, vécue avec le plancher de sa propriétaire,
#: vécue
DECLARED, OWNER_FLOOR, LIVED = "declared", "owner_floor", "lived"
#: … en mots, dans la colonne « proximité » de la vue Liens, après l'échelon (la tuile de Lien : ``_origin_said``)
ORIGIN_CELL = {DECLARED: "déclarée", OWNER_FLOOR: "vécue, plancher « propriétaire »", LIVED: "vécue"}
#: les critères d'un niveau, en mots ; ceux que l'affect décide (non lus sans l'histoire d'une amie). Les messages
#: sont ceux qui lui étaient adressés : un message entendu dans un groupe sans lui être adressé ne compte pas
CRITERION_FR = {DAYS: "jours de contact", MESSAGES: "messages adressés à elle", HISTORY: "histoire vécue (jours)",
                REGARD: "chaleur", BOND: "attachement", GRUDGE: "hostilité"}
_COUNTED = frozenset({DAYS, MESSAGES, HISTORY})
_AFFECT = frozenset({REGARD, BOND, GRUDGE})
#: les crans d'un lien montrés au plus sur sa frise
SHIFTS_SHOWN = 20
#: ce qui a fait basculer un cran, en mots : une montée, ce qu'elle a tenu pour acquis sans le vivre…
CAUSE_FR = {c.BOND_TIME: "le temps vécu ensemble", c.BOND_ATTACHMENT: "l'attachement",
            c.BOND_REGARD: "la chaleur installée", c.BOND_START: "relevé à la mise en service",
            c.BOND_DECLARED: "fixé par un opérateur", c.BOND_OWNER: "sa propriétaire, d'office"}
#: … et un refroidissement
COOLED_FR = {c.BOND_REGARD: "une froideur installée (la chaleur et l'attachement sont retombés)",
             c.BOND_GRUDGE: "une rancune"}


def _known(s: SocialState) -> set[str]:
    return {*s.contacts.keys(), *s.profiles.keys(), *s.declared.keys(), *s.greeted.keys()}


def _name(frame: Frame, person: str) -> str:
    if person.startswith("name:"):
        return named_label(person).title()
    return frame.get(identity_c.IDENTITY(person)).name or person


def _ref(frame: Frame, person: str, tab: str = "") -> Ref:
    return Ref.subject("person", person, _name(frame, person), tab)


def owner_floor(frame: Frame) -> str:
    """Le plancher de sa propriétaire, en mots (« amitié ») : celui que règle la faculté ; vide s'il n'y en a pas
    (« comme tout le monde »)."""
    floor = params(frame.env.params_of("social", frame.root)).owner_floor
    return CLOSENESS_FR[floor] if floor in (c.ACQUAINTANCE, c.FRIEND) else ""


def closeness_origin(s: SocialState, frame: Frame, person: str) -> str:
    """D'où vient sa proximité : ``DECLARED`` (fixée par un opérateur, elle l'emporte), ``OWNER_FLOOR`` (vécue, sa
    propriétaire, qui a d'office au moins ``owner_floor``), ``LIVED`` (vécue)."""
    if person in s.declared:
        return DECLARED
    return OWNER_FLOOR if frame.get(identity_c.IS_OWNER(person)) and owner_floor(frame) else LIVED


def _closeness_text(s: SocialState, frame: Frame, person: str) -> str:
    level = frame.get(c.CLOSENESS(person))
    return f"{CLOSENESS_FR.get(level, level)} ({ORIGIN_CELL[closeness_origin(s, frame, person)]})"


def _closeness(s: SocialState, frame: Frame, person: str) -> Badge:
    return Badge(_closeness_text(s, frame, person), CLOSENESS_TONE.get(frame.get(c.CLOSENESS(person)), ""))


def _origin_said(s: SocialState, frame: Frame, person: str) -> str:
    """Sous la tuile « proximité » de Lien : d'où elle vient, en mots."""
    origin = closeness_origin(s, frame, person)
    if origin == DECLARED:
        return "déclarée par un opérateur"
    return f"vécue, au moins « {owner_floor(frame)} » : sa propriétaire" if origin == OWNER_FLOOR else "vécue"


def rhythm_of(reading: c.ContactReading) -> tuple[str, bool]:
    """Le rythme de leurs échanges en mots (« tous les 3 jours »), et s'il est mesuré sur leur histoire (sinon : un
    repli selon la proximité)."""
    n = round(reading.rhythm_days)
    return ("tous les jours" if n <= 1 else f"tous les {n} jours"), reading.measured


def _rhythm(reading: c.ContactReading) -> str:
    every, measured = rhythm_of(reading)
    return f"{every} — {'mesuré' if measured else 'repli selon la proximité'}"


def _ratio(value: float) -> str:
    return f"{value:.1f}".replace(".", ",")


def _silence(reading: c.ContactReading, p: SocialParams, weight: float = 1.0) -> Cell:
    """Le silence rapporté à son rythme : la jauge est à moitié pleine au seuil
    où elle lui manque (une fois et demie son rythme, par défaut ; plus tôt
    pour sa propriétaire, ``weight``)."""
    if not reading.last_in:
        return Text("jamais écrit", "muted")
    threshold = p.recontact_factor / weight
    full = 2 * threshold
    missed = reading.silence_ratio >= threshold
    return Meter(min(1.0, reading.silence_ratio / full) if full > 0 else 0.0, f"×{_ratio(reading.silence_ratio)}",
                 "warn" if missed else "")


def _number(value: float) -> str:
    return f"{value:.2f}".replace(".", ",")


def _amount(key: str, value: float) -> str:
    return str(round(value)) if key in _COUNTED else _number(value)


def _criterion(cr: Criterion, days: int, settled: bool, p: SocialParams) -> str:
    """Un critère tel que le calcul l'a lu : la valeur, le seuil, ✓ ou ✗ (``days`` : ses jours de contact)."""
    label, value, bar = CRITERION_FR.get(cr.key, cr.key), _amount(cr.key, cr.value), _amount(cr.key, cr.threshold)
    if cr.key == GRUDGE:
        if cr.held:
            return f"sans rancune : {label} {value} < {bar} ✓" + (" (amitié installée)" if settled else "")
        return (f"rancune : {label} {value} ≥ {bar} ✗"
                + (" (assez lourde pour défaire une amitié installée)" if settled else
                   " (une amitié naissante ne la passe pas)"))
    if cr.key == BOND and not cr.held and cr.value <= 0.0:
        text = f"{label} nul ✗ (il en faut un)"
    else:
        text = f"{label} {value} {'≥' if cr.held else '<'} {bar} {'✓' if cr.held else '✗'}"
    if cr.key == BOND and p.close_long_bond < p.close_bond:
        if days >= p.close_long_days:
            text += f" (longue histoire : {days} jours de contact)"
        elif not cr.held:
            text += f" ({_number(p.close_long_bond)} suffirait après {p.close_long_days} jours de contact : {days})"
    return text


def _criteria(level: tuple[Criterion, ...], days: int, settled: bool, affect: bool, p: SocialParams) -> str:
    """Les critères d'un niveau : « ; » entre ceux qu'il faut tous, « ou » devant celui qui suffit à la place."""
    parts: list[str] = []
    for cr in level:
        if not affect and cr.key in _AFFECT:
            continue  # pas lu : il n'y changerait rien
        text = _criterion(cr, days, settled, p)
        if cr.either and parts:
            parts[-1] = f"{parts[-1]} ou {text}"
        else:
            parts.append(text)
    return " ; ".join(parts)


def _steps(trace: ClosenessTrace, p: SocialParams) -> list[tuple[str, str, str]]:
    """Ce que le calcul de la proximité vécue a lu et tranché, dans l'ordre : les critères du niveau atteint et du
    suivant (sur la fenêtre), le silence, le plancher d'histoire, celui de la propriétaire."""
    steps: list[tuple[str, str, str]] = []
    window, everything = trace.window, trace.everything
    if window is None or everything is None:
        steps.append(("leur histoire", "aucune", "cette personne ne lui a jamais écrit"))
    else:
        settled = everything.days >= p.friendship_settled_days
        if not trace.affect:
            steps.append(("affect", "pas encore compté",
                          f"pas l'histoire d'une amie ({plural(everything.days, 'jour', 'jours')} de contact pour "
                          f"{p.friend_days}, {plural(everything.messages, 'message', 'messages')} pour "
                          f"{p.friend_messages}) : ni la chaleur, ni l'attachement, ni la rancune n'y changeraient "
                          "rien"))
        for rank in (window.rank, window.rank + 1):
            if 0 < rank < len(c.CLOSENESS_LEVELS):
                steps.append((CLOSENESS_FR[c.CLOSENESS_LEVELS[rank]],
                              "atteint ✓" if rank <= window.rank else "pas atteint ✗",
                              _criteria(window.criteria[rank], window.days, settled, trace.affect, p)))
        ratio = trace.silent / trace.rhythm_days if trace.rhythm_days > 0 else 0.0
        lost = ("un cran perdu" if window.rank > 0 else "rien à perdre") if trace.lost else "aucun cran perdu"
        steps.append(("silence", lost,
                      f"{plural(trace.silent, 'jour', 'jours')} depuis leur dernier jour de contact, "
                      f"×{_ratio(ratio)} le rythme "
                      f"qu'elles avaient ({_ratio(trace.rhythm_days)} j) ; un cran se perd à "
                      f"{_ratio(trace.silence_bar)} j (×{_ratio(p.closeness_silence_factor)} son rythme, jamais "
                      f"avant {p.closeness_silence_min_days} j)"))
        if trace.floor > 0:
            was = CLOSENESS_FR[c.CLOSENESS_LEVELS[everything.rank]]
            why = (f"un cran sous ce qu'elles ont été sur toute leur histoire : {was} "
                   f"({plural(everything.days, 'jour', 'jours')} de contact, "
                   f"{plural(everything.messages, 'message', 'messages')})")
            if trace.short and everything.rank - 1 > trace.floor:
                why = (f"une histoire courte ({plural(everything.days, 'jour', 'jours')} de contact, moins de "
                       f"{p.lasting_days}) que "
                       f"son silence a dépassée ({trace.silent} j de silence pour {trace.history} j vécus "
                       "ensemble) : connaissance au plus")
            elif everything.days >= p.lasting_days:
                why += (f" — une longue amitié ({p.lasting_days} jours de contact ou plus) le garde, quel que soit "
                        "le silence")
            if trace.floor > window.rank - (1 if trace.lost else 0):
                why += " ; c'est lui qui tient le niveau"
            steps.append(("plancher d'histoire", CLOSENESS_FR[c.CLOSENESS_LEVELS[trace.floor]], why))
    if trace.owner:
        if trace.level != trace.lived_level:
            steps.append(("plancher de la propriétaire", CLOSENESS_FR.get(trace.level, trace.level),
                          f"sa propriétaire reconnue : au moins {CLOSENESS_FR.get(p.owner_floor, p.owner_floor)} "
                          "d'office — jamais « proche » : ça se vit"))
        else:
            steps.append(("plancher de la propriétaire", "levé",
                          f"une rancune lourde (hostilité {_number(trace.hostility)} ≥ {_number(p.grudge_demote)}) "
                          "le lève, comme elle défait une amitié installée"))
    return steps


def _why(trace: ClosenessTrace, lived: ClosenessTrace, p: SocialParams) -> Table:
    """Pourquoi ce niveau : la trace du calcul même qui fait la proximité (``lived`` : sans la déclaration)."""
    steps: list[tuple[str, str, str]] = []
    if trace.declared:
        steps.append(("déclarée", CLOSENESS_FR.get(trace.level, trace.level),
                      "fixée par un opérateur : elle l'emporte ; ce qui suit est ce que leur histoire en ferait"))
    steps += _steps(lived, p)
    if trace.declared:
        steps.append(("vécue, elle serait", CLOSENESS_FR.get(lived.level, lived.level),
                      "sans la déclaration (« automatique »)"))
    steps.append(("niveau retenu", CLOSENESS_FR.get(trace.level, trace.level), "celui qui vaut"))
    window = lived.window
    caption = (f"Jours de contact et messages : ceux des {p.closeness_window_days} derniers jours "
               f"({plural(window.days, 'jour', 'jours')} de contact, "
               f"{plural(window.messages, 'message adressé', 'messages adressés')} à elle) ; l'histoire vécue va "
               "de leur premier à leur dernier jour de contact ; l'histoire plus ancienne fait le plancher."
               if window is not None else "")
    return Table(("étape", "valeur", "pourquoi"), tuple(steps), title="Pourquoi ce niveau", caption=caption)


def _rose(before: str, after: str) -> bool:
    levels = c.CLOSENESS_LEVELS
    return before in levels and after in levels and levels.index(after) > levels.index(before)


def _history(frame: Frame, ctx: InspectContext, person: str) -> Timeline:
    """La frise de ce lien : chaque cran qu'elle a remarqué et ce qui l'a fait basculer, et ceux qu'elle a tenus
    pour acquis sans les vivre — sous toutes les adresses de la personne, du plus récent au plus ancien."""
    found: dict[int, Any] = {}
    for key in sorted({person, *frame.get(identity_c.HANDLES(person))}):
        for e in ctx.events([c.BOND_SHIFTED, c.BOND_NOTED], SHIFTS_SHOWN, where=("person", key)):
            found[e.seq] = e
    entries: list[Entry] = []
    for e in sorted(found.values(), key=lambda e: e.seq, reverse=True)[:SHIFTS_SHOWN]:
        d, href = e.data, Ref("event", str(e.seq), "événement")
        if isinstance(d, c.BondShifted):
            rose = _rose(d.before, d.after)
            cause = (CAUSE_FR if rose else COOLED_FR).get(d.cause, d.cause)
            entries.append(Entry(e.at, CLOSENESS_FR.get(d.after, d.after),
                                 f"après « {CLOSENESS_FR.get(d.before, d.before)} » — ce qui l'a fait basculer : "
                                 f"{cause} ; elle l'a remarqué", tone="ok" if rose else "warn", href=href))
        else:
            entries.append(Entry(e.at, CLOSENESS_FR.get(d.level, d.level),
                                 f"tenu pour acquis sans le vivre : {CAUSE_FR.get(d.cause, d.cause)}", tone="muted",
                                 href=href))
    return Timeline(tuple(entries), title="Son histoire, cran par cran",
                    empty="aucun cran relevé pour l'instant : elle n'a pas encore fait le point sur ce lien")


def _texts(s: SocialState, people: list[str], ctx: InspectContext) -> dict[str, str] | None:
    refs = [r for p in people if p in s.profiles for r in refs_of(s.profiles[p])]
    if ctx.store is None:
        return None
    return ctx.store.content(refs) if refs else {}


def _part(ref: str, legacy: str, texts: dict[str, str] | None) -> str:
    """Un texte du profil : gardé à part (« (oublié) » s'il a été oublié), ou en clair (profil ancien)."""
    if not ref:
        return legacy or "—"
    if texts is None:
        return "(magasin indisponible)"
    return texts.get(ref) or FORGOTTEN


def _listed(ref: str, legacy: tuple[str, ...], texts: dict[str, str] | None) -> str:
    if not ref:
        return ", ".join(legacy) or "—"
    if texts is None:
        return "(magasin indisponible)"
    got = texts.get(ref)
    return ", ".join(lines_of(got)) if got is not None else FORGOTTEN


def _summary(s: SocialState, person: str, texts: dict[str, str] | None) -> str:
    profile = s.profiles.get(person)
    if profile is None:
        return "pas encore de profil"
    if texts is None:
        return "(magasin indisponible)"
    text = texts.get(profile.summary_ref) if profile.summary_ref else None
    return FORGOTTEN if text is None else text


def _when(at: int, never: str = "jamais") -> Cell:
    return When(at) if at else Text(never, "muted")


def settable(frame: Frame, person: str) -> bool:
    """Peut-on déclarer la proximité de cette clé ? Une personne durable, par sa
    clé canonique, qui a au moins une adresse."""
    if not is_identifiable(person) or person.startswith("name:"):
        return False
    return frame.get(identity_c.PERSON(person)) == person and bool(frame.get(identity_c.HANDLES(person)))


def _detail(s: SocialState, frame: Frame, ctx: InspectContext, person: str) -> list[Block]:
    p = params(frame.env.params_of("social", frame.root))
    reading, level = frame.get(c.CONTACT(person)), frame.get(c.CLOSENESS(person))
    profile = s.profiles.get(person)
    texts = _texts(s, [person], ctx)
    missed = dict(frame.get(c.MISSED))
    today = frame.local().date().toordinal()
    trace = closeness_trace(s, person, p, today, frame.get)
    # déclarée : ce que leur histoire en ferait, par le même calcul sans la déclaration
    lived = (closeness_trace(replace(s, declared=s.declared.delete(person)), person, p, today, frame.get)
             if trace.declared else trace)
    window = lived.window
    recent = f" sur les {p.closeness_window_days} derniers jours"
    blocks: list[Block] = [
        Stats((Stat("proximité", Badge(CLOSENESS_FR.get(level, level), CLOSENESS_TONE.get(level, "")),
                    _origin_said(s, frame, person)),
               Stat("rythme", _rhythm(reading)),
               Stat("silence ÷ rythme", _silence(reading, p, frame.get(c.WEIGHT(person))),
                    f"lui manque au-delà de ×{_ratio(p.recontact_factor / frame.get(c.WEIGHT(person)))}",
                    tone="warn" if person in missed else ""),
               Stat("dernier message reçu", _when(reading.last_in)),
               Stat("ses initiatives sans réponse", reading.unanswered))),
        Fields((
            ("jours de contact", f"{reading.days} en tout, {window.days}{recent}" if window else reading.days),
            ("messages adressés à elle", f"{reading.inbound} en tout, {window.messages}{recent}" if window
             else reading.inbound),
            ("qui ouvre leurs conversations",
             f"elle {reading.her_starts} fois, la personne {reading.their_starts} fois"
             + (" — c'est presque toujours elle" if reading.one_sided else "")),
            ("premier message reçu", _when(reading.first_in)),
            ("dernier message envoyé", _when(reading.last_out)),
            ("dernière salutation", _when(s.greeted.get(person, 0))),
            ("éléments de mémoire la concernant", s.mentions.get(person, 0)),
            ("dernier réconfort cherché (auprès de quiconque)", _when(s.comforted_at)),
        ), title="Le lien", columns=2),
        _why(trace, lived, p),
    ]
    if person in missed:
        blocks.append(Note(f"Elle lui manque : un silence de ×{_ratio(missed[person])} son rythme habituel.",
                           tone="warn"))
    if profile is None:
        blocks.append(Note("Pas encore de profil : elle n'en sait pas assez pour s'en faire une idée.", tone="muted"))
    else:
        blocks.append(Fields((
            ("relu le", _when(profile.revised_at)),
            ("comment lui parler", _part(profile.tone_ref, profile.tone, texts)),
            ("ce qui l'intéresse", _listed(profile.interests_ref, profile.interests, texts)),
            ("sujets délicats", _listed(profile.sensitive_ref, profile.sensitive, texts)),
            ("mémoire relue jusqu'à l'élément", profile.upto),
        ), title="Ce qu'elle en pense", columns=2))
        blocks.append(Prose(_summary(s, person, texts), title="Ce qu'elle en sait", clamp=1200))
    return blocks


@SOCIAL.inspect("lien", title="Lien", subject="person", order=30,
                description="Leur proximité et pourquoi ce niveau, son histoire cran par cran, le rythme de leurs "
                            "échanges, ce qu'elle en pense.")
def _link(s: SocialState, frame: Frame, ctx: InspectContext) -> list[Block]:
    person = ctx.subject
    if not person:
        return [Note("Ouvre la fiche d'une personne : Personnes, puis la personne.", tone="muted")]
    if not is_identifiable(person):
        return [Note("Une connexion de passage : aucun lien durable ne s'y attache.", tone="muted")]
    blocks: list[Block] = (_detail(s, frame, ctx, person) if person in _known(s) else
                           [Note("Aucun lien pour l'instant : cette personne ne lui a jamais écrit, et rien n'a été "
                                 "déclaré.", tone="muted")])
    if person in _known(s):
        blocks.append(_history(frame, ctx, person))
    return blocks


# Les liens se parcourent, sans filtre : on cherche quelqu'un et on filtre par proximité depuis la vue d'ensemble de
# Personnes, seule à le faire dans la destination ; le dessin de cet onglet range déjà les liens par proximité
# (ADR 0176 : pas d'onglet qui répète un filtre).
@SOCIAL.inspect("liens", title="Liens", section="personnes", order=20, params=[],
                description="Chaque lien : sa proximité, ce qu'elle ressent (l'attachement, l'amour, la chaleur), son "
                            "rythme, le silence ; une ligne mène à la fiche.")
def _links(s: SocialState, frame: Frame, ctx: InspectContext) -> list[Block]:
    p = params(frame.env.params_of("social", frame.root))
    people = sorted(_known(s), key=lambda k: (-(s.contacts[k].last_in if k in s.contacts else 0), k))
    page, pager = paginate(people, ctx.pager(size=PAGE))
    texts = _texts(s, list(page), ctx)
    rows: list[Row] = []
    for k in page:
        reading = frame.get(c.CONTACT(k))
        rows.append(Row((_ref(frame, k), _closeness(s, frame, k), _rhythm(reading),
                         _silence(reading, p, frame.get(c.WEIGHT(k))), _when(reading.last_in), reading.unanswered,
                         Text(_summary(s, k, texts), clamp=SUMMARY_CHARS)), href=_ref(frame, k, "lien")))
    missed = frame.get(c.MISSED)
    return [
        Stats((Stat("personnes", len(people)),
               Stat("qui lui manquent", len(missed),
                    (", ".join(f"{_name(frame, k)} (×{_ratio(r)})" for k, r in missed[:5])
                     + (f" et {plural(len(missed) - 5, 'autre', 'autres')}" if len(missed) > 5 else ""))
                    or "personne",
                    tone="warn" if missed else ""),
               Stat("dernier réconfort cherché", _when(s.comforted_at)))),
        Table(("personne", "proximité", Column("rythme", detail=True), Column("silence ÷ rythme", hint="la moitié de la jauge : elle "
                                                         "lui manque"), "dernier message reçu",
               Column("initiatives sans réponse", "num", detail=True), "ce qu'elle en sait"), tuple(rows), pager=pager,
              title="Liens", empty="aucun lien pour l'instant"),
    ]
