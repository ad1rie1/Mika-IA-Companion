"""D'où vient un secret (ADR 0385), et ce qui se lève.

Un secret est ce qu'on lui a **demandé** de taire. Deux autres choses ferment un élément sans qu'on l'ait demandé : elle
l'a **lu** pour quelqu'un à un service qui le garde en confidence, ou il laisse **deviner** un secret demandé. Seule une
demande en ferme d'autres par ressemblance (``kept_secrets``) : ce qui ressemble à un secret n'en crée pas un second,
sans quoi deux mots communs suffisaient, de proche en proche, à fermer presque tout ce qu'elle apprenait.

Le journal d'avant ne disait pas d'où venait un secret : ``origin_of`` le relit dans ses messages — une demande de
silence, dans ceux qu'il cite ou juste après ; ou une réplique nourrie d'un tel service. Rien de tout ça : personne ne
l'avait demandé (``unasked``), l'opératrice peut le lever (``mika secrets``, ``memory.unsealed``).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import or_, select

from mika.contracts import memory as c
from mika.contracts import runtime as rt
from mika.contracts import transcript as transcript_c
from mika.faculties.memory import cues
from mika.faculties.memory import tables as tb
from mika.faculties.memory.salience import Item
from mika.faculties.memory.tables import ITEM_COLUMNS, handle_key, keys_of
from mika.ports.sql import json_has
from mika.vocab.privacy import Sensitivity

#: au plus tant de secrets d'une personne regardés pour une ressemblance (les plus récents)
SECRETS_READ = 50
#: une demande de silence suit ce qu'elle vise : au plus tant de messages de la même personne après lui (« garde ça
#: pour toi », seul)
AFTER = 4


def kept_secrets(store: Any, persons: Sequence[str]) -> list[str]:
    """Les secrets qu'on lui a **demandé** de garder sur ces personnes : ce qui les concerne, ou ce qu'elles lui ont
    confié. Ni son avis sur quelqu'un (sa discrétion à elle, ADR 0361), ni ce qui n'est fermé que parce qu'il
    ressemble à un secret ou vient d'un service (ADR 0385) : aucun des deux n'en ferme d'autres."""
    out: list[str] = []
    t, ab = tb.items(), tb.about()
    for person in persons:
        rows = store.query_mind(
            select(t.c.text, t.c.secret_from, t.c.sources)
            .where(t.c.secret == 1, t.c.status == c.ACTIVE_STATUS, t.c.secret_from.in_(("", c.ASKED)),
                   c.not_own(t.c.origin),
                   or_(t.c.id.in_(select(ab.c.item).where(ab.c.person == handle_key(person))),
                       json_has(t.c.told_by, person)))
            .order_by(t.c.id.desc()).limit(SECRETS_READ))
        out += [str(text) for text, why, sources in rows
                if why == c.ASKED or origin_of(store, [int(s) for s in keys_of(sources)]) == c.ASKED]
    return out


def origin_of(store: Any, sources: Sequence[int]) -> c.SecretFrom:
    """D'où vient un secret d'avant, relu dans les messages qu'il cite : demandé, lu à un service, ou rien de tel."""
    if not sources:
        return ""
    if _silence_asked(store, sources):
        return c.ASKED
    return c.SERVED if _served(store, sources) else ""


def _silence_asked(store: Any, sources: Sequence[int]) -> bool:
    """Un de ces messages demande le silence, ou l'un des suivants de la même personne (« garde ça pour toi », dit
    juste après) — ceux du fil, et ceux qu'on lui a montrés sur un téléphone, eux-mêmes seulement."""
    t = transcript_c.thread_table()
    cited = [(int(i), str(who), str(text or "")) for i, who, text in store.query_mind(
        select(t.c.id, t.c.person, t.c.text).where(t.c.id.in_(sorted(set(sources))), t.c.role == "user"))]
    if cues.says_secret([text for _i, _who, text in cited]):
        return True
    for person in sorted({who for _i, who, _text in cited}):
        last = max(i for i, who, _text in cited if who == person)
        after = store.query_mind(select(t.c.text).where(t.c.person == person, t.c.role == "user", t.c.id > last)
                                 .order_by(t.c.id).limit(AFTER))
        if cues.says_secret([str(text or "") for (text,) in after]):
            return True
    found = {i for i, _who, _text in cited}
    shown = [_data(e) for e in store.get_events([s for s in sources if s not in found])]
    refs = [str(ref) for d in shown if d.get("recipient") and (ref := (d.get("text") or {}).get("ref"))]
    return bool(refs) and cues.says_secret([str(text or "") for text in store.content(refs).values()])


def _served(store: Any, sources: Sequence[int]) -> bool:
    """Un de ces messages est une réplique nourrie d'un service gardé en confidence, ou la demande qu'elle suivait
    (ADR 0128, ``consolidation._her_lines``)."""
    t, wanted = transcript_c.thread_table(), set(sources)
    replies = {int(i) for (i,) in store.query_mind(
        select(t.c.id).where(t.c.role == "assistant", or_(t.c.id.in_(sorted(wanted)),
                                                          t.c.reply_to.in_(sorted(wanted)))))}
    return any(e.type == rt.UTTERANCE.name and int(_data(e).get("floor") or 0) >= int(Sensitivity.CONFIDENCE)
               for e in store.get_events(sorted(replies | wanted)))


def _data(event: Any) -> Mapping[str, Any]:
    found = json.loads(event.data)
    return found if isinstance(found, dict) else {}


def unasked(store: Any) -> list[Item]:
    """Les secrets que personne ne lui a demandés, d'un journal qui ne disait pas d'où ils venaient : ni demande de
    silence, ni service gardé en confidence dans leurs messages, ni avis à elle, ni souvenir né d'une pensée dont une
    source est fermée. C'est ce que l'opératrice peut lever, après l'avoir lu."""
    t = tb.items()
    rows = store.query_mind(select(*(t.c[n] for n in ITEM_COLUMNS)).where(
        t.c.secret == 1, t.c.secret_from == "", t.c.status == c.ACTIVE_STATUS, t.c.internal_only == 0,
        t.c.constraints == "[]", c.not_own(t.c.origin), or_(t.c.origin.is_(None), t.c.origin != c.LIED))
        .order_by(t.c.id))
    found = [Item.of(dict(zip(ITEM_COLUMNS, row, strict=True))) for row in rows]
    return [item for item in found if not origin_of(store, item.sources)]


def resembling(store: Any, found: Sequence[Item]) -> set[int]:
    """Parmi ces secrets que personne n'a demandés, ceux qui laissent peut-être deviner un secret **demandé** : le journal
    d'avant ne disait pas qu'un élément n'était fermé que pour ça. L'opératrice les juge un par un, jamais en bloc. Dans
    le doute, oui : les prénoms comptent ici comme les autres mots."""
    asked: dict[tuple[str, ...], list[str]] = {}
    out: set[int] = set()
    for item in found:
        persons = tuple(sorted({*item.about, *item.told_by}))
        if persons not in asked:
            asked[persons] = kept_secrets(store, persons)
        if cues.echoes(item.text, asked[persons], set()):
            out.add(item.id)
    return out
