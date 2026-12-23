# La carte de la console

La console des opérateurs, sous `/admin/` (ADR 0237 ; l'ancienne `/inspecteur` y mène) : ce qu'elle ressent, pense
et retient, ce qu'elle fait et pourquoi, ce qui attend une décision, ses réglages et la santé de la machine. Seul un
compte opérateur l'ouvre ; les autres comptes ont leur espace (le client web, l'app Android).

Cette carte dit ce qui vaut pour toute la console et où est la fiche de chaque destination. Les règles du thème et de
la disposition (couleurs, polices, CSP, largeur, sous-onglets, place des actions, les trois gabarits) sont dans
`.claude/rules/console.md` (ADR 0176) : elles ne sont pas recopiées ici.

| | |
|---|---|
| Le menu | `app/console_menu.py` (`MENU`, `menu_for`) |
| Les destinations | `app/console.py` (`NAVIGATION` ; les mots de la console : `CAPABILITY_LABELS`, `EFFECT_LABELS`, `FAMILY_ABOUT`, `NEED_LABELS`) |
| Les pages dessinées | `app/handmade/` : `pages.py` (`DRAWN`, `OVERVIEWS`), `tabs/` (un module par destination), `subjects/`, `person/` ; gabarits `inspector/templates/handmade/`, feuilles `inspector/static/handmade/` |
| Ce qu'un domaine apporte | son dossier `app/domains/<nom>/` : sa fiche (`Domain.menu`, `Domain.destination`) et son `console/` — mise en forme, gabarits, feuilles, onglets de la file, parts de la fiche d'une personne (ADR 0310) |
| Les réglages | `app/settings_sections/` (un module par rubrique) et le `settings.py` de la console d'un domaine |
| Le cadre | `inspector/templates/base.html`, `inspector/catalog.py`, `inspector/ui.py`, `inspector/pages/routes.py` |
| Décisions | 0025, 0029, 0042, 0045, 0121, 0176, 0177, 0178, 0202, 0206, 0216, 0217, 0237, 0310, 0329 |

## Les règles de toute la console

1. **Toute information en table est paginée.** Une vue qui oublie de paginer est découpée par le rendu (`?pg<n>=`) ;
   une pagination à curseur (le journal) sait revenir aux plus récents et au début.
