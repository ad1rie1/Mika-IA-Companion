"""Contrat de ``social`` : les liens.

La **proximité** d'une personne (inconnue, connaissance, amie, proche) naît
de leur **histoire vécue** : des jours de contact, des messages, et ce que
ces échanges ont installé (jamais amie d'une rancune installée). On ne
devient pas « proche » en trois messages, ni en une semaine — il y faut un
mois d'histoire **vécue** (du premier au dernier jour de contact : une
absence n'y ajoute rien), et de la chaleur installée ou un attachement
(``affect.bond`` ; un attachement plus modeste suffit à une longue
histoire — l'assiduité seule ne fait pas une intimité) —, quoi qu'on en
dise, ni quoi qu'en dise un modèle. Elle se lit sur une fenêtre glissante :
un long silence la fait descendre d'un cran ; une longue amitié ne tombe
jamais plus d'un cran sous ce qu'elle a été, une amitié courte que son
silence a dépassée redevient une connaissance (ADR 0058). Un opérateur peut
la déclarer (genèse, correction).

Le **rythme** d'une relation est l'écart médian entre les jours où la
personne a écrit : c'est à lui, pas à une horloge commune, que se mesure un
silence. La **réciprocité** compte qui ouvre les conversations : quand c'est
presque toujours elle, elle le remarque, et ses relances s'espacent.

**Qui a un lien avec qui** (``TIES``) : deux personnes qui étaient ensemble
dans une petite conversation se connaissent ; une personne qui en nomme une
autre en lui racontant sa vie la compte dans son entourage. Prononcer le nom
de quelqu'un ne crée aucun lien. C'est ce qui ouvre la confidence d'une
personne à une proche de Mika (``vocab.privacy``, ADR 0058).

**Longtemps après** (``REKINDLE``) : une amie partie sans plus répondre, elle
reprend de ses nouvelles une fois, doucement — des mois plus tard, ou après
une date que la personne lui avait annoncée ; puis plus rien tant qu'elle
n'a pas écrit (``agency``).

**Quand un lien change** (``BOND_SHIFTED``) : devenir amies ou proches, ou se
refroidir par une rancune ou une froideur installée, elle le remarque une
fois, comme une personne s'en rend compte (une pensée, un peu de joie ou de
mélancolie) — jamais un niveau ni un nombre, et rien qui la pousse à écrire.
Le silence qui éloigne, le manque le vit déjà (``MISSED``). Ce qu'elle tient
pour acquis sans le vivre (les niveaux relevés à la mise en service, une
proximité fixée par un opérateur, le plancher d'une propriétaire) est relevé
à part (``BOND_NOTED``).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import cache
from typing import Annotated, Any

from sqlalchemy import BigInteger, Column, Index, Select, Table, or_, select

from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts.attention import Signal
from mika.kernel.events import Content, Payload, event_type
from mika.kernel.facts import FactFamily, FactKey
from mika.kernel.forms import Knob
from mika.kernel.frame import Frame
from mika.ports.sql import HANDLE_MAX, Key, LongText, fit, projection_table

OWNER = "social"

GREETING = "greeting"
PRESENT_PERSON = "present"
RECONTACT = "recontact"
COMFORT = "comfort"
#: Envie de discuter avec une amie, sans autre raison que l'envie.
CHAT = "chat"
#: Reprendre des nouvelles d'une amie partie sans plus répondre, longtemps après — une fois (ADR 0058).
REKINDLE = "rekindle"
#: Une rancune installée : ses initiatives vers la personne reculent (``grudge_shift`` — un recul depuis l'ADR 0150,
#: plus un veto) ; c'est aussi le critère qui défait une amitié. (Ne pas écrire deux fois de suite à quelqu'un qui n'a
#: pas répondu est la retenue d'``agency`` : ``agency.UNANSWERED``.)
GRUDGE = "grudge"

STRANGER, ACQUAINTANCE, FRIEND, CLOSE = "stranger", "acquaintance", "friend", "close"
CLOSENESS_LEVELS = (STRANGER, ACQUAINTANCE, FRIEND, CLOSE)
#: Les crans, tels que la console les nomme dans une table par proximité (ADR 0150)
CLOSENESS_NAMES: tuple[tuple[str, str], ...] = ((STRANGER, "pas encore de lien"), (ACQUAINTANCE, "connaissance"),
                                                (FRIEND, "amitié"), (CLOSE, "proche"))
#: … sans l'inconnue : la table d'un geste envers quelqu'un qu'elle connaît (ses attentions passent en revue
#: ``KNOWN``, jamais les inconnues de passage)
KNOWN_NAMES = CLOSENESS_NAMES[1:]
#: Une table par proximité (ADR 0150) : ce qu'un geste ou un ressenti garde de sa force à chaque cran, de 0 (rien)
#: à 1 (entier) — un cran absent vaut 0.
ByCloseness = dict[str, Annotated[float, Knob(lo=0.0, hi=1.0, step=0.05)]]


class HistoryRevised(Payload):
    """Une impression sur leur histoire ou une abstention. Toutes les lectures ont droit de retrait."""

    person: str
    thought: Content | None
    through: int
    # (souvenir, réaction) de chaque passage relu, puis les réactions que le modèle cite
    readings: tuple[tuple[int, int], ...]
    citations: tuple[int, ...]
    call_id: str
    model: str


@dataclass(frozen=True, slots=True)
class History:
    revision: int
    at: int
    through: int
    ref: str
    readings: tuple[tuple[int, int], ...]
    citations: tuple[int, ...]


HISTORY_FOR = FactFamily("social.history_for", arg=str, type=object, time_varying=True)
HISTORY_PROVENANCE = "relationship:"


class TopicsCompared(Payload):
    """Les extraits restent dans leurs sources. Zéro désigne le sujet de conversation libre."""
    person: str
    revision: int
    topics: tuple[tuple[int, str], ...]
    # Sujet, réaction citée et préférence signée. Une liste vide marque l'abstention.
    links: tuple[tuple[int, int, float], ...]
    call_id: str
    model: str


@dataclass(frozen=True, slots=True)
class Comparison:
    seq: int
    at: int
    revision: int
    topics: tuple[tuple[int, str], ...]
    links: tuple[tuple[int, int, float], ...]


TOPICS = FactFamily("social.topics", arg=str, type=tuple, time_varying=True)
COMPARISON = FactFamily("social.comparison", arg=str, type=object, time_varying=True)
CHOICE_FOR = FactFamily("social.choice_for", arg=str, type=tuple, time_varying=True)


class ProfileRevised(Payload):
    """Ce qu'elle pense d'une personne, relu à partir de ce que cette personne
    lui a dit elle-même (jamais de ce qu'un tiers lui a confié sur elle). Tout
    le texte est gardé à part : l'oubli de la personne l'efface."""

    person: str
    summary: Content
    tone: Content | None = None
    #: un intérêt par ligne
    interests: Content | None = None
    #: un sujet délicat par ligne
    sensitive: Content | None = None
    #: ce qui revient chez la personne (ADR 0377) : une tendance par ligne…
    recurring: Content | None = None
    #: … et, pour chacune, dans le même ordre, les éléments de mémoire qui la montrent
    recurring_sources: tuple[tuple[int, ...], ...] = ()
    upto: int = 0  # le dernier élément de mémoire relu
    call_id: str = ""
    model: str = ""
    #: les éléments de mémoire relus pour l'écrire : l'un devenu secret, il se tait ; remplacé, il se réécrit
    #: (ADR 0082)
    sources: tuple[int, ...] = ()
    #: avant la version 2, ces trois-là étaient gardés en clair (journal ancien)
    legacy_tone: str = ""
    legacy_interests: tuple[str, ...] = ()
    legacy_sensitive: tuple[str, ...] = ()


def _profile_v1(raw: dict[str, Any]) -> dict[str, Any]:
    """v1 → v2 : le ton, les intérêts et les sujets délicats en clair passent
    dans les champs d'héritage (le profil ancien se relit tel qu'il était)."""
    raw = dict(raw)
    raw["legacy_tone"] = str(raw.pop("tone", "") or "")
    raw["legacy_interests"] = tuple(raw.pop("interests", ()) or ())
    raw["legacy_sensitive"] = tuple(raw.pop("sensitive", ()) or ())
    return raw


class ClosenessSet(Payload):
    person: str
    closeness: str
    by: str = "operator"


class OneSided(Signal):
    """Elle remarque que, ces derniers temps, c'est presque toujours elle qui
    écrit la première à quelqu'un (un signal pour son attention : une pensée)."""


