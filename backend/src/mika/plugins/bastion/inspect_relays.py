"""Ce que la console montre des relais (ADR 0392) : l'onglet « Relais » d'Outils › Serveurs, la fiche d'un relais et
celle d'une mesure (un ping, un scan, un échange), et ce qu'un opérateur y fait. Leurs formes dessinées, la déclaration d'un relais
et son zip sont dans la console du domaine (``app/domains/bastion/console/relays.py``) ; ces vues en sont les données,
telles que la console en MCP les sert aussi.

- **La fiche d'un relais** (``relais``, son numéro — celui de sa route ``relais:<n>``) : à qui, s'il est branché, où il
  est, ses mesures. **La fiche d'une mesure** (``mesure``, son numéro) : ce qui a répondu.
- **Ce qu'un opérateur y fait** : le nommer, dire à quoi il sert, régler ce qu'elle peut y mesurer, pinger et scanner,
  le retirer. C'est la seule chose du bastion qu'il règle pour un autre : celui à qui est le relais ne fait que le
  choisir comme route d'une de ses machines, et reste seul à accepter ce qu'elle demande.
- **Aucune clé** : la base n'en a que l'empreinte, rien ici ne la montre.
- Le nom d'un appareil et la bannière d'un service viennent d'un autre réseau : du texte, jamais un lien ni du HTML.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from mika.kernel.forms import Knob
from mika.kernel.frame import Frame
from mika.kernel.inspect import (
    Badge,
    Block,
    Column,
    Found,
    Head,
    InspectContext,
    Note,
    Ref,
    Row,
    Table,
    Text,
    When,
    plural,
)
from mika.kernel.operate import ActionContext, Done, Refused
from mika.plugins.bastion import BASTION, BastionState
from mika.plugins.bastion.inspect import (
    LEVEL_SAID,
    LEVEL_TONE,
    NO_PORT,
    SECTION,
    name_of,
    operator_of,
    store_of,
    whose,
)
from mika.plugins.bastion.measures import answered
from mika.ports.bastion import (
    ALONE,
    ASK,
    CERTIFICATE,
    CUT,
    FAILED,
    INVISIBLE,
    KNOWS,
    NAME_MAX,
    NEEDS_CARD,
    NO_TLS,
    NOT_HTTP,
    OUTSIDE,
    PURPOSE_MAX,
    REFERENCE_REFUSED,
    RELAY_AWAY,
    RELAY_BUSY,
    TOO_LONG,
    UNREACHABLE,
    BastionError,
)
from mika.ports.exchanges import EXCHANGES, HTTP, Said, fingerprint_said
from mika.ports.relays import (
    KIND_WORDS,
    PING,
    PINGS,
    PINGS_MAX,
    SCAN,
    SERVICES,
    Measure,
    MeasureDraft,
    Relay,
    RelayChange,
    Seen,
    ping_targets,
    ports_text,
    relays_of,
    scan_ports,
    scan_targets,
    service,
)

RELAY_KIND, MEASURE_KIND = "relais", "mesure"
#: les quatre niveaux d'une machine, dits d'un relais
RELAY_LEVELS = {**LEVEL_SAID, KNOWS: "Le connaît"}
RELAY_GONE = "Ce relais n'est plus là."
NOT_PLUGGED = "Ce relais n'est pas branché : relance le programme sur sa machine."
#: pourquoi une mesure n'est pas allée au bout
STOPPED_SAID = {
    RELAY_AWAY: "le relais s'est débranché", RELAY_BUSY: "le relais fait déjà d'autres mesures",
    TOO_LONG: "arrêtée par le délai", CUT: "le serveur s'est arrêté", FAILED: "tombée en panne",
    # un échange (ADR 0395)
    UNREACHABLE: "l'appareil ne se joint pas", CERTIFICATE: "certificat non reconnu", NO_TLS: "pas de connexion chiffrée",
    NOT_HTTP: "ne parle pas HTTP", OUTSIDE: "hors de ce réseau", NEEDS_CARD: "il fallait une carte",
    REFERENCE_REFUSED: "une entrée du coffre refusée",
}
#: ce qu'on lit au plus des mesures d'un relais (``adapters/bastion/relays.py::MEASURES_MAX``), et une page
MEASURES_READ, MEASURES_PAGE = 200, 10
#: ce qu'on lit au plus d'un champ : des adresses (64 noms longs, 32 réseaux), des ports
TARGETS_TEXT_MAX, PORTS_TEXT_MAX = 8000, 6000


# ── ce qu'on lit ──


def relay_at(store: Any, key: str) -> Relay | None:
    return store.relay(int(key)) if store is not None and key.isdigit() and len(key) <= 18 else None


def measure_at(store: Any, key: str) -> Measure | None:
    return store.measure(int(key)) if store is not None and key.isdigit() and len(key) <= 18 else None


def plugged_since(ports: Mapping[str, Any], relay: Relay) -> int:
    """Depuis quand il est branché ; 0 : il ne l'est pas (ou rien ne les tient ici)."""
    registry = ports.get("bastion_relays")
    return int(registry.since(relay.id)) if registry is not None else 0


