"""La langue des interfaces, choisie par la machine (ADR 0380).

``MIKA_LANGUAGE`` : ``fr`` (défaut) ou ``en``, dans ``.env`` en local, dans ``/etc/mika/mika.env`` en service. Le
serveur la dit à ses clients dans ``/auth/whoami`` ; ils la lisent avant d'afficher quoi que ce soit, donc un
redémarrage du serveur suffit, sans reconstruire le client. Elle ne change ni la langue que Mika parle, ni la console,
ni sa mémoire : le moteur écrit et pense en français."""

from __future__ import annotations

import logging
import os

from mika.adapters.web.app import DEFAULT_LANGUAGE

log = logging.getLogger("mika.language")

LANGUAGE_ENV = "MIKA_LANGUAGE"
#: les langues dont les clients ont un catalogue
LANGUAGES = ("fr", "en")


def configured() -> str:
    """La langue que l'environnement demande (``EN``, ``en_GB`` et ``en-GB`` valent ``en``) ; une autre : le français,
    dit au journal."""
    asked = os.environ.get(LANGUAGE_ENV, "").strip()
    if not asked:
        return DEFAULT_LANGUAGE
    code = asked.lower().replace("_", "-").split("-", 1)[0]
    if code in LANGUAGES:
        return code
    log.warning("langue : « %s » n'est pas une langue des interfaces (%s) : %s reste — %s, ADR 0380", asked,
                ", ".join(LANGUAGES), DEFAULT_LANGUAGE, LANGUAGE_ENV)
    return DEFAULT_LANGUAGE
