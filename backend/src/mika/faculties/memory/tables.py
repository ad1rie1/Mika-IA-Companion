"""Les tables de la mémoire (ADR 0101) : déclarées pour les deux moteurs, hors des migrations — une projection
évolue par sa version et une reconstruction depuis le journal. Une fonction par table, qui prend le suffixe de version
(``items("")`` : la table T0 ; ``items("_v3")``…).

Les types : un entier est un ``BIGINT`` (les instants sont en microsecondes), un réel un ``DOUBLE`` ; une clé ou une
colonne indexée est une ``Key`` (une adresse de personne ou un sujet ``name:…`` : ``HANDLE_MAX``, que la projection
garantit par ``fit`` à l'écriture plutôt que de faire échouer l'ajout) ; tout autre texte est un ``LongText`` (les
listes JSON — ``about``, ``told_by``… — en sont : elles peuvent dépasser toute borne ; une liste de clés se lit
par ``keys_of`` et s'écrit par ``keys_json``). Les ``id`` reprennent le
``seq`` de l'événement qui a créé la ligne : jamais attribués par la base.

Les index sont nommés d'après la table suffixée. Celui des empreintes (``fingerprint``) ne couvre plus ``about``,
``told_by``, ``heard_by`` (des listes JSON, non indexables sous MariaDB) : l'empreinte d'un texte, avec sa sorte et
son statut, suffit à ne relire que ses quasi-doublons.

``memory_chunks`` est déclarée au contrat (``contracts.memory.chunks_table`` : la console la relit) ; le fil
(``transcript``) et le graphe des liens (``social``), que la mémoire relit, le sont aux leurs.

**Lire une ligne.** Ce module dit aussi comment se lit une ligne, pour tous ceux qui la lisent — le rappel, les outils,
la nuit, l'index, la console, ce que le code garde d'une relecture — comme pour la projection qui l'écrit
(``projections.py``) : les colonnes d'un élément (``ITEM_COLUMNS``, ``item_columns`` ; la forme lue est
``salience.Item``), celles d'un témoignage et sa forme lue (``TESTIMONY_COLUMNS``, ``testimony_columns``,
``testimony_of`` : un ``Testimony``, déclaré ici), celles d'une lecture (``READING_COLUMNS``), une liste de clés
(``keys_of``) et l'empreinte d'un texte (``fingerprint``). On les lit ici, jamais par l'écrivain.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from functools import cache
from typing import Any

from sqlalchemy import BigInteger, Column, Double, Index, PrimaryKeyConstraint, Table, and_, func, select
from sqlalchemy.exc import DBAPIError

from mika.contracts import memory as c
from mika.kernel.codec import digest
from mika.ports.paging import fold_text
from mika.ports.sql import HANDLE_MAX, Key, LongText, fit, projection_table
from mika.vocab.words import WORD, fold

#: élément → la référence de son texte (``Content.ref``)
REFS_TABLE = "memory_refs"
#: une croyance → ses témoignages (ADR 0080) : qui le lui a dit, qui l'a entendu, ce que ça pèse, secret ou non
TESTIMONIES_TABLE = "memory_testimonies"
#: deux croyances qui se contredisent sans que l'une remplace l'autre (``item``, ``other``, ``at``), dans les deux sens
#: (ADR 0081) : elle doute
CONTESTS_TABLE = "memory_contests"
#: élément → le dernier événement qui l'a touché (l'index des vecteurs suit ce qui a changé)
CHANGES_TABLE = "memory_changes"
DEFERRED_TABLE = "memory_extraction_queue"
#: ce qu'elle a lu (ADR 0085) : une ligne par lecture, jusqu'à ce que la nuit l'ait relue
READINGS_TABLE = "memory_readings"

#: la borne d'une sorte d'élément, d'un statut (``c.KIND_MAX``, ``c.STATUS_MAX``), de qui ressent (``theirs`` /
#: ``hers``) et d'un nom d'émotion
KIND, STATUS, WHOSE, EMOTION = c.KIND_MAX, c.STATUS_MAX, 16, 64


#: au plus tant de valeurs dans un ``IN (…)`` écrit par la mémoire (SQLite borne les paramètres d'une requête)
IN_MAX = 500


def batches(values: Iterable[Any], size: int = IN_MAX) -> Iterator[list[Any]]:
    """Des valeurs par paquets de ``size`` au plus, dans l'ordre (un ``IN`` par paquet)."""
    got = list(values)
    for at in range(0, len(got), size):
        yield got[at:at + size]


