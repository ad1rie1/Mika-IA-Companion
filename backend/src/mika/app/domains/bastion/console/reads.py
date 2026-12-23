"""Ce que lisent les pages des serveurs (ADR 0331–0334, lot C2) : Outils › Serveurs (``tabs.py``), la fiche d'une machine
(``machine.py``), celle d'une session et son écran (``session.py``), l'onglet « Serveurs » de la fiche d'une personne
(``person.py``) et la file « À valider » (``queue.py``).

Tout se lit dans la base du bastion (le port ``bastion``) et dans la tranche du plugin (ses demandes) : une commande et
un écran y sont rangés masqués ; un compte se dit par son identifiant et par le nom de son entrée du coffre, jamais une
valeur (ADR 0334). Ce module met en forme ce que les gabarits dessinent : une personne (son avatar à sa couleur), une
machine (son carré, son adresse), le niveau de Mika (``sv-lv``), une date courte, un geste d'opérateur (son formulaire,
sa question).
"""

from __future__ import annotations

import ipaddress
import json
import secrets
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import urlencode

from mika.contracts import runtime as rt
from mika.inspector.pages.subjects import subject_url
from mika.inspector.ui import PREFIX, UI
from mika.plugins.bastion import BastionState, Request
from mika.plugins.bastion.inspect import (
    KIND,
    LEVEL_MEANS,
    LEVEL_SAID,
    SESSION_KIND,
    machine_key,
    name_of,
    names_in,
    route_said,
    short_name,
    state_of,
    store_of,
    viewer,
)
from mika.plugins.bastion.rights import table_of
from mika.ports.bastion import FORGOTTEN, HER, Machine, Session
from mika.vocab.rights import rights_of

#: la destination et ses onglets
HOME = f"{PREFIX}/serveurs"
RIGHTS = f"{PREFIX}/reglages/droits"
APPROVALS = f"{PREFIX}/approbations/en_attente"
#: les gestes d'un opérateur (``plugins/bastion/inspect.py``), postés à leur page d'action
CLOSE, CUT, WITHDRAW, UNSHARE, OPEN_LOCAL, CLOSE_LOCAL = (
    f"{PREFIX}/action/bastion.{a}" for a in ("fermer_session", "couper_mika", "retirer_validation", "retirer_partage",
                                             "ouvrir_reseau_local", "fermer_reseau_local"))
#: le champ d'un geste qui porte sur un objet (une session : son numéro) — l'action le lit comme son sujet
SUBJECT = "_sujet"
WEEKDAYS = ("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim.")
MONTHS = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")
#: les couleurs d'avatar (``serveurs.css`` : ``c0`` à ``c3``), tirées de la clé de la personne
COLORS = 4
MINUTE_US, DAY_US = 60_000_000, 86_400_000_000


def _num(d: date) -> str:
    return "1er" if d.day == 1 else str(d.day)


