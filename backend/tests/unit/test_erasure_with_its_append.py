"""L'effacement ciblé (ADR 0341) se fait dans la transaction de l'ajout qui le demande : tout ou rien. Une garde qui
refuse l'ajout n'efface rien ; un renvoi déjà écrit non plus ; un événement voisin (``12`` et ``123``) garde ses
textes ; les enveloppes restent et le rejeu fonctionne."""

from __future__ import annotations

import pytest

from mika.kernel.events import Content
from mika.kernel.guards import Guard, Superseded
from tests.conftest import make_mind
from tests.fixtures.toys import BUMPED, COUNTER


def _note(text: str):
    return BUMPED.draft(by=1, note=Content.of(text), who="bob")


async def test_the_erasure_goes_with_its_append_or_not_at_all(tmp_path):
    mind = make_mind(tmp_path, [COUNTER])
    await mind.boot(append_boot=False)
    seqs = []
    for i in range(130):
        seqs += (await mind.append([_note(f"texte {i}")], emitter="counter", correlation="t")).seqs
    twelve, hundred_twenty_three = next(s for s in seqs if s == 12), next(s for s in seqs if s == 123)
    refs = {s: f"{s}.note" for s in (twelve, hundred_twenty_three, seqs[-1])}
    assert set(mind.store.content(refs.values())) == set(refs.values())

    refused = Guard("jamais", predicate=lambda view: False)
    with pytest.raises(Superseded):
        await mind.append([_note("refusé")], emitter="counter", correlation="t", guard=refused, erase=[twelve])
    assert refs[twelve] in mind.store.content([refs[twelve]])  # refusé : rien d'effacé

    draft = BUMPED.draft(by=1, note=Content.of("efface"), who="bob", dedupe_key="une-fois")
    done = await mind.append([draft], emitter="counter", correlation="t", erase=[twelve, 10**9])
    assert not done.deduped
    got = mind.store.content(refs.values())
    assert refs[twelve] not in got  # effacé avec l'ajout ; un numéro à venir n'est pas un événement écrit
    assert refs[hundred_twenty_three] in got and refs[seqs[-1]] in got  # « 12. » n'atteint pas « 123. »
    assert mind.store.content([f"{done.seqs[0]}.note"])  # le sien, écrit dans la même transaction, reste

    again = await mind.append([draft], emitter="counter", correlation="t", erase=[hundred_twenty_three])
    assert again.deduped and refs[hundred_twenty_three] in mind.store.content([refs[hundred_twenty_three]])
    await mind.close()

    # les enveloppes restent : le rejeu compte tous les ajouts
    replayed = make_mind(tmp_path, [COUNTER], snapshot_every=10**9)
    await replayed.boot(append_boot=False)
    assert replayed.root.slices["counter"].n == 131
    await replayed.close()
