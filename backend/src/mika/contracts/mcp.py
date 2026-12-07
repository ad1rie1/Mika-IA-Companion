"""Contrat du plugin ``mcp`` : les outils venus d'ailleurs (ADR 0064).

Un appel qui demande un accord est un effet proposé (``mcp.call``) ; quand il a été exécuté, ce que le service a
rendu revient comme ``mcp.answered`` — un **contenu** (l'oubli l'atteint : il peut parler de la personne), jamais le
champ brut du résultat de l'effet. Tant qu'elle ne l'a pas dit à la personne, ``mcp.untold`` le dit vrai et une
initiative due peut partir (``service_answered``), comme un dessin prêt.

Un PDF qu'un serveur du système rend tel quel (``mcp_web_read``) se garde comme une pièce reçue : ``mcp.fetched``,
réduit par la faculté ``attachments`` comme ``attachments.kept`` (ADR 0347).
"""

from __future__ import annotations

from mika.contracts import attachments as attachments_c
from mika.contracts import memory as memory_c
from mika.kernel.events import Content, Payload, event_type
from mika.kernel.facts import FactFamily

OWNER = "mcp"
#: la famille des lots de ses services branchés : un lot par serveur (« mcp.meteo »)
FAMILY = "mcp"
#: le lot de ses outils du web (le serveur système « web » du plugin ``web``, ADR 0066) : chercher, lire une page. Ses
#: projets et ses explorations l'ont en main comme ses autres outils (ADR 0105)
WEB_BUNDLE = "mcp.web"


def is_service(bundle: str) -> bool:
    """Ce lot est-il celui d'un service branché par l'opérateur ? Pas le web : celui-là est à elle (ADR 0066)."""
    return bundle.startswith(FAMILY + ".") and bundle != WEB_BUNDLE


def service_of(bundle: str) -> str:
    """Le nom du serveur d'un lot de service (« mcp.meteo » → « meteo »)."""
    return bundle.removeprefix(FAMILY + ".")


#: la capacité : appeler un outil d'un serveur, après accord
CALL = "mcp.call"
#: la raison de l'initiative due : ce qu'un service a rendu (ou un accord refusé, expiré) est à dire
ANSWERED_REASON = "service_answered"
#: une réponse pas encore dite à la personne (la garde de l'initiative due)
UNTOLD = FactFamily("mcp.untold", arg=int, type=bool, doc="une réponse d'un service extérieur pas encore dite")


class Answered(Payload):
    """Ce qu'un service extérieur a rendu après accord (ou son échec)."""

    proposal: int
    ok: bool
    text: Content
    about: tuple[str, ...] = ()


ANSWERED = event_type("mcp.answered", OWNER, Answered, content=("text",), subjects=("about",))
#: ce qu'elle a consulté avec un outil en lecture seule ouvert sur le monde (une recherche, une page) — la forme
#: commune des lectures, l'extrait borné et inerte : en travaillant (ADR 0085), ou en conversation pour quelqu'un
#: (``asked_by``, son sujet : ADR 0110)
CONSULTED = event_type("mcp.consulted", OWNER, memory_c.Reading, public=True, content=("title", "excerpt"),
                       subjects=("asked_by",))
#: un PDF qu'elle a lu sur le web, gardé comme une pièce (ADR 0347) : ses octets dans le port des pièces, sa fiche
#: ici — son nom, ce qu'elle y a lu et son adresse sont des contenus, à la personne pour qui elle l'a lu
FETCHED = event_type("mcp.fetched", OWNER, attachments_c.Found, public=True, content=("name", "seen", "source"),
                     subjects=("handle", "about"))
ALL = (ANSWERED, CONSULTED, FETCHED)
