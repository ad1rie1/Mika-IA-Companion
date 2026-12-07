import { describe, expect, it } from "vitest";
import {
  EMOTION_ACCENT,
  EMOTION_NAMES,
  EMOTION_RECIPES,
  FaceDriver,
  BLUSH,
  CLOSED_SMILE,
  GAZE_BLINK_MIN_SHIFT,
  GAZE_BLINK_REFRACTORY_S,
  HEAVY,
  MICRO_CHANNELS,
  MIN_OFFSET_SPEED,
  ONSET_SPEED,
  OPEN_MOUTH_HOLD_S,
  PUPIL,
  RESTLESS,
  SECONDARY_SHARE,
  SPEECH_BROWS,
  STANDARD_EMOTION_RECIPES,
  TEARS,
  TIRED_GROUP,
  TIRED_MAX,
  TOUCH_BLUSH,
  TOUCH_YIELD,
  offsetSpeedFor,
  onsetSpeedFor,
  secondaryOf,
} from "./faceDriver";
import { MIN_VISEME_ALLOWANCE, VRC_VISEME_MORPHS } from "./lipSync";
import type { Expression } from "./vrmDocument";

/**
 * Le visage (jumeau de `FaceDriverTest.kt`), vérifié sur les poids de morphoses que le pilote sort.
 *
 * Le modèle de test donne à chaque groupe d'émotion sa propre morphose `g:<groupe>` au poids 1 (on y lit le poids du
 * groupe), y joint les symboles que le vrai modèle y mêle (`Eye@@`, `Tear`, `FaceRed`, `eyeLookUp*`…), et donne à
 * chaque forme ARKit sa morphose `ark:<forme>`.
 */

type Out = Map<string, number>;

const expr = (name: string, binds: [string, number][], preset = "unknown", binary = false): Expression => ({
  name,
  preset,
  binds: binds.map(([n, weight]) => ({ name: n, weight })),
  binary,
});

function model(withIdle = true, without: ReadonlySet<string> = new Set()): Map<string, Expression> {
  const list: Expression[] = [];
  const recipeGroups = new Set<string>();
  for (const recipe of Object.values(EMOTION_RECIPES)) for (const g of Object.keys(recipe)) recipeGroups.add(g);
  for (const g of recipeGroups) list.push(expr(g, [[`g:${g}`, 1]]));
  // Les symboles que le vrai modèle mêle à ses groupes.
  list.push(expr("Shocked", [["g:Shocked", 1], ["Eye@@", 1], ["FaceSweat", 1], ["eyeLookUpLeft", 0.3], ["EyeHighlightBig", 0.61]]));
  list.push(expr("Sad1", [["g:Sad1", 1], ["Tear", 1]]));
  list.push(expr("Shy", [["g:Shy", 1], ["FaceRed", 1], ["eyeLookUpRight", 0.3]]));
  // Deux groupes qui poussent la même morphose : la somme doit rester bornée.
  list.push(expr("Joy2", [["g:Joy2", 1], ["Shared", 1]]));
  list.push(expr("InWonder", [["g:InWonder", 1], ["Shared", 1]]));
  list.push(expr(TIRED_GROUP, [["g:Sleepy", 1]]));
  list.push(expr("Blink", [["blinkMorph", 1]], "blink"));
  if (withIdle) {
    const idle = new Set<string>();
    for (const c of MICRO_CHANNELS) idle.add(c.name);
    for (const n of Object.keys(SPEECH_BROWS)) idle.add(n);
    for (const shapes of Object.values(EMOTION_ACCENT)) for (const n of Object.keys(shapes)) idle.add(n);
    for (const n of idle) list.push(expr(n, [[`ark:${n}`, 1]]));
  }
  // Le dernier l'emporte, comme dans readVrmFace (les surcharges ci-dessus remplacent les simples).
  const m = new Map<string, Expression>();
  for (const e of list) if (!without.has(e.name)) m.set(e.name, e);
  return m;
}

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

/** Fait tourner le pilote `seconds` secondes à `fps` ; rend la dernière image. */
function runFor(d: FaceDriver, seconds: number, fps = 60, each?: (out: Out) => void): Out {
  const frames = Math.ceil(seconds * fps);
  let last: Out = new Map();
  for (let k = 0; k < frames; k++) {
    last = d.update(1 / fps);
    each?.(last);
  }
  return last;
}

const w = (out: Out, morph: string): number => out.get(morph) ?? 0;

const driver = (random: () => number = seeded(1), withIdle = false): FaceDriver => new FaceDriver(model(withIdle), random);

