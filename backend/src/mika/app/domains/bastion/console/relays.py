"""Les relais dans la console, dessinés (ADR 0392 ; la maquette validée : ``output/maquette-relais-console/``) :
l'onglet « Relais » d'Outils › Serveurs, la fiche d'un relais et celle d'une mesure. Un opérateur seul les déclare et
les règle ; celui à qui est un relais ne fait, dans son espace, que le choisir comme route d'une de ses machines.

- **Relais** : la bande de chiffres, « Les relais de », une ligne par relais — à qui, s'il est branché, où il est, les
  machines jointes par lui, ce que Mika peut y faire, sa dernière mesure ; « Nouveau relais » (``relay_pages.py``).
- **La fiche d'un relais** : pinger et scanner depuis son réseau, ses mesures, ses machines, le niveau de Mika, son
  programme ; jamais branché, comment le brancher et ce que contient son zip. « ⋯ » : le nommer, un nouveau zip, le
  retirer.
- **La fiche d'une mesure** : ce qui a répondu, et « Relancer ».

Ce qui attend (un relais dont le zip vient de partir, une mesure en cours) se dit au script par ``data-watch`` : il
relit la page et la recharge quand elle a changé (``static/handmade/serveurs_relais.js``). Les gestes sont ceux du plugin
(``plugins/bastion/inspect_relays.py``), postés à leur page d'action.
"""

from __future__ import annotations

import secrets
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urlencode

from markupsafe import Markup

from mika.app.domains.bastion import relay_kit
from mika.app.domains.bastion.console.reads import DAY_US, HOME, Read, read, span
from mika.app.domains.bastion.console.tabs import chips, pages, who_of
from mika.app.handmade.subjects.parts import STYLES as FICHE_STYLES
from mika.app.handmade.tabs import Got, Tab
from mika.inspector.pages.subjects import subject_url
from mika.inspector.ui import PREFIX, UI, Forms, Overview, env
from mika.plugins.bastion.inspect import LEVEL_SAID, PAGE, WHOSE
from mika.plugins.bastion.inspect_relays import (
    MEASURE_KIND,
    MEASURES_PAGE,
    MEASURES_READ,
    NOT_PLUGGED,
    RELAY_KIND,
    RELAY_LEVELS,
    STOPPED_SAID,
    asked_said,
    means,
    measure_at,
    ms_said,
    outcome_said,
    plugged_since,
    ports_asked,
    relay_at,
    state_said,
    targets_said,
    through,
    time_said,
)
from mika.plugins.bastion.measures import answered
from mika.ports.bastion import HER
from mika.ports.exchanges import EXCHANGES
from mika.ports.relays import KIND_WORDS, PINGS, PINGS_MAX, SCAN, Measure, Relay, Seen, ports_text, service

LIST = f"{HOME}/relais"
NEW = f"{LIST}/nouveau"
EDIT, LEVEL, PROBE, DROP = (f"{PREFIX}/action/bastion.{a}" for a in ("modifier_relais", "niveau_relais",
                                                                     "mesurer_relais", "retirer_relais"))
STYLES = (*FICHE_STYLES, "handmade/person.css", "handmade/serveurs.css", "handmade/serveurs_relais.css")
SCRIPTS = ("handmade/serveurs_relais.js",)
#: ce que la fiche d'un relais dit au script qu'elle attend, et celle d'une mesure
WAITING, RUNNING = "attend", "en-cours"


def relay_href(r: Relay) -> str:
    return subject_url(RELAY_KIND, str(r.id))


def zip_href(r: Relay) -> str:
    return f"{LIST}/{r.id}/zip"


def measure_href(m: Measure) -> str:
    return subject_url(MEASURE_KIND, str(m.id))


def draw(template: str, **context: Any) -> Markup:
    return Markup(env.get_template(f"handmade/{template}").render(**context))