def state_said(relay: Relay, since: int) -> tuple[str, str]:
    """(« branché », son ton) : branché, débranché, jamais branché."""
    return ("branché", "ok") if since else ("débranché", "") if relay.seen else ("jamais branché", "warn")


def through(store: Any, relay: Relay) -> list[Any]:
    """Les machines de son propriétaire qui passent par lui."""
    return [m for m in store.machines(owner=relay.owner) if relay.id in relays_of(m.routes)]


def targets_said(m: Measure, shown: int = 3) -> str:
    """Ce qu'une mesure visait, court : « 192.168.7.0/24 », « nas.lan, 192.168.7.20 et 4 autres »."""
    more = len(m.targets) - shown
    return ", ".join(m.targets[:shown]) + (f" et {plural(more, 'autre', 'autres')}" if more > 0 else "")


def asked_said(m: Measure) -> str:
    """« ping de nas.lan », « scan de 192.168.7.0/24 », « requête GET à http://… », « dialogue telnet avec switch.lan:23 »."""
    if m.kind in EXCHANGES:
        if m.asked is None:
            return KIND_WORDS[m.kind].lower()
        return f"requête {m.asked.method} à {targets_said(m)}" if m.kind == HTTP \
            else f"dialogue {m.asked.protocol} avec {targets_said(m)}"
    return f"{KIND_WORDS.get(m.kind, m.kind).lower()} de {targets_said(m)}"


def ports_asked(m: Measure) -> str:
    """Les ports d'un scan : « les services courants », ou ceux qu'on a demandés."""
    return "les services courants" if set(m.ports) == set(SERVICES) else ports_text(m.ports)


def ms_said(ms: float) -> str:
    """Un temps de réponse : « 0,9 ms », « 38 ms »."""
    return (f"{ms:.1f}" if ms < 10 else f"{ms:.0f}").replace(".", ",") + " ms"


def time_said(h: Seen) -> str:
    """Le temps de réponse d'un hôte qui est là ; sans temps mesuré, comment on le sait : « vu, muet » (il n'a donné que
    son adresse matérielle), « répond » (à un seul de ses ports)."""
    return ms_said(h.ms) if h.ms else "vu, muet" if h.method == "arp" else "répond"


