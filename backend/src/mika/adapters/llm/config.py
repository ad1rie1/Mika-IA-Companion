"""Configurer les modèles : fournisseurs déclarés, rôles routés, passerelle
rechargeable à chaud.

Une installation neuve n'a aucun modèle : chaque tour échoue proprement
(« aucun modèle associé au rôle… ») jusqu'à ce qu'on en déclare un. Le
**premier fournisseur déclaré sert « répondre » d'office** (tous les autres
rôles y retombent déjà) : déclarer un fournisseur suffit pour qu'elle parle,
il n'y a pas de seconde étape à oublier. « Configurée » veut dire « elle peut
répondre » — le rôle ``reply`` se résout —, jamais seulement « un fournisseur
existe ». Les clés ne passent jamais par ce module en clair ailleurs qu'à la
construction du client.
"""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mika.adapters.api_endpoint import OPENAI_BASE_URL, api_base, key_scope, undated
from mika.adapters.closing import Closing
from mika.adapters.llm.claude import AUTH_LABELS, THINKING_OUTPUT_TOKENS
from mika.adapters.llm.gateway import HELD_OUTCOME, TRACES_KEPT, Gateway, LLMTrace, Trial, UnconfiguredRole
from mika.kernel import forms
from mika.kernel.clock import Clock
from mika.kernel.forms import Knob
from mika.kernel.prompt import Budget
from mika.ports.llm import EFFORT_LABELS, EFFORTS, LLMBackend, LLMRequest, LLMResponse, MissingPersona
from mika.ports.llm_budget import LLMLimits
from mika.vocab.episodes import FALLBACKS, TRIAL_ROLE, VOICE_ROLES, Role

#: le seul rôle qu'il faut servir : tout ce qui parle, et les utilitaires, y retombent
REPLY = str(Role.REPLY)
#: les rôles qui existent (une route vers un autre nom ne servirait jamais rien)
ROLES = tuple(str(r) for r in Role)
#: les types de fournisseur dont le modèle réfléchit (l'API Claude sur une famille 5.x, les CLI) : leur sortie réserve
#: jusqu'à ``THINKING_OUTPUT_TOKENS``, au plus la moitié du contexte déclaré — sans contexte dit, le leur est
#: ``THINKING_CONTEXT_TOKENS`` plutôt que le défaut commun, qui leur laisserait la moitié de leur prompt
THINKING_KINDS = frozenset({"claude", "claude_code", "codex"})
THINKING_CONTEXT_TOKENS = 40_000
#: le plus petit contexte qu'un fournisseur peut déclarer (une fenêtre lue plus petite n'est pas gardée)
MIN_CONTEXT_TOKENS = 2_000

log = logging.getLogger("mika.llm.config")

Kind = Literal["claude", "claude_code", "codex", "openai", "ollama", "ollama_cloud"]


_KINDS = (("claude", "Claude (Anthropic)"), ("claude_code", "Claude Code (la CLI, son login)"),
          ("codex", "ChatGPT par Codex (la CLI, son login)"), ("openai", "OpenAI ou serveur compatible"), ("ollama", "Ollama (local)"), ("ollama_cloud", "Ollama Cloud"))
#: le nom d'un type de fournisseur, pour un opérateur (« Ollama Cloud »)
KIND_LABELS = {"claude": "Claude, par l'API", "claude_code": "Claude Code (la CLI)",
               "codex": "ChatGPT par Codex (la CLI)", "openai": "OpenAI ou serveur compatible",
               "ollama": "Ollama, sur cette machine", "ollama_cloud": "Ollama Cloud"}


def text_model(model: str) -> bool:
    """Écarter les familles spécialisées connues sans figer la liste des modèles de texte à venir."""
    name = model.strip().lower()
    return not (name.startswith(("dall-e", "whisper", "tts-", "sora", "babbage-", "davinci-", "gpt-3.5-turbo-instruct"))
                or any(word in name for word in ("image", "transcribe", "embedding", "moderation",
                                                 "audio", "realtime", "-tts", "search-preview", "-live-")))


def _openai_constraints(model: str, roles: set[str], effort: str, efforts: Mapping[str, str]) -> list[str]:
    """Limites documentées des modèles connus. /models ne donne pas les capacités d'un modèle inédit."""
    name = undated(model)
    problems = []
    tools = roles & {"reply", "pro", "step", "project", "extract", "profile", "interpret", "narrative"}
    schemas = roles & {"caption", "match", "portrait", "triage"}
    if tools and name in ("gpt-4", "gpt-3.5-turbo", "o1-mini"):
        problems.append(f"les rôles {', '.join(sorted(tools))} demandent des appels d'outils")
    if schemas and name in ("gpt-4", "gpt-4-turbo", "gpt-3.5-turbo", "o1-mini", "gpt-5.4-pro"):
        problems.append(f"les rôles {', '.join(sorted(schemas))} demandent des sorties JSON structurées")
    # Sous-ensemble des niveaux proposés par Mika et acceptés par chaque modèle.
    allowed = EFFORTS
    if name in ("gpt-4", "gpt-4-turbo", "gpt-3.5-turbo", "gpt-4o", "gpt-4o-mini",
                "gpt-4.1", "gpt-4.1-mini", "gpt-4.1-nano"):
        allowed = ()
    elif name in ("gpt-5", "gpt-5-mini", "gpt-5-nano", "gpt-5.1"):
        allowed = ("low", "medium", "high")
    elif name in ("gpt-5.2", "gpt-5.4", "gpt-5.4-mini", "gpt-5.4-nano", "gpt-5.5"):
        allowed = ("low", "medium", "high", "xhigh")
    elif name == "gpt-5.4-pro":
        allowed = ("medium", "high", "xhigh")
    elif name == "gpt-5-pro":
        allowed = ("high",)
    for source, value in [("fiche", effort), *((r, efforts[r]) for r in sorted(roles & efforts.keys()))]:
        if value and value not in allowed:
            problems.append(f"effort « {value} » non pris en charge ({source})")
    return problems


