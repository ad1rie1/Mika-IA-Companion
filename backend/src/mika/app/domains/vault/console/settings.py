"""Sa rubrique de réglages (ADR 0206, 0329, 0310) : dans Coffres, derrière sa roue (Coffres › Paramètres) — ce qui vaut
pour tous les coffres de ce serveur : ce que garde l'historique, quand une valeur révélée se masque et combien de fois
on peut révéler, ce que vaut une carte, les sources d'import, les catégories d'un coffre neuf ; les paramètres du
plugin sur la même page (la demande d'accord pour faire passer). Les réglages sont ceux du domaine
(``app/domains/vault/settings.py``, ``VaultOptions``) : rien ne s'enregistre autrement qu'ailleurs. Le gabarit,
``templates/handmade/coffres/parametres.html``, les range en sous-onglets, comme la maquette. Le coffre de chacun, ses
catégories et ses partages se règlent dans son espace.
"""

from __future__ import annotations

from typing import Any

from mika.adapters.vault.config import VaultOptions
from mika.app.domains.vault.settings import VaultSettings
from mika.inspector.catalog import SettingsPage, SettingsSection
from mika.inspector.ui import PREFIX
from mika.kernel.inspect import Ref
from mika.plugins.vault.inspect import LEVEL_SAID


def sections(live: Any) -> tuple[SettingsSection, ...]:
    """Sa rubrique de réglages, pour ce serveur (``live`` : ses réglages)."""
    own = live.settings.of(VaultSettings)

    async def save(cfg: VaultOptions) -> list[str]:
        try:
            await own.save_options(cfg)
        except ValueError as exc:
            return [str(exc)[:300]]
        return []

    def starter(key: str, entry: Any) -> dict[str, Any]:
        """Une catégorie de départ, en carte : son nom, ce qu'elle en fait, son icône et sa couleur."""
        level = str(getattr(entry, "level", "") or "")
        return {"title": str(getattr(entry, "name", "") or key), "tags": [(LEVEL_SAID.get(level, level), "")],
                "facts": [("icône", str(getattr(entry, "icon", "") or "—")),
                          ("couleur", str(getattr(entry, "color", "") or "—"))]}

    def facts() -> list[tuple[str, Any]]:
        options = own.options()
        return [("Catégories d'un coffre neuf", str(len(options.starters))),
                ("Sources d'import permises", str(len(options.sources))),
                ("Les coffres eux-mêmes", Ref("local", f"{PREFIX}/coffres", "Outils › Coffres"))]

    return (
        # le coffre (ADR 0329, lot D) : dans Coffres, en haut à droite (ADR 0206) — ses réglages d'exploitation, et les
        # paramètres du plugin sur la même page
        SettingsSection("coffres", "Coffres", "plugins", VaultOptions, own.options, save, order=14,
                        facts=facts, describe={"starters": starter},
                        description="Ce qui vaut pour tous les coffres de ce serveur : combien de temps l'historique "
                                    "est gardé, les délais de révéler et de faire passer, ce qu'on peut importer, et ce "
                                    "que reçoit un compte neuf.",
                        pages=(SettingsPage("coffres", "Paramètres", description=(
                            "Ce qui vaut pour tous les coffres de ce serveur : combien de temps l'historique est gardé, "
                            "les délais de révéler et de faire passer, ce qu'on peut importer, et ce que reçoit un "
                            "compte neuf. Le coffre de chacun, ses catégories et ses partages se règlent dans son "
                            "espace."), home="coffres/parametres", params="vault",
                            template="handmade/coffres/parametres.html",
                            styles=("handmade/coffres.css", "handmade/courrier_reglages.css")),)),
    )


__all__ = ["sections"]
