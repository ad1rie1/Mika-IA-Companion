"""Contrat de ``self`` : la persona (un document), le tempérament, l'estime,
le récit de soi, le journal de ses journées et ses rêves.

Le **journal** est écrit la nuit par sa voix, un par journée vécue (une
heure du matin appartient encore à la veille ; la journée commence une heure
avant son matin) ; une nuit coupée par une conversation le fait réécrire. Ce
qu'elle en raconterait à n'importe qui (``shareable``) est rendu d'après les
faits, sans modèle : rien d'inventé, personne d'autre (ADR 0053). Les
**rêves** naissent en sommeil paradoxal, deux par nuit au plus, de fragments
de ce qu'elle a vécu ; **au réveil** (``self.woke_with``) elle se souvient —
parfois — du plus vif, et ce que la nuit a apaisé se ressent à ce moment-là.
L'un et l'autre peuvent mêler d'autres personnes : ils portent ce qu'ils
concernent et leur sensibilité, et ne se montrent qu'à qui peut les entendre.

**L'estime** est aussi un sociomètre : un merci ou un compliment d'une amie la
relève un peu, une insulte qui la vise la blesse un peu (``self.touched``, un
jugement lu dans la forme du message, enregistré). Des **excuses** sincères
(lues dans la forme, une fois par jour et par personne, et seulement quand il
y a quelque chose à pardonner) adoucissent ce que ses mots lui avaient fait —
et ce que la relation en garde (``affect`` les lit).

**Qui elle est** s'écrit une fois, en prose : son portrait (``portrait``), lu
partout — sa vie, ses goûts, ses avis, ce qui la définit ; ce qui est vrai
d'elle (``facts``) l'ancre contre l'invention ; ses centres d'intérêt
(``interests``) font vivre ses explorations et ses flux (ADR 0138). Ce qu'elle
ressent et fait de ses émotions, c'est son tempérament qui le dit, jamais un
texte. Ses façons de dire bonjour (``greetings``) donnent le ton d'une
salutation, sans jamais être recopiées ; ses exemples (``samples``) montrent sa
voix en chat. **Sa nature** (``nature``) dit ce qu'elle est : une IA qui le
sait (la persona livrée), ou une personne incarnée, dont rien ne parle d'IA
(ADR 0070). **Son nom** est celui de la persona, partout : aucun prompt ne
l'écrit en dur (``name_of``).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from mika.kernel.clock import DAY
from mika.kernel.codec import digest
from mika.kernel.events import Content, Payload, VoiceProvenance, event_type
from mika.kernel.facts import FactFamily, FactKey
from mika.kernel.forms import Knob
from mika.kernel.frame import Audience
from mika.kernel.language import either
from mika.vocab import reading
from mika.vocab.lineage import Lineage, Requirement, admits, known_to, requirement, subjects
from mika.vocab.privacy import Sensitivity
from mika.vocab.temperament import Temperament

OWNER = "self"


def _lines(label: str, help: str, order: int, group: str = "Portrait") -> Knob:
    return Knob(label=label, help=help + " Une phrase par ligne.", group=group, advanced=False, order=order)


#: Le nom d'une persona qui n'en dit pas : celui de la persona livrée (``persona/mika.yaml``). Le seul endroit du
#: code où il s'écrit — partout ailleurs, son nom vient de sa persona (``name_of``, ADR 0070).
DEFAULT_NAME = "Mika"

#: Sa nature : une IA qui le sait (la persona livrée), ou une personne incarnée — rien ne lui parle alors d'IA.
AI, EMBODIED = "ia", "incarnee"
Nature = Literal["ia", "incarnee"]


class PersonaDoc(BaseModel):
    """Le personnage, rédigé. Chaque liste est une suite de phrases."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: Annotated[str, Knob(label="Nom", help="Comme elle se présente.", group="Identité", advanced=False,
                              order=10)] = DEFAULT_NAME
    nature: Annotated[Nature, Knob(
        label="Nature", group="Identité", advanced=False, order=15,
        choices=((AI, "une IA qui le sait"), (EMBODIED, "une personne (incarnée)")),
        help="Une IA qui le sait (si on le lui demande sincèrement, elle ne le cache pas), ou une personne incarnée : "
             "rien de ce qu'on lui dit d'elle-même ne parle alors d'IA. Sa vie, ses goûts et ce qui est vrai d'elle "
             "(ci-dessous) doivent aller avec.")] = AI
    description: Annotated[str, Knob(
        label="Description", group="Identité", widget="textarea", advanced=False, order=20,
        help="Qui elle est, en une phrase ou deux : ce qu'elle lit d'elle dans ses prompts courts (murmurer, "
             "travailler), et sa présentation dans la console.")] = ""
    portrait: Annotated[str, Knob(
        label="Portrait", group="Portrait", widget="textarea", advanced=False, order=25,
        help="Qui elle est, écrit comme on décrit quelqu'un : en prose, à la deuxième personne (« Tu es… »), avec sa "
             "vie, ses goûts, ses avis, ce qui l'agace. Le seul texte qui la décrit : elle le lit quand elle parle à "
             "quelqu'un, la nuit (son journal, ses rêves) et quand elle se raconte ; ses prompts courts (murmurer, "
             "travailler) lisent sa description. Ce qu'elle ressent et montre, c'est son tempérament qui le dit : ne "
             "l'écris pas ici, il l'emporterait sur les curseurs.")] = ""
    reference_thread: Annotated[str, Knob(
        label="Fil de référence (registre)", group="Sa parole", widget="textarea", advanced=False, order=45,
        help="Un vrai fil de SMS entre deux personnes, tel qu'on voudrait qu'elle écrive : la longueur des messages, "
             "leur rythme, ce qu'on y dit et ce qu'on tait. Seule la seconde passe le lit (rôle « polish », une "
             "autrice qui écrit la suite du fil à partir de son premier jet) : il donne la façon d'écrire, jamais "
             "les sujets. Vide : l'autrice écrit sans référence.")] = ""
    language: Annotated[str, Knob(label="Langue", help="Celle dans laquelle elle parle et écrit.",
                                  group="Identité", advanced=False, order=30)] = either("français", "English")
    facts: Annotated[tuple[str, ...], _lines(
        "Ce qui est vrai d'elle", "Ce que rien d'autre ne dit et qu'elle ne doit ni esquiver ni inventer : son "
        "corps, son âge, comment elle parle d'elle (le tutoiement, le féminin), ce qu'elle ne fait pas. À la "
        "deuxième personne, comme le portrait (« Tu ne manges pas… »).", 30)] = ()
    interests: Annotated[tuple[str, ...], _lines(
        "Centres d'intérêt", "Ce qui la passionne. Un sujet court d'abord, puis « — » et le détail (« Le dessin — "
        "illustration, aquarelle ») : le sujet seul titre ses explorations, et leurs mots décident des titres de ses "
        "flux qui la touchent.", 35)] = ()
    greetings: Annotated[tuple[str, ...], _lines(
        "Salutations", "Des exemples de ses bonjours : seuls leurs premiers mots (« hey », « yooo ») lui sont montrés "
        "quand elle salue quelqu'un qu'elle connaît — jamais la phrase, qu'un modèle recopiait.", 110,
        "Sa parole")] = ()
    samples: Annotated[tuple[str, ...], _lines(
        "Exemples en conversation", "Quelques échanges qui montrent sa voix en chat (« ce qu'on lui dit » → « ce qu'elle "
        "répond ») : montrés pour le ton et le registre quand elle parle à quelqu'un, jamais une phrase à recopier, "
        "et jamais dans un mail ni un texte à envoyer.", 105, "Sa parole")] = ()
    timezone: Annotated[str, Knob(label="Fuseau horaire", help="Celui qu'elle vit (nom IANA : Europe/Paris, "
                                                              "America/Montreal…).", group="Identité",
                                  advanced=False, order=35)] = "Europe/Paris"
    temperament: Annotated[Temperament, Knob(label="Tempérament", advanced=False, order=200)] = \
        Field(default_factory=Temperament)

    @field_validator("timezone", mode="before")
    @classmethod
    def _known_zone(cls, value: Any) -> Any:
        """Un fuseau inconnu est refusé ici, à l'entrée : accepté, il mettait en
        panne toute lecture de l'heure (la console, la conversation)."""
        if not isinstance(value, str):
            return value
        name = value.strip()
        if not valid_zone(name):
            raise ValueError(f"fuseau horaire inconnu : « {name[:60]} » (un nom IANA : Europe/Paris, "
                             "America/Montreal…)")
        return name

    @model_validator(mode="after")
    def _embodied_has_a_name(self) -> PersonaDoc:
        """Une persona incarnée a un nom : vide, ``name_of`` lui rendrait celui de la persona livrée, et elle
        s'entendrait appeler « Mika ». (Seulement pour ``incarnee``, un champ neuf : un journal d'avant, où un nom
        vide aurait pu passer par fichier, se relit toujours.)"""
        if self.nature == EMBODIED and not self.name.strip():
            raise ValueError("une persona incarnée a un nom (« name ») : c'est elle, pas la persona livrée")
        return self


