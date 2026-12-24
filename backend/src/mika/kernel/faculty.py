"""Une faculté = un paquet qui déclare ses contributions.

Tout passe par des décorateurs sur un objet ``Faculty`` : événements du
contrat, réducteurs, faits, évaluations émotionnelles, sections de prompt,
enrichisseurs, preuves d'initiative, modulations, processus, outils,
projections, effets, vues d'inspecteur, invariants. Le registre
(``kernel.registry``) assemble et valide le tout au démarrage.
"""

from __future__ import annotations

import enum
import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache
from typing import Any, Generic, TypeVar

from pydantic import BaseModel

from mika.kernel.events import EventType, Payload, Upcaster
from mika.kernel.facts import Declared, FactSpec
from mika.kernel.inspect import Param
from mika.kernel.rights import RightsSpec

S = TypeVar("S")
Pm = TypeVar("Pm")


def _names(reads: Iterable[Declared | str]) -> frozenset[str]:
    return frozenset(r if isinstance(r, str) else r.name for r in reads)


class Zone(enum.StrEnum):
    STABLE = "stable"
    HISTORY = "history"
    VOLATILE = "volatile"


class CatchUp(enum.StrEnum):
    SKIP = "skip"
    ONCE = "once"


class Tier(enum.StrEnum):
    T0 = "t0"  # dans la transaction d'ajout
    T1 = "t1"  # différée
    T2 = "t2"  # différée, calcul lourd


class ToolResult(BaseModel):
    """Ce qu'un outil rend au modèle. ``ok=False`` : refusé ou raté — ce
    n'est pas du travail fait (un pas qui dit « fini » ne s'en prévaut pas)."""

    ok: bool = True
    content: str = ""
    #: des références opaques que le message qui suit emporte (un fichier préparé pour la personne) : la boucle
    #: les recueille, l'énoncé les porte, le transport les rend — sans qu'aucun d'eux sache ce qu'elles désignent
    attach: tuple[str, ...] = ()
    #: ce que l'appel prouve d'un travail : vrai, il a produit quelque chose hors de sa tête (une app essayée qui
    #: marche, un brouillon) ; faux, rien — quoi qu'en dise la règle de qui en juge (relire sa Forge, réactiver une
    #: app) ; rien : cette règle décide (ADR 0104)
    proof: bool | None = None
    #: ce que vaut ce qu'il a rendu (ADR 0128) : ce qu'on tire du message qu'il nourrit ne se dit jamais en dessous de
    #: cette sensibilité (``vocab.privacy.Sensitivity``) ; ``unkept`` : rien ne s'en garde, ni en mémoire ni en trace
    floor: int = 0
    unkept: bool = False
    #: cet appel conclut la boucle, comme un outil ``ends_loop`` — pour un outil qui ne conclut que parfois (le plan
    #: qui clôt une séance de cadrage, ADR 0161)
    ends: bool = False
    #: ce que l'appel lui a montré et que son message suivant emporte comme dit (``Utterance.provenance``) : la
    #: réponse d'un service attendue dans la boucle (``mcp:<proposition>``, ADR 0165) ne se redit pas ensuite
    provenance: tuple[str, ...] = ()


def proving_tools(calls: Sequence[tuple[str, bool]], proofs: Sequence[bool | None],
           rule: Callable[[str], bool]) -> tuple[str, ...]:
    """Les outils réussis d'un épisode qui prouvent un travail, dans l'ordre et sans doublon : ce que chaque appel
    déclare (``ToolResult.proof``), sinon ``rule(nom)`` — la règle de qui en juge (un but, un projet). ``proofs``
    est aligné sur ``calls`` ; plus court (un appel d'avant), la règle décide."""
    out: dict[str, None] = {}
    for i, (name, ok) in enumerate(calls):
        declared = proofs[i] if i < len(proofs) else None
        if ok and (declared if declared is not None else rule(name)):
            out[name] = None
    return tuple(out)


# ── Spécifications de contributions ───────────────────────────────────────


@dataclass(frozen=True, slots=True)
class ReducerSpec:
    owner: str
    types: tuple[EventType[Any], ...]
    fn: Callable[..., Any]
    reads: frozenset[str]
    #: des formes de charge utile : tout événement public dont la charge utile
    #: en dérive est réduit ici (un signal, d'où qu'il vienne)
    shapes: tuple[type, ...] = ()


@dataclass(frozen=True, slots=True)
class AppraisalSpec:
    owner: str
    type: EventType[Any]
    fn: Callable[..., Any]
    reads: frozenset[str]


@dataclass(frozen=True, slots=True)
class FeelSpec:
    """Le seul receveur des évaluations : ``fn(état, évaluations, e, cx)``."""

    owner: str
    fn: Callable[..., Any]
    reads: frozenset[str]


