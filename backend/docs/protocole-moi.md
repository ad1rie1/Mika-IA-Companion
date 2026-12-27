# L'API par personne — `/api/moi`

Ce document est pour qui écrit un client de tous les jours, `frontend/Web/` ou l'application Android (ADR 0235) : ce
qu'il montre à la personne connectée, et seulement à elle. La conversation reste sur `/ws` (`docs/protocole-chat.md`) ;
la console, celle des opérateurs, voit tout et ne passe pas par ici. Ce que le moteur fait derrière ces routes :
`docs/moteur/api-moi.md`.

Cette carte dit ce qui vaut pour toutes les routes (§ 1, § 2, § 2 bis) et où est la fiche de chaque domaine : on
n'ouvre que celle du domaine qu'on touche. Les numéros de section restent, le code des clients les cite. Quand une
fiche et le code ne disent pas la même chose, le code fait foi.

| | |
|---|---|
| Le cadre | `app/me/` (`api.py` : qui demande, les refus, la déclaration d'une route ; `assembly.py` : `MeApi`) |
| Les routes d'un domaine | le `api.py` (ou le paquet `api/`) de son dossier, `app/domains/<nom>/` |
| Le direct | `app/me/changes.py`, ses sujets dans `ports/changes.py` |
| Décisions | 0187, 0188, 0189, 0190, 0191, 0192, 0200, 0235, 0307, 0308, 0322, 0329, 0331, 0402 |

## 1. Qui demande

- Un navigateur s'authentifie comme pour le chat (§ 1 de `docs/protocole-chat.md`) : `GET /auth/whoami` plante le
  cookie `csrftoken`, `POST /auth/login` ouvre la session. Un client natif présente son jeton
  `Authorization: Bearer mw_…`, **sans** `Origin`.
- Une lecture est un `GET`. Une écriture est un `POST` au corps JSON (64 Kio au plus, davantage pour un mail qu'on
  écrit : 413 au-delà ; les envois de Mail acceptent aussi un `multipart/form-data`, § 3), avec l'en-tête
  `X-CSRFToken` (la valeur du cookie).
- Le téléphone (un jeton de client `mobile`) écrit sous son seul jeton, sans cookie ni CSRF (ADR 0235). Un autre
  client natif (`screen`) ne fait que lire : son écriture est refusée (403), même avec un cookie et un CSRF qu'il
  poserait lui-même.
- Un paramètre texte a sa borne : au-delà, il est **refusé** (400, `fields: {"<nom>": "N caractères au plus"}`),
  jamais coupé.
- Une écriture peut porter une clé d'envoi, `Idempotency-Key` (ou `nonce` dans le corps) : le même envoi, rejoué, ne
  refait rien et répond `"deduped": true`. Cela vaut pour les gestes (Mail, Teams, ses brouillons, tes voyages,
  l'agenda) et pour les créations (une boîte, un compte Teams, un service, un compte d'agenda : tant que le serveur
  tourne). « Préremplir », redit, ne redemande rien et rend où en est la demande (`asked`, ou le brouillon : `draft`).
  Les autres réglages s'écrivent tels quels : les redire ne change rien de plus.
- Les réglages (boîtes, comptes Teams, services, partages) se relisent puis se réécrivent d'un seul tenant, sous le
  verrou que prend aussi la console : deux personnes qui enregistrent en même temps ne s'effacent pas. Une boîte réglée
  ailleurs pendant que tu l'enregistrais n'est pas écrasée (409 : rouvre-la, puis recommence) ; retirée entre-temps,
  elle ne revient pas (404).
- Qui n'est pas opératrice branche un nombre borné de ressources de chaque sorte (boîtes, comptes Teams, services,
  comptes d'agenda : 409 au-delà), et ce qui fait joindre un serveur (tester une boîte, un service ou un serveur
  CalDAV, relever ses boîtes) est borné par minute (429).
- Toute réponse est `Cache-Control: no-store`, sauf les images et les photos de Teams (§ 4), les photos des lieux et
  des événements, et les tuiles, polices et icônes du fond de carte (§ 10), et les images des écrans d'une app (§ 15). Les instants sont en **millisecondes**
  depuis l'époque (0 : jamais).
