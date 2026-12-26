# La console : À valider

Une seule file pour tout ce qui attend une décision, sur une seule page (ADR 0177) : ce qu'elle voudrait faire sortir
de la machine, les identités à confirmer, les rapprochements. Ses onglets en sont des filtres, puis vient l'historique.

| | |
|---|---|
| Adresses | `/admin/approbations/en_attente` (Tout ce qui attend), `courriers`, `teams`, `identites`, `rapprochements`, `historique` ; la demande ouverte `?demande=`, un élément `?element=<sorte>:<clé>` ; `POST /admin/approbations` |
| Dessin | « Tout » et l'historique : `inspector/pages/approvals.py`, `app/handmade/tabs/approvals.py` ; les onglets : `app/handmade/waiting.py` (les identités) et la part de chaque domaine (`queue.py` dans `app/domains/mail/console/`, `teams/`, `contacts/`…) ; la source d'une demande : `app/handmade/approval_sources.py` |
| Moteur | `docs/moteur/noyau.md` (les effets), `docs/moteur/facultes/identity.md`, `docs/moteur/plugins/contacts.md` |
| Décisions | 0048, 0177, 0180, 0298, 0304, 0309, 0329, 0400 |

## Les règles à ne pas casser

- **La file est le seul endroit où l'on décide** des identités à confirmer et des noms à relier (ADR 0180) ; leurs vues
  sont hors de la navigation, leurs anciennes adresses mènent ici.
- **Un onglet s'inscrit par la fiche de son domaine** (`QueuePart.tabs`, un `QueueTab` : son ordre, son nom, son
  `hint`), sans retoucher ni la carte ni le menu ; l'historique vient après tous (`HISTORY_ORDER`).
- **Ce qu'une demande concerne a un seul lecteur**, côté composition (`approval_sources.about`, reçu par
  `queue.about`) : la file, la demande ouverte, sa source et l'historique le disent pareil, et l'inspecteur ne nomme
  aucun plugin. Un canal se dit « Teams », « courrier », « téléphone », jamais une personne.
- **L'accord porte sur l'empreinte du contenu vu** ; une demande bloquée dit pourquoi et désactive l'approbation ;
  seule la demande ouverte calcule son aperçu.
- **« Ce n'est pas elle » n'est jamais deviné** (ADR 0048).
- **Une demande que seul un autre décide** (le coffre de quelqu'un, ADR 0329, sa machine, ADR 0334 ; `QueuePart.deciders`) se lit sans
  Approuver ni Refuser (« Attend Léa ») : l'opérateur peut au plus l'arrêter (`decision=stop`, rien ne part) ;
  `POST /admin/approbations` refuse le reste. Une demande de son propre coffre, il la décide comme propriétaire, et
  peut la partager durablement (`QueuePart.choices`) ; sur sa propre machine, « Accorder 30 min ».
- L'accueil compte la file une fois, par son total.

## La file

- Comme un courrier : à gauche une ligne par élément (sa sorte en nom court, `CAPABILITY_LABELS` d'`app/console.py` ;
  ce qu'elle veut faire, ce qu'elle concerne, depuis quand), des puces par sorte quand il y en a plusieurs.
- À droite, la demande ouverte : sa source en liens (le brouillon et sa boîte, la conversation Teams et la réponse
  préparée, l'agenda et sa semaine, le service, le projet, l'app, la personne), puis **ce qui partira exactement** —
  son aperçu quand la capacité en déclare un, sinon ses arguments un par ligne —, la clé et le JSON sous « Détails
  techniques », une note, approuver ou refuser.
- Dessous, son historique : l'épisode qui l'a proposée, les dernières décisions du même genre et comment elles ont
  tourné (`?sorte=`). Après une décision, la suivante s'ouvre.

## Identités à confirmer, noms à relier

- Leurs faits (qui se présente comme qui ; qui a parlé du nom, qui le porte), leur source, un homonyme en bandeau ;
  leurs actions déjà orientées (s'en porter garant, la démentir ; relier ; « C'est elle ») ou en boutons (« Ce n'est
  pas elle »). Chacune ramène à la file.

## Rapprochements (ADR 0298, 0304, 0400)

- Deux fiches de l'annuaire au même nom sans identifiant commun (`ContactsPort.suggestions`), côte à côte, et pourquoi
  elles se ressemblent, avec l'avis du juge quand il en a un (ce dont il est sûr s'est fait d'office) : « La même
  personne : réunir » (`contacts.rapprocher`) ou « Deux personnes différentes » (`contacts.ecarter`).
- Un prénom seul à qui le juge n'a trouvé personne n'y est pas : il attend un indice. On le réunit quand même depuis
  sa fiche, par « C'est la même personne que… ».
- Une personne dont on lui a parlé que porte quelqu'un qui lui parle (`waiting_names`) : « La même personne :
  relier… » (sa fiche, « C'est la personne dont on lui a parlé » pré-rempli ; l'événement `identity.name_bound`, et la
  collecte relie la fiche du nom) ou « Deux personnes différentes » (`identity.ecarter_nom`).

## Historique des autorisations (`historique`, `app/handmade/tabs/approvals.py`)

- Une entrée par demande tranchée : ce qu'elle voulait faire (relu au journal), la capacité, ce qu'elle concerne, la
  décision (qui, la note) et son exécution, dans l'ordre. Des puces par sorte (`?sorte=`), l'issue en bouton à choix
  (`?issue=`) ; un filtre qui écarte beaucoup lit le journal par lots et dit que la recherche continue.
