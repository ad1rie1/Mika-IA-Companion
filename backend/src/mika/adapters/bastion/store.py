"""La base du bastion (``bastion``, déclarée dans ``models`` : SQLite pour les tests, MariaDB en service — ADR 0101,
0331–0334) : les machines de chacun, leurs comptes, leurs clés d'hôte, leurs partages, leurs commandes sensibles,
leurs sessions et leurs commandes, leurs procédures.

- **Aucun secret** : un compte renvoie à une entrée du coffre par son numéro ; une commande et sa sortie arrivent
  masquées par l'appelant (``contracts/bastion.py``). La base ne relit pas un secret, ni n'en garde un.
- **Les clés d'hôte** : une vue inconnue est « à confirmer », « changée » s'il y en avait une confirmée ; une personne
  confirme, jamais elle (``HER``) ; l'ancienne confirmée devient « remplacée ». Ce qu'une machine dit d'elle-même en
  se connectant (sa bannière, l'adresse jointe) ne se garde que sa clé confirmée, et s'efface si son hôte change.
- **Les procédures** : des commandes changées (ou le compte) la ramènent à « proposée » ; une personne valide, jamais
  elle.
- **Les écrans** : une session enregistrée reçoit un chemin sous le dossier ``bastion/`` (``recordings``) — l'année,
  le mois, son numéro (``2026/12/42.cast.gz``) ; l'enregistreur (``adapters/ssh/recorder.py``) y écrit.
- **Garder** (``purge``, la durée vient de l'appelant) : une session et ses commandes partent un an après sa fin (son
  début si elle n'a jamais été fermée), son écran après 90 jours. La place prise (``footprint``) : les écrans comptés
  sur le disque, les sessions et les commandes à peu près (leur texte). **Oublier une personne** (``forget``) : ses machines
  partent avec tout ce qu'elles portent ; sur les machines des autres, ses sessions, ses commandes et ses gestes
  restent sous ``FORGOTTEN``.

- **Chaque écriture dit ce qu'elle change** (``on_change``, ADR 0308 : le sujet ``serveurs``), une fois validée : les
  machines touchées, par leur numéro, et les personnes qui y gagnent ou y perdent un accès (un partage, une machine
  supprimée, un compte parti avec le partage qu'il bornait) ; jamais une commande ni une sortie. Seule la garde
  (``purge``) se tait : ce qu'elle retire a plus d'un an.

Une seule connexion sous SQLite, partagée sous ``_lock`` ; une écriture est une session courte (``_writing``), la
seule porte qui en ouvre une. Pas de veille, pas d'alerte (ADR 0333) : la base ne fait que tenir.
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.orm import Session as SqlSession
from sqlalchemy.orm import sessionmaker

from mika.adapters.bastion.models import (
    ADDRESS,
    BANNER,
    BASTION,
    PERSON,
    RECORDING,
    AccountRow,
    CommandRow,
    HostKeyRow,
    MachineRow,
    ProcedureRow,
    SensitiveRow,
    SessionRow,
    ShareRow,
)
from mika.adapters.changes import Changes, Listener
from mika.adapters.database import Target, as_target
from mika.kernel.language import either
from mika.ports import changes
from mika.ports.bastion import (
    CHANGED,
    COMMAND_MAX,
    CONFIRMED,
    FORGOTTEN,
    GRANTS,
    HER,
    INVISIBLE,
    LEVEL_RANK,
    NAME_MAX,
    NOTE_MAX,
    ORIGIN_WORDS,
    OUTPUT_KEEP,
    PATTERN_MAX,
    PENDING,
    PROPOSED,
    PURPOSE_MAX,
    REASON_MAX,
    REPLACED,
    SCREENS_KEEP_US,
    SESSIONS_KEEP_US,
    SHARE_RANK,
    SOURCES,
    STEPS_MAX,
    TAG_MAX,
    TAGS_MAX,
    USER_MAX,
    VALIDATED,
    Account,
    BastionError,
    Command,
    CommandDraft,
    Footprint,
    HostKey,
    Machine,
    MachineChange,
    MachineDraft,
    MachineShare,
    Procedure,
    ProcedureChange,
    ProcedureDraft,
    Purged,
    SensitiveRule,
    Session,
    SessionDraft,
    jump_of,
    machine_host,
    machine_routes,
    person_key,
    slug_of,
    valid_key,
)
from mika.ports.sql import fit, json_values
from mika.ports.ssh import ROUTE_SERVER, route_of
from mika.vocab.access import SELF

M, A, HK, SH, SE, SS, CM, PR = (MachineRow, AccountRow, HostKeyRow, ShareRow, SensitiveRow, SessionRow, CommandRow,
                                ProcedureRow)
#: ce que garde la liste des codes de sortie d'une session
EXITS_MAX = 100
#: ce que rend une liste au plus
LIST_MAX = 500
#: une empreinte de clé d'hôte, un algorithme
_FINGERPRINT = re.compile(r"[A-Za-z0-9]+:[A-Za-z0-9+/=:._-]{8,110}")
_ALGORITHM = re.compile(r"[A-Za-z0-9@._+-]{1,60}")
#: un identifiant sur une machine : ni blanc, ni caractère de contrôle (``DOMAINE\\nom`` et ``nom@domaine`` passent)
_USER = re.compile(r"[^\s\x00-\x1f\x7f-\x9f]{1,64}")
#: un caractère de contrôle (C0, DEL, C1) ; dans un texte de plusieurs lignes, le saut de ligne et la tabulation passent
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_CONTROL_IN_LINES = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def _now_us() -> int:
    return time.time_ns() // 1000


def _count(result: Any) -> int:
    return int(getattr(result, "rowcount", 0) or 0)


def _text(value: str | None, limit: int, what: str, *, required: bool = False, lines: bool = False) -> str:
    """Un texte rangé : borné, sans caractère de contrôle (une séquence d'échappement dans un nom réécrirait le
    terminal d'un autre) ; ``lines`` : les sauts de ligne et les tabulations y restent permis."""
    value = (value or "").strip()
    if required and not value:
        raise BastionError(f"{what} vide")
    if len(value) > limit:
        raise BastionError(f"{what} trop long ({len(value)} caractères, au plus {limit})")
    if (_CONTROL_IN_LINES if lines else _CONTROL).search(value):
        raise BastionError(f"{what} : un caractère de contrôle n'y a pas sa place")
    return value


def _bounded(text: str, limit: int) -> str:
    """Une sortie gardée : telle quelle si elle tient, sinon son début et sa fin."""
    if len(text) <= limit:
        return text
    half = limit // 2
    cut = f"({len(text) - limit} {either('caractères coupés', 'characters cut')})"
    return f"{text[:half]}\n… {cut} …\n{text[-(limit - half):]}"


def _level(level: str) -> str:
    if level not in LEVEL_RANK:
        raise BastionError(f"niveau inconnu : « {str(level)[:20]} »")
    return level


def _port(port: int) -> int:
    if not isinstance(port, int) or isinstance(port, bool) or not 0 < port < 65536:
        raise BastionError("un port entre 1 et 65535")
    return port


def _tags(tags: Iterable[str]) -> list[str]:
    out: list[str] = []
    for tag in tags:
        tag = " ".join((tag or "").split())
        if not tag:
            continue
        if len(tag) > TAG_MAX:
            raise BastionError(f"étiquette trop longue (au plus {TAG_MAX} caractères)")
        if _CONTROL.search(tag):
            raise BastionError("étiquette : un caractère de contrôle n'y a pas sa place")
        if tag not in out:
            out.append(tag)
    if len(out) > TAGS_MAX:
        raise BastionError(f"trop d'étiquettes ({len(out)}, au plus {TAGS_MAX})")
    return out


def _user(user: str) -> str:
    user = (user or "").strip()
    if not _USER.fullmatch(user):
        raise BastionError(f"identifiant illisible : un mot sans blanc, {USER_MAX} caractères au plus")
    return user


def _who(who: str) -> str:
    """Qui agit, tel qu'on le range : elle (``HER``), une personne (sa clé), une personne oubliée."""
    key = person_key(who or "")
    if not key or len(key) > PERSON:
        raise BastionError("qui agit : illisible")
    return key


def _daily(at: int | None) -> int | None:
    if at is None:
        return None
    if not isinstance(at, int) or isinstance(at, bool) or not 0 <= at < 24 * 60:
        raise BastionError("une heure fixe se dit en minutes après minuit (0 à 1439)")
    return at


class BastionStore:
    """Le port ``bastion`` (``ports/bastion.py::BastionPort``). ``recordings`` : le dossier ``bastion/`` des données,
    où vont les écrans (``None`` : aucun dossier, les chemins ne se résolvent pas)."""

    def __init__(self, path: Path | Target, *, recordings: Path | None = None,
                 now: Callable[[], int] = _now_us) -> None:
        self._now = now
        self._recordings = recordings
        self._lock = threading.RLock()
        target = as_target(path)
        target.ensure()
        self._engine = target.engine(shared=True)
        BASTION.create_all(self._engine)
        self._session = sessionmaker(self._engine, expire_on_commit=False)
        self._changes = Changes()

    # ── ses écritures, et ce qu'elles changent (ADR 0308) ──
    @contextmanager
    def _writing(self) -> Iterator[SqlSession]:
        """Une écriture : une session sous le verrou, validée à la sortie, annulée sur une erreur ; ce qu'elle a noté
        (``_changed``) part ensuite, rien si elle est annulée."""
        with self._lock, self._changes.writing(), self._session.begin() as s:
            yield s

    def on_change(self, fn: Listener) -> None:
        """Prévenir ``fn`` de chaque écriture validée : les machines touchées, les personnes qui y gagnent ou y perdent
        un accès. Appelé dans le fil qui a écrit."""
        self._changes.listen(fn)

    def _changed(self, machines: Iterable[int], people: Iterable[str] = ()) -> None:
        """Ce que l'écriture en cours change : ces machines (aucune : tout le domaine) ; les personnes à prévenir même
        si elles ne voient plus la machine — son propriétaire, qui gagne ou perd un partage."""
        who = {person_key(p) for p in people if p}
        keys = tuple(sorted({str(int(m)) for m in machines if m}, key=int))
        self._changes.note(changes.Change(changes.SERVERS, accounts=tuple(sorted(who - {"", HER, FORGOTTEN})),
                                          keys=keys))

    @contextmanager
    def _reading(self) -> Iterator[SqlSession]:
        with self._lock, self._session() as s:
            yield s

    def close(self) -> None:
        with self._lock:
            self._engine.dispose()

    # ── ce qu'on lit ──
    @staticmethod
    def _machine_row(s: SqlSession, machine_id: int) -> MachineRow:
        row = s.get(M, int(machine_id))
        if row is None:
            raise BastionError("machine inconnue")
        return row

    @staticmethod
    def _owner(owner: str) -> str:
        key = person_key(owner or "")
        if not key or key in (SELF, FORGOTTEN) or len(key) > PERSON:
            raise BastionError("propriétaire illisible")
        return key

    def owners(self) -> list[str]:
        with self._reading() as s:
            return sorted(set(s.scalars(select(M.owner).distinct())))

    def machines(self, *, owner: str | None = None) -> list[Machine]:
        q = select(M)
        if owner is not None:
            q = q.where(M.owner == person_key(owner))
        with self._reading() as s:
            rows = list(s.scalars(q))
        return sorted((_machine(r) for r in rows), key=lambda m: (m.name.casefold(), m.id))

    def machine(self, machine_id: int) -> Machine | None:
        with self._reading() as s:
            row = s.get(M, int(machine_id))
            return _machine(row) if row is not None else None

    def by_key(self, owner: str, key: str) -> Machine | None:
        with self._reading() as s:
            row = s.scalar(select(M).where(M.owner == person_key(owner), M.key == fit(key.strip().lower(), 60)))
            return _machine(row) if row is not None else None

    # ── ses machines ──
    @staticmethod
    def _free_key(s: SqlSession, owner: str, wanted: str, name: str, but: int = 0) -> str:
        taken = set(s.scalars(select(M.key).where(M.owner == owner, M.id != but)))
        if wanted.strip():
            key = wanted.strip().lower()
            if not valid_key(key):
                raise BastionError("clé pour le code : des minuscules, des chiffres, - et _, 60 caractères au plus")
            if key in taken:
                raise BastionError(f"la clé « {key} » sert déjà chez ce propriétaire")
            return key
        base = slug_of(name) or "machine"
        key, n = base, 2
        while key in taken:
            suffix = f"-{n}"
            key, n = base[:60 - len(suffix)] + suffix, n + 1
        return key

    def _routes(self, s: SqlSession, owner: str, routes: Sequence[str], itself: int = 0) -> list[str]:
        """Ses routes : un rebond passe par une machine de son propriétaire, ou qui lui est partagée."""
        out = list(machine_routes(routes, itself=itself))
        for route in out:
            jump = jump_of(route)
            if not jump:
                continue
            row = s.get(M, jump)
            shared = row is not None and row.owner != owner and s.scalar(
                select(SH.id).where(SH.machine == jump, SH.person == owner)) is not None
            if row is None or (row.owner != owner and not shared):
                raise BastionError(f"un rebond par une machine inconnue (n° {jump})")
        return out

    def add_machine(self, owner: str, draft: MachineDraft) -> Machine:
        owner = self._owner(owner)
        name = _text(draft.name, NAME_MAX, "nom", required=True)
        host, port = machine_host(draft.host), _port(draft.port)
        purpose = _text(draft.purpose, PURPOSE_MAX, "à quoi elle sert", lines=True)
        tags, level = _tags(draft.tags), _level(draft.level)
        with self._writing() as s:
            now = self._now()
            row = M(owner=owner, key=self._free_key(s, owner, draft.key, name), name=name, host=host, port=port,
                    purpose=purpose, tags=json.dumps(tags, ensure_ascii=False),
                    routes=json.dumps(self._routes(s, owner, draft.routes)), level=level, created=now, updated=now)
            s.add(row)
            s.flush()
            self._changed((row.id,), (owner,))
            return _machine(row)

    def edit_machine(self, machine_id: int, change: MachineChange) -> Machine:
        with self._writing() as s:
            row = self._machine_row(s, machine_id)
            if change.name is not None:
                row.name = _text(change.name, NAME_MAX, "nom", required=True)
            if change.key is not None:
                row.key = self._free_key(s, row.owner, change.key, row.name, but=row.id)
            where = (row.host, int(row.port))
            if change.host is not None:
                row.host = machine_host(change.host)
            if change.port is not None:
                row.port = _port(change.port)
            if (row.host, int(row.port)) != where:  # ADR 0331 : l'hôte confirmé ne l'est plus à une autre adresse
                row.banner = row.address = ""
                self._unconfirm(s, row.id)
                row.local_open, row.local_by, row.local_at = False, "", 0
            if change.purpose is not None:
                row.purpose = _text(change.purpose, PURPOSE_MAX, "à quoi elle sert", lines=True)
            if change.tags is not None:
                row.tags = json.dumps(_tags(change.tags), ensure_ascii=False)
            if change.routes is not None:
                row.routes = json.dumps(self._routes(s, row.owner, change.routes, itself=row.id))
            if change.level is not None:
                row.level = _level(change.level)
            row.updated = self._now()
            s.flush()
            self._changed((row.id,), (row.owner,))
            return _machine(row)

    def _drop_machines(self, s: SqlSession, ids: Sequence[int], files: list[Path]) -> int:
        n = 0
        for machine_id in ids:
            row = s.get(M, machine_id)
            people = list(s.scalars(select(SH.person).where(SH.machine == machine_id)))
            self._changed((machine_id,), (row.owner if row is not None else "", *people))
            sessions = list(s.scalars(select(SS).where(SS.machine == machine_id)))
            files.extend(p for p in (self._file(r.recording) for r in sessions) if p is not None)
            for table in (A, HK, SH, SE, PR, CM, SS):
                n += _count(s.execute(delete(table).where(table.machine == machine_id)))
            n += _count(s.execute(delete(M).where(M.id == machine_id)))
            jump = f"rebond:{machine_id}"
            for other in s.scalars(select(M).where(M.routes.contains(jump, autoescape=True))):
                routes = [r for r in json_values(other.routes) if r != jump]
                other.routes = json.dumps(routes or [ROUTE_SERVER])
        return n

    @staticmethod
    def _unlink(files: Iterable[Path]) -> None:
        for path in files:
            path.unlink(missing_ok=True)

    def drop_machine(self, machine_id: int) -> int:
        files: list[Path] = []
        with self._writing() as s:
            n = self._drop_machines(s, [int(machine_id)], files)
        self._unlink(files)
        return n

    def open_local(self, machine_id: int, operator: str, opened: bool = True) -> Machine:
        with self._writing() as s:
            row = self._machine_row(s, machine_id)
            row.local_open = bool(opened)
            row.local_by = _who(operator) if opened else ""
            row.local_at = self._now() if opened else 0
            row.updated = self._now()
            s.flush()
            self._changed((row.id,), (row.owner,))
            return _machine(row)

    # ── ses comptes ──
    def accounts(self, machine_id: int) -> list[Account]:
        with self._reading() as s:
            return [_account(r) for r in s.scalars(select(A).where(A.machine == int(machine_id)).order_by(A.id))]

    def account(self, account_id: int) -> Account | None:
        with self._reading() as s:
            row = s.get(A, int(account_id))
            return _account(row) if row is not None else None

    @staticmethod
    def _taken_user(s: SqlSession, machine_id: int, user: str, but: int = 0) -> None:
        if s.scalar(select(A.id).where(A.machine == machine_id, A.user == user, A.id != but)) is not None:
            raise BastionError(f"le compte « {user} » est déjà sur cette machine")

    def add_account(self, machine_id: int, user: str, entry: int, *, people_only: bool = False,
                    note: str = "") -> Account:
        user = _user(user)
        with self._writing() as s:
            machine = self._machine_row(s, machine_id)
            self._taken_user(s, machine.id, user)
            row = A(machine=machine.id, user=user, entry=max(0, int(entry)), people_only=bool(people_only),
                    note=_text(note, NOTE_MAX, "note", lines=True), created=self._now())
            s.add(row)
            s.flush()
            self._changed((machine.id,))
            return _account(row)

    def edit_account(self, account_id: int, *, user: str | None = None, entry: int | None = None,
                     people_only: bool | None = None, note: str | None = None) -> Account:
        with self._writing() as s:
            row = s.get(A, int(account_id))
            if row is None:
                raise BastionError("compte inconnu")
            was = (row.user, int(row.entry or 0))
            if user is not None:
                user = _user(user)
                self._taken_user(s, row.machine, user, but=row.id)  # avant de le poser : sa requête viderait la ligne
                row.user = user
            if entry is not None:
                row.entry = max(0, int(entry))
            if people_only is not None:
                row.people_only = bool(people_only)
            if note is not None:
                row.note = _text(note, NOTE_MAX, "note", lines=True)
            if (row.user, int(row.entry or 0)) != was:  # ce que ses procédures validées ont lu a changé
                self._unvalidate(s, row.id)
            s.flush()
            self._changed((row.machine,))
            return _account(row)

    def _unvalidate(self, s: SqlSession, account_id: int) -> None:
        """Les procédures validées sur ce compte repassent « proposées » (ADR 0333 : valider porte sur ce qui a été
        lu) ; l'horaire les laisse à leur heure suivante."""
        for proc in s.scalars(select(PR).where(PR.account == account_id, PR.state == VALIDATED)):
            proc.state, proc.validated_by, proc.validated_at, proc.updated = PROPOSED, "", 0, self._now()

    def drop_account(self, account_id: int) -> int:
        with self._writing() as s:
            row = s.get(A, int(account_id))
            if row is not None:  # un partage borné à ce compte part avec lui : sa personne perd la machine
                self._unvalidate(s, row.id)
                self._changed((row.machine,), s.scalars(select(SH.person).where(SH.account == row.id)))
            n = _count(s.execute(delete(SH).where(SH.account == int(account_id), SH.account != 0)))
            return n + _count(s.execute(delete(A).where(A.id == int(account_id))))

    def accounts_using(self, entry: int) -> list[Account]:
        if not int(entry):
            return []
        with self._reading() as s:
            return [_account(r) for r in s.scalars(select(A).where(A.entry == int(entry)).order_by(A.id))]

    # ── ses clés d'hôte ──
    def host_keys(self, machine_id: int) -> list[HostKey]:
        with self._reading() as s:
            return [_host_key(r) for r in s.scalars(select(HK).where(HK.machine == int(machine_id))
                                                     .order_by(HK.last_seen.desc(), HK.id.desc()))]

    def expected_host_key(self, machine_id: int) -> str:
        with self._reading() as s:
            return s.scalar(select(HK.fingerprint).where(HK.machine == int(machine_id), HK.state == CONFIRMED)) or ""

    def saw_host_key(self, machine_id: int, algorithm: str, fingerprint: str, *, banner: str = "",
                     address: str = "") -> HostKey:
        algorithm, fingerprint = (algorithm or "").strip(), (fingerprint or "").strip()
        if not _ALGORITHM.fullmatch(algorithm) or not _FINGERPRINT.fullmatch(fingerprint):
            raise BastionError("clé d'hôte illisible")
        with self._writing() as s:
            machine = self._machine_row(s, machine_id)
            now = self._now()
            confirmed = s.scalar(select(HK).where(HK.machine == machine.id, HK.state == CONFIRMED))
            row = s.scalar(select(HK).where(HK.machine == machine.id, HK.fingerprint == fingerprint))
            if row is None:
                row = HK(machine=machine.id, algorithm=algorithm, fingerprint=fingerprint,
                         state=CHANGED if confirmed is not None else PENDING, seen=now, last_seen=now)
                s.add(row)
            else:
                row.last_seen = now
                if row.state == REPLACED:  # une ancienne qui revient : à confirmer de nouveau
                    row.state = CHANGED if confirmed is not None else PENDING
            told = False
            if row.state == CONFIRMED:  # ce qu'elle a dit d'elle-même, sa clé confirmée : le dernier compte
                said = (_printable(banner, BANNER) or machine.banner, _printable(address, ADDRESS) or machine.address)
                told = said != (machine.banner, machine.address)
                machine.banner, machine.address = said
            s.flush()
            if row.state != CONFIRMED or told:  # une connexion ordinaire ne change rien qu'un écran montre
                self._changed((machine.id,))
            return _host_key(row)

    @staticmethod
    def _unconfirm(s: SqlSession, machine_id: int) -> None:
        """Ses clés d'hôte confirmées ou changées repassent « à confirmer » : son adresse a changé (ADR 0331)."""
        for key in s.scalars(select(HK).where(HK.machine == machine_id, HK.state.in_((CONFIRMED, CHANGED)))):
            key.state, key.decided_by, key.decided_at = PENDING, "", 0

    def confirm_host_key(self, machine_id: int, fingerprint: str, by: str) -> HostKey:
        by = _who(by)
        if by == HER:
            raise BastionError("une clé d'hôte se confirme par une personne, jamais par elle")
        with self._writing() as s:
            machine = self._machine_row(s, machine_id)
            if by != machine.owner:  # ADR 0331 : ses secrets ne partent que vers l'hôte qu'il a confirmé
                raise BastionError("une clé d'hôte se confirme par le propriétaire de la machine")
            row = s.scalar(select(HK).where(HK.machine == machine.id, HK.fingerprint == (fingerprint or "").strip()))
            if row is None:
                raise BastionError("cette clé d'hôte n'a pas été vue sur cette machine")
            now = self._now()
            for old in s.scalars(select(HK).where(HK.machine == machine.id, HK.state == CONFIRMED, HK.id != row.id)):
                old.state = REPLACED
            row.state, row.decided_by, row.decided_at = CONFIRMED, by, now
            s.flush()
            self._changed((machine.id,))
            return _host_key(row)

    def reset_host_key(self, machine_id: int, by: str) -> bool:
        by = _who(by)
        with self._writing() as s:
            row = s.scalar(select(HK).where(HK.machine == int(machine_id), HK.state == CONFIRMED))
            if row is None:
                return False
            row.state, row.decided_by, row.decided_at = PENDING, by, self._now()
            self._changed((row.machine,))
            return True

    # ── ses partages ──
    def shares(self, *, machine: int | None = None, person: str | None = None) -> list[MachineShare]:
        q = select(SH)
        if machine is not None:
            q = q.where(SH.machine == int(machine))
        if person is not None:
            q = q.where(SH.person == person_key(person))
        with self._reading() as s:
            return [_share(r) for r in s.scalars(q.order_by(SH.id))]

    def share(self, machine_id: int, person: str, level: str, actor: str, *, account: int = 0) -> MachineShare:
        person, actor = self._owner(person), _who(actor)
        if not SHARE_RANK.get(level):
            raise BastionError(f"niveau de partage inconnu : « {str(level)[:20]} »")
        with self._writing() as s:
            machine = self._machine_row(s, machine_id)
            if person == machine.owner:
                raise BastionError("une machine ne se partage pas à son propriétaire")
            if account:
                found = s.get(A, int(account))
                if found is None or found.machine != machine.id:
                    raise BastionError("ce compte n'est pas sur cette machine")
            row = s.scalar(select(SH).where(SH.machine == machine.id, SH.person == person))
            if row is None:
                row = SH(machine=machine.id, owner=machine.owner, person=person, created=self._now())
                s.add(row)
            row.level, row.account, row.actor = level, int(account), actor
            s.flush()
            self._changed((machine.id,), (machine.owner, person))
            return _share(row)

    def unshare(self, share_id: int) -> bool:
        with self._writing() as s:
            row = s.get(SH, int(share_id))
            if row is not None:
                self._changed((row.machine,), (row.owner, row.person))
            return _count(s.execute(delete(SH).where(SH.id == int(share_id)))) > 0

    def shared_level(self, machine_id: int, person: str) -> str:
        with self._reading() as s:
            return s.scalar(select(SH.level).where(SH.machine == int(machine_id),
                                                   SH.person == person_key(person))) or ""

    # ── ses commandes sensibles ──
    def sensitive_rules(self, machine_id: int) -> list[SensitiveRule]:
        with self._reading() as s:
            return [_rule(r) for r in s.scalars(select(SE).where(SE.machine == int(machine_id)).order_by(SE.id))]

    def add_sensitive(self, machine_id: int, pattern: str, actor: str, *, why: str = "",
                      removed: bool = False) -> SensitiveRule:
        pattern = " ".join((pattern or "").split())
        if not pattern or len(pattern) > PATTERN_MAX:
            raise BastionError(f"une commande ou un chemin, sur une ligne, {PATTERN_MAX} caractères au plus")
        actor, why = _who(actor), _text(why, REASON_MAX, "raison")
        with self._writing() as s:
            machine = self._machine_row(s, machine_id)
            row = s.scalar(select(SE).where(SE.machine == machine.id, SE.pattern == pattern,
                                            SE.removed.is_(bool(removed))))
            if row is None:
                row = SE(machine=machine.id, pattern=pattern, removed=bool(removed), why=why, created=self._now(),
                         actor=actor)
                s.add(row)
            elif why:
                row.why = why
            s.flush()
            self._changed((machine.id,))
            return _rule(row)

    def drop_sensitive(self, rule_id: int) -> bool:
        with self._writing() as s:
            row = s.get(SE, int(rule_id))
            if row is not None:
                self._changed((row.machine,))
            return _count(s.execute(delete(SE).where(SE.id == int(rule_id)))) > 0

    # ── les sessions ──
    def _file(self, recording: str) -> Path | None:
        if not recording or self._recordings is None:
            return None
        return self._recordings / recording

    def open_session(self, draft: SessionDraft) -> Session:
        who = _who(draft.who)
        if draft.origin not in ORIGIN_WORDS:
            raise BastionError(f"origine inconnue : « {str(draft.origin)[:20]} »")
        if route_of(draft.route or "") is None:
            raise BastionError(f"route inconnue : « {str(draft.route)[:40]} »")
        user = _user(draft.user)
        with self._writing() as s:
            machine = self._machine_row(s, draft.machine)
            now = self._now()
            if draft.account:
                account = s.get(A, int(draft.account))
                if account is None or account.machine != machine.id:
                    raise BastionError("ce compte n'est pas sur cette machine")
                account.used = now
            if draft.via_session and s.get(SS, int(draft.via_session)) is None:
                raise BastionError("la session de rebond est inconnue")
            row = SS(machine=machine.id, who=who, person=_who(draft.person) if draft.person else "",
                     account=int(draft.account), user=user, route=draft.route, origin=draft.origin,
                     via_session=int(draft.via_session), started=now)
            s.add(row)
            s.flush()
            if draft.recorded:
                day = time.gmtime(now // 1_000_000)
                row.recording = fit(f"{day.tm_year:04d}/{day.tm_mon:02d}/{row.id}.cast.gz", RECORDING)
            s.flush()
            self._changed((machine.id,), (row.who, row.person))
            return _session(row)

    def close_session(self, session_id: int, *, exits: Sequence[int] = (), closed_by: str = "",
                      reason: str = "") -> Session:
        with self._writing() as s:
            row = s.get(SS, int(session_id))
            if row is None:
                raise BastionError("session inconnue")
            if not row.ended:
                row.ended = max(self._now(), int(row.started))
            if exits:
                row.exits = json.dumps([*json_values(row.exits), *(int(e) for e in exits)][-EXITS_MAX:])
            if closed_by:
                row.closed_by = _who(closed_by)
            if reason:
                row.reason = _text(reason, REASON_MAX, "raison")
            s.flush()
            self._changed((row.machine,), (row.who, row.person))
            return _session(row)

    def session(self, session_id: int) -> Session | None:
        with self._reading() as s:
            row = s.get(SS, int(session_id))
            return _session(row) if row is not None else None

    def recording_path(self, session_id: int) -> Path | None:
        with self._reading() as s:
            row = s.get(SS, int(session_id))
            return self._file(row.recording) if row is not None else None

    def sessions(self, *, machine: int | None = None, who: str | None = None, opened: bool | None = None,
                 limit: int = 50, offset: int = 0, seen_by: str | None = None) -> list[Session]:
        q = select(SS)
        if machine is not None:
            q = q.where(SS.machine == int(machine))
        if who is not None:
            q = q.where(SS.who == person_key(who))
        if seen_by is not None:
            q = q.where(_seen_by(seen_by))
        if opened is not None:
            q = q.where(SS.ended == 0) if opened else q.where(SS.ended != 0)
        q = q.order_by(SS.started.desc(), SS.id.desc()).limit(max(1, min(int(limit), LIST_MAX))) \
            .offset(max(0, int(offset)))
        with self._reading() as s:
            return [_session(r) for r in s.scalars(q)]

    # ── leurs commandes ──
    def add_command(self, draft: CommandDraft) -> Command:
        if draft.source not in SOURCES:
            raise BastionError(f"source inconnue : « {str(draft.source)[:20]} »")
        text = (draft.text or "").strip()
        if not text:
            raise BastionError("commande vide")
        who = _who(draft.who)
        with self._writing() as s:
            session = s.get(SS, int(draft.session))
            if session is None:
                raise BastionError("session inconnue")
            row = CM(session=session.id, machine=session.machine, who=who, at=self._now(),
                     text=_bounded(text, COMMAND_MAX), source=draft.source, exit_status=draft.exit_status,
                     duration_us=max(0, int(draft.duration_us)), output=_bounded(draft.output or "", OUTPUT_KEEP),
                     sensitive=json.dumps(list(dict.fromkeys(draft.sensitive)), ensure_ascii=False),
                     granted_by=_who(draft.granted_by) if draft.granted_by else "",
                     grant=draft.grant if draft.grant in GRANTS else "")
            s.add(row)
            s.flush()
            self._changed((session.machine,))
            return _command(row)

    def finish_command(self, command_id: int, *, exit_status: int | None, duration_us: int,
                       output: str = "") -> Command:
        with self._writing() as s:
            row = s.get(CM, int(command_id))
            if row is None:
                raise BastionError("commande inconnue")
            row.exit_status = exit_status
            row.duration_us = max(0, int(duration_us))
            if output:
                row.output = _bounded(output, OUTPUT_KEEP)
            s.flush()
            self._changed((row.machine,))
            return _command(row)

    def commands(self, *, session: int | None = None, machine: int | None = None, who: str | None = None,
                 text: str = "", limit: int = 50, offset: int = 0, seen_by: str | None = None) -> list[Command]:
        q = select(CM)
        if session is not None:
            q = q.where(CM.session == int(session))
        if seen_by is not None:
            q = q.where(CM.session.in_(select(SS.id).where(_seen_by(seen_by))))
        if machine is not None:
            q = q.where(CM.machine == int(machine))
        if who is not None:
            q = q.where(CM.who == person_key(who))
        if text.strip():
            q = q.where(func.lower(CM.text).contains(text.strip().lower(), autoescape=True))
        q = q.order_by(CM.at.desc(), CM.id.desc()).limit(max(1, min(int(limit), LIST_MAX))) \
            .offset(max(0, int(offset)))
        with self._reading() as s:
            return [_command(r) for r in s.scalars(q)]

    # ── ses procédures ──
    @staticmethod
    def _steps(steps: Sequence[str]) -> list[str]:
        out = [(step or "").strip() for step in steps]
        out = [step for step in out if step]
        if not out:
            raise BastionError("une procédure a au moins une commande")
        if len(out) > STEPS_MAX:
            raise BastionError(f"trop de commandes ({len(out)}, au plus {STEPS_MAX})")
        if any(len(step) > COMMAND_MAX for step in out):
            raise BastionError(f"une commande trop longue (au plus {COMMAND_MAX} caractères)")
        return out

    @staticmethod
    def _account_of(s: SqlSession, machine_id: int, account: int) -> int:
        if account:
            found = s.get(A, int(account))
            if found is None or found.machine != machine_id:
                raise BastionError("ce compte n'est pas sur cette machine")
        return int(account)

    def procedures(self, machine_id: int) -> list[Procedure]:
        with self._reading() as s:
            return [_procedure(r) for r in s.scalars(select(PR).where(PR.machine == int(machine_id)).order_by(PR.id))]

    def procedure(self, procedure_id: int) -> Procedure | None:
        with self._reading() as s:
            row = s.get(PR, int(procedure_id))
            return _procedure(row) if row is not None else None

    def add_procedure(self, machine_id: int, draft: ProcedureDraft, by: str) -> Procedure:
        by = _who(by)
        name, steps = _text(draft.name, NAME_MAX, "nom", required=True), self._steps(draft.steps)
        why, daily = _text(draft.why, REASON_MAX, "raison", lines=True), _daily(draft.daily_at)
        with self._writing() as s:
            machine = self._machine_row(s, machine_id)
            now = self._now()
            row = PR(machine=machine.id, name=name, steps=json.dumps(steps, ensure_ascii=False),
                     account=self._account_of(s, machine.id, draft.account), state=PROPOSED, proposed_by=by,
                     daily_at=daily, why=why, created=now, updated=now)
            s.add(row)
            s.flush()
            self._changed((machine.id,))
            return _procedure(row)

    def edit_procedure(self, procedure_id: int, change: ProcedureChange, by: str) -> Procedure:
        by = _who(by)
        with self._writing() as s:
            row = s.get(PR, int(procedure_id))
            if row is None:
                raise BastionError("procédure inconnue")
            again = False
            if change.name is not None:
                row.name = _text(change.name, NAME_MAX, "nom", required=True)
            if change.steps is not None:
                steps = json.dumps(self._steps(change.steps), ensure_ascii=False)
                again, row.steps = steps != row.steps, steps
            if change.account is not None and int(change.account) != row.account:
                row.account, again = self._account_of(s, row.machine, int(change.account)), True
            if change.daily_at is not None:
                row.daily_at = None if change.daily_at == -1 else _daily(change.daily_at)
            if change.why is not None:
                row.why = _text(change.why, REASON_MAX, "raison", lines=True)
            if again:  # ce qui tourne a changé : à valider de nouveau, et elle l'a proposé si c'est elle
                row.state, row.validated_by, row.validated_at, row.proposed_by = PROPOSED, "", 0, by
            row.updated = self._now()
            s.flush()
            self._changed((row.machine,))
            return _procedure(row)

    def validate_procedure(self, procedure_id: int, by: str, *, account: int | None = None) -> Procedure:
        """``account`` : le compte lu au moment de valider, qu'elle garde dès lors (« le premier dont elle peut se
        servir » ne change plus sous elle)."""
        by = _who(by)
        if by == HER:
            raise BastionError("une procédure se valide par une personne, jamais par elle")
        with self._writing() as s:
            row = s.get(PR, int(procedure_id))
            if row is None:
                raise BastionError("procédure inconnue")
            if account is not None:
                row.account = self._account_of(s, row.machine, int(account))
            row.state, row.validated_by, row.validated_at = VALIDATED, by, self._now()
            s.flush()
            self._changed((row.machine,))
            return _procedure(row)

    def withdraw_procedure(self, procedure_id: int, by: str) -> Procedure:
        _who(by)
        with self._writing() as s:
            row = s.get(PR, int(procedure_id))
            if row is None:
                raise BastionError("procédure inconnue")
            row.state, row.validated_by, row.validated_at = PROPOSED, "", 0
            row.updated = self._now()
            s.flush()
            self._changed((row.machine,))
            return _procedure(row)

    def drop_procedure(self, procedure_id: int) -> bool:
        with self._writing() as s:
            row = s.get(PR, int(procedure_id))
            if row is not None:
                self._changed((row.machine,))
            return _count(s.execute(delete(PR).where(PR.id == int(procedure_id)))) > 0

    # ── garder ──
    def purge(self, *, sessions_keep_us: int = SESSIONS_KEEP_US, screens_keep_us: int = SCREENS_KEEP_US,
              at: int | None = None) -> Purged:
        at = self._now() if at is None else int(at)

        def older(cutoff: int) -> Any:  # finie avant ``cutoff``, ou jamais fermée et commencée avant
            return or_(and_(SS.ended != 0, SS.ended < cutoff), and_(SS.ended == 0, SS.started < cutoff))

        files: list[Path] = []
        with self._writing() as s:
            old = list(s.scalars(select(SS).where(older(at - int(sessions_keep_us)))))
            ids = [r.id for r in old]
            files.extend(p for p in (self._file(r.recording) for r in old) if p is not None)
            commands = sessions = 0
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                commands += _count(s.execute(delete(CM).where(CM.session.in_(chunk))))
                sessions += _count(s.execute(delete(SS).where(SS.id.in_(chunk))))
            screens = list(s.scalars(select(SS).where(SS.recording != "", older(at - int(screens_keep_us)))))
            for row in screens:
                path = self._file(row.recording)
                if path is not None:
                    files.append(path)
                row.recording = ""
        self._unlink(files)
        return Purged(sessions, commands, len(screens) + sum(1 for r in old if r.recording))

    def footprint(self, *, owner: str | None = None) -> Footprint:
        sessions = select(SS.id)
        if owner is not None:
            sessions = sessions.where(SS.machine.in_(select(M.id).where(M.owner == self._owner(owner))))
        with self._reading() as s:
            n_sessions = int(s.scalar(select(func.count()).select_from(sessions.subquery())) or 0)
            n_commands, command_bytes = s.execute(
                select(func.count(CM.id), func.coalesce(func.sum(func.length(CM.text) + func.length(CM.output)), 0))
                .where(CM.session.in_(sessions))).one()
            session_bytes = s.scalar(select(func.coalesce(func.sum(func.length(SS.user) + func.length(SS.reason)
                                                                    + func.length(SS.exits)), 0))
                                     .where(SS.id.in_(sessions))) or 0
            recordings = list(s.scalars(select(SS.recording).where(SS.recording != "", SS.id.in_(sessions))))
        screens_bytes = 0
        for path in (self._file(r) for r in recordings):
            try:
                screens_bytes += path.stat().st_size if path is not None else 0
            except OSError:  # pas encore écrit
                continue
        return Footprint(n_sessions, int(n_commands or 0), len(recordings), screens_bytes,
                         int(command_bytes or 0) + int(session_bytes))

    # ── une personne ──
    def drop_person(self, person: str) -> int:
        person = self._owner(person)
        files: list[Path] = []
        with self._writing() as s:
            n = self._drop_machines(s, list(s.scalars(select(M.id).where(M.owner == person))), files)
            self._changed(s.scalars(select(SH.machine).where(SH.person == person)), (person,))
            n += _count(s.execute(delete(SH).where(SH.person == person)))
        self._unlink(files)
        return n

    async def forget(self, subject: str) -> int:
        return await asyncio.to_thread(self.forget_now, subject)

    def forget_now(self, subject: str) -> int:
        """``forget``, dans le fil qui l'appelle. Une clé qui n'est pas une personne (elle) ne s'oublie pas ici."""
        key = person_key(subject or "")
        if not key or key in (SELF, FORGOTTEN) or len(key) > PERSON:
            return 0
        gone = {SS: ("who", "closed_by", "person"), CM: ("who", "granted_by"), SH: ("actor",), HK: ("decided_by",),
                SE: ("actor",), PR: ("proposed_by", "validated_by"), M: ("local_by",)}
        files: list[Path] = []
        with self._writing() as s:  # une seule écriture : une panne ne laisse pas un oubli à moitié fait
            n = self._drop_machines(s, list(s.scalars(select(M.id).where(M.owner == key))), files)
            self._changed(s.scalars(select(SH.machine).where(SH.person == key)), (key,))
            n += _count(s.execute(delete(SH).where(SH.person == key)))
            self._changed(())  # ses gestes chez les autres se disent désormais « une personne oubliée »
            for table, columns in gone.items():
                for column in columns:
                    field = getattr(table, column)
                    n += _count(s.execute(update(table).where(field == key).values({column: FORGOTTEN})))
        self._unlink(files)
        return n


def _printable(text: str, limit: int) -> str:
    return "".join(ch for ch in text.strip() if ch.isprintable())[:limit]


def _machine(r: MachineRow) -> Machine:
    return Machine(r.id, r.owner, r.key, r.name, r.host, int(r.port), r.purpose or "",
                   tuple(str(t) for t in json_values(r.tags)), tuple(str(x) for x in json_values(r.routes)) or
                   (ROUTE_SERVER,), r.level or INVISIBLE, bool(r.local_open), r.local_by or "", int(r.local_at or 0),
                   int(r.created or 0), int(r.updated or 0), r.banner or "", r.address or "")


def _account(r: AccountRow) -> Account:
    return Account(r.id, r.machine, r.user, int(r.entry or 0), bool(r.people_only), r.note or "",
                   int(r.created or 0), int(r.used or 0))


def _host_key(r: HostKeyRow) -> HostKey:
    return HostKey(r.id, r.machine, r.algorithm, r.fingerprint, r.state, int(r.seen or 0), int(r.last_seen or 0),
                   r.decided_by or "", int(r.decided_at or 0))


def _share(r: ShareRow) -> MachineShare:
    return MachineShare(r.id, r.machine, r.owner, r.person, r.level, int(r.account or 0), int(r.created or 0),
                        r.actor or "")


def _rule(r: SensitiveRow) -> SensitiveRule:
    return SensitiveRule(r.id, r.machine, r.pattern, bool(r.removed), r.why or "", int(r.created or 0), r.actor or "")


def _seen_by(person: str) -> Any:
    """Les sessions qu'une personne relit sans être propriétaire de la machine : les siennes, et celles que Mika a
    ouvertes pour elle."""
    key = person_key(person or "")
    return or_(SS.who == key, SS.person == key)


def _session(r: SessionRow) -> Session:
    return Session(r.id, r.machine, r.who, int(r.account or 0), r.user or "", r.route or "", r.origin or "",
                   int(r.started or 0), int(r.via_session or 0), int(r.ended or 0),
                   tuple(int(e) for e in json_values(r.exits)), r.recording or "", r.closed_by or "", r.reason or "",
                   r.person or "")


def _command(r: CommandRow) -> Command:
    return Command(r.id, r.session, r.machine, r.who, int(r.at or 0), r.text, r.source, r.exit_status,
                   int(r.duration_us or 0), r.output or "", tuple(str(x) for x in json_values(r.sensitive)),
                   r.granted_by or "", r.grant or "")


def _procedure(r: ProcedureRow) -> Procedure:
    return Procedure(r.id, r.machine, r.name, tuple(str(x) for x in json_values(r.steps)), int(r.account or 0),
                     r.state, r.proposed_by or "", r.validated_by or "", int(r.validated_at or 0), r.daily_at,
                     r.why or "", int(r.created or 0), int(r.updated or 0))


__all__ = ["EXITS_MAX", "LIST_MAX", "BastionStore"]
