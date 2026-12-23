"""Ce qu'on montre au modèle d'une conversation : ce que sa relecture voit.

Avec les messages, la relecture voit ce qu'elle sait déjà et qui touche cette conversation (``known_beliefs``, au
plus ``KNOWN_SHOWN``, puis ``LINKS_KNOWN`` croyances qui disent un lien de ses personnes, ADR 0357), ses promesses
en cours, ses avis sur les personnes dont on parle (``_views``, ADR 0361 : seulement ceux nés de ce que ces personnes
lui ont dit, hors salon), et de ses personnes : les situations en cours ou finies depuis peu, les
moments à venir, ceux passés depuis peu dont elle ne sait pas comment ils ont tourné, et les prévisions passées
qu'on n'a pas encore constatées (``Forecast``). Chacun vient avec son numéro, par lequel la relecture le désigne
(une situation que la personne dit finie, un moment reporté). Ni ce qu'un autre a confié au-delà de l'anodin, ni,
dans un salon, plus que ce que le salon peut entendre ; d'une conversation lue sur un téléphone, ce que la personne
qui l'a reçue et une autre de cette conversation savent toutes deux (``may_show``), et les souvenirs qu'elle en a déjà
(``kept_memories``, ADR 0386). Tout cela est facultatif : divisé par deux tant que l'appel
ne tient pas (``Shown.shrunk``, ``extract_request``) ; les messages, eux, ne le sont jamais. La même vue
(``shown_of``) sert à ses conversations (``consolidation.py``) et à celles qu'on lui montre d'un téléphone
(``relayed.py``, sans ses promesses : elle n'y a rien promis).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Sequence, Set
from dataclasses import dataclass, field, replace
from typing import Any

from sqlalchemy import func, select

from mika.contracts import identity as identity_c
from mika.contracts import memory as c
from mika.contracts import social as social_c
from mika.contracts import transcript as transcript_c
from mika.faculties.memory import extraction as x
from mika.faculties.memory import tables as tb
from mika.faculties.memory.conversation import Conversation, render
from mika.faculties.memory.faculty import MemoryState, over
from mika.faculties.memory.life_archive import for_people
from mika.faculties.memory.params import MemoryParams
from mika.faculties.memory.speakers import People, scope_of
from mika.faculties.memory.tables import batches, handle_key, keys_of
from mika.kernel.clock import DAY
from mika.kernel.frame import Frame
from mika.ports.llm import LLMRequest, Message
from mika.ports.llm_budget import halved
from mika.vocab.affect import facets
from mika.vocab.circadian import day_fr
from mika.vocab.people import fold
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity
from mika.vocab.words import WORD

#: les croyances déjà connues montrées au modèle, au plus
KNOWN_SHOWN = 8
#: … et à leur suite, ce qui dit un lien de ses personnes ou de quelqu'un qu'on y nomme (ADR 0357), au plus
LINKS_KNOWN = 4
#: … parmi au plus tant de croyances relues, les mieux placées de celles qui disent un lien
LINKS_TRIED = 64
#: les souvenirs déjà gardés d'une conversation lue sur un téléphone, montrés à sa relecture suivante, au plus
#: (ADR 0386) : d'abord ceux qui ressemblent à ce qui s'y dit, puis les derniers
MEMORIES_SHOWN, MEMORIES_NEAR = 8, 5
#: … parmi au plus tant de souvenirs relus, les derniers de ses personnes
MEMORIES_TRIED = 64
#: ses avis sur les personnes dont on parle montrés au modèle, au plus — les derniers (ADR 0361)
VIEWS_SHOWN = 6


@dataclass(frozen=True, slots=True)
class Shown:
    """Ce que la relecture d'une conversation voit de ce qu'elle sait déjà — facultatif : divisé par deux tant que la
    requête ne tient pas (``shrunk`` ; les messages, eux, ne le sont jamais) —, et ce que désignent ses numéros."""

    known: list[tuple[int, str]]
    promises: list[tuple[int, str, str]]
    situations: list[tuple[int, str, str]]
    moments: list[tuple[int, str, str]]
    ended: list[tuple[int, str, str]]
    passed: list[tuple[int, str, str]]
    upcoming: dict[int, c.LifeEvent]
    gone: dict[int, c.LifeEvent]
    past: dict[int, c.LifeEvent]
    foreseen: dict[int, Forecast]
    #: ses avis sur les personnes dont on parle (numéro, qui, texte), et de chacun la personne jugée et s'il est fermé
    #: (préliminaire ou secret : le souvenir qui reprend son jugement suit son secret, ADR 0361)
    views: list[tuple[int, str, str]] = field(default_factory=list)
    judged: dict[int, tuple[str, bool]] = field(default_factory=dict)
    #: les souvenirs qu'elle garde déjà d'une conversation lue sur un téléphone (ADR 0386) : pour ne pas les redire
    memories: list[tuple[int, str]] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not (self.known or self.promises or self.situations or self.moments or self.ended or self.passed
                    or self.views or self.memories)

    def shrunk(self, times: int) -> Shown:
        return replace(self, known=halved(self.known, times), promises=halved(self.promises, times),
                       situations=halved(self.situations, times), moments=halved(self.moments, times),
                       ended=halved(self.ended, times), passed=halved(self.passed, times),
                       views=halved(self.views, times), memories=halved(self.memories, times))


def may_show(conv: Conversation, *, anodyne: bool, tellers: Set[str], heard: Set[str] = frozenset()) -> bool:
    """Ce qu'elle sait déjà peut-il se montrer à la relecture de cette conversation, qui pourrait le recopier ?
    L'anodin, toujours. Au-delà : dans un fil privé, ce que sa personne a confié ; dans un salon, rien. D'une
    conversation lue sur un téléphone (ADR 0386), ce que la personne qui l'a reçue **et** une autre de cette
    conversation savent toutes deux, l'ayant dit ou entendu — ce que cette conversation lui a appris. Jamais ce que
    l'une lui a confié sans l'autre : recopié ici, l'autre en deviendrait témoin."""
    if anodyne:
        return True
    persons = set(conv.persons)
    if not tellers <= persons:
        return False
    if not conv.relayed:
        return not conv.room
    known_to = tellers | heard
    return conv.relayed in known_to and bool(known_to & (persons - {conv.relayed}))


