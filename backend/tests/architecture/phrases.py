"""Les phrases du serveur qu'un client peut montrer, lues dans le code (ADR 0381).

Le moteur écrit en français ; à la sortie vers un client, ``mika.kernel.translate`` retrouve la phrase anglaise par la
phrase française. Ce module relève ces phrases françaises sans lancer le serveur : il part de ce qui dit quelque chose
à une personne (un refus, une erreur, la réponse d'un geste, un champ de l'API que sa clé ou ``words(…)`` désigne) et
suit l'expression jusqu'à ses textes : les constantes, les tables, les branches, les fonctions de mise en mots. Une
valeur glissée dans une phrase y devient ``{0}``, ``{1}``…, comme dans le catalogue. Ce que dit sa voix
(``phrase(…)``) n'est pas relevé : elle a un fichier par langue (``persona/voix.en.yaml``)."""

from __future__ import annotations

import ast
import dataclasses
import functools
import importlib
import inspect
import itertools
import re
import types
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

import mika
from mika.app.console import LABELS
from mika.inspector.pages.tools import condition
from mika.kernel.forms import describe
from mika.kernel.words import SERVER_KEYS
from mika.plugins.forge import kit
from mika.vocab import phrasebook

SRC = Path(mika.__file__).parent

#: ce qui dit quelque chose à une personne : le type d'un refus, d'une erreur ou d'une réponse
SAYS = frozenset({
    "AgendaError", "BastionError", "BenchBusy", "Denied", "Done", "GateResult", "ImapError", "MapUnavailable",
    "MapsBadMedia", "MapsNotFound", "MapsRefused", "MapsUnavailable", "McpError", "McpRemoteError", "OAuthError", "Outcome",
    "PlaceRefresh", "PlacesUnavailable", "Preview", "QuotaExceeded", "Refusal", "Refused", "RemoteFileError", "SshError",
    "TourismUnavailable", "VaultError", "_Outcome", "confirm_first", "words",
})
#: ce qui met en mots un texte du code pour elle, où qu'il soit écrit
LOCAL = frozenset({"localized", "spoken"})
#: les arguments de ces types qui ne disent rien à personne
SILENT = frozenset({"tone", "go_created", "code", "kind", "guard", "drafts", "decide", "op", "reason_code"})
#: les dossiers dont aucune phrase ne va à un client : la console reste en français (ADR 0380), le simulateur et la
#: ligne de commande aussi
CONSOLE = ("sim/", "inspector/", "app/cli", "app/backup", "app/console", "app/preview/", "app/domains/wakeup/")
#: les gestes que seule la console propose, et ce que dépose l'extension de Teams (elle parle à son propre écran)
CONSOLE_ONLY = frozenset({
    "app/domains/teams/desk.py", "faculties/identity/actions.py",
    # des fiches inventées, pour un serveur d'essai
    "app/domains/projects/demo.py", "app/domains/projects/demo_git.py",
    "faculties/attachments/inspect.py", "faculties/goals/actions.py", "faculties/memory/actions.py",
    "faculties/memory/inspect.py", "faculties/shares/inspect.py", "faculties/social/actions.py",
    "plugins/agenda/inspect/views.py", "plugins/bastion/inspect.py", "plugins/bastion/inspect_relays.py",
    "plugins/mcp/inspect.py", "plugins/vault/inspect.py", "plugins/wakeup/inspect.py",
})
#: les modules dont une ``ValueError`` se lit à l'écran : une saisie refusée, un réglage, une clé
CHECKS = frozenset({
    "adapters/agenda/config.py", "adapters/maps/desk.py", "adapters/maps/google_places.py", "adapters/maps/places.py",
    "adapters/maps/routing.py", "adapters/mail/client.py", "adapters/mail/config.py", "adapters/mcp/config.py",
    "adapters/mcp/hub.py", "adapters/signin/google.py", "adapters/signin/microsoft.py", "adapters/teams/store.py",
    "adapters/vault/config.py", "adapters/web/accounts.py", "app/settings.py", "kernel/forms.py", "kernel/schedule.py",
    "plugins/email/boxes.py", "plugins/trips/actions.py", "ports/maps.py", "ports/workshop.py", "vocab/access.py",
    "faculties/projects/actions.py",
})
#: les modules dont elle lit les refus et les erreurs (ADR 0381) : ce que dit une exception, quel que soit son type,
#: ce que dit un champ ``error=``, et les problèmes d'un manifeste
READ = re.compile(r"adapters/(?:forge|workshop|imaging|feeds|shares|ssh|addresses)\b|adapters/mail/(?:client|imap)\.py|"
                  r"adapters/maps/(?:tags|pace|photos)\.py|plugins/(?:forge|bench|email|trips)/|ports/|"
                  r"faculties/projects/atelier\.py|app/domains/forge/vault\.py|vocab/(?:access|rights)\.py")
