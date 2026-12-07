"""L'enregistreur d'écran du bastion (ADR 0334) : une session, au format asciicast v2, compressée (gzip).

- **Ce qui s'écrit** : un en-tête (la taille du terminal, l'heure du début, le titre), puis des événements datés en
  secondes depuis le début — ce que la machine a affiché (``o``), un changement de taille (``r``), un repère (``m`` :
  « commande repérée : … », « injection de <nom d'entrée> »). Ce qu'on tape n'est pas enregistré : l'écran en montre
  l'écho, et un mot de passe tapé sans écho n'a rien à y faire.
- **Tout passe par le masque** avant d'être écrit (``contracts/bastion.py::StreamMask``) : les valeurs données au
  départ (les secrets des comptes de la machine), celles qu'une injection ajoute en route, et les formes connues. Un
  repère ne porte jamais une valeur : le nom d'une entrée, une commande masquée.
- **Relisible en cours** : chaque écriture est vidée en un point de synchronisation (``Z_SYNC_FLUSH``) au plus tard
  toutes les ``FLUSH_S`` secondes, et à chaque repère ; ``read_cast`` lit un fichier entier ou pas encore fermé
  jusqu'à son dernier événement complet.

Le chemin du fichier est donné par l'appelant (la base du bastion le tient, sous le dossier de données ``bastion/``).
"""

from __future__ import annotations

import codecs
import gzip
import json
import time
import zlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mika.contracts.bastion import StreamMask, masked
from mika.ports.ssh import TERM

#: le format
VERSION = 2
OUTPUT, RESIZE, MARKER = "o", "r", "m"
#: vider vers le disque au plus tard toutes les tant de secondes
FLUSH_S = 1.0
#: ce qu'un repère dit au plus (caractères)
MARKER_MAX = 300
#: ce qu'un fichier relu donne au plus (octets décompressés)
READ_MAX = 256 * 1024 * 1024


def command_marker(command: str, forms: Iterable[str] = ()) -> str:
    """Le repère d'une commande repérée : la commande masquée, sur une ligne, bornée."""
    flat = " ".join(masked(command, tuple(forms)).split())
    return f"commande repérée : {flat}"[:MARKER_MAX]


def rebound_marker(command: str, forms: Iterable[str] = (), *, name: str = "") -> str:
    """Le repère, dans l'écran d'une personne, d'une commande que Mika lance en rebond sur sa session (sur son propre
    canal : elle n'apparaît pas dans le shell) : son nom (celui de sa persona, que l'appelant donne), la commande
    masquée, sur une ligne, bornée."""
    flat = " ".join(masked(command, tuple(forms)).split())
    who = " ".join(name.split())
    return f"{who} (rebond) : {flat}"[:MARKER_MAX] if who else f"rebond : {flat}"[:MARKER_MAX]


def typed_marker(command: str, forms: Iterable[str] = (), *, name: str = "") -> str:
    """Le repère, dans l'écran d'une personne, d'une commande que Mika tape dans son shell (ADR 0343 : elle s'y voit
    s'écrire, le repère dit qui l'a tapée) : son nom (celui de sa persona, que l'appelant donne), la commande
    masquée, sur une ligne, bornée."""
    flat = " ".join(masked(command, tuple(forms)).split())
    who = " ".join(name.split())
    return f"{who} (tapé) : {flat}"[:MARKER_MAX] if who else f"tapé : {flat}"[:MARKER_MAX]


def injection_marker(entry_name: str) -> str:
    """Le repère d'une injection : le nom de l'entrée du coffre, jamais sa valeur."""
    return f"injection de {' '.join(entry_name.split())}"[:MARKER_MAX]


