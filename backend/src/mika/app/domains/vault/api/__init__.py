"""L'API par personne du coffre (ADR 0329, 0187, 0310) : ``/api/moi/coffre`` — tout pour la personne connectée, rien
d'un autre sauf ce qu'on lui partage. Lire (``read.py`` : le résumé, une liste, une entrée et ses onglets, ses
cartes), ouvrir une valeur (``values.py`` : révéler, copier, le code 2FA, une carte du chat ; générer), écrire
(``write.py`` : une entrée, ses catégories), partager (``lending.py`` : les partages, les cartes, les apps), importer
(``importing.py``). Ce qu'une personne a du coffre, et ce qu'elle peut en faire : ``reach.py``.

Aucune réponse de liste ni de fiche ne porte une valeur scellée ; une valeur ne sort que par un ``POST`` de
``values.py``, à la session, et s'inscrit à l'historique de l'entrée. Le contrat : ``docs/protocole-moi/coffre.md``
(§ 16). Pas de compteur pour la barre du haut : ses demandes d'accord sont dans le chat.
"""

from __future__ import annotations

from starlette.routing import Route

from mika.app.domains.vault.api import importing, lending, read, values, write
from mika.app.me.api import MeApiBase

PATH = "/coffre"
ENTRY = PATH + "/entrees/{entry:int}"
CATEGORY = PATH + "/categories/{category:int}"
CARD = PATH + "/cartes/{ref}"


def routes(api: MeApiBase) -> list[Route]:
    r = api.route
    return [
        r(PATH, read.summary), r(PATH + "/entrees", read.entries),
        r(PATH + "/entrees/creer", write.create, write=True),
        r(PATH + "/cles-ssh/generer", write.ssh_generate, write=True),
        r(PATH + "/cles-ssh/importer", write.ssh_import, write=True),
        r(ENTRY, read.entry), r(ENTRY + "/partages", read.entry_shares), r(ENTRY + "/historique", read.history),
        r(ENTRY + "/modifier", write.edit, write=True), r(ENTRY + "/supprimer", write.delete, write=True),
        r(ENTRY + "/dupliquer", write.duplicate, write=True),
        r(ENTRY + "/favori", write.favorite, write=True), r(ENTRY + "/deplacer", write.move, write=True),
        r(ENTRY + "/niveau", write.level, write=True), r(ENTRY + "/restaurer", write.restore, write=True),
        r(ENTRY + "/reveler", values.reveal, write=True), r(ENTRY + "/code", values.code, write=True),
        r(ENTRY + "/partager", lending.share_entry, write=True), r(ENTRY + "/carte", lending.give_card, write=True),
        r(ENTRY + "/liens/{link:int}/retirer", lending.drop_link, write=True),
        r(PATH + "/categories/creer", write.category_create, write=True),
        r(PATH + "/categories/ordre", write.category_order, write=True),
        r(CATEGORY + "/regler", write.category_edit, write=True),
        r(CATEGORY + "/supprimer", write.category_delete, write=True),
        r(CATEGORY + "/partager", lending.share_category, write=True),
        r(PATH + "/partages/{share:int}/quitter", lending.quit_share, write=True),
        r(PATH + "/cartes", read.cards), r(CARD, values.card),
        r(CARD + "/reveler", values.card_reveal, write=True), r(CARD + "/code", values.card_code, write=True),
        r(CARD + "/retirer", lending.drop_card, write=True),
        r(PATH + "/generer", values.generate),
        r(PATH + "/import/apercu", importing.preview, write=True, upload=True),
        r(PATH + "/import/appliquer", importing.apply, write=True, upload=True),
    ]


__all__ = ["routes"]
