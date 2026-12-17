# La console : Réglages

« Que décides-tu pour elle ? » Chaque page ne règle qu'un sujet. Aucune n'a de sélecteur de pages en tête : le menu,
les onglets d'un lien et Tous les réglages y mènent.

| | |
|---|---|
| Adresses | `/admin/reglages/<page>` (le formulaire s'enregistre sur la même adresse) ; la sonde d'une page en JSON, `/admin/reglages/<page>/etat` |
| Sections | `app/settings_sections/` (`intelligence.py`, `persona.py`, `map_phone.py`, `plugins.py`) et celles des domaines (`settings.py` de leur `console/`) |
| Dessin | le formulaire `inspector/pages/settings_form.py`, l'annuaire `inspector/pages/settings_directory.py`, les onglets dessinés `app/handmade/tabs/settings.py`, Droits `app/handmade/rights.py` et `inspector/pages/rights.py`, Canaux `inspector/pages/canals.py`, Comptes `inspector/pages/accounts.py` |
| Moteur | `docs/moteur/canaux.md`, `docs/moteur/noyau.md` (paramètres et gestes) |
| Décisions | 0061, 0062, 0073, 0124, 0133, 0134, 0138, 0139, 0140, 0173, 0193, 0194, 0197, 0206, 0210, 0245, 0256, 0285, 0309, 0363 |

## Les règles à ne pas casser

- **Chaque page de réglages appartient à un seul lien du menu** ; les pages d'un même sujet derrière un lien (`also`)
  forment sa barre d'onglets.
- **Les réglages d'un plugin vivent dans sa destination, derrière sa roue** (ADR 0173, 0206) : Réglages n'y mène que
  par Configuration des plugins et l'annuaire ; la page de la roue allume le lien de sa destination.
- **Un fournisseur en échec est journalisé, sans basculement** (ADR 0073).
- **Un secret n'est jamais réaffiché** ; quand une variable d'environnement le fournit, la page la nomme, jamais sa
  valeur.
- **Une correspondance** (rôle → fournisseur, flux → autrice) garde son « — » : vide, la clé est absente et retombe sur
  son repli. Décrite ligne à ligne (`SettingsSection.describe`), elle est une table, et la page n'a qu'un formulaire.
- **Les rôles facultatifs n'ont pas de repli** (`OPTIONAL_ROLES`, `vocab/episodes.py` : rendre naturel, corriger) :
  sans modèle, ils sont coupés par choix, sans alarme, et aucun appel n'est fait (ADR 0140).
- **« Voir l'effet » n'écrit ni ne journalise rien** ; ce qui s'est accumulé n'est pas rejoué.
- **Droits ne crée aucun partage** : donner reste au propriétaire, la console retire (ADR 0210).
- Les commandes d'une page (« Nouveau jeton », « Revenir au fichier ») sont ses actions dans la barre de titre, chacune
  confirmée.

## Tous les réglages (`apercu`, ADR 0197)

- L'annuaire, construit à partir des pages déclarées sans charger leurs valeurs : une carte par rubrique, les pages
  qui vivent ailleurs comprises, sous le nom de leur destination (Courrier › Paramètres…) ; chaque page en une phrase.
- La recherche (`settings_directory.find`, que reprend la recherche globale) lit le titre, l'introduction, la rubrique
  et l'adresse de chaque page, et le nom et l'aide de chaque champ ; une page trouvée par un champ le dit. Les
  paramètres internes y sont repliés à part.
- Une liste d'entrées (des fournisseurs, des boîtes) se lit en fiches avec leurs valeurs non secrètes ; un fournisseur
  dit son type, sa clé, ses rôles, ses bornes, ses appels des dernières 24 h, et « Détail » déplie sa consommation
  rôle par rôle.

## Modèles de texte, modèles d'image (`intelligence.py`)

- **Fournisseurs** (`fournisseurs`) : une page par fournisseur — type, modèle (un sélecteur chargé chez lui), connexion,
  clé ; options avancées repliées ; ses budgets (contexte, sortie).
- **Qui sert quoi** (`roles`) : une ligne par rôle — sa famille, son fournisseur, son effort de réflexion (ADR 0285,
  `SettingsSection.beside`), ce qui le sert vraiment après replis et comment (« chaque appel échoue », en rouge).
- **Fournisseurs d'images**, **Qui dessine quoi** (`images-fournisseurs`, `images-roles`, ADR 0061) : les rôles `draw`,
  `edit`, `own`, ce qui sert chacun et où il tourne.

## Personnage (`persona.py`)

Onglets : Identité (`identite`), Portrait (`portrait`), Apparence (`apparence`), Sa parole (`parole`), Tempérament (`temperament`), Autrices
(`autrices`), Import / export (`document`).

- **Identité** : nom, nature, description, langue, fuseau. **Portrait** : le seul texte qui la décrit, lu partout
  (ADR 0138). **Sa parole** : ses exemples de voix, ses salutations, son fil de référence pour l'autrice.
- **Apparence** ouvre l'[éditeur du modèle libre](../../../frontend/Web/docs/apparence.md).
  L'onglet n'écrit pas dans le portrait ni dans la persona. Une révision regroupe le profil actif et les quatre
  variantes. Les chats web et Android reçoivent seulement la copie active via `GET /api/moi/apparence` (ADR 0379).
- **Tempérament** : une table de mixage (`SettingsSection.aside`) — tous ses curseurs par famille, l'aide du curseur
  touché à droite ; son caractère écrit par le modèle d'après ses curseurs (ADR 0139), suivi après « Enregistrer » par
  la sonde de la page ; la forme de son caractère ; partir d'un profil (`?profil=<clé>` pré-remplit, rien n'est
  enregistré avant « Enregistrer », `static/handmade/temperament.js`) ; « Voir l'effet » (`app/handmade/temperament.py`).
  Ses quatre choix en clair à côté de la forme, dont « Tombe amoureuse de » (ADR 0363).
