"""Ce que la console montre du bastion (ADR 0331–0334) : Outils › Serveurs, la fiche d'une machine et celle d'une
session, l'onglet « Serveurs » de la fiche d'une personne, sa sorte dans Réglages › Droits, et ce qu'un opérateur y
retire. Ses formes dessinées sont dans la console du domaine (``app/domains/bastion/console/``) ; ces vues en sont les
données, telles que la console en MCP les sert aussi.

- **Outils › Serveurs** (``SECTION``) : « Machines » (``?qui=``), « En ce moment » (les sessions ouvertes), « Sessions »
  (``?qui=``, ``?machine=``, ``?origine=``, ``?periode=``), « Commandes » (``?q=`` : la recherche porte sur les
  commandes, jamais sur le texte des écrans ; ``?vue=`` : toutes, sensibles, en échec), « Clés d'hôte ».
- **La fiche d'une machine** (``machine``, sa clé : ``<propriétaire>~<clé>``) : ses sessions, ses procédures, ses
  accès et droits, sa clé d'hôte. **La fiche d'une session** (``session``, son numéro) : ses commandes ; son écran se
  relit dans la console, jusqu'à la dernière minute enregistrée quand elle est encore ouverte (pas de direct).
- **Aucun secret** : un compte se dit par son identifiant et par le nom de son entrée du coffre, jamais une valeur ;
  une commande et un écran sont rangés masqués.
- **Ce qu'un opérateur retire** (ADR 0334), audité comme tout geste : fermer une session ouverte (ou toutes celles
  d'une machine), couper Mika sur une session, retirer la validation d'une procédure, remettre une clé d'hôte à
  confirmer, retirer un partage, rendre une machine invisible pour elle ; ouvrir ou fermer le réseau local d'une
  machine pour son propriétaire (ADR 0331). Il ne donne aucun accès, ne confirme aucune clé, ne décide aucun accord à
  la place du propriétaire. Les relais, eux, sont à lui de déclarer et de régler (ADR 0392) : ``inspect_relays.py``.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Annotated, Any

from pydantic import BaseModel, Field

from mika.contracts import bastion as bastion_c
from mika.contracts import identity as identity_c
from mika.contracts import runtime as rt
from mika.contracts.bastion import CAPABILITIES, RIGHTS_SORT, machine_resource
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
    Table,
    Text,
    When,
    plural,
)
from mika.kernel.operate import ActionContext, Done, Refused
from mika.kernel.rights import Grant, RuleTable
from mika.plugins.bastion import BASTION, BastionState, Request
from mika.plugins.bastion.rights import as_seen, bastion_allowance, person_in_front, reach, table_of
from mika.ports.bastion import (
    ALONE,
    ASK,
    CHANGED,
    CONFIRMED,
    FORGOTTEN,
    HER,
    HOST_KEY_WORDS,
    INVISIBLE,
    KNOWS,
    ON_SESSION,
    ORIGINS,
    PENDING,
    SHARES,
    VALIDATED,
    Command,
    HostKey,
    Machine,
    MachineChange,
    Procedure,
    Session,
    jump_of,
    origin_kind,
    origin_words,
    person_key,
)
from mika.ports.relays import relay_of, relay_route
from mika.ports.ssh import ROUTE_WORDS, route_of
from mika.vocab.access import PERSON, canal_words, who_words
from mika.vocab.access import when_words as when_said
from mika.vocab.people import ACCOUNT_PREFIX
from mika.vocab.rights import closeness_of, rights_of

SECTION, KIND, SESSION_KIND = "serveurs", "machine", "session"
#: les filtres de ses vues, dans l'adresse
WHOSE, MACHINE_PARAM, ORIGIN, PERIOD, TEXT, VIEW = "qui", "machine", "origine", "periode", "q", "vue"
#: « Machines » : toutes, celles à regarder (une clé à confirmer, une demande qui attend), celles qui sont partagées
ALL, REVIEW, SHARED = "toutes", "regarder", "partagees"
MACHINE_VIEWS = ((ALL, "Toutes"), (REVIEW, "À regarder"), (SHARED, "Partagées"))
#: « Commandes » : toutes, les sensibles, celles en échec (un code autre que 0)
SENSITIVE_VIEW, FAILED = "sensibles", "echec"
COMMAND_VIEWS = ((ALL, "Toutes"), (SENSITIVE_VIEW, "Sensibles"), (FAILED, "En échec"))
PERIODS = (("jour", "Aujourd'hui"), ("7j", "7 jours"), ("30j", "30 jours"), ("1an", "1 an"))
PERIOD_US = {"jour": DAY, "7j": 7 * DAY, "30j": 30 * DAY, "1an": 365 * DAY}
DEFAULT_PERIOD = "7j"
#: ce qu'une vue lit au plus de la base (des sessions, des commandes), puis pagine
READ_MAX = 5000
PAGE = 25

LEVEL_SAID = {INVISIBLE: "Invisible", KNOWS: "La connaît", ASK: "Sur accord", ALONE: "Seule"}
LEVEL_MEANS = {
    INVISIBLE: "Elle ignore que la machine existe.",
    KNOWS: "Elle en parle et relit son historique, sans rien y lancer.",
    ASK: "Chaque commande passe par une carte chez son propriétaire.",
    ALONE: "Elle y lance ce qu'il faut d'elle-même ; une commande sensible reste sur accord.",
}
LEVEL_TONE = {INVISIBLE: "muted", KNOWS: "", ASK: "info", ALONE: "ok"}
SHARE_SAID = dict(SHARES)
#: ce qu'aucune ligne n'ouvre (ADR 0333), dit sous chaque tableau
FLOORS = ("à plusieurs (un salon)", "devant une inconnue", "une commande sensible : toujours une carte",
          "une clé d'hôte nouvelle ou changée", "un compte réservé aux personnes")
NO_PORT = "Le bastion n'est pas branché sur ce serveur."
GONE = "Cette machine n'est plus là."
SESSION_GONE = "Cette session n'est plus là (partie avec sa garde, ou oubliée)."
#: la raison d'une session fermée depuis la console
CLOSED_BY_OPERATOR = "fermée par un opérateur"


# ── lire ──


def store_of(ports: Mapping[str, Any]) -> Any:
    """La base du bastion (le port ``bastion``), ou ``None``."""
    return ports.get("bastion")


def name_of(frame: Frame | None, person: str, her: str = "elle") -> str:
    """Le nom d'une personne (sa clé) ; elle (``HER``) et une personne oubliée se disent à part."""
    if person == HER:
        return her
    if person == FORGOTTEN:
        return "une personne oubliée"
    view = frame.get(identity_c.IDENTITY(person)) if frame is not None and person else None
    return str(getattr(view, "name", "") or person)