#: Ce qui a fait basculer un cran qu'elle remarque : le temps vécu ensemble, l'attachement, la chaleur installée (ou
#: sa perte : une froideur), une rancune.
BOND_TIME, BOND_ATTACHMENT, BOND_REGARD, BOND_GRUDGE = "time", "bond", "regard", "grudge"
#: Ce qu'elle tient pour acquis sans le vivre : les niveaux relevés à la mise en service, une proximité fixée par un
#: opérateur, le plancher d'une propriétaire.
BOND_START, BOND_DECLARED, BOND_OWNER = "start", "declared", "owner"


class BondShifted(Signal):
    """Elle remarque qu'un lien a changé de cran (un signal pour son attention : une pensée). Un jugement
    enregistré : le cran qu'elle avait ressenti, celui d'aujourd'hui, et ce qui l'a fait basculer — lu sur le
    calcul même de la proximité, jamais un état recalculé."""

    person: str
    before: str
    after: str
    cause: str


class BondNoted(Payload):
    """Un cran qu'elle tient pour acquis sans le remarquer (``BOND_START``, ``BOND_DECLARED``, ``BOND_OWNER``) :
    à la mise en service, toute la vie passée ne remonte pas d'un coup."""

    person: str
    level: str
    cause: str


TOPICS_COMPARED = event_type("social.topics_compared", OWNER, TopicsCompared, subjects=("person",))
HISTORY_REVISED = event_type("social.history_revised", OWNER, HistoryRevised, public=True, content=("thought",),
                             subjects=("person",))
