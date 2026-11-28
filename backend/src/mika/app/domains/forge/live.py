"""La part des apps de la Forge dans le direct (ADR 0308, 0322) : ce qui change leurs écrans, et qui le voit.

- **Une app écrit dans sa base** (un geste d'une personne, un service qui a tourné) : l'hôte le dit une fois l'appel
  fini (``on_write``, que le câblage mène ici comme une base tenue à côté : un ``Change`` du sujet ``apps``). La touche
  nomme l'app, et ne va qu'à qui l'ouvre par ce canal (``reach.seen`` : la règle même des routes).
- **Ce qui change la liste ou qui voit une app** (une version écrite, une app allumée ou éteinte, ses accès réglés) part
  sans clé, à toutes : chacune relit ses apps, et celle qui en perd une le sait aussi.
"""

from __future__ import annotations

from typing import Any

from mika.app.domains.domain import LivePart
from mika.app.domains.forge import reach
from mika.app.me.touches import EVERYONE, Touch
from mika.plugins.forge import ACCESS_SET, SWITCHED, WRITTEN
from mika.ports.changes import APPS, Change

#: à qui va une touche d'une app : à qui l'ouvre par ce canal
APP = "app"
#: ce qui change la liste des apps ou qui en voit une : à toutes, sans clé
LISTING = frozenset(t.name for t in (WRITTEN, SWITCHED, ACCESS_SET))


def _forge(e: Any, frame: Any, kernel: Any) -> list[Touch]:
    return [Touch(APPS, EVERYONE)] if e.type.name in LISTING else []


def from_change(change: Change) -> list[Touch]:
    """Une app a écrit dans sa base : son nom."""
    return [Touch(APPS, APP, keys=tuple(change.keys))]


def judge(reader: Any, t: Touch) -> tuple[bool, tuple[str, ...]]:
    """Les apps qu'elle ouvre par ce canal, lues une fois par personne et par envoi."""

    def read() -> frozenset[str]:
        call = reader.call
        return reach.seen(call.frame, call.kernel.ports, call.me, reader.channel)

    seen = reader.once(APP, read, frozenset())
    kept = tuple(k for k in t.keys if k in seen)
    return bool(kept), kept


class Writes:
    """Les écritures des apps dans leurs bases, vues comme une base tenue à côté du journal (``on_change`` : le
    service du direct s'y abonne) : chacune devient un ``Change`` du sujet ``apps`` qui nomme l'app."""

    def __init__(self, host: Any) -> None:
        self.host = host

    def on_change(self, fn: Any) -> None:
        self.host.on_write(lambda app: fn(Change(APPS, keys=(app,))))


LIVE = LivePart(events={"forge": _forge}, changes={APPS: from_change}, judge={APP: judge})
