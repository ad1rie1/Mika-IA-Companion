# L'écran Coffre : tes mots de passe, dont Mika se sert sans les voir

Tes mots de passe, tes clés d'API et tes notes sécurisées, rangés par catégorie, et ce qu'on te partage (ADR 0329).
Trois zones comme KeePass : les catégories (chacune avec ce que Mika peut en faire), la liste, la fiche en onglets
Fiche · Partages · Historique. Le chat en montre une part : les cartes qu'elle te fait passer et ses demandes d'accord.

| | |
|---|---|
| Code | `src/screens/coffre/` : `index.ts` (la route, les lectures gardées, le direct, les gestes), `view.ts` (le dessin, pur), `words.ts` (les mots et les routes, pur), `secrets.ts` (ce qui se montre d'une valeur, et combien de temps ; le presse-papier), `form.ts` (créer, modifier, le générateur), `dialogs.ts` (catégorie, partager, versions, importer), `chat.ts` (le chat) |
| API | `src/api/vault.ts` |
| Protocole | `backend/docs/protocole-moi/coffre.md` (§ 16) ; les notes `vault`, `vault_code` : `backend/docs/protocole-chat/serveur.md` |
| Le moteur | `backend/docs/moteur/plugins/vault.md` |
| Maquette | `maquette/ecrans/coffre.js`, `coffre.css`, `coffre-ailleurs.js` (le chat) |
| Décisions | 0308, 0329 |

## Les règles à ne pas casser

- **Une valeur ne s'ouvre que d'un geste**, par un `POST` que l'API inscrit à l'historique : révéler, copier, le code
  2FA. Aucune lecture n'en porte une, et l'écran n'en demande jamais d'office (pas même le code 2FA à l'ouverture d'une
  fiche : chaque ouverture compte dans la cadence du serveur, 20 par heure).
- **Révélée, elle se masque de nouveau après `hide_after_s`** (30 s, dit par le résumé) ; **copiée, elle quitte le
  presse-papier** au bout du même délai quand le navigateur le permet (la page a la main, ou la reprend dans les cinq
  minutes ; une copie faite dans la page entre-temps n'est pas effacée). Elle ne vit qu'en mémoire (`secrets.ts`) : ni
  stockage du navigateur, ni cache, ni console. Les champs secrets ne se proposent pas au gestionnaire du navigateur.
- **Chaque bouton n'existe que si le serveur l'ouvre** (`can`) : un partage « Utiliser » révèle et copie ; « Modifier »
  change aussi le contenu ; la clé pour le code, la catégorie, les sites, le favori, le niveau de Mika, supprimer,
  partager et tendre une carte sont à son propriétaire. Une modification n'envoie que ce qui a changé
  (`form.ts::entryChange`) : une valeur laissée vide reste celle d'avant.
- **« Pour Mika » ne montre que les quatre niveaux et la phrase du sien.** La clé pour le code n'est que dans le
  formulaire ; les apps et services qui s'en servent sont dans l'onglet Partages, avec « Retirer ».
- **Une carte qu'on te tend s'ouvre par sa référence** (`c<n>`), jamais par les routes d'une entrée : elle se range
  dans « Partagées avec moi » sous cette référence, avec sa seule Fiche.
- **Le rose n'est qu'à Mika** : ce qu'elle peut en faire, ce qu'elle a fait (l'historique), ses cartes du chat.
- **Jamais en clair sur Internet** : en http hors du réseau local, le serveur refuse ce qui rend ou reçoit une valeur
  (403 `insecure_transport`, `ApiError.code`) ; le résumé le dit d'avance (`secure`), et la liste porte alors un
  bandeau (`view.ts::insecureStrip`) avant qu'on essaie.

## Les routes

- `#coffre/<vue>/<entrée>/<onglet>` : vue `tout`, `favoris`, `cat-<n>` (0 : hors catégorie), `recus`, `partages`,
  `sante` ; l'entrée, son numéro ou `c<n>` ; l'onglet, `partages` ou `historique` (`words.ts::readRoute`).
- Après Contacts dans la barre du haut ; sur un téléphone, sous « Plus », la liste puis la fiche avec son retour ;
  « Pour Mika » y range ses quatre niveaux en tuiles 2 × 2, comme l'app Android.

## Ce qui s'y fait

- La fiche : l'identifiant, la valeur (Révéler, Copier), la force et les versions, le code 2FA (« Afficher le code »,
  puis l'anneau des secondes), les sites (un lien vers chacun, un motif `*.` non), les champs en plus, les notes
  scellées (chacune se révèle à part), les alertes de santé (« Aussi : … » d'un réutilisé, « Garder les deux » d'un
  doublon laissé par un import).
- Créer et modifier (le générateur du serveur, lire un QR code quand le navigateur sait le faire), une catégorie (son
  icône, sa couleur, le niveau de Mika par défaut, son partage), partager une entrée ou la tendre pour un temps, ses
  versions (révéler, restaurer), déplacer, « Dupliquer » (la copie se fait sur le serveur, scellé à scellé),
  supprimer, « Ne plus la recevoir ». « Partagée avec Léa, Julien (carte) » vient des destinataires que la liste dit
  (`recipients`) ; une carte reçue ne montre rien de la catégorie de son propriétaire.
- Importer en deux temps : l'aperçu, puis le plan (où va chaque groupe, les doublons, ce que Mika fait de ce qui
  arrive : invisible par défaut) ; le fichier part deux fois, rien n'est gardé entre les deux.
- L'historique, filtré comme le serveur le range (Tout, Mika et les services, Personnes, Changements), dit en mots
  (`words.ts::historyText`) ; pour une entrée qu'on te partage, tes seuls gestes. Ce qu'il garde vient du serveur
  (`history_days`) ; une personne oubliée y reste, sans son nom.

## Dans le chat (`chat.ts`)

- Les notes `vault` et `vault_code` d'une parole : la ligne « Mika t'a passé… » au-dessus de sa bulle, la carte dessous,
  lue par `GET …/coffre/cartes/<ref>` ; Révéler, Copier, le code 2FA comme dans la fiche. Une note sans `ref` (une
  carte échue) ne montre que sa ligne. Le message garde la note (le nom et la référence), jamais ce que la carte montre.
- Les cartes d'accord du coffre (`vault.pass`, `vault.link`, `vault.use`) prennent la forme de la maquette ; leurs
  boutons sont ceux de toute carte. « Partager durablement » envoie la décision `share` de la trame `approval` quand la
  carte la propose (`choices`), aux conditions d'un accord. « Tout accepter » (ADR 0170) ne les accepte jamais
  d'office : seul leur propriétaire décide.

## La sorte « Clé SSH » (ADR 0332)

- Une clé SSH ne se crée pas à la main : on la génère (Ed25519, sur le serveur) ou on l'importe, depuis Serveurs ou
  Paramètres › Serveurs (`screens/serveurs/dialogs.ts`) ; elle naît dans la catégorie « Serveurs ». Le choix de la
  sorte d'une nouvelle entrée ne la propose donc pas (`form.ts`, `TypedKind`).
- Sa fiche montre la clé publique et l'empreinte (Copier, sans ouverture au journal : ce n'est pas un secret), le type,
  la phrase de passe (scellée ou non), et les comptes qui s'en servent, vers l'onglet Accès de leur machine (lus dans
  `GET …/serveurs/reglages`, `shared/store.ts::serversSettings`). La clé privée n'a ni Révéler ni Copier.

## Ailleurs que l'écran

- **Paramètres › Services MCP** (`screens/outils/settings.ts`, `words.ts::vaultChange`) : « Collé ici » ou « Pris dans
  le Coffre », le jeton (`Authorization: Bearer …`) ou un en-tête nommé, une de tes entrées avec une valeur ; ce que la
  console règle d'autre (le jeton, une variable) reste. Une adresse qui mène ailleurs redemande l'entrée.
- **Paramètres › Partages** (`screens/parametres/shares.ts`) : une entrée ou une catégorie du coffre partagée, son
  libellé, ses niveaux (`utiliser`, `modifier` : ceux que le serveur dit, `levels`), « Ouvrir » dans le Coffre.

## Le direct

- Le sujet `coffre` relit le résumé, la liste, l'entrée ouverte et son onglet si elle est nommée, et les cartes du
  chat ; un écran au second plan se relit à son retour. Une ouverture (révéler, copier) écrit aussi à l'historique :
  la fiche se relit, la valeur révélée reste jusqu'à son délai.
- L'anneau du code 2FA bat chaque seconde tant qu'un code se montre, sans rien relire (`tools/timers.test.ts`) ; un
  code échu disparaît, on le redemande d'un geste.