def name_of(doc: PersonaDoc) -> str:
    """Comment elle s'appelle : le nom de sa persona (blancs repliés) — celui de la persona livrée s'il est vide."""
    return " ".join(doc.name.split()) or DEFAULT_NAME


#: La place de son nom dans un libellé écrit d'avance (le titre d'un onglet de la console : « L'agenda de {nom} ») :
#: ``named`` l'y pose, lu dans sa persona en vigueur — un libellé ne l'écrit jamais en dur (ADR 0070).
NAME_SLOT = "{nom}"


def named(text: str, doc: PersonaDoc) -> str:
    """Ce libellé, son nom à la place de ``NAME_SLOT`` ; tel quel s'il ne la porte pas."""
    return text.replace(NAME_SLOT, name_of(doc)) if NAME_SLOT in text else text


#: Le fuseau d'une persona dont le fuseau journalisé ne se lit pas (journal d'avant la validation).
DEFAULT_ZONE = "Europe/Paris"


def valid_zone(name: str) -> bool:
    if not name:
        return False
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return False
    return True


def _zone_repaired(raw: dict[str, Any]) -> dict[str, Any]:
    """v1 → v2 : une persona journalisée avant la validation du fuseau garde
    tout, sauf un fuseau illisible, ramené au défaut (le rejeu ne casse pas)."""
    raw = dict(raw)
    persona = raw.get("persona")
    if isinstance(persona, dict) and "timezone" in persona:
        zone = persona["timezone"]
        name = zone.strip() if isinstance(zone, str) else ""
        raw["persona"] = {**persona, "timezone": name if valid_zone(name) else DEFAULT_ZONE}
    return raw


#: les champs que la persona n'a plus (ADR 0138) : chacun redisait un curseur du tempérament, le portrait, la consigne
#: de style ou une autrice
_GONE = ("tone", "traits", "quirks", "vulnerabilities", "values", "speech", "life", "tastes")


def _gone_dropped(raw: dict[str, Any]) -> dict[str, Any]:
    """v2 → v3 : une persona journalisée avec les champs d'avant se relit sans eux (le rejeu ne casse pas)."""
    raw = dict(raw)
    persona = raw.get("persona")
    if isinstance(persona, dict):
        raw["persona"] = {k: v for k, v in persona.items() if k not in _GONE}
    return raw


class PersonaRevised(Payload):
    persona: PersonaDoc


def character_basis(doc: PersonaDoc) -> str:
    """L'empreinte de ce dont son caractère s'écrit : son tempérament (curseurs, choix, précisions), son portrait, son
    nom et sa langue (ADR 0152). Le caractère écrit la porte, et ne vaut que pour elle."""
    return digest({"temperament": doc.temperament.model_dump(mode="json"), "portrait": doc.portrait.strip(),
                   "name": name_of(doc), "language": doc.language})


class CharacterWritten(Payload):
    """Son caractère, écrit par le modèle d'après sa matrice et à côté de son portrait (ADR 0139, 0152) : six à huit
    phrases qui disent ce que ses traits font ensemble. Du texte sur elle, comme son portrait, personne d'autre n'y
    est : pas un ``Content``. Il ne vaut que pour la persona dont il porte l'empreinte (``character_basis``)."""

    text: str
    basis: str
    voice: VoiceProvenance


class Narrated(Payload):
    """Son récit d'elle-même (« Je suis quelqu'un qui… »), écrit par sa voix."""

    text: Content
    voice: VoiceProvenance
    souvenirs: int = 0  # combien de souvenirs elle avait en l'écrivant
    protected_revisions: bool = False  # récit écrit après la mise à l’écart des anciennes révisions sans contexte
    #: les personnes à travers qui elle a vécu ce qu'il reprend (sans les nommer) : l'oubli l'atteint
    about: tuple[str, ...] = ()
    #: les souvenirs qu'elle a relus pour l'écrire : l'un devenu secret, remplacé, il se réécrit (ADR 0082)
    sources: tuple[int, ...] = ()
    #: ce qu'elle savait d'elle et ses centres d'intérêt (clé, niveau) en l'écrivant : changés, il se réécrit (ADR 0090)
    knows: tuple[str, ...] = ()
    interests: tuple[tuple[str, str], ...] = ()


class Motivation(Payload):
    """Les deux versants d'une même envie, estimés ensemble par sa voix."""

    need: Literal["social", "expression"]
    pull: float = Field(ge=0, le=1, allow_inf_nan=False)
    restraint: float = Field(ge=0, le=1, allow_inf_nan=False)
    days: int = Field(ge=1, le=42)
    sources: tuple[int, ...] = Field(min_length=1, max_length=6)


