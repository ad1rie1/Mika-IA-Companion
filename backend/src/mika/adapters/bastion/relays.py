"""Les relais dans la base du bastion (ADR 0392) : la seconde part de ``BastionStore`` (``ports/relays.py::RelayRows``).

- **Un relais** est à une personne. Sa clé de branchement n'entre jamais ici : son empreinte seule, par laquelle on le
  retrouve quand il se branche. La remplacer (``rekey_relay``) périme l'ancienne.
- **Une mesure** (un ping, un scan, un échange) s'ouvre avant de partir et se ferme avec ce qui a répondu ; ce qu'un relais rend
  d'un appareil (son nom, la bannière d'un service) vient d'ailleurs : il n'en reste que des caractères imprimables,
  bornés. Un échange (ADR 0395) s'y range de même ; ce qu'il a demandé et rendu arrive déjà masqué.
- **Retirer un relais** retire sa route des machines ; celle qui n'en avait pas d'autre reprend la route serveur, comme
  pour un rebond.

Les écritures passent par la porte de ``BastionStore`` (``_writing``) et disent ce qu'elles changent (``_changed`` : les
relais n'ont pas de clé de machine, leur propriétaire relit le domaine).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import AbstractContextManager
from typing import Any

from sqlalchemy import and_, delete, or_, select
from sqlalchemy.orm import Session as SqlSession

from mika.adapters.bastion.checks import (
    actor_key,
    counted,
    free_key,
    kept_text,
    known_level,
    owner_key,
    printable,
)
from mika.adapters.bastion.models import ADDRESS, MachineRow, MeasureRow, RelayRow
from mika.ports.bastion import (
    ASK,
    GRANTS,
    INVISIBLE,
    NAME_MAX,
    PURPOSE_MAX,
    REFUSALS,
    BastionError,
    person_key,
)
from mika.ports.exchanges import Said, ask_json, kept_ask, said_json, said_of
from mika.ports.relays import (
    BANNER_MAX,
    HOSTNAME_MAX,
    KINDS,
    NAME_SEEN_MAX,
    NETWORKS_MAX,
    RELAYS_MAX,
    SCAN_ADDRESSES_MAX,
    SYSTEM_MAX,
    VERSION_MAX,
    Measure,
    MeasureDraft,
    OpenPort,
    Relay,
    RelayChange,
    Seen,
    relay_route,
    seen_json,
)
from mika.ports.sql import fit, json_values
from mika.ports.ssh import ROUTE_SERVER

M, R, ME = MachineRow, RelayRow, MeasureRow
#: ce que rend une liste de mesures au plus
MEASURES_MAX = 200


class RelayPart:
    """Les relais et leurs mesures. ``BastionStore`` lui donne sa porte d'écriture, sa lecture, son horloge et ce qui
    dit ce qu'une écriture change."""

    _now: Callable[[], int]
    _writing: Callable[[], AbstractContextManager[SqlSession]]
    _reading: Callable[[], AbstractContextManager[SqlSession]]
    _changed: Callable[..., None]

    # ── ce qu'on lit ──
    def relays(self, *, owner: str | None = None) -> list[Relay]:
        q = select(R)
        if owner is not None:
            q = q.where(R.owner == person_key(owner))
        with self._reading() as s:
            rows = [_relay(r) for r in s.scalars(q)]
        return sorted(rows, key=lambda r: (r.name.casefold(), r.id))

    def relay(self, relay_id: int) -> Relay | None:
        with self._reading() as s:
            row = s.get(R, int(relay_id))
            return _relay(row) if row is not None else None

    def relay_by_digest(self, digest: str) -> Relay | None:
        if not digest:
            return None
        with self._reading() as s:
            row = s.scalar(select(R).where(R.digest == digest))
            return _relay(row) if row is not None else None

    # ── les siens ──
    @staticmethod
    def _relay_row(s: SqlSession, relay_id: int) -> RelayRow:
        row = s.get(R, int(relay_id))
        if row is None:
            raise BastionError("relais inconnu")
        return row

    @staticmethod
    def _relay_key(s: SqlSession, owner: str, wanted: str, name: str, but: int = 0) -> str:
        return free_key(set(s.scalars(select(R.key).where(R.owner == owner, R.id != but))), wanted, name, "relais")

    def add_relay(self, owner: str, name: str, digest: str, *, key: str = "", purpose: str = "",
                  level: str = ASK, packed_for: str = "") -> Relay:
        owner = owner_key(owner)
        name = kept_text(name, NAME_MAX, "nom", required=True)
        purpose, level = kept_text(purpose, PURPOSE_MAX, "à quoi il sert", lines=True), known_level(level)
        with self._writing() as s:
            if len(list(s.scalars(select(R.id).where(R.owner == owner)))) >= RELAYS_MAX:
                raise BastionError(f"trop de relais (au plus {RELAYS_MAX})")
            now = self._now()
            row = R(owner=owner, key=self._relay_key(s, owner, key, name), name=name, purpose=purpose, level=level,
                    digest=digest, created=now, updated=now, packed=now if packed_for else 0, packed_for=packed_for)
            s.add(row)
            s.flush()
            self._changed((), (owner,))
            return _relay(row)

    def edit_relay(self, relay_id: int, change: RelayChange) -> Relay:
        with self._writing() as s:
            row = self._relay_row(s, relay_id)
            if change.name is not None:
                row.name = kept_text(change.name, NAME_MAX, "nom", required=True)
            if change.key is not None:
                row.key = self._relay_key(s, row.owner, change.key, row.name, but=row.id)
            if change.purpose is not None:
                row.purpose = kept_text(change.purpose, PURPOSE_MAX, "à quoi il sert", lines=True)
            if change.level is not None:
                row.level = known_level(change.level)
            row.updated = self._now()
            s.flush()
            self._changed((), (row.owner,))
            return _relay(row)

    def rekey_relay(self, relay_id: int, digest: str, *, packed_for: str = "") -> Relay:
        with self._writing() as s:
            row = self._relay_row(s, relay_id)
            row.digest, row.updated = digest, self._now()
            row.packed, row.packed_for = row.updated if packed_for else 0, packed_for
            s.flush()
            self._changed((), (row.owner,))
            return _relay(row)

    def drop_relay(self, relay_id: int) -> int:
        with self._writing() as s:
            row = s.get(R, int(relay_id))
            if row is None:
                return 0
            self._changed((), (row.owner,))
            return self._gone(s, row)

    def _gone(self, s: SqlSession, row: RelayRow) -> int:
        self._unroute(s, relay_route(row.id))
        n = counted(s.execute(delete(ME).where(ME.relay == row.id)))
        return n + counted(s.execute(delete(R).where(R.id == row.id)))

    def relay_said(self, relay_id: int, *, hostname: str = "", system: str = "", version: str = "",
                   networks: Sequence[str] = (), address: str = "") -> Relay:
        with self._writing() as s:
            row = self._relay_row(s, relay_id)
            row.hostname, row.system = printable(hostname, HOSTNAME_MAX), printable(system, SYSTEM_MAX)
            row.version, row.address = printable(version, VERSION_MAX), fit(printable(address, ADDRESS), ADDRESS)
            row.networks = json.dumps([printable(n, ADDRESS) for n in networks][:NETWORKS_MAX])
            row.seen = self._now()
            s.flush()
            self._changed((), (row.owner,))
            return _relay(row)

    def relay_left(self, relay_id: int) -> None:
        with self._writing() as s:
            row = s.get(R, int(relay_id))
            if row is not None:
                row.seen = self._now()
                self._changed((), (row.owner,))

    # ── leurs mesures ──
    def open_measure(self, draft: MeasureDraft) -> Measure:
        if draft.kind not in KINDS:
            raise BastionError(f"mesure inconnue : « {str(draft.kind)[:20]} »")
        with self._writing() as s:
            relay = self._relay_row(s, draft.relay)
            row = ME(relay=relay.id, kind=draft.kind, who=actor_key(draft.who),
                     person=actor_key(draft.person) if draft.person else "",
                     granted_by=actor_key(draft.granted_by) if draft.granted_by else "",
                     grant=draft.grant if draft.grant in GRANTS else "",
                     targets=json.dumps(list(draft.targets), ensure_ascii=False), ports=json.dumps(list(draft.ports)),
                     asked=json.dumps(ask_json(draft.asked), ensure_ascii=False) if draft.asked is not None else "",
                     started=self._now())
            s.add(row)
            s.flush()
            self._changed((), (relay.owner, row.who, row.person))
            return _measure(row)

    def close_measure(self, measure_id: int, *, seen: Sequence[Seen] = (), tried: int = 0,
                      refused: str = "", said: Said | None = None) -> Measure:
        with self._writing() as s:
            row = s.get(ME, int(measure_id))
            if row is None:
                raise BastionError("mesure inconnue")
            if not row.ended:
                row.ended = max(self._now(), int(row.started))
            row.hosts = json.dumps([seen_json(h) for h in _clean(seen)], ensure_ascii=False)
            row.tried, row.refused = max(0, int(tried)), refused if refused in REFUSALS else ""
            if said is not None:
                row.said = json.dumps(said_json(said), ensure_ascii=False)
            s.flush()
            relay = s.get(R, row.relay)
            self._changed((), (relay.owner if relay is not None else "", row.who, row.person))
            return _measure(row)

    def measure(self, measure_id: int) -> Measure | None:
        with self._reading() as s:
            row = s.get(ME, int(measure_id))
            return _measure(row) if row is not None else None

    def measures(self, *, relay: int | None = None, opened: bool | None = None, limit: int = 50,
                 offset: int = 0) -> list[Measure]:
        q = select(ME)
        if relay is not None:
            q = q.where(ME.relay == int(relay))
        if opened is not None:
            q = q.where(ME.ended == 0) if opened else q.where(ME.ended != 0)
        q = q.order_by(ME.started.desc(), ME.id.desc()).limit(max(1, min(int(limit), MEASURES_MAX))) \
            .offset(max(0, int(offset)))
        with self._reading() as s:
            return [_measure(r) for r in s.scalars(q)]

    # ── ce que les machines et l'oubli en demandent (dans l'écriture de l'appelant) ──
    @staticmethod
    def _own_relay(s: SqlSession, relay_id: int, owner: str) -> None:
        """Une machine ne passe que par un relais de son propriétaire."""
        row = s.get(R, relay_id)
        if row is None or row.owner != owner:
            raise BastionError(f"une route par un relais inconnu (n° {relay_id})")

    def _unroute(self, s: SqlSession, route: str) -> None:
        """Cette route part des machines qui la prenaient ; sans autre, la route serveur."""
        for other in s.scalars(select(M).where(M.routes.contains(route, autoescape=True))):
            before = json_values(other.routes)
            if route in before:
                other.routes = json.dumps([r for r in before if r != route] or [ROUTE_SERVER])
                self._changed((other.id,), (other.owner,))

    def _drop_relays(self, s: SqlSession, owner: str) -> int:
        """Tous les relais d'une personne."""
        return sum(self._gone(s, row) for row in list(s.scalars(select(R).where(R.owner == owner))))

    @staticmethod
    def _purge_measures(s: SqlSession, cutoff: int) -> int:
        """Les mesures finies avant ``cutoff``, ou jamais fermées et commencées avant."""
        return counted(s.execute(delete(ME).where(or_(and_(ME.ended != 0, ME.ended < cutoff),
                                                      and_(ME.ended == 0, ME.started < cutoff)))))


