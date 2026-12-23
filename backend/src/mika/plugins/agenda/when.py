"""Le temps de l'agenda, en mots et en dates (ADR 0309) : pur — ni outil, ni base, ni horloge ; ses mots viennent de
sa voix (``agenda.words.*``, ``agenda.tools.bad_time``).

- **La borne d'un jour** (``midnight``) : minuit local d'une date dans un fuseau, en microsecondes — sa seule
  écriture. Une période de jours se lit de minuit à minuit : ses outils, la journée de son prompt (``prompt.py``),
  la console (``inspect/views.py::bounds``), l'API par personne (``app/domains/agenda/api.py``), « L'agenda de
  Mika » (``app/domains/agenda/her.py``) ; une journée entière commence à minuit (``watch.py::starts_at``).
- **Quand il occupe** (``local_span``) : une journée entière, de minuit à minuit dans ce fuseau.
- **La veille au soir** (``eve_at``) : la veille du jour local d'un rendez-vous (d'une journée entière : de son premier
  jour), à l'heure dite — sa seule écriture : le rappel (``watch.py::remind_at``) et celui que la console annonce
  (``inspect/views.py::planned_reminder``).
- **En mots** : une heure (``hm`` : « 9 h », « 14 h 30 »), un moment (``when_words``), une période
  (``period_words``).
- **Ce qu'un outil demande** : une période, en mots ou en dates (``period``, jamais plus de ``DAYS_MAX`` jours), ou
  le moment d'un rendez-vous (``span_of`` ; une heure par défaut). Une durée s'y compte en temps réel : la nuit d'un
  changement d'heure, trente minutes font trente minutes.
- **Ce que dure un rendez-vous au plus** (``TIMED_DAYS`` à l'heure, ``WHOLE_DAYS`` en journées entières) : la seule
  écriture de ces bornes, que ses outils (``span_of``) et les gestes de l'écran (``actions.py::span_of``) lisent —
  elle n'écrit pas moins que ce que la personne écrit elle-même.
- **Une répétition** : la règle qu'un agenda écrit (RFC 5545, ``checked_rule`` : la seule forme acceptée, que l'écran
  lit aussi, ``actions.py::rule_of``), ou une demande en mots (``repeat_rule`` : chaque jour, semaine, mois ou an ;
  tous les combien ; quels jours de la semaine ; jusqu'à quand, ou combien de fois) — sur la règle d'une série, ce
  qu'on ne redit pas reste.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from mika.kernel.clock import DAY, MINUTE, instant, local
from mika.ports.agenda import Span, day_of, local_days, rule_parts, rule_text, whole_days
from mika.vocab.circadian import day_fr
from mika.vocab.phrasebook import phrase

#: au plus tant de jours lus d'un coup (une période)
DAYS_MAX = 62
#: un rendez-vous à l'heure dure au plus tant de jours, une journée entière tant de jours (comptés tous deux, le
#: premier et le dernier compris pour des journées) ; une durée par défaut (min)
TIMED_DAYS, WHOLE_DAYS, DEFAULT_MINUTES = 31, 366, 60
#: une règle de répétition qu'un agenda écrit (RFC 5545) : ses parties et leur forme ; sa longueur au plus
RULE_PARTS = {"FREQ": re.compile(r"^(DAILY|WEEKLY|MONTHLY|YEARLY)$"), "INTERVAL": re.compile(r"^[1-9]\d{0,2}$"),
              "COUNT": re.compile(r"^[1-9]\d{0,3}$"), "UNTIL": re.compile(r"^\d{8}(T\d{6}Z?)?$"),
              "BYDAY": re.compile(r"^([+-]?\d{0,2}(MO|TU|WE|TH|FR|SA|SU))(,[+-]?\d{0,2}(MO|TU|WE|TH|FR|SA|SU))*$"),
              "BYMONTHDAY": re.compile(r"^-?\d{1,2}(,-?\d{1,2})*$"), "BYMONTH": re.compile(r"^\d{1,2}(,\d{1,2})*$"),
              "BYSETPOS": re.compile(r"^-?\d{1,3}(,-?\d{1,3})*$"), "WKST": re.compile(r"^(MO|TU|WE|TH|FR|SA|SU)$")}
RULE_MAX = 300
#: une répétition en mots → sa fréquence ; ``NEVER`` : il ne revient plus
FREQUENCIES = {"jour": "DAILY", "semaine": "WEEKLY", "mois": "MONTHLY", "an": "YEARLY"}
NEVER = "non"
#: un jour de la semaine en mots → son code (BYDAY)
WEEKDAYS = {"lundi": "MO", "mardi": "TU", "mercredi": "WE", "jeudi": "TH", "vendredi": "FR", "samedi": "SA",
            "dimanche": "SU"}


def hm(dt: datetime) -> str:
    """« 9 h », « 14 h 30 »."""
    return phrase("agenda.words.hour", h=dt.hour) if not dt.minute else \
        phrase("agenda.words.hour_minute", h=dt.hour, m=f"{dt.minute:02d}")


def bad_time() -> str:
    """Pourquoi un moment ne se lit pas, avec les bornes d'un rendez-vous."""
    return phrase("agenda.tools.bad_time", timed=TIMED_DAYS, whole=WHOLE_DAYS)


