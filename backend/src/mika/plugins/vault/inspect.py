"""Le coffre dans la console (ADR 0329, lot D) : Outils › Coffres, la fiche d'une entrée, l'onglet « Coffre » de la fiche
d'une personne, sa sorte dans Réglages › Droits, et les gestes d'un opérateur.

- **Jamais une valeur, ni un identifiant.** Ce qu'on lit ici vient du port (``ports/vault.py``), dont rien ne porte une
  valeur scellée ; la console ne montre pas non plus l'identifiant de connexion, ni un champ en plus (même en clair) :
  seulement son nom. La clé pour le code (``edf``) reste : elle sert à l'opérateur. Rien ici n'ouvre une valeur
  (``unseal*`` : ``tests/architecture/test_vault_unseal_stays_out.py``).
- **Outils › Coffres** (``SECTION``) : « Tous les coffres » (un coffre par personne), « Entrées » (``?qui=``, ``?vue=``
  toutes, partagées, à revoir ; ``?q=``), « Ce qu'elle en fait » (``?periode=``, ``?qui=`` : ses envois, ses refus, les
  accords, les cartes passées), « Apps et services » (``?sorte=``). Ces vues sont la source de la console en MCP et du
  repli ; la console les dessine à sa façon (``app/domains/vault/console/``), sur les mêmes lectures (``Read``).
- **La fiche d'une entrée** (``KIND``, sa clé ``<propriétaire>~<clé pour le code>``) : qui s'en sert, ses partages, son
  historique (``?quoi=`` : Mika et les services, les personnes, les changements), son tableau de droits.
- **Ce qu'un opérateur y fait** (ADR 0329) : il retire — une app ou un service d'une entrée (``retirer_app``), un
  partage (``retirer_partage``), une carte en cours (``retirer_carte``) — ou rend une entrée invisible à Mika
  (``rendre_invisible``) ; il ne donne aucun accès, ne révèle rien, ne change aucune valeur. Chaque geste passe par le
  magasin au nom de l'opérateur, par la console (``VIA_CONSOLE``) : l'historique de l'entrée et le direct suivent.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Annotated, Any

from pydantic import BaseModel, Field

from mika.contracts import identity as identity_c
from mika.contracts import runtime as rt
from mika.contracts.vault import (
    CAPABILITIES,
    LINK,
    PASS,
    RIGHTS_SORT,
    USE,
    VaultRule,
    category_resource,
    entry_resource,
)
from mika.kernel.clock import DAY
from mika.kernel.forms import Knob
from mika.kernel.frame import Frame
from mika.kernel.inspect import (
    VIEWER,
    Badge,
    Block,
    Column,
    Fields,
    Found,
    Head,
    InspectContext,
    Note,
    Param,
    Ref,
    Row,
    Stat,
    Stats,
    Table,
    Text,
    When,
    paginate,
    plural,
)
from mika.kernel.operate import ActionContext, Done, Refused
from mika.kernel.rights import Grant, RuleTable
from mika.plugins.vault import VAULT, Request, VaultState
from mika.plugins.vault.rights import as_seen, person_in_front, table_of, vault_allowance
from mika.ports.vault import (
    ALONE,
    APP_PREFIX,
    ASK,
    ASKED,
    BY_CHANGES,
    BY_HER,
    BY_PEOPLE,
    CARD_DROPPED,
    CARD_GIVEN,
    CHANGED,
    CODE,
    COPIED,
    CREATED,
    FILLED,
    FORGOTTEN,
    HEALTH_2FA,
    HEALTH_OLD,
    HEALTH_REUSED,
    HEALTH_WEAK,
    IMPORTED,
    INVISIBLE,
    KIND_WORDS,
    KNOWS,
    LEVEL,
    LINK_APP,
    LINKED,
    OK,
    PASSED,
    REFUSED,
    RESTORED,
    REVEALED,
    SENT,
    SERVICE_PREFIX,
    SHARED,
    SHARES,
    UNLINKED,
    UNSHARED,
    VALUE,
    VIA_ANDROID,
    VIA_CHAT,
    VIA_CONSOLE,
    VIA_IMPORT,
    VIA_WEB,
    WAITING,
    Act,
    Card,
    Category,
    Entry,
    EntryChange,
    HistoryLine,
    Link,
    Share,
    VaultError,
    effective_level,
    person_key,
)
from mika.vocab.access import PERSON, SELF, canal_words, who_words
from mika.vocab.access import when_words as when_said
from mika.vocab.people import ACCOUNT_PREFIX
from mika.vocab.rights import closeness_of, rights_of

#: la destination de la console, la fiche d'une entrée
SECTION, KIND = "coffres", "coffre"
#: ce que l'adresse garde : de qui, quelle vue des entrées, la recherche, la période, l'historique filtré, la sorte
WHOSE, VIEW, TEXT, PERIOD, WHAT, SORT = "qui", "vue", "q", "periode", "quoi", "sorte"
ALL, SHARED_VIEW, REVIEW = "toutes", "partagees", "revoir"
VIEWS = ((ALL, "Toutes"), (SHARED_VIEW, "Partagées"), (REVIEW, "À revoir"))
PERIODS = (("7j", "7 jours"), ("30j", "30 jours"), ("1an", "1 an"))
PERIOD_US = {"7j": 7 * DAY, "30j": 30 * DAY, "1an": 365 * DAY}
DEFAULT_PERIOD = "30j"
EVERYTHING, APPS, SERVICES = "tout", "apps", "services"
SORTS = ((EVERYTHING, "Tout"), (APPS, "Apps de la Forge"), (SERVICES, "Services MCP"))
#: le filtre de l'historique d'une entrée (``?quoi=``) : tout, puis les trois groupes du port
EVERY_LINE = "tout"
HISTORY_FILTERS = ((EVERY_LINE, "Tout"), (BY_HER, "Elle et les services"), (BY_PEOPLE, "Personnes"),
                   (BY_CHANGES, "Changements"))
#: par page : les entrées, l'historique d'une entrée, ce qu'elle en fait
ENTRIES_PAGE, HISTORY_PAGE, DONE_PAGE = 12, 10, 10
#: au plus tant de lignes d'historique lues par coffre pour « Ce qu'elle en fait » et « Apps et services »
HISTORY_READ = 2000
#: les quatre niveaux, tels que la console les dit : « Sur accord » (de son propriétaire), le même mot pour toutes les
#: entrées qu'elle voit — l'opérateur n'est pas toujours le propriétaire (la maquette, question 3)
LEVEL_SAID = {INVISIBLE: "Invisible", KNOWS: "Le connaît", ASK: "Sur accord", ALONE: "S'en sert seule"}
LEVEL_MEANS = {
    INVISIBLE: "Elle ignore que l'entrée existe : ses outils ne la trouvent pas, une app qui la demande reçoit "
               "« introuvable ».",
    KNOWS: "Elle voit le nom, les sites et la catégorie, et peut la faire passer. Elle ne s'en sert pas.",
    ASK: "Elle s'en sert après l'accord de son propriétaire, à chaque fois : une carte dans son chat.",
    ALONE: "Elle s'en sert sans demander, par les apps acceptées et vers les sites de l'entrée seulement.",
}
#: ce que la santé signale, en mots, et son ton
HEALTH_SAID = {HEALTH_WEAK: ("Faible", "danger"), HEALTH_REUSED: ("Réutilisé", "warn"), HEALTH_OLD: ("Ancien", "warn"),
               HEALTH_2FA: ("2FA possible", "info")}
SHARE_SAID = dict(SHARES)
#: l'issue d'une ligne d'historique, en mots, et son ton
OUTCOME_SAID = {OK: ("fait", "ok"), REFUSED: ("refusé", "danger"), WAITING: ("accord demandé", "warn")}
#: où en est une demande du coffre, en mots, et son ton
REQUEST_SAID = {rt.WAITING: ("attend", "warn"), rt.APPROVED: ("accepté", "ok"), rt.ANSWERED: ("accepté", "ok"),
                rt.REFUSED: ("refusé", ""), rt.EXPIRED: ("échu", ""), rt.FAILED: ("raté", "danger")}
CAPABILITY_SAID = {LINK: "Une app demande une entrée", PASS: "Faire passer", USE: "Se servir d'une entrée"}
#: ce qu'aucune ligne n'ouvre
FLOORS = ("à plusieurs (un salon)", "devant une inconnue", "face à quelqu'un qui n'a pas l'entrée",
          "une valeur dans un prompt")
NO_PORT = "Le coffre n'est pas branché sur ce serveur."
GONE = "Cette entrée n'est plus là."
#: ce que la console dit de ce qu'elle ne montre jamais
NOT_SHOWN = "en clair dans le coffre, pas montré ici"


# ── ce que la console lit du coffre ──


def store_of(ports: Mapping[str, Any]) -> Any:
    """Le magasin du coffre (le port ``vault``), ou ``None``."""
    return ports.get("vault")


def name_of(frame: Frame | None, person: str) -> str:
    """Le nom d'une personne (sa clé), sa clé si on ne le sait pas ; une personne oubliée le dit."""
    if person == FORGOTTEN:
        return "une personne oubliée"
    view = frame.get(identity_c.IDENTITY(person)) if frame is not None and person else None
    return str(getattr(view, "name", "") or person)


