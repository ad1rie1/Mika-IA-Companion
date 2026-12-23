"""Contrat d'``identity`` : qui est derrière une adresse, à quel point elle en
est sûre, et ce que ça ouvre.

Une **clé de personne** est l'adresse d'une personne (``user_7``, ``ext_42``)
ou, pour quelqu'un qu'elle connaît sans qu'il lui parle, une clé de sa mémoire :
un nom dont on lui a parlé (``name:<portée>:<nom replié>``), un expéditeur du
téléphone de quelqu'un (``phone:<empreinte>:<nom>``). Une adresse parle pour
elle-même, sauf si elle a été **liée** à une autre personne : quand ce qu'elle
a dit recoupe ce que seule cette personne pouvait savoir, ou quand un opérateur
l'a relié.

Toute personne qu'elle connaît est une identité (ADR 0351), dans l'un de deux
états : elle **lui parle** (des adresses, des droits, un lien) ou elle est
seulement **connue** (une clé de sa mémoire, ses alias, rien d'autre : aucune
adresse ne parle jamais pour elle). Les clés de sa mémoire sont des **alias** :
une liaison (``identity.name_bound``) en relie une à une personne, sans qu'un
souvenir soit réécrit, et se lit de proche en proche.

Deux lectures, à ne jamais confondre :

- **le registre** — ``KNOWN`` (la personne qu'une clé désigne), ``KEYS`` (toutes
  les clés d'une personne) : pour retrouver, montrer, compter et oublier ;
- **le verdict** — ``PERSON`` (ce qu'une clé vaut devant qui écoute) : il ne suit
  qu'un nom raconté relié à quelqu'un qui lui parle (ADR 0048). Une clé du
  téléphone y reste elle-même (ADR 0120), deux personnes connues réunies y
  gardent chacune sa règle. Relier dans le registre n'ouvre donc rien.

La confiance ne monte que par des preuves que le noyau mesure (connexion,
recoupement de souvenirs privés, lien d'opérateur) ; le modèle, lui, ne peut
que douter ou oublier une liaison — jamais s'en laisser conter.

Un **recoupement** se gagne sur deux messages espacés, jamais dans celui qui
revendique, dont un au moins s'appuie sur un détail rare (un nom propre, un
nombre, une date) ; tant qu'un opérateur ne l'a pas confirmée, une liaison
par simple recoupement n'ouvre pas le fil verbatim des autres adresses de la
personne et ne lui écrit pas d'elle-même par cette adresse.

Les **droits d'une propriétaire** tiennent à l'adresse qui parle, pas à la
personne : une session d'opérateur, une adresse déclarée sur un canal qui
prouve le compte, ou une adresse qu'un opérateur a reliée à une propriétaire
sur un tel canal — jamais dans un salon public.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from mika.contracts import presence as presence_c
from mika.contracts import transcript as transcript_c
from mika.kernel.events import Content, Payload, event_type
from mika.kernel.facts import FactFamily, FactKey
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard
from mika.kernel.language import quoted
from mika.vocab import access, privacy
from mika.vocab.people import PHONE_PREFIX, clean_display_name
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import ChannelTrust, Disclosure

OWNER = "identity"

SHARED_MEMORY = "shared_memory"
#: la première moitié d'un recoupement : un souvenir recoupé, qui ne compte
#: qu'avec un second, sur un autre message (sans poids à lui seul)
SHARED_HINT = "shared_hint"
#: un opérateur se porte garant d'une revendication (compte une fois)
VOUCHED = "vouched"
DENIED = "denied"
CONTRADICTED = "contradicted"
REVOKED = "revoked"

#: Ce que vise un démenti, jugé à la lecture (le texte du nom démenti, lui, s'oublie).
DENIES_BINDING, DENIES_CLAIM, DENIES_NAME = "binding", "claim", "name"
#: Comment une adresse a été reliée : par un opérateur (« Relier »), par sa garantie, par recoupement.
VIA_OPERATOR, VIA_VOUCHED, VIA_CORROBORATED = "operator", "vouched", "corroborated"
#: Une liaison qu'un opérateur a décidée : seule celle-là ouvre tout ce qui est verbatim.
CONFIRMED_VIA = frozenset({VIA_OPERATOR, VIA_VOUCHED})


class Claimed(Payload):
    """« Moi c'est Alice. » ``target`` : la personne revendiquée — l'adresse
    elle-même quand personne d'autre ne porte ce nom (elle se présente),
    ``None`` quand plusieurs le portent (on ne sait pas laquelle)."""

    handle: str
    name: str
    target: str | None = None
    message: int | None = None
    public: bool = False


class Evidence(Payload):
    """Une raison de croire, ou de ne plus croire. ``kind`` : une clé de
    ``vocab.privacy.EVIDENCE`` ou ``COUNTER_EVIDENCE`` (ou ``SHARED_HINT``).

    Le nom démenti et la note sont des textes gardés à part : l'oubli les
    atteint (la personne revendiquée est un sujet, ``about``). Ce que vise un
    démenti est jugé à la lecture (``denies``) : le réducteur ne relit jamais
    un nom."""

    handle: str
    kind: str
    name: Content | None = None  # le nom refusé (démenti)
    item: int | None = None  # le souvenir recoupé
    message: int | None = None
    by: str = "kernel"  # kernel | tool | operator (l'opérateur lui-même est nommé par l'audit)
    note: Content | None = None
    #: un démenti vise sa liaison, sa revendication, ou le nom qu'elle lui prête (``DENIES_*``)
    denies: str = ""
    #: le recoupement s'appuie sur un détail rare (un nom propre, un nombre, une date)
    rare: bool = False
    #: la personne que la preuve concerne (celle qu'elle dit être)
    about: tuple[str, ...] = ()
    #: avant la version 2, le nom démenti et la note étaient gardés en clair (journal ancien)
    legacy_name: str = ""
    legacy_note: str = ""


def _evidence_v1(raw: dict[str, Any]) -> dict[str, Any]:
    """v1 → v2 : le nom et la note passent en clair dans les champs d'héritage ;
    rien d'autre ne change (le démenti se juge alors comme avant, par le nom)."""
    raw = dict(raw)
    raw["legacy_name"] = str(raw.pop("name", "") or "")
    raw["legacy_note"] = str(raw.pop("note", "") or "")
    return raw