@dataclass(frozen=True, slots=True)
class SectionSpec:
    owner: str
    key: str
    zone: Zone
    episodes: frozenset[str]
    fn: Callable[..., Any]
    trim_rank: int = 50
    floor_chars: int = 0
    tags: frozenset[str] = frozenset()
    reads: frozenset[str] = frozenset()
    title: str | None = None
    #: des données venues d'ailleurs (un flux, une app) : zone volatile,
    #: coupées en premier, rendues citées — jamais lues comme des consignes
    untrusted: bool = False


@dataclass(frozen=True, slots=True)
class EnricherSpec:
    owner: str
    key: str
    episodes: frozenset[str]
    deadline_ms: int
    fn: Callable[..., Any]
    reads: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class ProposerSpec:
    owner: str
    kinds: frozenset[str]
    reasons: Mapping[str, tuple[float, float]]
    fn: Callable[..., Any]
    reads: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class ModulatorSpec:
    owner: str
    kinds: frozenset[str]
    fn: Callable[..., Any]
    reads: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class ProcessSpec:
    owner: str
    name: str
    process: Any  # classe (instanciée par ordonnanceur) ou objet : next_due(state, frame, dernier) et run(ctx)
    wake_on: frozenset[str] = frozenset()
    priority: int = 50
    catch_up: CatchUp = CatchUp.ONCE
    max_quantum_us: int = 300 * 1_000_000
    #: vide, ou ``NIGHT_LANE`` (exclusive : un passage à la fois) ; ses appels de modèle prennent
    #: toujours la voie ``model`` de l'ordonnanceur
    lane: str = ""
    reads: frozenset[str] = frozenset()
    wake_shapes: tuple[type, ...] = ()
    #: au-delà, un passage est coupé et compte comme un échec (``None`` : l'échéance par défaut de
    #: l'ordonnanceur) — un processus figé ne garde jamais sa place
    deadline_s: float | None = None


@dataclass(frozen=True, slots=True)
class ToolSpec:
    owner: str
    name: str
    description: str
    args: type[BaseModel]
    handler: Callable[..., Any]
    bundle: str
    episodes: frozenset[str]
    max_calls_per_episode: int | None = None
    #: le minimum vital de sa famille le réserve à sa propriétaire (ADR 0134) : sa famille naît à toi et elle seule
    #: pour cet outil ; une ligne d'un opérateur peut l'ouvrir — ce n'est plus un plancher
    owner_only: bool = False
    #: offert seulement devant une audience qui le rend utile (``fn(audience) -> bool``) :
    #: un outil qui ne peut rien y faire n'invite pas le modèle à essayer
    when: Callable[[Any], bool] | None = None
    #: une fois réussi, il clôt la boucle d'outils : le modèle n'est pas rappelé pour écrire une conclusion que
    #: personne ne lit (conclure une séance de travail : ``report_step``)
    ends_loop: bool = False
    #: ce que le gestionnaire revérifie à l'exécution au-delà de l'offre, en une phrase (la console le dit : sans
    #: elle, « offert » laisserait croire qu'il servira)
    rule: str = ""
    #: le schéma de ses arguments tel que d'autres l'ont écrit (un outil venu d'ailleurs, ADR 0064) : déclaré tel
    #: quel au modèle et vérifié par ``kernel.schema`` ; ``None`` : celui de ``args`` (``schema_of``)
    schema: Mapping[str, Any] | None = None
    #: en main quand il est offert, même si son lot n'est pas dans les lots en main de l'épisode
    in_hand: bool = False
    #: ce qu'elle met dans ses arguments part de la machine, ce qu'il rend vient d'ailleurs (la règle de ses mains
    #: le lui dit)
    outside: bool = False
    #: la condition d'offre quand elle dépend aussi de la sorte d'épisode et de ce qu'elle vit
    #: (``fn(audience, kind, frame) -> bool`` ; ``frame`` peut manquer : une console qui juge sans lui) : un outil
    #: que des lignes d'accès ouvrent quand elle répond, pas quand elle prend la parole — celles d'un service (ADR
    #: 0131), celles d'un projet, lues dans son journal (ADR 0133). Le dernier champ : le décorateur ``tool``
    #: construit les outils du code par position.
    fits: Callable[[Any, str, Any], bool] | None = None
    #: sa colonne dans un tableau de droits : « un outil qui agit » s'il change quelque chose, sinon « un outil qui
    #: lit » — et le plafond qui s'y applique (une inconnue, un salon : aucune action). C'est ce que la console et
    #: Outils disent de lui (« elle agit », « elle lit »). Un outil qui n'écrit que pour baisser la confiance (douter
    #: de qui écrit) se range avec ceux qui lisent ; ce qu'un outil qui lit exige de plus de qui est en face, ``when``
    #: le déclare (ADR 0148, 0226)
    acts: bool = False
    #: le port sans lequel il ne fait rien (« imaging ») : pas offert tant que ce port n'est pas configuré — un
    #: outil qui répondrait « je ne peux pas » ferait croire qu'elle sait le faire (ADR 0160)
    needs: str = ""
    #: une ressource de l'outil appartient à qui est en face (``fn(audience, kind, frame) -> bool`` : une boîte, un
    #: compte, ADR 0185) : il lui est offert même quand sa famille ne l'ouvre pas — le gestionnaire ne lui montre que
    #: ce qui est à elle ; ``frame`` peut manquer (une console qui juge sans lui : rien n'est à personne)
    owned: Callable[[Any, str, Any], bool] | None = None
    #: ce qu'il fait, dit en quelques mots à la personne qui lit ses droits (« Te promettre un rappel ») : la
    #: description est écrite pour le modèle, au « tu » qui la désigne, elle. Écrit dans ``persona/voix.yaml`` à côté
    #: de sa description, exigé de chaque outil du code (ADR 0208) ; vide pour un outil venu d'ailleurs (un service,
    #: une app), que sa description nomme. Le dernier champ, avec un défaut : rien ne le construit par position.
    label: str = ""
    #: offert seulement là où il a prise (``fn(audience, kind, frame) -> bool`` ; ``frame`` peut manquer : une console
    #: qui juge sans lui) — en plus de ses droits, qu'il ne remplace pas (``fits``, lui, les remplace) : un outil de
    #: l'atelier n'a prise en conversation que dans le fil de travail du mode pro où elle travaille sur un projet
    #: (ADR 0336). Comme ``label``, il ne se construit pas par position.
    here: Callable[[Any, str, Any], bool] | None = None
    #: il passe seul à son rang, même s'il ne fait que lire (ADR 0346) : il change en route quelque chose que l'appel
    #: suivant du même message doit voir (douter de qui écrit), ou tient une ressource qui ne se partage pas (la
    #: caméra) ; un outil venu d'ailleurs qui agit. Les autres qui lisent partent ensemble. Pas par position.
    alone: bool = False


