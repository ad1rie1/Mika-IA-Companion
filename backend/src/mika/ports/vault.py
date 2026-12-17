"""Le port du coffre (ADR 0329) : les mots de passe de chacun, scellés par la clé du serveur, dont Mika se sert sans
les voir.

« Journaliser l'esprit, pas le monde » : le coffre vit dans sa base (``vault``), hors du journal, comme l'agenda. Un
secret n'en sort que par une référence (ADR 0311) : rien de ce qui est scellé n'entre dans un événement, un fait, un
outil, un prompt ou les paramètres d'un plugin.

- **Une entrée** (``Entry``) est à une personne qui a un compte (``owner`` : sa clé dans l'identité, sans
  ``personne:``). Elle a une sorte (``ENTRY_KINDS`` : un identifiant, une clé d'API, une note sécurisée, une clé SSH), un nom, une clé
  pour le code (``key`` : ``edf``, unique dans le coffre de son propriétaire, ``KEY``), une catégorie, un identifiant
  en clair, ses sites (les hôtes vers lesquels sa valeur peut partir : ``edf.fr``, ``*.edf.fr``), des champs en plus
  (un code PIN, une question secrète : chacun scellé ou non), un favori, le niveau propre de Mika (``None`` : celui de
  sa catégorie). Ce que le port en rend ne porte **aucune valeur scellée** : la valeur (le mot de passe, la clé, le
  texte d'une note), ses notes, la graine de son code 2FA, un champ scellé et ses versions restent dans l'adaptateur.
- **Ouvrir** une valeur scellée ne se fait que par une famille de méthodes, ``unseal*`` (révéler une valeur, un champ,
  une version ; calculer le code 2FA du moment). Seuls l'appellent un adaptateur qui s'en sert au moment d'envoyer (la
  Forge, le hub MCP) ou une route de l'API par personne, à la session du propriétaire ou d'une personne à qui l'entrée
  est partagée — **jamais le plugin, jamais pour un outil** : ce qu'un outil rend va au prompt. Chaque appel s'inscrit
  à l'historique de l'entrée.
- **Les quatre niveaux de Mika** (``LEVELS``) : invisible, elle le connaît (nom, sites, identifiant), elle s'en sert
  sur ton accord, elle s'en sert seule. Une catégorie en a un par défaut ; une entrée peut avoir le sien. Le même jeu
  sert au contrat (``contracts/vault.py::VaultRule``) : c'est la ligne par défaut du tableau de droits de la sorte
  ``coffres`` (ADR 0316) ; son calcul viendra avec le plugin.
- **Les versions** : les ``VERSIONS_MAX`` dernières valeurs d'une entrée restent scellées, et se restaurent.
- **Le partage** (``Share``) d'une entrée ou d'une catégorie à une personne qui a un compte : ``utiliser`` (révéler,
  copier, remplir) ou ``modifier`` (en plus, changer la valeur). **Une carte** (``Card``) : une entrée tendue à une
  personne jusqu'à une échéance (24 h), sans partage durable. **Un lien** (``Link``) : une app de la Forge ou un
  service MCP que le propriétaire a accepté sur l'entrée.
- **L'historique** (``HistoryLine``) : qui (une personne, elle, un service), par où, quoi (``ACTIONS``), vers quel
  hôte, l'issue. Gardé un an (``HISTORY_KEEP_US``, réglable : la durée vient de l'appelant) ; supprimer une entrée
  l'efface avec ses versions, ses liens, ses partages et ses cartes.
- **La santé** (``HEALTH``) : faible, réutilisé (comparé dans l'adaptateur, sans que la valeur en sorte), ancien (plus
  d'un an sans changement), « 2FA possible ». **L'import** : lire un fichier (``ImportBatch``, jamais gardé), montrer
  un aperçu (``ImportPreview``), puis l'appliquer (``ImportPlan``).
- **Un hôte et les sites d'une entrée** se comparent par une fonction pure (``host_matches``) : la casse, le point
  final, le port, les noms internationaux (IDN) n'y changent rien, et ``edf.fr.evil.com`` n'est pas ``edf.fr``.

Le sceau (``Sealer``) est donné à l'adaptateur : la porte des réglages (``app/settings.py::SecretBox``), la même clé
que les secrets des réglages (``secret.key`` ou ``MIKA_SECRET_KEY``).

**Ce que l'hôte de la Forge demande** (``AppVault``, ``Released``) : pour une app, une référence puis, au moment
d'envoyer, les valeurs d'une requête vers un hôte — ou pourquoi non. Il est rempli dans ``app`` (le coffre de qui a
confié le projet de l'app, le niveau de Mika quand elle travaille seule, les accords demandés au journal), car un
adaptateur ne lit ni un plugin ni ce qu'elle vit.
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol
from urllib.parse import urlsplit

from mika.kernel.language import either
from mika.kernel.text import unaccented
from mika.vocab.access import ALONE, PERSON, SELF

# ── les sortes d'entrée ─────────────────────────────────────────────────────

#: un identifiant (identifiant, mot de passe, sites, code 2FA), une clé d'API (une valeur et ses sites), une note
#: sécurisée (un texte) : les sortes qui se tapent (``create``)
LOGIN, KEY, NOTE = "login", "cle", "note"
KINDS = (LOGIN, KEY, NOTE)
#: une clé SSH (ADR 0332) : la clé privée, sa phrase de passe, la clé publique et son empreinte. Elle ne se tape pas :
#: on la génère ou on l'importe (``generate_ssh_key``, ``import_ssh_key``)
SSH_KEY = "ssh"
ENTRY_KINDS = (*KINDS, SSH_KEY)
Kind = Literal["login", "cle", "note", "ssh"]
KIND_WORDS = {LOGIN: "Identifiant", KEY: "Clé d'API", NOTE: "Note sécurisée", SSH_KEY: "Clé SSH"}

# ── les niveaux de Mika ─────────────────────────────────────────────────────

#: ce qu'elle peut faire d'une entrée : rien (elle ignore qu'elle existe) ; la connaître (nom, sites, identifiant,
#: catégorie : elle peut la faire passer) ; s'en servir sur l'accord du propriétaire (une carte à chaque usage) ;
#: s'en servir seule. « seule » est celui de tout le moteur (``vocab.access.ALONE``)
INVISIBLE, KNOWS, ASK = "invisible", "connait", "accord"
LEVELS = ((INVISIBLE, "Invisible"), (KNOWS, "Le connaît"), (ASK, "Sur ton accord"), (ALONE, "S'en sert seule"))
LEVEL_WORDS = dict(LEVELS)
LEVEL_RANK = {INVISIBLE: 0, KNOWS: 1, ASK: 2, ALONE: 3}
Level = Literal["invisible", "connait", "accord", "seule"]
#: le niveau d'une catégorie neuve
NEW_CATEGORY_LEVEL = KNOWS


def effective_level(own: str | None, category: str | None) -> str:
    """Le niveau de Mika sur une entrée : le sien, sinon celui de sa catégorie ; sans l'un ni l'autre (une entrée
    hors catégorie), invisible — fermé par défaut."""
    if own in LEVEL_RANK:
        return str(own)
    return str(category) if category in LEVEL_RANK else INVISIBLE


# ── le partage ──────────────────────────────────────────────────────────────

#: un partage à une personne qui a un compte : s'en servir (révéler, copier, remplir) ; en plus, changer la valeur
USE, EDIT = "utiliser", "modifier"
SHARES = ((USE, "Utiliser"), (EDIT, "Modifier"))
SHARE_RANK = {"": 0, USE: 1, EDIT: 2}
ShareLevel = Literal["utiliser", "modifier"]
#: ce que dure une carte à usage limité, par défaut (µs) : 24 h
CARD_US = 24 * 3600 * 1_000_000

#: un lien : une app de la Forge, un service MCP
LINK_APP, LINK_SERVICE = "app", "mcp"
LINK_KINDS = (LINK_APP, LINK_SERVICE)

# ── l'historique ────────────────────────────────────────────────────────────

#: qui : une personne (sa clé), elle (``vocab.access.SELF``), un service MCP (``mcp:<nom>``)
SERVICE_PREFIX = "mcp:"
#: une personne oubliée (ADR 0329) : ses gestes restent dans l'historique des autres coffres, sous ce nom-là
FORGOTTEN = "~oubliee"
#: par où, quelques mots convenus (une app : ``app:<nom>`` ; un service : ``mcp:<nom>``) ; d'autres restent permis
VIA_WEB, VIA_ANDROID, VIA_CHAT, VIA_IMPORT, VIA_CONSOLE = "web", "android", "chat", "import", "console"
APP_PREFIX = "app:"

#: ce qui s'est passé. Un changement : créée, importée, modifiée (ce qui n'est pas la valeur), valeur changée,
#: restaurée, niveau de Mika changé, partagée, partage retiré, carte donnée, carte retirée, app ou service accepté,
#: retiré. Un usage : révélée, copiée, code 2FA montré, envoyée vers un hôte, passée par une carte du chat, accord
#: demandé, remplie (l'extension, plus tard).
CREATED, IMPORTED, CHANGED, VALUE, RESTORED, LEVEL = "creee", "importee", "modifiee", "valeur", "restauree", "niveau"
SHARED, UNSHARED, CARD_GIVEN, CARD_DROPPED = "partagee", "partage_retire", "carte", "carte_retiree"
LINKED, UNLINKED = "lien", "lien_retire"
REVEALED, COPIED, CODE, SENT, PASSED, ASKED, FILLED = ("revelee", "copiee", "code", "envoyee", "passee",
                                                      "accord_demande", "remplie")
CHANGE_ACTIONS = (CREATED, IMPORTED, CHANGED, VALUE, RESTORED, LEVEL, SHARED, UNSHARED, CARD_GIVEN, CARD_DROPPED,
                  LINKED, UNLINKED)
USE_ACTIONS = (REVEALED, COPIED, CODE, SENT, PASSED, ASKED, FILLED)
ACTIONS = (*CHANGE_ACTIONS, *USE_ACTIONS)
#: l'issue : faite, refusée (un hôte qui n'est pas un site de l'entrée, un accord refusé, un site qui répond 401), en
#: attente d'un accord ; vide : rien à dire
OK, REFUSED, WAITING = "ok", "refuse", "attente"
OUTCOMES = ("", OK, REFUSED, WAITING)
#: les filtres de l'historique : ses usages et ceux d'un service ; ceux des personnes ; les changements
BY_HER, BY_PEOPLE, BY_CHANGES = "elle", "personnes", "changements"
HISTORY_GROUPS = (BY_HER, BY_PEOPLE, BY_CHANGES)
#: ce que l'historique garde, par défaut (µs) : un an
HISTORY_KEEP_US = 365 * 24 * 3600 * 1_000_000

# ── la santé ────────────────────────────────────────────────────────────────

#: la force d'une valeur (une estimation locale)
WEAK, MEDIUM, STRONG = "faible", "moyenne", "forte"
STRENGTHS = (WEAK, MEDIUM, STRONG)
#: ce que la santé signale : faible, réutilisé ailleurs dans le coffre, ancien, un code 2FA possible et pas rangé
HEALTH_WEAK, HEALTH_REUSED, HEALTH_OLD, HEALTH_2FA = "faible", "reutilise", "ancien", "2fa"
HEALTH = (HEALTH_WEAK, HEALTH_REUSED, HEALTH_OLD, HEALTH_2FA)
#: « ancien » : pas changé depuis plus d'un an (µs)
OLD_US = 365 * 24 * 3600 * 1_000_000

# ── les bornes ──────────────────────────────────────────────────────────────

#: la clé pour le code : des minuscules, des chiffres, ``-`` et ``_``, 60 caractères au plus
KEY_MAX = 60
KEY_PATTERN = re.compile(r"[a-z0-9][a-z0-9_-]{0,59}")
NAME_MAX = 200
LOGIN_MAX = 400
SITES_MAX = 20
#: une valeur (un mot de passe, une clé, le texte d'une note), des notes
SECRET_MAX = 20_000
FIELDS_MAX = 30
FIELD_NAME_MAX = 100
#: les dernières valeurs d'une entrée gardées en versions
VERSIONS_MAX = 10
#: ce qu'une ligne d'historique dit en plus, en mots (jamais une valeur)
DETAIL_MAX = 200
CATEGORY_NAME_MAX = 80

#: le générateur : des caractères, ou une phrase de passe
CHARACTERS, PASSPHRASE = "caracteres", "phrase"
LENGTH_MIN, LENGTH_MAX = 8, 128
WORDS_MIN, WORDS_MAX = 3, 12

#: le rôle d'une catégorie que le serveur crée lui-même : « Serveurs » (ADR 0332), au premier besoin du bastion (une
#: clé SSH générée ou importée, un compte de machine) — Mika « sur ton accord », les entrées ``root`` invisibles. Le
#: rôle la retrouve même renommée ; supprimée, elle renaît au besoin suivant
SERVERS_ROLE = "serveurs"
SERVERS_CATEGORY = (either("Serveurs", "Servers"), "server", "ardoise", ASK)
#: l'identifiant dont une entrée de « Serveurs » naît invisible à Mika (sauf niveau donné)
ROOT_LOGIN = "root"

#: les catégories de départ d'un coffre : nom, icône, couleur, niveau de Mika (les papiers et la banque, invisibles).
#: Une fois créées, leur nom est à la personne : il naît dans la langue de l'installation, et n'en change plus
STARTERS = ((either("Personnel", "Personal"), "user", "indigo", KNOWS), (either("Travail", "Work"), "teams", "bleu", KNOWS),
            (either("Banque et papiers", "Bank and papers"), "shield", "vert", INVISIBLE),
            (either("Achats", "Shopping"), "tag", "ambre", KNOWS),
            (either("Réseaux sociaux", "Social media"), "at", "violet", KNOWS),
            (either("Développement", "Development"), "code", "sarcelle", KNOWS))


class VaultError(ValueError):
    """Un refus du coffre, en mots : une entrée inconnue, une clé déjà prise, un site illisible, une valeur qui ne
    s'ouvre plus (la clé du serveur a changé)."""