def outcome_said(m: Measure) -> tuple[str, str]:
    """(Ce qu'une mesure a donné, son ton) : « 9 appareils sur 254 », « 3 sur 3 · 1,8 ms », « ne répond pas », « en
    cours », ou pourquoi elle s'est arrêtée."""
    if not m.ended:
        return "en cours", "info"
    if m.kind in EXCHANGES:
        if m.refused:
            return STOPPED_SAID.get(m.refused, STOPPED_SAID[FAILED]), "warn"
        said = m.said or Said()
        if said.status:
            return f"réponse {said.status}", "" if said.status < 400 else "warn"
        return ("a répondu", "") if said.size else ("n'a rien dit", "warn")
    n = answered(m)
    if m.refused and not n:
        return STOPPED_SAID.get(m.refused, STOPPED_SAID[FAILED]), "warn"
    stopped = f" · {STOPPED_SAID.get(m.refused, STOPPED_SAID[FAILED])}" if m.refused else ""
    if m.kind == SCAN:
        return plural(n, "appareil", "appareils") + (f" sur {m.tried}" if m.tried else "") + stopped, ""
    if len(m.targets) == 1 and m.seen:
        h = m.seen[0]
        if not h.received:
            return "nom introuvable" if h.why == "unknown_host" else "ne répond pas", "warn"
        return f"{h.received} sur {h.sent} · {ms_said(h.ms)}{stopped}", ""
    return f"{plural(n, 'répond', 'répondent')} sur {len(m.targets)}{stopped}", "" if n else "warn"


# ── Outils › Serveurs › Relais ──


@BASTION.inspect("relais", title="Relais", section=SECTION, order=60,
                 description="Les programmes posés sur d'autres réseaux : à qui ils sont, s'ils sont branchés, ce qu'on "
                             "joint par eux.")
def _relays(s: BastionState, frame: Frame, ctx: InspectContext) -> list[Block]:
    store = store_of(ctx.ports)
    if store is None:
        return [Note(NO_PORT, tone="muted")]
    rows = []
    for r in store.relays():
        said, tone = state_said(r, plugged_since(ctx.ports, r))
        rows.append(Row((Text(r.name), Text(name_of(frame, r.owner)), Badge(said, tone),
                         Text(r.hostname or "—"), Text(", ".join(r.networks) or "—"),
                         Text(", ".join(m.key for m in through(store, r)) or "—"), level_badge(r)),
                        href=Ref.subject(RELAY_KIND, str(r.id), r.name)))
    return [Table((Column("relais", role="title"), Column("à qui"), Column("état", "fit", role="badge"),
                   Column("machine"), Column("réseaux"), Column("machines jointes"),
                   Column("pour elle", "fit", role="badge")), tuple(rows), title=f"Relais ({len(rows)})",
                  empty="aucun relais")]


def level_badge(r: Relay) -> Badge:
    return Badge(RELAY_LEVELS.get(r.level, r.level), LEVEL_TONE.get(r.level, ""))


# ── la fiche d'un relais ──


@BASTION.subject(RELAY_KIND, label="Relais", plural="Relais", icon="📡")
def _relay_head(s: BastionState, frame: Frame, ctx: InspectContext, key: str) -> Head | None:
    r = relay_at(store_of(ctx.ports), key)
    if r is None:
        return None
    since = plugged_since(ctx.ports, r)
    facts: list[tuple[str, Any]] = [("à", whose(frame, r.owner)), ("clé pour le code", r.key)]
    if since:
        facts.append(("depuis", When(since)))
    if r.hostname:
        facts += [("machine", f"{r.hostname}, {r.system}" if r.system else r.hostname),
                  ("réseaux", ", ".join(r.networks) or "—")]
    return Head(key=str(r.id), title=r.name, subtitle=r.purpose, badges=(Badge(*state_said(r, since)), level_badge(r)),
                facts=tuple(facts), back=Ref.view(BASTION.name, "relais", "Relais"))


@BASTION.search(RELAY_KIND)
def _relay_search(s: BastionState, frame: Frame, ctx: InspectContext, text: str, limit: int) -> list[Found]:
    store, words = store_of(ctx.ports), text.casefold().strip()
    return [Found(str(r.id), r.name, f"relais · à {name_of(frame, r.owner)}")
            for r in (store.relays() if store is not None else ())
            if not words or words in r.name.casefold() or words in r.key or words in r.hostname.casefold()][:limit]


@BASTION.inspect("mesures", title="Mesures", subject=RELAY_KIND, order=10,
                 description="Les pings, les scans et les échanges faits par ce relais, le plus récent d'abord.")
