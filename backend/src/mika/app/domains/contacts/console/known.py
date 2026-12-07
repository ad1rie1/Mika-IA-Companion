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

from dataclasses import dataclass
from typing import Any

from mika.app.domains.contacts.console.directory import contact_url, port_of
from mika.app.handmade import Look
from mika.app.handmade.subjects.parts import safely
from mika.contracts import identity as identity_c
from mika.faculties.identity.inspect import known_exists
from mika.inspector.ui import UI
from mika.ports.contacts import (
    OPAQUE_KINDS,
    ORG,
    PHONE_APP,
    TOLD_NAME,
    ContactSheet,
    phone_app_values,
    subject_aliases,
)
from mika.vocab.people import PHONE_PREFIX, is_known_only, key_rank, known_label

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
    """Les clés de sa mémoire qu'une fiche tient et dont le journal garde quelque chose : ses noms racontés, ses
    expéditeurs du téléphone tels que le journal les nomme (``subject_aliases`` les y retrouve)."""
    store = ui.kernel.ports.get("store")
    found = subject_aliases(((i.kind, i.value) for i in sheet.identifiers if i.kind in OPAQUE_KINDS),
                            store.subjects if store is not None else None)
    return [k for k in found if is_known_only(k) and (k.startswith(PHONE_PREFIX) or known_exists(store, k))]


def known_of(ui: UI, sheet: ContactSheet | None) -> Known | None:
    """La personne qu'elle connaît seulement qu'une fiche montre ; ``None`` : une organisation, une fiche reliée à
    quelqu'un qui lui parle, ou qui ne tient aucune clé de sa mémoire (une fiche de Teams ou du courrier seuls)."""
    if sheet is None or sheet.kind == ORG or sheet.person:
        return None
    keys = sorted(memory_keys(ui, sheet), key=key_rank)
    if not keys:
        return None
    frame = ui.kernel.mind.frame()
    root = frame.get(identity_c.KNOWN(keys[0])) or keys[0]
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
    values = [(PHONE_APP, v) for v in phone_app_values(key)] if key.startswith(PHONE_PREFIX) else [(TOLD_NAME, key)]
    out: list[ContactSheet] = []
    for kind, value in values:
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


def phone_name(look: Look, key: str) -> str:
    """Le nom que l'annuaire donne à un expéditeur du téléphone que le registre ne nomme pas (le téléphone ne lui
    donne que son numéro) : celui de sa fiche ; vide, aucune (``PersonPart.name``)."""
    port = port_of(look)
    if port is None or not key.startswith(PHONE_PREFIX) or known_label(key):
        return ""
    for value in phone_app_values(key):
        cid = safely(lambda v=value: port.contact_of(PHONE_APP, v), "fiche d'un expéditeur")
        sheet = safely(lambda c=cid: port.sheet(c), "fiche d'un expéditeur") if cid else None
        if sheet is not None and sheet.name:
            return str(sheet.name)
    return ""


__all__ = ["ELSEWHERE", "MERGE", "Known", "dropped", "elsewhere", "home_of", "known_of", "memory_keys", "phone_name",
           "sheets_of"]
