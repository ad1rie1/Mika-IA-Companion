"""Un écran d'une app pour une personne (ADR 0322) : l'appeler dans le bac à sable avec ses paramètres vérifiés et la
personne qui regarde, puis le décoder avec le kit (``kit.py``).

- **Comme une vue** (``views.py``) : 3 s et 256 Ko, gardé un instant (pour cette personne seule, l'hôte met
  ``user`` dans la clé), jamais compté contre l'app. Un écran qui ne se rend pas, ou qui se rend invalide, est noté
  dans le journal de l'app (``port.note``, ADR 0161) : son projet le lit, et le répare.
- **Les gestes** passent par l'action ``forge.agir`` de la console (``inspect.py``), au nom de la personne : ce
  module dit seulement les champs d'une action d'écran (``fields_of``) et où l'app envoie la personne après
  (``went``).

Rien ne lève : un échec est un ``kit.Screen`` refusé, avec ce qu'il faut en dire.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from mika.kernel.forms import FormField
from mika.kernel.language import COLON
from mika.kernel.translate import localized
from mika.plugins.forge import kit
from mika.plugins.forge.views import view_params
from mika.ports.forge import (
    FIELD_KINDS,
    AppInfo,
    AppScreenAction,
    AppScreenSpec,
    CallResult,
    form_field,
    timed_out,
    too_big,
)
from mika.vocab.phrasebook import phrase

SCREEN_TIMEOUT_S = 3.0
SCREEN_MAX_BYTES = 256_000
SCREEN_CACHE_S = 2.0
#: le champ fixe qui porte le nom de qui agit (posé par l'API, jamais tapé) : réservé, une action d'écran ne peut pas
#: déclarer un champ de ce nom (``adapters/forge/manifest.py``)
WHO_NAME = "qui"


@dataclass(frozen=True, slots=True)
class Went:
    """Où l'app envoie la personne après son action : un de ses écrans, avec ses paramètres (``Done.show``)."""

    screen: str
    params: tuple[tuple[str, str], ...] = ()

    def json(self) -> dict[str, Any]:
        return {"screen": self.screen, **({"params": dict(self.params)} if self.params else {})}


def screen_params(spec: AppScreenSpec, raw: Mapping[str, str]) -> tuple[dict[str, Any], list[str]]:
    """Les paramètres déclarés d'un écran, vérifiés comme ceux d'une vue (une valeur inconnue retombe sur le défaut et
    le dit), plus ``page`` et ``page_<nom>``."""
    return view_params(spec, raw)  # type: ignore[arg-type] — un écran a des paramètres comme une vue


def failure(label: str, r: CallResult, timeout_s: float = SCREEN_TIMEOUT_S) -> str:
    """Pourquoi un écran ne se montre pas (rien n'est compté contre l'app ; ``forge.screens`` dans sa voix)."""
    if r.killed and timed_out(r.error):
        return phrase("forge.screens.slow", label=label, s=f"{timeout_s:g}")
    if too_big(r.error):
        return phrase("forge.screens.big", label=label, error=r.error)
    if r.busy:
        return phrase("forge.screens.busy", label=label)
    return phrase("forge.screens.broken", label=label, error=r.error[:600])


async def render(port: Any, app: str, info: AppInfo, screen: AppScreenSpec, values: Mapping[str, Any], *,
                 user: Mapping[str, str], can_act: bool, secrets: bool,
                 cache_s: float = SCREEN_CACHE_S) -> kit.Screen:
    """Un écran rendu par l'app pour ``user`` et décodé ; ``can_act`` faux : sans ses gestes. Un échec ou un écran
    invalide va au journal de l'app (ses problèmes récents, ADR 0161), jamais compté contre elle."""
    assert info.interface is not None
    r: CallResult = await port.call(app, screen.function, dict(values), timeout_s=SCREEN_TIMEOUT_S,
                                    max_result=SCREEN_MAX_BYTES, cache_s=cache_s, secrets=secrets, user=user)
    note = getattr(port, "note", None)
    if not r.ok:
        said = failure(screen.label, r)
        if not r.busy and callable(note):  # une app occupée n'a rien raté : l'écran se relira
            note(app, f"{screen.function}{COLON}{said[:300]}")
        return kit.Screen(None, said)
    got = kit.decode(r.value, info.interface, screen, can_act=can_act)
    if not got.ok and callable(note):
        note(app, f"{screen.function}{COLON}{localized('écran invalide')} — {got.error[:300]}")
    return got


def fields_of(action: AppScreenAction) -> tuple[FormField, ...]:
    """Les champs d'une action d'écran, tels que l'action de la console les lit (``forge.agir``)."""
    return tuple(form_field(f.key, FIELD_KINDS.get(f.type, "text"), f.label, help=f.description, group=f.group,
                            required=f.required, default=f.default, lo=f.lo, hi=f.hi, choices=f.choices, order=i)
                 for i, f in enumerate(action.fields))


def went(value: Any, info: AppInfo) -> Went | None:
    """Le ``go`` qu'une action d'écran a rendu, s'il nomme un écran de l'app avec des paramètres qu'il déclare ;
    sinon rien (un ``go`` faux n'empêche pas l'action d'avoir eu lieu)."""
    go = value.get("go") if isinstance(value, dict) else None
    iface = info.interface
    if not isinstance(go, dict) or iface is None or iface.first is None:
        return None
    got = kit.decode({"ui": kit.VERSION, "blocks": [], "back": go}, iface, iface.first)
    if not got.ok or got.page is None:
        return None
    back = got.page["back"]
    return Went(back["screen"], tuple(sorted(back.get("params", {}).items())))
