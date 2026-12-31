"""Aller vers les autres : saluer qui arrive, reprendre des nouvelles de
quelqu'un qui manque, chercher du réconfort — et la retenue.

- **Saluer** : à l'arrivée (dans les dix minutes), une fois par heure et par
  personne, jamais quelqu'un qui a déjà écrit depuis son arrivée, ni quelqu'un
  avec qui on parlait il y a moins d'une demi-heure. Une reconnexion n'est
  pas une arrivée : il faut une absence d'au moins une heure (``away_us``) —
  un onglet rechargé, une coupure, un redémarrage d'elle ne font pas revenir
  quelqu'un qui n'était pas parti.
- **Le manque** se mesure au rythme de *cette* relation : un ami qui écrit
  tous les deux jours manque après trois jours de silence, un ami mensuel pas
  avant six semaines. Seulement une amie ou un proche, joignable, en journée.
- **Longtemps après** : une amie partie sans plus répondre, des mois plus
  tard (ou passé un moment qu'elle lui avait annoncé), elle prend de ses
  nouvelles une fois, doucement — puis plus rien tant qu'elle n'a pas écrit
  (ADR 0058).
- **Le réconfort** : quand elle va nettement mal, vers la personne auprès de
  qui elle se sent bien.
- **La retenue** : rien d'ordinaire vers quelqu'un qui a installé une
  rancune, pas même une salutation. Mais tenir parole (un rappel promis,
  ``agency.OWED``) ne dépend pas de ce qu'elle ressent, et prévenir (un mail
  important, un projet confié qui bloque, ``agency.INFORMS``) n'est que
  décalé. Ne pas harceler quelqu'un qui ne répond pas (plus d'initiative
  ordinaire tant qu'il n'a pas écrit, une seule relance douce après un long
  délai) est la règle du budget d'initiatives (``agency``, ADR 0033), qui vaut
  pour toutes les raisons à la fois.
"""

from __future__ import annotations

from math import expm1

from mika.contracts import affect as affect_c
from mika.contracts import agency as agency_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import presence as presence_c
from mika.contracts import social as c
from mika.contracts import transcript as transcript_c
from mika.faculties.social.faculty import (
    SOCIAL,
    SocialParams,
    SocialState,
    been_friends,
    contact_of,
    gathered,
    grudging,
    params,
)
from mika.kernel.arbitration import Candidate, Modulation, RowView
from mika.kernel.clock import DAY, HOUR, MINUTE, within_daily_window
from mika.kernel.codec import h64
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard, floor
from mika.kernel.language import quoted
from mika.kernel.state import FrozenDict
from mika.vocab import affect as A
from mika.vocab.episodes import Kind
from mika.vocab.people import is_identifiable, is_internal
from mika.vocab.phrasebook import phrase

GREETING_WINDOW = 10 * MINUTE
GREETING_SPACING = HOUR
GREETING_EVIDENCE = 11.0
#: une inconnue ou une connaissance qui arrive : saluée selon sa timidité (``SocialParams.stranger_greeting``)
GREETING_MAX = 15.0
_LITTLE_KNOWN = frozenset({c.STRANGER, c.ACQUAINTANCE})
RECENT_CONVERSATION = 30 * MINUTE
#: Après un échange, parler de soi-même à la même personne attend un peu.
CONVERSATION_COOLDOWN = 5 * MINUTE
CONVERSATION_SHIFT = -4.0
_RANK = {level: i for i, level in enumerate(c.CLOSENESS_LEVELS)}


def _daytime(frame: Frame, start: int, end: int) -> bool:
    local = frame.local()
    return within_daily_window(local.hour * 60 + local.minute, start, end)


def _silence_words(days: float) -> str:
    n = round(days)
    return phrase("social.initiative.silence_one_day") if n <= 1 else phrase("social.initiative.silence_days", days=n)


def _habit_words(days: float) -> str:
    n = round(days)
    return phrase("social.initiative.habit_daily") if n <= 1 else phrase("social.initiative.habit_days", days=n)