def midnight(d: date, tz: ZoneInfo) -> int:
    """La borne d'un jour : minuit de cette date dans ce fuseau, en microsecondes."""
    return instant(datetime.combine(d, time(), tzinfo=tz))


def eve_at(start: int, all_day: bool, tz: ZoneInfo, eve_hour: int) -> int:
    """La veille au soir d'un rendez-vous qui commence à ``start``, à ``eve_hour`` dans ce fuseau, en microsecondes :
    la veille de son jour local (une journée entière : la veille de son premier jour)."""
    first = date.fromisoformat(day_of(start)) if all_day else local(start, tz).date()
    return instant(datetime.combine(first - timedelta(days=1), time(eve_hour), tzinfo=tz))


def local_span(span: Span, tz: ZoneInfo) -> tuple[int, int]:
    """Quand il occupe, en instants : une journée entière, de minuit à minuit dans ce fuseau (ses instants sont à
    minuit UTC de ses dates)."""
    return local_days(span, tz)


def when_words(span: Span, tz: ZoneInfo) -> str:
    """Quand, en mots : « mardi 24 novembre, 9 h 30 – 10 h 30 », « samedi 28 novembre, toute la journée », « du
    samedi 28 au lundi 30 novembre »."""
    if span.all_day:
        first, last = date.fromisoformat(span.first_day), date.fromisoformat(span.last_day)
        if first == last:
            return phrase("agenda.words.all_day", day=day_fr(first))
        return phrase("agenda.words.days", first=day_fr(first), last=day_fr(last))
    start, end = local(span.start, tz), local(max(span.start, span.end), tz)
    if start.date() == end.date() or (end - start <= timedelta(hours=24) and end.time() == time()):
        return phrase("agenda.words.timed", day=day_fr(start.date()), start=hm(start), end=hm(end))
    return phrase("agenda.words.timed_days", first=day_fr(start.date()), start=hm(start), last=day_fr(end.date()),
                  end=hm(end))


