import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { VRMLoaderPlugin, VRMUtils, type VRM, type VRMHumanBoneName } from "@pixiv/three-vrm";
import { fetchJson, RIG_BONES } from "../mika/avatar/rig";
import { MotionClip, Pose } from "../mika/avatar/motionClip";
import { dress } from "./model";
import type { ProfilMika } from "./profile";
import movements from "./movements.json";

export type Action = keyof typeof movements;
export const ACTIONS = Object.entries(movements) as [Action, string][];
const LENS = { Entier: [.9, 2.12], Visage: [1.453, .545], Buste: [1.207, 1.04], Jambes: [.482, 1.15] };
export type Frame = keyof typeof LENS;
const BONES = [...RIG_BONES];
for (const side of ["left", "right"]) for (const part of ["UpperLeg", "LowerLeg", "Foot", "Toes"]) {
  const name = (side + part) as VRMHumanBoneName;
  BONES.push([name, name]);
}

/** Même conversion que dans le chat. Les jambes sont aussi dans le champ et les yeux restent au VRM. */
function skeleton(model: VRM) {
  const entries = BONES.flatMap(([bone, clip]) => {
    const node = model.humanoid.getNormalizedBoneNode(bone);
    return node ? [{ node, clip, world: new THREE.Quaternion() }] : [];
  });
  const nodes = new Map(entries.map(v => [v.node, v.world]));
  const bones = entries.map(({ node, clip, world }) => {
    let parent = node.parent;
    while (parent && !nodes.has(parent)) parent = parent.parent;
    return { node, clip, world, parent: parent ? nodes.get(parent) : undefined };
  });
  const inverse = new THREE.Quaternion();
  const identity = new THREE.Quaternion();
  return (pose: Pose) => {
    for (const b of bones) {
      b.world.copy(pose.get(b.clip) ?? b.parent ?? identity);
      b.node.quaternion.copy(b.world);
      if (b.parent) b.node.quaternion.premultiply(inverse.copy(b.parent).invert());
    }
  };
}

const file = (name: string) => new URL(name, import.meta.url).href;