def short_name(frame: Frame | None, person: str, her: str = "elle") -> str:
    return name_of(frame, person, her).split(" ", 1)[0] or person


def viewer(frame: Frame | None) -> str:
    """La personne qui regarde la console (sa clé) ; vide hors d'une page."""
    handle = VIEWER.get()
    if not handle or frame is None:
        return ""
    return person_key(str(frame.get(identity_c.PERSON(handle)) or handle))


def whose(frame: Frame | None, person: str) -> str:
    return "toi" if person and person == viewer(frame) else short_name(frame, person)


def machine_key(m: Machine) -> str:
    """La clé d'une machine dans la console : ``<propriétaire>~<clé>``."""
    return f"{m.owner}~{m.key}"


def machine_of(store: Any, key: str) -> Machine | None:
    """La machine d'une clé de la console (``<propriétaire>~<clé>``, ou son numéro)."""
    if store is None or not key:
        return None
    owner, sep, k = key.partition("~")
    if sep:
        return store.by_key(owner, k)
    return store.machine(int(key)) if key.isdigit() and len(key) <= 18 else None


def session_of(store: Any, key: str) -> Session | None:
    return store.session(int(key)) if store is not None and key.isdigit() and len(key) <= 18 else None


def state_of(frame: Frame) -> BastionState | None:
    found = frame.state(BASTION.name)
    return found if isinstance(found, BastionState) else None


def waiting_requests(s: BastionState | None, machine: int = 0) -> list[Request]:
    """Ses demandes d'accord qui attendent (sur une machine), la plus ancienne d'abord."""
    if s is None:
        return []
    out = [q for q in s.requests.values() if q.status == rt.WAITING and q.approval and q.capability in CAPABILITIES
           and (not machine or q.machine == machine)]
    return sorted(out, key=lambda q: q.at)


def held_of(ports: Mapping[str, Any]) -> Any:
    """Le registre des sessions ouvertes (``bastion_sessions``), ou ``None``."""
    return ports.get("bastion_sessions")


def route_said(route: str, names: Mapping[Any, str]) -> str:
    """Une route, en mots : « par le serveur », « rebond par vps », « relais La maison » (``names_in``)."""
    found = route_of(route)
    kind = found[0] if found else route
    jump = jump_of(route)
    if jump:
        return f"rebond par {names.get(jump, '?')}"
    if relay_of(route) and route in names:
        return f"relais {names[route]}"
    return ROUTE_WORDS.get(kind, kind or "—")


def origin_said(s: Session) -> str:
    return origin_words(s.origin)


def current_key(keys: Sequence[HostKey]) -> HostKey | None:
    """La clé d'hôte qui compte : celle qui attend (à confirmer, changée), sinon la confirmée."""
    for state in (CHANGED, PENDING, CONFIRMED):
        found = [k for k in keys if k.state == state]
        if found:
            return max(found, key=lambda k: k.last_seen or k.seen)
    return None


def every_machine(store: Any) -> list[Machine]:
    return list(store.machines()) if store is not None else []


def last_activity(store: Any, m: Machine) -> int:
    found = store.sessions(machine=m.id, limit=1)
    return max((s.ended or s.started) for s in found) if found else 0


@dataclass(frozen=True, slots=True)
class Watch:
    """Ce qu'une machine a à regarder : sa clé d'hôte qui attend, ses demandes qui attendent."""

    key: HostKey | None
    waiting: int

    @property
    def any(self) -> bool:
        return self.waiting > 0 or (self.key is not None and self.key.state in (PENDING, CHANGED))


def watch_of(store: Any, s: BastionState | None, m: Machine) -> Watch:
    return Watch(current_key(store.host_keys(m.id)), len(waiting_requests(s, m.id)))


def machines_wanted(store: Any, s: BastionState | None, who: str, view: str) -> list[Machine]:
    """Les machines d'une personne (``who``, vide : de tout le monde), selon la vue."""
    out = [m for m in every_machine(store) if not who or m.owner == who]
    if view == REVIEW:
        out = [m for m in out if watch_of(store, s, m).any]
    elif view == SHARED:
        out = [m for m in out if store.shares(machine=m.id)]
    return out


def sessions_wanted(store: Any, frame: Frame, *, who: str = "", machine: int = 0, origin: str = "",
                    period: str = DEFAULT_PERIOD) -> list[Session]:
    since = frame.now - PERIOD_US.get(period, PERIOD_US[DEFAULT_PERIOD])
    found = store.sessions(machine=machine or None, who=who or None, limit=READ_MAX)
    return [x for x in found if (not origin or origin_kind(x.origin) == origin) and (x.started >= since or not x.ended)]


def commands_wanted(store: Any, *, text: str = "", who: str = "", machine: int = 0, view: str = ALL
                    ) -> list[Command]:
    found = store.commands(machine=machine or None, who=who or None, text=text, limit=READ_MAX)
    if view == SENSITIVE_VIEW:
        found = [c for c in found if c.sensitive]
    elif view == FAILED:
        found = [c for c in found if c.exit_status not in (None, 0)]
    return found


