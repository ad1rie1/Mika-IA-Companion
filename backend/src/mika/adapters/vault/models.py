"""Le coffre, déclaré (ADR 0101, 0329) : la base ``vault`` (``vault.db`` sous SQLite, ``mika_vault`` sous MariaDB).

Tout ce qui est scellé l'est par le sceau du serveur (``ports.vault.Sealer``) avant d'entrer ici : la base ne garde
jamais en clair une valeur, des notes, la graine d'un code 2FA, un champ scellé ni une ancienne valeur.

- ``categories`` : une catégorie d'un coffre — à qui (la clé d'une personne), son nom, son icône, sa couleur, le niveau
  de Mika par défaut, sa place, son rôle (« Serveurs », créée par le serveur) ;
- ``entries`` : une entrée — à qui, sa clé pour le code (unique dans le coffre de son propriétaire), sa sorte, son nom,
  sa catégorie (0 : aucune), son identifiant (en clair), ses sites (une liste JSON), sa valeur, ses notes et la
  graine de son code 2FA (scellées ; vide : rien), favori, le niveau propre de Mika (vide : celui de sa catégorie), sa
  force, le numéro de sa valeur (``revision``), quand elle a été créée, changée, quand sa valeur a changé,
  l'entrée dont un import l'a dite doublon (``twin``), son icône ; une clé SSH, en plus, sa clé publique, son empreinte
  et sa phrase de passe (scellée) ;
- ``fields`` : ses champs en plus, dans l'ordre — un nom, scellé ou non, la valeur (scellée s'il l'est) ;
- ``versions`` : ses anciennes valeurs, scellées, leur numéro, quand elles ont été posées puis remplacées ;
- ``shares`` : le partage d'une entrée (``entry``) ou d'une catégorie (``category``) à une personne, à un niveau ;
- ``cards`` : une entrée tendue à une personne jusqu'à une échéance — ou son seul code 2FA (``code``) ;
- ``links`` : une app de la Forge ou un service MCP accepté sur une entrée, et combien de fois la valeur est
  partie par lui ;
- ``history`` : ce qui est arrivé à une entrée — quand, qui, par où, quoi, vers quel hôte, l'issue, quelques mots.

**Un numéro ne sert qu'une fois** (``numbered``) : le journal, les notes d'une parole et les réglages citent une entrée,
une carte, une catégorie, un partage ou un lien par son numéro ; SQLite, sans ``AUTOINCREMENT``, redonnerait celui de
la dernière ligne supprimée — une vieille carte d'accord viserait alors une autre entrée (relecture du lot G, I6).
"""

from __future__ import annotations

from sqlalchemy import Index, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from mika.ports.sql import HANDLE_MAX, TABLE_OPTIONS, TYPES, Id, Key, LongText, database, table_args
from mika.ports.vault import KEY_MAX

#: la base du coffre (ADR 0329) : déclarée ici, par le paquet qui la possède (ADR 0310)
VAULT = database("vault")


class VaultBase(DeclarativeBase):
    """Les entités du coffre (ADR 0329)."""

    metadata = VAULT
    __table_args__ = TABLE_OPTIONS
    type_annotation_map = TYPES


#: une sorte, un niveau, une issue, une action (des mots courts)
WORD = 24
#: la clé d'une personne de l'identité ; qui a fait un geste (une personne, ``elle``, ``mcp:<service>``)
PERSON = HANDLE_MAX
#: par où (``web``, ``app:<nom>``, ``mcp:<nom>``)
VIA = 120
#: un hôte (253, et son port)
HOST = 260
#: le nom d'une app ou d'un service lié
NAME = 200
#: une icône, une couleur
STYLE = 40


def numbered(*items: object) -> tuple[object, ...]:
    """Les ``__table_args__`` d'une table dont d'autres citent les numéros : jamais redonnés (``AUTOINCREMENT`` sous
    SQLite ; ``AUTO_INCREMENT`` sous MariaDB ne les redonne pas)."""
    return (*table_args(*items)[:-1], {**TABLE_OPTIONS, "sqlite_autoincrement": True})


class CategoryRow(VaultBase):
    __tablename__ = "categories"
    __table_args__ = numbered(Index("ix_categories_owner", "owner"))

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    owner: Mapped[str] = mapped_column(Key(PERSON))
    name: Mapped[str] = mapped_column(LongText, default="")
    icon: Mapped[str] = mapped_column(Key(STYLE), default="")
    color: Mapped[str] = mapped_column(Key(STYLE), default="")
    level: Mapped[str] = mapped_column(Key(WORD), default="")
    position: Mapped[int] = mapped_column(default=0)
    created: Mapped[int] = mapped_column(default=0)
    #: celle que le serveur a créée lui-même (``ports.vault.SERVERS_ROLE``) ; vide pour les autres (ADR 0332)
    role: Mapped[str] = mapped_column(Key(WORD), default="")


