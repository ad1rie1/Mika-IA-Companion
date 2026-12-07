# Animations

Les clips que jouait le client web 3D, retiré par l'ADR 0319. Ils restent ici comme sources de l'atelier
d'animation : `../blender/atelier_mika.py` et `../blender/atelier_audit.py` lisent `manifest.json` et les FBX de
chaque catégorie. `atelier/` est un lien vers `../atelier/motions/`, les mouvements faits sur le squelette de Mika
(`<nom>.json.gz`, les os seuls, versionnés), dont `../blender/portraits.py` fige une image par émotion.

## Mixamo — pack de départ (l'ancienne source)

Les FBX de `idle/`, `talk/` et `gesture/` viennent de Mixamo (compte Adobe), téléchargés à la main. Pour en
refaire un, garder les mêmes réglages et le même nom de fichier.

## Réglages d'export Mixamo (IDENTIQUES pour tous les clips)

| Réglage | Valeur |
|---|---|
| Format | **FBX Binary (.fbx)** |
| Skin | **Without Skin** (squelette seul, ~0.5–2 MB au lieu de 5–15 MB) |
| Frames per Second | **30** |
| Keyframe Reduction | **none** |
| In Place | coché **uniquement** pour les clips de locomotion (v2) |

Après téléchargement, **renomme le fichier** exactement comme dans la
colonne « Fichier » et dépose-le dans le bon sous-dossier.

## Le pack (~19 clips)

Recherche le nom de la colonne « Recherche Mixamo » ; si Mixamo propose
plusieurs variantes, prends celle qui te plaît — le manifest ne dépend
que du nom de fichier.

| # | Recherche Mixamo | Fichier | Usage |
|---|---|---|---|
| 1 | Breathing Idle | `idle/idle_breathing.fbx` | idle par défaut + sommeil (ralenti) |
| 2 | Happy Idle | `idle/idle_happy.fbx` | variation d'idle joyeuse |
| 3 | Bored | `idle/idle_bored.fbx` | posture « s'ennuie » (émotion bored) |
| 4 | Sad Idle | `idle/idle_sad.fbx` | posture triste (sad/lonely/melancholic) |
| 5 | Nervously Look Around | `idle/idle_nervous.fbx` | posture anxieuse (anxious) |
| 6 | Talking | `talk/talk_main.fbx` | gestuelle de conversation |
| 6b | Talking (variante 2) | `talk/talk_variant_b.fbx` | rotation de conversation (optionnel) |
| 6c | Talking (variante 3) | `talk/talk_variant_c.fbx` | rotation de conversation (optionnel) |
| 7 | Standing Arguing | `talk/talk_heated.fbx` | variante animée de conversation |
| 8 | Waving | `gesture/gesture_wave.fbx` | salut (manuel/debug, futur greeting) |
| 9 | Laughing | `gesture/gesture_laugh.fbx` | amused/playful + token [LAUGH] |
| 10 | Thinking | `gesture/gesture_think.fbx` | thinking/confused (tenu ~4 s) |
| 11 | Surprised | `gesture/gesture_surprised.fbx` | surprised |
| 12 | Bashful | `gesture/gesture_bashful.fbx` | embarrassed |
| 13 | Angry Gesture | `gesture/gesture_angry.fbx` | angry |
| 14 | Head Nod Yes | `gesture/gesture_nod.fbx` | grateful (acquiescement) |
| 15 | Shaking Head No | `gesture/gesture_headshake.fbx` | frustrated/disgusted |
| 16 | Excited | `gesture/gesture_excited.fbx` | excited/happy fort |
| 17 | Relieved Sigh | `gesture/gesture_sigh.fbx` | relieved + token [SIGH] |
| 18 | Yawn | `gesture/gesture_yawn.fbx` | bâillement avant de s'endormir (bord éveil → sommeil) |
| 19 | Stretching | `gesture/gesture_stretch.fbx` | étirement au réveil (bord sommeil → éveil, sauf si elle répond déjà) |

## Kimodo — les gestes générés (ADR 0353)

Les gestes que le pack Mixamo n'avait pas sont générés sur la machine, d'une phrase, par Kimodo (NVIDIA, texte →
mouvement ; code sous Apache-2.0, poids sous NVIDIA Open Model License). Kimodo s'installe hors du dépôt. `kimodo/`
garde, par geste, la prise retenue (`<clip>.npz` : l'orientation de chaque os du squelette SOMA par rapport à sa pose
en T, les hanches, les appuis) et, dans `sources.json`, de quoi la refaire : la phrase, la graine, le nombre d'essais
tirés ensemble, l'essai retenu, la durée et les images gardées.

