"""Les outils venus d'ailleurs (ADR 0064) : ce que la faculté « mcp » voit des serveurs MCP branchés.

Un serveur est déclaré par l'opérateur (à quoi il sert pour elle, comment le joindre) ; qui peut quoi se dit par ses
lignes d'accès, lues de haut en bas comme les règles d'un pare-feu, et la ligne par défaut (ADR 0131) ; ses outils
ne lui sont offerts que tels qu'ils ont été **approuvés** — l'empreinte d'un outil (nom, description, schéma,
annotations) qui change le suspend jusqu'à une nouvelle approbation. Le port rend cet instantané approuvé
(``offered``), l'état de chaque serveur, et exécute un appel ; il ne décide jamais à qui un outil est offert (c'est
la porte d'offre du pipeline, avec ce que la faculté déclare).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from mika.vocab.access import KEEP_WORDS
from mika.vocab.access import alone as _alone

#: la nature d'un outil : lire, ou changer quelque chose ailleurs
NATURES = (("lecture", "lecture — elle lit, rien ne change ailleurs"),
           ("action", "action — ça change quelque chose ailleurs"))
#: ce qu'elle garde de ce qu'un serveur lui rend (ADR 0128), du plus ouvert au plus serré : les mots des familles
#: (``vocab.access.KEEP_WORDS``, ADR 0134), puis ce qu'ils veulent dire
KEEPS = tuple((k, f"{KEEP_WORDS[k]} — {said}") for k, said in (
    ("public", "peut se raconter"),
    ("perso", "comme ce qu'on lui raconte"),
    ("prive", "elle en reparle avec la personne, jamais à quelqu'un d'autre"),
    ("rien", "elle s'en sert sur le moment, puis l'oublie")))


@dataclass(frozen=True, slots=True)
class Access:
    """Une ligne d'accès aux outils d'un serveur (ADR 0131, 0133) : ses sources (``vocab.access`` ; vide : la ligne
    par défaut), quand, ce qu'elle fait d'un outil qui lit et d'un outil qui agit, ce qu'elle garde de ce qu'ils
    rendent, et à quels outils elle s'applique (vide : tous). Les lignes se lisent de haut en bas : pour un outil, la
    première qui le concerne décide ; aucune, c'est la ligne par défaut."""

    who: tuple[str, ...]
    #: ses canaux (``vocab.access.CANALS``) ; vide : tous
    canal: tuple[str, ...] = ()
    #: ses moments (``vocab.access.MOMENTS``) ; vide : toujours
    when: tuple[str, ...] = ()
    read: str = "non"
    act: str = "non"
    keep: str = "rien"
    tools: tuple[str, ...] = ()

    def concerns(self, remote: str) -> bool:
        return not self.tools or remote in self.tools

    def level(self, nature: str) -> str:
        """Ce qu'elle fait d'un outil de cette nature (``lecture`` ou ``action``)."""
        return self.read if nature == "lecture" else self.act

    @property
    def alone(self) -> bool:
        """Une ligne d'elle seule : elle, et personne d'autre (ADR 0184) — ou, réglée avant, sans personne par le
        seul canal « elle seule »."""
        return _alone(self.who, self.canal)


#: la ligne par défaut d'un service qu'on branche : fermé, comme un pare-feu
CLOSED = Access(who=(), read="non", act="non", keep="rien")


#: l'état d'un serveur, du plus calme au plus grave
STATES = {
    "inactif": "inactif (décoché)",
    "incomplet": "incomplet (il manque un réglage)",
    "jamais": "pas encore joint",
    "connecte": "connecté",
    "erreur": "en erreur (il réessaie au prochain appel)",
    "panne": "en panne (trop d'échecs d'affilée : à relancer)",
}


@dataclass(frozen=True, slots=True)
class LiveTool:
    """Un outil tel que le serveur le décrit **maintenant** (une donnée venue d'ailleurs, bornée)."""

    remote: str
    title: str
    description: str
    schema: Mapping[str, Any]
    annotations: Mapping[str, Any]
    fingerprint: str

    @property
    def read_only_hint(self) -> bool:
        return bool(self.annotations.get("readOnlyHint"))


@dataclass(frozen=True, slots=True)
class ToolReview:
    """Ce que l'opérateur a approuvé d'un outil : l'instantané servi (empreinte, schéma, description du
    serveur), et ce qu'il en a décidé."""

    remote: str
    fingerprint: str
    enabled: bool = False
    nature: str = "lecture"
    #: la description qu'elle lit (vide : celle du serveur, désamorcée)
    description: str = ""
    server_description: str = ""
    title: str = ""
    schema: Mapping[str, Any] = field(default_factory=dict)
    by: str = ""
    at: int = 0
    #: son nom chez elle (``mcp_<serveur>_<outil>``), celui de ses appels dans les traces
    name: str = ""


@dataclass(frozen=True, slots=True)
class OfferedTool:
    """Un outil prêt à lui être offert : approuvé, actif, son serveur joint, son empreinte inchangée."""

    server: str
    remote: str
    #: son nom chez elle (``mcp_<serveur>_<outil>``, ce qu'acceptent les fournisseurs)
    name: str
    description: str
    schema: Mapping[str, Any]
    nature: str
    #: les familles d'épisodes où une de ses lignes (ou la ligne par défaut) le laisse servir
    #: (``vocab.access.families``)
    episodes: frozenset[str]
    in_hand: bool
    max_calls: int
    #: à quoi sert son serveur, pour elle (la ligne de son catalogue) et quand s'en servir
    purpose: str
    when_to_use: str
    local: bool
    #: l'empreinte approuvée (un appel proposé l'épingle : s'il change avant l'accord, l'accord est refusé)
    fingerprint: str = ""
    #: les lignes d'accès de son serveur qui le concernent, dans leur ordre, puis la ligne par défaut (ADR 0131)
    access: tuple[Access, ...] = ()
    default: Access = CLOSED


