"""Ce qu'elle sait de quelqu'un, et son entourage : ce que la fiche d'une personne en montre (``knows``, ``circle``),
lu par la seule porte de sa mémoire (``contracts.memory``) et le graphe durable de ``social``.

Un module à lui, que la fiche d'une personne réunit (``PARTS``) et que la fiche de l'annuaire d'une personne qu'elle
connaît seulement montre aussi (ADR 0359) : la même carte de l'entourage, les mêmes mots pour un élément. Qui a dit
quoi s'y lit toujours de même (``tellers``) : une clé du téléphone dans ``told_by`` est l'expéditeur, jamais celui qui
l'a dit — l'élément est « montré par » la personne du téléphone, « dit par » qui le lui a dit lui-même (ADR 0120). Le nom d'une personne qu'elle connaît seulement se
demande d'abord aux parts des domaines (``PersonPart.name`` : sa fiche de l'annuaire, le nom tel qu'on l'a dit) — le
registre n'a que la forme repliée de sa clé.
"""

from __future__ import annotations

import functools
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import or_, select

from mika.app.domains import DOMAINS, PersonPart, part
from mika.app.handmade import Look, emotion, excerpt, unit
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import social as social_c
from mika.faculties.memory.inspect import ORIGIN_SHORT, SENSITIVITY_FR
from mika.faculties.social.inspect import CLOSENESS_FR, RELATION_FR, RELATION_STATUS_FR
from mika.faculties.social.sections import profile_parts, refs_of
from mika.inspector import render
from mika.kernel.clock import DAY
from mika.kernel.inspect import Ref, pct_fr
from mika.runtime.boundary import Failed, call
from mika.vocab import affect as A
from mika.vocab.knowledge import knowns
from mika.vocab.people import PHONE_PREFIX, is_identifiable, is_known_only

#: au plus tant d'éléments par liste
SHOWN = 6
#: un moment passé de sa vie se dit encore tant de jours après
PAST_MOMENT_DAYS = 21
#: les liens relus du graphe pour l'entourage de quelqu'un, au plus ; les entrées qu'elle en montre
CIRCLE_READ = 512
CIRCLE_SHOWN = 12
#: ce que quelqu'un est pour elle se dit en tête d'une entrée dès qu'un lien existe (« pas encore de lien » se tait)
BONDS = (social_c.ACQUAINTANCE, social_c.FRIEND, social_c.CLOSE)
#: un expéditeur du téléphone que ni le registre ni l'annuaire ne nomment (le téléphone ne lui donne que son numéro)
NAMELESS = "un expéditeur sans nom"


@functools.cache
def persons() -> tuple[PersonPart, ...]:
    """La part de chaque domaine dans la fiche d'une personne, dans l'ordre des fiches. Lue à la demande, une fois :
    la part d'un domaine importe un module de ce paquet (``common``), qui ne peut donc pas importer la sienne en
    naissant."""
    consoles = (part(d.console, "CONSOLE") for d in DOMAINS if d.console is not None)
    return tuple(console.person for console in consoles if console.person is not None)


def store(look: Look) -> Any:
    return look.ui.kernel.ports["store"]


def query(look: Look, q: Any) -> list[Any]:
    """Une lecture du dépôt ; en panne, rien (la panne est au journal)."""
    got = call(store(look).query_mind, q, label="lecture")
    return [] if isinstance(got, Failed) else list(got)


def known(look: Look, where: Sequence[Any], limit: int, *, offset: int = 0) -> list[Any]:
    """Ce qu'elle sait, par sa seule porte (``contracts.memory.KNOWLEDGE``), du plus récent au plus ancien."""
    v = memory_c.KNOWLEDGE
    rows = query(look, memory_c.select_known().where(*where).order_by(v.c.id.desc()).limit(limit).offset(offset))
    return knowns(rows, memory_c.KNOWN_COLUMNS)


def name_of(look: Look, key: str) -> str:
    """Le nom d'une personne ou d'une clé. Une clé de sa mémoire qui désigne une personne qu'elle connaît seulement :
    le nom qu'une part lui donne d'abord (``PersonPart.name`` : sa fiche de l'annuaire, sinon le nom tel qu'il a été
    dit) — le registre n'en a que la forme repliée (« Lea ») ; sinon celui du registre ; un expéditeur que rien ne
    nomme, « un expéditeur sans nom » — jamais sa clé brute ; sinon la clé."""
    if is_known_only(key) and is_known_only(look.frame.get(identity_c.KNOWN(key)) or key):
        for p in persons():
            got = p.name(look, key) if p.name is not None else ""
            if got:
                return got
    said = look.ui.names.name_of(key)
    if said and said != key:
        return said
    return NAMELESS if key.startswith(PHONE_PREFIX) else key


def who(look: Look, people: Sequence[str]) -> list[dict[str, str]]:
    """Ces personnes, nommées (``name_of``), chacune une fois, et leur fiche."""
    return [{"name": name_of(look, p), "href": look.href(p)} for p in dict.fromkeys(people) if p]