#: les classes d'arguments dont le schéma est gardé (une par outil du code : moins d'une centaine)
SCHEMAS_KEPT = 1024


@lru_cache(maxsize=SCHEMAS_KEPT)
def _schema_text(model: type[BaseModel]) -> str:
    schema = model.model_json_schema()
    for described in (schema, *schema.get("$defs", {}).values()):
        described.pop("description", None)  # la docstring de la classe : une note de développeur, pas sa voix
    return json.dumps(schema, ensure_ascii=False)


def schema_of(model: type[BaseModel]) -> dict[str, Any]:
    """Le schéma JSON des arguments ``model``, tel que ``model_json_schema`` le rend, sans les docstrings de ses
    classes : ce qu'elle doit en savoir est dans la description de l'outil et de ses champs (la voix, ADR 0071).
    Pydantic le recalcule à chaque appel (3,5 ms pour celui de la relecture), et chaque épisode déclare ses outils : il
    se calcule une fois par classe, qui ne change pas. Rendu en copie neuve, que l'appelant peut modifier sans toucher
    au suivant."""
    return json.loads(_schema_text(model))


@dataclass(frozen=True, slots=True)
class ToolSourceSpec:
    """Une famille d'outils qui ne sont pas dans le code : ``fn(ports) -> (outils, lots)``, appelée par le
    noyau au démarrage et quand ce qui la nourrit change (``Kernel.refresh_tools``). Ses lots s'appellent
    ``<family>.<nom>`` ; ses outils appartiennent à la faculté (ADR 0064)."""

    owner: str
    family: str
    fn: Callable[..., Any]


@dataclass(frozen=True, slots=True)
class ProjectorSpec:
    owner: str
    name: str
    version: int
    tier: Tier
    types: frozenset[str]
    projector: Any  # objet avec schema(), apply(conn, events), reset(conn)


#: Les deux files de sortie : la parole et ce qui se montre (rapide, dans l'ordre de chaque destinataire),
#: les capacités (lentes — une commande réseau, un envoi, un long ménage du disque — chacune à part, en parallèle
#: borné).
DELIVERY_LANE = "delivery"
CAPABILITY_LANE = "capability"

#: Les places de la voie ``capability`` : chaque sorte a les siennes, l'une n'attend jamais l'autre. Un envoi court (un
#: mail, un message : le défaut), un long travail d'ici (une commande en cage, un ``git push``, un ménage du disque),
#: ce qui attend une autre machine (une commande SSH, un scan, un service extérieur).
SENDS = "sends"
WORKS = "works"
REMOTE = "remote"
SLOT_KINDS: frozenset[str] = frozenset({SENDS, WORKS, REMOTE})

