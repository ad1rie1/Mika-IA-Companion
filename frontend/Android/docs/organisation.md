# L'organisation du code

Les couches de l'app, ce que chacune a le droit de voir, et où se range ce qu'on ajoute. La carte des paquets, une
ligne chacun, est dans le README.

| | |
|---|---|
| Le graphe | `app/src/main/java/fr/qwartz/mika/core/AppGraph.kt`, créé par `MikaApp` |
| La navigation | `app/src/main/java/fr/qwartz/mika/ui/Navigation.kt` (`Route`), `app/src/main/java/fr/qwartz/mika/ui/MikaRoot.kt` ; les cibles d'une notification ou d'un raccourci : `DeepLinks` (`core`) |
| L'API par personne | `app/src/main/java/fr/qwartz/mika/data/moi/` (`MoiApi`, `MeRepository`, `MoiRules`, `MoiText`, `Live`, `Correct`) et un sous-paquet par domaine |
| Le cadre des rubriques | `app/src/main/java/fr/qwartz/mika/ui/shell/` (`Shell`, `LocalShell`, la barre du haut, le tiroir, `ChatCue`, `Load`, `FollowLive`, `MIcon`) |
| Ce que les écrans partagent | `app/src/main/java/fr/qwartz/mika/ui/components/` (et le kit des pages de Paramètres) |
| La garde des couches | `app/src/test/java/fr/qwartz/mika/LayersTest.kt` |
| Protocole | `backend/docs/protocole-moi.md` et ses fiches (`backend/docs/protocole-moi/`) |
| Décisions | 0235, 0308 |

## Les règles à ne pas casser

- **`core`, `data` et `service` ne voient jamais les écrans** : ni import de `fr.qwartz.mika.ui`, ni nom écrit en
  entier (`LayersTest`). La seule exception est listée avec sa raison : `UnsentMail` (`data/moi/mail`), dont la clé
  est la route d'une écriture.
- **Le graphe est fait à la main** (`AppGraph`, pas de Hilt), un par processus. Tout l'état de la socket et du fil vit
  dans un seul contexte sérialisé (`engine`) : les rappels d'OkHttp n'y font que poster, une trame est traitée
  jusqu'au bout avant la suivante.
- **Le téléphone écrit comme une session du web** (ADR 0235), sous son jeton : sans CSRF, jamais d'`Origin`. Un 401
  fait vérifier la session, qui se ferme si le jeton ne vaut plus (`MoiApi`).
- **Un geste porte sa clé d'envoi** (`SendKey`, l'en-tête `Idempotency-Key`) : un double appui ne part qu'une fois ;
  la même clé revient tant que le serveur n'a pas répondu et que le contenu n'a pas changé, une réponse en donne une
  neuve (un refus consomme la clé côté serveur).
- **Rien n'est recalculé côté app** : un écran montre la décision du serveur (droits, niveaux, ce qui attend) et
  n'ajoute un bouton que si le serveur le permet.
- **Une règle d'écran est pure et testée sur la JVM** (`…Rules`), l'écran ne fait que dessiner (`docs/tests.md`).
- **La base Room a des migrations écrites** (`MikaDatabase`) et ses schémas exportés dans `app/schemas/` : changer
  une entité, c'est une version de plus, sa migration et son schéma.

## L'API par personne (`data/moi`)

- `MoiApi` lit (`GET`) et écrit (`POST`, en JSON ou en `multipart`), dit les refus du serveur tels quels (en
  français, champ par champ) et ceux du réseau.
- `MeRepository` : `GET /api/moi`, qui est connecté, les pastilles du tiroir, si « Corriger » marche ; une lecture à
  la fois, relue au retour au premier plan, quand le direct dit `me` et après un geste qui change une pastille.