def prefixed(column: Any, prefix: str) -> Any:
    """``column`` commence par ``prefix``, à la casse près — un intervalle (``>=`` / ``<``) plutôt qu'un ``LIKE``,
    qui ignore la casse ASCII sous SQLite et pas sous MariaDB (et qui lit l'index)."""
    return and_(column >= prefix, column < prefix[:-1] + chr(ord(prefix[-1]) + 1))


def has_table(store: Any, table: Table) -> bool:
    """La table existe-t-elle dans ``mind`` (une projection pas encore créée : la console le dit) ? Une lecture d'essai
    — ce que les facultés reçoivent du magasin ne lit que par requêtes ; ni ``sqlite_master`` ni ``information_schema``,
    qui ne sont pas les mêmes d'un moteur à l'autre."""
    try:
        store.query_mind(select(*table.primary_key.columns).limit(1))
    except DBAPIError:
        return False
    return True


def searched(column: Any, text: str) -> Any:
    """Le texte replié de ``column`` (``fold_text`` : casse et accents ignorés) contient ``text`` — la recherche de la
    console, la même sur les deux moteurs (un ``LIKE`` sur le texte brut ignore la casse ASCII sous SQLite, et pas
    sous MariaDB en collation binaire) ; ``%`` et ``_`` y sont des caractères comme les autres."""
    return column.contains(fold_text(text), autoescape=True)


def handle_key(value: str) -> str:
    """Une adresse ou un sujet tel qu'une ``Key(HANDLE_MAX)`` le range (``fit`` : telle quelle si elle tient) — à
    l'écriture comme à la lecture."""
    return fit(value, HANDLE_MAX)


def keys_of(raw: Any) -> tuple[str, ...]:
    """Les clés d'une colonne JSON (``about``, ``told_by``, ``heard_by``, ``informants`` ; les numéros de ``sources``
    aussi, en chaînes), dans l'ordre où elles y sont, chacune en chaîne — la lecture tolérante : une valeur absente,
    illisible ou qui n'est pas une liste n'en donne aucune."""
    try:
        got = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return ()
    return tuple(str(k) for k in got) if isinstance(got, list) else ()


def keys_json(values: Iterable[str]) -> str:
    """Des clés telles qu'une colonne JSON les range : triées, sans doublon ni clé vide. Les mêmes personnes
    s'écrivent toujours de la même façon : la colonne se compare telle quelle (un doublon exact,
    ``testimonies.twin_of``)."""
    return json.dumps(sorted({v for v in values if v}), ensure_ascii=False)


def _int(name: str, *, nullable: bool = False, default: int | None = None, **kw: object) -> Column[int]:
    return Column(name, BigInteger, nullable=nullable,
                  server_default=None if default is None else str(default), **kw)  # type: ignore[arg-type]


def _text(name: str, *, nullable: bool = False, default: str | None = None) -> Column[str]:
    return Column(name, LongText, nullable=nullable, server_default=default)


#: les colonnes d'une ligne de ``memory_items`` telles qu'on la lit (``salience.Item.of``) et qu'on l'écrit
#: (``projections.Items``) ; ``item_columns`` les donne dans cet ordre
ITEM_COLUMNS = ("id", "kind", "text", "about", "sensitivity", "importance", "confidence", "origin", "source",
                "emotion", "born_at", "touched_at", "recalled_at", "recalls", "status", "replaces", "recipient",
                "due", "sources", "told_by", "heard_by", "secret", "informants", "about_self", "shown_at", "between_us",
                "knowledge_kind", "holder", "constraints", "internal_only", "superseded_by", "as_of", "valid_until",
                "felt", "empathy", "until", "precision", "likelihood", "gist", "veiled", "felt_from", "secret_from")