#: La seule voie qu'un processus déclare : exclusive (un passage à la fois sur toute la voie, le travail
#: de la nuit), tenue pour tout le passage. Avec ou sans elle, ses appels de modèle prennent la voie
#: ``model`` de l'ordonnanceur.
NIGHT_LANE = "night"
#: les voies qu'un processus peut déclarer : aucune (``""``, le défaut) ou la nuit
PROCESS_LANES: frozenset[str] = frozenset({"", NIGHT_LANE})


@dataclass(frozen=True, slots=True)
class EffectSpec:
    """Ce qu'un événement commis fait partir hors du journal, par la file de sortie.

    ``lane`` : ``delivery`` (la parole, les changements d'état) ou ``capability`` (un effet lent : sur le
    monde, ou un long ménage du disque).
    ``deadline_s`` : au-delà, le gestionnaire est coupé et la ligne réessayée plus tard. ``when(charge)`` :
    pure ; faux, l'événement ne met rien en file (évite des lignes sans objet). ``on_interrupted(ev, ports,
    why)`` : pour un effet qui ne se rejoue pas sans risque — la ligne est marquée « en cours » avant de partir,
    et si le processus meurt pendant (au démarrage suivant) ou si l'échéance la coupe, ce crochet décide :
    ``None`` la rejoue, des brouillons (l'échec dit, avec ``why`` : ce qui l'a coupée) la closent sans la
    relancer. ``slots`` : la sorte de places qu'il prend (voie ``capability`` : ``SLOT_KINDS``), ou
    ``slots(ev, ports)`` quand l'événement en décide."""

    owner: str
    type: EventType[Any]
    fn: Callable[..., Any]
    lane: str = DELIVERY_LANE
    deadline_s: float = 60.0
    when: Callable[[Any], bool] | None = None
    on_interrupted: Callable[..., Any] | None = None
    slots: str | Callable[..., str] = SENDS


@dataclass(frozen=True, slots=True)
class InspectSpec:
    """Une vue de la console (voir ``kernel/inspect.py``) : ``fn(tranche, frame, ctx)``.

    Elle se range dans une destination (``section``, déclarée par la
    composition) ou devient un onglet de la fiche d'un objet (``subject``)."""

    owner: str
    name: str
    fn: Callable[..., Any]
    title: str = ""
    #: les filtres qu'elle accepte : (nom, libellé) — la forme typée est ``typed``
    params: tuple[tuple[str, str], ...] = ()
    typed: tuple[Param, ...] = ()
    section: str = ""
    order: int = 100
    #: un onglet de la fiche de ce type d'objet (``person``, ``goal``…)
    subject: str = ""
    #: ce qui demande une action : ``fn(tranche, frame) -> int | (int, texte)`` ; le texte dit ce que compte le
    #: nombre sans le redire (l'accueil les montre côte à côte : « 3 · … · attendent ton accord ») ; s'il déclare
    #: ``ports``, il les reçoit en lecture (ce qu'il compte vit hors de la tranche : le magasin)
    badge: Callable[..., Any] | None = None
    description: str = ""
    #: hors de la navigation (joignable par lien seulement) : sa destination n'en fait pas un onglet
    hidden: bool = False
    #: un onglet de fiche qui ne se montre que pour les objets dont il a quelque chose à dire :
    #: ``shown(tranche, clé) -> bool`` (vide : toujours) ; s'il déclare ``frame``, il reçoit ce qu'elle vit (ses
    #: paramètres : les boîtes d'une personne, ADR 0185)
    shown: Callable[..., Any] | None = None


@dataclass(frozen=True, slots=True)
class SubjectSpec:
    """Un type d'objet qui a sa fiche : ``head(tranche, frame, ctx, clé) -> Head | None``,
    et une recherche facultative ``search(tranche, frame, ctx, texte, limite)``."""

    owner: str
    kind: str
    label: str
    plural: str
    head: Callable[..., Any]
    search: Callable[..., Any] | None = None
    #: la fiche offre « oublier » (l'objet est un sujet de contenus)
    forgettable: bool = False
    icon: str = ""
    download: Callable[..., Any] | None = None