# ── ce que le port rend ─────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class ExtraField:
    """Un champ en plus d'une entrée : son numéro, son nom, s'il est scellé ; sa valeur s'il ne l'est pas (vide
    sinon : elle s'ouvre par ``unseal_field``)."""

    id: int
    name: str
    sealed: bool = False
    value: str = ""


@dataclass(frozen=True, slots=True)
class Entry:
    """Une entrée, sans aucune valeur scellée. ``level`` : le niveau propre de Mika (``None`` : celui de sa
    catégorie, ``effective_level``) ; ``revision`` : le numéro de la valeur en cours (1 à sa création) ;
    ``versions`` : combien d'anciennes valeurs sont gardées ; ``changed`` : quand la valeur a changé la dernière fois
    (µs) ; ``strength`` : sa force (vide : une note) ; ``twin`` : l'entrée déjà là dont un import l'a dite doublon
    (0 : aucune) ; ``icon`` : le nom de l'icône que son propriétaire lui a choisie (vide : ses initiales ; le jeu est
    celui des clients, le magasin ne le connaît pas, ADR 0330). Une clé SSH (``SSH_KEY``) dit sa clé publique (une
    ligne d'``authorized_keys``), son empreinte (``SHA256:…``) et si elle a une phrase de passe — sa clé privée et sa
    phrase restent scellées."""

    id: int
    owner: str
    key: str
    kind: str
    name: str
    category: int = 0
    login: str = ""
    sites: tuple[str, ...] = ()
    has_totp: bool = False
    has_notes: bool = False
    has_secret: bool = False
    fields: tuple[ExtraField, ...] = ()
    favorite: bool = False
    level: str | None = None
    created: int = 0
    updated: int = 0
    changed: int = 0
    revision: int = 1
    versions: int = 0
    strength: str = ""
    twin: int = 0
    icon: str = ""
    public_key: str = ""
    fingerprint: str = ""
    has_passphrase: bool = False