def _detection_key(data: Mapping[str, Any]) -> str:
    key = f"{data.get('kind')}:{data.get('model')}"
    kind, url = key_scope(data)
    if kind == "openai" and url != OPENAI_BASE_URL:
        return f"{key}@{url}"
    return key


def tokens_fr(n: int) -> str:
    """Un nombre de jetons tel qu'on le lit (« 1 000 000 »)."""
    return f"{n:,}".replace(",", " ")


@dataclass(frozen=True, slots=True)
class ModelLimits:
    """Ce qu'accepte un modèle, dit par son fournisseur : sa fenêtre et sa plus longue réponse, en jetons (0 : il
    ne le dit pas)."""

    window: int = 0
    output: int = 0


class BackendSpec(BaseModel):
    """Un fournisseur de modèles déclaré (les bornes et libellés servent au
    formulaire de la console ; la validation reste celle du modèle).

    Le formulaire ne montre que ce qui sert au type choisi : la clé d'API d'un
    service hébergé (ou de Claude Code sur une clé), le modèle choisi dans la liste
    du fournisseur. Ce que le SDK ou la CLI savent déjà
    (adresse, hôte, commande, dossier) est rangé dans « Options avancées »."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Annotated[Kind, Knob(label="Type", help="Le service qui fait tourner le modèle. Claude Code et Codex "
                                             "(ChatGPT) passent par leur CLI et son propre login (jamais un "
                                             "jeton) ; Ollama tourne sur ta machine.", group="Le fournisseur", choices=_KINDS, advanced=False,
                               order=10)]
    model: Annotated[str, Knob(label="Modèle", help="Choisi dans la liste que propose le fournisseur (elle se "
                                              "charge d'elle-même une fois le fournisseur enregistré).",
                               group="Le fournisseur", loader="models", advanced=False, order=20)]
    context_tokens: Annotated[int, Knob(label="Contexte (jetons)",
        help="Ce que chaque appel envoie au plus : entrée, outils et réserve de sortie. Elle le remplit (le fil, "
             "les résultats d'outils) : c'est un budget, jamais plus que la fenêtre du modèle. Un modèle qui "
             "réfléchit (Claude 5.x, Fable) réserve jusqu'à 16 384 jetons de sortie — au plus la moitié du "
             "contexte : compter 40 000 au moins pour lui laisser son prompt entier.",
        lo=MIN_CONTEXT_TOKENS, hi=1_000_000, step=1_000, group="Budgets", advanced=False, order=21)] = \
        Field(default=24_000, ge=MIN_CONTEXT_TOKENS, le=1_000_000)
    max_output_tokens: Annotated[int, Knob(label="Sortie max. (jetons)",
        help="Plafond de chaque réponse, tous rôles confondus, jamais plus que la réponse du modèle. 0 : la "
             "limite demandée par le rôle.",
        lo=0, hi=65_536, group="Budgets", advanced=False, order=22)] = Field(default=0, ge=0, le=65_536)
    chars_per_token: Annotated[float, Knob(label="Caractères par jeton estimé",
        help="Estimation du contexte. Réduire cette valeur pour réserver davantage de place.",
        lo=1.0, hi=4.0, step=0.1, group="Budgets", order=23)] = Field(default=3.6, ge=1.0, le=4.0)
    # ce que le fournisseur dit du modèle choisi, lu quand la fiche s'enregistre (ADR 0136) : des bornes, jamais
    # des valeurs proposées — elle remplit le contexte qu'on lui déclare, et Ollama en fait sa mémoire
    detected_window: Annotated[int, Knob(label="Fenêtre du modèle (jetons)",
        help="Lue chez le fournisseur quand la fiche s'enregistre : le contexte n'en dépasse jamais (plus grand, "
             "il y est ramené). 0 : inconnue — Claude Code, ou un fournisseur qui ne la dit pas.",
        lo=0, hi=10_000_000, group="Budgets", readonly=True, advanced=False, order=24)] = Field(default=0, ge=0)
    detected_output: Annotated[int, Knob(label="Réponse du modèle (jetons)",
        help="Sa plus longue réponse, lue avec sa fenêtre : la sortie max. n'en dépasse jamais. 0 : inconnue.",
        lo=0, hi=10_000_000, group="Budgets", readonly=True, advanced=False, order=25)] = Field(default=0, ge=0)
    detected_for: Annotated[str, Knob(label="Lu pour", help="Le type et le modèle dont la fenêtre a été lue (vide : "
                                      "pas encore demandé) ; un autre modèle les oublie.", widget="hidden",
                                      readonly=True, order=26)] = ""

    # le type reste écrit à la main : un test le lie à ``claude.AUTHS``, d'où viennent ses choix
    auth: Annotated[Literal["abonnement", "cle_api"], Knob(
        label="Connexion", help="Le serveur ne voit jamais le login : la CLI s'authentifie elle-même. Avec une clé d'API "
                                "Console, la clé se déclare juste dessous.", group="Connexion",
        choices=tuple(AUTH_LABELS.items()),
        advanced=False, order=25, only=(("kind", ("claude_code",)),))] = "abonnement"
    api_key: Annotated[str, Knob(label="Clé d'API", help="Chiffrée au repos, jamais réaffichée. Vide : inchangée.",
                                 group="Connexion", secret=True, advanced=False, order=30,
                                 only_any=((("kind", ("claude", "openai", "ollama_cloud")),),
                                           (("kind", ("claude_code",)), ("auth", ("cle_api",)))))] = ""
    workspace: Annotated[str, Knob(label="Espace de travail", help="L'identifiant de l'espace de travail (wrkspc_…) "
                                   "quand la clé n'est attachée à aucun (une clé « sk-ant-usr- »). Vide : celui de la "
                                   "clé.", group="Connexion", order=31, only=(("kind", ("claude",)),))] = ""
    base_url: Annotated[str, Knob(label="Adresse du serveur", help="Laisse vide pour OpenAI Responses. Indique "
                                                                   "l'adresse du serveur pour Chat Completions. "
                                                                   "Si elle change, saisis sa clé ou efface l'ancienne.",
                                  group="Options avancées", order=40, only=(("kind", ("openai",)),))] = ""
    host: Annotated[str, Knob(label="Hôte", help="Vide : http://localhost:11434 en local, https://ollama.com pour "
                                                "le cloud — il n'y a presque jamais à y toucher.",
                              group="Options avancées", order=40, only=(("kind", ("ollama", "ollama_cloud")),))] = ""
    slots: Annotated[int, Knob(label="Créneaux", help="Appels simultanés (0 : 1 en local, 4 hébergé).", lo=0, hi=32,
                               group="Options avancées", order=50)] = Field(default=0, ge=0, le=32)
    temperature: Annotated[float | None, Knob(label="Température", help="Vide : celle du fournisseur.", lo=0.0,
                                              hi=2.0, step=0.05, group="Options avancées", order=60,
                                              only=(("kind", ("claude", "openai", "ollama", "ollama_cloud")),))] \
        = None
    cache_ttl: Annotated[Literal["5m", "1h"], Knob(label="Durée du cache", help="Combien de temps l'API garde le "
                                                   "début du prompt en cache : une heure coûte plus à l'écriture, "
                                                   "moins quand elle parle souvent.",
                                                   choices=(("5m", "5 minutes"), ("1h", "1 heure")),
                                                   group="Options avancées", order=70,
                                                   only=(("kind", ("claude",)),))] = "5m"
    think: Annotated[bool, Knob(label="Laisser réfléchir", help="Les modèles à raisonnement (lents en local).",
                                group="Options avancées", order=80, only=(("kind", ("ollama", "ollama_cloud")),))] \
        = False
    max_reply_tokens: Annotated[int, Knob(label="Réponse max. (jetons)", help="0 : défaut du type (768 en local, "
                                          "2048 dans le cloud).", lo=0, hi=65_536, group="Options avancées",
                                          order=90, only=(("kind", ("ollama", "ollama_cloud")),))] = \
        Field(default=0, ge=0)
    claude_bin: Annotated[str, Knob(label="Commande claude", help="Vide : « claude » dans le PATH, sinon "
                                                                  "~/.local/bin/claude.", group="Options avancées",
                                    order=100, only=(("kind", ("claude_code",)),))] = ""
    config_dir: Annotated[str, Knob(label="Dossier de la CLI", help="Vide : la CLI telle que tu l'as connectée. "
                                                                    "Rempli : un dossier à part, où tu te "
                                                                    "connectes avec « mika claude-code login ».",
                                    group="Options avancées", order=110, only=(("kind", ("claude_code",)),))] = ""
    codex_bin: Annotated[str, Knob(label="Commande codex", help="Vide : « codex » dans le PATH. Installée dans le "
                                                                "système (npm install -g @openai/codex) : la cage "
                                                                "ne montre que lui.", group="Options avancées",
                                   order=100, only=(("kind", ("codex",)),))] = ""
    codex_home: Annotated[str, Knob(label="Dossier de Codex", help="Où Codex garde son login, à part du tien (jamais "
                                    "~/.codex : ses plugins et ses serveurs MCP iraient au modèle). Vide : "
                                    "~/.config/mika/codex. On s'y connecte avec « mika codex login ».",
                                    group="Options avancées", order=110, only=(("kind", ("codex",)),))] = ""
    effort: Annotated[str, Knob(label="Effort de réflexion", help="Combien le modèle réfléchit avant de répondre. "
                                "Laisse vide pour garder le défaut de la CLI ou du modèle. Par l'API, Opus 5.5 et "
                                "Haiku 5.5 ont un effort moyen, Sonnet 5.5 un effort élevé. OpenAI Responses accepte "
                                "les niveaux du modèle choisi. Les serveurs compatibles ignorent ce réglage. "
                                "L'effort choisi dans « Qui sert quoi » pour un rôle est prioritaire.",
                                choices=tuple(EFFORT_LABELS.items()),
                                group="Options avancées", order=115,
                                only=(("kind", ("claude_code", "claude", "codex", "openai")),))] = ""
    quota_ceiling: Annotated[float, Knob(label="Réserve d'abonnement", help="Au-delà de cet usage de "
                                         "l'abonnement, ses appels de fond sont suspendus (la conversation "
                                         "n'est jamais retenue). 0,8 = 80 % ; 0 : pas de réserve.", lo=0.0,
                                         hi=1.0, step=0.05, group="Options avancées", order=120,
                                         only=(("kind", ("claude_code", "codex")),))] = \
        Field(default=0.8, ge=0.0, le=1.0)

    @model_validator(mode="before")
    @classmethod
    def _active_address(cls, data: Any) -> Any:
        """Une adresse masquée ne doit pas revenir avec la clé d'un autre service lors d'un changement de type."""
        if not isinstance(data, Mapping):
            return data
        kind = data.get("kind")
        return {**data, "base_url": data.get("base_url", "") if kind == "openai" else "",
                "host": data.get("host", "") if kind in ("ollama", "ollama_cloud") else ""}

    @model_validator(mode="before")
    @classmethod
    def _room_to_think(cls, data: Any) -> Any:
        """Un fournisseur Claude sans contexte déclaré en reçoit ``THINKING_CONTEXT_TOKENS`` : son modèle réserve
        jusqu'à 16 384 jetons de sortie, et le défaut commun (24 000) ne lui laissait que la moitié de son prompt
        (audit du 2026-10-26). Une valeur dite n'est jamais changée ; ``build_gateway`` la dit si elle est courte."""
        if isinstance(data, Mapping) and data.get("kind") in THINKING_KINDS and "context_tokens" not in data:
            return {**data, "context_tokens": THINKING_CONTEXT_TOKENS}
        return data

    @model_validator(mode="before")
    @classmethod
    def _retired_fallback(cls, data: Any) -> Any:
        """Une fiche d'avant l'ADR 0073 (2026-10-08 : aucun repli entre fournisseurs) reste lisible : son option
        ``fallback`` est oubliée, et la prochaine sauvegarde la retire.

        La forme qu'il lit est plus ancienne que la remise à zéro des réglages de l'ADR 0133 (2026-10-25) ; ce que
        gardent les réglages en service ne se voit pas d'ici. Il part quand une révision de données de la base
        ``mind`` aura réécrit les réglages gardés à la forme du jour (audit du 2026-11-05)."""
        if isinstance(data, Mapping) and "fallback" in data:
            return {k: v for k, v in data.items() if k != "fallback"}
        return data

    @model_validator(mode="before")
    @classmethod
    def _detected_follows_model(cls, data: Any) -> Any:
        """Ce qui a été lu d'un modèle ne vaut que pour lui : un autre modèle (ou le même nom chez un autre type de
        fournisseur) oublie sa fenêtre et sa réponse, relues au prochain enregistrement."""
        if isinstance(data, Mapping) and data.get("detected_for") and \
                data["detected_for"] != _detection_key(data):
            return {**data, "detected_window": 0, "detected_output": 0, "detected_for": ""}
        return data

    @model_validator(mode="after")
    def _output_fits_context(self):
        if self.max_output_tokens >= self.context_tokens:
            raise ValueError("la sortie maximale doit être inférieure au contexte du fournisseur")
        return self

    @model_validator(mode="after")
    def _within_model(self):
        if self.detected_window and self.context_tokens > self.detected_window:
            raise ValueError(f"le contexte ({tokens_fr(self.context_tokens)} jetons) dépasse la fenêtre de ce modèle "
                             f"({tokens_fr(self.detected_window)})")
        if self.detected_output and self.max_output_tokens > self.detected_output:
            raise ValueError(f"la sortie maximale ({tokens_fr(self.max_output_tokens)} jetons) dépasse la plus "
                             f"longue réponse de ce modèle ({tokens_fr(self.detected_output)})")
        return self

    @property
    def native_openai(self) -> bool:
        url = self.base_url.strip()
        return self.kind == "openai" and (not url or url.rstrip("/") == OPENAI_BASE_URL)

    @property
    def limits(self) -> LLMLimits:
        return LLMLimits(self.context_tokens, self.max_output_tokens, self.chars_per_token)

    @property
    def detection_key(self) -> str:
        """Les limites d'un modèle chez un serveur compatible appartiennent à ce serveur."""
        return _detection_key({"kind": self.kind, "model": self.model, "base_url": self.base_url})

    def fitted(self, got: ModelLimits) -> tuple[BackendSpec, list[str]]:
        """La fiche avec ce que son fournisseur dit du modèle : sa fenêtre et sa réponse gardées, le contexte et la
        sortie max. ramenés dessous s'ils les dépassent — jamais relevés (ADR 0136). Rend aussi ce qui a changé, en
        mots. Une fenêtre plus petite que ``MIN_CONTEXT_TOKENS`` n'est pas gardée."""
        window = got.window if got.window >= MIN_CONTEXT_TOKENS else 0
        raw = {**self.model_dump(), "detected_window": window, "detected_output": got.output,
               "detected_for": self.detection_key}
        said = []
        if got.window and not window:
            said.append(f"sa fenêtre lue ({tokens_fr(got.window)} jetons) est trop petite pour elle : pas gardée")
        if window and self.context_tokens > window:
            raw["context_tokens"] = window
            said.append(f"contexte ramené à {tokens_fr(window)} jetons, la fenêtre du modèle")
        output = min(self.max_output_tokens, got.output) if got.output else self.max_output_tokens
        if output >= raw["context_tokens"]:
            output = raw["context_tokens"] // 2
        if output != self.max_output_tokens:
            raw["max_output_tokens"] = output
            said.append(f"sortie max. ramenée à {tokens_fr(output)} jetons")
        return BackendSpec.model_validate(raw), said

    @property
    def local(self) -> bool:
        return self.kind == "ollama"

    def redacted(self) -> dict[str, Any]:
        """Ce qui se montre de lui : la clé masquée, et seulement les champs qui servent à son type (la
        connexion d'un abonnement Claude Code ne se lit pas sur un Ollama)."""
        data = self.model_dump()
        data["api_key"] = "••••" if self.api_key else ""
        shown = {f.path for f in forms.describe(BackendSpec) if forms.visible(f, data)}
        return {k: v for k, v in data.items() if k in shown}


