"""Contrat du coffre (ADR 0329) : ce que les autres en lisent — son tableau de droits, ses capacités, ses événements
publics, les notes de ses paroles, et de quoi demander pour une app un accord sur une entrée.

- **Le tableau de droits d'une ressource du coffre** (une entrée, une catégorie) : son type de ligne (``VaultRule``,
  dans le cadre commun de ``vocab.access`` : qui, par où, quand) et ce qu'elle accorde — le niveau de Mika, le même jeu
  que le port (``ports/vault.py::LEVELS`` : invisible, elle le connaît, sur ton accord, seule). Le niveau qu'on règle
  sur une catégorie ou une entrée est la ligne par défaut de son tableau ; les règles fines (« seulement en
  tête-à-tête ») en sont les lignes, et les plafonds du moteur valent par-dessus. Les tableaux réglés se rangent sous
  sa sorte (``RIGHTS_SORT``, ``Rights.sort``), par ressource (``entry_resource``, ``category_resource``) ; leur calcul
  est dans son plugin (``plugins/vault/rights.py``, ADR 0316).
- **Ses capacités** (ce qui sort après le commit, sur accord s'il le faut) : faire passer une entrée (``PASS`` : une
  carte du chat), en ranger une dont le serveur tire la valeur (``STORE``), en renouveler une, le serveur tirant sa
  valeur neuve (``ROTATE`` : l'ancienne va à ses versions), accepter une app sur une entrée (``LINK``), un usage d'une
  entrée réglée « Sur ton accord » (``USE``). Aucune n'emporte une valeur : leurs arguments nomment une entrée, une
  personne, une app, un hôte, une recette.
- **Ses événements publics**, sans aucune valeur : une carte passée (``PASSED`` : le nom de l'entrée en contenu,
  l'oubli l'atteint), une entrée rangée par elle (``STORED``). Où en est une demande (``REQUEST``) : un fait, que la
  Forge lit pour savoir si l'app peut continuer.
- **Les notes d'une parole** (``contracts.entry.MessageNote.kind``, ``ToolResult.attach``) : ``vault`` (une entrée
  passée) et ``vault_code`` (le code 2FA du moment), sous la référence ``<sorte>:<proposition>`` ; leur ``ref`` est la
  carte, que l'API par personne ouvre (``GET /api/moi/coffre/cartes/<ref>``).
- **Demander pour une app** (lot C, la Forge) : ``link_request`` et ``use_request`` rendent l'effet proposé qu'on
  écrit au journal au nom du runtime ; la carte va au propriétaire de l'entrée (``decider_of``), et sa décision se lit
  par ``REQUEST``.
"""

from __future__ import annotations

import json
import re
from typing import Annotated, Any

from mika.contracts import identity as identity_c
from mika.contracts import presence as presence_c
from mika.contracts import runtime as rt
from mika.kernel.events import Content, Draft, Payload, event_type
from mika.kernel.facts import FactFamily
from mika.kernel.forms import Knob
from mika.ports.vault import ALONE, ASK, INVISIBLE, KNOWS, LEVEL_RANK, LEVEL_WORDS, LEVELS, Level
from mika.vocab.access import Rule
from mika.vocab.ownership import best_handle
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity

OWNER = "vault"
#: sa famille d'outils
BUNDLE = "vault"

#: la sorte de ses tableaux de droits (ADR 0316) : celle sous laquelle ses réglages rendent le tableau réglé de chaque
#: ressource du coffre (``Rights.sort``) — la même chaîne que son sous-onglet de Réglages › Droits
RIGHTS_SORT = "coffres"
#: les ressources de ses tableaux : une entrée, une catégorie (par leur numéro dans la base)
ENTRY_PREFIX, CATEGORY_PREFIX = "entree:", "categorie:"


class VaultRule(Rule):
    """Une ligne du tableau d'une ressource du coffre, dans le cadre commun (qui, par où, quand) : ce que Mika peut en
    faire (``LEVELS``)."""

    level: Annotated[Level, Knob(label="Ce qu'elle en fait", choices=LEVELS, advanced=False)] = INVISIBLE


#: une ligne fermée (la ligne par défaut : elle ignore que la ressource existe)
CLOSED_VAULT = VaultRule()


def entry_resource(entry: int) -> str:
    """La clé du tableau d'une entrée : ``entree:<id>``."""
    return f"{ENTRY_PREFIX}{int(entry)}"


def category_resource(category: int) -> str:
    """La clé du tableau d'une catégorie : ``categorie:<id>``."""
    return f"{CATEGORY_PREFIX}{int(category)}"