describe("émotion", () => {
  it("chaque recette atteint ses morphoses et rien ne dépasse 1", () => {
    for (const [emotion, recipe] of Object.entries(EMOTION_RECIPES)) {
      if (Object.keys(recipe).length === 0) continue;
      const d = driver();
      d.setEmotion(emotion, 1);
      const out = runFor(d, 4);
      for (const [group, weight] of Object.entries(recipe)) {
        const got = w(out, `g:${group}`);
        expect(got >= weight * 0.93 && got <= Math.min(1, weight * 1.07), `${emotion}.${group} = ${got} pour ${weight}`).toBe(true);
      }
    }
    // Toutes les couches à fond à la fois : aucune morphose ne sort de 0…1.
    const d = new FaceDriver(model(), seeded(3));
    d.setSpeaking(true);
    d.setEnergy(0);
    d.setSpeechBeat(1, 1);
    for (const emotion of EMOTION_NAMES) {
      d.setEmotion(emotion, 1, [
        [emotion, 0.55],
        ["amused", 0.45],
      ]);
      runFor(d, 1.5, 60, (out) => {
        for (const [m, v] of out) expect(v > 0 && v <= 1, `${emotion}: ${m} = ${v}`).toBe(true);
      });
    }
  });

  it("deux groupes qui poussent la même morphose restent bornés à 1", () => {
    const d = driver();
    d.setEmotion("excited", 1); // Joy2 0,9 + InWonder 0,2 sur « Shared »
    const out = runFor(d, 3);
    expect(w(out, "Shared")).toBeLessThanOrEqual(1);
    expect(w(out, "Shared")).toBeGreaterThanOrEqual(0.99);
  });

  it("les symboles et le regard ne viennent jamais d'une expression", () => {
    const d = driver();
    d.setEmotion("surprised", 1);
    let shocked = 0;
    runFor(d, 2, 60, (out) => {
      for (const m of ["Eye@@", "FaceSweat", "eyeLookUpLeft", "EyeHighlightBig"]) expect(w(out, m), m).toBe(0);
      shocked = w(out, "g:Shocked");
    });
    expect(shocked).toBeGreaterThan(0.8);

    // Une tristesse douce, longtemps : la larme de `Sad1` ne sort pas avec le groupe.
    const sad = driver();
    sad.setEmotion("sad", 0.5);
    runFor(sad, 30, 60, (out) => expect(w(out, "Tear")).toBe(0));

    // `Shy` porte FaceRed à 100 % : nettoyé, la rougeur n'est que celle, lente, de la physiologie.
    const shy = driver();
    shy.setEmotion("embarrassed", 1);
    const out = runFor(shy, 0.3);
    expect(w(out, "g:Shy")).toBeGreaterThan(0.4);
    expect(w(out, "FaceRed")).toBeLessThan(0.25);
    expect(w(out, "eyeLookUpRight")).toBe(0);
  });

  it("un sursaut arrive plus vite que la tristesse, et chaque émotion repart plus lentement qu'elle n'est venue", () => {
    expect(onsetSpeedFor("surprised")).toBeGreaterThan(onsetSpeedFor("happy"));
    expect(onsetSpeedFor("happy")).toBeGreaterThan(onsetSpeedFor("sad"));
    for (const name of EMOTION_NAMES) {
      expect(offsetSpeedFor(name), name).toBeLessThan(onsetSpeedFor(name));
      expect(offsetSpeedFor(name), name).toBeGreaterThanOrEqual(MIN_OFFSET_SPEED);
    }
    expect(onsetSpeedFor("constructor")).toBe(onsetSpeedFor("bogus"));
  });

  it("sur le visage, la surprise est presque là en 100 ms, la tristesse non", () => {
    const fast = driver();
    fast.setEmotion("surprised", 1);
    expect(w(fast.update(0.1), "g:Shocked")).toBeGreaterThan(0.75 * 0.9);

    const slow = driver();
    slow.setEmotion("sad", 1);
    expect(w(slow.update(0.1), "g:Sad1")).toBeLessThan(0.25 * 0.85);
  });

  it("une expression s'efface plus lentement qu'elle n'est venue", () => {
    const d = driver();
    d.setEmotion("happy", 1);
    const risen = w(d.update(0.1), "g:Smile1");
    for (let k = 0; k < 60; k++) d.update(0.05);
    d.setEmotion("neutral", 1);
    const remaining = w(d.update(0.1), "g:Smile1");
    // Monté de `risen` en 100 ms ; redescendu de moins que ça dans les mêmes 100 ms.
    expect(1 - remaining, `monté ${risen}, reste ${remaining}`).toBeLessThan(risen * 0.75);
    // Et finit par disparaître tout à fait de la sortie.
    expect(w(runFor(d, 10), "g:Smile1")).toBe(0);
  });

  it("l'émotion secondaire ne se montre que quand elle pèse assez", () => {
    const s = secondaryOf("happy", [
      ["happy", 0.6],
      ["sad", 0.4],
    ]);
    expect(s?.emotion).toBe("sad");
    expect(s?.ratio).toBeCloseTo(0.667, 2);
    expect(secondaryOf("happy", [["happy", 0.9], ["sad", 0.1]])).toBeNull();
    expect(secondaryOf("happy", [["happy", 1]])).toBeNull();
    expect(secondaryOf("happy", [["happy", 0.6], ["bogus", 0.5]])).toBeNull();
  });

  it("l'émotion secondaire se montre sur le visage à une part de son poids", () => {
    const d = driver();
    d.setEmotion("happy", 1, [
      ["happy", 0.6],
      ["sad", 0.4],
    ]);
    const out = runFor(d, 3);
    const ratio = 0.4 / 0.6;
    const sad = 0.85 * ratio * SECONDARY_SHARE; // ≈ 0,255
    const smile = 1 - 0.25 * ratio; // la principale fait de la place
    expect(Math.abs(w(out, "g:Sad1") - sad)).toBeLessThanOrEqual(sad * 0.06);
    expect(Math.abs(w(out, "g:Smile1") - smile)).toBeLessThanOrEqual(smile * 0.06);

    const faint = driver();
    faint.setEmotion("happy", 1, [
      ["happy", 0.9],
      ["sad", 0.1],
    ]);
    const o2 = runFor(faint, 3);
    expect(w(o2, "g:Sad1")).toBe(0);
    expect(w(o2, "g:Smile1")).toBeGreaterThan(0.94);
  });

  it("une émotion inconnue retombe sur neutre", () => {
    const d = driver();
    d.setEmotion("happy", 1);
    runFor(d, 1);
    d.setEmotion("bogus", 1);
    expect(d.currentEmotion).toBe("neutral");
    const out = runFor(d, 8);
    expect([...out.keys()].some((k) => k.startsWith("g:"))).toBe(false);
    d.setEmotion("constructor", 1);
    expect(d.currentEmotion).toBe("neutral");
  });

  it("une recette dont le modèle n'a pas tous les groupes ne montre rien", () => {
    const d = new FaceDriver(model(false, new Set(["Angry1"])), seeded(1));
    d.setEmotion("angry", 1); // Angry4 0,7 + Angry1 0,3 : amputée, ce serait une autre expression
    const out = runFor(d, 3);
    expect(w(out, "g:Angry4")).toBe(0);
    expect(d.recipeSource("angry")).toBe("none");
    expect(d.recipeSource("happy")).toBe("model");
  });

  it("la fatigue alourdit les paupières", () => {
    const d = driver();
    d.setEnergy(0.1); // fatigue pleine
    expect(Math.abs(w(runFor(d, 4), "g:Sleepy") - TIRED_MAX)).toBeLessThanOrEqual(TIRED_MAX * 0.07);

    d.setEnergy(0.35); // fatigue à moitié
    expect(Math.abs(w(runFor(d, 5), "g:Sleepy") - TIRED_MAX / 2)).toBeLessThanOrEqual(TIRED_MAX * 0.05);

    d.setEnergy(0.9); // reposée : le visage ensommeillé s'en va
    expect(w(runFor(d, 8), "g:Sleepy")).toBe(0);

    const fresh = driver();
    expect(w(runFor(fresh, 4), "g:Sleepy")).toBe(0);
  });
});