PROFILE_REVISED = event_type("social.profile_revised", OWNER, ProfileRevised, version=2, public=True,
                             upcasters={1: _profile_v1}, content=("summary", "tone", "interests", "sensitive", "recurring"),
                             subjects=("person",))
CLOSENESS_SET = event_type("social.closeness_set", OWNER, ClosenessSet, public=True, subjects=("person",))
ONE_SIDED = event_type("social.one_sided", OWNER, OneSided, public=True, content=("summary",), subjects=("about",))
BOND_SHIFTED = event_type("social.bond_shifted", OWNER, BondShifted, public=True, content=("summary",),
                          subjects=("about",))
BOND_NOTED = event_type("social.bond_noted", OWNER, BondNoted, subjects=("person",))
ALL = (TOPICS_COMPARED, HISTORY_REVISED, PROFILE_REVISED, CLOSENESS_SET, ONE_SIDED, BOND_SHIFTED, BOND_NOTED)


@dataclass(frozen=True, slots=True)
class ContactReading:
    person: str
    days: int  # jours distincts où la personne a écrit
    inbound: int  # messages reçus d'elle
    first_in: int
    last_in: int
    last_out: int
    rhythm_days: float  # l'écart habituel entre deux jours de contact
    measured: bool  # mesuré sur leur histoire (sinon : repli selon la proximité)
    unanswered: int  # ses initiatives restées sans réponse depuis le dernier message
    silence_ratio: float  # silence actuel ÷ rythme (0 si jamais écrit)
    #: le dernier message de la personne avant la conversation en cours (deux heures de silence
    #: séparent deux conversations ; 0 : aucun), et le début de celle-ci
    previous: int = 0
    since: int = 0
    #: qui a ouvert leurs dernières conversations : elle, ou la personne
    her_starts: int = 0
    their_starts: int = 0
    #: c'est presque toujours elle qui écrit la première
    one_sided: bool = False
    #: leur rythme tel qu'il était à leur dernier jour de contact (un long silence ne le change pas : c'est à lui
    #: qu'il se mesure) ; ``rhythm_days`` est celui d'aujourd'hui, qui retombe sur un repli après des mois
    usual_days: float = 0.0


#: Une des ``CLOSENESS_LEVELS`` (elle varie avec le temps : un long silence la fait descendre).
CLOSENESS = FactFamily("social.closeness", arg=str, type=str, time_varying=True)
CONTACT = FactFamily("social.contact", arg=str, type=ContactReading, time_varying=True)


def is_close(frame: Any) -> Callable[[str], bool]:
    """Qui est proche d'elle maintenant (le lien « proche » ; un long silence le fait descendre) : ce que lit la source
    « tes proches » d'une ligne d'accès (ADR 0133)."""
    return lambda person: frame.get(CLOSENESS(person)) == CLOSE


# ── À qui raconter ce qu'elle a mené à bout ───────────────────────────────
# Une fois pour les buts et les projets (ADR 0031 : aucun des deux n'importe l'autre).

#: Combien elle en raconte : tout, l'essentiel, une mention. Ces valeurs sont gardées dans les ``args`` des récits
#: (``share``) : ne pas les changer.
FULL, SUMMARY, MENTION = "full", "summary", "mention"
_RANK = {level: i for i, level in enumerate(CLOSENESS_LEVELS)}


