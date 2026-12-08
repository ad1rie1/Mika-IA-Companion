"""La faculté ``identity`` : adresses, revendications, preuves, liaisons ; ses
réducteurs et ses faits (voir ``__init__`` pour la politique)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict

from mika.contracts import affect as affect_c
from mika.contracts import identity as c
from mika.contracts import presence as presence_c
from mika.contracts import runtime as rt
from mika.contracts import social as social_c
from mika.kernel.builtin import SUBJECT_FORGOTTEN
from mika.kernel.clock import DAY, MINUTE, US
from mika.kernel.faculty import CatchUp, Faculty
from mika.kernel.forms import Knob
from mika.kernel.frame import Frame
from mika.kernel.state import FrozenDict
from mika.ports.contacts import Held, sender_digest
from mika.vocab import privacy
from mika.vocab.people import (
    ACCOUNT_PREFIX,
    PHONE_PREFIX,
    clean_display_name,
    fold,
    is_identifiable,
    is_internal,
    is_known_only,
    key_rank,
    known_label,
    named_label,
    same_name,
)
from mika.vocab.privacy import ChannelTrust, Disclosure

_TRUST_ORDER = {ChannelTrust.INTERNAL: 0, ChannelTrust.PUBLIC: 1, ChannelTrust.ACCOUNT: 2,
                ChannelTrust.AUTHENTICATED: 3}
#: Les canaux qui prouvent un compte : seuls ceux-là peuvent porter les droits d'une propriétaire.
_PROVEN = frozenset({ChannelTrust.ACCOUNT, ChannelTrust.AUTHENTICATED})
#: Au plus tant de souvenirs recoupés retenus sur une revendication en attente.
HINTS_KEPT = 4


class IdentityParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    #: Adresses de propriétaires sans compte opérateur (un compte du chat, par exemple).
    owners: Annotated[tuple[str, ...], Knob(
        label="Propriétaires (moyens de communication)", group="Propriétaires",
        help="Un moyen de communication par ligne (ex. user_3), traité comme la propriétaire, sans compte "
             "opérateur : récit complet de ses travaux, outils réservés (forge, caméra…). Seulement sur un canal "
             "qui prouve le compte, et jamais dans un salon public.")] = ()
    #: Deux preuves de recoupement : sur deux messages au moins aussi espacés.
    proof_spacing_us: Annotated[int, Knob(
        label="Recoupement : écart entre les deux preuves", group="Être convaincue", lo=0, hi=DAY,
        help="Pour qu'on la croie sans compte, quelqu'un qui dit être une personne qu'elle connaît doit recouper "
             "ce que seule cette personne savait sur deux messages différents, au moins aussi espacés (dont un "
             "avec un détail rare : un nom propre, un nombre, une date). Jamais dans le message où elle se "
             "présente.")] = 30 * US
    #: Une inconnue de passage silencieuse depuis si longtemps est oubliée (audit du 2026-10-26).
    stranger_ttl_days: Annotated[int, Knob(
        label="Oublier une inconnue de passage après (jours)", group="Inconnues de passage", lo=7, hi=3650,
        help="Une adresse jamais reliée à une personne ni authentifiée, dont elle n'est pas proche, et qui n'a rien "
             "dit depuis ce nombre de jours, est oubliée : chaque faculté retire ce qu'elle en gardait (sa posture, "
             "ses heures, ses attentes). Un compte, une amie, une personne connue de nom ne s'oublient jamais "
             "ainsi.")] = 90


@dataclass(frozen=True, slots=True)
class Hint:
    """Un souvenir recoupé, en attente de sa seconde preuve."""

    item: int
    message: int
    at: int
    rare: bool = False


@dataclass(frozen=True, slots=True)
class Claim:
    name: str
    target: str | None
    certainty: float  # enregistrée, avant le plafond du transport
    at: int
    used: tuple[str, ...] = ()  # preuves déjà comptées (identiques : non cumulables)
    #: les premières preuves d'un recoupement (il en faut deux, sur deux messages)
    hints: tuple[Hint, ...] = ()


@dataclass(frozen=True, slots=True)
class Handle:
    channel: str
    trust: ChannelTrust
    first_seen: int
    name: str = ""
    authenticated: bool = False
    operator: bool = False
    push: bool = False
    #: La personne pour laquelle cette adresse parle, si ce n'est pas elle-même.
    person: str | None = None
    certainty: float = 0.0  # de la liaison
    via: str = ""
    claim: Claim | None = None
    #: la dernière fois qu'elle a été vue (connexion, message) : une inconnue de passage s'oublie à force de silence
    last_seen: int = 0


@dataclass(frozen=True, slots=True)
class IdentityState:
    handles: FrozenDict[str, Handle] = field(default_factory=FrozenDict)
    #: les liaisons des clés de sa mémoire (``name:…``, ``phone:…`` → ce à quoi on l'a reliée), comme elles ont été
    #: dites (ADR 0351) : quelqu'un qui lui parle (sa personne du moment), ou la clé d'une autre personne qu'elle
    #: connaît seulement. Une chaîne se lit de proche en proche (``root_person``), jamais de boucle
    names: FrozenDict[str, str] = field(default_factory=FrozenDict)
    #: l'inverse de ``names`` : chaque cible → les clés reliées directement à elle (triées), tenues par ``_bind`` :
    #: « les clés d'Alice » se lit sans parcourir toutes les liaisons (le rappel le demande à chaque passage)
    aliases: FrozenDict[str, tuple[str, ...]] = field(default_factory=FrozenDict)
    #: chaque personne → ses adresses (triées) : celles qui parlent pour elle, et elle-même quand c'est une adresse.
    #: Un index tenu par les réducteurs (``_put``) : « les adresses d'Alice » se lit sans parcourir toutes les
    #: adresses connues — avec trois cents inconnues de passage, chaque calcul de proximité le faisait (ADR 0059).
    by_person: FrozenDict[str, tuple[str, ...]] = field(default_factory=FrozenDict)
    #: les adresses d'une session d'opérateur (triées), tenues de même : « qui sont ses propriétaires ? » ne
    #: parcourt pas toutes les adresses à chaque passage de l'ordonnanceur (ADR 0059)
    operators: tuple[str, ...] = ()
    #: ce qu'un opérateur a dit ne pas être la même personne (``name:carol`` → les personnes, triées) : une
    #: suggestion écartée (« ce n'est pas elle » : la console ne repropose plus ce couple, la présomption tombe), ou
    #: deux personnes qu'elle connaît seulement qu'il a détachées (rien ne les réunit plus d'office, ADR 0351)
    dismissed: FrozenDict[str, tuple[str, ...]] = field(default_factory=FrozenDict)
    #: les clés dont la liaison du moment a été faite d'office, parce qu'une fiche de l'annuaire réunit deux
    #: personnes qu'elle connaît seulement (triées, ADR 0355) : les seules que l'annuaire peut défaire
    joined: tuple[str, ...] = ()


#: un nom dont on lui a parlé (une clé de la mémoire) : la seule clé qu'une présomption regarde (ADR 0075). Une
#: personne qu'elle connaît seulement se désigne par elle ou par une clé du téléphone (``is_known_only``, ADR 0351)
NAMED = "name:"

#: v2 : revendications à deux preuves, démentis jugés à la lecture, une session ne se relie jamais.
#: v3 : les noms reliés (ADR 0048).
#: v4 : l'index personne → adresses (``by_person``) et les sessions d'opérateur (``operators``), ADR 0059 —
#: reconstruits depuis la genèse.
#: v5 : ``first_seen`` date la première fois qu'elle a été vue (connexion, message), plus la création d'un
#: compte ni une liaison d'opérateur — reconstruit depuis la genèse.
#: v6 : les suggestions de noms écartées par un opérateur (``dismissed``).
IDENTITY = Faculty("identity", state=IdentityState, init=lambda p: IdentityState(), params=IdentityParams,
                   # 7 : ``last_seen`` sur chaque adresse, et les inconnues de passage s'oublient (audit du 2026-10-26)
                   # 8 : ``same_name`` suit le repli commun, « Lætitia » et « Laetitia » sont un seul nom (ADR 0212)
                   # 9 : l'index personne → clés reliées (``aliases``), et une clé du téléphone se relie (ADR 0351)
                   # 10 : les liaisons faites d'office par l'annuaire (``joined``, ADR 0355)
                   # 11 : une liaison faite d'office ne mène jamais à quelqu'un qui lui parle (ADR 0355)
                   state_version=11)
IDENTITY.declare(*c.ALL)
#: les inconnues de passage sont relues à ce rythme
EXPIRY_PERIOD = DAY
#: ce que les fiches de l'annuaire réunissent est relu à ce rythme (l'annuaire n'écrit rien au journal : rien ne
#: réveille ce passage) ; au plus tant de liaisons faites ou défaites d'office par passage
DIRECTORY_EVERY = 5 * MINUTE
DIRECTORY_MAX = 50


def params(p: IdentityParams | None) -> IdentityParams:
    return p if p is not None else IdentityParams()


def _put(s: IdentityState, handle: str, h: Handle) -> IdentityState:
    """Range une adresse, et tient l'index personne → adresses : une adresse qui change de personne (liée,
    déliée) quitte l'une et rejoint l'autre ; une personne sans plus aucune adresse sort de l'index."""
    old = s.handles.get(handle)
    before = (old.person or handle) if old is not None else None
    after = h.person or handle
    by_person = s.by_person
    if before != after:
        if before is not None:
            left = tuple(k for k in by_person.get(before, ()) if k != handle)
            by_person = by_person.set(before, left) if left else by_person.delete(before)
        by_person = by_person.set(after, tuple(sorted({*by_person.get(after, ()), handle})))
    operators = s.operators
    if (h.authenticated and h.operator) != (handle in operators):
        operators = tuple(sorted({*operators, handle} if h.authenticated and h.operator else
                                 set(operators) - {handle}))
    return replace(s, handles=s.handles.set(handle, h), by_person=by_person, operators=operators)