describe("repli sur les préréglages standard", () => {
  /** Un VRM générique : les cinq préréglages d'émotion, rangés comme readVrmFace les range. */
  function generic(version: "0" | "1"): Map<string, Expression> {
    const m = new Map<string, Expression>();
    const names = version === "1" ? ["happy", "angry", "sad", "relaxed", "surprised"] : ["joy", "angry", "sorrow", "fun"];
    for (const p of names) m.set(p, expr(p, [[`m:${p}`, 1]], p));
    m.set("blink", expr("blink", [["m:blink", 1]], "blink"));
    return m;
  }

  it("sur un VRM 1.0, chaque émotion sauf neutral dessine quelque chose", () => {
    const d0 = new FaceDriver(generic("1"), () => 0.99);
    for (const emotion of EMOTION_NAMES) {
      const d = new FaceDriver(generic("1"), () => 0.99);
      d.setEmotion(emotion, 1);
      let out: Out = new Map();
      for (let k = 0; k < 10; k++) out = d.update(0.1);
      const strongest = Math.max(0, ...out.values());
      if (emotion === "neutral") {
        expect(d.recipeSource(emotion)).toBe("none");
        expect(strongest).toBe(0);
      } else {
        expect(d.recipeSource(emotion), emotion).toBe("presets");
        expect(strongest, emotion).toBeGreaterThan(0.05);
      }
    }
    expect(d0.recipeSource("happy")).toBe("presets");
  });

  it("les poids suivent la recette standard", () => {
    const d = new FaceDriver(generic("1"), () => 0.99);
    d.setEmotion("love", 1); // happy 0,7 + relaxed 0,6
    const out = runFor(d, 6);
    expect(Math.abs(w(out, "m:happy") - 0.7)).toBeLessThan(0.7 * 0.06);
    expect(Math.abs(w(out, "m:relaxed") - 0.6)).toBeLessThan(0.6 * 0.06);
  });

  it("sur un VRM 0.x, joy, sorrow et fun tiennent lieu de happy, sad et relaxed ; sans surprised, il manque", () => {
    const d = new FaceDriver(generic("0"), () => 0.99);
    d.setEmotion("dreamy", 1); // relaxed 0,7 + happy 0,3
    const out = runFor(d, 6);
    expect(w(out, "m:fun")).toBeGreaterThan(0.6);
    expect(w(out, "m:joy")).toBeGreaterThan(0.25);
    const surprised = new FaceDriver(generic("0"), () => 0.99);
    expect(surprised.recipeSource("surprised")).toBe("none");
    expect(surprised.recipeSource("excited")).toBe("presets"); // happy seul
  });

  it("le modèle acheté garde ses recettes quand tous leurs groupes sont là", () => {
    const m = model(false);
    for (const [k, e] of generic("1")) m.set(k, e);
    const d = new FaceDriver(m, () => 0.99);
    d.setEmotion("happy", 1);
    const out = runFor(d, 4);
    expect(d.recipeSource("happy")).toBe("model");
    expect(w(out, "g:Smile1")).toBeGreaterThan(0.9);
    expect(w(out, "m:happy")).toBe(0);
  });

  it("un préréglage vide, comme le angry du modèle acheté, ne compte pas", () => {
    const m = generic("0");
    m.set("angry", expr("Angry", [], "angry"));
    const d = new FaceDriver(m, () => 0.99);
    expect(d.recipeSource("angry")).toBe("none");
    expect(d.recipeSource("frustrated")).toBe("presets"); // angry vide, sad par sorrow
  });

  it("la physiologie ne s'écrit que sur les morphoses que le modèle porte", () => {
    const bare = new FaceDriver(model(false), seeded(1), new Set(["g:Shy"]));
    bare.setEmotion("embarrassed", 1);
    const out = runFor(bare, 5);
    expect(w(out, "FaceRed")).toBe(0);
    expect(w(out, "g:Shy")).toBeGreaterThan(0.8);

    const full = new FaceDriver(model(false), seeded(1), new Set(["g:Shy", "FaceRed"]));
    full.setEmotion("embarrassed", 1);
    expect(w(runFor(full, 5), "FaceRed")).toBeGreaterThan(0.7);
  });
});

describe("physiologie", () => {
  /** 30 images par seconde. */
  function hold(d: FaceDriver, emotion: string, intensity: number, seconds: number): Out {
    d.setEmotion(emotion, intensity);
    return runFor(d, seconds, 30);
  }

  it("les larmes montent : jamais dans la première seconde, seulement si une forte tristesse dure", () => {
    expect(w(hold(driver(), "sad", 0.95, 1), "Tear")).toBe(0);
    const out = hold(driver(), "sad", 0.95, 10);
    expect(w(out, "EyeWatery")).toBeGreaterThan(0.9 * 0.8);
    expect(w(out, "Tear")).toBeGreaterThan(0.4);
  });

  it("une tristesse douce, si longue soit-elle, ne pleure pas", () => {
    const out = hold(driver(), "sad", 0.5, 60);
    expect(w(out, "Tear")).toBe(0);
    expect(w(out, "EyeWatery")).toBeLessThan(0.5 * 0.8);
  });

  it("on ne rit aux larmes qu'en haut de l'échelle", () => {
    expect(w(hold(driver(), "amused", 0.7, 20), "EyeWatery")).toBe(0);
    expect(w(hold(driver(), "amused", 1, 8), "EyeWatery")).toBeGreaterThan(0.3 * 0.8);
  });

  it("les larmes sèchent lentement une fois la tristesse passée", () => {
    const d = driver();
    const before = w(hold(d, "sad", 0.95, 10), "EyeWatery");
    expect(w(hold(d, "neutral", 0.5, 3), "EyeWatery")).toBeGreaterThan(before * 0.5);
    expect(w(hold(d, "neutral", 0.5, 40), "EyeWatery")).toBeLessThan(0.05);
  });

  it("une rougeur vient en une seconde ou deux et repart bien plus lentement", () => {
    const d = driver();
    expect(w(hold(d, "embarrassed", 0.9, 0.3), "FaceRed")).toBeLessThan(0.3);
    const peak = w(hold(d, "embarrassed", 0.9, 5), "FaceRed");
    expect(peak).toBeGreaterThan(0.7);
    expect(w(hold(d, "happy", 0.6, 2), "FaceRed")).toBeGreaterThan(peak * 0.7);
  });

  it("les pupilles se dilatent avec l'amour et la peur, se contractent avec la colère", () => {
    expect(w(hold(driver(), "love", 0.9, 3), "EyeDilationLeft")).toBeGreaterThan(0.3 * 0.6);
    expect(w(hold(driver(), "scared", 0.9, 3), "EyeDilationRight")).toBeGreaterThan(0.3 * 0.6);
    const angry = hold(driver(), "angry", 0.9, 3);
    expect(w(angry, "EyeConstrictLeft")).toBeGreaterThan(0.2 * 0.6);
    expect(w(angry, "EyeDilationLeft")).toBe(0);
  });
});

