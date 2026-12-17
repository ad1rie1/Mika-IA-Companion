"""Le coffre (la base ``vault``, déclarée dans ``models`` : SQLite pour les tests, MariaDB en service — ADR 0101,
0329) : les catégories et les entrées de chacun, leurs versions, leurs partages, leurs cartes, les apps et services
acceptés, leur historique.

- **Le sceau est donné** (``ports.vault.Sealer`` : la porte des réglages, la même clé que leurs secrets). Une valeur,
  des notes, la graine d'un code 2FA, un champ scellé et une ancienne valeur ne sont jamais écrits qu'une fois
  scellés ; une valeur qui ne s'ouvre plus (la clé a changé) lève ``VaultError`` plutôt que de rendre du vide.
- **Ouvrir** une valeur ne se fait que par la famille ``unseal*``, et chacun de ses appels s'inscrit à l'historique
  de l'entrée (``ports/vault.py`` dit qui l'appelle). La santé compare les valeurs ici même (``health``) : elles n'en
  sortent pas.
- **Une valeur neuve** pousse l'ancienne dans les versions (son scellé tel quel), les ``VERSIONS_MAX`` dernières
  seulement ; restaurer en remet une, et pousse celle d'avant.
- **Supprimer** une entrée emporte ses champs, ses versions, son historique, ses liens, ses partages et ses cartes.
  **Oublier une personne** (``forget``, que ``Kernel.forget`` appelle) emporte tout son coffre et ce qu'on lui avait
  partagé ou tendu (``drop_person``) ; dans l'historique des autres coffres, ses gestes restent, sous « une personne
  oubliée » (``FORGOTTEN``).
- **L'historique** se purge par l'appelant (``purge_history`` : la durée de garde est un réglage) ; un hôte s'y écrit
  par son seul nom (``host_of``) — jamais une adresse entière, qui pourrait porter un secret dans sa requête.
- **Chaque écriture dit ce qu'elle change** (``on_change``, ADR 0308 : le sujet ``coffre``), une fois validée : les
  personnes qu'elle concerne — le propriétaire, qui a fait le geste, et qui y gagne ou y perd un accès (un partage,
  une carte, une entrée supprimée ou changée de catégorie) — et les entrées touchées ; jamais une valeur. Seule la
  purge des cartes échues se tait : une carte échue ne se montrait déjà plus.

Une seule connexion sous SQLite, partagée sous ``_lock`` ; une écriture est une session courte (``_writing``), la
seule porte qui en ouvre une.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from mika.adapters.changes import Changes, Listener
from mika.adapters.database import Target, as_target
from mika.adapters.vault import generator, lists, sshkeys, totp
from mika.adapters.vault.models import (
    HOST,
    NAME,
    PERSON,
    STYLE,
    VAULT,
    VIA,
    CardRow,
    CategoryRow,
    EntryRow,
    FieldRow,
    HistoryRow,
    LinkRow,
    ShareRow,
    VersionRow,
)
from mika.adapters.vault.strength import strength
from mika.kernel.text import fold
from mika.kernel.translate import localized
from mika.ports import changes
from mika.ports.sql import fit, json_values
from mika.ports.vault import (
    ACTIONS,
    BY_CHANGES,
    BY_HER,
    CARD_DROPPED,
    CARD_GIVEN,
    CATEGORY_NAME_MAX,
    CHANGE_ACTIONS,
    CHANGED,
    CODE,
    CREATED,
    DETAIL_MAX,
    DUPLICATES,
    FIELD_NAME_MAX,
    FIELDS_MAX,
    FORGOTTEN,
    HEALTH,
    HEALTH_2FA,
    HEALTH_OLD,
    HEALTH_REUSED,
    HEALTH_WEAK,
    HISTORY_GROUPS,
    HISTORY_KEEP_US,
    IMPORTED,
    INVISIBLE,
    KINDS,
    LEVEL,
    LEVEL_RANK,
    LINK_KINDS,
    LINKED,
    LOGIN,
    LOGIN_MAX,
    NAME_MAX,
    NEW_CATEGORY_LEVEL,
    NOTE,
    OK,
    OLD_US,
    OUTCOMES,
    RESTORED,
    REVEALED,
    ROOT_LOGIN,
    SECRET_MAX,
    SENT,
    SERVERS_CATEGORY,
    SERVERS_ROLE,
    SERVICE_PREFIX,
    SHARE_RANK,
    SHARED,
    SHOW,
    SKIP,
    SSH_KEY,
    STARTERS,
    UNLINKED,
    UNSHARED,
    VALUE,
    VERSIONS_MAX,
    WEAK,
    Act,
    Card,
    Category,
    Entry,
    EntryChange,
    EntryDraft,
    ExtraDraft,
    ExtraField,
    GroupPlan,
    HistoryLine,
    ImportBatch,
    ImportDuplicate,
    ImportedEntry,
    ImportGroup,
    ImportPlan,
    ImportPreview,
    ImportResult,
    Link,
    Sealer,
    Share,
    TotpCode,
    VaultError,
    Version,
    effective_level,
    host_of,
    person_key,
    sites_of,
    slug_of,
    valid_key,
)
from mika.vocab.access import SELF

C, E, F, V, S, K, L, H = CategoryRow, EntryRow, FieldRow, VersionRow, ShareRow, CardRow, LinkRow, HistoryRow

#: ce que ``unseal`` ouvre d'une entrée : sa valeur, ses notes, la graine de son code 2FA (son adresse ``otpauth://``),
#: la phrase de passe d'une clé SSH
SECRET, NOTES, TOTP, KEY_PASSPHRASE = "secret", "notes", "totp", "passphrase"
PARTS = (SECRET, NOTES, TOTP, KEY_PASSPHRASE)
US_PER_S = 1_000_000
#: ce qui se lit d'un coup dans une liste ``IN``
CHUNK = 500


def _now_us() -> int:
    return time.time_ns() // 1000


def _chunks(values: Sequence[Any], size: int = CHUNK) -> Iterator[list[Any]]:
    for i in range(0, len(values), size):
        yield list(values[i:i + size])


def _count(result: Any) -> int:
    return int(getattr(result, "rowcount", 0) or 0)


def _level(level: str | None) -> str:
    """Un niveau de Mika tel qu'on le range ; vide : aucun (celui de la catégorie)."""
    if not level:
        return ""
    if level not in LEVEL_RANK:
        raise VaultError(f"niveau inconnu : « {str(level)[:20]} »")
    return level


def _text(value: str, limit: int, what: str, *, required: bool = False) -> str:
    value = (value or "").strip()
    if required and not value:
        raise VaultError(f"{what} vide")
    if len(value) > limit:
        raise VaultError(f"{what} trop long ({len(value)} caractères, au plus {limit})")
    return value


def _offers_2fa(site: str) -> bool:
    base = site.removeprefix("*.")
    return any(base == d or base.endswith("." + d) for d in lists.two_factor())