READ_KEYS = frozenset({"error", "refused", "why", "blocked"})
#: les fonctions dont le texte sort tel quel : les erreurs d'un formulaire, champ par champ
SPOKEN = (("kernel/forms.py", "_message_fr"), ("vocab/access.py", "why_words"), ("vocab/rights.py", "decided_by"),
          ("faculties/projects/inspect.py", "pull_words"))
#: où se déclarent les objets dont un champ est un mot du serveur (l'aide d'un service d'agenda, la raison d'un plafond),
#: rendu tel quel par l'API : le relevé lit l'objet même, pas l'expression qui le parcourt
OBJECTS = re.compile(r"app/domains/\w+/outside\.py|"
                     r"(?:adapters|ports|contracts|vocab)/(?!maps/|temperament)")  # ces deux-là : la console seule
#: … et le titre d'un groupe de ressources (« Apps de la Forge »), que l'API marque
TITLED = frozenset({("OutsidePart", "title")})
#: où se composent les lignes d'un fil : ``entry(événement, sorte, quoi, titre, …)``, son titre marqué dans la fonction
ENTRIES = "faculties/projects/feed.py"
#: ce qu'on reconnaît pour du français dans une constante que l'API lit (une table mêle ses codes et ses phrases)
FRENCH = re.compile(r"[àâçéèêëîïôùûœÀÉÊ«»]|(?<![\w'’-])(?:le|la|les|l'\w+|d'\w+|du|des|un|une|et|ou|pas|ne|ce|cette|ton|tes|son|sa|"
                    r"ses|que|qui|pour|avec|sans|sur|dans|est|elle)(?![\w'’-])", re.IGNORECASE)
#: hors de l'API, les modules qui gardent leurs refus dans des constantes : se connecter chez un fournisseur, relever une
#: boîte, se servir de l'établi, demander un itinéraire
HELD = re.compile(r"adapters/(?:signin/|(?:agenda|mail)/oauth|mail/cache|bench/|maps/routing)")
#: les tables qu'une fonction met bout à bout (qui, quand, par où : ``who_words``, ``when_words``), ou que l'API rend par
#: un objet : leurs textes, et la forme qui les réunit
TABLES = (("vocab/access.py", ("SOURCE_WORDS", "SOURCE_WORDS_OTHER", "WHEN_WORDS", "CANAL_WORDS", "SHARES")),
          ("ports/bastion.py", ("SHARES",)), ("ports/vault.py", ("SHARES",)), ("ports/mail.py", ("ROLES", "VOICES")),
          ("app/domains/tools/system.py", ("SHOWN",)), ("ports/bastion.py", ("ENDINGS",)),
          ("vocab/episodes.py", ("OUTCOME_WORDS", "SPOKE")))
JOINED = ("{0} et {1}", "{0} ou {1}", "Chat web · en privé", "Chat web · en salon", "Courrier · {0}",
          "{0} (de son projet n° {1})", "{0} (de l'app « {1} »)")
#: ce qui met en mots les arguments d'une app : (la valeur, le problème)
PAIRED = (("ports/forge_args.py", ("_one", "_bounded")),)
#: plus de textes que cela pour une même expression : elle se compose trop pour s'écrire à l'avance
VARIANTS = 64
DEPTH = 8
#: une branche aussi courte n'est qu'un accord (« s », « es », « nt ») : elle reste une valeur de la phrase
ACCORD = 3
#: une phrase entière, qui ne se dit qu'à un endroit
SENTENCE = 60

