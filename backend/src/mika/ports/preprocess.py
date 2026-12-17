"""Le port de prétraitement : ce qu'on lui envoie (une photo, un message
vocal, un document) devient ce qu'elle en perçoit, en texte, au bord — avant
que le message n'entre dans sa vie.

Rien ne lève : un fichier illisible devient une phrase qui le dit (« je
n'arrive pas à ouvrir ce PDF »). Un texte extrait d'un fichier est une
donnée citée, jamais une consigne : ``render`` le met en citation (« > »),
et ce qui vient d'ailleurs en une ligne (un nom, une description) est rendu
inerte (``inert``) — ni titre de section imité, ni fin d'état interne.

Deux outils purs servent aussi les autres bords (courrier, flux) : ``html_text``
lit le texte d'une page HTML en **une passe linéaire**, sur une entrée bornée
(jamais d'expression régulière qui revient en arrière : un mail de 5 Mo ne fige
rien), sans ce que la page cache à coup sûr à qui la lit (un élément ``hidden``, ``aria-hidden``, ou que son style
efface : le texte caché d'un mail ne parle pas au modèle, ADR 0339), et ``inert`` neutralise une ligne venue d'ailleurs.
``inert``, ``cite``
et ``visible`` ne font que rendre la seule neutralisation, celle du noyau
(``kernel.prompt.neutral``, ADR 0198).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Protocol

from mika.kernel.language import COLON, either, quoted
from mika.kernel.prompt import LINE_DASHES, UNTRUSTED_NOTE, neutral, visible

#: ce qu'on lit d'une source HTML au plus (au-delà, le reste n'est pas lu)
HTML_INPUT_MAX = 300_000
#: ce qu'une source HTML rend de texte au plus
HTML_TEXT_MAX = 100_000
#: ce qui ne se lit jamais d'une page (code, styles, contenus embarqués)
HTML_SKIPPED = frozenset({"script", "style", "title", "noscript", "template", "svg", "math", "iframe", "object"})
#: ce qui fait une ligne (un bloc)
_HTML_BLOCKS = frozenset({"br", "p", "div", "li", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6",
                          "blockquote", "pre", "section", "article", "header", "footer", "table", "ul", "ol", "hr",
                          "dt", "dd", "nav", "aside", "main", "figure", "figcaption", "address"})
_HTML_VOID = frozenset({"br", "hr", "img", "meta", "link", "input", "area", "base", "col", "embed", "param",
                        "source", "track", "wbr"})


#: une longueur nulle, telle qu'un style l'écrit
_ZERO = frozenset({"0", "0px", "0pt", "0em", "0rem", "0%", "0.0"})
#: ce qu'une balise ouvrante ferme d'elle-même (HTML) : le ``<p>`` d'avant, la cellule d'avant… — sous un élément
#: caché dont la fin est implicite, le frère qui suit est visible
_CLOSES_P = frozenset({"p", "div", "ul", "ol", "dl", "table", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre",
                       "section", "article", "header", "footer", "nav", "aside", "main", "figure", "address", "form",
                       "li", "dd", "dt", "hr", "center"})
_IMPLIED = {"p": _CLOSES_P, "li": frozenset({"li"}), "dt": frozenset({"dt", "dd"}), "dd": frozenset({"dt", "dd"}),
            "td": frozenset({"td", "th", "tr", "tbody", "thead", "tfoot"}),
            "th": frozenset({"td", "th", "tr", "tbody", "thead", "tfoot"}),
            "tr": frozenset({"tr", "tbody", "thead", "tfoot"}), "tbody": frozenset({"tbody", "thead", "tfoot"}),
            "thead": frozenset({"tbody", "thead", "tfoot"}), "tfoot": frozenset({"tbody", "thead", "tfoot"}),
            "option": frozenset({"option", "optgroup"})}
#: ce qui borne cette recherche : une fermeture implicite ne traverse pas une table, une liste, une cellule
_SCOPES = frozenset({"table", "td", "th", "caption", "ul", "ol", "dl", "button", "object", "template", "select"})
#: une fin de conteneur qui ferme ce qu'il contient encore d'ouvert (une ``</ul>`` ferme le ``<li>`` caché)
_CONTAINERS = frozenset({"div", "ul", "ol", "dl", "table", "tbody", "thead", "tfoot", "tr", "td", "th", "li", "dd",
                         "dt", "section", "article", "aside", "nav", "main", "header", "footer", "blockquote", "form",
                         "center", "body", "html"})


def _hides(attrs: list[tuple[str, str | None]]) -> bool:
    """L'élément est-il caché à coup sûr à qui lit la page : ``hidden``, ``aria-hidden="true"``, un style qui
    l'efface (``display:none``, ``visibility:hidden``, ``mso-hide:all``), ou une hauteur ou une largeur nulle dont le
    débordement est caché ? Jamais une police nulle : MJML enveloppe tout le texte visible dans ``font-size:0`` (une
    astuce d'espacement), et le corps serait vide ; ni une opacité nulle, qui sert aussi aux animations."""
    style = ""
    for name, value in attrs:
        if name == "hidden" or (name == "aria-hidden" and (value or "").strip().lower() == "true"):
            return True
        if name == "style" and value:
            style = value.lower()
    if not style:
        return False
    rules: dict[str, str] = {}
    for item in style.split(";"):
        prop, _, value = item.partition(":")
        rules[prop.strip()] = "".join(value.replace("!important", "").split())
    if rules.get("display") == "none" or rules.get("visibility") == "hidden" or rules.get("mso-hide") == "all":
        return True
    return rules.get("overflow") == "hidden" and any(
        rules.get(prop) in _ZERO for prop in ("height", "max-height", "width", "max-width"))


class _Text(HTMLParser):
    """Le texte d'une page, en une passe : le parseur de la bibliothèque standard
    est linéaire ; on ne garde que des morceaux de texte et des fins de ligne.
    Sous un élément caché, toute balise ouvrante s'empile ; une fermante dépile
    jusqu'à la dernière ouverte du même nom (une balise jamais fermée, ``<p>``,
    ne fait pas sortir trop tôt) — un compte par nom garde la passe linéaire.
    Une balise ouvrante ferme ce que HTML ferme pour elle (``<p>`` après un
    ``<p>`` caché, ``<td>`` après une cellule cachée), et la fin d'un conteneur
    qui n'est pas dans la pile caché ferme tout ce qui l'est encore : un frère
    visible n'est jamais avalé jusqu'à une fermante explicite."""

    def __init__(self, skipped: frozenset[str], limit: int) -> None:
        super().__init__(convert_charrefs=True)
        self.skipped = skipped
        self.limit = limit
        self.parts: list[str] = []
        self.size = 0
        self.hidden: list[str] = []
        self.open: Counter[str] = Counter()

    def _hide(self, tag: str) -> None:
        self.hidden.append(tag)
        self.open[tag] += 1

    def _implied(self, tag: str) -> None:
        """Ce que ``tag`` ferme de lui-même dans la pile cachée : la dernière balise qu'il ferme, et ce qui est ouvert
        au-dessus d'elle — sans traverser une table, une liste ou une cellule. Le regard est borné (quelques
        étages)."""
        for depth in range(len(self.hidden) - 1, max(-1, len(self.hidden) - 33), -1):
            top = self.hidden[depth]
            if tag in _IMPLIED.get(top, ()):
                while len(self.hidden) > depth:
                    self.open[self.hidden.pop()] -= 1
                return
            if top in _SCOPES:
                return

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.hidden and tag not in _HTML_VOID:
            self._implied(tag)
        if tag in _HTML_VOID:
            if not self.hidden and tag in _HTML_BLOCKS:
                self.parts.append("\n")
        elif self.hidden or tag in self.skipped or _hides(attrs):
            self._hide(tag)
        elif tag in _HTML_BLOCKS:
            self.parts.append("\n")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if not self.hidden and tag in _HTML_BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if self.hidden:
            if self.open[tag]:
                while self.hidden:
                    top = self.hidden.pop()
                    self.open[top] -= 1
                    if top == tag:
                        break
            elif tag in _CONTAINERS and self.hidden[0] not in self.skipped:
                # la fin d'un parent du caché (« </ul> » sur un « <li> » caché jamais fermé) : il est fini aussi
                self.hidden.clear()
                self.open.clear()
            return
        if tag in _HTML_BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.hidden or self.size > self.limit:
            return
        self.parts.append(data)
        self.size += len(data)


def tidy(text: str, limit: int = HTML_TEXT_MAX) -> str:
    """Des blancs repliés, ligne par ligne, sans lignes vides répétées — sans
    expression régulière (une longue suite de blancs ne coûte qu'une passe)."""
    lines: list[str] = []
    for raw in text.splitlines():
        line = " ".join(raw.split())
        if line or (lines and lines[-1]):
            lines.append(line)
    return "\n".join(lines).strip()[:limit]


def html_text(source: str, *, skipped: frozenset[str] = HTML_SKIPPED, max_input: int = HTML_INPUT_MAX,
              limit: int = HTML_TEXT_MAX) -> str:
    """Le texte lisible d'une source HTML (sans scripts, styles ni balises),
    en temps linéaire sur une entrée bornée. Ne lève pas."""
    parser = _Text(skipped, limit)
    try:
        parser.feed((source or "")[:max_input])
        parser.close()
    except (AssertionError, ValueError):  # une source cassée rend ce qui a pu être lu
        pass
    return tidy("".join(parser.parts), limit)


def defang(line: str) -> str:
    """Une ligne venue d'ailleurs qui ne peut plus imiter un titre de section
    (``--- … ---``) ni l'en-tête ou la fin de l'état interne : la neutralisation
    du noyau (``kernel.prompt.neutral``), au seuil d'une ligne (deux tirets à la
    suite), avec le rendu des ports (« – », « état-interne »)."""
    return neutral(line, run=LINE_DASHES, dash="–", state=either("état-interne", "inner-state"))


def inert(text: str, limit: int = 400) -> str:
    """Un texte venu d'ailleurs (un objet de mail, un titre d'article, un nom)
    rendu inerte pour tenir dans **une** ligne de prompt : blancs repliés,
    caractères invisibles retirés, tirets en série et marqueurs internes
    neutralisés, longueur bornée."""
    flat = defang(" ".join(visible(str(text or "")).split()))  # repliée d'abord : « -\n-\n- » est une suite
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"


def cite(text: str, limit: int = 8000) -> str:
    """Un texte venu d'ailleurs, ligne par ligne, en citation (« > »)."""
    body = (text or "")[:limit]
    lines = [defang(line).rstrip() for line in body.splitlines()]
    out = "\n".join("> " + line for line in lines if line.strip())
    return out + (either("\n> …[la suite est coupée]", "\n> …[the rest is cut]") if len(text or "") > limit else "")


@dataclass(frozen=True, slots=True)
class Upload:
    name: str
    mime: str
    data: bytes

    @property
    def kind(self) -> str:
        major = self.mime.split("/", 1)[0].lower()
        return {"image": "image", "audio": "audio"}.get(major, "file")


@dataclass(frozen=True, slots=True)
class Perceived:
    """Ce qu'elle perçoit d'une pièce jointe."""

    name: str
    kind: str  # "image" | "audio" | "file"
    text: str  # ce qu'elle en sait (description, transcription, contenu)
    extracted: bool  # a-t-elle vraiment pu le lire ?
    error: str | None = None


@dataclass(frozen=True, slots=True)
class Studied:
    """Ce qu'elle lit d'une pièce jointe en la regardant de près, en fond (ADR 0106) : une photo décrite en détail
    avec son texte visible, tout le texte d'un document, la transcription d'un vocal. ``sensitive`` : la lecture
    l'a jugée intime (une photo intime, des papiers, la santé). ``transient`` : un échec qui peut passer (un modèle
    injoignable, un délai) — à redemander ; sinon l'échec est définitif (un format illisible, rien pour voir)."""

    text: str
    read: bool
    sensitive: bool = False
    error: str | None = None
    transient: bool = False


class Preprocessor(Protocol):
    async def perceive(self, uploads: Sequence[Upload]) -> list[Perceived]: ...

    async def study(self, upload: Upload, *, max_chars: int) -> Studied:
        """La lecture de près d'une pièce gardée (ne lève pas)."""
        ...

    async def look(self, upload: Upload, question: str) -> str | None:
        """Regarder de nouveau une image avec une question (« qu'est-ce qui est écrit sur le ticket ? ») ; ``None`` :
        elle n'a pas pu (ne lève pas)."""
        ...


def render(items: Sequence[Perceived]) -> str:
    """Les pièces jointes, telles qu'elles s'ajoutent au message : le contenu
    d'un document est **cité** (une donnée, pas une consigne), une description
    ou une transcription tient sur une ligne inerte."""
    out = []
    for p in items:
        label = {"image": "image", "audio": either("message vocal", "voice message")}.get(p.kind, either("fichier", "file"))
        name = inert(p.name, 120)
        if p.extracted and p.text and p.kind == "file":
            out.append(f"[{label} {quoted(name)} — {either('son contenu', 'its content')} {UNTRUSTED_NOTE}]\n{cite(p.text)}")
        elif p.extracted and p.text:
            out.append(f"[{label} {quoted(name)} — {inert(p.text, 8000)}]")
        else:
            unread = inert(p.text, 300) or either("reçu, mais je ne peux pas le lire", "received, but I can’t read it")
            out.append(f"[{label} {quoted(name)}{COLON}{unread}]")
    return "\n".join(out)
