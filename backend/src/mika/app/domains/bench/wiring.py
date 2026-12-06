"""Le câblage de l'établi (ADR 0335) : le port ``bench``, un dossier par personne sous ``etablis/``, dans la cage de
l'atelier."""

from __future__ import annotations

from mika.adapters.bench import BwrapBench
from mika.app.wiring import Wiring
from mika.contracts.bench import PORT


def wire(w: Wiring) -> None:
    """Avant le noyau : les établis."""
    w.ports[PORT] = BwrapBench(w.data / "etablis")