def _no_port(ctx: InspectContext) -> list[Block] | None:
    return [Note(NO_PORT, tone="muted")] if store_of(ctx.ports) is None else None


def level_tag(level: str) -> Badge:
    return Badge(LEVEL_SAID.get(level, level), LEVEL_TONE.get(level, ""))


def names_in(store: Any) -> dict[Any, str]:
    """Le nom de chaque machine, par son numéro, et de chaque relais, par sa route (``relais:<n>``, ADR 0392)."""
    return {m.id: m.name for m in every_machine(store)} | (
        {relay_route(r.id): r.name for r in store.relays()} if store is not None else {})


def _session_row(frame: Frame, s: Session, names: Mapping[int, str]) -> Row:
    issue = Badge("ouverte", "ok") if not s.ended else Badge(s.reason or "terminée", "")
    return Row((When(s.started), Text(name_of(frame, s.who)), Text(names.get(s.machine, "?")), Text(s.user),
                Text(origin_said(s)), Text(route_said(s.route, names)), issue),
               href=Ref.subject(SESSION_KIND, str(s.id), f"n° {s.id}"))


SESSION_COLUMNS = (Column("début", role="title"), Column("qui"), Column("machine"), Column("compte"),
                   Column("d'où"), Column("route"), Column("issue", "fit", role="badge"))


# ── Outils › Serveurs ──


@BASTION.inspect("machines", title="Machines", section=SECTION, order=10,
                 params=(Param(WHOSE, "Les machines de", "text"),
                         Param(VIEW, "Vue", "select", MACHINE_VIEWS, default=ALL)),
                 description="Les machines de chacun : à qui, leur adresse, ce qu'elle peut y faire, ce qui y est "
                             "ouvert. Jamais un secret : chacun règle les siennes dans son espace.")
def _machines(s: BastionState, frame: Frame, ctx: InspectContext) -> list[Block]:
    if (missing := _no_port(ctx)) is not None:
        return missing
    store = store_of(ctx.ports)
    who = person_key(str(ctx.params.get(WHOSE, "") or ""))
    rows, names = [], names_in(store)
    for m in machines_wanted(store, s, who, str(ctx.params.get(VIEW, "") or ALL)):
        opened = len(store.sessions(machine=m.id, opened=True, limit=100))
        rows.append(Row((Text(m.name), Text(name_of(frame, m.owner)), Text(f"{m.host}:{m.port}"),
                         Text(", ".join(route_said(r, names) for r in m.routes)), level_tag(m.level), str(opened),
                         When(last_activity(store, m)) if last_activity(store, m) else "—"),
                        href=Ref.subject(KIND, machine_key(m), m.name)))
    return [Table((Column("machine", role="title"), Column("à qui"), Column("adresse"), Column("route"),
                   Column("pour elle", "fit", role="badge"), Column("ouvertes", "num"), Column("activité")),
                  tuple(rows), title=f"Machines ({len(rows)})", empty="aucune machine")]


@BASTION.inspect("en-cours", title="En ce moment", section=SECTION, order=20,
                 description="Les sessions ouvertes maintenant, et ce qu'elle y fait en rebond. Une session ouverte "
                             "se relit jusqu'à sa dernière minute enregistrée : rien ne se suit en direct ici.")
def _now(s: BastionState, frame: Frame, ctx: InspectContext) -> list[Block]:
    if (missing := _no_port(ctx)) is not None:
        return missing
    store = store_of(ctx.ports)
    names = names_in(store)
    opened = store.sessions(opened=True, limit=READ_MAX)
    return [Table(SESSION_COLUMNS, tuple(_session_row(frame, x, names) for x in opened),
                  title=f"Sessions ouvertes ({len(opened)})", empty="aucune session ouverte")]


@BASTION.inspect("sessions", title="Sessions", section=SECTION, order=30,
                 params=(Param(WHOSE, "Qui", "text"), Param(MACHINE_PARAM, "Machine", "text"),
                         Param(ORIGIN, "D'où", "select", (("", "Partout"), *ORIGINS)),
                         Param(PERIOD, "Période", "select", PERIODS, default=DEFAULT_PERIOD)),
                 description="Chaque session : qui, quelle machine, quel compte, par où, d'où, ce qui s'y est fait. "
                             "Gardées un an (ou ce que règlent les paramètres) ; l'écran, 90 jours.")
def _sessions(s: BastionState, frame: Frame, ctx: InspectContext) -> list[Block]:
    if (missing := _no_port(ctx)) is not None:
        return missing
    store = store_of(ctx.ports)
    names = names_in(store)
    m = machine_of(store, str(ctx.params.get(MACHINE_PARAM, "") or ""))
    who = str(ctx.params.get(WHOSE, "") or "")
    found = sessions_wanted(store, frame, who=HER if who == "mika" else person_key(who) if who else "",
                            machine=m.id if m is not None else 0, origin=str(ctx.params.get(ORIGIN, "") or ""),
                            period=str(ctx.params.get(PERIOD, "") or DEFAULT_PERIOD))
    return [Table(SESSION_COLUMNS, tuple(_session_row(frame, x, names) for x in found[:200]),
                  title=f"Sessions ({len(found)})", empty="aucune session sur cette période")]


def command_row(frame: Frame, c: Command, names: Mapping[int, str]) -> Row:
    code = "—" if c.exit_status is None else str(c.exit_status)
    return Row((When(c.at), Text(name_of(frame, c.who)), Text(names.get(c.machine, "?")), Text(c.text, kind="code"),
                code, Text(", ".join(c.sensitive) or "—")),
               href=Ref.subject(SESSION_KIND, str(c.session), f"n° {c.session}"))


COMMAND_COLUMNS = (Column("quand"), Column("qui"), Column("machine"), Column("commande", role="title"),
                   Column("code", "num"), Column("sensible"))


