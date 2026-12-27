"""Le contrat du navigateur (ADR 0402) : à qui ses outils servent, et ce que la personne lui accorde.

Le navigateur est celui de la personne en face, reconnue, en tête-à-tête (``person_here``) : ses onglets, ses sites, ses
connexions. Ses outils forment une seule famille (``BUNDLE``), celle dont les droits disent qui peut s'en servir.

Lire ne demande rien. Remplir et cliquer partent par une capacité, sur accord : ``ACT`` d'ordinaire, que la personne
peut accorder à un site pour 30 minutes (``GRANTED``) ; ``SENSITIVE`` pour ce qui engage (payer, envoyer, supprimer…),
demandé à chaque fois. L'issue se dit à qui l'avait accordée : une initiative due (``DONE_REASON``) tant qu'elle n'est
pas dite (``UNTOLD``) — ce que son prompt en montrait quand elle a parlé (``PROVENANCE``) l'est.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from mika.contracts import identity as identity_c
from mika.kernel.clock import MINUTE
from mika.kernel.events import Payload, event_type
from mika.kernel.facts import FactFamily
from mika.vocab.access import ACCOUNT, AT_OWNER, PERSON, situation
from mika.vocab.episodes import is_work_target

OWNER = "browser"
#: la famille de ses outils, et le nom de son port
BUNDLE = PORT = "browser"
#: le port de ce que chaque personne règle du sien : la clé de son extension, ses sites
DESK = "browser_desk"
#: remplir et cliquer, sur accord ; ce qui engage, demandé à chaque fois
ACT, SENSITIVE = f"{OWNER}.act", f"{OWNER}.sensitive"
CAPABILITIES = (ACT, SENSITIVE)
#: « Accorder 30 min » : la décision que sa carte peut prendre de plus, et combien de temps le site lui est ouvert
GRANT_CHOICE, GRANT_US = "trente", 30 * MINUTE


class Granted(Payload):
    """« Accorder 30 min » : Mika peut remplir et cliquer sur ce site (et ses sous-domaines) jusqu'à ``until``, dans le
    navigateur de cette personne (sa clé), sur son accord à elle — jamais ce qui engage."""

    proposal: int
    person: str
    site: str
    until: int


GRANTED = event_type("browser.granted", OWNER, Granted, public=True, subjects=("person",))
#: la raison de l'initiative due qui dit ce qu'ont donné des gestes accordés, à qui les avait accordés
DONE_REASON = "browser_done"
#: des gestes dont l'issue n'est pas encore dite (par proposition)
UNTOLD = FactFamily("browser.untold", arg=int, type=bool, doc="l'issue de gestes dans le navigateur, pas encore dite")
#: ce que son prompt montrait d'une issue (``browser-act:<proposition>``) : dit quand elle parle
PROVENANCE = "browser-act:"


def site_name(host: str) -> str:
    """Le site tel qu'on le lui accorde : sans son « www. » (il vaut pour ses sous-domaines)."""
    return host.removeprefix("www.") if host.count(".") > 1 else host


def decides(frame: Any, args: Mapping[str, Any], by: str) -> bool:
    """Seule la personne dont c'est le navigateur accepte ce que Mika y fait : l'adresse qui décide est une des
    siennes."""
    person = str(args.get("person") or "")
    who = str(frame.get(identity_c.PERSON(by)) or by).strip().removeprefix(PERSON) if by else ""
    return bool(person) and who == person


def person_here(frame: Any) -> str:
    """La clé de qui a son navigateur ici : la personne en face, reconnue, en tête-à-tête ; vide sinon — une inconnue,
    un salon, elle seule, un travail."""
    ep, audience = frame.episode, frame.audience
    target = (ep.target if ep is not None else None) or ""
    kind = ep.kind if ep is not None else ""
    person = getattr(audience, "person", "") or ""
    if not target or is_work_target(target) or not person:
        return ""
    return person if situation(audience, kind) in (AT_OWNER, ACCOUNT) else ""