describe("clignement", () => {
  it("éveillée, elle cligne à une cadence irrégulière, vite ou lentement", () => {
    const d = driver(seeded(1234));
    const fps = 60;
    const onsets: number[] = [];
    const durations: number[] = [];
    let t = 0;
    let closedSince = -1;
    runFor(d, 180, fps, (out) => {
      t += 1 / fps;
      const closed = w(out, "blinkMorph") > 0.5;
      if (closed && closedSince < 0) {
        closedSince = t;
        onsets.push(t);
      } else if (!closed && closedSince >= 0) {
        durations.push(t - closedSince);
        closedSince = -1;
      }
    });
    // ~2,5–5,5 s entre deux clignements, plus quelques doubles.
    expect(onsets.length, `${onsets.length} clignements`).toBeGreaterThanOrEqual(25);
    expect(onsets.length).toBeLessThanOrEqual(100);
    const intervals = onsets.slice(1).map((b, i) => b - onsets[i]);
    expect(Math.max(...intervals) - Math.min(...intervals)).toBeGreaterThan(2);
    expect(durations.some((x) => x > 0.18), "des clignements longs").toBe(true);
    expect(durations.some((x) => x < 0.13), "des clignements rapides").toBe(true);
    // Jamais les yeux clos plus que le temps d'un clignement lent.
    expect(Math.max(...durations)).toBeLessThan(0.3);
  });

  it("endormie, les yeux restent fermés, en sommeil paradoxal, ils frémissent", () => {
    const d = driver(seeded(5));
    runFor(d, 2);
    d.setSleepPhase("deep_sleep");
    runFor(d, 3);
    runFor(d, 60, 60, (out) => expect(w(out, "blinkMorph")).toBeGreaterThanOrEqual(0.99));

    d.setSleepPhase("light_sleep");
    expect(Math.abs(w(runFor(d, 4), "blinkMorph") - 0.85)).toBeLessThanOrEqual(0.002);

    d.setSleepPhase("rem");
    runFor(d, 3);
    let lo = 1;
    let hi = 0;
    runFor(d, 10, 60, (out) => {
      lo = Math.min(lo, w(out, "blinkMorph"));
      hi = Math.max(hi, w(out, "blinkMorph"));
    });
    expect(lo >= 0.7 && hi <= 1).toBe(true);
    expect(hi - lo, `frémissement ${lo}…${hi}`).toBeGreaterThan(0.04);

    // Au réveil, les yeux se rouvrent puis le cycle reprend.
    d.setSleepPhase("awake");
    runFor(d, 2);
    let open = 1;
    runFor(d, 1, 60, (out) => {
      open = Math.min(open, w(out, "blinkMorph"));
    });
    expect(open).toBeLessThanOrEqual(0.03);
    let blinks = 0;
    let closed = false;
    runFor(d, 20, 60, (out) => {
      const c = w(out, "blinkMorph") > 0.5;
      if (c && !closed) blinks++;
      closed = c;
    });
    expect(blinks).toBeGreaterThanOrEqual(2);
  });

  it("une phase inconnue vaut l'éveil", () => {
    for (const phase of ["hibernation", "constructor"]) {
      const d = driver(seeded(5));
      d.setSleepPhase(phase);
      let open = 1;
      runFor(d, 3, 60, (out) => {
        open = Math.min(open, w(out, "blinkMorph"));
      });
      expect(open, phase).toBe(0);
    }
  });

  it("un grand saut du regard peut faire cligner hors de la cadence", () => {
    const d = new FaceDriver(model(false), () => 0.1);
    for (let k = 0; k < 60; k++) expect(w(d.update(1 / 60), "blinkMorph")).toBe(0);
    d.noteGazeShift(GAZE_BLINK_MIN_SHIFT + 0.05);
    d.update(1 / 60);
    expect(w(d.update(0.05), "blinkMorph")).toBeGreaterThan(0.3);
  });

  it("un petit saut de fixation, jamais", () => {
    const d = new FaceDriver(model(false), () => 0.1);
    for (let k = 0; k < 60; k++) d.update(1 / 60);
    d.noteGazeShift(GAZE_BLINK_MIN_SHIFT * 0.5);
    d.update(1 / 60);
    expect(w(d.update(0.05), "blinkMorph")).toBe(0);
  });

  it("ni un saut juste après un clignement (période réfractaire)", () => {
    const d = new FaceDriver(model(false), () => 0.1);
    for (let k = 0; k < 60; k++) d.update(1 / 60);
    d.noteGazeShift(0.3);
    d.update(1 / 60);
    let last = 1;
    for (let k = 0; k < 15; k++) last = w(d.update(1 / 60), "blinkMorph");
    expect(last).toBe(0);
    d.noteGazeShift(0.3);
    d.update(1 / 60);
    expect(w(d.update(0.05), "blinkMorph")).toBe(0);
    expect(GAZE_BLINK_REFRACTORY_S).toBeGreaterThan(0.25);
  });

  it("le clignement joue le préréglage blink, pas le groupe maison du même nom", () => {
    // Le modèle a deux groupes « Blink » : le préréglage (`まばたき`) et un groupe maison qui baisse aussi les
    // sourcils. Le préréglage est écrit.
    const expressions = new Map<string, Expression>([
      ["Blink", expr("Blink", [["BrowDown", 0.6], ["EyeBlink", 1]])],
      ["blink", expr("Blink", [["まばたき", 1]], "blink")],
    ]);
    const d = new FaceDriver(expressions, seeded(2));
    d.setSleepPhase("deep_sleep");
    const out = runFor(d, 4);
    expect(w(out, "まばたき")).toBeGreaterThanOrEqual(0.99);
    expect(out.has("BrowDown")).toBe(false);
    expect(out.has("EyeBlink")).toBe(false);

    // Sans préréglage, le groupe nommé « Blink » sert de repli.
    const fallback = new FaceDriver(new Map([["Blink", expressions.get("Blink")!]]), seeded(2));
    fallback.setSleepPhase("deep_sleep");
    expect(w(runFor(fallback, 4), "EyeBlink")).toBeGreaterThanOrEqual(0.99);
  });

  it("un groupe binaire est tout ou rien", () => {
    const expressions = new Map([["Blink", expr("Blink", [["まばたき", 1]], "blink", true)]]);
    const d = new FaceDriver(expressions, seeded(2));
    d.setSleepPhase("light_sleep");
    expect(w(runFor(d, 4), "まばたき")).toBe(1);
  });
});

