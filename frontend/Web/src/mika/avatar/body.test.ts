/// <reference types="node" />
import { existsSync, readFileSync } from "node:fs";
import { gunzipSync } from "node:zlib";
import { describe, expect, it } from "vitest";
import { Animator } from "./animator";
import { BodyMachine } from "./bodyMachine";
import { parseClipManifest } from "./clipManifest";
import { decideGesture, EMOTION_GESTURE, type GestureInput } from "./gestures";
import { baseName, MotionClip, Pose } from "./motionClip";

/** Le hasard rejoué : une suite fixe, pour que les tirages ne dépendent pas de l'ordre des tests. */
function seeded(seed: number): () => number {
  let s = seed >>> 0 || 1;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 2 ** 32;
  };
}

describe("les gestes d'une émotion (gestures.ts, jumeau de Gestures.kt)", () => {
  const decide = (emotion: string, opts: Partial<GestureInput> = {}) =>
    decideGesture({ emotion, intensity: 0.9, nowSeconds: 100, lastOneshotAt: null, ...opts });

  it("les 29 émotions ont leur ligne", () => {
    expect(Object.keys(EMOTION_GESTURE)).toHaveLength(29);
  });

  it("endormie, une pensée murmurée ou une ambivalence ne font aucun geste", () => {
    expect(decide("excited", { sleepPhase: "rem" })).toEqual({ kind: "none", reason: "asleep" });
    expect(decide("excited", { persona: "inner" })).toEqual({ kind: "none", reason: "inner_persona" });
    expect(decide("excited", { blend: [["excited", 0.5], ["sad", 0.45]] })).toEqual({ kind: "none", reason: "ambivalent" });
  });

  it("la dérive change la posture, jamais un geste", () => {
    expect(decide("excited", { ambient: true })).toEqual({ kind: "none", reason: "ambient_drift" });
    expect(decide("sad", { intensity: 0.7, ambient: true })).toEqual({ kind: "posture", clip: "idle_sad" });
  });

  it("le seuil, son hystérésis pour une posture tenue, et le délai entre deux gestes", () => {
    expect(decide("sad", { intensity: 0.55 })).toEqual({ kind: "none", reason: "below_threshold" });
    expect(decide("sad", { intensity: 0.55, activeVariant: "idle_sad" })).toEqual({ kind: "posture", clip: "idle_sad" });
    expect(decide("excited", { lastOneshotAt: 95 })).toEqual({ kind: "none", reason: "cooldown" });
    expect(decide("excited", { lastOneshotAt: 80 }).kind).toBe("oneshot");
  });
});

/** Un clip d'un seul os, immobile : la machine à états ne regarde que les noms et les durées. */
function clip(name: string, seconds: number, loop: boolean): MotionClip {
  const frames = Array.from({ length: Math.round(seconds * 30) }, () => [0, 0, 0.8, 1, 0, 0, 0]);
  return MotionClip.parse({ name, fps: 30, loop, bones: ["hips"], rest: { hips: { q: [1, 0, 0, 0] } }, frames })!;
}

const manifest = parseClipManifest({
  clips: {
    idle_breathing: { category: "idle", weight: 3, hold: [8, 16] },
    idle_happy: { category: "idle", weight: 2, hold: [7, 14], valence: 0.7, arousal: 0.2 },
    idle_sad: { category: "idle", weight: 0, hold: [8, 14] },
    talk_main: { category: "talk", weight: 2, hold: [4, 9] },
    gesture_wave: { category: "gesture", fadeIn: 0.25, fadeOut: 0.45 },
    gesture_think: { category: "gesture", loop: true, hold: [3.5, 5.5] },
    gesture_yawn: { category: "gesture" },
    gesture_stretch: { category: "gesture" },
  },
  sleep: { deep_sleep: { clip: "idle_breathing", timeScale: 0.6 } },
});

const library = new Map<string, MotionClip>();
for (const [name, e] of manifest.clips) {
  const c = clip(name, e.category === "gesture" ? 2 : 3, e.category !== "gesture");
  library.set(name, c);
  library.set(c.mirrored().name, c.mirrored());
}

function machine(seed = 1): [BodyMachine, Animator] {
  const animator = new Animator();
  const m = new BodyMachine(manifest, (n) => library.get(n), animator, seeded(seed));
  m.start();
  return [m, animator];
}

function run(m: BodyMachine, a: Animator, seconds: number): void {
  for (let t = 0; t < seconds; t += 1 / 30) {
    m.update(1 / 30);
    a.update(1 / 30);
  }
}