@dataclass(frozen=True, slots=True)
class _Here:
    """Les personnes d'une conversation, telles que leurs clés valent maintenant (une adresse, un numéro reliés
    depuis à quelqu'un), et ce que la relecture peut y voir de leur vie."""

    conv: Conversation
    resolve: Callable[[str], str]
    #: la clé telle qu'elle vaut maintenant → celle de la conversation
    persons: dict[str, str]

    @classmethod
    def of(cls, frame: Frame, conv: Conversation) -> _Here:
        resolve, _ = identity_c.resolvers(frame.get)
        return cls(conv, resolve, {**{resolve(k): k for k in conv.persons}, **{k: k for k in conv.persons}})

    @property
    def keys(self) -> tuple[str, ...]:
        return tuple(sorted(self.persons))

    def key(self, key: str) -> str:
        now = self.resolve(key)
        return self.persons.get(now, now)

    def whom(self, about: Iterable[str]) -> str | None:
        """La personne d'ici que ça concerne (la première)."""
        return next((self.persons[k] for k in map(self.resolve, about) if k in self.persons), None)

    def admits(self, ev: c.LifeEvent) -> bool:
        return may_show(self.conv, anodyne=ev.sensitivity <= Sensitivity.ANODYNE and not ev.secret,
                        tellers={self.key(t) for t in ev.told_by})


async def shown_of(frame: Frame, store: Any, state: MemoryState, vectors: Any, conv: Conversation,
                   people: People, directory: dict[str, tuple[str, ...]], p: MemoryParams, *,
                   promises: bool = True) -> Shown:
    """Ce que la relecture d'une conversation voit de ce qu'elle sait déjà (``Shown``) — la même pour ses
    conversations et pour celles qu'on lui montre (``memory.relayed``, ``promises=False`` : elle n'y a rien promis)."""
    labels = {speaker.person: speaker.label for speaker in conv.speakers}
    moments, upcoming = _moments(frame, store, state, conv, labels)
    ended, gone = _ended_situations(frame, store, state, conv, p, labels)
    passed, past, foreseen = _behind(frame, store, state, conv, p, labels)
    # ses personnes telles qu'on leur parle : leurs clés sans celles du téléphone (ADR 0351) — ce qu'un téléphone a
    # montré de quelqu'un ne se recopie pas dans ce qu'il a dit lui-même
    theirs = sorted({k for person in conv.persons for k in (person, *identity_c.own_keys(frame.get, person))})

    def registry(key: str) -> tuple[str, ...]:
        """Toutes les clés de la personne du registre que cette clé désigne (ADR 0351)."""
        return tuple(frame.get(identity_c.KEYS(key)) or (key,))

    views, judged = _views(store, conv, {*theirs, *spoken_of(conv, people, directory, registry)},
                           lambda key: labels.get(key) or _whom_of(frame, key))
    return Shown(known=await known_beliefs(store, vectors, conv, people, directory, theirs, registry),
                 promises=_promises(frame, store, state, conv) if promises else [],
                 situations=_situations(frame, store, state, conv, labels), moments=moments, ended=ended,
                 passed=passed, upcoming=upcoming, gone=gone, past=past, foreseen=foreseen, views=views,
                 judged=judged, memories=await kept_memories(store, vectors, conv))


