# L'écran Projets : tes projets et ce qui t'y attend

Ce qui t'attend dans tous tes projets (« À faire »), la grille de tes projets, et la fiche d'un projet onglet par
onglet, jusqu'à son code et sa documentation : tout s'y voit et s'y gère, rien ne renvoie à la console.

| | |
|---|---|
| Code | `src/screens/projets/` : `projets.ts` (l'état, les lectures gardées, les gestes), `routes.ts`, `gestures.ts` (un geste traduit en requête, pur), `parts.ts` (les morceaux partagés), `views/` (une vue par fichier) ; Code et Documentation se branchent par `tabs.ts` (`registerTab`) |
| API | `src/api/projects.ts`, `src/api/projectCode.ts`, `src/api/projectDocs.ts` |
| Protocole | `backend/docs/protocole-moi/projets.md` (§ 11) et ses sous-fiches (`backend/docs/protocole-moi/projets/`) |
| Maquette | `maquette/ecrans/projets2.js` et ses suites ; la feuille, reprise telle quelle : `src/styles/ecrans/projets.css` |
| Décisions | 0284, 0288, 0289, 0290, 0291, 0292, 0293, 0294 |

## Les règles à ne pas casser

- **L'écran ne recalcule aucune règle** (ADR 0291, 0294) : les libellés d'étape et de statut sont ceux du serveur,
  seule la couleur d'un état se choisit ici (`tones.ts`) ; rien de ce qui est saisi n'est vérifié ici ; ce que le
  moteur ne sait pas faire ne devient pas un bouton.
- **Un 409 (ou un 404) relit ce qu'on lisait**, en plus du refus dit sur place.
- **Un champ que le serveur réserve se montre verrouillé**, avec sa raison (`can`, `why`), et ne part jamais.
- **Un texte venu d'ailleurs est cité dans sa présentation à lui** (`parts.ts::outside`), sans lien ni balisage :
  une issue d'un inconnu, un commentaire de l'hôte, la fin d'un journal de CI, la sortie d'une commande.
- **La source d'un fichier et les lignes d'un diff se posent par insertion de texte** (`paint.ts`), jamais en HTML.
- **Rien de ce qu'une page de documentation contient ne s'exécute ni ne se charge d'ailleurs** (`docmd.ts`) : seules
  les images de son espace, servies par l'API, sont chargées ; toute autre adresse d'image se dit.
- **Ce qui est écrit dans l'éditeur ne se perd jamais** sur un refus d'enregistrement (`docparts.ts`).

## La forme et les adresses (ADR 0291)

- Trois zones sur toute la largeur (`parts.ts::trio`) : la liste, le contenu découpé en volets, un panneau latéral
  (l'état, les propriétés, ce qui est lié, les gestes). Sur un écran moyen, le panneau se replie sous l'en-tête ; sur
  un téléphone, il devient le volet « Infos », et la liste puis le détail sont deux pages.
- `#projets/a-faire[/<projet>/<attente>]`, `#projets/projets`, `#projets/projets/<id>[/<onglet>/…]` (`routes.ts`).
- L'écran dessine sa propre barre de titre (`noHead`) et ne s'abonne pas aux âges : son dessin relance ses lectures
  périmées. Sa pastille : `counts.projects`.

## À faire et la grille

- **À faire** : ce qui t'attend dans tous tes projets, groupé par projet, dans l'ordre du serveur ; au centre ce
  qu'il faut lire pour décider (ce qui partirait, un plan et ses questions, un point d'arrêt et sa preuve, une pull
  request à fusionner), à droite la décision. Un accord porte le condensé lu, une validation nomme le plan lu ; ce
  qui ne se fait pas ici dit pourquoi (`why`).
- **Projets** : la grille, remplie par la liste même (`card` : elle ne lit aucune fiche), les projets archivés,
  « Nouveau projet », dont les champs sont ceux que le serveur décrit.

## La fiche d'un projet

- **Sa tête** : piloter (une consigne, lancer maintenant, la pause, la reprise), « Modifier le projet » en sections,
  archiver.
- **Vue d'ensemble** : une grille de cartes, dont son prochain passage tel que le moteur le date.
- **Objectifs** : la liste, le détail (ses jalons et leurs preuves, sa branche et sa pull request), une mission ;
  ajouter, modifier, rouvrir, terminer, retirer un objectif ou un jalon, valider un point d'arrêt.
- **Le diagramme** (`diagram.ts`), Avancement ou Dans le temps : l'axe se resserre (ou passe en semaines) pour que la
  première date et aujourd'hui tiennent à l'écran ; ce qui n'a pas commencé est un fantôme.
- **Tickets** : la liste, ses filtres, « Nouveau ticket », le détail en volets, le parcours en six étapes tel que le
  serveur le sert (`journey`, ADR 0293), les gestes que `can` ouvre.
- **Activité** (le Fil, les Exécutions, le Carnet), **Dépendances** (le schéma, un lien et ce qu'il donne, « Lui
  demander quelque chose » : un ticket ouvert chez le projet lu, au nom de la personne), **Listes** (en colonnes par
  statut ou en tableau), pour un projet qui en a.

## Code (`code.ts`, `codeparts.ts`, `screens/projets/views/code.ts` ; ADR 0288, 0294)

- Six sous-onglets, `#projets/projets/<id>/code/<sous-onglet>/…` : Fichiers, Commits, Pull requests, Branches,
  Issues, CI (ce qui se joue avec l'hôte : `screens/projets/views/codehost.ts`).
- Un fichier Markdown se lit rendu par `docmd.ts`, sans charger aucune image, avec une bascule Rendu | Source ; un
  lien relatif reste dans le dépôt (`codeparts.ts::repoLink`). Les entrées cachées se disent sans se lister.
- **Fusionner** : une confirmation dit ce qui va être fusionné, la demande nomme le commit de tête qu'elle vient de
  relire, puis le panneau dit la suite ; le même geste part d'« À faire ». Modifier et répondre à une pull request
  demandent `rights.pull_write`.

## Documentation (`documentation.ts`, `docparts.ts`, `editor.ts` ; ADR 0289)

- Pages (`…/documentation/pages|modifier|historique/<chemin>`), Images (`…/images/<nom>`), Décisions
  (`…/decisions/<n>`).
- **Le mode Modifier est Milkdown, par son éditeur Crepe** (`@milkdown/crepe`, `editor.ts`), chargé à la demande dans
  son propre morceau ; son élément est gardé d'un dessin à l'autre ; ses couleurs sont les variables `--crepe-…` de
  `src/styles/ecrans/projets.css`.
- Ce qu'il laisse passer a été vérifié sur la version installée : un lien n'a d'adresse que http(s), mailto, tel,
  ftp ou relative ; du HTML écrit dans le Markdown s'affiche comme du texte. Une mise à jour de Crepe se revérifie.
- **Enregistrer** demande un mot et envoie le Markdown avec la version lue (`multipart/form-data`) ; si la page a
  changé depuis, le refus se dit et ce qui est écrit reste. Une page pas enregistrée le montre, et quitter la vue le
  dit.
- `@codemirror/theme-one-dark` vient avec Crepe, mais `package.json` le déclare parce que `src/` l'importe.
