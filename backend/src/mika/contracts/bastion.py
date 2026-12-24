"""Contrat du bastion (ADR 0331–0334) : son tableau de droits, et les règles pures que ses lecteurs partagent — le
masque, les commandes sensibles, les références au coffre, la différence d'un fichier écrit.

- **Le tableau de droits d'une machine** : son type de ligne (``BastionRule``, dans le cadre commun de
  ``vocab.access`` : qui, par où, quand) et ce qu'elle accorde — le niveau de Mika (``ports/bastion.py::LEVELS`` :
  invisible, elle la connaît, sur ton accord, seule). Le niveau rangé sur la machine est la ligne par défaut de son
  tableau ; les tableaux réglés se rangent sous sa sorte (``RIGHTS_SORT``, ``Rights.sort``), par machine
  (``machine_resource``) ; leur calcul viendra avec son plugin (ADR 0316).
- **Le masque** (ADR 0332) : tout ce qui revient vers le modèle, vers la base du bastion et vers le journal de sa vie y
  passe. Chaque valeur connue (une valeur injectée, le secret d'un compte de la machine) est remplacée par
  ``MASK`` sous sa forme brute, encodée pour une URL, en base64 (seule, ou prise dans un flux base64 plus long), en
  hexadécimal, échappée pour du JSON ou un shell (``forms_of``) ; et les formes connues le sont aussi, sans qu'on les
  sache : un bloc de clé privée (PEM, OpenSSH, PGP), un jeton qui en a la forme (GitHub, GitLab, Slack, OpenAI,
  Stripe, Google, AWS, npm, PyPI, Hugging Face, un JWT), ce qui suit ``Bearer``, le mot de passe d'une adresse
  ``schéma://identifiant:…@``. On cherche dans le texte tel que le modèle le lira : sans séquences d'échappement ni
  caractères invisibles, et, pour une valeur connue, par-dessus les fins de ligne. ``masked`` masque un texte
  entier ; ``for_model`` le rend tel que le modèle le lit ; ``StreamMask``, un flux en morceaux — il garde la queue
  qui pourrait commencer une valeur coupée entre deux morceaux, et la rend au morceau suivant, quand le flux se tait
  (``settle``) ou quand on le vide.
- **Les commandes sensibles** (ADR 0333) : ``sensitive`` dit quelles règles une commande touche — la liste par défaut
  (``DEFAULT_SENSITIVE``), ou la liste de départ que l'opérateur a réglée sur le serveur (``start_of`` : les
  commandes par défaut qu'elle garde, ses motifs à elle), moins ce que le propriétaire a retiré, plus ses ajouts (une
  commande, un chemin). C'est un filet, pas une garantie : la vraie limite reste le compte qu'on lui donne.
- **Le réseau local** (ADR 0331) : par la route serveur, ce que le serveur laisse joindre (``LOCAL_MODES`` : réservé
  aux opérateurs, ouvert à tous les comptes, fermé à tous), réglé par l'opérateur.
- **Les références au coffre** (ADR 0332) : elle écrit ``⟦coffre:<entrée>⟧`` dans une commande ou une entrée
  standard ; ``references`` les lit, ``substitute`` les remplace au moment d'envoyer par ce qu'un résolveur donne
  (après avoir jugé son niveau sur l'entrée) et rend aussi les valeurs, pour le masque.
"""

from __future__ import annotations

import base64
import difflib
import hashlib
import json
import re
import shlex
from bisect import bisect_right
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import groupby
from typing import Annotated, Any
from urllib.parse import quote, quote_plus

from mika.contracts import identity as identity_c
from mika.contracts import presence as presence_c
from mika.kernel.events import Content, Payload, event_type
from mika.kernel.facts import FactFamily
from mika.kernel.forms import Knob
from mika.kernel.prompt import unseen_spans
from mika.kernel.translate import localized
from mika.ports.bastion import (
    ALONE,
    ASK,
    GRANT_THIRTY,
    INVISIBLE,
    KNOWS,
    LEVEL_RANK,
    LEVEL_WORDS,
    LEVELS,
    Level,
    person_key,
)
from mika.ports.vault import KEY_PATTERN
from mika.vocab.access import Rule
from mika.vocab.ownership import best_handle

OWNER = "bastion"
#: sa famille d'outils (lot B)
BUNDLE = "bastion"

# ── le tableau de droits d'une machine (ADR 0316, 0333) ─────────────────────

#: la sorte de ses tableaux de droits : celle sous laquelle ses réglages rendent le tableau réglé de chaque machine
#: (``Rights.sort``)
RIGHTS_SORT = "serveurs"
MACHINE_PREFIX = "machine:"


class BastionRule(Rule):
    """Une ligne du tableau d'une machine, dans le cadre commun (qui, par où, quand) : ce que Mika peut y faire
    (``LEVELS``)."""

    level: Annotated[Level, Knob(label="Ce qu'elle peut y faire", choices=LEVELS, advanced=False)] = INVISIBLE


#: une ligne fermée (la ligne par défaut : elle ignore que la machine existe)
CLOSED_BASTION = BastionRule()


def machine_resource(machine: int) -> str:
    """La clé du tableau d'une machine : ``machine:<id>``."""
    return f"{MACHINE_PREFIX}{int(machine)}"


def resource_of(key: str) -> int | None:
    """Le numéro de la machine d'une clé de tableau ; ``None`` si ce n'en est pas une."""
    tail = key[len(MACHINE_PREFIX):] if key.startswith(MACHINE_PREFIX) else ""
    return int(tail) if tail.isdigit() and int(tail) > 0 else None


# ── le masque (ADR 0332) ────────────────────────────────────────────────────

#: ce qui remplace un secret
MASK = "⟦masqué⟧"
#: une valeur plus courte ne se masque pas (elle mangerait la sortie entière) : elle ne part pas non plus par une
#: référence au coffre (``app/domains/bastion/hands.py``)
MASK_MIN = 4
#: une forme base64 prise dans un flux plus long : au moins tant de caractères (moins, elle se trouverait partout)
CORE_MIN = 8
#: ce qu'un flux garde au plus en attendant la suite d'un bloc de clé ouvert ; au-delà, le bloc est masqué tel quel
HOLD_MAX = 65_536
#: ce qu'un flux garde au plus d'un mot qui pourrait être le début d'un jeton
WORD_HOLD = 4_096
#: quand le flux se tait (``StreamMask.settle``), ce qui pourrait commencer une valeur connue reste retenu à partir de
#: tant de caractères ; plus court, il part (un écho de frappe ne reste pas en attente)
SETTLE_HOLD = 2
#: une ligne d'un bloc de clé fait au plus (caractères) : au-delà, ce n'en est plus une
KEY_LINE_MAX = 1_024

#: un octet encodé pour une adresse (``%2B``), que certains écrivent en minuscules
_PERCENT = re.compile(r"%[0-9A-F]{2}")
#: un bloc de clé privée, entier : PEM (``RSA``, ``EC``, ``ENCRYPTED``…), OpenSSH, PGP
_KEY_BLOCK = re.compile(r"-----BEGIN ((?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?)-----.*?-----END \1-----", re.S)
#: le début d'un bloc de clé privée, quand sa fin n'est pas (encore) là
_KEY_OPEN = re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----")
#: ce qui pourrait commencer une ligne ``-----BEGIN … PRIVATE KEY-----`` en fin de morceau
_KEY_HEAD = re.compile(r"-{1,5}(?:B(?:E(?:G(?:I(?:N(?: [A-Z0-9 ]*-{0,4})?)?)?)?)?)?\Z")
#: une ligne qui suit un bloc de clé déjà masqué jusqu'au bout et en fait encore partie : du base64, un en-tête PEM
#: (``Proc-Type: 4,ENCRYPTED``), sa fin
_KEY_LINE = re.compile(r"[A-Za-z0-9+/=]*|[A-Za-z][A-Za-z0-9-]*: .*|-----END (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----")
#: un jeton qui en a la forme
_TOKENS = re.compile(
    r"(?<![A-Za-z0-9_])(?:"
    r"gh[pousr]_[A-Za-z0-9]{30,255}"
    r"|github_pat_[A-Za-z0-9_]{20,255}"
    r"|glpat-[A-Za-z0-9_\-]{20,}"
    r"|xox[abposr]-[A-Za-z0-9\-]{10,}"
    r"|(?:AKIA|ASIA)[0-9A-Z]{16}"
    r"|sk-[A-Za-z0-9_\-]{20,}"
    r"|[rs]k_(?:live|test)_[A-Za-z0-9]{16,}"
    r"|AIza[0-9A-Za-z_\-]{35}"
    r"|npm_[A-Za-z0-9]{36}"
    r"|pypi-[A-Za-z0-9_\-]{50,}"
    r"|hf_[A-Za-z0-9]{30,}"
    r"|eyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"
    r")")