#: ce que rend une fonction de mise en mots
WORDED = ("str", "str | None", "list[str]", "tuple[str, ...]")

_HOLE = re.compile(r"\{(\d+)\}")
#: un mot seul, sans accent : un code (un type de champ, une méthode HTTP), pas une phrase
_CODE = re.compile(r"[a-z_.]+|[A-Z]+")


#: le vocabulaire des écrans de la Forge : ses types de valeur sont des mots seuls (« texte », « lien »)
KIT = "plugins/forge/kit.py"


def in_scope(path: str) -> bool:
    return not path.startswith(CONSOLE) and "/console/" not in path and not path.endswith("/cli.py") \
        and path not in CONSOLE_ONLY


def renumber(text: str) -> str:
    """Les trous d'une phrase, renumérotés dans l'ordre."""
    seen = itertools.count()
    return _HOLE.sub(lambda _m: f"{{{next(seen)}}}", text)


def says_something(text: str) -> bool:
    """Des mots à traduire : plus qu'une valeur, une ponctuation ou une unité."""
    return text == "À" or bool(re.search(r"[^\W\d_]{2,}", re.sub(r"\{\w*\}", "", text)))


@dataclass
class Found:
    """Une phrase, où elle est dite, et ce que valent ses trous."""

    text: str
    places: set[str] = field(default_factory=set)
    holes: tuple[str, ...] = ()


def _strings(value: Any, depth: int = 0) -> Iterator[str]:
    """Les textes d'une constante (une table, un n-uplet de couples, un objet déclaré)."""
    if isinstance(value, Enum) or depth > 4:
        return
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for x in value.values():
            yield from _strings(x, depth + 1)
    elif isinstance(value, (list, tuple, set, frozenset)):
        for x in value:
            yield from _strings(x, depth + 1)


def _objects(module: types.ModuleType) -> Iterator[str]:
    """Les mots du serveur que portent les objets déclarés dans ce module, d'après le nom de leur champ."""
    def walk(value: Any, depth: int) -> Iterator[str]:
        if depth > 4:
            return
        if dataclasses.is_dataclass(value) and not isinstance(value, type):
            for f in dataclasses.fields(value):
                held = getattr(value, f.name, None)
                if isinstance(held, str):
                    yield from [held] if SERVER_KEYS.fullmatch(f.name) or (type(value).__name__, f.name) in TITLED else []
                else:
                    yield from walk(held, depth + 1)
        elif isinstance(value, Mapping):
            for x in value.values():
                yield from walk(x, depth + 1)
        elif isinstance(value, (list, tuple, set, frozenset)):
            for x in value:
                yield from walk(x, depth + 1)

    for name, value in vars(module).items():
        if not name.startswith("__") and not isinstance(value, (types.ModuleType, type, types.FunctionType)):
            yield from walk(value, 0)