class Maturation(Payload):
    """Dernier bilan relu et budget en vigueur. Le motif reste dans le contenu effaçable du récit."""

    aspiration: int = Field(gt=0)
    assessment: int = Field(gt=0)
    budget: int = Field(ge=0)


class Aspiration(Payload):
    """Le fil d'une aspiration, sans ses mots ni ceux de son travail privé (ADR 0417)."""

    revisits: int = Field(ge=0)
    day: int = Field(gt=0)
    days: int = Field(ge=1, le=90)
    sources: tuple[int, ...] = Field(max_length=6)
    drop: bool = False
    encounter: int = Field(default=0, ge=0)  # clôture d'une exploration ou d'un objectif autonome
    discovery: Maturation | None = None  # bilan qui a inspiré une autre aspiration (ADR 0448)
    perspective: int = Field(default=0, ge=0)  # regard daté ayant rapproché plusieurs moments
    parents: tuple[int, ...] = ()  # deux versions distinctes, sans les confondre avec une reprise
    project_review: int = Field(default=0, ge=0)
    continuation: int = Field(default=0, ge=0)  # bilan dont la question ouverte a retrouvé une occasion
    utterance: int = Field(default=0, ge=0)  # initiative remise, jamais une preuve de réalisation

    @model_validator(mode="after")
    def _grounded(self):
        if self.perspective and not self.discovery:
            raise ValueError("un regard ne suffit pas à fonder une découverte")
        if self.encounter and self.discovery:
            raise ValueError("un seul bilan peut être à l’origine du fil")
        if self.discovery or self.encounter:
            if (self.revisits or self.parents or self.drop or self.sources or self.utterance
                    or self.continuation or self.project_review):
                raise ValueError("une découverte ouvre son propre fil à partir d’un seul bilan")
            return self
        if self.continuation and (not self.revisits or self.parents or self.drop or self.utterance or self.project_review):
            raise ValueError("une question reprise appartient à une seule aspiration")
        if self.project_review:
            if not self.revisits or self.parents or self.drop:
                raise ValueError("un bilan de projet ne peut que nuancer son propre fil")
        elif self.parents:
            if (len(self.parents) != 2 or len(set(self.parents)) != 2 or min(self.parents) <= 0
                    or self.revisits or self.drop):
                raise ValueError("un rapprochement crée un fil à partir de deux autres")
        elif not self.sources:
            raise ValueError("une aspiration ordinaire s’ancre dans un souvenir")
        return self


class Transfer(Payload):
    """Les deux versions, leurs derniers bilans et la limite en vigueur au moment du choix."""

    donor: int
    recipient: int
    assessments: tuple[int, int]
    budget: int = Field(gt=0)
    recall: bool = False  # essai cédé à une ancienne question pendant son dernier horizon


class LookedBack(Payload):
    """Son regard à une date donnée. Une relecture sans conclusion retire la précédente (ADR 0446)."""

    keeper: str
    through: int
    lineage: Lineage
    citations: tuple[tuple[int, int], ...]  # souvenirs ou bilans et dates, dans l'ordre
    results: tuple[int, ...] = ()  # tous les bilans consultés, même non cités
    about: tuple[str, ...] = ()  # personnes des essais, en plus de la propriétaire
    past: Content | None
    present: Content | None
    influence: Content | None
    wish: Content | None
    affinity: Content | None = None  # hypothèse privée de l’atelier, distincte du portrait
    affinity_sources: tuple[int, ...] = ()
    archived: tuple[int, ...] = Field(default=(), max_length=4)  # bilans effectivement ajoutés à la relecture
    # None désigne les anciens journaux à affinité unique. Zéro conserve les autres intuitions.
    retired: int | None = Field(default=None, ge=0)
    counterexample: int = 0
    revision_voice: VoiceProvenance | None = None
    style: Content | None = None  # geste observé sur les deux mêmes réalisations
    voice: VoiceProvenance


def own_circle(keeper: str) -> Requirement:
    """Réserver son récit au cercle intime sans attribuer le bilan à une parole humaine."""
    return requirement(None, (keeper,), int(Sensitivity.PERSONAL))


class InnerNarrated(Payload):
    """Son récit intime (ADR 0391) : qui elle devient, écrit à partir de tout ce qu'elle a vécu avec la personne qui
    compte le plus pour elle — et, de ce qu'elle a vécu avec d'autres, seulement ce que ça lui a fait. Il ne se redit
    qu'à qui sait déjà tout ce qu'il reprend (``lineage``)."""

    text: Content
    voice: VoiceProvenance
    #: à qui il peut se dire : cette personne sait déjà tout ce qu'il reprend
    keeper: str = ""
    souvenirs: int = 0  # combien de souvenirs elle avait en l'écrivant
    #: les personnes de ses sources et celles à travers qui elle a vécu quelque chose : l'oubli l'atteint
    about: tuple[str, ...] = ()
    lineage: Lineage = Field(default_factory=Lineage)
    #: les souvenirs dont il est fait : l'un remplacé ou démenti, il se réécrit (ADR 0082)
    sources: tuple[int, ...] = ()
    moments: tuple[tuple[int, int], ...] = ()  # souvenirs de première main et dates de mémorisation
    #: ses notes sur elle qu'elle a relues en l'écrivant : sans ``self.reconsidered`` à côté, rien n'y a changé
    reviewed: tuple[int, ...] = ()
    #: Une interrogation à reprendre au prochain récit, liée à des souvenirs montrés (ADR 0408).
    reflection: Content | None = None
    reflection_sources: tuple[int, ...] = ()
    #: Une hypothèse sur sa façon de réagir, à éprouver devant la même personne (ADR 0413).
    trial: Content | None = None
    observations: tuple[tuple[int, int], ...] = ()  # souvenir, date du retour
    trial_reactions: tuple[int, ...] = ()  # messages exacts, dans l'ordre des observations
    trial_shift: float = Field(default=0.0, ge=-1, le=1, allow_inf_nan=False)
    keep_trials: tuple[int, ...] | None = None  # essais antérieurs gardés avec leurs droits (None avant 0415)
    feedback_through: int | None = None  # dernière inscription visible à la préparation du récit
    pending_feedback: tuple[int, ...] = ()  # inscriptions encore à examiner
    view_seen: int = Field(default=0, ge=0)  # souhait réellement présenté à l’atelier
    encounters_seen: tuple[int, ...] = Field(default=(), max_length=12)
    #: Les comptes rendus effectivement relus, hors titres déjà proposés à l’atelier.
    personal_reports: tuple[int, ...] = Field(default=(), max_length=3)
    comparisons_seen: tuple[int, ...] = ()  # impressions réellement présentées au récit intime
    offered_readings: tuple[tuple[int, int, int, int], ...] = ()  # aspiration, séance, lecture, document
    selected_reading: tuple[int, int] | None = None  # aspiration, lecture
    transfer: Transfer | None = None  # son motif privé est dans support
    maturation: Maturation | None = None
    support: Content | None = None  # motif d’une aspiration ou attente avant une lecture
    motivation: Motivation | None = None
    feeling: Content | None = None
    aspiration: Aspiration | None = None
    aim: Content | None = None
    sketch: Content | None = None
    opening: Content | None = None
    question: Content | None = None
    delay: int = Field(default=1, ge=1, le=90)
    knows: tuple[str, ...] = ()
    interests: tuple[tuple[str, str], ...] = ()

    @model_validator(mode="after")
    def _inherited_subjects(self):
        about = tuple(sorted({*self.about, *subjects(self.lineage)}))
        if about != self.about:
            object.__setattr__(self, "about", about)
        return self


