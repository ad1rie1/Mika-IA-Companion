# Mika dans le chat : sa fenêtre et sa 3D native

Dans le chat, Mika vit dans une petite fenêtre qui flotte sur le fil (ADR 0340) : sa 3D native avec Filament, cadrée
sur sa tête et ses épaules, dans la lumière de son humeur ; à défaut, ses portraits pré-rendus. Elle respire, cligne
des yeux, te regarde quand tu écris, salue à la mesure de ton absence (jamais joyeuse si elle est fâchée), bâille
fatiguée et s'endort la nuit (lumière bleue, « z », étoiles en thème sombre).

| | |
|---|---|
| La 3D | `app/src/main/java/fr/qwartz/mika/avatar3d/` (le VRM, le squelette, les mouvements, la machine à états, les couches du corps, le visage, les ressorts ; le rendu et ses cadrages : `Avatar3D`, `AvatarSurface`) |
| Sa fenêtre | `app/src/main/java/fr/qwartz/mika/ui/avatar/AvatarWindow.kt`, sa géométrie `AvatarWindowLayout.kt` ; sa place retenue : `app/src/main/java/fr/qwartz/mika/data/avatar/WindowPlace.kt`, `SettingsStore` |
| Ce que le fil lui dit | `app/src/main/java/fr/qwartz/mika/ui/chat/ConversationCues.kt` (`ConversationCues`, `SpeechTrack`) ; une réplique : `Utterance` |
| La scène, les portraits | `app/src/main/java/fr/qwartz/mika/data/avatar/` (`AvatarDirector` : la scène et le salut), `app/src/main/java/fr/qwartz/mika/ui/avatar/AvatarBackdrop.kt` |
| Le modèle | `tools/vrm_mobile.py` |
| Les studios | `app/src/debug/java/fr/qwartz/mika/studio/` |
| Décisions | 0065, 0067, 0252, 0319, 0338, 0340, 0350, 0354, 0369 |

## Les règles à ne pas casser

- **Le modèle et les portraits ne sont jamais versionnés** (licence de l'acheteur) : `app/src/main/assets/avatar3d/`,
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
- **Elle ne se dessine que la vue visible**, à une cadence plafonnée, à demi-cadence rangée contre le bord (`maxFps`).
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

- `vrm_mobile.py` prépare `frontend/Assets/models/default.vrm` pour le téléphone, sans perte de qualité (les morphoses
  inutilisées retirées : Filament en accepte un nombre borné) :

  ```bash
  python3 frontend/Android/tools/vrm_mobile.py   # → app/src/main/assets/avatar3d/mika.glb (ignoré par git)
  ```

- Il ne lit qu'un VRM 0.x : le modèle libre (`frontend/Assets/models/mika-libre.vrm`, ADR 0252), en 1.0, n'arrive pas
  encore sur le téléphone.
- Sans le modèle, la fenêtre montre ses portraits, grossis sur sa tête et ses épaules (ADR 0065,
  `frontend/Assets/blender/portraits.py`) ; sans les deux, pas d'avatar. L'interrupteur « Mika dans le chat »
  (Paramètres › Apparence) paraît dès qu'il y a de quoi la montrer, le modèle ou les portraits, et l'éteint dans les
  deux cas.
- Le labo des portraits : `avatar-lab/index.html`, une page à ouvrir dans un navigateur.

## Les studios (versions de débogage, sans serveur ni compte)

```bash
# la 3D en pied : chaque émotion « dite » (geste permis) ou « en dérive » (posture seulement), le sommeil, la fatigue
adb shell am start -n fr.qwartz.mika.debug/fr.qwartz.mika.studio.Avatar3DStudioActivity [--ez dark true]
# le vrai fil et sa fenêtre en 3D : la faire répondre, lui écrire, glisser et ranger sa fenêtre
adb shell am start -n fr.qwartz.mika.debug/fr.qwartz.mika.studio.ChatStudioActivity [--ez dark true]
# les portraits dans sa fenêtre
adb shell am start -n fr.qwartz.mika.debug/fr.qwartz.mika.studio.AvatarStudioActivity --es portrait sad --ez dark true
```

Son corps, ses gestes et son visage sont portés en Kotlin pur de l'ancien client web en 3D (le tag git `avant-menage`,
ADR 0319) et testés sur la JVM. Ils ont un jumeau dans le client web, `frontend/Web/src/mika/avatar/` (ADR 0338) :
une règle changée ici se change là-bas, dans le même lot. Ce qui tient son portrait sans à-coup, la bouche de son rire comprise,
est dans l'ADR 0350 (`AvatarAnimator.kt`, `FaceDriver.kt`).
