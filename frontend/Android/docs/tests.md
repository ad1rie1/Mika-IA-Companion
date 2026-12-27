# Les tests

Le cœur de l'app est du Kotlin pur, testé sur la JVM sans émulateur : le protocole, le fil, la socket, les
notifications, les fichiers, les règles de chaque écran, ses API contre un faux serveur et ses modèles contre une
fausse API. Les tests instrumentés éprouvent Room et quelques écrans Compose sur un émulateur ou un téléphone.

| | |
|---|---|
| Les tests JVM | `app/src/test/java/fr/qwartz/mika/` (un dossier par paquet de l'app) ; leurs données : `app/src/test/resources/` (`frames/`, les trames ; `carte/`, le style du web et le contrat des fiches) |
| Les tests instrumentés | `app/src/androidTest/java/fr/qwartz/mika/` : `ChatStoreTest` (Room en mémoire), `ChatScreenTest`, `LoginScreenTest`, `MindScreenTest`, `CarSurfaceTest` (la carte de la voiture) |
| Les réglages des tests | `app/build.gradle.kts` (`testOptions`) |

## Les lancer

Suis la [préparation Android](../README.md#construire), y compris l'installation des dépendances de
`frontend/Web`. Gradle construit le lecteur de Mika pour les tests aussi. Depuis `frontend/Android/` avec
`JAVA_HOME` et `ANDROID_HOME` définis, lance les commandes voulues.

```bash
./gradlew testDebugUnitTest          # les tests JVM
./gradlew lintDebug
./gradlew assembleDebugAndroidTest   # compile les tests instrumentés
./gradlew connectedDebugAndroidTest  # les lance sur un émulateur ou un téléphone branché
node tools/carte_style.mjs --check   # le style de la carte, tiré du web, est à jour
python3 tools/icones.py --check      # les icônes, tirées de la maquette, sont à jour
```

Sur une machine Linux partagée avec systemd, tu peux limiter les ressources des tests.

```bash
BORNE_MEM=5G BORNE_TEMPS=40m ../../scripts/borne.sh ./gradlew --no-daemon testDebugUnitTest
```

## Les règles à ne pas casser

- **Une règle d'écran vit dans une fonction pure** (`…Rules`, `…Policy`, `ChatTray`, `SearchRules`…) et se teste là ;
  l'écran ne fait que dessiner.
- **Une API de domaine est une classe ouverte** (`open class MailApi`…) : ses modèles se testent contre une fausse
  (`FakeMailApi`, `FakeTeamsApi`, `FakeAgendaApi`, `FakeProjectsApi`, `FakeTripsApi`, `FakeContactsApi`,
  `FakeSettingsApi`, `FakeAppsApi`, `FakeVaultApi`, `FakeServersApi`), qui répond quand le test le veut. Un ViewModel prend ce qu'il lui faut par ses `…Deps`.
- **Une API se teste contre un faux serveur** (`MockWebServer`) : les exemples du protocole recopiés tels quels dans
  le test, ce que chaque appel demande, le corps de chaque écriture (sous le jeton, sans CSRF, avec sa clé d'envoi),
  un refus en mots. Un changement du protocole se reporte dans ces exemples.
- **Les gardes lisent le code sans ses commentaires ni ses chaînes** : une doc qui nomme ce qu'il ne faut pas faire
  ne compte pas.
  - `LayersTest` : `core/`, `data/` et `service/` ne prennent rien des écrans (ni import, ni nom écrit en entier),
    sauf ce qui est listé nommément avec sa raison ; une exception qui ne sert plus refuse le test.
  - `TimedLoopsTest` : toute boucle qui attend est listée avec sa raison et son nombre (`docs/direct.md`).
  - `MergePathTest` : l'unique chemin vers la fusion d'une pull request (la route écrite une fois, un seul appel qui
    l'envoie, `ProjectsApi.merge`, un seul endroit qui fabrique son ordre, `MergeOrder`, un seul qui le lance,
    `MergeFlow`).
  - `TranslationsTest` : tout texte a son français et son anglais. Lui lit les chaînes : un texte français du Kotlin hors
    d'`either` est listé avec sa raison (un code du serveur, une clé).
- **Les règles se testent en français** ; `LanguageTest` en rejoue quelques-unes en anglais, dans des classes rechargées à
  part (un libellé est souvent une constante, calculée au chargement de sa classe).
- **Les mots de l'app se lisent tels quels** : `AppStrings` (`app/src/test/java/fr/qwartz/mika/data/moi/AppStrings.kt`)
  lit `res/values/strings.xml` pour la JVM, pluriels compris.
- Un `Log` oublié ne fait pas échouer un test JVM (`isReturnDefaultValues`).

## Ce que garde chaque famille

| Sujet | Les tests |
|---|---|
| La socket et les trames | `FrameCodecTest`, `MikaSocketTest`, `OkHttpWsTransportTest` (`FakeWsTransport`), `OutboxPolicyTest`, `StrandFramesTest`, `ServerBaseTest`, `BearerInterceptorTest`, `Base64AndFrameWriterTest`, `TimestampTest` |
| Le fil | `ChatSyncTest` (dont tes pièces qui apprennent de quoi se reprendre), `ChatEngineTest`, `StrandsTest`, `StrandSyncTest`, `WorkLogTest`, `ChatItemsTest`, `BubbleContentTest`, `InlineMarkupTest`, `ProMarkdownTest` |
| Le chat à l'écran | `ChatTrayTest` (ce qui se décide ici ou ailleurs, les brouillons comptés une fois, « Tout accepter », jamais un geste dans le navigateur), `ApprovalsTest`, `MapNotesTest`, `LookedNoteTest`, `SearchRulesTest`, `ExchangedFilesTest`, `AppForegroundTest` et `BackStackTest` (la conversation à l'écran ou non), `ChatCueTest` |
| Les fichiers, le partage | `AttachmentPolicyTest`, `ImagePlanTest`, `OutboxFilesTest`, `ComposerDraftTest`, `MikaFileRefsTest`, `ShareInboxTest`, `ShareParserTest` |
| La session | `AuthRepositoryTest` (une fermeture qui va au bout et rend le jeton), `AuthApiTest`, `AuthErrorsTest`, `TokenVaultTest`, `MeRepositoryTest` (rien de la session d'avant), `MoiApiTest`, `RedactTest` |
| « Ce qu'elle fait » | `InnerStateReducerTest`, `MindLabelsTest`, `StatusLineTest`, `MindCardsTest` |
| Mika dans le chat | les tests d'`avatar3d` (`AvatarControllerRealTest`, `AvatarRigRealTest` et `MotionNumbersTest` sur les vrais mouvements de `frontend/Assets/atelier/motions`), `AvatarDirectorTest`, `AvatarManifestTest`, `BlinkScheduleTest`, `ConversationCuesTest`, `AvatarWindowLayoutTest` |
| Les notifications | `NotificationPolicyTest`, `PushPayloadTest` (un message scellé par le serveur), `PushRegistrarTest` |
| La position, les messages | `WhereShareTest`, `PlaceLabelTest`, `PhoneReadingTest`, `PhoneKeysTest`, `PhoneQueueTest`, `PhoneOutboxTest`, `PhoneDraftsTest`, `PhoneHereTest` |
| Le direct | `ChangedFrameTest`, `LiveTest`, `LiveRulesTest` ; les écrans : `MailLiveModelTest`, `TeamsLiveModelTest`, `AgendaModelTest` |
| « Corriger », « elle s'y met » | `CorrectTest` (avec les vrais mots de `strings.xml`), `WorkTest` ; dans les écrans : `MailCorrectModelTest`, `TeamsCorrectModelTest`, `MailWorkModelTest`, `TeamsWorkModelTest` |
| Mail | `MailRulesTest`, `MailTextTest`, `MailApiTest`, `UnsentMailTest`, `MailSettingsRulesTest`, `MailFramePageTest`, `MailReaderFrameTest` ; contre `FakeMailApi` : `MailComposeModelTest`, `MailReaderModelTest`, `MailListModelTest`, `VisitOrdersTest`, `RecipientSuggestionsModelTest`, `BoxModelTest` |
| Teams | `TeamsRulesTest`, `TeamsApiTest`, `TeamsSettingsRulesTest` ; contre `FakeTeamsApi` : `TeamsThreadModelTest`, `TeamsAccountModelTest` |
| Agenda | `AgendaRulesTest`, `AgendaApiTest`, `AgendaModelTest` |
| Carte | `PolylineTest`, `SceneTest`, `MapWordsTest`, `CarteRulesTest`, `CarteStyleTest`, `CarteApiTest` (une redirection ailleurs comprise), `CarteFichesApiTest`, `FicheRulesTest`, `EventRulesTest`, `PhotoCacheTest`, `MapGeoJsonTest`, `MapFailuresTest`, `PlaceFicheModelTest` |
| Carte : itinéraires et voyages | `TripRulesTest`, `RouteRulesTest`, `TripRequestsTest`, `TripsApiTest` ; contre `FakeTripsApi` : `TripModelTest`, `TripReadsTest`, `TripEditorRowsTest`, `ShownOrdersTest` |
| Dans la voiture | `FollowerTest`, `HeraldTest`, `GuideTest` (sur deux vrais trajets, `app/src/test/resources/guide/`), `CarMemoryTest`, `DriveStyleTest` ; `CarWordsTest`, `CarManeuversTest` |
| Téléphone | `PhoneRulesTest`, `PhoneMoiApiTest`, `PhoneSettingsRulesTest`, `PhoneThreadModelTest` |
| Contacts | `ContactsRulesTest`, `ContactsApiTest`, `RecipientSuggesterTest`, `ContactsModelTest` |
| Coffre | `VaultRulesTest` (les règles, le presse-papier, FLAG_SECURE, le refus en `http`, les gestes qui demandent l'empreinte), `VaultApiTest`, `VaultKeyboardsTest` ; contre `FakeVaultApi` : `VaultModelTest` (rien ne s'ouvre ni ne se donne sans l'empreinte, rien en `http` hors de la maison) ; `VaultChatItemsTest`, `ChatTrayTest` (« Tout accepter » sans le coffre), `ServiceModelTest` |
| Serveurs | `ServersRulesTest` (le texte des autres sans caractère de contrôle, « 30 min » jamais pour une sensible, ce qui reste au propriétaire), `ServersApiTest`, `CastTest` (l'écran rejoué, le fichier téléchargé), `TerminalsTest` (les touches, les trames, une fausse socket) ; contre `FakeServersApi` : `ServersModelTest` ; `ChatTrayTest` (« Tout accepter » sans le bastion) |
| Apps | `KitDecoderTest` (les écrans de la vitrine tels que le vrai kit du serveur les rend, `app/src/test/resources/apps/` ; le bloc inconnu ; la lecture seule), `AppsRulesTest`, `KitTextTest`, `AppsApiTest`, `AppIconsTest` ; contre `FakeAppsApi` : `AppsModelTest` |
| Outils | `ToolsRulesTest`, `ToolsApiTest`, `ToolsSettingsRulesTest`, `ServiceModelTest` |
| Paramètres | `SettingsRulesTest`, `SettingsApiTest`, `PageMovesTest`, `SharesModelTest` ; les règles d'un domaine sont dans son paquet (`MailSettingsRulesTest`…) |
| Projets | `ProjectsRulesTest`, `ProjectsApiTest`, `ProjectsModelTest` ; le code : `CodeRulesTest`, `CodeApiTest`, `CodeModelTest`, `MergePathTest` ; la documentation et la suite de la fiche : `DocsRulesTest`, `SheetRulesTest`, `SheetApiTest`, `SheetModelTest` |
| Les gardes | `LayersTest`, `TimedLoopsTest` (dans `app/src/test/java/fr/qwartz/mika/`) |

## Ce qu'ils tiennent, à ne pas perdre

- Un modèle d'écran garde ce qui était montré quand une relecture tombe en panne, ne part qu'une fois sur un double
  appui, reprend sa clé d'envoi après une coupure, et ne pose rien sur un écran quitté avant la réponse.
- Projets : une attente rouverte montre ce que le serveur dit maintenant ; ce qu'on y tapait reste quand on la quitte
  puis la retrouve ; aucun geste de la fiche ne part pendant sa relecture ; un 409 n'est un conflit que si la page a
  bougé ; les clés d'une liste sont uniques quoi que rende le serveur (`keyed`).
- Le style de la carte : `CarteStyle` compose le même style que le web pour les cartes servies de référence
  (`docs/carte-maplibre.md`).