def prompt_of(conv: Conversation, frame: Frame, state: MemoryState, shown: Shown) -> str:
    """Le message de la relecture : la conversation, et ce qu'elle en sait déjà (``conversation.render``)."""
    labels = {speaker.person: speaker.label for speaker in conv.speakers}
    return render(conv, now=frame.local(), beliefs=shown.known,
                  promises=[(i, _whom(frame, state, i, labels.get(to, to)), t) for i, to, t in shown.promises],
                  situations=shown.situations, moments=shown.moments, ended=shown.ended, passed=shown.passed,
                  views=shown.views, memories=shown.memories)


def extract_request(conv: Conversation, frame: Frame, state: MemoryState, shown: Shown, times: int, *, system: str,
                    her: str, call_id: str, priority: int) -> tuple[LLMRequest, bool]:
    """L'appel de la relecture, avec ce qu'elle sait déjà divisé par deux ``times`` fois (``fit_by_halving``) ; et
    s'il reste de quoi diviser."""
    cut = shown.shrunk(times)
    return LLMRequest(role="extract", call_id=call_id, system_stable=system,
                      messages=(Message("user", prompt_of(conv, frame, state, cut)),), tools=(x.tool(her),),
                      max_tokens=x.MAX_OUTPUT_TOKENS, lane="background", priority=priority,
                      meta={"conversation": conv.key}), not cut.empty


async def known_beliefs(store: Any, vectors: Any, conv: Conversation, people: People,
                        directory: dict[str, tuple[str, ...]], theirs: Sequence[str] = (),
                        registry: Callable[[str], Sequence[str]] | None = None) -> list[tuple[int, str]]:
    """Ce qu'elle sait déjà et qui touche cette conversation : ses
    personnes, ou quelqu'un qu'on y nomme — jamais ce que d'autres ont
    confié au-delà de l'anodin (le modèle pourrait le recopier ici). Pour
    un salon, seulement l'anodin : ce qu'Alice a confié en privé, recopié
    dans ce que le salon a « entendu », ferait de chacun un témoin. Pour une
    conversation lue sur un téléphone, ce qu'elle en sait déjà (``may_show``).

    D'abord ce qui se rapproche de ce qui s'est dit (c'est ce qu'une correction ou un « garde-le pour toi » doit
    pouvoir désigner), puis ce qui dit un lien de ses personnes (``theirs`` : leurs clés) ou de quelqu'un qu'on y
    nomme (ADR 0357) : « mon ex », « le petit », « sa mère » ne ressemblent à aucune phrase, et désignent quelqu'un
    qu'elle connaît. Quelqu'un qu'on y nomme se lit par le registre (``registry`` : toutes les clés de sa personne) —
    un lien rangé sous un nom dont on lui a parlé ailleurs, relié depuis, est le sien. Sous le même filtre, et coupés
    les premiers quand l'appel ne tient pas (``Shown.shrunk``)."""
    text = _said(conv)
    if not text.strip():
        return []
    persons = set(conv.persons)
    named = _named(text, directory)
    hits = await vectors.search(text, KNOWN_SHOWN * 2, kinds={c.BELIEF}) if vectors is not None else []
    near = [k for k, _ in hits]
    ties = _tie_ids(store, {*theirs, *spoken_of(conv, people, directory, registry)})
    ids = sorted({*near, *ties})
    if not ids:
        return []
    t, tt = tb.items(), tb.testimonies()
    # ses avis à elle ont leur liste (``_views``) : jamais mêlés à ce qu'on lui a appris (ADR 0361)
    found = {int(r[0]): r for chunk in batches(ids) for r in store.query_mind(
        select(t.c.id, t.c.text, t.c.about, t.c.told_by, t.c.heard_by, t.c.sensitivity, t.c.secret)
        .where(t.c.id.in_(chunk), t.c.status == c.ACTIVE_STATUS, t.c.kind == c.BELIEF, c.not_own(t.c.origin)))}
    # qui l'a dit, témoignage par témoignage (ADR 0080) : ce que les personnes d'ici en ont dit elles-mêmes se
    # montre, même quand un autre l'avait confié avant
    tellers_of: dict[int, list[tuple[set[str], set[str]]]] = {}
    for chunk in batches(ids):
        for item, told, heard, speaks in store.query_mind(
                select(tt.c.item, tt.c.told_by, tt.c.heard_by, tt.c.speaks).where(tt.c.item.in_(chunk))
                .order_by(tt.c.item, tt.c.seq)):
            if speaks:
                tellers_of.setdefault(int(item), []).append((set(keys_of(told)), set(keys_of(heard))))

    def shown(i: int, *, tie: bool) -> str | None:
        if i not in found:
            return None
        _, words, about, told_by, heard_by, sens, secret = found[i]
        concerns = set(keys_of(about))
        anodyne = int(sens) <= Sensitivity.ANODYNE and not secret
        testified = tellers_of.get(i, [(set(keys_of(told_by)), set(keys_of(heard_by)))])
        if not (anodyne or any(tellers and may_show(conv, anodyne=False, tellers=tellers, heard=heard)
                               for tellers, heard in testified)):
            return None
        # une mention faite dans cette conversation-ci (« ma collègue Alice ») la touche aussi : sans elle, un
        # « garde-le pour toi » dit après coup ne pouvait plus viser sa croyance (ADR 0075)
        mentioned = {k for k in concerns if scope_of(k) == people.scope}
        if not tie and concerns and not concerns & (persons | named | mentioned):
            return None  # un lien, lui, a été lu par les clés de ces personnes : il les touche
        return str(words)

    out: list[tuple[int, str]] = []
    for i in near:
        if len(out) < KNOWN_SHOWN and (words := shown(i, tie=False)) is not None:
            out.append((i, words))
    close = {i for i, _ in out}
    linked = [(i, words) for i in ties if i not in close and (words := shown(i, tie=True)) is not None]
    return [*out, *linked[:LINKS_KNOWN]]