@dataclass(frozen=True, slots=True)
class ActionSpec:
    """Une action d'opérateur (voir ``kernel/operate.py``) :
    ``fn(tranche, frame, args, ctx) -> Done``. Clé : ``<propriétaire>.<nom>``."""

    owner: str
    name: str
    title: str
    args: type[BaseModel]
    fn: Callable[..., Any]
    #: les types d'événements qu'elle peut émettre (les siens seulement)
    emits: frozenset[str]
    subject: str = ""
    section: str = ""
    description: str = ""
    confirm: str = ""
    danger: bool = False
    #: irréversible : il faut retaper la clé de l'objet
    retype: bool = False
    #: offerte seulement si ``available(tranche, frame, clé)`` (``ports=`` en plus, si la
    #: fonction le déclare : ce qui dépend du monde, comme les drapeaux d'un mail)
    available: Callable[..., bool] | None = None
    order: int = 100
    #: des champs connus seulement à l'exécution (les actions d'une app forgée) :
    #: ``fields(tranche, frame, clé, valeurs_fixes) -> Sequence[FormField]`` (``ports=`` en
    #: plus, si la fonction le déclare : les boîtes d'un compte, ses dossiers) ; l'action
    #: reçoit alors un dictionnaire (champs lus + valeurs fixes), pas un modèle
    fields: Callable[..., Any] | None = None
    #: les valeurs de départ du formulaire, lues dans l'état : ``initial(tranche, frame, clé) ->
    #: Mapping[str, Any]`` (modifier un objet part de ce qu'il est, pas des défauts du modèle)
    initial: Callable[..., Any] | None = None
    #: posée par une vue seulement (``ActionSlot`` dans un onglet), jamais proposée en tête de page : un formulaire
    #: qui n'a de sens qu'à côté de ce qu'il change (ajouter un objectif sous la liste des objectifs)
    inline: bool = False

    @property
    def key(self) -> str:
        return f"{self.owner}.{self.name}"


@dataclass(frozen=True, slots=True)
class VitalSpec:
    """Une valeur de la barre de vitaux : ``fn(tranche, frame) -> Vital | None``."""

    owner: str
    key: str
    label: str
    fn: Callable[..., Any]
    order: int = 100


@dataclass(frozen=True, slots=True)
class SeriesSpec:
    """Une mesure échantillonnée pour les courbes : ``fn(tranche, frame) -> float | None``.
    Clé : ``<propriétaire>.<nom>``."""

    owner: str
    key: str
    label: str
    fn: Callable[..., Any]
    unit: str = ""
    lo: float | None = None
    hi: float | None = None
    every_us: int = 600_000_000


@dataclass(frozen=True, slots=True)
class InvariantSpec:
    owner: str
    name: str
    fn: Callable[..., str | None]


@dataclass(frozen=True, slots=True)
class PreludeSpec:
    owner: str
    kinds: frozenset[str]
    fn: Callable[..., Any]


@dataclass(frozen=True, slots=True)
class CapabilitySpec:
    """Un effet externe qu'une faculté sait exécuter (lancer une commande avec
    le réseau, envoyer un message…). Il ne part jamais d'un outil : un outil
    le *propose* (``effect.proposed``) ; le runtime l'exécute après commit —
    tout de suite si la politique ne demande pas d'accord, après
    ``effect.resolved`` sinon. ``fn(args, context, ports) -> (ok, résultat)``.

    ``preview(args, ports) -> Preview | None`` (facultatif) : exactement ce qui
    partirait maintenant (un mail tel qu'il sera envoyé), montré à qui décide.
    Son condensé épingle l'accord : décider, c'est approuver ce qui a été lu."""

    owner: str
    name: str
    description: str
    fn: Callable[..., Any]
    preview: Callable[..., Any] | None = None
    #: se rejoue sans risque (lire, récupérer) : après un arrêt brutal pendant son exécution, elle repart
    #: seule ; sinon (un envoi, une commande réseau) son échec est dit et personne ne la relance en silence
    idempotent: bool = False
    #: les places qu'elle prend (``SLOT_KINDS``) : ce qui peut durer des minutes ne prend pas celles des envois
    slots: str = SENDS


@dataclass(frozen=True, slots=True)
class InterpreterSpec:
    """Ce qu'une faculté tire d'un événement externe au moment où il arrive
    (un message qui dit « moi c'est Alice »). Synchrone, sans appel de
    modèle ; ses brouillons sont journalisés juste après l'événement, avant
    toute réponse — c'est un jugement enregistré, jamais recalculé au rejeu."""

    owner: str
    types: frozenset[str]
    fn: Callable[..., Any]


# ── La faculté ────────────────────────────────────────────────────────────


