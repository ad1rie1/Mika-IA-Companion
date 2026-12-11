/**
 * Mika en VRM dans son coin, au cadrage de la maquette (`frontend/Web/maquette/mika-vrm.js`) : son visage seul dans
 * le rond de la pastille, son buste dans la colonne du chat. Le modèle est dans `frontend/Assets/models/`, servi sous
 * `/ext/models/` (ADR 0252) : le sien s'il est là (`default.vrm`, non versionné), sinon le modèle libre du dépôt
 * (`mika-libre.vrm`) ; `VITE_MIKA_VRM_URL` les remplace.
 *
 * Ce qu'elle vit, ce qu'elle ressent et ce qu'elle fait se décident dans `avatar/director.ts` (pur, le jumeau du
 * client Android, ADR 0338) ; ce module charge le modèle et ses mouvements, puis pose à chaque image ce que le
 * metteur en scène rend : le corps (les mouvements de l'atelier, `/ext/motions/`), le tour de tête vers la personne
 * (`avatar/attention.ts`, mesuré ici dans la tête du mouvement), le port de tête, le regard et les morphoses du visage.
 *
 * Chargé à part (import dynamique) : three et three-vrm ne retardent pas l'écran. Sans WebGL, ou sans le fichier,
 * le portrait reste ; sans les mouvements, le corps garde une attente procédurale.
 */
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { VRMLoaderPlugin, VRMUtils, type VRM, type VRMHumanBoneName } from "@pixiv/three-vrm";
import { directionToAngles, HeadAttention, NECK_SHARE, type Angles } from "./avatar/attention";
import { byCategory, parseClipManifest, type ClipManifest } from "./avatar/clipManifest";
import { AvatarDirector, type Mood } from "./avatar/director";
import { FaceDriver } from "./avatar/faceDriver";
import { MotionClip, type Pose } from "./avatar/motionClip";
import { handOn, PET_CROWN_UP, PET_RADIUS, PET_REACH, type Hand } from "./avatar/petting";
import { readVrmFace } from "./avatar/vrmDocument";
import type { MikaCorner } from "./corner";
import type { Mood as StateMood } from "./state";
import type { MikaStore } from "./store";

/** Où chercher sa VRM, dans l'ordre : la sienne, puis le modèle libre ; ou la seule adresse qu'on a donnée. */
export function vrmUrls(): string[] {
  const env = import.meta.env.VITE_MIKA_VRM_URL;
  return typeof env === "string" && env.trim() ? [env.trim()] : ["/ext/models/default.vrm", "/ext/models/mika-libre.vrm"];
}

/** Les mouvements de l'atelier et leur manifeste (`tools/extAssets.ts`). */
export const MOTIONS_BASE = "/ext/motions/";
export const ANIMATIONS_MANIFEST = "/ext/animations/manifest.json";

/** Les catégories qu'un buste joue : attendre, parler, un geste. La marche, le bureau, les postures assises, non. */
const PLAYED = ["idle", "talk", "gesture"] as const;

/**
 * Les os du buste, sous leur nom three-vrm, et celui du même os dans les mouvements (pouces en VRM 0.x :
 * `Proximal`, `Intermediate`, `Distal` y deviennent `Metacarpal`, `Proximal`, `Distal`).
 */
const RIG_BONES: ReadonlyArray<readonly [VRMHumanBoneName, string]> = (() => {
  const out: Array<readonly [VRMHumanBoneName, string]> = [];
  const add = (bone: string, clip = bone) => out.push([bone as VRMHumanBoneName, clip]);
  for (const b of ["hips", "spine", "chest", "upperChest", "neck", "head"]) add(b);
  for (const s of ["left", "right"]) {
    for (const b of ["Shoulder", "UpperArm", "LowerArm", "Hand"]) add(`${s}${b}`);
    add(`${s}ThumbMetacarpal`, `${s}ThumbProximal`);
    add(`${s}ThumbProximal`, `${s}ThumbIntermediate`);
    add(`${s}ThumbDistal`, `${s}ThumbDistal`);
    for (const f of ["Index", "Middle", "Ring", "Little"]) {
      for (const seg of ["Proximal", "Intermediate", "Distal"]) add(`${s}${f}${seg}`);
    }
  }
  return out;
})();

