"""Ce que le terminal comprend de son écran (ADR 0333, 0343) : les commandes que la personne tape (``Spotter``), le
texte qu'elle voit (``ScreenText``), l'invite du shell de la session (``Prompt``) et l'invite libre (``busy_why``),
où Mika peut taper.

- **Repérer** : une commande tapée se repère quand sa ligne revient à l'écran (le saut de ligne qui suit Entrée).
  Ce que Mika tape ne passe pas par ses frappes : sa ligne ne se repère pas une seconde fois.
- **Le texte de l'écran** : ce qui part au client, déjà masqué, sans séquences d'échappement, retours chariot et
  effacements appliqués à la ligne courante ; les ``SCREEN_KEPT`` dernières lignes. L'écran alterné (un éditeur,
  ``less``, ``top``) est plein écran : rien ne s'y range, il ne se lit pas ligne à ligne.
- **L'invite du shell** : apprise à l'ouverture, la première que le terminal montre (``learn``) — son signe, et ce
  qui l'identifie : son ``utilisateur@hôte`` quand elle en a un, sinon son premier mot. Une continuation (``> ``) ou
  un interpréteur (``>>> ``, ``mysql> ``) n'en est jamais une ; un autre compte, un autre hôte (``su``, ``ssh``,
  un conteneur) non plus (``same_shell``).
- **L'invite libre** : pas d'écran alterné, rien tapé par la personne sur la ligne (ni Entrée en attente, ni frappe
  pas encore revenue, ni ligne commencée, même effacée), le texte avant le curseur est l'invite du shell de la session,
  rien après lui qu'une invite de droite — et, ce que le terminal attend en plus, le flux qui s'est tu depuis
  ``PROMPT_QUIET_S``. Une heuristique : une invite qu'elle ne reconnaît pas n'est jamais libre (elle attend, puis rien
  n'est tapé), jamais l'inverse.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

#: une séquence d'échappement : CSI (``ESC [ … lettre``), OSC (``ESC ] … BEL``), ou à deux caractères
_ESCAPE = re.compile(r"\x1b(?:\[([0-9;?]*)[ -/]*([@-~])|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])")
#: l'écran alterné (un éditeur, ``less``) : rien ne s'y repère
_ALT = re.compile(r"\x1b\[\?(?:1049|1047|47)([hl])")
LINE_MAX = 4000
#: les lignes de l'écran gardées pour qu'elle les lise
SCREEN_KEPT = 500
#: ce qui finit une invite : le signe, suivi d'une espace au plus
PROMPT_SIGNS = frozenset("$#%>❯»")
#: le flux se tait depuis tant (s) : l'invite est libre
PROMPT_QUIET_S = 0.3
#: pourquoi elle attend l'invite : une commande tourne (ou un autre programme, un autre shell attend), la personne
#: tape, un programme plein écran
WHY_BUSY, WHY_TYPING, WHY_ALT = "busy", "typing", "alt"
#: ce qui identifie un shell dans son invite : ``utilisateur@hôte``
_WHO = re.compile(r"[\w.-]+@[\w.-]+")
#: ce qui n'est jamais l'invite d'un shell : une continuation (``> ``), un interpréteur (``>>> ``, ``... ``)
_NOT_SHELL = re.compile(r"[>.]+")


def _line_escape(line: list[str], col: int, params: str, final: str) -> tuple[list[str], int]:
    """Ce qu'une séquence CSI fait à la ligne courante (effacer, déplacer le curseur, supprimer, insérer)."""
    n = int(params) if params.isdigit() else 1
    if final in "KJ":  # effacer jusqu'au bout de la ligne (0, et l'écran sous elle pour J), toute la ligne (2)
        if params in ("", "0"):
            del line[col:]
        elif params == "2" and final == "K":
            line, col = [], 0
    elif final == "D":
        col = max(0, col - n)
    elif final == "C":  # vers la droite, au-delà du texte s'il le faut (une invite de droite s'écrit ainsi)
        col = min(LINE_MAX, col + n)
        line.extend(" " * (col - len(line)))
    elif final == "P":  # supprimer des caractères
        del line[col:col + n]
    elif final == "@":  # insérer des blancs
        line[col:col] = [" "] * n
    return line, col