describe("micro-mouvements", () => {
  it("les canaux de dérive restent discrets", () => {
    for (const c of MICRO_CHANNELS) {
      const peak = c.bias + c.amp * (c.talkBoost ?? 1);
      expect(peak, `${c.name} culmine à ${peak}`).toBeLessThanOrEqual(0.2);
      expect(c.amp).toBeGreaterThan(0);
      expect(c.rate).toBeGreaterThan(0);
    }
  });

  it("les paires gauche-droite ont des vitesses différentes", () => {
    const byBase = new Map<string, number[]>();
    for (const c of MICRO_CHANNELS) {
      const base = c.name.replace(/(Left|Right)$/, "");
      if (base === c.name) continue;
      byBase.set(base, [...(byBase.get(base) ?? []), c.rate]);
    }
    expect(byBase.size).toBeGreaterThan(0);
    for (const [base, rates] of byBase) expect(new Set(rates).size, `${base} partage une vitesse`).toBe(rates.length);
  });

  it("les accents ne nomment que des émotions connues, restent sous 0,45, et couvrent presque tout", () => {
    for (const [emotion, shapes] of Object.entries(EMOTION_ACCENT)) {
      expect(EMOTION_NAMES, `émotion inconnue ${emotion}`).toContain(emotion);
      for (const [shape, v] of Object.entries(shapes)) expect(v > 0 && v <= 0.45, `${emotion}.${shape}`).toBe(true);
    }
    expect(Object.keys(EMOTION_ACCENT).length).toBeGreaterThanOrEqual(EMOTION_NAMES.length - 3);

    // Dérive au plus haut + accent au plus haut ne dépassent 1 sur aucune forme.
    const microPeak = new Map(MICRO_CHANNELS.map((c) => [c.name, c.bias + c.amp * (c.talkBoost ?? 1)]));
    for (const [emotion, shapes] of Object.entries(EMOTION_ACCENT)) {
      for (const [shape, v] of Object.entries(shapes)) {
        expect(v + (microPeak.get(shape) ?? 0), `${emotion}.${shape}`).toBeLessThanOrEqual(1);
      }
    }
  });

  it("les tables couvrent exactement les 29 émotions", () => {
    expect(EMOTION_NAMES.length).toBe(29);
    expect(new Set(Object.keys(EMOTION_RECIPES))).toEqual(new Set(EMOTION_NAMES));
    expect(new Set(Object.keys(STANDARD_EMOTION_RECIPES))).toEqual(new Set(EMOTION_NAMES));
    const known = new Set(EMOTION_NAMES);
    for (const table of [ONSET_SPEED, BLUSH, TEARS, PUPIL]) {
      for (const k of Object.keys(table)) expect(known.has(k), k).toBe(true);
    }
    for (const k of [...RESTLESS, ...HEAVY]) expect(known.has(k), k).toBe(true);
  });

  it("le visage dérive sans cesse, discrètement et pas en miroir", () => {
    const d = driver(seeded(1), true);
    let lo = 1;
    let hi = 0;
    let asymmetric = 0;
    runFor(d, 30, 60, (out) => {
      const v = w(out, "ark:BrowInnerUp");
      lo = Math.min(lo, v);
      hi = Math.max(hi, v);
      if (w(out, "ark:BrowOuterUpLeft") !== w(out, "ark:BrowOuterUpRight")) asymmetric++;
      for (const [m, x] of out) if (m.startsWith("ark:")) expect(x, `${m} = ${x}`).toBeLessThanOrEqual(0.12 + 1e-4);
    });
    expect(hi - lo, `dérive ${lo}…${hi}`).toBeGreaterThan(0.03);
    expect(asymmetric, `asymétrique ${asymmetric} images sur 1800`).toBeGreaterThan(1400);
  });

  it("l'accent d'une émotion s'ajoute, puis s'efface en dormant", () => {
    const d = driver(seeded(1), true);
    d.setEmotion("sad", 1);
    expect(w(runFor(d, 4), "ark:BrowInnerUp")).toBeGreaterThan(0.4); // 0,45 d'accent + la dérive
    expect(w(runFor(d, 0.1), "ark:MouthFrownLeft")).toBeGreaterThan(0.27);
    d.setSleepPhase("deep_sleep");
    const asleep = runFor(d, 8);
    expect(w(asleep, "ark:BrowInnerUp")).toBeLessThan(0.03); // la dérive seule, réduite au sommeil
    expect(w(asleep, "ark:MouthFrownLeft")).toBe(0);
  });

  it("un mot appuyé lève les sourcils", () => {
    // Deux pilotes au même instant : seule la ponctuation de la parole les distingue. La surprise met un accent sous
    // ces sourcils, pour que la dérive ne passe jamais sous 0 (où elle serait bornée et fausserait l'écart).
    const a = driver(seeded(1), true);
    const b = driver(seeded(1), true);
    a.setEmotion("surprised", 0.5);
    b.setEmotion("surprised", 0.5);
    runFor(a, 2);
    runFor(b, 2);
    a.setSpeechBeat(1, 0);
    const oa = a.update(1 / 60);
    const ob = b.update(1 / 60);
    expect(w(oa, "ark:BrowOuterUpLeft") - w(ob, "ark:BrowOuterUpLeft")).toBeCloseTo(0.32, 4);
    expect(w(oa, "ark:BrowInnerUp") - w(ob, "ark:BrowInnerUp")).toBeCloseTo(0.28, 4);
  });
});