def short_name(frame: Frame | None, person: str) -> str:
    """Son prénom (le premier mot de son nom)."""
    return name_of(frame, person).split(" ", 1)[0] or person


def viewer(frame: Frame | None) -> str:
    """La personne qui regarde la console (sa clé, sans ``personne:``) ; vide hors d'une page."""
    handle = VIEWER.get()
    if not handle or frame is None:
        return ""
    return person_key(str(frame.get(identity_c.PERSON(handle)) or handle))


def whose(frame: Frame | None, person: str) -> str:
    """À qui c'est, dit à qui regarde : « toi », ou son prénom."""
    return "toi" if person and person == viewer(frame) else short_name(frame, person)


def entry_key(e: Entry) -> str:
    """La clé de la fiche d'une entrée : ``<propriétaire>~<clé pour le code>`` (son numéro y mène aussi :
    ``entry_of``)."""
    return f"{e.owner}~{e.key}"


def entry_of(store: Any, key: str) -> Entry | None:
    """L'entrée d'une clé de fiche, ou ``None``."""
    owner, tilde, code = (key or "").partition("~")
    if store is None or not tilde or not owner or not code:
        return None
    try:
        found = store.by_key(owner, code)
    except VaultError:
        found = None
    if found is None and code.isdigit() and len(code) <= 18:
        # une entrée par son numéro (un partage : ``entree:<id>``), si elle est bien à ce propriétaire
        by_id = store.entry(int(code))
        found = by_id if by_id is not None and by_id.owner == owner else None
    return found


_WORD = re.compile(r"[\s·.\-+_/]+")


def initials(name: str) -> str:
    """Les deux lettres du carré d'une entrée (« ED » pour EDF, « WF » pour Wi-Fi maison)."""
    words = [w for w in _WORD.split(name or "") if w and w[0].isalnum()]
    if not words:
        return "?"
    return (words[0][0] + (words[1][0] if len(words) > 1 else words[0][1:2])).upper()


def is_her(who: str) -> bool:
    """Une ligne de Mika ou d'un service (pas d'une personne)."""
    return who == SELF or who.startswith(SERVICE_PREFIX)


@dataclass(frozen=True, slots=True)
class Vault:
    """Le coffre d'une personne, tel que la console le lit : ses catégories, ses entrées, sa santé."""

    owner: str
    categories: tuple[Category, ...]
    entries: tuple[Entry, ...]
    health: Mapping[int, tuple[str, ...]] = field(default_factory=dict)

    def category(self, category: int) -> Category | None:
        return next((c for c in self.categories if c.id == category), None)

    def level(self, e: Entry) -> str:
        return level_of(e, self.category(e.category))

    def in_category(self, category: int) -> list[Entry]:
        return [e for e in self.entries if e.category == category]

    @property
    def review(self) -> list[Entry]:
        return [e for e in self.entries if self.health.get(e.id)]


def level_of(e: Entry, category: Category | None) -> str:
    """Le niveau de Mika sur une entrée : le sien, sinon celui de sa catégorie ; hors catégorie, invisible."""
    return effective_level(e.level, category.level if category is not None else None)


def vaults(store: Any, *, health: bool = True) -> list[Vault]:
    """Le coffre de chaque personne, dans l'ordre de leurs clés ; ``health`` : sa santé aussi (elle compare les
    valeurs dans l'adaptateur, sans les sortir)."""
    if store is None:
        return []
    out = []
    for owner in store.owners():
        out.append(Vault(owner, tuple(store.categories(owner)), tuple(store.entries(owner)),
                         store.health(owner) if health else {}))
    return out


def vault_of(store: Any, owner: str, *, health: bool = True) -> Vault | None:
    """Le coffre d'une personne, ou ``None`` s'il est vide."""
    if store is None or not owner:
        return None
    cats, entries = tuple(store.categories(owner)), tuple(store.entries(owner))
    if not cats and not entries:
        return None
    return Vault(owner, cats, entries, store.health(owner) if health else {})


def shares_of(store: Any, e: Entry) -> list[Share]:
    """Ses partages : ceux de l'entrée, puis ceux de sa catégorie."""
    out = list(store.shares(entry=e.id))
    if e.category:
        out += list(store.shares(category=e.category))
    return out