# Aller vers quelqu'un : où lui écrire, ``identity.reach_now`` (une adresse présente d'abord, sinon une conversation
# privée où l'on peut lui écrire d'elle-même) ; si elle écrit entre-temps, sur n'importe laquelle de ses adresses,
# l'initiative est devancée — on lui répond, on ne la relance pas : ``identity.heard_since_guard``.


def greeting_chance(contact: c.ContactReading, greeted: int, since: int) -> float:
    """Le temps passé ensemble compte même sans question posée. Une connexion ne vaut pas une réponse."""
    if not contact.last_in:
        return 1.0
    elapsed = max(0, since - max(contact.last_in, contact.last_out, greeted))
    interval = max(1, contact.rhythm_days * DAY)
    openness = -expm1(-elapsed / interval)
    if greeted > contact.last_in:
        # Un salut récent sans retour invite à laisser davantage l'initiative à l'autre.
        openness *= (1 + contact.their_starts) / (2 + contact.their_starts + contact.her_starts)
    return openness / (1 + contact.unanswered)


@SOCIAL.propose(kinds=[Kind.INITIATIVE], reasons={c.GREETING: (0.0, GREETING_MAX), c.PRESENT_PERSON: (0.0, 0.0)},
                reads=[presence_c.PRESENT, presence_c.SINCE, identity_c.PERSON, identity_c.IDENTITY,
                       identity_c.HANDLES, transcript_c.LAST_FROM, transcript_c.LAST_TO, affect_c.HOSTILITY,
                       c.CLOSENESS, c.CONTACT])
def _arrivals(s: SocialState, frame: Frame) -> list[Candidate]:
    out: list[Candidate] = []
    now = frame.now
    p = params(frame.env.params_of("social", frame.root))
    for handle in frame.get(presence_c.PRESENT):
        if is_internal(handle):
            continue
        resources = frozenset({floor(handle)})
        guard = Guard("personne-présente", reads=(transcript_c.LAST_FROM(handle),),
                      predicate=lambda view, h=handle: h in view.get(presence_c.PRESENT))
        out.append(Candidate(Kind.INITIATIVE, handle, c.PRESENT_PERSON, 0.0, resources=resources, guards=(guard,)))
        since = frame.get(presence_c.SINCE(handle))
        if since is None or now - since > GREETING_WINDOW:
            continue
        last = max(frame.get(transcript_c.LAST_FROM(handle)), frame.get(transcript_c.LAST_TO(handle)))
        if last >= since - RECENT_CONVERSATION:
            continue
        left = s.left.get(handle)
        if left and since - left < p.away_us:
            continue  # elle n'était pas partie : un onglet rechargé, une coupure, un redémarrage d'elle
        person = frame.get(identity_c.PERSON(handle))
        greeted = gathered(s, person, frame.get(identity_c.HANDLES(person))).greeted.get(person, -GREETING_SPACING)
        if now - greeted < GREETING_SPACING:
            continue
        # Un seul tirage par présence. Les autres motifs restent libres de proposer leur propre moment.
        contact = frame.get(c.CONTACT(person))
        chance = greeting_chance(contact, greeted, since)
        # Avec une histoire commune, l'occasion se répartit sur la fenêtre d'arrivée.
        # La même valeur sert à décider si et quand, sans multiplier les chances à chaque réveil.
        elapsed = (now - since) / GREETING_WINDOW if contact.last_in else 1.0
        if h64("salutation", person, since) / 2**64 >= chance * elapsed:
            continue
        if grudging(frame.get(affect_c.HOSTILITY(person)), p):
            continue  # pas même une salutation (la retenue le dit aussi : son veto reste sur la ligne)
        name = frame.get(identity_c.IDENTITY(handle)).name
        # « vient d'arriver » se lisait comme un voyage (sonde réelle du 2026-10-03 : « t'es bien arrivé, j'espère que
        # t'as pas galéré pour venir jusqu'ici ») : on se connecte, on n'arrive de nulle part
        who = quoted(name) if name else phrase("social.initiative.greet.someone")
        brief = phrase("social.initiative.greet.brief", who=who)  # un fait : saluer ou non, c'est à elle (ADR 0154)
        # La timidité pèse encore quand elle connaît peu la personne (ADR 0100).
        evidence = p.stranger_greeting if frame.get(c.CLOSENESS(person)) in _LITTLE_KNOWN else GREETING_EVIDENCE
        out.append(Candidate(Kind.INITIATIVE, handle, c.GREETING, evidence, resources=resources,
                             guards=(guard,), args=FrozenDict({"brief:social": brief})))
    return out


