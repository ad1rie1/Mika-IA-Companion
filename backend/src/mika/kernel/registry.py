"""Le registre : assemble les facultés et valide le graphe de contributions.

Au démarrage, toute incohérence est une erreur de composition, listée en
entier : événement privé réduit par un autre propriétaire, fait inconnu ou
fourni deux fois, cycle de faits, section absente de l'ordre de lecture ou
inconnue de lui, seuil d'arbitrage inatteignable, noms d'outils ou de
processus en double.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, TypeAdapter

from mika.kernel.builtin import KERNEL, KernelParams, KernelState
from mika.kernel.events import EventRegistry, EventType
from mika.kernel.facts import FactSpec, UnknownFact
from mika.kernel.faculty import (
    CAPABILITY_LANE,
    DELIVERY_LANE,
    NIGHT_LANE,
    PROCESS_LANES,
    SLOT_KINDS,
    ActionSpec,
    AppraisalSpec,
    CapabilitySpec,
    EffectSpec,
    EnricherSpec,
    Faculty,
    FeelSpec,
    InspectSpec,
    InterpreterSpec,
    InvariantSpec,
    ModulatorSpec,
    PreludeSpec,
    ProcessSpec,
    ProjectorSpec,
    ProposerSpec,
    ReducerSpec,
    SectionSpec,
    SeriesSpec,
    SubjectSpec,
    ToolSourceSpec,
    ToolSpec,
    VitalSpec,
    Zone,
)
from mika.kernel.state import FrozenDict, Root

#: le nom d'une famille d'outils dynamiques (``mcp``)
TOOL_FAMILY = re.compile(r"[a-z][a-z0-9_]{0,31}")
#: le nom d'un outil que d'autres ont nommé : ce qu'acceptent les fournisseurs (Claude, OpenAI, Ollama)
TOOL_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")


class CompositionError(Exception):
    def __init__(self, problems: Sequence[str]) -> None:
        self.problems = list(problems)
        super().__init__("composition invalide :\n- " + "\n- ".join(self.problems))


@dataclass(frozen=True, slots=True)
class ArbitrationPolicy:
    """Seuils (log-odds) et taux maximaux (par seconde) par type d'épisode ; ``awaited_rate`` : le taux maximal d'une
    ligne que quelqu'un attend (ADR 0306), quel que soit son type — nul par défaut, comme ceux des types : une
    politique vide ne déclenche rien."""

    thresholds: Mapping[str, float] = field(default_factory=dict)
    max_rates: Mapping[str, float] = field(default_factory=dict)
    aging_per_hour: Mapping[str, float] = field(default_factory=dict)
    top_k: int = 5
    awaited_rate: float = 0.0
    #: Types dont les sujets concurrents sont départagés avant le cumul, et rang de leurs raisons.
    #: Une raison classée peut porter son propre sujet implicite, sans identifiant dans les arguments.
    focus: Mapping[str, Mapping[str, int]] = field(default_factory=dict)
    #: Raisons portant une ressource ou une garde, qui à elles seules ne motivent aucun épisode.
    carriers: Mapping[str, frozenset[str]] = field(default_factory=dict)


class Registry:
    def __init__(self, faculties: Iterable[Faculty[Any, Any]], *, arbitration: ArbitrationPolicy | None = None,
                 reading: Sequence[str] | None = None) -> None:
        """``reading`` : l'ordre de lecture de toutes les sections du prompt (leurs clés, chacune une fois), tel que
        la composition le déclare ; ``None`` : l'ordre de leur déclaration (une composition jouet)."""
        facs = [KERNEL] + [f for f in faculties if f is not KERNEL]
        problems: list[str] = []
        self.faculties: dict[str, Faculty[Any, Any]] = {}
        for f in facs:
            if f.name in self.faculties:
                problems.append(f"faculté déclarée deux fois : {f.name}")
            self.faculties[f.name] = f
        self.arbitration = arbitration or ArbitrationPolicy()

        # événements
        self.events = EventRegistry()
        for f in facs:
            for t in f.events.values():
                ns = t.name.split(".", 1)[0]
                if ns not in f.namespaces:
                    problems.append(f"{t.name} : espace de noms « {ns} » hors de {f.name}")
                try:
                    self.events.add(t)
                except ValueError as exc:
                    problems.append(str(exc))

        # faits
        self.providers: dict[str, FactSpec] = {}
        for f in facs:
            for spec in f.facts:
                if spec.key.name in self.providers:
                    problems.append(
                        f"fait fourni deux fois : {spec.key.name} ({self.providers[spec.key.name].owner}, {f.name})"
                    )
                self.providers[spec.key.name] = spec
        for spec in self.providers.values():
            for r in spec.reads:
                if r not in self.providers:
                    problems.append(f"{spec.owner} : le fait {spec.key.name} lit un fait inconnu {r}")
        cycle = _find_cycle({n: [r for r in s.reads if r in self.providers] for n, s in self.providers.items()})
        if cycle:
            problems.append("cycle de faits : " + " → ".join(cycle))

        # réducteurs
        self.reducers_by_type: dict[str, list[ReducerSpec]] = defaultdict(list)
        for f in facs:
            for spec in f.reducers:
                for r in spec.reads:
                    if r not in self.providers:
                        problems.append(f"{f.name} : un réducteur lit un fait inconnu {r}")
                for t in spec.types:
                    if t.name not in self.events:
                        problems.append(f"{f.name} réduit un événement inconnu : {t.name}")
                        continue
                    if t.owner != f.name and not t.public:
                        problems.append(f"{f.name} réduit l'événement privé {t.name} de {t.owner}")
                    self.reducers_by_type[t.name].append(spec)
                for t in self.of_shapes(spec.shapes):
                    if t.owner == f.name or t.public:
                        if spec not in self.reducers_by_type[t.name]:
                            self.reducers_by_type[t.name].append(spec)
        for name in self.reducers_by_type:
            self.reducers_by_type[name].sort(key=lambda s: s.owner)

        # évaluations émotionnelles (déclarées par le propriétaire de l'événement)
        self.appraisals: dict[str, list[AppraisalSpec]] = defaultdict(list)
        for f in facs:
            for spec in f.appraisals:
                if spec.type.owner != f.name:
                    problems.append(f"{f.name} déclare l'évaluation d'un événement de {spec.type.owner}")
                self.appraisals[spec.type.name].append(spec)
                for r in spec.reads:
                    if r not in self.providers:
                        problems.append(f"{f.name} : une évaluation lit un fait inconnu {r}")
        feels = [s for f in facs for s in f.feelings]
        if len(feels) > 1:
            problems.append("plusieurs receveurs d'évaluations : " + ", ".join(s.owner for s in feels))
        self.feel: FeelSpec | None = feels[0] if feels else None

        # sections, dans l'ordre de lecture : celui que la composition déclare (``reading``), sinon celui de leur
        # déclaration — jamais un ordre que personne n'a choisi
        keys: dict[str, SectionSpec] = {}
        for f in facs:
            for spec in f.sections:
                if spec.key in keys:
                    problems.append(f"section déclarée deux fois : {spec.key}")
                keys[spec.key] = spec
        for k, spec in keys.items():
            for r in spec.reads:
                if r not in self.providers:
                    problems.append(f"section {k} : lit un fait inconnu {r}")
            if spec.untrusted and spec.zone is not Zone.VOLATILE:
                problems.append(f"section {k} : des données venues d'ailleurs vont en zone volatile")
        order = list(keys)
        if reading is not None:
            order = list(dict.fromkeys(reading))
            problems += [f"ordre de lecture : « {k} » y figure deux fois" for k, n in Counter(reading).items() if n > 1]
            problems += [f"ordre de lecture : section inconnue « {k} »" for k in order if k not in keys]
            problems += [f"ordre de lecture : la section « {k} » n'y figure pas" for k in keys if k not in order]
        self.sections: list[SectionSpec] = [keys[k] for k in order if k in keys]

        # autres contributions
        self.enrichers: list[EnricherSpec] = [s for f in facs for s in f.enrichers]
        self.proposers: list[ProposerSpec] = [s for f in facs for s in f.proposers]
        self.modulators: list[ModulatorSpec] = [s for f in facs for s in f.modulators]
        self.preludes: list[PreludeSpec] = [s for f in facs for s in f.preludes]
        self.interpreters: dict[str, list[InterpreterSpec]] = defaultdict(list)
        for f in facs:
            for spec in f.interpreters:
                for name in sorted(spec.types):
                    if name not in self.events:
                        problems.append(f"{f.name} interprète un événement inconnu : {name}")
                        continue
                    t = self.events.get(name)
                    if t.owner != f.name and not t.public:
                        problems.append(f"{f.name} interprète l'événement privé {name} de {t.owner}")
                    self.interpreters[name].append(spec)
        for name in self.interpreters:
            self.interpreters[name].sort(key=lambda s: s.owner)
        self.inspectors: list[InspectSpec] = [s for f in facs for s in f.inspectors]
        seen_views: set[tuple[str, str]] = set()
        for v in self.inspectors:
            if (v.owner, v.name) in seen_views:
                problems.append(f"vue d'inspection déclarée deux fois : {v.owner}/{v.name}")
            seen_views.add((v.owner, v.name))
        self.invariants: list[InvariantSpec] = [s for f in facs for s in f.invariants]
        self.processes: dict[str, ProcessSpec] = {}
        for s in (s for f in facs for s in f.processes):
            if s.name in self.processes:
                problems.append(f"processus déclaré deux fois : {s.name}")
            if s.lane not in PROCESS_LANES:
                problems.append(f"processus {s.name} de {s.owner} : voie inconnue « {s.lane} » "
                                f"(vide, ou « {NIGHT_LANE} »)")
            if s.wake_shapes:
                s = replace(s, wake_on=s.wake_on | {t.name for t in self.of_shapes(s.wake_shapes) if t.public})
            self.processes[s.name] = s
            for w in s.wake_on:
                if w not in self.events:
                    problems.append(f"processus {s.name} : réveil sur un événement inconnu {w}")
        self.tools: dict[str, ToolSpec] = {}
        for s in (s for f in facs for s in f.tools):
            if s.name in self.tools:
                problems.append(f"outil déclaré deux fois : {s.name}")
            self.tools[s.name] = s
        self.bundles: dict[str, str] = {}
        for f in facs:
            for name, text in f.bundles.items():
                if name in self.bundles:
                    problems.append(f"lot d'outils décrit deux fois : {name}")
                self.bundles[name] = text
        # les outils dynamiques (ADR 0064) : une famille de lots par source ; ``tools`` et ``bundles`` restent des
        # dictionnaires ordinaires, remplacés d'un bloc à chaque ``set_dynamic`` (un lecteur garde celui qu'il a)
        self._static_tools: dict[str, ToolSpec] = dict(self.tools)
        self._static_bundles: dict[str, str] = dict(self.bundles)
        self._dynamic: dict[str, tuple[dict[str, ToolSpec], dict[str, str]]] = {}
        self.tool_sources: dict[str, ToolSourceSpec] = {}
        code_bundles = set(self.bundles) | {t.bundle for t in self.tools.values()}
        for src in (x for f in facs for x in f.tool_sources):
            if not TOOL_FAMILY.fullmatch(src.family):
                problems.append(f"famille d'outils {src.family!r} ({src.owner}) : des minuscules, chiffres et _")
            elif src.family in self.tool_sources:
                problems.append(f"famille d'outils déclarée deux fois : {src.family}")
            elif any(b == src.family or b.startswith(src.family + ".") for b in code_bundles):
                problems.append(f"famille d'outils {src.family} : un lot du code porte déjà ce nom")
            else:
                self.tool_sources[src.family] = src
        self.projectors: dict[str, ProjectorSpec] = {}
        for s in (s for f in facs for s in f.projectors):
            if s.name in self.projectors:
                problems.append(f"projection déclarée deux fois : {s.name}")
            self.projectors[s.name] = s
        self.effects: dict[str, list[EffectSpec]] = defaultdict(list)
        for s in (s for f in facs for s in f.effects):
            # une ligne de file de sortie par (événement, propriétaire de l'effet) : deux effets d'une même
            # faculté sur un même type se fondent en un seul gestionnaire (sinon chaque ajout lèverait)
            if any(o.owner == s.owner for o in self.effects[s.type.name]):
                problems.append(f"{s.owner} déclare deux effets sur {s.type.name} : un seul gestionnaire par type")
            if s.lane not in (DELIVERY_LANE, CAPABILITY_LANE):
                problems.append(f"effet de {s.owner} sur {s.type.name} : file de sortie inconnue « {s.lane} »")
            if not callable(s.slots) and s.slots not in SLOT_KINDS:
                problems.append(f"effet de {s.owner} sur {s.type.name} : places inconnues « {s.slots} »")
            self.effects[s.type.name].append(s)
        self.capabilities: dict[str, CapabilitySpec] = {}
        for s in (s for f in facs for s in f.capabilities):
            if s.name in self.capabilities:
                problems.append(f"capacité déclarée deux fois : {s.name}")
            if not s.name.startswith(f"{s.owner}."):
                problems.append(f"capacité {s.name} hors de l'espace de {s.owner}")
            if s.slots not in SLOT_KINDS:
                problems.append(f"capacité {s.name} : places inconnues « {s.slots} »")
            self.capabilities[s.name] = s
        self._check_console(facs, problems)

        for p in self.proposers:
            for reason, (lo, hi) in p.reasons.items():
                if lo > hi:
                    problems.append(f"{p.owner} : plage de preuve inversée pour {reason}")
            for r in p.reads:
                if r not in self.providers:
                    problems.append(f"{p.owner} : une proposition lit un fait inconnu {r}")
        # atteignabilité des seuils
        for kind, threshold in self.arbitration.thresholds.items():
            proposers = [p for p in self.proposers if kind in p.kinds]
            if not proposers:
                continue
            best = sum(max((hi for (_, hi) in p.reasons.values()), default=0.0) for p in proposers)
            if best < threshold:
                problems.append(
                    f"seuil inatteignable pour {kind} : preuves maximales {best:.2f} < seuil {threshold:.2f}"
                )

        if problems:
            raise CompositionError(problems)

    # ── états ──
    # ── outils dynamiques ──
    def is_dynamic(self, name: str) -> bool:
        """Cet outil vient-il d'une source dynamique (et non du code) ?"""
        return name in self.tools and name not in self._static_tools

    def dynamic_owner(self, name: str) -> str | None:
        for owner, (tools, _bundles) in self._dynamic.items():
            if name in tools:
                return owner
        return None

    def set_dynamic(self, owner: str, tools: Iterable[ToolSpec], bundles: Mapping[str, str]) -> list[str]:
        """Remplace d'un bloc les outils dynamiques d'une faculté. Ce qui ne passe pas est écarté et dit (un nom
        déjà pris, hors de sa famille, mal formé) ; un outil du code n'est jamais remplacé."""
        problems: list[str] = []
        family = next((f for f, src in self.tool_sources.items() if src.owner == owner), None)
        if family is None:
            return [f"{owner} ne déclare aucune famille d'outils"]
        prefix = family + "."
        others = {n for o, (t, _b) in self._dynamic.items() if o != owner for n in t}
        kept: dict[str, ToolSpec] = {}
        for spec in tools:
            if spec.owner != owner:
                problems.append(f"outil {spec.name} : il appartient à {spec.owner}, pas à {owner}")
            elif not TOOL_NAME.fullmatch(spec.name):
                problems.append(f"outil {spec.name!r} : des lettres, chiffres, _ et -, 64 au plus")
            elif spec.name in self._static_tools or spec.name in others or spec.name in kept:
                problems.append(f"outil {spec.name} : ce nom est déjà pris")
            elif not spec.bundle.startswith(prefix):
                problems.append(f"outil {spec.name} : son lot {spec.bundle} n'est pas de la famille {family}")
            else:
                kept[spec.name] = spec
        described = {}
        for name, text in bundles.items():
            if not name.startswith(prefix):
                problems.append(f"lot {name} : hors de la famille {family}")
            else:
                described[name] = str(text)
        self._dynamic[owner] = (kept, described)
        merged_tools = dict(self._static_tools)
        merged_bundles = dict(self._static_bundles)
        for t, b in self._dynamic.values():
            merged_tools.update(t)
            merged_bundles.update(b)
        self.tools = merged_tools
        self.bundles = merged_bundles
        return problems

    def owners(self) -> list[str]:
        return sorted(self.faculties)

    def persisted_owners(self) -> list[str]:
        return [n for n in self.owners() if not self.faculties[n].volatile]

    def slice_adapter(self, owner: str) -> TypeAdapter[Any]:
        return _adapter(self.faculties[owner].state)

    def initial_root(self) -> Root:
        slices = {}
        for name, f in self.faculties.items():
            slices[name] = f.init(f.default_params())
        return Root(slices=FrozenDict(slices))

    # ── paramètres ──
    def params_of(self, owner: str, root: Root) -> Any:
        f = self.faculties[owner]
        if f.params is None:
            return None
        ks: KernelState = root.slices["kernel"]
        rec = ks.params.get(owner)
        if rec is None:
            return _default_params(f)
        try:
            return _decode_params(f.params, rec.data, f.retired_params)
        except ValueError:
            # des paramètres journalisés que le code d'aujourd'hui ne relit plus (un champ supprimé sans
            # ``retired_params``, une valeur retirée d'un choix, un type changé) : elle vit sur ses valeurs par
            # défaut, la santé le dit (``params_problem``) et la prochaine configuration réécrit des paramètres
            # valides — jamais un rejeu interrompu ni un démarrage impossible
            return _default_params(f)

    def params_problem(self, owner: str, root: Root) -> ValueError | None:
        """Pourquoi les paramètres journalisés de ``owner`` ne se relisent pas (``None`` s'ils se relisent, ou
        s'il n'y en a pas) : ``params_of`` retombe alors sur les valeurs par défaut."""
        f = self.faculties[owner]
        if f.params is None:
            return None
        ks: KernelState = root.slices["kernel"]
        rec = ks.params.get(owner)
        if rec is None:
            return None
        try:
            _decode_params(f.params, rec.data, f.retired_params)
        except ValueError as exc:
            return exc
        return None

    def tz_of(self, root: Root) -> ZoneInfo:
        params: KernelParams = self.params_of("kernel", root)
        return _zone(params.tz)

    def fact_spec(self, name: str) -> FactSpec:
        try:
            return self.providers[name]
        except KeyError:
            raise UnknownFact(name) from None

    # ── reconstruction ──
    def _check_console(self, facs: Sequence[Faculty[Any, Any]], problems: list[str]) -> None:
        """Ce que la console lit : types d'objets, onglets, actions, vitaux, séries."""
        self.subjects: dict[str, SubjectSpec] = {}
        for sub in (x for f in facs for x in f.subjects):
            if sub.kind in self.subjects:
                problems.append(f"type d'objet déclaré deux fois : {sub.kind} ({self.subjects[sub.kind].owner}, "
                                f"{sub.owner})")
            self.subjects[sub.kind] = sub
        tabs: set[tuple[str, str]] = set()
        for v in self.inspectors:
            if v.subject:
                if v.subject not in self.subjects:
                    problems.append(f"vue {v.owner}/{v.name} : type d'objet inconnu {v.subject}")
                if (v.subject, v.name) in tabs:
                    problems.append(f"onglet déclaré deux fois sur la fiche {v.subject} : {v.name}")
                tabs.add((v.subject, v.name))
            if v.badge is not None and not (v.section or v.subject):
                problems.append(f"vue {v.owner}/{v.name} : un badge sans place (ni section ni fiche)")
        self.actions: dict[str, ActionSpec] = {}
        for a in (x for f in facs for x in f.actions):
            if a.key in self.actions:
                problems.append(f"action déclarée deux fois : {a.key}")
            self.actions[a.key] = a
            for name in sorted(a.emits):
                t = self.events.get(name) if name in self.events else None
                if t is None:
                    problems.append(f"action {a.key} : émet un événement inconnu {name}")
                elif t.owner != a.owner:
                    problems.append(f"action {a.key} : émet {name}, qui appartient à {t.owner}")
            if a.subject and a.subject not in self.subjects:
                problems.append(f"action {a.key} : type d'objet inconnu {a.subject}")
        self.vitals: list[VitalSpec] = sorted((x for f in facs for x in f.vitals), key=lambda x: (x.order, x.key))
        #: les types de règles (ADR 0133), dans l'ordre où la page « Droits » les montre
        self.rights = sorted((x for f in facs for x in f.rights_specs), key=lambda x: (x.order, x.key))
        #: les tableaux de droits réglés (ADR 0134 : canaux, familles d'outils, outils en main), donnés par
        #: l'application (``vocab.rights.Rights``) ; ``None`` : les minimums vitaux seuls
        self.access_tables: Callable[[], Any] | None = None
        #: qui est proche d'elle, devant ce qu'elle vit (``fn(frame) -> fn(personne) -> bool``) : les lignes « tes
        #: proches » s'en servent ; donné par l'application, jamais nommé ici
        self.closeness: Callable[[Any], Callable[[str], bool]] | None = None
        if len({x.key for x in self.vitals}) != len(self.vitals):
            problems.append("vital déclaré deux fois")
        self.series: dict[str, SeriesSpec] = {}
        for sp in (x for f in facs for x in f.series_specs):
            if sp.key in self.series:
                problems.append(f"série déclarée deux fois : {sp.key}")
            self.series[sp.key] = sp

    def of_shapes(self, shapes: Iterable[type]) -> list[EventType[Any]]:
        """Les types d'événements connus dont la charge utile dérive de ces formes."""
        shapes = tuple(shapes)
        if not shapes:
            return []
        return [t for t in self.events.all() if issubclass(t.payload, shapes)]

    def read_closure(self, owners: Iterable[str]) -> set[str]:
        """Les propriétaires à rejouer pour reconstruire ``owners`` : eux, et
        ceux dont leurs réducteurs lisent des faits (transitivement)."""
        todo = list(owners)
        seen: set[str] = set()
        while todo:
            owner = todo.pop()
            if owner in seen:
                continue
            seen.add(owner)
            facts: set[str] = set()
            for spec in self.faculties[owner].reducers:
                facts |= spec.reads
            if self.feel is not None and self.feel.owner == owner:
                facts |= self.feel.reads
                for specs in self.appraisals.values():
                    for a in specs:
                        facts |= a.reads
            stack = list(facts)
            visited: set[str] = set()
            while stack:
                name = stack.pop()
                if name in visited or name not in self.providers:
                    continue
                visited.add(name)
                prov = self.providers[name]
                if prov.owner not in seen:
                    todo.append(prov.owner)
                stack.extend(prov.reads)
        seen.add("kernel")
        return seen

    def replay_types(self, closure: set[str]) -> set[str]:
        """Les types d'événements qui touchent ces propriétaires (réducteurs,
        et évaluations quand le receveur en fait partie)."""
        types = {name for name, specs in self.reducers_by_type.items() if any(s.owner in closure for s in specs)}
        if self.feel is not None and self.feel.owner in closure:
            types |= set(self.appraisals)
        return types

    def check_invariants(self, root: Root) -> list[str]:
        failures = []
        for inv in self.invariants:
            msg = inv.fn(self.params_of(inv.owner, root))
            if msg:
                failures.append(f"{inv.owner}.{inv.name} : {msg}")
        return failures