class Recorder:
    """L'écran d'une session, enregistré au fil de l'eau. ``hide`` : les valeurs à masquer dès le départ ;
    ``started`` : l'heure du début (s, pour l'en-tête) ; ``monotonic`` : l'horloge des événements."""

    def __init__(self, path: Path, *, cols: int, rows: int, started: float, title: str = "", term: str = TERM,
                 hide: Iterable[str] = (), monotonic: Callable[[], float] = time.monotonic) -> None:
        self._mask = StreamMask(hide)
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._monotonic = monotonic
        self._t0 = monotonic()
        self._flushed = self._t0
        path.parent.mkdir(parents=True, exist_ok=True)
        self._raw = path.open("wb")
        self._gz = gzip.GzipFile(fileobj=self._raw, mode="wb", mtime=0)
        self.path = path
        self._closed = False
        header = {"version": VERSION, "width": max(1, int(cols)), "height": max(1, int(rows)),
                  "timestamp": int(started), "env": {"TERM": term}}
        if title:
            header["title"] = masked(title)[:MARKER_MAX]
        self._line(header)
        self._flush()

    @property
    def closed(self) -> bool:
        return self._closed

    def hide(self, values: Iterable[str]) -> None:
        """Des valeurs de plus à masquer (une injection en cours de session) : avant qu'elles s'affichent."""
        self._mask.add(values)

    def _at(self) -> float:
        return round(self._monotonic() - self._t0, 6)

    def _line(self, item: Any) -> None:
        self._gz.write(json.dumps(item, ensure_ascii=False).encode("utf-8") + b"\n")

    def _event(self, kind: str, data: str) -> None:
        if not self._closed:
            self._line([self._at(), kind, data])

    def _flush(self) -> None:
        self._gz.flush(zlib.Z_SYNC_FLUSH)
        self._raw.flush()
        self._flushed = self._monotonic()

    def _drain(self) -> None:
        """Ce que le masque retenait en attendant la suite, écrit (masqué) : avant un repère, un changement de
        taille, la fin."""
        rest = self._mask.flush()
        if rest:
            self._event(OUTPUT, rest)

    def output(self, data: bytes | str) -> None:
        """Ce que la machine a affiché."""
        if self._closed:
            return
        text = self._decoder.decode(data) if isinstance(data, bytes) else data
        shown = self._mask.feed(text)
        if shown:
            self._event(OUTPUT, shown)
        if self._monotonic() - self._flushed >= FLUSH_S:
            self._flush()

    def pause(self) -> None:
        """Le flux s'est tu (une commande finie, un long silence) : ce que le masque retenait part, masqué."""
        if not self._closed:
            self._drain()
            self._flush()

    def settle(self) -> None:
        """Le flux se tait un instant : ce qui ne peut plus commencer un secret part (une invite ne reste pas en
        attente) ; le début possible d'une valeur reste retenu (``StreamMask.settle``)."""
        if not self._closed:
            shown = self._mask.settle()
            if shown:
                self._event(OUTPUT, shown)
            self._flush()

    @property
    def holding(self) -> bool:
        """Le masque retient encore quelque chose (``settle`` l'a gardé)."""
        return self._mask.holding

    def resize(self, cols: int, rows: int) -> None:
        if self._closed:
            return
        self._drain()
        self._event(RESIZE, f"{max(1, int(cols))}x{max(1, int(rows))}")
        self._flush()

    def marker(self, label: str) -> None:
        """Un repère, masqué, sur une ligne."""
        if self._closed:
            return
        self._drain()
        self._event(MARKER, " ".join(masked(label, self._mask.forms).split())[:MARKER_MAX])
        self._flush()

    def command(self, text: str) -> None:
        """Une commande repérée (tapée par une personne, ou lancée par elle)."""
        self.marker(command_marker(text, self._mask.forms))

    def injected(self, entry_name: str, values: Iterable[str] = ()) -> None:
        """Une injection : ses valeurs rejoignent le masque **avant** qu'elles ne partent, le repère dit le nom de
        l'entrée."""
        self.hide(values)
        self.marker(injection_marker(entry_name))

    def close(self) -> None:
        if self._closed:
            return
        tail = self._decoder.decode(b"", final=True)
        shown = self._mask.feed(tail) + self._mask.flush()
        if shown:
            self._event(OUTPUT, shown)
        self._closed = True
        self._gz.close()
        self._raw.close()

    def __enter__(self) -> Recorder:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


@dataclass(frozen=True, slots=True)
class Cast:
    """Un enregistrement relu : son en-tête, ses événements ``(t, sorte, données)``, et s'il était fini (le fichier
    fermé) ou relu en cours."""

    header: dict[str, Any] = field(default_factory=dict)
    events: tuple[tuple[float, str, str], ...] = ()
    complete: bool = False


def read_cast(path: Path, *, limit: int = READ_MAX) -> Cast:
    """Un enregistrement relu, fini ou en cours : jusqu'à son dernier événement complet. ``OSError`` s'il n'existe
    pas ; un fichier illisible rend ce qui s'en lisait."""
    data = path.read_bytes()
    inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        text = inflater.decompress(data, limit)
    except zlib.error:
        text = b""
    complete = inflater.eof
    lines = text.split(b"\n")[:-1]  # chaque ligne finit par un saut : ce qui suit le dernier n'est pas fini
    header: dict[str, Any] = {}
    events: list[tuple[float, str, str]] = []
    for i, raw in enumerate(lines):
        if not raw.strip():
            continue
        try:
            item = json.loads(raw)
        except ValueError:
            continue
        if i == 0 and isinstance(item, dict):
            header = item
        elif isinstance(item, list) and len(item) == 3:
            events.append((float(item[0]), str(item[1]), str(item[2])))
    return Cast(header, tuple(events), complete)


def screen_text(cast: Cast) -> str:
    """Ce que l'écran a affiché, bout à bout (pour chercher dans un enregistrement)."""
    return "".join(data for _t, kind, data in cast.events if kind == OUTPUT)


__all__ = ["FLUSH_S", "MARKER", "MARKER_MAX", "OUTPUT", "READ_MAX", "RESIZE", "VERSION", "Cast", "Recorder",
           "command_marker", "injection_marker", "read_cast", "rebound_marker", "screen_text", "typed_marker"]
