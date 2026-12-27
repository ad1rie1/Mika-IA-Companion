"""Le navigateur d'une personne (ADR 0402) : ce que Mika demande à l'extension de son Chrome, et ce qui en revient.

Le port ne parle que d'une personne (sa clé) : le navigateur qu'elle a branché, un seul à la fois, et les sites qu'elle
y a permis (``Sites``). ``ask`` ne lève jamais : ce qui n'a pas pu se faire revient avec sa raison (``REFUSALS``), que le
plugin dit avec ses mots. Ce qu'une page contient vient d'ailleurs : l'appelant le cite.

Agir dans une page se fait en deux temps : ``DESCRIBE`` dit ce que des gestes toucheraient (``Plan``), sans rien
toucher ; ``ACT`` les fait, si la page est restée la même. Remplir et cliquer passent toujours par l'accord de la
personne : c'est au plugin de le tenir (``plugins/browser/acts.py``).

Prendre la main sur un onglet (voir son écran, y cliquer, y taper) est un geste de la personne : il n'est pas de ce
port, Mika ne peut pas le demander.

Le protocole de l'extension (ses trames, ses actions) : ``docs/moteur/navigateur.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

#: ce qu'on demande au navigateur
TABS, OPEN, READ, CLOSE, DESCRIBE, ACT = "tabs", "open", "read", "close", "describe", "act"

#: ses gestes dans une page ; les deux derniers partent (un clic, « Entrée ») : un seul par demande, et en dernier
FILL, CHOOSE, CHECK, UNCHECK, CLICK, ENTER = "fill", "choose", "check", "uncheck", "click", "enter"
GESTURES = (FILL, CHOOSE, CHECK, UNCHECK, CLICK, ENTER)
PRESSES = (CLICK, ENTER)

#: pourquoi une demande n'a pas abouti : pas de navigateur branché ; Mika coupée dans l'extension ; un site que la
#: personne n'a pas permis ; un site que Chrome lui-même refuse à l'extension ; la personne a la main sur cet onglet ;
#: un onglet qui n'est pas (ou plus) à elle ; un repère qui n'est plus sur la page, ou qui ne mène nulle part ; une
#: adresse qu'elle n'ouvre pas ; pas de réponse à temps ; coupé en route ; trop à la fois ; une page qui ne se lit pas
AWAY, PAUSED, SITE, CHROME, HELD, TAB, REF, NO_LINK, ADDRESS, LATE, LEFT, BUSY, UNREADABLE = (
    "away", "paused", "site", "chrome", "held", "tab", "ref", "no_link", "address", "late", "left", "busy",
    "unreadable")
#: … et pour un geste : un secret (mot de passe, code reçu, carte bancaire) ; un geste que cet élément n'admet pas ; un
#: élément grisé ; une valeur qu'il refuse ; la page a changé depuis l'accord, rien n'est fait ; arrêté en route, rempli
#: mais rien n'est parti ; la page a ouvert une fenêtre (« êtes-vous sûr ? ») qui attend quelqu'un
SECRET, UNFIT, OFF, VALUE, CHANGED, PARTLY, DIALOG = (
    "secret", "unfit", "off", "value", "changed", "partly", "dialog")
REFUSALS = (AWAY, PAUSED, SITE, CHROME, HELD, TAB, REF, NO_LINK, ADDRESS, LATE, LEFT, BUSY, UNREADABLE, SECRET, UNFIT,
            OFF, VALUE, CHANGED, PARTLY, DIALOG)

#: ce qui arrête une page : un contrôle anti-robot, une connexion à faire
CAPTCHA, LOGIN = "captcha", "login"
WALLS = (CAPTCHA, LOGIN)

#: ce qu'on garde au plus d'une page (caractères), d'un titre, d'une adresse, d'un site, et des sites d'une personne
TEXT_MAX, TITLE_MAX, URL_MAX, HOST_MAX, SITES_MAX = 24_000, 200, 2_000, 253, 200
#: les onglets qu'elle a au plus
TABS_MAX = 20
#: les gestes d'une demande, ce qu'un seul écrit (caractères), ce qu'on garde du nom d'un élément et de ce qui l'entoure
STEPS_MAX, VALUE_MAX, LABEL_MAX, NEAR_MAX, TOKEN_MAX = 20, 2_000, 200, 600, 80


@dataclass(frozen=True, slots=True)
class Sites:
    """Où elle peut aller dans le navigateur d'une personne : partout (``all``), ou sur ces sites (``exemple.fr`` vaut
    pour ses sous-domaines)."""

    all: bool = False
    hosts: tuple[str, ...] = ()

    def covers(self, host: str) -> bool:
        return bool(host) and (self.all or any(host == h or host.endswith("." + h) for h in self.hosts))


@dataclass(frozen=True, slots=True)
class Presence:
    """Le navigateur branché d'une personne, tel que l'extension le dit : sa version, son nom (« Chrome 143 »), coupé
    ou non ; depuis quand (µs)."""

    version: str
    browser: str
    paused: bool
    since: int


@dataclass(frozen=True, slots=True)
class Tab:
    """Un de ses onglets ; ``lent`` : la personne le lui a prêté."""

    tab: int
    url: str
    title: str
    lent: bool = False


@dataclass(frozen=True, slots=True)
class Page:
    """Ce qu'elle lit d'une page : une fenêtre de son texte (``start`` à ``end`` sur ``total`` caractères), où liens,
    boutons et champs portent un repère (« [12→ Voir le produit] »). ``wall`` : ce qui l'arrête (``WALLS``) ;
    ``frames`` : les sites des cadres qu'elle ne lit pas."""

    tab: Tab
    text: str
    start: int
    end: int
    total: int
    wall: str = ""
    frames: tuple[str, ...] = ()
    #: combien de fois le texte cherché a été trouvé (``find``) ; -1 : rien n'était cherché
    found: int = -1