class ActivityDecision(Payload):
    """Les versions réellement proposées et le temps laissé aux autres. Aucun texte des pistes."""
    options: tuple[int, ...] = Field(min_length=1, max_length=3)
    minutes: int = Field(ge=1, le=90 * 24 * 60)
    voice: VoiceProvenance


class ExperimentStarted(Payload):
    """Réservation du budget avant la réalisation, sans attribuer de résultat à Mika."""

    aspiration: int
    question_ref: str
    resume: int = 0  # second appel, après une exploration, dans le budget réservé
    decision: ActivityDecision | None = None


class WorkRecalled(Payload):
    """Le bilan retenu avant un essai privé. Aucun mot du rapprochement ne devient un fait."""

    aspiration: int
    attempt: int
    source: int
    voice: VoiceProvenance


class ObjectiveWithheld(Payload):
    """Le contrôle a arrêté la transmission. Aucun texte de la proposition ne quitte l’appel."""

    aspiration: int
    question_ref: str
    attempt: int


class WorkshopChoice(Payload):
    """Référence du regard effectivement présenté avant ce choix, sans présumer de son effet."""

    affinity_seen: int = 0


class ExperimentDeferred(WorkshopChoice):
    """Choix explicite de laisser la question de côté. Aucun résultat n’en découle."""

    aspiration: int
    question_ref: str
    attempt: int
    voice: VoiceProvenance
    hypothesis: Content | None = None
    limitation: Content | None = None
    about: tuple[str, ...] = ()  # les anciens reports ne contenaient aucun texte


class Inquired(WorkshopChoice):
    """Le sujet déjà public est désigné par sa clé. Seul l’atelier connaît la raison du choix."""

    aspiration: int
    question_ref: str
    attempt: int
    topic: int
    expectation: Content
    voice: VoiceProvenance
    about: tuple[str, ...]
    days: int = Field(ge=1, le=90)
    project_trial: bool = False
    objective: Content | None = None  # proposition autonome, jamais le motif privé


class ExperimentResult(WorkshopChoice):
    """La version de travail, les deux appels et ce que Mika décide de poursuivre en privé."""

    aspiration: int
    question_ref: str
    attempt: int
    author: VoiceProvenance
    voice: VoiceProvenance
    finding: Content | None = None  # une impasse peut motiver un choix sans découverte
    assessment: Content | None = None  # absent des anciens essais
    anchors: tuple[int, ...] = ()  # sources personnelles vérifiées à l’atelier depuis 0447
    hypothesis: Content | None = None
    observation: Content | None = None  # constat de Mika sur les pièces citées
    limitation: Content | None = None
    question: Content | None = None
    delay: int = Field(default=1, ge=1, le=90)
    drop: bool = False
    #: Une conclusion vérifiée peut survivre au renoncement depuis 0457, sans réinterpréter un ancien arrêt.
    reviewed_end: bool = False
    about: tuple[str, ...]


Retention = Literal["", "a", "b", "aucune"]


Medium = Literal["writing", "drawing", "calculation"]
DrawingChange = Literal["", "geometry", "color"]


class Compared(ExperimentResult):
    """Deux productions privées et la relecture qui les confronte (ADR 0426)."""

    # En cas de reprise, A est une référence de ce fil, jamais une copie du texte (ADR 0436).
    first: Content | None = None
    original_ref: str = ""
    keep: Retention = ""
    second: Content
    passages: tuple[tuple[int, int], tuple[int, int]]
    medium: Medium = "writing"
    drawing_change: DrawingChange = ""
    # En cas de calcul ou dessin, les passages désignent les sorties, jamais le code.
    first_program: Content | None = None
    second_program: Content | None = None


class Studied(ExperimentResult):
    """L'attente formulée avant de relire un passage local. Aucun double de l'article (ADR 0428)."""

    expectation: Content | None = None  # déjà conservée par l’enquête si elle en revient
    inquiry: int = 0
    reading: int
    document: int
    passage: tuple[int, int]


PROJECT_FILES = 3  # extraits de fichiers au plus par bilan


class ProjectReviewed(ExperimentResult):
    """Le bilan personnel d'un seul objectif ponctuel, sans recopier son compte rendu."""

    inquiry: int
    goal: int
    project: int
    objective: int
    closing: int
    status: str
    passage: tuple[int, int]
    artifact: int = Field(default=0, ge=0, le=PROJECT_FILES)  # 0 pour le compte rendu, sinon le fichier présenté
    files_seen: int = Field(default=0, ge=0, le=PROJECT_FILES)
    memories_seen: tuple[int, ...] = ()


class Reconsidered(Payload):
    """Elle revient sur ce qu'elle pensait d'elle, à cause de ce qu'elle a vécu (ADR 0391). Sa mémoire en fait une
    note qui remplace l'ancienne (``memory.believed``, ``reconsiders``)."""

    item: int
    #: ce qu'elle en pense maintenant, sans nommer personne
    text: Content
    voice: VoiceProvenance
    #: les souvenirs qui l'ont fait changer
    because: tuple[int, ...] = ()
    #: Les sources montrées, y compris celles qu’elle n’a pas citées. Vide avant la protection des révisions.
    context: tuple[int, ...] = ()
    #: l'ancienne note reste vraie : celle-ci la précise
    refines: bool = False
    sensitivity: int = 0
    secret: bool = False
    #: qui sait déjà ce qui l'a fait changer (personne : ça peut se dire à tous)
    told_by: tuple[str, ...] = ()
    #: les personnes de ces souvenirs : l'oubli l'atteint
    about: tuple[str, ...] = ()


class Journaled(Payload):
    day: str  # AAAA-MM-JJ : la journée vécue
    text: Content
    voice: VoiceProvenance
    about: tuple[str, ...] = ()
    dominant: str = ""
    messages: int = 0
    #: ce qu'elle raconterait de sa journée à n'importe qui : sa vie à elle, où personne d'autre n'apparaît —
    #: rendu d'après les faits qu'elle a le droit de dire, sans modèle (ADR 0053 ; avant : écrit par sa voix d'après
    #: des notes maigres, qu'elle comblait) ; ``None`` : un journal d'avant, qui ne se montre qu'à qui en est le seul
    #: concerné
    shareable: Content | None = None
    #: ce qu'elle a relu pour l'écrire (souvenirs, promesses, pensées, ce qu'on lui a dit) et devant qui ses sources
    #: permettent d'en montrer la version intime ; ``None`` : un journal d'avant, l'ancienne règle
    lineage: Lineage | None = None

    @model_validator(mode="after")
    def _inherited_subjects(self):
        about = tuple(sorted({*self.about, *subjects(self.lineage)}))
        if self.lineage is not None and about != self.about:
            object.__setattr__(self, "about", about)
        return self