@dataclass(frozen=True, slots=True)
class Category:
    """Une catégorie d'un coffre : son nom, son icône, sa couleur, le niveau de Mika que ses entrées prennent par
    défaut, sa place ; ``role`` : celle que le serveur a créée lui-même (``SERVERS_ROLE``), vide pour les autres."""

    id: int
    owner: str
    name: str
    icon: str = ""
    color: str = ""
    level: str = NEW_CATEGORY_LEVEL
    position: int = 0
    created: int = 0
    role: str = ""


@dataclass(frozen=True, slots=True)
class Version:
    """Une ancienne valeur d'une entrée, sans elle : son numéro, quand elle a été posée, quand elle a été remplacée."""

    id: int
    entry: int
    number: int
    set_at: int = 0
    replaced_at: int = 0


@dataclass(frozen=True, slots=True)
class Share:
    """Le partage d'une entrée (``entry``) ou d'une catégorie entière (``category``) à une personne qui a un compte
    (sa clé), à un niveau (``SHARES``)."""

    id: int
    owner: str
    person: str
    level: str
    entry: int = 0
    category: int = 0
    created: int = 0
    actor: str = ""


@dataclass(frozen=True, slots=True)
class Card:
    """Une entrée tendue à une personne jusqu'à une échéance (µs), sans partage durable : elle la révèle autant de fois
    qu'elle veut d'ici là. ``code`` : la carte ne tend que le code 2FA du moment, ni la valeur ni le reste."""

    id: int
    entry: int
    person: str
    expires: int
    created: int = 0
    actor: str = ""
    code: bool = False


@dataclass(frozen=True, slots=True)
class Link:
    """Une app de la Forge ou un service MCP (``LINK_KINDS``) que le propriétaire a accepté sur une entrée : il peut
    s'en servir, dans les limites du niveau de Mika et des sites de l'entrée. ``uses`` : combien de fois sa valeur
    est partie par lui (une requête d'une app, une connexion d'un service) ; ``used`` : la dernière (µs, 0 :
    jamais)."""

    id: int
    entry: int
    kind: str
    name: str
    created: int = 0
    actor: str = ""
    uses: int = 0
    used: int = 0


@dataclass(frozen=True, slots=True)
class HistoryLine:
    """Un usage ou un changement d'une entrée : quand (µs), qui (``who`` : une personne, elle, ``mcp:<service>``), par
    où (``via``), quoi (``ACTIONS``), vers quel hôte, l'issue (``OUTCOMES``), et quelques mots de plus — jamais une
    valeur."""

    id: int
    entry: int
    owner: str
    at: int
    who: str
    via: str
    action: str
    host: str = ""
    outcome: str = ""
    detail: str = ""


@dataclass(frozen=True, slots=True)
class Act:
    """Qui fait un geste, et par où : ce que l'historique en garde. ``who`` : une personne (sa clé), elle
    (``vocab.access.SELF``), un service (``mcp:<nom>``) ; ``via`` : ``VIA_WEB``, ``app:<nom>``…"""

    who: str
    via: str = ""


@dataclass(frozen=True, slots=True)
class TotpCode:
    """Le code 2FA du moment : ses chiffres, les secondes qui lui restent, sa période."""

    code: str = field(repr=False)
    remaining: int
    period: int = 30


# ── ce qu'on lui donne ──────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Recipe:
    """Ce que le générateur tire : des caractères (``length``, et les majuscules, les chiffres, les symboles qu'on y
    veut — des minuscules toujours) ou une phrase de passe (``words`` mots d'une liste française, joints par
    ``separator`` ; ``upper`` : l'un d'eux prend une majuscule ; ``digits`` : un nombre s'y ajoute). Le hasard est
    celui du système (``secrets``)."""

    kind: str = CHARACTERS
    length: int = 20
    upper: bool = True
    digits: bool = True
    symbols: bool = True
    words: int = 5
    separator: str = "-"


@dataclass(frozen=True, slots=True)
class ExtraDraft:
    """Un champ en plus, à ranger : son nom, sa valeur, s'il est scellé. En modifiant une entrée, ``id`` désigne un
    champ qui y est déjà, et ``value`` à ``None`` garde sa valeur."""

    name: str
    value: str | None = field(default=None, repr=False)
    sealed: bool = False
    id: int = 0


