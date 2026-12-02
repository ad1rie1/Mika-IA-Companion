# L'écran Outils : ce que Mika peut faire pour toi

Une rubrique du tiroir (ADR 0235), trois onglets qui se remplacent sans s'empiler : Droits (la matrice même du
moteur, un canal à la fois), Services (ceux qui lui sont ouverts pour toi), Accords (où ils se décident). Ouvert
depuis un autre écran (« Comment ça part » de Teams, la règle d'envoi de Paramètres), la flèche y ramène.

| | |
|---|---|
| Code | `app/src/main/java/fr/qwartz/mika/ui/tools/` : `ToolsScreen.kt` (les onglets, `Route.Tools(tab)`), `RightsTab.kt`, `ServicesTab.kt`, `ToolSheets.kt`, `McpPages.kt` (Paramètres › Services MCP ; son jeton pris dans le Coffre : `McpVault.kt`) ; « Tes agendas » : `app/src/main/java/fr/qwartz/mika/ui/agenda/AgendaRightsScreen.kt` |
| Données | `app/src/main/java/fr/qwartz/mika/data/moi/tools/` (`ToolsApi`, `ToolsRules`, `ToolsSettingsRules`) |
| Protocole | `backend/docs/protocole-moi/outils.md` (§ 6) ; les services : `backend/docs/protocole-moi/services-mcp.md` (§ 8) |
| Le web | `frontend/Web/docs/outils.md` |
| Décisions | 0208, 0209, 0219, 0235, 0308 |

## Les règles à ne pas casser

- **Une case est la décision même du moteur, pour toi** : l'app la montre, elle ne la recalcule jamais.
- **Une seule colonne se lit à la fois** (ADR 0209) : « Par où » choisit le canal (l'app Android d'abord), retenu le
  temps de la session.
- **Chaque outil se nomme pour toi** (ADR 0208) : son libellé, sinon la première proposition de sa description ; son
  nom de code n'est que dans sa feuille, « Ce qui décide ».
- **Un compte ne recopie pas les outils de sa famille** (ADR 0209) : il dit la règle d'envoi qui vaut pour lui
  (`rules`) et mène à sa page de Paramètres.
- **« Voir dans la console »** n'est offert qu'à une opératrice et n'ouvre qu'une page `/admin/…` du serveur de la
  session (`ToolsRules`).

## Ce qui diffère du web

- Comme le web pour la matrice, « Ce qui décide », « Tes agendas » et les services : `frontend/Web/docs/outils.md`.
- Un canal à la fois, choisi dans une feuille, là où un grand écran montre toutes les colonnes.
- Un onglet **Accords**, qui dit où ils se décident (le chat), combien attendent, et où se relit ce qu'elle prépare
  (Mail, Teams) ; pas de liste, aucune route ne rend l'historique des décisions.
- Pas fait : la recherche d'un outil et le menu des ressources. La Position reste parmi ses propres outils, là où la
  matrice la range (pas de groupe « Ce téléphone » comme dans la maquette).
