# Mika dans le chat et sa fenêtre 3D

Dans le chat, Mika vit dans une petite fenêtre qui flotte sur le fil (ADR 0340). On voit sa tête et ses épaules,
dans la lumière de son humeur. Elle respire, cligne
des yeux, te regarde quand tu écris, salue à la mesure de ton absence (jamais joyeuse si elle est fâchée), bâille
fatiguée et s'endort la nuit (lumière bleue, « z », étoiles en thème sombre).

| | |
|---|---|
| La 3D | `app/src/main/java/fr/qwartz/mika/avatar3d/` (le VRM, le squelette, les mouvements, la machine à états, les couches du corps, le visage, les ressorts ; le rendu et ses cadrages : `Avatar3D`, `AvatarSurface`) |
| Sa fenêtre | `app/src/main/java/fr/qwartz/mika/ui/avatar/AvatarWindow.kt`, sa géométrie `AvatarWindowLayout.kt` ; sa place retenue : `app/src/main/java/fr/qwartz/mika/data/avatar/WindowPlace.kt`, `SettingsStore` |
| Ce que le fil lui dit | `app/src/main/java/fr/qwartz/mika/ui/chat/ConversationCues.kt` (`ConversationCues`, `SpeechTrack`) ; une réplique : `Utterance` |
| La scène, les portraits | `app/src/main/java/fr/qwartz/mika/data/avatar/` (`AvatarDirector` : la scène et le salut), `app/src/main/java/fr/qwartz/mika/ui/avatar/AvatarBackdrop.kt` |
| Le modèle libre | `app/src/main/java/fr/qwartz/mika/avatar3d/PortableAvatar.kt`, `app/src/main/java/fr/qwartz/mika/data/moi/AppearanceRepository.kt` et `../Web/src/appearance/mobile.ts` |
| Le modèle privé | `tools/vrm_mobile.py` |
| Les studios | `app/src/debug/java/fr/qwartz/mika/studio/` |
| Décisions | 0065, 0067, 0252, 0319, 0338, 0340, 0350, 0354, 0369, 0379, 0389 |

## Les règles à ne pas casser

- **Le modèle privé et ses portraits ne sont jamais versionnés** (licence de l'acheteur). `app/src/main/assets/avatar3d/`,
  `app/src/main/assets/avatar/` et `avatar-lab/out/` sont ignorés par git.
- **Les mouvements ont une seule source** : `frontend/Assets/atelier/motions` et
  `frontend/Assets/animations/manifest.json`, copiés dans l'APK à chaque construction (`copyAvatarMotions`,
  `app/build.gradle.kts`).
- **Seul ce qui arrive sous ses yeux se dit** : le premier fil vu (l'ouverture, un rattrapage) n'est pas une
  conversation en cours ; plusieurs bulles d'un coup sont un rattrapage, sauf celles d'une même réponse (ADR 0112).
- **Une seule horloge** (`Utterance`) montre la bulle et anime sa bouche : elles ne peuvent pas se décaler. Rien de
  cela ne vient du serveur.
- **Une parole déclenche un geste ; une humeur qui dérive ne change que la posture** (ADR 0067). D'où viennent
  ses gestes, et ce qui en fait entrer un dans la table des émotions : ADR 0353.
- **Un seul élément d'elle à l'écran** : son visage dans la barre du haut ne paraît que si sa fenêtre est rangée ou
  absente (avatar coupé, mode pro), comme sur le web (ADR 0338).
- **Elle ne se dessine que la vue visible, et n'a toutes ses images que quand elle bouge pour de bon** (ADR 0389) :
  `Pace` décide de sa cadence d'après ce qu'elle fait (`AvatarController.lively`), sa fenêtre et l'économiseur de batterie
  d'Android. Entre deux images rien ne se réveille, et ce qui bouge sans fin autour d'elle (les étoiles, les « z ») va à
  petits pas (`rememberSlowPhase`) : pas de `rememberInfiniteTransition` dans sa fenêtre.
- **Rien de lourd sur le fil principal** : le VRM, les mouvements et le squelette se calculent à côté (`AvatarBody`) ;
  seul Filament y reste, il veut toujours le même fil. Une image de l'animation ne crée presque aucun objet (les
  mouvements et les ressorts travaillent dans des tableaux) : un objet par os et par image, c'est le ramasse-miettes
  qui tourne sans arrêt.
- **Quitter le chat ne la jette pas aussitôt** : `AvatarKeeper` la garde deux minutes, pour un détour par un autre écran
  ou un téléphone qu'on tourne. Elle part dès que l'app quitte l'écran ou qu'Android manque de mémoire, et un téléphone
  modeste ne la garde pas. Un écran l'emprunte (`take`) et la rend toujours (`leave`).
- **La 3D se dessine toujours à la grande taille de la fenêtre**, réduite à l'affichage : changer de taille ne refait
  pas la surface. Le cadrage tête et épaules (`Framing.BUST`) garde l'œil de la caméra à la hauteur de ses yeux, comme
  le cadrage en pied : son regard tombe toujours sur toi.

## Sa fenêtre (ADR 0340)

- Le fil prend tout l'écran, sur un fond plein ; la fenêtre flotte dans sa zone, entre la barre du haut et ce qui
  attend au-dessus du champ, et rapetisse quand la place manque (le clavier ouvert).
