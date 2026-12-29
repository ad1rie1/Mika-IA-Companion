"""Dire quand, comme on le dit : en jours du calendrier, pas en durées.

« Hier soir » pour la veille à 21 h, même si ça ne fait que douze heures ;
« avant-hier », « il y a quatre jours ». Une durée de moins d'un jour n'est
pas « aujourd'hui » quand elle a franchi minuit.
"""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Any

from mika.kernel.clock import HOUR, MINUTE, instant, local
from mika.kernel.text import fold
from mika.vocab.phrasebook import phrase

#: ce qu'un moment se dit en anglais, ramené aux mots que ``window_of`` lit (replié) : « last week » → « semaine
#: derniere », « two months ago » → « il y a two mois ». Lu quelle que soit la langue de l'installation (ADR 0381) : un
#: texte français ne porte pas ces tournures
_EN_DAYS = dict(zip("monday tuesday wednesday thursday friday saturday sunday".split(),
                    "lundi mardi mercredi jeudi vendredi samedi dimanche".split(), strict=True))
_EN_MONTHS = dict(zip("january february march april may june july august september october november december".split(),
                      "janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre".split(),
                      strict=True))
_EN_SPANS = {"day": "jour", "week": "semaine", "weekend": "week-end", "month": "mois", "year": "an"}
_EN_PARTS = {"morning": "matin", "lunchtime": "midi", "noon": "midi", "afternoon": "apres-midi", "evening": "soir",
             "night": "nuit"}
_EN_PART, _EN_DAY, _EN_MONTH = "|".join(_EN_PARTS), "|".join(_EN_DAYS), "|".join(_EN_MONTHS)
_ENGLISH = tuple((re.compile(pattern), said) for pattern, said in (
    (r"\b(?:the )?day before yesterday\b", lambda m: "avant-hier"),
    (r"\blast night\b", lambda m: "hier soir"),
    (r"\byesterday\b", lambda m: "hier"),
    (rf"\bthis ({_EN_PART})\b", lambda m: f"ce {_EN_PARTS[m[1]]}"),
    (rf"\b(?:(?:last|on|past) )?({_EN_DAY})\b", lambda m: _EN_DAYS[m[1]]),
    (rf"\b({'|'.join(_EN_DAYS.values())}|hier|avant-hier) ({_EN_PART})\b", lambda m: f"{m[1]} {_EN_PARTS[m[2]]}"),
    (r"\b(?:last|past) (week|weekend|month|year)\b", lambda m: f"{_EN_SPANS[m[1]]} dernier"),
    (rf"\blast ({_EN_MONTH})\b", lambda m: f"{_EN_MONTHS[m[1]]} dernier"),
    (rf"\b({_EN_MONTH}) (\d{{4}})\b", lambda m: f"{_EN_MONTHS[m[1]]} {m[2]}"),
    (rf"(?:\b(?:in|of) |^)({_EN_MONTH})\b", lambda m: _EN_MONTHS[m[1]]),
    (r"\b(\w+) (day|week|month|year)s? ago\b", lambda m: f"il y a {m[1]} {_EN_SPANS[m[2]]}"),
))


def part_of_day(hour: int) -> str:
    """La clé de voix du moment de la journée (heure locale) : ``morning``, ``noon``, ``afternoon``, ``evening`` ou
    ``night``, celle des familles ``expression.when.today`` / ``yesterday`` et ``identity.calendar.today`` /
    ``yesterday``. Midi n'est pas l'après-midi (« ce midi », pas « cet après-midi (vers 12 h) »)."""
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 14:
        return "noon"
    if 14 <= hour < 18:
        return "afternoon"
    if 18 <= hour < 24:
        return "evening"
    return "night"


