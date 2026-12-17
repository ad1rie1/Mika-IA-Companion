# La console : Système

« La machine tient-elle ? » Une seule destination, dont le menu range les pages en trois colonnes, Surveiller,
Journaux et Anatomie (`MenuLink.column`, ADR 0202) ; le fil d'Ariane et la recherche les disent (« Système /
Journaux »).

| | |
|---|---|
| Adresses | `/admin/systeme/<page>` ; ses gestes : `POST /admin/systeme/sorties`, `POST /admin/systeme/etat`, `POST /admin/systeme/processus` |
| Dessin | les vues `inspector/pages/system.py` et `inspector/pages/diagnostics.py` ; les pages dessinées `app/handmade/tabs/system.py` |
| Moteur | `docs/moteur/noyau.md` (le journal, le temps, les effets, les gestes), `docs/moteur/commandes.md` |
| Décisions | 0177, 0202, 0234, 0285 |

## Les règles à ne pas casser

- **Chaque page dessinée lit tout dans les blocs de sa vue**, calculés une fois : la même source pour la page, son
  repli et la console en MCP (le rapport de santé, la file de sortie, la période des appels).
- **« À traiter » a une seule définition** (échoué, orphelin, périmé, interrompu), dans `runtime/effects.py`, que le
  badge et le contrôle de santé comptent aussi.
- **Chaque effet du registre composé a un nom** (`EFFECT_LABELS`, `EFFECT_FAMILIES` d'`app/console.py`, lus par
  `Names.effect`) : un test d'architecture le veut.
- **Les gestes sont audités** : « Réessayer maintenant » (`console.systeme.reessayer`), « Reconstruire »
  (`console.systeme.reconstruire`), « Relancer », « Marquer comme vu ».
- Jamais « Réessayer » sur un processus retenu pour une rafale, ni « Reconstruire » sur une tranche volatile, qui ne se
  rejoue pas.

## Surveiller

- **Santé générale** (`sante`, `inspector/pages/diagnostics.py::health_page`) : le verdict, ses tuiles (en panne
  d'abord), chacune avec son constat et un lien vers son diagnostic ; les contrôles, puis Sauvegardes et Anomalies
  depuis le démarrage, que la sonde publique `/health` ne voit pas ; ses projections
  (`app/handmade/tabs/system.py::projections`).
- **Processus** (`processus`) : ceux qui échouent d'abord ; « Réessayer maintenant » (ADR 0234, `Scheduler.retry_now`)
  sur un processus en échec qui n'est pas en cours : son recul effacé, il repart à sa prochaine échéance.
- **Anomalies** (`anomalies`) : les tranches corrompues, chacune avec « Reconstruire » (`Mind.rebuild`, sans arrêter
  les ajouts ; utile seulement une fois le réducteur corrigé) ou la commande `mika rebuild`, serveur arrêté ; ce qui a
  échoué dans ses facultés et à l'arbitre ; les traces du journal, jour par jour.
- **File de sortie** (`sorties`, `app/handmade/tabs/system.py::outbox`, `inspector/pages/system.py::sorties`) : le
  chemin de ce qui part ; À traiter (Relancer / Marquer comme vu, l'erreur, que faire selon sa sorte) ; ce qui part,
  par sorte ; les derniers départs, filtrés par état.
- **Moteur des modèles** (`passerelle`) : chaque fournisseur, ses créneaux, son quota, ses 24 dernières heures ; qui
  sert quoi en vrai, avec l'effort réglé (ADR 0285) ; une seconde passe sans modèle se dit à part, sans alarme.
- **Appels et coûts** (`appels`) : une période en bouton à choix (`?periode=`) ; les rôles qui échouent, la période en
  barres, où va le coût (par rôle, modèle, fournisseur), tous les appels, le détail par jour. « Rejouer avec… » a son
  rôle à part, `trial`.
- **Stockage et sauvegardes** (`stockage`, `app/backup.py` : `place`, `overview`) : ses bases et ses dossiers, ce que la
  sauvegarde fait de chacun, la dernière sauvegarde et la dernière vérification, les archives gardées, et les commandes
  pour sauvegarder, vérifier, restaurer, écrites avec ses vrais dossiers.

## Journaux

- **Journal d'événements** (`chronologie`) : jour par jour, une ligne par événement ; un geste audité
  (`runtime.operated`) dit lequel et qui l'a fait ; les familles en puces qui filtrent (`?type=<préfixe>.`) ; paginé
  dans les deux sens. Pour un PDF récupéré sur le Web (`mcp.fetched`), la fiche nomme son adresse d’origine.
- **Gestes audités** (`operations`) : ce que les opérateurs ont fait dans la console, et chacun depuis son espace —
  qui, le geste sous son titre, d'où (`runtime/operations.py::origin`), sur quoi, l'issue ; « depuis » en bouton à
  choix (`?depuis=`).
- La colonne mène aussi à Réglages › Historique des réglages et à À valider › Historique des autorisations, qui restent
  dans leur rubrique.

## Anatomie

- **Diagnostic avancé** (`etat`) : l'ensemble de ses tranches, puis une faculté par sous-onglet — « Reconstruire »,
  ses faits lus maintenant, sa tranche en JSON.
- **Contributions** (`contributions`) : ce que chaque faculté publie, écoute, fournit, ses processus, outils,
  capacités, fiches, actions ; une seule lecture du registre (`inspector/pages/system.py::contributions_of`).
- **Toutes les vues** (`vues`) : l'index des vues, par destination, sur les fiches, par faculté (`#vues-de-<faculté>`),
  cachées ; la page d'attache des vues sans destination et la cible de la recherche pour les vues brutes.
- **Simulations** (`simulations`) : au menu seulement si le serveur a un dossier de rapports (`serve --reports`) ;
  sans dossier, comment en faire un.