#: ce qui suit ``Bearer`` (un en-tête ``Authorization``), et le mot de passe d'une adresse ``schéma://id:…@``
_BEARER = re.compile(r"(\bBearer\s+)([A-Za-z0-9._~+/\-]{16,}=*)", re.I)
_BEARER_OPEN = re.compile(r"\bBearer\s+\Z", re.I)
_URL_PASSWORD = re.compile(r"(\b[A-Za-z][A-Za-z0-9+.\-]{0,30}://[^/\s:@]{1,200}:)([^/\s@]{1,400})(@)")
#: une séquence d'échappement d'un terminal, entière : CSI (couleurs, curseur), OSC (titre, lien) et ses pareilles
#: (DCS, SOS, PM, APC), les autres à deux caractères, le CSI d'un seul octet. Le modèle ne la lit pas : une valeur
#: coupée par une couleur (``grep --color``, l'écho coloré de fish ou de zsh) se cherche sans elle
_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]{0,1024}(?:\x07|\x1b\\)"
                     r"|\x1b[PX^_][^\x1b]{0,1024}\x1b\\|\x1b[ -/]*[0-~]|\x9b[0-?]*[ -/]*[@-~]")
#: une séquence commencée en fin de texte, dont la fin viendra avec le morceau suivant
_ESCAPE_OPEN = re.compile(r"(?:\x1b(?:\[[0-?]*[ -/]*|\][^\x07\x1b]{0,1024}\x1b?|[PX^_][^\x1b]{0,1024}\x1b?|[ -/]*)"
                          r"|\x9b[0-?]*[ -/]*)\Z")
#: ce qui sépare les lignes et les colonnes : une valeur connue se cherche aussi par-dessus (un base64 coupé à 76
#: colonnes, un hexadécimal à 60, ``fold``)
_BREAKS = re.compile(r"[\t\n]+")
#: un texte où il n'y a rien à retirer pour chercher (l'ASCII imprimable)
_PLAIN = re.compile(r"[\x20-\x7e]*")
#: ce que ``printf %q`` échappe d'une barre oblique inverse
_SHELL_SPECIAL = re.compile(r"[^A-Za-z0-9_@%+=:,./-]")


def _lowered(text: str) -> str:
    return _PERCENT.sub(lambda m: m.group(0).lower(), text)