@SOCIAL.propose(kinds=[Kind.INITIATIVE], reasons={c.RECONTACT: (0.0, 12.0), c.COMFORT: (0.0, 12.0),
                                                  c.CHAT: (0.0, 3.5)},
                reads=[c.CIRCLE, c.KNOWN, c.CONTACT, c.CLOSENESS, c.WEIGHT, identity_c.HANDLES, identity_c.REACHABLE,
                       identity_c.IDENTITY, presence_c.PRESENT, affect_c.MOOD, affect_c.WARMTH, transcript_c.LAST_FROM])
def _reach_out(s: SocialState, frame: Frame) -> list[Candidate]:
    """Aller vers quelqu'un qu'elle connaît : reprendre contact après un silence, chercher du réconfort quand elle
    va mal, juste discuter — au cran de leur lien (``reach_out_by_closeness``, ADR 0150 : une amie entière, une
    connaissance rarement)."""
    p = params(frame.env.params_of("social", frame.root))
    reach = p.reach_out_by_closeness
    if not _daytime(frame, p.day_start_min, p.day_end_min):
        return []
    out: list[Candidate] = []
    comfort: list[tuple[float, str, str]] = []
    mood = frame.get(affect_c.MOOD)
    distressed = (A.valence(mood.felt) <= p.distress_valence and mood.felt_intensity >= p.distress_intensity
                  and frame.now - s.comforted_at >= p.comfort_spacing_us)
    # celles qu'elle connaît (ses connaissances seulement si la table leur laisse quelque chose) : les inconnues ne
    # coûtent rien ici
    for person in frame.get(c.KNOWN if reach.get(c.ACQUAINTANCE, 0.0) > 0 else c.CIRCLE):
        if not is_identifiable(person) or person.startswith("name:") \
                or contact_of(s, person, frame.get(identity_c.HANDLES(person))) is None:
            continue
        level = frame.get(c.CLOSENESS(person))
        share = reach.get(level, 0.0)
        if share <= 0:
            continue
        reading = frame.get(c.CONTACT(person))
        if not reading.last_in:
            continue  # sans réponse, une relance douce au plus, après un long délai : c'est la retenue d'``agency``
        address = identity_c.reach_now(frame, person)
        if address is None:
            continue
        name = frame.get(identity_c.IDENTITY(person)).name or frame.get(identity_c.IDENTITY(address)).name
        who = quoted(name) if name else phrase("social.initiative.this_person")
        if reading.silence_ratio >= p.recontact_factor / frame.get(c.WEIGHT(person)):  # sa propriétaire, plus tôt
            silent = reading.silence_ratio * reading.rhythm_days
            habit = (phrase("social.initiative.recontact.habit", habit=_habit_words(reading.rhythm_days))
                     if reading.measured else "")
            brief = phrase("social.initiative.recontact.brief", silence=_silence_words(silent), habit=habit, who=who)
            out.append(Candidate(Kind.INITIATIVE, address, c.RECONTACT, round(p.recontact_evidence * share, 3),
                                 resources=frozenset({floor(address)}),
                                 guards=(identity_c.heard_since_guard(frame, person),),
                                 args=FrozenDict({"brief:social": brief})))
        elif distressed and frame.now - reading.last_out >= p.comfort_spacing_us:
            warmth = frame.get(affect_c.WARMTH(person))
            comfort.append((_RANK[level] + warmth, person, address, share))
        elif reading.silence_ratio >= p.chat_ratio and \
                frame.now - max(reading.last_in, reading.last_out) >= p.chat_after_us:
            # juste l'envie de discuter : peu de chose seule, assez quand le besoin de compagnie s'y ajoute
            warmth = frame.get(affect_c.WARMTH(person))
            evidence = ((p.chat_close if level == c.CLOSE else p.chat_friend) + p.chat_warmth * warmth) * share
            brief = phrase("social.initiative.chat.brief", who=who)
            out.append(Candidate(Kind.INITIATIVE, address, c.CHAT, evidence, resources=frozenset({floor(address)}),
                                 guards=(identity_c.heard_since_guard(frame, person),),
                                 args=FrozenDict({"brief:social": brief})))
    if comfort:
        _score, person, address, share = max(comfort)
        name = frame.get(identity_c.IDENTITY(person)).name or frame.get(identity_c.IDENTITY(address)).name
        who = quoted(name) if name else phrase("social.initiative.comfort.someone")
        brief = phrase("social.initiative.comfort.brief", mood=A.FR[mood.felt], who=who)
        out.append(Candidate(Kind.INITIATIVE, address, c.COMFORT, round(p.comfort_evidence * share, 3),
                             resources=frozenset({floor(address)}),
                             guards=(identity_c.heard_since_guard(frame, person),),
                             args=FrozenDict({"brief:social": brief})))
    return out