# ── Ce qu'on voit passer ──────────────────────────────────────────────────


def _seen(s: IdentityState, handle: str, at: int, *, channel: str, authenticated: bool, public: bool,
          name: str, operator: bool | None) -> IdentityState:
    """``at`` à 0 : l'adresse existe sans avoir été vue (un compte créé) — ``first_seen`` attend sa
    première connexion ou son premier message, sinon elle « se connaîtraient » depuis la création du compte."""
    if not handle or is_internal(handle):
        return s
    # ce que prouve le transport, indépendamment de l'auditoire : un compte
    # extérieur reste un compte dans un salon (c'est la salle qui est publique)
    trust = privacy.channel_trust(channel, authenticated=authenticated)
    current = s.handles.get(handle)
    if current is None:
        current = Handle(channel=privacy.normalize_channel(channel), trust=trust, first_seen=at)
    elif not current.first_seen and at:
        current = replace(current, first_seen=at)
    if _TRUST_ORDER[trust] > _TRUST_ORDER[current.trust]:
        current = replace(current, trust=trust)  # monte, ne descend jamais
    if at > current.last_seen:
        current = replace(current, last_seen=at)
    if privacy.is_messaging(channel) and not public and not authenticated and not current.push:
        # une conversation privée sur un compte extérieur : on peut lui écrire. Un compte du système, lui, n'est
        # joignable que par ce que dit ``identity.registered`` (une application qui reçoit hors ligne) : ça se
        # retire quand l'application part, ce qu'une adresse vue une fois ne dirait jamais
        current = replace(current, push=True)
    cleaned = clean_display_name(name)
    if authenticated:
        # une session prouve qui écrit : elle parle pour elle-même, jamais pour une autre
        current = replace(_unbound(current), authenticated=True, name=cleaned or current.name, claim=None)
        if operator is not None:
            current = replace(current, operator=operator)
    elif cleaned and not current.name:
        current = replace(current, name=cleaned)
    return _put(s, handle, current)


@IDENTITY.reducer(presence_c.CONNECTED)
def _connected(s: IdentityState, e, cx) -> IdentityState:
    d = e.data
    return _seen(s, d.handle, e.at, channel=d.channel, authenticated=d.authenticated, public=d.public,
                 name=d.display_name, operator=d.operator if d.authenticated else None)


@IDENTITY.reducer(c.REGISTERED)
def _registered(s: IdentityState, e, cx) -> IdentityState:
    """Un compte : une personne authentifiée sous son nom. Le nom du compte fait foi (un
    renommage s'applique) ; un compte désactivé n'est plus opérateur, ni joignable."""
    d = e.data
    # authentifiée : ``_seen`` prend le nom donné s'il en est un (un renommage s'applique). Un compte existe,
    # il n'est pas vu pour autant : ``first_seen`` attend sa première connexion
    s = _seen(s, d.handle, 0, channel=privacy.WEB, authenticated=True, public=False, name=d.name,
              operator=d.operator and d.active)
    current = s.handles.get(d.handle)
    if d.messaging is None or current is None:
        return s  # un journal d'avant l'application : rien n'est dit de la joignabilité
    # une application qui reçoit hors ligne (ADR 0062) : on peut lui écrire absente, sur ce canal ; plus
    # d'application : plus de joignabilité — le canal redevient l'écran
    reachable = bool(d.messaging) and d.active
    channel = privacy.normalize_channel(d.messaging) if reachable else privacy.WEB
    if (current.push, current.channel) == (reachable, channel):
        return s
    return _put(s, d.handle, replace(current, push=reachable, channel=channel))


@IDENTITY.reducer(rt.PERCEPTION_RECEIVED)
def _perceived(s: IdentityState, e, cx) -> IdentityState:
    d = e.data
    return _seen(s, d.handle, e.at, channel=d.channel, authenticated=d.authenticated, public=d.public,
                 name=d.display_name, operator=None)


# ── Les inconnues de passage s'oublient (audit du 2026-10-26) ─────────────