#: les rôles, en français (voix d'abord)
ROLE_LABELS = {"reply": "répondre (voix)", "initiative": "prendre la parole (voix)", "step": "travailler (voix)",
               "focus": "choisir ce qui retient son attention (voix)",
               "murmur": "murmurer (voix)", "journal": "tenir son journal (voix)", "dream": "rêver (voix)",
               "narrative": "se raconter (voix)", "extract": "retenir (mémoire)", "validate": "vérifier",
               "profile": "comprendre les gens", "portrait": "se faire une idée de ses contacts (ce qu'elle lit)",
               "match": "rapprocher ses contacts (la même personne ?)",
               "interpret": "interpréter", "triage": "trier le courrier",
               "caption": "décrire une image", "compact": "résumer le fil", "plan": "planifier",
               "project": "travailler sur un projet (voix)", "job": "exécuter un projet (impersonnel)",
               "review": "relire un travail avant qu'il sorte (impersonnel)",
               "polish": "rendre naturel (voix, seconde passe)", "pro": "répondre en mode pro (voix)",
               "character": "écrire son caractère (d'après sa matrice)",
               "correct": "corriger les fautes (Mail, Teams)",
               TRIAL_ROLE: "rejouer une parole (essai de la console)"}


#: les efforts qu'un rôle peut demander (« » n'en est pas un : sans choix, le rôle garde celui de sa fiche)
ROLE_EFFORTS = tuple((effort, label) for effort, label in EFFORT_LABELS.items() if effort)


class LLMConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    backends: Annotated[dict[str, BackendSpec], Knob(
        label="Fournisseurs", noun="un fournisseur", help="Les services déclarés ; les rôles désignent l'un d'eux par son nom.",
        advanced=False, order=10)] = \
        Field(default_factory=dict)
    #: rôle → nom de fournisseur déclaré
    routes: Annotated[dict[str, str], Knob(
        label="Rôles", help="Quel fournisseur sert chaque rôle. Les rôles « voix » reçoivent sa persona ; un rôle "
                             "sans fournisseur retombe sur son rôle de repli.",
        keys=tuple((str(r), ROLE_LABELS.get(str(r), str(r))) for r in Role), choices_from="backends",
        advanced=False, order=20)] = Field(default_factory=dict)
    #: rôle → effort de réflexion de ses appels (ADR 0285) ; un rôle absent garde celui de la fiche qui le sert
    efforts: Annotated[dict[str, Annotated[str, Knob(choices=ROLE_EFFORTS)]], Knob(
        label="Effort", help="Combien le modèle réfléchit pour ce rôle. Laisse vide : celui de la fiche du "
                             "fournisseur. Sans effet sur un fournisseur qui n'a pas d'effort (Ollama, un serveur "
                             "compatible OpenAI).",
        keys=tuple((str(r), ROLE_LABELS.get(str(r), str(r))) for r in Role),
        advanced=False, order=30)] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _efforts_asked(cls, data: Any) -> Any:
        """Un effort laissé vide n'est pas un effort : le rôle n'est pas gardé (il suit sa fiche)."""
        if not isinstance(data, Mapping) or not isinstance(data.get("efforts"), Mapping):
            return data
        return {**data, "efforts": {role: effort for role, effort in data["efforts"].items() if effort}}

    @model_validator(mode="before")
    @classmethod
    def _provider_budgets(cls, data: Any) -> Any:
        """Migration de l'ancien budget global ; une valeur explicite du fournisseur est prioritaire."""
        if not isinstance(data, Mapping) or "context_tokens" not in data:
            return data
        data = dict(data)
        legacy = data.pop("context_tokens")
        backends = {}
        for name, spec in (data.get("backends") or {}).items():
            raw = spec.model_dump(exclude_unset=True) if isinstance(spec, BackendSpec) else dict(spec)
            backends[name] = {"context_tokens": legacy, **raw}
        return {**data, "backends": backends}

    @model_validator(mode="before")
    @classmethod
    def _reply_served(cls, data: Any) -> Any:
        """Le premier fournisseur déclaré sert « répondre » d'office : un fournisseur sans rôle donnait une
        configuration « valide » où chaque tour échouait. Un choix explicite (vers un fournisseur déclaré)
        n'est jamais changé ; un fournisseur retiré qui servait « répondre » passe la main au premier qui
        reste."""
        if not isinstance(data, Mapping):
            return data
        backends = data.get("backends") or {}
        routes = data.get("routes") or {}
        if not isinstance(backends, Mapping) or not isinstance(routes, Mapping) or not backends:
            return data
        if routes.get(REPLY) in backends:
            return data
        return {**data, "routes": {**dict(routes), REPLY: str(next(iter(backends)))}}

    def _provider_for(self, role: Role) -> str:
        """Même chaîne de repli que la passerelle, avant de construire ses clients."""
        current: Role | None = role
        while current is not None:
            if current in self.routes:
                return self.routes[current]
            current = FALLBACKS.get(current)
        return ""

    def problems(self) -> list[str]:
        out = []
        for role, name in self.routes.items():
            if role not in ROLES:
                out.append(f"le rôle « {role} » n'existe pas (les rôles : {', '.join(ROLES)}) — seul « {REPLY} » "
                           "est nécessaire, les autres y retombent")
            elif name not in self.backends:
                out.append(f"le rôle « {role} » vise un fournisseur inconnu : {name}")
        for role, effort in self.efforts.items():
            if role not in ROLES:
                out.append(f"l'effort du rôle « {role} » ne sert à rien : ce rôle n'existe pas (les rôles : "
                           f"{', '.join(ROLES)})")
            elif effort not in EFFORTS:
                out.append(f"l'effort du rôle « {role} » est inconnu : {effort} (attendu : "
                           f"{', '.join(e for e in EFFORTS if e)})")
        if self.backends and REPLY not in self.routes:
            out.append(f"aucun fournisseur ne sert « {REPLY} » (répondre) : chaque tour échouerait")
        for name, spec in self.backends.items():
            if spec.kind == "openai":
                try:
                    api_base(spec.base_url)
                except ValueError as exc:
                    out.append(f"Fournisseur « {name} » — {exc}")
                if spec.native_openai and not spec.api_key.strip():
                    out.append(f"le fournisseur OpenAI « {name} » n'a pas de clé")
                if not spec.model.strip() or spec.native_openai and not text_model(spec.model):
                    out.append(f"le fournisseur « {name} » demande un modèle de texte utilisable dans Responses")
                elif spec.native_openai:
                    roles = {str(r) for r in Role if self._provider_for(r) == name}
                    for problem in _openai_constraints(spec.model, roles, spec.effort, self.efforts):
                        out.append(f"OpenAI « {name} » ({spec.model}) — {problem}")
            if spec.kind == "claude_code" and spec.auth == "cle_api" and not spec.api_key:
                out.append(f"le fournisseur « {name} » (clé d'API) n'a pas de clé")
        return out