def announced(frame: Frame, person: str, after: int) -> int | None:
    """Le premier moment qu'elle lui avait annoncé elle-même (« je pars six mois », « mon concours, c'est en
    mars ») et qui est passé depuis ``after`` : l'occasion de reprendre de ses nouvelles. Jamais ce qu'un tiers en a
    dit, ni ce qu'on lui a demandé de taire."""
    for ev in frame.get(memory_c.LIFE_EVENTS(person)):
        if ev.ongoing or ev.secret or not set(ev.told_by) <= {person}:
            continue
        if after < ev.ends <= frame.now:  # une période (« en mars ») : une fois finie (ADR 0084)
            return ev.ends
    return None


def rekindle_due(s: SocialState, frame: Frame, person: str, p: SocialParams) -> int | None:
    """Quand elle reprendra des nouvelles d'une amie partie sans plus répondre : longtemps après le dernier échange
    (des mois, et plusieurs fois leur rythme), ou le lendemain d'un moment que la personne lui avait annoncé — jamais
    moins de ``rekindle_min_us`` après. Une fois par silence : ``None`` si c'est déjà fait depuis son dernier
    message (ou si elle n'a jamais écrit)."""
    reading = frame.get(c.CONTACT(person))
    if not reading.last_in or s.rekindled.get(person, 0) >= reading.last_in:
        return None
    quiet = max(reading.last_in, reading.last_out)
    usual = reading.usual_days or reading.rhythm_days
    due = quiet + max(p.rekindle_after_us, round(p.rekindle_rhythms * usual * DAY))
    moment = announced(frame, person, reading.last_in)
    if moment is not None:
        due = min(due, max(moment + p.rekindle_announced_us, quiet + p.rekindle_min_us))
    return due


@SOCIAL.propose(kinds=[Kind.INITIATIVE], reasons={c.REKINDLE: (0.0, 12.0)},
                reads=[c.CIRCLE, c.CONTACT, affect_c.HOSTILITY, identity_c.IS_OWNER, identity_c.HANDLES,
                       identity_c.REACHABLE, identity_c.IDENTITY, presence_c.PRESENT, transcript_c.LAST_FROM,
                       memory_c.LIFE_EVENTS])