def _relay_measures(s: BastionState, frame: Frame, ctx: InspectContext) -> list[Block]:
    store = store_of(ctx.ports)
    if (r := relay_at(store, ctx.subject)) is None:
        return [Note(RELAY_GONE if store is not None else NO_PORT, tone="muted")]
    rows = tuple(Row((When(m.started), Text(name_of(frame, m.who)), Text(asked_said(m)), Text(outcome_said(m)[0])),
                     href=Ref.subject(MEASURE_KIND, str(m.id), f"n° {m.id}"))
                 for m in store.measures(relay=r.id, limit=MEASURES_READ))
    return [Table((Column("quand", role="title"), Column("qui"), Column("quoi"), Column("ce qui a répondu")), rows,
                  title=f"Mesures ({len(rows)})", empty="aucune mesure")]


# ── la fiche d'une mesure ──


@BASTION.subject(MEASURE_KIND, label="Mesure", plural="Mesures", icon="📶")
def _measure_head(s: BastionState, frame: Frame, ctx: InspectContext, key: str) -> Head | None:
    store = store_of(ctx.ports)
    m = measure_at(store, key)
    if m is None:
        return None
    r = store.relay(m.relay)
    said, tone = outcome_said(m)
    facts: list[tuple[str, Any]] = [("par", r.name if r is not None else "—"), ("demandé par", name_of(frame, m.who))]
    if m.person:
        facts.append(("pour", name_of(frame, m.person)))
    if m.granted_by:
        facts.append(("accordé par", name_of(frame, m.granted_by)))
    if m.kind == SCAN:
        facts.append(("ports", ports_asked(m)))
    return Head(key=str(m.id), title=asked_said(m).capitalize(), badges=(Badge(said, tone),), facts=tuple(facts),
                back=Ref.view(BASTION.name, "relais", "Relais"))


@BASTION.inspect("hotes", title="Ce qui a répondu", subject=MEASURE_KIND, order=10,
                 description="Chaque appareil qui a répondu ; d'un échange, ce qui a été demandé et rendu. Ce qu'il dit "
                             "vient de lui : rien ne le garantit.")
def _measure_hosts(s: BastionState, frame: Frame, ctx: InspectContext) -> list[Block]:
    m = measure_at(store_of(ctx.ports), ctx.subject)
    if m is None:
        return [Note("Cette mesure n'est plus là (partie avec sa garde, ou avec son relais).", tone="warn")]
    if m.kind in EXCHANGES:
        return _exchange_blocks(m)
    rows = tuple(Row((Text(h.address or h.host, kind="mono"), Text(h.name or (h.host if h.host != h.address else "") or "—"),
                      Text(h.mac or "—", kind="mono"),
                      time_said(h) if m.kind == SCAN or h.received else "ne répond pas",
                      Text(", ".join(f"{p.port} {service(p.port)}".strip() for p in h.ports) or "—"))) for h in m.seen)
    return [Table((Column("adresse", role="title"), Column("nom"), Column("carte réseau"), Column("réponse"),
                   Column("ports ouverts")), rows, title=f"Ce qui a répondu ({answered(m)})",
                  empty="rien n'a répondu" if m.ended else "la mesure est en cours")]


def _exchange_blocks(m: Measure) -> list[Block]:
    """Un échange : ce qui a été demandé, ce qui a été rendu, tels que la base les garde (masqués)."""
    ask, said = m.asked, m.said
    if ask is None or said is None:
        return [Note("rien n'est revenu" if m.ended else "l'échange est en cours", tone="muted")]
    rows: list[tuple[str, str]] = [("adresse jointe", said.address or "—")]
    rows += [(f"en-tête envoyé, {k}", v) for k, v in ask.headers]
    if ask.user:
        rows.append(("identifiant", f"{ask.user} ({ask.auth})"))
    if ask.body:
        rows.append(("corps envoyé", ask.body))
    if said.certificate:
        rows.append(("certificat", fingerprint_said(said.certificate)))
    rows += [(k, v) for k, v in said.headers]
    rows += [("envoyé" if t.sent else "reçu", t.text) for t in said.turns]
    if said.text:
        rows.append(("réponse", said.text))
    return [Table((Column("quoi", role="title"), Column("valeur")), tuple(Row((Text(k), Text(v, kind="mono"))) for k, v in rows),
                  title="L'échange", empty="rien")]


