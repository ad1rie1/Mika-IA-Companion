"""La part du bastion dans la console (ADR 0334, lot C2 ; ADR 0310 ; la maquette validée :
``output/maquette-bastion-console/``) : ses onglets dessinés (``tabs.py`` : Outils › Serveurs — Machines, En ce
moment, Sessions, Commandes, Clés d'hôte), la fiche d'une machine (``machine.py``) et celle d'une session, qui rejoue
son écran (``session.py``), les relais (ADR 0392) — leur onglet, la fiche d'un relais et d'une mesure
(``relays.py``), en déclarer un et prendre son zip (``relay_pages.py``) —, l'onglet « Serveurs » de la fiche d'une
personne et son compte (``person.py``), ce qu'ils lisent (``reads.py``), sa part de la file « À valider » (``queue.py`` : seul le propriétaire de la machine décide,
« Accorder 30 min », sa source), sa sorte dans Réglages › Droits — son sous-onglet, le tableau d'une machine, réglé
là par son propriétaire, et où mène un partage de machine listé dans Partages (``rights.py``), sa rubrique de réglages (``settings.py`` : Serveurs › Paramètres), leurs
gabarits (``templates/`` : les morceaux des pages « Serveurs », ``handmade/serveurs/_serveurs.html``) et leur feuille et
leur lecteur (``static/handmade/serveurs.css``, ``serveurs.js`` ; ``serveurs_relais.css``, ``serveurs_relais.js``).

Jamais un secret : un compte se dit par son identifiant et le nom de son entrée du coffre. Sur les machines, l'opérateur
ne fait que retirer ou fermer (``plugins/bastion/inspect.py`` : fermer une session, couper Mika, retirer une validation, remettre une
clé d'hôte à confirmer, retirer un partage, ouvrir ou refermer le réseau local d'une machine) ; il ne donne aucun accès
et ne décide aucun accord à la place du propriétaire. Les relais, eux, sont à lui : il les déclare, les règle, y mesure
et les retire ; seule la clé qu'un zip emporte sort d'ici, une fois.
"""

from __future__ import annotations

from pathlib import Path

from mika.app.domains.bastion.console.machine import MachineFiche
from mika.app.domains.bastion.console.person import PERSON_PART
from mika.app.domains.bastion.console.queue import QUEUE
from mika.app.domains.bastion.console.relay_pages import routes
from mika.app.domains.bastion.console.relays import TAB as RELAYS
from mika.app.domains.bastion.console.relays import MeasureFiche, RelayFiche
from mika.app.domains.bastion.console.rights import SORT, shared, unshared
from mika.app.domains.bastion.console.session import SessionFiche
from mika.app.domains.bastion.console.settings import sections
from mika.app.domains.bastion.console.tabs import TABS
from mika.app.domains.domain import ConsolePart
from mika.inspector.ui import console_folder
from mika.plugins.bastion.inspect import KIND, SESSION_KIND
from mika.plugins.bastion.inspect_relays import MEASURE_KIND, RELAY_KIND

console_folder(Path(__file__).parent)

CONSOLE = ConsolePart(overviews={KIND: MachineFiche(), SESSION_KIND: SessionFiche(), RELAY_KIND: RelayFiche(),
                                 MEASURE_KIND: MeasureFiche()},
                      drawn={**TABS, "serveurs/relais": RELAYS}, sections=sections, routes=routes, queue=QUEUE,
                      person=PERSON_PART, rights=SORT, shared=shared, unshared=unshared,
                      unshared_label="sur sa fiche")
