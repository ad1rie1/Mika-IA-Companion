"""Le profil en ligne et les quatre emplacements de l'éditeur, réservés à l'opérateur."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import ValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from mika.adapters.web.body import json_object
from mika.adapters.web.session import csrf_header_ok
from mika.app.appearance import Appearances
from mika.inspector.ui import PREFIX, SECURITY_HEADERS, UI
from mika.kernel.inspect import VIEWER
from mika.runtime.operations import audit

# Cinq profils complets, chacun avec les 117 entrées du squelette.
MAX_BYTES = 128 * 1024


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status, headers=SECURITY_HEADERS)


def routes(ui: UI, *, origins: Sequence[str]) -> list[Route]:
    async def profiles(request: Request) -> JSONResponse:
        origin = request.headers.get("origin")
        if origin is not None and origin != f"{request.url.scheme}://{request.url.netloc}":
            # Un mandataire peut terminer TLS et conserver Host. Seul le passage HTTPS → HTTP
            # de cette même autorité explicitement déclarée est admis, sans consulter X-Forwarded-*.
            if request.url.scheme != "http" or origin != f"https://{request.url.netloc}" or origin not in origins:
                return _error(403, "Ouvre cet éditeur depuis la console.")
        settings = ui.deps.settings
        if request.method != "POST":
            return JSONResponse(settings.appearances().model_dump(mode="json"), headers=SECURITY_HEADERS)
        if not csrf_header_ok(request):
            return _error(403, "Recharge la page pour renouveler le jeton du formulaire.")
        if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
            return _error(415, "Envoie les profils au format JSON.")
        data = await json_object(request, MAX_BYTES, SECURITY_HEADERS)
        if isinstance(data, JSONResponse):
            return data
        try:
            proposed = Appearances.model_validate(data)
        except ValidationError:
            return _error(400, "Profil incompatible ou réglage hors limites. Aucun changement enregistré.")
        saved = await settings.save_appearances(proposed)
        if saved is None:
            return _error(409, "Les profils ont changé ailleurs. Recharge la page avant de recommencer.")
        await audit(ui.kernel, "console.reglages.apparence", by=VIEWER.get(), subject_kind="reglage",
                    subject="apparence")
        return JSONResponse(saved.model_dump(mode="json"), headers=SECURITY_HEADERS)

    return [Route(f"{PREFIX}/apparence/profils", ui.guarded(profiles), methods=["GET", "POST"])]