describe("la machine à états du corps (bodyMachine.ts, jumeau de BodyStateMachine.kt)", () => {
  it("l'attente part d'un clip qui se tire de lui-même, jamais d'une posture à poids nul", () => {
    for (let seed = 1; seed <= 20; seed++) {
      const [m] = machine(seed);
      expect(m.state).toBe("idle");
      expect(baseName(m.currentClip!)).not.toBe("idle_sad");
    }
  });

  it("une attente tenue jusqu'au bout cède la place à une autre", () => {
    const [m, a] = machine(3);
    const first = baseName(m.currentClip!);
    run(m, a, 20);
    expect(baseName(m.currentClip!)).not.toBe(first);
  });

  it("l'humeur ne provoque aucune transition par elle-même, mais pèse le tirage", () => {
    const [m, a] = machine(4);
    const before = m.currentClip;
    m.setAffect("angry", 0.9);
    run(m, a, 1);
    expect(m.currentClip).toBe(before);
    m.setAffect("happy", 1);
    const happy = m.poolWeight("idle_happy");
    m.setAffect("sad", 1);
    expect(happy).toBeGreaterThan(m.poolWeight("idle_happy"));
  });

  it("un geste se joue une fois puis rend la main ; un geste qui boucle est tenu quelques secondes", () => {
    const [m, a] = machine();
    expect(m.requestGesture("gesture_wave")).toBe(true);
    expect(m.state).toBe("gesture");
    run(m, a, 2.5);
    expect(m.state).toBe("idle");
    m.requestGesture("gesture_think");
    run(m, a, 3);
    expect(m.state).toBe("gesture");
    run(m, a, 3);
    expect(m.state).toBe("idle");
  });

  it("elle bâille avant de s'endormir et s'étire au réveil ; endormie, aucun geste", () => {
    const [m, a] = machine();
    m.setSleepPhase("deep_sleep");
    expect(baseName(m.currentClip!)).toBe("gesture_yawn");
    run(m, a, 2.5);
    expect(m.state).toBe("sleeping");
    expect(m.requestGesture("gesture_wave")).toBe(false);
    m.setSleepPhase("awake");
    expect(baseName(m.currentClip!)).toBe("gesture_stretch");
    run(m, a, 2.5);
    expect(m.state).toBe("idle");
  });

  it("une posture d'émotion remplace l'attente, et la parole se tient un instant après la voix", () => {
    const [m, a] = machine();
    m.setIdleVariant("idle_sad");
    expect(baseName(m.currentClip!)).toBe("idle_sad");
    m.setSpeaking(true);
    expect(m.state).toBe("talking");
    m.setSpeaking(false);
    run(m, a, 0.4);
    expect(m.state).toBe("talking");
    run(m, a, 0.5);
    expect(m.state).toBe("idle");
  });
});

describe("un mouvement de l'atelier (motionClip.ts)", () => {
  it("une boucle passe de sa dernière image à la première sans s'y arrêter", () => {
    // l'atelier ferme ses boucles : la dernière image redit la première
    const half = [Math.cos(0.2), Math.sin(0.2), 0, 0];
    const c = MotionClip.parse({
      name: "b", fps: 10, loop: true, bones: ["head"], rest: { head: { q: [1, 0, 0, 0] } },
      frames: [[0, 0, 0, 1, 0, 0, 0], [0, 0, 0, ...half], [0, 0, 0, 1, 0, 0, 0]],
    })!;
    expect(c.duration).toBeCloseTo(0.2, 6);
    const at = (t: number) => {
      const p = new Pose(["head"]);
      c.sample(t, p);
      return p.get("head")!.clone();
    };
    expect(at(0.25).angleTo(at(0.05))).toBeLessThan(1e-5);
  });

  it("Blender → VRM 1.0 : une rotation autour de l'axe Z de Blender (le haut) tourne autour de Y", () => {
    const s = Math.sin(0.25);
    const c = MotionClip.parse({
      name: "y", fps: 30, loop: false, bones: ["head"], rest: { head: { q: [1, 0, 0, 0] } },
      frames: [[0, 0, 0, Math.cos(0.25), 0, 0, s]],
    })!;
    const p = new Pose(["head"]);
    c.sample(0, p);
    const q = p.get("head")!;
    expect(q.x).toBeCloseTo(0, 6);
    expect(q.y).toBeCloseTo(s, 6);
    expect(q.z).toBeCloseTo(0, 6);
  });

  it("le miroir échange gauche et droite", () => {
    const c = MotionClip.parse({
      name: "m", fps: 30, loop: true, bones: ["leftHand", "rightHand"],
      rest: { leftHand: { q: [1, 0, 0, 0] }, rightHand: { q: [1, 0, 0, 0] } },
      frames: [[0.1, 0, 0.8, 0.9238795, 0.3826834, 0, 0, 1, 0, 0, 0]],
    })!;
    const p = new Pose(["leftHand", "rightHand"]);
    c.mirrored().sample(0, p);
    expect(p.get("leftHand")!.w).toBeCloseTo(1, 5);
    expect(p.get("rightHand")!.w).toBeLessThan(0.99);
  });

  it("un vrai mouvement de l'atelier se lit, os du buste seulement", () => {
    const file = new URL("../../../../Assets/atelier/motions/gesture_wave.json.gz", import.meta.url);
    if (!existsSync(file)) return;
    const c = MotionClip.parse(JSON.parse(gunzipSync(readFileSync(file)).toString("utf8")))!;
    expect(c).not.toBeNull();
    expect(c.bones).toContain("rightUpperArm");
    expect(c.bones).not.toContain("leftFoot");
    expect(c.duration).toBeGreaterThan(1);
  });

  it("un mouvement illisible ne se lit pas", () => {
    expect(MotionClip.parse(null)).toBeNull();
    expect(MotionClip.parse({ bones: ["hips"], rest: {}, frames: [[0]] })).toBeNull();
  });
});
