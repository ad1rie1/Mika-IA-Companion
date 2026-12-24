"""Le bastion SSH, tel que la couche ``app`` le relie (ADR 0331–0334, 0310) : sa fiche.

Elle dit sa base (``bastion`` : les machines de chacun, leurs comptes, leurs clés d'hôte, leurs partages, leurs
sessions et leurs commandes, leurs procédures), que le schéma, les migrations et la sauvegarde prennent d'ici, et son
dossier de données (``bastion/`` : les écrans enregistrés des sessions). Il lit le coffre (``vault`` : les secrets de
ses comptes, ses références ``⟦coffre:<entrée>⟧``). Ses réglages (``settings.py`` : le tableau de droits réglé de
chaque machine) ; son câblage (``wiring.py`` : sa base, le port ``bastion``, ses mains ``hands.py``, le registre des
sessions ouvertes ``sessions.py``, celui des relais branchés ``relays.py`` et leur porte ``relay_door.py`` (ADR 0392),
le registre des terminaux, son entretien) ; sa commande (``cli.py`` : ``mika relais``) ; qui décide d'une carte (``port.py``) ;
son plugin (``plugins/bastion`` : ce que Mika y fait) ; son API par personne et son terminal (``api/``, sur
``reach.py`` : ``/api/moi/serveurs``) ; sa part des partages (``sharing.py`` : une machine, dans Paramètres ›
Partages et Réglages › Droits › Partages) ; sa part du direct (``live.py`` : le sujet ``serveurs``) ; sa part de la console
(``console/`` : Outils › Serveurs, la fiche d'une machine, d'une session, d'un relais et d'une mesure, l'onglet « Serveurs » de la fiche
d'une personne, sa part d'« À valider », sa sorte dans Réglages › Droits, sa rubrique de réglages — lot C2).
"""

from __future__ import annotations

from mika.app.domains.domain import Base, Domain, Place
from mika.inspector.catalog import Destination, MenuLink

BASTION = Domain(
    "bastion",
    needs=("vault",),
    base=Base("bastion", models="mika.adapters.bastion.models",
              place="les serveurs de chacun : leurs comptes (sans secret), leurs clés d'hôte, leurs partages, leurs "
                    "sessions et leurs commandes, leurs procédures"),
    places={"bastion": Place("les écrans enregistrés des sessions SSH, gardés 90 jours", made=True, private=True)},
    settings="mika.app.domains.bastion.settings",
    wiring="mika.app.domains.bastion.wiring",
    # qui décide d'une carte (le propriétaire de la machine) et « Accorder 30 min »
    port="mika.app.domains.bastion.port",
    # son API par personne (``/api/moi/serveurs``, sur ``reach.py``) et son terminal (un WebSocket de cette API)
    api="mika.app.domains.bastion.api",
    # ``mika relais`` (ADR 0392) : les relais de chacun, serveur arrêté
    cli="mika.app.domains.bastion.cli",
    # sa part des partages : une machine, partagée par son propriétaire (Se connecter, Administrer) — sa base les tient
    sharing="mika.app.domains.bastion.sharing",
    # sa part du direct (le sujet ``serveurs`` : ses machines, ce qu'elle y demande et y fait)
    live="mika.app.domains.bastion.live",
    # sa console (lot C2) : Outils › Serveurs — les machines de chacun, les sessions et leurs écrans, les commandes, les
    # clés d'hôte, les relais (ADR 0392 : les déclarer, prendre leur zip, y mesurer) ; la fiche d'une machine, d'une
    # session, d'un relais et d'une mesure vivent ici ; ses paramètres (ce qui est gardé, les
    # commandes sensibles, le réseau local, les bornes de Mika, le masque) : en haut à droite
    console="mika.app.domains.bastion.console",
    destination=Destination("serveurs", "Serveurs", "Les machines de chacun, sans aucun secret : qui s'y connecte, ce "
                            "qu'elle y fait, les sessions et leurs écrans, les commandes, les clés d'hôte, les relais "
                            "posés sur d'autres réseaux.",
                            subjects=("machine", "session", "relais", "mesure"), builtin=("serveurs.parametres",), gear=("parametres",),
                            order=("machines", "en-cours", "sessions", "commandes", "cles", "relais")),
    menu=MenuLink("Serveurs", "serveurs", hint="Les machines de chacun, ce qu'elle y fait"),
    plugins={
        "bastion": ("Les machines de chacun : ce qu'elle y peut, sur l'accord de son propriétaire ou seule ; chacun "
                    "déclare les siennes dans son espace", ("serveurs",), ("Serveurs", "serveurs/machines")),
    },
    labels={
        "faculties": {
            "bastion": "Serveurs",
        },
        # l'initiative due quand un acte accordé a fini après sa réponse
        "reasons": {"bastion_done": "Dire ce qu'a donné ce qu'elle a fait sur une machine, sur un accord"},
        "sections": {"servers": "Ce qu'elle a demandé sur les machines de la personne, et ce que c'est devenu",
                     "terminal": "La machine du fil de travail, et le terminal de la personne dessus (ADR 0343)"},
        "enrichers": {"servers": "Ce qu'ont donné ses actes sur les machines (lu dans la base du bastion, masqué)",
                      "terminal": "Le terminal de la personne sur la machine du fil : ouvert, coupé, son mode"},
        "processes": {
            "bastion.expire": "Refuser au nom du délai une demande du bastion restée sans accord",
            "bastion.procedures": "Lancer à leur heure les procédures validées qui en ont une",
        },
        "events": {
            "bastion.acted": "Ce qu'elle a fait sur une machine ou par un relais, en résumé (jamais une sortie ni un "
                             "secret)",
            "bastion.granted": "Une machine accordée 30 minutes par son propriétaire",
            "bastion.scheduled": "Une procédure validée mise à son heure, ou retirée de l'horaire",
            "bastion.strand_bound": "Un fil de travail du mode pro lié à une machine, depuis son terminal",
        },
        "effects": {
            "bastion:effect.executed": ("range", "Un acte sur une machine",
                                        "ce qu'elle a fait revient au journal en résumé, avec la référence de la "
                                        "session"),
        },
        "capabilities": {
            # au plus 20 caractères : une ligne de la file « À valider »
            "bastion.run": "Agir sur un serveur", "bastion.sensitive": "Commande sensible",
            "bastion.propose": "Procédure proposée", "bastion.measure": "Mesure par un relais",
            "bastion.exchange": "Échange par relais",
        },
        "owners": {
            "bastion": "Serveurs",
        },
        "needs": {
            # le serveur branche toujours le bastion : seule une composition partielle (un test) ne l'a pas ; sa page
            # de réglages : Serveurs › Paramètres (lot C2)
            "bastion": ("les machines de chacun ne sont pas branchées sur ce serveur", "serveurs"),
        },
        # ce que fait sa famille d'outils, dit à l'opératrice (Réglages › Droits)
        "about": {
            "bastion": "voir les serveurs de la personne qui lui parle, y lancer une commande, lire ou écrire un "
                       "fichier, relire leur historique, proposer et lancer des procédures, pinger et scanner un réseau "
                       "par un relais, y interroger un appareil — sur l'accord du propriétaire ou seule selon le "
                       "niveau, sans jamais voir un secret",
        },
    },
)