async def kept_memories(store: Any, vectors: Any, conv: Conversation) -> list[tuple[int, str]]:
    """Les souvenirs qu'elle a déjà d'une conversation lue sur un téléphone (ADR 0386). Elle la relit par morceaux, à
    mesure que les messages arrivent : sans voir ce qu'elle en avait gardé, elle racontait trois fois le même colis,
    en d'autres mots. D'abord ceux qui ressemblent à ce qui s'y dit, puis les derniers sur ses personnes — la même
    discrétion que ses croyances (``may_show``). Rien pour ses propres conversations."""
    others = sorted(set(conv.persons) - {conv.relayed})
    text = _said(conv)
    if not conv.relayed or not others or not text.strip():
        return []
    hits = await vectors.search(text, MEMORIES_NEAR * 2, kinds={c.EPISODE_MEMORY}, persons=others) \
        if vectors is not None else []
    near = [int(k) for k, _ in hits]
    t, ab = tb.items(), tb.about()
    fields = (t.c.id, t.c.text, t.c.told_by, t.c.heard_by, t.c.sensitivity, t.c.secret)
    alive = (t.c.status == c.ACTIVE_STATUS, t.c.kind == c.EPISODE_MEMORY, t.c.internal_only == 0)
    latest = store.query_mind(select(*fields).where(*alive, t.c.id.in_(
        select(ab.c.item).where(ab.c.person.in_([handle_key(k) for k in others]))))
        .order_by(t.c.id.desc()).limit(MEMORIES_TRIED))
    rows = {int(r[0]): r for r in latest}
    if missing := [i for i in near if i not in rows]:
        rows |= {int(r[0]): r for r in store.query_mind(select(*fields).where(*alive, t.c.id.in_(missing)))}

    def shown(ids: Iterable[int]) -> list[int]:
        return [i for i in ids if i in rows and may_show(
            conv, anodyne=int(rows[i][4]) <= Sensitivity.ANODYNE and not rows[i][5],
            tellers=set(keys_of(rows[i][2])), heard=set(keys_of(rows[i][3])))]

    close = shown(near)[:MEMORIES_NEAR]
    last = [i for i in shown(int(r[0]) for r in latest) if i not in close]
    return [(i, str(rows[i][1])) for i in [*close, *last][:MEMORIES_SHOWN]]


def _said(conv: Conversation) -> str:
    """Ce qui s'est dit dans la conversation, la fin seulement : de quoi la rapprocher de ce qu'elle sait."""
    return " ".join(ln.text for ln in conv.lines)[-2000:]