class Reader:
    """Suit une expression jusqu'à ses textes."""

    def __init__(self) -> None:
        self.found: dict[str, Found] = {}
        self._functions: dict[Any, tuple[str, ...]] = {}
        self._walking: set[Any] = set()

    # --- ce qu'une expression peut valoir

    def texts(self, node: ast.AST | None, where: Scope, depth: int = 0) -> list[tuple[str, tuple[str, ...]]]:
        """Les textes que cette expression peut valoir, chacun avec la source de ses trous ; rien : une valeur."""
        if node is None or depth > DEPTH:
            return []
        if isinstance(node, ast.Constant):
            return [(node.value, ())] if isinstance(node.value, str) else []
        if isinstance(node, ast.JoinedStr):
            return self._joined(node, where, depth)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left, right = self.texts(node.left, where, depth + 1), self.texts(node.right, where, depth + 1)
            return self._glue([left or [("{0}", (_source(node.left),))], right or [("{0}", (_source(node.right),))]]) \
                if left or right else []
        if isinstance(node, ast.IfExp):
            return self.texts(node.body, where, depth + 1) + self.texts(node.orelse, where, depth + 1)
        if isinstance(node, ast.BoolOp):
            return [x for v in node.values for x in self.texts(v, where, depth + 1)]
        if isinstance(node, (ast.Await, ast.NamedExpr, ast.Starred)):
            return self.texts(node.value, where, depth + 1)
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            return [x for v in node.elts for x in self.texts(v, where, depth + 1)]
        if isinstance(node, ast.Dict):
            return [x for v in node.values for x in self.texts(v, where, depth + 1)]
        if isinstance(node, (ast.ListComp, ast.GeneratorExp, ast.SetComp)):
            return self.texts(node.elt, where, depth + 1)
        if isinstance(node, (ast.Name, ast.Attribute)):
            return self._named(node, where, depth)
        if isinstance(node, ast.DictComp):
            return self.texts(node.value, where, depth + 1)
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice):
            return self.texts(node.value, where, depth + 1)  # une phrase bornée (« f"…"[:300] »)
        if isinstance(node, ast.Subscript):
            return self.texts(node.value, where, depth + 1) if _resolve(node.value, where.module) is not None else []
        if isinstance(node, ast.Call):
            return self._called(node, where, depth)
        return []

    def _glue(self, parts: list[list[tuple[str, tuple[str, ...]]]]) -> list[tuple[str, tuple[str, ...]]]:
        out = [("", ())]
        for part in parts:
            out = [(a + _shift(b, len(x)), x + y) for a, x in out for b, y in part]
            if len(out) > VARIANTS:
                raise ValueError(f"trop de variantes pour une phrase : {out[0][0]!r}… — écris-la en plusieurs phrases")
        return out

    def _joined(self, node: ast.JoinedStr, where: Scope, depth: int) -> list[tuple[str, tuple[str, ...]]]:
        parts: list[list[tuple[str, tuple[str, ...]]]] = []
        for value in node.values:
            if isinstance(value, ast.Constant):
                parts.append([(str(value.value), ())])
                continue
            assert isinstance(value, ast.FormattedValue)
            inner = value.value
            branches = [inner.body, inner.orelse] if isinstance(inner, ast.IfExp) else []
            said = [b.value for b in branches if isinstance(b, ast.Constant) and isinstance(b.value, str)]
            if branches and len(said) == 2 and max(map(len, said)) > ACCORD:
                parts.append([(said[0], ()), (said[1], ())])  # deux vraies phrases, une par cas
                continue
            if isinstance(inner, ast.Name):
                known = _resolve(inner, where.module)
                if isinstance(known, str) and not where.is_local(inner.id):
                    parts.append([(known, ())])
                    continue
            within = self.texts(inner, where, depth + 1)
            if within and isinstance(inner, ast.Call) and _name(inner.func) == "plural":
                parts.append(within)  # « 3 mails déplacés » tient dans sa phrase
                continue
            for text, holes in within:
                self.keep(text, holes, where)
            parts.append([("{0}", (("w:" if any(says_something(t) for t, _h in within) else "") + _source(inner),))])
        return self._glue(parts)

    def _named(self, node: ast.Name | ast.Attribute, where: Scope, depth: int) -> list[tuple[str, tuple[str, ...]]]:
        if isinstance(node, ast.Name) and where.is_local(node.id):
            got: list[tuple[str, tuple[str, ...]]] = []
            for value in where.assigned(node.id):
                got += self.texts(value, where.without(node.id), depth + 1)
            return got
        return [(x, ()) for x in _strings(_resolve(node, where.module))]

    def _called(self, node: ast.Call, where: Scope, depth: int) -> list[tuple[str, tuple[str, ...]]]:
        func = node.func
        if isinstance(func, ast.Attribute):
            if func.attr in ("get", "pop") and _resolve(func.value, where.module) is not None:
                return self.texts(func.value, where, depth + 1) + \
                    [x for a in node.args[1:] for x in self.texts(a, where, depth + 1)]
            if func.attr in ("format", "strip", "rstrip", "capitalize", "replace", "removesuffix"):
                return self.texts(func.value, where, depth + 1)
            if func.attr == "join":
                return [x for a in node.args for x in self.texts(a, where, depth + 1)]
        if isinstance(func, ast.Name) and func.id == "plural" and len(node.args) > 1:
            # « 3 mails » : le nombre, puis le mot au singulier ou au pluriel
            return [(f"{{0}} {_shift(x, 1)}", (_source(node.args[0]), *h))
                    for a in node.args[1:] for x, h in self.texts(a, where, depth + 1)]
        if isinstance(func, ast.Name) and func.id in ("phrase", "phrases", "family"):
            return []  # sa voix : elle a son propre fichier par langue (``persona/voix.en.yaml``)
        if isinstance(func, ast.Name) and func.id == "either":
            return []  # les deux langues y sont déjà
        if isinstance(func, ast.Attribute) and func.attr == "of" and _name(func.value) == "Content":
            return self.texts(node.args[0], where, depth + 1) if node.args else []
        if isinstance(func, ast.Name) and func.id in ("str", "words", "dict", "snippet", "cap", "clip", "list", "tuple",
                                                               "sorted"):
            return [x for a in node.args[:1] for x in self.texts(a, where, depth + 1)]
        target = _resolve(func, where.module)
        if isinstance(target, types.FunctionType) and target.__module__.startswith("mika."):
            return [(x, _holes_of(x)) for x in self.function(target, depth + 1)]
        return []

    def function(self, target: types.FunctionType, depth: int) -> tuple[str, ...]:
        """Ce que rend une fonction de mise en mots : les textes de ses ``return``."""
        target = inspect.unwrap(target)
        if target in self._functions:
            return self._functions[target]
        if target in self._walking or target.__annotations__.get("return") not in WORDED:
            return ()
        self._walking.add(target)
        try:
            tree = _function_tree(target)
            if tree is None:
                return ()
            scope = Scope(importlib.import_module(target.__module__), _path_of(target), tree)
            got = [t for r in ast.walk(tree) if isinstance(r, ast.Return)
                   for t, _h in self.texts(r.value, scope, depth + 1)]
        finally:
            self._walking.discard(target)
        self._functions[target] = tuple(dict.fromkeys(got))
        return self._functions[target]

    # --- ce qu'on garde

    def keep(self, text: str, holes: tuple[str, ...], where: Scope) -> None:
        text = renumber(text)
        if not says_something(text) or text in kit.BLOCK_SHAPES or _already(text) or (
                _CODE.fullmatch(text) and where.path != KIT and (READ.match(where.path) or "maps" in where.path)):
            return
        entry = self.found.setdefault(text, Found(text, holes=holes))
        entry.places.add(where.path)

    def say(self, node: ast.AST | None, where: Scope) -> None:
        for text, holes in self.texts(node, where):
            self.keep(text, holes, where)