@BASTION.inspect("commandes", title="Commandes", section=SECTION, order=40,
                 params=(Param(TEXT, "Chercher", "search", placeholder="rm, apt upgrade, systemctl…"),
                         Param(WHOSE, "Qui", "text"), Param(VIEW, "Vue", "select", COMMAND_VIEWS, default=ALL)),
                 description="Les commandes de chaque session, masquées. La recherche porte sur les commandes, jamais "
                             "sur ce que les écrans ont affiché (ADR 0334).")
def _commands(s: BastionState, frame: Frame, ctx: InspectContext) -> list[Block]:
    if (missing := _no_port(ctx)) is not None:
        return missing
    store = store_of(ctx.ports)
    names = names_in(store)
    who = str(ctx.params.get(WHOSE, "") or "")
    found = commands_wanted(store, text=str(ctx.params.get(TEXT, "") or "")[:200],
                            who=HER if who == "mika" else person_key(who) if who else "",
                            view=str(ctx.params.get(VIEW, "") or ALL))
    return [Table(COMMAND_COLUMNS, tuple(command_row(frame, c, names) for c in found[:200]),
                  title=f"Commandes ({len(found)})", empty="aucune commande")]


def _keys_badge(s: BastionState, frame: Frame, ports: Mapping[str, Any]) -> tuple[int, str] | None:
    """Le compte de l'onglet « Clés d'hôte » : les machines dont la clé est à confirmer ou a changé — leur
    propriétaire la confirme, l'opérateur la regarde."""
    store = store_of(ports)
    if store is None:
        return None
    n = sum(1 for m in every_machine(store)
            if (k := current_key(store.host_keys(m.id))) is not None and k.state in (PENDING, CHANGED))
    return (n, plural(n, "clé d'hôte à confirmer", "clés d'hôte à confirmer")) if n else None


@BASTION.inspect("cles", title="Clés d'hôte", section=SECTION, order=50, badge=_keys_badge,
                 description="La clé d'hôte de chaque machine : confirmée par son propriétaire, ou à confirmer. Elle ne "
                             "confirme jamais une clé ; un opérateur peut seulement en remettre une à confirmer.")
def _keys(s: BastionState, frame: Frame, ctx: InspectContext) -> list[Block]:
    if (missing := _no_port(ctx)) is not None:
        return missing
    store = store_of(ctx.ports)
    rows = []
    for m in every_machine(store):
        k = current_key(store.host_keys(m.id))
        state = HOST_KEY_WORDS.get(k.state, k.state) if k is not None else "jamais jointe"
        rows.append(Row((Text(m.name), Text(name_of(frame, m.owner)),
                         Text(k.fingerprint if k is not None else "—", kind="code"),
                         Badge(state, "ok" if k is not None and k.state == CONFIRMED else "warn" if k else ""),
                         Text(name_of(frame, k.decided_by) if k is not None and k.decided_by else "—")),
                        href=Ref.subject(KIND, machine_key(m), m.name, "cle")))
    return [Table((Column("machine", role="title"), Column("à qui"), Column("empreinte"),
                   Column("état", "fit", role="badge"), Column("confirmée par")), tuple(rows),
                  title=f"Clés d'hôte ({len(rows)})", empty="aucune machine")]


# ── la fiche d'une machine ──


@BASTION.subject(KIND, label="Machine", plural="Machines", icon="🖥")
def _head(s: BastionState, frame: Frame, ctx: InspectContext, key: str) -> Head | None:
    store = store_of(ctx.ports)
    m = machine_of(store, key)
    if m is None:
        return None
    opened = len(store.sessions(machine=m.id, opened=True, limit=100))
    badges = [level_tag(m.level)]
    if opened:
        badges.append(Badge(plural(opened, "session ouverte", "sessions ouvertes"), "ok"))
    facts: list[tuple[str, Any]] = [("à", whose(frame, m.owner)), ("clé pour le code", m.key),
                                    ("adresse", f"{m.host}:{m.port}"),
                                    ("route", ", ".join(route_said(r, names_in(store)) for r in m.routes))]
    return Head(key=machine_key(m), title=m.name, subtitle=m.purpose, badges=tuple(badges), facts=tuple(facts),
                back=Ref.view(BASTION.name, "machines", "Machines"))


@BASTION.search(KIND)
def _search(s: BastionState, frame: Frame, ctx: InspectContext, text: str, limit: int) -> list[Found]:
    words = text.casefold().strip()
    out = [Found(machine_key(m), m.name, f"machine · à {name_of(frame, m.owner)} · {m.host}")
           for m in every_machine(store_of(ctx.ports))
           if not words or words in m.name.casefold() or words in m.key or words in m.host.casefold()]
    return out[:limit]


def _machine_or_note(ctx: InspectContext) -> tuple[Any, Machine] | list[Block]:
    store = store_of(ctx.ports)
    if store is None:
        return [Note(NO_PORT, tone="muted")]
    m = machine_of(store, ctx.subject)
    if m is None:
        return [Note(GONE, tone="warn")]
    return store, m


@BASTION.inspect("historique", title="Sessions", subject=KIND, order=10,
                 description="Les sessions de cette machine, la plus récente d'abord.")
def _machine_sessions(s: BastionState, frame: Frame, ctx: InspectContext) -> list[Block]:
    got = _machine_or_note(ctx)
    if isinstance(got, list):
        return got
    store, m = got
    found = store.sessions(machine=m.id, limit=READ_MAX)
    names = names_in(store)
    return [Table(SESSION_COLUMNS, tuple(_session_row(frame, x, names) for x in found[:200]),
                  title=f"Sessions ({len(found)})", empty="aucune session")]


@BASTION.inspect("procedures", title="Procédures", subject=KIND, order=20,
                 description="Ses procédures : validées par son propriétaire, ou proposées.")