- Une écriture de Mail ou de Teams passe par l'action que la console déclare pour la même chose, au nom de la personne
  (`by` : son adresse `user_N`) : journalisée et dédoublonnée comme dans la console, auditée `moi.<action>`. Un
  réglage qu'elle change est audité aussi (`moi.<geste>`). Une écriture réussie rend `{"ok": true, "message": "…"}`,
  plus ce que la route ajoute.

Les erreurs sont `{"error": "…"}` en français, plus `fields` (un message par champ) quand un formulaire est refusé ;
un réglage que son modèle refuse dit alors aussi dans `error`, en une phrase, ce que disent ses champs. Un refus qu'un
client doit reconnaître sans lire la phrase porte aussi `code` (`insecure_transport` : le coffre ou le terminal des
serveurs en http hors du réseau local, § 16 et § 17).

| Statut | Sens |
|---|---|
| 400 | une requête illisible, un paramètre faux, un champ refusé (`fields`) |
| 401 | pas de session (ou un jeton révoqué) |
| 403 | le CSRF manque ou ne correspond pas ; un client natif qui n'est pas un téléphone et qui écrit ; ce que ton partage n'ouvre pas, ou ce qui reste à son propriétaire |
| 404 | introuvable — **ou pas à toi** : une ressource d'une autre personne n'existe pas, la réponse est la même |
| 409 | l'action n'est pas possible en ce moment (déjà décidée, une boîte qui ne peut pas envoyer, trop de ressources déjà branchées…) |
| 413 | un corps trop grand ; un texte trop long pour « Corriger » |
| 422 | « Corriger » : une réponse incomplète du modèle |
| 429 | trop d'essais (changer son mot de passe ; tester, relever ; corriger ; ce qui fait appeler un service du dehors pour la carte, § 10 ; les lectures chez l'hôte d'un dépôt, § 11) |
| 502 | le serveur de la boîte, ou le modèle, n'a pas répondu ; le serveur d'itinéraires a rendu un ordre illisible |
| 503 | le domaine n'est pas branché (pas de courrier ; pas d'index des lieux, d'adresses ou d'itinéraires), ou le service de la carte n'a pas répondu (le message dit lequel) |

## 2. `GET /api/moi`

```json
{"username": "adrien", "name": "Adrien Moreau", "handle": "user_1", "person": "user_1", "operator": true,
 "owner": true, "counts": {"mail": 7, "teams": 1, "phone": 0, "projects": 3, "agenda": 2}, "correct": true}
```

- `person` : la clé de sa personne (ce qu'une ressource nomme dans son propriétaire, `personne:<clé>`). `owner` : une
  de ses propriétaires — ce qui est « à toi » (sans propriétaire nommé) est à elle.
- `counts`, pour la barre du haut, ce qui attend ta décision (ADR 0200) : `mail`, ses brouillons qui attendent dans
  tes boîtes seulement (les non-lus ont leurs compteurs, dossier par dossier, § 3) ; `teams`, ses réponses qui
  attendent ; `phone`, ses réponses offertes au téléphone ; `projects`, ce qui t'attend dans tes projets (« À faire »,
  § 11) ; `agenda`, tes invitations sans réponse et ce que Mika propose d'écrire dans tes agendas (§ 13).
- `correct` : « Corriger » marche, un modèle est donné au rôle `correct` (ADR 0307) ; faux, le bouton reste éteint.

**`GET /api/moi/apparence`** renvoie `{"version": 1, "active": null}` tant que le client choisit son modèle habituel.
Lorsqu'un opérateur applique une apparence, `active` contient le profil du modèle libre commun à tous les clients.
Son objet `aspect` règle la silhouette, le visage, les cheveux et la tenue. `tissus` conserve les 117 entrées du
squelette de Multiverse, dont les 21 zones réglables. `cheveux`, `liberte` et `ecartPoitrine` complètent la forme.
Le contrat exact figure dans `app/appearance.py`. Les quatre emplacements de travail restent privés à la console.

**`POST /api/moi/correct`** — « Corriger », dans le champ de Mail et de Teams : `text` → `{"text", "changes",
"refused"}`.

- Le texte, ses fautes corrigées (orthographe, accents, accords, conjugaison, homophones, ponctuation et ses espaces)
  **sans en changer les mots** : seules s'appliquent les corrections qui ne touchent pas aux mots. Ses blancs de bord
  restent les tiens ; rien n'est gardé.
