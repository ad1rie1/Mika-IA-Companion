"""Sa part de la file « À valider » (ADR 0177, 0310, 0334) : ce que le bastion dit d'une demande — une commande sur une
machine « Sur accord » (``bastion.run``), une commande sensible (``bastion.sensitive``), une procédure proposée
(``bastion.propose``, dans l'historique : elle n'a pas de carte), un ping, un scan ou un échange par un relais (``bastion.measure``, ``bastion.exchange``,
ADR 0392 : son propriétaire seul en décide).

- **Qui décide** (``deciders``) : une carte du bastion ne se décide que par le propriétaire de la machine (ADR 0331) ;
  ce qu'elle tape dans le shell d'une personne, par cette personne (``decider_key``, ADR 0343).
  Pour un opérateur qui ne l'est pas, la file la montre en lecture seule (« Attend Léa ») : il peut au plus l'arrêter
  (``inspector/pages/actions.py::approve``). Il ne décide jamais un accord à la place du propriétaire.
- **Ce qu'il peut décider en plus** (``choices``) : sur une commande qui n'est pas sensible ni tapée dans un shell,
  « Accorder 30 min »
  (``bastion.accorder_30_min``), à côté d'« Approuver » et de « Refuser » — seulement à son propriétaire (l'action le
  revérifie : ``plugins/bastion/actions.py::waiting_for``).
- **Sa source** (``sources``) : la machine ou le relais (sa fiche), la session sur laquelle elle rebondit, la procédure, la personne
  pour qui elle agit ; **ce qu'elle concerne** (``contexts``, le contexte ``bastion:<machine>``) : « toi · vps ».
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from mika.app.domains.domain import QueuePart
from mika.app.handmade.approval_sources import Concern, arg
from mika.contracts import identity as identity_c
from mika.contracts.bastion import BY_RELAY, OP_TYPE, PROPOSE, RUN, SENSITIVE, decider_key
from mika.inspector.pages.subjects import subject_url
from mika.inspector.ui import UI
from mika.plugins.bastion.inspect import KIND, SESSION_KIND, machine_key, name_of, store_of, viewer
from mika.plugins.bastion.inspect_relays import RELAY_KIND, relay_at
from mika.ports.bastion import person_key


def _owner(args: Mapping[str, Any]) -> str:
    return person_key(arg(args, "owner"))


def _short(frame: Any, person: str) -> str:
    return name_of(frame, person).split(" ", 1)[0] or person


def decider(ui: UI, args: Mapping[str, Any], handle: str) -> str:
    """Qui décide d'une carte du bastion, quand ce n'est pas l'opérateur ``handle`` : le prénom du propriétaire de la
    machine (de la personne dont c'est le shell, pour ce qu'elle y tape) ; vide quand l'opérateur l'est."""
    owner = decider_key(args)
    frame = ui.kernel.mind.frame()
    me = person_key(str(frame.get(identity_c.PERSON(handle)) or handle)) if handle else ""
    if not owner or owner == me:
        return ""
    return _short(frame, owner)


def choices(ui: UI, args: Mapping[str, Any], handle: str) -> list[tuple[str, Mapping[str, Any], str]]:
    """« Accorder 30 min », à côté d'« Approuver » et de « Refuser » — pour le propriétaire de la machine seul, et
    jamais sur une commande sensible (``deciders`` n'y mène pas : sa capacité seule l'offre)."""
    if decider(ui, args, handle) or arg(args, "op") == OP_TYPE:
        return []
    return [("bastion.accorder_30_min", {}, "Accorder 30 min")]


def sources(ui: UI, args: Mapping[str, Any]) -> list[tuple[str, str]]:
    """La machine que la demande nomme, la session sur laquelle elle rebondit, la procédure, la personne."""
    store = store_of(ui.kernel.ports)
    raw = arg(args, "machine")
    m = store.machine(int(raw)) if store is not None and raw.isdigit() and len(raw) <= 18 else None
    frame = ui.kernel.mind.frame()
    out = []
    relay = relay_at(store, arg(args, "relay")) if m is None else None
    if relay is not None:
        out.append((f"Le relais « {relay.name} »", subject_url(RELAY_KIND, str(relay.id))))
    if m is not None:
        out.append((f"La machine « {m.name} »", subject_url(KIND, machine_key(m))))
    via = arg(args, "via_session")
    if via.isdigit() and int(via) and len(via) <= 18:
        where = "où elle tape" if arg(args, "op") == OP_TYPE else "où elle rebondit"
        out.append((f"La session n° {via}, {where}", subject_url(SESSION_KIND, via)))
    procedure = arg(args, "procedure")
    if m is not None and procedure.isdigit() and int(procedure):
        out.append(("Ses procédures", subject_url(KIND, machine_key(m), "procedures")))
    person = person_key(arg(args, "person"))
    if person and person != _owner(args):
        out.append((f"La fiche de {_short(frame, person)}", subject_url("person", person, "serveurs")))
    owner = _owner(args)
    if owner:
        mine = owner == viewer(frame)
        out.append(("Tes serveurs" if mine else f"Les serveurs de {_short(frame, owner)}",
                    subject_url("person", owner, "serveurs")))
    return out


def concern(ui: UI, rest: str) -> Concern | None:
    """Ce que concerne une demande du bastion (son contexte : ``bastion:<machine>``) : à qui est la machine, sa clé —
    « Léa · nuc-lea », « toi · vps ». Sa fiche est déjà la première de ses sources : pas de second lien."""
    store = store_of(ui.kernel.ports)
    m = store.machine(int(rest)) if store is not None and rest.isdigit() and len(rest) <= 18 else None
    if m is None:
        return None
    frame = ui.kernel.mind.frame()
    whose = "toi" if m.owner == viewer(frame) else _short(frame, m.owner)
    return Concern("machine", f"{whose} · {m.key}", m.name, subject_url(KIND, machine_key(m)))


def relay_concern(ui: UI, rest: str) -> Concern | None:
    """Ce que concerne une mesure (son contexte : ``bastion-relais:<relais>``) : à qui est le relais, sa clé."""
    relay = relay_at(store_of(ui.kernel.ports), rest)
    if relay is None:
        return None
    frame = ui.kernel.mind.frame()
    whose = "toi" if relay.owner == viewer(frame) else _short(frame, relay.owner)
    return Concern("relais", f"{whose} · {relay.key}", relay.name, subject_url(RELAY_KIND, str(relay.id)))


QUEUE = QueuePart(sources=dict.fromkeys((RUN, SENSITIVE, PROPOSE, *BY_RELAY), sources),
                  deciders=dict.fromkeys((RUN, SENSITIVE, *BY_RELAY), decider), choices={RUN: choices},
                  contexts={"bastion": concern, "bastion-relais": relay_concern})

__all__ = ["QUEUE", "choices", "concern", "decider", "relay_concern", "sources"]
