"""L'extension du navigateur à télécharger (ADR 0402) : le dossier ``frontend/ExtensionChromeNavigateur`` du dépôt où
tourne le serveur, mis en zip à la demande (``app/extension.py``), sous ``mika-navigateur/``."""

from __future__ import annotations

from starlette.responses import Response

from mika.app.extension import FRONTEND, served
from mika.app.me.api import Call

#: le dossier de l'extension, dans le dépôt à côté du serveur
EXTENSION_DIR = FRONTEND / "ExtensionChromeNavigateur"
#: le dossier que le zip crée en se décompressant
FOLDER = "mika-navigateur"


async def download(call: Call) -> Response:
    """``GET /api/moi/navigateur/extension`` : l'extension en zip, à qui est connecté."""
    return await served(EXTENSION_DIR, FOLDER)