@dataclass(slots=True)
class Read:
    """Ce qu'une page lit : la console, l'instant, la base, la tranche du plugin, le registre des sessions ouvertes, son
    nom à elle."""

    ui: UI
    frame: Any
    store: Any
    state: BastionState | None
    held: Any
    her: str = ""

    @property
    def now(self) -> int:
        return int(self.frame.now)

    @property
    def me(self) -> str:
        """La personne qui regarde (sa clé)."""
        return viewer(self.frame)

    # ── les personnes ──
    def name(self, person: str) -> str:
        return name_of(self.frame, person, self.her)

    def short(self, person: str) -> str:
        return short_name(self.frame, person, self.her)

    def whose(self, person: str) -> str:
        """« toi », ou son prénom (elle : son nom)."""
        return "toi" if person and person == self.me else self.short(person)

    def pav(self, person: str) -> dict[str, str]:
        """L'avatar d'une personne : son initiale et sa couleur ; elle en rose, une personne oubliée en pointillé."""
        if person == HER:
            return {"initial": (self.her[:1] or "M").upper(), "cls": "p-mika"}
        if person == FORGOTTEN or not person:
            return {"initial": "?", "cls": "p-oubli"}
        return {"initial": (self.short(person)[:1] or "?").upper(), "cls": f"c{sum(map(ord, person)) % COLORS}"}

    def who(self, person: str) -> dict[str, str]:
        """Une personne dans une ligne : son avatar, « toi » ou son prénom, sa fiche."""
        href = "" if person in (HER, FORGOTTEN, "") else subject_url("person", person, "serveurs")
        return {**self.pav(person), "text": self.whose(person), "href": href}

    # ── les machines ──
    def machine(self, m: Machine) -> dict[str, Any]:
        """Une machine : son nom, sa clé, sa fiche, ce à quoi elle sert, ses étiquettes, son adresse, à qui."""
        return {"id": m.id, "name": m.name, "key": m.key, "href": subject_url(KIND, machine_key(m)),
                "purpose": m.purpose, "tags": list(m.tags), "host": f"{m.host}:{m.port}", "local": is_local(m.host),
                "owner": self.who(m.owner), "mine": m.owner == self.me, "local_open": m.local_open}

    def machine_href(self, m: Machine, tab: str = "") -> str:
        return subject_url(KIND, machine_key(m), tab)

    def names(self) -> dict[Any, str]:
        """Le nom de chaque machine (par son numéro) et de chaque relais (par sa route)."""
        return names_in(self.store)

    def level(self, m: Machine) -> dict[str, Any]:
        """Ce que Mika peut faire d'une machine : son niveau, et si son tableau a des lignes au-dessus."""
        table = table_of(rights_of(self.frame.env), m)
        lines = len(table.lines)
        title = LEVEL_MEANS.get(m.level, "")
        if lines:
            title += (f" Son tableau a {lines} ligne{'s' if lines > 1 else ''} au-dessus : selon qui et par où, elle "
                      "peut faire autre chose.")
        return {"key": m.level, "text": LEVEL_SAID.get(m.level, m.level), "lines": lines, "title": title}

    def level_of(self, lv: str) -> dict[str, Any]:
        return {"key": lv, "text": LEVEL_SAID.get(lv, lv), "lines": 0, "title": LEVEL_MEANS.get(lv, "")}

    def rights_href(self, m: Machine) -> str:
        return f"{RIGHTS}?" + urlencode({"detail": f"serveurs:machine:{m.id}", "regler": "1"}) + "#t-serveurs"

    # ── les sessions ──
    def session_href(self, s: Session) -> str:
        return subject_url(SESSION_KIND, str(s.id))

    def route(self, route: str, names: dict[Any, str] | None = None) -> str:
        return route_said(route, names if names is not None else self.names())

    def account(self, s: Session) -> str:
        """Le compte d'une session : son identifiant, et le nom de son entrée du coffre — jamais une valeur."""
        a = self.store.account(s.account) if s.account else None
        vault = self.ui.kernel.ports.get("vault")
        entry = vault.entry(a.entry) if a is not None and a.entry and vault is not None else None
        return f"{s.user} · « {entry.name} »" if entry is not None else s.user or "—"

    def duration(self, s: Session) -> str:
        end = s.ended or self.now
        return span(end - s.started)

    def requests_on(self, session: int) -> list[tuple[Request, str]]:
        """Ses demandes qui attendent sur une session ouverte (son canal à côté du shell), et leur commande."""
        if self.state is None:
            return []
        out = []
        for q in self.state.requests.values():
            if q.status != rt.WAITING or not q.approval:
                continue
            try:
                args = json.loads(q.args_json or "{}")
            except ValueError:
                continue
            if int(args.get("via_session") or 0) == session:
                out.append((q, str(args.get("command") or "")))
        return sorted(out, key=lambda x: x[0].at)

    def approval_href(self, proposal: int) -> str:
        return f"{APPROVALS}?" + urlencode({"demande": str(proposal)})

    # ── les dates, courtes ──
    def hm(self, at: int) -> str:
        return self.frame.local(at).strftime("%H:%M") if at else "—"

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
        """« il y a 3 min », « il y a 2 h », « il y a 4 jours »."""
        if not at:
            return "—"
        gone = max(0, self.now - at)
        if gone < MINUTE_US:
            return "à l'instant"
        if gone < 60 * MINUTE_US:
            return f"il y a {gone // MINUTE_US} min"
        if gone < DAY_US:
            return f"il y a {gone // (60 * MINUTE_US)} h"
        days = gone // DAY_US
        return f"il y a {days} jour{'s' if days > 1 else ''}"


def span(us: int) -> str:
    """Une durée, courte : « 0,1 s », « 42 s », « 9 min », « 2 h 05 »."""
    s = max(0, us) / 1_000_000
    if s < 10:
        return f"{s:.1f} s".replace(".", ",")
    if s < 60:
        return f"{int(s)} s"
    minutes = int(s // 60)
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h {minutes % 60:02d}"


def is_local(host: str) -> bool:
    """Une adresse privée ou locale, écrite en chiffres (un nom ne se résout pas ici)."""
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return host in ("localhost",) or host.endswith(".local")
    return ip.is_private or ip.is_loopback or ip.is_link_local


def read(ui: UI) -> Read:
    """Ce que la page lit : la base, la tranche du plugin, le registre des sessions ouvertes."""
    frame = ui.kernel.mind.frame()
    ports = ui.kernel.ports
    return Read(ui, frame, store_of(ports), state_of(frame), ports.get("bastion_sessions"), ui.her_name())


def gesture(url: str, field_name: str, value: int, back: str, csrf: str, ask: str, label: str = "Retirer"
            ) -> dict[str, Any]:
    """Un geste d'opérateur sur une ligne (fermer une session, couper Mika, retirer un partage…) : son formulaire, sa
    question."""
    return {"url": url, "field": field_name, "value": value, "back": back, "csrf": csrf, "ask": ask,
            "label": label, "nonce": secrets.token_urlsafe(12)}


__all__ = ["APPROVALS", "CLOSE", "CLOSE_LOCAL", "CUT", "HOME", "OPEN_LOCAL", "RIGHTS", "SUBJECT", "UNSHARE", "WITHDRAW", "Read",
           "gesture", "is_local", "read", "span"]