def _rekindle(s: SocialState, frame: Frame) -> list[Candidate]:
    """Une amie — d'aujourd'hui ou d'avant — partie sans plus donner de nouvelles : elle ne la harcèle pas (après
    ses relances restées sans réponse, plus rien, ``agency``), mais des mois plus tard, ou après le moment que la personne
    lui avait annoncé, elle prend de ses nouvelles **une fois**, doucement (ADR 0058). Pas la nuit."""
    p = params(frame.env.params_of("social", frame.root))
    if not _daytime(frame, p.day_start_min, p.day_end_min):
        return []
    out: list[Candidate] = []
    for person in frame.get(c.CIRCLE):
        if not is_identifiable(person) or person.startswith("name:"):
            continue
        view = gathered(s, person, frame.get(identity_c.HANDLES(person)))  # ses adresses reliées depuis comprises
        if person not in view.contacts:
            continue
        due = rekindle_due(view, frame, person, p)
        if due is None or frame.now < due:
            continue
        if not been_friends(view, person, p, frame.get(affect_c.HOSTILITY(person)),
                            bool(frame.get(identity_c.IS_OWNER(person)))):
            continue
        address = identity_c.reach_now(frame, person)
        if address is None:
            continue
        name = frame.get(identity_c.IDENTITY(person)).name or frame.get(identity_c.IDENTITY(address)).name
        who = quoted(name) if name else phrase("social.initiative.this_person")
        reading = frame.get(c.CONTACT(person))
        moment = announced(frame, person, reading.last_in)
        why = (phrase("social.initiative.rekindle.announced", who=who) if moment is not None else
               phrase("social.initiative.rekindle.months", who=who))
        brief = phrase("social.initiative.rekindle.brief", who=who, why=why)
        out.append(Candidate(Kind.INITIATIVE, address, c.REKINDLE, p.rekindle_evidence,
                             resources=frozenset({floor(address)}),
                             guards=(identity_c.heard_since_guard(frame, person),),
                             args=FrozenDict({"brief:social": brief})))
    return out


@SOCIAL.modulate(kinds=[Kind.INITIATIVE], reads=[transcript_c.LAST_FROM, transcript_c.LAST_TO])
def _in_conversation(s: SocialState, frame: Frame, row: RowView) -> Modulation:
    """Pendant un échange, c'est la réponse qui parle, pas l'initiative."""
    if row.target in ("any", "none") or c.GREETING in row.reasons:
        return Modulation()
    last = max(frame.get(transcript_c.LAST_FROM(row.target)), frame.get(transcript_c.LAST_TO(row.target)))
    if last and frame.now - last < CONVERSATION_COOLDOWN:
        return Modulation(shift=CONVERSATION_SHIFT)
    return Modulation()


@SOCIAL.modulate(kinds=[Kind.INITIATIVE], reads=[identity_c.PERSON, affect_c.HOSTILITY])
def _restraint(s: SocialState, frame: Frame, row: RowView) -> Modulation:
    """Vers quelqu'un qui a installé une rancune, l'ordinaire recule fortement
    (``grudge_shift``) — même une salutation devient rare, sans être interdite
    (ADR 0150 : un recul, plus un veto) ; si elle lui écrit, la conversation
    lui dit ce qu'elle lui garde. Tenir parole (``agency.OWED`` : le rappel
    qu'il lui a demandé) n'en dépend pas ; prévenir (``agency.INFORMS``) n'est
    que décalé : on prévient quelqu'un même fâchée contre lui, sans se presser.
    (Ne pas harceler quelqu'un qui ne répond pas, quelle que soit la raison, est
    la retenue du budget d'initiatives : ``agency``.)"""
    if row.target in ("any", "none") or not is_identifiable(row.target):
        return Modulation()
    p = params(frame.env.params_of("social", frame.root))
    person = frame.get(identity_c.PERSON(row.target))
    if not grudging(frame.get(affect_c.HOSTILITY(person)), p):
        return Modulation()
    reasons = set(row.reasons)
    if agency_c.OWED & reasons:
        return Modulation()
    if agency_c.INFORMS & reasons:
        return Modulation(shift=p.grudge_inform_shift) if p.grudge_inform_shift else Modulation()
    return Modulation(shift=p.grudge_shift) if p.grudge_shift else Modulation()