@lru_cache(maxsize=256)
def _decode_params_cached(model: type[BaseModel], data: str, retired: tuple[str, ...] = ()) -> BaseModel:
    """Des paramètres journalisés, relus par le modèle d'aujourd'hui : un paramètre que la faculté déclare retiré
    (``Faculty.retired_params``) est ignoré, jamais une raison de ne plus pouvoir rejouer ; toute autre clé
    inconnue reste une erreur."""
    return model.model_validate(drop_retired(json.loads(data), retired))


def drop_retired(raw: Any, retired: tuple[str, ...]) -> Any:
    if isinstance(raw, dict) and retired:
        return {k: v for k, v in raw.items() if k not in retired}
    return raw


def _decode_params(model: type[BaseModel], data: str, retired: tuple[str, ...] = ()) -> BaseModel:
    return _decode_params_cached(model, data, retired)


#: les types d'état dont l'adaptateur est gardé (un par tranche : quelques dizaines)
ADAPTERS_KEPT = 256


@lru_cache(maxsize=ADAPTERS_KEPT)
def _adapter(state: Any) -> TypeAdapter[Any]:
    """L'adaptateur d'un type d'état (instantanés, aller-retour du démarrage). Pydantic le compile (quelques
    millisecondes) : une fois par type, qui ne change pas, et non une fois par registre — chaque démarrage en compose
    un neuf."""
    return TypeAdapter(state)


