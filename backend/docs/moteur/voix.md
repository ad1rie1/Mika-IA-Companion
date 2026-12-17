# Sa voix : `persona/voix.yaml`

Toutes les phrases que le modèle lit ou qu'elle dit sans modèle, un bloc par propriétaire : consignes, sections du
prompt, cadrages, descriptions des outils, mots des humeurs. `MIKA_VOIX` en désigne une autre, pour un jumeau.

| | |
|---|---|
| Fichier | `persona/voix.yaml` (sa persona : `persona/mika.yaml`) ; en anglais, `voix.en.yaml` et `mika.en.yaml` |
| Lecture | `vocab/phrasebook.py` (`phrase`, `phrases`, `family`) ; contrôle : `python -m mika.vocab.phrasebook` |
| Textes du code | `kernel/translate.py`, `src/mika/lang/<langue>/*.json` ; la langue : `kernel/language.py` |
| Gardes | `test_phrasebook`, `test_no_new_prose`, `test_her_name_comes_from_her_persona`, `test_voices_agree`, `test_server_phrases`, `tests/english/` |
| Décisions | 0071, 0208, 0381 |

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

## Ses langues (ADR 0381)

`MIKA_LANGUAGE` choisit la langue de toute l'installation. Le français est celle du moteur ; l'anglais le suit.

- **Une phrase de sa voix s'écrit dans les deux fichiers**, sous la même clé, avec les mêmes trous. `voix.yaml` dit à
  quoi elle sert et ce que valent ses trous ; `voix.en.yaml` dit en tête comment l'anglais s'écrit (ses balises, ses
  guillemets).
- **Une phrase du code s'écrit en français.** Si le modèle la lira, elle passe par `localized(f"…")` (une table ou une
  constante : `spoken(…)`) là où elle se fait. Un outil qui refuse (`ToolResult(ok=False, …)`) et une capacité qui rend
  son compte n'ont rien à faire : le moteur traduit. Ce que seul un client lit se traduit à la sortie
  (`Translator.render`), d'après les clés de `kernel/words.py`.
- **Son anglais va dans `src/mika/lang/en/`**, la phrase française pour clé, une valeur y devenant `{0}`. En tête de
  `kernel/translate.py` : comment un trou s'accorde, se traduit à son tour ou dit une date.
- **`either(fr, en)` est réservé au noyau**, qui n'a ni voix ni catalogue. `quoted`, `numbered`, `COLON`, `counted` et
  `size_text` écrivent guillemets, numéros et nombres selon la langue : pas de « » ni de « n° » collé dans un f-string
  que le modèle lit.
- **Une variable ne porte jamais le nom d'une de ces aides** : l'appel lèverait, et la section quitterait le prompt.
- **Un texte d'une personne ne se traduit pas** (`theirs` le protège à la sortie). Un détecteur (un secret, une urgence)
  cherche les deux langues.

`tests/english/` compose de vrais prompts avec `MIKA_LANGUAGE=en` et y cherche du français ; `test_english_installation`
le lance dans un processus à part (la langue se lit à l'import).
