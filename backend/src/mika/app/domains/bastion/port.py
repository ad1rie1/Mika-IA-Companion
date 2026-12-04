"""Sa part du port d'entrée (ADR 0333, 0310) : qui décide d'une carte du bastion, et ce qu'elle décide d'autre.

**Qui accepte un acte de Mika sur une machine** (``decides``) : le seul propriétaire de la machine (``owner`` de la
demande) — ni une personne qui l'a en partage, même Administrer, ni un opérateur à sa place (ADR 0331, 0334), quelle
que soit la route (la carte du chat, l'API par personne, la console : le port le tient pour toutes). **Ce que sa carte
décide d'autre** (``choices``) : « Accorder 30 min » sur une carte normale (``trente`` : l'action
``bastion.accorder_30_min``, au nom de qui décide) — jamais sur une commande sensible, dont la carte n'offre
qu'Accorder ou Refuser.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from mika.app.domains.domain import PortPart
from mika.contracts import bastion as bastion_c
from mika.contracts import identity as identity_c
from mika.ports.bastion import person_key


def owner_decides(frame: Any, args: Mapping[str, Any], by: str) -> bool:
    """Seul le propriétaire de la machine (``owner`` de la demande) l'accepte : l'adresse qui décide doit être une des
    siennes."""
    owner = person_key(str(args.get("owner") or ""))
    who = person_key(str(frame.get(identity_c.PERSON(by)) or by)) if by else ""
    return bool(owner) and who == owner


PORT = PortPart(decides=dict.fromkeys(bastion_c.CAPABILITIES, owner_decides),
                choices={bastion_c.RUN: {bastion_c.GRANT_CHOICE: "bastion.accorder_30_min"}})

__all__ = ["PORT", "owner_decides"]
