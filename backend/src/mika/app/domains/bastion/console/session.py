"""La fiche d'une session, dessinée (ADR 0334, lot C2 ; la maquette : ``output/maquette-bastion-console/session-*.html``) :
son en-tête (qui, sur quelle machine, son état, ses faits : le compte — son identifiant —, la route, d'où, le début, la
fin, son code), puis le lecteur de son écran (lecture, vitesse, sauter les silences) et sa frise (la connexion, chaque
commande repérée, chaque injection — le nom de l'entrée, jamais la valeur —, chaque rebond de Mika, la fin), ce que
Mika y a fait sur son propre canal, et ce qu'elle en a retenu : le résumé de ses actes (``bastion.acted``, relu de sa
mémoire par la référence que sa demande garde) — un souvenir ; ni une sortie ni un fichier n'y entrent (ADR 0334).

- **L'écran** est celui que le serveur a enregistré, masqué (``adapters/ssh/recorder.py``) : rendu ici en lignes de
  texte (les séquences de contrôle du terminal ôtées, un retour chariot réécrit la ligne). Une session encore ouverte se
  relit jusqu'à sa dernière minute enregistrée : rien ne se suit en direct ici. Passée sa garde, la session reste sans
  son écran.
- **Ses gestes** (une session ouverte) : « Couper son rebond » (le « Couper <son nom> » de l'onglet En ce moment, son
  nom venant de sa persona), « Fermer la session » — des actions de la session (``plugins/bastion/inspect.py``), que
  la console pose dans la barre de titre (la dangereuse sous « ⋯ »), confirmées, au nom de l'opérateur.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from markupsafe import Markup

from mika.adapters.ssh.recorder import MARKER, OUTPUT, RESIZE, read_cast
from mika.app.domains.bastion.console.reads import Read, read, span
from mika.app.domains.bastion.console.tabs import origin_of
from mika.app.domains.bastion.options import BastionOptions
from mika.app.domains.bastion.settings import BastionSettings
from mika.app.handmade.subjects.parts import STYLES as FICHE_STYLES
from mika.app.handmade.subjects.parts import texts
from mika.inspector.ui import UI, Overview, env
from mika.plugins.bastion.inspect import READ_MAX, session_of
from mika.ports.bastion import (
    GRANT_CARD,
    GRANT_PROCEDURE,
    GRANT_THIRTY,
    GRANT_TRUST,
    HER,
    ON_SESSION,
    SPOTTED,
    Session,
)
from mika.ports.ssh import ROUTE_SERVER

STYLES = (*FICHE_STYLES, "handmade/person.css", "handmade/serveurs.css")
SCRIPTS = ("handmade/serveurs.js",)
#: ce que l'écran rejoué garde au plus (les dernières lignes), et une ligne
LINES_MAX, LINE_MAX = 4000, 400
#: ce qu'on montre au plus de la sortie d'une commande de Mika (elle est entière dans la base, masquée)
OUTPUT_SHOWN = 1200
#: les séquences de contrôle d'un terminal : CSI, OSC, et les échappements à deux caractères
_CONTROL = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?|\x1b[@-Z\\-_]|\x1b.")
_PROMPT = re.compile(r"^(?P<who>[\w.-]+@[\w.-]+)(?P<sep>:)(?P<dir>[^\s$#]*)(?P<end>[$#] )")


@dataclass(slots=True)
class _Line:
    t: float = 0.0
    chars: list[str] = field(default_factory=list)
    col: int = 0
    inj: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Screen:
    """Un écran rendu : ses lignes (leur instant, leur texte, une injection en ligne, une ligne du serveur), sa frise,
    sa durée (s), sa taille, et s'il est entier."""

    lines: tuple[dict[str, Any], ...] = ()
    events: tuple[dict[str, Any], ...] = ()
    end: float = 0.0
    size: str = ""
    complete: bool = True
    cut: int = 0


def _kind(label: str) -> tuple[str, str, str]:
    """Un repère, en frise : sa sorte (``cmd``, ``inj``, ``mika``, ``sys``), son texte, ce qu'on en dit en petit."""
    if label.startswith("commande repérée : "):
        return "cmd", label.removeprefix("commande repérée : "), "repérée à l'écran"
    if label.startswith("injection de "):
        return "inj", f"Injection de « {label.removeprefix('injection de ')} »", "le nom de l'entrée, jamais sa valeur"
    if " (rebond) : " in label or label.startswith("rebond : "):
        who, _, text = label.partition(" : ")
        return "mika", text, f"{who.removesuffix(' (rebond)') or 'elle'}, sur son propre canal"
    return "sys", label, ""