- **Autrices** (`app/authors.py`, `app/handmade/authors.py`, ADR 0124, 0140) : ses autrices en cartes, puis où elles
  écrivent, flux par flux ; un bandeau quand aucun modèle ne sert « rendre naturel ». Les codes portent toute la forme
  du flux.
- **Import / export** : le document YAML, l'historique des révisions ; « Revenir au fichier » sous « ⋯ ».

## Configuration des plugins (`plugins`)

- Une ligne par plugin composé — ce qui s'y règle, ses pages de réglages (nommées par leur destination), ses paramètres
  avancés, où s'en servir —, tirée d'`app/settings_sections/plugins.py` (`PLUGINS`, une entrée par paquet de
  `plugins/`, que `tests/protocol/test_settings_pages.py` compare) ; puis ce qui se branche sans être un plugin.
- Où vivent leurs réglages : Courrier, Teams, Agendas, Ses outils et Réveils par API › Paramètres ; Ses sens › Flux
  suivis, Accès des appareils, Transcription vocale. Les réglages d'une app restent sur sa fiche, dans la Forge.

## Carte et téléphone (`map_phone.py`, ADR 0197)

Onglets : Carte de sa position (`carte`), Lieux et adresses (`lieux`), Itinéraires (`itineraires`), Données
touristiques (`tourisme`), Avis (`avis`), Réchauffage des caches (`rechauffage`), Notifications du téléphone
(`notifications`).

- **Carte** (ADR 0193) permet de choisir la source des tuiles. Pour démarrer, suis le
  [guide de chargement d’OpenStreetMap](../../deploy/docs/cartes.md).
  **Lieux** (ADR 0194, 0244) : l'index des lieux de l'écran Carte (refait par `mika carte lieux`) et les adresses.
  **Itinéraires** (ADR 0194) : qui les calcule (aucun, le Valhalla public de FOSSGIS, un Valhalla à toi).