def last_use(store: Any, e: Entry) -> int:
    """Le dernier usage d'une entrée (sa dernière ligne d'historique qui n'est pas un changement) ; 0 : jamais."""
    for line in store.history(e.id, limit=20):
        if line.action not in (CREATED, IMPORTED, CHANGED, VALUE, RESTORED, LEVEL, SHARED, UNSHARED, CARD_GIVEN,
                               CARD_DROPPED, LINKED, UNLINKED):
            return line.at
    return 0


def lines_since(store: Any, owner: str, since: int) -> list[HistoryLine]:
    """L'historique de tout un coffre depuis ``since`` (µs), le plus récent d'abord."""
    return [x for x in store.owner_history(owner, limit=HISTORY_READ) if x.at >= since]


def via_words(via: str) -> str:
    """Par où, en mots."""
    if via.startswith(APP_PREFIX):
        return f"l'app « {via[len(APP_PREFIX):]} »"
    if via.startswith(SERVICE_PREFIX):
        return f"le service « {via[len(SERVICE_PREFIX):]} »"
    return {VIA_WEB: "web", VIA_ANDROID: "Android", VIA_CHAT: "le chat", VIA_IMPORT: "import",
            VIA_CONSOLE: "la console"}.get(via, via or "—")


def who_said(frame: Frame | None, who: str, her: str = "elle") -> str:
    """Qui, en mots : Mika, un service, toi, une personne."""
    if who == SELF:
        return her
    if who.startswith(SERVICE_PREFIX):
        return f"le service « {who[len(SERVICE_PREFIX):]} »"
    return whose(frame, who)


def app_of(line: HistoryLine) -> str:
    """L'app d'une ligne (par où elle est passée), vide sinon."""
    return line.via[len(APP_PREFIX):] if line.via.startswith(APP_PREFIX) else ""


def said_line(frame: Frame | None, line: HistoryLine, her: str = "elle") -> tuple[str, str]:
    """Une ligne d'historique en mots : ce qui s'est passé, et par où ou vers quoi. Jamais une valeur : le port n'en
    garde aucune."""
    app = app_of(line)
    by = f"l'app « {app} »" if app else who_said(frame, line.who, her) if line.who.startswith(SERVICE_PREFIX) else ""
    host = f"vers {line.host}" if line.host else ""
    detail = line.detail
    if line.action == SENT:
        if line.outcome == REFUSED:
            what = f"Refusé : {by or 'elle'} l'envoyait ailleurs" if detail.startswith("pas un site") or not detail \
                else f"Refusé : {by or 'elle'}"
            return what, ", ".join(x for x in (host, detail) if x)
        return (f"Envoyé par {by}" if by else "Envoyé"), host or via_words(line.via)
    if line.action == ASKED:
        target = name_of(frame, detail) if detail and not detail.startswith(rt.EXPIRER) else ""
        if line.outcome == WAITING:
            if app:
                return f"Demandé par l'app « {app} »", f"{host + ' · ' if host else ''}carte d'accord"
            return (f"{her} voudrait le faire passer à {target}" if target else f"{her} demande un accord"), \
                "carte d'accord"
        if line.outcome == REFUSED:
            return ("Refusé au nom du délai" if detail == rt.EXPIRER else f"Refusé par {who_said(frame, line.who, her)}"), \
                via_words(line.via)
        return f"Accordé : {by or her} peut s'en servir", host or via_words(line.via)
    if line.action == PASSED:
        target = name_of(frame, detail) if detail else ""
        return (f"Passé à {target} par {her}" if target else f"Passé par {her}"), via_words(line.via)
    words = {REVEALED: "Révélé", COPIED: "Copié", CODE: "Code 2FA montré", FILLED: "Rempli", CREATED: "Créée",
             IMPORTED: "Importée", CHANGED: "Modifiée", VALUE: "Valeur changée", RESTORED: "Ancienne valeur restaurée",
             LEVEL: "Ce qu'elle en fait, changé", SHARED: "Partagée", UNSHARED: "Partage retiré",
             CARD_GIVEN: "Carte à usage limité donnée", CARD_DROPPED: "Carte retirée", LINKED: "App acceptée",
             UNLINKED: "App retirée"}
    what = words.get(line.action, line.action)
    if line.action in (LINKED, UNLINKED) and app:
        what = f"{'Accepté' if line.action == LINKED else 'Retiré'} : l'app « {app} »"
    return what, ", ".join(x for x in (via_words(line.via), detail) if x and x != "—") or "—"


def outcome_of(line: HistoryLine) -> tuple[str, str]:
    """L'issue d'une ligne, en mots et en ton ; vide : rien à dire."""
    return OUTCOME_SAID.get(line.outcome, ("", ""))


def requests_of(s: VaultState | None, *, capabilities: Iterable[str] = CAPABILITIES) -> list[Request]:
    """Les demandes du coffre (une app, faire passer, un usage), la plus récente d'abord."""
    if s is None:
        return []
    wanted = set(capabilities)
    return sorted((r for r in s.requests.values() if r.capability in wanted and r.approval),
                  key=lambda r: -r.proposal)


def waiting_requests(s: VaultState | None) -> list[Request]:
    return [r for r in requests_of(s) if r.status == rt.WAITING]


def links_of(store: Any, every: Sequence[Vault]) -> list[tuple[Vault, Entry, Link]]:
    """Les apps et les services acceptés, sur toutes les entrées."""
    out = []
    for v in every:
        for e in v.entries:
            out += [(v, e, link) for link in store.links(e.id)]
    return out


@dataclass(frozen=True, slots=True)
class LinkUse:
    """Ce qu'une app ou un service a fait d'une entrée sur une période : ses envois, ses refus, le dernier."""

    sent: int = 0
    refused: int = 0
    last: HistoryLine | None = None


def link_use(store: Any, e: Entry, link: Link, since: int) -> LinkUse:
    """Ce qu'un lien a fait de son entrée depuis ``since`` : ses envois, ses refus (par le serveur ou le site)."""
    via = (APP_PREFIX if link.kind == LINK_APP else SERVICE_PREFIX) + link.name
    lines = [x for x in store.history(e.id, limit=500) if x.at >= since and x.action == SENT
             and (x.via == via or x.who == via)]
    return LinkUse(sum(1 for x in lines if x.outcome != REFUSED), sum(1 for x in lines if x.outcome == REFUSED),
                   lines[0] if lines else None)


def level_tag(level: str) -> Badge:
    return Badge(LEVEL_SAID.get(level, level), key=level)


def state_of(frame: Frame) -> VaultState | None:
    found = frame.state(VAULT.name)
    return found if isinstance(found, VaultState) else None


# ── Outils › Coffres ──