def _b64_cores(raw: bytes) -> set[str]:
    """Les caractères base64 qui ne dépendent que de ``raw`` quand il est pris dans un flux plus long, à chacun des
    trois décalages possibles (un en-tête ``Basic`` encode « identifiant:mot de passe ») — en standard et pour une
    adresse."""
    out: set[str] = set()
    for offset in (0, 1, 2):
        encoded = base64.b64encode(b"\0" * offset + raw).decode()
        start = 4 if offset else 0
        core = encoded[start:4 * ((offset + len(raw)) // 3)]
        if len(core) >= CORE_MIN:
            out |= {core, core.replace("+", "-").replace("/", "_")}
    return out


# ── ce que le masque regarde : le texte tel que le modèle le lit ──


def _noise(text: str, *, breaks: bool) -> list[tuple[int, int]]:
    """Ce qu'on retire d'un texte avant d'y chercher : les séquences d'échappement, ce que le prompt ne montre pas
    (``kernel.prompt.visible``) et, avec ``breaks``, les fins de ligne et les tabulations — en morceaux disjoints,
    dans l'ordre."""
    spans = [m.span() for m in _ESCAPE.finditer(text)] + unseen_spans(text)
    if breaks:
        spans += [m.span() for m in _BREAKS.finditer(text)]
    spans.sort()
    out: list[tuple[int, int]] = []
    for a, b in spans:
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


class _View:
    """Un texte tel qu'on y cherche, sans son bruit (``_noise``) : ``text``, et où chacun de ses caractères est dans
    l'original (par morceaux contigus)."""

    __slots__ = ("_at", "_raw", "size", "text")

    def __init__(self, raw: str, *, breaks: bool) -> None:
        parts: list[str] = []
        self._at: list[int] = []
        self._raw: list[int] = []
        last = n = 0
        for a, b in [*_noise(raw, breaks=breaks), (len(raw), len(raw))]:
            if a > last:
                parts.append(raw[last:a])
                self._at.append(n)
                self._raw.append(last)
                n += a - last
            last = max(last, b)
        self.text = "".join(parts)
        self.size = len(raw)

    def raw(self, i: int) -> int:
        """Où est le ``i``-ième caractère vu dans l'original ; au-delà du dernier, la fin de l'original."""
        if i >= len(self.text):
            return self.size
        k = bisect_right(self._at, i) - 1
        return self._raw[k] + i - self._at[k]

    def span(self, a: int, b: int) -> tuple[int, int]:
        """Un morceau vu, dans l'original : de son premier caractère à la fin de son dernier."""
        return self.raw(a), self.raw(b - 1) + 1

    def index(self, r: int) -> int:
        """Combien de caractères vus précèdent la position ``r`` de l'original."""
        k = bisect_right(self._raw, r) - 1
        if k < 0:
            return 0
        end = self._at[k + 1] if k + 1 < len(self._at) else len(self.text)
        return min(self._at[k] + r - self._raw[k], end)


def _flat(text: str) -> str:
    """Un texte sans son bruit ni ses fins de ligne (ce en quoi une forme se cherche)."""
    return text if _PLAIN.fullmatch(text) else _View(text, breaks=True).text


def for_model(text: str, forms: Sequence[str] = ()) -> str:
    """Ce que le modèle lira d'un texte venu d'une machine : masqué (``masked``), puis tel que le prompt le montre —
    sans séquences d'échappement ni caractères invisibles. Le masque a cherché dans ce texte-là : ce qui reste ne
    reforme pas un secret (un fichier en UTF-16, des caractères sans largeur, une couleur glissés dans une valeur)."""
    return _View(masked(text, forms), breaks=False).text if text else text


# ── les formes d'une valeur, et ce qui les cherche ──


def _variants(value: str) -> set[str]:
    raw = value.encode("utf-8", "surrogatepass")
    b64, u64 = base64.b64encode(raw).decode(), base64.urlsafe_b64encode(raw).decode()
    urls = {quote(value, safe=""), quote(value), quote_plus(value)}
    jsons = {json.dumps(value)[1:-1], json.dumps(value, ensure_ascii=False)[1:-1]}
    go = {j.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e") for j in jsons}
    php = {j.replace("/", "\\/") for j in jsons}
    shell = {value.replace("'", "'\\''"), value.replace("'", "'\"'\"'"), _SHELL_SPECIAL.sub(r"\\\g<0>", value)}
    wide = {value.encode(code, "surrogatepass").decode("utf-8", "replace") for code in ("utf-16-le", "utf-16-be")}
    return {value, value.strip(), *urls, *(_lowered(u) for u in urls), b64, b64.rstrip("="), u64, u64.rstrip("="),
            *_b64_cores(raw), raw.hex(), raw.hex().upper(), *jsons, *go, *php, *shell, *wide}


def forms_of(values: Iterable[str]) -> tuple[str, ...]:
    """Les formes sous lesquelles chaque valeur peut revenir : brute (et sans ses blancs autour) ; encodée pour une
    adresse (trois façons, en majuscules et en minuscules) ; en base64 (standard ou pour une adresse, avec ou sans
    ``=``, et ce qui en reste pris dans un flux plus long) ; en hexadécimal (minuscules, majuscules) ; échappée pour du
    JSON (aussi à la façon de Go et de PHP) ; citée pour un shell (``'\\''``, ``printf %q``) ; lue en UTF-16 comme de
    l'UTF-8. Chacune telle qu'on la cherche (sans séquences d'échappement, caractères invisibles ni fins de ligne :
    ``_flat``), les plus longues d'abord ; une valeur de moins de ``MASK_MIN`` caractères n'en a aucune. Ce n'est pas
    une garantie contre une valeur qu'on transformerait exprès (à l'envers, coupée, comptée) : c'est un filet."""
    forms: set[str] = set()
    for value in values:
        if value and len(value) >= MASK_MIN:
            forms |= {_flat(f) for f in _variants(value)}
    return tuple(sorted((f for f in forms if len(f) >= MASK_MIN), key=lambda f: (-len(f), f)))


def _common(a: str, b: str) -> int:
    """La longueur du début commun de deux textes."""
    lo, hi = 0, min(len(a), len(b))
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if a.startswith(b[:mid]):
            lo = mid
        else:
            hi = mid - 1
    return lo


def _tree_of(words: list[str]) -> tuple[dict[str, tuple[str, Any]], str]:
    """L'arbre des débuts communs de ``words`` (triés, distincts, non vides : chaque arête porte un morceau de texte,
    et ``None`` au bout d'un mot sans suite), et l'expression qui les reconnaît — le plus long d'abord à chaque
    embranchement, en une passe sur le texte quel que soit leur nombre."""
    node: dict[str, tuple[str, Any]] = {}
    alts: list[str] = []
    for first, grouped in groupby(words, key=lambda w: w[0]):
        group = list(grouped)
        size = _common(group[0], group[-1])
        label, tails = group[0][:size], [w[size:] for w in group]
        ends = tails[0] == ""
        rest = tails[1:] if ends else tails
        child, inner = _tree_of(rest) if rest else (None, "")
        node[first] = (label, child)
        alts.append(re.escape(label) + (f"(?:{inner}){'?' if ends else ''}" if rest else ""))
    return node, "|".join(alts)


def _begins(node: dict[str, tuple[str, Any]] | None, text: str, i: int) -> bool:
    """``text[i:]`` commence-t-il un des mots de l'arbre (ou en est-il un) ?"""
    while i < len(text):
        edge = node.get(text[i]) if node is not None else None
        if edge is None:
            return False
        label, child = edge
        if len(text) - i <= len(label):
            return label.startswith(text[i:])
        if not text.startswith(label, i):
            return False
        i, node = i + len(label), child
    return True


class _Finder:
    """Les formes d'un masque, prêtes : ``spans`` les trouve toutes dans un texte (même chevauchées), ``head`` dit ce
    qui, à la fin d'un texte, pourrait en commencer une. Un arbre trop profond pour l'expression : chaque forme se
    cherche à son tour."""

    def __init__(self, forms: tuple[str, ...]) -> None:
        words = sorted(set(forms))
        self.forms = forms
        self.longest = max(map(len, words), default=0)
        self._tree: dict[str, tuple[str, Any]] | None = None
        self._search: Callable[..., re.Match[str] | None] | None = None
        try:
            self._tree, pattern = _tree_of(words)
            self._search = re.compile(pattern).search if words else None
        except (RecursionError, re.error, OverflowError):
            self._tree, self._search = None, None

    def spans(self, text: str) -> list[tuple[int, int]]:
        out: list[tuple[int, int]] = []
        if not self.forms or not text:
            return out
        if self._search is None:
            for form in self.forms:
                at = text.find(form)
                while at >= 0:
                    out.append((at, at + len(form)))
                    at = text.find(form, at + 1)
            return out
        found = self._search(text)
        while found is not None:
            out.append(found.span())
            found = self._search(text, found.start() + 1)
        return out

    def head(self, text: str) -> int:
        """La plus longue fin de ``text`` qui commence une forme (ou en est une)."""
        for i in range(max(0, len(text) - self.longest), len(text)):
            if self._tree is not None and _begins(self._tree, text, i):
                return len(text) - i
            if self._tree is None and any(f.startswith(text[i:]) for f in self.forms):
                return len(text) - i
        return 0


@lru_cache(maxsize=16)
def _finder(forms: tuple[str, ...]) -> _Finder:
    """Un jeu de formes, prêt une fois pour toutes ses recherches (un acte, une session, son enregistrement)."""
    return _Finder(forms)


# ── masquer ──


def _open_block(text: str) -> int | None:
    """Le début du premier bloc de clé privée ouvert dont la fin n'est pas (encore) là."""
    for opened in _KEY_OPEN.finditer(text):
        if not _KEY_BLOCK.match(text, opened.start()):
            return opened.start()
    return None


def _shape_spans(text: str, *, to_end: bool) -> list[tuple[int, int]]:
    """Les formes connues, sans qu'on les sache : un bloc de clé (ouvert, jusqu'au bout avec ``to_end``), un jeton, ce
    qui suit ``Bearer``, le mot de passe d'une adresse."""
    spans = [m.span() for m in _KEY_BLOCK.finditer(text)]
    opened = _open_block(text) if to_end else None
    if opened is not None:
        spans.append((opened, len(text)))
    spans += [m.span() for m in _TOKENS.finditer(text)]
    spans += [m.span(2) for m in _BEARER.finditer(text)]
    spans += [m.span(2) for m in _URL_PASSWORD.finditer(text)]
    return spans


def _merged(spans: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for a, b in sorted(spans):
        if out and a < out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _spans(text: str, finder: _Finder | None, *, to_end: bool) -> list[tuple[int, int]]:
    """Ce qu'il faut masquer dans ``text`` (dans l'original) : les formes connues, cherchées dans le texte tel que le
    modèle le lit ; chaque forme donnée, cherchée aussi par-dessus les fins de ligne."""
    seen = _View(text, breaks=False)
    out = [seen.span(a, b) for a, b in _shape_spans(seen.text, to_end=to_end)]
    if finder is not None and finder.forms:
        flat = _View(text, breaks=True)
        out += [flat.span(a, b) for a, b in finder.spans(flat.text)]
    return _merged(out)


def _render(text: str, spans: Sequence[tuple[int, int]]) -> str:
    """``text``, chaque morceau de ``spans`` remplacé par ``MASK`` ; les séquences d'échappement qu'il portait restent
    (un terminal garde ses couleurs)."""
    if not spans:
        return text
    out: list[str] = []
    last = 0
    for a, b in spans:
        out += [text[last:a], MASK, *(m.group() for m in _ESCAPE.finditer(text, a, b))]
        last = b
    out.append(text[last:])
    return "".join(out)


def masked(text: str, forms: Sequence[str] = ()) -> str:
    """Un texte entier, masqué : chaque forme donnée (``forms_of``), puis les formes connues — un bloc de clé privée
    dont la fin manque est masqué jusqu'au bout du texte. On cherche dans le texte tel que le modèle le lit : une
    valeur entrecoupée de séquences d'échappement, de caractères invisibles ou de fins de ligne est masquée aussi."""
    if not text:
        return text
    return _render(text, _spans(text, _finder(tuple(forms)) if forms else None, to_end=True))


def _word_back(text: str, at: int) -> int:
    """Le début du mot qui finit en ``at`` (au plus ``WORD_HOLD`` caractères en arrière) ; ``at`` sans mot."""
    i, stop = at, max(0, at - WORD_HOLD)
    while i > stop and not text[i - 1].isspace():
        i -= 1
    return i


def _word_start(text: str, cut: int) -> int:
    """``cut`` ramené au début du mot qu'il coupe (un jeton, une adresse ne se coupent pas)."""
    if 0 < cut < len(text) and not text[cut].isspace():
        return _word_back(text, cut)
    return cut


class StreamMask:
    """Le masque d'un flux qui arrive en morceaux (la sortie d'une commande, l'écran d'un terminal). ``feed`` rend ce
    qui peut partir de chaque morceau, masqué ; il garde, tel quel, ce qui pourrait commencer une valeur, un jeton, un
    bloc de clé, une séquence d'échappement (la fin du texte), et le rend avec le morceau suivant — rien de ce qui part
    ne coupe une forme, un mot ou un bloc. Quand le flux se tait un instant (un terminal : une invite, un écho),
    ``settle`` rend ce qui peut partir sans attendre — tout, sauf ce qui pourrait encore commencer une valeur connue
    (``SETTLE_HOLD`` caractères au moins), un bloc de clé ouvert, ``Bearer`` ; ``holding`` dit s'il reste quelque
    chose, que ``flush`` rend, masqué, à la fin ou après un plus long silence. Un bloc de clé masqué jusqu'au bout
    d'un morceau reste suivi : ses lignes qui arrivent ensuite (du base64, sa fin) sont masquées aussi."""

    def __init__(self, values: Iterable[str] = ()) -> None:
        self._values: set[str] = set()
        self._forms: tuple[str, ...] = ()
        self._finder: _Finder | None = None
        self._held = ""
        self._block = False
        self.add(values)

    def add(self, values: Iterable[str]) -> None:
        """Des valeurs de plus à masquer (une valeur injectée en cours de session)."""
        fresh = {v for v in values if v and len(v) >= MASK_MIN} - self._values
        if fresh:
            self._values |= fresh
            self._forms = forms_of(self._values)
            self._finder = _finder(self._forms) if self._forms else None

    @property
    def forms(self) -> tuple[str, ...]:
        return self._forms

    @property
    def holding(self) -> bool:
        """Il reste quelque chose de retenu (``settle`` l'a gardé)."""
        return bool(self._held)

    def _keep(self, text: str, *, settle: bool) -> list[tuple[int, int]]:
        """Ce qu'une coupe ne doit pas traverser : chaque forme trouvée, chaque bloc fini, chaque jeton (dans
        l'original)."""
        seen = _View(text, breaks=False)
        out = [seen.span(a, b) for a, b in _shape_spans(seen.text, to_end=False)]
        if self._finder is not None:
            flat = _View(text, breaks=True)
            out += [flat.span(a, b) for a, b in self._finder.spans(flat.text)]
        return out

    def _cut(self, text: str, *, settle: bool = False) -> int:
        """Où couper ``text`` : avant ce qui pourrait commencer une forme, un bloc ouvert, ``Bearer``, une séquence
        d'échappement, le dernier mot (sauf quand le flux se tait) — puis jamais au milieu d'un mot (de même), d'un
        bloc fini, d'une forme entière, d'un jeton."""
        seen, flat = _View(text, breaks=False), _View(text, breaks=True)
        cut = len(text)
        if self._finder is not None:
            head = self._finder.head(flat.text)
            if head >= (SETTLE_HOLD if settle else 1):
                cut = flat.raw(len(flat.text) - head)
        opened = _open_block(seen.text)
        if opened is not None:
            cut = min(cut, seen.raw(opened))
        for pattern in (_KEY_HEAD, _BEARER_OPEN):
            found = pattern.search(seen.text)
            if found:
                cut = min(cut, seen.raw(found.start()))
        tail = _ESCAPE_OPEN.search(text)
        if tail is not None and tail.start() < len(text):
            cut = min(cut, tail.start())
        if not settle:  # le dernier mot : il pourrait commencer un jeton
            cut = min(cut, seen.raw(_word_back(seen.text, len(seen.text))))
        keep = self._keep(text, settle=settle)
        while True:
            before = cut
            at = seen.index(cut)
            if not settle:
                cut = min(cut, seen.raw(_word_start(seen.text, at)))
            bearer = _BEARER_OPEN.search(seen.text, 0, seen.index(cut))
            if bearer:
                cut = min(cut, seen.raw(bearer.start()))
            for a, b in keep:
                if a < cut < b:
                    cut = a
            if cut == before:
                return cut

    def _shown(self, text: str, *, to_end: bool) -> str:
        return _render(text, _spans(text, self._finder, to_end=to_end)) if text else ""

    def _through(self, text: str, *, final: bool) -> tuple[str, str]:
        """Dans un bloc de clé déjà masqué jusqu'au bout : ses lignes suivantes (du base64, un en-tête PEM, sa fin)
        partent masquées ; la première ligne qui n'en est pas en sort (une invite). Une ligne pas encore finie reste
        retenue, si elle peut encore en être une."""
        i, eaten = 0, ""
        while i < len(text):
            end = text.find("\n", i)
            stop = end + 1 if end >= 0 else len(text)
            line = _flat(text[i:stop])
            keyish = len(line) <= KEY_LINE_MAX and bool(_KEY_LINE.fullmatch(line))
            if end < 0 and not final and keyish:
                return (MASK if eaten.strip() else eaten), text[i:]
            if not keyish:
                self._block = False
                break
            eaten, i = text[:stop], stop
            if line.startswith("-----END"):
                self._block = False
                break
        else:
            self._block = self._block and not final
        if not eaten.strip():
            return eaten, text[i:]
        brk = "\r\n" if eaten.endswith("\r\n") else "\n" if eaten.endswith("\n") else ""
        return MASK + brk, text[i:]

    def feed(self, chunk: str) -> str:
        text = self._held + chunk
        before = ""
        if self._block:
            before, text = self._through(text, final=False)
            if self._block:
                self._held = text
                return before
        cut = self._cut(text)
        out, self._held = text[:cut], text[cut:]
        shown = self._shown(out, to_end=False)
        if len(self._held) > HOLD_MAX:  # un bloc ouvert trop long pour être une clé qu'on attend : masqué tel quel
            shown, self._held, self._block = shown + MASK, "", True
        return before + shown

    def settle(self) -> str:
        """Le flux se tait un instant : ce qui peut partir sans attendre (voir la classe)."""
        text, before = self._held, ""
        if self._block and text:
            before, text = self._through(text, final=False)
            if self._block:
                self._held = text
                return before
        cut = self._cut(text, settle=True) if text else 0
        out, self._held = text[:cut], text[cut:]
        return before + self._shown(out, to_end=False)

    def flush(self) -> str:
        text, self._held = self._held, ""
        before = ""
        if self._block and text:
            before, text = self._through(text, final=True)
        if text and _open_block(_View(text, breaks=False).text) is not None:
            self._block = True  # masqué jusqu'au bout : ce qui suivra du bloc le sera aussi
        return before + self._shown(text, to_end=True)


# ── les commandes sensibles (ADR 0333) ──────────────────────────────────────


@dataclass(frozen=True, slots=True)
class SensitiveDefault:
    """Une commande sensible de la liste par défaut : sa clé (ce qu'une machine en retire), comment elle s'écrit,
    ce qu'elle fait."""

    key: str
    label: str
    why: str


#: la liste par défaut, dans l'ordre des écrans (Paramètres › Serveurs)
DEFAULT_SENSITIVE = (
    SensitiveDefault("rm-rf", "rm -rf", "efface sans retour"),
    SensitiveDefault("mkfs", "mkfs", "formate un disque"),
    SensitiveDefault("dd", "dd of=/dev/…", "écrit sur un disque brut"),
    SensitiveDefault("shutdown", "shutdown", "éteint la machine"),
    SensitiveDefault("reboot", "reboot", "redémarre la machine"),
    SensitiveDefault("poweroff", "poweroff", "éteint la machine"),
    SensitiveDefault("iptables-flush", "iptables -F", "vide le pare-feu"),
    SensitiveDefault("nft-flush", "nft flush ruleset", "vide le pare-feu"),
    SensitiveDefault("drop-database", "DROP DATABASE", "supprime une base"),
    SensitiveDefault("git-push-force", "git push --force", "réécrit l'histoire d'un dépôt"),
)
SENSITIVE_KEYS = tuple(d.key for d in DEFAULT_SENSITIVE)
#: la liste de départ du serveur, telle que ses réglages la rangent par défaut : un motif par ligne
DEFAULT_START = tuple(d.label for d in DEFAULT_SENSITIVE)
#: ce qu'une liste de départ garde au plus : des lignes, et leur longueur
START_MAX, START_LINE_MAX = 100, 200


@dataclass(frozen=True, slots=True)
class StartList:
    """La liste de départ du serveur, lue (``start_of``) : les commandes de la liste par défaut qu'elle n'a plus
    (``off``, leurs clés), et les motifs qu'elle ajoute (``extra``, lus comme l'ajout d'une machine)."""

    off: frozenset[str] = frozenset()
    extra: tuple[str, ...] = ()

    def entries(self) -> list[tuple[str, str, str]]:
        """Ce qu'elle contient, dans l'ordre des écrans : (clé, comment elle s'écrit, ce qu'elle fait) — une
        commande par défaut par sa clé, un motif à elle par lui-même."""
        return [(d.key, d.label, d.why) for d in DEFAULT_SENSITIVE if d.key not in self.off] + \
               [(x, x, "") for x in self.extra]


def _start_key(line: str) -> str:
    """La commande par défaut qu'une ligne nomme (son libellé, sans « … », ou sa clé), en minuscules ; vide : aucune."""
    said = " ".join(line.split()).rstrip("…").strip().casefold()
    for d in DEFAULT_SENSITIVE:
        if said in (d.key, d.label.rstrip("…").strip().casefold()):
            return d.key
    return ""


def start_of(lines: Iterable[str] | None) -> StartList:
    """La liste de départ réglée sur le serveur (un motif par ligne), lue contre la liste par défaut : une ligne qui
    en nomme une commande (son libellé ou sa clé) la garde, avec sa lecture mot à mot ; une commande par défaut
    absente ne vaut plus pour aucune machine ; une autre ligne est un motif ajouté à toutes. ``None`` : la liste par
    défaut, telle quelle."""
    if lines is None:
        return StartList()
    kept: set[str] = set()
    extra: list[str] = []
    for raw in lines:
        line = " ".join(str(raw or "").split())
        if not line:
            continue
        key = _start_key(line)
        if key:
            kept.add(key)
        elif line not in extra:
            extra.append(line)
    return StartList(frozenset(k for k in SENSITIVE_KEYS if k not in kept), tuple(extra))


#: ce que la route serveur laisse joindre du réseau local (ADR 0331) : réservé aux opérateurs (et aux machines qu'un
#: opérateur a ouvertes), ouvert à tous les comptes (le serveur lui-même restant aux opérateurs), fermé à tous
LOCAL_OPERATORS, LOCAL_EVERYONE, LOCAL_CLOSED = "operateurs", "tous", "ferme"
LOCAL_MODES = ((LOCAL_OPERATORS, "Réservée aux opérateurs"), (LOCAL_EVERYONE, "Ouverte à tous les comptes"),
               (LOCAL_CLOSED, "Fermée à tous"))
#: ce qu'une connexion par la route serveur peut joindre du réseau local : rien, les adresses privées sans le serveur
#: lui-même, ou tout (le serveur compris)
REACH_NONE, REACH_PRIVATE, REACH_ALL = "", "prive", "tout"


def local_reach(mode: str, *, opened: bool, operator: bool) -> str:
    """Ce que la route serveur laisse joindre du réseau local, selon le réglage du serveur (``mode``), une machine
    qu'un opérateur a ouverte (``opened``) et un opérateur derrière (qui se connecte, ou le propriétaire) : fermé,
    rien ; une machine ouverte ou un opérateur, tout ; ouvert à tous, les adresses privées, sans le serveur lui-même."""
    if mode == LOCAL_CLOSED:
        return REACH_NONE
    if opened or operator:
        return REACH_ALL
    return REACH_PRIVATE if mode == LOCAL_EVERYONE else REACH_NONE

#: ce qui sépare deux commandes simples
_SEPARATORS = frozenset({";", ";;", "&", "&&", "|", "||", "|&", "(", ")", "$"})
#: ce qui en lance une autre : leurs options sont sautées, la commande qui suit est lue
_WRAPPERS = frozenset({"sudo", "doas", "env", "nohup", "nice", "ionice", "time", "timeout", "exec", "command",
                       "builtin", "stdbuf", "xargs", "watch", "setsid", "unbuffer", "chrt", "taskset", "flock",
                       "busybox"})
#: leurs options qui prennent une valeur (le mot suivant)
_WITH_VALUE = {"sudo": {"-u", "-g", "-h", "-p", "-C", "-D", "-r", "-t", "-U", "-R", "-T"},
               "doas": {"-u", "-C"}, "env": {"-u", "-C", "-S"}, "nice": {"-n"}, "ionice": {"-c", "-n", "-p"},
               "timeout": {"-s", "-k"}, "xargs": {"-I", "-n", "-P", "-L", "-d", "-E", "-s", "-a"},
               "watch": {"-n", "-d"}, "flock": {"-w", "-E"},
               "ssh": {"-b", "-c", "-D", "-E", "-e", "-F", "-I", "-i", "-J", "-L", "-l", "-m", "-O", "-o", "-p", "-Q",
                       "-R", "-S", "-W", "-w", "-B"},
               "systemctl": {"-H", "-M", "-t", "-s", "-p", "-P", "-n", "-o", "--host", "--machine", "--type",
                             "--signal", "--property", "--lines", "--output", "--root", "--job-mode", "--when"},
               "telinit": {"-t", "-e"}, "init": {"-t", "-e"}}
#: celles qui prennent un premier argument qui n'est pas la commande
_FIRST_ARG = {"timeout": 1, "chrt": 1, "taskset": 1, "flock": 1}
_SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh", "mksh", "ash", "fish"})
#: ce qui lit du code sur son entrée standard quand on ne lui en donne pas autrement (ses options qui le donnent)
_READERS = {"python": {"-c", "-m"}, "perl": {"-e", "-E"}, "ruby": {"-e"}, "node": {"-e", "-p", "--eval", "--print"},
            "php": {"-r", "-f"}, "lua": {"-e"}, "mysql": {"-e", "--execute"}, "mariadb": {"-e", "--execute"},
            "psql": {"-c", "--command", "-f", "--file"}, "sqlite3": set(), "osascript": {"-e"}}
_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
#: un disque brut, où l'on n'écrit pas par une redirection ou par ``dd`` sans le savoir
_DISK = re.compile(r"/dev/(?:sd|hd|vd|xvd|nvme|mmcblk|md|dm-|disk/|mapper/|loop|sr)")
_HARMLESS_DEV = re.compile(r"/dev/(?:null|zero|full|stdout|stderr|stdin|tty|fd/|pts/|u?random)")
_DROP = re.compile(r"\bDROP\s+(?:DATABASE|SCHEMA)\b", re.I)
#: ce qui redémarre ou arrête le noyau d'un mot (``echo b > /proc/sysrq-trigger``)
_SYSRQ = re.compile(r"/proc/sysrq-trigger\b")


def _lex(text: str) -> list[str]:
    flat = text.replace("`", " ; ").replace("\n", " ; ")
    lexer = shlex.shlex(flat, posix=True, punctuation_chars=";&|()<>")
    lexer.whitespace_split = True
    try:
        return list(lexer)
    except ValueError:  # des guillemets qui ne se ferment pas : lue mot à mot
        return flat.split()


def _base(word: str) -> str:
    return word.rsplit("/", 1)[-1]


def _family(name: str) -> str:
    """Le nom d'un programme sans sa version (``python3.12`` : ``python``)."""
    return name.rstrip("0123456789.") or name


def _options(words: Sequence[str], takes: Iterable[str] = ()) -> tuple[list[str], list[str]]:
    """Ses options (jusqu'au premier argument, ou ``--``) et ses arguments ; une option de ``takes`` emporte le mot
    suivant (``-u root``), une option longue sa valeur après ``=``."""
    takes = set(takes)
    i = 0
    while i < len(words) and words[i].startswith("-") and len(words[i]) > 1:
        if words[i] == "--":
            return list(words[:i]), list(words[i + 1:])
        i += 2 if words[i] in takes else 1
    return list(words[:i]), list(words[i:])


def _simple(text: str) -> Iterator[list[str]]:
    """Les commandes simples d'un texte de shell, telles qu'écrites (enveloppes comprises)."""
    current: list[str] = []
    for token in [*_lex(text), ";"]:
        if token not in _SEPARATORS:
            current.append(token)
        elif current:
            yield current
            current = []


def _unwrapped(words: list[str]) -> list[str]:
    """La commande sous ses enveloppes (``sudo -u x``, ``env A=1``, ``timeout 5``, ``nohup``, ``busybox``…) et ses
    affectations."""
    i = 0
    while i < len(words):
        if _ASSIGNMENT.match(words[i]):
            i += 1
            continue
        name = _base(words[i])
        if name not in _WRAPPERS:
            break
        i += 1
        takes, first = _WITH_VALUE.get(name, set()), _FIRST_ARG.get(name, 0)
        while i < len(words) and (words[i].startswith("-") or _ASSIGNMENT.match(words[i])):
            i += 2 if words[i] in takes else 1
        i += first
    return words[i:]


def _script_of(words: Sequence[str]) -> str | None:
    """Le texte de shell qu'une commande lance elle-même : ``sh -c`` (et ``-lc``, ``-ec``…), ``su -c``, ``eval``,
    ``ssh hôte commande``."""
    name, args = _base(words[0]), list(words[1:])
    if name in _SHELLS or name == "su":
        for k, word in enumerate(args):
            if word.startswith("--command="):
                return word.split("=", 1)[1]
            bundle = word.startswith("-") and not word.startswith("--") and "c" in word[1:]
            if (bundle or word == "--command") and k + 1 < len(args):
                if name == "su":
                    return args[k + 1]
                rest = _options(args[k + 1:])[1]
                return rest[0] if rest else None
        return None
    if name == "eval":
        return " ".join(args) or None
    if name == "ssh":
        rest = _options(args, _WITH_VALUE["ssh"])[1]
        return " ".join(rest[1:]) or None
    return None


def _commands(text: str, depth: int = 0) -> Iterator[list[str]]:
    """Les commandes simples d'un texte de shell, sous leurs enveloppes ; ce qu'elles lancent elles-mêmes (``sh -c``,
    ``bash -lc``, ``su -c``, ``eval``, ``ssh hôte …``, ``find -exec``) est lu aussi."""
    for raw in _simple(text):
        words = _unwrapped(raw)
        if not words:
            continue
        yield words
        if depth >= 3:
            continue
        script = _script_of(words)
        if script:
            yield from _commands(script, depth + 1)
        if _base(words[0]) == "find":
            for at, word in enumerate(words):
                if word in ("-exec", "-execdir", "-ok", "-okdir"):
                    tail = words[at + 1:]
                    end = next((k for k, w in enumerate(tail) if w in (";", "+")), len(tail))
                    sub = _unwrapped(tail[:end])
                    if sub:
                        yield sub


def reads_code(command: str) -> bool:
    """Cette commande lit-elle du code sur son entrée standard ? Un shell sans ``-c`` (ou avec ``-s``), ``su`` sans
    ``-c``, ``sudo -s`` ou ``-i`` sans commande, un interpréteur ou un client SQL sans programme donné autrement,
    ``ssh`` sans commande. Ce qu'on lui envoie y est alors jugé comme une commande (ADR 0333), et une référence au
    coffre n'y va pas (ADR 0332) : sa valeur y serait lue comme du code."""
    for raw in _simple(command):
        lead = _base(raw[0]) if raw else ""
        if lead in ("sudo", "doas") and not _unwrapped(raw):
            flags = {w for w in raw[1:] if w.startswith("-")}
            if flags & {"-s", "-i", "--shell", "--login"} or lead == "doas":
                return True
        words = _unwrapped(raw)
        if not words:
            continue
        name, args = _base(words[0]), words[1:]
        opts, rest = _options(args)
        if name in _SHELLS:
            short = {c for o in opts if not o.startswith("--") for c in o[1:]}
            if "s" in short or ("c" not in short and "--command" not in opts and not rest):
                return True
        elif name == "su":
            if _script_of(words) is None:
                return True
        elif name == "ssh":
            if _script_of(words) is None:
                return True
        elif _family(name) in _READERS:
            gives = _READERS[_family(name)]
            given = any(o in gives or o.split("=", 1)[0] in gives for o in opts) or \
                any(w in gives for w in args)
            if not given and (not rest or rest[0] == "-" or (_family(name) == "sqlite3" and len(rest) < 2)):
                return True
    return False


def _flags(words: Sequence[str]) -> tuple[set[str], set[str]]:
    """Ses options courtes (lettre par lettre) et longues, jusqu'à ``--``."""
    short: set[str] = set()
    long: set[str] = set()
    for word in words:
        if word == "--":
            break
        if word.startswith("--"):
            long.add(word.split("=", 1)[0])
        elif word.startswith("-") and len(word) > 1:
            short |= set(word[1:])
    return short, long


def _verb(name: str, args: Sequence[str]) -> str:
    """Le premier argument qui n'est pas une option (le verbe de ``systemctl``, le niveau d'``init``)."""
    rest = _options(args, _WITH_VALUE.get(name, ()))[1]
    return rest[0] if rest else ""


def _rules(words: list[str]) -> set[str]:
    name, args = _base(words[0]), words[1:]
    found: set[str] = set()
    short, long = _flags(args)
    if name == "rm" and (short & {"r", "R"} or "--recursive" in long) and ("f" in short or "--force" in long):
        found.add("rm-rf")
    if name.startswith("mkfs") or name in ("mke2fs", "wipefs"):
        found.add("mkfs")
    if name == "dd" and any(a.startswith("of=/dev/") and not _HARMLESS_DEV.match(a[3:]) for a in args):
        found.add("dd")
    if any(w in (">", ">>") and k + 1 < len(words) and _DISK.match(words[k + 1]) for k, w in enumerate(words)):
        found.add("dd")
    systemctl = _verb(name, args) if name == "systemctl" else ""
    runlevel = _verb(name, args) if name in ("init", "telinit") else ""
    if name in ("shutdown", "halt") or systemctl == "halt" or runlevel == "0":
        found.add("shutdown")
    if name == "reboot" or systemctl in ("reboot", "kexec", "soft-reboot") or runlevel == "6" or \
            (name == "shutdown" and ("r" in short or "--reboot" in long)):
        found.add("reboot")
    if name == "poweroff" or systemctl == "poweroff":
        found.add("poweroff")
    if name.startswith(("iptables", "ip6tables")) and ("-F" in args or "--flush" in long):
        found.add("iptables-flush")
    if name == "nft" and "flush" in args and "ruleset" in args[args.index("flush"):]:
        found.add("nft-flush")
    if name == "dropdb":
        found.add("drop-database")
    if name == "git" and "push" in args:
        after = args[args.index("push") + 1:]
        push_short, push_long = _flags(after)
        if "f" in push_short or push_long & {"--force", "--force-with-lease", "--force-if-includes"} or \
                any(a.startswith("+") for a in after):
            found.add("git-push-force")
    return found


def _path_hit(text: str, path: str) -> bool:
    path = path.rstrip("/") or "/"
    return bool(re.search(r"(?<![\w.\-])" + re.escape(path) + r"(?=$|[/\s'\"`;|&()<>])", text))


def _subsequence(pattern: Sequence[str], words: Sequence[str]) -> bool:
    if not pattern or not words or _base(words[0]) != pattern[0]:
        return False
    rest = iter(words[1:])
    return all(any(w == p for w in rest) for p in pattern[1:])


def _added_hit(command: str, pattern: str, simple: list[list[str]]) -> bool:
    words = _lex(pattern)
    if not words:
        return False
    if len(words) == 1 and words[0].startswith("/"):
        return _path_hit(command, words[0])
    if any(_subsequence(words, w) for w in simple):
        return True
    return " ".join(pattern.split()).casefold() in " ".join(command.split()).casefold()


def sensitive(command: str, *, added: Iterable[str] = (), removed: Iterable[str] = (),
              start: StartList | None = None, stdin: str = "") -> tuple[str, ...]:
    """Les règles qu'une commande touche : les clés de la liste par défaut (``DEFAULT_SENSITIVE``) — moins celles que
    la liste de départ du serveur n'a plus (``start``) et celles que la machine retire (``removed``) —, puis les motifs
    de la liste de départ et ceux que la machine ajoute (``added`` : une commande, lue mot à mot dans l'ordre — « git
    push --force » touche « git push origin main --force » —, ou un chemin, qui touche tout ce qui le nomme), moins
    ceux qu'elle retire. Ce qu'elle lance elle-même est lu aussi (``sh -c``, ``bash -lc``, ``ssh hôte …``, ``eval``),
    et son entrée standard (``stdin``) quand elle y lit du code (``reads_code`` : ``sh``, ``python``, ``ssh hôte``…).
    Vide : la commande n'est pas sensible. Une référence au coffre n'y change rien."""
    texts = [command, stdin] if stdin and reads_code(command) else [command]
    simple = [words for text in texts for words in _commands(text)]
    hits: set[str] = set()
    for words in simple:
        hits |= _rules(words)
    joined = "\n".join(texts)
    if _DROP.search(joined):
        hits.add("drop-database")
    if _SYSRQ.search(joined):
        hits.add("reboot")
    gone = set(removed)
    if start is not None:
        added = [*(x for x in start.extra if x not in gone), *added]
        gone |= start.off
    out = [k for k in SENSITIVE_KEYS if k in hits and k not in gone]
    out += [p for p in dict.fromkeys(a.strip() for a in added if a and a.strip())
            if any(_added_hit(text, p, simple) for text in texts)]
    return tuple(out)


#: la règle d'une commande tapée qui rappelle l'historique du shell (ADR 0343) : ce qui s'exécuterait ne se lit pas
#: dans son texte (``!!``, ``^a^b``, ``fc -s``) ; elle compte comme une règle sensible touchée, et garde sa carte
HISTORY_RULE = "historique-du-shell"
#: les commandes qui relancent l'historique (``r`` : celle de zsh)
_HISTORY_WORDS = frozenset({"fc", "r", "history"})


def recalls_history(command: str) -> bool:
    """Taper cette ligne dans un shell interactif rappellerait-il son historique : un ``!`` hors de guillemets
    simples (l'expansion d'historique de bash et de zsh, même échappé : on ne parie pas sur ses réglages), sauf suivi
    d'un blanc, de ``=``, de ``(`` ou de la fin de la ligne (aucun des deux ne l'y développe : ``if ! grep``,
    ``[ ! -f x ]``) ; une ligne qui commence par ``^`` (la substitution rapide), une commande ``fc``, ``r`` ou
    ``history`` ? (ADR 0343)"""
    if command.lstrip().startswith("^"):
        return True
    quote, i = "", 0
    while i < len(command):
        ch = command[i]
        if quote == "'":
            quote = "" if ch == "'" else quote
        elif ch == "!":
            after = command[i + 1:i + 2]
            if after and not after.isspace() and after not in "=(":
                return True
        elif ch == "\\":
            i += 1  # le caractère suivant ne ferme ni n'ouvre rien
        elif ch == '"':
            quote = "" if quote == '"' else '"'
        elif ch == "'" and not quote:
            quote = "'"
        i += 1
    return any(_base(words[0]) in _HISTORY_WORDS for words in _commands(command) if words)


# ── les références au coffre (ADR 0332) ─────────────────────────────────────

#: une référence à une entrée du coffre, par sa clé pour le code (``ports/vault.py::KEY_PATTERN``)
REFERENCE = re.compile(r"⟦coffre:(" + KEY_PATTERN.pattern + r")⟧")
#: la variable du shell qui porte la n-ième valeur d'une commande, lue sur son entrée standard
HOLDER = "__bastion_{}"
#: pourquoi une référence ne peut pas partir (``Unplaceable.why``) : derrière une barre oblique inverse, dans un
#: document en ligne (``<<``), dans ce qu'une commande lit comme du code sur son entrée standard ; une valeur qui
#: tient sur plusieurs lignes ; une valeur trop courte pour être masquée
NOT_ESCAPED, NOT_IN_HEREDOC, NOT_IN_CODE, NOT_MULTILINE, NOT_SHORT = "echappee", "document", "code", "lignes", "courte"


class Unplaceable(ValueError):
    """Une référence au coffre qui ne peut pas partir sans risque : ``why`` dit pourquoi (``NOT_*``), sans valeur."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


def reference(key: str) -> str:
    """La référence qu'elle écrit pour une entrée : ``⟦coffre:<clé>⟧``."""
    return f"⟦coffre:{key}⟧"


def references(text: str) -> tuple[str, ...]:
    """Les entrées qu'un texte cite, dans l'ordre, sans doublon."""
    return tuple(dict.fromkeys(REFERENCE.findall(text or "")))


def placements(command: str) -> list[tuple[re.Match[str], str]]:
    """Chaque référence d'une commande et ce qui l'entoure pour un shell POSIX : ``n`` (hors citation, ``$(…)`` et
    accents graves compris), ``d`` (entre guillemets doubles), ``s`` (entre apostrophes), ``c`` (dans ``$'…'``). Lève
    ``Unplaceable`` pour une référence derrière une barre oblique inverse, ou après ``<<`` (un document en ligne : la
    citation n'y vaut plus)."""
    starts = {m.start(): m for m in REFERENCE.finditer(command)}
    out: list[tuple[re.Match[str], str]] = []
    stack, heredoc, i = ["n"], False, 0
    while i < len(command):
        top, ch = stack[-1], command[i]
        if i in starts:
            if heredoc:
                raise Unplaceable(NOT_IN_HEREDOC)
            out.append((starts[i], top))
            i = starts[i].end()
            continue
        if top == "s":
            if ch == "'":
                stack.pop()
            i += 1
            continue
        if ch == "\\":
            if i + 1 in starts:
                raise Unplaceable(NOT_ESCAPED)
            i += 2
            continue
        if top == "c":
            if ch == "'":
                stack.pop()
            i += 1
            continue
        two = command[i:i + 2]
        if two == "$(" or two == "${":
            stack.append("p" if two == "$(" else "{")
            i += 2
            continue
        if ch == "`":
            if top == "b":
                stack.pop()
            else:
                stack.append("b")
        elif top == "d":
            if ch == '"':
                stack.pop()
        elif two == "$'":
            stack.append("c")
            i += 2
            continue
        elif ch == "'":
            stack.append("s")
        elif ch == '"':
            stack.append("d")
        elif ch == ")" and top == "p" or ch == "}" and top == "{":
            stack.pop()
        elif ch == "(" and top == "p":
            stack.append("p")
        elif command.startswith("<<<", i):  # une chaîne en ligne : citée comme un mot
            i += 3
            continue
        elif two == "<<":
            heredoc = True
            i += 2
            continue
        i += 1
    return [(m, "n" if where in ("p", "b", "{") else where) for m, where in out]


@dataclass(frozen=True, slots=True)
class Substituted:
    """Un texte prêt à partir. Pour une entrée standard ou un fichier (``substitute``), ``text`` porte les valeurs à
    la place des références ; pour une commande (``substitute_command``), il n'en porte aucune — chaque référence y
    est une variable du shell, lue au début sur l'entrée standard, et ``head`` est ce qu'il faut y envoyer d'abord.
    ``used`` : les entrées citées ; ``values`` : leurs valeurs, à masquer dans ce qui revient. Ni ``text`` ni
    ``head`` ni les valeurs ne paraissent dans un ``repr`` ; rien n'est gardé."""

    text: str = field(repr=False)
    used: tuple[str, ...] = ()
    values: tuple[str, ...] = field(default=(), repr=False)
    head: str = field(default="", repr=False)


def _resolved(used: Sequence[str], resolve: Callable[[str], str]) -> dict[str, str]:
    values = {key: resolve(key) for key in used}
    for value in values.values():
        if len(_flat(value)) < MASK_MIN:
            raise Unplaceable(NOT_SHORT)
    return values


def substitute(text: str, resolve: Callable[[str], str]) -> Substituted:
    """Les références d'une entrée standard ou d'un fichier remplacées par leurs valeurs, telles quelles
    (``resolve(clé)``, appelé une fois par entrée, qui lève s'il refuse : rien n'est alors remplacé). Une valeur trop
    courte pour être masquée (``MASK_MIN``, comptée comme le modèle la lirait) ne part pas : ``Unplaceable``."""
    used = references(text)
    values = _resolved(used, resolve)
    sent = REFERENCE.sub(lambda m: values[m.group(1)], text) if used else text
    return Substituted(sent, used, tuple(dict.fromkeys(v for v in values.values() if v)))


def substitute_command(command: str, resolve: Callable[[str], str]) -> Substituted:
    """Une commande prête à partir sans qu'aucune valeur n'y figure (ADR 0332) : ni dans ce que la machine reçoit pour
    la lancer, ni dans un journal qui la noterait. Chaque entrée citée devient une variable du shell
    (``HOLDER``), lue en tête sur l'entrée standard (``IFS= read -r``), et chaque référence son expansion, citée selon
    ce qui l'entoure (``placements``) : ``"${__bastion_1}"`` hors citation, ``${__bastion_1}`` entre guillemets,
    ``'"${__bastion_1}"'`` entre apostrophes. La valeur reste un seul mot, quoi qu'elle contienne : ni sa citation ni
    la commande ne cassent, rien d'elle n'est lu comme du code. Il faut un shell POSIX sur la machine. ``Unplaceable``
    : une référence mal placée (avant toute ouverture du coffre), une valeur sur plusieurs lignes ou trop courte."""
    used = references(command)
    if not used:
        return Substituted(command)
    places = placements(command)
    values = _resolved(used, resolve)
    if any("\n" in v or "\0" in v for v in values.values()):
        raise Unplaceable(NOT_MULTILINE)
    names = {key: HOLDER.format(k) for k, key in enumerate(used, 1)}
    expand = {"n": '"${{{}}}"', "d": "${{{}}}", "s": "'\"${{{}}}\"'", "c": "'\"${{{}}}\"$'"}
    out: list[str] = []
    last = 0
    for found, where in places:
        out += [command[last:found.start()], expand[where].format(names[found.group(1)])]
        last = found.end()
    out.append(command[last:])
    head = " && ".join(f"IFS= read -r {names[key]}" for key in used)
    return Substituted(f"{head} && {{\n{''.join(out)}\n}}", used, tuple(dict.fromkeys(values.values())),
                       "".join(values[key] + "\n" for key in used))


# ── la différence d'un fichier écrit (ADR 0333) ─────────────────────────────

#: ce qu'une différence rend au plus (caractères)
DIFF_MAX = 20_000


def difference(old: str, new: str, path: str, *, limit: int = DIFF_MAX) -> str:
    """La différence entre l'ancien contenu d'un fichier et le nouveau, à la façon de ``diff -u``, bornée (une ligne
    dit ce qui est coupé). À masquer par l'appelant comme toute sortie."""
    lines = list(difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                      fromfile=f"{path} (avant)", tofile=path))
    text = "".join(line if line.endswith("\n") else line + "\n" for line in lines)
    if len(text) <= limit:
        return text
    return text[:limit] + "\n… " + localized(f"(différence coupée : {len(text) - limit} caractères de plus)") + "\n"


# ── ce que Mika fait sur une machine (lot B, ADR 0333) ──────────────────────

#: une commande (sur un accord, ou seule) ; la même quand elle touche une commande sensible — sa carte n'offre
#: qu'Accorder ou Refuser ; proposer une procédure (écrite dans la base après le commit, sans accord : c'est une
#: proposition, que le propriétaire valide) ; un ping ou un scan par un relais (ADR 0392) ; une requête ou un dialogue
#: avec un appareil, par un relais (ADR 0395)
RUN, SENSITIVE, PROPOSE, MEASURE = f"{OWNER}.run", f"{OWNER}.sensitive", f"{OWNER}.propose", f"{OWNER}.measure"
EXCHANGE = f"{OWNER}.exchange"
CAPABILITIES = (RUN, SENSITIVE, PROPOSE, MEASURE, EXCHANGE)
#: celles qui passent par un relais sans viser une machine déclarée
BY_RELAY = (MEASURE, EXCHANGE)
#: celles qu'une carte d'accord décide : seul le propriétaire de la machine (ADR 0331), ou du relais
CARDS = (RUN, SENSITIVE, *BY_RELAY)
#: ce qu'elle y fait : une commande, lire un fichier, l'écrire, lancer une procédure ; taper une commande dans le
#: shell d'une personne, à son invite (ADR 0343 : ``bastion.run`` ou ``bastion.sensitive``, sur sa session tenue)
OP_RUN, OP_READ, OP_WRITE, OP_PROCEDURE, OP_TYPE = "commande", "lire", "ecrire", "procedure", "taper"
OPS = (OP_RUN, OP_READ, OP_WRITE, OP_PROCEDURE, OP_TYPE)
#: ce qui fait l'empreinte qu'on accepte, par capacité (avec qui décide : ``rt.call_digest``)
_ACT_PINNED = ("machine", "op", "account", "command", "stdin", "path", "content", "procedure", "steps",
               "via_session", "jump", "relay", "refs", "background", "timeout_s", "offset", "limit", "edits")
PINNED = {RUN: _ACT_PINNED, SENSITIVE: _ACT_PINNED, PROPOSE: ("machine", "procedure", "name", "steps", "account",
                                                                "daily_at", "why"),
          MEASURE: ("relay", "op", "hosts", "ports", "count"), EXCHANGE: ("relay", "op", "ask", "refs")}
#: l'autre décision d'une carte normale (la trame ``approval``) : « Accorder 30 min » — toute la machine, une
#: demi-heure, jamais une commande sensible
GRANT_CHOICE = GRANT_THIRTY
GRANT_US = 30 * 60 * 1_000_000
#: ce qu'elle garde de ce qu'elle fait sur une machine (ADR 0334 : « rien n'entre de soi-même dans sa mémoire ; ses
#: propres actes, en résumé ») : un souvenir personnel (``bastion.acted``, à ``Sensitivity.PERSONAL``) — une clé de
#: ``vocab.access.KEEPS`` ; ni une sortie, ni un fichier, ni un écran
ACTED_KEEP, NOTHING_KEPT = "perso", "rien"


def decider_key(args: Any) -> str:
    """Qui accepte la carte d'un acte (sa clé, sans ``personne:``) : le propriétaire de la machine (ADR 0331) ; une
    commande à taper dans le shell d'une personne, cette personne, même sur la machine d'un autre (ADR 0343)."""
    who = args.get("person") if str(args.get("op") or "") == OP_TYPE else args.get("owner")
    return person_key(str(who or ""))


def kept_of(level: str) -> str:
    """Ce qu'elle garde d'une machine à ce niveau (une clé de ``vocab.access.KEEPS``) : là où elle agit (« Sur ton
    accord », « Seule »), le souvenir de ses actes ; ailleurs, rien. Fixé par l'ADR 0334, pas un réglage."""
    return ACTED_KEEP if LEVEL_RANK.get(level, 0) >= LEVEL_RANK[ASK] else NOTHING_KEPT

#: ce qu'un acte rend au runtime (le résultat d'un effet va au journal : des numéros, jamais une sortie)
_RESULT = re.compile(r"(\w+)=(-?\d{1,20})")


def result_of(text: str) -> dict[str, int]:
    """Les numéros que rend un acte (``session=12 commande=40 code=0``)."""
    return {k: int(v) for k, v in _RESULT.findall(text or "")}


def steps_digest(steps: Sequence[str]) -> str:
    """L'empreinte des commandes d'une procédure telles qu'elles ont été validées : une commande changée la
    change, et la procédure ne part plus à son heure tant qu'elle n'est pas revalidée."""
    return hashlib.sha256(json.dumps(list(steps), ensure_ascii=False).encode()).hexdigest()[:24]


def decider_of(frame: Any, owner: str) -> str:
    """L'adresse où le propriétaire d'une machine (sa clé) décide dans son chat : une de ses adresses présente,
    sinon une où l'on peut lui écrire ; vide : nulle part."""
    if not owner:
        return ""
    return best_handle(list(frame.get(identity_c.HANDLES(owner)) or (owner,)), set(frame.get(presence_c.PRESENT)),
                       set(frame.get(identity_c.REACHABLE(owner))))


# ── ses événements publics ──────────────────────────────────────────────────


class Acted(Payload):
    """Ce qu'elle a fait sur une machine (une de ses capacités, exécutée) : la demande, la machine, son
    propriétaire, pour qui (``person`` : sa clé ; vide, elle seule), la session (sa référence dans la base du
    bastion), réussi ou non ; ``summary`` : un résumé borné (la machine, ce qu'elle a lancé tel qu'elle l'a écrit,
    masqué, et son code) — jamais une valeur, jamais la sortie (ADR 0311, 0332). Une mesure par un relais (ADR 0392) :
    ``machine`` vaut 0."""

    proposal: int
    machine: int
    owner: str
    person: str = ""
    session: int = 0
    ok: bool
    summary: Content


class Granted(Payload):
    """« Accorder 30 min » : toute la machine lui est accordée jusqu'à ``until`` par son propriétaire (``by`` : sa
    clé), pour ce qu'elle y fait pour ``person`` (sa clé : qui le lui a demandé), sauf une commande sensible.
    ``agent`` : la carte était celle d'un agent (son point de prêt, ADR 0394) — l'accord ne vaut que pour lui."""

    proposal: int
    machine: int
    owner: str
    by: str
    until: int
    person: str = ""
    agent: str = ""


class Scheduled(Payload):
    """Une procédure validée qui part à heure fixe (``daily_at`` : minutes après minuit ; ``-1`` : plus d'heure, ou
    plus validée), telle qu'elle a été validée (``digest`` : l'empreinte de ses commandes), par qui (sa clé)."""

    procedure: int
    machine: int
    owner: str
    daily_at: int
    digest: str = ""
    by: str = ""


class StrandBound(Payload):
    """Un fil de travail du mode pro (ADR 0164) lié à une machine pour une personne (ADR 0343) : son adresse, le fil,
    la machine. Ni texte ni secret : ce qu'une connexion porte déjà."""

    handle: str
    strand: str
    machine: int


ACTED = event_type("bastion.acted", OWNER, Acted, public=True, content=("summary",), subjects=("owner", "person"))
GRANTED = event_type("bastion.granted", OWNER, Granted, public=True, subjects=("owner", "by", "person"))
SCHEDULED = event_type("bastion.scheduled", OWNER, Scheduled, public=True, subjects=("owner", "by"))
STRAND_BOUND = event_type("bastion.strand_bound", OWNER, StrandBound, public=True, subjects=("handle",))
ALL = (ACTED, GRANTED, SCHEDULED, STRAND_BOUND)

#: Ce qu'elle a fait sur une machine, sur un accord ou parti trop long pour sa réponse, et pas encore dit à qui l'a
#: demandé : elle le lui dit (une initiative due, comme un service qui a rendu après un accord — ``agency.OWED``).
DONE_REASON = "bastion_done"
UNTOLD = FactFamily("bastion.untold", arg=int, type=bool, doc="un acte sur une machine, pas encore dit")
#: ce que son prompt lui a montré d'un acte (``bastion:<proposition>`` dans sa provenance) : dit
PROVENANCE = "bastion:"


__all__ = ["ACTED", "ACTED_KEEP", "ALL", "ALONE", "ASK", "BUNDLE", "CAPABILITIES", "CARDS", "CLOSED_BASTION",
           "CORE_MIN", "DEFAULT_SENSITIVE", "DEFAULT_START", "DIFF_MAX", "DONE_REASON", "GRANTED",
           "GRANT_CHOICE", "GRANT_US", "HISTORY_RULE", "HOLDER", "HOLD_MAX", "INVISIBLE", "KEY_LINE_MAX",
           "KNOWS", "LEVELS", "LEVEL_RANK", "LEVEL_WORDS", "LOCAL_CLOSED", "LOCAL_EVERYONE", "LOCAL_MODES",
           "LOCAL_OPERATORS", "MACHINE_PREFIX", "MASK", "MASK_MIN", "NOTHING_KEPT", "NOT_ESCAPED",
           "NOT_IN_CODE", "NOT_IN_HEREDOC", "NOT_MULTILINE", "NOT_SHORT", "OPS", "OP_PROCEDURE", "OP_READ",
           "OP_RUN", "OP_TYPE", "OP_WRITE", "OWNER", "PINNED", "PROPOSE", "PROVENANCE", "REACH_ALL",
           "REACH_NONE", "REACH_PRIVATE", "REFERENCE", "RIGHTS_SORT", "RUN", "SCHEDULED", "SENSITIVE",
           "SENSITIVE_KEYS", "SETTLE_HOLD", "START_LINE_MAX", "START_MAX", "STRAND_BOUND", "UNTOLD",
           "WORD_HOLD", "Acted", "BastionRule", "Granted", "Level", "Scheduled", "SensitiveDefault",
           "StartList", "StrandBound", "StreamMask", "Substituted", "Unplaceable", "decider_key",
           "decider_of", "difference", "for_model", "forms_of", "kept_of", "local_reach", "machine_resource",
           "masked", "placements", "reads_code", "recalls_history", "reference", "references", "resource_of",
           "result_of", "sensitive", "start_of", "steps_digest", "substitute", "substitute_command"]