@dataclass(frozen=True, slots=True)
class EntryDraft:
    """Une entrée à créer. Sa valeur (``secret`` : le mot de passe, la clé, le texte d'une note) est en clair ici et
    n'est jamais dans un ``repr`` ; ``generate`` : le serveur la tire lui-même (celle qu'elle range pour quelqu'un, sans
    la voir). ``key`` vide : tirée du nom (``slug_of``), rendue unique. ``totp`` : une adresse ``otpauth://`` ou une
    clé en base32."""

    name: str
    kind: str = LOGIN
    key: str = ""
    category: int = 0
    login: str = ""
    secret: str = field(default="", repr=False)
    generate: Recipe | None = None
    sites: tuple[str, ...] = ()
    notes: str = field(default="", repr=False)
    totp: str = field(default="", repr=False)
    fields: tuple[ExtraDraft, ...] = ()
    favorite: bool = False
    level: str | None = None
    icon: str = ""


@dataclass(frozen=True, slots=True)
class EntryChange:
    """Ce qui change d'une entrée ; ``None`` : rien. ``key`` vide : tirée à nouveau du nom. ``secret`` ou
    ``generate`` : une valeur neuve (l'ancienne va aux versions). ``notes`` et ``totp`` vides les retirent. ``fields`` remplace la liste (``ExtraDraft``). ``level`` :
    un niveau, ou ``""`` pour revenir à celui de la catégorie. ``twin`` à 0 : ce n'est plus un doublon à revoir.
    ``icon`` vide : ses initiales de nouveau."""

    name: str | None = None
    key: str | None = None
    category: int | None = None
    login: str | None = None
    secret: str | None = field(default=None, repr=False)
    generate: Recipe | None = None
    sites: tuple[str, ...] | None = None
    notes: str | None = field(default=None, repr=False)
    totp: str | None = field(default=None, repr=False)
    fields: tuple[ExtraDraft, ...] | None = None
    favorite: bool | None = None
    level: str | None = None
    twin: int | None = None
    icon: str | None = None


# ── l'import ────────────────────────────────────────────────────────────────

#: les sources lues : KeePass (.kdbx), Bitwarden (JSON non chiffré), et le CSV de Chrome (et d'Edge), de Firefox, de
#: Bitwarden, de KeePassXC, de 1Password
KEEPASS, BITWARDEN, CHROME, FIREFOX, BITWARDEN_CSV, KEEPASSXC, ONEPASSWORD = (
    "keepass", "bitwarden", "chrome", "firefox", "bitwarden_csv", "keepassxc", "1password")
SOURCES = (KEEPASS, BITWARDEN, CHROME, FIREFOX, BITWARDEN_CSV, KEEPASSXC, ONEPASSWORD)
SOURCE_WORDS = {KEEPASS: "KeePass", BITWARDEN: "Bitwarden", CHROME: "Chrome ou Edge", FIREFOX: "Firefox",
                BITWARDEN_CSV: "Bitwarden (CSV)", KEEPASSXC: "KeePassXC", ONEPASSWORD: "1Password"}
#: ce qu'on fait des entrées déjà dans le coffre : les importer quand même, marquées pour qu'on les revoie après
#: (``Entry.twin``) ; ne pas les importer ; les garder toutes les deux
SHOW, SKIP, KEEP_BOTH = "montrer", "ignorer", "garder"
DUPLICATES = (SHOW, SKIP, KEEP_BOTH)


@dataclass(frozen=True, slots=True)
class ImportedEntry:
    """Une entrée lue dans un fichier, en mémoire seulement : son groupe (``/`` entre les niveaux ; vide : la racine),
    de quoi en faire un ``EntryDraft``, et quand sa valeur a changé selon la source (µs ; 0 : elle ne le dit pas —
    l'import compte alors l'instant de l'import)."""

    group: str
    name: str
    kind: str = LOGIN
    login: str = ""
    secret: str = field(default="", repr=False)
    sites: tuple[str, ...] = ()
    notes: str = field(default="", repr=False)
    totp: str = field(default="", repr=False)
    fields: tuple[ExtraDraft, ...] = ()
    favorite: bool = False
    changed: int = 0


@dataclass(frozen=True, slots=True)
class ImportBatch:
    """Ce qu'un fichier a donné : sa source, ses entrées, combien de choses n'ont pas pu en être (une carte bancaire,
    une identité, une ligne illisible). Le fichier lui-même n'est jamais gardé."""

    source: str
    entries: tuple[ImportedEntry, ...] = ()
    skipped: int = 0

    @property
    def groups(self) -> tuple[str, ...]:
        """Ses groupes, dans l'ordre où ils viennent."""
        return tuple(dict.fromkeys(e.group for e in self.entries))


@dataclass(frozen=True, slots=True)
class ImportGroup:
    """Un groupe du fichier : son nom, combien d'entrées, combien ont un code 2FA."""

    name: str
    count: int
    totp: int = 0


@dataclass(frozen=True, slots=True)
class ImportDuplicate:
    """Une entrée du fichier (son rang dans ``ImportBatch.entries``) qui est déjà dans le coffre : même identifiant et
    un site en commun (ou, sans site, le même nom)."""

    index: int
    entry: int
    name: str


@dataclass(frozen=True, slots=True)
class ImportPreview:
    """L'aperçu d'un import : la source, combien d'entrées, les groupes, les doublons, combien ont un code 2FA, ce qui
    a été laissé."""

    source: str
    total: int
    groups: tuple[ImportGroup, ...] = ()
    duplicates: tuple[ImportDuplicate, ...] = ()
    totp: int = 0
    skipped: int = 0


@dataclass(frozen=True, slots=True)
class GroupPlan:
    """Où va un groupe : une catégorie qui existe (``category``), une catégorie neuve (``create`` : son nom), ou nulle
    part (``skip``) ; rien de cela : hors catégorie."""

    category: int = 0
    create: str = ""
    skip: bool = False


@dataclass(frozen=True, slots=True)
class ImportPlan:
    """L'import décidé : où va chaque groupe (un groupe absent va hors catégorie), le sort des doublons
    (``DUPLICATES``), et le niveau de Mika sur ce qui arrive (invisible par défaut)."""

    groups: Mapping[str, GroupPlan] = field(default_factory=dict)
    duplicates: str = SHOW
    level: str = INVISIBLE


@dataclass(frozen=True, slots=True)
class ImportResult:
    """Ce que l'import a fait : les entrées créées, les catégories créées, combien de doublons laissés ou marqués,
    combien d'entrées d'un groupe qu'on n'importait pas."""

    created: tuple[int, ...] = ()
    categories: tuple[int, ...] = ()
    duplicates: int = 0
    skipped: int = 0


# ── la clé pour le code ─────────────────────────────────────────────────────


def slug_of(name: str) -> str:
    """Une clé pour le code tirée d'un nom : sans accents, en minuscules, ``-`` entre les mots (« Crédit Agricole » →
    ``credit-agricole``) ; vide sans lettre ni chiffre."""
    words = re.findall(r"[a-z0-9]+", unaccented(name).lower())
    return "-".join(words)[:KEY_MAX].strip("-")


def valid_key(key: str) -> bool:
    return bool(KEY_PATTERN.fullmatch(key))


# ── les sites et les hôtes ──────────────────────────────────────────────────