class Dreamt(Payload):
    night: str  # la journée vécue avant cette nuit
    text: Content
    voice: VoiceProvenance
    kind: str  # l'une des DREAM_KINDS
    vividness: float
    emotion: str = ""
    about: tuple[str, ...] = ()
    sensitivity: int = 1
    sources: tuple[int, ...] = ()
    #: les moments dont il est fait : ses souvenirs, sa pensée, et les messages d'où ils viennent — elle ne les rêve
    #: pas deux fois de suite (ADR 0390) ; vide : un rêve d'avant, dont on ne sait que les souvenirs
    moments: tuple[int, ...] = ()
    #: devant qui ses sources (les souvenirs et les pensées rêvés) permettent de le raconter ; ``None`` : un rêve
    #: d'avant, la règle de ses personnes
    lineage: Lineage | None = None

    @model_validator(mode="after")
    def _inherited_subjects(self):
        # le secret que Bob a confié sur Sam ne fait pas un rêve « sur Sam » seul : Bob y est aussi
        about = tuple(sorted({*self.about, *subjects(self.lineage)}))
        if self.lineage is not None and about != self.about:
            object.__setattr__(self, "about", about)
        return self


class WokeWith(Payload):
    """Ce qu'elle emporte de sa nuit au réveil : le rêve le plus vif — dont elle
    se souvient, ou pas (un tirage enregistré) — et les pensées que la nuit a
    apaisées. Ce que ça lui fait se pose à cet instant, pas en pleine nuit."""

    night: str  # la journée vécue avant cette nuit
    woke_at: int
    dream: int = 0  # le n° du rêve le plus vif (0 : aucun rêve)
    kind: str = ""
    emotion: str = ""
    vividness: float = 0.0
    #: elle s'en souvient : il lui reviendra dans la matinée
    remembered: bool = False
    #: les pensées que la digestion de la nuit a apaisées
    eased: int = 0


class Touched(Payload):
    """Ce qu'un message dit d'elle et qui touche son estime : un merci, un compliment, une insulte qui la vise, une
    déception (ADR 0107), des excuses. Le geste que le modèle qui lui a répondu a lu (``vocab.reading``, ADR 0093),
    enregistré : le rejeu retombe sur la même estime."""

    person: str
    handle: str
    message: int
    kind: str  # THANKED | COMPLIMENTED | INSULTED | APOLOGIZED | DISAPPOINTED


class InterestBorn(Payload):
    """Un intérêt vécu est né (ADR 0089) : la nuit, elle a vu revenir un sujet dans ce qu'elle a lu, exploré, dans
    ce dont on lui a parlé, sur plusieurs jours. ``label`` : le sujet, dit par elle, dicible à tous et sans nommer
    personne ; ``detail`` : ce qu'il est pour elle ; ``about`` : de qui viennent les pistes (l'oubli d'une personne
    l'efface) ; ``evidence`` : les pistes qui l'ont fait naître."""

    night: str
    label: Content
    detail: Content | None = None
    about: tuple[str, ...] = ()
    evidence: tuple[int, ...] = ()


class Reflected(Payload):
    """Sa réflexion de la nuit sur ce qui la passionne (ADR 0089) : les pistes relues jusqu'à ``upto``, celles qui
    nourrissent un intérêt qu'elle a déjà (``attached`` : piste, clé d'intérêt)."""

    night: str
    upto: int = 0
    attached: tuple[tuple[int, str], ...] = ()
    call_id: str = ""
    model: str = ""


NIGHTMARE, PLEASANT, MUNDANE = "nightmare", "pleasant", "mundane"
#: Un rêve triste, sans peur : ce qui pèse sans menacer.
MELANCHOLIC = "melancholic"
#: Deux humeurs contraires à la fois.
MIXED = "mixed"
#: La sorte d'un rêve : ce qu'il lui laisse au réveil, jamais sa forme — tous sont étranges (ADR 0390).
DREAM_KINDS = (NIGHTMARE, PLEASANT, MELANCHOLIC, MIXED, MUNDANE)
#: Un rêve d'avant l'ADR 0390, « étrange » : la console le dit encore, plus aucun ne l'est.
ASSOCIATIVE = "associative"
#: ce qu'une personne fait envers elle, tel que le modèle qui lui répond le lit (``vocab.reading``, ADR 0093) ;
#: des excuses comptent une fois par jour et par personne, quand il y a de quoi pardonner
THANKED, COMPLIMENTED, INSULTED, APOLOGIZED = reading.THANKED, reading.COMPLIMENTED, reading.INSULTED, \
    reading.APOLOGIZED
DISAPPOINTED = reading.DISAPPOINTED

PERSONA_REVISED = event_type("self.persona_revised", OWNER, PersonaRevised, public=True, version=3,
                             upcasters={1: _zone_repaired, 2: _gone_dropped})
CHARACTER_WRITTEN = event_type("self.character_written", OWNER, CharacterWritten, public=True)
JOURNALED = event_type("self.journaled", OWNER, Journaled, public=True, content=("text", "shareable"),
                       subjects=("about",),
                       authored=True)
DREAMT = event_type("self.dreamt", OWNER, Dreamt, public=True, content=("text",), subjects=("about",),
                    authored=True)
NARRATED = event_type("self.narrated", OWNER, Narrated, public=True, content=("text",), subjects=("about",),
                      authored=True)
LOOKED_BACK = event_type("self.looked_back", OWNER, LookedBack, content=("past", "present", "influence", "wish", "affinity", "style"),
                         subjects=("keeper", "about"), authored=True)
INNER_NARRATED = event_type("self.inner_narrated", OWNER, InnerNarrated, public=True,
                            content=("text", "reflection", "trial", "feeling", "aim", "sketch", "opening", "question", "support"),
                            subjects=("about",), authored=True)
EXPERIMENT_STARTED = event_type("self.experiment_started", OWNER, ExperimentStarted)
WORKSHOP_PAUSED = event_type("self.workshop_paused", OWNER, ActivityDecision, authored=True)
WORK_RECALLED = event_type("self.work_recalled", OWNER, WorkRecalled, authored=True)
OBJECTIVE_WITHHELD = event_type("self.objective_withheld", OWNER, ObjectiveWithheld)
EXPERIMENT_DEFERRED = event_type("self.experiment_deferred", OWNER, ExperimentDeferred,
                                 content=("hypothesis", "limitation"), subjects=("about",), authored=True)
_REVIEW = ("finding", "assessment", "question", "hypothesis", "observation", "limitation")
COMPARED = event_type("self.compared", OWNER, Compared, public=True,
                      content=("first", "second", "first_program", "second_program", *_REVIEW), subjects=("about",), authored=True)