@dataclass(frozen=True, slots=True)
class Step:
    """Ce qu'un geste toucherait, tel que la page le dit : ``ref`` (le repère) et ``do`` (``GESTURES``) ; la sorte et le
    nom de l'élément ; ``value`` : ce qui s'y mettrait, ``now`` : ce qui s'y trouve ; ``to`` : où mène un lien ;
    ``near`` : le texte autour (son formulaire) ; ``send`` : le bouton qu'« Entrée » presserait ; ``search`` : un champ
    de recherche ; ``long`` : un texte de plusieurs lignes, qu'« Entrée » enverrait ; ``pick`` : un choix dans une liste
    ou un onglet de la page, pas un bouton."""

    ref: int
    do: str
    kind: str = ""
    label: str = ""
    value: str = ""
    now: str = ""
    to: str = ""
    near: str = ""
    send: str = ""
    search: bool = False
    long: bool = False
    pick: bool = False


@dataclass(frozen=True, slots=True)
class Plan:
    """Ce que des gestes toucheraient dans un onglet : ``token`` nomme cette page à cette adresse (changée, le plan ne
    vaut plus), ``language`` sa langue, ``pays`` si elle demande une carte bancaire."""

    tab: Tab
    host: str
    token: str
    steps: tuple[Step, ...]
    language: str = ""
    pays: bool = False


@dataclass(frozen=True, slots=True)
class Answer:
    """Ce qu'une demande a donné : une page, des onglets, un plan, ou pourquoi rien (``why`` : un code de
    ``REFUSALS``) ; ``host`` : le site en cause (``SITE``), et ``tab`` l'onglet qui s'y trouve, si la page y a mené —
    ou celui où des gestes ont mené (``ACT``) ; ``step`` : le geste en cause, à partir de 1."""

    ok: bool
    why: str = ""
    page: Page | None = None
    tabs: tuple[Tab, ...] = ()
    host: str = ""
    tab: int = 0
    plan: Plan | None = None
    step: int = 0


class BrowserPort(Protocol):
    def presence(self, person: str) -> Presence | None:
        """Son navigateur branché maintenant, ou ``None``."""
        ...

    def sites(self, person: str) -> Sites:
        """Où elle peut aller dans son navigateur."""
        ...

    async def ask(self, person: str, action: str, args: Mapping[str, Any] | None = None) -> Answer:
        """Demander à son navigateur, et attendre sa réponse (bornée) ; ne lève jamais."""
        ...

    async def forget(self, subject: str) -> int:
        """Oublier une personne : son navigateur se débranche. Rend combien."""
        ...


__all__ = ["ACT", "ADDRESS", "AWAY", "BUSY", "CAPTCHA", "CHANGED", "CHECK", "CHOOSE", "CHROME", "CLICK", "CLOSE", "DESCRIBE",
           "DIALOG", "ENTER", "FILL", "GESTURES", "HELD", "HOST_MAX", "LABEL_MAX", "LATE", "LEFT", "LOGIN", "NEAR_MAX",
           "NO_LINK", "OFF", "OPEN", "PARTLY", "PAUSED", "PRESSES", "READ", "REF", "REFUSALS", "SECRET", "SITE",
           "SITES_MAX", "STEPS_MAX", "TAB", "TABS", "TABS_MAX", "TEXT_MAX", "TITLE_MAX", "TOKEN_MAX", "UNCHECK", "UNFIT",
           "UNREADABLE", "URL_MAX", "VALUE", "VALUE_MAX", "WALLS", "Answer", "BrowserPort", "Page", "Plan", "Presence",
           "Sites", "Step", "Tab"]
