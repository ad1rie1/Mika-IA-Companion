"""Le contrat du navigateur (ADR 0402) : à qui ses outils servent.

Le navigateur est celui de la personne en face, reconnue, en tête-à-tête (``person_here``) : ses onglets, ses sites, ses
connexions. Ses outils forment une seule famille (``BUNDLE``), celle dont les droits disent qui peut s'en servir.
"""

from __future__ import annotations

from typing import Any

from mika.vocab.access import ACCOUNT, AT_OWNER, situation
from mika.vocab.episodes import is_work_target

OWNER = "browser"
#: la famille de ses outils, et le nom de son port
BUNDLE = PORT = "browser"
#: le port de ce que chaque personne règle du sien : la clé de son extension, ses sites
DESK = "browser_desk"


def person_here(frame: Any) -> str:
    """La clé de qui a son navigateur ici : la personne en face, reconnue, en tête-à-tête ; vide sinon — une inconnue,
    un salon, elle seule, un travail."""
    ep, audience = frame.episode, frame.audience
    target = (ep.target if ep is not None else None) or ""
    kind = ep.kind if ep is not None else ""
    person = getattr(audience, "person", "") or ""
    if not target or is_work_target(target) or not person:
        return ""
    return person if situation(audience, kind) in (AT_OWNER, ACCOUNT) else ""
