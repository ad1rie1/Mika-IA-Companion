import { describe, expect, it } from "vitest";
import { EMOTION_NAMES } from "./faceDriver";
import type { Turn } from "./overlays";
import {
  handOn,
  PET_ASLEEP,
  PET_ENJOYS,
  PET_FLAT,
  PET_FORGET_S,
  PET_REFUSES,
  PET_SOOTHED,
  PetOverlay,
  PetSensor,
  petMood,
  type Hand,
  type PetMood,
  type Touch,
} from "./petting";

/**
 * La caresse (jumelle des tests de `PettingTest.kt`) : ce que le capteur prend pour une caresse, comment elle la
 * prend selon son humeur, et ce que sa tête en fait — tangage > 0 baisse le menton, lacet > 0 tourne vers SA gauche,
 * roulis > 0 penche le haut vers sa droite.
 */

const DT = 1 / 60;

/** Une main qui suit `at(t)` pendant `seconds` ; rend ce que le capteur en dit à chaque image. */
function follow(sensor: PetSensor, seconds: number, at: (t: number) => { x: number; y: number } | null): Touch[] {
  const seen: Touch[] = [];
  let before: { x: number; y: number } | null = null;
  for (let k = 0; k < Math.round(seconds * 60); k++) {
    const p = at(k * DT);
    const hand: Hand | null = p && { ...p, moved: before ? Math.hypot(p.x - before.x, p.y - before.y) : 0 };
    before = p;
    seen.push(sensor.update(DT, hand));
  }
  return seen;
}

/** Elle va et vient sur sa tête : `hz` allers-retours par seconde, autour de `cx`. */
const stroke = (cx = 0, amp = 0.7, hz = 2, y = 0) => (t: number) => ({ x: cx + amp * Math.sin(2 * Math.PI * hz * t), y });
const last = (seen: Touch[]): Touch => seen[seen.length - 1];

describe("la main mesurée depuis sa tête (handOn)", () => {
  it("en rayons : sa gauche à droite de l'image, le haut vers le haut", () => {
    const head = { x: 200, y: 160, radius: 100 };
    expect(handOn(head, 200, 160, 0)).toEqual({ x: 0, y: 0, moved: 0 });
    // un rayon à droite de l'image : à SA gauche ; son chemin compté en rayons lui aussi
    expect(handOn(head, 300, 160, 200)).toEqual({ x: 1, y: 0, moved: 2 });
    // l'ellipse est plus courte en hauteur : son bord du haut est à un rayon aplati
    expect(handOn(head, 200, 160 - 100 * PET_FLAT, 0).y).toBeCloseTo(1, 9);
  });
});