class Linked(Payload):
    """Un opérateur relie une adresse à une personne (``None`` : délie)."""

    handle: str
    person: str | None
    by: str = "operator"


#: qui relie d'office deux personnes qu'elle connaît seulement : l'annuaire, qui les tient pour une seule fiche
#: (``NameBound.by``) — jamais vers quelqu'un qui lui parle
BY_DIRECTORY = "directory"


class NameBound(Payload):
    """La personne que sa mémoire range sous cette clé (``name:…``, un nom dont on lui a parlé ; ``phone:…``, un
    expéditeur du téléphone de quelqu'un) est cette personne-là (``None`` : défait) : quelqu'un qui lui parle, ou
    une autre personne qu'elle connaît seulement (ADR 0351). Vers quelqu'un qui lui parle, toujours la décision d'un
    opérateur, jamais une ressemblance de nom : deux Alice ne se confondent pas d'elles-mêmes (ADR 0048). Entre deux
    personnes qu'elle connaît seulement, l'annuaire qui les tient pour une seule fiche peut aussi le dire
    (``by`` : ``BY_DIRECTORY``) : cela n'ouvre rien, et se défait."""

    name: str
    person: str | None
    by: str = "operator"


class NameDismissed(Payload):
    """Un opérateur écarte une suggestion de la console : la personne dont on lui a parlé sous ce nom
    (``name:carol``) n'est pas cette personne-là. Rien n'est relié ni délié — seul ``NameBound`` relie — : la
    console ne repropose plus ce couple."""

    name: str
    person: str
    by: str = "operator"


class Registered(Payload):
    """Un compte du système (web, console) tel qu'il est : il existe comme personne,
    authentifiée, sous son nom (nom complet, sinon identifiant), dès sa création — sans
    attendre qu'il se connecte. Réémis quand le compte change (nom, rôle, activité)."""

    handle: str
    name: str
    operator: bool = False
    active: bool = True
    #: l'application qui reçoit hors ligne (ADR 0062) : ``"mobile"`` quand le compte en a une vivante (on peut
    #: lui écrire absente), ``""`` quand il n'en a plus, ``None`` quand rien n'est dit (un journal d'avant)
    messaging: str | None = None