def _no_port(ctx: InspectContext) -> list[Block] | None:
    return [Note(NO_PORT, tone="muted")] if store_of(ctx.ports) is None else None


def waiting_badge(s: VaultState, frame: Frame) -> tuple[int, str]:
    """Le badge de « Ce qu'elle en fait » : les demandes du coffre qui attendent un accord."""
    n = len(waiting_requests(s))
    return n, plural(n, "demande du coffre attend un accord", "demandes du coffre attendent un accord")


@VAULT.inspect("tous", title="Tous les coffres", section=SECTION, order=10,
               description="Le coffre de chaque personne : ses catégories et ce qu'elle peut en faire, ses partages, ce "
                           "qui est à revoir. Jamais une valeur : chacun ouvre les siennes dans son espace.")
def _all(s: VaultState, frame: Frame, ctx: InspectContext) -> list[Block]:
    if (missing := _no_port(ctx)) is not None:
        return missing
    store = store_of(ctx.ports)
    every = vaults(store)
    entries = sum(len(v.entries) for v in every)
    review = sum(len(v.review) for v in every)
    shares = store.shares()
    cards = store.cards()
    links = links_of(store, every)
    waiting = waiting_requests(s)
    rows = []
    for v in every:
        rows.append(Row((Text(name_of(frame, v.owner)), str(len(v.entries)), str(len(v.categories)),
                         str(sum(1 for e in v.entries if e.level is not None)), str(len(v.review)),
                         str(sum(1 for x in shares if x.owner == v.owner)),
                         str(sum(1 for _v, _e, _l in links if _v.owner == v.owner))),
                        href=Ref.subject("person", v.owner, name_of(frame, v.owner))))
    return [Stats((Stat("Coffres", str(len(every))), Stat("Entrées", str(entries), f"dont {review} à revoir"),
                   Stat("Partages", str(len(shares)), plural(len(cards), "carte en cours", "cartes en cours")),
                   Stat("Apps et services", str(len(links))),
                   Stat("Attendent un accord", str(len(waiting)), tone="warn" if waiting else ""))),
            Table((Column("personne", role="title"), Column("entrées", "num"), Column("catégories", "num"),
                   Column("réglées à part", "num"), Column("à revoir", "num"), Column("partages", "num"),
                   Column("apps et services", "num")), tuple(rows), title=f"Coffres ({len(rows)})",
                  empty="aucun coffre encore : chacun ouvre le sien dans son espace")]


def entries_wanted(store: Any, frame: Frame, every: Sequence[Vault], who: str, view: str, text: str
                   ) -> list[tuple[Vault, Entry]]:
    """Les entrées d'une vue d'« Entrées » : de qui, toutes, partagées ou à revoir, cherchées par leur nom, leur clé
    ou un site (jamais l'identifiant)."""
    words = text.casefold().strip()
    out = []
    for v in every:
        if who and v.owner != who:
            continue
        for e in v.entries:
            if words and words not in e.name.casefold() and words not in e.key and \
                    not any(words in site for site in e.sites):
                continue
            if view == REVIEW and not v.health.get(e.id):
                continue
            if view == SHARED_VIEW and not (shares_of(store, e) or store.cards(entry=e.id)):
                continue
            out.append((v, e))
    return out


@VAULT.inspect("entrees", title="Entrées", section=SECTION, order=20,
               params=(Param(WHOSE, "Les entrées de", "hidden"), Param(VIEW, "Vue", "select", VIEWS, default=ALL),
                       Param(TEXT, "Chercher : un nom, un site…")),
               description="Chaque entrée de chaque coffre, sans sa valeur : à qui elle est, sa catégorie, les sites vers "
                           "lesquels elle peut partir, ce qu'elle peut en faire, ses partages et les apps qui s'en "
                           "servent.")
def _entries(s: VaultState, frame: Frame, ctx: InspectContext) -> list[Block]:
    if (missing := _no_port(ctx)) is not None:
        return missing
    store = store_of(ctx.ports)
    found = entries_wanted(store, frame, vaults(store), ctx.param(WHOSE), ctx.param(VIEW, ALL), ctx.param(TEXT))
    found.sort(key=lambda ve: -last_use(store, ve[1]))
    page, pager = paginate(found, ctx.pager(size=ENTRIES_PAGE))
    rows = []
    for v, e in page:
        cat = v.category(e.category)
        rows.append(Row((Text(e.name, secondary=KIND_WORDS.get(e.kind, e.kind)), Text(whose(frame, e.owner)),
                         Text(cat.name if cat is not None else "hors catégorie"), Text(", ".join(e.sites) or "aucun"),
                         level_tag(v.level(e)),
                         Text(", ".join(sorted({short_name(frame, x.person) for x in shares_of(store, e)})) or "—"),
                         Text(", ".join(link.name for link in store.links(e.id)) or "—"),
                         When(last_use(store, e)) if last_use(store, e) else Text("jamais", "muted")),
                        href=Ref.subject(KIND, entry_key(e), e.name)))
    return [Table((Column("entrée", role="title"), Column("à qui", "fit"), Column("catégorie"), Column("sites"),
                   Column("pour elle", "fit", role="badge"), Column("partagée avec"), Column("apps et services"),
                   Column("dernier usage", "fit")), tuple(rows), title=f"Entrées ({len(found)})", pager=pager,
                  empty="aucune entrée ici")]


def done_lines(store: Any, every: Sequence[Vault], since: int, who: str = "") -> list[tuple[Vault, HistoryLine]]:
    """Ce que Mika et les services ont fait des entrées depuis ``since`` : l'historique de chaque coffre, ses seules
    lignes à elle (ou à un service)."""
    out = []
    for v in every:
        if who and v.owner != who:
            continue
        out += [(v, x) for x in lines_since(store, v.owner, since) if is_her(x.who)]
    return sorted(out, key=lambda vx: (-vx[1].at, -vx[1].id))


@dataclass(frozen=True, slots=True)
class Usage:
    """« Ce qu'elle en fait » sur une période : ses envois, ses refus, les accords, les cartes passées, ce que les
    services ont pris."""

    sent: list[tuple[Vault, HistoryLine]]
    refused: list[tuple[Vault, HistoryLine]]
    passed: list[tuple[Vault, HistoryLine]]
    services: list[tuple[Vault, HistoryLine]]
    requests: list[Request]


def done_of(store: Any, s: VaultState | None, every: Sequence[Vault], since: int, who: str = "") -> Usage:
    lines = done_lines(store, every, since, who)
    sent = [(v, x) for v, x in lines if x.action == SENT and x.outcome != REFUSED and x.who == SELF]
    refused = [(v, x) for v, x in lines if x.action == SENT and x.outcome == REFUSED]
    passed = [(v, x) for v, x in lines if x.action == PASSED]
    services = [(v, x) for v, x in lines if x.action == SENT and x.who.startswith(SERVICE_PREFIX)
                and x.outcome != REFUSED]
    requests = [r for r in requests_of(s) if (r.status == rt.WAITING or r.at >= since) and (not who or r.owner == who)]
    return Usage(sent, refused, passed, services, requests)