def retelling(frame: Frame, person: str, *, concerned: bool, owner_hears: bool) -> str | None:
    """Combien raconter à cette personne ce qu'elle a mené à bout : une propriétaire entend tout, une proche
    l'essentiel, une amie une mention ; jamais quelqu'un qui n'est ni l'un ni l'autre. ``concerned`` : ça la regarde
    (elle l'a confié, ou ça parle d'elle) — sans quoi seule une propriétaire l'entend ; ``owner_hears`` : une
    propriétaire l'entend-elle (un but qui ne regarde que d'autres personnes, non). ``None`` : rien, à elle. Qui
    l'appelle déclare ``identity.IS_OWNER`` et ``CLOSENESS`` dans ses ``reads=``."""
    if frame.get(identity_c.IS_OWNER(person)) and owner_hears:
        return FULL
    if not concerned:
        return None
    closeness = frame.get(CLOSENESS(person))
    if _RANK.get(closeness, 0) < _RANK[FRIEND]:
        return None
    return SUMMARY if closeness == CLOSE else MENTION


#: Les sujets délicats avec cette personne (repliés), d'après un profil d'avant
#: la version 2, gardés en clair. Les profils récents gardent les leurs à part :
#: ``SENSITIVE_REF``.
SENSITIVE = FactFamily("social.sensitive", arg=str, type=tuple)
#: La référence du contenu de ses sujets délicats (un par ligne, à lire dans le
#: magasin ; vide : aucun). Oubliée, la personne n'en a plus.
SENSITIVE_REF = FactFamily("social.sensitive_ref", arg=str, type=str)
#: Les personnes dont le portrait dit des sujets délicats (triées) : ce que la mémoire relit quand un portrait change
#: (``memory.delicate``, ADR 0099).
DELICATE_PEOPLE = FactKey("social.delicate_people", type=tuple)
#: La référence du contenu de ce qui l'intéresse, d'après ce qu'elle a dit elle-même (un intérêt par ligne, à lire
#: dans le magasin ; vide : aucun). Oubliée, la personne n'en a plus. Ses intérêts ne servent qu'avec elle.
INTERESTS_REF = FactFamily("social.interests_ref", arg=str, type=str)

#: Les amies et proches — d'aujourd'hui ou d'avant : une amie partie sans plus donner de nouvelles manque encore —
#: dont le silence dépasse une fois et demie leur rythme : ``(personne, silence ÷ rythme)``, du plus long au plus
#: court.
MISSED = FactKey("social.missed", type=tuple, time_varying=True)
#: Celles qui sont, ou ont pu être, des amies ou des proches (assez d'histoire, une proximité déclarée, une
#: propriétaire) : un tri bon marché, sans affect, qui contient toute amie ou proche d'aujourd'hui — ce qui ne
#: regarde que les amies ne paie pas le prix de toutes les inconnues de passage.
CIRCLE = FactKey("social.circle", type=tuple)
#: Celles qui sont — ou ont pu être — au moins des connaissances (ADR 0150) : le même tri bon marché que ``CIRCLE``,
#: un cran plus bas ; ce qui regarde aussi les connaissances (ses attentions) ne paie pas le prix des inconnues de
#: passage.
KNOWN = FactKey("social.known", type=tuple)
#: Les personnes avec qui celle-ci a un lien (elles étaient ensemble dans une petite conversation, ou l'une l'a
#: nommée en lui racontant sa vie), telles qu'elles valent maintenant (ADR 0058).
TIES = FactFamily("social.ties", arg=str, type=tuple)
#: ``WEIGHT(personne)`` : ce que cette personne compte pour elle au-delà de leur lien — sa propriétaire plus que tout
#: autre (un réglage, ``owner_weight`` ; 1 pour les autres), et qui elle aime davantage encore (``love_weight`` ×
#: ``affect.IN_LOVE``, ADR 0363 ; l'amour s'éteignant lentement, le poids varie avec le temps). Une tendance : le
#: manque vient plus tôt, la compagnie comble plus, la jalousie pique plus, ce qu'elle ressent et ce qu'elle vit la
#: touchent davantage
WEIGHT = FactFamily("social.weight", arg=str, type=float, time_varying=True)


@dataclass(frozen=True, slots=True)
class KnownRelation:
    other: str
    kind: str
    status: str
    item: int
    at: int
    told_by: tuple[str, ...] = ()
    sources: tuple[int, ...] = ()
    secret: bool = False
    about: tuple[str, ...] = ()


class RelationsRecalled(Payload):
    edges: tuple[tuple[str, str, KnownRelation], ...] = ()


