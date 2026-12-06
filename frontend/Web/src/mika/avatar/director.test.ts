import { describe, expect, it } from "vitest";
import { parseClipManifest } from "./clipManifest";
import { AvatarDirector, THINK_GESTURE_AFTER_S } from "./director";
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