class EntryRow(VaultBase):
    __tablename__ = "entries"
    __table_args__ = numbered(
        UniqueConstraint("owner", "key", name="uq_entries_owner_key"),
        Index("ix_entries_owner_category", "owner", "category"),
    )

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    owner: Mapped[str] = mapped_column(Key(PERSON))
    key: Mapped[str] = mapped_column(Key(KEY_MAX))
    kind: Mapped[str] = mapped_column(Key(WORD))
    name: Mapped[str] = mapped_column(LongText, default="")
    category: Mapped[int] = mapped_column(default=0)
    login: Mapped[str] = mapped_column(LongText, default="")
    #: une liste JSON d'hôtes rangés (``ports.vault.site_of``)
    sites: Mapped[str] = mapped_column(LongText, default="")
    #: scellés (vide : rien)
    secret: Mapped[str] = mapped_column(LongText, default="")
    notes: Mapped[str] = mapped_column(LongText, default="")
    totp: Mapped[str] = mapped_column(LongText, default="")
    favorite: Mapped[bool] = mapped_column(default=False)
    #: le niveau propre de Mika (vide : celui de sa catégorie)
    level: Mapped[str] = mapped_column(Key(WORD), default="")
    strength: Mapped[str] = mapped_column(Key(WORD), default="")
    revision: Mapped[int] = mapped_column(default=1)
    created: Mapped[int] = mapped_column(default=0)
    updated: Mapped[int] = mapped_column(default=0)
    #: quand sa valeur a changé la dernière fois (µs)
    changed: Mapped[int] = mapped_column(default=0)
    #: l'entrée déjà là dont un import l'a dite doublon (0 : aucune)
    twin: Mapped[int] = mapped_column(default=0)
    #: le nom de l'icône choisie (vide : ses initiales ; ADR 0330)
    icon: Mapped[str] = mapped_column(Key(STYLE), default="")
    #: une clé SSH (ADR 0332) : sa clé publique et son empreinte (en clair : elles sont publiques), sa phrase de passe
    #: (scellée ; vide : aucune) — sa clé privée est la valeur (``secret``)
    public_key: Mapped[str] = mapped_column(LongText, default="")
    fingerprint: Mapped[str] = mapped_column(LongText, default="")
    passphrase: Mapped[str] = mapped_column(LongText, default="")


class FieldRow(VaultBase):
    __tablename__ = "fields"
    __table_args__ = table_args(Index("ix_fields_entry", "entry"))

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    entry: Mapped[int]
    position: Mapped[int] = mapped_column(default=0)
    name: Mapped[str] = mapped_column(LongText, default="")
    sealed: Mapped[bool] = mapped_column(default=False)
    #: scellée si le champ l'est
    value: Mapped[str] = mapped_column(LongText, default="")


class VersionRow(VaultBase):
    __tablename__ = "versions"
    __table_args__ = table_args(Index("ix_versions_entry", "entry"))

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    entry: Mapped[int]
    number: Mapped[int] = mapped_column(default=0)
    #: scellée
    value: Mapped[str] = mapped_column(LongText, default="")
    set_at: Mapped[int] = mapped_column(default=0)
    replaced_at: Mapped[int] = mapped_column(default=0)


class ShareRow(VaultBase):
    __tablename__ = "shares"
    __table_args__ = numbered(
        UniqueConstraint("entry", "category", "person", name="uq_shares_entry_category_person"),
        Index("ix_shares_person", "person"),
        Index("ix_shares_owner", "owner"),
    )

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    owner: Mapped[str] = mapped_column(Key(PERSON))
    #: l'entrée partagée, ou la catégorie (l'autre à 0)
    entry: Mapped[int] = mapped_column(default=0)
    category: Mapped[int] = mapped_column(default=0)
    person: Mapped[str] = mapped_column(Key(PERSON))
    level: Mapped[str] = mapped_column(Key(WORD))
    created: Mapped[int] = mapped_column(default=0)
    actor: Mapped[str] = mapped_column(Key(PERSON), default="")


class CardRow(VaultBase):
    __tablename__ = "cards"
    __table_args__ = numbered(
        Index("ix_cards_entry", "entry"),
        Index("ix_cards_person", "person"),
        Index("ix_cards_expires", "expires"),
    )

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    entry: Mapped[int]
    person: Mapped[str] = mapped_column(Key(PERSON))
    expires: Mapped[int] = mapped_column(default=0)
    created: Mapped[int] = mapped_column(default=0)
    actor: Mapped[str] = mapped_column(Key(PERSON), default="")
    code: Mapped[bool] = mapped_column(default=False)


class LinkRow(VaultBase):
    __tablename__ = "links"
    __table_args__ = numbered(
        UniqueConstraint("entry", "kind", "name", name="uq_links_entry_kind_name"),
        Index("ix_links_kind_name", "kind", "name"),
    )

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    entry: Mapped[int]
    kind: Mapped[str] = mapped_column(Key(WORD))
    name: Mapped[str] = mapped_column(Key(NAME))
    created: Mapped[int] = mapped_column(default=0)
    actor: Mapped[str] = mapped_column(Key(PERSON), default="")
    #: combien de fois la valeur est partie par lui, et la dernière (µs)
    uses: Mapped[int] = mapped_column(default=0)
    used: Mapped[int] = mapped_column(default=0)


class HistoryRow(VaultBase):
    __tablename__ = "history"
    __table_args__ = table_args(
        Index("ix_history_entry_at", "entry", "at"),
        Index("ix_history_owner_at", "owner", "at"),
        Index("ix_history_at", "at"),
    )

    id: Mapped[int] = mapped_column(Id, primary_key=True)
    entry: Mapped[int]
    owner: Mapped[str] = mapped_column(Key(PERSON))
    at: Mapped[int] = mapped_column(default=0)
    who: Mapped[str] = mapped_column(Key(PERSON), default="")
    via: Mapped[str] = mapped_column(Key(VIA), default="")
    action: Mapped[str] = mapped_column(Key(WORD))
    host: Mapped[str] = mapped_column(Key(HOST), default="")
    outcome: Mapped[str] = mapped_column(Key(WORD), default="")
    detail: Mapped[str] = mapped_column(LongText, default="")


__all__ = ["HOST", "NAME", "PERSON", "STYLE", "VAULT", "VIA", "WORD", "CardRow", "CategoryRow", "EntryRow",
           "FieldRow", "HistoryRow", "LinkRow", "ShareRow", "VaultBase", "VersionRow"]
