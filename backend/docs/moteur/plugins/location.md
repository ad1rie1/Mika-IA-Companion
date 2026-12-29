# Le plugin `location` : où est la personne

Où est la personne qui lui écrit, quand son téléphone le lui dit : la trame `where`, application ouverte, si elle
l'a permis.

| | |
|---|---|
| Plugin | `plugins/location/` (l'outil `location_where`) |
| Domaine | `app/domains/maps/` (`port.py` : la position que donne un téléphone ; la console : Ses sens › Localisation) |
| Protocole | `docs/protocole-chat.md` (la trame `where`) |
| Guidage | `docs/protocole-moi/carte/guider.md` |
| Décisions | 0119, 0403 |

## Les règles à ne pas casser

- **Une mesure ne lance aucune conversation.** Le lieu se consulte par `location_where` en tête-à-tête avec la
  personne authentifiée. En initiative, il faut aussi son accord explicite et une mesure récente. L'état du trajet
  partagé suffit quand il est connu. La section `journey` ne contient ni adresse ni coordonnées.
- **Le trajet en cours** se lit par `location.journey(adresse)`. Le guidage ou un déplacement rapide probable
  retarde les prises de nouvelles ordinaires. L'arrêt ne confirme aucune arrivée. La garde de l'initiative vérifie
  à l'envoi que la situation tient encore, sans invalider une décision au seul renouvellement du guidage.
- **Des contenus personnels** : coordonnées et nom du lieu (`location.located`), effacés quand elle coupe le partage
  (`location.cleared`) ou qu'on oublie la personne.
- **Chaque regard se voit** : `location:<seq>` attaché à son message (`ToolResult.attach`), une petite bulle dans
  l'écran.
- **Le fait `location.fix(adresse)`** donne sa dernière position à qui cherche « ici » (le plugin `trips`), sous les
  droits de `location_where`.
