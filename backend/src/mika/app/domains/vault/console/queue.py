"""Sa part de la file « À valider » (ADR 0177, 0329, 0310) : ce que le coffre dit d'une demande — une app qui demande
une entrée (``vault.link``), faire passer une entrée à qui ne l'a pas (``vault.pass``), se servir d'une entrée réglée
« Sur accord » (``vault.use``).

- **Qui décide** (``deciders``) : une demande sur le coffre de quelqu'un ne se décide que par son propriétaire (ADR
  0329). Pour un opérateur qui ne l'est pas, la file la montre en lecture seule (« Attend Léa ») : il peut au plus
  l'arrêter (``inspector/pages/actions.py::approve``). Celles de son propre coffre, il les décide comme propriétaire.
- **Ce qu'il peut décider en plus** (``choices``) : faire passer à qui ne l'a pas se décide aussi en le partageant
  durablement (``vault.partager_durablement``), à côté de « Approuver · 24 h » et « Refuser ».
- **Sa source** (``sources``) : l'entrée (sa fiche), l'app (sa fiche dans Apps forgées), la personne.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from mika.app.domains.domain import QueuePart
from mika.app.handmade.approval_sources import Concern, arg
from mika.contracts import identity as identity_c
from mika.contracts.vault import LINK, PASS, USE
from mika.inspector.pages.subjects import subject_url
from mika.inspector.ui import UI
from mika.plugins.vault.inspect import KIND, entry_key, name_of, store_of, viewer
from mika.ports.vault import person_key


def _owner(args: Mapping[str, Any]) -> str:
    return person_key(arg(args, "owner"))


def decider(ui: UI, args: Mapping[str, Any], handle: str) -> str:
    """Qui décide d'une demande du coffre, quand ce n'est pas l'opérateur ``handle`` : le nom de son propriétaire ; vide
    quand l'opérateur l'est (il décide comme propriétaire)."""
    owner = _owner(args)
    frame = ui.kernel.mind.frame()
    me = person_key(str(frame.get(identity_c.PERSON(handle)) or handle)) if handle else ""
    if not owner or owner == me:
        return ""
    return name_of(frame, owner).split(" ", 1)[0] or owner


def choices(ui: UI, args: Mapping[str, Any], handle: str) -> list[tuple[str, Mapping[str, Any], str]]:
    """Faire passer à qui ne l'a pas : le partager durablement, à côté d'« Approuver · 24 h » et de « Refuser » —
    seulement pour son propriétaire (l'action le revérifie : ``plugins/vault/actions.py::waiting_for``)."""
    if decider(ui, args, handle):
        return []
    return [("vault.partager_durablement", {}, "Partager durablement")]


def sources(ui: UI, args: Mapping[str, Any]) -> list[tuple[str, str]]:
    """L'entrée que la demande nomme, l'app qui la fait, la personne à qui elle irait, son propriétaire."""
    store = store_of(ui.kernel.ports)
    entry = store.entry(int(arg(args, "entry") or 0)) if store is not None and arg(args, "entry").isdigit() else None
    frame = ui.kernel.mind.frame()
    out = []
    if entry is not None:
        out.append((f"L'entrée « {entry.name} »", subject_url(KIND, entry_key(entry))))
    app = arg(args, "app")
    if app:
        out.append(("L'app dans Apps forgées", subject_url("app", app)))
    person = person_key(arg(args, "person"))
    if person:
        out.append((f"La fiche de {name_of(frame, person).split(' ', 1)[0]}", subject_url("person", person)))
    owner = _owner(args)
    if owner and owner != person:
        mine = owner == viewer(frame)
        out.append(("Ton coffre" if mine else f"Le coffre de {name_of(frame, owner).split(' ', 1)[0]}",
                    subject_url("person", owner, "coffre")))
    return out


def concern(ui: UI, rest: str) -> Concern | None:
    """Ce que concerne une demande du coffre (son contexte : ``coffre:<entrée>``) : à qui est l'entrée, sa catégorie —
    « Bea · Loisirs », « toi · Personnel ». Sa fiche est déjà la première de ses sources : pas de second lien."""
    store = store_of(ui.kernel.ports)
    entry = store.entry(int(rest)) if store is not None and rest.isdigit() and len(rest) <= 18 else None
    if entry is None:
        return None
    frame = ui.kernel.mind.frame()
    whose = "toi" if entry.owner == viewer(frame) else name_of(frame, entry.owner).split(" ", 1)[0]
    category = store.category(entry.category) if entry.category else None
    text = f"{whose} · {category.name if category is not None else 'hors catégorie'}"
    return Concern("coffre", text, entry.name, subject_url(KIND, entry_key(entry)))


QUEUE = QueuePart(sources={LINK: sources, PASS: sources, USE: sources},
                  deciders={LINK: decider, PASS: decider, USE: decider}, choices={PASS: choices},
                  contexts={"coffre": concern})

__all__ = ["QUEUE", "choices", "concern", "decider", "sources"]