export async function makePreview(canvas: HTMLCanvasElement, cursor: HTMLInputElement, feedback: (message: string) => void) {
  const loader = new GLTFLoader();
  loader.register(parser => new VRMLoaderPlugin(parser));
  const gltf = await loader.loadAsync(file("avatar.gltf"));
  const vrm = gltf.userData.vrm as VRM;
  VRMUtils.removeUnnecessaryVertices(gltf.scene);
  VRMUtils.combineSkeletons(gltf.scene);
  vrm.scene.traverse(n => { n.frustumCulled = false; });
  const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  const camera = new THREE.PerspectiveCamera(23, 1, .035, 18);
  const scene = new THREE.Scene();
  const key = new THREE.DirectionalLight(0xfffaf9, Math.PI * .74);
  const rim = new THREE.DirectionalLight(0xdce9ff, .75);
  key.position.set(.9, 1.8, 2.45);
  rim.position.set(-1.5, 1.1, -2);
  scene.add(key, rim, new THREE.AmbientLight(0xfffaff, .58), vrm.scene);
  const style = dress(vrm);
  const pose = skeleton(vrm);
  const clips = new Map<Action, { clip: MotionClip; positions: Float32Array }>();
  const root = vrm.humanoid.getNormalizedBoneNode("hips")!;
  const standing = root.position.clone();
  let hips: Float32Array;
  let pending: ProfilMika | null = null;
  let playing = !matchMedia("(prefers-reduced-motion: reduce)").matches;
  let frame: Frame = "Entier", angle = 0, tilt = 0, zoom = 1, elapsed = 0, size = 1;
  let action: Action = "idle_breathing", motion: MotionClip;
  let sample: Pose;
  let dirty = true;
  let loadId = 0;

  async function switchMotion(id: Action) {
    const ticket = ++loadId;
    let clip = clips.get(id);
    if (!clip) {
      const data = await fetchJson(file(id + ".json.gz"));
      const loaded = MotionClip.parse(data, true);
      if (!loaded) throw Error("Mouvement illisible.");
      // Déplacement autour de la pose de référence de l’atelier. Blender (x,y,z) → VRM (x,z,−y).
      const positions = new Float32Array(loaded.frameCount * 3);
      (data as { frames: number[][] }).frames.forEach(([x, y, z], i) => {
        positions.set([x, z - .7801, -y + .00387], i * 3);
      });
      clip = { clip: loaded, positions };
      clips.set(id, clip);
    }
    if (ticket !== loadId) return;
    action = id;
    motion = clip.clip;
    hips = clip.positions;
    elapsed = 0;
    sample = new Pose(motion.bones);
    dirty = true;
  }
  await switchMotion(action);
  function resize() {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    dirty = true;
  }
  const observer = new ResizeObserver(resize);
  observer.observe(canvas);
  resize();
  function place() {
    const stretch = action === "gesture_stretch" && frame === "Entier";
    const [center, field] = stretch ? [1.035, 2.45] : LENS[frame];
    // En pied, conserver le sol et la caméra fixes pour voir la différence de taille.
    const reference = frame === "Entier" ? 1 : size;
    const y = center * reference;
    const distance = Math.max(field, (frame === "Visage" ? .39 : .85) / camera.aspect)
      * Math.max(.96, reference) / (zoom * 2 * Math.tan(camera.fov * Math.PI / 360));
    camera.position.setFromSphericalCoords(distance, Math.PI / 2 - tilt, angle);
    camera.position.y += y;
    camera.lookAt(0, y, 0);
  }
  let drag: { id: number; x: number; y: number } | null = null;
  canvas.onpointerdown = e => {
    if (e.button !== 0) return;
    canvas.setPointerCapture(e.pointerId);
    drag = { id: e.pointerId, x: e.clientX, y: e.clientY };
  };
  canvas.onpointermove = e => {
    if (drag?.id !== e.pointerId) return;
    angle -= (e.clientX - drag.x) * .012;
    tilt = THREE.MathUtils.clamp(tilt + (e.clientY - drag.y) * .006, -.56, .56);
    drag.x = e.clientX;
    drag.y = e.clientY;
    dirty = true;
  };
  canvas.onlostpointercapture = () => { drag = null; };
  function magnify(step: number) {
    zoom = THREE.MathUtils.clamp(zoom * step, .65, 2.5);
    dirty = true;
  }
  canvas.addEventListener("wheel", e => {
    if (e.ctrlKey || Math.abs(e.deltaY) < 1) return;
    e.preventDefault();
    magnify(e.deltaY > 0 ? .92 : 1.087);
  }, { passive: false });
  canvas.onkeydown = e => {
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") angle += (e.key === "ArrowLeft" ? -1 : 1) * Math.PI / 8;
    else if (e.key === "+" || e.key === "-") magnify(e.key === "+" ? 1.1 : .91);
    else return;
    dirty = true;
    e.preventDefault();
  };
  const at = new THREE.Vector3(), next = new THREE.Vector3();
  let last = 0, handle = 0;
  let previousMotion: Action | null = null;
  function paint(time: number) {
    handle = requestAnimationFrame(paint);
    if (document.hidden || !canvas.clientWidth || (!dirty && (!playing || time - last < 1000 / 40))) return;
    const dt = playing ? Math.min(.09, (time - last) / 1000) : 0;
    last = time;
    if (pending) {
      style.apply(pending);
      size = pending.aspect.taille;
      pending = null;
    }
    if (dirty) place();
    dirty = false;
    elapsed += dt;
    const phase = motion.duration ? elapsed % motion.duration : 0;
    const index = phase * motion.fps;
    const i = Math.floor(index);
    root.position.copy(standing).add(at.fromArray(hips, i * 3).lerp(
      next.fromArray(hips, Math.min(i + 1, motion.frameCount - 1) * 3), index - i));
    if (action !== previousMotion) { cursor.max = String(motion.frameCount - 1); previousMotion = action; }
    cursor.value = String(Math.round(index));
    motion.sample(phase, sample, true);
    pose(sample);
    const face = vrm.expressionManager;
    const talk = action.startsWith("talk_");
    const laugh = action === "gesture_laugh";
    const peak = Math.min(1, phase * 3, (motion.duration - phase) * 3);
    const emotion = action.split("_")[1];
    face?.setValue("angry", ["angry", "heated"].includes(emotion) ? .65 * peak : 0);
    face?.setValue("sad", ["sad", "sigh", "nervous"].includes(emotion) ? .65 * peak : 0);
    face?.setValue("surprised", ["surprised", "excited"].includes(emotion) ? .55 * peak : 0);
    face?.setValue("relaxed", ["bored", "yawn", "bashful"].includes(emotion) ? .6 * peak : 0);
    face?.setValue("blink", Math.max(0, 1 - Math.abs((elapsed % 4.1) - 3.6) * 11));
    face?.setValue("aa", emotion === "yawn" ? .69 * Math.sin(Math.PI * phase / motion.duration) ** 2 : (talk || laugh) ? .15 + .35 * Math.max(0, Math.sin(elapsed * (laugh ? 13 : 19))) : 0);
    face?.setValue("ou", talk ? .25 * Math.max(0, Math.cos(elapsed * 11)) : 0);
    face?.setValue("happy", laugh ? .78 : ["wave", "happy", "excited"].includes(emotion) ? .45 : 0);
    vrm.update(dt);
    style.update(dt);
    renderer.render(scene, camera);
  }
  handle = requestAnimationFrame(paint);
  return {
    apply(profile: ProfilMika) { pending = profile; dirty = true; },
    frame(name: Frame) { frame = name; zoom = 1; tilt = 0; dirty = true; },
    angle(value: number) { angle = value; tilt = 0; dirty = true; },
    rotate(delta: number) { angle += delta; dirty = true; },
    magnify,
    playing: () => playing,
    seek(value: number) {
      playing = false;
      elapsed = Math.min(value / motion.fps, motion.duration - .00001);
      dirty = true;
    },
    play() { playing = !playing; last = performance.now(); dirty = true; },
    async animate(id: Action) {
      try { await switchMotion(id); feedback(""); }
      catch { feedback("Ce mouvement est indisponible. Le précédent reste affiché."); }
    },
    dispose() {
      cancelAnimationFrame(handle);
      observer.disconnect();
      style.dispose();
      VRMUtils.deepDispose(vrm.scene);
      renderer.dispose();
    },
  };
}