def render_screen(cast: Any, s: Session, first: str) -> Screen:
    """L'écran enregistré, en lignes et en frise ; ``first`` : ce que dit la première ligne (la connexion)."""
    lines: list[dict[str, Any]] = [{"t": 0.0, "text": first, "sys": True}]
    events: list[dict[str, Any]] = [{"t": 0.0, "kind": "sys", "text": "Connexion", "sub": first}]
    cur = _Line()
    cut = 0

    def push() -> None:
        nonlocal cur, cut
        text = "".join(cur.chars).rstrip()[:LINE_MAX]
        lines.append({"t": cur.t, "text": text, "inj": list(cur.inj), "sys": False})
        if len(lines) > LINES_MAX:
            del lines[1:2]
            cut += 1
        cur = _Line()

    end = 0.0
    for t, kind, data in cast.events:
        end = max(end, float(t))
        if kind == OUTPUT:
            for ch in _CONTROL.sub("", str(data)):
                if ch == "\n":
                    push()
                elif ch == "\r":
                    cur.col = 0
                elif ch == "\b":
                    cur.col = max(0, cur.col - 1)
                elif ch == "\t" or ch >= " ":
                    if not cur.chars:
                        cur.t = float(t)
                    if cur.col < len(cur.chars):
                        cur.chars[cur.col] = ch
                    else:
                        cur.chars.append(ch)
                    cur.col += 1
        elif kind == RESIZE:
            cols, _, rows = str(data).partition("x")
            text = f"— la fenêtre passe à {cols} × {rows} —"
            lines.append({"t": float(t), "text": text, "sys": True})
            events.append({"t": float(t), "kind": "sys", "text": "La fenêtre change", "sub": f"{cols} × {rows}"})
        elif kind == MARKER:
            k, text, sub = _kind(str(data))
            events.append({"t": float(t), "kind": k, "text": text, "sub": sub})
            if k == "inj":
                if not cur.chars:
                    cur.t = float(t)
                cur.inj.append(text[:1].lower() + text[1:])
    if cur.chars or cur.inj:
        push()
    if s.ended:
        end = max(end, (s.ended - s.started) / 1_000_000)
    header = cast.header if isinstance(cast.header, Mapping) else {}
    size = f"{header.get('width', '?')} × {header.get('height', '?')}"
    # arrondie au dixième supérieur : le lecteur s'arrête là, et chaque repère y est passé
    return Screen(tuple(lines), tuple(events), math.ceil(end * 10 - 1e-9) / 10, size, bool(cast.complete), cut)


def prompt_parts(text: str) -> dict[str, str] | None:
    """Une ligne d'invite (« deploy@vps:~$ … ») en morceaux, pour sa couleur ; ``None`` : une autre ligne."""
    found = _PROMPT.match(text)
    if found is None:
        return None
    return {"who": found["who"], "dir": found["dir"], "end": found["end"], "rest": text[found.end():]}


def _draw(template: str, **context: Any) -> Markup:
    return Markup(env.get_template(f"handmade/fiches/{template}").render(**context))


def _options(ui: UI) -> BastionOptions:
    settings = getattr(ui.deps, "settings", None)
    return settings.of(BastionSettings).options() if settings is not None else BastionOptions()