- `changes` : combien de corrections (0 : le texte tel quel). `refused` : combien de changements du modèle ont été
  écartés (un mot ajouté, retiré ou remplacé, un chiffre changé) ; quand il en écarte plus qu'il n'en corrige, rien
  n'est posé.
- Vide : 400 ; aucun modèle ne corrige : 409 ; une correction déjà en cours pour ce compte, ou trop d'affilée : 429 ;
  trop long pour être corrigé d'un coup : 413 ; une réponse incomplète (un refus) : 422, jamais posée, même en
  partie ; le modèle n'a pas répondu : 502.

## 2 bis. Le direct : la trame `changed` (ADR 0308)

Rien ne se relit à intervalles. Ce qui change ce que montrent ces routes est poussé sur la connexion du chat (`/ws`,
`docs/protocole-chat.md`) que le client a déjà ouverte : une trame `changed` dit **quoi** a changé, jamais le contenu,
et l'écran relit la route qu'il montre. Seule une connexion authentifiée la reçoit, y compris celle d'une application
quittée depuis peu (`here` faux).

```json
{"type": "changed",
 "changes": [{"topic": "mail", "boxes": ["pro"]}, {"topic": "mail.drafts"}, {"topic": "me"}]}
```

| `topic` | Clés (absentes : tout le domaine) | Ce qu'on relit |
|---|---|---|
| `me` | — | `GET /api/moi` (les pastilles, son nom) |
| `mail` | `boxes` | `…/mail/boxes`, la page de `…/mail/messages` affichée (une de ces boîtes, ou toutes), le mail ouvert s'il est dans l'une d'elles, `…/mail/sent` |
| `mail.drafts` | `boxes` | `…/mail/drafts` |
| `mail.work` | `refs` | `…/mail/work?ref=` du mail ouvert, s'il est nommé |
| `teams` | `conversations` | `…/teams/accounts`, `…/teams/conversations`, le fil ouvert s'il est nommé |
| `teams.replies` | — | `…/teams/replies` |
| `teams.work` | `conversations` | `…/teams/work?conversation=` du fil ouvert, s'il est nommé |
| `phone` | `conversations` | `…/phone/conversations`, le fil ouvert s'il est nommé (ses `offers` avec) |
| `phone.position` | — | `…/phone/position` |
| `phone.phones` | — | `…/phone/phones` |
| `contacts` | — | les contacts (§ 12) |
| `agenda` | `calendars` | `…/agenda/calendars`, la période affichée (si elle montre un de ces agendas), l'événement ouvert, `…/agenda/invitations`, `…/agenda/proposals`, `…/agenda/accounts` ; sans clé, tout l'agenda |
| `projects` | `projects` | `…/projets`, « À faire », « Accords », la fiche ouverte si elle est nommée (et ses onglets) |
| `trips` | — | `…/voyages`, le voyage ouvert |
| `settings` | — | `…/apparence` (§ 2), boîtes, comptes Teams, services, partages, droits (§ 6 à 9), la clé de ton navigateur (§ 18) |
| `apps` | `apps` | `…/apps`, l'écran ouvert si son app est nommée (§ 15) ; sans clé, la liste des apps |
| `coffre` | `entries` | `…/coffre`, la liste affichée, l'entrée ouverte et son onglet si elle est nommée (des numéros), une carte reçue ouverte (§ 16) ; sans clé, tout le coffre |
| `serveurs` | `machines` | `…/serveurs`, la machine ouverte et son onglet si elle est nommée (des numéros), « Mes sessions », les accords (§ 17) ; sans clé, tout le domaine |
| `navigateur` | — | `…/navigateur` (§ 18) |

- **Seulement ce que tu peux voir**, par les mêmes règles que ces routes : une boîte, une conversation ou un projet
  d'une autre personne n'y paraît jamais, même sans son contenu.
