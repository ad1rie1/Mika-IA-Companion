"""La part du coffre dans la console (ADR 0329, lot D ; ADR 0310) : ses onglets dessinés (``tabs.py`` : Outils ›
Coffres), la fiche d'une entrée (``subject.py`` : où mène aussi une entrée partagée), l'onglet « Coffre » de la fiche
d'une personne et son compte (``person.py``), ce qu'ils lisent (``reads.py``), sa part de la file « À valider »
(``queue.py`` : qui décide d'une demande — seul son propriétaire —, partager durablement, sa source), sa sorte dans
Réglages › Droits — son sous-onglet, et le tableau d'une catégorie ou d'une entrée, réglé là (``rights.py``), sa
rubrique de réglages (``settings.py`` : Coffres › Paramètres), leurs gabarits (``templates/`` : les morceaux des pages
« Coffres » aussi, ``handmade/coffres/_coffres.html``) et leur feuille (``static/handmade/coffres.css``, que la fiche
d'une personne charge par sa part, ``PersonPart.styles``).

Jamais une valeur ni un identifiant ; ni Révéler ni Copier. L'opérateur ne fait que retirer (une app, un partage, une
carte) ou rendre une entrée invisible à Mika (``plugins/vault/inspect.py``).
"""

from __future__ import annotations

from pathlib import Path

from mika.app.domains.domain import ConsolePart
from mika.app.domains.vault.console.person import PERSON_PART
from mika.app.domains.vault.console.queue import QUEUE
from mika.app.domains.vault.console.rights import SORT
from mika.app.domains.vault.console.settings import sections
from mika.app.domains.vault.console.subject import KIND, VaultFiche, shared, unshared
from mika.app.domains.vault.console.tabs import TABS
from mika.inspector.ui import console_folder

console_folder(Path(__file__).parent)

CONSOLE = ConsolePart(overviews={KIND: VaultFiche()}, drawn=TABS, sections=sections, queue=QUEUE,
                      person=PERSON_PART, shared=shared, unshared=unshared, unshared_label="sur sa fiche", rights=SORT)