def _procedures(s: BastionState, frame: Frame, ctx: InspectContext) -> list[Block]:
    got = _machine_or_note(ctx)
    if isinstance(got, list):
        return got
    store, m = got
    rows = tuple(Row((Text(p.name), Badge("validée", "ok") if p.state == VALIDATED else Badge("à valider", "warn"),
                      Text(name_of(frame, p.proposed_by) if p.proposed_by else "—"),
                      Text(plural(len(p.steps), "commande", "commandes")))) for p in store.procedures(m.id))
    return [Table((Column("procédure", role="title"), Column("état", "fit", role="badge"), Column("proposée par"),
                   Column("étapes")), rows, title=f"Procédures ({len(rows)})", empty="aucune procédure")]


def rule_words(frame: Frame, line: Any) -> tuple[str, str, str, str]:
    """Une ligne du tableau d'une machine, en mots : qui, par où, quand, ce qu'elle peut y faire."""
    return (who_words(line.who, lambda p: name_of(frame, p.removeprefix(PERSON))) if line.who else "—",
            canal_words(line.canal), when_said(line.when), LEVEL_SAID.get(line.level, line.level))


@BASTION.inspect("acces", title="Accès et droits", subject=KIND, order=30,
                 description="Son tableau (qui, par où, quand, ce qu'elle peut y faire), ses comptes, ses partages.")
def _access(s: BastionState, frame: Frame, ctx: InspectContext) -> list[Block]:
    got = _machine_or_note(ctx)
    if isinstance(got, list):
        return got
    store, m = got
    table = table_of(rights_of(frame.env), m)
    rows = tuple(Row(rule_words(frame, line)) for line in table.lines)
    rows += (Row(("Par défaut", "—", "—", LEVEL_SAID.get(table.default.level, table.default.level)), tone="muted"),)
    accounts = tuple(Row((Text(a.user, kind="code"), Text(f"entrée n° {a.entry}" if a.entry else "aucune"),
                          Text("réservé aux personnes" if a.people_only else "—"))) for a in store.accounts(m.id))
    shares = tuple(Row((Text(name_of(frame, x.person)), Text(SHARE_SAID.get(x.level, x.level))))
                   for x in store.shares(machine=m.id))
    return [Table((Column("qui", role="title"), Column("par où"), Column("quand"), Column("ce qu'elle peut faire")),
                  rows, title="Son tableau"),
            Table((Column("compte", role="title"), Column("au coffre"), Column("marque")), accounts,
                  title="Ses comptes", empty="aucun compte"),
            Table((Column("personne", role="title"), Column("partagée pour")), shares, title="Ses partages",
                  empty="partagée avec personne")]


@BASTION.inspect("cle", title="Clé d'hôte", subject=KIND, order=40,
                 description="Sa clé d'hôte et son historique. Seul son propriétaire la confirme.")
def _host_key(s: BastionState, frame: Frame, ctx: InspectContext) -> list[Block]:
    got = _machine_or_note(ctx)
    if isinstance(got, list):
        return got
    store, m = got
    keys = sorted(store.host_keys(m.id), key=lambda k: k.seen, reverse=True)
    rows = tuple(Row((Text(k.fingerprint, kind="code"), Text(k.algorithm), Badge(HOST_KEY_WORDS.get(k.state, k.state)),
                      When(k.seen) if k.seen else "—",
                      Text(name_of(frame, k.decided_by) if k.decided_by else "—"))) for k in keys)
    return [Table((Column("empreinte", role="title"), Column("type"), Column("état", "fit", role="badge"),
                   Column("vue"), Column("décidée par")), rows, title="Ses clés d'hôte",
                  empty="jamais jointe : aucune clé encore")]


# ── la fiche d'une session ──


@BASTION.subject(SESSION_KIND, label="Session SSH", plural="Sessions SSH", icon="⌨")
def _session_head(s: BastionState, frame: Frame, ctx: InspectContext, key: str) -> Head | None:
    store = store_of(ctx.ports)
    x = session_of(store, key)
    if x is None:
        return None
    m = store.machine(x.machine)
    name = m.name if m is not None else "?"
    badges = (Badge("ouverte", "ok") if not x.ended else Badge(x.reason or "terminée", ""),)
    facts: list[tuple[str, Any]] = [("machine", name), ("compte", x.user), ("route", route_said(x.route, names_in(store))),
                                    ("d'où", origin_said(x))]
    return Head(key=str(x.id), title=f"{name_of(frame, x.who)} sur {name}", badges=badges, facts=tuple(facts),
                back=Ref.view(BASTION.name, "sessions", "Sessions"))


@BASTION.inspect("releve", title="Commandes", subject=SESSION_KIND, order=10,
                 description="Les commandes de cette session, masquées : celles qu'elle a écrites (leur code, leur "
                             "sortie bornée) et celles repérées à l'écran.")
def _session_commands(s: BastionState, frame: Frame, ctx: InspectContext) -> list[Block]:
    store = store_of(ctx.ports)
    if store is None:
        return [Note(NO_PORT, tone="muted")]
    x = session_of(store, ctx.subject)
    if x is None:
        return [Note(SESSION_GONE, tone="warn")]
    found = list(reversed(store.commands(session=x.id, limit=READ_MAX)))
    names = names_in(store)
    return [Table(COMMAND_COLUMNS, tuple(command_row(frame, c, names) for c in found), title="Commandes",
                  empty="aucune commande repérée")]


# ── la fiche d'une personne ──


def _has_servers(s: BastionState, person: str, frame: Frame) -> bool:
    """L'onglet « Serveurs » : à qui a un compte (il peut avoir des machines)."""
    return any(str(h).startswith(ACCOUNT_PREFIX) for h in (person, *(frame.get(identity_c.HANDLES(person)) or ())))


@BASTION.inspect("serveurs", title="Serveurs", subject="person", order=67, shown=_has_servers,
                 description="Ses machines, celles qu'on lui partage, ses dernières sessions.")
