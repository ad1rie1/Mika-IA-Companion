"""Le coffre, tel que la couche ``app`` le relie (ADR 0329, 0310) : sa fiche.

Elle dit sa base (``vault`` : les entrées de chacun, scellées, leurs versions, leurs partages, leur historique), que
le schéma, les migrations et la sauvegarde prennent d'ici ; ses réglages (``settings.py`` : la durée de l'historique,
les délais, les catégories d'un coffre neuf, le tableau de droits réglé de chaque entrée ou catégorie) ; son câblage
(``wiring.py`` : sa base, le port ``vault``, son entretien) ; les bulles de ses paroles (``port.py``) ; son API par
personne (``api/``, sur ``reach.py``), sa part du direct (``live.py``), sa commande (``cli.py``) ; son plugin
(``plugins/vault``, ce que Mika en fait) ; ce qu'il partage (``sharing.py`` : une entrée, une catégorie) ; sa part de la
console (``console/`` : Outils › Coffres, la fiche d'une entrée, l'onglet « Coffre » de la fiche d'une personne, sa
part d'« À valider », sa sorte dans Réglages › Droits, sa rubrique de réglages — lot D) et de son aperçu
(``preview.py``).
"""

from __future__ import annotations

from mika.app.domains.domain import Base, Domain
from mika.inspector.catalog import Destination, MenuLink

VAULT = Domain(
    "vault",
    base=Base("vault", models="mika.adapters.vault.models",
              place="le coffre de chacun : ses mots de passe scellés, leurs versions, leurs partages et leur "
                    "historique"),
    settings="mika.app.domains.vault.settings",
    wiring="mika.app.domains.vault.wiring",
    # son API par personne (``/api/moi/coffre``, sur ``reach.py``), sa part du direct (le sujet ``coffre``), sa
    # commande (``mika coffre``) — lot B2
    api="mika.app.domains.vault.api",
    live="mika.app.domains.vault.live",
    cli="mika.app.domains.vault.cli",
    # les petites bulles de ses paroles : une entrée passée, un code 2FA (``port.py``) — lot B1
    port="mika.app.domains.vault.port",
    # ce qu'il partage (une entrée, une catégorie : sa base les tient), sa console et son aperçu — lot D
    sharing="mika.app.domains.vault.sharing",
    console="mika.app.domains.vault.console",
    preview="mika.app.domains.vault.preview",
    # le coffre de chacun (ADR 0329, lot D) : tous dans une même destination, par personne ; la fiche d'une entrée vit
    # ici ; ses paramètres (l'historique, révéler, faire passer, importer, un compte neuf) : en haut à droite
    destination=Destination("coffres", "Coffres", "Le coffre de chacun, sans aucune valeur : ses entrées, ce qu'elle en "
                            "fait, les apps et les services qui s'en servent.", subjects=("coffre",),
                            builtin=("coffres.parametres",), gear=("parametres",),
                            order=("tous", "entrees", "fait", "apps")),
    menu=MenuLink("Coffres", "coffres", hint="Les mots de passe de chacun, ce qu'elle en fait"),
    plugins={
        "vault": ("Le coffre de chacun : ce qu'elle en connaît et ce qu'elle en fait, entrée par entrée ; chacun "
                  "règle le sien dans son espace", ("coffres",), ("Coffres", "coffres/tous")),
    },
    labels={
        "faculties": {
            "vault": "Coffre",
        },
        # l'initiative due quand un propriétaire accepte qu'elle fasse passer une entrée (sa décision du 2026-12-02)
        "reasons": {"vault_card": "Faire passer à quelqu'un une entrée que son propriétaire lui confie"},
        "sections": {"vault_cards": "Ce qu'elle a à faire passer à la personne (des noms d'entrées)"},
        "enrichers": {"vault_cards": "Les entrées qu'elle a à faire passer"},
        "processes": {
            "vault.expire": "Refuser au nom du délai une demande du coffre restée sans accord",
        },
        "events": {
            "vault.passed": "Une entrée du coffre passée par une carte du chat (son nom, jamais sa valeur)",
            "vault.stored": "Une entrée rangée par elle dans un coffre, son mot de passe tiré par le serveur",
        },
        "effects": {
            "vault:effect.proposed": ("range", "Une demande du coffre",
                                      "l'historique de l'entrée dit qu'un accord est demandé"),
            "vault:effect.resolved": ("range", "Une demande du coffre refusée",
                                      "l'historique de l'entrée dit que rien n'est parti"),
            "vault:effect.executed": ("agit", "Une carte du coffre, une entrée rangée ou renouvelée",
                                      "ce qui est passé, rangé ou renouvelé revient au journal, sans valeur"),
            "vault:vault.passed": ("range", "Une entrée passée", "l'historique de l'entrée le dit"),
        },
        "capabilities": {
            "vault.pass": "Faire passer", "vault.store": "Ranger au coffre",
            "vault.rotate": "Renouveler un mot de passe", "vault.link": "Accepter une app",
            "vault.use": "Un usage du coffre",
        },
        "owners": {
            "vault": "Coffre",
        },
        "needs": {
            # le serveur branche toujours le coffre (ADR 0329) : seule une composition partielle (un test) ne l'a pas ;
            # sa page de réglages : Coffres › Paramètres (lot D)
            "vault": ("le coffre n'est pas branché sur ce serveur", "coffres"),
        },
        # ce que fait sa famille d'outils, dit à l'opératrice (Réglages › Droits)
        "about": {
            "vault": "chercher dans le coffre de la personne qui lui parle ce qu'elle a le droit d'en connaître, lui "
                     "faire passer une entrée ou un code 2FA, ranger un mot de passe que le serveur génère ou en "
                     "renouveler un — sans jamais en voir une valeur",
        },
    },
)