- [**Données touristiques**](../../deploy/docs/cartes-tourisme-avis.md#datatourisme) (ADR 0245) utilise la clé
  enregistrée dans la console ou, à défaut, `MIKA_DATATOURISME_API_KEY`.
- Consulte les [limites de Google Places](../../deploy/docs/cartes-tourisme-avis.md#google-places) avant de
  renseigner **Avis (Google)** (ADR 0256) ou `MIKA_GOOGLE_PLACES_API_KEY`. Les compteurs de `cartes/quotas.db`
  ne couvrent que cette instance. Une autre installation utilisant la même clé consomme le même quota chez le fournisseur.
- **Réchauffage** (ADR 0245, 0256) : le passage du soir, le budget de chaque source, « Réchauffer maintenant ».
  **Notifications** (ADR 0077) affiche le projet Firebase, les téléphones notifiables et le dernier échec.
  [Configurer le projet et vérifier la réception sur Android](../../deploy/docs/telephone.md).

## Paramètres avancés (`comportement`, et `comportement-<faculté>`)

- La vue d'ensemble : d'où vient une valeur (quatre sources), les facultés et plugins par famille
  (`PARAM_FAMILY_NAMES`, `app/console.py`), ce que pilote chaque curseur du tempérament.
- Une faculté : ses groupes en colonne, chaque paramètre avec sa valeur, sa provenance, ses bornes et son sens, en
  notation décimale française, renvoyé tel quel ; une surcharge se pose en changeant la valeur ; « Voir l'effet » dit
  les lignes de l'arbitre et les faits qui changeraient (avant → après).

## Comptes (`comptes`)

- Qui se connecte et qui pilote la console, un compte par entrée, avec sa dernière connexion ; « Ajouter un
  utilisateur » (le chat, sans la console) et « Ajouter un opérateur ».
- La page d'un compte : modifier (nom, opérateur, actif, mot de passe), « Fermer ses sessions », ses applications
  connectées (« révoquer », ADR 0062) et « Nouveau jeton » — montré une fois, à l'opératrice qui l'a créé, il ne tombe
  pas avec le mot de passe. Tout est audité.

## Droits (`droits`, ADR 0133, 0134, 0210)

- Ce qu'elle a, ressource par ressource, une sorte par sous-onglet (`app/handmade/rights.py::SUBTABS`, puis Partages et
  Ce que le code fixe) ; un domaine apporte la sienne par sa part (`OutsidePart`, `RightsSort`).
- Chaque ressource avec sa description pour l'opératrice (`app/console.py::FAMILY_ABOUT`, puis `labels["about"]` des
  domaines : jamais la phrase de sa voix), ses outils, « détail des accès » (`?detail=<ressource>`).
- Les droits exacts, outil par outil, seulement quand on a choisi qui (`?qui=`) et par quel canal (`?canal=`) : la règle
  du moteur appliquée, jamais une recopie.
- Le tableau d'un agenda se règle ici (`?regler=1`, `POST /admin/reglages/droits/agenda`, audité
  `console.droits.agenda` ; sa part : `app/domains/agenda/console/rights.py`).
- **Coffres** (ADR 0329) : une colonne par coffre, ses catégories et ses entrées réglées à part (`RightsSort.body`) ;
  le tableau de chacune se règle ici (`?detail=coffre:categorie:<n>&regler=1`, `POST /admin/reglages/droits/coffre`,
  audité `console.droits.coffre`). Sa ligne par défaut est le niveau de son propriétaire : une ligne ne le dépasse
  jamais — refusée à l'enregistrement, ramenée au calcul si le propriétaire baisse son niveau ensuite —, et il ne
  peut que baisser (écrit alors dans son coffre). Sa part : `app/domains/vault/console/rights.py`.
- **Serveurs** (ADR 0334) : une colonne par personne, ses machines et leur niveau ; le tableau d'une machine se règle
  ici par son propriétaire seul (`POST /admin/reglages/droits/serveurs`, audité `console.droits.serveurs`), « lire »
  sur celles des autres. Une ligne ne dépasse jamais le niveau de la machine ; la ligne par défaut ne peut que
  baisser. Sa part : `app/domains/bastion/console/rights.py`.
- **Partages** : une ligne par partage ; « Retirer » une boîte, un compte Teams ou un agenda
  (`POST /admin/reglages/droits/partages`, par l'écriture de son propriétaire, `app/me/sharing.py::write_share`) ; un
  service se retire sur ses lignes d'accès, une entrée du coffre ou une machine sur sa fiche (`ConsolePart.unshared`).
  Les partages que la base d'un domaine tient (le coffre, les machines) y viennent par sa part (`SharingPart.stored`).

## Canaux (`canaux`, ADR 0132, 0134)

- Un sous-onglet par type (le chat web, l'app Android, Teams, le courrier, Internet, elle seule), ses instances
  repliées, chacune avec son tableau : ce qu'il laisse passer au plus ; sur tes comptes, ce qu'elle prépare d'elle-même
  et comment ça part. `?canal=` ouvre un tableau ; chaque bouton envoie tout le tableau
  (`POST /admin/reglages/canaux/regler`).

## Historique des réglages (`journal`)

- Jour par jour, chaque réglage enregistré (qui, quoi, sur quoi) et chaque journalisation des paramètres, celles d'un
  même moment réunies en une ligne.