class Expired(Payload):
    """Une inconnue de passage oubliée : une adresse jamais reliée ni authentifiée, dont elle n'est pas proche,
    silencieuse depuis ``stranger_ttl_days`` — ou le compte d'un système qui ne l'a plus (ADR 0345 : sinon il restait
    une homonyme de la vraie personne). Public : chaque faculté retire ce qu'elle gardait d'elle (sa posture, ses
    heures, ses attentes…), comme à l'oubli d'une personne — sinon six tranches grossissaient avec chaque
    correspondant vu une fois (audit du 2026-10-26)."""

    handle: str
    person: str
    last_seen: int


CLAIMED = event_type("identity.claimed", OWNER, Claimed, public=True, subjects=("handle",))
EVIDENCE = event_type("identity.evidence", OWNER, Evidence, version=2, public=True, upcasters={1: _evidence_v1},
                      content=("name", "note"), subjects=("handle", "about"))
LINKED = event_type("identity.linked", OWNER, Linked, public=True, subjects=("handle",))
REGISTERED = event_type("identity.registered", OWNER, Registered, public=True, subjects=("handle",))
NAME_BOUND = event_type("identity.name_bound", OWNER, NameBound, public=True, subjects=("name",))
NAME_DISMISSED = event_type("identity.name_dismissed", OWNER, NameDismissed, subjects=("name", "person"))
EXPIRED = event_type("identity.expired", OWNER, Expired, public=True, subjects=("handle", "person"))
ALL = (CLAIMED, EVIDENCE, LINKED, REGISTERED, NAME_BOUND, NAME_DISMISSED, EXPIRED)


@dataclass(frozen=True, slots=True)
class IdentityView:
    handle: str
    person: str  # la clé de personne pour laquelle l'adresse parle
    name: str
    trust: ChannelTrust  # ce que prouve le transport de cette adresse
    certainty: float  # que cette adresse soit bien ``person`` (effective sur ce transport)
    authenticated: bool
    operator: bool
    known: bool  # l'adresse a déjà été vue
    bound: bool = False  # liée à une autre personne qu'elle-même
    claim: str = ""  # un nom revendiqué, pas encore confirmé
    claim_certainty: float = 0.0
    claim_target: str | None = None
    channel: str = ""
    push: bool = False  # on peut lui écrire sans qu'elle soit connectée (message privé)
    first_seen: int = 0  # la première fois que cette personne a été vue, toutes adresses (0 : jamais encore)
    #: comment elle a été reliée (``VIA_*``), vide pour une adresse qui parle pour elle-même
    via: str = ""


#: Ce qu'une clé vaut devant qui écoute — la lecture des verdicts, des liens et de la relation. Une adresse : la
#: personne à laquelle elle est liée, sinon elle-même. Un nom dont on lui a parlé (``name:…``) : la personne qui
#: lui parle à qui on l'a relié (ADR 0048), sinon lui-même. Une clé du téléphone (``phone:…``) : toujours elle-même
#: (ADR 0120). Pour retrouver quelqu'un dans le registre, ``KNOWN`` et ``KEYS``.
PERSON = FactFamily("identity.person", arg=str, type=str)
#: La personne du registre qu'une clé désigne (ADR 0351) : celle d'une adresse ; pour une clé de sa mémoire, celle
#: où mènent ses liaisons, de proche en proche — quelqu'un qui lui parle, ou la clé d'une personne qu'elle connaît
#: seulement. Ne décide jamais de ce qui peut se dire (``PERSON``).
KNOWN = FactFamily("identity.known", arg=str, type=str)
#: La personne qu'une mention (``name:…``) désigne *présumément* : la seule personne connue qui porte ce nom, que
#: rien n'a reliée à la mention ni écartée d'elle (ADR 0075). Un indice pour le rappel, jamais une liaison : ni
#: ``PERSON``, ni la porte d'une fiche, ni un lien (``social.TIES``), ni une confidence ne la suivent. ``""`` : pas
#: de présomption (aucune ou plusieurs personnes de ce nom, une mention déjà reliée, un couple écarté).
PRESUMED = FactFamily("identity.presumed", arg=str, type=str)
IDENTITY = FactFamily("identity.identity", arg=str, type=IdentityView)