# ── ce qu'un opérateur y fait ──

LevelKey = Literal["invisible", "connait", "accord", "seule"]


class RelayArgs(BaseModel):
    nom: Annotated[str, Knob(label="Son nom", help="Ce que voient la personne à qui il est, et elle.")] = \
        Field(min_length=1, max_length=NAME_MAX)
    cle: Annotated[str, Knob(label="Sa clé pour le code", help="Courte, sans espace. Vide : tirée de son nom.")] = \
        Field("", max_length=60)
    sert: Annotated[str, Knob(label="À quoi il sert", help="Elle le lit. Facultatif.")] = Field("", max_length=PURPOSE_MAX)


class LevelArgs(BaseModel):
    niveau: Annotated[LevelKey, Knob(label="Ce qu'elle peut y faire", choices=tuple(RELAY_LEVELS.items()))] = ASK


class ProbeArgs(BaseModel):
    sorte: Annotated[Literal["scan", "ping"], Knob(label="Quoi", choices=((SCAN, "Scanner"), (PING, "Pinger")))] = SCAN
    ou: Annotated[str, Knob(label="Où chercher (un scan)",
                            help="Des adresses, des noms, un réseau privé. Vide : tout son réseau.")] = \
        Field("", max_length=TARGETS_TEXT_MAX)
    ports: Annotated[str, Knob(label="Ports (un scan)", help="22, 80, 8000-8100. Vide : les services courants.")] = \
        Field("", max_length=PORTS_TEXT_MAX)
    hotes: Annotated[str, Knob(label="Qui pinger (un ping)", help="Des adresses ou des noms.")] = \
        Field("", max_length=TARGETS_TEXT_MAX)
    fois: Annotated[int, Knob(label="Combien de fois (un ping)")] = Field(PINGS, ge=1, le=PINGS_MAX)


class NoArgs(BaseModel):
    pass


def _relay(ctx: ActionContext) -> tuple[Any, Relay]:
    store = store_of(ctx.ports)
    if store is None:
        raise Refused(NO_PORT)
    r = relay_at(store, ctx.subject)
    if r is None:
        raise Refused(RELAY_GONE)
    return store, r


def _edited(ctx: ActionContext, change: RelayChange) -> Relay:
    store, r = _relay(ctx)
    try:
        return store.edit_relay(r.id, change)
    except BastionError as exc:
        raise Refused(_sentence(exc)) from None


def _judged(field: str, judge: Callable[[], tuple[Any, ...]]) -> tuple[Any, ...]:
    """Ce qu'un champ demande, jugé ; illisible, le formulaire revient avec ce qu'on a tapé et le dit sous ce champ."""
    try:
        return judge()
    except BastionError as exc:
        raise Refused("Rien n'est parti.", {field: _sentence(exc)}) from None


def _sentence(exc: BastionError) -> str:
    text = str(exc)[:300]
    return text[:1].upper() + text[1:] + ("" if text.endswith((".", ")", "»")) else ".")


def _as_is(s: BastionState, frame: Frame, key: str, ports: Mapping[str, Any]) -> dict[str, Any]:
    r = relay_at(store_of(ports), key)
    return {"nom": r.name, "cle": r.key, "sert": r.purpose} if r is not None else {}


@BASTION.action("modifier_relais", title="Modifier son nom, ce qu'il sert", args=RelayArgs, emits=[], subject=RELAY_KIND,
                order=10, initial=_as_is,
                description="Ce qu'on lit de lui ; sa clé de branchement ne change pas, le programme reste branché.")
def _edit(s: BastionState, frame: Frame, args: RelayArgs, ctx: ActionContext) -> Done:
    operator_of(frame, ctx)
    r = _edited(ctx, RelayChange(name=args.nom, key=args.cle, purpose=args.sert))
    return Done(message=f"« {r.name} » enregistré.")


