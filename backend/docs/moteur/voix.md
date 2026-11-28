# Sa voix : `persona/voix.yaml`

Toutes les phrases que le modèle lit ou qu'elle dit sans modèle, un bloc par propriétaire : consignes, sections du
prompt, cadrages, descriptions des outils, mots des humeurs. `MIKA_VOIX` en désigne une autre, pour un jumeau.

| | |
|---|---|
| Fichier | `persona/voix.yaml` (sa persona : `persona/mika.yaml`) |
| Lecture | `vocab/phrasebook.py` (`phrase`, `phrases`, `family`) ; contrôle : `python -m mika.vocab.phrasebook` |
| Gardes | `test_phrasebook`, `test_no_new_prose`, `test_her_name_comes_from_her_persona` |
| Décisions | 0071, 0208 |

## Les règles à ne pas casser

- **Pas de phrase en dur** dans les facultés et les plugins : le code demande une clé, et les trous sont stricts.
  `test_no_new_prose.py` refuse toute prose neuve écrite dans le code.
- **Son nom vient de sa persona**, jamais un « Mika » en dur.
- **Chaque outil a son `label`** à côté de sa description : il n'est pas pour elle, mais pour la personne qui lit
  ses droits dans Outils (ADR 0208).
- **Cinq textes du composeur restent dans `kernel/prompt.py`, exprès** (`TRIM_MARK`, `CONTEXT_HEADER`,
  `CONTEXT_FOOTER`, `RESUME_MARKER`, `UNTRUSTED_NOTE`) : le noyau ne lit pas la voix, et d'autres couches les lisent
  là.
- La console, la ligne de commande et les journaux techniques n'y sont pas.
