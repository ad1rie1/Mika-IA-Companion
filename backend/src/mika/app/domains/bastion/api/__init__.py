"""L'API par personne des serveurs (ADR 0331–0334, 0187, 0310) : ``/api/moi/serveurs`` — ses machines et celles qu'on
lui partage, rien d'un autre. Lire (``read.py`` : la liste et « À voir », une machine, les sessions, une session, son
écran, la recherche dans les commandes, les accords, les réglages communs), écrire (``write.py`` : une machine, ses
comptes, sa clé d'hôte, ses commandes sensibles, ses partages ; fermer une session), les procédures et les accords
(``procedures.py``), le terminal (``terminal.py`` : un WebSocket ; ce qu'il comprend de son écran : ``screen.py``), le
fil d'une machine (``strand.py``, ADR 0343), ses relais (``relays.py``, ADR 0392). Ce qu'une personne a des serveurs, et ce qu'elle peut en faire :
``reach.py``.

Aucune réponse ni aucune trame ne porte un secret : un compte nomme son entrée du coffre, une commande et un écran
sont rangés masqués. Le contrat : ``docs/protocole-moi/serveurs.md`` (§ 17) et sa sous-fiche du terminal. Pas de
compteur pour la barre du haut : ses demandes d'accord sont dans le chat (et dans « À voir »).
"""

from __future__ import annotations

from starlette.routing import BaseRoute

from mika.app.domains.bastion.api import procedures, read, relays, strand, terminal, write
from mika.app.me.api import MeApiBase

PATH = "/serveurs"
MACHINE = PATH + "/machines/{machine:int}"
ACCOUNT = MACHINE + "/comptes/{account:int}"
PROCEDURE = PATH + "/procedures/{procedure:int}"
SESSION = PATH + "/sessions/{session:int}"
RELAYS = PATH + "/relais"
RELAY = RELAYS + "/{relay:int}"


def routes(api: MeApiBase) -> list[BaseRoute]:
    r = api.route
    return [
        r(PATH, read.summary), r(PATH + "/reglages", read.settings), r(PATH + "/accords", read.accords),
        r(PATH + "/sessions", read.sessions), r(PATH + "/commandes", read.search),
        r(PATH + "/machines/creer", write.create, write=True),
        r(MACHINE, read.machine), r(MACHINE + "/sessions", read.machine_sessions),
        r(MACHINE + "/modifier", write.edit, write=True), r(MACHINE + "/niveau", write.level, write=True),
        r(MACHINE + "/supprimer", write.delete, write=True), r(MACHINE + "/fil", strand.bind, write=True),
        r(MACHINE + "/comptes/creer", write.account_create, write=True),
        r(ACCOUNT + "/modifier", write.account_edit, write=True),
        r(ACCOUNT + "/supprimer", write.account_delete, write=True),
        r(MACHINE + "/cle-hote/confirmer", write.host_key_confirm, write=True),
        r(MACHINE + "/cle-hote/oublier", write.host_key_forget, write=True),
        r(MACHINE + "/sensibles/ajouter", write.sensitive_add, write=True),
        r(MACHINE + "/sensibles/retirer", write.sensitive_remove, write=True),
        r(MACHINE + "/sensibles/{rule:int}/supprimer", write.sensitive_drop, write=True),
        r(MACHINE + "/partager", write.share, write=True),
        r(MACHINE + "/partages/{share:int}/retirer", write.unshare, write=True),
        r(PATH + "/partages/{share:int}/quitter", write.quit_share, write=True),
        r(MACHINE + "/procedures/creer", procedures.create, write=True),
        r(PROCEDURE, procedures.read_one), r(PROCEDURE + "/modifier", procedures.edit, write=True),
        r(PROCEDURE + "/supprimer", procedures.delete, write=True),
        r(PROCEDURE + "/valider", procedures.validate, write=True),
        r(PROCEDURE + "/heure", procedures.hour, write=True),
        r(PROCEDURE + "/retirer", procedures.withdraw, write=True),
        r(PROCEDURE + "/lancer", procedures.launch, write=True),
        r(PATH + "/accords/{accord:int}/decider", procedures.decide, write=True),
        r(SESSION, read.session), r(SESSION + "/ecran", read.screen),
        r(SESSION + "/fermer", write.close_session, write=True),
        r(RELAYS, relays.listing), r(RELAYS + "/creer", relays.create, write=True),
        r(RELAY, relays.one), r(RELAY + "/modifier", relays.edit, write=True),
        r(RELAY + "/niveau", relays.level, write=True), r(RELAY + "/cle", relays.rekey, write=True),
        r(RELAY + "/supprimer", relays.delete, write=True),
        r(RELAY + "/ping", relays.ping, write=True), r(RELAY + "/scan", relays.scan, write=True),
        r(RELAY + "/mesures", relays.measures), r(RELAY + "/mesures/{measure:int}", relays.measure),
        terminal.route(api),
    ]


__all__ = ["routes"]