def is_stranger(s: IdentityState, handle: str, h: Handle) -> bool:
    """Une inconnue de passage : une adresse qui ne parle pour personne d'autre, jamais authentifiée, ni opératrice,
    ni connue de nom — ce qu'un opérateur n'a jamais relié, ce qu'aucun compte ne prouve."""
    return (h.person is None and not h.authenticated and not h.operator and h.trust is not ChannelTrust.INTERNAL
            and handle not in s.operators and handle not in set(s.names.values()) and not is_internal(handle))


def _remove(s: IdentityState, handle: str) -> IdentityState:
    """Retire une adresse, et la sort de l'index personne → adresses et des sessions d'opérateur (un compte qui
    n'existe plus en était peut-être une, ADR 0345)."""
    h = s.handles.get(handle)
    if h is None:
        return s
    person = h.person or handle
    left = tuple(k for k in s.by_person.get(person, ()) if k != handle)
    by_person = s.by_person.set(person, left) if left else s.by_person.delete(person)
    return replace(s, handles=s.handles.delete(handle), by_person=by_person,
                   operators=tuple(k for k in s.operators if k != handle))


@IDENTITY.process("identity.expire", catch_up=CatchUp.SKIP, max_quantum_s=3600, priority=90,
                  reads=[social_c.CLOSENESS])
class Expire:
    """Une fois par jour : les inconnues de passage silencieuses depuis ``stranger_ttl_days``, dont elle n'est pas
    proche, sont oubliées (``identity.expired``, public) — chaque faculté retire ce qu'elle en gardait."""

    def next_due(self, state: IdentityState, frame: Any, last_run: int | None) -> int | None:
        # une fois par période pleine : pas encore passée dans celle-ci → maintenant ; sinon au début de la suivante
        # (jamais « maintenant plus un jour », qui reculerait à chaque évaluation sans jamais venir)
        period_start = frame.now // EXPIRY_PERIOD * EXPIRY_PERIOD
        if last_run is None or last_run < period_start:
            return frame.now
        return period_start + EXPIRY_PERIOD

    async def run(self, ctx: Any) -> None:
        p = params(ctx.frame.env.params_of("identity", ctx.frame.root))
        ttl = p.stranger_ttl_days * DAY
        drafts = []
        for handle, h in ctx.state.handles.items():
            last = h.last_seen or h.first_seen
            if not last or ctx.now - last < ttl or not is_stranger(ctx.state, handle, h):
                continue
            if ctx.frame.get(social_c.CLOSENESS(handle)) != social_c.STRANGER:
                continue
            drafts.append(c.EXPIRED.draft(handle=handle, person=handle, last_seen=last,
                                          dedupe_key=f"expire:{handle}:{last}"))
        for i in range(0, len(drafts), 50):
            await ctx.emit(*drafts[i:i + 50])


@IDENTITY.process("identity.directory", catch_up=CatchUp.SKIP, max_quantum_s=600, priority=90)
class Directory:
    """L'identité apprend ce que l'annuaire réunit (ADR 0355). Une fiche qui tient les clés de deux personnes
    qu'elle connaît seulement (un nom dont on lui a parlé, un expéditeur du téléphone) les fait relier d'office
    (``identity.name_bound``, ``by`` : ``BY_DIRECTORY``) : cela n'ouvre rien, et se défait. Jamais vers quelqu'un
    qui lui parle, jamais ce qu'un opérateur a tenu à part ; et une liaison faite d'office tombe quand une
    opératrice a séparé les deux fiches. L'annuaire se lit par son port : il n'écrit rien au journal."""

    def __init__(self) -> None:
        #: ce qu'il a lu au dernier passage : la révision de l'annuaire, ses liaisons et ce qu'on a tenu à part
        self.seen: tuple[Any, ...] = ()

    def next_due(self, state: IdentityState, frame: Any, last_run: int | None) -> int | None:
        return frame.now if last_run is None else last_run + DIRECTORY_EVERY

    async def run(self, ctx: Any) -> None:
        port, journal = ctx.ports.get("contacts"), ctx.ports.get("store")
        if port is None or ctx.state is None:
            return
        s: IdentityState = ctx.state
        mark = (port.revision(), s.names, s.joined, s.dismissed)
        if self.seen and self.seen[0] == mark[0] and all(a is b for a, b in zip(self.seen[1:], mark[1:], strict=True)):
            return  # ni l'annuaire ni le registre n'ont bougé : le plan serait le même
        self.seen = mark
        held = port.held()
        if not held:
            return
        phones: dict[str, list[str]] = {}  # l'empreinte d'un expéditeur → ses clés, comme le journal les nomme
        if journal is not None and any(h.phone for h in held):
            for key in journal.subjects(PHONE_PREFIX):
                phones.setdefault(sender_digest(key), []).append(key)
        plan = directory_plan(ctx.state, sheets_of(held, phones), port.separated)
        drafts = [c.NAME_BOUND.draft(name=name, person=person, by=c.BY_DIRECTORY) for name, person in plan]
        for i in range(0, len(drafts), 50):
            await ctx.emit(*drafts[i:i + 50])


@IDENTITY.reducer(c.EXPIRED)
def _expired(s: IdentityState, e, cx) -> IdentityState:
    # une clé de sa mémoire reliée à cette adresse ne désignerait plus personne : elle redevient libre
    for key in s.aliases.get(e.data.handle, ()):
        s = _bind(s, key, None)
    return _remove(s, e.data.handle)


@IDENTITY.reducer(SUBJECT_FORGOTTEN)
def _person_forgotten(s: IdentityState, e, cx) -> IdentityState:
    """L'oubli d'une personne : ses adresses ne parlent plus pour elle (déliées, elles restent des adresses — un
    compte existe toujours), les noms reliés à elle et ce qu'on avait écarté pour elle s'en vont."""
    subject = e.data.subject
    for handle in handles_of(s, subject):
        h = s.handles.get(handle)
        if h is not None and h.person == subject:
            s = _put(s, handle, _unbound(h))
    # les clés reliées à elle redeviennent libres, et la sienne, si c'en est une, ne désigne plus personne
    for key in (*s.aliases.get(subject, ()), subject):
        s = _bind(s, key, None)
    dismissed = s.dismissed.without(lambda k: k == subject)
    dismissed = FrozenDict((k, tuple(p for p in v if p != subject)) for k, v in dismissed.items()
                           if any(p != subject for p in v))
    return replace(s, dismissed=dismissed)


# ── Revendications, preuves, liaisons ─────────────────────────────────────


def _unbound(h: Handle) -> Handle:
    return replace(h, person=None, certainty=0.0, via="")


def _claim_of(h: Handle, name: str, target: str | None, at: int, public: bool) -> Claim:
    trust = ChannelTrust.PUBLIC if public else h.trust
    base = privacy.apply_evidence(privacy.FLOORS[trust], "self_declared", trust)
    return Claim(name, target, base, at, ("self_declared",))