def _named(text: str, directory: dict[str, tuple[str, ...]]) -> set[str]:
    """Les personnes de l'annuaire qu'un mot de ce texte désigne seul."""
    said = set(WORD.findall(fold(text)))
    return {k for w in said for k in directory.get(w, ()) if len(directory.get(w, ())) == 1}


def spoken_of(conv: Conversation, people: People, directory: dict[str, tuple[str, ...]],
              registry: Callable[[str], Sequence[str]] | None = None) -> set[str]:
    """Qui l'on nomme dans cette conversation : quelqu'un de l'annuaire qu'un mot désigne seul, ou un nom que la
    conversation résout (une mention comprise) — et, par le registre, toutes les clés de sa personne (ADR 0351)."""
    text = _said(conv)
    said = set(WORD.findall(fold(text)))
    keys = {*_named(text, directory), *people.resolve(sorted(w for w in said if len(w) >= 3))}
    if registry is not None:
        keys |= {k for key in sorted(keys) for k in registry(key)}
    return keys


def _views(store: Any, conv: Conversation, keys: set[str],
           name: Callable[[str], str]) -> tuple[list[tuple[int, str, str]], dict[int, tuple[str, bool]]]:
    """Ses avis sur les personnes dont on parle ici (ADR 0361) — celles de la conversation, ou qu'on y nomme
    (``keys``) —, les derniers d'abord, chacun avec le nom de qui il juge (``name``). Seulement ceux que cette conversation peut
    entendre : nés de ce que ses personnes lui ont dit (tous leurs confidents en sont, ``joins`` n'en admet pas
    d'autres), jamais dans un salon ni dans une conversation lue sur un téléphone. Un avis né d'autres mots est
    d'une autre enveloppe : la relecture ne le voit pas, et n'en écrit pas un témoignage de plus. De chacun : la
    personne jugée, et s'il est fermé (préliminaire ou secret)."""
    if conv.room or conv.relayed or not keys:
        return [], {}
    t, ab = tb.items(), tb.about()
    persons = set(conv.persons)
    bounded = sorted({handle_key(k) for k in keys})
    rows = sorted({int(r[0]): r for chunk in batches(bounded) for r in store.query_mind(
        select(t.c.id, t.c.text, t.c.about, t.c.told_by, t.c.origin, t.c.secret)
        .where(t.c.status == c.ACTIVE_STATUS, t.c.kind == c.BELIEF, t.c.origin.in_(sorted(c.OWN)),
               t.c.id.in_(select(ab.c.item).where(ab.c.person.in_(chunk)))))}.values(),
                  key=lambda r: -int(r[0]))
    views: list[tuple[int, str, str]] = []
    judged: dict[int, tuple[str, bool]] = {}
    for i, words, about, told_by, origin, secret in rows:
        whom, tellers = keys_of(about), set(keys_of(told_by))
        if len(whom) != 1 or not tellers or not tellers <= persons:
            continue
        views.append((int(i), name(whom[0]), str(words)))
        judged[int(i)] = (whom[0], origin == c.OWN_PRELIMINARY or bool(secret))
        if len(views) >= VIEWS_SHOWN:
            break
    return views, judged


def _whom_of(frame: Frame, key: str) -> str:
    """Comment dire à la relecture une personne qui n'est pas de la conversation : le prénom de sa mention, sinon
    celui sous lequel elle la connaît."""
    if key.startswith("name:"):
        scope = scope_of(key)
        return key.removeprefix(f"name:{scope}:" if scope else "name:")
    return identity_c.person_name(frame, key) or key


def _tie_ids(store: Any, keys: set[str]) -> list[int]:
    """Les croyances qui disent un lien de l'une de ces clés (``social.links_touching``), dans l'ordre où les montrer :
    ce qui relie deux d'entre elles, puis la famille et le couple, puis le dernier dit. Les mieux placées seulement
    (``LINKS_TRIED``) : la relecture n'en montre que quelques-unes."""
    if not keys:
        return []
    t = social_c.relations_table()
    bounded = {handle_key(k) for k in keys}
    order: dict[int, tuple[bool, bool, int, int]] = {}
    for chunk in batches(sorted(bounded)):
        rows = store.query_mind(social_c.links_touching(chunk).order_by(t.c.item.desc(), t.c.subject, t.c.key)
                                .limit(social_c.LINKS_READ))
        for subject, item, payload in rows:
            edge = social_c.known_relation(payload)
            both = handle_key(str(subject)) in bounded and handle_key(edge.other) in bounded
            rank = (not both, edge.kind not in social_c.DEFINING, -edge.at, -int(item))
            order[int(item)] = min(order.get(int(item), rank), rank)
    return sorted(order, key=lambda i: order[i])[:LINKS_TRIED]