/** L'attente sans mouvements : les bras le long du corps (le repos d'un VRM est un T), en repère VRM 1.0. */
const REST_LOCALS: Readonly<Partial<Record<VRMHumanBoneName, readonly [number, number, number]>>> = {
  leftUpperArm: [0, 0, -1.2],
  rightUpperArm: [0, 0, 1.2],
  leftLowerArm: [0, 0, -0.12],
  rightLowerArm: [0, 0, 0.12],
  leftShoulder: [0, 0, 0.06],
  rightShoulder: [0, 0, -0.06],
  leftHand: [0.1, 0, 0],
  rightHand: [0.1, 0, 0],
};

/** Le JSON d'un mouvement, compressé ou non (un serveur peut l'avoir décompressé en route). */
async function fetchJson(url: string): Promise<unknown> {
  const resp = await fetch(url);
  if (!resp.ok) throw new Error(`${url} : ${resp.status}`);
  const bytes = new Uint8Array(await resp.arrayBuffer());
  if (bytes[0] === 0x1f && bytes[1] === 0x8b) {
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
    return JSON.parse(await new Response(stream).text());
  }
  return JSON.parse(new TextDecoder().decode(bytes));
}

/**
 * Les mouvements qu'un buste joue, et leurs jumeaux en miroir. Un clip illisible manque seul ; sans manifeste,
 * aucun (le corps garde son attente procédurale).
 */
async function loadMotions(): Promise<{ manifest: ClipManifest; clips: Map<string, MotionClip>; bones: Set<string> } | null> {
  let manifest: ClipManifest;
  try {
    manifest = parseClipManifest(await fetchJson(ANIMATIONS_MANIFEST));
  } catch (err) {
    console.warn("Pas de manifeste des mouvements, le corps reste procédural :", err);
    return null;
  }
  const names = PLAYED.flatMap((c) => byCategory(manifest, c));
  const clips = new Map<string, MotionClip>();
  for (const name of names) {
    try {
      const clip = MotionClip.parse(await fetchJson(`${MOTIONS_BASE}${encodeURIComponent(name)}.json.gz`));
      if (!clip) continue;
      clips.set(name, clip);
      if (manifest.clips.get(name)?.mirror !== false) {
        const twin = clip.mirrored();
        clips.set(twin.name, twin);
      }
    } catch (err) {
      console.warn(`Mouvement ${name} indisponible :`, err);
    }
  }
  // les os qu'au moins un mouvement écrit : les autres (l'`upperChest` d'un VRM 1.0) suivent leur parent
  const bones = new Set([...clips.values()].flatMap((c) => c.bones));
  return clips.size ? { manifest, clips, bones } : null;
}

function moodOf(mood: StateMood | null): Mood | null {
  return mood ? { emotion: mood.emotion, intensity: mood.intensity, blend: mood.blend } : null;
}

/** La caméra suit la tête (`track`) : sa constante de temps (s), et la part suivie de côté et en hauteur. */
const CAMERA_TAU = 0.9;
const CAMERA_FOLLOW_X = 0.85;
const CAMERA_FOLLOW_Y = 0.6;

/** Un VRM 0.x regarde −Z : (x, y, z, w) → (−x, y, −z, w), le demi-tour autour de Y. */
function toVrm0(q: THREE.Quaternion): THREE.Quaternion {
  return q.set(-q.x, q.y, -q.z, q.w);
}

/**
 * Sa VRM dans son coin. `petted` apprend qu'une caresse vient de finir, et sa durée (s) : le chat le dit au serveur
 * (ADR 0369).
 */