def resource_of(key: str) -> tuple[str, int] | None:
    """(``entree`` ou ``categorie``, son numéro) d'une clé de tableau ; ``None`` si ce n'en est pas une."""
    for prefix in (ENTRY_PREFIX, CATEGORY_PREFIX):
        tail = key[len(prefix):] if key.startswith(prefix) else ""
        if tail.isdigit() and int(tail) > 0:
            return prefix[:-1], int(tail)
    return None


# ── ses capacités ───────────────────────────────────────────────────────────

#: faire passer une entrée (une carte du chat : son nom, et ce que l'API sert à la session de qui l'ouvre) ; ranger
#: une entrée dont le serveur tire la valeur ; en renouveler une ; accepter une app sur une entrée ; un usage sur accord
PASS, STORE, ROTATE = f"{OWNER}.pass", f"{OWNER}.store", f"{OWNER}.rotate"
LINK, USE = f"{OWNER}.link", f"{OWNER}.use"
CAPABILITIES = (PASS, STORE, ROTATE, LINK, USE)
#: ce qui fait l'empreinte qu'on accepte, par capacité (avec qui décide : ``rt.call_digest``)
PINNED = {
    PASS: ("entry", "person", "code"),
    STORE: ("name", "owner", "kind", "sites", "login", "category", "recipe"),
    ROTATE: ("entry", "owner", "recipe"),
    LINK: ("entry", "app"),
    USE: ("entry", "app", "host", "what"),
}
#: ce qu'on lit au plus d'un nom d'app, d'un hôte, de ce qui partira
APP_MAX, HOST_MAX, WHAT_MAX = 120, 253, 600


# ── ses événements publics ──────────────────────────────────────────────────


class Passed(Payload):
    """Une entrée passée par une carte du chat (``PASS``, ou en rangeant ou renouvelant une entrée : ``STORE``,
    ``ROTATE``) : la carte (son
    numéro dans la base), l'entrée, son propriétaire, à qui (``person``, sa clé ; ``handle`` : son adresse quand elle
    était en face), jusqu'à quand ; ``code`` : le code 2FA du moment, pas l'entrée ; ``granted`` : une carte à usage
    limité, donnée sur l'accord du propriétaire à qui ne l'avait pas ; ``name`` : le nom de l'entrée (un contenu :
    l'oubli l'atteint). Aucune valeur."""

    proposal: int
    card: int
    entry: int
    owner: str
    person: str
    handle: str = ""
    expires: int
    code: bool = False
    granted: bool = False
    name: Content


class Stored(Payload):
    """Une entrée rangée par elle (``STORE``) dans le coffre de son propriétaire : son numéro, sa clé pour le code, son
    nom (un contenu). La valeur, tirée par le serveur, n'est nulle part ici."""

    proposal: int
    entry: int
    owner: str
    key: str
    name: Content


PASSED = event_type("vault.passed", OWNER, Passed, public=True, content=("name",),
                    subjects=("owner", "person", "handle"))
STORED = event_type("vault.stored", OWNER, Stored, public=True, content=("name",), subjects=("owner",))
ALL = (PASSED, STORED)

#: Où en est une demande du coffre (sa proposition) : ``runtime.WAITING``, ``APPROVED``, ``REFUSED``, ``EXPIRED``,
#: ``ANSWERED`` (faite), ``FAILED`` ; « » : inconnue. Ce que la Forge lit pour savoir si l'app peut continuer.
REQUEST = FactFamily("vault.request", arg=int, type=str, doc="où en est une demande du coffre")

#: L'initiative due quand le propriétaire accepte qu'elle fasse passer une entrée à quelqu'un qui ne l'avait pas
#: (une carte de 24 h, ou un partage durable) : elle écrit elle-même à cette personne, et sa parole emporte la carte
#: (la note ``vault``) — sa décision du 2026-12-02. Dû comme un service qui a rendu après un accord
#: (``agency.OWED``) ; une carte échue avant qu'elle ait parlé, l'initiative tombe.
CARD_REASON = "vault_card"
#: Une entrée passée sur accord (sa référence : la proposition) qu'elle n'a pas encore dite à qui la reçoit, et qui
#: vaut encore : la garde de cette initiative.
UNTOLD = FactFamily("vault.untold", arg=int, type=bool, doc="une entrée passée sur accord, pas encore dite")


# ── les notes d'une parole ──────────────────────────────────────────────────

#: une entrée passée ; le code 2FA du moment (``MessageNote.kind``)
NOTE_PASS, NOTE_CODE = "vault", "vault_code"
NOTE_KINDS = (NOTE_PASS, NOTE_CODE)
_NOTE = re.compile(rf"^({NOTE_PASS}|{NOTE_CODE}):(\d{{1,18}})$")


def note_ref(kind: str, proposal: int) -> str:
    """La référence qu'un message emporte (``ToolResult.attach``) : ``vault:<proposition>``."""
    return f"{kind}:{int(proposal)}"


