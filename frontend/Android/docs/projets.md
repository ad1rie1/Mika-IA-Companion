# L'écran Projets : tes projets et ce qui t'y attend

Une rubrique du tiroir, juste après le chat (ADR 0296) : « À faire », tes projets en cartes, la fiche d'un projet
onglet par onglet, jusqu'à son code et sa documentation. C'est l'écran Projets du web, d'après la même maquette lue en
largeur de téléphone : une liste, puis son détail en page avec un retour ; le panneau latéral du web devient un volet
« Infos », une fenêtre devient une feuille. Sa pastille : `counts.projects`.

| | |
|---|---|
| Code | `app/src/main/java/fr/qwartz/mika/ui/projects/` : un écran ou un onglet par fichier (`TodoScreen.kt`, `ProjectScreen.kt`, `GoalScreen.kt`, `TicketViews.kt`, `CodeTab.kt`, `CodeHostScreens.kt`, `DocsTab.kt`, `DocEditor.kt`…) ; les modèles (`ProjectsViewModels.kt` et `ProjectsDeps`, `CodeViewModels.kt`, `SheetViewModels.kt`) |
| Données | `app/src/main/java/fr/qwartz/mika/data/moi/projects/` : `ProjectsApi` (toutes les routes), les formes (`…Models.kt`), les règles pures (`ProjectsRules`, `SheetRules`, `CodeRules`, `DocsRules`) |
| Les routes | `Route.Projects`, `ProjectTodo`, `Project(id, tab)`, `ProjectGoal`, `ProjectTicket`, `ProjectCode`, `ProjectPage` (`app/src/main/java/fr/qwartz/mika/ui/Navigation.kt`) |
| Protocole | `backend/docs/protocole-moi/projets.md` (§ 11) et ses sous-fiches (`backend/docs/protocole-moi/projets/`, dont `code.md`, `pulls.md`, `documentation.md`) |
| Le web | `frontend/Web/docs/projets.md` |
| Maquette | celle du web, `frontend/Web/maquette/ecrans/projets2.js` et ses suites, lue en largeur de téléphone |
| Décisions | 0235, 0288, 0289, 0291, 0293, 0294, 0296 |

## Les règles à ne pas casser

- **L'app ne recalcule aucune règle** : un bouton n'existe que si le serveur l'ouvre (`can`, `rights`, `gesture`) ;
  un refus se dit sur place avec ses mots (`why`, `error`, et sous son champ, `fields`) ; les libellés d'étape et de
  statut sont les siens. Un champ réservé (`can: false`) se lit verrouillé, avec sa raison, et ne part jamais.