def period(when: str, start: str, end: str, today: date) -> tuple[date, date] | None:
    """Une période, du premier jour au lendemain du dernier : en mots (``Period``) ou en dates (``AAAA-MM-JJ``, la
    dernière comprise ; une seule, ce jour-là) ; rien : les sept jours qui viennent. ``None`` : une date illisible, ou
    une fin avant le début. Jamais plus de ``DAYS_MAX`` jours."""
    if start.strip() or end.strip():
        try:
            first = date.fromisoformat((start or end).strip())
            last = date.fromisoformat((end or start).strip())
        except ValueError:
            return None
        if last < first:
            return None
        return first, min(last + timedelta(days=1), first + timedelta(days=DAYS_MAX))
    monday = today - timedelta(days=today.weekday())
    month = today.replace(day=1)
    following = (month + timedelta(days=32)).replace(day=1)
    spans = {
        "aujourdhui": (today, today + timedelta(days=1)),
        "demain": (today + timedelta(days=1), today + timedelta(days=2)),
        "apres_demain": (today + timedelta(days=2), today + timedelta(days=3)),
        "cette_semaine": (today, monday + timedelta(days=7)),
        "semaine_prochaine": (monday + timedelta(days=7), monday + timedelta(days=14)),
        "ce_weekend": (max(today, monday + timedelta(days=5)), monday + timedelta(days=7)),
        "ce_mois": (today, following),
        "mois_prochain": (following, (following + timedelta(days=32)).replace(day=1)),
    }
    return spans.get(when, (today, today + timedelta(days=7)))


def period_words(first: date, after: date) -> str:
    last = after - timedelta(days=1)
    return day_fr(first) if first == last else phrase("agenda.words.period", first=day_fr(first), last=day_fr(last))


def _moment(text: str, tz: ZoneInfo) -> datetime | date | None:
    """Une date (``AAAA-MM-JJ``) ou une heure (``AAAA-MM-JJTHH:MM``, dans ce fuseau) ; ``None`` : illisible."""
    text = text.strip().replace(" ", "T")
    if not text:
        return None
    try:
        if "T" not in text:
            return date.fromisoformat(text)
        got = datetime.fromisoformat(text)
    except ValueError:
        return None
    return got.replace(tzinfo=tz) if got.tzinfo is None else got.astimezone(tz)


def span_of(start: str, end: str, minutes: int | None, all_day: bool, tz: ZoneInfo, *,
            current: Span | None = None) -> Span | str | None:
    """La période qu'un outil demande : une journée entière (une date, ou ``all_day``), ou de telle heure à telle
    heure (la fin, sinon une durée, sinon celle de l'événement changé ``current``, sinon une heure). ``None`` : rien
    de demandé ; un texte : pourquoi c'est illisible."""
    if not start.strip() and not end.strip() and minutes is None and current is None:
        return None
    if not start.strip() and current is None:
        return bad_time()
    begin = _moment(start, tz) if start.strip() else None
    if begin is None and start.strip():
        return bad_time()
    if begin is None:  # on ne change que la fin, ou la durée : depuis le début d'aujourd'hui
        assert current is not None
        begin = date.fromisoformat(current.first_day) if current.all_day else local(current.start, tz)
    finish = _moment(end, tz) if end.strip() else None
    if end.strip() and finish is None:
        return bad_time()
    if all_day or (isinstance(begin, date) and not isinstance(begin, datetime)):
        first = begin.date() if isinstance(begin, datetime) else begin
        last = (finish.date() if isinstance(finish, datetime) else finish) if finish is not None else first
        if current is not None and current.all_day and finish is None:  # déplacé ou non, il garde ses jours
            last = first + (date.fromisoformat(current.last_day) - date.fromisoformat(current.first_day))
        if last < first or (last - first).days >= WHOLE_DAYS:
            return bad_time()
        return whole_days(first.isoformat(), last.isoformat())
    assert isinstance(begin, datetime)
    # en instants, pas à l'heure murale : une durée est du temps réel. À l'heure murale, la nuit d'un changement
    # d'heure, « 2 h 30 pendant 30 min » finissait avant de commencer (2 h 30 n'existe pas) et une heure d'automne
    # durait deux heures ; et deux moments dits avec leur décalage se comparaient sans lui
    opens = instant(begin)
    if isinstance(finish, datetime):
        closes = instant(finish)
    elif isinstance(finish, date):
        return bad_time()
    elif minutes is not None:
        closes = opens + minutes * MINUTE
    elif current is not None and not current.all_day:
        closes = opens + (current.end - current.start)
    else:
        closes = opens + DEFAULT_MINUTES * MINUTE
    # la borne, elle, se lit au plus court du calendrier et du temps réel : trente et un jours à l'heure murale
    # par-dessus le passage à l'heure d'hiver durent une heure réelle de plus, trente et un jours réels par-dessus celui
    # de l'heure d'été finissent une heure murale plus tard — ni l'un ni l'autre ne se refuse
    wall = (local(closes, tz).replace(tzinfo=None) - local(opens, tz).replace(tzinfo=None)) // timedelta(microseconds=1)
    if closes <= opens or min(closes - opens, wall) > TIMED_DAYS * DAY:
        return bad_time()
    return Span(opens, closes, getattr(tz, "key", ""), False)


