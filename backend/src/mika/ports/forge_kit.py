"""Les jeux fermés du kit des écrans d'une app (ADR 0322) : ce qu'une app choisit pour être jolie, sans rien dessiner.

Une app nomme une couleur, un ton, une icône, une navigation : jamais une valeur. Chaque client a sa valeur pour
chacun (en clair et en sombre), ses icônes tracées à lui. La relecture du manifeste (``adapters/forge/manifest.py``)
et le décodeur d'un écran (``plugins/forge/kit.py``) lisent ces mêmes listes ; les maquettes validées les montrent
(``frontend/Web/maquette/ecrans/apps-icones.js``). Le rose de Mika n'est pas une couleur d'app : il reste à ce
qu'elle fait.
"""

from __future__ import annotations

#: les douze couleurs qu'une app (ou un de ses blocs) peut prendre
COLORS = ("indigo", "blue", "cyan", "teal", "green", "lime", "amber", "orange", "red", "fuchsia", "violet", "slate")
#: les six tons, pour dire un état : « accent » est la couleur de l'app
TONES = ("accent", "info", "ok", "warn", "danger", "muted")
#: la navigation d'une app sur un téléphone : des onglets, une barre du bas, un tiroir à elle
NAVS = ("tabs", "bar", "menu")

#: les icônes ajoutées pour les apps
KIT_ICONS = (
    "apps", "home", "list", "list-check", "layout", "columns", "table", "layers", "cart", "bag", "package", "wallet",
    "card", "euro", "percent", "receipt", "chart-bar", "chart-line", "chart-pie", "trend-up", "trend-down", "arrow-up",
    "arrow-down", "arrow-right", "activity", "heart-pulse", "dumbbell", "footprints", "scale", "pill", "bed", "timer",
    "hourglass", "target", "trophy", "flame", "leaf", "droplet", "cloud", "cloud-rain", "thermometer", "mountain",
    "compass", "plane", "car", "bike", "building", "gift", "coffee", "utensils", "music", "film", "play", "tv",
    "gamepad", "camera", "headphones", "newspaper", "rss", "megaphone", "bulb", "wrench", "puzzle", "palette", "type",
    "sliders", "cursor", "form", "bookmark", "flag", "hash", "check-circle", "plus-circle", "x-circle", "circle", "paw",
    "tree", "grad-cap", "briefcase", "basket", "recycle",
)
#: celles du cadre des clients, qu'une app peut aussi nommer
FRAME_ICONS = (
    "star", "heart", "bell", "calendar", "clock", "pin", "map", "user", "users", "tag", "folder", "file", "image",
    "link", "external", "search", "filter", "refresh", "download", "upload", "pen", "trash", "copy", "check", "x",
    "plus", "minus", "lock", "shield", "key", "globe", "server", "plug", "sparkle", "bolt", "book", "code", "terminal",
    "mail", "chat", "phone", "eye", "info", "alert", "smile", "sun", "moon", "archive", "inbox", "send", "video",
    "repeat", "settings", "tools",
)
#: tout ce qu'une app peut nommer
ICONS = frozenset((*KIT_ICONS, *FRAME_ICONS))

#: une app : ses écrans au plus, et ceux qui sont dans sa navigation (les autres sont des écrans de détail)
MAX_SCREENS, MAX_NAV_SCREENS = 16, 8
#: l'icône et la couleur d'une app qui n'en dit rien
DEFAULT_ICON, DEFAULT_COLOR, DEFAULT_NAV = "apps", "indigo", "tabs"


def known(value: str, choices: tuple[str, ...] | frozenset[str]) -> bool:
    """``value`` est-il l'un des choix (une comparaison exacte, rien d'approché) ?"""
    return type(value) is str and value in choices