@IDENTITY.reducer(c.CLAIMED)
def _claimed(s: IdentityState, e, cx) -> IdentityState:
    d = e.data
    h = s.handles.get(d.handle)
    name = clean_display_name(d.name)
    if h is None or h.authenticated or not name:
        return s  # une session prouve déjà qui parle : « je suis Thomas » y est une blague
    if h.claim is not None and h.claim.target == d.target and same_name(name, h.claim.name) \
            and live_claim(h, e.at) is not None:
        return s  # elle le redit : la revendication en cours, et ses preuves, restent
    if d.target == d.handle:
        # personne d'autre ne porte ce nom : elle se présente. Une adresse liée ou déjà nommée
        # autrement ne se délie ni ne se renomme sur une phrase (« moi c'est pizza ce soir ») :
        # c'est une revendication, qui n'ouvre rien et ne défait rien
        if h.person or (h.name and not same_name(name, h.name)):
            h = replace(h, claim=_claim_of(h, name, d.handle, e.at, d.public))
        else:
            h = replace(h, name=h.name or name, claim=None)
    elif d.target is not None and d.target == h.person:
        return s  # elle le savait déjà
    else:
        # une autre identité revendiquée défait la liaison en cours : la
        # certitude gagnée pour l'une ne vaut rien pour l'autre
        h = replace(_unbound(h), claim=_claim_of(h, name, d.target, e.at, d.public))
    return _put(s, d.handle, h)


def aims_elsewhere(h: Handle, handle: str, claim: Claim | None = None) -> bool:
    """Sa revendication vise-t-elle une autre personne qu'elle connaît ? (Pas un simple
    nom qu'elle se donne — celui-là vise l'adresse elle-même — ni la personne liée.)"""
    claim = h.claim if claim is None else claim
    return claim is not None and claim.target is not None and claim.target not in (handle, h.person)


def denial_target(h: Handle, name: str, now: int = 0, person_name: str = "") -> str:
    """Ce que vise un démenti (« je ne suis pas Alice ») : sa liaison si c'est le
    nom de la personne liée (celui de l'adresse, ou ``person_name``, celui sous
    lequel elle connaît la personne), sa revendication si c'est le nom
    revendiqué, le nom qu'elle lui prête ; rien sinon (« c'est pas grave »)."""
    if h.person and (same_name(name, h.name) or (person_name and same_name(name, person_name))):
        return c.DENIES_BINDING
    if h.claim is not None and same_name(name, h.claim.name) and live_claim(h, now) is not None:
        return c.DENIES_CLAIM
    if h.name and same_name(name, h.name):
        return c.DENIES_NAME
    return ""


def _hinted(h: Handle, e: Any) -> Handle:
    d = e.data
    claim = h.claim
    if claim is None or not aims_elsewhere(h, d.handle) or d.item is None:
        return h
    if any(x.item == d.item for x in claim.hints):
        return h
    hint = Hint(int(d.item), int(d.message or 0), e.at, bool(d.rare))
    return replace(h, claim=replace(claim, hints=(*claim.hints, hint)[-HINTS_KEPT:]))


def with_evidence(h: Handle, e: Any) -> Handle:
    d = e.data
    bar = privacy.POLICY.private_threshold
    if d.kind == c.SHARED_HINT:
        return _hinted(h, e)
    if d.kind == c.SHARED_MEMORY:
        claim = h.claim
        if claim is None or not aims_elsewhere(h, d.handle):
            return h
        mark = f"item:{d.item}"
        if c.SHARED_MEMORY in claim.used or mark in claim.used:
            return h  # la même sorte de preuve ne compte qu'une fois
        certainty = privacy.apply_evidence(claim.certainty, c.SHARED_MEMORY, h.trust)
        claim = replace(claim, certainty=certainty, used=(*claim.used, c.SHARED_MEMORY, mark))
        if certainty >= bar:
            return replace(h, person=claim.target, certainty=certainty, via=c.VIA_CORROBORATED, name=claim.name,
                           claim=None)
        return replace(h, claim=claim)
    if d.kind == c.VOUCHED:
        # un opérateur se porte garant de la revendication : une preuve de plus,
        # pesée comme les autres (seule, elle ne franchit pas la barre en public)
        claim = h.claim
        if claim is None or not aims_elsewhere(h, d.handle) or c.VOUCHED in claim.used:
            return h
        certainty = privacy.apply_evidence(claim.certainty, c.VOUCHED, h.trust)
        claim = replace(claim, certainty=certainty, used=(*claim.used, c.VOUCHED))
        if certainty >= bar:
            return replace(h, person=claim.target, certainty=certainty, via=c.VIA_VOUCHED, name=claim.name,
                           claim=None)
        return replace(h, claim=claim)
    if d.kind == c.DENIED:
        target = d.denies or (denial_target(h, d.legacy_name) if d.legacy_name else "")
        if target == c.DENIES_BINDING and h.person:
            certainty = privacy.apply_evidence(h.certainty, c.DENIED, h.trust)
            h = _unbound(h) if certainty < bar else replace(h, certainty=certainty)
            return replace(h, name="") if h.person is None else h
        if target == c.DENIES_CLAIM and h.claim is not None:
            return replace(h, claim=None)
        if target == c.DENIES_NAME and h.name:
            return replace(h, name="")
        return h  # « c'est pas grave » : aucun nom qu'elle lui connaisse
    if d.kind == c.CONTRADICTED:
        if h.person:
            certainty = privacy.apply_evidence(h.certainty, c.CONTRADICTED, h.trust)
            return _unbound(h) if certainty < bar else replace(h, certainty=certainty)
        if h.claim:
            certainty = privacy.apply_evidence(h.claim.certainty, c.CONTRADICTED, h.trust)
            floor = privacy.FLOORS[h.trust]
            return replace(h, claim=None if certainty <= floor else replace(h.claim, certainty=certainty))
        return h
    if d.kind == c.REVOKED:
        return replace(_unbound(h), claim=None)
    return h


@IDENTITY.reducer(c.EVIDENCE)
def _evidence(s: IdentityState, e, cx) -> IdentityState:
    h = s.handles.get(e.data.handle)
    if h is None or h.authenticated:
        return s
    return _put(s, e.data.handle, with_evidence(h, e))


@IDENTITY.reducer(c.LINKED)
def _linked(s: IdentityState, e, cx) -> IdentityState:
    d = e.data
    if not d.handle or is_internal(d.handle) or is_known_only(d.handle):
        return s  # une clé de sa mémoire n'est jamais une adresse : rien ne parle par elle (ADR 0351)
    h = s.handles.get(d.handle)
    if h is None:
        # l'opérateur peut relier une adresse avant qu'elle ait écrit : pas encore vue
        channel = privacy.channel_of(d.handle)
        h = Handle(channel=channel, trust=privacy.channel_trust(channel), first_seen=0)
    if h.authenticated:
        return s  # une session parle pour elle-même : on ne la relie à personne
    if d.person is None or d.person == d.handle:
        h = replace(_unbound(h), claim=None)
    else:
        root = root_person(s, d.person)
        if root == d.handle or is_known_only(root):
            return s  # aucune adresse ne parle pour une personne qu'elle connaît seulement (ADR 0351)
        h = replace(h, person=root, certainty=privacy.BOUND, via=c.VIA_OPERATOR, claim=None)
    return _put(s, d.handle, h)