describe("parole", () => {
  /** Les morphoses de visèmes du modèle de Mika : ni `vrc.v_sil` ni `vrc.v_pp` (vide sur le modèle d'origine). */
  const mikaVisemes: ReadonlySet<string> = new Set(VRC_VISEME_MORPHS.filter((m) => m !== "vrc.v_pp"));

  const visemes = (out: Out): Out => new Map([...out].filter(([k]) => k.startsWith("vrc.v_")));
  const visemeSum = (out: Out): number => [...visemes(out).values()].reduce((s, v) => s + v, 0);
  const others = (out: Out): Record<string, number> =>
    Object.fromEntries([...out].filter(([k]) => !k.startsWith("vrc.v_")));

  it("elle dit sa réponse sur les visèmes du modèle", () => {
    const d = new FaceDriver(model(false), seeded(1), mikaVisemes);
    d.startSpeech("papa", 60);
    expect(d.isSpeechPlaying).toBe(true);
    let aa = 0;
    let total = 0;
    runFor(d, 0.4, 60, (out) => {
      aa = Math.max(aa, w(out, "vrc.v_aa"));
      total = Math.max(total, visemeSum(out));
      expect(out.has("vrc.v_pp")).toBe(false); // absent du modèle : jamais écrit
    });
    expect(aa).toBeGreaterThan(0.6);
    expect(total).toBeLessThanOrEqual(1 + 1e-6);
    expect(d.isSpeechPlaying).toBe(false);
    // Puis la bouche revient au repos et les visèmes sortent de la sortie.
    expect(visemes(runFor(d, 1)).size).toBe(0);
  });

  it("la bouche n'écrit que ses visèmes : les autres couches sont inchangées", () => {
    // Deux visages identiques (même hasard, mêmes entrées, tous deux « en train de parler ») ; l'un dit une phrase.
    const a = new FaceDriver(model(), seeded(9), mikaVisemes);
    const b = new FaceDriver(model(), seeded(9), mikaVisemes);
    for (const d of [a, b]) {
      d.setEmotion("happy", 0.8);
      d.setSpeaking(true);
    }
    a.startSpeech("Bonjour ! [SIGH] Je suis *vraiment* contente de te voir.", 40);
    let spoke = false;
    for (let k = 0; k < 240; k++) {
      const oa = a.update(1 / 60);
      const ob = b.update(1 / 60);
      if (visemeSum(oa) > 0.3) spoke = true;
      expect(visemes(ob).size).toBe(0);
      expect(others(oa)).toEqual(others(ob));
    }
    expect(spoke).toBe(true);
  });

  it("parler fait parler le reste du visage", () => {
    // Sans setSpeaking, une réponse qui se dit suffit à la cadence des clignements et aux fossettes de la parole.
    const a = new FaceDriver(model(), seeded(4), mikaVisemes);
    const b = new FaceDriver(model(), seeded(4), mikaVisemes);
    a.startSpeech("Je te raconte tout ça demain, d'accord ? On verra bien ce que ça donne.", 40);
    let differs = false;
    for (let k = 0; k < 120; k++) {
      if (w(a.update(1 / 60), "ark:MouthDimpleLeft") !== w(b.update(1 / 60), "ark:MouthDimpleLeft")) differs = true;
    }
    expect(differs).toBe(true);
  });

  it("les jetons de prosodie se taisent, le Markdown ne se dit pas", () => {
    const d = new FaceDriver(model(false), seeded(1), mikaVisemes);
    d.startSpeech("[SIGH] *papa*", 60);
    // Le soupir : 600 ms bouche fermée.
    runFor(d, 0.55, 60, (out) => expect(visemes(out).size).toBe(0));
    let aa = 0;
    runFor(d, 0.6, 60, (out) => {
      aa = Math.max(aa, w(out, "vrc.v_aa"));
    });
    expect(aa).toBeGreaterThan(0.6);
  });

  /** Le modèle de test, avec des groupes d'émotion qui touchent aussi la bouche (comme ceux du modèle acheté). */
  function mouthModel(): Map<string, Expression> {
    const m = model(false);
    m.set("Shocked", expr("Shocked", [["g:Shocked", 1], ["MouthBigOpen", 1]]));
    m.set("Smile1", expr("Smile1", [["g:Smile1", 1], ["MouthSmile2", 1]]));
    return m;
  }

  function speakPeak(d: FaceDriver, text = "papa"): number {
    d.startSpeech(text, 60);
    let peak = 0;
    runFor(d, 0.4, 60, (out) => {
      peak = Math.max(peak, visemeSum(out));
    });
    return peak;
  }

  it("la bouche laisse la place à celle que l'émotion dessine déjà", () => {
    expect(speakPeak(new FaceDriver(mouthModel(), seeded(1), mikaVisemes))).toBeGreaterThan(0.8);

    // Une surprise grande ouverte : la parole n'a plus que son plancher.
    const shocked = new FaceDriver(mouthModel(), seeded(1), mikaVisemes);
    shocked.setEmotion("surprised", 1);
    runFor(shocked, 2);
    const peak = speakPeak(shocked);
    expect(peak <= MIN_VISEME_ALLOWANCE + 1e-4 && peak > 0.3, `${peak}`).toBe(true);

    // Un sourire n'ouvre pas la bouche : il ne coûte presque rien à la parole.
    const smiling = new FaceDriver(mouthModel(), seeded(1), mikaVisemes);
    smiling.setEmotion("happy", 1);
    runFor(smiling, 2);
    expect(speakPeak(smiling)).toBeGreaterThan(0.8);
  });

  it("elle articule à la mesure de ce qu'elle ressent", () => {
    // Des « é » (poids 0,8) : un « a » plein sature déjà la bouche et cacherait une articulation plus grande.
    function peakE(setup: (d: FaceDriver) => void): number {
      const d = new FaceDriver(model(false), seeded(1), mikaVisemes);
      setup(d);
      d.startSpeech("été, été", 60);
      let e = 0;
      runFor(d, 0.6, 60, (out) => {
        e = Math.max(e, w(out, "vrc.v_e"));
      });
      return e;
    }
    const neutral = peakE(() => {});
    const excited = peakE((d) => d.setEmotion("excited", 1));
    const bored = peakE((d) => d.setEmotion("bored", 1));
    const tired = peakE((d) => d.setEnergy(0.1));
    expect(excited, `${excited} / ${neutral}`).toBeGreaterThan(neutral * 1.08);
    expect(bored, `${bored} / ${neutral}`).toBeLessThan(neutral * 0.9);
    expect(tired, `${tired} / ${neutral}`).toBeLessThan(neutral * 0.85);
  });

  it("un modèle sans visèmes parle sur ses préréglages a, i, u, e, o", () => {
    const m = model(false);
    m.set("a", expr("A", [["あ", 0.829]], "a"));
    m.set("i", expr("I", [["い", 1]], "i"));
    m.set("u", expr("U", [["う", 1]], "u"));
    m.set("e", expr("E", [["え", 1]], "e"));
    m.set("o", expr("O", [["お", 1]], "o"));
    const d = new FaceDriver(m, seeded(1), new Set(["あ", "い", "う", "え", "お", "MouthSmile2"]));
    d.startSpeech("bonjour Mika", 60);
    const peak = new Map<string, number>();
    runFor(d, 0.8, 60, (out) => {
      expect(visemes(out).size).toBe(0);
      for (const k of ["あ", "い", "う", "お"]) peak.set(k, Math.max(peak.get(k) ?? 0, w(out, k)));
    });
    for (const k of ["あ", "い", "う", "お"]) expect(peak.get(k)!, `${k} = ${peak.get(k)}`).toBeGreaterThan(0.2);
  });

  it("recalée à chaque image sur l'affichage, puis tout affiché d'un coup : elle se tait proprement", () => {
    const text = "Bonjour ! Je suis contente de te voir, tu sais. Aujourd'hui j'ai beaucoup réfléchi.";
    const cps = 25;
    const d = new FaceDriver(model(false), seeded(1), mikaVisemes);
    d.startSpeech(text, 1000 / cps);
    let spoke = 0;
    for (let t = 0; t < 1.2; t += 1 / 60) {
      d.seekSpeech(Math.floor(t * cps));
      spoke = Math.max(spoke, visemeSum(d.update(1 / 60)));
    }
    expect(spoke).toBeGreaterThan(0.6);
    expect(d.isSpeechPlaying).toBe(true);
    // On touche la bulle : tout le texte est là.
    let previous = visemes(d.update(1 / 60));
    for (let k = 0; k < 40; k++) {
      d.seekSpeech(text.length);
      const now = visemes(d.update(1 / 60));
      for (const [m, v] of now) expect(v, `${m} remonte`).toBeLessThanOrEqual((previous.get(m) ?? 0) + 1e-6);
      previous = now;
    }
    expect(d.isSpeechPlaying).toBe(false);
    expect([...previous.values()].reduce((s, v) => s + v, 0)).toBeLessThan(0.01);
  });

  it("stopSpeech referme la bouche en douceur", () => {
    const d = new FaceDriver(model(false), seeded(1), mikaVisemes);
    d.startSpeech("aaaa", 60);
    const open = w(runFor(d, 0.1), "vrc.v_aa");
    expect(open).toBeGreaterThan(0.5);
    d.stopSpeech();
    const after = w(d.update(1 / 60), "vrc.v_aa");
    expect(after > open * 0.6 && after < open, `${open} → ${after}`).toBe(true);
    expect(visemes(runFor(d, 1)).size).toBe(0);
    expect(d.isSpeechPlaying).toBe(false);
    // Recaler une parole arrêtée ne fait rien.
    d.seekSpeech(2);
    expect(visemes(d.update(1 / 60)).size).toBe(0);
  });

  it("une cadence invalide retombe sur la cadence par défaut", () => {
    const d = new FaceDriver(model(false), seeded(1), mikaVisemes);
    d.startSpeech("papa", Number.NaN);
    expect(d.isSpeechPlaying).toBe(true);
    runFor(d, 0.2);
    expect(d.isSpeechPlaying).toBe(true); // 4 × 60 ms : pas fini en 200 ms
    runFor(d, 0.1);
    expect(d.isSpeechPlaying).toBe(false);
  });

  it("un pas invalide ne casse rien", () => {
    const d = driver(seeded(1), true);
    d.setEmotion("happy", 1);
    d.update(Number.NaN);
    d.update(-1);
    d.update(Number.POSITIVE_INFINITY);
    const out = runFor(d, 3);
    for (const [m, v] of out) expect(v > 0 && v <= 1, `${m} = ${v}`).toBe(true);
    expect(w(out, "g:Smile1")).toBeGreaterThan(0.9);
  });
});

