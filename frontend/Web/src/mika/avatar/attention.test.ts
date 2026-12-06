import { describe, expect, it } from "vitest";
import { directionToAngles, follow, HEAD_DEAD_ZONE, HEAD_MAX_PITCH, HeadAttention } from "./attention";
import { AvatarDirector, EMOTION_HEAD_POSE } from "./director";

/** Une attention menée `seconds` secondes vers la même mesure. */
function settle(viewer: { yaw: number; pitch: number } | null, contact = 1, seconds = 3) {
  const a = new HeadAttention();
  let out = { yaw: 0, pitch: 0 };
  for (let t = 0; t < seconds; t += 1 / 30) out = a.update(1 / 30, viewer, viewer ? { contact, offset: { yaw: 0, pitch: 0 } } : null);
  return out;
}

describe("la tête vers la personne (attention.ts, jumeau de HeadAttentionOverlay)", () => {
  it("devant elle et en haut : lacet vers sa gauche (+X), tangage négatif", () => {
    const a = directionToAngles(1, 1, 1);
    expect(a.yaw).toBeCloseTo(Math.PI / 4, 6);
    expect(a.pitch).toBeLessThan(0);
  });

  it("les petits écarts sont pour les yeux ; au-delà, la tête en prend une part", () => {
    expect(follow(HEAD_DEAD_ZONE / 2)).toBe(0);
    expect(follow(0.5)).toBeGreaterThan(0);
    expect(follow(0.5)).toBeLessThan(0.5);
    expect(follow(-0.5)).toBeCloseTo(-follow(0.5), 9);
  });

  it("un mouvement qui baisse la tête : elle la relève vers la personne, sans dépasser sa butée", () => {
    const out = settle({ yaw: 0, pitch: -0.94 });
    expect(out.pitch).toBeCloseTo(-HEAD_MAX_PITCH, 3);
  });

  it("endormie ou la personne derrière elle : la tête revient à son mouvement", () => {
    expect(Math.abs(settle(null).pitch)).toBeLessThan(1e-6);
    expect(Math.abs(settle({ yaw: 2.5, pitch: 0 }).yaw)).toBeLessThan(1e-6);
  });

  it("le contact règle la part : elle lit, la tête suit à peine", () => {
    expect(Math.abs(settle({ yaw: 0.5, pitch: 0 }, 0.25).yaw)).toBeLessThan(Math.abs(settle({ yaw: 0.5, pitch: 0 }, 1).yaw));
  });
});

describe("le port de tête d'une émotion (director.ts, jumeau de HeadEmotionOverlay)", () => {
  const run = (d: AvatarDirector, seconds: number) => {
    let f = d.frame(1 / 30);
    for (let t = 0; t < seconds; t += 1 / 30) f = d.frame(1 / 30);
    return f;
  };

  it("triste, la tête se baisse ; fière, le menton se lève ; endormie, aucune attention", () => {
    const d = new AvatarDirector(null, () => 0.5);
    d.feel({ emotion: "sad", intensity: 1, blend: [] }, false);
    expect(run(d, 4).head.pitch).toBeCloseTo(EMOTION_HEAD_POSE.sad.pitch, 2);
    d.feel({ emotion: "proud", intensity: 1, blend: [] }, false);
    expect(run(d, 4).head.pitch).toBeLessThan(0);
    d.setSleepPhase("deep_sleep");
    expect(run(d, 1).attention).toBeNull();
  });
});