def _person(s: BastionState, frame: Frame, ctx: InspectContext) -> list[Block]:
    store = store_of(ctx.ports)
    if store is None:
        return [Note(NO_PORT, tone="muted")]
    person = person_key(ctx.subject)
    mine = store.machines(owner=person)
    shared = [store.machine(x.machine) for x in store.shares(person=person)]
    rows = tuple(Row((Text(m.name), Text("à elle" if m.owner == person else f"de {name_of(frame, m.owner)}"),
                      level_tag(m.level)), href=Ref.subject(KIND, machine_key(m), m.name))
                 for m in [*mine, *(x for x in shared if x is not None)])
    sessions = store.sessions(who=person, limit=20)
    return [Table((Column("machine", role="title"), Column("à qui"), Column("pour elle", "fit", role="badge")), rows,
                  title=f"Ses machines ({len(rows)})", empty="aucune machine"),
            Fields((("ses sessions", str(len(store.sessions(who=person, limit=READ_MAX)))),
                    ("dernière", When(sessions[0].started) if sessions else "—")), title="En bref")]


# ── Réglages › Droits › Serveurs ──

#: les ressources de ses tableaux dans la console : ``serveurs:machine:<id>``
PREFIX = "serveurs:"


def resource_key(m: Machine) -> str:
    return PREFIX + machine_resource(m.id)


def machine_title(frame: Frame, m: Machine) -> str:
    return f"{m.name} · machine de {name_of(frame, m.owner)}"


@BASTION.rights(RIGHTS_SORT, title="Serveurs", order=28,
                description="Ce qu'elle peut faire sur chaque machine (ADR 0333) : la ligne par défaut est le niveau "
                            "choisi par son propriétaire ; les lignes au-dessus disent qui, par où, quand.",
                grants=lambda s, frame, ctx, audience, kind: _grants(frame, ctx, audience, kind))
def _tables(s: BastionState, frame: Frame, ctx: Any) -> list[RuleTable]:
    store = store_of(ctx.ports)
    if store is None:
        return []
    rights = rights_of(frame.env)
    out = []
    for m in every_machine(store):
        table = table_of(rights, m)
        shares = store.shares(machine=m.id)
        note = " · ".join(x for x in (LEVEL_SAID.get(table.default.level, ""),
                                      plural(len(table.lines), "ligne", "lignes") if table.lines else "",
                                      "partagée avec " + ", ".join(short_name(frame, x.person) for x in shares)
                                      if shares else "") if x)
        out.append(RuleTable(resource_key(m), machine_title(frame, m),
                             ("qui", "par où", "quand", "ce qu'elle peut faire"),
                             tuple(rule_words(frame, line) for line in table.lines),
                             ("Par défaut", "—", "—", LEVEL_SAID.get(table.default.level, table.default.level)),
                             floors=FLOORS, note=note))
    return out


def _grants(frame: Frame, ctx: Any, audience: Any, kind: str) -> list[Grant]:
    """Ce que chaque machine laisse à qui est en face, et la ligne qui en décide : la première porte (son propriétaire,
    un partage), puis son tableau."""
    store = store_of(ctx.ports)
    if store is None:
        return []
    rights = rights_of(frame.env)
    close = closeness_of(frame.env, frame)
    person = person_in_front(audience, kind)
    out = []
    for m in every_machine(store):
        title = machine_title(frame, m)
        if not reach(store, m, person):
            out.append(Grant(resource_key(m), title, (("connaît", "non"),),
                             "ni à cette personne, ni partagée avec elle", closed=True))
            continue
        table = table_of(rights, m)
        got = bastion_allowance(as_seen(table.lines, audience, kind), table.default, audience, kind, rights,
                                close=close)
        if got is None or not got.knows:
            out.append(Grant(resource_key(m), title, (("connaît", "non"),), got.why if got is not None else "rien ici",
                             closed=True))
            continue
        out.append(Grant(resource_key(m), title, (("connaît", "oui"), ("y agit", LEVEL_SAID.get(got.level, got.level))),
                         got.why))
    return out


# ── ce qu'un opérateur retire (ADR 0334) ──


class NoArgs(BaseModel):
    pass


class ProcedureArgs(BaseModel):
    procedure: Annotated[int, Knob(label="La procédure", widget="hidden")] = Field(ge=1)


class ShareArgs(BaseModel):
    partage: Annotated[int, Knob(label="Le partage", widget="hidden")] = Field(ge=1)


class MachineArgs(BaseModel):
    machine: Annotated[int, Knob(label="La machine", widget="hidden")] = Field(ge=1)


def operator_of(frame: Frame, ctx: ActionContext) -> str:
    """L'opérateur qui fait le geste (sa clé). Seul un opérateur le fait, depuis la console."""
    seen = frame.get(identity_c.IDENTITY(ctx.by))
    if seen is None or not (seen.authenticated and seen.operator):
        raise Refused("Seul un opérateur fait cela, depuis la console.")
    return person_key(str(frame.get(identity_c.PERSON(ctx.by)) or ctx.by))


def _store(ctx: ActionContext) -> Any:
    store = store_of(ctx.ports)
    if store is None:
        raise Refused(NO_PORT)
    return store


def _machine(ctx: ActionContext, store: Any) -> Machine:
    m = machine_of(store, ctx.subject)
    if m is None:
        raise Refused(GONE)
    return m


async def close_session(ctx: ActionContext, store: Any, session: Session, by: str) -> bool:
    """Fermer une session ouverte : son terminal s'il en a un (il ferme sa ligne), sinon sa ligne seule. Ce que Mika
    y faisait en rebond s'arrête avec elle."""
    terminals = ctx.ports.get("bastion_terminals")
    if terminals is not None and await terminals.close(session.id, by=by, reason=CLOSED_BY_OPERATOR):
        return True
    held = held_of(ctx.ports)
    if held is not None and held.get(session.id) is not None:
        held.release(session.id)
    current = store.session(session.id)
    if current is None or current.ended:
        return False
    store.close_session(session.id, closed_by=by, reason=CLOSED_BY_OPERATOR)
    return True


def _session_open(s: BastionState, frame: Frame, key: str, ports: Mapping[str, Any]) -> bool:
    found = session_of(store_of(ports), key)
    return found is not None and not found.ended