INQUIRED = event_type("self.inquired", OWNER, Inquired, public=True,
                      content=("expectation", "objective"), subjects=("about",), authored=True)
STUDIED = event_type("self.studied", OWNER, Studied, public=True,
                     content=("expectation", *_REVIEW), subjects=("about",), authored=True)
PROJECT_REVIEWED = event_type("self.project_reviewed", OWNER, ProjectReviewed, public=True,
                              content=_REVIEW, subjects=("about",), authored=True)
RECONSIDERED = event_type("self.reconsidered", OWNER, Reconsidered, public=True, content=("text",),
                          subjects=("about", "told_by"), authored=True)
WOKE_WITH = event_type("self.woke_with", OWNER, WokeWith, public=True)
TOUCHED = event_type("self.touched", OWNER, Touched, public=True, subjects=("person",))
INTEREST_BORN = event_type("self.interest_born", OWNER, InterestBorn, public=True, content=("label", "detail"),
                           subjects=("about",))
REFLECTED = event_type("self.reflected", OWNER, Reflected, public=True)

PERSONA = FactKey("self.persona", type=PersonaDoc)
#: son caractère écrit par le modèle pour le tempérament courant (ADR 0139) ; « » tant qu'il ne l'est pas — rien
#: ne le remplace : sa persona ne dit alors rien de son caractère
CHARACTER = FactKey("self.character", type=str)
#: sa persona rendue, à une profondeur (``full`` : son portrait, ses intérêts, ce qui est vrai d'elle ; ``compact`` :
#: sa description et ce qui est vrai d'elle — toutes deux avec son caractère, sa langue, sa nature et la règle de sa
#: vie) : ce que lit un appel qui écrit pour elle ou sur elle hors d'une conversation (ADR 0152)
PORTRAYED = FactFamily("self.portrayed", arg=str, type=str)


def _private(lineage: Lineage, person: str, audience: Audience, resolve: Callable[[str], str],
             presumed: Callable[[str], str]) -> bool:
    return (audience.private_ok and not audience.public and not audience.room and audience.person == person
            and audience.level >= Sensitivity.PERSONAL
            and known_to(lineage, subjects(lineage), person, resolve=resolve)
            and admits(lineage, person, audience, resolve=resolve, presumed=presumed).ok)


@dataclass(frozen=True, slots=True)
class SelfView:
    revision: int
    at: int
    past: str
    present: str
    influence: str
    wish: str
    citations: tuple[tuple[int, int], ...]
    lineage: Lineage
    anchors: tuple[int, ...]
    results: tuple[tuple[int, str], ...]
    about: tuple[str, ...]

    reports: tuple[int, ...] = ()

    def allowed(self, person: str, audience: Audience, resolve: Callable[[str], str],
                presumed: Callable[[str], str]) -> bool:
        return (len(self.citations) >= 2 and self.grounded(person)
                and all(i in self.anchors or i in dict(self.results) for i, _ in self.citations)
                and _private(self.lineage, person, audience, resolve, presumed))

    def grounded(self, person: str) -> bool:
        return (bool(self.anchors or self.results and own_circle(person) in self.lineage.requirements)
                and set(self.anchors) <= set(self.lineage.sources))


SELF_VIEW = FactFamily("self.view_for", arg=str, type=object, time_varying=True)
AFFINITIES_AVAILABLE = FactKey("self.affinities_available", type=tuple)
VIEW_SEEN = FactKey("self.view_seen", type=int)
LIFE_MOMENTS = FactKey("self.life_moments", type=tuple)
WORK_HISTORY = FactKey("self.work_history", type=tuple)
VIEW_PROVENANCE = "autobiography:"


@dataclass(frozen=True, slots=True)
class MotivationRef:
    id: int
    ref: str
    at: int
    motive: Motivation
    lineage: Lineage
    about: tuple[str, ...]

    def remaining(self, now: int) -> float:
        """Relire ces mots ne remet jamais leur âge à zéro."""
        return max(0.0, 1.0 - max(0, now - self.at) / (self.motive.days * DAY))

    def allowed(self, person: str, audience: Audience, resolve: Callable[[str], str],
                presumed: Callable[[str], str]) -> bool:
        return (set(self.motive.sources).issubset(self.lineage.sources)
                and _private(self.lineage, person, audience, resolve, presumed))


#: Inclinations autorisées pour cette adresse, avant de choisir la matière. Aucune parole ni référence privée.
PREFERENCES = FactFamily("self.preferences", arg=str, type=tuple, time_varying=True)
MOTIVATIONS_FOR = FactFamily("self.motivations_for", arg=str, type=tuple, time_varying=True)
MOTIVATION_PROVENANCE = "motivation:"


@dataclass(frozen=True, slots=True)
class Writing:
    ref: str
    version: int = 1
    program: str = ""
    medium: Medium = "writing"


@dataclass(frozen=True, slots=True)
class Deferral:
    """La dernière hésitation de ce fil. Elle ne suspend que la version qui l’a formulée."""

    aspiration: int
    question: str
    hypothesis: str
    limitation: str

    def private_refs(self) -> tuple[str, ...]:
        return tuple(r for r in (self.question, self.hypothesis, self.limitation) if r)


@dataclass(frozen=True, slots=True)
class Appraisal:
    """Références privées. Seul un bilan sur des pièces relues peut porter un constat."""

    hypothesis: str = ""
    observation: str = ""
    limitation: str = ""

    def private_refs(self) -> tuple[str, ...]:
        return tuple(r for r in (self.hypothesis, self.observation, self.limitation) if r)


@dataclass(frozen=True, slots=True)
class Comparison:
    id: int
    first: str
    second: str
    question: str
    finding: str
    assessment: str
    pending: bool = True
    version: int = 1  # profondeur de B dans cette branche, 1 pour deux écrits neufs
    matured_at: int = 0  # récit qui a précisé le motif à la lecture de ce bilan
    appraisal: Appraisal = Appraisal()
    medium: Medium = "writing"
    first_program: str = ""
    second_program: str = ""

    @property
    def writings(self) -> tuple[Writing, Writing]:
        return (Writing(self.first, max(1, self.version - 1), self.first_program, self.medium),
                Writing(self.second, self.version, self.second_program, self.medium))

    def private_refs(self) -> tuple[str, ...]:
        return tuple(r for r in (self.first, self.second, self.first_program, self.second_program,
                                 self.question, self.finding, self.assessment,
                                 *self.appraisal.private_refs()) if r)


@dataclass(frozen=True, slots=True)
class Study:
    id: int
    expectation: str
    question: str
    finding: str
    assessment: str
    reading: int
    inquiry: int
    searched: bool
    document: int
    pending: bool = True
    matured_at: int = 0
    appraisal: Appraisal = Appraisal()

    def private_refs(self) -> tuple[str, ...]:
        return tuple(r for r in (self.expectation, self.question, self.finding, self.assessment,
                                 *self.appraisal.private_refs()) if r)


