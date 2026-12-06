"""L'établi, tel que la couche ``app`` le relie (ADR 0335) : sa fiche.

Ce dossier porte son câblage (``wiring.py`` : le port ``bench``, un dossier en cage par personne sous ``etablis/``,
dans la cage de l'atelier). Son dossier du dossier de données n'est pas sauvegardé : un établi se vide seul après
quelques jours, et oublier la personne l'efface (``places``). Il n'a ni réglages, ni écran, ni route : ses paramètres
(le délai avant de le vider) sont ceux de son plugin.
"""

from __future__ import annotations

from mika.app.domains.domain import Domain, Place

BENCH = Domain(
    "bench",
    # sa cage et ses programmes sont ceux de l'atelier des projets
    needs=("projects",),
    wiring="mika.app.domains.bench.wiring",
    places={"etablis": Place("ses établis : ce qu'elle ouvre pour une personne, vidés après quelques jours",
                             saved=False, left="se vide seul", made=True, private=True)},
    plugins={
        "bench": ("Son établi : un dossier en cage par personne, où elle ouvre ce qu'on lui envoie ; le délai avant "
                  "de le vider", (), None),
    },
    labels={
        "faculties": {"bench": "Établi"},
        "parameters": {"bench": "Plugins"},
        "processes": {"bench.sweep": "Vider les établis inutilisés",
                      "bench.expire": "Refuser les commandes de l'établi restées sans accord"},
        "bundles": {"bench": "L'établi (ouvrir un fichier reçu)"},
        "capabilities": {"bench.network": "Établi, réseau"},
        "sections": {"bench_network": "Ses commandes avec le réseau dans l'établi de qui lui parle"},
        "reasons": {"bench_done": "Dire ce qu'a donné une commande de l'établi, sur un accord"},
        "about": {"bench": "poser une pièce reçue sur son établi et l'ouvrir elle-même : la regarder, écrire un "
                           "script, lancer un programme dessus, sans réseau ; le réseau seulement sur la carte de la "
                           "personne"},
    },
)