class Spotter:
    """Repère une commande tapée : quand la ligne tapée revient à l'écran (le saut de ligne qui suit Entrée), ce que
    la ligne affiche après l'invite (ce qu'elle montrait à la première frappe). Un modèle de curseur suffit à une
    ligne que le shell réécrit (retour chariot, effacement, flèches) ; l'écran alterné ne repère rien, ni une ligne
    sans écho (un mot de passe tapé)."""

    def __init__(self) -> None:
        self.line: list[str] = []
        self.col = 0
        self.prompt: str | None = None
        #: l'invite de la dernière ligne repérée : celle d'une ligne tapée d'avance (avant que l'écran ait rendu la
        #: précédente), où l'on ne sait pas où elle commence
        self.last = ""
        self.entered = 0
        self.alt = False

    def typed(self, data: str) -> None:
        """Ce que la personne tape (jamais gardé) : où commence sa ligne, et ses Entrée. Tapé d'avance (une Entrée
        pas encore revenue à l'écran), sa ligne n'a pas encore commencé : son invite sera la dernière connue."""
        for ch in data:
            if ch == "\x03":  # Ctrl-C : la ligne est abandonnée
                self.entered = 0
                continue
            if self.prompt is None and not self.entered:
                self.prompt = "".join(self.line)
            if ch in "\r\n":
                self.entered += 1

    def seen(self, text: str) -> list[str]:
        """Ce que l'écran montre (masqué) : les commandes repérées."""
        out: list[str] = []
        pos = 0
        for found in _ESCAPE.finditer(text):
            self._plain(text[pos:found.start()], out)
            alt = _ALT.fullmatch(found.group(0))
            if alt is not None:
                self.alt = alt.group(1) == "h"
            elif found.group(2):
                self.line, self.col = _line_escape(self.line, self.col, found.group(1) or "", found.group(2))
            pos = found.end()
        self._plain(text[pos:], out)
        return out

    def _plain(self, text: str, out: list[str]) -> None:
        for ch in text:
            if ch == "\n":
                if self.entered and not self.alt:
                    shown = "".join(self.line)
                    prompt = self.prompt if self.prompt is not None else self.last
                    command = (shown[len(prompt):] if shown.startswith(prompt) else shown).strip()
                    if command:
                        out.append(command)
                    self.entered -= 1
                    self.last = prompt
                self.line, self.col, self.prompt = [], 0, None
            elif ch == "\r":
                self.col = 0
            elif ch in "\x08\x7f":
                self.col = max(0, self.col - 1)
            elif ch >= " ":
                if self.col < len(self.line):
                    self.line[self.col] = ch
                else:
                    self.line.append(ch)
                self.col += 1
                if len(self.line) > LINE_MAX:
                    del self.line[:-LINE_MAX]
                    self.col = min(self.col, len(self.line))


class ScreenText:
    """Le texte de l'écran tel que le terminal le montre, pour qu'elle le lise (ADR 0343) : déjà masqué, sans
    séquences d'échappement, la ligne courante réécrite comme à l'écran ; les ``kept`` dernières lignes, numérotées
    depuis l'ouverture (``end`` : la ligne courante). L'écran alterné est plein écran : rien ne s'y range."""

    def __init__(self, kept: int = SCREEN_KEPT) -> None:
        self.kept = kept
        self.lines: list[str] = []
        self.dropped = 0
        self.line: list[str] = []
        self.col = 0
        self.alt = False

    @property
    def end(self) -> int:
        """Le numéro de la ligne courante, compté depuis l'ouverture."""
        return self.dropped + len(self.lines)

    @property
    def current(self) -> str:
        return "".join(self.line)

    @property
    def before(self) -> str:
        """La ligne courante jusqu'au curseur (une invite de droite, une suggestion grisée restent après lui)."""
        return "".join(self.line[:self.col])

    @property
    def after(self) -> str:
        return "".join(self.line[self.col:])

    def feed(self, text: str) -> None:
        pos = 0
        for found in _ESCAPE.finditer(text):
            self._plain(text[pos:found.start()])
            alt = _ALT.fullmatch(found.group(0))
            if alt is not None:
                self.alt = alt.group(1) == "h"
            elif found.group(2) and not self.alt:
                params, final = found.group(1) or "", found.group(2)
                if final == "J" and params in ("2", "3"):  # l'écran effacé (``clear``) : ce qui précède part
                    self.dropped += len(self.lines)
                    self.lines = []
                else:
                    self.line, self.col = _line_escape(self.line, self.col, params, final)
            pos = found.end()
        self._plain(text[pos:])

    def _plain(self, text: str) -> None:
        if self.alt:
            return
        for ch in text:
            if ch == "\n":
                self.lines.append("".join(self.line).rstrip())
                self.line, self.col = [], 0
                if len(self.lines) > self.kept:
                    over = len(self.lines) - self.kept
                    del self.lines[:over]
                    self.dropped += over
            elif ch == "\r":
                self.col = 0
            elif ch == "\x08":
                self.col = max(0, self.col - 1)
            elif ch == "\t":
                pad = 8 - self.col % 8
                for _ in range(pad):
                    self._put(" ")
            elif ch >= " " and ch != "\x7f":
                self._put(ch)

    def _put(self, ch: str) -> None:
        if self.col < len(self.line):
            self.line[self.col] = ch
        else:
            self.line.append(ch)
        self.col += 1
        if len(self.line) > LINE_MAX:
            del self.line[:-LINE_MAX]
            self.col = min(self.col, len(self.line))

    def tail(self, n: int) -> tuple[str, int]:
        """Les ``n`` dernières lignes (la ligne courante comprise, si elle n'est pas vide), et combien."""
        rows = [*self.lines, self.current] if self.current.strip() else list(self.lines)
        shown = rows[-max(1, n):] if rows else []
        return "\n".join(shown), len(shown)

    def since(self, index: int) -> list[str]:
        """Les lignes depuis celle-ci (son numéro, ``end`` au moment voulu), la ligne courante comprise ; ce qui est
        sorti du tampon est perdu."""
        return [*self.lines[max(0, index - self.dropped):], self.current]


