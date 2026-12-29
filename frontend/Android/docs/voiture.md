# La carte dans la voiture (Android Auto)

L'écran de la voiture montre la carte de Mika : ce qu'il y a autour de soi, un lieu, ce qu'elle a trouvé, tes voyages,
la recherche, et un **mode GPS** où elle guide elle-même (ADR 0383). Le téléphone fait tout tourner ; la voiture
affiche. Le serveur calcule les trajets, le téléphone suit.

| | |
|---|---|
| Les écrans | `app/src/main/java/fr/qwartz/mika/car/` : `MikaCarService` (l'entrée, la session, ce que la voiture sait du guidage), `CarPage` (la base d'un écran), `HomePages`, `PlacePages`, `TripPages`, `DrivePages` |
| Ce qu'ils partagent | `CarDeck` (un par branchement : la carte, la position, le serveur, partir), `CarKit` (les gabarits), `CarWords` et `CarManeuvers` (les mots et les flèches, purs) |
| La carte | `CarSurface` (la surface de la voiture), `CarMap` (MapLibre et ce que nous dessinons dessus), `CarScene` (ce qu'un écran y pose, pur) |
| Le guidage | `app/src/main/java/fr/qwartz/mika/data/guide/` : `Guide` (l'état, le recalcul, les étapes), `GuideRoute`, `Follower` (où l'on est sur le trajet), `Herald` (quoi dire, quand), `Simulation`, `CarMemory` ; la position : `app/src/main/java/fr/qwartz/mika/core/DriveLocation.kt` |
| Hors de l'écran | `GuideService` (le service et sa notification), `GuideVoice` (la voix du téléphone) |
| Le style | `app/src/main/java/fr/qwartz/mika/data/moi/carte/DriveStyle.kt` : celui de la carte, pour conduire |
| Protocole | `backend/docs/protocole-moi/carte/guider.md`, `backend/docs/protocole-moi/carte.md` |
| Maquette | `maquette/auto/index.html` |
| Décisions | 0383 ; 0077, 0119, 0195 |

## Les règles à ne pas casser

- **L'hôte dessine, nous remplissons.** Les listes, les volets et les boutons sont des gabarits de la bibliothèque
  `androidx.car.app` ; seule la carte est à nous. Sur la carte d'un GPS, Google n'admet que ce qui sert à conduire.
- **Cinq gabarits de suite, pas plus**, avant un guidage : au sixième, l'hôte ferme l'app. Le plus long chemin en fait
  juste cinq. Un écran en coûte donc un seul ; la section suivante dit comment.
- **Pendant un guidage, l'hôte retire nos boutons de carte** des écrans de liste, pour y montrer la prochaine manœuvre.
  Ce dont on a besoin là se met dans la liste (`AlongPage`), pas dans la bande du haut.
- **Un message tient en deux lignes** quand il a des boutons : le reste est coupé.
- **La position reste sur le téléphone.** Elle se lit tant que l'écran de la voiture montre Mika, ou qu'elle guide.
  Partent : les points d'un trajet (au départ et à chaque recalcul), et l'endroit autour duquel on cherche. « Lui dire où je
  suis » garde son propre réglage.
- **Partager un trajet avec Mika** (0403), dans Paramètres › Position, autorise `JourneyShare` pour un seul
  guidage réel, en cours ou à venir. L'accord reste en mémoire. Seul l'état du trajet est transmis, y compris
  si l'écran du téléphone est fermé. Le réglage permet de retirer une arrivée. Les étapes intermédiaires,
  simulations et interruptions ne déclarent aucune arrivée. Voir `backend/docs/protocole-moi/carte/guider.md`.
- **La voix lit les consignes, et rien d'autre** ; elle est celle du téléphone, et baisse la musique le temps d'une phrase.
- **Rien d'inventé** : ni trafic, ni radars, ni voies, ni prix. Une limitation inconnue ne s'affiche pas.
- **Le téléphone tranche, la voiture suit** : l'état du guidage est dans `AppGraph.guide`, pas dans un écran. La voiture
  débranchée, il s'arrête ; rebranchée peu après, on peut reprendre.

## Le compte des écrans

L'hôte compte un cran par gabarit neuf, jusqu'à cinq, et jamais une liste en cinquième. `TaskSteps` tient le même compte.
Son code est public (`TemplateValidator`, dépôt `Car/Templates` d'AOSP) ; voici ce qu'il en faut savoir.

- **Gratuit** : sortir de « en cours » ; redire une liste avec les mêmes titres de lignes, ou un volet avec autant de
  lignes et les mêmes titres ; ce que montre un écran au moment où l'on y revient. Un GPS remet le compte à un.
- **Revenir ne rend un cran que si l'hôte voit l'écran.** Revenir et ouvrir d'un même geste ne rend rien.
- **Il y a deux sortes de voitures** (`CarDeck.lenient`). Les tolérantes laissent une liste changer sous le même titre,
  et font attendre dix secondes, après un retour, un écran que personne n'a demandé. Les strictes comptent tout.
- Changer ce qu'un écran montre passe donc par `change` : sur place dans une tolérante, par l'écran du dessous dans une
  stricte. Son titre reste le même : c'est pourquoi le jour d'un voyage est sur le bouton.
- **L'accueil est sous tous les autres** : il ne change de lignes qu'au retour. Un refus s'affiche par-dessus lui.
- **Rien ne se redit sans raison juste après un retour** : une voiture tolérante servirait d'abord cette mise à jour, et
  l'écran qu'on touche attendrait quelques secondes. L'accueil ne se relit donc que s'il a vieilli.
- Un écran se lit avant de s'ouvrir (`open`) et se redit par `refresh`, jamais par `invalidate` : l'hôte espace les
  mises à jour rapprochées, et en perd.

Pour voir son compte sur l'émulateur : `adb shell setprop log.tag.CarApp.H.Dis VERBOSE`, relancer l'hôte, puis
`adb logcat -s CarApp.H.Dis` (« Task step currently at 3 of 5 »). Il est tolérant : pour essayer le chemin strict, mettre
`lenient` à faux le temps d'une construction (l'écran d'après met alors dix secondes à venir).

## Comment ça marche

- **La carte** est une vraie `MapView`, montrée sur un écran virtuel dont l'image est la surface de la voiture. Les gestes
  arrivent de l'hôte (`onScroll`, `onScale`) et se traduisent pour elle. L'hôte reprête parfois la même surface : on la
  passe au même écran virtuel, un neuf ne pourrait pas s'y brancher et la carte resterait blanche.
- **Suivre** : chaque position se pose sur le tracé (`Follower`), près de là où la précédente laissait l'attendre : jamais
  au-delà d'une étape où l'on n'est pas passé, ni avant une étape faite. Garé tout près d'une étape ou de l'arrivée, on y
  est, même si le GPS ne va pas jusqu'au bout.
- **Recalculer** : loin du tracé pendant quelques secondes, on l'a quitté, et `Guide` en redemande un dans le sens où l'on
  roule. L'ancien reste affiché, en gris. Tant que rien ne répond, la demande s'espace, et repart dès que le réseau
  revient ; l'écran distingue « Pas de réseau », « Mika ne répond pas » et « Pas de trajet d'ici ».
- **Les limitations** se demandent par portions, en avançant.
- **« Sur la route »** : les lieux devant soi, avec le détour qu'ils demandent (mesuré par le serveur). En choisir un
  l'ajoute comme étape.
- **« Autre GPS »** envoie `geo:lat,lon` à la voiture, qui ouvre le GPS choisi. Si c'est Mika, elle le dit au lieu de
  tourner en rond (`CarDeck.bounced`). Une autre appli ou l'assistant peut aussi lui demander un trajet (`GeoTarget`).
- **Ce que le téléphone garde** (`CarMemory`) : les dernières destinations et les arrêts où l'on est passé ; effacés à la
  déconnexion.

## Ses écarts avec la maquette

- La loupe, pendant un guidage, ouvre un choix en liste (« Sur la route » : stations, manger, bornes, un autre lieu), au
  lieu des stations avec des boutons au-dessus : l'hôte retire ces boutons.
- « Ouvert » est en couleur sous le nom du lieu ; le jour d'un voyage est sur un bouton (« Jour 2/4 »), pas dans le titre ; à l'arrivée, « Arrêt suivant » est en
  haut.
- Choisir un résultat de recherche mène au départ ; pendant un guidage, il s'ajoute comme étape.
- Sans destination (« GPS »), pas de limitation : elle demanderait d'envoyer la position en continu.
- Un écran demande la position précise la première fois.
- Dans un tunnel, la voiture attend le GPS à l'endroit où il s'est tu.

## L'essayer

| Où | Comment | Ce que ça vaut |
|---|---|---|
| Un émulateur de voiture | plus bas | le vrai hôte de Google, sans téléphone ni voiture |
| Le simulateur d'Android Auto (*Desktop Head Unit*) | un téléphone branché en USB, les « Sources inconnues » d'Android Auto cochées | la projection, comme en voiture |
| Une vraie voiture | l'app installée depuis le Play Store ; une piste de test interne suffit | il faut un compte développeur Google Play |

**Installée à la main, l'app n'apparaît pas dans une vraie voiture** : Android Auto n'y ouvre une app de cette sorte que
si elle vient du Play Store. Une telle version ne doit contenir ni le modèle 3D acheté ni les portraits (`README.md`), et
le serveur doit répondre en `https://` hors de la maison.

L'émulateur de voiture montre nos écrans par `CarAppActivity`, présente en version de débogage seulement :

```bash
sdkmanager "system-images;android-34-ext9;android-automotive-playstore;x86_64"   # l'hôte n'est que dans celle du Play
adb install -r app/build/outputs/apk/debug/app-debug.apk      # puis se connecter dans l'app
adb shell am start -n fr.qwartz.mika.debug/androidx.car.app.activity.CarAppActivity
adb emu geo fix 6.129 45.899                                  # longitude, latitude
# jouer les trajets sans rouler :
adb shell dumpsys activity service fr.qwartz.mika.debug/fr.qwartz.mika.car.MikaCarService AUTO_DRIVE
adb shell cmd car_service day-night-mode night                # ou day
```

Une voiture a deux utilisateurs Android : si `pm` ou `install` ne trouve pas l'app, ajoute `--user 10`.

## Ce que gardent les tests

- Le guidage (JVM) : suivre un vrai trajet, le quitter, les annonces, les étapes, les panneaux, sur deux itinéraires
  réels (`app/src/test/resources/guide/`).
- Les écrans (JVM) : les mots des écrans, une flèche pour chaque sorte de manœuvre du serveur, le compte des écrans.
- `CarSurfaceTest` (instrumenté) : MapLibre se dessine bien sur une surface qui n'est pas la nôtre, rendue puis reprêtée.
- Les écrans eux-mêmes n'ont pas de test : l'hôte refuse un mauvais gabarit à l'exécution. Un écran changé se regarde
  donc sur l'émulateur de voiture, de jour, de nuit, et pendant un guidage.