def level_of(r: Relay) -> dict[str, Any]:
    return {"key": r.level, "text": RELAY_LEVELS.get(r.level, LEVEL_SAID.get(r.level, r.level)), "lines": 0, "title": ""}


def levels(picked: str, owner: str) -> list[dict[str, Any]]:
    """Les quatre niveaux à choisir, chacun avec ce qu'il veut dire ; ``owner`` : le prénom de qui accepterait."""
    return [{"key": k, "text": text, "on": k == picked, "means": means(k, owner)} for k, text in RELAY_LEVELS.items()]


def hidden(csrf: str, back: str, subject: str, *shown: str, **values: str) -> list[tuple[str, str]]:
    """Les champs cachés d'un formulaire posté à la page d'une action : son jeton, où revenir, son objet ; ``shown`` :
    les champs que la page montre (sans quoi l'action ne les lit pas) ; ``values`` : ceux qu'elle porte tout faits."""
    return [("csrf", csrf), ("_op", secrets.token_urlsafe(12)), ("_retour", back), ("_sujet", subject),
            *(("_champs", name) for name in (*shown, *values)), *values.items()]


# ── Outils › Serveurs › Relais ──


def relais(got: Got) -> Any:
    r = read(got.ui)
    if r.store is None:
        return None
    q = {k: str(v) for k, v in got.query.items()}
    picked = who_of(q.get(WHOSE, ""))
    every = r.store.relays()
    since = {x.id: plugged_since(got.ui.kernel.ports, x) for x in every}
    counts: dict[str, int] = {}
    for x in every:
        counts[x.owner] = counts.get(x.owner, 0) + 1
    owners = sorted(counts, key=lambda p: (p != r.me, r.name(p).casefold()))
    wanted = [x for x in every if not picked or x.owner == picked]
    offset, pager = pages(q, len(wanted))
    page = draw("serveurs/relais.html", tiles=_tiles(r, every, since, owners),
                chips=chips(r, picked, q, counts, whom=owners) if len(owners) > 1 or picked else [],
                rows=[_row(r, x, since[x.id]) for x in wanted[offset:offset + PAGE]], pager=pager, her=r.her,
                picked=bool(picked))
    return page, [], Markup('<a class="btn" href="{}">Nouveau relais</a>').format(NEW)


def _tiles(r: Read, every: Sequence[Relay], since: Mapping[int, int], owners: Sequence[str]) -> list[dict[str, str]]:
    on = sum(1 for x in every if since[x.id])
    away = sum(1 for x in every if x.seen and not since[x.id])
    never = len(every) - on - away
    joined = [m for x in every for m in through(r.store, x)]
    machines, whose = {m.id for m in joined}, {m.owner for m in joined}
    day = [m for m in r.store.measures(limit=MEASURES_READ) if m.started >= r.now - DAY_US]
    by: dict[str, int] = {}
    for m in day:
        by[m.who] = by.get(m.who, 0) + 1
    rest = ([f"{away} débranché{'s' if away > 1 else ''}"] if away else []) \
        + ([f"{never} jamais branché{'s' if never > 1 else ''}"] if never else [])
    said = ", ".join(f"{n} par {r.whose(p)}" for p, n in sorted(by.items(), key=lambda x: (x[0] != HER, -x[1]))[:3])
    return [
        {"label": "Relais", "value": str(len(every)), "sub": _people(len(owners)), "href": "", "tone": ""},
        {"label": "Branchés maintenant", "value": str(on),
         "sub": ", ".join(rest) or ("tous" if every else "aucun encore"), "href": "", "tone": ""},
        {"label": "Machines jointes par eux", "value": str(len(machines)), "sub": _people(len(whose)), "href": "",
         "tone": ""},
        {"label": "Mesures, 24 h", "value": f"{len(day)}{'+' if len(day) >= MEASURES_READ else ''}", "sub": said or "aucun ping, aucun scan", "href": "",
         "tone": ""},
    ]