@dataclass(frozen=True, slots=True)
class ProjectOutcome:
    objective: int
    closing: int
    status: str
    result: str
    commit: str = ""


@dataclass(frozen=True, slots=True)
class ProjectExperience:
    id: int
    expectation: str
    question: str
    finding: str
    assessment: str
    aspiration: int
    goal: int
    project: int
    objective: int
    closing: int
    status: str
    pending: bool = True
    matured_at: int = 0
    artifact: int = 0
    appraisal: Appraisal = Appraisal()

    def private_refs(self) -> tuple[str, ...]:
        return tuple(r for r in (self.expectation, self.question, self.finding, self.assessment,
                                 *self.appraisal.private_refs()) if r)


@dataclass(frozen=True, slots=True)
class Inquiry:
    id: int
    topic: int
    expectation: str
    voice: VoiceProvenance
    until: int
    goal: int = 0
    readings: tuple[tuple[int, int], ...] = ()
    reviewing: bool = False
    local: bool = False  # lecture déjà acquise, choisie pendant le récit intime
    question: str = ""  # première question d’une intuition, réservée à cette lecture
    project_trial: bool = False
    project: int = 0
    outcome: ProjectOutcome | None = None
    objective: str = ""
    style_seen: int = 0  # au choix du projet, jamais pendant la relecture des fichiers

    @property
    def ready(self) -> bool:
        return bool(self.outcome if self.project_trial else self.readings)


@dataclass(frozen=True, slots=True)
class Inspiration:
    """L’origine d’une piste, conservée quand ses sources évoluent (ADR 0432 et 0448)."""

    parents: tuple[int, ...]
    sources: tuple[int, ...]
    reason: str
    until: int  # date limite de l'intuition tant qu'aucun autre jour vécu ne l'a nourrie
    documents: tuple[int, ...] = ()  # lectures des fils qui ont inspiré cette piste
    discovery: int = 0  # numéro du bilan si elle a suivi une découverte
    perspective: int = 0  # relecture qui a rapproché les bilans, même après une reprise
    results: tuple[int, ...] = ()
    encounter: int = 0
    project: int = 0
    report: str = ""  # référence à protéger lors de la formulation d’un objectif public


@dataclass(frozen=True, slots=True)
class AspirationRef:
    """La dernière version, ses essais récents et les références qui relient un retour tardif au même fil."""

    id: int
    ref: str
    sketch: str
    opening: str
    at: int
    aim: Aspiration
    lineage: Lineage
    about: tuple[str, ...]
    roots: tuple[int, ...]  # premiers fils, indépendamment de la fenêtre des réactions tardives
    previous: tuple[int, ...] = ()
    question: str = ""
    due: int = 0
    experiences: tuple[Comparison | Study | ProjectExperience, ...] = ()  # du plus ancien au dernier
    attempts: int = 0
    attempt: int = 0
    inquiry: Inquiry | None = None
    #: Version et clé du document, sur la même fenêtre que les retours tardifs.
    documents: tuple[tuple[int, int], ...] = ()
    support: str = ""
    moment: int = 0  # nouveau moment à deux à examiner au prochain récit
    offered: tuple[tuple[int, int], ...] = ()  # titres déjà proposés à cette version
    inspiration: Inspiration | None = None
    balance: int = 0  # essais reçus moins essais cédés pour cette version
    investment: str = ""  # motif effaçable du dernier arbitrage
    funded_question: str = ""  # seule cette question a obtenu l’essai local

    kept: Writing | None = None  # seul écrit choisi pour survivre à la fenêtre des essais
    earlier: tuple[int, ...] = ()  # souvenirs à l’origine de la question reprise (ADR 0441)
    recall_budget: int = 0  # plafond lors du transfert à une piste arrivée à échéance
    deferral: Deferral | None = None
    withheld: bool = False  # la dernière tentative a buté sur le contrôle de transmission
    recalled: tuple[int, ...] = ()  # expériences déjà retenues pour les choix de ce fil
    recalled_at: int = 0  # réservation associée au dernier rapprochement
    opening_seen_at: int = 0  # après un détour, attendre un autre échange avant de la proposer à nouveau
    opening_pending: int = 0  # parole où elle dit l’avoir abordée, en attente du reçu
    shared_by: int = 0  # parole effectivement remise, sans présumer une lecture
    reconsider_at: int = 0  # prochain choix libre de cette version, sans déplacer son échéance

    @property
    def deferred(self) -> bool:
        return bool(self.deferral and self.deferral.aspiration == self.id)

    @property
    def writings(self) -> tuple[Writing, ...]:
        """Le choix durable, puis les productions récentes de cette version et son ébauche."""
        options = [self.kept] if self.kept else []
        for result in self.experiences:
            if isinstance(result, Comparison) and result.id > self.id:
                options.extend(result.writings)
        if self.sketch:
            options.append(Writing(self.sketch))
        return tuple(dict.fromkeys(options))

    def limit(self, budget: int) -> int:
        """Les transferts ne réactivent jamais un atelier désactivé."""
        if self.inspiration and self.inspiration.discovery and not self.aim.sources:
            # Avant un nouveau moment vécu, seuls les essais explicitement cédés lui appartiennent.
            return max(0, self.balance) if budget else 0
        if self.recall_budget:
            budget = min(budget, self.recall_budget)
        return max(0, budget + self.balance) if budget else 0

    @property
    def anchors(self) -> tuple[int, ...]:
        inspired = self.inspiration.sources if self.inspiration else ()
        return tuple(dict.fromkeys((*self.aim.sources, *self.earlier, *inspired)))

    @property
    def unfinished(self) -> bool:
        """Une suite choisie dans un bilan, sans travail en cours ni tentative restée sans résultat."""
        last = self.comparison
        return bool(self.question and self.due and not self.inquiry and not self.attempt
                    and last and last.assessment and (last.id > self.id or last.id == self.aim.project_review
                    or self.deferred and last.id == self.aim.continuation))

    @property
    def awaiting_moment(self) -> bool:
        return self.paused or self.unfinished or self.deferred or bool(self.inspiration and not self.aim.sources)

    @property
    def paused(self) -> bool:
        last = self.comparison
        return bool(not self.question and last and last.assessment
                    and (last.id > self.id or last.id == self.aim.project_review))

    @property
    def reading_after(self) -> int:
        """Une lecture peut rouvrir le dernier bilan ou donner sa première prise à une intuition."""
        if self.paused:
            return self.experiences[-1].id
        if self.inspiration and not self.aim.sources and not self.experiences and not self.question:
            return self.id
        return 0

    @property
    def known_documents(self) -> set[int]:
        keys = {key for _, key in self.documents}
        if self.inspiration:
            keys.update(self.inspiration.documents)
        return keys

    @property
    def offered_or_studied(self) -> set[int]:
        return self.known_documents | {key for _, key in self.offered}

    @property
    def test_question(self) -> str:
        # La réservation d’une relecture ne rouvre jamais une question à essayer par d’autres moyens.
        if self.inquiry and self.inquiry.local:
            return self.experiences[-1].question if self.paused else self.inquiry.question
        return self.question

    @property
    def original_expiry(self) -> int:
        until = self.at + self.aim.days * DAY
        return min(until, self.inspiration.until) if self.inspiration and not self.aim.sources else until

    @property
    def rest_until(self) -> int:
        return self.original_expiry + self.aim.days * DAY

    @property
    def expires_at(self) -> int:
        return self.rest_until if self.recall_budget else self.original_expiry

    def active(self, now: int) -> bool:
        return now < self.expires_at

    @property
    def comparison(self) -> Comparison | Study | ProjectExperience | None:
        return self.experiences[-1] if self.experiences else None

    @property
    def pending_review(self) -> bool:
        return any(result.pending for result in self.experiences)

    def private_refs(self) -> tuple[str, ...]:
        refs = tuple(r for r in (self.ref, self.sketch, self.question, self.support, self.investment) if r)
        if self.inspiration:
            refs = (*refs, self.inspiration.reason)
        if self.inquiry:
            refs = (*refs, self.inquiry.expectation)
            if self.inquiry.question:
                refs = (*refs, self.inquiry.question)
        if self.deferral:
            refs = (*refs, *self.deferral.private_refs())
        if self.kept:
            refs = (*refs, self.kept.ref, self.kept.program) if self.kept.program else (*refs, self.kept.ref)
        return tuple(dict.fromkeys((*refs, *(r for result in self.experiences for r in result.private_refs()))))

    def can_offer(self, last_in: int) -> bool:
        return bool(self.opening and (not self.opening_seen_at or last_in > self.opening_seen_at))

    def allowed(self, person: str, audience: Audience, resolve: Callable[[str], str],
                presumed: Callable[[str], str]) -> bool:
        return (bool(self.previous and self.opening) and set(self.anchors).issubset(self.lineage.sources)
                and _private(self.lineage, person, audience, resolve, presumed))


