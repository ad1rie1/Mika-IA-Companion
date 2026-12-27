"""Le câblage du navigateur (ADR 0402, 0310) : les navigateurs branchés maintenant, qui sont le port ``browser`` du
noyau (en mémoire) ; ce que chaque personne règle du sien (le port ``browser_desk``) ; la porte ``/api/navigateur``. Un
navigateur qui se branche, se coupe, ou ce qui y arrête Mika se dit au direct, à sa personne seule : ses écrans se
relisent. À l'arrêt, les fils se ferment ; les extensions se rebranchent d'elles-mêmes."""

from __future__ import annotations

from mika.adapters.browser import Browsers
from mika.app.domains.browser.desk import BrowserDesk
from mika.app.domains.browser.door import door
from mika.app.domains.browser.settings import BrowserSettings
from mika.app.me.touches import PERSON, Touch
from mika.app.wiring import Wiring
from mika.contracts.browser import DESK, PORT
from mika.ports.changes import BROWSER


def wire(w: Wiring) -> None:
    """Avant le noyau : le registre des navigateurs, et ce que chacun en règle."""
    settings = w.settings.of(BrowserSettings)
    browsers = w.ports[PORT] = Browsers(settings.sites, w.clock.now)
    w.ports[DESK] = BrowserDesk(settings, w.clock.now, browsers)


def bind(w: Wiring) -> None:
    """Une fois le serveur vivant : sa porte, et sa présence dite au direct (lu à l'appel : il naît après)."""
    browsers = w.ports[PORT]
    browsers.on_change = lambda person: w.live.changes.add([Touch(BROWSER, PERSON, owners=(person,))]) \
        if w.live is not None and w.live.changes is not None else None
    w.routes.append(door(browsers, w.ports[DESK], w.clock.now, w.her))


async def stop(w: Wiring) -> None:
    await w.ports[PORT].stop()