_LABEL = re.compile(r"[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?")
#: un site joker : ``*.`` puis un nom d'au moins deux étiquettes
WILDCARD = "*."
#: des suffixes publics : sous eux, chacun a son nom (``attaquant.github.io``) — un joker n'y vaut pas (relecture du lot
#: G, M2). Une courte liste des plus courants, pas la liste publique entière : un domaine d'une seule étiquette sous un
#: pays (``*.co.uk``) ou un hébergeur qui donne des sous-domaines à n'importe qui
PUBLIC_SUFFIXES = frozenset({
    "co.uk", "org.uk", "ac.uk", "gov.uk", "me.uk", "ltd.uk", "plc.uk", "com.au", "net.au", "org.au", "co.nz", "co.jp",
    "ne.jp", "or.jp", "com.br", "com.cn", "com.mx", "com.tr", "co.in", "co.za", "com.ar", "co.kr", "com.sg", "com.hk",
    "gouv.fr", "asso.fr", "nom.fr", "com.fr", "tm.fr",
    "github.io", "gitlab.io", "herokuapp.com", "netlify.app", "vercel.app", "pages.dev", "workers.dev", "web.app",
    "firebaseapp.com", "appspot.com", "blogspot.com", "azurewebsites.net", "cloudfront.net", "s3.amazonaws.com",
    "fly.dev", "onrender.com", "glitch.me", "repl.co", "ngrok.io", "ngrok-free.app", "duckdns.org", "no-ip.org",
    "dyndns.org", "readthedocs.io", "surge.sh", "now.sh", "deno.dev", "pythonanywhere.com", "wixsite.com",
    "wordpress.com", "myshopify.com", "googleusercontent.com", "translate.goog", "r2.dev", "pages.github.com",
})


def _ip(text: str) -> str:
    """L'adresse IP, écrite comme elle s'écrit d'une seule façon ; vide si ce n'en est pas une."""
    try:
        return ipaddress.ip_address(text).compressed
    except ValueError:
        return ""


def _hostname(text: str) -> str:
    """Un nom d'hôte en ASCII (les noms internationaux en ``xn--``), en minuscules, sans point final ; vide s'il est
    illisible."""
    text = text.strip().rstrip(".").lower()
    if not text or len(text) > 253:
        return ""
    try:
        ascii_name = text.encode("idna").decode("ascii").lower()
    except UnicodeError:
        return ""
    labels = ascii_name.split(".")
    if not all(_LABEL.fullmatch(label) for label in labels):
        return ""
    return ascii_name


def _bare(text: str) -> str:
    """Ce qu'on lit d'une adresse : son hôte, sans schéma, chemin, port ni crochets ; vide si elle porte de quoi
    tromper (un ``@`` d'identifiants, des blancs, un ``%``, une barre inverse)."""
    text = text.strip()
    if not text or any(c in text for c in "@\\% \t\r\n"):
        return ""
    if "://" in text:
        try:
            parts = urlsplit(text)
            hostname = parts.hostname or ""
            _ = parts.port  # un port illisible rend l'adresse illisible
        except ValueError:
            return ""
        return hostname
    head = re.split(r"[/?#]", text, maxsplit=1)[0]
    if head.startswith("["):
        inside, _, rest = head[1:].partition("]")
        return inside if rest == "" or re.fullmatch(r":\d{1,5}", rest) else ""
    if head.count(":") == 1:
        head, _, port = head.partition(":")
        if not port.isdigit():
            return ""
    return head


def host_of(text: str) -> str:
    """L'hôte d'une adresse ou d'un nom tel qu'on le compare : une IP écrite d'une seule façon, ou un nom en ASCII et en
    minuscules, sans point final ni port. Vide s'il est illisible : il ne correspond alors à rien."""
    bare = _bare(text)
    if not bare:
        return ""
    return _ip(bare) or _hostname(bare)


def site_of(text: str) -> str:
    """Un site d'entrée tel qu'on le range : un hôte (``host_of``), ou ``*.`` et un nom d'au moins deux étiquettes
    (``*.edf.fr`` : ses sous-domaines, pas ``edf.fr`` lui-même). ``VaultError`` s'il est illisible."""
    raw = text.strip()
    if raw.startswith(WILDCARD):
        base = host_of(raw[len(WILDCARD):])
        if not base or _ip(base) or base.count(".") < 1:
            raise VaultError(f"site illisible : « {raw[:80]} » (un joker vaut pour un nom d'au moins deux parties)")
        if base in PUBLIC_SUFFIXES:
            raise VaultError(f"site trop large : « {raw[:80]} » (sous {base}, chacun a son nom : donne le tien)")
        return WILDCARD + base
    host = host_of(raw)
    if not host:
        raise VaultError(f"site illisible : « {raw[:80]} »")
    return host


def sites_of(values: Iterable[str]) -> tuple[str, ...]:
    """Des sites rangés : chacun lu (``site_of``), sans doublon, ``SITES_MAX`` au plus."""
    out = tuple(dict.fromkeys(site_of(v) for v in values if v and v.strip()))
    if len(out) > SITES_MAX:
        raise VaultError(f"trop de sites ({len(out)}, au plus {SITES_MAX})")
    return out


def host_matches(host: str, sites: Iterable[str]) -> bool:
    """Cet hôte (une adresse, un nom, avec ou sans port) est-il un des sites d'une entrée ? ``edf.fr`` ne vaut que pour
    lui-même ; ``*.edf.fr``, pour ses sous-domaines. La casse, le point final, le port et l'écriture d'un nom
    international n'y changent rien ; ``edf.fr.evil.com``, ``evil-edf.fr`` ou une adresse qui porte des identifiants
    ne correspondent pas. Un site illisible ne vaut pour rien."""
    wanted = host_of(host)
    if not wanted:
        return False
    for raw in sites:
        try:
            site = site_of(raw)
        except VaultError:
            continue
        if site.startswith(WILDCARD):
            if not _ip(wanted) and wanted.endswith("." + site[len(WILDCARD):]):
                return True
        elif wanted == site:
            return True
    return False


def person_key(who: str) -> str:
    """La clé d'une personne telle que le coffre la range : sans ``personne:``."""
    return who.strip().removeprefix(PERSON)


def history_group(who: str, action: str) -> str:
    """Le filtre où se range une ligne d'historique : un changement ; un usage d'elle ou d'un service ; un usage d'une
    personne."""
    if action in CHANGE_ACTIONS:
        return BY_CHANGES
    return BY_HER if who == SELF or who.startswith(SERVICE_PREFIX) else BY_PEOPLE


# ── le sceau et le magasin ──────────────────────────────────────────────────


class Sealer(Protocol):
    """Le sceau du serveur (``app/settings.py::SecretBox``, la même clé que les secrets des réglages) : sceller un
    texte (vide : vide) ; rouvrir un scellé (vide s'il ne s'ouvre plus : la clé a changé)."""

    def seal(self, text: str) -> str: ...

    def open(self, token: str) -> str: ...