def note_of(ref: str) -> tuple[str, int] | None:
    """(sorte, proposition) d'une référence de note ; ``None`` si ce n'en est pas une du coffre."""
    got = _NOTE.fullmatch(ref or "")
    return (got.group(1), int(got.group(2))) if got else None


def card_ref(card: int, entry: int) -> str:
    """Ce qu'une note ouvre (``MessageNote.ref``, ``GET /api/moi/coffre/cartes/<ref>``) : ``c<n>``, la carte n (à son
    seul destinataire, tant qu'elle vaut) ; sans carte, ``e<n>``, l'entrée n (à qui l'a : son propriétaire, un
    partage)."""
    return f"c{int(card)}" if card else f"e{int(entry)}"


# ── demander pour une app (lot C) ───────────────────────────────────────────


def decider_of(frame: Any, owner: str) -> str:
    """L'adresse où son propriétaire (sa clé) décide dans son chat : une de ses adresses présente, sinon une où l'on
    peut lui écrire ; vide : nulle part (la console décide). Qui l'appelle lit ``identity.HANDLES``,
    ``identity.REACHABLE`` et ``presence.PRESENT``."""
    if not owner:
        return ""
    return best_handle(list(frame.get(identity_c.HANDLES(owner)) or (owner,)), set(frame.get(presence_c.PRESENT)),
                       set(frame.get(identity_c.REACHABLE(owner))))


def _request(capability: str, args: dict[str, Any], summary: str, *, decider: str, expires: int,
             context: str) -> Draft[rt.EffectProposed]:
    payload = {**args, "approval": "conversation" if decider else "operateur", rt.EXPIRES: int(expires)}
    if decider:
        payload[rt.DECIDER] = decider
    payload["_apercu"] = rt.call_digest(payload, PINNED[capability])
    return rt.EFFECT_PROPOSED.draft(
        capability=capability, owner=OWNER, args_json=json.dumps(payload, ensure_ascii=False, sort_keys=True),
        summary=Content.of(summary[:400], level=int(Sensitivity.PERSONAL)), approval=True, context=context,
        about=(decider,) if decider else ())


def link_request(*, entry: int, owner: str, name: str, app: str, title: str, decider: str,
                 expires: int) -> Draft[rt.EffectProposed]:
    """L'effet proposé quand une app (``app`` : son nom ; ``title`` : ce qu'elle s'appelle) demande pour la première
    fois une entrée (``name`` : son nom) : la carte « L'app … demande à se servir de … », chez son propriétaire
    (``decider`` : son adresse dans son chat, vide : la console), jusqu'à ``expires`` (µs). Accepté, l'app figure sur
    l'entrée (« Qui s'en sert ») ; refusé, l'app reçoit « introuvable ». À écrire au nom du runtime."""
    summary = phrase("vault.cards.link.title", app=title[:APP_MAX], name=name[:200])
    return _request(LINK, {"entry": int(entry), "owner": owner, "app": app[:APP_MAX], "title": title[:APP_MAX]},
                    summary, decider=decider, expires=expires, context=f"coffre:{int(entry)}")


def use_request(*, entry: int, owner: str, name: str, app: str, title: str, host: str, what: str, decider: str,
                expires: int) -> Draft[rt.EffectProposed]:
    """L'effet proposé pour un usage d'une entrée réglée « Sur ton accord » par une app acceptée : vers ``host``,
    ``what`` (ce qui partira, la valeur remplacée par sa référence). Accepté, cet usage-là part ; refusé, l'app ne
    reçoit rien. À écrire au nom du runtime."""
    summary = phrase("vault.cards.use.title", app=title[:APP_MAX], name=name[:200], host=host[:HOST_MAX])
    return _request(USE, {"entry": int(entry), "owner": owner, "app": app[:APP_MAX], "title": title[:APP_MAX],
                          "host": host[:HOST_MAX], "what": what[:WHAT_MAX]},
                    summary, decider=decider, expires=expires, context=f"coffre:{int(entry)}")


__all__ = ["ALL", "ALONE", "APP_MAX", "ASK", "BUNDLE", "CAPABILITIES", "CARD_REASON", "CATEGORY_PREFIX", "CLOSED_VAULT",
           "ENTRY_PREFIX", "HOST_MAX", "INVISIBLE", "KNOWS", "LEVELS", "LEVEL_RANK", "LEVEL_WORDS", "LINK",
           "NOTE_CODE", "NOTE_KINDS", "NOTE_PASS", "OWNER", "PASS", "PASSED", "PINNED", "REQUEST", "RIGHTS_SORT",
           "ROTATE", "STORE", "STORED", "UNTOLD", "USE", "WHAT_MAX", "Level", "Passed", "Stored", "VaultRule", "card_ref", "category_resource",
           "decider_of", "entry_resource", "link_request", "note_of", "note_ref", "resource_of", "use_request"]