@VAULT.inspect("fait", title="Ce qu'elle en fait", section=SECTION, order=30, badge=waiting_badge,
               params=(Param(PERIOD, "Période", "select", PERIODS, default=DEFAULT_PERIOD),
                       Param(WHOSE, "Pour", "hidden")),
               description="Ce qu'elle a fait des entrées de chaque coffre : ce que ses apps ont envoyé, ce qui a été "
                           "refusé, les accords demandés et rendus, les entrées qu'elle a fait passer. Jamais une "
                           "valeur : seulement le nom de l'entrée, l'app, le site.")
def _done(s: VaultState, frame: Frame, ctx: InspectContext) -> list[Block]:
    if (missing := _no_port(ctx)) is not None:
        return missing
    store = store_of(ctx.ports)
    since = frame.now - PERIOD_US.get(ctx.param(PERIOD, DEFAULT_PERIOD), PERIOD_US[DEFAULT_PERIOD])
    d = done_of(store, s, vaults(store, health=False), since, ctx.param(WHOSE))
    names = {e.id: e.name for v in vaults(store, health=False) for e in v.entries}

    def line_row(v: Vault, x: HistoryLine) -> Row:
        what, where = said_line(frame, x)
        said, tone = outcome_of(x)
        return Row((When(x.at), Text(names.get(x.entry, "—")), Text(whose(frame, v.owner), "muted"), Text(what),
                    Text(where, "muted"), Badge(said, tone)))

    columns = (Column("quand", "fit"), Column("entrée"), Column("à qui", "fit"), Column("ce qui s'est passé"),
               Column("vers quoi"), Column("issue", "fit", role="badge"))
    requests = tuple(Row((When(r.at), Text(CAPABILITY_SAID.get(r.capability, r.capability)),
                          Text(names.get(r.entry, "—")), Text(whose(frame, r.owner), "muted"),
                          Text(r.app or (short_name(frame, r.person) if r.person else "—"), "muted"),
                          Badge(*REQUEST_SAID.get(r.status, (r.status, ""))))) for r in d.requests[:DONE_PAGE])
    return [Stats((Stat("Envois", str(len(d.sent)), "vers les sites des entrées"),
                   Stat("Refus", str(len(d.refused)), tone="danger" if d.refused else ""),
                   Stat("Accords", str(len(d.requests)), plural(sum(r.status == rt.WAITING for r in d.requests),
                                                              "attend", "attendent"),
                        tone="warn" if any(r.status == rt.WAITING for r in d.requests) else ""),
                   Stat("Cartes passées", str(len(d.passed))), Stat("Connexions des services", str(len(d.services))))),
            Table(columns, tuple(line_row(v, x) for v, x in d.sent[:DONE_PAGE]), title=f"Envois ({len(d.sent)})",
                  empty="aucun envoi sur cette période"),
            Table(columns, tuple(line_row(v, x) for v, x in d.refused[:DONE_PAGE]), title=f"Refus ({len(d.refused)})",
                  empty="aucun refus sur cette période"),
            Table((Column("quand", "fit"), Column("quoi"), Column("entrée"), Column("à qui", "fit"),
                   Column("pour"), Column("où en est", "fit", role="badge")), requests,
                  title=f"Accords ({len(d.requests)})", empty="aucun accord demandé sur cette période"),
            Table(columns, tuple(line_row(v, x) for v, x in d.passed[:DONE_PAGE]),
                  title=f"Cartes passées ({len(d.passed)})", empty="aucune carte passée sur cette période")]


@VAULT.inspect("apps", title="Apps et services", section=SECTION, order=40,
               params=(Param(SORT, "Sorte", "select", SORTS, default=EVERYTHING),),
               description="Ce qui se sert d'une entrée sans que personne ne la tape : les apps de la Forge que son "
                           "propriétaire a acceptées, et les services MCP qui y prennent leur jeton. Chacun ne l'envoie "
                           "que vers les sites de l'entrée.")
def _apps(s: VaultState, frame: Frame, ctx: InspectContext) -> list[Block]:
    if (missing := _no_port(ctx)) is not None:
        return missing
    store = store_of(ctx.ports)
    every = vaults(store, health=False)
    sort = ctx.param(SORT, EVERYTHING)
    since = frame.now - PERIOD_US[DEFAULT_PERIOD]
    rows = []
    for v, e, link in links_of(store, every):
        if (sort == APPS and link.kind != LINK_APP) or (sort == SERVICES and link.kind == LINK_APP):
            continue
        used = link_use(store, e, link, since)
        rows.append(Row((Text(link.name, secondary="app" if link.kind == LINK_APP else "service MCP"), Text(e.name),
                         Text(whose(frame, v.owner), "muted"), level_tag(v.level(e)),
                         Text(", ".join(e.sites) or "—"), When(link.created),
                         Text(f"{used.sent} envois, {used.refused} refus"),
                         When(link.used) if link.used else Text("jamais", "muted")),
                        href=Ref.subject(KIND, entry_key(e), e.name), tone="danger" if used.refused else ""))
    pending = [r for r in waiting_requests(s) if r.capability == LINK]
    asked = tuple(Row((Text(r.app), Text(store.entry(r.entry).name if store.entry(r.entry) else "—"),
                       Text(whose(frame, r.owner), "muted"), When(r.at), Badge(f"attend {whose(frame, r.owner)}",
                                                                              "warn")),
                      href=Ref("approvals", "", "À valider", params=(("demande", str(r.proposal)),)))
                  for r in pending)
    return [Table((Column("app ou service", role="title"), Column("se sert de"), Column("à qui", "fit"),
                   Column("pour elle", "fit", role="badge"), Column("vers"), Column("depuis", "fit"),
                   Column("30 derniers jours"), Column("dernier usage", "fit")), tuple(rows),
                  title=f"Acceptés ({len(rows)})", empty="aucune app ni aucun service ne se sert d'une entrée"),
            Table((Column("app", role="title"), Column("demande"), Column("à qui", "fit"), Column("depuis", "fit"),
                   Column("état", "fit", role="badge")), asked, title=f"Demandés, pas encore acceptés ({len(asked)})",
                  empty="aucune demande en attente")]


# ── la fiche d'une entrée ──