- `MoiRules` : ce que les domaines partagent (les niveaux, `SendKey`, « [À COMPLÉTER », les refus en mots) ;
  `MoiText` : les instants, les initiales ; `Correct` : « Corriger » (ADR 0307) ; `Live`, `LiveRules` : le direct
  (`docs/direct.md`).
- **Un sous-paquet par domaine** (`mail`, `teams`, `phone`, `contacts`, `agenda`, `vault`, `servers`, `settings`, `tools`,
  `carte`, `projects`, `apps`) : ses formes (celles de son § du protocole), son API (une classe ouverte, pour qu'une fausse la
  remplace), ses règles pures, et ce que ses pages de Paramètres règlent (`…SettingsModels`, `…SettingsRules`). Les
  écrans des apps de la Forge ont, en plus, le kit en classes scellées et son décodeur (`data/moi/apps/Kit`, `KitDecoder`).
- Une API se construit sur `AppGraph.moi` : par sa fabrique, au bout du fichier de l'API (`AppGraph.mailApi()`,
  `teamsApi()`, `phoneApi()`, `contactsApi()`, `agendaApi()`, `settingsApi()`), ou dans le ViewModel qui la prend.

## Les écrans (`ui`)

- **Un paquet par rubrique du tiroir** (`ui/chat`, `ui/mail`, `ui/teams`, `ui/agenda`, `ui/carte`, `ui/phone`,
  `ui/contacts`, `ui/vault`, `ui/servers`, `ui/tools`, `ui/projects`, `ui/apps`, `ui/settings`), plus `ui/mind` (« Ce qu'elle fait »), `ui/login`,
  `ui/viewer` (la visionneuse), `ui/avatar` (les portraits), `ui/map` (ce qui sert à toute carte) et `ui/theme`.
- **Un ViewModel par écran ou par sorte d'écran**, qui prend ce qu'il lui faut par ses `…Deps` (`MailDeps`,
  `TeamsDeps`, `ProjectsDeps`, `AgendaDeps`, `ContactsDeps`, `TripDeps`, `PhoneThreadDeps`, `SettingsDeps`) : il se
  teste sur la JVM contre une fausse API.
- **Les pages de Paramètres d'un domaine sont dans le paquet de son écran** : Boîtes mail dans `ui/mail`, Comptes
  Teams dans `ui/teams`, Agendas dans `ui/agenda`, Téléphones dans `ui/phone`, Services MCP dans `ui/tools`.
  `ui/settings` garde la page racine et l'aiguillage (`SettingsScreen`), Compte, Partages et « Ce téléphone »
  (`ThisPhonePages` : notifications, position, ses messages, apparence, données).
- **Toutes les pages de Paramètres sont faites du kit de `ui/components`** (`SettingsParts`, `SettingsPages`,
  `RulesEditor`, `WhereSwitch`). Un `SettingsModel` sert toutes les pages de sa sorte : un geste fige ce qu'il
  enverra en commençant, et quand il répond, rien ne se pose sur une page qui n'est plus la sienne (`stillOn`) ; son
  sort se dit en toast, nommé (`sayFor`).
- Le cadre (`ui/shell`) : aller, revenir, le tiroir, les toasts (`Shell`, `LocalShell`) ; `Parts.kt`, les petites
  formes que Mail et Teams partagent ; `Correct.kt`, « Corriger » dans un champ (`FieldCorrector`).

## Ce qui vient d'ailleurs

- **Les icônes** sont tirées du sprite de la maquette (`maquette/index.html`) par `tools/icones.py`, en vecteurs
  `res/drawable/ic_m_<nom>.xml`, dessinés par `MIcon` (la teinte vient de Compose). Une icône neuve s'ajoute au sprite,
  puis l'outil se relance ; `--check` dit si un vecteur a vieilli.
- **Le style de la carte** est tiré du web par `tools/carte_style.mjs` (`docs/carte-maplibre.md`).
- **Les mouvements de Mika** sont copiés de `frontend/Assets` à chaque construction (`docs/mika-dans-le-chat.md`).
- **Des portages du client web** : `ChatSync`, `MikaSocket`, `SceneMap`, `MiniMaps` (`docs/conversation.md`,
  `docs/carte-maplibre.md`) ; un changement de leur comportement se fait des deux côtés.
- Les mots des écrans sont dans `res/values/strings.xml`.
