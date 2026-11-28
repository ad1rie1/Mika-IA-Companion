# La console : composants communs et langage de la Forge

Ce que les vues des facultés et des plugins déclarent (des blocs), comment la console les rend, et ce qu'une app de la
Forge en reprend par son enveloppe JSON.

| | |
|---|---|
| Blocs | `kernel/inspect.py` |
| Rendu | `inspector/render.py` ; `inspector/templates/_cells.html`, `_forms.html`, `_navigation.html`, composés par `_blocks.html` |
| Forge | `plugins/forge/envelope.py` (l'enveloppe, version 2 conservée) ; les filtres d'une app dans son `manifest.yaml` (`params`) |
| Garde | `tests/architecture/test_console_paths.py` |
| Décisions | 0216, 0217 |

## Les règles à ne pas casser

- **Un état se lit dans la clé, jamais dans le mot affiché** : une étiquette (`Badge`) porte sa clé (`key`), jamais
  affichée, qu'un onglet dessiné lit par `key_of` (`app/handmade/tabs/__init__.py`). Un seuil partagé avec la vue
  (`GRUDGE_FROM`, `faculties/affect/inspect.py`) se lit de même à la part de la jauge.
- **Une faculté ou un plugin vise par un lien (`Ref`), jamais par une adresse** (ADR 0216) : une vue, une fiche,
  `Ref.settings`, `Ref.approvals`, `Ref.download` ; `back_to` dit où revenir. Seuls `Ref("local", …)` (la console
  elle-même) et `Ref.url` (le dehors) portent une adresse.
- **`render.href` fait les adresses** : une vue rangée au menu mène à son onglet ; `/facultes/` ne sert qu'aux vues
  hors du menu et aux anciens liens. Aucune faculté ne garde de vue pour une ancienne adresse (ADR 0217).
- **`subject_url`** (`inspector/pages/subjects.py`) est la seule aide pour écrire l'adresse d'une fiche,
  `subject_url_key` pour y relire une clé.
- Chaque occurrence d'un formulaire a son propre identifiant, même si l'action paraît plusieurs fois.
- **Une app ne fournit ni HTML ni JavaScript** : le HTML brut reste au lecteur natif nettoyé.

## Les blocs et leurs options

- `Workspace` (navigation latérale et contenu), `Toolbar`, `ActionSlot.presentation="button"` (le formulaire à la
  demande), `Text.secondary` (un aperçu), `Prose.reading` (un document lisible) : aussi dans le JSON de la Forge.
- `Table.layout` et `Column.role` présentent une table en fiches ou en fil ; `Column.detail=True` range une information
  dans le détail de la ligne (dans une app : `{"label": "Identifiant", "detail": true}`).
- `Head.action_tabs` limite les commandes d'une fiche aux onglets où elles servent.
- Un téléchargement natif se déclare par le propriétaire de la fiche (`Faculty.download`) et passe par la route
  commune authentifiée (`/admin/telecharger/<sorte>/<clé>`) : nom nettoyé, téléchargement forcé, sans cache.

## La pagination

- Sans pagination explicite, chaque table reçoit une page et un compteur, même vide ; un historique à curseur dit que
  son total est inconnu.
- Une vue de la Forge à plusieurs grandes collections nomme chaque pagination (`page` reste accepté) ; l'app lit
  `params.get("page_articles", 1)`, borne le numéro, découpe ses données. Ces paramètres sont des entiers bornés par
  l'hôte, gardés dans les liens et réservés à la pagination.

```json
{"type": "table", "title": "Articles", "columns": ["Titre"], "rows": [["Un article"]],
 "pagination": {"param": "page_articles", "page": 1, "total": 51, "per_page": 25}}
```

- Les filtres d'une app (`manifest.yaml`, `params` : recherche, entier, liste, booléen) sont rendus par l'hôte ; le
  formulaire garde l'app et la vue et repart de la première page.