def _people(n: int) -> str:
    return f"{n} personne{'s' if n > 1 else ''}" if n else "aucun encore"


def _row(r: Read, x: Relay, since: int) -> dict[str, Any]:
    last = next(iter(r.store.measures(relay=x.id, limit=1)), None)
    state, _ = state_said(x, since)
    return {"href": relay_href(x), "name": x.name, "key": x.key, "purpose": x.purpose, "owner": r.who(x.owner),
            "state": state, "on": bool(since), "never": not since and not x.seen, "when": _state_when(r, x, since),
            "host": " · ".join(filter(None, (x.hostname, x.system))), "networks": ", ".join(x.networks),
            "machines": [{"key": m.key, "href": r.machine_href(m)} for m in through(r.store, x)], "level": level_of(x),
            "last": {"when": r.stamp(last.started), "href": measure_href(last),
                     "said": f"{KIND_WORDS.get(last.kind, last.kind).lower()} · {outcome_said(last)[0]}"}
            if last is not None else None}


def _state_when(r: Read, x: Relay, since: int) -> str:
    if since:
        return f"depuis {r.stamp(since)}"
    if x.seen:
        return f"vu {r.stamp(x.seen)}"
    return f"zip pris {r.stamp(x.packed)}" if x.packed else "aucun zip pris"


# ── la fiche d'un relais ──


class RelayFiche(Overview):
    """La fiche d'un relais, d'une page : ce que montre « Mesures », l'onglet du plugin, est sa liste."""

    slug = ""
    styles = STYLES
    tabs = ("mesures",)
    tab_scripts = SCRIPTS

    @staticmethod
    def _of(ui: UI, key: str) -> tuple[Read, Relay] | None:
        r = read(ui)
        x = relay_at(r.store, key)
        return (r, x) if x is not None else None

    def head(self, ui: UI, key: str) -> Markup | None:
        got = self._of(ui, key)
        if got is None:
            return None
        r, x = got
        since = plugged_since(ui.kernel.ports, x)
        facts = [("à", r.name(x.owner), subject_url("person", x.owner, "serveurs"), False), ("clé pour le code", x.key, "", True)]
        if since:
            facts.append(("depuis", r.stamp(since), "", False))
        elif x.seen:
            facts.append(("vu", r.stamp(x.seen), "", False))
        else:
            facts.append(("déclaré", r.ago(x.created), "", False))
        if x.hostname:
            facts.append(("machine", ", ".join(filter(None, (x.hostname, x.system))), "", False))
        if x.networks:
            facts.append(("réseaux" if len(x.networks) > 1 else "réseau", ", ".join(x.networks), "", False))
        return draw("fiches/relais_tete.html", x=x, state=state_said(x, since), level=level_of(x), facts=facts)

    def panel(self, ui: UI, key: str, query: Mapping[str, str], forms: Forms) -> Markup | None:
        got = self._of(ui, key)
        if got is None:
            return None
        _, x = got
        edit = f"{EDIT}?" + urlencode({"retour": relay_href(x), "sujet": str(x.id)})
        return draw("fiches/relais_gestes.html", edit=edit, zip=zip_href(x), used=bool(x.packed or x.seen), drop=DROP,
                    hidden=hidden(forms.csrf, LIST, str(x.id)), name=x.name)

    def dropped(self, ui: UI, key: str) -> Sequence[str]:
        return ("bastion.modifier_relais", "bastion.retirer_relais")  # dans son « ⋯ », avec le zip

    def render_tab(self, ui: UI, key: str, tab: str, blocks: Sequence[Any], query: Mapping[str, str],
                   forms: Mapping[str, Any] | None = None) -> Any:
        got = self._of(ui, key)
        if got is None:
            return None
        r, x = got
        since = plugged_since(ui.kernel.ports, x)
        csrf, back, owner = getattr(forms, "csrf", ""), relay_href(x), r.whose(x.owner)
        # un zip parti depuis son dernier branchement : la page attend que le programme se branche
        fresh = not since and x.packed >= x.seen
        level = {"action": LEVEL, "hidden": hidden(csrf, back, str(x.id), "niveau"), "items": levels(x.level, owner)}
        note = _zip_note(r, x) if fresh else None
        base = {"x": x, "her": r.her, "owner": owner, "level": level, "note": note, "zip": zip_href(x),
                "watch": WAITING if fresh else ""}
        machines = [{"m": r.machine(m), "opened": len(r.store.sessions(machine=m.id, opened=True, limit=20))}
                    for m in through(r.store, x)]
        if not since and not x.seen:
            system = x.packed_for or relay_kit.WINDOWS
            return draw("fiches/relais_neuf.html", **base, windows=system == relay_kit.WINDOWS,
                        mac=system.startswith("mac"), program=program(system), machines=machines)
        found = r.store.measures(relay=x.id, limit=MEASURES_READ)
        offset, pager = pages(query, len(found), MEASURES_PAGE)
        return draw(
            "fiches/relais_apercu.html", **base, since=since, not_plugged=NOT_PLUGGED, machines=machines,
            probe={"action": PROBE, "hidden": hidden(csrf, back, str(x.id), "sorte", "ou", "ports", "hotes", "fois"),
                   "networks": ", ".join(x.networks), "times": PINGS, "times_max": PINGS_MAX},
            rows=[_measure_row(r, m) for m in found[offset:offset + MEASURES_PAGE]], total=len(found), pager=pager,
            program=[("Version", x.version or "—", False), ("Vient de", x.address or "—", bool(x.address)),
                     ("Déclaré", r.stamp(x.created), False),
                     ("Zip pris", f"{r.stamp(x.packed)}, pour {system_said(x.packed_for)}" if x.packed else "aucun", False)])