def _promises(frame: Frame, store: Any, state: MemoryState,
              conv: Conversation) -> list[tuple[int, str, str]]:
    """Les promesses en cours envers les personnes de cette conversation
    (des clés de personne : toutes leurs adresses comptent — une adresse
    reliée depuis à quelqu'un parle pour lui). Comme les situations et les
    moments : dans un salon, seulement ce que le salon peut entendre —
    l'anodin, ou ce qu'elle a promis dans ce salon même ; une promesse
    faite en privé, recopiée par le modèle dans ce que le salon a
    « entendu », ferait de chacun un témoin."""
    resolve, _ = identity_c.resolvers(frame.get)
    persons = set(conv.persons)
    pending = [(pr, resolve(pr.to)) for pr in state.promises.values()]
    pending = [(pr, to) for pr, to in pending if to in persons]
    if not pending:
        return []
    ids = sorted({pr.id for pr, _ in pending})
    t = tb.items()
    rows = [r for chunk in batches(ids) for r in store.query_mind(
        select(t.c.id, t.c.text, t.c.sensitivity, t.c.sources).where(t.c.id.in_(chunk)).order_by(t.c.id))]
    texts = {int(i): t for i, t, _s, _m in rows}
    if conv.room:
        heard = {int(i) for i, _t, sens, sources in rows
                 if int(sens) <= Sensitivity.ANODYNE or _said_in(store, keys_of(sources), conv.room)}
        texts = {i: t for i, t in texts.items() if i in heard}
    return [(pr.id, to, texts.get(pr.id, "")) for pr, to in pending if texts.get(pr.id)]


def _said_in(store: Any, sources: Sequence[str], room: str) -> bool:
    """Tous ces messages ont été dits dans ce salon (et il y en a)."""
    ids = sorted({int(m) for m in sources if str(m).lstrip("-").isdigit()})
    if not ids:
        return False
    thread = transcript_c.thread_table()
    here = sum(int(store.query_mind(select(func.count()).select_from(thread)
                                    .where(thread.c.id.in_(chunk), thread.c.room == handle_key(room)))[0][0])
               for chunk in batches(ids))
    return here == len(ids)


def _situations(frame: Frame, store: Any, state: MemoryState, conv: Conversation,
                labels: dict[str, str]) -> list[tuple[int, str, str]]:
    """Les situations en cours des personnes de cette conversation (numéro, qui, texte) : la relecture peut dire
    lesquelles la personne dit finies. Comme les croyances connues, jamais ce qu'un autre a confié au-delà de
    l'anodin, et dans un salon l'anodin seulement (le modèle pourrait le recopier ici)."""
    here = _Here.of(frame, conv)
    live: list[tuple[c.LifeEvent, str]] = []
    archive = {ev.id: ev for ev in for_people(store, here.keys)}
    for ev in sorted({**state.events, **archive}.values(), key=lambda ev: ev.id):
        if not ev.ongoing or ev.ended_at or not ev.text_ref or ev.when > frame.now:
            continue
        whom = here.whom(ev.about)
        if whom is not None and here.admits(ev):
            live.append((ev, whom))
    if not live:
        return []
    texts = store.content([ev.text_ref for ev, _ in live])
    return [(ev.id, labels.get(whom, whom), phrase("memory.extraction.render.situation",
             since=frame.local(ev.when).date().isoformat(), text=texts[ev.text_ref]))
            for ev, whom in live if texts.get(ev.text_ref)]