def _shift(text: str, by: int) -> str:
    return _HOLE.sub(lambda m: f"{{{int(m.group(1)) + by}}}", text) if by else text


def _holes_of(text: str) -> tuple[str, ...]:
    return tuple("" for _ in _HOLE.findall(text))


def _source(node: ast.AST) -> str:
    return ast.unparse(node)[:60]


@dataclass
class Scope:
    """Où une expression est écrite : son module, et la fonction qui la porte (ses noms à elle)."""

    module: types.ModuleType
    path: str
    function: ast.AST | None = None
    hidden: frozenset[str] = frozenset()

    def without(self, name: str) -> Scope:
        return Scope(self.module, self.path, self.function, self.hidden | {name})

    @functools.cached_property
    def names(self) -> dict[str, list[ast.AST]]:
        return _local_names(self.function) if self.function is not None else {}

    def is_local(self, name: str) -> bool:
        return name in self.names

    def assigned(self, name: str) -> list[ast.AST]:
        return [] if name in self.hidden else self.names.get(name, [])


def _local_names(function: ast.AST) -> dict[str, list[ast.AST]]:
    out: dict[str, list[ast.AST]] = {}
    for node in ast.walk(function):
        if isinstance(node, ast.arg):
            out.setdefault(node.arg, [])
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    out.setdefault(target.id, []).append(node.value)
                elif isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name):
                    out.setdefault(target.value.id, []).append(node.value)  # « errors[champ] = … »
                elif isinstance(target, ast.Tuple):
                    values = node.value.elts if isinstance(node.value, ast.Tuple) \
                        and len(node.value.elts) == len(target.elts) else [None] * len(target.elts)
                    for one, value in zip(target.elts, values, strict=True):
                        if isinstance(one, ast.Name):
                            out.setdefault(one.id, []).extend([value] if value is not None else [])
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)) and isinstance(node.target, ast.Name):
            out.setdefault(node.target.id, []).extend([node.value] if node.value is not None else [])
        elif isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)):
            for x in ast.walk(node.target):
                if isinstance(x, ast.Name):  # une table parcourue (« for clé, libellé in MOMENTS ») : ses textes
                    out.setdefault(x.id, []).append(node.iter)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.args \
                and isinstance(node.func.value, ast.Name) and node.func.attr in ("append", "extend", "insert"):
            out.setdefault(node.func.value.id, []).append(node.args[-1])
        elif isinstance(node, ast.NamedExpr):
            out.setdefault(node.target.id, []).append(node.value)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            out.setdefault(node.name, [])
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if isinstance(item.optional_vars, ast.Name):
                    out.setdefault(item.optional_vars.id, [])
    return out