def _calendar(then: int, now: int, tz: Any) -> tuple[str, int, str]:
    """Le cas d'un instant passé, en jours du calendrier, que ``when_fr`` et ``since_fr`` disent chacune à sa façon :
    ``long_ago`` (instant inconnu), ``just_now`` (moins d'une heure), ``today``, ``yesterday``, ``day_before`` ou
    ``days_ago`` (trois jours ou plus) ; avec le nombre de jours et le moment de la journée (``part_of_day``)."""
    if then <= 0:
        return "long_ago", 0, ""
    if now - then < HOUR and now >= then:
        return "just_now", 0, ""
    a, b = local(then, tz), local(now, tz)
    days, part = (b.date() - a.date()).days, part_of_day(a.hour)
    if days <= 0:
        return "today", days, part
    if days == 1:
        return "yesterday", days, part
    if days == 2:
        return "day_before", days, part
    return "days_ago", days, part


def _when(case: str, days: int, part: str) -> str:
    if case == "long_ago":
        return phrase("expression.when.long_ago")
    if case == "just_now":
        return phrase("expression.when.just_now")
    if case == "today":
        return phrase(f"expression.when.today.{part}")
    if case == "yesterday":
        return phrase(f"expression.when.yesterday.{part}")
    if case == "day_before":
        return phrase("expression.when.day_before")
    return phrase("expression.when.days_ago", days=days)


def when_fr(then: int, now: int, tz: Any) -> str:
    """« tout à l'heure », « ce matin », « hier soir », « avant-hier », « il y a 4 jours » — ``expression.when``
    dans sa voix. Après « depuis », ``since_fr``."""
    return _when(*_calendar(then, now, tz))


def since_fr(then: int, now: int, tz: Any) -> str:
    """Depuis quand, à placer après « depuis » : « 4 jours », « hier soir », « la nuit d'hier », « longtemps ». Les
    mêmes cas que ``when_fr``, dans le même ordre ; trois se disent autrement après « depuis »
    (``expression.when.since`` dans sa voix) : l'instant inconnu, trois jours ou plus, et la veille entre 0 et 5 h.
    Les autres sont ceux de ``when_fr`` (« tout à l'heure », « ce matin », « avant-hier »). Le texte d'une phrase ne
    se découpe jamais : le cas se lit sur l'instant."""
    case, days, part = _calendar(then, now, tz)
    if case == "long_ago":
        return phrase("expression.when.since.long_ago")
    if case == "days_ago":
        return phrase("expression.when.since.days_ago", days=days)
    if case == "yesterday" and part == "night":
        return phrase("expression.when.since.yesterday_night")
    return _when(case, days, part)