def _clean(seen: Iterable[Seen]) -> Iterator[Seen]:
    """Ce qu'un relais a rendu, tel qu'on le garde : des caractères imprimables, borné."""
    for i, h in enumerate(seen):
        if i >= SCAN_ADDRESSES_MAX:
            return
        yield Seen(printable(h.address, ADDRESS), printable(h.host, NAME_SEEN_MAX), printable(h.name, NAME_SEEN_MAX),
                   printable(h.mac, 32), round(max(0.0, float(h.ms)), 3), max(0, int(h.sent)), max(0, int(h.received)),
                   printable(h.method, 16), tuple(OpenPort(int(p.port), printable(p.banner, BANNER_MAX))
                                                  for p in h.ports), printable(h.why, 24))


def _seen(raw: Any) -> Seen:
    raw = raw if isinstance(raw, dict) else {}
    ports = [p for p in raw.get("ports") or [] if isinstance(p, dict)]
    return Seen(str(raw.get("address") or ""), str(raw.get("host") or ""), str(raw.get("name") or ""),
                str(raw.get("mac") or ""), float(raw.get("ms") or 0.0), int(raw.get("sent") or 0),
                int(raw.get("received") or 0), str(raw.get("method") or ""),
                tuple(OpenPort(int(p.get("port") or 0), str(p.get("banner") or "")) for p in ports),
                str(raw.get("why") or ""))


def _relay(r: RelayRow) -> Relay:
    return Relay(r.id, r.owner, r.key, r.name, r.purpose or "", r.level or INVISIBLE, int(r.created or 0),
                 int(r.updated or 0), int(r.seen or 0), r.hostname or "", r.system or "", r.version or "",
                 tuple(str(n) for n in json_values(r.networks)), r.address or "", int(r.packed or 0), r.packed_for or "")


def _measure(r: MeasureRow) -> Measure:
    return Measure(r.id, r.relay, r.kind, r.who, tuple(str(t) for t in json_values(r.targets)),
                   tuple(int(p) for p in json_values(r.ports)), r.person or "", r.granted_by or "", r.grant or "",
                   int(r.started or 0), int(r.ended or 0), int(r.tried or 0),
                   tuple(_seen(h) for h in json_values(r.hosts)), r.refused or "", kept_ask(_object(r.asked)),
                   said_of(_object(r.said)))


def _object(text: str) -> Any:
    """Ce qu'un échange a demandé ou rendu ; rien pour une mesure qui n'en est pas un."""
    try:
        return json.loads(text) if text else None
    except ValueError:
        return None


__all__ = ["MEASURES_MAX", "RelayPart"]
