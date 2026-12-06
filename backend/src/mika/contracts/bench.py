"""Le contrat de l'établi (ADR 0335) : ce que le courrier et les pièces du chat lisent pour y poser une pièce.

L'établi est à la personne en face, reconnue, en tête-à-tête (``person_here``) ; ses outils forment une seule famille
(``BUNDLE``), celle dont les droits disent qui peut s'en servir. Les outils qui y posent une pièce sont chez le
propriétaire de la pièce (le courrier, les pièces du chat) et rangés dans cette famille : un lot s'offre entier.
Poser un exécutable le lui dit (``executable_note``) : elle le regarde, ne le lance jamais.

L'issue d'une commande avec le réseau se dit à qui l'avait demandée : une initiative due (``DONE_REASON``) tant
qu'elle n'est pas dite (``UNTOLD``) — ce que son prompt en montrait quand elle a parlé (``PROVENANCE``) l'est.
"""

from __future__ import annotations

from typing import Any

from mika.kernel.facts import FactFamily
from mika.ports.bench import HEAD_BYTES, executable_kind
from mika.vocab.access import ACCOUNT, AT_OWNER, situation
from mika.vocab.episodes import is_work_target
from mika.vocab.phrasebook import phrase

OWNER = "bench"
#: la famille de ses outils, et le nom de son port
BUNDLE = PORT = "bench"
#: la capacité d'une commande avec le réseau, sur accord
NETWORK = f"{OWNER}.network"
#: les outils qui y posent une pièce, chez leur propriétaire
EMAIL_TO_BENCH = "email_to_bench"
ATTACHMENT_TO_BENCH = "attachment_to_bench"
#: la raison de l'initiative due qui dit l'issue d'une commande avec le réseau, à qui l'avait demandée
DONE_REASON = "bench_done"
#: une commande avec le réseau dont l'issue n'est pas encore dite (par proposition)
UNTOLD = FactFamily("bench.untold", arg=int, type=bool, doc="l'issue d'une commande de l'établi pas encore dite")
#: ce que son prompt montrait d'une issue (``bench-net:<proposition>``) : dit quand elle parle
PROVENANCE = "bench-net:"


def person_here(frame: Any) -> str:
    """La clé de qui a l'établi ici : la personne en face, reconnue, en tête-à-tête (une de ses propriétaires aussi) ;
    vide sinon — une inconnue, un salon, elle seule, un travail."""
    ep, audience = frame.episode, frame.audience
    target = (ep.target if ep is not None else None) or ""
    kind = ep.kind if ep is not None else ""
    person = getattr(audience, "person", "") or ""
    if not target or is_work_target(target) or not person:
        return ""
    return person if situation(audience, kind) in (AT_OWNER, ACCOUNT) else ""


def executable_note(name: str, data: bytes) -> str:
    """Ce qu'elle doit savoir d'une pièce posée qui est un exécutable (vide sinon) : ce que c'est, et qu'il ne se
    lance jamais."""
    kind = executable_kind(name, bytes(data[:HEAD_BYTES]))
    if not kind:
        return ""
    what = {"elf": phrase("bench.executable.elf"), "pe": phrase("bench.executable.pe"),
            "macho": phrase("bench.executable.macho"), "java": phrase("bench.executable.java"),
            "script": phrase("bench.executable.script"), "package": phrase("bench.executable.package"),
            "windows": phrase("bench.executable.windows")}[kind]
    return phrase("bench.executable.note", what=what)