@IDENTITY.reducer(c.NAME_BOUND)
def _name_bound(s: IdentityState, e, cx) -> IdentityState:
    """Une clé de sa mémoire désigne cette personne (``None`` : plus personne). La liaison se garde comme elle a été
    dite (ADR 0351) : vers quelqu'un qui lui parle, sa personne du moment ; vers une personne qu'elle connaît
    seulement, la clé nommée — « l'Arthur du salon, c'est celui dont Bob parlait » —, et qui relie plus tard
    celle-ci emmène l'autre (``root_person`` suit la chaîne à chaque lecture). Jamais de boucle. Détacher deux
    personnes qu'elle connaît seulement se retient (``dismissed``) : rien ne les réunit plus d'office.

    Ce que l'annuaire dit (``by`` : ``BY_DIRECTORY``, ADR 0355) ne vaut qu'entre deux personnes qu'elle connaît
    seulement, que personne n'a tenues à part (``joinable``), et ne défait que ce qu'il a lui-même relié — sans
    rien retenir : la séparation est dans l'annuaire. Aucune liaison faite d'office ne mène à quelqu'un qui lui
    parle, même de proche en proche : quand un opérateur relie une clé à une telle personne, ce que l'annuaire
    avait relié sous elle redevient libre (``joined_under``)."""
    d = e.data
    directory = d.by == c.BY_DIRECTORY
    if not is_known_only(d.name):
        return s
    if d.person is None:
        if directory and d.name not in s.joined:
            return s
        old = s.names.get(d.name)
        s = _bind(s, d.name, None)
        if not directory and old is not None and is_known_only(old):
            s = replace(s, dismissed=s.dismissed.set(d.name, tuple(sorted({*s.dismissed.get(d.name, ()), old}))))
        return s
    if directory and not joinable(s, d.name, d.person):
        return s
    target = d.person if is_known_only(d.person) else root_person(s, d.person)
    if is_internal(target) or d.name in chain(s, target):
        return s
    s = _bind(s, d.name, target)
    if directory:
        s = replace(s, joined=tuple(sorted({*s.joined, d.name})))
    elif d.name in s.joined:  # un opérateur redit ce que l'annuaire avait relié : la liaison est la sienne
        s = replace(s, joined=tuple(k for k in s.joined if k != d.name))
    if not directory and not is_known_only(root_person(s, d.name)):
        # vers quelqu'un qui lui parle, toujours un opérateur : ce que l'annuaire avait relié d'office sous cette clé
        # ne la suit pas (ADR 0355) — ni le verdict ni ce qui se dit à cette personne ne passent par un tel maillon
        for key in joined_under(s, d.name):
            s = _bind(s, key, None)
    return _no_longer_apart(s, d.name)


def _no_longer_apart(s: IdentityState, key: str) -> IdentityState:
    """Ce qu'on réunit n'est plus « à part » : entre les clés de la personne que cette liaison vient de faire, les
    décisions qui les tenaient à part (``dismissed``) tombent, dans les deux sens et quelle que soit la clé qui les
    portait — un détachement note la cible d'alors, qui n'est pas toujours la racine qu'on relie de nouveau."""
    together = set(keys_of(s, key))
    dismissed = s.dismissed
    for k in sorted(together.intersection(dismissed)):
        left = tuple(p for p in dismissed[k] if p not in together)
        if len(left) != len(dismissed[k]):
            dismissed = dismissed.set(k, left) if left else dismissed.delete(k)
    return s if dismissed is s.dismissed else replace(s, dismissed=dismissed)


@IDENTITY.reducer(c.NAME_DISMISSED)
def _name_dismissed(s: IdentityState, e, cx) -> IdentityState:
    """« Ce n'est pas elle » : la console ne repropose plus ce couple. Rien n'est relié ni délié."""
    d = e.data
    if not d.name.startswith(NAMED) or not d.person:
        return s
    person = root_person(s, d.person)
    if person.startswith(NAMED) or is_internal(person):
        return s
    gone = s.dismissed.get(d.name, ())
    if person in gone:
        return s
    return replace(s, dismissed=s.dismissed.set(d.name, tuple(sorted({*gone, person}))))


def _bind(s: IdentityState, key: str, person: str | None) -> IdentityState:
    """Relie une clé de sa mémoire à une personne (``None`` : la délie), et tient l'index personne → clés reliées."""
    old = s.names.get(key)
    if old == person:
        return s
    if key in s.joined:  # une liaison qui change n'est plus celle que l'annuaire avait faite
        s = replace(s, joined=tuple(k for k in s.joined if k != key))
    aliases = s.aliases
    if old is not None:
        left = tuple(k for k in aliases.get(old, ()) if k != key)
        aliases = aliases.set(old, left) if left else aliases.delete(old)
    if person is None:
        return replace(s, names=s.names.delete(key), aliases=aliases)
    aliases = aliases.set(person, tuple(sorted({*aliases.get(person, ()), key})))
    return replace(s, names=s.names.set(key, person), aliases=aliases)


# ── Lectures ──────────────────────────────────────────────────────────────


def chain(s: IdentityState, key: str) -> tuple[str, ...]:
    """Une clé de sa mémoire et celles qu'on atteint en suivant ses liaisons (``names``), dans l'ordre ; la dernière
    est celle où la chaîne s'arrête : une clé qui ne désigne qu'elle-même, ou une adresse, une personne. Bornée :
    une clé déjà vue arrête la marche (le réducteur refuse les boucles)."""
    seen = [key]
    while is_known_only(seen[-1]):
        nxt = s.names.get(seen[-1])
        if nxt is None or nxt in seen:
            break
        seen.append(nxt)
    return tuple(seen)


def joined_under(s: IdentityState, key: str) -> tuple[str, ...]:
    """Les clés que l'annuaire a reliées d'office sous cette clé (ADR 0355) : en descendant ses liaisons, les
    premières faites d'office (triées). Vers quelqu'un qui lui parle, elles ne suivent pas."""
    out: list[str] = []
    todo = [key]
    while todo:
        for k in s.aliases.get(todo.pop(), ()):
            (out if k in s.joined else todo).append(k)
    return tuple(sorted(out))


def root_person(s: IdentityState, key: str) -> str:
    """La personne du registre qu'une clé désigne (ADR 0351) : celle d'une adresse ; pour une clé de sa mémoire,
    celle où mène la chaîne de ses liaisons — une personne qui lui parle (par une de ses adresses aussi : une
    adresse reliée depuis à quelqu'un y mène), ou la clé d'une personne qu'elle connaît seulement. Ce n'est pas ce
    que la clé vaut devant qui écoute : ``spoken_person``."""
    end = chain(s, key)[-1]
    h = s.handles.get(end)
    return h.person if h is not None and h.person else end


