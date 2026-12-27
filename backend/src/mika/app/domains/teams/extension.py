"""L'extension de Teams à télécharger (ADR 0069, 0246) : le dossier ``frontend/ExtensionChromeTeams`` du dépôt où tourne
le serveur, mis en zip à la demande (``app/extension.py``), sous ``mika-teams/`` — le dossier qu'on charge dans le
navigateur (« Charger l'extension non empaquetée »)."""

from __future__ import annotations

from starlette.responses import Response

from mika.app.extension import FRONTEND, served
from mika.app.me.api import Call

#: le dossier de l'extension, dans le dépôt à côté du serveur
EXTENSION_DIR = FRONTEND / "ExtensionChromeTeams"
#: le dossier que le zip crée en se décompressant
FOLDER = "mika-teams"


async def download(call: Call) -> Response:
    """``GET /api/moi/teams/extension`` : l'extension en zip, à qui est connecté (sa session, ou un jeton de son
    compte)."""
    return await served(call.api.extension, FOLDER)
