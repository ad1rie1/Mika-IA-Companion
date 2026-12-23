# Les bancs de mesure et la sonde

Les bancs (`tools/`) mesurent le vrai modèle, hors de la suite de tests. Ils passent par la CLI Claude Code, avec
`claude-haiku-5-5` par défaut. Depuis `backend/` :

```bash
PYTHONPATH=src .venv/bin/python tools/<banc>/banc.py [modèle] [parallèle] [sortie.json]
```

| Banc | Ce qu'il mesure |
|---|---|
| `tools/banc_lecture/` | La lecture `[EN_FACE]`. |
| `tools/banc_temperament/` | La balise suit chaque profil. |
| `tools/banc_conversation/` | Des conversations vécues par le vrai noyau, jugées sur 100 (ADR 0112). |
| `tools/banc_travail/` | Le travail sur un projet demandé, au regard de la demande (ADR 0145). |
| `tools/banc_profil/` | Une matrice de personnalité face à ses étalons (ADR 0156). |
| `tools/banc_memoire/` | Le rappel, sur une base ou deux : ses proches et le monde (ADR 0110). |
| `tools/banc_plongements/` | Quel modèle de plongements retrouve le mieux ses souvenirs en français, et à quel prix. |

## Les règles à ne pas casser

- **Tout changement de sa voix se mesure au banc de conversation.**
- **Une mesure réelle coûte cher** : de 60 à 160 appels Opus par scénario au banc de travail, quelques centaines
  pour une vie au banc du profil. On la demande d'abord.
- **Une mesure périmée s'efface et se refait** sous le même nom.
- **Après une sonde réelle, on corrige tout ce qu'elle montre**, puis on revalide en réel.

## Le banc de conversation (ADR 0112)

- Le vrai noyau (sa voix en Sonnet par la CLI, effort high) face à un Adrien simulé (Haiku), jugé par Opus : un
  score sur 100, des scénarios réservés.
- Chaque mesure tourne sur une copie figée du code (`--variante`, `--profil`, `--voix api:sonnet`).
- `balises.py MESURE…` relit, sans appel au modèle, les balises d'émotion d'une mesure, et dit combien de réponses
  sont assez dures pour lui laisser un remords (ADR 0283, 0384). À refaire quand le modèle de sa voix change.

## Le banc de travail (ADR 0145)

- Le vrai noyau, sa voix en Opus par la CLI ; une Adrien simulée (Haiku) qui suit une fiche d'intention cachée ; la
  Forge réelle, sur des sources figées ; un juge Opus qui note le plan (/30), le travail (/50) et le suivi (/20).
- `--sec` fait tout tourner sans modèle ni réseau.

## Le banc du profil (ADR 0156)

- Il applique une matrice de personnalité (un profil, ou un YAML) au vrai noyau et lui fait vivre la semaine de ses
  étalons, `tools/banc_profil/etalons/` : tout en Opus, effort moyen, par la CLI.
- Chaque message est jugé dès qu'il part, contre son caractère et l'étalon écrit à la main. Un écart est
  diagnostiqué depuis la trace de l'appel qui l'a écrit (`call_id`), passage cité.
- `--sec` le fait tourner sans modèle.

## La sonde

`mika sim sonde --semaine 1|2` fait vivre une semaine au vrai modèle configuré. Elle refuse `claude_code`.
