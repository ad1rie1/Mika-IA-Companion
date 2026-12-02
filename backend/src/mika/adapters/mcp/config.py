"""La configuration des serveurs MCP branchés (ADR 0064) : un enregistrement par serveur, dans les réglages (ses
secrets scellés), jamais dans le journal ; le hub la relit à chaque usage.

Ce que l'opérateur dit d'abord, c'est **à quoi sert le serveur, pour elle** : la ligne de son catalogue. Puis
comment le joindre (une adresse, ou une commande sur cette machine), qui peut quoi — ses lignes d'accès, lues de haut
en bas, et la ligne par défaut (ADR 0131) —, et ses bornes.

Son jeton, un en-tête ou une variable peuvent être **pris dans le coffre** (``vault``, ADR 0329) au lieu d'être
collés : une entrée du coffre de qui l'a branché, que le hub ouvre au moment de se connecter. Ce que la fiche en garde
n'est qu'une référence (le numéro de l'entrée, son coffre), jamais la valeur.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mika.kernel.codec import canonical_json
from mika.kernel.forms import Knob
from mika.ports.mcp import KEEPS
from mika.vocab.access import POLICIES, Keep, Policy, ToolRule

#: le nom d'un serveur : il entre dans le nom de ses outils (``mcp_<serveur>_<outil>``) et de son lot
SERVER_NAME = re.compile(r"[a-z][a-z0-9_]{0,23}")
SERVER_NAME_RULE = "des minuscules, chiffres et _ (24 au plus), en commençant par une lettre"
#: la famille de lots (``mcp.<serveur>``) et le préfixe des noms d'outils
FAMILY = "mcp"
#: un nom d'outil chez elle : ce qu'acceptent les fournisseurs
_UNSAFE = re.compile(r"[^A-Za-z0-9_-]")
MAX_TOOL_NAME = 64
#: les suffixes d'un nom de machine du réseau local
LOCAL_SUFFIXES = (".local", ".lan", ".home", ".home.arpa", ".internal", ".localdomain")
#: une description de serveur ou d'outil au-delà : coupée (une donnée venue d'ailleurs)
MAX_DESCRIPTION = 1024
#: un schéma d'arguments au-delà : l'outil est refusé (le budget du prompt le paierait à chaque épisode)
MAX_SCHEMA = 16_384
#: des réglages d'un serveur qui ne sont plus : une configuration gardée qui les porte se lit sans eux — ce qu'elle
#: lit d'une réponse est borné par l'épisode, pas par le serveur (ADR 0163)
RETIRED = frozenset({"max_result_chars"})

TRANSPORTS = (("distant", "à une adresse (HTTP)"), ("local", "sur cette machine (une commande)"))
AUTHS = (("aucune", "aucune"), ("bearer", "jeton (Authorization: Bearer …)"), ("entete", "un en-tête nommé"))
NETWORKS = (("aucun", "aucun réseau"), ("isole", "réseau isolé (Internet, jamais cette machine ni le réseau local)"))

_LOCAL = ((("transport", ("local",)),))
_REMOTE = ((("transport", ("distant",)),))


class AccessRule(ToolRule):
    """Une ligne d'accès aux outils d'un serveur (ADR 0131, 0133, 0134), telle qu'elle est rangée : qui, par où,
    quand, ce qu'elle fait d'un outil qui lit et d'un outil qui agit, ce qu'elle en garde, et ses outils (vide :
    tous) — le cadre commun (``vocab.access.ToolRule``)."""


#: à qui est un service (ADR 0192) : une personne qui a un compte, par la clé de sa personne
OWNER = re.compile(r"^personne:[A-Za-z0-9_.:@-]{1,120}$")

#: où va un secret pris dans le coffre (ADR 0329) : le jeton de l'authentification, un en-tête nommé, une variable
VAULT_TOKEN, VAULT_HEADER, VAULT_VAR = "jeton", "entete:", "variable:"
VAULT_TARGET = re.compile(r"^(jeton|entete:[A-Za-z0-9-]{1,64}|variable:[A-Za-z_][A-Za-z0-9_]{0,63})$")
#: les secrets d'un service pris dans le coffre, au plus
VAULT_MAX = 20


class VaultSecret(BaseModel):
    """Un secret d'un service pris dans le coffre (ADR 0329) au lieu d'être collé : où il va (``target`` : le jeton,
    ``entete:<Nom>``, ``variable:<NOM>``), l'entrée (son numéro dans la base du coffre), le coffre où elle est
    (``owner`` : « personne:<clé> », celui de qui l'a branché — le propriétaire du service quand il en a un), pour un
    en-tête ce qui précède la valeur (« Bearer »), et l'hôte de l'adresse du service quand on l'a choisie (``host`` ;
    vide : un service lancé ici) — une adresse qui mène ailleurs ne l'emporte pas sans qu'on la redonne (ADR 0236).
    Aucune valeur : le hub ouvre l'entrée en se connectant."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    target: str
    entry: int = Field(ge=1)
    owner: str
    prefix: str = Field(default="", max_length=40)
    host: str = Field(default="", max_length=260)

    @model_validator(mode="after")
    def _shape(self) -> VaultSecret:
        if not VAULT_TARGET.fullmatch(self.target):
            raise ValueError("pris dans le coffre : « jeton », « entete:<Nom> » ou « variable:<NOM> »")
        if not OWNER.fullmatch(self.owner):
            raise ValueError("pris dans le coffre : le coffre de qui, « personne:<clé> »")
        if any(c in self.prefix for c in "\r\n") or (self.prefix and not self.target.startswith(VAULT_HEADER)):
            raise ValueError("pris dans le coffre : un préfixe d'une ligne, pour un en-tête seulement")
        return self


