"""Le bastion, déclaré (ADR 0101, 0331–0334) : la base ``bastion`` (``bastion.db`` sous SQLite, ``mika_bastion`` sous
MariaDB). Aucun secret n'y entre : un compte renvoie à une entrée du coffre par son numéro ; une commande et sa sortie
s'y rangent masquées.

- ``machines`` : une machine — à qui, sa clé pour le code (unique chez son propriétaire), son nom, son hôte et son
  port, à quoi elle sert, ses étiquettes et ses routes (des listes JSON), le niveau de Mika, l'ouverture du réseau
  local par un opérateur (qui, quand), et ce que la machine a dit d'elle-même à sa dernière connexion (sa bannière
  SSH, l'adresse jointe) ;
- ``accounts`` : un compte d'une machine — l'identifiant sur elle, l'entrée du coffre, réservé aux personnes, une note,
  sa dernière session ;
- ``host_keys`` : une clé d'hôte vue — son algorithme, son empreinte, son état, ses vues, qui l'a confirmée ;
- ``shares`` : une machine partagée à une personne, à un niveau, et le compte auquel le partage s'en tient ;
- ``sensitive`` : une commande sensible ajoutée sur une machine, ou une de la liste par défaut retirée ;
- ``sessions`` : une session — la machine, qui, le compte, la route, d'où, le début, la fin, les codes de sortie (une
  liste JSON), le chemin de son écran, qui l'a fermée et pourquoi ;
- ``commands`` : une commande d'une session — écrite par elle ou repérée, son code de sortie, sa durée, sa sortie
  masquée, les règles qui l'ont dite sensible, qui l'a accordée et comment (une carte, une procédure, 30 min) ;
- ``procedures`` : une procédure d'une machine — son nom, ses commandes (une liste JSON), son compte, son état, qui
  l'a proposée et validée, son heure fixe ;
- ``relays`` : un relais (ADR 0392) — à qui, sa clé pour le code, son nom, à quoi il sert, le niveau de Mika,
  l'empreinte de sa clé de branchement (jamais la clé), et ce qu'il a dit de lui à son dernier branchement ;
- ``measures`` : un ping, un scan ou un échange par un relais — qui, pour qui, par quel accord, ses cibles, ses ports
  et ce qui a répondu (des listes JSON) ; d'un échange, ce qui a été demandé et rendu, masqués (ADR 0395).

**Un numéro ne sert qu'une fois** (``numbered``) : une carte d'accord, une session reprise en rebond, l'écran d'une
session citent une machine, un compte, une session, une procédure ou un relais par son numéro.
"""

from __future__ import annotations

from sqlalchemy import Index, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from mika.ports.bastion import HOST_MAX, KEY_MAX, USER_MAX
from mika.ports.relays import HOSTNAME_MAX, SYSTEM_MAX, VERSION_MAX
from mika.ports.sql import HANDLE_MAX, TABLE_OPTIONS, TYPES, Id, Key, LongText, database, table_args

#: la base du bastion (ADR 0331) : déclarée ici, par le paquet qui la possède (ADR 0310)
BASTION = database("bastion")


class BastionBase(DeclarativeBase):
    """Les entités du bastion (ADR 0331–0334)."""

    metadata = BASTION
    __table_args__ = TABLE_OPTIONS
    type_annotation_map = TYPES


#: un niveau, un état, une origine, une source (des mots courts)
WORD = 24
#: la clé d'une personne ; qui a fait un geste (une personne, ``elle``)
PERSON = HANDLE_MAX
#: une route (``serveur``, ``rebond:<numéro>``, ``relais:<id>``)
ROUTE = 80
#: l'algorithme d'une clé d'hôte, son empreinte (``SHA256:`` et 43 caractères)
ALGORITHM, FINGERPRINT = 60, 120
#: le chemin d'un écran sous ``bastion/``
RECORDING = 200
#: la bannière SSH d'une machine (255 octets au plus, RFC 4253), l'adresse jointe (IPv6 et sa zone comprises)
BANNER, ADDRESS = 255, 64
#: l'empreinte d'une clé de branchement (un sha256 en hexadécimal)
DIGEST = 64