def _moments(frame: Frame, store: Any, state: MemoryState, conv: Conversation,
             labels: dict[str, str]) -> tuple[list[tuple[int, str, str]], dict[int, c.LifeEvent]]:
    """Les moments à venir des personnes de cette conversation (numéro, qui, « le jour : texte ») : la relecture
    peut dire lequel un nouveau remplace — reporté, avancé, précisé (ADR 0076). Sans eux, « finalement mon
    entretien est reporté à lundi » notait un second entretien à côté du premier, et l'ancien, resté non secret,
    trahissait ce que le nouveau gardait (sonde réelle du 2026-10-09). Les mêmes règles que les situations :
    jamais ce qu'un autre a confié au-delà de l'anodin, et dans un salon l'anodin seulement."""
    here = _Here.of(frame, conv)
    archive = {ev.id: ev for ev in for_people(store, here.keys)}
    live: dict[int, tuple[c.LifeEvent, str]] = {}
    for ev in sorted({**state.events, **archive}.values(), key=lambda ev: ev.id):
        if ev.ongoing or ev.yearly or not ev.text_ref or over(ev) < frame.now or ev.outcome:
            continue  # passé : il est parmi les moments à constater (ADR 0086)
        whom = here.whom(ev.about)
        if whom is not None and here.admits(ev):
            live[ev.id] = (ev, whom)
    if not live:
        return [], {}
    texts = store.content([ev.text_ref for ev, _ in live.values()])
    shown = [(i, labels.get(whom, whom), phrase("memory.extraction.render.moment",
                                               when=frame.local(ev.when).date().isoformat(),
                                               text=texts[ev.text_ref]))
             for i, (ev, whom) in live.items() if texts.get(ev.text_ref)]
    return shown, {i: ev for i, (ev, _w) in live.items()}


def _ended_situations(frame: Frame, store: Any, state: MemoryState, conv: Conversation, p: MemoryParams,
                      labels: dict[str, str]) -> tuple[list[tuple[int, str, str]], dict[int, c.LifeEvent]]:
    """Les situations des personnes de cette conversation finies depuis moins de ``recurrence_days`` (numéro, qui,
    « du … au … : texte ») : la relecture peut dire laquelle revient (« il est de nouveau malade »), et la
    reprise garde son fil (ADR 0079). Sans elles, la relecture ne voyait plus une situation finie : à la rechute
    du chat de Carol, elle n'a noté qu'un souvenir, et Mika ne suivait plus rien (sonde réelle du 2026-10-09).
    Les mêmes règles que les situations en cours : jamais ce qu'un autre a confié au-delà de l'anodin, et dans
    un salon l'anodin seulement."""
    here = _Here.of(frame, conv)
    archive = {ev.id: ev for ev in for_people(store, here.keys)}
    latest: dict[int, c.LifeEvent] = {}
    for ev in sorted({**state.events, **archive}.values(), key=lambda ev: ev.id):
        latest[ev.thread or ev.id] = ev  # d'un fil, la dernière fois seulement
    live: dict[int, tuple[c.LifeEvent, str]] = {}
    for ev in latest.values():
        if not (ev.ongoing and ev.ended_at and ev.text_ref) or frame.now - ev.ended_at > p.recurrence_days * DAY:
            continue
        whom = here.whom(ev.about)
        if whom is not None and here.admits(ev):
            live[ev.id] = (ev, whom)
    if not live:
        return [], {}
    texts = store.content([ev.text_ref for ev, _ in live.values()])
    shown = [(i, labels.get(whom, whom), phrase("memory.extraction.render.ended_situation",
                                               since=frame.local(ev.when).date().isoformat(),
                                               ended=frame.local(ev.ended_at).date().isoformat(),
                                               text=texts[ev.text_ref]))
             for i, (ev, whom) in live.items() if texts.get(ev.text_ref)]
    return shown, {i: ev for i, (ev, _w) in live.items()}


def _passed(frame: Frame, store: Any, state: MemoryState, conv: Conversation, p: MemoryParams,
            labels: dict[str, str]) -> tuple[list[tuple[int, str, str]], dict[int, c.LifeEvent]]:
    """Les moments des personnes de cette conversation passés depuis moins de ``resolve_days``, dont elle ne sait
    pas comment ils ont tourné (numéro, qui, « le jour : texte ») : si la personne le dit, la relecture le constate
    (ADR 0086). Les mêmes règles que les moments à venir : jamais ce qu'un autre a confié au-delà de l'anodin, et
    dans un salon l'anodin seulement."""
    here = _Here.of(frame, conv)
    archive = {ev.id: ev for ev in for_people(store, here.keys)}
    since = frame.now - round(p.resolve_days * DAY)
    live: dict[int, tuple[c.LifeEvent, str]] = {}
    for ev in sorted({**state.events, **archive}.values(), key=lambda ev: ev.id):
        if ev.ongoing or ev.yearly or ev.outcome or not ev.text_ref or not since <= over(ev) < frame.now:
            continue
        whom = here.whom(ev.about)
        if whom is not None and here.admits(ev):
            live[ev.id] = (ev, whom)
    if not live:
        return [], {}
    texts = store.content([ev.text_ref for ev, _ in live.values()])
    shown = [(i, labels.get(whom, whom), phrase("memory.extraction.render.moment",
                                               when=frame.local(ev.when).date().isoformat(),
                                               text=texts[ev.text_ref]))
             for i, (ev, whom) in live.items() if texts.get(ev.text_ref)]
    return shown, {i: ev for i, (ev, _w) in live.items()}


