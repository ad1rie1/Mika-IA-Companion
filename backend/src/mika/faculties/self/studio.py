"""Essais numériques et dessins de l’atelier privé (ADR 0451).

L’arbre sert de notation. Aucun code Python n’est chargé ou exécuté. Les seules
valeurs sont des nombres et les seules sorties une grille et des mesures locales.
"""

from __future__ import annotations

import ast
import base64
import math
import operator
import struct
import zlib
from dataclasses import dataclass, field

from mika.contracts.self_ import DrawingChange
from mika.ports.llm import Image

WIDTH, HEIGHT = 32, 20
PALETTE = ("ffffff", "1f2336", "9095a5", "e7444d", "f68428",
           "ffdc49", "22965a", "43c9dc", "3053ac", "8845bc")

_BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
           ast.Div: operator.truediv, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv}
_FUNCTIONS = {"sin": math.sin, "cos": math.cos, "sqrt": math.sqrt, "abs": abs,
              "round": round, "min": min, "max": max}


type Stroke = tuple[str, tuple[int, ...], int]


@dataclass(frozen=True)
class Output:
    text: str
    strokes: tuple[Stroke, ...]

    @property
    def visual(self) -> bool:
        return bool(self.strokes)

    def image(self) -> Image:
        """Agrandir les pixels exacts soumis à la comparaison, sans service de génération."""
        def chunk(name: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

        scale = 12
        palette = [bytes.fromhex(color) * scale for color in PALETTE]
        rows = [line.partition("|")[2] for line in self.text.splitlines() if line.startswith("y")]
        pixels = b"".join((b"\x00" + b"".join(palette[int(n)] for n in row)) * scale for row in rows)
        header = struct.pack(">IIBBBBB", WIDTH * scale, HEIGHT * scale, 8, 2, 0, 0, 0)
        png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b"")
        return Image("image/png", base64.b64encode(png).decode("ascii"))


@dataclass
class _Page:
    variables: dict[str, float] = field(default_factory=lambda: {"pi": math.pi})
    pixels: list[list[int]] = field(default_factory=lambda: [[0] * WIDTH for _ in range(HEIGHT)])
    rows: list[str] = field(default_factory=list)
    strokes: list[Stroke] = field(default_factory=list)
    remaining: int = 20_000

    def spend(self, count: int = 1) -> None:
        self.remaining -= count
        if self.remaining < 0:
            raise ValueError

    def number(self, node: ast.expr) -> float:
        self.spend()
        match node:
            case ast.Constant(value=n) if type(n) in (float, int):
                result = float(n)
            case ast.Name(id=name):
                result = self.variables[name]
            case ast.UnaryOp(op=ast.USub(), operand=arg):
                result = -self.number(arg)
            case ast.BinOp(left=a, op=op, right=b):
                result = _BINARY[type(op)](self.number(a), self.number(b))
            case ast.Call(func=ast.Name(id=fn), args=args, keywords=[]) if 1 <= len(args) <= 4:
                result = _FUNCTIONS[fn](*(self.number(arg) for arg in args))
            case _:
                raise ValueError
        if not math.isfinite(result) or abs(result) > 1e9:
            raise ValueError
        return float(result)

    def put(self, x: int, y: int, color: int) -> None:
        self.spend()
        if 0 <= x < WIDTH and 0 <= y < HEIGHT:
            self.pixels[y][x] = color

    def emit(self, name: str, values: list[float]) -> None:
        if name == "print" and 1 <= len(values) <= 4 and len(self.rows) < 24:
            fields = " ".join(format(v or 0, ".8g") for v in values)
            self.rows.append(f"n{len(self.rows):02}|{fields}")
            return
        if not values or not values[-1].is_integer() or not 0 <= values[-1] < len(PALETTE):
            raise ValueError
        *args, color = map(round, values)
        if any(abs(v) > 128 for v in args):
            raise ValueError
        self.strokes.append((name, tuple(args), color))
        match name, args:
            case "dot", [x, y]:
                self.put(x, y, color)
            case "line", [x, y, end_x, end_y]:
                dx, dy = end_x - x, end_y - y
                steps = max(abs(dx), abs(dy), 1)
                for i in range(steps + 1):
                    self.put(round(x + dx * i / steps), round(y + dy * i / steps), color)
            case "rect", [x, y, w, h] if w > 0 and h > 0:
                for j in range(max(y, 0), min(y + h, HEIGHT)):
                    for i in range(max(x, 0), min(x + w, WIDTH)):
                        self.put(i, j, color)
            case "disk", [x, y, r] if r >= 0:
                for j in range(max(y - r, 0), min(y + r + 1, HEIGHT)):
                    for i in range(max(x - r, 0), min(x + r + 1, WIDTH)):
                        if (i - x) ** 2 + (j - y) ** 2 <= r * r:
                            self.put(i, j, color)
            case _:
                raise ValueError

    def run(self, body: list[ast.stmt], depth: int = 0) -> None:
        for stmt in body:
            self.spend()
            match stmt:
                case ast.Assign(targets=[ast.Name(id=name)], value=value):
                    self.variables[name] = self.number(value)
                case ast.For(target=ast.Name(id=name), body=loop, orelse=[],
                             iter=ast.Call(func=ast.Name(id="range"), args=[n], keywords=[])) if depth < 2:
                    count = self.number(n)
                    if not count.is_integer() or not 1 <= count <= 128:
                        raise ValueError
                    for i in range(int(count)):
                        self.variables[name] = float(i)
                        self.run(loop, depth + 1)
                case ast.Expr(value=ast.Call(func=ast.Name(id=fn), args=args, keywords=[])):
                    self.emit(fn, [self.number(arg) for arg in args])
                case _:
                    raise ValueError


def render(source: str) -> Output | None:
    if not 0 < len(source) <= 600 or not source.isascii() or "#" in source:
        return None
    page = _Page()
    try:
        page.run(ast.parse(source).body)
    except (ArithmeticError, KeyError, RecursionError, SyntaxError, TypeError, ValueError):
        return None
    if page.strokes:
        page.rows.extend(f"y{j:02}|" + "".join(map(str, row)) for j, row in enumerate(page.pixels))
    return Output("\n".join(page.rows), tuple(page.strokes)) if page.rows else None


def drawing_change(a: Output, b: Output) -> DrawingChange:
    """Comparer les arguments réellement tracés, sans deviner le geste d’après les pixels."""
    if len(a.strokes) != len(b.strokes):
        return ""
    geometry = color = False
    for (name, args, ink), (other, values, tint) in zip(a.strokes, b.strokes, strict=True):
        if name != other:
            return ""
        geometry |= args != values
        color |= ink != tint
    if geometry == color:  # changements mêlés ou aucune différence
        return ""
    return "geometry" if geometry else "color"


def evidence(a: str, b: str, left: str, right: str) -> tuple[tuple[int, int], tuple[int, int]] | None:
    """Même ligne de sortie ou de pixels, et une différence observable sur cette ligne."""
    x, y = left.strip(), right.strip()
    if x == y or x[:4] != y[:4] or x not in a.splitlines() or y not in b.splitlines():
        return None
    return (a.index(x), a.index(x) + len(x)), (b.index(y), b.index(y) + len(y))