@VAULT.subject(KIND, label="Entrée du coffre", plural="Entrées du coffre", icon="🔑")
def _head(s: VaultState, frame: Frame, ctx: InspectContext, key: str) -> Head | None:
    store = store_of(ctx.ports)
    e = entry_of(store, key)
    if e is None:
        return None
    cat = store.category(e.category) if e.category else None
    badges = [level_tag(level_of(e, cat))]
    if e.level is not None:
        badges.append(Badge("réglée à part", "info"))
    if shares_of(store, e) or store.cards(entry=e.id):
        badges.append(Badge("partagée", "info"))
    facts: list[tuple[str, Any]] = [("à", whose(frame, e.owner)),
                                    ("catégorie", cat.name if cat is not None else "hors catégorie"),
                                    ("sorte", KIND_WORDS.get(e.kind, e.kind)), ("clé pour le code", e.key)]
    return Head(key=key, title=e.name, badges=tuple(badges), facts=tuple(facts),
                back=Ref.view(VAULT.name, "entrees", "Entrées"))


@VAULT.search(KIND)
def _search(s: VaultState, frame: Frame, ctx: InspectContext, text: str, limit: int) -> list[Found]:
    words = text.casefold().strip()
    store = store_of(ctx.ports)
    out = []
    for v in vaults(store, health=False):
        for e in v.entries:
            if not words or words in e.name.casefold() or words in e.key:
                out.append(Found(entry_key(e), e.name, f"{KIND_WORDS.get(e.kind, e.kind)} · à "
                                                       f"{name_of(frame, e.owner)}"))
    return out[:limit]


def _entry_or_note(ctx: InspectContext) -> tuple[Any, Entry] | list[Block]:
    store = store_of(ctx.ports)
    if store is None:
        return [Note(NO_PORT, tone="muted")]
    e = entry_of(store, ctx.subject)
    if e is None:
        return [Note(GONE, tone="warn")]
    return store, e


@VAULT.inspect("qui", title="Qui s'en sert", subject=KIND, order=10,
               description="Les apps acceptées par son propriétaire, et les services MCP qui y prennent leur jeton.")
def _who(s: VaultState, frame: Frame, ctx: InspectContext) -> list[Block]:
    got = _entry_or_note(ctx)
    if isinstance(got, list):
        return got
    store, e = got
    since = frame.now - PERIOD_US[DEFAULT_PERIOD]
    rows = []
    for link in store.links(e.id):
        used = link_use(store, e, link, since)
        rows.append(Row((Text(link.name, secondary="app" if link.kind == LINK_APP else "service MCP"),
                         When(link.created), Text(f"{used.sent} envois, {used.refused} refus"),
                         When(link.used) if link.used else Text("jamais", "muted"))))
    pending = [r for r in waiting_requests(s) if r.capability == LINK and r.entry == e.id]
    return [Table((Column("app ou service", role="title"), Column("depuis", "fit"), Column("30 derniers jours"),
                   Column("dernier usage", "fit")), tuple(rows), title=f"Qui s'en sert ({len(rows)})",
                  empty="aucune app ni aucun service"),
            Table((Column("app", role="title"), Column("depuis", "fit")),
                  tuple(Row((Text(r.app), When(r.at))) for r in pending), title=f"Demandée ({len(pending)})",
                  empty="aucune demande en attente")]


@VAULT.inspect("partages", title="Partages", subject=KIND, order=20,
               description="Avec qui elle est partagée (Utiliser, Modifier), par elle-même ou par sa catégorie, et les "
                           "cartes à usage limité en cours.")
def _shares(s: VaultState, frame: Frame, ctx: InspectContext) -> list[Block]:
    got = _entry_or_note(ctx)
    if isinstance(got, list):
        return got
    store, e = got
    cat = store.category(e.category) if e.category else None
    rows = tuple(Row((Text(name_of(frame, x.person)), Badge(SHARE_SAID.get(x.level, x.level), "info"),
                      Text(f"la catégorie « {cat.name} »" if x.category and cat is not None else "l'entrée"),
                      When(x.created, relative=False)),
                     href=Ref.subject("person", x.person, name_of(frame, x.person)))
                 for x in shares_of(store, e))
    cards = tuple(Row((Text(name_of(frame, c.person)), When(c.created), When(c.expires, relative=False)))
                  for c in store.cards(entry=e.id))
    return [Table((Column("avec", role="title"), Column("niveau", "fit", role="badge"), Column("par"),
                   Column("depuis", "fit")), rows, title=f"Partagée avec ({len(rows)})", empty="partagée avec personne"),
            Table((Column("à", role="title"), Column("reçue", "fit"), Column("expire", "fit")), cards,
                  title=f"Cartes à usage limité ({len(cards)})", empty="aucune carte en cours")]


@VAULT.inspect("historique", title="Historique", subject=KIND, order=30,
               params=(Param(WHAT, "Quoi", "select", HISTORY_FILTERS, default=EVERY_LINE),),
               description="Chaque usage, sans la valeur : qui (son propriétaire, une personne, elle par une app, un "
                           "service), par où, vers quel site, et ce qui s'est passé.")
def _history(s: VaultState, frame: Frame, ctx: InspectContext) -> list[Block]:
    got = _entry_or_note(ctx)
    if isinstance(got, list):
        return got
    store, e = got
    group = history_group_of(ctx.param(WHAT))
    total = store.history_count(e.id, group=group)
    pager = ctx.pager(size=HISTORY_PAGE, total=total)
    rows = []
    for x in store.history(e.id, group=group, limit=pager.size, offset=pager.offset):
        what, where = said_line(frame, x)
        said, tone = outcome_of(x)
        rows.append(Row((When(x.at), Text(who_said(frame, x.who)), Text(what), Text(where, "muted"),
                         Badge(said, tone))))
    return [Table((Column("quand", "fit"), Column("qui", "fit"), Column("ce qui s'est passé"),
                   Column("par où, vers quoi"), Column("issue", "fit", role="badge")), tuple(rows),
                  title="Son historique", pager=pager, empty="rien encore")]


def history_group_of(raw: str) -> str:
    """Le filtre de l'historique que dit l'adresse (``?quoi=``) : un groupe du port, ou vide (tout)."""
    return raw if raw in (BY_HER, BY_PEOPLE, BY_CHANGES) else ""


def rule_words(frame: Frame, line: VaultRule) -> tuple[str, str, str, str]:
    """Une ligne de son tableau de droits, en mots : qui, par où, quand, ce qu'elle en fait."""
    return (who_words(line.who, lambda p: name_of(frame, p.removeprefix(PERSON))) if line.who else "—",
            canal_words(line.canal), when_said(line.when), LEVEL_SAID.get(line.level, line.level))


@VAULT.inspect("droits", title="Droits", subject=KIND, order=40,
               description="Son tableau de droits : qui, par où, quand, ce qu'elle en fait. La ligne par défaut est le "
                           "niveau choisi par son propriétaire ; un opérateur règle les lignes fines dans Réglages › "
                           "Droits.")