export function startVrm(
  corner: MikaCorner,
  store: MikaStore,
  petted: (seconds: number) => void,
  urls: readonly string[] = vrmUrls(),
): void {
  const { canvas, stage, live } = corner;
  let renderer: THREE.WebGLRenderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: "low-power" });
  } catch (err) {
    console.warn("WebGL indisponible, le portrait reste :", err);
    return;
  }
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(20, 1, 0.05, 20);
  const key = new THREE.DirectionalLight(0xffffff, Math.PI * 0.75);
  key.position.set(0.8, 1.6, 2.2);
  scene.add(key, new THREE.AmbientLight(0xffffff, 0.55));
  const gaze = new THREE.Object3D();
  scene.add(gaze);

  let vrm: VRM | null = null;
  let vrm0 = false;
  let headY = 1.35;
  let director: AvatarDirector | null = null;
  /** Les os posés, parents d'abord, avec l'os parent dans le squelette normalisé. */
  let rig: Array<{ bone: VRMHumanBoneName; clip: string; node: THREE.Object3D; parent: number }> = [];
  /** Les os que les mouvements écrivent. */
  let clipBones = new Set<string>();
  /** Morphose → ses cibles dans chaque maillage (le visage est découpé par matériau). */
  const morphTargets = new Map<string, Array<{ mesh: THREE.Mesh; index: number }>>();
  let written = new Set<string>();
  const pointer = new THREE.Vector2(0, 0);
  /** La main : le pointeur sur sa scène, en pixels, et ce qu'il a parcouru depuis la dernière image. */
  let hand: { x: number; y: number } | null = null;
  let handMoved = 0;
  /** La personne, là où l'on suppose ses yeux (devant l'écran, vers le pointeur), et le milieu des yeux de Mika. */
  const viewer = new THREE.Vector3(0, 1.35, 1.4);
  const eyes = new THREE.Vector3(0, 1.4, 0.05);
  const attention = new HeadAttention();

  live.hidden = false;
  live.textContent = "VRM…";

  const loader = new GLTFLoader();
  loader.register((parser) => new VRMLoaderPlugin(parser));
  const tryLoad = (i: number): void =>
    loader.load(
      urls[i],
      (gltf) => {
        const loaded = gltf.userData.vrm as VRM | undefined;
        if (!loaded) {
          console.warn("Pas de VRM dans ce fichier, le portrait reste.");
          live.hidden = true;
          return;
        }
        vrm = loaded;
        // le visage se lit dans le glTF lui-même : les groupes et leurs morphoses, par nom
        const doc = readVrmFace(gltf.parser.json);
        const face = doc ? new FaceDriver(doc.expressions, Math.random, doc.morphNames) : null;
        VRMUtils.removeUnnecessaryVertices(gltf.scene);
        VRMUtils.combineSkeletons(gltf.scene);
        vrm.scene.traverse((o) => {
          o.frustumCulled = false;
          const mesh = o as THREE.Mesh;
          if (!mesh.isMesh || !mesh.morphTargetDictionary || !mesh.morphTargetInfluences) return;
          for (const [name, index] of Object.entries(mesh.morphTargetDictionary)) {
            const list = morphTargets.get(name) ?? [];
            list.push({ mesh, index });
            morphTargets.set(name, list);
          }
        });
        const root = new THREE.Group();
        vrm0 = vrm.meta?.metaVersion === "0";
        root.rotation.y = vrm0 ? Math.PI : 0; // un VRM 0.x regarde −Z : on le tourne vers la caméra
        root.add(vrm.scene);
        scene.add(root);
        buildRig(vrm);
        director = new AvatarDirector(face);
        director.onPetted(petted);
        wire(director);
        pose(0, null);
        vrm.update(0);
        const p = new THREE.Vector3();
        vrm.humanoid.getNormalizedBoneNode("head")?.getWorldPosition(p);
        headY = p.y || headY;
        if (vrm.lookAt) {
          vrm.lookAt.target = gaze;
          vrm.lookAt.autoUpdate = true;
        }
        frame();
        corner.vrmReady(true);
        live.textContent = "VRM";
        window.setTimeout(() => {
          live.hidden = true;
        }, 2500);
        void loadMotions().then((motions) => {
          if (!motions || !director) return;
          clipBones = motions.bones;
          director.setClips(motions.manifest, (n) => motions.clips.get(n));
        });
      },
      (ev) => {
        if (ev.total) live.textContent = `VRM ${Math.round((ev.loaded / ev.total) * 100)} %`;
      },
      (err) => {
        if (i + 1 < urls.length) {
          tryLoad(i + 1);
          return;
        }
        console.warn("VRM indisponible, le portrait reste :", err);
        live.hidden = true;
      },
    );
  tryLoad(0);

  /** Les os du buste que le modèle a, parents d'abord, chacun avec l'indice de son os parent (−1 : la racine). */
  function buildRig(model: VRM): void {
    const found = RIG_BONES.map(([bone, clip]) => ({ bone, clip, node: model.humanoid.getNormalizedBoneNode(bone) }))
      .filter((b): b is { bone: VRMHumanBoneName; clip: string; node: THREE.Object3D } => !!b.node);
    const byNode = new Map(found.map((b, i) => [b.node, i]));
    const parentOf = found.map((b) => {
      for (let n = b.node.parent; n; n = n.parent) {
        const i = byNode.get(n);
        if (i !== undefined) return i;
      }
      return -1;
    });
    const depth = (i: number): number => (parentOf[i] < 0 ? 0 : 1 + depth(parentOf[i]));
    const order = found.map((_, i) => i).sort((a, b) => depth(a) - depth(b));
    const newIndex = new Map(order.map((old, k) => [old, k]));
    rig = order.map((old) => ({ ...found[old], parent: parentOf[old] < 0 ? -1 : newIndex.get(parentOf[old])! }));
  }

  /** Se voit-elle ? Ce qui arrive onglet caché ou coin masqué ne se joue pas au retour (ADR 0067). */
  const watching = (): boolean => !document.hidden && !!(canvas.offsetParent || corner.el.offsetParent);

  /** Ce que le store dit, au metteur en scène. */
  function wire(d: AvatarDirector): void {
    store.setVoiced(watching);
    const snap = store.current;
    d.setSleepPhase(snap.state.sleepPhase);
    d.setEnergy(snap.state.energy);
    d.feel(moodOf(snap.state.mood), false);
    store.subscribe((s) => {
      d.setSleepPhase(s.state.sleepPhase);
      d.setEnergy(s.state.energy);
      d.setReplyPending(s.typing);
    });
    store.onCue((cue) => {
      const seen = watching();
      switch (cue.kind) {
        case "felt":
          // son visage suit toujours son humeur ; un geste, seulement sous tes yeux
          d.feel(moodOf(store.current.state.mood), cue.said && seen);
          return;
        case "say":
          if (seen) d.say(cue.text, cue.raw, cue.inner);
          return;
        case "read":
          if (seen) d.read(cue.chars);
          return;
        case "listen":
          if (seen) d.listen();
          return;
        case "greet":
          if (seen) d.greet(cue.greeting);
          return;
      }
    });
    // un salut fait avant que le modèle soit là, s'il est encore frais
    const g = store.greeting;
    if (g && performance.now() - g.at < 15_000 && watching()) d.greet(g.greeting);
  }

  // ── La pose ───────────────────────────────────────────────────────

  const worlds: THREE.Quaternion[] = [];
  const restLocal = new THREE.Quaternion();
  const clipLocal = new THREE.Quaternion();
  const inv = new THREE.Quaternion();
  const delta = new THREE.Quaternion();
  const euler = new THREE.Euler();
  /** Le passage de l'attente procédurale aux mouvements, quand ils arrivent : 0 → 1. */
  let clipWeight = 0;

  /**
   * Pose le squelette : le mouvement (orientations monde, repère VRM 1.0) ramené en rotations locales, fondu depuis
   * l'attente procédurale à son arrivée ; puis les couches, dans l'ordre d'Android (le souffle et la vie, la tête vers
   * la personne, le port de tête et ses temps forts) ; puis, pour un VRM 0.x, le demi-tour.
   */
  function pose(dt: number, body: Pose | null, extra?: ReturnType<AvatarDirector["frame"]>): void {
    if (body) clipWeight = Math.min(1, clipWeight + dt / 0.6);
    for (let i = 0; i < rig.length; i++) {
      const r = rig[i];
      const local = r.node.quaternion;
      const rest = REST_LOCALS[r.bone];
      restLocal.setFromEuler(euler.set(rest?.[0] ?? 0, rest?.[1] ?? 0, rest?.[2] ?? 0));
      worlds[i] ??= new THREE.Quaternion();
      const parentWorld = r.parent >= 0 ? worlds[r.parent] : null;
      const world = clipBones.has(r.clip) ? (body?.get(r.clip) ?? null) : null;
      if (body && clipWeight > 0) {
        // l'os absent du mouvement suit son parent ; local = parent⁻¹ · monde
        if (world) worlds[i].copy(world);
        else if (parentWorld) worlds[i].copy(parentWorld);
        else worlds[i].identity();
        clipLocal.copy(worlds[i]);
        if (parentWorld) clipLocal.premultiply(inv.copy(parentWorld).invert());
        local.copy(restLocal).slerp(clipLocal, clipWeight);
      } else {
        local.copy(restLocal);
        worlds[i].copy(parentWorld ?? inv.identity()).multiply(restLocal);
      }
    }
    if (extra) {
      // le souffle et la vie du corps, composés sur le mouvement (`avatar/overlays.ts`)
      for (const b of extra.body) turn(b.bone as VRMHumanBoneName, b.pitch, b.yaw, b.roll);
      // la tête vers la personne, mesurée dans la tête telle que le mouvement l'a posée (avant toute couche)
      const look = attention.update(dt, extra.attention ? viewerInHead() : null, extra.attention);
      const neck = rig.some((r) => r.bone === "neck") ? NECK_SHARE : 0;
      turn("neck", look.pitch * neck, look.yaw * neck, 0);
      turn("head", look.pitch * (1 - neck), look.yaw * (1 - neck), 0);
      layers(extra);
    }
    if (vrm0) for (const r of rig) toVrm0(r.node.quaternion);
  }

  const headInv = new THREE.Quaternion();
  const toViewer = new THREE.Vector3();
  /**
   * La personne dans le repère de la tête du mouvement (+Z devant, +X à sa gauche) : vu de la scène, un VRM 0.x
   * tourné d'un demi-tour et ses os conjugués regardent aussi +Z, si bien que le repère VRM 1.0 des poses est celui
   * de la scène.
   */
  function viewerInHead(): Angles | null {
    const i = rig.findIndex((r) => r.bone === "head");
    if (i < 0 || !worlds[i]) return null;
    toViewer.copy(viewer).sub(eyes).applyQuaternion(headInv.copy(worlds[i]).invert());
    return directionToAngles(toViewer.x, toViewer.y, toViewer.z);
  }

  /** Un petit delta d'Euler (tangage, lacet, roulis) composé sur la rotation locale d'un os. */
  function turn(bone: VRMHumanBoneName, pitch: number, yaw: number, roll: number): void {
    const node = rig.find((r) => r.bone === bone)?.node;
    if (!node) return;
    node.quaternion.multiply(delta.setFromEuler(euler.set(pitch, yaw, roll)));
  }

  let t = 0;
  function layers(f: ReturnType<AvatarDirector["frame"]>): void {
    // la tête : ce que le metteur en scène veut, et un léger balancement sans mouvement
    const still = 1 - clipWeight;
    const yaw = f.head.yaw + Math.sin(t * 0.47) * 0.04 * still;
    const pitch = f.head.pitch + Math.sin(t * 0.23) * 0.02 * still;
    const roll = f.head.roll + Math.sin(t * 0.37) * 0.035 * still;
    turn("neck", pitch * 0.4, yaw * 0.4, roll * 0.4);
    turn("head", pitch * 0.6, yaw * 0.6, roll * 0.6);
  }

  // ── Le visage ─────────────────────────────────────────────────────

  /** Les poids du visage, par nom de morphose ; ce qui n'est plus nommé retombe à zéro. */
  function writeMorphs(morphs: ReadonlyMap<string, number>): void {
    for (const name of written) {
      if (morphs.has(name)) continue;
      for (const t of morphTargets.get(name) ?? []) t.mesh.morphTargetInfluences![t.index] = 0;
    }
    const now = new Set<string>();
    for (const [name, w] of morphs) {
      const targets = morphTargets.get(name);
      if (!targets) continue;
      const v = Math.min(1, Math.max(0, w));
      for (const t of targets) t.mesh.morphTargetInfluences![t.index] = v;
      now.add(name);
    }
    written = now;
  }

  // ── Le cadre ──────────────────────────────────────────────────────

  /** La distance de la caméra et la hauteur qu'elle vise, au repos ; `aim`, ce qu'elle a suivi de la tête. */
  let camDistance = 2;
  let camTarget = headY;
  const aim = new THREE.Vector2(0, 0);

  /** Le buste dans la carte ; réduite, son visage seul dans le rond. */
  function frame(): void {
    const w = stage.clientWidth;
    const h = stage.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    const mini = corner.size === "mini";
    const visible = mini ? 0.2 : h > 380 ? 0.66 : 0.5; // hauteur vue, en mètres : son visage, ou son buste
    camDistance = visible / (2 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)));
    camTarget = mini ? headY + 0.065 : headY - 0.04; // visage vers 36 % de la hauteur en carte
    place();
    camera.updateProjectionMatrix();
  }

  function place(): void {
    camera.position.set(aim.x, camTarget + aim.y + 0.01, camDistance);
    camera.lookAt(aim.x, camTarget + aim.y, 0);
  }

  /**
   * Le cadreur : un buste étroit ne montre que quelques dizaines de centimètres, et une attente qui se balance (une
   * attente triste penche tout le haut du corps) sortirait son visage du cadre. La caméra suit la tête, lentement et
   * en partie : on voit encore qu'elle bouge.
   */
  function track(dt: number, head: THREE.Vector3): void {
    const k = 1 - Math.exp(-dt / CAMERA_TAU);
    aim.x += (head.x * CAMERA_FOLLOW_X - aim.x) * k;
    aim.y += ((head.y - headY) * CAMERA_FOLLOW_Y - aim.y) * k;
    place();
  }
  new ResizeObserver(frame).observe(stage);
  corner.onSize(() => window.setTimeout(frame, 270));
  addEventListener("pointermove", (e) => {
    const r = stage.getBoundingClientRect();
    pointer.set(
      THREE.MathUtils.clamp(((e.clientX - (r.left + r.width / 2)) / innerWidth) * 2, -1, 1),
      THREE.MathUtils.clamp(((e.clientY - (r.top + r.height * 0.3)) / innerHeight) * 2, -1, 1),
    );
    // la main : seulement sur elle (pas à travers ce qui la recouvre), et pas sur son visage réduit dans le rond
    if (corner.size === "mini" || !(e.target instanceof Node) || !corner.el.contains(e.target)) {
      dropHand();
      return;
    }
    if (hand) handMoved += Math.hypot(e.clientX - hand.x, e.clientY - hand.y);
    hand = { x: e.clientX, y: e.clientY };
  });
  document.documentElement.addEventListener("pointerleave", dropHand);
  addEventListener("blur", dropHand);

  function dropHand(): void {
    hand = null;
    handMoved = 0;
    stage.style.cursor = "";
  }

  const crown = new THREE.Vector3();
  const rim = new THREE.Vector3();
  /**
   * La main mesurée depuis le dessus de sa tête, en rayons de tête (`petting.ts`) : le pointeur et sa tête projetés
   * dans la scène. À l'écran, sa gauche est à droite.
   */
  function handOnHead(): Hand | null {
    if (!hand) return null;
    const r = stage.getBoundingClientRect();
    crown.copy(eyes).setY(eyes.y + PET_CROWN_UP).project(camera);
    rim.set(PET_RADIUS, 0, 0).applyQuaternion(camera.quaternion).add(eyes).setY(rim.y + PET_CROWN_UP).project(camera);
    const radius = (Math.abs(rim.x - crown.x) / 2) * r.width;
    const moved = handMoved;
    handMoved = 0;
    if (!(radius > 1)) return null;
    const head = { x: r.left + ((crown.x + 1) / 2) * r.width, y: r.top + ((1 - crown.y) / 2) * r.height, radius };
    const on = handOn(head, hand.x, hand.y, moved);
    // une main ouverte au-dessus de sa tête : on voit qu'on peut la caresser
    stage.style.cursor = Math.hypot(on.x, on.y) <= PET_REACH ? "grab" : "";
    return on;
  }

  // ── L'image ───────────────────────────────────────────────────────

  const headPos = new THREE.Vector3();
  const leftEye = new THREE.Vector3();
  const rightEye = new THREE.Vector3();
  const away = new THREE.Vector3();
  const clock = new THREE.Clock();
  let accu = 0;
  function loop(): void {
    requestAnimationFrame(loop);
    const dt = Math.min(clock.getDelta(), 0.1);
    accu += dt;
    if (document.hidden || accu < 1 / 40) return; // 40 images/s au plus, rien quand l'onglet est caché
    if (!canvas.offsetParent && !corner.el.offsetParent) {
      accu = 0; // pas de dessin quand elle n'est pas affichée
      return;
    }
    const delta = Math.min(accu, 0.1);
    accu = 0;
    if (!vrm || !director) return;
    t += delta;
    viewer.set(aim.x + pointer.x * 1.2, headY + aim.y - pointer.y * 0.6, 1.4);
    director.setHand(handOnHead());
    const f = director.frame(delta);
    pose(delta, f.pose, f);
    // le regard : sur la personne (le pointeur), ou là où le metteur en scène l'envoie (sa gauche en +X)
    vrm.humanoid.getNormalizedBoneNode("head")?.getWorldPosition(headPos);
    track(delta, headPos);
    away.set(
      Math.sin(f.gaze.yaw) * Math.cos(f.gaze.pitch),
      -Math.sin(f.gaze.pitch),
      Math.cos(f.gaze.yaw) * Math.cos(f.gaze.pitch),
    ).multiplyScalar(1.4).add(headPos);
    gaze.position.copy(away).lerp(viewer, f.gaze.onViewer);
    vrm.update(delta);
    // le milieu de ses yeux, pour mesurer la personne à l'image suivante
    const l = vrm.humanoid.getRawBoneNode("leftEye");
    const r = vrm.humanoid.getRawBoneNode("rightEye");
    if (l && r) eyes.copy(l.getWorldPosition(leftEye)).add(r.getWorldPosition(rightEye)).multiplyScalar(0.5);
    else eyes.copy(headPos).setY(headPos.y + 0.07);
    // après `vrm.update` : three-vrm remet à zéro les morphoses de ses expressions, qu'on n'emploie pas
    writeMorphs(f.morphs);
    renderer.render(scene, camera);
  }
  loop();
}