2. **Une page de configuration ne montre qu'un sujet**, et chaque champ dit ce qu'il fait sous son nom, jamais
   seulement au survol (sauf la table de mixage du tempérament, où l'aide du curseur touché se lit à côté).
3. **Un champ ne se montre que s'il sert.** Un choix limité est un sélecteur ; un champ qui ne vaut que pour un type de
   fournisseur n'apparaît qu'avec lui ; ce que le SDK ou la CLI sait déjà (URL, hôte, commande) va sous « Options
   avancées ».
4. **Toute la console est dessinée** (ADR 0121) : chaque onglet a sa forme (ADR 0177), sur les blocs que déclare sa
   faculté ; un onglet qui ne reconnaît plus ses blocs rend la main à la console (le repli). Seules les vues de la
   Forge gardent le rendu de la console : ses apps déclarent leur interface par un contrat.
5. **La vue reste la source** : la page dessinée, son repli et la console en MCP lisent les mêmes blocs.
6. **Le menu fait foi** (ADR 0202) : une destination porte le nom de son lien (`Destination.label`), son fil d'Ariane
   et le titre de chaque page le reprennent (`tests/protocol/test_console_navigation.py` le vérifie lien par lien).
7. **Les réglages d'un plugin vivent dans sa destination**, derrière sa roue (`gear`, ADR 0173, 0206) : Courrier,
   Teams, Agendas, Ses outils, Ses sens, Réveils par API.
8. **Un geste passe par le seul chemin des gestes** (`runtime/operations.py`, ADR 0203), celui de l'espace d'une
   personne et de la ligne de commande : audité (`runtime.operated`), il se relit dans Système › Gestes audités.

## Les adresses

- Une destination est à `/admin/<clé>`, son onglet à `/admin/<clé>/<onglet>` ; une fiche à `/admin/fiche/<sorte>/<clé>`
  (son onglet : `?onglet=`) ; une page d'action à `/admin/action/<clé>` ; un fichier à `/admin/telecharger/<sorte>/<clé>`.
- Les anciennes adresses se redirigent depuis `inspector/pages/routes.py` (`MOVED`, `MOVED_TABS`, `MOVED_VIEWS`) : les
  fiches ne les citent pas une à une.

## Le cadre

- **La barre du haut** (`inspector/templates/base.html`, ADR 0176) : les rubriques, chacune un menu déroulant (sa
  question, puis ses pages, chacune avec sa ligne d'explication, `MenuLink.hint`) ; « Aller à… » (Ctrl K ou `/`), qui
  propose les pages et leurs onglets, puis « Chercher partout » ; son état en pastille (son humeur, son énergie, les
  alertes), qui se déplie sur ses vitaux (`/admin/_vitals`) ; le menu du compte (Mon compte, le thème, la
  déconnexion). Sur un écran étroit, les rubriques passent dans un panneau.
- **La barre de titre** et la place des actions, la barre d'onglets : `.claude/rules/console.md`. Un filtre de petits
  choix s'y rend par `render.quick_filters` ; à côté d'une recherche, le choix reste en champ caché et chaque bouton
  garde la recherche tapée. Un filtre qui peut rester vide ou a plus de choix garde son sélecteur et « Filtrer ».

**Le fil d'Ariane part du menu** (ADR 0202) :

- Un seul constructeur, `Pages.trail` (`inspector/pages/routes.py`) : la rubrique du lien de menu qui mène à la page
  (`catalog.menu_place` : le plus précis, à précision égale celui de la rubrique de sa destination), puis la
  destination sous le nom de ce lien, puis les niveaux de la page. Chaque niveau mène à sa page, sauf la page même.
- Réglages et Système : la rubrique, puis le lien ou la colonne qui couvre la page (« Système / Journaux ») ; une page
  de faculté, « Réglages / Paramètres avancés / sa famille » ; les réglages d'un plugin disent sa destination
  (« Échanges / Teams »).
- Une fiche (`Subjects.trail`, `inspector/pages/subjects.py`) : la rubrique, la destination, puis l'objet par son
  numéro (« Activité / Projets / n° 257 »), ou par sa clé quand son titre est sa clé (un outil, un serveur) ; un objet
  que son titre nomme autrement (une personne, un mail) s'arrête à sa destination : sa clé interne ne se dit pas.
- Un retour ne remplace jamais le chemin : celui qu'une faculté déclare (`Head.back`) devient le lien de la destination
  quand il y mène, sinon il se dit au bout du fil ; la liste d'où l'on vient (`?retour=`) aussi.

**La recherche globale** (`/admin/recherche`, `inspector/pages/subjects.py`) trouve, sans tenir compte des accents,
les pages (avec leur chemin), les réglages (`settings_directory.find`), un événement par son numéro, puis les objets de
chaque sorte. Les vues brutes des facultés n'y sont pas une sorte de résultat : un lien mène à Système › Toutes les
vues.

## Le menu

| Rubrique | Ses destinations et ses pages | Sa question |
|---|---|---|
| Accueil | — | — |
| À valider | une seule destination : Tout ce qui attend, ses onglets, Historique des autorisations | « Qu'est-ce qui attend ta décision ? » |
| Sa rubrique, à son nom | En ce moment · Humeur et corps · Pensées et nuits · Mémoire · Constellation | « Comment va-t-elle, à quoi pense-t-elle, que retient-elle ? » |
| Relations & échanges (« Échanges ») | Personnes · Conversations · Courrier · Teams · Agendas · Identités | « Qui connaît-elle, qu'a-t-on dit ? » |
| Activité | Projets · Buts et rappels · Décisions | « Que fait-elle, pourquoi parle-t-elle ou se tait-elle ? » |
| Outils | Ses outils · Apps forgées · Coffres · Serveurs | « Que peut-elle faire, et pour qui ? » |
| Connexions extérieures (« Connexions ») | Ses sens · Réveils par API · Dépôts Git | « Que perçoit-elle du dehors, qui la fait agir ? » |
| Réglages | une seule destination, des raccourcis nommés par la tâche (Tous les réglages, Personnage, Droits…) | « Que décides-tu pour elle ? » |
| Système | trois colonnes : Surveiller, Journaux, Anatomie | « La machine tient-elle ? » |

- Le menu regroupe les destinations de `app/console.py` sans changer leurs adresses ; un domaine y prend sa place par
  sa fiche (`Domain.menu`). Le nom court d'une rubrique est `MenuGroup.short` ; sa rubrique à elle porte son nom, lu
  dans sa persona au rendu (`MenuGroup.her`, ADR 0070).
- **Un lien vers une destination à onglets est une colonne** (ADR 0178) : son nom, sa ligne d'explication, puis ses
  onglets, lus dans sa barre d'onglets même (`UI.tab_bar` : sans ce qui est derrière sa roue, sa page d'entrée
  dessinée à part en premier) ; les pages seules qui se suivent partagent une colonne.
- **Une rubrique qui n'est qu'une destination** (À valider, Système) nomme ses pages une à une, sous le nom de leurs
  onglets ; ceux de la file se lisent dans `app/handmade/waiting.py::TABS` (`QueueTab`), qu'un domaine complète par sa
  fiche (`QueuePart.tabs`). Système range les siennes en colonnes (`MenuLink.column`, `MenuGroup.columns`).
- **Réglages fait exception** : les pages d'un même sujet derrière un raccourci (`also`) forment sa barre d'onglets.
- **Simulations** n'est au menu que si le serveur a un dossier de rapports (`menu_for(reports)`, `serve --reports`).
- La page la plus précise allume le bon lien et son onglet ; une fiche ouverte depuis une liste allume cette liste.
  Les compteurs restent sur les sous-pages et les onglets ; une rubrique ne montre qu'un point d'attention, sans
  additionner des listes qui peuvent contenir la même demande.

## Les destinations et leurs fiches

| Destination | Ce qu'on y trouve | Fiche |
|---|---|---|
| Accueil | Ce qui t'attend (une ligne par page où décider), comment elle va, sa journée | `docs/console/accueil.md` |
| Sa rubrique | En ce moment ; humeur, postures, besoins, sommeil, estime, qui elle devient ; pensées, ce qu'elle remarque, attentes, nuits ; la mémoire et ses gestes de correction, pièces reçues, fichiers envoyés, consolidation ; Constellation | `docs/console/elle.md` |
| Relations & échanges | Les règles communes (moyen de communication, à qui est quoi, la roue) ; Conversations ; Identités et la fiche d'un moyen de communication | `docs/console/relations.md` |
| › Personnes | Vue d'ensemble, Annuaire, Liens, Présents ; la fiche d'une personne et ses onglets (Échanges, Fichiers, Comptes, Agendas, Voyages…) ; la fiche d'un contact | `docs/console/relations/personnes.md` |
| › Courrier | La boîte et sa liseuse, le mail HTML isolé, ses brouillons, les fiches d'une boîte, d'un mail, d'un brouillon, Paramètres | `docs/console/relations/courrier.md` |
| › Teams | Conversations, Réponses, Extension, écrire dans une conversation, Paramètres | `docs/console/relations/teams.md` |
| › Agendas | La semaine de tous, les comptes, ce qu'elle en fait, l'agenda de Mika, la fiche d'un agenda, Paramètres | `docs/console/relations/agendas.md` |
| Activité | Buts et rappels, programmer un rappel, la fiche d'un but | `docs/console/activite.md` |
| › Projets | Ses projets et « À faire », Exécutions, Décisions techniques ; la fiche d'un projet onglet par onglet (objectifs, tickets, code, documentation, activité, dépendances, administration) | `docs/console/activite/projets.md` |
| › Décisions | La table de l'arbitre, ce qui tourne, initiatives, épisodes, échéances ; un épisode, un événement, « Pourquoi a-t-elle dit ça ? », « Rejouer avec… » | `docs/console/activite/decisions.md` |
| Outils | Ce qu'elle peut faire et les tableaux de ses familles, la fiche d'un outil, les services venus d'ailleurs et leurs lignes d'accès, prêter à un agent, les apps forgées, les coffres et la fiche d'une entrée | `docs/console/outils.md` |
| › Serveurs | Les machines de chacun, les sessions ouvertes, les sessions et leur écran rejoué, les commandes, les clés d'hôte, les relais, les fiches d'une machine, d'une session, d'un relais et d'une mesure, Paramètres | `docs/console/outils/serveurs.md` |
| Connexions extérieures | Flux RSS, caméra, dessins, appareils, messages du téléphone, localisation ; les réveils par API ; le jeton des dépôts Git | `docs/console/connexions.md` |
| À valider | La file et la demande ouverte, son aperçu exact ; identités à confirmer, rapprochements ; l'historique des autorisations | `docs/console/a-valider.md` |
| Réglages | L'annuaire et sa recherche, les modèles, le personnage et le tempérament, les plugins, la carte, les paramètres avancés, comptes, droits, canaux | `docs/console/reglages.md` |
| Système | Santé, processus, anomalies, file de sortie, modèles, coûts, stockage ; journaux et gestes audités ; l'anatomie | `docs/console/systeme.md` |
| Composants | Les blocs, les liens `Ref` et les adresses, l'état lu dans la clé, la pagination, le langage JSON de la Forge | `docs/console/composants.md` |

## Les formes

- **Cadres** (`Stats`) : un nombre ou un état, en une bande de cases jointes, toujours en tête de page, six au plus.
- **Tables** : une ligne entière mène à sa fiche, le détail se déplie sous la ligne, le compte total au-dessus. Une
  collection en fiches ou en fil passe en tableau par « Tableau » (`vue_pg<n>=table`), filtres et pagination gardés,
  même sans JavaScript.
- **Courbes** : une échelle par courbe, la table des valeurs repliée dessous ; une hauteur fixe, étirée en largeur
  seulement (`inspector/svg.py`).
- **Fiches** (`Fields`) : libellé à gauche, valeur à droite, deux colonnes au plus ; une fiche de collection ou de
  réglage mène à sa page sur toute sa surface.
- **Nombres** : une même mesure se dit pareil d'une page à l'autre. Une part de 0 à 1 en % (`pct_fr`, `kernel/inspect.py`) ;
  une grandeur signée (la chaleur, la valence, le plaisir, l'éveil) en décimal signé (`num_fr(x, 2, signed=True)`) ;
  un facteur, « × 0,85 » ; un curseur du tempérament reste un curseur. Les seuils suivent leur grandeur.
- **Dates** : un instant se lit relatif (« il y a 3 min ») dans une cellule `When`, la date exacte au survol
  (`When(at, relative=False)` pour une échéance, une nuit, un mail) ; dans une phrase, `relative_fr(at, frame.now)`.
  Jamais la date longue à la seconde dans le texte d'une vue de sa rubrique ; seules les bornes d'une courbe la gardent.
- **Sous-onglets** (`handmade/base.css`, `console.js`) : l'adresse garde la section ouverte (son ancre), Précédent y
  revient, un enregistrement la retrouve ; sans script, les sections se suivent. Une suite de replis se range sur
  trois colonnes.
- **Formulaires** : un groupe est un cadre titré avec sa phrase. Le formulaire d'une action qui a sa page suit le
  gabarit des réglages, et son adresse peut le poser orienté (`?valeur.<champ>=` : un choix, un texte, un objet —
  jamais une case « Je confirme », un secret ni un champ caché). Un champ qui ne sert pas au choix fait ne paraît pas,
  et paraît dès qu'il sert ; une liste qui ne peut rester vide n'offre pas de « — ». Une saisie non enregistrée se
  signale, la sortie est protégée ; les erreurs ont un résumé navigable au clavier.
- **Filtres** (`filters_form`, `inspector/templates/_navigation.html`) : un sélecteur n'a qu'une option vide — aucune
  de plus quand ses choix en ont une, « Tous » sinon, « Par défaut (…) » quand le filtre a un défaut.
- **Actions d'en-tête** : le formulaire s'ouvre en panneau sous l'en-tête, un seul à la fois.

## Vérifier la console

- **Les contrôles HTTP** : `tests/fixtures/console_html.py` (la structure de chaque document : un seul titre principal,
  des identifiants uniques, aucun lien ni formulaire imbriqué, des en-têtes associés aux colonnes, la pagination), les
  `test_console_*.py` et `test_drawn_*.py` de `tests/protocol/`, `tests/protocol/test_inspector_pages.py`,
  `tests/unit/test_forge_console.py`, `tests/unit/test_console_pagination.py`, `tests/contract/test_mail_feeds.py`.
- **Un vrai navigateur** : `tests/browser/console.cjs` (la barre du haut et son panneau au clavier, « Aller à… », le
  mode sans JavaScript, les champs conditionnels, les filtres, l'état des formulaires, les panneaux imbriqués,
  l'expiration de session, les contrastes, la largeur de chaque page exportée à 390 et 1440 px), sur un export.
  Depuis `backend/`, avec Playwright pour Node et Chrome (ou `PLAYWRIGHT_CHROMIUM_EXECUTABLE`) :

```bash
.venv/bin/python -m mika console apercu --out ../output/console-apercu
MIKA_CONSOLE_PREVIEW=../output/console-apercu node --test tests/browser/console.cjs
```

- `mika console apercu` exporte chaque page, en clair et en sombre, d'une Mika neuve sur des données fictives (modèle
  factice, courrier simulé, rien ne sort de la machine, POST refusés) ; le cadre d'un mail HTML s'exporte à part, sous
  `cadres/`. Le navigateur sert l'export et les fichiers sources par interception et bloque tout autre hôte.
- L'ordre des vérifications après un changement (export, captures, tests ciblés) : `.claude/rules/console.md`.
