"""Les réglages du coffre (ADR 0329, 0310, 0316) : ses réglages d'exploitation, et le tableau de droits réglé de
chaque ressource du coffre.

- **Ses réglages d'exploitation** (``adapters/vault/config.py::VaultOptions``, sous ``coffre``) : ce que l'historique d'une entrée garde (un an),
  quand une valeur révélée se masque de nouveau (30 s), ce que vaut une carte à usage limité (24 h), combien de fois
  une personne peut révéler ou copier en une heure (20), les sources d'import permises, et les catégories de départ
  d'un coffre neuf avec le niveau de Mika sur chacune (celles du port : ``ports/vault.py::STARTERS``). L'API par
  personne, le câblage et la commande les lisent (``options``) ; ce que le plugin en reçoit passe par ``inputs``
  (``wiring.py``), sans aucune valeur du coffre. Ces réglages ne gardent aucun secret : les valeurs sont scellées dans
  la base ``vault``, jamais ici.
- **Ses droits** (ADR 0316) : le tableau réglé d'une entrée (``entree:<id>``) ou d'une catégorie (``categorie:<id>``),
  rangé sous ``coffre_droits`` avec son type de ligne (``contracts.vault.VaultRule``) et rendu sous sa sorte
  (``RIGHTS_SORT``, ``access_tables``) ; la porte le tire à son ouverture et après chaque enregistrement. Seules ses
  lignes y comptent : sa ligne par défaut est le niveau rangé dans la base (celui de l'entrée, sinon de sa catégorie),
  que le calcul lit là (``plugins/vault/rights.py::table_of``) — l'écran ne règle que les quatre niveaux.

Rangés dans les réglages du serveur (``mind.db``), par leur porte (``app/settings.py::SettingsPart``) ; le domaine les
prend par leur classe (``settings.of(VaultSettings)``).
"""

from __future__ import annotations

import logging

from pydantic import ValidationError

from mika.adapters.vault.config import Starter, VaultOptions
from mika.app.settings import SettingsPart
from mika.contracts.vault import RIGHTS_SORT, VaultRule, resource_of
from mika.vocab.access import Table

log = logging.getLogger("mika.settings")

#: ses réglages d'exploitation (``VaultOptions``)
VAULT_KEY = "coffre"
#: le tableau de droits réglé de chaque ressource du coffre, par sa clé (``entree:<id>``, ``categorie:<id>``)
VAULT_RIGHTS_KEY = "coffre_droits"
class VaultSettings(SettingsPart):
    """Les réglages du coffre : ses réglages d'exploitation, ses tableaux de droits réglés."""

    def options(self) -> VaultOptions:
        """Ses réglages d'exploitation ; illisibles, ceux par défaut (jamais bloquant)."""
        raw = self._get(VAULT_KEY)
        if not raw:
            return VaultOptions()
        try:
            return VaultOptions.model_validate(raw)
        except ValidationError:
            log.warning("coffre : réglages illisibles, ceux par défaut valent")
            return VaultOptions()

    async def save_options(self, options: VaultOptions) -> VaultOptions:
        """Enregistre ses réglages d'exploitation (revalidés). Ce que le plugin en reçoit (``inputs``) se rejournalise
        à la reconfiguration qui suit : qui appelle la demande (``Live.reconfigure``)."""
        options = VaultOptions.model_validate(options.model_dump())
        await self._put(VAULT_KEY, options.model_dump(mode="json"))
        return options

    # ── Les droits de ses ressources (ADR 0316) : rangés ici, lus à chaque épisode par la porte ──
    def access_tables(self) -> dict[str, dict[str, Table[VaultRule]]]:
        """Les tableaux de droits réglés de ses ressources, sous la sorte du coffre (``RIGHTS_SORT``) ; un tableau
        illisible est écarté (le niveau rangé dans la base vaut seul), jamais bloquant."""
        tables: dict[str, Table[VaultRule]] = {}
        for resource, raw in dict(self._get(VAULT_RIGHTS_KEY) or {}).items():
            try:
                tables[str(resource)] = Table[VaultRule].model_validate(raw)
            except ValueError:
                log.warning("droits : le tableau d'une ressource du coffre est illisible, son niveau vaut seul")
        return {RIGHTS_SORT: tables}

    def vault_tables(self) -> dict[str, Table[VaultRule]]:
        """Les tableaux réglés de ses ressources, par clé (``entree:<id>``, ``categorie:<id>``)."""
        return dict(self.door.access_tables().sort(RIGHTS_SORT))

    async def save_vault_table(self, resource: str, table: Table[VaultRule] | None) -> None:
        """Le tableau de droits d'une entrée ou d'une catégorie, enregistré (Réglages › Droits, lot D) ; ``None`` :
        retiré, son niveau vaut seul. Seules ses lignes comptent : sa ligne par défaut est le niveau rangé dans la
        base, qu'on change là. La porte relit ses tableaux (``Settings.reread_rights``) : il vaut à l'épisode qui
        suit."""
        if resource_of(resource) is None:
            raise ValueError(f"pas une ressource du coffre : « {resource[:60]} »")
        tables = self.vault_tables()
        if table is None:
            tables.pop(resource, None)
        else:
            tables[resource] = Table[VaultRule].model_validate(table.model_dump())
        await self._put(VAULT_RIGHTS_KEY, {k: v.model_dump(mode="json") for k, v in sorted(tables.items())})
        self.door.reread_rights()

    async def forget_tables(self, resources: list[str]) -> None:
        """Les tableaux d'entrées ou de catégories qui n'existent plus, retirés (une entrée supprimée, une catégorie
        retirée, un coffre parti avec son compte)."""
        tables = self.vault_tables()
        kept = {k: v for k, v in tables.items() if k not in set(resources)}
        if kept != tables:
            await self._put(VAULT_RIGHTS_KEY, {k: v.model_dump(mode="json") for k, v in sorted(kept.items())})
            self.door.reread_rights()


#: la classe que le cadre prend par le nom du domaine (``Settings.named``)
SETTINGS = VaultSettings

__all__ = ["SETTINGS", "VAULT_KEY", "VAULT_RIGHTS_KEY", "Starter", "VaultOptions", "VaultSettings"]