describe("reconnaître une caresse (PetSensor)", () => {
  it("la main qui va et vient sur sa tête la caresse, en moins d'une seconde", () => {
    const seen = follow(new PetSensor(), 1, stroke());
    expect(last(seen).active).toBe(true);
    expect(seen.findIndex((t) => t.active) * DT).toBeGreaterThan(0.2);
  });

  it("une main qui traverse sa tête ne la caresse pas", () => {
    // d'un bord à l'autre et au-delà, en ligne droite, vite ou lentement
    for (const seconds of [0.15, 0.5, 1.5]) {
      const seen = follow(new PetSensor(), seconds + 0.5, (t) => ({ x: -1.6 + (3.2 * Math.min(t, seconds)) / seconds, y: 0.1 }));
      expect(seen.some((t) => t.active), `${seconds} s`).toBe(false);
    }
  });

  it("une main posée sur sa tête, immobile, ne la caresse pas", () => {
    const seen = follow(new PetSensor(), 5, () => ({ x: 0.2, y: 0 }));
    expect(seen.some((t) => t.active)).toBe(false);
  });

  it("sa tête qui bouge sous une main immobile ne compte pas", () => {
    // la position par rapport à la tête change, mais la main n'a rien parcouru
    const sensor = new PetSensor();
    let active = false;
    for (let k = 0; k < 300; k++) active ||= sensor.update(DT, { x: 0.6 * Math.sin(k * 0.3), y: 0, moved: 0 }).active;
    expect(active).toBe(false);
  });

  it("un saut du pointeur n'est pas un geste", () => {
    const sensor = new PetSensor();
    sensor.update(DT, { x: 0, y: 0, moved: 0 });
    expect(sensor.update(DT, { x: 0.5, y: 0, moved: 40 }).active).toBe(false);
  });

  it("à côté de sa tête, on ne la caresse pas", () => {
    expect(follow(new PetSensor(), 3, stroke(0, 0.7, 2, 2.2)).some((t) => t.active)).toBe(false);
    expect(follow(new PetSensor(), 3, stroke(2.5)).some((t) => t.active)).toBe(false);
  });

  it("la main s'arrête ou s'en va : la caresse cesse d'elle-même, sans attendre", () => {
    for (const after of [() => ({ x: 0.3, y: 0 }), () => null]) {
      const sensor = new PetSensor();
      follow(sensor, 2, stroke());
      const seen = follow(sensor, 2, after);
      const stopped = seen.findIndex((t) => !t.active) * DT;
      expect(stopped).toBeGreaterThan(0.2);
      expect(stopped).toBeLessThan(PET_FORGET_S);
      expect(last(seen).active).toBe(false);
    }
  });

  it("une fois caressée, sa tête peut bouger un peu sous la main sans que la caresse cesse", () => {
    const sensor = new PetSensor();
    follow(sensor, 2, stroke());
    // la main est passée juste au-delà du bord : la caresse tient
    expect(last(follow(sensor, 1, stroke(0, 0.7, 2, 1.2))).active).toBe(true);
    // mais elle ne commence pas là
    expect(follow(new PetSensor(), 3, stroke(0, 0.7, 2, 1.2)).some((t) => t.active)).toBe(false);
  });

  it("elle dit de quel côté de sa tête est la main", () => {
    expect(last(follow(new PetSensor(), 2, stroke(0.6, 0.3))).side).toBeGreaterThan(0.3);
    expect(last(follow(new PetSensor(), 2, stroke(-0.6, 0.3))).side).toBeLessThan(-0.3);
  });

  it("une caresse finie dit sa durée, une seule fois, à l'image où elle cesse (ADR 0369)", () => {
    const sensor = new PetSensor();
    const seen = [...follow(sensor, 3, stroke()), ...follow(sensor, 2, () => null)];
    const ended = seen.filter((t) => t.ended !== undefined);
    expect(ended).toHaveLength(1);
    const at = seen.indexOf(ended[0]);
    expect(ended[0].active).toBe(false);
    expect(seen[at - 1].active).toBe(true);
    // commencée en moins d'une seconde, tenue jusqu'au départ de la main, puis un peu après : entre deux et quatre
    const started = seen.findIndex((t) => t.active);
    expect(ended[0].ended).toBeCloseTo((at - started) * DT, 1);
    expect(ended[0].ended).toBeGreaterThan(2);
    expect(ended[0].ended).toBeLessThan(4);
  });

  it("ni une main qui passe ni une main posée ne font une caresse finie", () => {
    const passing = follow(new PetSensor(), 2, (t) => ({ x: -1 + t, y: 0 }));
    const resting = follow(new PetSensor(), 2, () => ({ x: 0.1, y: 0 }));
    expect([...passing, ...resting].some((t) => t.ended !== undefined)).toBe(false);
  });

  it("un pas invalide ne casse rien", () => {
    const sensor = new PetSensor();
    for (const dt of [0, -1, Number.NaN, Number.POSITIVE_INFINITY]) {
      const t = sensor.update(dt, { x: 0.1, y: 0, moved: 0.5 });
      expect(t.active).toBe(false);
      expect(Number.isFinite(t.side)).toBe(true);
    }
  });
});