def numbered(*items: object) -> tuple[object, ...]:
    """Les ``__table_args__`` d'une table dont d'autres citent les numéros : jamais redonnés (``AUTOINCREMENT`` sous
    SQLite ; ``AUTO_INCREMENT`` sous MariaDB ne les redonne pas)."""
    return (*table_args(*items)[:-1], {**TABLE_OPTIONS, "sqlite_autoincrement": True})


class MachineRow(BastionBase):
    __tablename__ = "machines"
    __table_args__ = numbered(UniqueConstraint("owner", "key", name="uq_machines_owner_key"))

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    owner: Mapped[str] = mapped_column(Key(PERSON))
    key: Mapped[str] = mapped_column(Key(KEY_MAX))
    name: Mapped[str] = mapped_column(LongText, default="")
    host: Mapped[str] = mapped_column(Key(HOST_MAX))
    port: Mapped[int] = mapped_column(default=22)
    purpose: Mapped[str] = mapped_column(LongText, default="")
    #: des listes JSON
    tags: Mapped[str] = mapped_column(LongText, default="")
    routes: Mapped[str] = mapped_column(LongText, default="")
    level: Mapped[str] = mapped_column(Key(WORD), default="")
    local_open: Mapped[bool] = mapped_column(default=False)
    local_by: Mapped[str] = mapped_column(Key(PERSON), default="")
    local_at: Mapped[int] = mapped_column(default=0)
    created: Mapped[int] = mapped_column(default=0)
    updated: Mapped[int] = mapped_column(default=0)
    #: ce qu'elle a dit d'elle-même à sa dernière connexion, sa clé d'hôte confirmée : sa bannière, l'adresse jointe
    #: (par la route serveur) — rien n'est lancé pour le savoir (ADR 0333)
    banner: Mapped[str] = mapped_column(Key(BANNER), default="")
    address: Mapped[str] = mapped_column(Key(ADDRESS), default="")


class AccountRow(BastionBase):
    __tablename__ = "accounts"
    __table_args__ = numbered(
        UniqueConstraint("machine", "user", name="uq_accounts_machine_user"),
        Index("ix_accounts_entry", "entry"),
    )

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    machine: Mapped[int]
    user: Mapped[str] = mapped_column(Key(USER_MAX))
    #: l'entrée du coffre qui tient son secret (son numéro ; 0 : aucune encore)
    entry: Mapped[int] = mapped_column(default=0)
    people_only: Mapped[bool] = mapped_column(default=False)
    note: Mapped[str] = mapped_column(LongText, default="")
    created: Mapped[int] = mapped_column(default=0)
    used: Mapped[int] = mapped_column(default=0)


class HostKeyRow(BastionBase):
    __tablename__ = "host_keys"
    __table_args__ = numbered(UniqueConstraint("machine", "fingerprint", name="uq_host_keys_machine_fingerprint"))

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    machine: Mapped[int]
    algorithm: Mapped[str] = mapped_column(Key(ALGORITHM), default="")
    fingerprint: Mapped[str] = mapped_column(Key(FINGERPRINT))
    state: Mapped[str] = mapped_column(Key(WORD))
    seen: Mapped[int] = mapped_column(default=0)
    last_seen: Mapped[int] = mapped_column(default=0)
    decided_by: Mapped[str] = mapped_column(Key(PERSON), default="")
    decided_at: Mapped[int] = mapped_column(default=0)


class ShareRow(BastionBase):
    __tablename__ = "shares"
    __table_args__ = numbered(
        UniqueConstraint("machine", "person", name="uq_shares_machine_person"),
        Index("ix_shares_person", "person"),
    )

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    machine: Mapped[int]
    owner: Mapped[str] = mapped_column(Key(PERSON))
    person: Mapped[str] = mapped_column(Key(PERSON))
    level: Mapped[str] = mapped_column(Key(WORD))
    account: Mapped[int] = mapped_column(default=0)
    created: Mapped[int] = mapped_column(default=0)
    actor: Mapped[str] = mapped_column(Key(PERSON), default="")