ENCOUNTERS = FactKey("self.encounters", type=tuple)
EXPERIMENT_BUDGET = FactKey("self.experiment_budget", type=int)
#: Uniquement les clés des intérêts qu’elle veut creuser, sans raison privée ni identifiant d’aspiration.
REQUESTED_TOPICS = FactKey("self.requested_topics", type=tuple, time_varying=True)
PROJECT_TOPICS = FactKey("self.project_topics", type=tuple, time_varying=True)
PROJECT_PROPOSAL = FactFamily("self.project_proposal", arg=int, type=str, time_varying=True)
AWAITED_PROJECTS = FactKey("self.awaited_projects", type=tuple, time_varying=True)
AWAITED_READINGS = FactKey("self.awaited_readings", type=tuple, time_varying=True)
LAST_OFFER = FactKey("self.last_offer", type=int)
RESTING_FOR = FactFamily("self.resting_for", arg=str, type=tuple, time_varying=True)
ASPIRATIONS_FOR = FactFamily("self.aspirations_for", arg=str, type=tuple, time_varying=True)
ASPIRATION_PROVENANCE = "aspiration:"


@dataclass(frozen=True, slots=True)
class TrialRef:
    """Un essai reste lié au récit qui l'a produit, y compris quand il sort du récit en cours."""

    id: int
    ref: str
    observations: tuple[tuple[int, int], ...]
    reactions: tuple[int, ...]
    lineage: Lineage
    about: tuple[str, ...]
    shift: float = 0.0

    def allowed(self, person: str, audience: Audience, resolve: Callable[[str], str],
                presumed: Callable[[str], str]) -> bool:
        """Même exigence sur la filiation d'origine à l'arbitrage, au rappel et à l'envoi."""
        return (len(self.observations) == len({i for i, _ in self.observations}) == 2
                and all(i in self.lineage.sources for i, _ in self.observations)
                and _private(self.lineage, person, audience, resolve, presumed))

    def matches(self, item: int, at: int, reaction: int) -> bool:
        if not self.reactions:
            return (item, at) in self.observations
        return any(pair == (item, at) and seq == reaction
                   for pair, seq in zip(self.observations, self.reactions, strict=False))


TRIAL_FOR = FactFamily("self.trial_for", arg=str, type=tuple)
#: L'estime de soi, dans [0,05 ; 0,95] : lente, revenant vers 0,5 (demi-vie de trois jours).
ESTEEM = FactKey("self.esteem", type=float, time_varying=True)
#: Ce qu'elle sait d'elle (ADR 0088) : des tendances tirées de ses réussites et de ses ratés récents — des codes
#: (``PROMISES_KEPT``…), jamais un nombre. L'estime n'en dépend pas.
KNOWS = FactKey("self.knows", type=tuple, time_varying=True)
PROMISES_KEPT, PROMISES_SLIP = "promises_kept", "promises_slip"
FINISHING_DONE, FINISHING_STRUGGLE = "finishing_done", "finishing_struggle"
FORESIGHT_RIGHT, FORESIGHT_OFF = "foresight_right", "foresight_off"
#: Ses centres d'intérêt vivants (ADR 0089), les plus vifs d'abord : des ``vocab.interests.InterestView`` — ceux de
#: sa persona n'y manquent jamais (endormis peut-être), ceux qu'elle a vécus y naissent et s'en vont.
INTERESTS = FactKey("self.interests", type=tuple, time_varying=True)


@dataclass(frozen=True, slots=True)
class JournalReading:
    day: str
    text_ref: str
    about: tuple[str, ...]
    dominant: str
    #: sa journée à elle, sans personne d'autre (vide : un journal d'avant)
    shareable_ref: str = ""
    #: devant qui sa version intime peut se montrer (``None`` : un journal d'avant, l'ancienne règle)
    lineage: Lineage | None = None
    #: une de ses sources est devenue secrète : seule la version partageable se montre (ADR 0082)
    masked: bool = False


@dataclass(frozen=True, slots=True)
class DreamReading:
    id: int
    night: str
    text_ref: str
    kind: str
    vividness: float
    emotion: str
    about: tuple[str, ...]
    sensitivity: int
    recalled: bool
    #: devant qui il peut se raconter (``None`` : un rêve d'avant, la règle de ses personnes)
    lineage: Lineage | None = None
    #: une de ses sources est devenue secrète : il ne se raconte plus (ADR 0082)
    masked: bool = False


#: Le journal de la dernière journée vécue avant aujourd'hui (``None`` s'il n'y en a pas) — pas forcément
#: celui d'hier : ``day`` le dit.
YESTERDAY = FactKey("self.yesterday", type=object, time_varying=True)
#: Le rêve de la nuit dernière dont elle s'est souvenue au réveil (``None`` : aucun — la plupart des matins).
DREAM_RESIDUE = FactKey("self.dream_residue", type=object, time_varying=True)
