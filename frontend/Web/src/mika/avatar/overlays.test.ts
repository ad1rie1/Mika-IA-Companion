import { describe, expect, it } from "vitest";
import {
  BreathingOverlay,
  breathWave,
  EXHALE_END,
  INHALE_END,
  LifeOverlay,
  lifeNoise,
  NECK_COMPENSATION,
  type BodyState,
  type Turn,
} from "./overlays";

/**
 * Le souffle et la vie du corps (jumeaux des tests de `BodyLayersTest.kt`), vérifiés sur les deltas que les couches
 * rendent : tangage > 0 baisse le menton, roulis > 0 penche le haut vers sa droite.
 */

/** Un hasard reproductible (mulberry32). */
function seeded(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const state = (over: Partial<BodyState> = {}): BodyState => ({ phase: "awake", arousal: 0, fatigue: 0, speaking: false, ...over });

const DT = 1 / 60;

/** La somme d'un axe sur un os, parmi les deltas d'une image. */
function sum(turns: readonly Turn[], bone: string, axis: "pitch" | "yaw" | "roll"): number {
  let v = 0;
  for (const t of turns) if (t.bone === bone) v += t[axis];
  return v;
}

describe("le souffle (BreathingOverlay)", () => {
  /** Fait respirer `seconds` secondes ; rend la couche et le remplissage de chaque image. */
  function breathe(seconds: number, s: BodyState = state(), random = seeded(7)): [BreathingOverlay, number[]] {
    const overlay = new BreathingOverlay(random);
    const trace: number[] = [];
    for (let k = 0; k < Math.round(seconds * 60); k++) {
      overlay.update(DT, s, []);
      trace.push(overlay.fill);
    }
    return [overlay, trace];
  }
  const step = (o: BreathingOverlay, s: BodyState, frames: number): void => {
    for (let k = 0; k < frames; k++) o.update(DT, s, []);
  };

  it("l'inspiration est plus rapide que l'expiration, puis une pause à vide", () => {
    expect(breathWave(INHALE_END)).toBeCloseTo(1, 5);
    expect(EXHALE_END - INHALE_END).toBeGreaterThan(INHALE_END);
    expect(breathWave(0.9)).toBe(0);
    expect(breathWave(0.99)).toBe(0);
  });

  it("deux souffles jamais pareils : les cycles varient", () => {
    const [, trace] = breathe(40);
    const peaks: number[] = [];
    for (let i = 1; i < trace.length - 1; i++) {
      if (trace[i] > 0.6 && trace[i] >= trace[i - 1] && trace[i] > trace[i + 1]) peaks.push(i);
    }
    const gaps = peaks.slice(1).map((p, k) => p - peaks[k]);
    expect(gaps.length, `${gaps}`).toBeGreaterThanOrEqual(4);
    expect(new Set(gaps.map((g) => Math.round(g / 6))).size, `${gaps}`).toBeGreaterThan(1);
  });

  it("en parlant, une prise d'air remplit vite, puis les mots vident lentement", () => {
    const speaking = state({ speaking: true });
    const [o, trace] = breathe(2, speaking);
    const low = trace[trace.length - 1];
    o.request("catch");
    step(o, speaking, 18);
    expect(o.fill).toBeGreaterThan(low + 0.25);
    const full = o.fill;
    step(o, speaking, 60);
    expect(o.fill).toBeLessThan(full);
    expect(o.fill).toBeGreaterThan(full - 0.35);
  });

  it("un soupir dépasse un souffle normal, passe sous le vide, puis se pose", () => {
    const [o] = breathe(0.1);
    o.request("sigh");
    let max = 0;
    let min = 0;
    for (let k = 0; k < Math.round(4.2 * 60); k++) {
      o.update(DT, state(), []);
      max = Math.max(max, o.fill);
      min = Math.min(min, o.fill);
    }
    expect(max).toBeGreaterThan(1.5);
    expect(min).toBeLessThan(-0.1);
  });

  it("un soupir l'emporte sur une prise d'air, et ne part pas en dormant", () => {
    const [o] = breathe(0.1);
    o.request("sigh");
    o.request("catch");
    let max = 0;
    for (let k = 0; k < 120; k++) {
      o.update(DT, state({ speaking: true }), []);
      max = Math.max(max, o.fill);
    }
    expect(max).toBeGreaterThan(1.5);

    const asleep = state({ phase: "deep_sleep" });
    const [sleeping] = breathe(0.1, asleep);
    sleeping.request("sigh");
    let lowest = 0;
    for (let k = 0; k < 300; k++) {
      sleeping.update(DT, asleep, []);
      lowest = Math.min(lowest, sleeping.fill);
    }
    // un soupir passe sous le vide ; le souffle du sommeil, jamais
    expect(lowest).toBeGreaterThanOrEqual(0);
  });

  it("un souffle plein soulève les épaules et la poitrine, et la nuque en rend la moitié", () => {
    const o = new BreathingOverlay(seeded(3));
    let liftAtFull = NaN;
    let liftAtEmpty = NaN;
    for (let k = 0; k < 10 * 60; k++) {
      const turns: Turn[] = [];
      o.update(DT, state(), turns);
      const left = sum(turns, "leftShoulder", "roll");
      const right = sum(turns, "rightShoulder", "roll");
      // les deux épaules montent ensemble : le roulis de l'une est l'opposé de l'autre
      expect(left).toBeCloseTo(-right, 9);
      if (o.fill > 0.7) liftAtFull = left;
      if (o.fill < 0.05) liftAtEmpty = left;
      const torso = sum(turns, "spine", "pitch") + sum(turns, "chest", "pitch");
      // la poitrine se lève (tangage négatif), la nuque rend sa part : le visage reste posé
      expect(torso).toBeLessThanOrEqual(1e-9);
      expect(sum(turns, "neck", "pitch")).toBeCloseTo(-torso * NECK_COMPENSATION, 9);
    }
    expect(liftAtFull).toBeGreaterThan(0.02);
    expect(Math.abs(liftAtEmpty)).toBeLessThan(0.002);
  });

  it("endormie, le souffle est plus lent et plus profond", () => {
    const peaksOf = (trace: number[]): number => {
      let n = 0;
      for (let i = 1; i < trace.length - 1; i++) if (trace[i] > 0.5 && trace[i] >= trace[i - 1] && trace[i] > trace[i + 1]) n++;
      return n;
    };
    const [, awake] = breathe(60);
    const [, asleep] = breathe(60, state({ phase: "deep_sleep" }));
    expect(peaksOf(asleep)).toBeLessThan(peaksOf(awake));
    expect(Math.max(...asleep)).toBeGreaterThan(1.1);
  });
});

describe("la vie entre les images (LifeOverlay)", () => {
  /** Le hasard des tests Android (`lcg`). */
  function lcg(seed0 = 1): () => number {
    let seed = seed0;
    return () => {
      seed = (seed * 16807) % 2147483647;
      return seed / 2147483647;
    };
  }

  /** Le roulis de la colonne à chaque image (rad). */
  function sway(seconds: number, s: BodyState = state()): number[] {
    const overlay = new LifeOverlay(lcg());
    const rolls: number[] = [];
    for (let k = 0; k < Math.round(seconds * 30); k++) {
      const turns: Turn[] = [];
      overlay.update(1 / 30, s, turns);
      rolls.push(sum(turns, "spine", "roll"));
    }
    return rolls;
  }

  it("le bruit reste borné", () => {
    for (let t = 0; t < 200; t += 0.37) expect(Math.abs(lifeNoise(t, 3))).toBeLessThanOrEqual(1);
  });

  it("elle change d'appui en moins d'une demi-minute, et reste discrète", () => {
    const max = Math.max(...sway(30).map(Math.abs));
    expect(max).toBeGreaterThan(0.012);
    expect(max).toBeLessThan(0.08);
  });

  it("endormie, presque immobile", () => {
    const amp = (xs: number[]): number => Math.max(...xs.slice(200).map(Math.abs));
    expect(amp(sway(20, state({ phase: "deep_sleep" })))).toBeLessThan(amp(sway(20)) * 0.5);
  });

  it("la vie reste sous le mouvement, même survoltée, ne touche jamais les hanches et ne saute pas", () => {
    const overlay = new LifeOverlay(lcg(5));
    const excited = state({ arousal: 1, speaking: true });
    const before = new Map<string, Turn>();
    let fastest = 0;
    for (let k = 0; k < 60 * 30; k++) {
      const turns: Turn[] = [];
      overlay.update(1 / 30, excited, turns);
      for (const t of turns) {
        expect(t.bone).not.toBe("hips");
        // os par os : quelques degrés, jamais un geste
        expect(Math.hypot(t.pitch, t.yaw, t.roll), t.bone).toBeLessThan(0.2);
        const b = before.get(t.bone);
        if (b) fastest = Math.max(fastest, Math.hypot(t.pitch - b.pitch, t.yaw - b.yaw, t.roll - b.roll) * 30);
        before.set(t.bone, t);
      }
    }
    // une réinstallation est le plus vif de ses mouvements : quelques degrés en une demi-seconde
    expect(fastest).toBeLessThan(0.6);
  });

  it("un os n'est rendu qu'une fois par image", () => {
    const overlay = new LifeOverlay(lcg(2));
    const turns: Turn[] = [];
    overlay.update(1 / 30, state(), turns);
    expect(new Set(turns.map((t) => t.bone)).size).toBe(turns.length);
  });
});
