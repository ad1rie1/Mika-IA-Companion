# Mika en fond : la 3D native

Derrière la conversation, Mika en 3D native avec Filament, dans la lumière de son humeur ; à défaut, ses portraits
pré-rendus. Elle respire, cligne des yeux, te regarde quand tu écris, salue à la mesure de ton absence (jamais joyeuse
si elle est fâchée), bâille fatiguée et s'endort la nuit (lumière bleue, étoiles en thème sombre).

| | |
|---|---|
| La 3D | `app/src/main/java/fr/qwartz/mika/avatar3d/` (le VRM, le squelette, les mouvements, la machine à états, les couches du corps, le visage, les ressorts ; le rendu : `Avatar3D`, `AvatarSurface`) |
| Ce que le fil lui dit | `app/src/main/java/fr/qwartz/mika/ui/chat/ConversationCues.kt` (`ConversationCues`, `SpeechTrack`) ; une réplique : `Utterance` |
| La scène, les portraits | `app/src/main/java/fr/qwartz/mika/data/avatar/` (`AvatarDirector` : la scène et le salut), `app/src/main/java/fr/qwartz/mika/ui/avatar/AvatarBackdrop.kt` |
| Le modèle | `tools/vrm_mobile.py` |
| Les studios | `app/src/debug/java/fr/qwartz/mika/studio/` |
| Décisions | 0065, 0067, 0252, 0319, 0338 |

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
- **Une parole déclenche un geste ; une humeur qui dérive ne change que la posture** (ADR 0067).
- **Elle ne se dessine que la vue visible**, à une cadence plafonnée, plus basse en retrait (`maxFps`).

## Elle vit la conversation (ADR 0067)

- Les derniers messages tiennent dans une bande en bas et s'effacent avant son visage ; remonter l'historique la met
  en retrait.
- Chaque bulle de sa réponse arrive entière, comme un SMS, quand sa bouche commence à la dire ; la suivante attend,
  ses trois points à sa place. Toucher la bulle la fait taire.
- Un message qu'on envoie, elle le lit, puis hoche la tête. En mode pro, elle quitte le fond.

## Le modèle et le repli

- `vrm_mobile.py` prépare `frontend/Assets/models/default.vrm` pour le téléphone, sans perte de qualité (les morphoses
  inutilisées retirées : Filament en accepte un nombre borné) :

  ```bash
  python3 frontend/Android/tools/vrm_mobile.py   # → app/src/main/assets/avatar3d/mika.glb (ignoré par git)
  ```

- Il ne lit qu'un VRM 0.x : le modèle libre (`frontend/Assets/models/mika-libre.vrm`, ADR 0252), en 1.0, n'arrive pas
  encore sur le téléphone.
- Sans le modèle, l'app montre les portraits (ADR 0065, `frontend/Assets/blender/portraits.py`) ; sans les deux, pas
  d'avatar. L'interrupteur « Mika en fond » (Paramètres › Apparence) paraît dès qu'il y a de quoi la montrer, le
  modèle ou les portraits, et l'éteint dans les deux cas.
- Le labo des portraits : `avatar-lab/index.html`, une page à ouvrir dans un navigateur.

## Les studios (versions de débogage, sans serveur ni compte)

```bash
# la 3D : chaque émotion « dite » (geste permis) ou « en dérive » (posture seulement), le sommeil, la fatigue
adb shell am start -n fr.qwartz.mika.debug/fr.qwartz.mika.studio.Avatar3DStudioActivity [--ez dark true]
# le vrai fil sur la vraie Mika en 3D : la faire répondre, lui écrire, remonter l'historique
adb shell am start -n fr.qwartz.mika.debug/fr.qwartz.mika.studio.ChatStudioActivity [--ez dark true]
# les portraits
adb shell am start -n fr.qwartz.mika.debug/fr.qwartz.mika.studio.AvatarStudioActivity --es portrait sad --ez dark true
```

Son corps, ses gestes et son visage sont portés en Kotlin pur de l'ancien client web en 3D (le tag git `avant-menage`,
ADR 0319) et testés sur la JVM. Ils ont un jumeau dans le client web, `frontend/Web/src/mika/avatar/` (ADR 0338) :
une règle changée ici se change là-bas, dans le même lot.
