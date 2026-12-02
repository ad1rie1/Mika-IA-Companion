# L'écran Coffre : tes mots de passe, dont Mika se sert sans les voir

Une rubrique du tiroir après Contacts (ADR 0329), sans pastille : ses demandes d'accord sont dans le chat. Tes mots de
passe, tes clés d'API et tes notes sécurisées, rangés par catégorie, ce qu'on te partage, ce que Mika peut en faire.

| | |
|---|---|
| Code | `app/src/main/java/fr/qwartz/mika/ui/vault/` : `VaultScreen.kt` (la liste, `Route.Vault`), `VaultEntryScreen.kt` (une entrée, `Route.VaultEntry`), `VaultFormScreen.kt`, `VaultCategoryScreen.kt`, `VaultImportScreen.kt`, `VaultSheets.kt`, `VaultChat.kt` (le chat), `VaultUi.kt` (FLAG_SECURE, le presse-papier), `Unlock.kt` (l'empreinte) |
| Données | `app/src/main/java/fr/qwartz/mika/data/moi/vault/` (`VaultApi`, `VaultRules`, `VaultForms`, `VaultSecrets`) |
| Ailleurs | Paramètres › Services MCP › un service : `app/src/main/java/fr/qwartz/mika/ui/tools/McpVault.kt` ; Paramètres › Partages : `app/src/main/java/fr/qwartz/mika/ui/settings/SharesPage.kt` |
| Protocole | `backend/docs/protocole-moi/coffre.md` (§ 16), le champ `vault` de `backend/docs/protocole-moi/services-mcp.md`, les notes `vault` et `vault_code` de `backend/docs/protocole-chat/serveur.md` |
| Le web | `frontend/Web/docs/coffre.md` |
| Maquette | `maquette/ecrans/coffre.js`, `maquette/ecrans/coffre-ailleurs.js` |
| Décisions | 0329, 0308 |

## Les règles à ne pas casser

- **Aucune valeur sans geste.** Une liste, une fiche, une carte lue en `GET` n'en portent jamais. Révéler, copier, le
  code 2FA, une ancienne version, une carte du chat : **l'empreinte ou le code du téléphone d'abord** (l'invite du
  système, `BiometricPrompt`, sans bibliothèque de plus), puis le `POST` de l'API, qui l'inscrit à l'historique avec
  `android`. Chaque ouverture redemande. Un téléphone sans verrouillage d'écran n'ouvre rien (il le dit).
- **Ce qui donne la valeur à quelqu'un d'autre demande l'empreinte aussi** (`VaultGates`) : partager une entrée ou une
  catégorie (en changer le niveau compris), tendre une carte, ranger une entrée déjà là dans une catégorie partagée,
  brancher un service MCP sur une entrée, et décider depuis le chat « Faire passer » ou « Partager durablement ».
  Retirer un partage et refuser n'en demandent pas.
- **En `http`, le Coffre refuse hors de la maison** (`VaultTransport`) : vers une adresse qui n'est ni la boucle
  locale, ni le réseau local, ni Tailscale, il ne révèle, ne copie, ne montre de code, ne tire, ne crée ni ne change
  de valeur et n'importe rien — un bandeau le dit sur ses pages. Le refus du serveur (403, `insecure_transport`) se
  dit avec les mêmes mots.
- **Rien d'une valeur ne se garde** : ni base, ni cache, ni journal, ni état sauvé (`rememberSaveable`, une route).
  Une valeur révélée vit dans son modèle, en mémoire, 30 s (`hide_after_s`), puis se masque ; un code 2FA, jusqu'à la
  fin de sa période. Quitter l'écran efface ce qui se montrait, et une réponse arrivée après ne se montre pas ; quitter
  un formulaire, une catégorie ou l'import efface ce qu'on y avait tapé (pas une rotation). Les formes qui portent une
  valeur ne la disent pas par leur `toString`. Le texte d'une note sécurisée et les notes se tapent au clavier d'un
  mot de passe, sans correction (`VaultKeyboards`) : le clavier ne les apprend pas.
- **Copier** marque la valeur sensible (l'aperçu du presse-papier d'Android 13 ne la montre pas) et vide le
  presse-papier au bout de `hide_after_s` (`ClipPolicy`) : au premier plan, seulement s'il tient encore la copie du
  Coffre ; en arrière-plan, Android ne laisse rien lire, il le vide sans vérifier (une copie faite ailleurs entre-temps
  part aussi). L'identifiant et un champ en clair se copient sans empreinte : ils sont déjà dans la fiche.
- **Captures d'écran bloquées** (`FLAG_SECURE`) sur toutes les pages du Coffre, ses feuilles et ses fenêtres, la
  feuille « Une entrée de ton Coffre » d'un service MCP, et sur le chat tant qu'une de ses cartes du coffre montre une
  valeur ou un code (`SecureWindow`, dont la table ne retient aucune fenêtre).
- **Rien n'est recalculé** : un bouton n'existe que si `can` le permet ; ce qui règle une entrée (la catégorie, les
  sites, la clé pour le code, le niveau de Mika) reste à son propriétaire.
- **« Pour Mika »** ne montre que les quatre niveaux (en tuiles 2 × 2) et la phrase de celui choisi. Les apps et les
  services qui s'en servent sont dans l'onglet Partages, avec « Retirer ». La clé pour le code n'est que dans le
  formulaire.

## Les écrans

- **La liste** : chercher (le serveur cherche) ; Tout, Favoris et chaque catégorie en puces ; toucher le titre ouvre
  la feuille de tout le coffre ; en tête de Tout, À revoir et Partagées avec moi, chacune sa page ; ⋮ : Générer,
  Importer, Nouvelle catégorie, Trier. Elle suit le direct (`coffre`).
- **Une entrée** : Fiche · Partages · Historique (une carte qu'on te tend : sa seule Fiche). ⋮ : Faire passer,
  Déplacer, Versions précédentes, Supprimer ; une entrée reçue mène à « Ne plus la recevoir ».
- **Les formulaires** en plein écran (une entrée, une catégorie, l'import en deux pages) ; **les feuilles** pour
  générer (tiré sur le serveur), partager ou faire passer, les versions, déplacer, trier.
- **Le chat** : une note `vault` devient la carte « mot de passe », `vault_code` celle du code 2FA, lues par
  `…/coffre/cartes/<ref>` ; la ligne « Mika t'a passé … » au-dessus de sa bulle. Les cartes d'accord `vault.*` ont leur
  forme ; « Tout accepter » ne les prend jamais. « Faire passer » d'une demande `vault.pass` envoie `accept`,
  « Partager durablement » `share` (la trame `approval`).
- **Paramètres › Partages** : les partages du Coffre s'y lisent avec les autres (« Coffre « EDF » », Utiliser ou
  Modifier) ; un lien mène à l'entrée (ou à la catégorie) dans le Coffre ; y monter un niveau demande l'empreinte.
- **L'historique** dit ce qu'il garde d'après le serveur (`history_days`).
- **Paramètres › Services MCP › un service** : son jeton collé ici ou pris dans le Coffre (`entete:Authorization` et
  `Bearer `, ou un en-tête nommé), l'entrée choisie parmi toutes les tiennes ; une adresse qui mène ailleurs redemande
  l'entrée, choisie de nouveau (changer le type d'en-tête ne suffit pas).

## Ce qui diffère du web

- L'empreinte, FLAG_SECURE et le presse-papier marqué sensible sont d'ici (le web : la session suffit).
- Pas de lecture d'un QR code : il faudrait une bibliothèque de plus (le scanner de Google, ou ZXing) ; on colle la
  clé ou l'adresse `otpauth://`.
- Comme le web : le code 2FA ne s'affiche pas d'office, chaque part se révèle à part, des points en nombre fixe, pas de
  « Dupliquer », une carte de 24 h paraît dans « Partagées avec moi ».
- Pas de saisie automatique d'Android : elle viendra plus tard, avec l'extension.