def spoken_person(s: IdentityState, key: str) -> str:
    """Ce qu'une clé vaut devant qui écoute — ce que lisent les verdicts (``identity.person``). Une adresse : sa
    personne. Un nom dont on lui a parlé : la personne qui lui parle à qui on l'a relié (ADR 0048), sinon lui-même —
    deux personnes qu'elle connaît seulement, réunies, gardent chacune la règle de sa clé. Une clé du téléphone :
    toujours elle-même, même reliée (ADR 0120 : ce qu'un téléphone a montré reste à qui l'a montré). Relier dans le
    registre n'ouvre donc rien de plus qu'avant l'ADR 0351 ; et une liaison que l'annuaire a faite d'office ne mène
    jamais à quelqu'un qui lui parle (le réducteur la défait ; ici, par précaution, elle ne se suit pas)."""
    if not is_known_only(key):
        return root_person(s, key)
    if not key.startswith(NAMED):
        return key
    links = chain(s, key)
    if any(k in s.joined for k in links[:-1]):  # un maillon fait d'office n'ouvre rien (ADR 0355)
        return key
    end = s.handles.get(links[-1])
    person = end.person if end is not None and end.person else links[-1]
    return key if is_known_only(person) else person


def handles_of(s: IdentityState, person: str) -> tuple[str, ...]:
    """Les adresses d'une personne (triées) : celles qui parlent pour elle, et elle-même si c'est une adresse."""
    return s.by_person.get(person, ())


def bound_to(s: IdentityState, person: str) -> tuple[str, ...]:
    """Les clés de sa mémoire reliées directement à cette personne, ou à l'une de ses adresses (triées)."""
    return tuple(sorted({k for at in (person, *handles_of(s, person)) for k in s.aliases.get(at, ())}))


def aliases_of(s: IdentityState, person: str) -> tuple[str, ...]:
    """Toutes les clés de sa mémoire qui désignent cette personne (triées) : celles reliées à elle ou à l'une de ses
    adresses, et de proche en proche celles reliées à celles-là."""
    out: set[str] = set()
    todo = [person, *handles_of(s, person)]
    while todo:
        for k in s.aliases.get(todo.pop(), ()):
            if k not in out and k != person:
                out.add(k)
                todo.append(k)
    return tuple(sorted(out))


def keys_of(s: IdentityState, key: str) -> tuple[str, ...]:
    """Toutes les clés qui désignent la personne du registre de cette clé : la sienne d'abord, ses adresses, puis
    les clés de sa mémoire qu'on lui a reliées, de proche en proche (ADR 0351). Une clé inconnue ne désigne
    qu'elle-même."""
    person = root_person(s, key) or key
    return tuple(dict.fromkeys((person, *handles_of(s, person), *aliases_of(s, person))))


def held_apart(s: IdentityState, a: str, b: str) -> bool:
    """Un opérateur a-t-il tenu à part ces deux personnes du registre (``dismissed`` : une suggestion écartée, deux
    personnes connues détachées) ? Lu sur toutes leurs clés : ce qui est dit d'une clé vaut pour sa personne."""
    ka, kb = set(keys_of(s, a)), set(keys_of(s, b))
    return (any(p in kb for k in ka for p in s.dismissed.get(k, ()))
            or any(p in ka for k in kb for p in s.dismissed.get(k, ())))


def joinable(s: IdentityState, name: str, target: str) -> bool:
    """L'annuaire peut-il relier d'office cette clé à cette autre (ADR 0355) ? Deux clés de sa mémoire ; la première
    libre (elle ne désigne encore qu'elle-même) ; la seconde d'une personne qu'elle connaît seulement, une autre ;
    et qu'aucun opérateur n'a tenues à part. Vers quelqu'un qui lui parle, c'est toujours un opérateur."""
    if not (is_known_only(name) and is_known_only(target)) or name in s.names:
        return False
    person = root_person(s, target)
    return is_known_only(person) and person != name and not held_apart(s, name, target)


def sheets_of(held: Sequence[Held], phones: dict[str, list[str]]) -> list[tuple[int, str, tuple[str, ...]]]:
    """Ce que chaque fiche de l'annuaire tient des clés de sa mémoire : (la fiche, la personne à qui elle est
    reliée, ses clés). ``phones`` : l'empreinte d'un expéditeur du téléphone → ses clés, comme le journal les nomme
    (l'identifiant de la fiche est ``<appli>:<empreinte>``)."""
    out = []
    for h in held:
        keys = [*h.told]
        for value in h.phone:
            keys += phones.get(value.split(":", 1)[-1], ())
        out.append((h.contact, h.person, tuple(dict.fromkeys(k for k in keys if is_known_only(k)))))
    return out


def directory_plan(s: IdentityState, sheets: Sequence[tuple[int, str, tuple[str, ...]]],
                   separated: Callable[[int, int], bool], limit: int = DIRECTORY_MAX) -> list[tuple[str, str | None]]:
    """Ce que l'annuaire fait relier ou délier d'office (ADR 0355), dans l'ordre : des (clé, cible) pour
    ``identity.name_bound`` (``None`` : défaire). ``sheets`` : ce que chaque fiche tient (``sheets_of``) ;
    ``separated`` : une opératrice a-t-elle tenu ces deux fiches à part ?

    - **Défaire** : une liaison faite d'office tombe quand la clé et sa cible sont sur deux fiches qu'une opératrice
      a séparées — jamais parce qu'une fiche manque (un annuaire qui se reconstruit ne défait rien).
    - **Relier** : sur une fiche que rien ne relie à quelqu'un qui lui parle, les personnes connues de ses clés n'en
      font qu'une. Une liaison part toujours d'une clé libre, vers une clé de la même fiche — celle-ci sur la fiche,
      ou sans fiche à elle : jamais entre deux clés que l'annuaire tient sur deux fiches."""
    where: dict[str, set[int]] = {}
    for contact, _person, keys in sheets:
        for key in keys:
            where.setdefault(key, set()).add(contact)
    plan: list[tuple[str, str | None]] = []
    for key in s.joined:
        mine, theirs = where.get(key, set()), where.get(s.names.get(key, ""), set())
        if mine and theirs and not mine & theirs and any(separated(a, b) for a in mine for b in theirs):
            plan.append((key, None))
            s = _bind(s, key, None)
    for contact, person, keys in sheets:
        while not person and len(plan) < limit:
            groups: dict[str, list[str]] = {}
            for key in keys:
                root = root_person(s, key)
                if is_known_only(root):
                    groups.setdefault(root, []).append(key)
            edge = _edge(s, where, contact, groups)
            if edge is None:
                break
            plan.append(edge)
            s = _bind(s, *edge)
    return plan[:limit]


def _edge(s: IdentityState, where: dict[str, set[int]], contact: int,
          groups: dict[str, list[str]]) -> tuple[str, str] | None:
    """La première liaison possible entre deux personnes connues qu'une fiche réunit : la clé libre de l'une (sa
    racine) vers une clé de l'autre que la fiche tient."""
    roots = sorted(groups, key=key_rank)
    for i, main in enumerate(roots):
        for other in roots[i + 1:]:
            for name, into in ((other, main), (main, other)):
                if where.get(name) and contact not in where[name]:
                    continue  # sa clé libre est sur une autre fiche : l'annuaire ne les tient pas ensemble
                target = into if into in groups[into] else sorted(groups[into], key=key_rank)[0]
                if joinable(s, name, target):
                    return name, target
    return None


