"""Le navigateur, tel que la couche ``app`` le relie (ADR 0402) : sa fiche.

Ce dossier porte sa porte (``door.py`` : la WebSocket ``/api/navigateur``, où l'extension du Chrome d'une personne se
branche), ce que chacun en règle (``desk.py``, le port ``browser_desk`` : la clé de son extension et les sites permis ;
``settings.py`` les garde), son câblage (``wiring.py`` : le port ``browser``, les navigateurs branchés, en mémoire), son
module de l'API par personne (``api.py``), la main prise sur un onglet (``hand.py``), l'extension à télécharger
(``extension.py``) et sa part du port d'entrée (``port.py`` : qui accepte une carte, « Accorder 30 min »). Il ne range
rien d'une page. La règle du transport (https, ou le réseau local) est celle du coffre.
"""

from __future__ import annotations

from mika.app.domains.domain import Domain

BROWSER = Domain(
    "browser",
    # jamais une page en clair sur Internet : la règle du coffre (``vault/reach.py::secure_transport``)
    needs=("vault",),
    settings="mika.app.domains.browser.settings",
    wiring="mika.app.domains.browser.wiring",
    port="mika.app.domains.browser.port",
    api="mika.app.domains.browser.api",
    plugins={
        "browser": ("Le navigateur de chacun : les pages qu'elle ouvre et lit dans le Chrome de la personne, par son "
                    "extension, et ce qu'elle y remplit sur son accord", (), None),
    },
    labels={
        "faculties": {"browser": "Navigateur"},
        "parameters": {"browser": "Plugins"},
        "bundles": {"browser": "Le navigateur (lire et remplir des pages dans le Chrome de la personne)"},
        # au plus 20 caractères : une ligne de la file « À valider »
        "capabilities": {"browser.act": "Remplir une page", "browser.sensitive": "Geste qui engage"},
        "sections": {"browser_acts": "Ce qu'elle a demandé à faire dans le navigateur de qui lui parle, et ce que "
                                     "c'est devenu"},
        "reasons": {"browser_done": "Dire ce qu'ont donné des gestes dans un navigateur, sur un accord"},
        "processes": {"browser.expire": "Refuser les gestes dans un navigateur restés sans accord"},
        "events": {"browser.granted": "Un site ouvert à ses gestes pendant 30 minutes, dans le navigateur d'une "
                                      "personne et par elle"},
        "about": {"browser": "ouvrir des pages et les lire dans le Chrome de la personne, avec ses connexions, sur les "
                             "seuls sites qu'elle a permis ; y remplir et cliquer, seulement sur sa carte — jamais un "
                             "mot de passe ni une carte bancaire"},
    },
)