def tellers(look: Look, told_by: Sequence[str]) -> list[tuple[str, list[str]]]:
    """Qui le lui a dit, et le mot de chacun (ADR 0120) : une clé du téléphone dans ``told_by`` est l'expéditeur,
    jamais celui qui l'a dit ; « montré par » la personne du téléphone où il a été vu (``PersonPart.showed`` :
    l'annuaire le sait), « dit par » une autre. Sans rien d'une part sur le téléphone, tous ceux qui l'ont dit avec une
    clé du téléphone l'ont montré. Chacun par sa personne du registre (``identity.KNOWN``) ; « montré par » sans
    personne : un téléphone que rien ne nomme."""
    phones = [t for t in told_by if t and t.startswith(PHONE_PREFIX)]
    people = list(dict.fromkeys(look.frame.get(identity_c.KNOWN(t)) or t
                                for t in told_by if t and not t.startswith(PHONE_PREFIX)))
    owners = frozenset(o for p in persons() if p.showed is not None for k in phones for o in p.showed(look, k))
    showed = [p for p in people if p in owners] if owners else (people if phones else [])
    said = [p for p in people if p not in showed]
    return ([("montré par", showed)] if phones else []) + ([("dit par", said)] if said else [])


def told(look: Look, told_by: Sequence[str]) -> list[dict[str, Any]]:
    """``tellers``, prêt pour un gabarit : un mot et ses personnes nommées (``who``) par groupe."""
    return [{"word": word, "people": who(look, people)} for word, people in tellers(look, told_by)]


def item(look: Look, k: Any) -> dict[str, Any]:
    """Un élément de sa mémoire, comme la fiche d'une personne le montre."""
    tag, tone = ("secret", "danger") if k.secret else (SENSITIVITY_FR.get(k.sensitivity, ""), "")
    return {"text": excerpt(k.text, 260), "tag": tag, "tone": tone, "when": look.ago(k.born_at),
            "origin": ORIGIN_SHORT.get(k.origin or "", ""), "told": told(look, k.told_by),
            "confidence": pct_fr(k.confidence) if k.confidence is not None else "",
            "confidence_w": unit(k.confidence or 0.0)}


def knows(look: Look, who_: Any) -> dict[str, Any]:
    """Ce qu'elle sait de quelqu'un : les moments de sa vie, ses croyances (sans celles qui disent un lien de son
    entourage : ``circle``, ni son avis sur la personne, qui aura sa place à part, ADR 0361), ses souvenirs, ce
    qu'on lui a menti, ce que la personne dit d'elle-même."""
    frame, now, person = look.frame, look.now, who_.person
    v = memory_c.KNOWLEDGE
    about = memory_c.concerning(v, who_.keys)
    # une phrase, un seul endroit (ADR 0358) : une croyance qui dit un lien de son entourage se lit dans « L'entourage »
    tied = tuple(circle_said(look, person))
    beliefs = known(look, (v.c.kind == memory_c.BELIEF, v.c.status == memory_c.ACTIVE_STATUS, about,
                           memory_c.not_own(v.c.origin), *((v.c.id.not_in(tied),) if tied else ())), SHOWN)
    souvenirs = known(look, (v.c.kind == memory_c.EPISODE_MEMORY, v.c.status == memory_c.ACTIVE_STATUS, about,
                             or_(v.c.origin.is_(None), v.c.origin != memory_c.LIED)), SHOWN)
    lies = known(look, (v.c.kind == memory_c.EPISODE_MEMORY, v.c.origin == memory_c.LIED, about), SHOWN)
    moments = []
    for ev in frame.get(memory_c.LIFE_EVENTS(person)) or ():
        if ev.ended_at:
            continue
        upcoming = ev.when >= now
        if not (ev.ongoing or upcoming or now - ev.when <= PAST_MOMENT_DAYS * DAY):
            continue
        moments.append((0 if ev.ongoing else 1 if upcoming else 2, abs(ev.when - now), ev))
    moments.sort(key=lambda m: (m[0], m[1]))
    shown = [ev for _o, _d, ev in moments[:SHOWN]]
    profile = frame.state("social").profiles.get(person)
    texts = look.texts([ev.text_ref for ev in shown] + (refs_of(profile) if profile is not None else []))
    life = []
    for ev in shown:
        when = f"depuis le {look.date(ev.when)}" if ev.ongoing else look.day(ev.when, all_day=ev.all_day)
        felt = [{"emotion": emotion(e).value, "word": A.NOUN[emotion(e)]} for e, x in ev.felt if x >= 0.3][:2]
        life.append({"text": excerpt(texts.get(ev.text_ref), 200), "when": when, "ongoing": ev.ongoing,
                     "past": not ev.ongoing and ev.when < now, "secret": ev.secret,
                     "important": ev.importance >= memory_c.IMPORTANT_MOMENT, "festive": ev.festive, "felt": felt})
    said_of_self = None
    if profile is not None and not getattr(profile, "masked", False):
        summary, _tone, interests, sensitive = profile_parts(profile, texts)
        if summary or interests or sensitive:
            said_of_self = {"summary": excerpt(summary, 400) if summary else "",
                            "interests": list(interests)[:10], "sensitive": list(sensitive)[:8]}
    return {"beliefs": [item(look, k) for k in beliefs], "souvenirs": [item(look, k) for k in souvenirs],
            "lies": [item(look, k) for k in lies], "life": life, "self": said_of_self}