class VaultPort(Protocol):
    """Le magasin du coffre (``vault.db``). Rien de ce qu'il rend ne porte une valeur scellée, sauf la famille
    ``unseal*`` : seuls l'appellent un adaptateur au moment d'envoyer (la Forge, le hub MCP) ou une route de l'API par
    personne à la session de qui y a droit — jamais le plugin, jamais pour un outil — et chacun de ses appels s'inscrit
    à l'historique. Les clés de personne s'écrivent sans ``personne:`` (``person_key``)."""

    def owners(self) -> list[str]:
        """Les personnes qui ont un coffre (une entrée ou une catégorie), par leur clé."""
        ...

    # ses catégories
    def categories(self, owner: str) -> list[Category]:
        """Les catégories d'un coffre, dans leur ordre."""
        ...

    def category(self, category_id: int) -> Category | None: ...

    def add_category(self, owner: str, name: str, *, icon: str = "", color: str = "",
                     level: str = NEW_CATEGORY_LEVEL) -> Category:
        """Une catégorie de plus, à la fin ; ``VaultError`` si le nom y est déjà."""
        ...

    def edit_category(self, category_id: int, *, name: str | None = None, icon: str | None = None,
                      color: str | None = None, level: str | None = None, position: int | None = None) -> Category: ...

    def order_categories(self, owner: str, ids: Sequence[int]) -> list[Category]:
        """Ses catégories dans cet ordre (``position`` 1, 2, 3…) ; celles que ``ids`` ne nomme pas suivent, dans leur
        ordre d'avant ; un numéro qui n'est pas à elle est ignoré."""
        ...

    def drop_category(self, category_id: int) -> int:
        """Une catégorie retirée : ses entrées restent, hors catégorie (invisibles à Mika si elles n'ont pas leur
        niveau) ; ses partages partent."""
        ...

    def seed_categories(self, owner: str) -> list[Category]:
        """Les catégories de départ (``STARTERS``), si ce coffre n'en a aucune ; sinon celles qu'il a."""
        ...

    def servers_category(self, owner: str) -> Category:
        """La catégorie « Serveurs » de ce coffre (``SERVERS_ROLE``), créée au premier appel (Mika « sur ton
        accord ») : le bastion l'appelle à son premier besoin."""
        ...

    # ses entrées
    def entries(self, owner: str, *, category: int | None = None, text: str = "") -> list[Entry]:
        """Les entrées d'un coffre, par nom ; ``category`` (0 : hors catégorie) ; ``text`` : dans le nom, la clé,
        l'identifiant ou un site, sans casse ni accents."""
        ...

    def entry(self, entry_id: int) -> Entry | None: ...

    def by_key(self, owner: str, key: str) -> Entry | None:
        """L'entrée de ce coffre qui a cette clé pour le code (``api.password("edf")``)."""
        ...

    def generate_ssh_key(self, owner: str, name: str, act: Act, *, key: str = "", category: int | None = None,
                         login: str = "", comment: str = "", level: str | None = None, kind: str = "ed25519",
                         passphrase: str = "") -> Entry:
        """Une clé SSH neuve (``kind`` : ``ed25519``, ou ``rsa`` de 4096 bits pour une très vieille machine), rangée
        comme une entrée (``SSH_KEY``) : par défaut dans « Serveurs » (``category`` à ``None`` ; 0 : hors
        catégorie) ; ``login`` : l'identifiant du compte qui s'en sert (``root`` : invisible à Mika, sauf ``level``
        donné) ; ``comment`` : celui de sa clé publique (vide : la clé de l'entrée) ; ``passphrase`` : la clé chiffrée
        avec, et la phrase scellée à côté (jamais rendue). L'historique dit qu'elle est créée."""
        ...

    def import_ssh_key(self, owner: str, name: str, private_key: str, act: Act, *, passphrase: str = "",
                       key: str = "", category: int | None = None, login: str = "", comment: str = "",
                       level: str | None = None) -> Entry:
        """Une clé SSH importée (le texte de son fichier, et sa phrase de passe s'il en faut une), rangée comme
        ``generate_ssh_key`` ; ``VaultError`` : illisible, d'une sorte refusée, une phrase de passe fausse."""
        ...

    def create(self, owner: str, draft: EntryDraft, act: Act) -> Entry:
        """Une entrée neuve (``VaultError`` : un nom vide, une clé prise, un site illisible, une catégorie d'un autre
        coffre…) ; l'historique dit qu'elle est créée."""
        ...

    def edit(self, entry_id: int, change: EntryChange, act: Act) -> Entry:
        """Une entrée changée ; une valeur neuve pousse l'ancienne dans ses versions (``VERSIONS_MAX`` au plus).
        L'historique le dit (la valeur, le niveau, le reste)."""
        ...

    def delete(self, entry_id: int) -> int:
        """Une entrée supprimée, avec ses champs, ses versions, son historique, ses liens, ses partages et ses
        cartes ; rend combien de lignes sont parties (0 : elle n'y était pas)."""
        ...

    def duplicate(self, entry_id: int, act: Act) -> Entry:
        """Une copie de l'entrée dans le même coffre (« … (copie) », une clé neuve) : ses valeurs scellées copiées
        telles quelles, scellé à scellé — rien ne s'ouvre ; ni ses versions, ni ses partages, ni ses cartes, ni ses
        apps, ni son historique."""
        ...

    def versions(self, entry_id: int) -> list[Version]:
        """Ses anciennes valeurs, sans elles, la plus récente d'abord."""
        ...

    def restore(self, entry_id: int, version_id: int, act: Act) -> Entry:
        """Une ancienne valeur redevient la valeur ; celle d'avant va aux versions."""
        ...

    # ouvrir : la seule famille qui rend une valeur scellée
    def unseal(self, entry_id: int, act: Act, *, part: str = "secret", action: str = REVEALED,
               host: str = "") -> str:
        """Une valeur scellée de l'entrée (``part`` : ``secret``, ``notes`` ou ``totp``, son adresse ``otpauth://``),
        inscrite à l'historique (``action`` : révélée, copiée, envoyée vers ``host``…)."""
        ...

    def unseal_field(self, entry_id: int, field_id: int, act: Act, *, action: str = REVEALED, host: str = "") -> str:
        """La valeur d'un champ en plus (scellé ou non), inscrite à l'historique."""
        ...

    def unseal_version(self, entry_id: int, version_id: int, act: Act) -> str:
        """Une ancienne valeur, inscrite à l'historique (révélée, son numéro dit)."""
        ...

    def unseal_code(self, entry_id: int, act: Act, *, action: str = CODE, host: str = "",
                    at: int | None = None) -> TotpCode:
        """Le code 2FA de l'instant ``at`` (µs ; par défaut, l'horloge du magasin), inscrit à l'historique ;
        ``VaultError`` sans code 2FA."""
        ...

    def unseal_ssh_key(self, entry_id: int, act: Act, *, host: str = "", action: str = SENT) -> tuple[str, str]:
        """La clé privée d'une clé SSH et sa phrase de passe (vide : aucune), pour s'en servir au moment de se
        connecter (le bastion), inscrites à l'historique en une ligne (``action`` vers ``host``) ; ``VaultError`` pour
        une autre sorte."""
        ...

    def unseal_to_mask(self, entry_id: int) -> tuple[str, ...]:
        """Ce qui pourrait revenir d'une entrée à une app qui s'en sert (sa valeur, ses champs scellés, ses
        anciennes valeurs gardées — après un changement, l'ancienne peut traîner encore), **pour le masquer
        seulement** (l'hôte de la Forge, à chaque appel d'une app liée ; le bastion) : sans ligne d'historique, ce
        n'est pas un usage ; rien d'illisible (une clé du serveur changée : rien)."""
        ...

    # ses partages
    def shares(self, *, owner: str | None = None, person: str | None = None, entry: int | None = None,
               category: int | None = None) -> list[Share]:
        """Les partages qui répondent à tout ce qui est dit (rien : tous)."""
        ...

    def share(self, owner: str, person: str, level: str, act: Act, *, entry: int = 0, category: int = 0) -> Share:
        """Une entrée ou une catégorie (l'une des deux) de ce coffre partagée à une personne, à ce niveau (le niveau
        change s'il y était) ; ``VaultError`` pour son propriétaire lui-même."""
        ...

    def unshare(self, share_id: int, act: Act) -> bool: ...

    def shared_level(self, entry_id: int, person: str) -> str:
        """Ce qu'une personne a sur une entrée par un partage (de l'entrée ou de sa catégorie : le plus fort) ; vide :
        rien."""
        ...

    def shared_with(self, person: str) -> list[Entry]:
        """Les entrées d'autres coffres partagées à une personne (directement, ou par leur catégorie), par nom."""
        ...

    # ses cartes à usage limité
    def cards(self, *, entry: int | None = None, person: str | None = None, at: int | None = None) -> list[Card]:
        """Les cartes encore valables à l'instant ``at`` (par défaut, maintenant)."""
        ...

    def give_card(self, entry_id: int, person: str, expires: int, act: Act, *, code: bool = False) -> Card:
        """Une entrée tendue à une personne jusqu'à ``expires`` (µs) ; ``code`` : son seul code 2FA (``VaultError``
        sans code)."""
        ...

    def drop_card(self, card_id: int, act: Act) -> bool: ...

    def purge_cards(self, *, at: int | None = None) -> int:
        """Les cartes échues retirées."""
        ...

    # les apps et les services acceptés sur une entrée
    def links(self, entry_id: int) -> list[Link]: ...

    def linked(self, entry_id: int, kind: str, name: str) -> Link | None: ...

    def linked_entries(self, kind: str, name: str) -> list[int]:
        """Les entrées où figure cette app ou ce service (tous les coffres)."""
        ...

    def link(self, entry_id: int, kind: str, name: str, act: Act) -> Link:
        """Une app (``LINK_APP``) ou un service (``LINK_SERVICE``) accepté sur l'entrée (le même s'il y était)."""
        ...

    def unlink(self, link_id: int, act: Act) -> bool: ...

    def drop_links(self, kind: str, name: str) -> int:
        """Une app ou un service qui n'existe plus : ses liens partent de toutes les entrées."""
        ...

    def count_use(self, entry_id: int, kind: str, name: str) -> Link | None:
        """Une fois de plus que la valeur est partie par ce lien (``Link.uses``, ``Link.used``) ; ``None`` sans lien.
        L'historique, lui, le dit par ``unseal*``."""
        ...

    # son historique
    def note(self, entry_id: int, act: Act, action: str, *, host: str = "", outcome: str = "",
             detail: str = "") -> HistoryLine:
        """Une ligne de plus à l'historique de l'entrée (``ACTIONS``, ``OUTCOMES``)."""
        ...

    def history(self, entry_id: int, *, group: str = "", who: str | None = None, limit: int = 50,
                offset: int = 0) -> list[HistoryLine]:
        """L'historique d'une entrée, le plus récent d'abord ; ``group`` : un filtre (``HISTORY_GROUPS``) ; ``who`` :
        les seuls gestes d'une personne (ce qu'en lit qui l'a en partage)."""
        ...

    def history_count(self, entry_id: int, *, group: str = "", who: str | None = None) -> int: ...

    def owner_history(self, owner: str, *, who: str | None = None, limit: int = 50,
                      offset: int = 0) -> list[HistoryLine]:
        """L'historique de tout un coffre, le plus récent d'abord ; ``who`` : celui d'une personne, d'elle, d'un
        service."""
        ...

    def purge_history(self, keep_us: int = HISTORY_KEEP_US, *, at: int | None = None) -> int:
        """Ce qui est plus ancien que ``keep_us`` part ; rend combien de lignes."""
        ...

    # sa santé
    def health(self, owner: str, *, at: int | None = None) -> dict[int, tuple[str, ...]]:
        """Ce qui ne va pas dans un coffre, par entrée (``HEALTH``) ; une entrée qui va bien n'y est pas. Les valeurs
        sont comparées ici, sans sortir."""
        ...

    def reused(self, owner: str) -> list[tuple[int, ...]]:
        """Les entrées d'un coffre qui ont la même valeur, groupe par groupe (leurs numéros seuls : « réutilisé,
        aussi dans … ») ; comparées dans l'adaptateur, sans sortir."""
        ...

    # l'import
    def preview_import(self, owner: str, batch: ImportBatch) -> ImportPreview: ...

    def apply_import(self, owner: str, batch: ImportBatch, plan: ImportPlan, act: Act) -> ImportResult:
        """L'import d'un fichier lu, selon le plan, en une écriture ; chaque entrée créée le dit à son historique."""
        ...

    # une personne oubliée
    def drop_person(self, person: str) -> int:
        """Son coffre part (ses entrées et tout ce qu'elles portent, ses catégories), et ce qu'on lui avait partagé
        ou tendu."""
        ...

    async def forget(self, subject: str) -> int:
        """L'oubli d'une personne (``Kernel.forget``, sa clé ou un de ses alias) : son coffre part
        (``drop_person``) ; dans l'historique des autres, ses gestes restent sous ``FORGOTTEN`` (qui, et la personne
        d'un partage, d'une carte, d'une entrée passée). Rien d'elle : 0."""
        ...