- **Regroupée.** Ce qui change en rafale (une relève de cinquante mails, un lot de l'extension Teams) part en une
  trame ; un même `topic` qui revient sans cesse part à débit borné, et ce qui attend son tour n'est jamais perdu. Un
  `topic` inconnu se tait ; une clé inconnue se lit comme « tout le domaine ».
- **Sans clé, tout le domaine.** Ce qui ne se nomme pas (l'oubli d'un correspondant, une photo de profil, un contact
  réuni à un autre) part sans clé, à qui a quelque chose dans ce domaine. Ce qui change qui voit quoi (les
  propriétaires et les partages d'une ressource, les accès d'un projet, une adresse reliée à une personne, un réglage
  enregistré) part sans clé à toutes, celle qui vient de perdre l'accès comprise.
- **Rien n'est rattrapé.** Une trame perdue pendant une coupure ne revient pas : à chaque ouverture de la connexion, le
  client relit une fois tout ce qu'il montre. Un écran au second plan ne relit rien ; il se relit à son retour. Ce qui
  ne change rien de ce que montrent ces routes ne dit rien.
- D'où vient chaque trame (le courrier en direct, la présence de l'extension Teams, le journal) :
  `docs/moteur/api-moi.md` et la fiche de chaque plugin.

## Les domaines

| § | Domaine | Ce qu'on y trouve | Fiche |
|---|---|---|---|
| 3 | Mail | Tes boîtes, leurs messages et ce qu'elle en a fait, ses brouillons, tes envois ; écrire, répondre, ranger, préremplir, joindre (deux sous-fiches : lire, écrire) | `docs/protocole-moi/mail.md` |
| 4 | Teams | Tes comptes et leur extension, conversations, fils, images, photos, ses réponses ; écrire, préremplir, décider | `docs/protocole-moi/teams.md` |
| 5 | Téléphone | Les conversations lues dans tes notifications, ses réponses offertes, ta position, tes téléphones, l'application | `docs/protocole-moi/telephone.md` |
| 6 | Outils | La matrice de tes droits : chaque outil par canal et par moment, tes comptes et leur règle, les services et apps ouverts | `docs/protocole-moi/outils.md` |
| 7 | Paramètres | Ton nom, ton mot de passe ; régler tes boîtes et tes comptes Teams, la clé d'une extension ; comment part ce qu'elle prépare | `docs/protocole-moi/parametres.md` |
| 8 | Ses services MCP | Les services distants que tu branches, leurs outils et leurs en-têtes ; ceux qu'on te partage | `docs/protocole-moi/services-mcp.md` |
| 9 | Ses partages | Partager une boîte, un compte Teams, un service, un agenda, une entrée du coffre, une machine ; ce qu'ouvre chaque niveau | `docs/protocole-moi/partages.md` |
| 10 | Carte, lieux, itinéraires et voyages | Le fond de toutes les cartes, les lieux et les adresses, les itinéraires, les fiches, événements et photos des lieux, tes voyages | `docs/protocole-moi/carte.md` |
| 11 | Projets | Tes projets et ce qui t'y attend, la fiche d'un projet, son registre, son code (commits, pull requests, CI), sa documentation, son activité, ses gestes (une fiche d'entrée et ses sous-fiches) | `docs/protocole-moi/projets.md` |
| 12 | Contacts | Ceux qu'elle connaît pour toi et leurs organisations, la fiche d'un contact, l'oublier | `docs/protocole-moi/contacts.md` |
| 13 | Agenda | Tes agendas (le système, Google, Microsoft, CalDAV, iCal) et ceux qu'on te partage, « L'agenda de Mika », invitations, propositions, tes comptes d'agenda | `docs/protocole-moi/agenda.md` |
| 14 | Les fichiers du chat | Tout ce que vous vous êtes envoyé dans ta conversation, page par page, et ceux d'un message | `docs/protocole-moi/fichiers-du-chat.md` |
| 15 | Apps | Les apps de la Forge qui ont des écrans : celles que tu ouvres, un écran rendu pour toi, un geste, ses images | `docs/protocole-moi/apps.md` |
| 16 | Coffre | Tes mots de passe, clés d'API, notes sécurisées et clés SSH, sans aucune valeur ; révéler, copier, le code 2FA ; écrire, les catégories, les partages, les cartes du chat, l'historique, générer, la santé, l'import | `docs/protocole-moi/coffre.md` |
| 17 | Serveurs | Tes machines et celles qu'on te partage, leurs comptes (sans secret), leur clé d'hôte, les commandes sensibles, les procédures, les sessions et leurs écrans, les demandes d'accord de Mika ; le terminal web (une sous-fiche) | `docs/protocole-moi/serveurs.md` |
| 18 | Navigateur | Ton Chrome branché à Mika : où elle peut aller, ce qui l'arrête, la main à distance, la clé et l'extension | `docs/protocole-moi/navigateur.md` |
