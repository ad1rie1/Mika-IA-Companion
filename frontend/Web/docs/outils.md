# L'écran Outils : ce que Mika peut faire pour toi

« Tes droits » : la matrice même du moteur, ressource par ressource, chaque outil par canal et par moment, et
pourquoi. « Services » : ceux dont elle se sert pour toi, ceux que tu as branchés et ceux qu'on te partage. Les
réglages de tes services (Services MCP) s'écrivent ici et se montrent dans Paramètres.

| | |
|---|---|
| Code | `src/screens/outils/` : `index.ts` (l'écran), `matrix.ts` (la matrice et les lignes de « Services », pur), `words.ts` (les mots des services, pur) ; ses réglages : `settings.ts` ; « Tes agendas » vient de `screens/agenda/rights.ts` |
| API | `src/api/rights.ts` (la matrice, que Teams et Paramètres lisent aussi), `src/api/mcp.ts` (les services) |
| Protocole | `backend/docs/protocole-moi/outils.md` (§ 6) ; les services : `backend/docs/protocole-moi/services-mcp.md` (§ 8) |
| Maquette | `maquette/ecrans/outils.js` |
| Décisions | 0129, 0187, 0192, 0207, 0208, 0209, 0219, 0236, 0308, 0309 |

## Les règles à ne pas casser

- **Une case est la décision même du moteur** (ADR 0187) : le client la montre, il ne la recalcule jamais.
- **Chaque outil se nomme pour la personne** : son libellé déclaré (`label`, ADR 0208), sinon tiré de sa description
  (`matrix.ts::labelOf`).
- **Les chiffres comptent des outils, chacun une fois** (ADR 0209).
- **Ses accords se décident dans le chat** : le chapeau le dit, et mène à Teams et à Mail pour ses brouillons. Pas
  d'onglet « Accords » tant qu'aucune route ne rend ses cartes et ses décisions.
- **Un agenda qu'on te partage n'a pas son tableau ici** : il est à son propriétaire. Qui, par où, quand et l'ordre
  des lignes restent à la console.
- **Les en-têtes secrets d'un service ne suivent pas une adresse qui mène à un autre serveur** (ADR 0236) : la fiche
  les redemande sous leur champ avant l'envoi, ou propose « Retirer ses en-têtes ».

## Tes droits

- Une ressource par tableau, ses outils en lignes, chaque canal et chaque moment en colonnes. Une case dit pourquoi :
  la part de la ligne qui la concerne ; pour une opératrice, la ligne même et sa page dans la console (ADR 0209).
- Tes comptes disent la règle d'envoi qui vaut pour eux (ADR 0207) ; leurs outils sont ceux de leur famille.
- Le pourquoi d'une case d'app redit la ligne de son app ou de son projet (ADR 0219).
- Sur un téléphone, on choisit le canal dont la colonne se lit.
- **« Tes agendas »** (ADR 0309, `#outils/droits/ag:<agenda>`), sous les ressources : le tableau de chaque agenda à
  toi, réglé ici case par case (`docs/agenda.md`).

## Services

- Ceux de Mika qui te sont ouverts : celui du système (« Le web »), sous un titre et un but écrits pour toi ; ceux de
  l'opératrice, sans leur but (la ligne de son catalogue, écrite pour Mika).
- Les tiens et ceux qu'on te partage, avec leur état et leur but, même sans case ouverte.
- « Brancher un service » mène à `#parametres/mcp/+brancher`.

## Les réglages (Paramètres › Services MCP, `settings.ts`, ADR 0192)

- Ses services distants, par une adresse https, à elle seule : en brancher un (il naît avec une seule ligne d'accès,
  la sienne), le tester, le régler, le retirer ; ses lignes d'accès, en lecture.
- Régler chacun de ses outils : coupé, il lit, il agit (ADR 0129) ; un outil nouveau ou changé attend son choix.
- Ceux qu'on lui partage (ADR 0188), en lecture, sous « Partagé avec toi ».
- Le direct : le sujet `settings` relit ce que l'écran montre.