@cache
def items(sfx: str = "") -> Table:
    """``memory_items`` : souvenirs, croyances, promesses, moments — une ligne par élément (``c.LEDGER_COLUMNS``,
    dans cet ordre)."""
    name = f"{c.ITEMS_TABLE}{sfx}"
    return projection_table(
        name,
        Column("id", BigInteger, primary_key=True, autoincrement=False),
        Column("kind", Key(KIND), nullable=False),
        _text("text"),
        _text("about"),
        _int("sensitivity"),
        Column("importance", Double, nullable=False),
        Column("confidence", Double),
        _text("origin", nullable=True),
        _text("source", nullable=True),
        _text("emotion", nullable=True),
        _int("born_at"),
        _int("touched_at"),
        _int("recalled_at", default=0),
        _int("recalls", default=0),
        Column("status", Key(STATUS), nullable=False),
        _int("replaces", nullable=True),
        _text("recipient", nullable=True),
        _int("due", nullable=True),
        _text("sources"),
        _text("told_by", default="[]"),
        _text("heard_by", default="[]"),
        _int("secret", default=0),
        _text("informants", default="[]"),
        _int("about_self", default=0),
        _int("shown_at", default=0),
        _int("between_us", default=0),
        _text("knowledge_kind", default="claim"),
        _text("holder", nullable=True),
        _text("constraints", default="[]"),
        _int("internal_only", default=0),
        Column("fingerprint", Key(64), nullable=False, server_default=""),
        _int("superseded_by", nullable=True),
        _int("superseded_at", nullable=True),
        # elle précise ou complète celle qu'elle remplace, sans la démentir (ADR 0382)
        _int("refines", default=0),
        _int("as_of", nullable=True),
        _int("valid_until", nullable=True),
        _text("felt", default="[]"),
        _text("empathy", default="[]"),
        _int("until", nullable=True),
        _text("precision", default=""),
        Column("likelihood", Double),
        _text("gist", default=""),
        _text("veiled", default=""),
        _int("felt_from", nullable=True),
        # d'où vient son secret (``contracts.memory`` : ``ASKED``, ``SERVED``, ``GUESSED``, ADR 0385)
        _text("secret_from", default=""),
        # le texte replié (``fold_text``), que cherche la console
        _text("folded", default=""),
        Index(f"{name}_kind", "kind", "status", "born_at"),
        Index(f"{name}_fingerprint", "fingerprint", "kind", "status"),
    )


def item_columns() -> list[Any]:
    """Les colonnes de ``memory_items`` dans l'ordre de ``ITEM_COLUMNS`` (ce que lit ``Item.of``)."""
    t = items()
    return [t.c[n] for n in ITEM_COLUMNS]


def fingerprint(text: str) -> str:
    """L'empreinte d'un texte (la colonne ``fingerprint``) : ses mots repliés. La projection l'écrit ; un quasi-doublon
    se cherche par elle."""
    return digest(WORD.findall(fold(text)))


@cache
def about(sfx: str = "") -> Table:
    """``memory_about`` : qui concerne chaque élément, une clé par ligne, indexée par personne (ADR 0059)."""
    name = f"{c.ABOUT_TABLE}{sfx}"
    return projection_table(
        name,
        Column("item", BigInteger, nullable=False),
        Column("person", Key(HANDLE_MAX), nullable=False),
        PrimaryKeyConstraint("item", "person", name=f"{name}_pk"),
        Index(f"{name}_person", "person", "item"),
    )


@cache
def refs(sfx: str = "") -> Table:
    return projection_table(
        f"{REFS_TABLE}{sfx}",
        Column("item", BigInteger, primary_key=True, autoincrement=False),
        _text("ref"),
    )


@cache
def changes(sfx: str = "") -> Table:
    name = f"{CHANGES_TABLE}{sfx}"
    return projection_table(
        name,
        Column("item", BigInteger, primary_key=True, autoincrement=False),
        _int("seq"),
        Index(f"{name}_seq", "seq"),
    )


@cache
def forgets(sfx: str = "") -> Table:
    """``memory_forgets`` : une ligne (``id`` 1), combien de fois la mémoire a oublié quelqu'un."""
    return projection_table(
        f"{c.FORGETS_TABLE}{sfx}",
        Column("id", BigInteger, primary_key=True, autoincrement=False),
        _int("n"),
    )


TESTIMONY_COLUMNS = ("item", "seq", "told_by", "informants", "origin", "confidence", "heard_by", "sensitivity",
                     "secret", "between_us", "sources", "at", "speaks", "first_hand", "secret_from")