describe("la bouche que l'émotion ouvre", () => {
  /** Le rire du modèle acheté (`LMAO`) : sa bouche de joie grande ouverte, ses coins relevés. */
  function laughModel(): Map<string, Expression> {
    const m = model(false);
    m.set("LMAO", expr("LMAO", [["g:LMAO", 1], ["MouthJoy6", 1], ["MouthUp", 0.88]]));
    m.set("Interesting", expr("Interesting", [["g:Interesting", 1], ["MouthOpen2", 0.69]]));
    return m;
  }
  const morphs = new Set(["MouthJoy6", "MouthUp", "MouthOpen2", CLOSED_SMILE]);

  it("un rire s'ouvre à son arrivée, puis se referme en sourire tant qu'elle se tait", () => {
    const d = new FaceDriver(laughModel(), seeded(1), morphs);
    d.setEmotion("amused", 1);
    const arrived = runFor(d, 1);
    expect(w(arrived, "MouthJoy6")).toBeGreaterThan(0.6);
    expect(w(arrived, CLOSED_SMILE)).toBe(0);
    const rest = runFor(d, OPEN_MOUTH_HOLD_S + 4);
    expect(w(rest, "MouthJoy6")).toBeLessThan(0.05);
    // le sourire reste : fermé, et le reste du visage du rire n'a pas bougé
    expect(w(rest, CLOSED_SMILE)).toBeGreaterThan(0.5);
    expect(w(rest, "MouthUp")).toBeGreaterThan(0.6);
    expect(w(rest, "g:LMAO")).toBeGreaterThan(0.75);
  });

  it("elle la garde ouverte tant qu'elle parle, et un instant après", () => {
    const d = new FaceDriver(laughModel(), seeded(1), morphs);
    d.setEmotion("amused", 1);
    d.setSpeaking(true);
    expect(w(runFor(d, 8), "MouthJoy6")).toBeGreaterThan(0.6);
    d.setSpeaking(false);
    expect(w(runFor(d, OPEN_MOUTH_HOLD_S - 0.5), "MouthJoy6")).toBeGreaterThan(0.6);
    expect(w(runFor(d, 4), "MouthJoy6")).toBeLessThan(0.1);
  });

  it("une émotion qui arrive, ou qui monte, se montre de nouveau bouche ouverte", () => {
    const d = new FaceDriver(laughModel(), seeded(1), morphs);
    d.setEmotion("amused", 0.6);
    runFor(d, 8);
    d.setEmotion("amused", 1);
    expect(w(runFor(d, 1), "MouthJoy6")).toBeGreaterThan(0.6);
    runFor(d, 8);
    // la curiosité ouvre la bouche sans sourire : refermée, elle ne sourit pas
    d.setEmotion("curious", 1);
    expect(w(runFor(d, 1), "MouthOpen2")).toBeGreaterThan(0.3);
    const rest = runFor(d, 8);
    expect(w(rest, "MouthOpen2")).toBeLessThan(0.03);
    expect(w(rest, CLOSED_SMILE)).toBeLessThan(0.03);
  });

  it("sans le sourire fermé sur le modèle, la bouche se referme sans rien écrire à sa place", () => {
    const d = new FaceDriver(laughModel(), seeded(1), new Set(["MouthJoy6", "MouthUp"]));
    d.setEmotion("amused", 1);
    const rest = runFor(d, 10);
    expect(w(rest, "MouthJoy6")).toBeLessThan(0.05);
    expect(rest.has(CLOSED_SMILE)).toBe(false);
  });
});