#: les systèmes, dits court : la machine où le programme tournera (``relay_kit.SYSTEMS``)
SYSTEM_WORDS = {"windows": "Windows", "linux": "Linux", "linux-arm64": "Raspberry Pi", "mac": "Mac",
                "mac-intel": "Mac Intel", "linux-arm": "ARM 32 bits"}


def system_said(system: str) -> str:
    return SYSTEM_WORDS.get(system, system)


def program(system: str) -> str:
    """Comment le programme s'appelle dans le zip."""
    found = relay_kit.SYSTEMS.get(system)
    return found.program if found is not None else relay_kit.FOLDER


def _zip_note(r: Read, x: Relay) -> dict[str, str]:
    """Ce que la fiche dit de son zip : parti (son nom, quand), ou encore à prendre."""
    return {"done": relay_kit.filename(x, x.packed_for) if x.packed else "", "when": r.stamp(x.packed)}


def _measure_row(r: Read, m: Measure) -> dict[str, Any]:
    said, tone = outcome_said(m)
    return {"when": r.stamp(m.started), "href": measure_href(m), "who": r.who(m.who), "for": _for_whom(r, m),
            "asked": asked_said(m), "said": said, "tone": tone}


def _for_whom(r: Read, m: Measure) -> str:
    """« pour Léa, sur son accord », « pour toi, sur ton accord » ; vide quand la personne l'a lancée elle-même."""
    if not m.person:
        return ""
    if not m.granted_by:
        return f"pour {r.whose(m.person)}"
    mine = m.granted_by == r.me
    granted = ("ton accord" if mine else "son accord") if m.granted_by == m.person else f"l'accord de {r.whose(m.granted_by)}"
    return f"pour {r.whose(m.person)}, sur {granted}"


# ── la fiche d'une mesure ──