class McpServer(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    purpose: Annotated[str, Knob(
        label="À quoi il sert, pour elle", widget="textarea", group="Pour elle", advanced=False, order=5,
        help="Une phrase qu'elle lira dans son catalogue d'outils (« la météo et les prévisions d'une ville »). "
             "Obligatoire : sans elle, elle ne saurait pas quand s'en servir.")] = ""
    when_to_use: Annotated[str, Knob(
        label="Quand s'en servir", widget="textarea", group="Pour elle", advanced=False, order=6,
        help="Facultatif : quand y penser, ou ne pas y penser (« seulement quand on lui parle d'une sortie »).")] = ""
    enabled: Annotated[bool, Knob(label="Actif", group="Pour elle", advanced=False, order=7,
                                  help="Décoché : il n'est ni joint ni offert ; ses réglages et ses outils "
                                       "approuvés restent.")] = True
    # ADR 0192 : chacun branche ses services MCP
    owner: Annotated[str, Knob(
        label="À qui", group="Pour elle", readonly=True, order=8,
        help="Branché par une personne, sous son propre compte : « personne:<clé> » ; vide, un des "
             "siens, réglé par un opérateur. Outils › Venus d'ailleurs et la fiche du service le disent par son nom. "
             "Ce qu'elle en fait reste dit par ses lignes d'accès.")] = ""
    transport: Annotated[Literal["distant", "local"], Knob(
        label="Où il tourne", group="Connexion", choices=TRANSPORTS, advanced=False, order=10,
        help="À une adresse (sur cette machine, ton réseau ou ailleurs), ou lancé ici par une commande, isolé.")] = \
        "distant"
    url: Annotated[str, Knob(
        label="Adresse", group="Connexion", advanced=False, order=11, only=_REMOTE,
        help="L'adresse MCP « streamable HTTP » (https://…/mcp). En http seulement vers cette machine ou ton "
             "réseau local : le jeton passerait en clair.")] = ""
    auth: Annotated[Literal["aucune", "bearer", "entete"], Knob(
        label="Authentification", group="Connexion", choices=AUTHS, order=12, only=_REMOTE)] = "aucune"
    token: Annotated[str, Knob(
        label="Jeton", group="Connexion", secret=True, order=13, only_any=((("auth", ("bearer", "entete")),),),
        help="Chiffré, jamais réaffiché ; vide : inchangé.")] = ""
    header: Annotated[str, Knob(
        label="Nom de l'en-tête", group="Connexion", order=14, only=(("auth", ("entete",)),),
        help="Celui qui porte le jeton (X-API-Key…).")] = "X-API-Key"
    secret_headers: Annotated[str, Knob(
        label="En-têtes", group="Connexion", secret=True, order=15, only=_REMOTE,
        help="« Nom: valeur », un par ligne ou séparés par « ; » (comme Claude Code). Chiffrés, jamais réaffichés ; "
             "vide : inchangés.")] = ""
    vault: Annotated[tuple[VaultSecret, ...], Knob(
        label="Pris dans le coffre", group="Connexion", order=16,
        help="Le jeton, un en-tête ou une variable pris dans une entrée du coffre de qui l'a branché, au lieu d'être "
             "collés : ouverte au moment de se connecter, quel que soit ce qu'elle en fait ; le service figure sur "
             "l'entrée et chaque connexion s'inscrit à son historique. Pris dans le coffre, il passe avant ce qui est "
             "collé.")] = ()
    ca_file: Annotated[str, Knob(
        label="Autorité de certification", group="Connexion", order=15, only=_REMOTE,
        help="Le chemin d'un certificat d'autorité (.pem) pour un serveur de ton réseau signé par ta propre "
             "autorité ; vide : les autorités du système.")] = ""
    command: Annotated[str, Knob(
        label="Commande", group="Sur cette machine", advanced=False, order=20, only=_LOCAL,
        help="Le programme à lancer (npx, uvx, python3, ou un chemin dans son dossier). Il tourne isolé : /usr "
             "en lecture, son dossier à lui, rien d'autre.")] = ""
    args: Annotated[tuple[str, ...], Knob(
        label="Arguments", group="Sur cette machine", order=21, only=_LOCAL,
        help="Un par ligne.")] = ()
    env: Annotated[tuple[str, ...], Knob(
        label="Variables", group="Sur cette machine", order=22, only=_LOCAL,
        help="Une par ligne : NOM=valeur. Rien n'est hérité de l'environnement du serveur.")] = ()
    secret_env: Annotated[str, Knob(
        label="Variables secrètes", group="Sur cette machine", secret=True, order=23, only=_LOCAL,
        help="NOM=valeur, séparées par « ; ». Chiffrées, jamais réaffichées ; vide : inchangées.")] = ""
    network: Annotated[Literal["aucun", "isole"], Knob(
        label="Réseau", group="Sur cette machine", choices=NETWORKS, order=24, only=_LOCAL,
        help="Isolé : il peut aller sur Internet, jamais sur cette machine ni sur ton réseau local.")] = "aucun"
    shared: Annotated[tuple[str, ...], Knob(
        label="Dossiers partagés", group="Sur cette machine", order=25, only=_LOCAL,
        help="Un chemin absolu par ligne, en lecture seule ; « chemin:rw » pour qu'il puisse y écrire.")] = ()
    in_hand: Annotated[bool, Knob(label="En main", group="Ses outils", order=36,
                                  help="Décoché (conseillé) : ses outils sont à la demande, elle les cherche par ce "
                                       "qu'ils font quand elle en a besoin.")] = False
    access: Annotated[tuple[AccessRule, ...], Knob(
        label="Accès à ses outils", group="Accès", order=37,
        help="Les lignes se lisent de haut en bas : pour un outil, la première qui le concerne (qui, quand, ses "
             "outils) décide ; aucune, c'est la ligne par défaut. Jamais dans un salon ni avec une inconnue.")] = ()
    default_read: Annotated[Policy, Knob(label="Par défaut, un outil qui lit", group="Accès", choices=POLICIES,
                                         order=38)] = "non"
    default_act: Annotated[Policy, Knob(label="Par défaut, un outil qui agit", group="Accès", choices=POLICIES,
                                        order=39)] = "non"
    default_keep: Annotated[Keep, Knob(label="Par défaut, ce qu'elle en garde", group="Accès", choices=KEEPS,
                                       order=40)] = "rien"
    timeout_s: Annotated[float, Knob(label="Délai d'un appel", group="Bornes", lo=1, hi=300, unit="s",
                                     order=40)] = 30.0
    max_calls: Annotated[int, Knob(label="Appels par épisode (par outil)", group="Bornes", lo=1, hi=20,
                                   help="Le mode pro le relève : autant d'appels que de tours d'outils.",
                                   order=41)] = 3
    breaker: Annotated[int, Knob(label="Pannes d'affilée avant de le couper", group="Bornes", lo=1, hi=20,
                                 order=43)] = 3

    @model_validator(mode="before")
    @classmethod
    def _without_retired(cls, data: Any) -> Any:
        """Un réglage retiré, encore dans une configuration gardée, ne la rend pas illisible.

        La forme qu'il lit : un serveur d'avant l'ADR 0163 (2026-10-30), qui porte encore « Réponse lue »
        (``max_result_chars``, ``RETIRED``) ; il se lit sans lui. Sans ce lecteur, ``ToolsSettings.mcp`` jugerait
        ce serveur illisible et l'ignorerait (un champ inconnu est refusé) : il ne part qu'après une révision de
        données de la base ``mind`` qui aura réécrit les réglages gardés à la forme du jour (audit du 2026-11-05)."""
        return {k: v for k, v in data.items() if k not in RETIRED} if isinstance(data, dict) else data

    @model_validator(mode="after")
    def _owner(self) -> McpServer:
        if self.owner and not OWNER.fullmatch(self.owner):
            raise ValueError("« à qui » : vide (un des siens) ou « personne:<clé> »")
        return self

    @model_validator(mode="after")
    def _vault(self) -> McpServer:
        """Ce qui est pris dans le coffre : une cible chacun, qui va avec la façon de le joindre, et le coffre de son
        propriétaire quand il en a un (ADR 0329)."""
        targets = [v.target for v in self.vault]
        if len(targets) > VAULT_MAX:
            raise ValueError(f"pris dans le coffre : {VAULT_MAX} au plus")
        if len(set(targets)) != len(targets):
            raise ValueError("pris dans le coffre : chaque jeton, en-tête ou variable une fois")
        host = "" if self.local else url_hostname(self.url)
        for v in self.vault:
            if v.host != host:
                raise ValueError("pris dans le coffre : choisi pour une autre adresse — redonne-le pour celle-ci")
            if v.target == VAULT_TOKEN and (self.local or self.auth == "aucune"):
                raise ValueError("pris dans le coffre : un jeton va avec une authentification (jeton ou en-tête nommé)")
            if v.target.startswith(VAULT_HEADER) and self.local:
                raise ValueError("pris dans le coffre : un en-tête va à un service joint par son adresse")
            if v.target.startswith(VAULT_VAR) and not self.local:
                raise ValueError("pris dans le coffre : une variable va à un service lancé ici")
            if self.owner and v.owner != self.owner:
                raise ValueError("pris dans le coffre : une entrée du coffre de qui l'a branché, rien d'autre")
        return self

    @property
    def local(self) -> bool:
        return self.transport == "local"

    def problems(self) -> list[str]:
        """Ce qui l'empêche de servir (vide : prêt)."""
        out = []
        if len(self.purpose.strip()) < 8:
            out.append("dis à quoi il sert, pour elle (une phrase)")
        if self.local:
            if not self.command.strip():
                out.append("une commande à lancer")
            out += [f"variable « {line[:30]} » : NOM=valeur" for line in self.env if not ENV_LINE.fullmatch(line)]
            out += [f"dossier partagé « {line[:60]} » : un chemin absolu" for line in self.shared
                    if not shared_path(line)[0].startswith("/")]
        else:
            out += url_problems(self.url)
            if self.auth != "aucune" and not self.token and not self.from_vault(VAULT_TOKEN):
                out.append("un jeton")
            if self.auth == "entete" and not HEADER.fullmatch(self.header):
                out.append("un nom d'en-tête (lettres, chiffres, -)")
            out += [f"en-tête « {part.split(':')[0].strip()[:30]} » : Nom: valeur" for part in _header_lines(
                self.secret_headers) if not HEADER.fullmatch(part.partition(":")[0].strip()) or ":" not in part]
        return out

    @property
    def ready(self) -> bool:
        return not self.problems()

    def from_vault(self, target: str) -> VaultSecret | None:
        """Ce qui est pris dans le coffre pour cette cible (``jeton``, ``entete:<Nom>``, ``variable:<NOM>``)."""
        return next((v for v in self.vault if v.target == target), None)

    def headers(self) -> dict[str, str]:
        """Les en-têtes de chaque requête : les siens (``secret_headers``), puis le jeton de son authentification —
        ce qui est collé ; ce qui est pris dans le coffre, le hub l'ajoute en se connectant (``McpHub``)."""
        out = {}
        for part in _header_lines(self.secret_headers):
            name, sep, value = part.partition(":")
            if sep and HEADER.fullmatch(name.strip()):
                out[name.strip()] = value.strip()
        if self.auth == "bearer" and self.token:
            out["Authorization"] = f"Bearer {self.token}"
        elif self.auth == "entete" and self.token:
            out[self.header] = self.token
        return out

    def secret_vars(self) -> dict[str, str]:
        out = {}
        for part in self.secret_env.split(";"):
            if "=" in part:
                k, _, v = part.strip().partition("=")
                if ENV_NAME.fullmatch(k.strip()):
                    out[k.strip()] = v
        return out

    def connection(self) -> str:
        """Ce qui décide d'une connexion (une session ouverte avec d'autres réglages est fermée)."""
        data = self.model_dump(include={"transport", "url", "auth", "token", "header", "secret_headers", "ca_file",
                                        "command", "args", "env", "secret_env", "network", "shared", "vault"})
        return hashlib.sha256(canonical_json(data).encode()).hexdigest()


def _header_lines(raw: str) -> list[str]:
    """Les en-têtes écrits « Nom: valeur », un par ligne ou séparés par « ; »."""
    return [p.strip() for p in re.split(r"[;\n]", raw or "") if p.strip()]


ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
ENV_LINE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}=.*")
HEADER = re.compile(r"[A-Za-z0-9-]{1,64}")


