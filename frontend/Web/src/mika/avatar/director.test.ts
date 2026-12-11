import { describe, expect, it } from "vitest";
import { parseClipManifest } from "./clipManifest";
import { AvatarDirector, THINK_GESTURE_AFTER_S } from "./director";
import { FaceDriver } from "./faceDriver";
import { baseName, MotionClip } from "./motionClip";

/** Un clip d'un seul os, immobile : seuls comptent les noms et les durées. */
function clip(name: string, seconds: number, loop: boolean): MotionClip {
  const frames = Array.from({ length: Math.round(seconds * 30) }, () => [0, 0, 0.8, 1, 0, 0, 0]);
  return MotionClip.parse({ name, fps: 30, loop, bones: ["hips"], rest: { hips: { q: [1, 0, 0, 0] } }, frames })!;
}

const manifest = parseClipManifest({
  clips: {
    idle_breathing: { category: "idle", weight: 3, hold: [8, 16] },
    idle_sad: { category: "idle", weight: 0, hold: [8, 14] },
    talk_main: { category: "talk", weight: 2, hold: [4, 9] },
    gesture_wave: { category: "gesture" },
    gesture_nod: { category: "gesture" },
    gesture_think: { category: "gesture", loop: true, hold: [3.5, 5.5] },
    gesture_laugh: { category: "gesture" },
    gesture_sigh: { category: "gesture" },
  },
});
const library = new Map<string, MotionClip>();
for (const [name, e] of manifest.clips) {
  const c = clip(name, e.category === "gesture" ? 2 : 3, e.category !== "gesture");
  library.set(name, c);
  library.set(c.mirrored().name, c.mirrored());
}

function director(): AvatarDirector {
  return new AvatarDirector(null, () => 0.5);
}
function withClips(d: AvatarDirector): AvatarDirector {
  d.setClips(manifest, (n) => library.get(n));
  return d;
}
function run(d: AvatarDirector, seconds: number) {
  let f = d.frame(1 / 30);
  for (let t = 0; t < seconds; t += 1 / 30) f = d.frame(1 / 30);
  return f;
}
const playing = (d: AvatarDirector) => (d.clip ? baseName(d.clip) : null);

describe("ce qui se décide avant l'arrivée des mouvements (director.ts)", () => {
  it("un coucou demandé avant eux se joue quand ils arrivent", () => {
    const d = director();
    d.greet("wave");
    run(d, 1);
    withClips(d);
    expect(playing(d)).toBe("gesture_wave");
  });

  it("triste avant eux, elle prend sa posture triste quand ils arrivent", () => {
    const d = director();
    d.feel({ emotion: "sad", intensity: 0.9, blend: [] }, false);
    withClips(d);
    expect(playing(d)).toBe("idle_sad");
  });
});

describe("« Mika écrit… » (director.ts)", () => {
  it("pas de main au menton pendant qu'elle lit ton message", () => {
    const d = withClips(director());
    d.read(200);
    d.setReplyPending(true);
    run(d, THINK_GESTURE_AFTER_S + 0.2);
    expect(playing(d)).not.toBe("gesture_think");
  });

  it("la main au menton se lâche dès que sa réponse se dit", () => {
    const d = withClips(director());
    d.setReplyPending(true);
    run(d, THINK_GESTURE_AFTER_S + 0.5);
    expect(playing(d)).toBe("gesture_think");
    d.say("Voilà, j'ai trouvé.", "Voilà, j'ai trouvé.", false);
    run(d, 0.2);
    expect(playing(d)).not.toBe("gesture_think");
  });

  it("pendant qu'elle dit une bulle, son regard reste sur toi même si la suite s'écrit", () => {
    const d = withClips(director());
    d.say("Une première bulle assez longue pour durer un moment.", "Une première bulle assez longue pour durer un moment.", false);
    d.setReplyPending(true);
    const f = run(d, 1.5);
    expect(f.gaze.onViewer).toBeGreaterThan(0.9);
  });
});