class MeasureFiche(Overview):
    """La fiche d'un ping, d'un scan (ses chiffres, ce qui a répondu, « Relancer ») ou d'un échange (sa réponse)."""

    slug = ""
    styles = STYLES
    tabs = ("hotes",)
    tab_scripts = SCRIPTS

    @staticmethod
    def _of(ui: UI, key: str) -> tuple[Read, Measure, Relay] | None:
        r = read(ui)
        m = measure_at(r.store, key)
        x = r.store.relay(m.relay) if m is not None else None
        return (r, m, x) if m is not None and x is not None else None

    def head(self, ui: UI, key: str) -> Markup | None:
        got = self._of(ui, key)
        if got is None:
            return None
        r, m, x = got
        asked = r.whose(m.who) + (f", pour {r.whose(m.person)}" if m.person else "")
        facts = [("par", x.name, relay_href(x), False), ("demandé par", asked, "", False)]
        if m.granted_by:
            facts.append(("accordé par", r.whose(m.granted_by), "", False))
        facts.append(("quand", r.stamp(m.started), "", False))
        if m.kind == SCAN:
            facts.append(("ports", ports_asked(m), "", False))
        title = asked_said(m)
        return draw("fiches/mesure_tete.html", title=title[:1].upper() + title[1:], facts=facts)

    def panel(self, ui: UI, key: str, query: Mapping[str, str], forms: Forms) -> Markup | None:
        got = self._of(ui, key)
        if got is None or not got[1].ended or got[1].kind in EXCHANGES:  # un échange se redemande à elle
            return None
        _, m, x = got
        again = {"ou": ", ".join(m.targets), "ports": ports_text(m.ports)} if m.kind == SCAN else \
            {"hotes": ", ".join(m.targets), "fois": str(_times(m))}
        return draw("fiches/mesure_gestes.html", action=PROBE,
                    hidden=hidden(forms.csrf, measure_href(m), str(x.id), sorte=m.kind, **again))

    def render_tab(self, ui: UI, key: str, tab: str, blocks: Sequence[Any], query: Mapping[str, str],
                   forms: Mapping[str, Any] | None = None) -> Any:
        got = self._of(ui, key)
        if got is None:
            return None
        r, m, x = got
        # par lui seulement : la même adresse locale, sur un autre réseau, est une autre machine
        known = {mach.host.casefold(): mach for mach in through(r.store, x)}
        if m.kind in EXCHANGES:
            return draw("fiches/mesure.html", tiles=_exchange_tiles(r, m), scan=False, rows=_exchange_row(m),
                        pager=pages(query, 1)[1], running=not m.ended, relay=x.name, watch="" if m.ended else RUNNING)
        offset, pager = pages(query, len(m.seen))
        return draw("fiches/mesure.html", tiles=_measure_tiles(r, m, x, known), scan=m.kind == SCAN,
                    rows=[_host(r, h, m, known) for h in m.seen[offset:offset + PAGE]], pager=pager,
                    running=not m.ended, relay=x.name, watch="" if m.ended else RUNNING)


def _times(m: Measure) -> int:
    return min(max((h.sent for h in m.seen), default=PINGS) or PINGS, PINGS_MAX)


def _machine_at(h: Seen, known: Mapping[str, Any]) -> Any:
    """La machine déclarée que cet hôte est, parmi celles qui passent par ce relais."""
    return next((known[x.casefold()] for x in (h.address, h.host, h.name) if x and x.casefold() in known), None)


def _lasted(r: Read, m: Measure) -> dict[str, str]:
    stopped = STOPPED_SAID.get(m.refused, "") if m.refused else "allé au bout"
    return {"label": "Durée", "value": span((m.ended or r.now) - m.started),
            "sub": stopped if m.ended else "en cours", "href": "", "tone": "warn" if m.refused else ""}