class SensitiveRow(BastionBase):
    __tablename__ = "sensitive"
    __table_args__ = numbered(Index("ix_sensitive_machine", "machine"))

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    machine: Mapped[int]
    pattern: Mapped[str] = mapped_column(LongText, default="")
    removed: Mapped[bool] = mapped_column(default=False)
    why: Mapped[str] = mapped_column(LongText, default="")
    created: Mapped[int] = mapped_column(default=0)
    actor: Mapped[str] = mapped_column(Key(PERSON), default="")


class SessionRow(BastionBase):
    __tablename__ = "sessions"
    __table_args__ = numbered(
        Index("ix_sessions_machine_started", "machine", "started"),
        Index("ix_sessions_who_started", "who", "started"),
        Index("ix_sessions_person_started", "person", "started"),
        Index("ix_sessions_started", "started"),
    )

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    machine: Mapped[int]
    who: Mapped[str] = mapped_column(Key(PERSON))
    #: une session de Mika : pour qui elle agit (sa clé) ; vide : une personne pour elle-même, ou Mika seule
    person: Mapped[str] = mapped_column(Key(PERSON), default="")
    account: Mapped[int] = mapped_column(default=0)
    user: Mapped[str] = mapped_column(LongText, default="")
    route: Mapped[str] = mapped_column(Key(ROUTE), default="")
    origin: Mapped[str] = mapped_column(Key(WORD), default="")
    via_session: Mapped[int] = mapped_column(default=0)
    started: Mapped[int] = mapped_column(default=0)
    #: 0 : encore ouverte
    ended: Mapped[int] = mapped_column(default=0)
    #: une liste JSON
    exits: Mapped[str] = mapped_column(LongText, default="")
    #: vide : aucun écran, ou parti
    recording: Mapped[str] = mapped_column(Key(RECORDING), default="")
    closed_by: Mapped[str] = mapped_column(Key(PERSON), default="")
    reason: Mapped[str] = mapped_column(LongText, default="")


class CommandRow(BastionBase):
    __tablename__ = "commands"
    __table_args__ = numbered(
        Index("ix_commands_session", "session"),
        Index("ix_commands_machine_at", "machine", "at"),
        Index("ix_commands_who_at", "who", "at"),
    )

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    session: Mapped[int]
    machine: Mapped[int]
    who: Mapped[str] = mapped_column(Key(PERSON))
    at: Mapped[int] = mapped_column(default=0)
    text: Mapped[str] = mapped_column(LongText, default="")
    source: Mapped[str] = mapped_column(Key(WORD))
    #: vide : pas encore finie, ou repérée (``None``)
    exit_status: Mapped[int | None] = mapped_column(nullable=True, default=None)
    duration_us: Mapped[int] = mapped_column(default=0)
    output: Mapped[str] = mapped_column(LongText, default="")
    #: une liste JSON
    sensitive: Mapped[str] = mapped_column(LongText, default="")
    granted_by: Mapped[str] = mapped_column(Key(PERSON), default="")
    #: comment elle a été accordée (``carte``, ``procedure``, ``trente``) ; vide : sans accord, ou une personne
    grant: Mapped[str] = mapped_column(Key(WORD), default="")


class ProcedureRow(BastionBase):
    __tablename__ = "procedures"
    __table_args__ = numbered(Index("ix_procedures_machine", "machine"))

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    machine: Mapped[int]
    name: Mapped[str] = mapped_column(LongText, default="")
    #: une liste JSON
    steps: Mapped[str] = mapped_column(LongText, default="")
    account: Mapped[int] = mapped_column(default=0)
    state: Mapped[str] = mapped_column(Key(WORD))
    proposed_by: Mapped[str] = mapped_column(Key(PERSON), default="")
    validated_by: Mapped[str] = mapped_column(Key(PERSON), default="")
    validated_at: Mapped[int] = mapped_column(default=0)
    #: minutes après minuit ; vide : à la demande
    daily_at: Mapped[int | None] = mapped_column(nullable=True, default=None)
    why: Mapped[str] = mapped_column(LongText, default="")
    created: Mapped[int] = mapped_column(default=0)
    updated: Mapped[int] = mapped_column(default=0)