def _behind(frame: Frame, store: Any, state: MemoryState, conv: Conversation, p: MemoryParams,
            labels: dict[str, str]) -> tuple[list[tuple[int, str, str]], dict[int, c.LifeEvent],
                                              dict[int, Forecast]]:
    """Ce qui est passé sans qu'elle sache comment ça a tourné, montré à la relecture : les moments, puis les
    prévisions (ADR 0086, 0099)."""
    passed, past = _passed(frame, store, state, conv, p, labels)
    forecasts, foreseen = _forecasts(frame, store, conv, p, labels)
    return [*passed, *forecasts], past, foreseen


def _forecasts(frame: Frame, store: Any, conv: Conversation, p: MemoryParams,
               labels: dict[str, str]) -> tuple[list[tuple[int, str, str]], dict[int, Forecast]]:
    """Les prévisions des personnes de cette conversation (« Léa pense qu'elle sera prise ») dont l'échéance est
    passée depuis moins de ``resolve_days`` et qu'on n'a pas encore constatées : montrées avec les moments passés,
    pour que la relecture dise si elles se sont réalisées (ADR 0099). Les mêmes règles de discrétion que les
    moments : dans un salon, l'anodin seulement ; jamais ce qu'un autre a confié au-delà."""
    here = _Here.of(frame, conv)
    since = frame.now - round(p.resolve_days * DAY)
    t = tb.items()
    ends = func.coalesce(t.c.until, t.c.due)
    rows = store.query_mind(
        select(t.c.id, t.c.text, t.c.about, t.c.holder, t.c.told_by, t.c.heard_by, t.c.likelihood, t.c.importance, t.c.due,
               t.c.until, t.c.sensitivity, t.c.secret, t.c.felt, t.c.empathy)
        .where(t.c.kind == c.BELIEF, t.c.knowledge_kind == "prediction", t.c.status == c.ACTIVE_STATUS,
               t.c.due.is_not(None), ends < frame.now, ends >= since).order_by(t.c.id))
    shown: list[tuple[int, str, str]] = []
    found: dict[int, Forecast] = {}
    for (item, text, about, holder, told_by, heard_by, likely, importance, due, until, sens, secret, felt,
         empathy) in rows:
        concerned = {here.resolve(k) for k in (*keys_of(about), *([holder] if holder else []))}
        whom = here.whom(sorted(concerned))
        if whom is None or not text or not may_show(
                conv, anodyne=int(sens) <= Sensitivity.ANODYNE and not secret,
                tellers={here.key(k) for k in keys_of(told_by)}, heard={here.key(k) for k in keys_of(heard_by)}):
            continue
        found[int(item)] = Forecast(int(item), keys_of(about), holder or "", likely, float(importance or 0.5),
                                    tuple(concerned), _facets_of(empathy) or _facets_of(felt))
        shown.append((int(item), labels.get(whom, whom), phrase(
            "memory.extraction.render.forecast", when=frame.local(int(until or due)).date().isoformat(),
            text=str(text))))
    return shown, found


@dataclass(frozen=True, slots=True)
class Forecast:
    """Une prévision passée qu'on n'a pas encore constatée (ADR 0099) : l'élément, qui elle concerne, qui la portait
    (vide : la sienne), ce qu'elle en attendait, ce qu'elle compte, qui peut la constater, comment on l'attendait."""

    item: int
    about: tuple[str, ...]
    holder: str
    likelihood: float | None
    importance: float
    concerned: tuple[str, ...]
    felt: tuple[tuple[str, float], ...]


def _facets_of(raw: Any) -> tuple[tuple[str, float], ...]:
    """Des facettes gardées en JSON (« [["sad", 0.6]] ») ; illisibles : aucune."""
    try:
        return facets(json.loads(raw or "[]"))
    except (TypeError, ValueError):
        return ()


def _whom(frame: Frame, state: MemoryState, promise: int, label: str) -> str:
    """À qui, et pour quand (une promesse datée) : le modèle voit qu'elle n'est due que ce jour-là."""
    pr = state.promises.get(promise)
    if pr is None or pr.due is None or pr.implicit_due:
        return label
    due = frame.local(pr.due)
    if pr.all_day:
        return phrase("memory.extraction.due_day", label=label, day=day_fr(due.date()))
    return phrase("memory.extraction.due_time", label=label, day=day_fr(due.date()), time=f"{due:%H:%M}")