@dataclass(eq=False)
class Faculty(Generic[S, Pm]):
    """Un propriétaire : une tranche d'état, ses paramètres, ses contributions."""

    name: str
    state: type[S]
    init: Callable[[Pm], S]
    state_version: int = 1
    params: type[Pm] | None = None
    namespaces: tuple[str, ...] = ()
    volatile: bool = False
    derive: Callable[[Any, Mapping[str, Any]], Pm] | None = None
    #: des paramètres retirés depuis : encore dans d'anciens ``kernel.params_changed``, ils sont ignorés à la
    #: relecture (toute autre clé inconnue reste une erreur)
    retired_params: tuple[str, ...] = ()

    events: dict[str, EventType[Any]] = field(default_factory=dict)
    reducers: list[ReducerSpec] = field(default_factory=list)
    facts: list[FactSpec] = field(default_factory=list)
    appraisals: list[AppraisalSpec] = field(default_factory=list)
    sections: list[SectionSpec] = field(default_factory=list)
    enrichers: list[EnricherSpec] = field(default_factory=list)
    proposers: list[ProposerSpec] = field(default_factory=list)
    modulators: list[ModulatorSpec] = field(default_factory=list)
    processes: list[ProcessSpec] = field(default_factory=list)
    tools: list[ToolSpec] = field(default_factory=list)
    #: une ligne par lot d'outils : ce qu'il permet (le catalogue de ce qu'elle
    #: peut aller chercher quand le lot n'est pas en main)
    bundles: dict[str, str] = field(default_factory=dict)
    tool_sources: list[ToolSourceSpec] = field(default_factory=list)
    projectors: list[ProjectorSpec] = field(default_factory=list)
    effects: list[EffectSpec] = field(default_factory=list)
    inspectors: list[InspectSpec] = field(default_factory=list)
    invariants: list[InvariantSpec] = field(default_factory=list)
    preludes: list[PreludeSpec] = field(default_factory=list)
    interpreters: list[InterpreterSpec] = field(default_factory=list)
    feelings: list[FeelSpec] = field(default_factory=list)
    capabilities: list[CapabilitySpec] = field(default_factory=list)
    subjects: list[SubjectSpec] = field(default_factory=list)
    actions: list[ActionSpec] = field(default_factory=list)
    vitals: list[VitalSpec] = field(default_factory=list)
    series_specs: list[SeriesSpec] = field(default_factory=list)
    #: ses types de règles (ADR 0133) : ce que la page « Droits » rassemble
    rights_specs: list[RightsSpec] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.namespaces:
            self.namespaces = (self.name,)

    def __hash__(self) -> int:
        return hash(self.name)

    # ── contrat ──
    def event(
        self,
        name: str,
        payload: type[Payload],
        *,
        version: int = 1,
        public: bool = False,
        upcasters: Mapping[int, Upcaster] | None = None,
        content: Iterable[str] = (),
        subjects: Iterable[str] = (),
        authored: bool = False,
    ) -> EventType[Any]:
        full = name if "." in name else f"{self.namespaces[0]}.{name}"
        t = EventType(
            name=full,
            owner=self.name,
            payload=payload,
            version=version,
            public=public,
            upcasters=dict(upcasters or {}),
            content_fields=frozenset(content),
            subject_fields=frozenset(subjects),
            authored=authored,
        )
        return self.declare(t)

    def declare(self, *types: EventType[Any]) -> EventType[Any]:
        last: EventType[Any] | None = None
        for t in types:
            if t.owner != self.name:
                raise ValueError(f"{t.name} appartient à {t.owner}, pas à {self.name}")
            self.events[t.name] = t
            last = t
        assert last is not None
        return last

    # ── état ──
    def reducer(self, *types: EventType[Any], reads: Iterable[Declared | str] = (), shapes: Iterable[type] = ()):
        """Réduire ces types d'événements — et, avec ``shapes``, tout événement
        public dont la charge utile dérive de l'une de ces formes."""

        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.reducers.append(ReducerSpec(self.name, tuple(types), fn, _names(reads), tuple(shapes)))
            return fn

        return deco

    def fact(self, key: Declared, *, reads: Iterable[Declared | str] = ()):
        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.facts.append(FactSpec(self.name, key, fn, _names(reads)))
            return fn

        return deco

    def appraisal(self, type_: EventType[Any], *, reads: Iterable[Declared | str] = ()):
        """Ce que ce type d'événement (qui m'appartient) fait ressentir :
        ``fn(e, cx) -> évaluation | liste | None``, pur. Déclaré par le
        propriétaire de l'événement ; le receveur (``feels``) les applique."""

        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.appraisals.append(AppraisalSpec(self.name, type_, fn, _names(reads)))
            return fn

        return deco

    def feels(self, *, reads: Iterable[Declared | str] = ()):
        """Recevoir toutes les évaluations (une seule faculté le fait : l'affect)."""

        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.feelings.append(FeelSpec(self.name, fn, _names(reads)))
            return fn

        return deco

    # ── prompt ──
    def section(
        self,
        key: str,
        *,
        zone: Zone,
        episodes: Iterable[str],
        trim_rank: int = 50,
        floor_chars: int = 0,
        tags: Iterable[str] = (),
        reads: Iterable[Declared | str] = (),
        title: str | None = None,
        untrusted: bool = False,
    ):
        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.sections.append(
                SectionSpec(
                    self.name, key, zone, frozenset(episodes), fn, trim_rank, floor_chars, frozenset(tags),
                    _names(reads), title, untrusted,
                )
            )
            return fn

        return deco

    def enricher(self, key: str, *, episodes: Iterable[str], deadline_ms: int, reads: Iterable[Declared | str] = ()):
        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.enrichers.append(EnricherSpec(self.name, key, frozenset(episodes), deadline_ms, fn, _names(reads)))
            return fn

        return deco

    # ── comportement ──
    def propose(
        self,
        *,
        kinds: Iterable[str],
        reasons: Mapping[str, tuple[float, float]],
        reads: Iterable[Declared | str] = (),
    ):
        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.proposers.append(ProposerSpec(self.name, frozenset(kinds), dict(reasons), fn, _names(reads)))
            return fn

        return deco

    def modulate(self, *, kinds: Iterable[str], reads: Iterable[Declared | str] = ()):
        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.modulators.append(ModulatorSpec(self.name, frozenset(kinds), fn, _names(reads)))
            return fn

        return deco

    def process(
        self,
        name: str,
        *,
        wake_on: Iterable[EventType[Any] | str] = (),
        priority: int = 50,
        catch_up: CatchUp = CatchUp.ONCE,
        max_quantum_s: float = 300.0,
        lane: str = "",  # vide, ou NIGHT_LANE : ses appels de modèle prennent toujours la voie « model »
        reads: Iterable[Declared | str] = (),
        wake_on_shapes: Iterable[type] = (),
        deadline_s: float | None = None,
    ):
        wake = frozenset(w if isinstance(w, str) else w.name for w in wake_on)
        shapes = tuple(wake_on_shapes)

        def deco(obj: Any) -> Any:
            # une classe est instanciée par chaque ordonnanceur : deux noyaux (tests,
            # simulateur) ne partagent jamais l'état en mémoire d'un processus
            self.processes.append(
                ProcessSpec(
                    self.name, name, obj, wake, priority, catch_up,
                    int(max_quantum_s * 1_000_000), lane, _names(reads), shapes, deadline_s,
                )
            )
            return obj

        return deco

    def tool(
        self,
        name: str,
        *,
        description: str,
        args: type[BaseModel],
        bundle: str | None = None,
        episodes: Iterable[str],
        max_calls_per_episode: int | None = None,
        owner_only: bool = False,
        when: Callable[[Any], bool] | None = None,
        ends_loop: bool = False,
        rule: str = "",
        fits: Callable[[Any, str, Any], bool] | None = None,
        acts: bool = False,
        needs: str = "",
        owned: Callable[[Any, str, Any], bool] | None = None,
        label: str = "",
        outside: bool = False,
        here: Callable[[Any, str, Any], bool] | None = None,
        alone: bool = False,
    ):
        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.tools.append(
                ToolSpec(
                    self.name, name, description, args, fn, bundle or self.name,
                    frozenset(episodes), max_calls_per_episode, owner_only, when, ends_loop,
                    rule, fits=fits, acts=acts, needs=needs, owned=owned, label=label, outside=outside, here=here,
                    alone=alone,
                )
            )
            return fn

        return deco

    def bundle(self, name: str, description: str) -> None:
        """Décrire un lot d'outils en une ligne (« lire et écrire des mails »)."""
        self.bundles[name] = description

    def tool_source(self, family: str):
        """Une famille d'outils dynamiques (voir ``ToolSourceSpec``) : ``fn(ports) -> (outils, lots)``."""

        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.tool_sources.append(ToolSourceSpec(self.name, family, fn))
            return fn

        return deco

    # ── E/S ──
    def projector(self, name: str, *, version: int, tier: Tier, types: Iterable[EventType[Any] | str]):
        names = frozenset(t if isinstance(t, str) else t.name for t in types)

        def deco(obj: Any) -> Any:
            instance = obj() if isinstance(obj, type) else obj
            self.projectors.append(ProjectorSpec(self.name, name, version, tier, names, instance))
            return obj

        return deco

    def capability(self, name: str, *, description: str, preview: Callable[..., Any] | None = None,
                   idempotent: bool = False, slots: str = SENDS):
        """Un effet externe exécutable (voir ``CapabilitySpec``) ; le nom est
        préfixé par la faculté (``goals.networked``)."""
        full = name if "." in name else f"{self.name}.{name}"

        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.capabilities.append(CapabilitySpec(self.name, full, description, fn, preview, idempotent, slots))
            return fn

        return deco

    def effect(self, type_: EventType[Any], *, lane: str = DELIVERY_LANE, deadline_s: float = 60.0,
               when: Callable[[Any], bool] | None = None, on_interrupted: Callable[..., Any] | None = None,
               slots: str | Callable[..., str] = SENDS):
        """Un effet après commit (voir ``EffectSpec``). Un seul par (faculté, type d'événement)."""

        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.effects.append(EffectSpec(self.name, type_, fn, lane, deadline_s, when, on_interrupted, slots))
            return fn

        return deco

    # ── exploitation (la console) ──
    def inspect(self, name: str, *, title: str = "", params: Iterable[tuple[str, str] | Param] = (),
                section: str = "", order: int = 100, subject: str = "",
                badge: Callable[..., Any] | None = None, description: str = "", hidden: bool = False,
                shown: Callable[..., Any] | None = None):
        """Une vue de la console : ``fn(tranche, frame, ctx) -> Sequence[Block]``,
        en lecture seule. ``params`` : des ``Param`` typés (ou d'anciennes paires
        (nom, libellé), lues comme des recherches)."""
        typed = tuple(p if isinstance(p, Param) else Param(p[0], p[1]) for p in params)

        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.inspectors.append(InspectSpec(
                self.name, name, fn, title or name, tuple((p.name, p.label) for p in typed), typed, section,
                order, subject, badge, description, hidden, shown))
            return fn

        return deco

    def subject(self, kind: str, *, label: str, plural: str, forgettable: bool = False, icon: str = ""):
        """Un type d'objet qui a sa fiche ; la fonction décorée rend son en-tête."""

        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.subjects.append(SubjectSpec(self.name, kind, label, plural, fn, None, forgettable, icon))
            return fn

        return deco

    def search(self, kind: str):
        """La recherche des objets d'un type que cette faculté déclare."""

        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            for i, spec in enumerate(self.subjects):
                if spec.kind == kind:
                    self.subjects[i] = replace(spec, search=fn)
                    return fn
            raise ValueError(f"{self.name} : recherche pour un type non déclaré ici : {kind}")

        return deco

    def download(self, kind: str):
        """Un document de fiche : fn(état, frame, ctx, clé, fichier) -> Download."""
        def deco(fn):
            for i, spec in enumerate(self.subjects):
                if spec.kind == kind:
                    self.subjects[i] = replace(spec, download=fn)
                    return fn
            raise ValueError(f"{self.name} : document pour un type non déclaré ici : {kind}")
        return deco

    def action(self, name: str, *, title: str, args: type[BaseModel], emits: Iterable[EventType[Any] | str],
               subject: str = "", section: str = "", description: str = "", confirm: str = "", danger: bool = False,
               retype: bool = False, available: Callable[..., bool] | None = None, order: int = 100,
               fields: Callable[..., Any] | None = None, initial: Callable[..., Any] | None = None,
               inline: bool = False):
        """Une action d'opérateur (voir ``kernel/operate.py``)."""

        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.actions.append(ActionSpec(
                self.name, name, title, args, fn, frozenset(e if isinstance(e, str) else e.name for e in emits),
                subject, section, description, confirm, danger, retype, available, order, fields, initial, inline))
            return fn

        return deco

    def rights(self, key: str, *, title: str, description: str = "", order: int = 100,
               grants: Callable[..., Any] | None = None):
        """Un type de règles (ADR 0133) : ``fn(tranche, frame, ctx) -> [RuleTable]`` ses tableaux, en mots ;
        ``grants(tranche, frame, ctx, audience, kind) -> [Grant]`` ce qu'ils accordent à qui est en face."""

        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.rights_specs.append(RightsSpec(self.name, f"{self.name}.{key}", title, description, fn, grants,
                                                order))
            return fn

        return deco

    def vital(self, key: str, *, label: str, order: int = 100):
        """Une valeur de la barre de vitaux : ``fn(tranche, frame) -> Vital | None``."""

        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.vitals.append(VitalSpec(self.name, f"{self.name}.{key}", label, fn, order))
            return fn

        return deco

    def series(self, key: str, *, label: str, unit: str = "", lo: float | None = None, hi: float | None = None,
               every_s: float = 600):
        """Une mesure échantillonnée (``fn(tranche, frame) -> float | None``) pour les courbes."""

        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.series_specs.append(SeriesSpec(self.name, f"{self.name}.{key}", label, fn, unit, lo, hi,
                                                int(every_s * 1_000_000)))
            return fn

        return deco

    def invariant(self, name: str):
        def deco(fn: Callable[..., str | None]) -> Callable[..., str | None]:
            self.invariants.append(InvariantSpec(self.name, name, fn))
            return fn

        return deco

    def prelude(self, *, kinds: Iterable[str]):
        """Avant un épisode de ces types : ``fn(frame, demande) -> Prelude | None``
        (un épisode court qui le précède, comme un murmure avant de parler)."""

        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.preludes.append(PreludeSpec(self.name, frozenset(kinds), fn))
            return fn

        return deco

    def interpret(self, *types: EventType[Any]):
        """``fn(état, frame, événement, ports) -> brouillons`` ; le texte de
        l'événement est lisible (il vient d'arriver)."""
        names = frozenset(t.name for t in types)

        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.interpreters.append(InterpreterSpec(self.name, names, fn))
            return fn

        return deco

    # ── paramètres ──
    def default_params(self) -> Pm | None:
        if self.params is None:
            return None
        return self.params()  # type: ignore[call-arg]