@dataclass(frozen=True, slots=True)
class ServerStatus:
    name: str
    kind: str
    enabled: bool
    ready: bool
    state: str
    detail: str = ""
    #: ce que l'opérateur a déclaré (sans secret) : à quoi il sert pour elle, quand, où le joindre, pour qui
    purpose: str = ""
    when_to_use: str = ""
    address: str = ""
    #: à qui il est (ADR 0192) : « personne:<clé> », branché par une personne sous son compte ; vide, un des siens
    owner: str = ""
    #: ses lignes d'accès, dans leur ordre, et sa ligne par défaut (ADR 0131)
    access: tuple[Access, ...] = ()
    default: Access = CLOSED
    in_hand: bool = False
    server_name: str = ""
    server_version: str = ""
    protocol: str = ""
    #: ce que le serveur dit de lui-même (une donnée venue d'ailleurs : montrée à l'opérateur, jamais à elle)
    instructions: str = ""
    live: tuple[LiveTool, ...] = ()
    reviews: Mapping[str, ToolReview] = field(default_factory=dict)
    last_ok_at: int = 0
    last_error_at: int = 0
    calls: int = 0
    failures: int = 0
    consecutive: int = 0
    #: la fin de la sortie d'erreur d'un serveur lancé ici, quand il est tombé (secrets masqués)
    log: tuple[str, ...] = ()
    #: le plugin système qui l'apporte (ADR 0066) : ses bornes se règlent dans ses paramètres ; vide : un serveur réglé
    #: à la main, de l'opérateur ou d'une personne
    plugin: str = ""

    @property
    def new(self) -> tuple[str, ...]:
        """Les outils que le serveur propose et que l'opérateur n'a jamais regardés."""
        return tuple(t.remote for t in self.live if t.remote not in self.reviews)

    @property
    def changed(self) -> tuple[str, ...]:
        """Les outils approuvés dont le serveur a changé la description, le schéma ou les annotations : suspendus."""
        return tuple(t.remote for t in self.live if t.remote in self.reviews
                     and self.reviews[t.remote].enabled and self.reviews[t.remote].fingerprint != t.fingerprint)

    @property
    def missing(self) -> tuple[str, ...]:
        """Les outils approuvés que le serveur ne propose plus."""
        live = {t.remote for t in self.live}
        return tuple(r for r, v in self.reviews.items() if v.enabled and r not in live) if self.live else ()


@dataclass(frozen=True, slots=True)
class ToolFile:
    """Un fichier qu'un serveur du système a rendu tel quel, pour qu'elle le lise chez elle (un PDF lu par le
    serveur ``web``, ADR 0347) : ses octets, son adresse, et la fenêtre de son texte qu'elle a demandée
    (``start``, ``size`` caractères, ``find``)."""

    uri: str
    mime: str
    data: bytes
    start: int = 0
    size: int = 0
    find: str = ""


@dataclass(frozen=True, slots=True)
class CallResult:
    """Ce qu'un appel a rendu. ``reached`` : le serveur a répondu (même par une erreur) — faux pour une panne de
    transport (injoignable, délai, refusé), ce qui compte pour son disjoncteur. ``files`` : les fichiers rendus tels
    quels, seulement par un serveur du système."""

    ok: bool
    text: str
    reached: bool = True
    files: tuple[ToolFile, ...] = ()


class ExternalTools(Protocol):
    def offered(self) -> Sequence[OfferedTool]: ...

    def statuses(self) -> Sequence[ServerStatus]: ...

    def status(self, server: str) -> ServerStatus | None: ...

    async def call(self, server: str, remote: str, args: Mapping[str, Any], *,
                   timeout_s: float | None = None) -> CallResult: ...

    async def test(self, server: str) -> tuple[bool, str]: ...

    async def refresh(self, server: str | None = None) -> None: ...

    async def review(self, server: str, remote: str, *, enabled: bool, nature: str, description: str,
                     by: str) -> ToolReview: ...

    async def settle(self, server: str, changes: Mapping[str, Any]) -> None: ...

    async def plug(self, server: str, changes: Mapping[str, Any]) -> None: ...

    async def unplug(self, server: str) -> None:
        """Retirer un serveur branché : sa fiche retirée des réglages, puis ses sessions fermées."""
        ...

    async def decide(self, server: str, choices: Mapping[str, str], *, by: str) -> dict[str, str]:
        """Les outils nouveaux ou changés, d'un coup (ADR 0129) : ``non`` (coupé), ``lecture`` ou ``action`` (servi,
        tel qu'il est maintenant). Rend ce qui a été appliqué."""
        ...

    def on_change(self, fn: Callable[[], Awaitable[Any] | Any]) -> None: ...

    def failing(self) -> list[str]: ...

    def keep(self, request: str, text: str) -> None:
        """Garder en mémoire, le temps qu'elle soit journalisée comme un contenu, la réponse d'un appel exécuté
        après accord (le résultat d'un effet, lui, n'est pas effaçable)."""
        ...

    def take(self, request: str) -> str | None: ...