describe("comment elle la prend (petMood)", () => {
  it("chacune des 29 émotions a sa réponse", () => {
    for (const emotion of EMOTION_NAMES) {
      expect([PET_ENJOYS, PET_SOOTHED, PET_REFUSES], emotion).toContain(petMood(emotion, 0.9, "awake"));
    }
  });

  it("d'ordinaire elle aime ça ; triste, seule ou inquiète, elle s'apaise", () => {
    for (const emotion of ["neutral", "happy", "love", "curious", "bored", "embarrassed"]) {
      expect(petMood(emotion, 0.7, "awake"), emotion).toBe(PET_ENJOYS);
    }
    for (const emotion of ["sad", "lonely", "anxious", "scared", "melancholic", "nostalgic"]) {
      expect(petMood(emotion, 0.7, "awake"), emotion).toBe(PET_SOOTHED);
    }
  });

  it("fâchée, frustrée, dégoûtée ou jalouse, elle se dérobe ; à peine agacée, elle se laisse apaiser", () => {
    for (const emotion of ["angry", "frustrated", "disgusted", "jealous"]) {
      expect(petMood(emotion, 0.8, "awake"), emotion).toBe(PET_REFUSES);
      expect(petMood(emotion, 0.3, "awake"), emotion).toBe(PET_SOOTHED);
    }
  });

  it("endormie, elle ne se réveille pas : son visage n'en montre rien, quelle que soit son humeur", () => {
    for (const phase of ["light_sleep", "rem", "deep_sleep"]) {
      for (const emotion of ["happy", "angry", "sad"]) {
        const mood = petMood(emotion, 0.9, phase);
        expect(mood).toBe(PET_ASLEEP);
        expect(mood.face).toBe(0);
        expect(mood.lean).toBeGreaterThan(0);
      }
    }
  });
});