RELATIONS_RECALLED = event_type("social.relations_recalled", OWNER, RelationsRecalled, public=True)
ALL = (*ALL, RELATIONS_RECALLED)
RELATIONS_TABLE = "social_relations"


#: la borne d'une clé de lien dans la table : avec ``subject``, la clé primaire tient dans les 768 caractères
#: qu'InnoDB indexe (``utf8mb4``)
RELATION_KEY_MAX = 768 - HANDLE_MAX


def relation_key(other: str, kind: str, told_by: Iterable[str]) -> str:
    """L'identité d'un lien dans l'état de ``social`` (``autre|sorte|témoins``) — la même à l'écriture et à la
    relecture du graphe (elle se refait depuis la charge utile rangée)."""
    return f"{other}|{kind}|{','.join(sorted(told_by))}"


@cache
def relations_table(sfx: str = "") -> Table:
    """``social_relations`` (suffixée de sa version) : le graphe durable des liens explicites, une ligne par lien et
    par témoin — ce que relisent ``social`` (à la rencontre) et la mémoire (ADR 0101 : déclarée pour les deux
    moteurs, hors des migrations ; elle évolue par sa version).

    ``subject``, ``other`` et ``key`` sont des clés bornées ; la projection y range une valeur plus longue par ``fit``
    (jamais un ajout refusé) — la clé d'un lien se relit exacte depuis sa charge utile (``relation_key``)."""
    name = f"{RELATIONS_TABLE}{sfx}"
    return projection_table(
        name,
        Column("subject", Key(HANDLE_MAX), primary_key=True),
        Column("key", Key(RELATION_KEY_MAX), primary_key=True),
        Column("other", Key(HANDLE_MAX), nullable=False),
        Column("item", BigInteger, nullable=False),
        Column("payload", LongText, nullable=False),
        Index(f"{name}_other", "other", "item"),
        Index(f"{name}_item", "item"),
    )


#: Les sortes de lien qui disent qui quelqu'un est pour un autre — sa famille, son couple (« le petit », « mon ex »,
#: « sa mère ») : qui montre quelques liens d'une personne les passe d'abord (ADR 0357).
DEFINING = ("family", "partner")
#: Au plus tant de liens relus du graphe pour une personne, les derniers dits. Large : la borne tombe avant les
#: filtres de qui lit, et un lien de famille dit il y a longtemps ne doit pas sortir sous des liens plus récents.
LINKS_READ = 512


def links_touching(keys: Iterable[str]) -> Select[Any]:
    """Les liens du graphe qui touchent l'une de ces clés, dans un sens ou dans l'autre (ADR 0357) : ``SELECT subject,
    item, payload`` — le lien se relit de sa charge utile (``known_relation``). ``item`` est l'élément de sa mémoire
    d'où vient le lien : sa phrase est les mots du lien (ce que l'un est pour l'autre, d'où ils se connaissent), et
    c'est lui qui dit ce qui peut s'en dire — qui montre ou dit un lien le relit dans sa mémoire, où il doit être
    encore tenu. Les clés sont celles du registre de la personne (``identity.KEYS``), ramenées à ce que la table range
    (``fit``) : ``subject`` et ``other`` se comparent à des clés bornées de même."""
    t = relations_table()
    bounded = sorted({fit(k, HANDLE_MAX) for k in keys})
    return select(t.c.subject, t.c.item, t.c.payload).where(or_(t.c.subject.in_(bounded), t.c.other.in_(bounded)))


def link_items(keys: Iterable[str]) -> Select[Any]:
    """Les éléments de sa mémoire qui disent un lien de l'une de ces clés (``links_touching``) : une sous-requête
    pour « l'élément est de ceux-là »."""
    touching = links_touching(keys).subquery()
    return select(touching.c.item)


def untied(name: str, data: Any, seq: int) -> tuple[int, ...]:
    """Les croyances qui ne tiennent plus après cet événement de la mémoire — démenties par l'opératrice, écartées
    la nuit par une plus sûre — et dont les liens se défont (ADR 0357) : le graphe est l'index de sa mémoire, un
    lien ne survit pas à la croyance d'où il vient. Lue par l'état de ``social`` et par sa table, de la même façon."""
    return tuple(sorted({w.item for w in memory_c.withdrawals(name, data, seq) if w.reason == memory_c.SUPERSEDED}))


def known_relation(payload: str) -> KnownRelation:
    """Un lien relu de sa charge utile, telle que le graphe la range."""
    data = json.loads(payload)
    for name in ("about", "told_by", "sources"):
        data[name] = tuple(data[name])
    return KnownRelation(**data)