#: une issue d'appel (``LLMTrace.outcome`` : ``timeout``, ``error:<classe>``) en mots, par ce que dit le nom
_FAILURES_FR = (("Connect", "connexion impossible"), ("Timeout", "délai dépassé"),
                ("Authentication", "clé refusée"), ("Permission", "accès refusé"),
                ("RateLimit", "limite de débit ou quota atteints"), ("NotFound", "modèle introuvable"),
                ("SpendLimit", "plafond de dépense atteint"), ("Quota", "quota atteint"), ("Credit", "crédit épuisé"))
#: les issues qui ne disent rien du fournisseur : l'appel arrêté de ce côté-ci (annulé, préempté par une réponse)
_NOT_THE_PROVIDER = ("cancelled", "preempted")


def failure_fr(outcome: str) -> str:
    """Pourquoi un appel a échoué, en mots (« connexion impossible », « délai dépassé »)."""
    if outcome == "timeout":
        return "délai dépassé"
    if outcome == "expired":
        return "plus de temps devant l'épisode"
    name = outcome.partition(":")[2] if outcome.startswith(("error:", HELD_OUTCOME)) else outcome
    for marker, text in _FAILURES_FR:
        if marker.lower() in name.lower():
            return text
    return f"erreur {name}" if name else "erreur"


