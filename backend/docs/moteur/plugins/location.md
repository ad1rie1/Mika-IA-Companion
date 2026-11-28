# Le plugin `location` : où est la personne

Où est la personne qui lui écrit, quand son téléphone le lui dit : la trame `where`, application ouverte, si elle
l'a permis.

| | |
|---|---|
| Plugin | `plugins/location/` (l'outil `location_where`) |
| Domaine | `app/domains/maps/` (`port.py` : la position que donne un téléphone ; la console : Ses sens › Localisation) |
| Protocole | `docs/protocole-chat.md` (la trame `where`) |
| Décisions | 0119 |

## Les règles à ne pas casser

- **Ce n'est pas un signal** : elle ne le remarque pas, rien n'en naît, aucune section ne le montre. Elle le regarde
  par `location_where` (`REPLY` seulement), en tête-à-tête avec une personne authentifiée, et seulement sa position
  à elle.
- **Des contenus personnels** : coordonnées et nom du lieu (`location.located`), effacés quand elle coupe le partage
  (`location.cleared`) ou qu'on oublie la personne.
- **Chaque regard se voit** : `location:<seq>` attaché à sa réponse (`ToolResult.attach`), une petite bulle dans
  l'écran.
- **Le fait `location.fix(adresse)`** donne sa dernière position à qui cherche « ici » (le plugin `trips`), sous les
  droits de `location_where`.