class SessionFiche(Overview):
    """La fiche d'une session : son en-tête et son écran rejoué, dessinés ; ses commandes restent un onglet de la
    faculté (la console en MCP le sert), tenu hors de la barre."""

    slug = "ecran"
    title = "L'écran"
    styles = STYLES
    scripts = SCRIPTS

    @staticmethod
    def _of(ui: UI, key: str) -> tuple[Read, Session] | None:
        r = read(ui)
        s = session_of(r.store, key) if r.store is not None else None
        return (r, s) if s is not None else None

    def hidden(self, ui: UI, key: str) -> Sequence[str]:
        return ("releve",)

    def head(self, ui: UI, key: str) -> Markup | None:
        got = self._of(ui, key)
        if got is None:
            return None
        r, s = got
        m = r.store.machine(s.machine)
        mach = r.machine(m) if m is not None else None
        held = r.held.get(s.id) if r.held is not None else None
        recording = r.store.recording_path(s.id)
        tags = [("ouverte", "ok")] if not s.ended else [(s.reason or "terminée", "")]
        if held is not None and held.cut:
            tags.append((f"{r.her} coupée", "warn"))
        tags.append(("écran enregistré", "") if recording is not None else ("sans écran", ""))
        origin, sub = origin_of(r, s)
        facts = [("machine", mach["key"] if mach else "partie", mach["href"] if mach else ""),
                 ("compte", r.account(s), ""), ("route", r.route(s.route), ""),
                 ("d'où", f"{origin}{' · ' + sub if sub else ''}", ""), ("début", r.stamp(s.started), ""),
                 ("fin", r.stamp(s.ended) if s.ended else "en cours", "")]
        if s.exits:
            facts.append(("à la fin", "code " + ", ".join(str(x) for x in s.exits), ""))
        if s.closed_by:
            facts.append(("fermée par", r.whose(s.closed_by), ""))
        title = f"{r.whose(s.who).capitalize()} sur"
        return _draw("session_tete.html", who=r.pav(s.who), title=title, key=mach["key"] if mach else "?",
                     when=r.stamp(s.started) if s.ended else f"depuis {r.hm(s.started)}", tags=tags, facts=facts,
                     number=s.id)

    def render(self, ui: UI, key: str) -> Markup | None:
        got = self._of(ui, key)
        if got is None:
            return None
        r, s = got
        m = r.store.machine(s.machine)
        path = r.store.recording_path(s.id)
        screen = None
        if path is not None:
            first = (f"Connexion à {m.host}:{m.port} " if m is not None else "Connexion ")
            first += f"{r.route(s.route)} · {r.account(s)}"
            try:
                screen = render_screen(read_cast(path), s, first)
            except (OSError, ValueError):
                screen = None
        options = _options(ui)
        screen_kept = f"l'écran jusqu'au {r.day(s.started + options.screens_us)}, " if screen is not None else ""
        kept = (f"Gardé : {screen_kept}la session et ses commandes jusqu'au "
                f"{r.day(s.started + options.sessions_us)}. Pas les frappes "
                "brutes : un mot de passe tapé à la main ne s'enregistre pas, et ce qu'affiche l'écran passe par le "
                "masque.")
        children = sorted((x for x in r.store.sessions(machine=s.machine, limit=READ_MAX)
                           if x.origin == ON_SESSION and x.via_session == s.id), key=lambda x: x.started)
        hers = [step for child in children for step in _steps(r, child)]
        hers += [_waiting(r, q, command) for q, command in r.requests_on(s.id)]
        memory = _remembered(r, [s.id, *(c.id for c in children)])
        if screen is None:
            return _draw("session_ecran.html", screen=None, steps=_steps(r, s), hers=hers, children=[c.id for c in children],
                         why=_why(r, s), kept=kept, her=r.her, mine=s.who == HER, opened=not s.ended, memory=memory,
                         gone=bool(s.recording) or (s.who != HER and s.origin != ON_SESSION),
                         refused=bool(s.ended and "refus" in (s.reason or "")))
        end = screen.end or 1.0
        lines = [{**x, "parts": None if x.get("sys") else prompt_parts(x["text"])} for x in screen.lines]
        events = [{**e, "when": r.hm(s.started + int(e["t"] * 1_000_000)), "x": round(1000 * e["t"] / end, 1)}
                  for e in screen.events]
        if s.ended:
            said = (f"Session fermée{' par ' + r.whose(s.closed_by) if s.closed_by else ''}"
                    + (f" · code {s.exits[-1]}" if s.exits else "") + (f" · {s.reason}" if s.reason else ""))
            lines.append({"t": end, "text": said, "sys": True, "parts": None, "inj": []})
            events.append({"t": end, "kind": "end", "text": "Fin", "sub": said.removeprefix("Session "),
                           "when": r.hm(s.ended), "x": 1000.0})
        last = r.hm(s.started + int(screen.end * 1_000_000))
        return _draw("session_ecran.html", screen=screen, lines=lines, events=events, end=end, start=r.hm(s.started),
                     stop=r.hm(s.ended) if s.ended else f"{last} · maintenant", last=last, hers=hers,
                     children=[c.id for c in children], kept=kept, her=r.her, opened=not s.ended, memory=memory,
                     term=f"{s.user}@{m.key if m is not None else '?'} · {screen.size}")


