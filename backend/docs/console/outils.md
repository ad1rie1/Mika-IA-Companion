# La console : Outils

« Que peut-elle faire, et pour qui ? » : Ses outils (les siens, ceux venus d'ailleurs, ce que tu prêtes à un agent), les
Apps forgées, les Coffres et les Serveurs (leur fiche à part : `docs/console/outils/serveurs.md`).

| | |
|---|---|
| Adresses | `/admin/outils/tous`, `/admin/outils/serveurs`, `/admin/outils/expose`, la roue `/admin/outils/parametres` ; la fiche d'un outil `?outil=<nom>`, d'un serveur (`serveur`), d'une app (`app`) ; `/admin/apps/apps` ; `/admin/coffres` et ses onglets, sa roue `/admin/coffres/parametres`, la fiche d'une entrée `/admin/fiche/coffre/<propriétaire>~<clé>` |
| Dessin | `app/handmade/tabs/tools.py` ; les tableaux des familles `inspector/pages/families.py`, ce qu'elle peut faire et ce que tu prêtes `inspector/pages/tools.py` ; un serveur `app/domains/tools/console/subject.py`, sa connexion `app/domains/tools/console/settings.py` ; les apps `app/domains/forge/console/tabs.py` |
| Moteur | `docs/moteur/plugins/mcp.md`, `docs/moteur/plugins/web.md`, `docs/moteur/plugins/forge.md` |
| Coffres | `app/domains/vault/console/` (ses onglets `tabs.py`, la fiche `subject.py`, la fiche d'une personne `person.py`, À valider `queue.py`, Réglages › Droits `rights.py`, sa roue `settings.py`) ; ses vues et ses gestes `plugins/vault/inspect.py` ; moteur `docs/moteur/plugins/vault.md` |
| Décisions | 0064, 0066, 0122, 0123, 0126, 0128, 0129, 0130, 0131, 0133, 0134, 0184, 0192, 0206, 0208, 0304, 0329 |

## Les règles à ne pas casser

- **La console lit ce que le moteur exécute** : ce qu'un outil fait devant chacun est la règle du moteur (la porte
  d'offre, `access_for`) appliquée à des personnes types, jamais une recopie de ses règles.
- **Un tableau naît du minimum vital que le code déclare** (`owner_only` : à toi et elle seule ; sinon à tout le monde
  et elle seule) ; « Revenir au minimum vital » ; un avertissement quand il descend en dessous. Chaque bouton envoie
  tout le tableau (`POST /admin/outils/familles/regler`).
- **Un service branché est fermé tant qu'aucune ligne d'accès ne l'ouvre** ; les lignes se lisent de haut en bas, comme
  un pare-feu, et la dernière, obligatoire, est le comportement par défaut (ADR 0131).
- **Un outil nouveau ou changé chez son service est suspendu** jusqu'à ce qu'on le revoie (« À regarder »).
- **Un serveur du système** (la recherche web, `ServerStatus.plugin`, ADR 0066) ne se règle pas comme un serveur
  ajouté : seuls ses accès se règlent sur sa fiche ; « Régler son plugin » mène à ses paramètres.
- **Le nom d'un serveur est fixe** : il entre dans le nom de ses outils.
- **Un jeton se montre une seule fois** (celui de la console prêtée, ceux des outils prêtés).

## Ce qu'elle peut faire (`tous`, ADR 0134)

- Ses outils internes, une famille (un lot) par sous-onglet : chaque outil avec son libellé (`ToolSpec.label`,
  ADR 0208 ; un outil venu d'ailleurs, par sa description), lit ou agit, sa fiche ; la recherche (`?q=`), `?lot=`.
- Le tableau de la famille : qui, par où, quand, un outil qui lit, un outil qui agit, ce qu'elle en garde. Une case
  grisée (🔒) dit ce que l'outil ne sait pas faire ou ce qui n'a pas de sens pour lui. `?famille=` ouvre un tableau.
- Le dernier sous-onglet : le texte exact que son prompt porte sur ses outils, situation par situation.
- **La fiche d'un outil** (`?outil=<nom>`) : où elle peut s'en servir, par ses droits ; ce qu'elle lit de lui (sa
  description citée telle quelle) ; ses arguments, ses derniers appels. Quand le port qu'il attend n'est pas prêt, la
  raison et « Pour l'offrir : » (`NEED_LABELS`, `app/console.py`) ; pour un outil qui ne clôt pas sa boucle, « Sa
  place » (`POST /admin/outils/place/regler`, audité, ADR 0123).

## Venus d'ailleurs (`serveurs`)

- Les services branchés — à qui (elle, ou la personne qui l'a branché sous son compte, ADR 0192), leur état, les outils
  servis et proposés, ce qui est à revoir, avec qui —, « À qui » en bouton à choix (`?qui=`) ; puis les outils que ses
  apps lui donnent. « Brancher un service » dans la barre de titre ; une alerte dit un service qui ne sert à personne.
- **La fiche d'un serveur** : En bref (son état, ses lignes d'accès, ce qu'elle en lit, pour qui et quand), Accès aux
  outils (les lignes : qui, par où, quand, lire, agir, ce qu'elle en garde ; ADR 0133, 0184), Ses outils (« À
  regarder », puis ce que chaque outil fait devant qui, une ligne dépliable sur son réglage) ; sous « Le détail »,
  État (« Tester la connexion ») et Appels.

## Paramètres (la roue, ADR 0206)

- Chaque serveur a sa page : à quoi il sert pour elle (obligatoire), quand s'en servir, actif ; à une adresse (URL,
  jeton scellé) ou sur cette machine (commande, arguments, variables secrètes scellées, réseau, dossiers partagés) ;
  en main ; bornes. Qui peut quoi se règle sur sa fiche. Les serveurs du système n'ont pas de page ici.

## Prêter à un agent (`expose`)

- La console en lecture : créer, renouveler ou fermer son jeton (avec sa ligne `claude mcp add`), l'ouvrir au réseau
  ou l'y fermer (ADR 0126), choisir ce qu'elle montre (pages, vues, fiches, « pourquoi », la file À valider avec l'avis
  du juge des rapprochements, ADR 0304). `POST /admin/outils/exposer`.
- Ses outils prêtés : des points `/mcp/pret/<nom>` à déclarer (`?nouveau`), régler (`?pret=<nom>` : lecture seule ou
  non, ses outils), renouveler, retirer. La ligne `claude mcp add-json` règle aussi le délai de l'agent : un acte sur
  accord attend la carte (ADR 0394). Le point ne sert que cette machine : d'une autre, par un tunnel SSH. Replié en bas, le relais MCP du moteur Claude Code.

## Apps forgées (`/admin/apps`)

- Le catalogue en tuiles, comme un lanceur (une app cassée dit sa raison), une recherche, la bascule « Tableau ».
- **La fiche d'une app** : État, Vues, Réglages, Code, Base, Journal, Vécu, Accès. La maintenance est sur État et Code
  (activer, recharger, revenir à la version précédente, vider sa base…) ; Vues garde les actions de l'app, Réglages sa
  configuration.
- Les vues d'une app gardent le rendu de la console : elle déclare son interface par un contrat
  (`docs/console/composants.md`).

## Coffres (`/admin/coffres`, ADR 0329)

Le coffre de chacun, **sans aucune valeur ni identifiant** : ni mot de passe, ni clé, ni note, ni champ (même en clair),
ni identifiant de connexion ; ni Révéler ni Copier. La clé pour le code (`edf`) se montre : elle sert à l'opérateur.

- **Tous les coffres** : un seul bandeau (une app que le site refuse), la bande de chiffres, un coffre par personne en
  colonnes (ses catégories et leur niveau, ce qu'elle partage et reçoit, ce que Mika en a fait sur 30 jours, ce qui
  attend un accord). **Entrées** : « Les entrées de » (`?qui=`), la recherche (`?q=` : nom, clé, site), la vue en bouton
  à choix (`?vue=` : toutes, partagées, à revoir). **Ce qu'elle en fait** : « Pour », la période (`?periode=`), en
  sous-onglets ses envois, ses refus, les accords, les cartes passées. **Apps et services** : ce qui est accepté
  (`?sorte=`), ce qui est demandé.
- **La fiche d'une entrée** : Vue d'ensemble (ce qu'elle contient — ce qui est scellé, ce qui ne se montre pas ici —,
  où elle peut partir, ce que Mika en fait, ses derniers usages), Qui s'en sert, Partages, Historique (`?quoi=`),
  Droits ; « Régler ses droits » mène à Réglages › Droits › Coffres.
- **L'opérateur ne fait que retirer** : une app ou un service d'une entrée (`vault.retirer_app`), un partage
  (`vault.retirer_partage`), une carte (`vault.retirer_carte`) ; ou rendre une entrée invisible à Mika
  (`vault.rendre_invisible`, sous « ⋯ »). Chaque geste passe par le magasin à son nom, par la console : l'historique de
  l'entrée et le direct suivent. Il ne donne aucun accès, ne révèle rien, ne change aucune valeur.
- **Sa roue** (Paramètres) : l'historique, révéler et copier, faire passer, importer, les catégories d'un compte neuf,
  la santé, la demande d'accord du plugin.
- La console en MCP sert ses vues (`mika__vue`) : les mêmes lectures, sans valeur ni identifiant.