def resolvers(get: Callable[[Any], Any]) -> tuple[Callable[[str], str], Callable[[str], str]]:
    """Ce que lit le verdict d'une filiation (``vocab.lineage.admits``) : une clé telle qu'elle vaut maintenant
    (une adresse reliée depuis à une personne), et la personne qu'une mention désigne présumément (ADR 0075).
    ``get`` : ``frame.get`` ou ``cx.facts.get`` — qui lit doit déclarer ``PERSON`` et ``PRESUMED``."""

    def resolve(key: str) -> str:
        return get(PERSON(key)) or key

    def presumed(key: str) -> str:
        return (get(PRESUMED(key)) or "") if key.startswith("name:") else ""

    return resolve, presumed
#: Argument : (adresse, canal, public). Toute panne → ``CLOSED``.
DISCLOSURE = FactFamily("identity.disclosure", arg=tuple, type=Disclosure)
#: Les adresses qui parlent pour une personne (triées).
HANDLES = FactFamily("identity.handles", arg=str, type=tuple)
#: Toutes les clés qui désignent la personne du registre de cette clé (ADR 0351) : la sienne d'abord, puis ses
#: adresses, puis les clés de sa mémoire qu'on lui a reliées, de proche en proche (``name:…``, ``phone:…``). C'est
#: sous elles que sa mémoire range ce qu'elle sait d'elle : qui montre, compte ou oublie « ce qu'elle sait de
#: quelqu'un » lit ce fait, jamais ``HANDLES`` seul (un nom relié n'y est pas) ni une liste refaite. L'inverse de
#: ``KNOWN`` ; la présomption (``PRESUMED``) n'en est pas. Devant la personne elle-même : ``own_keys``.
KEYS = FactFamily("identity.keys", arg=str, type=tuple)


def own_keys(get: Callable[[Any], Any], key: str) -> tuple[str, ...]:
    """Les clés d'une personne sous lesquelles chercher ce qui se dit *à elle* : ``KEYS`` sans les clés du
    téléphone. Ce qu'un téléphone a montré d'elle reste à qui l'a montré (ADR 0120) : le rappel, ce qu'elle lui a
    raconté de sa vie, ce qui est entre elles ne le ramènent jamais devant elle comme ses propres mots. ``get`` :
    ``frame.get`` ou ``cx.facts.get`` — qui lit déclare ``KEYS``."""
    return tuple(k for k in (get(KEYS(key)) or (key,)) if not k.startswith(PHONE_PREFIX))
#: Celles où l'on peut lui écrire d'elle-même (messages privés), triées. Une
#: adresse reliée par simple recoupement n'en est pas, tant qu'un opérateur
#: n'a pas confirmé : on ne pousse pas ce qui la concerne vers un compte peut-être usurpé.
REACHABLE = FactFamily("identity.reachable", arg=str, type=tuple)
#: Argument : l'adresse qui parle. Les adresses dont le fil privé (verbatim)
#: peut se montrer à qui écrit par elle : la sienne, et celles de sa personne
#: dont la liaison est confirmée (compte, opérateur) — une liaison par simple
#: recoupement ne voit que son propre fil. Triées.
THREAD = FactFamily("identity.thread", arg=str, type=tuple)
#: La personne est-elle une propriétaire (compte d'opérateur, ou déclarée) ? Une
#: question sur la *personne* (à qui raconter son travail) ; pour savoir si
#: celle qui parle en a les droits, c'est ``SPEAKS_AS_OWNER``.
IS_OWNER = FactFamily("identity.is_owner", arg=str, type=bool)
#: Argument : l'adresse qui parle. A-t-elle les droits d'une propriétaire ?
#: Seulement si elle le prouve elle-même : une session d'opérateur, une adresse
#: déclarée sur un canal qui prouve le compte, ou une adresse qu'un opérateur a
#: reliée à une propriétaire sur un tel canal. Jamais par recoupement, garantie
#: ni sur un transport qui ne prouve rien. (Le salon, lui, est jugé par l'audience.)
SPEAKS_AS_OWNER = FactFamily("identity.speaks_as_owner", arg=str, type=bool)
#: Ses propriétaires (clés de personne), triés.
OWNERS = FactKey("identity.owners", type=tuple)
#: Les comptes qu'elle connaît (``user_<n>`` qu'une session a authentifiés, ou qu'un ``identity.registered`` a
#: inscrits), triés : le serveur les confronte aux comptes du système, et un compte qui n'existe plus s'oublie
#: (``EXPIRED``, ADR 0345).
ACCOUNTS = FactKey("identity.accounts", type=tuple)