# ── ce que l'hôte de la Forge demande au coffre (lot C) ─────────────────────

#: ce qu'une app demande d'une entrée : une référence à sa valeur (``api.password``), à son code 2FA du moment
#: (``api.totp``), à « identifiant:valeur » en base64 pour l'authentification Basic (``api.credentials``) ; son
#: identifiant en clair (``api.login``)
PASSWORD, TOTP_CODE, CREDENTIALS, LOGIN_PART = "password", "totp", "credentials", "login"
APP_PARTS = (PASSWORD, TOTP_CODE, CREDENTIALS)


@dataclass(frozen=True, slots=True)
class Released:
    """Ce que le coffre répond à l'hôte de la Forge pour une app. Tout peut partir : ``values`` (clé de l'entrée,
    partie) → ce qui remplace la référence, ``hidden`` les valeurs à retirer de ce qui revient (la valeur d'une entrée
    quand ``values`` n'en porte que l'encodage Basic), ``sites`` les sites de chaque entrée, que l'hôte revérifie à
    chaque redirection. Sinon ``refused`` le dit à l'app, en mots, et ``waiting`` dit qu'un accord est demandé à son
    propriétaire (elle réessaiera)."""

    values: Mapping[tuple[str, str], str] = field(default_factory=dict, repr=False)
    hidden: tuple[str, ...] = field(default=(), repr=False)
    sites: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    refused: str = ""
    waiting: bool = False