def _resolve(node: ast.AST, module: types.ModuleType) -> Any:
    """Ce que ce nom vaut dans son module (une constante, une fonction) ; ``None`` : on ne sait pas."""
    if isinstance(node, ast.Name):
        return getattr(module, node.id, None)
    if isinstance(node, ast.Attribute):
        owner = _resolve(node.value, module)
        return getattr(owner, node.attr, None) if isinstance(owner, (types.ModuleType, type)) else None
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "dict" and node.args:
        return _resolve(node.args[0], module)
    return None


def _path_of(target: Any) -> str:
    return target.__module__.removeprefix("mika.").replace(".", "/") + ".py"


@functools.cache
def _tree(path: str) -> ast.Module:
    file = SRC / path
    return ast.parse((file if file.exists() else file.with_suffix("") / "__init__.py").read_text(encoding="utf-8"))


def forget() -> None:
    """Rendre la mémoire des sources lues (près d'un gigaoctet d'arbres) : la suite entière a un plafond."""
    _tree.cache_clear()
    wrapped.cache_clear()


def _function_tree(target: types.FunctionType) -> ast.AST | None:
    line = target.__code__.co_firstlineno
    for node in ast.walk(_tree(_path_of(target))):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == target.__name__:
            first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            if first <= line <= (node.end_lineno or node.lineno):
                return node
    return None


def checks(path: str) -> bool:
    return path in CHECKS or path.startswith(("app/me/", "app/domains/"))


def is_api(path: str) -> bool:
    """Un module qui compose les réponses de l'API par personne ou les trames d'un client : la console écartée
    (``in_scope``), tout ce qu'un domaine apporte peut y aller."""
    return path.startswith(("app/me/", "app/domains/", "adapters/web/"))


def _refused(node: ast.AST) -> ast.AST | None:
    """Ce qu'un outil refuse : ``ToolResult(ok=False, content=…)`` — le moteur le traduit pour elle."""
    if not isinstance(node, ast.Call) or _name(node.func) != "ToolResult":
        return None
    given = {kw.arg: kw.value for kw in node.keywords}
    ok = given.get("ok")
    return given.get("content") if isinstance(ok, ast.Constant) and ok.value is False else None


def _told(node: ast.AST) -> Iterator[ast.AST]:
    """Ce que rend une capacité, ``(fait, ce qu'il en est)`` : elle le lit, le moteur le traduit pour elle."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and "capability" in _decorators(node):
        for inner in ast.walk(node):
            if isinstance(inner, ast.Return) and isinstance(inner.value, ast.Tuple) and len(inner.value.elts) == 2:
                yield inner.value.elts[1]


def _decorators(node: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    return {_name(d.func) for d in node.decorator_list if isinstance(d, ast.Call)}


@functools.cache
def wrapped(*helpers: str) -> frozenset[str]:
    """Les textes français déjà donnés à ces aides (``either(fr, en)`` : l'anglais est à côté)."""
    return frozenset(
        n.args[0].value for file in SRC.rglob("*.py") for n in ast.walk(_tree(file.relative_to(SRC).as_posix()))
        if isinstance(n, ast.Call) and _name(n.func) in helpers and n.args
        and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str))


