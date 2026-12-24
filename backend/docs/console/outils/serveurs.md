# La console : Outils › Serveurs

« Sur quelles machines, et que s'y passe-t-il ? » : les machines de chacun, ce qu'elle y fait, les sessions et leurs
écrans, les commandes, les clés d'hôte — **sans aucun secret**. Un compte se dit par son identifiant et par le nom de
son entrée du coffre, jamais par une valeur ; ni mot de passe, ni clé, ni ce qu'on tape.

| | |
|---|---|
| Adresses | `/admin/serveurs/machines`, `…/en-cours`, `…/sessions`, `…/commandes`, `…/cles`, `…/relais` (`…/relais/nouveau`, `…/relais/<n>/zip`), la roue `/admin/serveurs/parametres` ; l'onglet « Serveurs » d'une personne ; Réglages › Droits › Serveurs (`#d-serveurs`) et Partages (`#d-partages`) |
| Fiches | d'une machine `/admin/fiche/machine/<propriétaire>~<clé>`, d'une session `/admin/fiche/session/<n>`, d'un relais `/admin/fiche/relais/<n>`, d'une mesure `/admin/fiche/mesure/<n>` |
| Dessin | `app/domains/bastion/console/` : les onglets `tabs.py`, la fiche d'une machine `machine.py`, d'une session `session.py` (son écran rejoué, `app/domains/bastion/console/static/handmade/serveurs.js`), la fiche d'une personne `person.py`, À valider `queue.py`, Réglages › Droits `rights.py`, la roue `settings.py`, ce qu'ils lisent `reads.py` |
| Relais | `relays.py` (l'onglet, la fiche d'un relais et d'une mesure), `relay_pages.py` (déclarer, un nouveau zip) |
| Vues et gestes | `plugins/bastion/inspect.py`, `inspect_relays.py` pour les relais (les mêmes lectures en MCP, `mika__vue`) |
| Moteur | `docs/moteur/bastion.md`, `docs/moteur/relais.md`, `docs/moteur/plugins/bastion.md` ; l'API par personne `docs/protocole-moi/serveurs.md` |
| Décisions | 0176, 0206, 0228, 0316, 0331, 0332, 0333, 0334, 0392 |

## Les règles à ne pas casser

- **Jamais une valeur du coffre** : ni dans une page, ni dans un écran rejoué (enregistré déjà masqué), ni dans un
  aperçu de la file. Un repère d'injection nomme l'entrée.
- **L'opérateur ne fait que retirer ou fermer** (ADR 0334) : fermer une session ouverte (ou toutes celles d'une
  machine), couper son rebond, retirer la validation d'une procédure, remettre une clé d'hôte à confirmer, retirer un
  partage, rendre une machine invisible pour elle, ouvrir ou refermer le réseau local d'une machine. Chaque geste est
  une action du plugin, confirmée, auditée à son nom. Il ne donne aucun accès, sauf le réseau local qu'il ouvre
  (ADR 0331) ; il ne confirme pas une clé d'hôte (son propriétaire seul).
- **Un relais, c'est lui qui le gère** (ADR 0392) : il le déclare pour quelqu'un, en télécharge le zip, règle ce
  qu'elle peut y faire, mesure, le retire. Il ne le met sur aucune machine : c'est à la personne, depuis son espace.
- **La clé d'un relais n'est dans aucune page.** Elle ne part que dans le zip, en réponse au formulaire qui la tire.
  Un refus ne déclare rien et rend ce qui était saisi. En http hors du réseau local, il n'y a pas de zip.
  L'adresse du serveur que porte le zip vient du formulaire, jamais d'un lien.