@lru_cache(maxsize=64)
def _default_params(f: Faculty[Any, Any]) -> Any:
    return f.default_params()


@lru_cache(maxsize=16)
def _zone(name: str) -> ZoneInfo:
    """Le fuseau qu'elle vit ; un nom inconnu (un fuseau inventé, importé avant toute validation) ne met
    rien en panne : elle vit en UTC, et la santé le dit (« configuration lisible », ``zone_known``)."""
    if not zone_known(name):
        return ZoneInfo("UTC")
    return ZoneInfo(name)


@lru_cache(maxsize=16)
def zone_known(name: str) -> bool:
    """Ce nom désigne-t-il un fuseau que la machine connaît ?"""
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, TypeError, OSError):
        return False
    return True


def _find_cycle(graph: Mapping[str, Sequence[str]]) -> list[str] | None:
    WHITE, GREY, BLACK = 0, 1, 2
    color = dict.fromkeys(graph, WHITE)
    stack: list[str] = []

    def visit(n: str) -> list[str] | None:
        color[n] = GREY
        stack.append(n)
        for m in sorted(graph.get(n, ())):
            if color.get(m, WHITE) == GREY:
                return stack[stack.index(m):] + [m]
            if color.get(m, WHITE) == WHITE:
                found = visit(m)
                if found:
                    return found
        stack.pop()
        color[n] = BLACK
        return None

    for n in sorted(graph):
        if color[n] == WHITE:
            found = visit(n)
            if found:
                return found
    return None