def _rights(s: VaultState, frame: Frame, ctx: InspectContext) -> list[Block]:
    got = _entry_or_note(ctx)
    if isinstance(got, list):
        return got
    store, e = got
    cat = store.category(e.category) if e.category else None
    table = table_of(rights_of(frame.env), e, cat)
    rows = tuple(rule_words(frame, line) for line in table.lines)
    return [Table(("qui", "par où", "quand", "ce qu'elle en fait"),
                  (*rows, ("Par défaut", "—", "—", LEVEL_SAID.get(table.default.level, table.default.level))),
                  title=f"Qui peut quoi sur {e.name}"),
            Note("Son propriétaire règle le niveau dans son coffre ; un opérateur règle les lignes fines dans Réglages "
                 "› Droits › Coffres.", tone="muted")]


# ── l'onglet « Coffre » de la fiche d'une personne ──


def _has_vault(s: VaultState, person: str, frame: Frame) -> bool:
    """La fiche d'une personne a l'onglet « Coffre » si elle a un compte : un compte peut avoir son coffre."""
    return any(str(h).startswith(ACCOUNT_PREFIX) for h in (person, *(frame.get(identity_c.HANDLES(person)) or ())))


@VAULT.inspect("coffre", title="Coffre", subject="person", order=66, shown=_has_vault,
               description="Son coffre par catégorie et ce qu'elle peut faire de chacune, ses partages, ce qu'elle en "
                           "fait pour elle.")
def _person(s: VaultState, frame: Frame, ctx: InspectContext) -> list[Block]:
    store = store_of(ctx.ports)
    if store is None:
        return [Note(NO_PORT, tone="muted")]
    v = vault_of(store, ctx.subject)
    if v is None:
        return [Note("Pas encore de coffre : il s'ouvre dans son espace.", tone="muted")]
    rows = tuple(Row((Text(c.name), str(len(v.in_category(c.id))), level_tag(c.level),
                      Text(plural(sum(1 for e in v.in_category(c.id) if v.health.get(e.id)), "à revoir", "à revoir"))))
                 for c in v.categories)
    given = [x for x in store.shares(owner=v.owner)]
    received = [x for x in store.shares(person=v.owner)]
    return [Table((Column("catégorie", role="title"), Column("entrées", "num"), Column("pour elle", "fit", role="badge"),
                   Column("santé", "fit")), rows, title=f"Son coffre ({len(v.entries)})", empty="aucune catégorie"),
            Fields((("elle partage", str(len(given))), ("on lui partage", str(len(received))),
                    ("réglées à part", str(sum(1 for e in v.entries if e.level is not None))),
                    ("à revoir", str(len(v.review)))), title="En bref")]


# ── Réglages › Droits › Coffres ──

#: les ressources de ses tableaux dans la console : ``coffre:<clé du contrat>``
PREFIX = "coffre:"


def resource_key(resource: str) -> str:
    """La clé d'une ressource dans Réglages › Droits : ``coffre:entree:<id>``, ``coffre:categorie:<id>``."""
    return PREFIX + resource


def _category_entry(c: Category) -> Entry:
    """Une catégorie lue comme une entrée qui n'aurait pas son niveau : son tableau, sa ligne par défaut."""
    return Entry(id=0, owner=c.owner, key="", kind="login", name=c.name, category=c.id)


def ruled(store: Any, every: Sequence[Vault], tables: Mapping[str, Any]) -> list[tuple[Vault, Category | None,
                                                                                        Entry | None]]:
    """Ce qui a un tableau à régler, coffre par coffre : chaque catégorie, puis ses entrées réglées à part (un niveau à
    elles, ou un tableau à elles) ; les entrées hors catégorie qui ont le leur à la fin."""
    out: list[tuple[Vault, Category | None, Entry | None]] = []
    for v in every:
        for c in v.categories:
            out.append((v, c, None))
            out += [(v, c, e) for e in v.in_category(c.id)
                    if e.level is not None or entry_resource(e.id) in tables]
        out += [(v, None, e) for e in v.in_category(0) if e.level is not None or entry_resource(e.id) in tables]
    return out


def _title(frame: Frame, v: Vault, c: Category | None, e: Entry | None) -> str:
    who = name_of(frame, v.owner)
    if e is None and c is not None:
        return f"{c.name} · catégorie de {who}"
    return f"{e.name if e is not None else '—'} · entrée de {who}, réglée à part"


@VAULT.rights(RIGHTS_SORT, title="Coffres", order=27,
              description="Ce qu'elle fait de chaque catégorie d'un coffre, et de chaque entrée réglée à part (ADR 0329) "
                          ": la ligne par défaut est le niveau choisi par son propriétaire ; les lignes au-dessus disent "
                          "qui, par où, quand.",
              grants=lambda s, frame, ctx, audience, kind: _grants(frame, ctx, audience, kind))
def _tables(s: VaultState, frame: Frame, ctx: Any) -> list[RuleTable]:
    store = store_of(ctx.ports)
    if store is None:
        return []
    rights = rights_of(frame.env)
    tables = rights.sort(RIGHTS_SORT)
    out = []
    for v, c, e in ruled(store, vaults(store, health=False), tables):
        target = e if e is not None else _category_entry(c) if c is not None else None
        if target is None:
            continue
        resource = entry_resource(e.id) if e is not None else category_resource(c.id) if c is not None else ""
        table = table_of(rights, target, c)
        if e is None and c is not None:
            table = table.model_copy(update={"lines": tuple(tables[resource].lines) if resource in tables else ()})
        count = len(v.in_category(c.id)) if e is None and c is not None else 0
        note = " · ".join(x for x in (LEVEL_SAID.get(table.default.level, ""),
                                      plural(count, "entrée", "entrées") if e is None else "réglée à part",
                                      plural(len(table.lines), "ligne", "lignes") if table.lines else "") if x)
        out.append(RuleTable(resource_key(resource), _title(frame, v, c, e), ("qui", "par où", "quand",
                                                                               "ce qu'elle en fait"),
                             tuple(rule_words(frame, line) for line in table.lines),
                             ("Par défaut", "—", "—", LEVEL_SAID.get(table.default.level, table.default.level)),
                             floors=FLOORS, note=note))
    return out