- On la glisse : lâchée, elle va au coin le plus proche (son élan compte) ; poussée contre un bord, elle s'y range et
  n'en dépasse qu'une languette. Un toucher l'agrandit ou la rapetisse ; rangée, un toucher la ramène. Le lecteur
  d'écran a les mêmes gestes en actions (un coin, ranger).
- Son coin, sa taille et qu'elle soit rangée sont retenus sur le téléphone ; elle n'apparaît qu'une fois sa place
  relue. Par défaut : petite, en haut à droite.
- On peut lui caresser la tête (ADR 0354), en 3D seulement : un appui tenu sur sa tête (le téléphone vibre), puis le
  doigt qui va et vient dessus. La fenêtre ne bouge alors pas, et le doigt levé ne change pas sa taille ; glisser
  d'emblée et toucher restent les gestes de la fenêtre. `PetFinger` porte le doigt de la fenêtre à l'animation, qui y
  redit à chaque image où est sa tête (`Framing.head`) ; `app/src/main/java/fr/qwartz/mika/avatar3d/Petting.kt`,
  jumeau de `petting.ts` du web, dit si c'est une caresse et comment elle la prend. Elle le sait (ADR 0369) : la
  caresse finie, l'animation en rend la durée au doigt, et l'écran du chat envoie la trame `gesture`, jamais en file ;
  le serveur la lui fait savoir, et elle peut y répondre ou se taire.

## Elle vit la conversation (ADR 0067)

- Chaque bulle de sa réponse arrive entière, comme un SMS, quand sa bouche commence à la dire ; la suivante attend,
  ses trois points à sa place. Toucher la bulle la fait taire.
- Un message qu'on envoie, elle le lit, puis hoche la tête. En mode pro, elle quitte le chat.

## Le modèle et le repli

- Dans la console, ouvre [Réglages › Personnage › Apparence](../../Web/docs/apparence.md). **Appliquer au chat**
  change le modèle du chat sur le Web et sur Android. **Reprendre le modèle habituel** désactive le profil.
  Le chat connecté lit `GET /api/moi/apparence` à l'ouverture, sur changement des réglages et à la resynchronisation.
  Il garde le dernier profil en mémoire si le serveur est indisponible et l'oublie à la déconnexion.
- Gradle lance `../Web/tools/buildMobileAvatar.mjs` pour embarquer le modèle libre VRM 1.0, sa vignette et le
  lecteur Three.js de l'atelier. Une WebView limitée aux ressources de l'APK affiche le profil actif.
  Compose garde la main sur les gestes et sur l'horloge de la parole.
- Sans profil, le chat utilise le modèle privé si l'APK le contient, sinon le modèle libre. Si le lecteur du
  modèle libre échoue, la fenêtre revient au modèle privé ou à la vignette du modèle libre.
- Pour préparer le modèle privé VRM 0.x dans Filament, place le modèle compatible dans
  `frontend/Assets/models/default.vrm`. Depuis la racine du dépôt, lance les commandes suivantes.
  Le script utilise NumPy et Pillow. Il retire les morphoses inutilisées pour respecter la limite de Filament, et les
  textures que seul MToon lit : l'app rend les matériaux glTF, sans elles rien ne change à l'image.
  L'APK garde le modèle sans le compresser (`noCompress`) : il se lit sur place.

  ```bash
  python3 -m venv "$HOME/.venvs/mika-vrm"
  "$HOME/.venvs/mika-vrm/bin/python" -m pip install numpy Pillow
  "$HOME/.venvs/mika-vrm/bin/python" frontend/Android/tools/vrm_mobile.py
  ```

  [Reconstruis et réinstalle l'APK](../README.md#construire) pour inclure
  `frontend/Android/app/src/main/assets/avatar3d/mika.glb`. Réserve cette copie à ton usage personnel.

- L'interrupteur **Paramètres › Apparence › Mika dans le chat** masque aussi les portraits pré-rendus
  (`frontend/Assets/blender/portraits.py`, ADR 0065).
- Le labo des portraits : `avatar-lab/index.html`, une page à ouvrir dans un navigateur.

## Les studios (versions de débogage, sans serveur ni compte)

Après l'installation de **Mika (dev)**, le studio de conversation fonctionne avec les seules ressources du dépôt.
L'option `--ez appearance true` sélectionne les couettes au démarrage. Le premier bouton passe au chignon,
puis au modèle initial. **Elle répond** déclenche une réplique fictive. Aucune variante de la console ne change.
Pour le thème sombre, ajoute `--ez dark true` à la commande.

```bash
adb shell am start -n fr.qwartz.mika.debug/fr.qwartz.mika.studio.ChatStudioActivity --ez appearance true
```

Les autres studios supposent que tu as intégré tes propres ressources à l'APK.

```bash
# Modèle privé en pied dans Filament (mika.glb)
adb shell am start -n fr.qwartz.mika.debug/fr.qwartz.mika.studio.Avatar3DStudioActivity
# Portraits préparés avec Blender
adb shell am start -n fr.qwartz.mika.debug/fr.qwartz.mika.studio.AvatarStudioActivity --es portrait sad --ez dark true
```

Le modèle libre utilise le même lecteur que le chat Web (`frontend/Web/src/mika/avatar/`).
Dans `vroidFace.ts`, les mouvements des sourcils, des paupières et de la bouche sont séparés.
Quand Mika est contente, elle garde un sourire léger au repos. Les clignements et la parole ont priorité.
Le lecteur Filament du modèle privé reste en Kotlin (`AvatarAnimator.kt`, `FaceDriver.kt`, ADR 0350).