# ── Qui s'occupe d'elle, comme elle le dirait ─────────────────────────────
# Une fois pour le courrier, Teams, la Forge, les buts, les projets, ses initiatives et ses envois. Qui les appelle
# doit déclarer ``IDENTITY`` et ``OWNERS``.


def person_name(frame: Frame, handle: str) -> str:
    """Le prénom (le nom affiché) de quelqu'un, nettoyé ; vide s'il est inconnu."""
    view = frame.get(IDENTITY(handle)) if handle else None
    return clean_display_name(getattr(view, "name", "") or "")


def keeper() -> str:
    """Comment elle dit qui s'occupe d'elle quand elle ne sait pas son prénom (jamais « ton opérateur »)."""
    return phrase("identity.keeper.unknown")


def _quoted(name: str) -> str:
    return quoted(name)


def keeper_name(frame: Frame, handle: str, *, quoted: bool = False) -> str:
    """Qui a agi, ou à qui elle pense, dit comme elle le dirait : son prénom (entre guillemets si ``quoted``), sinon
    « la personne qui s'occupe de toi »."""
    name = person_name(frame, handle)
    if not name:
        return keeper()
    return _quoted(name) if quoted else name


def keepers(frame: Frame, *, quoted: bool = False) -> str:
    """Qui s'occupe d'elle : le prénom de ses propriétaires (« Adrien », « Adrien ou Bea » ; entre guillemets si
    ``quoted``), sinon « la personne qui s'occupe de toi »."""
    names = [n for n in dict.fromkeys(person_name(frame, o) for o in frame.get(OWNERS) or ()) if n][:3]
    if not names:
        return keeper()
    return phrase("identity.keeper.either").join(map(_quoted, names) if quoted else names)


def persons_of(frame: Frame, owner: str) -> tuple[str, ...]:
    """Les personnes à qui est une boîte ou un compte, d'après ce que dit son propriétaire (ADR 0185, 0186) : la
    personne nommée (``personne:<clé>``) ; ses propriétaires (vide) ; personne, quand il est à elle (``elle``). Qui
    l'appelle doit déclarer ``OWNERS``."""
    if owner == access.SELF:
        return ()
    if owner.startswith(access.PERSON):
        return (owner[len(access.PERSON):],)
    return tuple(frame.get(OWNERS) or ())


# ── Comment la console nomme un moyen de communication ────────────────────
# Une fois pour la fiche d'un moyen de communication (``faculties/identity/inspect``, depuis son état) et pour les
# facultés qui y mènent (la fiche d'une pièce reçue, depuis les faits) : le nom et, en mots, par où il est venu
# (« adrien · compte ») ; sa clé (``user_1``) reste sur sa fiche et en colonne de détail, jamais en libellé.


class _Reach(Protocol):
    authenticated: bool
    operator: bool
    channel: str


def kind_words(h: _Reach) -> str:
    """Par où, en mots (un compte, un compte extérieur, le web…) : jamais la clé brute."""
    if h.authenticated:
        kind = "compte opérateur" if h.operator else "compte"
        return f"{kind} · téléphone" if h.channel == privacy.MOBILE else kind
    return "compte extérieur" if h.channel == privacy.EXTERNAL else (h.channel or "inconnu")


def address_label(name: str, h: _Reach) -> str:
    """Un moyen de communication tel qu'on le lit : son nom, et par où (« adrien · compte »)."""
    return f"{name} · {kind_words(h)}" if name else f"{kind_words(h)}, sans nom"


def handle_label(frame: Frame, handle: str) -> str:
    """``address_label`` depuis les faits : le nom sous lequel elle connaît l'adresse, à défaut celui de sa personne
    (une adresse qu'elle ne connaît pas garde sa clé, comme sur sa fiche). Qui l'appelle déclare ``IDENTITY``."""
    view = frame.get(IDENTITY(handle))
    if not view.known:
        return handle
    name = view.name or (frame.get(IDENTITY(view.person)).name if view.bound else "")
    return address_label(name, view)