def _grants(frame: Frame, ctx: Any, audience: Any, kind: str) -> list[Grant]:
    """Ce que chaque catégorie et chaque entrée réglée à part laisse à qui est en face, et la ligne qui en décide : la
    première porte (son propriétaire, ou un partage), puis son tableau."""
    store = store_of(ctx.ports)
    if store is None:
        return []
    rights = rights_of(frame.env)
    tables = rights.sort(RIGHTS_SORT)
    close = closeness_of(frame.env, frame)
    person = person_in_front(audience, kind)
    out = []
    for v, c, e in ruled(store, vaults(store, health=False), tables):
        target = e if e is not None else _category_entry(c) if c is not None else None
        if target is None:
            continue
        resource = resource_key(entry_resource(e.id) if e is not None else category_resource(c.id) if c else "")
        title = _title(frame, v, c, e)
        reaches = bool(person) and (v.owner == person or (
            bool(store.shared_level(e.id, person)) if e is not None else
            any(x.person == person for x in store.shares(category=c.id if c else 0))))
        if not reaches:
            out.append(Grant(resource, title, (("connaît", "non"),), "ni à cette personne, ni partagée avec elle",
                             closed=True))
            continue
        table = table_of(rights, target, c)
        got = vault_allowance(as_seen(table.lines, audience, kind), table.default, audience, kind, rights, close=close)
        if got is None or not got.knows:
            out.append(Grant(resource, title, (("connaît", "non"),), got.why if got is not None else "rien ici",
                             closed=True))
            continue
        out.append(Grant(resource, title, (("connaît", "oui"), ("s'en sert", LEVEL_SAID.get(got.level, got.level))),
                         got.why))
    return out


# ── ce qu'un opérateur fait d'une entrée ──


class NoArgs(BaseModel):
    pass


class LinkArgs(BaseModel):
    lien: Annotated[int, Knob(label="L'app ou le service", widget="hidden")] = Field(ge=1)


class ShareArgs(BaseModel):
    partage: Annotated[int, Knob(label="Le partage", widget="hidden")] = Field(ge=1)


class CardArgs(BaseModel):
    carte: Annotated[int, Knob(label="La carte", widget="hidden")] = Field(ge=1)


def operator_act(frame: Frame, ctx: ActionContext) -> Act:
    """Qui fait le geste et par où : l'opérateur (sa personne), par la console. Seul un opérateur le fait."""
    seen = frame.get(identity_c.IDENTITY(ctx.by))
    if not (seen.authenticated and seen.operator):
        raise Refused("Seul un opérateur fait cela, depuis la console.")
    return Act(person_key(str(frame.get(identity_c.PERSON(ctx.by)) or ctx.by)), VIA_CONSOLE)


def _store(ctx: ActionContext) -> Any:
    store = store_of(ctx.ports)
    if store is None:
        raise Refused(NO_PORT)
    return store


@VAULT.action("retirer_app", title="Retirer l'app ou le service", args=LinkArgs, emits=[], danger=True,
              confirm="Retirer l'accès de cette app ou de ce service à l'entrée ? Il coupe tout de suite ; seul son "
                      "propriétaire peut le redonner.",
              description="L'app (ou le service) ne s'en sert plus : la prochaine demande reçoit « introuvable », ou "
                          "redemande l'accord de son propriétaire. Le redonner reste à lui.")
def _unlink(s: VaultState, frame: Frame, args: LinkArgs, ctx: ActionContext) -> Done:
    act = operator_act(frame, ctx)
    store = _store(ctx)
    found = next(((e, link) for v in vaults(store, health=False) for e in v.entries for link in store.links(e.id)
                  if link.id == args.lien), None)
    if found is None:
        return Done(message="Cette app ne se sert déjà plus de l'entrée : rien à retirer.", tone="info")
    e, link = found
    store.unlink(link.id, act)
    return Done(message=f"Retiré : « {link.name} » ne se sert plus de « {e.name} ».")


@VAULT.action("retirer_partage", title="Retirer le partage", args=ShareArgs, emits=[], danger=True,
              confirm="Retirer ce partage ? L'entrée (ou la catégorie) disparaît de son espace ; seul son propriétaire "
                      "peut la lui redonner.",
              description="La personne n'a plus l'entrée, ou la catégorie entière, dans « Partagées avec moi ». La "
                          "redonner reste à son propriétaire.")
def _unshare(s: VaultState, frame: Frame, args: ShareArgs, ctx: ActionContext) -> Done:
    act = operator_act(frame, ctx)
    store = _store(ctx)
    found = next((x for x in store.shares() if x.id == args.partage), None)
    if found is None or not store.unshare(found.id, act):
        return Done(message="Ce partage n'est plus là : rien à retirer.", tone="info")
    return Done(message=f"Partage retiré : {name_of(frame, found.person)} ne l'a plus.")


@VAULT.action("retirer_carte", title="Retirer la carte", args=CardArgs, emits=[], danger=True,
              confirm="Retirer cette carte ? Elle ne s'ouvre plus, même avant son échéance.",
              description="La carte à usage limité ne s'ouvre plus. En tendre une autre reste à son propriétaire.")
def _drop_card(s: VaultState, frame: Frame, args: CardArgs, ctx: ActionContext) -> Done:
    act = operator_act(frame, ctx)
    store = _store(ctx)
    found: Card | None = next((c for c in store.cards() if c.id == args.carte), None)
    if found is None or not store.drop_card(found.id, act):
        return Done(message="Cette carte n'est plus en cours : rien à retirer.", tone="info")
    return Done(message=f"Carte retirée : {name_of(frame, found.person)} ne peut plus l'ouvrir.")


def _visible(s: VaultState, frame: Frame, key: str, ports: Mapping[str, Any]) -> bool:
    """« Rendre invisible pour Mika » : une entrée qu'elle voit encore."""
    store = store_of(ports)
    e = entry_of(store, key)
    if e is None:
        return False
    return level_of(e, store.category(e.category) if e.category else None) != INVISIBLE


@VAULT.action("rendre_invisible", title="Rendre invisible pour elle", args=NoArgs, emits=[], subject=KIND, order=50,
              danger=True, available=_visible,
              confirm="Rendre cette entrée invisible pour elle ? Ses outils ne la trouvent plus, et une app qui la "
                      "demande reçoit « introuvable ». Son propriétaire peut la lui rouvrir.",
              description="Son niveau propre devient Invisible, quel que soit celui de sa catégorie. Seul son "
                          "propriétaire peut le changer ensuite.")
def _invisible(s: VaultState, frame: Frame, args: NoArgs, ctx: ActionContext) -> Done:
    act = operator_act(frame, ctx)
    store = _store(ctx)
    e = entry_of(store, ctx.subject)
    if e is None:
        raise Refused(GONE)
    store.edit(e.id, EntryChange(level=INVISIBLE), act)
    return Done(message=f"« {e.name} » est invisible pour elle : ses outils ne la trouvent plus.")


__all__ = ["KIND", "PREFIX", "SECTION", "Vault", "entry_key", "entry_of", "initials", "level_of", "said_line",
           "store_of", "vaults"]