describe("les temps forts de la parole sur la tête (director.ts, jumeau de SpeechBodyOverlay)", () => {
  const text = "Alors écoute bien : c'est VRAIMENT important ! Tu comprends pourquoi ? Bon, voilà…";

  it("la tête bat les mots sans jamais sauter d'une image à l'autre", () => {
    const d = withClips(director());
    d.say(text, text, false);
    // à 120 images/s, un saut de position se lirait comme une vitesse énorme (4° d'un coup : 9 rad/s)
    const dt = 1 / 120;
    let before = d.frame(dt).head;
    let fastest = 0;
    let moved = 0;
    for (let t = 0; t < 7; t += dt) {
      const h = d.frame(dt).head;
      const step = Math.max(Math.abs(h.pitch - before.pitch), Math.abs(h.yaw - before.yaw), Math.abs(h.roll - before.roll));
      fastest = Math.max(fastest, step / dt);
      moved = Math.max(moved, Math.abs(h.pitch));
      before = h;
    }
    // un hochement se voit (quelques degrés), sans à-coup : une impulsion de vitesse, pas un saut de position
    expect(moved).toBeGreaterThan(0.02);
    expect(fastest).toBeLessThan(2);
  });

  it("une question penche la tête le temps qu'elle attend la réponse, puis la rend", () => {
    const d = withClips(director());
    d.say("Tu viens ?", "Tu viens ?", false);
    let tilted = 0;
    for (let t = 0; t < 1.2; t += 1 / 60) tilted = Math.max(tilted, Math.abs(d.frame(1 / 60).head.roll));
    expect(tilted).toBeGreaterThan(0.03);
    const later = run(d, 4);
    expect(Math.abs(later.head.roll)).toBeLessThan(0.01);
  });
});

describe("son souffle et la vie de son corps (director.ts, overlays.ts)", () => {
  /** Laisse passer le temps jusqu'à ce que ses poumons soient vides (la pause après l'expiration). */
  function untilEmpty(d: AvatarDirector): void {
    for (let k = 0; k < 60 * 12 && d.frame(1 / 60).breath > 0.03; k++);
  }
  /** Le plus plein et le plus vide de ses poumons sur `seconds` secondes, et les mouvements joués. */
  function watch(d: AvatarDirector, seconds: number): { max: number; min: number; clips: Set<string | null> } {
    let max = -Infinity;
    let min = Infinity;
    const clips = new Set<string | null>();
    for (let t = 0; t < seconds; t += 1 / 60) {
      const f = d.frame(1 / 60);
      max = Math.max(max, f.breath);
      min = Math.min(min, f.breath);
      clips.add(playing(d));
    }
    return { max, min, clips };
  }

  it("à chaque image, le souffle et la vie se posent sur le mouvement, jamais sur les hanches", () => {
    const d = withClips(director());
    const f = run(d, 1);
    const bones = new Set(f.body.map((t) => t.bone));
    for (const b of ["spine", "chest", "neck", "leftShoulder", "rightShoulder", "leftHand"]) expect(bones.has(b), b).toBe(true);
    expect(bones.has("hips")).toBe(false);
    // sans mouvements non plus, elle respire
    expect(run(director(), 1).body.length).toBeGreaterThan(0);
  });

  it("elle prend son souffle avant de parler, puis les mots le vident", () => {
    const d = withClips(director());
    untilEmpty(d);
    // une seule proposition : une seule prise d'air, au début
    const text = "On y va maintenant et on verra bien ce que cela donne";
    d.say(text, text, false);
    const caught = watch(d, 0.4);
    expect(caught.max).toBeGreaterThan(0.5);
    const after = run(d, 1.2).breath;
    expect(after).toBeLessThan(caught.max - 0.1);
    expect(after).toBeGreaterThan(0.2);
  });

  it("un [SIGH] est un soupir de son souffle, pas un mouvement ; un [LAUGH] reste un rire", () => {
    const d = withClips(director());
    untilEmpty(d);
    d.say("Bon. On y va.", "[SIGH] Bon. On y va.", false);
    const sigh = watch(d, 4.5);
    // la grande inspiration dépasse un souffle plein, le relâchement passe sous le vide
    expect(sigh.max).toBeGreaterThan(1.5);
    expect(sigh.min).toBeLessThan(-0.1);
    expect(sigh.clips.has("gesture_sigh")).toBe(false);

    const l = withClips(director());
    l.say("Ah oui, carrément !", "Ah [LAUGH] oui, carrément !", false);
    expect(watch(l, 1.5).clips.has("gesture_laugh")).toBe(true);
  });

  it("un murmure à elle-même ne soupire pas", () => {
    const d = withClips(director());
    untilEmpty(d);
    d.say("Bon. On y va.", "[SIGH] Bon. On y va.", true);
    expect(watch(d, 4.5).max).toBeLessThan(1.3);
  });

  it("endormie, elle respire encore, plus profondément", () => {
    const d = withClips(director());
    d.setSleepPhase("deep_sleep");
    expect(watch(d, 30).max).toBeGreaterThan(1.1);
  });
});