- **Seul le propriétaire décide** d'un accord sur sa machine : la file À valider montre la demande à l'opérateur, dit
  qui décide, et ne lui offre « Accorder 30 min » que sur ses propres machines. Ce qu'elle tape dans le shell d'une
  personne (ADR 0343), c'est cette personne qui en décide, pas le propriétaire, jamais pour 30 min : la file et la
  fiche de la personne le disent (« attend l'accord de » elle), et la session nommée est celle où elle tape.
- **Le tableau d'une machine se règle par son propriétaire** : dans Réglages › Droits › Serveurs, « régler » sur les
  siennes, « lire » sur celles des autres. Une ligne ne dépasse jamais le niveau de la machine ; baisser la ligne par
  défaut baisse ce niveau ; rien ne le monte d'ici.
- **Rien ne se suit en direct** : une session ouverte se relit jusqu'à sa dernière minute enregistrée. Seules deux
  pages se rechargent d'elles-mêmes : la fiche d'un relais qu'on attend, une mesure en cours.

## Les onglets

- **Machines** : la bande de chiffres ; « Les machines de » (`?qui=`), la vue en bouton à choix (`?vue=` : toutes, à
  regarder, partagées) ; une ligne par machine — à qui et ses partages, son adresse, sa route, ce qu'elle peut y
  faire, ce qui y est ouvert, sa dernière activité —, paginée.
- **En ce moment** : une carte par session ouverte (qui, la machine, le compte, par où, ce qui est repéré à l'écran,
  ce qu'elle y fait en rebond et ce qui attend un accord, sinon pourquoi elle n'y est pas) ; « Relire jusqu'ici »,
  « Couper <son nom> » (quand elle y est), « Fermer la session ».
- **Sessions** : la période, « Qui » (`?qui=`, elle comprise), la machine et d'où (`?machine=`, `?origine=`).
- **Commandes** : la vue (toutes, sensibles, en échec), la recherche (`?q=`) — sur les commandes, jamais sur ce que
  les écrans ont affiché —, « Qui ».
- **Clés d'hôte** : la clé de chaque machine, son état (confirmée, à confirmer, changée), qui l'a confirmée ; l'onglet
  compte celles à confirmer.
- **Relais** : « Les relais de » (`?qui=`) ; une ligne par relais — à qui, branché ou non, où il est, les machines qui
  passent par lui, son niveau, sa dernière mesure. « Nouveau relais » ouvre le formulaire : à qui, son nom, la machine
  où il tournera, l'adresse du serveur, le niveau. Un seul geste le crée et télécharge le zip.

## Les fiches

- **Une machine** : son état en étiquettes, ses faits ; Aperçu, Sessions, Procédures (« Retirer la validation »),
  Accès et droits (son tableau lu et « Ce qu'elle en garde », lu de chaque ligne : là où elle agit, ses actes en
  résumé, sinon rien — pas un réglage, ADR 0334 ; ses comptes, ses routes, ses partages et « Retirer », où mène
  Réglages › Droits › Partages ; ses commandes sensibles, le réseau local), Clé d'hôte. « Régler ses droits » dans la barre de titre ; les gestes dangereux sous « ⋯ ».
- **Une session** : qui, sur quelle machine, d'où, le compte ; son écran rejoué (lecture, vitesse, la frise de ses
  repères : commande repérée, injection, son rebond, redimensionnement), ce qu'elle y a fait sur son propre canal (une
  commande accordée pour 30 min le dit) et « Ce qu'elle en a retenu » (le résumé de ses actes, son souvenir).
  Sans écran (une session à elle, ou passé sa garde), ce qu'elle a fait et pourquoi. « Couper son rebond » (quand
  elle y est) et « Fermer la session » (sous « ⋯ ») sur une session ouverte.
- **Un relais** : jamais branché, comment le brancher ; branché, « Mesurer » (pinger, scanner). Ses mesures, les machines
  jointes par lui (aucune ne se choisit d'ici), son niveau, le programme. Sous « ⋯ » : modifier son nom, un nouveau zip
  (l'ancien ne vaut plus), le retirer.
- **Une mesure** : qui l'a demandée, sur l'accord de qui ; ce qui a répondu, et ses ports pour un scan. Une adresse déjà
  déclarée porte la clé de sa machine, si elle passe par ce relais. « Relancer » en fait une autre. Une requête ou un
  dialogue de Mika (ADR 0395) y a sa réponse en chiffres et l'adresse jointe, sans « Relancer » ; le texte échangé se
  lit dans la vue (MCP).
- **L'onglet « Serveurs » d'une personne** : ses machines, celles qu'on lui partage (« Retirer »), ce qu'elle fait
  pour elle sur 30 jours, ses dernières sessions (« Fermer la session »).

## Paramètres (la roue, ADR 0206)

De vrais réglages du serveur (`app/domains/bastion/options.py`), en sous-onglets : **Ce qui est gardé** (les sessions
et leurs commandes, les écrans — l'entretien les honore ; un écran ne se garde pas plus longtemps que sa session ; la
place prise, lue),
**Commandes sensibles** (la liste de départ, un motif par ligne : une commande par défaut absente ne vaut plus pour
aucune machine ; les machines qui s'en écartent), **Réseau local** (réservé aux opérateurs, ouvert à tous les comptes —
jamais le serveur lui-même —, fermé à tous ; les machines à une adresse locale et « Fermer »), **Ses bornes** (les
paramètres du plugin), **Le masque** (lu : ses formes connues valent toujours, ADR 0332). Enregistrés, le plugin
reçoit la liste de départ et le mode du réseau local à la reconfiguration qui suit.