describe("ce que sa tête en fait (PetOverlay)", () => {
  const sum = (turns: readonly Turn[], bone: string, axis: "pitch" | "yaw" | "roll"): number =>
    turns.filter((t) => t.bone === bone).reduce((v, t) => v + t[axis], 0);
  const head = (turns: readonly Turn[], axis: "pitch" | "yaw" | "roll"): number => sum(turns, "neck", axis) + sum(turns, "head", axis);

  /** Fait vivre la couche `seconds` secondes ; rend les deltas de la dernière image. */
  function hold(o: PetOverlay, seconds: number, touch: Touch, mood: PetMood): Turn[] {
    let turns: Turn[] = [];
    for (let k = 0; k < Math.round(seconds * 60); k++) {
      turns = [];
      o.update(DT, touch, mood, turns);
    }
    return turns;
  }

  it("caressée, sa tête s'enfonce, penche vers la main, ses épaules remontent", () => {
    const o = new PetOverlay();
    // la main à SA gauche
    const turns = hold(o, 2, { active: true, side: 0.8 }, PET_ENJOYS);
    expect(head(turns, "pitch")).toBeGreaterThan(0.07);
    expect(head(turns, "roll")).toBeLessThan(-0.03);
    expect(head(turns, "yaw")).toBeGreaterThan(0.02);
    expect(sum(turns, "leftShoulder", "roll")).toBeGreaterThan(0.02);
    expect(sum(turns, "rightShoulder", "roll")).toBeCloseTo(-sum(turns, "leftShoulder", "roll"), 9);
    // la main de l'autre côté : elle penche de l'autre côté
    expect(head(hold(new PetOverlay(), 2, { active: true, side: -0.8 }, PET_ENJOYS), "roll")).toBeGreaterThan(0.03);
    expect(o.face).toBeGreaterThan(0.95);
    expect(o.blush).toBeGreaterThan(0.95);
    expect(o.absorbed).toBeGreaterThan(0.95);
    expect(o.lookAway).toBeCloseTo(0, 6);
  });

  it("apaisée, elle se laisse faire sans le grand sourire", () => {
    const o = new PetOverlay();
    const turns = hold(o, 2, { active: true, side: 0 }, PET_SOOTHED);
    expect(head(turns, "pitch")).toBeGreaterThan(0.07);
    expect(o.face).toBeGreaterThan(0.5);
    expect(o.face).toBeLessThan(0.8);
    expect(o.blush).toBeLessThan(0.4);
  });

  it("fâchée, elle retire sa tête et regarde ailleurs, à l'opposé de la main", () => {
    const o = new PetOverlay();
    const turns = hold(o, 2, { active: true, side: 0.8 }, PET_REFUSES);
    // la main à sa gauche : le visage tourne à sa droite, la tête s'écarte, le menton se lève
    expect(head(turns, "yaw")).toBeLessThan(-0.15);
    expect(head(turns, "roll")).toBeGreaterThan(0.03);
    expect(head(turns, "pitch")).toBeLessThan(-0.02);
    expect(sum(turns, "leftShoulder", "roll")).toBe(0);
    expect(o.face).toBe(0);
    expect(o.blush).toBe(0);
    expect(o.refusal).toBeGreaterThan(0.95);
    expect(o.lookAway).toBeLessThan(-0.2);
    // la main au milieu de sa tête : elle se dérobe quand même, d'un côté
    expect(Math.abs(head(hold(new PetOverlay(), 2, { active: true, side: 0 }, PET_REFUSES), "yaw"))).toBeGreaterThan(0.15);
  });

  it("endormie, sa tête se cale à peine contre la main", () => {
    const o = new PetOverlay();
    const turns = hold(o, 3, { active: true, side: 0.5 }, PET_ASLEEP);
    expect(head(turns, "pitch")).toBeGreaterThan(0.01);
    expect(head(turns, "pitch")).toBeLessThan(0.05);
    expect(o.face).toBe(0);
  });

  it("la main partie, tout revient au repos", () => {
    const o = new PetOverlay();
    hold(o, 2, { active: true, side: 0.5 }, PET_ENJOYS);
    const turns = hold(o, 4, { active: false, side: 0.5 }, PET_ENJOYS);
    expect(o.level).toBeLessThan(0.01);
    expect(Math.abs(head(turns, "pitch"))).toBeLessThan(0.002);
    // et sans main, elle ne rend rien
    const idle: Turn[] = [];
    new PetOverlay().update(DT, { active: false, side: 0 }, PET_ENJOYS, idle);
    expect(idle).toEqual([]);
  });

  it("la caresse suivante part de l'humeur du moment, pas du souvenir de la précédente", () => {
    const o = new PetOverlay();
    hold(o, 2, { active: true, side: 0.5 }, PET_REFUSES);
    hold(o, 6, { active: false, side: 0.5 }, PET_REFUSES);
    hold(o, 0.2, { active: true, side: 0.5 }, PET_ENJOYS);
    expect(o.refusal).toBe(0);
    expect(o.face).toBeGreaterThan(0);
  });

  it("elle reste discrète, ne touche jamais les hanches et ne saute pas, même si son humeur bascule sous la main", () => {
    const o = new PetOverlay();
    const before = new Map<string, Turn>();
    let fastest = 0;
    for (let k = 0; k < 12 * 60; k++) {
      const t = k * DT;
      const touch = { active: t < 9, side: Math.sin(t * 9) };
      const mood = t > 3 && t < 6 ? PET_REFUSES : PET_ENJOYS;
      const turns: Turn[] = [];
      o.update(DT, touch, mood, turns);
      for (const turn of turns) {
        expect(turn.bone).not.toBe("hips");
        expect(Math.hypot(turn.pitch, turn.yaw, turn.roll), turn.bone).toBeLessThan(0.25);
        const b = before.get(turn.bone);
        if (b) fastest = Math.max(fastest, Math.hypot(turn.pitch - b.pitch, turn.yaw - b.yaw, turn.roll - b.roll) * 60);
        before.set(turn.bone, turn);
      }
    }
    // une tête qui se dérobe est son mouvement le plus vif : bien en deçà d'un geste
    expect(fastest).toBeLessThan(1.5);
  });
});
