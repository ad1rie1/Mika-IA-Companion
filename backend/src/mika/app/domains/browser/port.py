"""Sa part du port d'entrée (ADR 0402, 0310) : qui décide de ce que Mika fait dans un navigateur, et ce que sa carte
décide d'autre.

**Qui accepte** (``decides``) : la personne dont c'est le navigateur, elle seule — ni un opérateur ni une autre
propriétaire à sa place, quelle que soit la route (la carte du chat, l'API par personne, la console). **« Accorder
30 min »** (``choices``) : sur une carte ordinaire (l'action ``browser.accorder_30_min``, au nom de qui décide), jamais
sur ce qui engage, dont la carte n'offre qu'Accorder ou Refuser.
"""

from __future__ import annotations

from mika.app.domains.domain import PortPart
from mika.contracts import browser as c

PORT = PortPart(decides=dict.fromkeys(c.CAPABILITIES, c.decides),
                choices={c.ACT: {c.GRANT_CHOICE: "browser.accorder_30_min"}})

__all__ = ["PORT"]