def shared_path(line: str) -> tuple[str, bool]:
    """(chemin, écriture permise) d'une ligne « chemin » ou « chemin:rw »."""
    line = line.strip()
    if line.endswith(":rw"):
        return line[:-3], True
    if line.endswith(":ro"):
        return line[:-3], False
    return line, False


def private_host(host: str) -> bool:
    """Une machine de ce côté-ci : cette machine, une adresse privée, un nom du réseau local."""
    host = host.strip("[]").lower()
    if host in ("localhost", "localhost.localdomain") or host.endswith(LOCAL_SUFFIXES) or (host and "." not in host
                                                                                          and ":" not in host):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return private_ip(ip)


def private_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None:
        ip = mapped
    return ip.is_loopback or ip.is_private or ip.is_link_local


def url_hostname(url: str) -> str:
    """L'hôte d'une adresse, en minuscules ; vide si elle est illisible."""
    try:
        return (urlsplit(url.strip()).hostname or "").lower()
    except ValueError:
        return ""


def url_problems(url: str) -> list[str]:
    url = url.strip()
    if not url:
        return ["une adresse"]
    try:
        parts = urlsplit(url)
    except ValueError:
        return ["une adresse lisible"]
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return ["une adresse http(s)://…"]
    if parts.username or parts.password:
        return ["pas d'identifiants dans l'adresse (le jeton a son champ)"]
    if parts.scheme == "http" and not private_host(parts.hostname):
        return ["http seulement vers cette machine ou ton réseau local (ailleurs : https)"]
    return []


class McpConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    servers: Annotated[dict[str, McpServer], Knob(
        label="Serveurs", noun="un serveur", advanced=False, order=10, key_pattern=SERVER_NAME, key_rule=SERVER_NAME_RULE,
        help=f"Chaque serveur MCP dont elle peut utiliser les outils. La clé est un nom court ({SERVER_NAME_RULE}) : "
             "il entre dans le nom de ses outils.")] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _keys(self) -> McpConfig:
        bad = [k for k in self.servers if not SERVER_NAME.fullmatch(k)]
        if bad:
            raise ValueError(f"nom de serveur invalide : « {bad[0][:40]} » ({SERVER_NAME_RULE})")
        return self


# ── ce que le hub garde de chaque outil approuvé ──────────────────────────


class StoredReview(BaseModel):
    """Une décision de l'opérateur sur un outil, telle qu'elle est rangée (``mcp_tools``)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    fingerprint: str
    enabled: bool = False
    nature: Literal["lecture", "action"] = "lecture"
    description: str = ""
    server_description: str = ""
    title: str = ""
    schema_: dict[str, Any] = Field(default_factory=dict, alias="schema")
    by: str = ""
    at: int = 0


def valid_choice(value: str, choices: tuple[tuple[str, str], ...]) -> bool:
    return value in {k for k, _ in choices}


# ── noms et empreintes ────────────────────────────────────────────────────


def fingerprint(name: str, description: str, schema: Any, annotations: Any) -> str:
    """L'empreinte de ce qu'un outil dit être : un changement de l'un des quatre le suspend."""
    raw = canonical_json({"name": name, "description": description, "schema": schema or {},
                          "annotations": annotations or {}})
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


def tool_name(server: str, remote: str, taken: set[str] | None = None) -> str:
    """Son nom chez elle : ``mcp_<serveur>_<outil>``, des caractères qu'acceptent les fournisseurs, 64 au plus ;
    une collision (deux noms que le nettoyage rend égaux, un nom trop long) prend une empreinte."""
    base = f"{FAMILY}_{server}_{_UNSAFE.sub('_', remote)}"
    taken = taken if taken is not None else set()
    if len(base) <= MAX_TOOL_NAME and base not in taken:
        return base
    digest = hashlib.sha256(f"{server}/{remote}".encode()).hexdigest()[:8]
    return f"{base[:MAX_TOOL_NAME - 9]}_{digest}"