# ── son entourage ──


@dataclass(slots=True)
class Tie:
    """Ce qu'une croyance dit de l'entourage de quelqu'un : qui elle relie à la personne et les mots de chaque lien,
    ceux qui l'ont dit (le graphe range une ligne par témoin), quand pour la dernière fois, et si c'est une famille
    ou un couple."""

    people: dict[str, list[str]] = field(default_factory=dict)
    told_by: list[str] = field(default_factory=list)
    at: int = 0
    defining: bool = False


def circle_said(look: Look, person: str) -> dict[int, Tie]:
    """Les croyances qui disent un lien de l'entourage de quelqu'un, et ce que chacune en dit (``Tie``). Un lien
    touche l'une de ses clés du registre (``identity.KEYS`` : un nom qu'on lui a relié, une clé du téléphone
    comptent), qu'elle en soit le sujet ou l'autre. Il se lit dans le graphe durable (l'état de ``social`` n'en est
    qu'un cache de travail), tant que sa mémoire tient encore la croyance d'où il vient ; qui est à l'autre bout se
    lit par le registre aussi (``identity.KNOWN``). Un lien entre deux de ses propres clés ne fait pas d'elle son
    entourage."""
    frame = look.frame
    mine = {person, *(frame.get(identity_c.KEYS(person)) or ())}
    t, v = social_c.relations_table(), memory_c.KNOWLEDGE
    held = select(v.c.id).where(v.c.status == memory_c.ACTIVE_STATUS)
    rows = query(look, social_c.links_touching(mine).where(t.c.item.in_(held))
                 .order_by(t.c.item.desc(), t.c.subject, t.c.key).limit(CIRCLE_READ))
    said: dict[int, Tie] = {}
    for subject, item_id, payload in rows:
        rel = social_c.known_relation(payload)
        end = rel.other if subject in mine else subject
        other = frame.get(identity_c.KNOWN(end)) or end
        if end in mine or other == person:
            continue
        word = RELATION_FR.get(rel.kind, rel.kind)
        if rel.status in RELATION_STATUS_FR:
            word += f" ({RELATION_STATUS_FR[rel.status]})"
        if rel.secret:
            word += " · secret"
        tie = said.setdefault(int(item_id), Tie())
        words = tie.people.setdefault(other, [])
        if word and word not in words:
            words.append(word)
        tie.told_by += [teller for teller in rel.told_by if teller and teller not in tie.told_by]
        tie.at = max(tie.at, rel.at)
        tie.defining = tie.defining or rel.kind in social_c.DEFINING
    return said


def circle(look: Look, who_: Any) -> dict[str, Any]:
    """L'entourage de quelqu'un (ADR 0357, 0358) : une entrée par croyance qui dit un lien (``circle_said``) — un lien
    n'a pas de mots à lui. En tête d'une entrée, qui la phrase relie à la personne, la sorte du lien, et ce que
    quelqu'un est pour elle quand elle le connaît ; dessous ses mots, comme sa mémoire les montre (``item``), tous
    ceux qui l'ont dite (« montré par » la personne d'un téléphone, « dit par » les autres : ``tellers``), quand pour la dernière fois, et où
    la lire. Famille et couple d'abord, puis le dernier dit. Montrer n'ouvre rien."""
    frame = look.frame
    said = circle_said(look, who_.person)
    beliefs = known(look, (memory_c.KNOWLEDGE.c.id.in_(tuple(said)),), len(said)) if said else []
    beliefs.sort(key=lambda k: (not said[k.id].defining, -said[k.id].at, -k.id))
    entries = []
    for k in beliefs[:CIRCLE_SHOWN]:
        tie, people = said[k.id], []
        for other, words in tie.people.items():
            closeness = frame.get(social_c.CLOSENESS(other)) if is_identifiable(other) else ""
            people.append({"name": name_of(look, other), "href": look.href(other), "kinds": words,
                           "closeness": CLOSENESS_FR.get(closeness, "") if closeness in BONDS else ""})
        entries.append({**item(look, k), "people": people, "told": told(look, (*k.told_by, *tie.told_by)),
                        "when": look.ago(tie.at or k.born_at), "href": render.href(Ref("event", str(k.id), ""))})
    return {"entries": entries, "count": len(beliefs), "more": max(0, len(beliefs) - CIRCLE_SHOWN)}


__all__ = ["BONDS", "CIRCLE_READ", "CIRCLE_SHOWN", "PAST_MOMENT_DAYS", "SHOWN", "Tie", "circle", "circle_said", "item",
           "known", "knows", "name_of", "persons", "query", "store", "tellers", "told", "who"]
