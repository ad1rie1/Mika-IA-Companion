"""Ce que lisent les pages « Coffres » de la console (ADR 0329, lot D) : Outils › Coffres (``tabs.py``), la fiche d'une
entrée (``subject.py``), l'onglet « Coffre » de la fiche d'une personne (``person.py``) et la file « À valider »
(``queue.py``).

Tout se lit par les fonctions de la console du plugin (``plugins/vault/inspect.py``), sur le port du coffre : rien de
ce qu'il rend ne porte une valeur scellée. Ce module ne lit pas non plus l'identifiant de connexion ni la valeur d'un
champ en plus, même en clair : la console n'en montre que le nom (ADR 0329). Il met en forme ce que les gabarits
dessinent : une entrée (son carré, sa couleur, sa sorte), un niveau de Mika (``cf-lv``), une date courte, un geste
d'opérateur (son formulaire, sa question).
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from urllib.parse import urlencode

from mika.contracts.vault import category_resource, entry_resource
from mika.inspector.pages.subjects import subject_url
from mika.inspector.ui import PREFIX, UI
from mika.plugins.vault import VaultState
from mika.plugins.vault.inspect import (
    HEALTH_SAID,
    KIND,
    LEVEL_MEANS,
    LEVEL_SAID,
    Vault,
    entry_key,
    initials,
    level_of,
    name_of,
    resource_key,
    short_name,
    state_of,
    store_of,
    vaults,
    viewer,
)
from mika.ports.vault import KIND_WORDS, Category, Entry
from mika.vocab.access import SELF

#: les gestes d'un opérateur (``plugins/vault/inspect.py``), postés à leur page d'action
UNLINK, UNSHARE, DROP_CARD = (f"{PREFIX}/action/vault.{a}" for a in ("retirer_app", "retirer_partage", "retirer_carte"))
#: la file « À valider », une demande ouverte
APPROVALS = f"{PREFIX}/approbations/en_attente"
#: la destination et ses onglets
HOME = f"{PREFIX}/{'coffres'}"
RIGHTS = f"{PREFIX}/reglages/droits"
WEEKDAYS = ("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim.")
MONTHS = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")
#: les couleurs qu'une catégorie peut prendre (celles du client web) ; une autre se dit en ardoise
COLORS = ("indigo", "bleu", "sarcelle", "vert", "ambre", "orange", "violet", "ardoise")


@dataclass(slots=True)
class Read:
    """Ce qu'une page du coffre lit, une fois par rendu."""

    ui: UI
    frame: Any
    store: Any
    state: VaultState | None
    every: list[Vault] = field(default_factory=list)
    her: str = ""

    @property
    def now(self) -> int:
        return int(self.frame.now)

    @property
    def me(self) -> str:
        """La personne qui regarde (sa clé)."""
        return viewer(self.frame)

    def vault(self, owner: str) -> Vault | None:
        return next((v for v in self.every if v.owner == owner), None)

    def vault_of_entry(self, e: Entry) -> Vault | None:
        return self.vault(e.owner)

    def name(self, person: str) -> str:
        return self.her if person == SELF else name_of(self.frame, person)

    def short(self, person: str) -> str:
        return self.her if person == SELF else short_name(self.frame, person)

    def whose(self, person: str) -> str:
        """« toi », ou son prénom."""
        return "toi" if person and person == self.me else self.short(person)

    def of_whom(self, person: str) -> str:
        """« de toi », « de Léa »."""
        return "de toi" if person and person == self.me else f"de {self.short(person)}"

    def to_whom(self, person: str) -> str:
        """« à toi », « à Léa »."""
        return "à toi" if person and person == self.me else f"à {self.short(person)}"

    def person_href(self, person: str, tab: str = "coffre") -> str:
        return subject_url("person", person, tab)

    def entry_href(self, e: Entry, tab: str = "") -> str:
        return subject_url(KIND, entry_key(e), tab)

    def category(self, e: Entry) -> Category | None:
        v = self.vault_of_entry(e)
        return v.category(e.category) if v is not None else (self.store.category(e.category) if e.category else None)

    # ── les dates, courtes ──
    def stamp(self, at: int) -> str:
        """« aujourd'hui 14:20 », « hier 06:00 », « sam. 28 nov. 21:14 », « 14 mars 2025 »."""
        if not at:
            return "—"
        local, today = self.frame.local(at), self.frame.local(self.now).date()
        days = (today - local.date()).days
        hm = local.strftime("%H:%M")
        if days == 0:
            return f"aujourd'hui {hm}"
        if days == 1:
            return f"hier {hm}"
        if days == -1:
            return f"demain {hm}"
        if 0 < days < 300:
            return f"{WEEKDAYS[local.weekday()]} {_num(local.date())} {MONTHS[local.month - 1]} {hm}"
        return self.day(at)

    def day(self, at: int) -> str:
        """« 20 nov. » cette année, « 14 mars 2025 » sinon."""
        if not at:
            return "—"
        d, today = self.frame.local(at).date(), self.frame.local(self.now).date()
        year = f" {d.year}" if d.year != today.year else ""
        return f"{_num(d)} {MONTHS[d.month - 1]}{year}"

    def ago(self, at: int) -> str:
        """« il y a 3 semaines », « il y a 8 mois », « il y a 1 an »."""
        days = max(0, (self.now - at) // 86_400_000_000) if at else 0
        if days < 1:
            return "aujourd'hui"
        if days < 14:
            return f"il y a {days} jour{'s' if days > 1 else ''}"
        if days < 60:
            return f"il y a {days // 7} semaines"
        if days < 365:
            return f"il y a {days // 30} mois"
        years = days // 365
        return f"il y a {years} an{'s' if years > 1 else ''}"

    # ── ce que les gabarits dessinent ──
    def entry(self, e: Entry) -> dict[str, Any]:
        """Une entrée : son nom, son carré (ses deux lettres, la couleur de sa catégorie), sa sorte, sa fiche."""
        cat = self.category(e)
        return {"name": e.name, "initials": initials(e.name), "color": color(cat), "href": self.entry_href(e),
                "kind": KIND_WORDS.get(e.kind, e.kind) + (" · 2FA" if e.has_totp else ""), "key": e.key,
                "owner": self.whose(e.owner), "of": self.of_whom(e.owner)}

    def level(self, e: Entry) -> dict[str, Any]:
        """Ce que Mika fait d'une entrée : son niveau, réglé à part ou non (et ce que dit sa catégorie)."""
        cat = self.category(e)
        lv = level_of(e, cat)
        own = e.level is not None
        title = LEVEL_MEANS.get(lv, "")
        if own and cat is not None:
            title += f" Réglée à part ; sa catégorie dit « {LEVEL_SAID.get(cat.level, cat.level)} »."
        return {"key": lv, "text": LEVEL_SAID.get(lv, lv), "own": own, "title": title}

    def level_of(self, lv: str) -> dict[str, Any]:
        return {"key": lv, "text": LEVEL_SAID.get(lv, lv), "own": False, "title": LEVEL_MEANS.get(lv, "")}

    def health(self, e: Entry) -> list[tuple[str, str]]:
        v = self.vault_of_entry(e)
        return [HEALTH_SAID.get(k, (k, "")) for k in (v.health.get(e.id, ()) if v is not None else ())]

    def cat(self, c: Category | None) -> dict[str, str]:
        return {"name": c.name if c is not None else "hors catégorie", "color": color(c)}

    def rights_href(self, e: Entry | None = None, c: Category | None = None) -> str:
        """Le tableau d'une catégorie ou d'une entrée, à régler dans Réglages › Droits."""
        resource = entry_resource(e.id) if e is not None else category_resource(c.id) if c is not None else ""
        return f"{RIGHTS}?" + urlencode({"detail": resource_key(resource), "regler": "1"}) + "#t-coffre"

    def approval_href(self, proposal: int) -> str:
        return f"{APPROVALS}?" + urlencode({"demande": str(proposal)})


def color(c: Category | None) -> str:
    return c.color if c is not None and c.color in COLORS else "ardoise"


def _num(d: date) -> str:
    return "1er" if d.day == 1 else str(d.day)


def read(ui: UI, *, health: bool = True) -> Read:
    """Ce que la page lit : le magasin, la tranche du plugin, chaque coffre (sa santé : ``health``)."""
    frame = ui.kernel.mind.frame()
    store = store_of(ui.kernel.ports)
    return Read(ui, frame, store, state_of(frame), vaults(store, health=health) if store is not None else [],
                ui.her_name())


def gesture(url: str, field_name: str, value: int, back: str, csrf: str, ask: str, label: str = "Retirer"
            ) -> dict[str, Any]:
    """Un geste d'opérateur sur une ligne (retirer une app, un partage, une carte) : son formulaire, sa question."""
    return {"url": url, "field": field_name, "value": value, "back": back, "csrf": csrf, "ask": ask,
            "label": label, "nonce": secrets.token_urlsafe(12)}


__all__ = ["APPROVALS", "DROP_CARD", "HOME", "UNLINK", "UNSHARE", "Read", "color", "gesture", "read"]