class AppVault(Protocol):
    """Ce que l'hôte de la Forge (``adapters/forge``) demande au coffre pour une app (ADR 0329, lot C). Il vit dans
    ``app`` (``app/domains/forge/vault.py``) : décider demande ce qu'un adaptateur ne lit pas — à qui est l'app (son
    projet), le niveau de Mika quand elle travaille seule (``plugins.vault.rights.at_work``), ce que le propriétaire a
    déjà décidé (le fait ``vault.request``) —, et demander un accord écrit au journal. L'hôte, qui fait tourner ses
    apps dans des fils, l'appelle sur la boucle du serveur. Le coffre où l'app cherche est celui de son propriétaire ;
    une entrée invisible pour elle est introuvable, comme si elle n'existait pas."""

    async def known(self, app: str, key: str, *, person: str = "") -> str:
        """Vide : l'entrée existe pour cette app (une référence peut lui être rendue) ; sinon pourquoi non. ``person`` :
        la personne pour qui l'app tourne (son écran, son outil en tête-à-tête) — une entrée ne lui sert que si elle
        l'a (son propriétaire, un partage), à son niveau devant elle ; vide : elle travaille seule."""
        ...

    async def login(self, app: str, key: str, *, person: str = "") -> Released:
        """L'identifiant de l'entrée (``values[(key, "login")]``) : l'app acceptée sur l'entrée, Mika qui la connaît au
        moins ; la première fois, l'accord du propriétaire est demandé (``waiting``)."""
        ...

    async def release(self, app: str, wanted: Mapping[str, tuple[str, ...]], host: str, what: str, *,
                      person: str = "") -> Released:
        """Les valeurs d'une requête vers ``host`` (``wanted`` : clé de l'entrée → ses parties, ``APP_PARTS``), toutes
        ou aucune : l'app acceptée sur chaque entrée, le niveau qui le permet (sur accord : un usage accepté, à
        reprendre), ``host`` un site de chaque entrée. Chaque valeur ouverte s'inscrit à l'historique (envoyée vers
        l'hôte) ; un refus aussi. ``what`` : ce qui partira, la valeur remplacée par sa référence (la carte d'accord
        le montre)."""
        ...

    async def refused(self, app: str, key: str, host: str, why: str, *, person: str = "") -> None:
        """Un envoi arrêté en route (une redirection vers un hôte qui n'est pas un site de l'entrée) : l'historique de
        l'entrée le dit."""
        ...

    async def forget(self, app: str) -> None:
        """Une app effacée : elle ne figure plus sur aucune entrée."""
        ...

    async def hidden(self, app: str) -> tuple[str, ...]:
        """Les valeurs des entrées où l'app figure, à masquer dans tout ce qui lui revient — à chaque appel, même sans
        référence : une page qui réaffiche une valeur envoyée la veille, ou avant un redémarrage, revient masquée.
        Rien ne s'inscrit à l'historique (rien ne part)."""
        ...


__all__ = [
    "ACTIONS", "ALONE", "APP_PARTS", "APP_PREFIX", "ASK", "ASKED", "BITWARDEN", "BITWARDEN_CSV", "BY_CHANGES",
    "BY_HER", "BY_PEOPLE", "CARD_DROPPED", "CARD_GIVEN", "CARD_US", "CATEGORY_NAME_MAX", "CHANGED", "CHANGE_ACTIONS",
    "CHARACTERS", "CHROME", "CODE", "COPIED", "CREATED", "CREDENTIALS", "DETAIL_MAX", "DUPLICATES", "EDIT",
    "FIELDS_MAX", "FORGOTTEN", "FIELD_NAME_MAX", "FILLED", "FIREFOX", "HEALTH", "HEALTH_2FA", "HEALTH_OLD", "HEALTH_REUSED",
    "HEALTH_WEAK", "HISTORY_GROUPS", "HISTORY_KEEP_US", "IMPORTED", "INVISIBLE", "KEEPASS", "KEEPASSXC", "KEEP_BOTH",
    "ENTRY_KINDS", "KEY", "KEY_MAX", "KEY_PATTERN", "KINDS", "KIND_WORDS", "KNOWS", "LENGTH_MAX", "LENGTH_MIN", "LEVEL", "LEVELS",
    "LEVEL_RANK", "LEVEL_WORDS", "LINKED", "LINK_APP", "LINK_KINDS", "LINK_SERVICE", "LOGIN", "LOGIN_MAX",
    "LOGIN_PART", "MEDIUM", "NAME_MAX", "NEW_CATEGORY_LEVEL", "NOTE", "OK", "OLD_US", "ONEPASSWORD", "OUTCOMES", "PUBLIC_SUFFIXES",
    "PASSED", "PASSPHRASE", "PASSWORD", "REFUSED", "RESTORED", "REVEALED", "SECRET_MAX", "SENT", "SERVICE_PREFIX",
    "ROOT_LOGIN", "SERVERS_CATEGORY", "SERVERS_ROLE", "SHARED", "SHARES", "SHARE_RANK", "SHOW", "SITES_MAX", "SKIP",
    "SOURCES", "SOURCE_WORDS", "SSH_KEY", "STARTERS",
    "STRENGTHS", "STRONG", "TOTP_CODE", "UNLINKED", "UNSHARED", "USE", "USE_ACTIONS", "VALUE", "VERSIONS_MAX",
    "VIA_ANDROID", "VIA_CHAT", "VIA_CONSOLE", "VIA_IMPORT", "VIA_WEB", "WAITING", "WEAK", "WILDCARD", "WORDS_MAX",
    "WORDS_MIN",
    "Act", "AppVault", "Card", "Category", "Entry", "EntryChange", "EntryDraft", "ExtraDraft", "ExtraField",
    "GroupPlan", "HistoryLine", "ImportBatch", "ImportDuplicate", "ImportGroup", "ImportPlan", "ImportPreview",
    "ImportResult", "ImportedEntry", "Kind", "Level", "Link", "Recipe", "Released", "Sealer", "Share", "ShareLevel",
    "TotpCode", "VaultError", "VaultPort", "Version", "effective_level", "history_group", "host_matches", "host_of",
    "person_key", "site_of", "sites_of", "slug_of", "valid_key",
]