def at_prompt(line: str) -> bool:
    """La ligne finit-elle par un signe d'invite (``PROMPT_SIGNS``), suivi d'une espace au plus ?"""
    body = line[:-1] if line.endswith(" ") else line
    return bool(body) and body[-1] in PROMPT_SIGNS


@dataclass(frozen=True, slots=True)
class Prompt:
    """L'invite du shell de la session, apprise à l'ouverture : son signe, son ``utilisateur@hôte`` s'il y est
    (``who``), sinon son premier mot (``head``)."""

    sign: str
    who: str = ""
    head: str = ""


def learn(line: str) -> Prompt | None:
    """L'invite que montre cette ligne (le texte avant le curseur) ; ``None`` : pas une invite de shell — sans signe
    d'invite au bout, ou une continuation, un interpréteur."""
    body = line.strip()
    if not at_prompt(line) or _NOT_SHELL.fullmatch(body) or body.startswith(("...", ">>>")):
        return None
    who = _WHO.search(body)
    if who is not None:
        return Prompt(body[-1], who=who.group(0))
    return Prompt(body[-1], head=re.split(r"[\s:]", body, maxsplit=1)[0])


def same_shell(prompt: Prompt | None, line: str) -> bool:
    """Cette ligne est-elle l'invite du shell de la session : la même identité (son ``utilisateur@hôte``, sinon son
    premier mot) et le même signe ? Sans invite apprise, jamais."""
    if prompt is None:
        return False
    got = learn(line)
    return got is not None and got.sign == prompt.sign and got.who == prompt.who and \
        (bool(prompt.who) or got.head == prompt.head)


def busy_why(screen: ScreenText, spotter: Spotter, typed: bool, prompt: Prompt | None) -> str:
    """Pourquoi l'invite n'est pas libre (vide : elle l'est, au silence près) : ``WHY_ALT`` un programme plein écran,
    ``WHY_TYPING`` la personne tape (une Entrée en attente, une frappe pas encore revenue à l'écran — ``typed`` —, une
    ligne commencée, même effacée depuis), ``WHY_BUSY`` une commande tourne, ou ce qui attend n'est pas le shell de la
    session (une continuation, un interpréteur, un autre compte ou un autre hôte)."""
    if screen.alt or spotter.alt:
        return WHY_ALT
    if spotter.entered or typed or spotter.prompt is not None:
        return WHY_TYPING
    if not right_side_free(screen.after):
        return WHY_BUSY
    return "" if same_shell(prompt, screen.before) else WHY_BUSY


def right_side_free(rest: str) -> bool:
    """Ce qui suit le curseur sur la ligne (``ScreenText.after``) laisse-t-il la ligne libre : rien, des blancs, ou
    une invite de droite (séparée par des blancs) ?"""
    return not rest.strip() or rest[:1].isspace()


__all__ = ["LINE_MAX", "PROMPT_QUIET_S", "PROMPT_SIGNS", "SCREEN_KEPT", "WHY_ALT", "WHY_BUSY", "WHY_TYPING", "Prompt",
           "ScreenText", "Spotter", "at_prompt", "busy_why", "learn", "right_side_free", "same_shell"]
