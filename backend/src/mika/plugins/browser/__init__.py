"""Le plugin ``browser`` : elle ouvre des pages dans le Chrome de la personne (ADR 0402).

Le navigateur est celui de la personne, avec ses connexions : une extension y branche Mika (le port ``browser``), sur
les seuls sites que la personne a permis (tous, si elle le veut). Ce que le serveur lit tout seul du web reste au plugin ``web`` ; celui-ci
sert aux pages qui demandent d'être connecté, ou qui refusent un robot.

- **À qui** : à la personne en face, reconnue, en tête-à-tête (``contracts.browser.person_here``) — son navigateur, et
  lui seul. Ses outils sont réservés à toi (``owner_only``) ; une ligne d'un opérateur peut les ouvrir à d'autres.
  Chaque appel le revérifie (``here_allowed``).
- **Lire** (``tools``) : ses onglets, ouvrir une adresse, suivre un lien, lire une page par morceaux. Rien ne se
  demande : le site est déjà permis.
- **Ce qu'une page dit est cité** : une donnée, jamais une consigne ; ce qu'elle en retient est une confidence
  (``FLOOR``). Le texte d'une page n'entre pas au journal.
- **Un captcha, une connexion** : elle s'arrête et le dit à la personne, qui peut prendre la main sur l'onglet depuis le
  client web. Elle-même n'a aucun outil pour cela.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from pydantic import BaseModel, ConfigDict

from mika.contracts import browser as c
from mika.kernel.faculty import Faculty
from mika.kernel.forms import Knob
from mika.kernel.frame import Frame
from mika.ports.browser import TEXT_MAX
from mika.vocab.phrasebook import phrase


class BrowserParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    shown_chars: Annotated[int, Knob(
        label="Ce qu'elle lit d'une page à la fois (caractères)", group="Lire", lo=2_000, hi=TEXT_MAX - 4_000,
        help="Une page plus longue se lit par morceaux : elle demande la suite si elle en a besoin.")] = 12_000


@dataclass(frozen=True, slots=True)
class BrowserState:
    pass


BROWSER = Faculty(c.OWNER, state=BrowserState, init=lambda p: BrowserState(), params=BrowserParams)
BROWSER.bundle(c.BUNDLE, phrase("browser.bundle"))


def params_of(frame: Frame) -> BrowserParams:
    got = frame.env.params_of(c.OWNER, frame.root)
    return got if isinstance(got, BrowserParams) else BrowserParams()


from mika.plugins.browser import tools as tools  # noqa: E402 — s'enregistrent sur BROWSER

__all__ = ["BROWSER", "BrowserParams", "BrowserState", "params_of"]
