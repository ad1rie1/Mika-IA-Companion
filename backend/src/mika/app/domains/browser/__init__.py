"""Le navigateur, tel que la couche ``app`` le relie (ADR 0402) : sa fiche.

Ce dossier porte sa porte (``door.py`` : la WebSocket ``/api/navigateur``, où l'extension du Chrome d'une personne se
branche), ce que chacun en règle (``desk.py``, le port ``browser_desk`` : la clé de son extension et les sites permis ;
``settings.py`` les garde), son câblage (``wiring.py`` : le port ``browser``, les navigateurs branchés, en mémoire), son
module de l'API par personne (``api.py``), la main prise sur un onglet (``hand.py``) et l'extension à télécharger
(``extension.py``). Il ne range rien d'une page. La règle du transport (https, ou le réseau local) est celle du coffre.
"""

from __future__ import annotations

from mika.app.domains.domain import Domain

BROWSER = Domain(
    "browser",
    # jamais une page en clair sur Internet : la règle du coffre (``vault/reach.py::secure_transport``)
    needs=("vault",),
    settings="mika.app.domains.browser.settings",
    wiring="mika.app.domains.browser.wiring",
    api="mika.app.domains.browser.api",
    plugins={
        "browser": ("Le navigateur de chacun : les pages qu'elle ouvre et lit dans le Chrome de la personne, par son "
                    "extension", (), None),
    },
    labels={
        "faculties": {"browser": "Navigateur"},
        "parameters": {"browser": "Plugins"},
        "bundles": {"browser": "Le navigateur (ouvrir et lire des pages dans le Chrome de la personne)"},
        "about": {"browser": "ouvrir des pages et les lire dans le Chrome de la personne, avec ses connexions, sur les "
                             "seuls sites qu'elle a permis"},
    },
)