| Fichier | Le geste | Usage |
|---|---|---|
| `kimodo/gesture_love.npz` | la main droite sur le cœur, la tête qui s'incline | love |
| `kimodo/gesture_scared.npz` | un sursaut, les deux mains levées devant elle, puis elle se calme | scared |
| `kimodo/gesture_jealous.npz` | bras croisés, la tête qui se détourne | jealous |
| `kimodo/gesture_dreamy.npz` | mains dans le dos, elle se balance, le regard qui monte | dreamy |
| `kimodo/gesture_determined.npz` | l'avant-bras droit levé, le poing fermé | determined |
| `kimodo/gesture_curious.npz` | mains dans le dos, elle se penche et incline la tête | curious |
| `kimodo/gesture_proud.npz` | la main levée à côté de la joue, l'index et le majeur en V | proud |
| `kimodo/gesture_hopeful.npz` | elle trépigne, les deux poings serrés devant la poitrine | hopeful |
| `kimodo/gesture_nostalgic.npz` | la main ouverte devant elle, paume en l'air, qu'elle regarde | nostalgic |
| `kimodo/gesture_mischievous.npz` | elle se penche et te pointe du doigt | mischievous |

Pour en ajouter un :

```bash
# 1. générer quelques essais avec Kimodo (une seule phrase, qui commence par « A person… »), puis ranger le bon,
#    avec le Python de l'environnement Kimodo
python frontend/Assets/animations/kimodo/pack.py <essai.npz> gesture_love --prompt "A person…" --seed 1 --takes 3 \
    --sample 1 --seconds 4.5
# 2. le passer par l'atelier, comme un FBX, puis le voir sur elle en mouvement (une vidéo, buste et en pied)
blender --gpu-backend opengl -b frontend/Assets/atelier/mika_rig.blend \
    --python frontend/Assets/blender/atelier_mika.py -- --only gesture_love
blender --gpu-backend opengl -b frontend/Assets/atelier/mika_rig.blend \
    --python frontend/Assets/blender/gesture_review.py -- gesture_love:love
# 3. une fois accepté : son entrée dans manifest.json, sa ligne dans la table des émotions des deux clients
```

Trois limites à connaître avant d'en générer d'autres :

- **Kimodo ne bouge pas les doigts** : la main garde une pose détendue. Un poing, un index tendu, un V, des mains
  repliées bras croisés se demandent à l'atelier (`hands` dans `OVERRIDES` d'`atelier_mika.py`) : la main prend sa
  forme quand elle se lève, et son poignet peut être ramené là où le geste se lit sur elle (un poing sous le menton,
  pas devant le visage).
- **Un geste où la main touche le visage, les hanches ou l'autre main se décale sur elle** : sa tête est plus grande
  et ses épaules plus étroites que le squelette SOMA, et l'atelier transfère des orientations, pas des contacts.
  Essayés et écartés pour cela : mains jointes, rire derrière la main, mains sur les hanches, se tenir le bras. On
  cherche un geste sans contact.
- **Le cadre du chat est étroit** : il s'arrête aux épaules. Des bras ouverts en grand (« et voilà ») en sortent, on
  n'en voit que les manches. Un geste se juge donc aussi dans le vrai client, pas seulement sur la vidéo de revue.

### Réservé v2 (locomotion — ne pas télécharger maintenant)

Walking, Left Turn, Right Turn (**In Place** coché), Sleeping Idle
(couchée — quand elle pourra rejoindre le lit). Dossier `locomotion/`.

## Astuce : animations ajustées à Perula

Par défaut Mixamo anime son mannequin standard et le retarget adapte les
rotations — ça marche bien. Pour des clips encore mieux ajustés à ses
proportions (moins de clipping poitrine/jupe), uploade une fois
`PerulaVRM_v1.0.6.2.zip → PerulaVRM v1.0.6.2/FBX/Perula.fbx` comme
personnage sur Mixamo, puis télécharge les clips depuis ce personnage.

## manifest.json — champs utiles

- `category`: `idle` | `talk` | `gesture` | `sleep` | `locomotion`
- `weight`: probabilité de tirage dans la rotation (**0 = jamais tiré
  spontanément** — les postures émotionnelles idle_sad/idle_bored/
  idle_nervous ne s'activent que via l'émotion)
- `hold`: [min, max] secondes avant de changer de variation
- `loop`: `true` sur un geste = tenu quelques secondes puis retour
  (ex. gesture_think) au lieu d'une lecture unique
- `hands`: formes de doigts `[gauche, droite]` (relaxed/open/tucked/loose/clasp)
- `fadeIn`/`fadeOut`: durées de crossfade du geste
- `stripRootXZ`: `true` pour forcer un clip de locomotion « in place »
- `arousal` / `valence` (−1…1, optionnels) : l'affect que le clip exprime,
  confronté à l'émotion courante au moment du tirage (`animation/affect.ts`).
  `talk_heated` déclare `arousal: 0.8` — favorisé pour une réponse en colère,
  rare pour une réponse rêveuse ; `idle_happy` déclare `valence: 0.7` et
  n'est presque plus tiré quand elle est triste. Un clip qui ne déclare
  rien garde son `weight` tel quel. Le tempo du clip de base suit aussi
  l'arousal de l'émotion (±15 % max), et la durée de `hold` avec lui.