def _exchange_tiles(r: Read, m: Measure) -> list[dict[str, str]]:
    """Les chiffres d'un échange (ADR 0395) : sa réponse, ce qui en a été lu, sa durée."""
    said, tone = outcome_said(m)
    size = m.said.size if m.said is not None else 0
    return [{"label": "Réponse", "value": said, "sub": m.said.reason if m.said is not None and m.said.status else "",
             "href": "", "tone": "warn" if tone == "warn" else ""},
            {"label": "Octets lus", "value": f"{size:,}".replace(",", " "),
             "sub": "coupée : il en restait" if m.said is not None and m.said.cut else "", "href": "", "tone": ""},
            _lasted(r, m)]


def _exchange_row(m: Measure) -> list[dict[str, Any]]:
    """L'appareil interrogé, s'il s'est joint."""
    if m.said is None or not m.said.address:
        return []
    return [{"address": m.said.address, "name": targets_said(m), "mac": "", "reply": outcome_said(m)[0],
             "silent": bool(m.refused), "ports": [], "machine": None}]


def _measure_tiles(r: Read, m: Measure, x: Relay, known: Mapping[str, Any]) -> list[dict[str, str]]:
    lasted = _lasted(r, m)
    n = answered(m)
    if m.kind != SCAN:
        back = [h for h in m.seen if h.received]
        sent, received = sum(h.sent for h in m.seen), sum(h.received for h in m.seen)
        average = sum(h.ms for h in back) / len(back) if back else 0.0
        return [
            {"label": "Répondent", "value": str(n), "sub": f"sur {len(m.targets)}", "href": "",
             "tone": "warn" if m.ended and n < len(m.targets) else ""},
            {"label": "Pings revenus", "value": str(received), "sub": f"sur {sent} partis", "href": "", "tone": ""},
            {"label": "Temps moyen", "value": ms_said(average) if back else "—", "sub": "aller et retour", "href": "",
             "tone": ""}, lasted]
    opened = [h for h in m.seen if h.ports]
    count = sum(len(h.ports) for h in opened)
    ssh = [h for h in opened if any(service(p.port) == "ssh" for p in h.ports)]
    mine = sum(1 for h in ssh if _machine_at(h, known) is not None)
    declared = ("" if not ssh else "aucune jointe par ce relais" if not mine
                else ("déjà déclarée" if len(ssh) == 1 else f"dont {mine} déjà déclarée{'s' if mine > 1 else ''}")
                + f" par {r.whose(x.owner)}")
    return [
        {"label": "Appareils", "value": str(n), "sub": f"sur {m.tried} adresse{'s' if m.tried > 1 else ''}" if m.tried
         else "", "href": "", "tone": ""},
        {"label": "Avec un port ouvert", "value": str(len(opened)),
         "sub": f"{count} port{'s' if count > 1 else ''} en tout" if count else "", "href": "", "tone": ""},
        {"label": "Machines SSH", "value": str(len(ssh)), "sub": declared, "href": "", "tone": ""}, lasted]


def _host(r: Read, h: Seen, m: Measure, known: Mapping[str, Any]) -> dict[str, Any]:
    mach = _machine_at(h, known)
    if m.kind == SCAN or h.received:
        reply = time_said(h) + (f" · {h.received} sur {h.sent}" if h.sent and m.kind != SCAN else "")
    else:
        reply = "nom introuvable" if h.why == "unknown_host" else "ne répond pas"
    return {"address": h.address or h.host, "name": h.name or (h.host if h.host != h.address and h.address else ""),
            "mac": h.mac, "reply": reply, "silent": m.kind != SCAN and not h.received,
            "ports": [{"port": p.port, "service": service(p.port), "banner": p.banner} for p in h.ports],
            "machine": {"key": mach.key, "href": r.machine_href(mach)} if mach is not None else None}


TAB = Tab(relais, "handmade/person.css", "handmade/serveurs.css", "handmade/serveurs_relais.css")

__all__ = ["LIST", "NEW", "SCRIPTS", "STYLES", "SYSTEM_WORDS", "TAB", "MeasureFiche", "RelayFiche", "draw", "hidden",
           "levels", "program", "relay_href", "zip_href"]
