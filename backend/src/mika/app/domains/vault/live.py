"""La part du coffre dans le direct (ADR 0308, 0329, 0310) : ce que sa base y change, et qui le voit.

Chaque écriture validée du magasin dit le sujet ``coffre`` (``VaultStore._changed``) : les personnes qu'elle concerne
— le propriétaire, qui a fait le geste, qui y gagne ou y perd un accès — et les entrées touchées. La trame d'une
personne ne nomme que les entrées qu'elle voit, par les règles mêmes de ses routes (``reach.seen_entries`` : les
siennes, celles qu'on lui partage, celles de ses cartes) ; celle que l'écriture concerne et qui ne voit plus une de ces
entrées (une entrée supprimée, un partage retiré) relit tout son coffre — sans clé. Jamais une valeur, jamais le nom
d'une entrée : des numéros.
"""

from __future__ import annotations

from typing import Any

from mika.app.domains.domain import LivePart
from mika.app.domains.vault.reach import me_key, seen_entries
from mika.app.me.touches import Touch
from mika.ports.changes import VAULT, Change

#: à qui va une touche du coffre : à qui voit ses entrées (``judge``)
ENTRIES = "vault.entries"


def from_change(change: Change) -> list[Touch]:
    """Une écriture de sa base, une fois validée : les entrées touchées, et les personnes qu'elle concerne."""
    return [Touch(VAULT, ENTRIES, keys=change.keys, owners=change.accounts)]


def judge(reader: Any, t: Touch) -> tuple[bool, tuple[str, ...]]:
    """Ce qu'elle en voit : les entrées touchées qu'elle voit encore ; tout son coffre (sans clé) quand l'écriture la
    concerne et qu'elle ne voit plus une de ces entrées, ou qu'elle n'en nomme aucune. Ce qu'elle voit
    (``reach.seen_entries``) se lit une fois par personne et par envoi."""
    seen = reader.once(ENTRIES, lambda: seen_entries(reader.call), frozenset())
    concerned = me_key(reader.call) in t.owners
    kept = tuple(k for k in t.keys if k in seen)
    if concerned:
        return True, kept if t.keys and len(kept) == len(t.keys) else ()
    return bool(kept), kept


LIVE = LivePart(changes={VAULT: from_change}, judge={ENTRIES: judge})