#: comment ses commandes ont été accordées, en mots (``ports/bastion.py::GRANTS``)
GRANT_WORDS = {GRANT_CARD: "sur une carte", GRANT_THIRTY: "pendant 30 min accordées",
               GRANT_PROCEDURE: "une procédure validée", GRANT_TRUST: "« Tout accepter » dans son terminal"}


def _remembered(r: Read, sessions: Sequence[int]) -> list[dict[str, str]]:
    """Ce qu'elle a retenu de ses actes sur ces sessions : le résumé de chacun (``bastion.acted``), relu de sa
    mémoire, dans l'ordre ; un résumé oublié n'y est plus."""
    if r.state is None:
        return []
    ids = set(sessions)
    done = sorted((q for q in r.state.requests.values() if q.session in ids and q.summary_ref),
                  key=lambda q: (q.done_at or q.at, q.proposal))
    said = texts(r.ui, [q.summary_ref for q in done])
    return [{"text": said[q.summary_ref], "when": r.stamp(q.done_at or q.at)} for q in done if said.get(q.summary_ref)]


def _steps(r: Read, s: Session) -> list[dict[str, Any]]:
    """Les commandes d'une session, dans l'ordre : son heure, son texte, son code, sa durée, sa sortie (masquée, son
    début et sa fin)."""
    out = []
    for c in reversed(r.store.commands(session=s.id, limit=READ_MAX)):
        out.append({"when": r.frame.local(c.at).strftime("%H:%M:%S"), "text": c.text,
                    "code": "" if c.exit_status is None else str(c.exit_status),
                    "tone": "ok" if c.exit_status == 0 else "danger" if c.exit_status is not None else "",
                    "duration": span(c.duration_us) if c.duration_us else "", "output": _bounded(c.output),
                    "sensitive": bool(c.sensitive),
                    "granted": (r.whose(c.granted_by) + (" (30 min)" if c.grant == GRANT_THIRTY else ""))
                    if c.granted_by else "",
                    "spotted": c.source == SPOTTED, "pending": False, "href": "", "said": ""})
    return out


def _waiting(r: Read, q: Any, command: str) -> dict[str, Any]:
    return {"when": r.frame.local(q.at).strftime("%H:%M:%S"), "text": command, "code": "", "tone": "warn",
            "duration": "", "output": "", "sensitive": False, "granted": "", "spotted": False, "pending": True,
            "href": r.approval_href(q.proposal),
            "said": "attend ton accord" if q.owner == r.me else f"attend l'accord de {r.short(q.owner)}"}


def _bounded(text: str) -> str:
    """Une sortie trop longue pour la fiche : son début et sa fin (elle est entière dans la base, masquée)."""
    if len(text) <= OUTPUT_SHOWN:
        return text
    half = OUTPUT_SHOWN // 2
    return f"{text[:half].rstrip()}\n…\n{text[-half:].lstrip()}"


def _why(r: Read, s: Session) -> list[dict[str, str]]:
    """Pourquoi la session a eu lieu, en ce qu'on en sait : d'où elle vient, pour qui, ce qui a été accordé."""
    origin, sub = origin_of(r, s)
    out = [{"text": f"{origin.capitalize()}{' · ' + sub if sub else ''}.", "small": "d'où elle vient"}]
    commands = [c for c in r.store.commands(session=s.id, limit=READ_MAX) if c.granted_by]
    granted = sorted({c.granted_by for c in commands})
    if granted:
        how = [GRANT_WORDS[g] for g in GRANT_WORDS if any(c.grant == g for c in commands)]
        out.append({"text": "Accordée par " + ", ".join(r.whose(x) for x in granted) + ".",
                    "small": " ; ".join(how) or "une carte, ou un accord de 30 min"})
    if s.route and s.route != ROUTE_SERVER:
        out.append({"text": f"Elle est passée {r.route(s.route)}.", "small": "la route de la machine"})
    if s.reason:
        out.append({"text": s.reason[:1].upper() + s.reason[1:] + ".", "small": "sa fin"})
    return out


__all__ = ["SessionFiche", "Screen", "prompt_parts", "render_screen"]