def ago_words(us: int) -> str:
    """Depuis combien de temps, en peu de mots, à mettre après « il y a » ou « depuis » : en minutes jusqu'à deux
    heures, en heures jusqu'à deux jours, en jours au-delà — ``timespan.ago`` dans sa voix. Une durée, pas un moment :
    pour le jour du calendrier, ``when_fr`` (``since_fr`` après « depuis »)."""
    minutes = max(1, us // MINUTE)
    if minutes < 120:
        return phrase("timespan.ago.minutes", n=minutes)
    hours = minutes // 60
    return phrase("timespan.ago.hours", n=hours) if hours < 48 else phrase("timespan.ago.days", n=hours // 24)


_WEEKDAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
#: les moments d'une journée, en heures locales [début, fin)
_PARTS = {"matin": (5, 12), "midi": (11, 14), "apres-midi": (12, 18), "aprem": (12, 18), "soir": (17, 24),
          "nuit": (21, 29)}
_THIS = ("ce", "cet", "cette")
_WHEN = re.compile(r"\b(avant-hier|hier|ce|cet|cette|" + "|".join(_WEEKDAYS) + r")\b"
                   r"(?:\s+(?:dernier|derniere))?(?:\s+(matin|midi|apres-midi|aprem|soir|nuit))?")


_MONTHS = ("janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout", "septembre", "octobre",
           "novembre", "decembre")
_NUMBERS = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8,
            "neuf": 9, "dix": 10, "quinze": 15,
            "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "seven": 7, "eight": 8, "nine": 9,
            "ten": 10, "fifteen": 15}
_LAST = r"\s+(?:dernier|derniere|passe|passee)\b"
_SPAN = r"(semaine|week-end|week end|weekend|mois|an|annee)"
_MONTH = "(" + "|".join(_MONTHS) + ")"
#: une période passée, dite sans ambiguïté (ADR 0371) : « la semaine dernière », « octobre dernier », « il y a deux
#: mois ». Un mois nommé seul (« en mai ») ne dit pas s'il est passé : ``_NAMED``, pour qui sait qu'il cherche
_PERIOD = re.compile(rf"\b(?:{_SPAN}{_LAST}|{_MONTH}{_LAST}"
                     rf"|(?:il\s+)?y a\s+(\d{{1,3}}|{'|'.join(_NUMBERS)})\s+(jours?|semaines?|mois|ans?|annees?)\b)")
#: un mois ou une année nommés (« octobre », « octobre 2025 », « 2025 ») : seulement quand on demande une période
_NAMED = re.compile(rf"\b(?:{_MONTH}(?:\s+((?:19|20)\d\d))?|((?:19|20)\d\d))\b")
#: ce qu'une durée « il y a N … » vaut en jours, et sa marge de part et d'autre : on ne compte pas au jour près
_AGO = {"jour": (1, 0), "semaine": (7, 3), "mois": (30.4, 15), "an": (365.25, 61), "annee": (365.25, 61)}


def _days(start: date, end: date, now: int, tz: Any) -> tuple[int, int] | None:
    """Les jours [``start``, ``end``) en instants, sans dépasser maintenant ; ``None`` si rien n'en est passé."""
    lo, hi = instant(datetime.combine(start, time(0), tzinfo=tz)), instant(datetime.combine(end, time(0), tzinfo=tz))
    return (lo, min(hi, now)) if lo < now else None


def _month(year: int, month: int, now: int, tz: Any) -> tuple[int, int] | None:
    return _days(date(year, month, 1), date(year + month // 12, month % 12 + 1, 1), now, tz)


def _period(text: str, now: int, tz: Any, *, named: bool) -> tuple[int, int] | None:
    """La période passée qu'une phrase désigne (ADR 0371) : la semaine, le week-end, le mois ou l'année d'avant ;
    le dernier « octobre » passé ; « il y a deux mois », à peu près. ``named`` : aussi un mois ou une année nommés
    seuls — le dernier mois de ce nom qui a commencé."""
    today = local(now, tz).date()
    m = _PERIOD.search(text)
    if m is not None and m.group(1):
        span = m.group(1)
        if span == "semaine":
            monday = today - timedelta(days=today.weekday())
            return _days(monday - timedelta(days=7), monday, now, tz)
        if span in ("week-end", "week end", "weekend"):
            saturday = today - timedelta(days=(today.weekday() - 5) % 7 or 7)  # le dernier fini, jamais celui en cours
            saturday -= timedelta(days=7) if today.weekday() == 6 else timedelta(0)
            return _days(saturday, saturday + timedelta(days=2), now, tz)
        if span == "mois":
            last = today.replace(day=1) - timedelta(days=1)
            return _month(last.year, last.month, now, tz)
        return _days(date(today.year - 1, 1, 1), date(today.year, 1, 1), now, tz)
    if m is not None and m.group(2):
        month = _MONTHS.index(m.group(2)) + 1
        return _month(today.year - (month >= today.month), month, now, tz)  # le dernier fini, jamais celui en cours
    if m is not None:
        count = int(m.group(3)) if m.group(3).isdigit() else _NUMBERS[m.group(3)]
        unit = m.group(4) if m.group(4) == "mois" else m.group(4).rstrip("s")
        days, margin = _AGO[unit]
        centre = today - timedelta(days=round(count * days))
        return _days(centre - timedelta(days=margin), centre + timedelta(days=margin + 1), now, tz)
    m = _NAMED.search(text) if named else None
    if m is None:
        return None
    if m.group(3):
        year = int(m.group(3))
        return _days(date(year, 1, 1), date(year + 1, 1, 1), now, tz)
    month = _MONTHS.index(m.group(1)) + 1
    return _month(int(m.group(2)) if m.group(2) else today.year - (month > today.month), month, now, tz)


def _previous_evening(hour: int, part: str | None) -> bool:
    return hour < _PARTS["matin"][0] or (part == "nuit" and hour < _PARTS["nuit"][0])


def _moment(word: str, part: str | None, now: int, tz: Any) -> tuple[int, int] | None:
    """Ce jour-là (``hier``, ``lundi``, ``ce``…), à ce moment de la journée, sans dépasser maintenant. ``None`` : il
    n'a pas commencé (« on se voit ce soir ? », dit le matin). Avant cinq heures, la journée d'hier dure encore :
    « ce soir », dit à une heure, est celui qu'on vient de passer ; « cette nuit » est la dernière commencée."""
    here = local(now, tz)
    today = here.date()
    if word in _THIS:
        day = today - timedelta(days=_previous_evening(here.hour, part))
    elif word == "hier":
        day = today - timedelta(days=1)
    elif word == "avant-hier":
        day = today - timedelta(days=2)
    else:
        back = (today.weekday() - _WEEKDAYS.index(word)) % 7 or 7  # le dernier passé, jamais aujourd'hui
        day = today - timedelta(days=back)
    lo, hi = _PARTS.get(part, (0, 24)) if part else (0, 24)
    start = instant(datetime.combine(day, time(0), tzinfo=tz) + timedelta(hours=lo))
    end = instant(datetime.combine(day, time(0), tzinfo=tz) + timedelta(hours=hi))
    return (start, min(end, now)) if start < now else None


_DAY_OFFSETS = {"avant-hier": -2, "hier": -1, "aujourd'hui": 0, "today": 0, "tonight": 0,
                "demain": 1, "tomorrow": 1, "apres-demain": 2, "the day after tomorrow": 2}
_RELATIVE_DAY = re.compile(r"\b(?:" + "|".join(sorted(_DAY_OFFSETS, key=len, reverse=True)) + r")\b")


def _calendar_text(text: str) -> str:
    folded = fold(text)
    for pattern, said in _ENGLISH:
        folded = pattern.sub(said, folded)
    return folded


def mentioned_days(text: str, now: int, tz: Any) -> set[date]:
    """Repères de jour explicites, futurs compris. Plusieurs jours ne désignent pas une occurrence unique.

    Un jour de semaine isolé peut être à venir ou passé. Contrairement à une demande de souvenir, on ne le
    ramène pas d'office à la semaine précédente.
    """
    here = local(now, tz)
    today = here.date()
    folded = _calendar_text(text).replace("’", "'")
    days = {today + timedelta(days=_DAY_OFFSETS[word]) for word in _RELATIVE_DAY.findall(folded)}
    for match in _WHEN.finditer(folded):
        if match[1] in _THIS and match[2]:
            days.add(today - timedelta(days=_previous_evening(here.hour, match[2])))
    for raw in re.findall(r"\b\d{4}-\d\d-\d\d\b", folded):
        try:
            days.add(date.fromisoformat(raw))
        except ValueError:
            continue
    return days


def window_of(text: str, now: int, tz: Any, *, named: bool = False) -> tuple[int, int] | None:
    """Le moment passé qu'une phrase désigne, en instants [début, fin) : « lundi matin » (le dernier lundi passé),
    « hier soir », « avant-hier », « ce matin » ; ou une période (ADR 0371) : « la semaine dernière », « le mois
    dernier », « octobre dernier », « il y a deux mois » — ou en anglais (« last week », « two months ago »). ``None`` si elle n'en désigne aucun. Sert à se souvenir
    par le temps — « tu te souviens de ce que je t'ai dit lundi matin ? » ne contient aucun mot du souvenir.
    ``named`` : on lui demande une période (« octobre », « 2025 ») — un mois ou une année nommés seuls comptent."""
    folded = _calendar_text(text)
    for m in _WHEN.finditer(folded):
        if m.group(1) in _THIS and not m.group(2):  # « ce que », « ce truc » : non
            continue
        found = _moment(m.group(1), m.group(2), now, tz)
        if found is not None:
            return found
    return _period(folded, now, tz, named=named)
