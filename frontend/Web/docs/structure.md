# Ranger le code du client

Où va un morceau neuf de `src/`, et les gardes de `tools/` qui le vérifient. La carte de `src/`, dossier par dossier,
est dans `README.md`.

| | |
|---|---|
| Les gardes | `tools/layers.test.ts`, `tools/timers.test.ts`, `tools/dependencies.test.ts`, `tools/styles.test.ts`, `tools/extAssets.test.ts`, `tools/appsKit.test.ts`, `tools/modals.test.ts`, `tools/translations.test.ts` |
| La construction | `vite.config.ts`, `tsconfig.json` (`src/`, tests compris), `tsconfig.node.json` (`vite.config.ts` et `tools/`) |
| Décisions | 0187, 0308, 0319, 0380 |

## Les règles à ne pas casser

- **Ce qui est commun n'importe aucun écran** (`tools/layers.test.ts`) : `lang/`, `shared/`, `api/`, `live/`, `shell/`,
  `map/`, `mika/`, `login/`, `network/`, `types/` et `ui/` n'importent rien de `screens/`.
- **Aucun écran de domaine n'importe rien de `screens/parametres/`**, tests compris : Paramètres est un cadre qui
  importe leurs pages, pas l'inverse.
- **Une écriture passe par `sendJson` ou `sendForm`** (`api/moi.ts`), les seuls chemins qui portent le jeton CSRF ;
  une création porte sa clé d'envoi, pour qu'un double clic ou un réessai ne la refasse pas.
- **Chaque paquet qu'importe `src/` est déclaré dans `package.json`** (`tools/dependencies.test.ts`) : `tsc` compile
  `src/` tests compris, et un paquet présent seulement parce que npm l'a hissé casserait la construction le jour où
  npm le rangerait ailleurs.
- **Aucune minuterie qui relise hors de sa liste** (`tools/timers.test.ts`, `docs/direct.md`).
- **Une fenêtre ne ferme que la sienne** (`tools/modals.test.ts`) : un geste qui finit appelle `closeModal(sa
  fenêtre)`, pour ne pas fermer celle qu'on a ouverte par-dessus pendant qu'il attendait le serveur ; un
  `closeModal()` sans fenêtre est dans la liste de la garde, avec sa raison.
- **Le kit des apps suit le serveur** (`tools/appsKit.test.ts`, ADR 0322) : chaque bloc, chaque sorte de cellule et
  chaque icône qu'un écran d'une app peut nommer côté serveur se dessine ici (`docs/apps.md`).
- **Les gardes lisent le code par TypeScript** (`preProcessFile`, l'arbre du code), jamais par un motif : un
  commentaire qui nomme `../screens/…` ou `setInterval` ne compte pas. Une garde neuve fait de même.
- **Les modules repris de l'ancien client en 3D** (`network/`, `types/`, `ui/`) restent à leurs chemins (ADR 0319) :
  l'app Android en tient les portages, un changement de leur comportement se reporte là-bas (`docs/chat.md`).

## Écrire un texte (ADR 0380)

Le français s'écrit dans le code et sert de clé ; l'anglais vit dans `src/lang/en/<écran>.json`. Le mode d'emploi est
en tête de `src/lang/tr.ts`. `tools/translations.test.ts` nomme le fichier et la ligne de ce qui manque.

- **Tout texte qui se lit passe par `tr`** : tr`Répondre à ${nom}`, et sa traduction s'ajoute au catalogue de son
  écran (`commun.json` pour ce que plusieurs partagent). `tr` n'échappe rien : une valeur passe par `h()` avant.
- **Une phrase se traduit entière.** Jamais un morceau collé à un autre (« de » + nom) : l'anglais change l'ordre. Un
  mot à deux sens passe par `trc(contexte, texte)`.
- **Accorder** : `many(n)` choisit « s » ou rien, et rien d'autre (en anglais, `many(0)` est vrai) ; l'anglais
  s'accorde dans sa phrase, `{0#box|boxes}`.
- **Nombres, dates, ponctuation** : `locale()`, `decimal`, `percent`, `quoted`, `labelled`, `clauses` (`lang/tr.ts`),
  jamais `"fr-FR"` ni des guillemets français posés autour d'une valeur hors de `tr`.
- **Un texte que dit le serveur se montre tel quel.** S'il faut le comparer, il est nommé dans la garde, avec sa raison.

## Où va quoi

- **Une aide dont deux écrans ont besoin** vit dans `shared/`, jamais dans le dossier de l'un d'eux.
- **La page de réglages d'un domaine** s'écrit dans son écran (`screens/<domaine>/settings.ts`) et s'inscrit dans la
  liste de `screens/parametres/index.ts` (`docs/parametres.md`). De même, ce qu'un écran montre d'un autre domaine
  reste au dossier de son domaine : « Tes agendas » d'Outils et la carte d'accord du chat sont dans `screens/agenda/`.
- **Un domaine de l'API** a son client typé dans `api/<nom>.ts`, sur `api/moi.ts` (`getJson`, `sendJson`,
  `sendForm`, `apiUrl`).
- **Le rendu et les calculs sont purs** (`view.ts`, `markup.ts`, `format.ts`, `model.ts`, `words.ts`…), à part de
  l'état et des gestes (`index.ts` ou `<écran>.ts`) : vitest tourne sans DOM (`environment: "node"`), et c'est le
  pur qui se teste. Tout texte venu du serveur y passe par `h()` (`shell/dom.ts`).
- **Une lecture gardée** est un `Cached` (`shared/kit.ts`) : une relecture forcée suit celle en cours, un 404 efface
  ce qu'on avait lu, et l'écran ne se redessine que si ce qui est lu a changé.
- **Le stockage du navigateur** passe par `shared/storage.ts`, qui ne lève jamais.
- **« de Léa », « d'Adrien »** : `shared/names.ts::ofName`, le seul. **Compter un texte comme le serveur** (des
  caractères, pas des unités UTF-16) : `shared/text.ts`.
- **Les feuilles** : `styles/base.css` et `styles/chat.css` portés de la maquette, une feuille par écran sous
  `styles/ecrans/`, `styles/app.css` pour ce qu'elle ne montrait pas. Toute feuille vaut en clair et en sombre
  (`:root[data-theme="dark"]`).
- **Une règle de feuille se teste sur le disque** (`tools/styles.test.ts`) : vitest rend vide une feuille importée et
  n'applique pas les media queries.
