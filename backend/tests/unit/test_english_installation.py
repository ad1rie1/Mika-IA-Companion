"""Une installation en anglais se compose, parle et travaille (ADR 0381) : ``tests/english``, dans un processus qui a
``MIKA_LANGUAGE=en`` avant son premier import."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]


@pytest.mark.slow
def test_an_english_installation_works(tmp_path: Path) -> None:
    got = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--basetemp={tmp_path / 'en'}",
                          "tests/english"], cwd=BACKEND, env={**os.environ, "MIKA_LANGUAGE": "en"}, capture_output=True,
                         text=True, timeout=600, check=False)
    assert got.returncode == 0, got.stdout[-6000:] + got.stderr[-2000:]