@cache
def testimonies(sfx: str = "") -> Table:
    name = f"{TESTIMONIES_TABLE}{sfx}"
    return projection_table(
        name,
        Column("item", BigInteger, nullable=False),
        Column("seq", BigInteger, nullable=False),
        _text("told_by"),
        _text("informants"),
        _text("origin"),
        Column("confidence", Double, nullable=False),
        _text("heard_by"),
        _int("sensitivity"),
        _int("secret"),
        _int("between_us"),
        _text("sources"),
        _int("at"),
        _int("speaks"),
        _int("first_hand", default=0),
        _text("secret_from", default=""),
        PrimaryKeyConstraint("item", "seq", name=f"{name}_pk"),
    )


@dataclass(frozen=True, slots=True)
class Testimony:
    seq: int
    told_by: tuple[str, ...]
    heard_by: tuple[str, ...]
    sensitivity: int
    secret: bool
    confidence: float
    informants: tuple[str, ...] = ()
    origin: str = c.TOLD
    at: int = 0
    between_us: bool = False
    #: un témoignage d'avant (un ancien renforcement) : la confiance, jamais la diffusion
    speaks: bool = True
    #: de première main : la personne concernée qui parle d'elle-même, ou un témoin qui l'a vu (ADR 0081)
    first_hand: bool = False
    #: d'où vient son secret (ADR 0385)
    secret_from: str = ""

    @property
    def informant(self) -> str:
        """Qui le lui a appris (``""`` : elle-même, ou personne de nommé)."""
        return ",".join(sorted(self.informants or self.told_by))


def testimony_of(row: Sequence[Any]) -> Testimony:
    """Une ligne de ``memory_testimonies`` (``TESTIMONY_COLUMNS``)."""
    r = dict(zip(TESTIMONY_COLUMNS, row, strict=True))
    return Testimony(int(r["seq"]), keys_of(r["told_by"]), keys_of(r["heard_by"]), int(r["sensitivity"]),
                     bool(r["secret"]), float(r["confidence"]), keys_of(r["informants"]), str(r["origin"]),
                     int(r["at"]), bool(r["between_us"]), bool(r["speaks"]), bool(r["first_hand"]),
                     str(r["secret_from"] or ""))


def testimony_columns(sfx: str = "") -> list[Any]:
    """Les colonnes de ``memory_testimonies`` dans l'ordre de ``TESTIMONY_COLUMNS`` (ce que lit ``testimony_of``)."""
    tt = testimonies(sfx)
    return [tt.c[n] for n in TESTIMONY_COLUMNS]


@cache
def contests(sfx: str = "") -> Table:
    name = f"{CONTESTS_TABLE}{sfx}"
    return projection_table(
        name,
        Column("item", BigInteger, nullable=False),
        Column("other", BigInteger, nullable=False),
        _int("at"),
        PrimaryKeyConstraint("item", "other", name=f"{name}_pk"),
    )


@cache
def feelings(sfx: str = "") -> Table:
    """``memory_feelings`` : chaque élément relié à ses émotions (ADR 0083) — « ce qui t'énerve » se cherche par
    l'émotion."""
    name = f"{c.FEELINGS_TABLE}{sfx}"
    return projection_table(
        name,
        Column("item", BigInteger, nullable=False),
        Column("whose", Key(WHOSE), nullable=False),
        Column("emotion", Key(EMOTION), nullable=False),
        Column("intensity", Double, nullable=False),
        PrimaryKeyConstraint("item", "whose", "emotion", name=f"{name}_pk"),
        Index(f"{name}_emotion", "whose", "emotion", "intensity"),
    )


@cache
def told(sfx: str = "") -> Table:
    """``memory_told`` : à qui elle a répété quoi (``veiled`` : seulement sans nommer personne, ADR 0091).
    ``at`` : la dernière fois qu'on le lui a montré pour parler à cette adresse (dans le doute, c'est dit : la règle
    de qui ferme) ; ``said_at`` : la dernière fois que sa réponse l'a vraiment repris (0 : jamais, ADR 0367)."""
    name = f"{c.TOLD_TABLE}{sfx}"
    return projection_table(
        name,
        Column("item", BigInteger, nullable=False),
        Column("handle", Key(HANDLE_MAX), nullable=False),
        _int("at"),
        _int("veiled", default=0),
        _int("said_at", default=0),
        PrimaryKeyConstraint("item", "handle", name=f"{name}_pk"),
    )