def checked_rule(text: str) -> str | None:
    """Une règle de répétition (RFC 5545, sans « RRULE: ») telle qu'un agenda l'écrit — une fréquence quotidienne,
    hebdomadaire, mensuelle ou annuelle, et ses parties connues —, rangée ; vide : il ne se répète pas ; ``None`` :
    elle ne se lit pas."""
    text = text.strip().removeprefix("RRULE:").upper()
    if not text:
        return ""
    parts = rule_parts(text)
    names = [k for k, _ in parts]
    bad = len(text) > RULE_MAX or "FREQ" not in names or len(set(names)) != len(names) \
        or ("COUNT" in names and "UNTIL" in names) \
        or any(k not in RULE_PARTS or not RULE_PARTS[k].fullmatch(v) for k, v in parts)
    return None if bad else rule_text(parts)


def repeat_rule(repeat: str, *, every: int | None = None, days: Sequence[str] = (), until: str = "",
                count: int | None = None, rule: str = "", base: str = "") -> str | None:
    """La règle d'une répétition demandée : une règle RFC 5545 telle quelle (``rule``, seule), ou en mots — chaque
    ``repeat`` (``FREQUENCIES`` ; ``NEVER`` : il ne revient plus), tous les ``every``, ces jours de la semaine
    (``WEEKDAYS`` ; sans fréquence : chaque semaine), jusqu'à ``until`` (AAAA-MM-JJ) ou ``count`` fois. Sur la règle
    d'une série (``base``), ce qu'on ne redit pas reste ; une fréquence redite repart d'une règle neuve. Vide : il ne
    se répète pas ; ``None`` : illisible, ou contradictoire (une règle et des mots, une fin sans répétition)."""
    parts_asked = every is not None or bool(days) or bool(until.strip()) or count is not None
    if rule.strip():
        return None if repeat or parts_asked else checked_rule(rule)
    if repeat == NEVER:
        return None if parts_asked else ""
    if repeat:
        parts = {"FREQ": FREQUENCIES[repeat]}
    elif base and parts_asked:
        parts = dict(rule_parts(base))
    elif days:
        parts = {"FREQ": "WEEKLY"}
    else:
        return None if parts_asked else ""
    if every is not None:
        parts.pop("INTERVAL", None)
        if every > 1:
            parts["INTERVAL"] = str(every)
    if days:
        parts["BYDAY"] = ",".join(WEEKDAYS[d] for d in dict.fromkeys(days))
    if until.strip():
        try:
            last = date.fromisoformat(until.strip())
        except ValueError:
            return None
        parts.pop("COUNT", None)
        parts["UNTIL"] = last.strftime("%Y%m%d")
    elif count is not None:
        parts.pop("UNTIL", None)
        parts["COUNT"] = str(count)
    return checked_rule(rule_text(list(parts.items())))


__all__ = ["NEVER", "TIMED_DAYS", "WEEKDAYS", "WHOLE_DAYS", "bad_time", "checked_rule", "local_span", "period",
           "repeat_rule", "span_of", "when_words"]