class RelayRow(BastionBase):
    __tablename__ = "relays"
    __table_args__ = numbered(
        UniqueConstraint("owner", "key", name="uq_relays_owner_key"),
        UniqueConstraint("digest", name="uq_relays_digest"),
    )

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    owner: Mapped[str] = mapped_column(Key(PERSON))
    key: Mapped[str] = mapped_column(Key(KEY_MAX))
    name: Mapped[str] = mapped_column(LongText, default="")
    purpose: Mapped[str] = mapped_column(LongText, default="")
    level: Mapped[str] = mapped_column(Key(WORD), default="")
    #: l'empreinte de sa clé de branchement : la clé elle-même ne se garde nulle part ici
    digest: Mapped[str] = mapped_column(Key(DIGEST))
    created: Mapped[int] = mapped_column(default=0)
    updated: Mapped[int] = mapped_column(default=0)
    #: son dernier branchement (0 : jamais), et ce qu'il y a dit de lui
    seen: Mapped[int] = mapped_column(default=0)
    hostname: Mapped[str] = mapped_column(Key(HOSTNAME_MAX), default="")
    system: Mapped[str] = mapped_column(Key(SYSTEM_MAX), default="")
    version: Mapped[str] = mapped_column(Key(VERSION_MAX), default="")
    #: une liste JSON
    networks: Mapped[str] = mapped_column(LongText, default="")
    address: Mapped[str] = mapped_column(Key(ADDRESS), default="")
    #: quand le zip qui porte sa clé d'aujourd'hui a été fait (0 : aucun), et pour quel système
    packed: Mapped[int] = mapped_column(default=0)
    packed_for: Mapped[str] = mapped_column(Key(WORD), default="")


class MeasureRow(BastionBase):
    __tablename__ = "measures"
    __table_args__ = numbered(
        Index("ix_measures_relay_started", "relay", "started"),
        Index("ix_measures_started", "started"),
    )

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    relay: Mapped[int]
    kind: Mapped[str] = mapped_column(Key(WORD))
    who: Mapped[str] = mapped_column(Key(PERSON))
    #: une mesure de Mika : pour qui (sa clé)
    person: Mapped[str] = mapped_column(Key(PERSON), default="")
    granted_by: Mapped[str] = mapped_column(Key(PERSON), default="")
    grant: Mapped[str] = mapped_column(Key(WORD), default="")
    #: des listes JSON
    targets: Mapped[str] = mapped_column(LongText, default="")
    ports: Mapped[str] = mapped_column(LongText, default="")
    hosts: Mapped[str] = mapped_column(LongText, default="")
    tried: Mapped[int] = mapped_column(default=0)
    started: Mapped[int] = mapped_column(default=0)
    #: 0 : encore en cours
    ended: Mapped[int] = mapped_column(default=0)
    refused: Mapped[str] = mapped_column(Key(WORD), default="")
    #: un échange (JSON) ; vides pour un ping, un scan
    asked: Mapped[str] = mapped_column(LongText, default="", server_default="")
    said: Mapped[str] = mapped_column(LongText, default="", server_default="")


__all__ = ["ADDRESS", "ALGORITHM", "BANNER", "BASTION", "DIGEST", "FINGERPRINT", "PERSON", "RECORDING", "ROUTE", "WORD",
           "AccountRow", "BastionBase", "CommandRow", "HostKeyRow", "MachineRow", "MeasureRow", "ProcedureRow",
           "RelayRow", "SensitiveRow", "SessionRow", "ShareRow"]