@BASTION.action("niveau_relais", title="Ce qu'elle peut y faire", args=LevelArgs, emits=[], subject=RELAY_KIND,
                order=20, inline=True,
                description="Pinger et scanner par ce relais. Se connecter en SSH à travers lui suit le niveau de la "
                            "machine.")
def _level(s: BastionState, frame: Frame, args: LevelArgs, ctx: ActionContext) -> Done:
    operator_of(frame, ctx)
    r = _edited(ctx, RelayChange(level=args.niveau))
    return Done(message=f"« {r.name} » : {RELAY_LEVELS[r.level].lower()}.")


@BASTION.action("mesurer_relais", title="Pinger ou scanner", args=ProbeArgs, emits=[], subject=RELAY_KIND, order=30,
                inline=True, description="Depuis la machine du relais, sur son réseau.")
async def _probe(s: BastionState, frame: Frame, args: ProbeArgs, ctx: ActionContext) -> Done:
    by = operator_of(frame, ctx)
    _, r = _relay(ctx)
    registry = ctx.ports.get("bastion_relays")
    if registry is None or not plugged_since(ctx.ports, r):
        raise Refused(NOT_PLUGGED)
    ping = args.sorte == PING
    wanted = [x for x in re.split(r"[\s,;]+", args.hotes if ping else args.ou) if x]
    targets = _judged("hotes", lambda: ping_targets(wanted)) if ping else \
        _judged("ou", lambda: scan_targets(wanted or r.networks))
    ports = () if ping else _judged("ports", lambda: scan_ports(args.ports))
    started = registry.begin(MeasureDraft(relay=r.id, kind=args.sorte, who=by, targets=targets, ports=ports,
                                          count=args.fois))
    return Done(go=Ref.subject(MEASURE_KIND, str(started.id), ""), message="Lancé.", tone="info")


@BASTION.action("retirer_relais", title="Retirer ce relais", args=NoArgs, emits=[], subject=RELAY_KIND, order=90,
                danger=True,
                confirm="Retirer ce relais ? Le programme se débranche, ses mesures partent, et les machines qui "
                        "passaient par lui perdent cette route.",
                description="Ce qui passe par lui se coupe. Une machine qui n'avait pas d'autre route reprend celle du "
                            "serveur.")
def _drop(s: BastionState, frame: Frame, args: NoArgs, ctx: ActionContext) -> Done:
    operator_of(frame, ctx)
    store, r = _relay(ctx)
    store.drop_relay(r.id)  # le registre écoute la base : son fil se ferme aussitôt
    return Done(go=Ref.view(BASTION.name, "relais", ""), message=f"« {r.name} » retiré.")


#: ce que chaque niveau veut dire d'un relais ; « accord » nomme qui accepte (``means``)
LEVEL_MEANS = {
    INVISIBLE: "Elle ignore que ce relais existe.",
    KNOWS: "Elle sait qu'il existe et s'il est branché ; elle n'y demande rien.",
    ALONE: "Elle pinge, scanne et lit une page de ce réseau quand on le lui demande, sans carte. Ce qui envoie quelque "
           "chose, ou part vers Internet, en prend une.",
}


def means(level: str, owner: str) -> str:
    """Un niveau, en une phrase ; ``owner`` : le prénom de celui à qui est le relais (« toi »)."""
    if level == ASK:
        return "Chaque ping, chaque scan, chaque requête passe par une carte que " + (
            "tu acceptes dans ton chat." if owner == "toi" else f"{owner} accepte dans son chat.")
    return LEVEL_MEANS.get(level, "")


__all__ = ["MEASURES_PAGE", "MEASURES_READ", "MEASURE_KIND", "NOT_PLUGGED", "RELAY_KIND", "RELAY_LEVELS", "STOPPED_SAID",
           "asked_said", "means", "measure_at", "ms_said", "outcome_said", "plugged_since", "ports_asked", "relay_at",
           "state_said", "targets_said", "through", "time_said"]