def _already(text: str) -> bool:
    """Une constante du noyau, dont l'anglais est à côté (``either``). Un mot court (« une liste ») se dit aussi
    ailleurs, sans lui : il reste au catalogue."""
    return len(text) > SENTENCE and text in wrapped("either")


def raw_answers() -> list[str]:
    """Les phrases françaises qu'un outil rend telles quelles quand tout va bien : celles-là, rien ne les traduit après
    lui, il les passe lui-même par ``localized`` ou les prend dans sa voix."""
    reader, out = Reader(), []
    done = sorted(wrapped("either", "spoken", "localized"), key=len, reverse=True)

    def bare(text: str) -> str:
        for said in done:
            text = text.replace(said, "") if len(said) > ACCORD else text
        return text

    for file in sorted(SRC.rglob("*.py")):
        path = file.relative_to(SRC).as_posix()
        for node in _tree(path).body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or "tool" not in _decorators(node):
                continue
            scope = Scope(_module(path), path, node)
            for inner in ast.walk(node):
                value = inner.value if isinstance(inner, ast.Return) else None
                if isinstance(value, ast.Call) and _name(value.func) == "ToolResult":
                    value = None if _refused(value) is not None else \
                        next((kw.value for kw in value.keywords if kw.arg == "content"), None)
                out += [f"{path}:{inner.lineno} : {text}" for text, _h in reader.texts(value, scope)
                        if says_something(bare(text))]
    return out


def _module(path: str) -> types.ModuleType:
    dotted = path.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
    return importlib.import_module(f"mika.{dotted}")


def _with_scopes(tree: ast.Module) -> Iterable[tuple[ast.AST, ast.AST | None]]:
    """Chaque nœud, avec la fonction la plus large qui le porte (les fermetures voient ses noms)."""
    def walk(node: ast.AST, function: ast.AST | None) -> Iterator[tuple[ast.AST, ast.AST | None]]:
        for child in ast.iter_child_nodes(node):
            yield child, function
            inside = child if function is None and isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else function
            yield from walk(child, inside)
    return walk(tree, None)