def _her_on(s: BastionState, frame: Frame, key: str, ports: Mapping[str, Any]) -> bool:
    """« Couper son rebond » : sur une session que tient un terminal, quand elle y est — un canal à elle encore ouvert,
    ou une demande qui attend par là."""
    held = held_of(ports)
    found = held.get(int(key)) if held is not None and key.isdigit() and len(key) <= 18 else None
    if found is None or found.cut:
        return False
    store = store_of(ports)
    on = store is not None and any(x.origin == ON_SESSION and x.via_session == int(key) and not x.ended
                                   for x in store.sessions(opened=True, limit=READ_MAX))
    return on or any(q.status == rt.WAITING and _via(q) == int(key) for q in s.requests.values())


def _via(q: Request) -> int:
    """La session par laquelle passe une demande (son canal à côté du shell), ou 0."""
    try:
        return int(json.loads(q.args_json or "{}").get("via_session") or 0)
    except (ValueError, TypeError, AttributeError):
        return 0


@BASTION.action("fermer_session", title="Fermer la session", args=NoArgs, emits=[], subject=SESSION_KIND, order=20,
                danger=True, available=_session_open,
                confirm="Fermer cette session ? Son terminal se ferme tout de suite, et ce qu'elle y faisait s'arrête ; "
                        "son écran reste enregistré.",
                description="La session ouverte se ferme, « fermée par un opérateur » ; sa personne peut en rouvrir une.")
async def _close(s: BastionState, frame: Frame, args: NoArgs, ctx: ActionContext) -> Done:
    by = operator_of(frame, ctx)
    store = _store(ctx)
    session = session_of(store, ctx.subject)
    if session is None or session.ended or not await close_session(ctx, store, session, by):
        return Done(message="Cette session est déjà fermée : rien à fermer.", tone="info")
    return Done(message=f"Session n° {session.id} fermée.")


def _has_open(s: BastionState, frame: Frame, key: str, ports: Mapping[str, Any]) -> bool:
    store = store_of(ports)
    m = machine_of(store, key)
    return m is not None and bool(store.sessions(machine=m.id, opened=True, limit=1))


@BASTION.action("fermer_sessions", title="Fermer ses sessions ouvertes", args=NoArgs, emits=[], subject=KIND,
                order=60, danger=True, available=_has_open,
                confirm="Fermer toutes les sessions ouvertes sur cette machine ? Leurs terminaux se ferment tout de "
                        "suite ; leurs écrans restent enregistrés.",
                description="Chaque session ouverte sur la machine (et celles qui y rebondissent) se ferme.")
async def _close_all(s: BastionState, frame: Frame, args: NoArgs, ctx: ActionContext) -> Done:
    by = operator_of(frame, ctx)
    store = _store(ctx)
    m = _machine(ctx, store)
    n = 0
    terminals = ctx.ports.get("bastion_terminals")
    if terminals is not None:
        n += await terminals.close_machine(m.id, by=by, reason=CLOSED_BY_OPERATOR)
    for session in store.sessions(machine=m.id, opened=True, limit=READ_MAX):
        n += await close_session(ctx, store, session, by)
    if not n:
        return Done(message="Aucune session n'était ouverte sur cette machine.", tone="info")
    return Done(message=f"{plural(n, 'session fermée', 'sessions fermées')} sur « {m.name} ».")


@BASTION.action("couper_mika", title="Couper son rebond", args=NoArgs, emits=[], subject=SESSION_KIND, order=10,
                available=_her_on,
                confirm="Couper son rebond sur cette session ? Ce qu'elle y fait s'arrête, sa carte en attente tombe ; la "
                        "session reste ouverte.",
                description="Elle ne rebondit plus sur cette session ; sa personne peut la lui rendre depuis son "
                            "terminal.")
def _cut(s: BastionState, frame: Frame, args: NoArgs, ctx: ActionContext) -> Done:
    by = operator_of(frame, ctx)
    held = held_of(ctx.ports)
    number = int(ctx.subject) if ctx.subject.isdigit() and len(ctx.subject) <= 18 else 0
    found = held.cut(number, by, on=True) if held is not None and number else None
    if found is None:
        return Done(message="Cette session n'est plus ouverte : rien à couper.", tone="info")
    return Done(message=f"Son rebond est coupé sur la session n° {number}.")


@BASTION.action("retirer_validation", title="Retirer la validation", args=ProcedureArgs,
                emits=[bastion_c.SCHEDULED], danger=True,
                confirm="Retirer la validation de cette procédure ? Elle redevient proposée : ni lancée, ni à son "
                        "heure, tant que son propriétaire ne la revalide pas.",
                description="La procédure redevient proposée et sort de l'horaire. La revalider reste à son "
                            "propriétaire.")
def _withdraw(s: BastionState, frame: Frame, args: ProcedureArgs, ctx: ActionContext) -> Done:
    by = operator_of(frame, ctx)
    store = _store(ctx)
    proc: Procedure | None = store.procedure(args.procedure)
    m = store.machine(proc.machine) if proc is not None else None
    if proc is None or m is None:
        raise Refused("Cette procédure n'existe plus.")
    if proc.state != VALIDATED:
        return Done(message="Cette procédure n'est pas validée : rien à retirer.", tone="info")
    proc = store.withdraw_procedure(proc.id, by)
    draft = bastion_c.SCHEDULED.draft(procedure=proc.id, machine=proc.machine, owner=m.owner, daily_at=-1, digest="",
                                      by=by)
    return Done(drafts=(draft,), message=f"« {proc.name} » redevient proposée : elle ne part plus.")


def _confirmed(s: BastionState, frame: Frame, key: str, ports: Mapping[str, Any]) -> bool:
    store = store_of(ports)
    m = machine_of(store, key)
    return m is not None and any(k.state == CONFIRMED for k in store.host_keys(m.id))


