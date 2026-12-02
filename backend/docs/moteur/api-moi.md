# L'API par personne : `/api/moi`, côté moteur

Ce que les clients de tous les jours (`frontend/Web/`, l'app Android) montrent à qui est connecté, et seulement à
elle. Cette fiche dit comment le moteur la tient ; le contrat, route par route : `docs/protocole-moi.md`.

| | |
|---|---|
| Cadre | `app/me/` (`api.py` : `Me`, `Call`, `Denied` ; `assembly.py` : `MeApi` ; `common.py`) |
| Routes d'un domaine | `app/domains/<nom>/api.py` (ou `api/`), nommées par sa fiche (`Domain.api`) |
| Le direct | `app/me/changes.py`, `app/me/touches.py`, contrat `ports/changes.py` |
| Ce qui croise les domaines | `app/me/sharing.py`, `app/me/accounts.py`, `app/me/outside.py`, `app/me/rights.py` |
| Les fichiers du chat | `app/me/chat.py` |
| Décisions | 0185, 0186, 0187, 0188, 0192, 0207, 0208, 0209, 0210, 0228, 0235, 0282, 0286, 0307, 0308, 0310, 0312, 0329 |

## Les règles à ne pas casser

- **Qui demande** : la session du navigateur, ou le jeton d'un client natif présenté **sans** `Origin`. Pour écrire,
  le jeton CSRF d'un navigateur ; d'un client natif, un jeton `mobile` (un écran, `screen`, ne fait que lire).
- **Une ressource qui n'est pas à elle n'existe pas** : le même 404 qu'une inconnue. Elle est à quelqu'un selon ses
  propriétaires journalisés (`owners`, ADR 0185, 0186) et ses partages (`vocab/ownership.py`).
- **Rien n'y recopie une règle.** Un geste passe par les actions que la console déclare
  (`runtime.operations.perform`, `via=SPACE`), au nom de la personne, audité `moi.<action>`.
- **Les droits se lisent, ils ne se recopient pas** : la matrice Outils se lit de la porte d'offre
  (`runtime.tool_offer.judge`) et des lignes d'accès (`RightsSpec.grants`), chaque outil par son libellé (ADR 0208).
- **Le pourquoi d'une case ne dit à la personne que sa part** (`said_to`, ADR 0209) ; la ligne même et sa page de
  console vont à une opératrice seulement.
- **Un paramètre au-delà de sa borne est refusé, jamais coupé.**

## Écrire des réglages

- Ce qui se règle (son compte, ses boîtes, ses comptes Teams et la règle de leur canal, ADR 0207, ses services, ses
  partages) s'écrit dans les réglages, relu puis réécrit d'un tenant sous `Settings.writing`, que prennent aussi la
  console et les serveurs MCP : deux enregistrements qui se croisent ne s'effacent pas.
- Une création redite avec la même clé d'envoi ne refait rien (`Call.once`).
- Pour qui n'est pas opératrice, ce qui fait joindre un serveur vise Internet seulement (`app/me/hosts.py`, sur la
  règle d'`adapters/addresses.py`, ADR 0228), et le nombre de ressources et d'essais est borné.
- Un mot de passe gardé ne part jamais vers un serveur changé ; une boîte Microsoft ne joint que Microsoft.

## Ce qui croise les domaines (ADR 0188, 0192, 0310)

- Chaque sorte de ressource partageable est à son domaine, qui dit comment ses partages se rangent, se lisent et
  s'écrivent (`SharingPart`) ; `app/me/sharing.py` les réunit et n'a qu'une écriture par sorte (`write_share`), que
  prend aussi l'opérateur dans Réglages › Droits › Partages (ADR 0210). Une sorte dont la base tient les partages
  (le coffre) les rend par ses ports (`SharingPart.stored`, lus quand on passe les ports à `every_share`) ; une sorte
  peut avoir ses niveaux à elle (`SharingPart.levels` : utiliser, modifier).
- Ce qu'elle prépare pour un partage « lire et préparer » attend toujours l'accord du propriétaire.
- Un service MCP d'une personne (`McpServer.owner`) naît d'une seule ligne d'accès, la sienne ; un service partagé
  en reçoit une pour la personne.
- Les comptes d'un canal (`AccountsPart`) et ce qui vient d'ailleurs (`OutsidePart`) suivent le même chemin : la
  forme de chaque part est dans `app/domains/domain.py`, la façon d'en ajouter une dans
  `docs/moteur/ecrire-un-domaine.md`.

## Le direct (ADR 0308)

- Ce qui change ce que montrent ces routes est poussé sur le `/ws` déjà ouvert : une trame `changed` qui ne nomme que
  ce que la personne voit, lu par les règles mêmes des routes, **jamais le contenu**. L'écran relit sa route.
- Le service écoute le journal, les bases tenues à côté du journal (`on_change`, dit une fois l'écriture validée),
  les comptes, les réglages (`Settings.on_saved`) et l'étape du travail en cours (`EpisodeRunner.on_step`).
- Il regroupe les touches et borne leur débit. Un domaine dit ce qu'il change par sa part (`LivePart`) ; un sujet
  neuf entre dans `ports/changes.py` et dans `docs/protocole-moi.md` (§ 2 bis).

## Ce que le cadre sert lui-même

- `GET /api/moi`, ses paramètres et ses partages, la matrice Outils (`/api/moi/rights`), « Corriger »
  (`app/me/writing.py`, rôle `correct`, ADR 0307).
- Les fichiers de sa conversation (`/api/moi/chat/fichiers`, ADR 0312) : sur tout le fil que le chat relit
  (`transcript.with_files`), avec l'adresse que `/files/<id>` rend, ou pourquoi il ne se télécharge plus.
- Où elle en est d'une réponse qu'elle prépare (`work`, `app/me/common.py::work_of`).
- Le reste (le courrier, Teams, le téléphone, la carte, les contacts, les projets, l'agenda, le coffre) est dans le
  dossier de son domaine, et son contrat dans sa section de `docs/protocole-moi.md`. Une route du coffre qui rend une
  valeur est un `POST` à la session, inscrit à l'historique de l'entrée et borné par heure (ADR 0329).
- Les projets (ADR 0282, 0286) : ce qu'une personne a d'un projet est le plus serré de `todo.reach` et de ce que la
  conversation lui en dirait par ce client (`app/domains/projects/api/reach.py`, la base de leur API, de leur point
  MCP et du direct). Un geste passe d'abord la garde de l'outil de conversation du même geste.
