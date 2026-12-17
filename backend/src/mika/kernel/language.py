"""La langue de cette installation, choisie par la machine (ADR 0380, 0381).

``MIKA_LANGUAGE`` : ``fr`` (défaut) ou ``en``, dans ``.env`` en local, dans ``/etc/mika/mika.env`` en service. Elle vaut
pour tout ce que Mika lit et dit : sa voix (``persona/voix.en.yaml``), sa persona (``persona/mika.en.yaml``), les
textes du code (``mika/lang/en``, ``kernel/translate.py``) et les écrans des clients, qui la lisent dans
``/auth/whoami``. Une seule langue d'un bout à l'autre : un modèle à qui on parle dans deux langues à la fois raisonne
moins bien. Restent en français : la console et les journaux techniques, que seul qui l'installe lit, et ce qui est
déjà écrit (ses souvenirs, son journal).

Lue une fois : des mots de sa voix se lisent dès l'import (``mika/__main__.py`` charge donc ``.env`` avant tout autre
module). La changer demande un redémarrage."""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from pathlib import Path

log = logging.getLogger("mika.language")

LANGUAGE_ENV = "MIKA_LANGUAGE"
FRENCH, ENGLISH = "fr", "en"
#: les langues qui ont leur voix, leur persona et leurs textes ; la première est celle du moteur
LANGUAGES = (FRENCH, ENGLISH)


def configured() -> str:
    """La langue que l'environnement demande (``EN``, ``en_GB`` et ``en-GB`` valent ``en``) ; une autre : le français,
    dit au journal."""
    return _read(os.environ.get(LANGUAGE_ENV, "").strip())


@lru_cache(maxsize=8)
def _read(asked: str) -> str:
    code = asked.lower().replace("_", "-").split("-", 1)[0]
    if not code:
        return FRENCH
    if code in LANGUAGES:
        return code
    log.warning("langue : « %s » n'est pas une langue connue (%s) : %s reste — %s, ADR 0380", asked,
                ", ".join(LANGUAGES), FRENCH, LANGUAGE_ENV)
    return FRENCH


def english() -> bool:
    return configured() == ENGLISH


def spoken_file(path: Path) -> Path:
    """Ce fichier dans la langue de l'installation : ``voix.yaml``, et ``voix.en.yaml`` à côté de lui."""
    language = configured()
    return path if language == FRENCH else path.with_suffix(f".{language}{path.suffix}")


def either(french: str, in_english: str) -> str:
    """Un mot du noyau lui-même, qui n'a ni voix ni catalogue : ses deux langues côte à côte."""
    return in_english if english() else french


#: entre qui parle et ce qui est dit (« Tom : … ») ; entre deux éléments d'une liste (« … ; … »)
COLON = either(" : ", ": ")
SEMICOLON = either(" ; ", "; ")


def quoted(text: str) -> str:
    """Un titre, un nom entre guillemets, à la façon de la langue : « Vitrine », “Vitrine”."""
    return f"“{text}”" if english() else f"« {text} »"


def numbered(number: object) -> str:
    """Un numéro : « n° 3 », “no. 3”."""
    return f"{either('n°', 'no.')} {number}"


def also(words: str) -> str:
    """Les mots anglais qu'une expression régulière reconnaît en plus des français (« |married|divorced »), quand
    l'installation est en anglais ; rien sinon. Les français restent : ce qu'on lui a écrit avant l'est."""
    return f"|{words}" if english() else ""