def said_to(store: Any, handles: Iterable[str], wanted: Iterable[int]) -> dict[int, int]:
    """Dates des récits effectifs à ces adresses. L'exposition seule reste réservée aux portes de confidentialité."""
    tt = told()
    query = (select(tt.c.item, func.max(tt.c.said_at))
             .where(tt.c.item.in_(sorted(set(wanted))), tt.c.handle.in_(sorted({handle_key(h) for h in handles})),
                    tt.c.said_at > 0).group_by(tt.c.item))
    return {int(i): int(at) for i, at in store.query_mind(query)}


@cache
def told_lines(sfx: str = "") -> Table:
    """``memory_told_lines`` : chaque énoncé qui lui montrait un récit sans nom (ADR 0092)."""
    name = f"{c.TOLD_LINES_TABLE}{sfx}"
    return projection_table(
        name,
        Column("item", BigInteger, nullable=False),
        Column("handle", Key(HANDLE_MAX), nullable=False),
        Column("utterance", BigInteger, nullable=False),
        _int("at"),
        PrimaryKeyConstraint("item", "handle", "utterance", name=f"{name}_pk"),
        Index(f"{name}_handle", "handle", "at"),
    )


@cache
def pending_tellings(sfx: str = "") -> Table:
    """Références des récits dont le canal n'a pas encore confirmé la prise en charge, sans texte."""
    name = f"{c.PENDING_TELLINGS_TABLE}{sfx}"
    return projection_table(
        name,
        Column("utterance", BigInteger, nullable=False),
        Column("item", BigInteger, nullable=False),
        Column("handle", Key(HANDLE_MAX), nullable=False),
        PrimaryKeyConstraint("utterance", "item", "handle", name=f"{name}_pk"),
        Index(f"{name}_item", "item"),
    )


@cache
def deferred(sfx: str = "") -> Table:
    """``memory_extraction_queue`` : les extractions remises à plus tard. ``source`` : d'où viennent leurs messages
    (``thread``, son fil ; ``relayed``, des messages reçus ailleurs, ADR 0224) — chaque processus ne reprend que les
    siennes."""
    name = f"{DEFERRED_TABLE}{sfx}"
    return projection_table(
        name,
        Column("key", BigInteger, primary_key=True, autoincrement=False),
        Column("source", Key(KIND), nullable=False, server_default="thread"),
        _text("messages"),
        _text("about"),
        _int("attempts"),
        _int("retry_at"),
        Column("status", Key(STATUS), nullable=False),
        _text("reason"),
        _text("detail_ref"),
        _int("since"),
        _text("aside", default="[]"),
        Index(f"{name}_due", "status", "retry_at", "key"),
    )


READING_COLUMNS = ("seq", "source", "ref", "title_ref", "excerpt_ref", "depth", "at", "asked_by")


@cache
def readings(sfx: str = "") -> Table:
    return projection_table(
        f"{READINGS_TABLE}{sfx}",
        Column("seq", BigInteger, primary_key=True, autoincrement=False),
        _text("source"),
        _text("ref"),
        _text("title_ref"),
        _text("excerpt_ref"),
        _text("depth"),
        _int("at"),
        _text("asked_by", default=""),
    )


@cache
def life(sfx: str = "") -> Table:
    """``memory_life`` : les situations et les dates durables (``payload`` : le ``LifeEvent`` en JSON) ;
    ``ordinal`` : le jour de l'année (UTC) de ``when``, pour les dates qui reviennent chaque année."""
    name = f"{c.LIFE_TABLE}{sfx}"
    return projection_table(
        name,
        Column("id", BigInteger, primary_key=True, autoincrement=False),
        _text("payload"),
        _int("when_at"),
        _int("yearly"),
        _int("ongoing"),
        _int("ended_at"),
        _int("ordinal"),
        _int("thread", default=0),
        Index(f"{name}_thread", "thread"),
        Index(f"{name}_due", "yearly", "when_at"),
        Index(f"{name}_year", "yearly", "ordinal"),
    )


__all__ = [
    "CHANGES_TABLE", "CONTESTS_TABLE", "DEFERRED_TABLE", "READINGS_TABLE", "READING_COLUMNS", "REFS_TABLE",
    "TESTIMONIES_TABLE", "TESTIMONY_COLUMNS", "ITEM_COLUMNS",
    "IN_MAX", "about", "batches", "changes", "contests", "deferred", "feelings", "fingerprint", "forgets", "handle_key", "has_table", "item_columns", "items", "life", "prefixed", "readings",
    "pending_tellings", "refs", "said_to", "searched", "testimonies", "testimony_columns", "testimony_of", "told", "told_lines",
]
