"""La Forge, telle que la couche ``app`` la relie (ADR 0104, 0310) : sa fiche.

Ce dossier porte ses réglages (``settings.py`` : ce qu'un opérateur règle pour chaque app, tenu en mémoire pour les
fils de la Forge), le port ``forge_settings`` (``store.py`` : ces réglages rendus à l'app, ses secrets ouverts), son
câblage (``wiring.py`` : ses réglages, une base par app et l'hôte qui fait tourner ses apps ; puis, le noyau là, ses
outils et son heure), sa commande (``cli.py`` : ``mika forge promote|demote``), ses apps comme ressources venues
d'ailleurs (``outside.py`` : leur ligne et leur nom dans l'écran Outils et Réglages › Droits) et sa part de la console
(``console/`` : l'onglet Apps forgées, son gabarit et sa feuille). Ses apps qui ont des écrans s'ouvrent aux personnes
dans leurs clients (ADR 0322) : ses routes de ``/api/moi/apps`` (``api.py``, sur ``reach.py``) et sa part du direct
(``live.py``). Le coffre, vu de ses apps (``vault.py``, ADR 0329) : dans quel coffre une app cherche, ce qui décide
qu'une valeur part, les demandes d'accord. Le journal de ses apps est rangé dans la base ``views`` (``models``) ; ses
apps, leurs versions et leurs bases, dans le dossier ``forge/`` (``places``).
"""

from __future__ import annotations

from mika.app.domains.domain import Domain, Place
from mika.inspector.catalog import Destination, MenuLink

FORGE = Domain(
    "forge",
    # ses apps et leurs projets ; le coffre, où une app prend un mot de passe sans le voir (ADR 0329)
    needs=("projects", "vault"),
    models=("mika.adapters.forge.bases",),
    places={"forge": Place("ses apps forgées, leurs versions et leurs bases", made=True)},
    settings="mika.app.domains.forge.settings",
    wiring="mika.app.domains.forge.wiring",
    api="mika.app.domains.forge.api",
    live="mika.app.domains.forge.live",
    outside="mika.app.domains.forge.outside",
    console="mika.app.domains.forge.console",
    cli="mika.app.domains.forge.cli",
    destination=Destination("apps", "Apps forgées", "Les petites apps qu'elle écrit elle-même.", subjects=("app",)),
    menu=MenuLink("Apps forgées", "apps", hint="Ce qu'elle a construit"),
    plugins={
        "forge": ("Le comportement du moteur qui exécute ses apps ; les réglages d'une app restent sur sa fiche", (),
                  ("Apps forgées", "apps")),
    },
    labels={
        "faculties": {"forge": "Moteur de la Forge", "forge_signals": "Signaux de ses apps"},
        # la famille de leurs paramètres (Réglages › Paramètres avancés)
        "parameters": {"forge": "Plugins"},
        # à qui est une demande qui attend un accord, quand le nom de sa faculté ne le dit pas bien
        "owners": {"forge": "Forge"},
        "sections": {"apps": "Ses apps forgées", "app_news": "Ce que ses apps ont trouvé pour la personne",
                     "app_signals": "Ce qu'une app a mis dans sa file",
                     "app_consignes": "Les consignes du projet d'une app",
                     "app_calls": "Ce que ses apps lui ont rendu après un accord"},
        "reasons": {"app_answered": "Dire ce qu'une app a rendu après un accord",
                    "app_news": "Dire ce qu'une app a trouvé",
                    "app_alert": "Prévenir d'une urgence qu'une app a trouvée",
                    "app_triage": "Lire la file de signaux d'une app"},
        "processes": {"forge.tick": "Faire tourner les apps", "forge.events": "Transmettre les événements aux apps",
                      "forge.discover": "Découvrir les apps",
                      "forge.calls_expire": "Refuser les appels d'apps restés sans accord"},
        "events": {"forge.answered": "Ce qu'une app a rendu après un accord",
                   "forge.access_set": "Les accès d'une app sans projet réglés", "forge.emitted": "Une app a signalé",
                   "forge.handled": "Une app a traité un événement",
                   "forge.proved": "Une version d'app prouvée à l'essai", "forge.signaled": "Une app l'a interpellée",
                   "forge.switched": "Une app allumée ou éteinte", "forge.queued": "Un signal d'app mis en file",
                   "forge.judged": "Une file d'app lue",
                   "forge.raised": "Une app d'un projet a signalé (son nom, sans le texte du signal)",
                   "forge.ticked": "Une app a tourné", "forge.written": "Une app écrite"},
        "effects": {
            "forge:effect.executed": ("agit", "Une app installée", "une version de ses apps forgées, après ton accord"),
            "forge:effect.resolved": ("agit", "Une version d'app refusée",
                                      "mise de côté puis refusée : elle ne traîne plus"),
        },
        "bundles": {"forge": "La Forge (écrire ses apps)", "forge_signals": "Ce que ses apps lui signalent",
                    "forge_apps.*": "Son app « {} »"},
        "capabilities": {"forge.call": "Outil d'app", "forge.install": "Version d'app"},
        # la source d'un signal d'une app (``plugins/forge``), en mots
        "sources": {"forge": "son app « {} »"},
        "enrichers": {"apps": "Ses apps forgées", "calls": "Ses demandes à ses apps",
                      "signals": "Ce qu'une app a mis dans sa file",
                      "news": "Ce que ses apps ont trouvé pour la personne"},
        # ce que fait chaque famille de ses outils, dit à l'opératrice (Réglages › Droits)
        "about": {
            "forge": "se fabriquer une app qui surveille ou relève pour elle : l'écrire, la tester, la commander",
            "forge_signals": "lire la file de signaux d'une de ses apps, et dire ce qu'elle en fait",
        },
    },
)