describe("la main sur sa tête (ADR 0354)", () => {
  /** Un visage réduit à ce que la caresse y écrit. */
  function face(): FaceDriver {
    const group = (name: string, morph: string, preset = "unknown") => ({ name, preset, binds: [{ name: morph, weight: 1 }], binary: false });
    return new FaceDriver(
      new Map([
        ["Relaxy", group("Relaxy", "g:Relaxy")],
        ["Blink", group("Blink", "blinkMorph", "blink")],
      ]),
      () => 0.5,
    );
  }

  /** La main va et vient sur sa tête, autour de `cx` (> 0 : à SA gauche), pendant `seconds`. */
  function pet(d: AvatarDirector, seconds: number, cx = 0.4) {
    let before = cx;
    let f = d.frame(1 / 30);
    for (let t = 0; t < seconds; t += 1 / 30) {
      const x = cx + 0.5 * Math.sin(2 * Math.PI * 2 * t);
      d.setHand({ x, y: 0, moved: Math.abs(x - before) });
      before = x;
      f = d.frame(1 / 30);
    }
    return f;
  }
  const head = (f: ReturnType<AvatarDirector["frame"]>, axis: "pitch" | "yaw" | "roll"): number =>
    f.body.filter((t) => t.bone === "neck" || t.bone === "head").reduce((v, t) => v + t[axis], 0);

  it("caressée, elle ferme les yeux en souriant, baisse la tête sous la main et ne te suit plus du regard", () => {
    const d = new AvatarDirector(face(), () => 0.5);
    // (les deltas de l'image sont rendus dans un tableau réemployé : on les lit tout de suite)
    const calm = head(run(d, 2), "pitch");
    const f = pet(d, 2.5);
    expect(d.petting).toBeGreaterThan(0.9);
    expect(f.morphs.get("g:Relaxy") ?? 0).toBeGreaterThan(0.9);
    expect(head(f, "pitch")).toBeGreaterThan(calm + 0.05);
    expect(f.attention?.contact ?? 1).toBeLessThan(0.15);
    // la main partie, elle rouvre les yeux et te regarde de nouveau
    d.setHand(null);
    const after = run(d, 4);
    expect(d.petting).toBeLessThan(0.02);
    expect(after.morphs.get("g:Relaxy") ?? 0).toBeLessThan(0.02);
    expect(after.attention?.contact ?? 0).toBeGreaterThan(0.9);
  });

  it("fâchée, elle se dérobe : la tête et les yeux à l'opposé de la main, sans sourire", () => {
    const d = new AvatarDirector(face(), () => 0.5);
    d.feel({ emotion: "angry", intensity: 0.9, blend: [] }, false);
    const f = pet(d, 2.5);
    expect(head(f, "yaw")).toBeLessThan(-0.1);
    expect(f.gaze.yaw).toBeLessThan(-0.15);
    expect(f.gaze.onViewer).toBeLessThan(0.15);
    expect(f.morphs.get("g:Relaxy") ?? 0).toBe(0);
  });

  it("la caresse finie, elle le dit une fois, avec sa durée : le chat la fait savoir au serveur (ADR 0369)", () => {
    const d = new AvatarDirector(face(), () => 0.5);
    const told: number[] = [];
    d.onPetted((s) => told.push(s));
    pet(d, 2.5);
    expect(told).toEqual([]);
    d.setHand(null);
    run(d, 3);
    expect(told).toHaveLength(1);
    expect(told[0]).toBeGreaterThan(1.5);
    expect(told[0]).toBeLessThan(3.5);
  });

  it("une caresse n'interrompt pas un geste, et n'en déclenche aucun", () => {
    const d = withClips(new AvatarDirector(face(), () => 0.5));
    d.greet("wave");
    pet(d, 1);
    expect(playing(d)).toBe("gesture_wave");
    const idle = withClips(new AvatarDirector(face(), () => 0.5));
    run(idle, 1);
    const clip = playing(idle);
    pet(idle, 3);
    expect(playing(idle)).toBe(clip);
  });

  it("endormie, elle ne se réveille pas", () => {
    const d = new AvatarDirector(face(), () => 0.5);
    d.setSleepPhase("deep_sleep");
    run(d, 3);
    const f = pet(d, 3);
    expect(f.attention).toBeNull();
    expect(f.morphs.get("g:Relaxy") ?? 0).toBe(0);
    expect(f.morphs.get("blinkMorph") ?? 0).toBeGreaterThan(0.9);
  });
});