def _his(outcome: str) -> bool:
    """L'issue dit-elle quelque chose du fournisseur ? Non pour un appel arrêté de ce côté-ci (``_NOT_THE_PROVIDER``)
    ni pour un refus d'avance (``held:…`` : rien n'est parti, ADR 0127)."""
    return outcome not in _NOT_THE_PROVIDER and not outcome.startswith(HELD_OUTCOME)


def build_backend(name: str, spec: BackendSpec, *, relay: Any = None, relay_base: Any = None,
                  work_dir: Any = None, scope: Any = None) -> LLMBackend:
    # imports ici : chaque fournisseur tire son SDK, qui peut manquer (extra « llm »)
    if spec.kind == "claude_code":
        from mika.adapters.llm.claude_code import ClaudeCodeBackend  # noqa: PLC0415
        from mika.adapters.mcp.relay import Relay  # noqa: PLC0415

        # « is None », pas « or » : un relais sans session est vide, donc faux (``__len__``),
        # et « or » en créait un autre, jamais monté — la CLI recevait 404 sur le sien
        return ClaudeCodeBackend(spec.model, relay=relay if relay is not None else Relay(),
                                 relay_base=relay_base, name=name,
                                 auth=spec.auth, api_key=spec.api_key, claude_bin=spec.claude_bin,
                                 config_dir=spec.config_dir, work_dir=work_dir, quota_ceiling=spec.quota_ceiling,
                                 effort=spec.effort)
    if spec.kind == "codex":
        from mika.adapters.llm.cli_session import runtime_dir  # noqa: PLC0415
        from mika.adapters.llm.codex import CodexBackend  # noqa: PLC0415

        # son dossier d'appels à lui, à côté de celui de Claude Code : même portée (le dossier de données), autre
        # fournisseur — leurs relevés de quota ne se mêlent pas
        return CodexBackend(spec.model, name=name, codex_bin=spec.codex_bin, codex_home=spec.codex_home,
                            work_dir=runtime_dir(scope, "codex") if scope is not None else None,
                            quota_ceiling=spec.quota_ceiling, effort=spec.effort)
    if spec.kind == "claude":
        from mika.adapters.llm.claude import ClaudeBackend  # noqa: PLC0415

        return ClaudeBackend(spec.api_key, spec.model, cache_ttl=spec.cache_ttl, temperature=spec.temperature,
                             name=name, workspace=spec.workspace, effort=spec.effort)
    if spec.native_openai:
        from mika.adapters.llm.openai_responses import OpenAIResponsesBackend  # noqa: PLC0415

        return OpenAIResponsesBackend(spec.api_key, spec.model, temperature=spec.temperature, name=name,
                                      effort=spec.effort)
    if spec.kind == "openai":
        from mika.adapters.llm.openai_compat import OpenAICompatBackend  # noqa: PLC0415

        return OpenAICompatBackend(spec.api_key, spec.model, base_url=spec.base_url or None,
                                   temperature=spec.temperature, name=name)
    if spec.kind == "ollama":
        from mika.adapters.llm.ollama import OllamaBackend  # noqa: PLC0415

        return OllamaBackend(spec.model, host=spec.host or "http://localhost:11434", think=spec.think,
                             max_reply_tokens=spec.max_output_tokens or spec.max_reply_tokens or 768,
                             temperature=spec.temperature, name=name, context_tokens=spec.context_tokens)
    from mika.adapters.llm.ollama import OllamaCloudBackend  # noqa: PLC0415

    return OllamaCloudBackend(spec.model, spec.api_key, host=spec.host or "https://ollama.com", think=spec.think,
                              max_reply_tokens=spec.max_output_tokens or spec.max_reply_tokens or 2048,
                              temperature=spec.temperature,
                              name=name, context_tokens=spec.context_tokens)


