# § 11. Projets

Ce que l'écran Projets montre et ce qu'on y fait (ADR 0282, 0288, 0289, 0290, 0293) : tes projets et ce qui t'y
attend, la fiche d'un projet, son registre, ses objectifs et ses jalons, ses dépendances, son code, sa documentation,
son activité ; et ses gestes, de répondre à un plan à fusionner une pull request. Régler ses lignes d'accès, régler
une liste et publier un ticket chez l'hôte du dépôt restent à la console. Le code fait foi dans
`app/domains/projects/api/` (ce que tu as d'un projet et les refus, en mots : `reach.py`) ; ce que le moteur en fait :
`docs/moteur/facultes/projects.md` et ses sous-fiches.

| Sous-fiche | Ses routes, sous `/api/moi/projets` | Ce qu'on y trouve |
|---|---|---|
| `docs/protocole-moi/projets/lire.md` | `GET` (la liste), `GET /a-faire`, `GET /<id>` | tes projets, « À faire », une attente et son geste, la fiche d'un projet |
| `docs/protocole-moi/projets/registre.md` | `GET /<id>/elements`, `/element`, `/element/historique` ; `POST /<id>/ticket`, `/ticket/trancher`, `/ticket/modifier`, `/element/noter`, `/element/statut`, `/element/ajouter`, `/element/confier` | ses listes, un ticket et son parcours, les gestes sur un élément |
| `docs/protocole-moi/projets/jalons.md` | `POST /<id>/objectif`, `/objectif/modifier`, `/objectif/statut`, `/jalon/ajouter`, `/jalon/modifier`, `/jalon/retirer`, `/jalon` | ses missions, ses objectifs et leurs jalons, trancher un point d'arrêt |
| `docs/protocole-moi/projets/piloter.md` | `POST /<id>/plan`, `/<id>/piloter`, `/<id>/accord` ; `GET /accords` | répondre à son plan, le piloter, ce qui attend ton accord |
| `docs/protocole-moi/projets/liens.md` | `POST /<id>/liens` | ses dépendances : ce qu'il lit, qui le lit, les demandes entre projets |
| `docs/protocole-moi/projets/gerer.md` | `GET /nouveau`, `POST /nouveau/creer`, `GET /archives`, `GET /<id>/reglages`, `POST /<id>/reglages/enregistrer`, `/archiver`, `/restaurer` ; `GET /<id>/decisions`, `/decision` ; `POST /<id>/decision/ajouter`, `/decision/modifier`, `/decision/statut` | lui confier un projet, ses réglages, l'archiver, ses décisions techniques |
| `docs/protocole-moi/projets/code.md` | `GET /<id>/code`, `/code/fichiers`, `/code/fichier`, `/code/commits`, `/code/commit`, `/code/branches`, `/code/branche`, `/code/issues`, `/code/issue`, `/code/ci`, `/code/ci/commit` | son dépôt : fichiers, commits et diffs, branches, issues, CI |
| `docs/protocole-moi/projets/pulls.md` | `GET /<id>/code/pulls`, `/code/pull`, `/code/pull/hote` ; `POST /<id>/code/pull/fusionner`, `/code/pull/modifier`, `/code/pull/commenter` | ses pull requests, les fusionner, y écrire chez l'hôte |
| `docs/protocole-moi/projets/activite.md` | `GET /<id>/activite`, `/activite/jours`, `/activite/totaux`, `/executions`, `/execution`, `/carnet`, `/diagramme` | son fil, ses exécutions pas à pas, son carnet, le diagramme de ses objectifs |
| `docs/protocole-moi/projets/documentation.md` | `GET` et `POST /<id>/documentation…` (treize routes) ; le point MCP `/mcp/moi/` | sa documentation : ses pages, leurs versions, ses images |

## Ce que tu as d'un projet (ADR 0286, 0292)

- **Ce n'est pas une règle d'ici** : c'est la plus serrée de ce que ses lignes d'accès te donnent hors de toute
  conversation (ton projet en entier ; celui d'un autre seulement par une ligne qui te désigne, partout et toujours —
  la ligne par défaut n'ouvre rien) et de ce que la conversation t'en dirait par ce client (le chat web pour un
  navigateur, l'app pour un jeton), au niveau de confidentialité que tu en entends.
- Un projet est **à toi** (`mine`) quand tu en es le propriétaire, ou qu'il est à Mika (`hers`) et que tu t'occupes
  d'elle. Un opérateur n'a ici que les droits de sa personne : la console lui montre tout, cette API non.
- **Le voir** donne son titre et son état. **Son détail** (`detail`) demande de le piloter au moins en lecture et
  d'entendre son niveau ; sans lui, toute route de détail répond 403 (« Ce projet ne t'est ouvert qu'à voir… »).
- **Le piloter** (`steer`, en mots `steer_label`) : `non`, `lecture`, `accord` (ouvrir un ticket, qui naît proposé,
  et noter), `modification` (aussi changer un statut, donner une consigne, lancer, mettre en pause, reprendre).
- **Trancher** (un ticket, un point d'arrêt) et fusionner : le propriétaire du projet et qui s'occupe d'elle.
  **Répondre à son plan** : qui l'a demandé et qui s'occupe d'elle. **Poser ce qu'il lit** : son propriétaire.
  **Donner un accord** : qui s'occupe d'elle.
- La fiche le dit d'avance (`rights`), et chaque objet son `can` et son `why` : la garde même de sa route, rien que
  tu n'apprendrais en essayant. Le client ne la recalcule pas.

## Les règles à ne pas casser

- **Les refus.** Un projet qu'on ne t'ouvre pas, archivé, ou inconnu : 404, la même réponse. Un geste que ton niveau
  n'ouvre pas : 403, dit en mots. Un geste qui ne vaut plus (déjà tranché, déjà en pause, un statut qu'il a déjà) :
  409. Un champ refusé : 400 avec `fields`.
- **Sur l'accord du propriétaire** (`steer: accord`), un geste qui demande la modification répond 403 : la demande
  se fait dans le chat, où elle la propose.
- **Chaque geste passe par l'action que la console déclare pour lui**, en ton nom, après la garde de l'outil de
  conversation du même geste : auditée `moi.projects.<action>`, dédoublonnée par la clé d'envoi (§ 1). Il rend
  `{"ok", "message", "deduped"}`, plus ce que dit sa route.
- **Les mots sont servis.** Un code d'étape, de statut, de sorte ou de priorité a ses mots à côté (`…_label`), comme
  la raison d'un geste qui ne se fait pas (`why`) et qui a écrit (`author`) : le client les affiche tels quels, il ne
  les traduit pas et n'écrit pas les siens.
- **Un texte venu d'ailleurs se présente comme tel** : un ticket ou une note de l'hôte du dépôt ou d'un autre projet
  (`outside: true`), un commentaire de l'hôte, la fin d'un journal de CI, la sortie d'une commande, la ligne du dépôt
  distant — des objets `{"text", "outside": true}`, ou `null`. Une donnée citée, jamais un mot d'elle ni du
  propriétaire.
- Les textes servis sont bornés (`TEXT_SHOWN`, `LINE_SHOWN` dans `app/domains/projects/api/reach.py`).

## Qui a écrit : `author_kind`, `author`

- `author_kind` : `self` (elle), `you` (toi), `person` (une autre personne), `project` (un autre projet, qui lui
  adresse une demande), `host` (quelqu'un chez l'hôte du dépôt).
- `author`, les mots à afficher : son nom à elle ; « toi » ; le nom de la personne, seulement si tu as le droit de le
  savoir (sinon « une autre personne ») ; « le projet « titre » » si tu vois ce projet (sinon « un autre projet ») ;
  « quelqu'un chez l'hôte du dépôt » (le compte de l'hôte n'est jamais servi).
- Le nom d'une autre personne se sert quand elle s'occupe de Mika (sa voix la nomme à tous), ou quand ce qui la
  concerne s'entend par ce client au niveau de l'élément (la règle de sa mémoire sur autrui). Rien n'est nommé d'un
  élément que tu ne lis pas (`veiled`).
