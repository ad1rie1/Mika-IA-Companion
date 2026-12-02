"""Sa part du port d'entrée (ADR 0329, 0310) : les petites bulles de ses paroles — une entrée du coffre qu'elle a
passée (``vault``), le code 2FA du moment (``vault_code``) —, relues dans ce qu'elle vit (``plugins/vault``,
``VaultState.passes``) et réunies par ``app/mindport.py::KernelPort.notes`` à celles des autres domaines.

Le texte d'une bulle est le nom de l'entrée (un contenu : vide une fois oublié) ; ce qu'elle ouvre (``ref``) est la
carte (``c<n>``), tant qu'elle vaut, ou l'entrée (``e<n>``) pour qui l'a déjà — l'API par personne la sert à sa session
(``GET /api/moi/coffre/cartes/<ref>``). Tant qu'un accord attend (une entrée passée à quelqu'un qui ne l'avait pas), ou
s'il est refusé, rien n'est passé : pas de bulle.

**Qui accepte une demande du coffre** (``decides``) : son seul propriétaire — jamais un opérateur à sa place (ADR
0329), quelle que soit la route (la console, la carte du chat, l'ancienne route des opérateurs : le port le tient pour
toutes). **Ce que sa carte décide d'autre** (``choices``) : faire passer une entrée en la partageant durablement
(``share`` : l'action ``vault.partager_durablement``, au nom de qui décide).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from mika.app.domains.domain import PortPart
from mika.contracts import identity as identity_c
from mika.contracts import vault as vault_c
from mika.contracts.entry import MessageNote
from mika.ports.vault import person_key

#: l'autre décision d'une carte « faire passer » (la trame ``approval``) : la partager durablement
SHARE = "share"


def notes(kernel: Any, store: Any, ids: Sequence[str]) -> list[MessageNote]:
    """Les bulles des références du coffre parmi ``ids`` (``vault:<n>``, ``vault_code:<n>``), dans leur ordre."""
    wanted = {ref: got for ref in ids if (got := vault_c.note_of(ref)) is not None}
    state = kernel.mind.root.slices.get(vault_c.OWNER) if wanted else None
    if state is None:
        return []
    passes = {ref: state.passes.get(key) for ref, (_kind, key) in wanted.items()}
    names = store.content([p.name_ref for p in passes.values() if p is not None and p.name_ref])
    now = kernel.mind.clock.now()
    out = []
    for ref, (kind, _key) in wanted.items():
        p = passes[ref]
        if p is None:
            continue
        name = names.get(p.name_ref) if p.name_ref else None  # None : oublié
        opens = name is not None and (not p.card or p.expires > now)
        out.append(MessageNote(id=ref, kind=kind, text=name or "", at=p.at // 1000,
                               ref=vault_c.card_ref(p.card, p.entry) if opens else ""))
    return out


def owner_decides(frame: Any, args: Mapping[str, Any], by: str) -> bool:
    """Seul le propriétaire de l'entrée (``owner`` de la demande) l'accepte : l'adresse qui décide doit être une des
    siennes."""
    owner = person_key(str(args.get("owner") or ""))
    who = person_key(str(frame.get(identity_c.PERSON(by)) or by)) if by else ""
    return bool(owner) and who == owner


PORT = PortPart(notes=notes, decides=dict.fromkeys(vault_c.CAPABILITIES, owner_decides),
                choices={vault_c.PASS: {SHARE: "vault.partager_durablement"}})