def price_kind(spec: BackendSpec) -> str:
    """Le tarif d'un fournisseur : Claude Code sur l'abonnement et Codex (ChatGPT) ne se paient pas au jeton."""
    if spec.kind == "claude_code":
        return "claude_code" if spec.auth == "abonnement" else "claude"
    if spec.kind == "openai" and not spec.native_openai:
        return "openai_compatible"
    return spec.kind


def build_gateway(cfg: LLMConfig, clock: Clock, *, on_trace: Callable[[LLMTrace], None] | None = None,
                  make: Callable[[str, BackendSpec], LLMBackend] | None = None, relay: Any = None,
                  relay_base: Any = None, work_dir: Any = None, scope: Any = None) -> Gateway:
    if make is None:
        def make(name: str, spec: BackendSpec) -> LLMBackend:
            return build_backend(name, spec, relay=relay, relay_base=relay_base, work_dir=work_dir, scope=scope)
    backends = {name: make(name, spec) for name, spec in sorted(cfg.backends.items())}
    for name, spec in sorted(cfg.backends.items()):
        if spec.kind in THINKING_KINDS and spec.context_tokens // 2 < THINKING_OUTPUT_TOKENS:
            log.warning("fournisseur « %s » : un contexte de %d jetons ne laisse que %d jetons à son prompt — son "
                        "modèle réserve jusqu'à %d jetons de sortie, au plus la moitié du contexte ; compter %d au "
                        "moins (réglage « Contexte »)", name, spec.context_tokens,
                        spec.context_tokens - spec.context_tokens // 2, THINKING_OUTPUT_TOKENS,
                        THINKING_CONTEXT_TOKENS)
    slots = {name: spec.slots or (1 if spec.local else 4) for name, spec in cfg.backends.items()}
    preempt = frozenset(name for name, spec in cfg.backends.items() if slots[name] == 1)
    return Gateway(backends, dict(cfg.routes), clock=clock, voice_roles=frozenset(str(r) for r in VOICE_ROLES),
                   fallbacks={str(k): str(v) for k, v in FALLBACKS.items()}, slots=slots, preempt=preempt,
                   on_trace=on_trace, pricing={n: (price_kind(s), s.cache_ttl) for n, s in cfg.backends.items()},
                   limits={n: s.limits for n, s in cfg.backends.items()}, efforts=dict(cfg.efforts))