def confirmed(h: Handle) -> bool:
    """Une adresse qui parle pour elle-même, ou reliée par une décision d'opérateur."""
    return not h.person or h.via in c.CONFIRMED_VIA


def thread_of(s: IdentityState, handle: str) -> tuple[str, ...]:
    """Les adresses dont le fil verbatim peut se montrer à qui écrit par ``handle``."""
    h = s.handles.get(handle)
    if h is not None and not confirmed(h):
        return (handle,)  # par simple recoupement : son propre fil, rien de plus tant qu'on n'a pas confirmé
    person = root_person(s, handle)
    out = {handle, person} | {k for k in handles_of(s, person) if confirmed(s.handles[k])}
    return tuple(sorted(out))


def first_seen_of(s: IdentityState, person: str, fallback: int) -> int:
    """La première fois qu'elle a été vue, toutes adresses ; 0 : jamais encore (un compte créé, une adresse
    reliée avant d'avoir écrit)."""
    seen = [s.handles[k].first_seen for k in handles_of(s, person) if k in s.handles and s.handles[k].first_seen]
    return min(seen) if seen else fallback


def name_of(s: IdentityState, person: str) -> str:
    h = s.handles.get(person)
    if h is not None and h.name:
        return h.name
    if person.startswith(NAMED):
        return named_label(person).title()
    if is_known_only(person):
        return known_label(person)  # un expéditeur du téléphone : son nom tel que le téléphone l'écrit
    for k in handles_of(s, person):
        if s.handles[k].name:
            return s.handles[k].name
    return ""


def declared_owners(frame: Frame) -> tuple[str, ...]:
    return params(frame.env.params_of("identity", frame.root)).owners


def people(s: IdentityState, frame: Frame) -> dict[str, tuple[str, ...]]:
    """Chaque personne connue et ses adresses (une adresse déclarée propriétaire qui
    n'a jamais écrit est une personne sans adresse)."""
    out: dict[str, tuple[str, ...]] = dict(s.by_person.items())
    for key in declared_owners(frame):
        out.setdefault(root_person(s, key), ())
    return out


_TRUST_RANK = {ChannelTrust.INTERNAL: 0, ChannelTrust.PUBLIC: 1, ChannelTrust.ACCOUNT: 2,
               ChannelTrust.AUTHENTICATED: 3}


def principal(s: IdentityState, person: str) -> str | None:
    """Son adresse principale : celle dont le canal prouve le plus (puis elle-même,
    puis la plus ancienne)."""
    known = [k for k in handles_of(s, person) if k in s.handles]
    if not known:
        return None
    return max(known, key=lambda k: (_TRUST_RANK[s.handles[k].trust], k == person, -s.handles[k].first_seen, k))


#: les dernières tables des noms portés, par état (ses index immuables) : une présomption se lit pour chaque mention
#: nommée, et rebâtir la table à chaque fois parcourait toutes les personnes connues (ADR 0075)
_WORN: list[tuple[Any, Any, dict[str, list[tuple[str, tuple[str, ...]]]]]] = []
_WORN_KEPT = 4


def worn_names(s: IdentityState) -> dict[str, list[tuple[str, tuple[str, ...]]]]:
    """Les noms que portent les personnes connues (le sien, ceux de ses adresses), repliés comme la mémoire forme
    ses clés, rangés par premier mot. Une table par état : à lire, jamais à modifier."""
    for by_person, handles, worn in _WORN:
        if by_person is s.by_person and handles is s.handles:
            return worn
    out: dict[str, list[tuple[str, tuple[str, ...]]]] = {}
    for person in s.by_person.keys():
        if person.startswith(NAMED) or not is_identifiable(person):
            continue
        names = {name_of(s, person)} | {s.handles[k].name for k in handles_of(s, person) if k in s.handles}
        for words in sorted({tuple(fold(n).split()) for n in names if n}):
            if words:
                out.setdefault(words[0], []).append((person, words))
    _WORN[:] = [(s.by_person, s.handles, out), *_WORN[: _WORN_KEPT - 1]]
    return out


def bearers(s: IdentityState, key: str,
            worn: dict[str, list[tuple[str, tuple[str, ...]]]] | None = None) -> list[str]:
    """Les personnes connues qui portent ce nom : le nom complet, ou un prénom seul d'un côté (« Carol » et
    « Carol Dupont » s'accordent, « Carol Dupont » et « Carol Martin » non). Une suggestion, jamais une liaison :
    deux Carol ne se confondent pas d'elles-mêmes (ADR 0048)."""
    said = tuple(fold(known_label(key)).split()) if is_known_only(key) else ()
    if not said:
        return []
    worn = worn_names(s) if worn is None else worn
    return sorted({p for p, words in worn.get(said[0], ()) if words == said or len(words) == 1 or len(said) == 1})


def presumed(s: IdentityState, key: str, worn: dict[str, list[tuple[str, tuple[str, ...]]]] | None = None) -> str:
    """La personne qu'une mention désigne présumément (ADR 0075) : la seule connue qui porte ce nom, tant que la
    mention ne mène à personne qui lui parle et qu'un opérateur n'a pas écarté ce couple ; ``""`` sinon. Lue à
    chaque fois : une seconde Alice connue, et la présomption tombe d'elle-même (deux Alice ne se devinent pas).
    Chaque mention pour elle-même : réunie à une autre personne qu'elle connaît seulement (ADR 0351), elle garde sa
    présomption et ce qu'on a écarté pour elle — la réunion n'en ouvre ni n'en ferme aucune."""
    if not key.startswith(NAMED) or not is_known_only(root_person(s, key)):
        return ""
    found = bearers(s, key, worn)
    return found[0] if len(found) == 1 and found[0] not in s.dismissed.get(key, ()) else ""


def resolve_target(s: IdentityState, handle: str, name: str) -> str | None:
    """Qui « Alice » désigne-t-il ? Une seule personne connue sous ce nom →
    elle ; aucune → l'adresse elle-même (elle se présente) ; plusieurs →
    ``None`` (on ne peut pas savoir laquelle). Ne fondent une personne que
    les adresses qui se prouvent (compte, liaison) ; une revendication en
    attente n'en fonde aucune."""
    found: set[str] = set()
    for key, h in s.handles.items():
        if key == handle:
            continue
        if not (h.authenticated or h.person or h.trust is ChannelTrust.ACCOUNT):
            continue
        if h.claim is not None and not h.person:
            continue
        person = h.person or key
        if person != handle and same_name(name, name_of(s, person)):
            found.add(person)
    if not found:
        return handle
    return found.pop() if len(found) == 1 else None


