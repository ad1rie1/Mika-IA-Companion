"""Contrat du plugin ``web`` : chercher sur le web et lire des pages (ADR 0066).

Ses outils viennent du client MCP (le lot ``mcp.WEB_BUNDLE``) ; le plugin dit seulement s'il est actif.

- ``web.available`` : le web est actif, elle peut y aller chercher du neuf — ses centres d'intérêt l'y mènent
  (ADR 0160).
"""

from __future__ import annotations

from mika.kernel.facts import FactKey
from mika.ports.mcp import ExternalTools

OWNER = "web"
#: le plugin est actif : ses outils lui sont offerts, elle peut aller voir ce qu'il y a de neuf sur un sujet
AVAILABLE = FactKey("web.available", type=bool, doc="le web est actif")


def can_research(port: ExternalTools | None) -> bool:
    """L’activation ne suffit pas à chercher puis lire une source."""
    if port is None:
        return False
    tools = {t.remote for t in port.offered() if t.server == "web" and t.nature == "lecture"}
    return {"search", "read"} <= tools