describe("la caresse (setTouch, ADR 0354)", () => {
  it("caressée, ses yeux se ferment en souriant, et son émotion lui cède une part du visage", () => {
    const d = driver();
    d.setEmotion("surprised", 0.9);
    const before = w(runFor(d, 3), "g:Shocked");
    d.setTouch(1, 1);
    const during = runFor(d, 1);
    expect(w(during, "g:Relaxy")).toBeCloseTo(1, 6);
    expect(w(during, "g:Shocked")).toBeLessThan(before * (1 - TOUCH_YIELD) * 1.1);
    expect(w(during, "g:Shocked")).toBeGreaterThan(0);
    // la main partie, son visage redevient celui de son émotion
    d.setTouch(0, 0);
    const after = runFor(d, 1);
    expect(w(after, "g:Relaxy")).toBe(0);
    expect(w(after, "g:Shocked")).toBeGreaterThan(before * 0.9);
  });

  it("les yeux que la caresse ferme ne clignent pas par-dessus", () => {
    const blinks = (touch: number): number => {
      const d = driver(seeded(5));
      d.setTouch(touch, 0);
      let max = 0;
      runFor(d, 30, 60, (out) => {
        max = Math.max(max, w(out, "blinkMorph"));
      });
      return max;
    };
    expect(blinks(0)).toBeGreaterThan(0.9);
    expect(blinks(1)).toBe(0);
  });

  it("ses joues rosissent, et la rougeur repart bien plus lentement que la main", () => {
    const d = driver();
    d.setTouch(1, 1);
    const during = w(runFor(d, 5, 30), "FaceRed");
    expect(during).toBeGreaterThan(TOUCH_BLUSH * 0.8);
    expect(during).toBeLessThanOrEqual(TOUCH_BLUSH + 1e-9);
    d.setTouch(0, 0);
    expect(w(runFor(d, 2, 30), "FaceRed")).toBeGreaterThan(during * 0.6);
    // une émotion qui fait rougir davantage garde sa rougeur
    const shy = driver();
    shy.setEmotion("embarrassed", 1);
    shy.setTouch(1, 1);
    expect(w(runFor(shy, 8, 30), "FaceRed")).toBeGreaterThan(0.8);
  });

  it("endormie, son visage n'en montre rien : ses yeux sont déjà clos", () => {
    const d = driver();
    d.setSleepPhase("deep_sleep");
    d.setTouch(1, 0);
    const out = runFor(d, 4);
    expect(w(out, "g:Relaxy")).toBe(0);
    expect(w(out, "blinkMorph")).toBeGreaterThan(0.95);
  });

  it("sur un modèle sans ce groupe, le préréglage relaxed ; sans lui non plus, rien", () => {
    const generic = new Map<string, Expression>([
      ["relaxed", expr("relaxed", [["m:relaxed", 1]], "relaxed")],
      ["blink", expr("blink", [["m:blink", 1]], "blink")],
    ]);
    const d = new FaceDriver(generic, seeded(1));
    d.setTouch(1, 0);
    expect(w(runFor(d, 1), "m:relaxed")).toBeCloseTo(0.9, 6);
    const bare = new FaceDriver(new Map(), seeded(1));
    bare.setTouch(1, 1);
    expect([...runFor(bare, 1).keys()].filter((m) => m !== "FaceRed")).toEqual([]);
  });

  it("une mesure invalide ne casse rien", () => {
    const d = driver();
    d.setTouch(Number.NaN, Number.NaN);
    expect(w(runFor(d, 1), "g:Relaxy")).toBe(0);
    d.setTouch(7, -3);
    expect(w(runFor(d, 1), "g:Relaxy")).toBeCloseTo(1, 6);
  });
});