class LiveGateway:
    """La passerelle en service, remplaçable sans redémarrer (nouvelle clé,
    nouveau modèle). Sans configuration, tout appel échoue proprement. Une boucle
    d'outils ouverte finit sur la passerelle où elle a commencé : remplacée, celle-ci
    sert encore ses boucles (et ses appels en cours), puis s'efface (ADR 0142)."""

    def __init__(self, gateway: Gateway | None = None) -> None:
        self._inner = gateway
        #: les passerelles remplacées qui tiennent encore quelque chose (``Gateway.busy``)
        self._retired: list[Gateway] = []
        self._closing = Closing()
        self._trials: dict[Gateway, int] = {}
        self.traces: deque[LLMTrace] = deque(maxlen=TRACES_KEPT)

    def set(self, gateway: Gateway | None) -> None:
        old, self._inner = self._inner, gateway
        if old is not None and old is not gateway:
            self._retired.append(old)
        self._prune()

    def _prune(self) -> None:
        old = self._retired
        self._retired = [g for g in old if g is not self._inner and (g.busy() or g in self._trials)]
        if len(old) != len(self._retired):
            active = {id(b) for g in (*self._retired, self._inner) if g for b in g.backends.values()}
            retired = {id(b): b for g in old for b in g.backends.values() if id(b) not in active}
            self._closing.retire(retired.values())

    def _serving(self, req: LLMRequest) -> Gateway | None:
        """La passerelle de ``req`` : celle d'avant qui tient sa boucle ouverte, sinon celle en service."""
        return next((g for g in self._retired if g.continues(req)), self._inner)

    def budget(self, role: str, max_tokens: int) -> Budget:
        return self._inner.budget(role, max_tokens) if self._inner is not None else LLMLimits().budget(max_tokens)

    def output_tokens(self, req: LLMRequest) -> int:
        """Le plafond de sortie effectif de ``req`` chez la passerelle qui la servira (``Gateway.output_tokens``) ;
        ``req.max_tokens`` sans passerelle."""
        gateway = self._serving(req)
        return gateway.output_tokens(req) if gateway is not None else req.max_tokens

    @property
    def configured(self) -> bool:
        """Peut-elle parler ? Le rôle « répondre » se résout vers un fournisseur déclaré. Un fournisseur
        déclaré sans rôle ne suffit pas : chaque tour échouerait."""
        return bool(self.serving(REPLY))

    def serving(self, role: str) -> str:
        """Le fournisseur qui sert vraiment ce rôle (replis compris) ; « » : aucun."""
        if self._inner is None:
            return ""
        try:
            return self._inner.resolve(role)
        except UnconfiguredRole:
            return ""

    def held(self, role: str, priority: int = 1) -> str:
        """Un appel de ce rôle serait-il refusé d'avance (``Gateway.held``) ? « » : il passerait."""
        return self._inner.held(role, priority) if self._inner is not None else ""

    def holding(self) -> list[tuple[str, str]]:
        """Les fournisseurs qui refusent en ce moment leurs appels de fond (``Gateway.holding``)."""
        return self._inner.holding() if self._inner is not None else []

    def out_of_credit(self) -> list[tuple[str, int]]:
        """Les fournisseurs à court de crédit (``Gateway.out_of_credit``, ADR 0325)."""
        return self._inner.out_of_credit() if self._inner is not None else []

    def signed_out(self) -> list[tuple[str, int]]:
        """Les fournisseurs dont le compte n'est plus connecté (``Gateway.signed_out``, ADR 0397)."""
        return self._inner.signed_out() if self._inner is not None else []

    def spend_limited(self) -> list[tuple[str, int]]:
        return self._inner.spend_limited() if self._inner is not None else []

    def failing(self, role: str, now: int, window_us: int) -> tuple[str, int, str] | None:
        """Le fournisseur de ce rôle ne répond plus : ses derniers appels (dans ``window_us``) ont tous échoué,
        sans un succès depuis. Rend ``(fournisseur, depuis quand, cause)`` — la cause en mots —, ou ``None``
        (il répond, ou personne ne l'a appelé récemment). Une annulation, une préemption ou un refus d'avance
        (``held:…``, ADR 0127) ne compte pas : ce n'est pas le fournisseur qui a manqué."""
        since, backend, cause = 0, "", ""
        for tr in reversed(list(self.traces)):  # une copie : un appel peut s'ajouter pendant la lecture
            if tr.role != role or not _his(tr.outcome):
                continue
            if now - tr.at > window_us or tr.outcome == "ok":
                break
            since, backend, cause = tr.at, backend or tr.backend, cause or failure_fr(tr.outcome)
        return (backend, since, cause) if since else None

    def failing_backends(self, now: int, window_us: int) -> list[tuple[str, int, str, int]]:
        """Les fournisseurs qui ne répondent plus, quel que soit le rôle (ADR 0325) : ceux dont les derniers appels
        (dans ``window_us``) ont tous échoué, sans un succès depuis. Pour chacun ``(fournisseur, depuis quand,
        cause, échecs d'affilée)``, la cause en mots, le plus anciennement en panne d'abord. Ne comptent ni ce que
        ``failing`` écarte, ni un appel que son épisode n'avait plus le temps de faire (``expired`` : il n'est pas
        parti)."""
        streaks: dict[str, tuple[int, str, int]] = {}
        answered: set[str] = set()
        for tr in reversed(list(self.traces)):  # une copie : un appel peut s'ajouter pendant la lecture
            if now - tr.at > window_us:
                break
            if tr.backend in answered or tr.outcome == "expired" or not _his(tr.outcome):
                continue
            if tr.outcome == "ok":
                answered.add(tr.backend)
                continue
            _since, cause, n = streaks.get(tr.backend, (0, failure_fr(tr.outcome), 0))
            streaks[tr.backend] = (tr.at, cause, n + 1)
        return sorted(((name, since, cause, n) for name, (since, cause, n) in streaks.items()),
                      key=lambda row: (row[1], row[0]))

    def routes(self) -> Mapping[str, str]:
        return dict(self._inner.routes) if self._inner is not None else {}

    def status(self) -> list[dict[str, Any]]:
        """L'état vivant de chaque fournisseur (vide sans configuration)."""
        return self._inner.status() if self._inner is not None else []

    def effort_of(self, role: str) -> tuple[str, bool]:
        """L'effort d'un appel de ce rôle qui n'en demande pas, et s'il est le sien (``Gateway.effort_of``)."""
        return self._inner.effort_of(role) if self._inner is not None else ("", False)

    def resolution(self) -> dict[str, str]:
        """Rôle → fournisseur qui le sert vraiment (« » : aucun), pour chaque ``Role`` (``Gateway.resolution``)."""
        return self._inner.resolution() if self._inner is not None else dict.fromkeys((str(r) for r in Role), "")

    def is_voice(self, role: str) -> bool:
        return role in {str(r) for r in VOICE_ROLES}

    def defers_tools(self, role: str) -> bool:
        """Le fournisseur de ce rôle sait-il différer des outils (``Gateway.defers_tools``) ? Sans configuration :
        oui (l'appel échouera de toute façon). Sans ce relais, le pipeline n'avait rien à demander et concluait
        « oui » : Ollama recevait tous ses outils *et* « ils ne sont pas chargés, cherche-les » (2026-10-04)."""
        return self._inner.defers_tools(role) if self._inner is not None else True

    async def call(self, req: LLMRequest) -> LLMResponse:
        if self.is_voice(req.role) and req.persona is None:
            raise MissingPersona(f"le rôle voix « {req.role} » exige une persona")
        gateway = self._serving(req)
        if gateway is None:
            raise UnconfiguredRole(req.role)
        try:
            return await gateway.call(req)
        finally:
            self._prune()

    async def try_on(self, name: str, req: LLMRequest) -> Trial:
        """Un essai de la console sur le fournisseur ``name`` (voir ``Gateway.try_on``)."""
        if self._inner is None:
            return Trial(name, error="aucun modèle n'est configuré")
        gateway = self._inner
        self._trials[gateway] = self._trials.get(gateway, 0) + 1
        try:
            return await gateway.try_on(name, req)
        finally:
            self._trials[gateway] -= 1
            if not self._trials[gateway]:
                del self._trials[gateway]
            self._prune()

    def carries(self, req: LLMRequest) -> bool:
        """Le fournisseur de la boucle de ``req`` tient-il déjà son fil (``Gateway.carries``) ; faux sans passerelle."""
        gateway = self._serving(req)
        return gateway.carries(req) if gateway is not None else False

    def release(self, call_id: str) -> None:
        """La boucle d'outils ``call_id`` est finie (voir ``Gateway.release``), où qu'elle ait tourné."""
        for gateway in (*self._retired, self._inner):
            if gateway is not None:
                gateway.release(call_id)
        self._prune()

    async def aclose(self) -> None:
        """Arrête ce que les fournisseurs tiennent encore (les CLI de Claude Code), ceux d'avant compris."""
        remaining = {id(b): b for g in (*self._retired, self._inner) if g for b in g.backends.values()}
        self._retired.clear()
        self._inner = None
        await self._closing.finish(remaining.values())