def collect() -> dict[str, Found]:
    """Toutes les phrases du serveur qu'un client peut montrer."""
    reader = Reader()
    for file in sorted(SRC.rglob("*.py")):
        path = file.relative_to(SRC).as_posix()
        tree = _tree(path)
        called = {_name(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
        if not in_scope(path):
            if path.startswith(CONSOLE) or not called & LOCAL:
                continue
            api, says = False, frozenset(LOCAL)
        else:
            api = is_api(path)
            says = SAYS | LOCAL | ({"ValueError"} if checks(path) else set())
        read = READ.match(path) is not None and "/inspect" not in path
        if not (called & (says | {"draft", "ToolResult", "capability"}) or api or read or HELD.match(path)):
            continue
        module = _module(path)
        scopes: dict[ast.AST | None, Scope] = {}
        for node, function in _with_scopes(tree):
            scope = scopes.setdefault(function, Scope(module, path, function))
            for told in (_refused(node), *_told(node)):
                if told is not None:
                    reader.say(told, Scope(module, path, node) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                               else scope)
            if read and isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
                for arg in node.exc.args:
                    reader.say(arg, scope)
            if read and isinstance(node, ast.Call):
                for kw in node.keywords:
                    if kw.arg in READ_KEYS:
                        reader.say(kw.value, scope)
                if _name(node.func) in ("append", "at") and path == "adapters/forge/manifest.py" and node.args:
                    reader.say(node.args[-1], scope)  # devant, le chemin du champ
            if (api or HELD.match(path)) and isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, ast.Load) \
                    and (node.id if isinstance(node, ast.Name) else node.attr).strip("_").isupper():
                for text in _strings(_resolve(node, module)):  # une phrase gardée dans une constante, où qu'elle aille
                    if FRENCH.search(text) and text not in wrapped("either"):
                        reader.keep(text, _holes_of(text), scope)
            if isinstance(node, ast.Call) and node.args and isinstance(node.func, ast.Attribute) \
                    and node.func.attr == "__init__":
                reader.say(node.args[0], scope)  # une erreur qui porte sa phrase
            if path == ENTRIES and isinstance(node, ast.Call) and _name(node.func) == "entry" and len(node.args) > 3:
                reader.say(node.args[3], scope)
            if isinstance(node, ast.Call) and _name(node.func) in says:
                for arg in node.args:
                    reader.say(arg, scope)
                for kw in node.keywords:
                    if kw.arg not in SILENT:
                        reader.say(kw.value, scope)
            elif isinstance(node, ast.Call) and _name(node.func) == "replace":  # une réponse dont on refait le message
                for kw in node.keywords:
                    if kw.arg == "message":
                        reader.say(kw.value, scope)
            elif isinstance(node, ast.Call) and _name(node.func) == "draft" and isinstance(node.func, ast.Attribute) \
                    and _name(node.func.value) == "EFFECT_PROPOSED":  # ce qu'une demande d'accord dit d'elle-même
                for kw in node.keywords:
                    if kw.arg == "summary":
                        reader.say(kw.value, scope)
            elif api and isinstance(node, ast.Dict):
                for key, value in zip(node.keys, node.values, strict=True):
                    if isinstance(key, ast.Constant) and isinstance(key.value, str) and SERVER_KEYS.fullmatch(key.value):
                        reader.say(value, scope)
    for path, name in SPOKEN:
        module = _module(path)
        for text in reader.function(getattr(module, name), 0):
            text = text.removeprefix(" — ")  # ce qui s'ajoute à la ligne : chaque morceau se traduit à part
            reader.keep(text, _holes_of(text), Scope(module, path))
    for path, names in TABLES:
        for name in names:
            for text in _strings(getattr(_module(path), name)):
                # « Toi et Léa » : ce qui ouvre la ligne prend sa majuscule (``who_words``)
                for said in {text, text[:1].upper() + text[1:]} if name.startswith("SOURCE") else (text,):
                    reader.keep(said, (), Scope(_module(path), path))
    for text in JOINED:
        reader.keep(text, _holes_of(text), Scope(_module("vocab/access.py"), "vocab/access.py"))
    for file in sorted(SRC.rglob("*.py")):
        path = file.relative_to(SRC).as_posix()
        if OBJECTS.match(path) and in_scope(path):
            for text in _objects(_module(path)):
                reader.keep(text, (), Scope(_module(path), path))
    for path, names in PAIRED:
        module = _module(path)
        for node, function in _with_scopes(_tree(path)):
            if isinstance(node, ast.Return) and isinstance(function, ast.FunctionDef) and function.name in names:
                value = node.value.elts[-1] if isinstance(node.value, ast.Tuple) else node.value
                reader.say(value, Scope(module, path, function))
    for shape in (kit.PAGE, *kit.BLOCK_SHAPES.values(), *kit.CELL_SHAPES.values(), *kit.SHAPES):
        for text in (shape.name, shape.said, *(v.said for v in (*shape.required.values(), *shape.optional.values()))):
            reader.keep(text, (), Scope(kit, "plugins/forge/kit.py"))
    return reader.found


def declared(registry: Any, forms_of: Iterable[str]) -> dict[str, str]:
    """Ce que le moteur composé déclare et qu'un écran montre : les outils et leurs familles, ce que fait une demande
    d'accord, et les champs des gestes que l'API rend en formulaires (``forms_of`` : leurs clés)."""
    out: dict[str, str] = {}

    voiced = {x for said in phrasebook.catalog().values() for x in _strings(said)}

    def keep(where: str, *texts: str) -> None:
        for text in texts:
            if text and text not in voiced and says_something(text):
                out.setdefault(text, where)

    for tool in registry.tools.values():
        keep(f"outil {tool.name}", tool.label, tool.description, condition(tool))
    for name, description in registry.bundles.items():
        if not registry.is_dynamic(name):
            keep(f"famille {name}", LABELS.bundles.get(name) or LABELS.faculties.get(name, ""), description)
    for key, spec in registry.capabilities.items():
        keep(f"capacité {key}", spec.description)
    for key in forms_of:
        for f in describe(registry.actions[key].args):
            keep(f"geste {key}", f.label, f.help, *(label for _code, label in f.choices))
    return out


def _name(func: ast.AST) -> str:
    return func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