def live_claim(h: Handle, now: int) -> Claim | None:
    """Sa revendication, si elle ne s'est pas éteinte (jamais confirmée à temps)."""
    claim = h.claim
    if claim is not None and now and now - claim.at > privacy.POLICY.pending_claim_ttl_days * DAY:
        return None
    return claim


def _certainty(h: Handle, trust: ChannelTrust) -> float:
    if h.authenticated:
        return privacy.VERIFIED
    if h.person:
        return privacy.effective(h.certainty, trust)
    # elle-même : aussi sûre que son transport prouve la continuité du compte
    return privacy.CEILINGS[trust] if trust is ChannelTrust.ACCOUNT else privacy.effective(0.0, trust)


def view_of(s: IdentityState, handle: str, now: int = 0) -> c.IdentityView:
    h = s.handles.get(handle)
    if h is None:
        trust = ChannelTrust.INTERNAL if is_internal(handle) else ChannelTrust.PUBLIC
        return c.IdentityView(handle, handle, "", trust, 0.0, False, False, False)
    claim = live_claim(h, now)  # une revendication jamais confirmée s'éteint
    person = h.person or handle
    return c.IdentityView(
        handle=handle, person=person, name=h.name, trust=h.trust, certainty=_certainty(h, h.trust),
        authenticated=h.authenticated, operator=h.operator, known=True, bound=bool(h.person),
        claim=claim.name if claim else "", claim_certainty=privacy.effective(claim.certainty, h.trust) if claim else 0.0,
        claim_target=claim.target if claim else None, channel=h.channel, push=h.push,
        first_seen=first_seen_of(s, person, h.first_seen), via=h.via if h.person else "",
    )


@IDENTITY.fact(c.PERSON)
def _person(s: IdentityState, cx, handle: str) -> str:
    return spoken_person(s, handle) or handle


@IDENTITY.fact(c.KNOWN)
def _known(s: IdentityState, cx, key: str) -> str:
    return root_person(s, key) or key


@IDENTITY.fact(c.PRESUMED)
def _presumed(s: IdentityState, cx, key: str) -> str:
    return presumed(s, key)


@IDENTITY.fact(c.IDENTITY)
def _identity(s: IdentityState, cx, handle: str) -> c.IdentityView:
    return view_of(s, handle, cx.now)


@IDENTITY.fact(c.HANDLES)
def _handles(s: IdentityState, cx, person: str) -> tuple[str, ...]:
    return handles_of(s, person)


@IDENTITY.fact(c.KEYS)
def _keys(s: IdentityState, cx, key: str) -> tuple[str, ...]:
    return keys_of(s, key)


@IDENTITY.fact(c.REACHABLE)
def _reachable(s: IdentityState, cx, person: str) -> tuple[str, ...]:
    return tuple(k for k in handles_of(s, person) if s.handles[k].push and confirmed(s.handles[k]))


@IDENTITY.fact(c.THREAD)
def _thread(s: IdentityState, cx, handle: str) -> tuple[str, ...]:
    return thread_of(s, handle)


def proves_owner(key: str, h: Handle | None, declared: set[str] | frozenset[str]) -> bool:
    """Cette adresse prouve-t-elle d'elle-même être une propriétaire ? Une session
    d'opérateur, ou une adresse déclarée sur un canal qui prouve le compte."""
    if h is None:
        return False
    if h.authenticated and h.operator:
        return True
    return key in declared and h.trust in _PROVEN


def owner_person(s: IdentityState, person: str, declared: set[str] | frozenset[str]) -> bool:
    """La personne est-elle une propriétaire : une de ses adresses le prouve (ou une adresse
    déclarée qui n'a encore jamais écrit)."""
    for k in handles_of(s, person) or (person,):
        h = s.handles.get(k)
        if proves_owner(k, h, declared) or (h is None and k in declared):
            return True
    return False


def speaks_as_owner(s: IdentityState, handle: str, declared: set[str] | frozenset[str]) -> bool:
    """Qui écrit par cette adresse a-t-il les droits d'une propriétaire ? Elle le
    prouve elle-même, ou un opérateur l'a reliée à une propriétaire sur un canal
    qui prouve le compte. Jamais une liaison par recoupement ou garantie."""
    h = s.handles.get(handle)
    if h is None or is_internal(handle) or not is_identifiable(handle) or h.trust not in _PROVEN:
        return False
    if proves_owner(handle, h, declared):
        return True
    return bool(h.person) and h.via == c.VIA_OPERATOR and owner_person(s, h.person, declared)


@IDENTITY.fact(c.IS_OWNER)
def _is_owner(s: IdentityState, cx, person: str) -> bool:
    return owner_person(s, person, set(params(cx.params).owners))


@IDENTITY.fact(c.SPEAKS_AS_OWNER)
def _speaks_as_owner(s: IdentityState, cx, handle: str) -> bool:
    return speaks_as_owner(s, handle, set(params(cx.params).owners))


@IDENTITY.fact(c.OWNERS)
def _owners(s: IdentityState, cx) -> tuple[str, ...]:
    declared = set(params(cx.params).owners)
    # les adresses qui le prouvent : une session d'opérateur, ou une adresse déclarée (seulement elles)
    proving = [*s.operators, *(k for k in declared if proves_owner(k, s.handles.get(k), declared))]
    out = {root_person(s, k) for k in proving}
    out |= {k for k in declared if k not in s.handles}
    return tuple(sorted(out))


@IDENTITY.fact(c.ACCOUNTS)
def _accounts(s: IdentityState, cx) -> tuple[str, ...]:
    return tuple(sorted(k for k, h in s.handles.items() if h.authenticated and k.startswith(ACCOUNT_PREFIX)))


@IDENTITY.fact(c.DISCLOSURE, reads=[affect_c.WARMTH, social_c.CLOSENESS])
def _disclosure(s: IdentityState, cx, arg: tuple[Any, ...]) -> Disclosure:
    try:
        handle, channel, public = arg
    except (TypeError, ValueError):
        return privacy.CLOSED
    if not isinstance(handle, str) or is_internal(handle):
        return privacy.CLOSED
    h = s.handles.get(handle)
    if h is None:
        trust = privacy.channel_trust(channel)
        return privacy.decide(privacy.effective(0.0, trust), trust, public=bool(public))
    person = root_person(s, handle)
    identifiable = is_identifiable(handle)
    warmth = cx.facts.get(affect_c.WARMTH(person)) if identifiable else 0.0
    closeness = cx.facts.get(social_c.CLOSENESS(person)) if identifiable else ""
    owner = identifiable and owner_person(s, person, set(params(cx.params).owners))
    return privacy.decide(_certainty(h, h.trust), h.trust, closeness=closeness, warmth=warmth,
                          public=bool(public) or h.trust is ChannelTrust.PUBLIC, owner=owner)


@IDENTITY.invariant("calibration de la confiance")
def _calibration(params: Any) -> str | None:
    return privacy.POLICY.check()


def known_as(s: IdentityState, person: str) -> str:
    """Le nom sous lequel elle connaît une personne (repli : la clé)."""
    return name_of(s, person) or person