# ── Où la joindre ─────────────────────────────────────────────────────────
# Une fois pour les buts et les projets (un rappel, un récit, une demande) et pour les initiatives des autres
# facultés et plugins : où la joindre maintenant (``reach_now``), quand elle lui a écrit pour la dernière fois
# (``last_heard``) et la garde qui devance une initiative si elle écrit entre-temps (``heard_since_guard``), toutes
# sur ses adresses (``HANDLES``, à défaut sa clé : une adresse reliée depuis à quelqu'un d'autre quitte les siennes,
# et l'état ouvert sous elle y reste). Les initiatives d'attention, de social, de memory et d'others les lisent telles
# quelles. Les autres copies gardent ce qui leur est propre : leurs adresses (``handles=``, avec le repli de la
# demande), la cible de la demande en dernier recours, un filtre d'heures entre la présente et la joignable (il lit
# ``present_address`` seule). Qui les appelle déclare ``HANDLES``, ``REACHABLE``, ``presence.PRESENT`` et, pour les
# deux dernières, ``transcript.LAST_FROM`` dans ses ``reads=``.


def _handles(frame: Frame, person: str) -> tuple[str, ...]:
    """Ses adresses (``HANDLES``) ; à défaut, sa clé elle-même (une adresse jamais reliée, ou reliée depuis à une
    autre personne)."""
    return tuple(frame.get(HANDLES(person)) or (person,))


def present_address(frame: Frame, handles: Iterable[str]) -> str | None:
    """La première de ces adresses qui est là maintenant, dans l'ordre de ``presence.PRESENT`` ; ``None`` si aucune."""
    wanted = frozenset(handles)
    return next((h for h in frame.get(presence_c.PRESENT) if h in wanted), None)


def reach_now(frame: Frame, person: str, *, handles: Sequence[str] | None = None) -> str | None:
    """Où joindre cette personne maintenant : une de ses adresses qui est là (``present_address``), sinon la première
    où l'on peut lui écrire d'elle-même (``REACHABLE``), sinon ``None``. Ses adresses sont ``handles`` s'il est
    donné, sinon ``HANDLES`` (à défaut, sa clé elle-même). Qui l'appelle déclare ``HANDLES``, ``REACHABLE`` et
    ``presence.PRESENT`` dans ses ``reads=``."""
    present = present_address(frame, handles if handles is not None else _handles(frame, person))
    if present is not None:
        return present
    reachable = frame.get(REACHABLE(person))
    return reachable[0] if reachable else None


def last_from(frame: Frame, handles: Iterable[str]) -> int:
    """Le plus récent des messages reçus de ces adresses (``transcript.LAST_FROM``) ; 0 si aucun."""
    return max((frame.get(transcript_c.LAST_FROM(h)) for h in handles), default=0)


def last_heard(frame: Frame, person: str) -> int:
    """Quand cette personne lui a écrit pour la dernière fois : le plus récent des ``transcript.LAST_FROM`` sur ses
    adresses (``HANDLES``, à défaut sa clé) ; 0 si jamais. Qui l'appelle déclare ``HANDLES`` et
    ``transcript.LAST_FROM`` dans ses ``reads=``."""
    return last_from(frame, _handles(frame, person))


def heard_since_guard(frame: Frame, person: str) -> Guard:
    """La garde d'une initiative vers cette personne : si elle écrit entre-temps, sur n'importe laquelle de ses
    adresses (``HANDLES``, à défaut sa clé), l'initiative est devancée — on lui répond, on ne la relance pas. Qui
    l'appelle déclare ``HANDLES`` et ``transcript.LAST_FROM`` dans ses ``reads=``."""
    return Guard("pas de nouvelles", reads=tuple(transcript_c.LAST_FROM(h) for h in _handles(frame, person)))


# ── Le fil qu'elle relit avec elle ────────────────────────────────────────
# Une fois pour son historique (``transcript``) et ses redites (``expression``) : les adresses de son fil privé, que
# ``transcript.thread_where`` met en clauses.


def thread_handles(frame: Frame, target: str) -> tuple[str, ...]:
    """Les adresses que relit le fil privé avec ``target`` : la sienne seule, et, quand l'audience le permet
    (``frame.audience.private_ok`` : sa fiche est ouverte à qui écrit par cette adresse), celles de sa personne dont
    la liaison est confirmée (``THREAD`` : une liaison par simple recoupement ne relit que son propre fil). Triées.
    Qui l'appelle déclare ``THREAD`` dans ses ``reads=``."""
    aud = frame.audience
    if aud is None or not aud.private_ok:
        return (target,)
    return tuple(sorted({target, *frame.get(THREAD(target))}))
