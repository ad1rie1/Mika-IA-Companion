"""Le fil d'une machine (ADR 0343) : ``POST /api/moi/serveurs/machines/<id>/fil`` lie un fil de travail du mode pro
à une machine, pour la personne qui le demande — celui que le panneau « Mika » de son terminal ouvre.

- **Qui** : une machine qu'elle a (la sienne, ou partagée ; sinon 404, comme le reste), en mode pro, donc opératrice
  (403 ``pro_only``) ; un identifiant de fil aux règles de ceux du chat (400) ; une machine où Mika n'est pas
  Invisible à ses yeux (409 ``invisible`` : pas de fil).
- **Comment** : l'action ``bastion.lier_fil`` de son plugin, au nom de son adresse, qui écrit ``bastion.strand_bound``
  (auditée ``moi.bastion.lier_fil``). Le fil d'une machine se relit à l'ouverture du terminal (``ready.strand``).
"""

from __future__ import annotations

from typing import Any

from mika.adapters.web.protocol import strand_id
from mika.app.domains.bastion.reach import me_key, opened_machine, store_of
from mika.app.me.api import Call, Denied, form
from mika.plugins.bastion.presence import visible_to

#: l'action de son plugin qui lie le fil
BIND_ACTION = "bastion.lier_fil"
PRO_ONLY, INVISIBLE_HERE = "pro_only", "invisible"


async def bind(call: Call) -> dict[str, Any]:
    """``POST …/machines/<id>/fil`` ``{"strand": "<id du fil>"}`` → ``{"strand": "…"}``."""
    machine, _access = opened_machine(call, call.request.path_params["machine"])
    if not call.me.operator:
        raise Denied(403, "Le fil d'une machine est un fil du mode pro, réservé aux opérateurs.", code=PRO_ONLY)
    strand = strand_id(call.arg("strand", limit=100))
    if strand is None:
        raise Denied(400, "« strand » : un identifiant de fil (lettres, chiffres, _ et -, 40 au plus).",
                     {"strand": "identifiant de fil invalide"})
    if not visible_to(store_of(call), call.frame, machine, me_key(call)):
        raise Denied(409, "Sur cette machine, son niveau pour toi est Invisible : pas de fil.", code=INVISIBLE_HERE)
    outcome = await call.act(BIND_ACTION, form(fixed={"machine": str(machine.id), "strand": strand}))
    if not outcome.ok:
        raise Denied(409, outcome.message)
    return {"strand": strand}


__all__ = ["BIND_ACTION", "INVISIBLE_HERE", "PRO_ONLY", "bind"]