@BASTION.action("cle_a_confirmer", title="Remettre la clé d'hôte à confirmer", args=NoArgs, emits=[], subject=KIND,
                order=70, danger=True, available=_confirmed,
                confirm="Remettre sa clé d'hôte à confirmer ? Personne ne s'y connecte plus, ni elle, tant que son "
                        "propriétaire ne l'a pas reconfirmée.",
                description="La clé confirmée est oubliée : elle se confirmera à la prochaine connexion, par son "
                            "propriétaire seul.")
def _reset_key(s: BastionState, frame: Frame, args: NoArgs, ctx: ActionContext) -> Done:
    by = operator_of(frame, ctx)
    store = _store(ctx)
    m = _machine(ctx, store)
    if not store.reset_host_key(m.id, by):
        return Done(message="Aucune clé n'était confirmée.", tone="info")
    return Done(message=f"La clé d'hôte de « {m.name} » est à confirmer par son propriétaire.")


@BASTION.action("retirer_partage", title="Retirer le partage", args=ShareArgs, emits=[], danger=True,
                confirm="Retirer ce partage ? La machine disparaît de son espace ; seul son propriétaire peut la lui "
                        "redonner.",
                description="La personne n'a plus la machine dans « Partagées avec moi ». La redonner reste à son "
                            "propriétaire.")
async def _unshare(s: BastionState, frame: Frame, args: ShareArgs, ctx: ActionContext) -> Done:
    operator_of(frame, ctx)
    store = _store(ctx)
    found = next((x for x in store.shares() if x.id == args.partage), None)
    if found is None or not store.unshare(found.id):
        return Done(message="Ce partage n'est plus là : rien à retirer.", tone="info")
    m = store.machine(found.machine)
    return Done(message=f"Partage retiré : {name_of(frame, found.person)} n'a plus « {m.name if m else '?'} ».")


def _visible(s: BastionState, frame: Frame, key: str, ports: Mapping[str, Any]) -> bool:
    m = machine_of(store_of(ports), key)
    return m is not None and m.level != INVISIBLE


@BASTION.action("rendre_invisible", title="Rendre invisible pour elle", args=NoArgs, emits=[], subject=KIND,
                order=50, danger=True, available=_visible,
                confirm="Rendre cette machine invisible pour elle ? Ses outils ne la trouvent plus et ses procédures "
                        "ne partent plus. Son propriétaire peut la lui rouvrir.",
                description="Son niveau devient Invisible. Seul son propriétaire peut le remonter ensuite.")
def _invisible(s: BastionState, frame: Frame, args: NoArgs, ctx: ActionContext) -> Done:
    operator_of(frame, ctx)
    store = _store(ctx)
    m = _machine(ctx, store)
    store.edit_machine(m.id, MachineChange(level=INVISIBLE))
    return Done(message=f"« {m.name} » est invisible pour elle : ses outils ne la trouvent plus.")


def _local(ctx: ActionContext, frame: Frame, machine: int, opened: bool) -> Done:
    by = operator_of(frame, ctx)
    store = _store(ctx)
    m = store.machine(machine)
    if m is None:
        raise Refused(GONE)
    if m.local_open == opened:
        return Done(message="C'était déjà le cas.", tone="info")
    store.open_local(m.id, by, opened)
    if opened:
        return Done(message=f"« {m.name} » peut joindre son adresse locale par la route serveur, pour "
                            f"{name_of(frame, m.owner)}.")
    return Done(message=f"Le réseau local est refermé pour « {m.name} » (sauf à un opérateur).")


@BASTION.action("ouvrir_reseau_local", title="Ouvrir le réseau local", args=MachineArgs, emits=[],
                confirm="Laisser cette machine joindre une adresse privée ou locale par la route serveur, pour son "
                        "propriétaire ?",
                description="Par la route serveur, son adresse locale lui est permise (ADR 0331), à la demande de son "
                            "propriétaire ; refermable à tout moment.")
def _open_local(s: BastionState, frame: Frame, args: MachineArgs, ctx: ActionContext) -> Done:
    return _local(ctx, frame, args.machine, True)


@BASTION.action("fermer_reseau_local", title="Fermer le réseau local", args=MachineArgs, emits=[], danger=True,
                confirm="Refermer le réseau local pour cette machine ? Par la route serveur, son adresse locale ne sera "
                        "plus permise qu'à un opérateur.",
                description="Ce qu'un opérateur avait ouvert pour son propriétaire se referme.")
def _close_local(s: BastionState, frame: Frame, args: MachineArgs, ctx: ActionContext) -> Done:
    return _local(ctx, frame, args.machine, False)


#: ce qu'un opérateur peut faire ici, par nom d'action (``bastion.<nom>``)
GESTURES: Mapping[str, Callable[..., Any]] = {
    "fermer_session": _close, "fermer_sessions": _close_all, "couper_mika": _cut,
    "retirer_validation": _withdraw, "cle_a_confirmer": _reset_key, "retirer_partage": _unshare,
    "rendre_invisible": _invisible, "ouvrir_reseau_local": _open_local, "fermer_reseau_local": _close_local,
}

__all__ = ["ALL", "COMMAND_VIEWS", "MACHINE_PARAM", "ORIGIN", "PERIOD", "TEXT", "VIEW", "WHOSE", "DEFAULT_PERIOD", "FAILED", "FLOORS", "GESTURES", "KIND", "LEVEL_MEANS",
           "LEVEL_SAID", "MACHINE_VIEWS", "PAGE", "PERIODS", "PERIOD_US", "PREFIX", "READ_MAX", "REVIEW", "SECTION",
           "SENSITIVE_VIEW", "SESSION_KIND", "SHARED", "Watch", "command_row", "commands_wanted", "current_key",
           "every_machine", "last_activity", "machine_key", "machine_of", "machines_wanted", "name_of",
           "names_in",
           "origin_said", "resource_key", "route_said", "session_of", "sessions_wanted", "short_name", "state_of",
           "store_of", "viewer", "waiting_requests", "watch_of", "whose"]
