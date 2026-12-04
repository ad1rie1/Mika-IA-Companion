"""Les réglages du bastion (ADR 0331–0334, 0316, 0310) : ce que l'opérateur règle pour toutes les machines du serveur,
et le tableau de droits réglé de chaque machine.

- **Ses réglages d'exploitation** (``options.py::BastionOptions``, sous ``bastion``), réglés dans la console (Outils › Serveurs ›
  Paramètres) : ce qui est gardé (les sessions et leurs commandes, un an ; les écrans, 90 jours — l'entretien les
  honore), la liste de départ des commandes sensibles (un motif par ligne : chaque machine en part, son propriétaire
  y ajoute ou en retire), le réseau local par la route serveur (réservé aux opérateurs, ouvert à tous les comptes,
  fermé à tous). L'API par personne et le câblage les lisent (``options``) ; ce que le plugin en reçoit passe par
  ``inputs`` (``wiring.py``).
- **Ses droits** : le tableau d'une machine (``machine:<id>``) est rangé sous ``bastion_droits`` avec son type de
  ligne (``contracts.bastion.BastionRule``) et rendu sous sa sorte (``serveurs``, ``access_tables``) ; la porte le
  tire à son ouverture et après chaque enregistrement. Seules ses lignes fines y comptent : sa ligne par défaut est le
  niveau rangé sur la machine, dans la base du bastion, que le calcul lit là (``plugins/bastion/rights.py::table_of``)
  et qui borne chaque ligne.

Aucun secret ici : les comptes des machines renvoient au coffre. Rangés dans les réglages du serveur (``mind.db``),
par leur porte (``app/settings.py::SettingsPart``) ; le domaine les prend par leur classe
(``settings.of(BastionSettings)``).
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from pydantic import ValidationError

from mika.app.domains.bastion.options import BastionOptions
from mika.app.settings import SettingsPart
from mika.contracts.bastion import RIGHTS_SORT, BastionRule, resource_of
from mika.vocab.access import PERSON, Table

log = logging.getLogger("mika.settings")

#: ses réglages d'exploitation (``BastionOptions``)
BASTION_KEY = "bastion"
#: le tableau de droits réglé de chaque machine, par sa clé (``machine:<id>``)
BASTION_RIGHTS_KEY = "bastion_droits"


class BastionSettings(SettingsPart):
    """Les réglages du bastion : ses réglages d'exploitation, les tableaux de droits réglés de ses machines."""

    def options(self) -> BastionOptions:
        """Ses réglages d'exploitation ; illisibles, ceux par défaut (jamais bloquant)."""
        raw = self._get(BASTION_KEY)
        if not raw:
            return BastionOptions()
        try:
            return BastionOptions.model_validate(raw)
        except ValidationError:
            log.warning("bastion : réglages illisibles, ceux par défaut valent")
            return BastionOptions()

    async def save_options(self, options: BastionOptions) -> BastionOptions:
        """Enregistre ses réglages d'exploitation (revalidés). Ce que le plugin en reçoit (``inputs``) se rejournalise
        à la reconfiguration qui suit : qui appelle la demande (``Live.reconfigure``)."""
        options = BastionOptions.model_validate(options.model_dump())
        await self._put(BASTION_KEY, options.model_dump(mode="json"))
        return options

    # ── Les droits de ses ressources (ADR 0316) : rangés ici, lus à chaque épisode par la porte ──
    def access_tables(self) -> dict[str, dict[str, Table[BastionRule]]]:
        """Les tableaux de droits réglés de ses machines, sous la sorte ``serveurs`` ; un tableau illisible est
        écarté (le niveau de la machine vaut seul)."""
        tables: dict[str, Table[BastionRule]] = {}
        for resource, raw in dict(self._get(BASTION_RIGHTS_KEY) or {}).items():
            try:
                tables[str(resource)] = Table[BastionRule].model_validate(raw)
            except ValidationError:
                log.warning("droits : le tableau d'une machine est illisible, son niveau vaut seul")
        return {RIGHTS_SORT: tables}

    def bastion_tables(self) -> dict[str, Table[BastionRule]]:
        """Les tableaux réglés, tels que la porte les tient."""
        return dict(self.door.access_tables().sort(RIGHTS_SORT))

    async def save_bastion_table(self, resource: str, table: Table[BastionRule] | None) -> None:
        """Le tableau de droits d'une machine, enregistré ; ``None`` : retiré, son niveau vaut seul. Il vaut à
        l'épisode qui suit (``Settings.reread_rights``)."""
        if resource_of(resource) is None:
            raise ValueError(f"pas une machine du bastion : « {resource[:60]} »")
        tables = self.bastion_tables()
        if table is None:
            tables.pop(resource, None)
        else:
            tables[resource] = Table[BastionRule].model_validate(table.model_dump())
        await self._put(BASTION_RIGHTS_KEY, {k: v.model_dump(mode="json") for k, v in sorted(tables.items())})
        self.door.reread_rights()

    async def forget_tables(self, resources: list[str]) -> None:
        """Les tableaux de machines qui n'existent plus, retirés (une machine supprimée, partie avec son
        propriétaire)."""
        tables = self.bastion_tables()
        kept = {k: v for k, v in tables.items() if k not in set(resources)}
        if kept != tables:
            await self._put(BASTION_RIGHTS_KEY, {k: v.model_dump(mode="json") for k, v in sorted(kept.items())})
            self.door.reread_rights()

    async def forget_person(self, person: str, alive: Callable[[int], bool]) -> None:
        """L'oubli d'une personne (sa clé) : les tableaux des machines qui n'existent plus (parties avec elle)
        retirés ; une ligne qui la nomme ne la nomme plus — et part si elle ne nommait qu'elle : vide, elle vaudrait
        pour tout le monde."""
        named = PERSON + person
        tables = self.bastion_tables()
        kept: dict[str, Table[BastionRule]] = {}
        for resource, table in tables.items():
            machine = resource_of(resource)
            if machine is None or not alive(machine):
                continue
            lines = [line if named not in line.who else line.model_copy(
                update={"who": tuple(w for w in line.who if w != named)}) for line in table.lines]
            kept[resource] = table.model_copy(update={"lines": tuple(line for line in lines if line.who)}) \
                if any(named in line.who for line in table.lines) else table
        if kept != tables:
            await self._put(BASTION_RIGHTS_KEY, {k: v.model_dump(mode="json") for k, v in sorted(kept.items())})
            self.door.reread_rights()


#: la classe que le cadre prend par le nom du domaine (``Settings.named``)
SETTINGS = BastionSettings

__all__ = ["BASTION_KEY", "BASTION_RIGHTS_KEY", "SETTINGS", "BastionSettings"]