class VaultStore:
    """Le port ``vault`` (``ports/vault.py::VaultPort``)."""

    def __init__(self, path: Path | Target, sealer: Sealer, *, now: Callable[[], int] = _now_us) -> None:
        self._sealer = sealer
        self._now = now
        self._lock = threading.RLock()
        target = as_target(path)
        target.ensure()
        self._engine = target.engine(shared=True)
        VAULT.create_all(self._engine)
        self._session = sessionmaker(self._engine, expire_on_commit=False)
        self._changes = Changes()

    # ── ses écritures, et ce qu'elles changent (ADR 0308) ──
    @contextmanager
    def _writing(self) -> Iterator[Session]:
        """Une écriture : une session sous le verrou, validée à la sortie, annulée sur une erreur ; ce qu'elle a noté
        (``_changed``) part ensuite, rien si elle est annulée."""
        with self._lock, self._changes.writing(), self._session.begin() as s:
            yield s

    def on_change(self, fn: Listener) -> None:
        """Prévenir ``fn`` de chaque écriture validée : les personnes qu'elle concerne, les entrées touchées. Appelé
        dans le fil qui a écrit."""
        self._changes.listen(fn)

    def _changed(self, owner: str, entries: Iterable[int] = (), people: Iterable[str] = ()) -> None:
        """Ce que l'écriture en cours change : le coffre de ``owner`` ; les entrées touchées (aucune : tout ce coffre) ;
        les personnes à prévenir en plus de son propriétaire — qui a fait le geste, qui gagne ou perd un accès."""
        who = tuple(sorted({person_key(p) for p in (owner, *people) if p and person_key(p)}))
        keys = tuple(str(i) for i in sorted({int(e) for e in entries if e}))
        self._changes.note(changes.Change(changes.VAULT, accounts=who, keys=keys))

    @staticmethod
    def _audience(s: Session, rows: Iterable[EntryRow]) -> set[str]:
        """Qui a accès à ces entrées en plus de leur propriétaire (un partage de l'entrée ou de sa catégorie, une
        carte) : celle qui le perd doit l'apprendre."""
        rows = list(rows)
        ids = [r.id for r in rows]
        categories = sorted({int(r.category) for r in rows if r.category})
        out: set[str] = set()
        for chunk in _chunks(ids):
            out |= set(s.scalars(select(S.person).where(S.entry.in_(chunk))))
            out |= set(s.scalars(select(K.person).where(K.entry.in_(chunk))))
        for chunk in _chunks(categories):
            out |= set(s.scalars(select(S.person).where(S.category.in_(chunk))))
        return out

    @contextmanager
    def _reading(self) -> Iterator[Session]:
        with self._lock, self._session() as s:
            yield s

    def close(self) -> None:
        with self._lock:
            self._engine.dispose()

    # ── le sceau ──
    def _seal(self, text: str) -> str:
        return self._sealer.seal(text) if text else ""

    def _open(self, token: str) -> str:
        if not token:
            return ""
        text = self._sealer.open(token)
        if not text:
            raise VaultError("une valeur du coffre ne s'ouvre plus : la clé du serveur a changé")
        return text

    def _open_or_none(self, token: str) -> str | None:
        """Une valeur ouverte pour un calcul qui ne la rend pas (la santé, comparer avant d'écrire) ; ``None`` si elle
        ne s'ouvre plus (la clé du serveur a changé) : ce calcul la saute, rien ne tombe pour une entrée illisible."""
        try:
            return self._open(token)
        except VaultError:
            return None

    # ── qui, et ce qu'on lui donne ──
    @staticmethod
    def _owner(owner: str) -> str:
        key = person_key(owner)
        if not key or len(key) > PERSON:
            raise VaultError("propriétaire illisible")
        return key

    def _row(self, s: Session, entry_id: int) -> EntryRow:
        row = s.get(E, int(entry_id))
        if row is None:
            raise VaultError("entrée inconnue")
        return row

    def _category_of(self, s: Session, owner: str, category_id: int) -> CategoryRow | None:
        if not category_id:
            return None
        row = s.get(C, int(category_id))
        if row is None or row.owner != owner:
            raise VaultError("catégorie inconnue dans ce coffre")
        return row

    @staticmethod
    def _keys(s: Session, owner: str) -> set[str]:
        return set(s.scalars(select(E.key).where(E.owner == owner)))

    @staticmethod
    def _free_key(wanted: str, name: str, taken: set[str]) -> str:
        """La clé pour le code : celle demandée (libre, sinon ``VaultError``), ou tirée du nom et rendue unique."""
        if wanted.strip():
            key = wanted.strip().lower()
            if not valid_key(key):
                raise VaultError("clé pour le code : des minuscules, des chiffres, - et _, 60 caractères au plus")
            if key in taken:
                raise VaultError(f"la clé « {key} » sert déjà dans ce coffre")
            return key
        base = slug_of(name) or "entree"
        key, n = base, 2
        while key in taken:
            suffix = f"-{n}"
            key, n = base[:60 - len(suffix)] + suffix, n + 1
        return key

    def _fields(self, drafts: Sequence[ExtraDraft]) -> None:
        if len(drafts) > FIELDS_MAX:
            raise VaultError(f"trop de champs ({len(drafts)}, au plus {FIELDS_MAX})")
        for d in drafts:
            _text(d.name, FIELD_NAME_MAX, "nom de champ", required=True)
            if len(d.value or "") > SECRET_MAX:
                raise VaultError("valeur de champ trop longue")

    @staticmethod
    def _totp(text: str, kind: str) -> str:
        """La graine d'un code 2FA telle qu'elle se scelle (son adresse ``otpauth://``) ; vide : aucune."""
        if not (text or "").strip():
            return ""
        if kind == NOTE:
            raise VaultError("une note sécurisée n'a pas de code 2FA")
        if kind == SSH_KEY:
            raise VaultError("une clé SSH n'a pas de code 2FA")
        return totp.uri(totp.parse(text))

    @staticmethod
    def _strength(kind: str, value: str) -> str:
        return "" if kind in (NOTE, SSH_KEY) else strength(value)

    # ── des lignes aux valeurs ──
    def _entries(self, s: Session, rows: Sequence[EntryRow]) -> list[Entry]:
        ids = [r.id for r in rows]
        fields: dict[int, list[ExtraField]] = defaultdict(list)
        counts: dict[int, int] = {}
        for chunk in _chunks(ids):
            for f in s.scalars(select(F).where(F.entry.in_(chunk)).order_by(F.entry, F.position, F.id)):
                fields[f.entry].append(ExtraField(f.id, f.name, bool(f.sealed), "" if f.sealed else f.value))
            for entry, n in s.execute(select(V.entry, func.count()).where(V.entry.in_(chunk)).group_by(V.entry)):
                counts[int(entry)] = int(n)
        return [Entry(id=r.id, owner=r.owner, key=r.key, kind=r.kind, name=r.name, category=int(r.category or 0),
                      login=r.login, sites=tuple(str(x) for x in json_values(r.sites)), has_totp=bool(r.totp),
                      has_notes=bool(r.notes), has_secret=bool(r.secret), fields=tuple(fields[r.id]),
                      favorite=bool(r.favorite), level=r.level or None, created=int(r.created or 0),
                      updated=int(r.updated or 0), changed=int(r.changed or 0), revision=int(r.revision or 1),
                      versions=counts.get(r.id, 0), strength=r.strength or "", twin=int(r.twin or 0),
                      icon=r.icon or "", public_key=r.public_key or "", fingerprint=r.fingerprint or "",
                      has_passphrase=bool(r.passphrase))
                for r in rows]

    def _note(self, s: Session, row: EntryRow, act: Act, action: str, *, host: str = "", outcome: str = "",
              detail: str = "") -> HistoryRow:
        if action not in ACTIONS:
            raise VaultError(f"action inconnue : « {action[:30]} »")
        if outcome not in OUTCOMES:
            raise VaultError(f"issue inconnue : « {outcome[:30]} »")
        line = H(entry=row.id, owner=row.owner, at=self._now(), who=fit(person_key(act.who), PERSON),
                 via=fit(act.via.strip(), VIA), action=action, host=fit(host_of(host), HOST) if host else "",
                 outcome=outcome, detail=(detail or "").strip()[:DETAIL_MAX])
        s.add(line)
        return line

    def owners(self) -> list[str]:
        with self._reading() as s:
            found = set(s.scalars(select(E.owner).distinct())) | set(s.scalars(select(C.owner).distinct()))
        return sorted(found)

    # ── ses catégories ──
    def categories(self, owner: str) -> list[Category]:
        owner = self._owner(owner)
        with self._reading() as s:
            return [_category(r) for r in s.scalars(select(C).where(C.owner == owner).order_by(C.position, C.id))]

    def category(self, category_id: int) -> Category | None:
        with self._reading() as s:
            row = s.get(C, int(category_id))
            return _category(row) if row is not None else None

    def _check_category_name(self, s: Session, owner: str, name: str, but: int = 0) -> str:
        name = _text(name, CATEGORY_NAME_MAX, "nom de catégorie", required=True)
        for other in s.scalars(select(C).where(C.owner == owner, C.id != but)):
            if fold(other.name) == fold(name):
                raise VaultError(f"la catégorie « {name} » existe déjà")
        return name

    def _add_category(self, s: Session, owner: str, name: str, icon: str, color: str, level: str, *,
                      role: str = "") -> CategoryRow:
        name = self._check_category_name(s, owner, name)
        last = s.scalar(select(func.max(C.position)).where(C.owner == owner))
        row = C(owner=owner, name=name, icon=fit(icon.strip(), STYLE), color=fit(color.strip(), STYLE),
                level=_level(level) or NEW_CATEGORY_LEVEL, position=int(last or 0) + 1, created=self._now(),
                role=role)
        s.add(row)
        s.flush()
        return row

    def add_category(self, owner: str, name: str, *, icon: str = "", color: str = "",
                     level: str = NEW_CATEGORY_LEVEL) -> Category:
        owner = self._owner(owner)
        with self._writing() as s:
            row = self._add_category(s, owner, name, icon, color, level)
            self._changed(owner)
            return _category(row)

    def edit_category(self, category_id: int, *, name: str | None = None, icon: str | None = None,
                      color: str | None = None, level: str | None = None, position: int | None = None) -> Category:
        with self._writing() as s:
            row = s.get(C, int(category_id))
            if row is None:
                raise VaultError("catégorie inconnue")
            # ses entrées se montrent avec elle (son nom, sa couleur, le niveau de Mika) : à qui les voit
            self._changed(row.owner, s.scalars(select(E.id).where(E.category == row.id)))
            if name is not None:
                row.name = self._check_category_name(s, row.owner, name, but=row.id)
            if icon is not None:
                row.icon = fit(icon.strip(), STYLE)
            if color is not None:
                row.color = fit(color.strip(), STYLE)
            if level is not None:
                row.level = _level(level) or NEW_CATEGORY_LEVEL
            if position is not None:
                row.position = int(position)
            return _category(row)

    def order_categories(self, owner: str, ids: Sequence[int]) -> list[Category]:
        owner = self._owner(owner)
        with self._writing() as s:
            rows = list(s.scalars(select(C).where(C.owner == owner).order_by(C.position, C.id)))
            by_id = {r.id: r for r in rows}
            first = list(dict.fromkeys(int(i) for i in ids if int(i) in by_id))
            chosen = set(first)
            order = [by_id[i] for i in first] + [r for r in rows if r.id not in chosen]
            moved = False
            for position, row in enumerate(order, start=1):
                if row.position != position:
                    row.position, moved = position, True
            if moved:  # l'ordre se lit dans le résumé : à qui a le coffre, pas aux entrées
                self._changed(owner)
            s.flush()
            return [_category(r) for r in order]

    def drop_category(self, category_id: int) -> int:
        with self._writing() as s:
            row = s.get(C, int(category_id))
            if row is not None:  # ses entrées en sortent, et qui la recevait en partage les perd
                inside = list(s.scalars(select(E.id).where(E.category == row.id)))
                self._changed(row.owner, inside, s.scalars(select(S.person).where(S.category == row.id)))
            n = _count(s.execute(update(E).where(E.category == int(category_id)).values(category=0)))
            n += _count(s.execute(delete(S).where(S.category == int(category_id), S.category != 0)))
            n += _count(s.execute(delete(C).where(C.id == int(category_id))))
            return n

    def seed_categories(self, owner: str) -> list[Category]:
        owner = self._owner(owner)
        with self._writing() as s:
            if s.scalar(select(func.count()).select_from(C).where(C.owner == owner)) == 0:
                for name, icon, color, level in STARTERS:
                    self._add_category(s, owner, name, icon, color, level)
                self._changed(owner)
        return self.categories(owner)

    def _servers(self, s: Session, owner: str) -> CategoryRow:
        """« Serveurs » (ADR 0332), retrouvée par son rôle, ou créée — sous un autre nom si une catégorie à soi porte
        déjà le sien."""
        row = s.scalar(select(C).where(C.owner == owner, C.role == SERVERS_ROLE).order_by(C.id))
        if row is not None:
            return row
        name, icon, color, level = SERVERS_CATEGORY
        taken = {fold(n) for n in s.scalars(select(C.name).where(C.owner == owner))}
        wanted, n = name, 2
        while fold(wanted) in taken:
            wanted, n = f"{name} ({n})", n + 1
        self._changed(owner)
        return self._add_category(s, owner, wanted, icon, color, level, role=SERVERS_ROLE)

    def servers_category(self, owner: str) -> Category:
        owner = self._owner(owner)
        with self._writing() as s:
            return _category(self._servers(s, owner))

    # ── ses entrées ──
    def entries(self, owner: str, *, category: int | None = None, text: str = "") -> list[Entry]:
        owner = self._owner(owner)
        with self._reading() as s:
            q = select(E).where(E.owner == owner)
            if category is not None:
                q = q.where(E.category == int(category))
            found = self._entries(s, list(s.scalars(q)))
        if text.strip():
            needle = fold(text.strip())
            found = [e for e in found if needle in fold(" ".join((e.name, e.key, e.login, *e.sites)))]
        return sorted(found, key=lambda e: (fold(e.name), e.id))

    def entry(self, entry_id: int) -> Entry | None:
        with self._reading() as s:
            row = s.get(E, int(entry_id))
            return self._entries(s, [row])[0] if row is not None else None

    def by_key(self, owner: str, key: str) -> Entry | None:
        owner = self._owner(owner)
        with self._reading() as s:
            row = s.scalar(select(E).where(E.owner == owner, E.key == fit(key.strip().lower(), 60)))
            return self._entries(s, [row])[0] if row is not None else None

    def _insert(self, s: Session, owner: str, draft: EntryDraft, taken: set[str], *, twin: int = 0,
                changed: int = 0) -> EntryRow:
        if draft.kind not in KINDS:
            raise VaultError(f"sorte d'entrée inconnue : « {draft.kind[:20]} »")
        name = _text(draft.name, NAME_MAX, "nom", required=True)
        key = self._free_key(draft.key, name, taken)
        category = self._category_of(s, owner, draft.category)
        value = generator.generate(draft.generate) if draft.generate is not None else draft.secret
        if len(value) > SECRET_MAX or len(draft.notes) > SECRET_MAX:
            raise VaultError(f"valeur trop longue (au plus {SECRET_MAX} caractères)")
        self._fields(draft.fields)
        now = self._now()
        row = E(owner=owner, key=key, kind=draft.kind, name=name, category=int(draft.category or 0),
                login=_text(draft.login, LOGIN_MAX, "identifiant"), sites=json.dumps(list(sites_of(draft.sites))),
                secret=self._seal(value), notes=self._seal(draft.notes), totp=self._seal(self._totp(draft.totp,
                draft.kind)), favorite=bool(draft.favorite), level=_root_level(category, draft.login, draft.level),
                strength=self._strength(draft.kind, value), revision=1, created=now, updated=now,
                changed=changed or now, twin=int(twin), icon=fit(draft.icon.strip(), STYLE))
        s.add(row)
        s.flush()
        for position, d in enumerate(draft.fields):
            s.add(F(entry=row.id, position=position, name=d.name.strip(), sealed=bool(d.sealed),
                    value=self._seal(d.value or "") if d.sealed else (d.value or "")))
        taken.add(key)
        return row

    def create(self, owner: str, draft: EntryDraft, act: Act) -> Entry:
        owner = self._owner(owner)
        with self._writing() as s:
            row = self._insert(s, owner, draft, self._keys(s, owner))
            self._note(s, row, act, CREATED)
            self._changed(owner, (row.id,))
            return self._entries(s, [row])[0]

    # ── ses clés SSH (ADR 0332) : elles ne se tapent pas ──
    def _ssh_entry(self, owner: str, name: str, act: Act, make: Callable[[str], sshkeys.SshKey], *, key: str,
                   category: int | None, login: str, level: str | None, passphrase: str, action: str,
                   detail: str) -> Entry:
        owner = self._owner(owner)
        name = _text(name, NAME_MAX, "nom", required=True)
        login = _text(login, LOGIN_MAX, "identifiant")
        with self._writing() as s:
            place = self._servers(s, owner) if category is None else self._category_of(s, owner, int(category))
            code = self._free_key(key, name, self._keys(s, owner))
            made = make(code)
            now = self._now()
            row = E(owner=owner, key=code, kind=SSH_KEY, name=name, category=place.id if place is not None else 0,
                    login=login, sites="[]", secret=self._seal(made.private), notes="", totp="", favorite=False,
                    level=_root_level(place, login, level), strength="", revision=1, created=now, updated=now,
                    changed=now, twin=0, icon="", public_key=made.public_key, fingerprint=made.fingerprint,
                    passphrase=self._seal(passphrase if made.encrypted else ""))
            s.add(row)
            s.flush()
            self._note(s, row, act, action, detail=detail)
            self._changed(owner, (row.id,))
            return self._entries(s, [row])[0]

    def generate_ssh_key(self, owner: str, name: str, act: Act, *, key: str = "", category: int | None = None,
                         login: str = "", comment: str = "", level: str | None = None, kind: str = sshkeys.ED25519,
                         passphrase: str = "") -> Entry:
        made = sshkeys.generate(comment, kind=kind, passphrase=passphrase)  # hors du verrou : une RSA prend son temps
        return self._ssh_entry(owner, name, act, lambda code: made if comment else sshkeys.commented(made, code),
                               key=key, category=category, login=login, level=level, passphrase=passphrase,
                               action=CREATED, detail=localized(f"clé SSH {made.algorithm} générée")[:DETAIL_MAX])

    def import_ssh_key(self, owner: str, name: str, private_key: str, act: Act, *, passphrase: str = "",
                       key: str = "", category: int | None = None, login: str = "", comment: str = "",
                       level: str | None = None) -> Entry:
        found = sshkeys.load(private_key, passphrase, comment)  # lue une fois, avant : une clé illisible n'écrit rien
        return self._ssh_entry(owner, name, act, lambda code: found if comment else sshkeys.commented(found, code),
                               key=key, category=category, login=login, level=level, passphrase=passphrase,
                               action=IMPORTED, detail=localized(f"clé SSH {found.algorithm}")[:DETAIL_MAX])

    def _push_version(self, s: Session, row: EntryRow, now: int) -> None:
        """La valeur en cours va aux versions (son scellé tel quel) ; au-delà de ``VERSIONS_MAX``, les plus vieilles
        partent."""
        if not row.secret:
            return
        s.add(V(entry=row.id, number=int(row.revision or 1), value=row.secret, set_at=int(row.changed or row.created),
                replaced_at=now))
        s.flush()
        old = list(s.scalars(select(V.id).where(V.entry == row.id).order_by(V.id.desc()).offset(VERSIONS_MAX)))
        if old:
            s.execute(delete(V).where(V.id.in_(old)))

    def _set_value(self, s: Session, row: EntryRow, value: str, now: int, *, sealed: str = "") -> None:
        self._push_version(s, row, now)
        row.secret = sealed or self._seal(value)
        row.revision = int(row.revision or 1) + 1
        row.changed = row.updated = now
        row.strength = self._strength(row.kind, value)

    def _replace_fields(self, s: Session, row: EntryRow, drafts: Sequence[ExtraDraft]) -> None:
        self._fields(drafts)
        old = {f.id: f for f in s.scalars(select(F).where(F.entry == row.id))}
        kept: set[int] = set()
        for position, d in enumerate(drafts):
            f = old.get(d.id) if d.id else None
            if f is None:
                s.add(F(entry=row.id, position=position, name=d.name.strip(), sealed=bool(d.sealed),
                        value=self._seal(d.value or "") if d.sealed else (d.value or "")))
                continue
            kept.add(f.id)
            if d.value is None and f.sealed and d.sealed:
                pass  # gardé scellé tel quel : rien à rouvrir (une valeur qui ne s'ouvre plus ne bloque rien)
            else:
                clear = (self._open(f.value) if f.sealed else f.value) if d.value is None else d.value
                f.value = self._seal(clear) if d.sealed else clear
            f.name, f.sealed, f.position = d.name.strip(), bool(d.sealed), position
        gone = [i for i in old if i not in kept]
        if gone:
            s.execute(delete(F).where(F.id.in_(gone)))

    def edit(self, entry_id: int, change: EntryChange, act: Act) -> Entry:
        with self._writing() as s:
            row = self._row(s, entry_id)
            # qui la voyait avant (une catégorie quittée emporte ses partages) : à prévenir, comme qui la voit après
            self._changed(row.owner, (row.id,), self._audience(s, [row]))
            now = self._now()
            parts: list[str] = []
            if change.name is not None and change.name.strip() != row.name:
                row.name = _text(change.name, NAME_MAX, "nom", required=True)
                parts.append("nom")
            if change.key is not None and change.key.strip().lower() != row.key:
                row.key = self._free_key(change.key, row.name, self._keys(s, row.owner) - {row.key})
                parts.append("cle")
            if change.category is not None and int(change.category) != row.category:
                self._category_of(s, row.owner, int(change.category))
                row.category = int(change.category)
                parts.append("categorie")
            if change.login is not None and change.login.strip() != row.login:
                row.login = _text(change.login, LOGIN_MAX, "identifiant")
                parts.append("identifiant")
            if change.sites is not None:
                sites = json.dumps(list(sites_of(change.sites)))
                if sites != row.sites:
                    row.sites = sites
                    parts.append("sites")
            if change.favorite is not None and bool(change.favorite) != bool(row.favorite):
                row.favorite = bool(change.favorite)
                parts.append("favori")
            if change.icon is not None and fit(change.icon.strip(), STYLE) != (row.icon or ""):
                row.icon = fit(change.icon.strip(), STYLE)
                parts.append("icone")
            if change.notes is not None:
                if len(change.notes) > SECRET_MAX:
                    raise VaultError(f"notes trop longues (au plus {SECRET_MAX} caractères)")
                row.notes = self._seal(change.notes)
                parts.append("notes")
            if change.totp is not None:
                row.totp = self._seal(self._totp(change.totp, row.kind))
                parts.append("code2fa")
            if change.fields is not None:
                self._replace_fields(s, row, change.fields)
                parts.append("champs")
            if change.twin is not None:
                row.twin = int(change.twin)
            value = generator.generate(change.generate) if change.generate is not None else change.secret
            if value is not None and row.kind == SSH_KEY:
                raise VaultError("une clé SSH ne se tape pas : on en génère ou on en importe une autre")
            if ("categorie" in parts or "identifiant" in parts) and change.level is None and not row.level:
                row.level = _root_level(self._category_of(s, row.owner, row.category), row.login, None)
            if value is not None:
                if len(value) > SECRET_MAX:
                    raise VaultError(f"valeur trop longue (au plus {SECRET_MAX} caractères)")
                # une valeur qui ne s'ouvre plus (la clé du serveur a changé) se tient pour différente : la ressaisir
                # la répare
                if value != self._open_or_none(row.secret):
                    self._set_value(s, row, value, now)
                    self._note(s, row, act, VALUE, detail=f"version {row.revision}")
            if change.level is not None and _level(change.level) != (row.level or ""):
                row.level = _level(change.level)
                row.updated = now
                self._note(s, row, act, LEVEL, detail=row.level or "categorie")
            if parts:
                row.updated = now
                self._note(s, row, act, CHANGED, detail=",".join(parts))
            s.flush()
            return self._entries(s, [row])[0]

    def delete(self, entry_id: int) -> int:
        entry_id = int(entry_id)
        with self._writing() as s:
            row = s.get(E, entry_id)
            if row is not None:  # son propriétaire, et qui l'avait en partage ou par une carte : elle n'est plus
                self._changed(row.owner, (row.id,), self._audience(s, [row]))
            return self._delete(s, [entry_id])

    def duplicate(self, entry_id: int, act: Act) -> Entry:
        with self._writing() as s:
            src = self._row(s, entry_id)
            name = f"{src.name} (copie)"[:NAME_MAX]
            now = self._now()
            row = E(owner=src.owner, key=self._free_key("", name, self._keys(s, src.owner)), kind=src.kind, name=name,
                    category=int(src.category or 0), login=src.login, sites=src.sites, secret=src.secret,
                    notes=src.notes, totp=src.totp, favorite=False, level=src.level, strength=src.strength,
                    revision=1, created=now, updated=now, changed=int(src.changed or now), twin=0, icon=src.icon or "",
                    public_key=src.public_key or "", fingerprint=src.fingerprint or "", passphrase=src.passphrase or "")
            s.add(row)
            s.flush()
            for f in s.scalars(select(F).where(F.entry == src.id).order_by(F.position, F.id)):  # scellé à scellé
                s.add(F(entry=row.id, position=f.position, name=f.name, sealed=f.sealed, value=f.value))
            self._note(s, row, act, CREATED, detail=localized(f"copie de « {src.name} »")[:DETAIL_MAX])
            self._changed(src.owner, (row.id,))
            s.flush()
            return self._entries(s, [row])[0]

    def _delete(self, s: Session, ids: Sequence[int]) -> int:
        n = 0
        for chunk in _chunks(list(ids)):
            for table in (F, V, H, L, K):
                n += _count(s.execute(delete(table).where(table.entry.in_(chunk))))
            n += _count(s.execute(delete(S).where(S.entry.in_(chunk), S.entry != 0)))
            s.execute(update(E).where(E.twin.in_(chunk)).values(twin=0))
            n += _count(s.execute(delete(E).where(E.id.in_(chunk))))
        return n

    def versions(self, entry_id: int) -> list[Version]:
        with self._reading() as s:
            return [Version(v.id, v.entry, int(v.number), int(v.set_at or 0), int(v.replaced_at or 0))
                    for v in s.scalars(select(V).where(V.entry == int(entry_id)).order_by(V.id.desc()))]

    def restore(self, entry_id: int, version_id: int, act: Act) -> Entry:
        with self._writing() as s:
            row = self._row(s, entry_id)
            version = s.get(V, int(version_id))
            if version is None or version.entry != row.id:
                raise VaultError("version inconnue pour cette entrée")
            sealed, number = version.value, int(version.number)
            value = self._open(sealed)
            s.delete(version)
            s.flush()
            self._set_value(s, row, value, self._now(), sealed=sealed)
            self._note(s, row, act, RESTORED, detail=f"version {number}")
            self._changed(row.owner, (row.id,), (act.who,))
            s.flush()
            return self._entries(s, [row])[0]

    # ── ouvrir : la seule famille qui rend une valeur scellée ──
    def unseal(self, entry_id: int, act: Act, *, part: str = SECRET, action: str = REVEALED, host: str = "") -> str:
        if part not in PARTS:
            raise VaultError(f"partie inconnue : « {part[:20]} »")
        with self._writing() as s:
            row = self._row(s, entry_id)
            value = self._open({SECRET: row.secret, NOTES: row.notes, TOTP: row.totp,
                                KEY_PASSPHRASE: row.passphrase}[part])
            self._note(s, row, act, action, host=host, outcome=OK if host else "",
                       detail="" if part == SECRET else part)
            self._changed(row.owner, (row.id,), (act.who,))
            return value

    def unseal_field(self, entry_id: int, field_id: int, act: Act, *, action: str = REVEALED, host: str = "") -> str:
        with self._writing() as s:
            row = self._row(s, entry_id)
            f = s.get(F, int(field_id))
            if f is None or f.entry != row.id:
                raise VaultError("champ inconnu pour cette entrée")
            value = self._open(f.value) if f.sealed else f.value
            self._note(s, row, act, action, host=host, outcome=OK if host else "", detail=f.name[:DETAIL_MAX])
            self._changed(row.owner, (row.id,), (act.who,))
            return value

    def unseal_version(self, entry_id: int, version_id: int, act: Act) -> str:
        with self._writing() as s:
            row = self._row(s, entry_id)
            version = s.get(V, int(version_id))
            if version is None or version.entry != row.id:
                raise VaultError("version inconnue pour cette entrée")
            value = self._open(version.value)
            self._note(s, row, act, REVEALED, detail=f"version {version.number}")
            self._changed(row.owner, (row.id,), (act.who,))
            return value

    def unseal_code(self, entry_id: int, act: Act, *, action: str = CODE, host: str = "",
                    at: int | None = None) -> TotpCode:
        with self._writing() as s:
            row = self._row(s, entry_id)
            if not row.totp:
                raise VaultError("cette entrée n'a pas de code 2FA")
            spec = totp.parse_uri(self._open(row.totp))
            found = totp.now_code(spec, (self._now() if at is None else at) // US_PER_S)
            self._note(s, row, act, action, host=host, outcome=OK if host else "")
            self._changed(row.owner, (row.id,), (act.who,))
            return found

    def unseal_ssh_key(self, entry_id: int, act: Act, *, host: str = "", action: str = SENT) -> tuple[str, str]:
        with self._writing() as s:
            row = self._row(s, entry_id)
            if row.kind != SSH_KEY:
                raise VaultError("cette entrée n'est pas une clé SSH")
            private, passphrase = self._open(row.secret), self._open(row.passphrase or "")
            self._note(s, row, act, action, host=host, outcome=OK if host else "")
            self._changed(row.owner, (row.id,), (act.who,))
            return private, passphrase

    def unseal_to_mask(self, entry_id: int) -> tuple[str, ...]:
        with self._reading() as s:
            row = s.get(E, int(entry_id))
            if row is None:
                return ()
            sealed = [row.secret, row.passphrase or "",
                      *s.scalars(select(F.value).where(F.entry == row.id, F.sealed.is_(True))),
                      *s.scalars(select(V.value).where(V.entry == row.id))]  # l'ancien peut traîner encore
        return tuple(dict.fromkeys(v for v in (self._open_or_none(t) for t in sealed if t) if v))

    # ── ses partages ──
    def shares(self, *, owner: str | None = None, person: str | None = None, entry: int | None = None,
               category: int | None = None) -> list[Share]:
        q = select(S)
        if owner is not None:
            q = q.where(S.owner == person_key(owner))
        if person is not None:
            q = q.where(S.person == person_key(person))
        if entry is not None:
            q = q.where(S.entry == int(entry))
        if category is not None:
            q = q.where(S.category == int(category))
        with self._reading() as s:
            return [_share(r) for r in s.scalars(q.order_by(S.id))]

    def share(self, owner: str, person: str, level: str, act: Act, *, entry: int = 0, category: int = 0) -> Share:
        owner, person = self._owner(owner), self._owner(person)
        if level not in SHARE_RANK or not level:
            raise VaultError(f"niveau de partage inconnu : « {level[:20]} »")
        if bool(entry) == bool(category):
            raise VaultError("un partage vaut pour une entrée ou pour une catégorie, l'une des deux")
        if person == owner:
            raise VaultError("on ne partage pas son coffre à soi-même")
        with self._writing() as s:
            target = None
            if entry:
                target = self._row(s, entry)
                if target.owner != owner:
                    raise VaultError("cette entrée n'est pas dans ce coffre")
            else:
                self._category_of(s, owner, category)
            row = s.scalar(select(S).where(S.entry == int(entry), S.category == int(category), S.person == person))
            if row is None:
                row = S(owner=owner, entry=int(entry), category=int(category), person=person, level=level,
                        created=self._now(), actor=fit(person_key(act.who), PERSON))
                s.add(row)
            elif row.level == level:
                return _share(row)
            row.level = level
            s.flush()
            if target is not None:
                self._note(s, target, act, SHARED, detail=f"{person} {level}")
            # une catégorie : toutes ses entrées, pour elle comme pour son propriétaire
            self._changed(owner, (entry,) if entry else (), (person,))
            return _share(row)

    def unshare(self, share_id: int, act: Act) -> bool:
        with self._writing() as s:
            row = s.get(S, int(share_id))
            if row is None:
                return False
            target = s.get(E, row.entry) if row.entry else None
            s.delete(row)
            if target is not None:
                self._note(s, target, act, UNSHARED, detail=row.person)
            self._changed(row.owner, (row.entry,) if row.entry else (), (row.person,))
            return True

    def shared_level(self, entry_id: int, person: str) -> str:
        person = person_key(person)
        with self._reading() as s:
            row = s.get(E, int(entry_id))
            if row is None:
                return ""
            on = S.entry == row.id
            if row.category:
                on = or_(on, S.category == row.category)
            levels = list(s.scalars(select(S.level).where(S.person == person, on)))
        return max(levels, key=lambda lv: SHARE_RANK.get(lv, 0), default="")

    def shared_with(self, person: str) -> list[Entry]:
        person = person_key(person)
        with self._reading() as s:
            shared = list(s.execute(select(S.entry, S.category).where(S.person == person)))
            entries = [int(e) for e, _c in shared if e]
            categories = [int(c) for _e, c in shared if c]
            rows: dict[int, EntryRow] = {}
            for chunk in _chunks(entries):
                rows.update({r.id: r for r in s.scalars(select(E).where(E.id.in_(chunk)))})
            for chunk in _chunks(categories):
                rows.update({r.id: r for r in s.scalars(select(E).where(E.category.in_(chunk)))})
            found = self._entries(s, [r for r in rows.values() if r.owner != person])
        return sorted(found, key=lambda e: (fold(e.name), e.id))

    # ── ses cartes à usage limité ──
    def cards(self, *, entry: int | None = None, person: str | None = None, at: int | None = None) -> list[Card]:
        q = select(K).where(K.expires > (self._now() if at is None else at))
        if entry is not None:
            q = q.where(K.entry == int(entry))
        if person is not None:
            q = q.where(K.person == person_key(person))
        with self._reading() as s:
            return [_card(r) for r in s.scalars(q.order_by(K.id))]

    def give_card(self, entry_id: int, person: str, expires: int, act: Act, *, code: bool = False) -> Card:
        person = self._owner(person)
        with self._writing() as s:
            row = self._row(s, entry_id)
            if code and not row.totp:
                raise VaultError("cette entrée n'a pas de code 2FA")
            card = K(entry=row.id, person=person, expires=int(expires), created=self._now(),
                     actor=fit(person_key(act.who), PERSON), code=bool(code))
            s.add(card)
            s.flush()
            self._note(s, row, act, CARD_GIVEN, detail=f"{person} code2fa" if code else person)
            self._changed(row.owner, (row.id,), (person,))
            return _card(card)

    def drop_card(self, card_id: int, act: Act) -> bool:
        with self._writing() as s:
            card = s.get(K, int(card_id))
            if card is None:
                return False
            row = s.get(E, card.entry)
            s.delete(card)
            if row is not None:
                self._note(s, row, act, CARD_DROPPED, detail=card.person)
                self._changed(row.owner, (row.id,), (card.person,))
            return True

    def purge_cards(self, *, at: int | None = None) -> int:
        with self._writing() as s:
            return _count(s.execute(delete(K).where(K.expires <= (self._now() if at is None else at))))

    # ── les apps et les services acceptés sur une entrée ──
    def links(self, entry_id: int) -> list[Link]:
        with self._reading() as s:
            return [_link(r) for r in s.scalars(select(L).where(L.entry == int(entry_id)).order_by(L.id))]

    def linked(self, entry_id: int, kind: str, name: str) -> Link | None:
        with self._reading() as s:
            row = s.scalar(select(L).where(L.entry == int(entry_id), L.kind == kind, L.name == fit(name.strip(), NAME)))
            return _link(row) if row is not None else None

    def linked_entries(self, kind: str, name: str) -> list[int]:
        with self._reading() as s:
            return sorted(int(i) for i in s.scalars(select(L.entry).where(L.kind == kind,
                                                                          L.name == fit(name.strip(), NAME))))

    def link(self, entry_id: int, kind: str, name: str, act: Act) -> Link:
        if kind not in LINK_KINDS:
            raise VaultError(f"sorte de lien inconnue : « {kind[:20]} »")
        name = _text(name, NAME, "nom de l'app ou du service", required=True)
        with self._writing() as s:
            row = self._row(s, entry_id)
            found = s.scalar(select(L).where(L.entry == row.id, L.kind == kind, L.name == name))
            if found is not None:
                return _link(found)
            link = L(entry=row.id, kind=kind, name=name, created=self._now(), actor=fit(person_key(act.who), PERSON))
            s.add(link)
            s.flush()
            self._note(s, row, act, LINKED, detail=f"{kind}:{name}")
            self._changed(row.owner, (row.id,))
            return _link(link)

    def unlink(self, link_id: int, act: Act) -> bool:
        with self._writing() as s:
            link = s.get(L, int(link_id))
            if link is None:
                return False
            row = s.get(E, link.entry)
            s.delete(link)
            if row is not None:
                self._note(s, row, act, UNLINKED, detail=f"{link.kind}:{link.name}")
                self._changed(row.owner, (row.id,), (act.who,))
            return True

    def drop_links(self, kind: str, name: str) -> int:
        with self._writing() as s:
            gone = L.kind == kind, L.name == fit(name.strip(), NAME)
            for owner, entry in s.execute(select(E.owner, E.id).join(L, L.entry == E.id).where(*gone)):
                self._changed(owner, (entry,))
            return _count(s.execute(delete(L).where(*gone)))

    def count_use(self, entry_id: int, kind: str, name: str) -> Link | None:
        with self._writing() as s:
            link = s.scalar(select(L).where(L.entry == int(entry_id), L.kind == kind,
                                            L.name == fit(name.strip(), NAME)))
            if link is None:
                return None
            link.uses, link.used = int(link.uses or 0) + 1, self._now()
            row = s.get(E, link.entry)
            if row is not None:
                self._changed(row.owner, (row.id,))
            s.flush()
            return _link(link)

    # ── son historique ──
    def note(self, entry_id: int, act: Act, action: str, *, host: str = "", outcome: str = "",
             detail: str = "") -> HistoryLine:
        with self._writing() as s:
            row = self._row(s, entry_id)
            line = self._note(s, row, act, action, host=host, outcome=outcome, detail=detail)
            self._changed(row.owner, (row.id,), (act.who,))
            s.flush()
            return _line(line)

    @staticmethod
    def _grouped(q: Any, group: str) -> Any:
        if not group:
            return q
        if group not in HISTORY_GROUPS:
            raise VaultError(f"filtre inconnu : « {group[:20]} »")
        if group == BY_CHANGES:
            return q.where(H.action.in_(CHANGE_ACTIONS))
        q = q.where(H.action.not_in(CHANGE_ACTIONS))
        hers = or_(H.who == SELF, H.who.startswith(SERVICE_PREFIX, autoescape=True))
        return q.where(hers) if group == BY_HER else q.where(~hers)

    def history(self, entry_id: int, *, group: str = "", who: str | None = None, limit: int = 50,
                offset: int = 0) -> list[HistoryLine]:
        q = self._grouped(select(H).where(H.entry == int(entry_id)), group)
        if who is not None:
            q = q.where(H.who == person_key(who))
        with self._reading() as s:
            return [_line(r) for r in s.scalars(q.order_by(H.at.desc(), H.id.desc()).limit(max(0, limit))
                                                 .offset(max(0, offset)))]

    def history_count(self, entry_id: int, *, group: str = "", who: str | None = None) -> int:
        q = self._grouped(select(func.count()).select_from(H).where(H.entry == int(entry_id)), group)
        if who is not None:
            q = q.where(H.who == person_key(who))
        with self._reading() as s:
            return int(s.scalar(q) or 0)

    def owner_history(self, owner: str, *, who: str | None = None, limit: int = 50,
                      offset: int = 0) -> list[HistoryLine]:
        q = select(H).where(H.owner == self._owner(owner))
        if who is not None:
            q = q.where(H.who == person_key(who))
        with self._reading() as s:
            return [_line(r) for r in s.scalars(q.order_by(H.at.desc(), H.id.desc()).limit(max(0, limit))
                                                 .offset(max(0, offset)))]

    def purge_history(self, keep_us: int = HISTORY_KEEP_US, *, at: int | None = None) -> int:
        before = (self._now() if at is None else at) - int(keep_us)
        with self._writing() as s:
            for owner, who in s.execute(select(H.owner, H.who).where(H.at < before).distinct()):
                self._changed(owner, (), (who,))  # son historique, et celui qu'une personne y lit d'elle
            return _count(s.execute(delete(H).where(H.at < before)))

    # ── sa santé ──
    def health(self, owner: str, *, at: int | None = None) -> dict[int, tuple[str, ...]]:
        owner = self._owner(owner)
        at = self._now() if at is None else at
        with self._reading() as s:
            rows = list(s.scalars(select(E).where(E.owner == owner, E.kind != NOTE)))
        flags: dict[int, set[str]] = defaultdict(set)
        same: dict[bytes, list[int]] = defaultdict(list)
        for r in rows:
            clear = self._open_or_none(r.secret) if r.secret else None
            if clear is not None:  # illisible (la clé du serveur a changé) : ni comparée, ni l'écran entier perdu
                # comparées par une empreinte, en mémoire, le temps de ce calcul : la valeur ne sort pas d'ici
                same[hashlib.sha256(clear.encode("utf-8", "surrogatepass")).digest()].append(r.id)
            if r.secret:
                if r.strength == WEAK:
                    flags[r.id].add(HEALTH_WEAK)
                if r.kind != SSH_KEY and at - int(r.changed or r.created or at) > OLD_US:
                    flags[r.id].add(HEALTH_OLD)
            if r.kind == LOGIN and not r.totp and any(_offers_2fa(site) for site in json_values(r.sites)):
                flags[r.id].add(HEALTH_2FA)
        for ids in same.values():
            if len(ids) > 1:
                for i in ids:
                    flags[i].add(HEALTH_REUSED)
        return {i: tuple(f for f in HEALTH if f in found) for i, found in sorted(flags.items()) if found}

    def reused(self, owner: str) -> list[tuple[int, ...]]:
        owner = self._owner(owner)
        with self._reading() as s:
            rows = list(s.scalars(select(E).where(E.owner == owner, E.kind != NOTE, E.secret != "")))
        same: dict[bytes, list[int]] = defaultdict(list)
        for r in rows:  # comparées par une empreinte, en mémoire : seuls leurs numéros sortent d'ici
            clear = self._open_or_none(r.secret)
            if clear is not None:  # illisible : sautée
                same[hashlib.sha256(clear.encode("utf-8", "surrogatepass")).digest()].append(r.id)
        return sorted(tuple(sorted(ids)) for ids in same.values() if len(ids) > 1)

    # ── l'import ──
    def preview_import(self, owner: str, batch: ImportBatch) -> ImportPreview:
        owner = self._owner(owner)
        with self._reading() as s:
            twins = _Twins(s.scalars(select(E).where(E.owner == owner)))
        groups: dict[str, list[int]] = {}
        duplicates = []
        for i, e in enumerate(batch.entries):
            counted = groups.setdefault(e.group, [0, 0])
            counted[0] += 1
            counted[1] += bool(e.totp.strip())
            twin = twins.find(e)
            if twin is not None:
                duplicates.append(ImportDuplicate(i, twin.id, twin.name))
        return ImportPreview(batch.source, len(batch.entries),
                             tuple(ImportGroup(name, n, t) for name, (n, t) in groups.items()), tuple(duplicates),
                             sum(t for _n, t in groups.values()), batch.skipped)

    def apply_import(self, owner: str, batch: ImportBatch, plan: ImportPlan, act: Act) -> ImportResult:
        owner = self._owner(owner)
        if plan.duplicates not in DUPLICATES:
            raise VaultError(f"sort des doublons inconnu : « {plan.duplicates[:20]} »")
        level = _level(plan.level) or INVISIBLE
        created: list[int] = []
        made: list[int] = []
        twins_found = skipped = 0
        with self._writing() as s:
            twins = _Twins(s.scalars(select(E).where(E.owner == owner)))
            taken = self._keys(s, owner)
            places: dict[str, tuple[int, str] | None] = {}
            for group in batch.groups:
                fate = plan.groups.get(group, GroupPlan())
                if fate.skip:
                    places[group] = None
                elif fate.category:
                    cat = self._category_of(s, owner, fate.category)
                    places[group] = (cat.id, cat.level) if cat is not None else (0, "")
                elif fate.create.strip():
                    existing = next((c for c in s.scalars(select(C).where(C.owner == owner))
                                     if fold(c.name) == fold(fate.create.strip())), None)
                    if existing is None:
                        existing = self._add_category(s, owner, fate.create, "", "", level)
                        made.append(existing.id)
                    places[group] = (existing.id, existing.level)
                else:
                    places[group] = (0, "")
            for e in batch.entries:
                place = places.get(e.group)
                if place is None:
                    skipped += 1
                    continue
                twin = twins.find(e)
                if twin is not None:
                    twins_found += 1
                    if plan.duplicates == SKIP:
                        continue
                category, category_level = place
                own = None if effective_level(None, category_level if category else None) == level else level
                try:
                    totp_text = self._totp(e.totp, e.kind)
                except VaultError:
                    totp_text = ""  # une graine illisible : l'entrée vient sans elle
                draft = EntryDraft(name=e.name.strip()[:NAME_MAX] or "Sans nom", kind=e.kind, category=category,
                                   login=e.login.strip()[:LOGIN_MAX], secret=e.secret, sites=e.sites,
                                   notes=e.notes, totp=totp_text,
                                   fields=tuple(_clip_field(f) for f in e.fields[:FIELDS_MAX]),
                                   favorite=e.favorite, level=own)
                try:
                    row = self._insert(s, owner, draft, taken,
                                       twin=twin.id if twin is not None and plan.duplicates == SHOW else 0,
                                       changed=e.changed)
                except VaultError:
                    skipped += 1  # une valeur trop longue, un site d'une forme qu'on ne range pas : laissée
                    continue
                self._note(s, row, act, IMPORTED, detail=batch.source)
                created.append(row.id)
            # tout son coffre ; et qui reçoit en partage une catégorie où des entrées arrivent
            filled = sorted({p[0] for p in places.values() if p is not None and p[0]})
            self._changed(owner, (), s.scalars(select(S.person).where(S.category.in_(filled))) if filled else ())
        return ImportResult(tuple(created), tuple(made), twins_found, skipped)

    # ── une personne oubliée ──
    async def forget(self, subject: str) -> int:
        return await asyncio.to_thread(self.forget_now, subject)

    def forget_now(self, subject: str) -> int:
        """``forget``, dans le fil qui l'appelle : son coffre part, ses gestes chez les autres restent sous
        ``FORGOTTEN``. Une clé qui n'est pas une personne (elle, un service) ne s'oublie pas ici."""
        key = person_key(subject or "")
        if not key or key == SELF or key == FORGOTTEN or key.startswith(SERVICE_PREFIX) or len(key) > PERSON:
            return 0
        with self._reading() as s:
            known = s.scalar(select(func.count()).select_from(E).where(E.owner == key)) \
                or s.scalar(select(func.count()).select_from(C).where(C.owner == key)) \
                or s.scalar(select(func.count()).select_from(H).where(or_(H.who == key, H.detail == key,
                                                                             H.detail.startswith(key + " ",
                                                                                                 autoescape=True)))) \
                or s.scalar(select(func.count()).select_from(S).where(S.person == key)) \
                or s.scalar(select(func.count()).select_from(K).where(K.person == key))
        if not known:
            return 0
        n = self.drop_person(key)
        with self._writing() as s:
            touched: set[str] = set()
            for row in s.scalars(select(H).where(or_(H.who == key, H.detail == key,
                                                     H.detail.startswith(key + " ", autoescape=True)))):
                if row.who == key:
                    row.who = FORGOTTEN
                head, _, rest = row.detail.partition(" ")
                if head == key:
                    row.detail = f"{FORGOTTEN} {rest}".strip()
                touched.add(row.owner)
                n += 1
            for table in (S, K, L):
                n += _count(s.execute(update(table).where(table.actor == key).values(actor=FORGOTTEN)))
            for owner in sorted(touched):
                self._changed(owner)
        return n

    # ── son coffre entier ──
    def drop_person(self, person: str) -> int:
        person = self._owner(person)
        with self._writing() as s:
            ids = list(s.scalars(select(E.id).where(E.owner == person)))
            # qui recevait de son coffre ; à qui elle avait partagé ou tendu quelque chose : ce qu'ils voient change
            near = self._audience(s, s.scalars(select(E).where(E.owner == person)))
            near |= set(s.scalars(select(S.owner).where(S.person == person)))
            near |= {o for o, in s.execute(select(E.owner).join(K, K.entry == E.id).where(K.person == person))}
            for other in sorted(near - {person}):
                self._changed(other)
            n = self._delete(s, ids)
            n += _count(s.execute(delete(S).where(or_(S.owner == person, S.person == person))))
            n += _count(s.execute(delete(K).where(K.person == person)))
            n += _count(s.execute(delete(H).where(H.owner == person)))
            n += _count(s.execute(delete(C).where(C.owner == person)))
            return n


def _root_level(category: CategoryRow | None, login: str, level: str | None) -> str:
    """Le niveau propre d'une entrée qu'on range : celui donné ; sinon, dans « Serveurs », ``root`` naît invisible
    (ADR 0332) ; sinon aucun (celui de sa catégorie)."""
    if level is not None:
        return _level(level)
    if category is not None and category.role == SERVERS_ROLE and (login or "").strip() == ROOT_LOGIN:
        return INVISIBLE
    return ""


def _clip_field(d: ExtraDraft) -> ExtraDraft:
    return ExtraDraft(name=(d.name.strip() or "Champ")[:FIELD_NAME_MAX], value=(d.value or "")[:SECRET_MAX],
                      sealed=d.sealed)


class _Twins:
    """Les entrées d'un coffre, pour reconnaître un doublon de ce qu'on importe : le même identifiant (sans casse ni
    accents) et un site en commun ; sans site des deux côtés, le même nom ; une note, le même nom."""

    def __init__(self, rows: Iterable[EntryRow]) -> None:
        self._by_login: dict[tuple[str, str], list[EntryRow]] = defaultdict(list)
        for r in rows:
            self._by_login[(r.kind if r.kind == NOTE else LOGIN, fold(r.login))].append(r)

    def find(self, e: ImportedEntry) -> EntryRow | None:
        kind = NOTE if e.kind == NOTE else LOGIN
        sites = set(e.sites)
        for r in self._by_login.get((kind, fold(e.login)), ()):
            theirs = {str(x) for x in json_values(r.sites)}
            if (sites & theirs) or (not sites and not theirs and fold(r.name) == fold(e.name)):
                return r
        return None


def _category(r: CategoryRow) -> Category:
    return Category(r.id, r.owner, r.name, r.icon, r.color, r.level or NEW_CATEGORY_LEVEL, int(r.position or 0),
                    int(r.created or 0), r.role or "")


def _share(r: ShareRow) -> Share:
    return Share(r.id, r.owner, r.person, r.level, int(r.entry or 0), int(r.category or 0), int(r.created or 0),
                 r.actor)


def _card(r: CardRow) -> Card:
    return Card(r.id, r.entry, r.person, int(r.expires), int(r.created or 0), r.actor, bool(r.code))


def _link(r: LinkRow) -> Link:
    return Link(r.id, r.entry, r.kind, r.name, int(r.created or 0), r.actor, int(r.uses or 0), int(r.used or 0))


def _line(r: HistoryRow) -> HistoryLine:
    return HistoryLine(r.id, r.entry, r.owner, int(r.at), r.who, r.via, r.action, r.host, r.outcome, r.detail)


__all__ = ["NOTES", "PARTS", "SECRET", "TOTP", "VaultStore"]
