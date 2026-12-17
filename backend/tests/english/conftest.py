"""Les tests d'une installation en anglais (``MIKA_LANGUAGE=en``, ADR 0381).

Des phrases se lisent dès l'import : la langue ne se change pas au milieu d'une suite. Ce dossier ne se collecte donc
qu'en anglais ; la suite ordinaire le lance dans un processus à part (``tests/unit/test_english_installation.py``). À la
main : ``MIKA_LANGUAGE=en .venv/bin/python -m pytest tests/english``."""

from __future__ import annotations

from mika.kernel.language import english

collect_ignore_glob = [] if english() else ["test_*.py"]