- **Rien ne se décide sur une lecture ancienne.** Une attente, la fiche, un objectif, un ticket, un lien, une issue se
  relisent chaque fois que leur écran revient devant (ouvert, l'app revenue au premier plan) et après un geste ou un
  refus ; d'ici là, aucun geste ne s'offre. La garde est dans le modèle : une feuille restée ouverte ne fait rien
  partir (elle le dit, et garde ce qui est tapé).
- **Ce que tu tapes reste** : la réponse à une question survit à un détour par un autre écran et ne tombe que quand une
  autre attente s'ouvre ; un brouillon de page survit à une rotation, et n'est celui que de la page lue (supprimée puis
  recréée sous le même chemin, elle repart de son texte).
- **La fusion n'a qu'un chemin** : `ProjectsApi.merge`, sur un `MergeOrder` qui ne naît que d'une pull request relue
  que le serveur ouvre ; `ProjectsApi.gesture` refuse sa route (`MergePathTest`). La confirmation n'appartient qu'à
  l'écran qui l'a demandée : le quitter, ou y changer de cible, l'annule.
- **Un texte venu d'ailleurs se pose en texte brut** : une issue d'un inconnu, un commentaire de l'hôte, la fin d'un
  journal, la sortie d'une commande (`outside`), sous un liseré en tirets ; tout texte de l'hôte, tout fichier et tout
  diff, jamais lu comme une mise en forme ni rendu cliquable. Seules s'ouvrent les adresses que le serveur compose
  (« Voir chez l'hôte »). Un texte d'elle se lit en Markdown, par le rendu du mode pro.
- **Une page de documentation ne charge que les images de l'espace du projet** (`images/<nom>`), par l'API et sous la
  session ; rien n'y est balisage, rien ne s'exécute (`docBlocks`). Un fichier Markdown du dépôt n'ouvre aucun lien et
  ne charge aucune image.
- **Rien de lourd sur le fil principal** : la forme d'une réponse se lit là où elle arrive (`MoiApi.read`), le modèle
  met en lignes un fichier, un diff, une page sur `ProjectsDeps.compute` ; l'écran ne fait que poser.

## À faire et tes projets

- **À faire** (`Route.ProjectTodo`) : ce qui t'attend, groupé par projet, des pastilles pour un projet. Un accord
  montre exactement ce qui partirait, en chasse fixe, et « Accorder » renvoie le condensé lu ; un plan de ticket se
  valide en nommant le plan lu ; une question de ticket se répond sur place. Une pull request prête s'y fusionne, par
  la même confirmation que dans Code ; aucun autre bouton d'une attente ne mène à la fusion.
- « n'est plus à faire » ne se dit que quand le serveur le dit ; un geste de l'hôte ouvre sa page dans le navigateur.
- **Les cartes** sont remplies par la liste même (`card`) ; « Nouveau projet » a les champs que le serveur décrit ;
  les projets archivés sont en bas, avec « Désarchiver » et « Supprimer » (ADR 0341 : une confirmation, c'est sans
  retour) ; quand le serveur le refuse d'avance, sa raison à la place.
- **La fiche** (`Route.Project(id, tab)`) : piloter dans la barre ; ses onglets défilent en largeur, Activité avec
  `rights.work`, Listes pour un projet qui en a. Qui ne fait que voir n'a que la Vue d'ensemble. Son prochain passage
  est daté par le moteur, jamais estimé. « Modifier le projet » est dans ⋮.
- **Objectifs** (`Route.ProjectGoal`), **Tickets** (`Route.ProjectTicket`, le parcours en six étapes `journey`,
  ADR 0293), **Activité**, **Dépendances**, **Listes** : comme le web. Le diagramme (`TimeDiagram.kt`) ne montre que de
  vraies dates : ce qui n'a pas commencé se range en fantôme après aujourd'hui.

## Code (ADR 0288, 0294)

- Six volets dans une barre qui défile (`Route.Project(id, "code/<volet>")`), le détail en page (`Route.ProjectCode`).
- Un fichier défile en largeur **dans son cadre**, jamais la page, ses numéros de ligne en place ; un diff est
  unifié, ses deux colonnes de numéros en place. La coloration du code ne pose que des couleurs, jeton par jeton.
- **Fusionner** (`rights.merge`, et `merge.can`, sinon `merge.why`) : la pull request se relit à l'instant, la
  confirmation dit ce qui va être fusionné, la demande nomme le commit de tête qu'on vient de relire.
- Un geste chez l'hôte (répondre, modifier, fusionner) n'y arrive qu'après la réponse du serveur : la pull request se
  relit un peu plus tard, une des attentes que le direct ne pousse pas (`docs/direct.md`).
- Une issue qu'elle ne peut pas lire (`veiled`) dit pourquoi, sans son texte.

## Documentation (ADR 0289)

- Trois volets (`Route.Project(id, "documentation/<volet>")`), une page en page (`Route.ProjectPage`). « Nouvelle
  page » se crée à la validation, comme sur le web : le serveur juge son chemin avant qu'on ait rien écrit.
- **Écrire une page** (`DocEditor.kt`) : un éditeur natif, pas une vue web. Une barre d'outils reste au-dessus du
  clavier et agit sur la sélection par des fonctions pures (`MdEdit`, qui se défont en les refaisant) ; une bascule
  Écrire | Aperçu.
- Une image vient du sélecteur de photos du système (aucune permission) ; trop lourde ou d'une sorte que l'espace ne
  garde pas (`limits.image_bytes`, `limits.image_kinds`), elle est réencodée comme une photo jointe au chat.
- **Enregistrer** nomme la version lue (`base`, en `multipart`). Un 409 n'est un conflit que si la page existe et n'en
  est plus à cette version : l'app la relit pour le savoir, puis offre de reprendre sur la version actuelle (le texte
  tapé reste) ou de la prendre. Tout autre refus se dit avec les mots du serveur, sans rien à reprendre.

## Ce qui diffère du web

- Piloter est en icônes dans la barre, et « Lancer maintenant » de la barre demande confirmation.
- « Avancement » tient en largeur sans défiler (le nom, la barre, le mot sur deux lignes) ; une ligne ouvre son
  objectif plutôt qu'un panneau.
- Une demande s'ouvre en feuille ; les listes n'ont pas de vue en tableau ; les avatars des auteurs ne sont pas
  dessinés (leur nom, tel que le serveur le sert).
- L'éditeur écrit le Markdown lui-même (le web, avec Crepe, écrit dans la page mise en forme) et n'a pas de bouton
  « tableau » ; consigner ou modifier une décision de la documentation reste au web.
- Pas dans l'app, faute d'être servi : la façon de fusionner, « Supprimer la branche après la fusion », « Relancer »
  une CI, son numéro et sa durée totale, qui a ouvert une pull request. Le dépôt distant et sa dernière relecture
  (`remote.web`, `synced_at`) ne sont pas montrés sur le téléphone.
