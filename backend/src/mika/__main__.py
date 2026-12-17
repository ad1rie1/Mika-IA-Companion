"""``python -m mika`` et la commande ``mika``. Le ``.env`` du dossier courant entre dans l'environnement **avant** tout
le reste : des mots de sa voix se lisent dès l'import, et leur langue en dépend (``vocab/language.py``, ADR 0381)."""

import sys

from mika.app import envfile

envfile.load()  # sans rien écraser (jamais dans les tests : MIKA_ENV_FILE vide)

from mika.app.cli import main  # noqa: E402 — après l'environnement

if __name__ == "__main__":
    sys.exit(main())
