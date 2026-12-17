"""Chemins de l'installation."""

from __future__ import annotations

from pathlib import Path

from mika.kernel.language import spoken_file

ROOT = Path(__file__).resolve().parents[3]
#: sa persona livrée, dans la langue de l'installation (ADR 0381 : ``mika.en.yaml``)
PERSONA = spoken_file(ROOT / "persona" / "mika.yaml")
