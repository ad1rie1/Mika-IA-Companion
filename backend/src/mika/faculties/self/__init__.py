"""``self`` : la persona (un seul document pour toutes ses voix), le tempérament dont les autres facultés dérivent
leurs paramètres, l'estime de soi, le récit qu'elle fait d'elle-même et ses nuits.

Carte des modules (l'ordre de ses sections dans le prompt est celui de la composition, ``READING``) :

- ``faculty`` : l'état (``SelfState``), la faculté (``SELF``), le jour vécu (``day_of``, ``lived_date``,
  ``night_of``) ;
- ``params`` : ses réglages (``SelfParams``) ;
- ``records`` : ce que l'état garde (coups, efforts, actes, marques, intérêts, pistes, journaux, rêves) et les codes
  d'actes ;
- ``persona`` : le document de persona et son rendu (``load``, ``render``, ``persona_for``, le fait
  ``self.portrayed``) ;
- ``narrative`` : le récit « Je suis quelqu'un qui… », sur tout ce qu'elle sait d'elle (section ``narrative``) ;
- ``inner`` : son récit intime, à partir de ce qu'elle a vécu avec la personne qui compte le plus pour elle, et ce
  qu'elle y revoit d'elle (ADR 0391) ;
- ``autobiography`` : son regard daté sur plusieurs époques de sa vie (ADR 0446) ;
- ``company`` : devant qui ce qu'elle a écrit pour elle peut lui revenir (son journal, son récit intime) ;
- ``aspirations`` : ses directions personnelles et le travail privé qui les fait avancer (ADR 0417) ;
- ``recollection`` : les bilans plus anciens qui peuvent éclairer le choix d’un essai (ADR 0457) ;
- ``encounters`` : les lectures et projets personnels qui peuvent nourrir son récit (ADR 0450) ;
- ``experiments``, ``studies`` et ``inquiries`` : essais écrits, relectures et recherches (ADR 0426, 0428, 0429) ;
- ``motivations`` : ce que le vécu change à ses envies de compagnie et d'expression (ADR 0416) ;
- ``character`` : son caractère, écrit par le modèle d'après sa matrice et à côté de son portrait — un bloc de sa
  persona, partout où elle est injectée (ADR 0139, 0152) ;
- ``esteem`` : l'estime, ce que les autres lui disent d'elle, ses actes (section ``self_state``) ;
- ``model`` : ce qu'elle sait d'elle — tenir parole, mener au bout, voir venir, ses changements d'avis (section
  ``self_model``) ;
- ``interests`` : ce qui la passionne — ses centres d'intérêt vivants, ses pistes, sa réflexion de la nuit ;
- ``absence`` : les arrêts de son serveur, qu'elle n'a pas vécus (section ``absence``) ;
- ``greeting`` : le ton de ses bonjours (section ``greeting_tone``) ;
- ``night`` : la nuit — journal, rêves, réveil (sections ``yesterday``, ``dream``) ;
- ``inspect`` : ce que la console montre d'elle ;
- ``lines`` : ce qui se dit pareil dans le récit et dans son prompt (sans section ni réducteur) ;
- ``days`` : le calendrier vécu : où commence une journée, à quelle journée appartient une nuit, le moment de la
  journée, un instant dit en mots.
"""

from __future__ import annotations

# isort: off
from mika.faculties.self import narrative as _narrative  # noqa: F401
from mika.faculties.self import aspirations as _aspirations  # noqa: F401
from mika.faculties.self import inner as _inner  # noqa: F401
from mika.faculties.self import autobiography as _autobiography  # noqa: F401
from mika.faculties.self import inquiries as _inquiries  # noqa: F401
from mika.faculties.self import encounters as _encounters  # noqa: F401
from mika.faculties.self import recollection as _recollection  # noqa: F401
from mika.faculties.self import experiments as _experiments  # noqa: F401
from mika.faculties.self import motivations as _motivations  # noqa: F401
from mika.faculties.self import character as _character  # noqa: F401
from mika.faculties.self import esteem as _esteem  # noqa: F401
from mika.faculties.self import model as _model  # noqa: F401
from mika.faculties.self import interests as _interests  # noqa: F401
from mika.faculties.self import absence as _absence  # noqa: F401
from mika.faculties.self import greeting as _greeting  # noqa: F401
from mika.faculties.self import night as _night  # noqa: F401
from mika.faculties.self import inspect as _inspect  # noqa: F401
# isort: on
from mika.faculties.self.faculty import SELF, SelfState
from mika.faculties.self.params import SelfParams
from mika.faculties.self.persona import load, persona_for, render

__all__ = ["SELF", "SelfParams", "SelfState", "load", "persona_for", "render"]
