"""Une personne qu'elle connaît seulement, vue par sa fiche de l'annuaire (ADR 0359).

Une fiche de l'annuaire de sorte personne, reliée à personne qui lui parle, qui tient au moins une clé de sa mémoire
dont le journal garde quelque chose — un nom qu'on lui a raconté (``name:…``), un expéditeur du téléphone
(``phone:…``) — est la page de cette personne : sa mémoire, son entourage, ses clés, « C'est la même personne
que… ». Sa personne du registre est la racine de sa clé la mieux rangée (``identity.KNOWN``, ``key_rank``) ; les
clés de la fiche qui mènent ailleurs se disent à part, le temps que l'annuaire suive. Quand cette racine est
quelqu'un qui lui parle alors que la fiche ne lui est pas encore reliée (la collecte n'est pas repassée), la fiche
le dit et renvoie à sa personne, sans montrer sa mémoire.

La fiche de l'identité d'une telle personne mène à sa fiche de l'annuaire (``elsewhere``) : sa vue d'ensemble, sa
mémoire, ce qui l'identifie ; la Synthèse reste servie (« Qui porte ce nom », « C'est aussi elle »).

Ce module ne lit que ce qui décide : le reste de la fiche (``subject``, ``known_fiche``, ``same``) part de ``Known``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from mika.app.domains.contacts.console.directory import contact_url, port_of
from mika.app.handmade import Look
from mika.app.handmade.person.knowledge import known
from mika.app.handmade.subjects.parts import safely
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.inspector.ui import UI
from mika.plugins.contacts.ingest import spelled
from mika.ports.contacts import (
    NAME_PREFIX,
    ORG,
    PHONE_SOURCE,
    ContactSheet,
    kept_memory_keys,
    key_identifiers,
    shown_person,
)
from mika.vocab.people import is_known_only, key_rank, known_label

T = TypeVar("T")
#: les éléments de sa mémoire relus pour retrouver comment un nom raconté s'écrit, au plus
SPELLED_READ = 5

#: l'action de la fiche que son panneau « C'est la même personne que… » remplace sur une personne qu'elle connaît
#: seulement : une fiche de Teams ou du courrier s'y réunit depuis la sienne
MERGE = "contacts.reunir"


@dataclass(frozen=True, slots=True)
class Known:
    """Ce que la fiche d'une personne qu'elle connaît seulement montre d'elle : ``keys``, les clés de sa mémoire que
    la fiche tient (la mieux rangée d'abord) ; ``root``, la personne du registre de la première ; ``talks``, c'est
    quelqu'un qui lui parle (la fiche n'est pas encore reliée) ; ``held``, toutes les clés du registre de la racine
    (``identity.KEYS`` : celles sans fiche comprises) ; ``elsewhere``, les clés de la fiche qui mènent à une autre
    racine (tenues à part, l'annuaire va suivre)."""

    sheet: ContactSheet
    keys: tuple[str, ...]
    root: str
    talks: bool
    held: tuple[str, ...]
    elsewhere: tuple[str, ...]

    @property
    def mine(self) -> tuple[str, ...]:
        """Les clés de sa mémoire qui la désignent : celles du registre de la racine (jamais une adresse)."""
        return tuple(k for k in self.held if is_known_only(k))


def memory_keys(ui: UI, sheet: ContactSheet) -> list[str]:
    """Les clés de sa mémoire qu'une fiche tient et dont le journal garde quelque chose, la mieux rangée d'abord
    (``kept_memory_keys`` : la règle de l'oubli et du panneau aussi)."""
    store = ui.kernel.ports.get("store")
    return list(kept_memory_keys(((i.kind, i.value) for i in sheet.identifiers),
                                 store.subjects if store is not None else None))


#: ce que les crochets d'un même rendu relisent chacun (l'en-tête, les comptes, la page, le panneau, la barre) : lu
#: une fois par état du noyau — sa racine change à chaque écriture —, les dernières seulement
_MEMO: dict[tuple[Any, ...], tuple[object, Any]] = {}
MEMO_SIZE = 32


def memo(ui: UI, key: tuple[Any, ...], make: Callable[[], T]) -> T:
    """``make()``, une fois par état du noyau (``Mind.frame().root``) et par ``key`` : un rendu de la fiche n'en
    calcule la personne et ce qu'elle en sait qu'une fois, pour tous ses crochets."""
    root = ui.kernel.mind.frame().root
    at = (id(root), *key)
    got = _MEMO.get(at)
    if got is not None and got[0] is root:
        return got[1]  # type: ignore[no-any-return]
    value = make()
    while len(_MEMO) >= MEMO_SIZE:
        _MEMO.pop(next(iter(_MEMO)))
    _MEMO[at] = (root, value)
    return value


def known_of(ui: UI, sheet: ContactSheet | None) -> Known | None:
    """La personne qu'elle connaît seulement qu'une fiche montre (``shown_person``, la règle de l'oubli et du renvoi
    aussi) ; ``None`` : une organisation, une fiche reliée à quelqu'un qui lui parle, ou qui ne tient aucune clé de sa
    mémoire dont le journal garde quelque chose (une fiche de Teams ou du courrier seuls). Une fois par rendu."""
    if sheet is None or sheet.kind == ORG or sheet.person:
        return None
    ids = tuple((i.kind, i.value) for i in sheet.identifiers)
    return memo(ui, ("known", sheet.id, sheet.name, ids), lambda: _known(ui, sheet, ids))


def _known(ui: UI, sheet: ContactSheet, ids: tuple[tuple[str, str], ...]) -> Known | None:
    store = ui.kernel.ports.get("store")
    frame = ui.kernel.mind.frame()
    keys, root = shown_person(ids, store.subjects if store is not None else None,
                              lambda k: frame.get(identity_c.KNOWN(k)))
    if not keys:
        return None
    held = tuple(frame.get(identity_c.KEYS(root)) or (root,))
    elsewhere = tuple(k for k in keys if (frame.get(identity_c.KNOWN(k)) or k) != root)
    return Known(sheet, tuple(keys), root, not is_known_only(root), held, elsewhere)


def dropped(ui: UI, sheet: ContactSheet | None) -> tuple[str, ...]:
    """Ce que la barre de titre d'une fiche perd : « Réunir avec… » sur une personne qu'elle connaît seulement, que
    « C'est la même personne que… » dit (ADR 0359)."""
    known = known_of(ui, sheet)
    return (MERGE,) if known is not None and not known.talks else ()


def sheets_of(port: Any, key: str) -> list[ContactSheet]:
    """Les fiches de l'annuaire qui tiennent cette clé de sa mémoire (un nom raconté, ou un expéditeur du téléphone
    sous chacune de ses applis)."""
    if port is None:
        return []
    out: list[ContactSheet] = []
    for kind, value in key_identifiers(key):
        cid = safely(lambda k=kind, v=value: port.contact_of(k, v), "fiche d'une clé")
        sheet = safely(lambda c=cid: port.sheet(c), "fiche d'une clé") if cid else None
        if sheet is not None and all(sheet.id != x.id for x in out):
            out.append(sheet)
    return out


def home_of(ui: UI, root: str) -> ContactSheet | None:
    """La fiche de l'annuaire qui est la page de cette personne qu'elle connaît seulement : celle qui tient sa racine
    d'abord, puis ses autres clés dans l'ordre où elles deviennent la sienne — jamais une fiche reliée à quelqu'un
    qui lui parle, ni une fiche dont la mémoire mène ailleurs. ``None`` : aucune fiche ne la tient."""
    if not is_known_only(root):
        return None
    frame = ui.kernel.mind.frame()
    keys = [k for k in (frame.get(identity_c.KEYS(root)) or (root,)) if is_known_only(k)]
    port = ui.kernel.ports.get("contacts")
    for key in sorted(keys, key=lambda k: (k != root, key_rank(k))):
        for sheet in sheets_of(port, key):
            known = known_of(ui, sheet)
            if known is not None and not known.talks and known.root == root:
                return sheet
    return None


#: les onglets de la fiche d'une personne que sa fiche de l'annuaire dit mieux, et l'onglet où ils mènent : sa vue
#: d'ensemble, sa mémoire, ce qui l'identifie ; la Synthèse et ses autres onglets restent servis
ELSEWHERE = {"": "", "ensemble": "", "memoire": "savoir", "adresses": "identifiants"}


def elsewhere(ui: UI, key: str, tab: str) -> str | None:
    """La fiche d'une personne qu'elle connaît seulement mène à sa fiche de l'annuaire, qui est sa page (ADR 0359,
    ``PersonPart.elsewhere``) ; ``None`` : quelqu'un qui lui parle, un onglet qu'elle garde, ou aucune fiche ne la
    tient (un nom confié en secret)."""
    if tab not in ELSEWHERE or not is_known_only(key):
        return None
    root = ui.kernel.mind.frame().get(identity_c.KNOWN(key)) or key
    sheet = home_of(ui, root)
    return contact_url(sheet.id, ELSEWHERE[tab]) if sheet is not None else None


def key_name(look: Look, key: str) -> str:
    """Le nom que l'annuaire donne à une personne qu'elle connaît seulement, désignée par une de ses clés
    (``PersonPart.name``, ADR 0359) : celui de sa fiche de l'annuaire (``home_of``) ; sans fiche, un nom raconté tel
    qu'un élément de sa mémoire l'écrit (le registre n'en a que la forme repliée), un expéditeur du téléphone tel que
    le téléphone l'écrit, sinon le nom de la fiche qui le tient. Vide : il n'en sait rien. Une fois par rendu."""
    root = look.frame.get(identity_c.KNOWN(key)) or key
    if not is_known_only(key) or not is_known_only(root):
        return ""
    return memo(look.ui, ("name", key), lambda: _key_name(look, key, root))


def _key_name(look: Look, key: str, root: str) -> str:
    home = home_of(look.ui, root)
    if home is not None and home.name:
        return str(home.name)
    if key.startswith(NAME_PREFIX):
        v = memory_c.KNOWLEDGE
        found = known(look, (memory_c.concerning(v, [key]),), SPELLED_READ)
        return next((got for k in found if (got := spelled(key, str(k.text or "")))), "")
    if known_label(key):
        return known_label(key)
    port = port_of(look)
    for kind, value in key_identifiers(key) if port is not None else ():
        cid = safely(lambda k=kind, v=value: port.contact_of(k, v), "fiche d'un expéditeur")
        sheet = safely(lambda c=cid: port.sheet(c), "fiche d'un expéditeur") if cid else None
        if sheet is not None and sheet.name:
            return str(sheet.name)
    return ""


def owners_of(look: Look, key: str) -> frozenset[str]:
    """Les personnes dont le téléphone a montré cet expéditeur (``PersonPart.showed`` : les vues de l'annuaire sous
    ses identifiants) ; vide : l'annuaire n'en sait rien. Une fois par rendu."""
    def make() -> frozenset[str]:
        port = port_of(look)
        found: set[str] = set()
        for kind, value in key_identifiers(key) if port is not None else ():
            cid = safely(lambda k=kind, v=value: port.contact_of(k, v), "fiche d'un expéditeur")
            sheet = safely(lambda c=cid: port.sheet(c), "fiche d'un expéditeur") if cid else None
            for i in sheet.identifiers if sheet is not None else ():
                if (i.kind, i.value) == (kind, value):
                    found |= {x.account for x in i.sightings if x.source == PHONE_SOURCE and x.account}
        return frozenset(found)
    return memo(look.ui, ("owners", key), make)


__all__ = ["ELSEWHERE", "MERGE", "Known", "dropped", "elsewhere", "home_of", "key_name", "known_of", "memo",
           "memory_keys", "owners_of", "sheets_of"]
