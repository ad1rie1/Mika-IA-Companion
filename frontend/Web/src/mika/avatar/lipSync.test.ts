import { describe, expect, it } from "vitest";
import type { Viseme } from "./frenchVisemes";
import {
  BREATH_MS,
  HOLD_CHARS,
  LAUGH_MS,
  LipSync,
  MIN_VISEME_ALLOWANCE,
  MOUTH_PRESETS,
  SIGH_MS,
  VRC_VISEME_MORPHS,
  articulationFor,
  mouthInvolvement,
  msPerCharForRate,
  speechPlan,
  type PlanSegment,
} from "./lipSync";
import { EMOTION_NAMES } from "./faceDriver";

/**
 * La bouche qui parle (jumeau de `LipSyncTest.kt`) : la cadence, le découpage de la prosodie, l'articulation, puis
 * un curseur d'affichage suivi à chaque image.
 *
 * Le modèle de Mika porte 13 visèmes : ni `vrc.v_sil` (l'absence des autres) ni `vrc.v_pp` (vide sur le modèle
 * d'origine). La fermeture des lèvres s'y lit donc comme les autres visèmes qui s'effacent vite.
 */

const STEP = 1 / 120;
const STEP_60 = 1 / 60;
const TEXTS = [
  "Bonjour ! Je suis contente de te voir, tu sais. Aujourd'hui j'ai beaucoup réfléchi à ce que tu m'as dit hier soir.",
  "Les oiseaux chantaient dans le jardin, et moi je regardais les nuages passer au-dessus des toits.",
  "Ils mangent des pommes et des poires depuis 2026, c'est fou non ? Eau, beaux, chevaux, travaux.",
  "Hmm... [SIGH] je ne sais pas trop. *Peut-être* qu'on pourrait essayer autre chose demain, qu'en penses-tu ?",
  "Taxi, examen, exprès, extraordinaire, explosion : beaucoup de x et de k à prononcer vite.",
];

const mika: ReadonlySet<string> = new Set(VRC_VISEME_MORPHS.filter((m) => m !== "vrc.v_pp"));

const speech = (text: string, start = 0): PlanSegment[] => [{ kind: "speech", text, start }];

function outputs(lip: LipSync, load = 0): Map<string, number> {
  const m = new Map<string, number>();
  lip.forEachOutput(load, (name, w) => m.set(name, w));
  return m;
}

const sum = (m: Map<string, number>): number => [...m.values()].reduce((a, b) => a + b, 0);

interface Sample {
  offset: number;
  viseme: Viseme;
  values: Map<string, number>;
  pp: number;
}

/** Joue `text` au pas de 1/120 s ; une image par pas, sorties et niveau de la fermeture. */
function play(lip: LipSync, text: string, msPerChar = 60, load = 0): Sample[] {
  lip.startFromPlan(speech(text), msPerChar);
  const samples: Sample[] = [];
  for (let k = 0; k < 400 && lip.isSpeaking; k++) {
    lip.update(STEP);
    samples.push({ offset: lip.currentCharOffset, viseme: lip.currentViseme, values: outputs(lip, load), pp: lip.levelOf("PP") });
  }
  return samples;
}

const peak = (samples: Sample[], name: string): number => Math.max(0, ...samples.map((s) => s.values.get(name) ?? 0));
const maxSum = (samples: Sample[]): number => Math.max(0, ...samples.map((s) => sum(s.values)));

describe("cadence et articulation", () => {
  it("la cadence suit le débit, bornée comme lui", () => {
    expect(msPerCharForRate(1)).toBe(60);
    expect(msPerCharForRate(2)).toBe(30);
    expect(msPerCharForRate(0.5)).toBe(120);
    expect(msPerCharForRate(10)).toBe(30);
    expect(msPerCharForRate(Number.NaN)).toBe(60);
    expect(msPerCharForRate(0)).toBe(60);
  });

  it("une voix excitée articule grand, une voix lasse entrouvre à peine les lèvres", () => {
    expect(articulationFor("neutral", 1)).toBeCloseTo(1, 6);
    expect(articulationFor("excited", 1)).toBeGreaterThan(1.1);
    expect(articulationFor("bored", 1)).toBeLessThan(0.85);
    expect(articulationFor("happy", 0.8, 1)).toBeLessThan(articulationFor("happy", 0.8));
    for (const e of EMOTION_NAMES) {
      for (const f of [0, 1]) {
        const a = articulationFor(e, 1, f);
        expect(a >= 0.6 && a <= 1.15, `${e}/${f} = ${a}`).toBe(true);
      }
    }
    expect(articulationFor("bogus", Number.NaN, Number.NaN)).toBeCloseTo(1, 6);
    expect(articulationFor("constructor", 1)).toBeCloseTo(1, 6);
  });
});

describe("prosodie", () => {
  it("les jetons de prosodie deviennent des silences, le texte garde sa position", () => {
    const text = "Hmm... [SIGH] bon écoute, [PAUSE:400] je crois que oui.";
    expect(speechPlan(text)).toEqual([
      { kind: "speech", text: "Hmm...", start: 0 },
      { kind: "silence", ms: SIGH_MS },
      { kind: "speech", text: "bon écoute,", start: text.indexOf("bon") },
      { kind: "silence", ms: 400 },
      { kind: "speech", text: "je crois que oui.", start: text.indexOf("je") },
    ]);
    expect(speechPlan("[PAUSE]")).toEqual([{ kind: "silence", ms: 500 }]);
    expect(speechPlan("[pause:10]")).toEqual([{ kind: "silence", ms: 50 }]);
    expect(speechPlan("[PAUSE:99999999999999999999]")).toEqual([{ kind: "silence", ms: 3000 }]);
    expect(speechPlan("[Laugh] [BREATH]")).toEqual([
      { kind: "silence", ms: LAUGH_MS },
      { kind: "silence", ms: BREATH_MS },
    ]);
    // Un crochet qui n'est pas un jeton se dit comme du texte (rien de magique).
    expect(speechPlan("[NOTE] oui")).toEqual([{ kind: "speech", text: "[NOTE] oui", start: 0 }]);
  });

  it("un silence de prosodie ferme la bouche pour sa durée exacte", () => {
    const lip = new LipSync(mika);
    lip.startFromPlan(speechPlan("ah [PAUSE:400] ah"), 60);
    let open = 0;
    for (let k = 0; k < 12; k++) {
      // 100 ms : le premier « ah »
      lip.update(STEP);
      open = Math.max(open, sum(outputs(lip)));
    }
    expect(open).toBeGreaterThan(0.5);
    let t = 0.1;
    let during = 1;
    while (t < 0.1 + 0.4) {
      lip.update(STEP);
      t += STEP;
      if (t > 0.3) during = Math.min(during, sum(outputs(lip))); // relâchée
      if (t > 0.3 && t < 0.45) expect(lip.currentCharOffset).toBe(-1);
    }
    expect(during, `fermée pendant la pause : ${during}`).toBeLessThan(0.05);
    let reopened = 0;
    for (let k = 0; k < 30; k++) {
      lip.update(STEP);
      reopened = Math.max(reopened, sum(outputs(lip)));
    }
    expect(reopened).toBeGreaterThan(0.5);
  });
});

describe("les trames gardent leur index", () => {
  it("l'estimation avance dans le texte, et une frontière de mot la recale", () => {
    const lip = new LipSync(mika);
    lip.startFromPlan(speech("bonjour tout le monde"), 60);
    expect(lip.currentCharOffset).toBe(0);
    // À 130 ms : passé la fermeture du « b », dans le « on » nasal — une trame pour le digramme, ancrée sur sa
    // première lettre.
    lip.update(0.13);
    expect(lip.currentCharOffset).toBe(1);
    expect(lip.currentViseme).toBe("oh");

    expect(lip.seekToChar(8)).toBe(true); // « tout »
    expect(lip.currentCharOffset).toBe(8);
    expect(lip.isSpeaking).toBe(true);
  });

  it("le recalage marche aussi en arrière", () => {
    const lip = new LipSync(mika);
    lip.startFromPlan(speech("bonjour tout le monde"), 60);
    lip.update(1);
    expect(lip.currentCharOffset).toBeGreaterThan(10);
    lip.seekToChar(3);
    expect(lip.currentCharOffset).toBe(3);
  });

  it("les silences n'ont pas d'index, et un recalage les enjambe", () => {
    const lip = new LipSync(mika);
    lip.startFromPlan(
      [
        { kind: "speech", text: "ok", start: 0 },
        { kind: "silence", ms: 600 },
        { kind: "speech", text: "oui", start: 9 },
      ],
      60,
    );
    expect(lip.seekToChar(9)).toBe(true);
    expect(lip.currentCharOffset).toBe(9);
  });

  it("des blancs repliés gardent les index d'ORIGINE", () => {
    const lip = new LipSync(mika);
    lip.startFromPlan(speech("a  b"), 60);
    lip.seekToChar(3);
    expect(lip.currentCharOffset).toBe(3);
    // Le double blanc est une trame courte, pas deux.
    lip.seekToChar(1);
    expect(lip.currentCharOffset).toBe(1);
    lip.update(0.035);
    expect(lip.currentCharOffset).toBe(3);
  });

  it("une frontière au-delà du dernier caractère voisé se pose sur la dernière trame voisée", () => {
    const lip = new LipSync(mika);
    lip.startFromPlan(speech("ok.", 4), 60);
    expect(lip.seekToChar(500)).toBe(true);
    expect(lip.currentCharOffset).toBe(6);
  });

  it("un plan fini trop tôt est ranimé par le recalage suivant", () => {
    const lip = new LipSync(mika);
    lip.startFromPlan(speech("salut"), 60);
    lip.update(5);
    expect(lip.isSpeaking).toBe(false);
    expect(lip.seekToChar(3)).toBe(true);
    expect(lip.isSpeaking).toBe(true);
    expect(lip.currentCharOffset).toBe(3);
  });

  it("un plan sans positions joue encore, et refuse poliment un recalage", () => {
    const lip = new LipSync(mika);
    lip.startTextDriven("bonjour", 420);
    expect(lip.isSpeaking).toBe(true);
    expect(lip.currentCharOffset).toBe(-1);
    expect(lip.seekToChar(2)).toBe(false);
    expect(lip.trackChar(2)).toBe(false);
    lip.stop();
    expect(lip.seekToChar(0)).toBe(false);
    expect(lip.trackChar(0)).toBe(false);
    // Un texte vide ne parle pas (et ne reste pas « en parole » pour toujours).
    lip.startFromPlan(speechPlan(""), 60);
    expect(lip.isSpeaking).toBe(false);
  });

  it("l'estimation dure le budget de caractères du texte", () => {
    const lip = new LipSync(mika);
    lip.startFromPlan(speech("bonjour tout le monde"), 60);
    lip.update(21 * 0.06 - 0.01);
    expect(lip.isSpeaking).toBe(true);
    lip.update(0.02);
    expect(lip.isSpeaking).toBe(false);
  });
});

describe("le rendu sur les visèmes", () => {
  it("elle écrit les morphoses vrc_v du modèle, et rien d'autre", () => {
    const lip = new LipSync(mika);
    expect(lip.outputMode).toBe("visemes");
    expect(new Set(lip.outputNames)).toEqual(mika);
    expect(peak(play(lip, "papa"), "vrc.v_aa")).toBeGreaterThan(0.6);
    // Sans liste de morphoses, les 14 visèmes sont supposés là.
    expect(new Set(new LipSync().outputNames)).toEqual(new Set(VRC_VISEME_MORPHS));
  });

  it("une bilabiale ferme vraiment la bouche entre deux voyelles", () => {
    const samples = play(new LipSync(mika), "papa");
    // Une fois la bouche ouverte par le premier « a », le second « p » doit se lire : fermeture tenue, la forme
    // ouverte effacée — sur ce modèle, toute la bouche revient au repos.
    const opened = samples.findIndex((s) => (s.values.get("vrc.v_aa") ?? 0) > 0.5);
    expect(opened).toBeGreaterThan(-1);
    expect(samples.slice(opened).some((s) => s.pp > 0.6 && sum(s.values) < 0.35)).toBe(true);
  });

  it("et la voyelle d'après s'ouvre franchement : la fermeture passe le relais, elle ne traîne pas", () => {
    const firstA = play(new LipSync(mika), "papa").filter((s) => s.offset === 1);
    expect(firstA.some((s) => (s.values.get("vrc.v_aa") ?? 0) > 0.72 && s.pp < 0.2)).toBe(true);
  });

  it("elle anticipe : les lèvres commencent à se fermer pour le « p » avant la fin du « a »", () => {
    const firstA = play(new LipSync(mika), "papa").filter((s) => s.offset === 1);
    expect(firstA.length).toBeGreaterThan(3);
    const lowest = Math.min(...firstA.map((s) => s.pp));
    expect(firstA[firstA.length - 1].pp).toBeGreaterThan(lowest + 0.1);
  });

  it("les visèmes ne dépassent jamais une bouche", () => {
    for (const s of play(new LipSync(mika), "oiseau, champagne, beaucoup !")) {
      expect(sum(s.values)).toBeLessThanOrEqual(1 + 1e-6);
    }
  });

  it("ce qu'une expression fait à la bouche : une ouverture compte plein, une forme à 40 %", () => {
    const inv = (...binds: [string, number][]): number => mouthInvolvement(binds.map(([name, weight]) => ({ name, weight })));
    expect(inv(["MouthOpen4", 1])).toBeCloseTo(1, 6);
    expect(inv(["jawOpen", 0.5])).toBeCloseTo(0.5, 6);
    expect(inv(["MouthSmile2", 1])).toBeCloseTo(0.4, 6);
    expect(inv(["あ", 0.829])).toBeCloseTo(0.829, 6);
    expect(inv(["MouthSmile2", 1], ["MouthBigOpen", 1])).toBeCloseTo(1, 6); // le plus fort lien compte
    expect(inv(["Blink", 1], ["EyeWideLeft", 1], ["FaceRed", 1])).toBe(0);
  });

  it("elle laisse la place à une émotion qui ouvre déjà la bouche", () => {
    const free = maxSum(play(new LipSync(mika), "papa"));
    const shocked = maxSum(play(new LipSync(mika), "papa", 60, 1));
    expect(free).toBeGreaterThan(0.8);
    // Une bouche grande ouverte laisse à la parole son plancher, pas plus.
    expect(shocked).toBeLessThanOrEqual(MIN_VISEME_ALLOWANCE + 1e-6);
    expect(shocked).toBeGreaterThan(0.3);
    // Un sourire n'est pas une ouverture : il coûte bien moins à la parole.
    expect(maxSum(play(new LipSync(mika), "papa", 60, 0.4))).toBeGreaterThan(0.8);
  });

  it("une articulation plus basse ouvre moins mais garde les fermetures", () => {
    const full = play(new LipSync(mika), "papa");
    const tiredLip = new LipSync(mika);
    tiredLip.setArticulation(0.6);
    const tired = play(tiredLip, "papa");
    expect(peak(tired, "vrc.v_aa")).toBeLessThan(peak(full, "vrc.v_aa") * 0.7);
    expect(Math.max(...tired.map((s) => s.pp))).toBeGreaterThan(Math.max(...full.map((s) => s.pp)) * 0.85);
    // N'importe quoi → articulation normale (deux décimales : la reprise part de la traîne du relâchement).
    tiredLip.setArticulation(Number.NaN);
    expect(Math.abs(peak(play(tiredLip, "papa"), "vrc.v_aa") - peak(full, "vrc.v_aa"))).toBeLessThan(0.01);
  });

  it("sans visèmes, elle se replie sur les cinq préréglages VRM", () => {
    const lip = new LipSync(new Set(["Blink", "MouthSmile2"]));
    expect(lip.outputMode).toBe("presets");
    expect(new Set(lip.outputNames)).toEqual(new Set(MOUTH_PRESETS));
    const samples = play(lip, "bonjour Mika");
    expect(peak(samples, "oh")).toBeGreaterThan(0.3); // « on »
    expect(peak(samples, "ou")).toBeGreaterThan(0.3); // « ou »
    expect(peak(samples, "ih")).toBeGreaterThan(0.3); // « i »
    expect(peak(samples, "aa")).toBeGreaterThan(0.3); // « a »
    // Puis la bouche revient au repos.
    lip.stop();
    for (let k = 0; k < 120; k++) lip.update(STEP);
    for (const [name, w] of outputs(lip)) expect(w, name).toBeLessThan(0.01);
  });

  it("un jeu de visèmes incomplet est complété par les préréglages, visème par visème", () => {
    const lip = new LipSync(new Set(["vrc.v_aa", "vrc.v_oh"]));
    expect(lip.outputMode).toBe("mixed");
    const samples = play(lip, "papa oui");
    expect(peak(samples, "vrc.v_aa")).toBeGreaterThan(0.6);
    expect(peak(samples, "aa")).toBeLessThan(0.35); // le « a » va au visème, seules les consonnes débordent ici
    expect(peak(samples, "ou")).toBeGreaterThan(0.3); // « ou » n'a pas de visème sur ce modèle
  });
});

describe("le suivi d'un affichage, image par image", () => {
  interface Reading {
    outputs: Map<string, number>[];
    ends: number;
    resyncs: number;
  }

  /** Lit `text` à `fps` images par seconde ; `cursor(lip, elapsedMs)` rend le curseur de l'image, ou null. */
  function read(
    text: string,
    msPerChar: number,
    fps = 60,
    cursor: ((lip: LipSync, elapsed: number) => number | null) | null = null,
    extraMs = 1500,
  ): Reading {
    const lip = new LipSync(mika);
    lip.startFromPlan(speechPlan(text), msPerChar);
    const dt = 1 / fps;
    const outs: Map<string, number>[] = [];
    let elapsed = 0;
    let ends = -1;
    const frames = Math.floor((text.length * msPerChar + extraMs) / (1000 / fps));
    for (let k = 0; k < frames; k++) {
      const c = cursor?.(lip, elapsed);
      if (c !== undefined && c !== null) lip.trackChar(c);
      lip.update(dt);
      elapsed += 1000 / fps;
      outs.push(outputs(lip));
      if (ends < 0 && !lip.isSpeaking) ends = elapsed;
    }
    return { outputs: outs, ends, resyncs: lip.resyncs };
  }

  /** Articulations visibles : combien de fois la forme dominante d'une bouche ouverte change. Un plan remis à zéro à
   * chaque image en ferait davantage (la même syllabe reprise), un plan qui saute moins (des syllabes avalées). */
  function articulations(outs: Map<string, number>[]): number {
    let count = 0;
    let last: string | null = null;
    for (const o of outs) {
      if (sum(o) < 0.15) continue;
      let dominant = "";
      let best = Number.NEGATIVE_INFINITY;
      for (const [name, v] of o) {
        if (v > best) {
          best = v;
          dominant = name;
        }
      }
      if (dominant !== last) count++;
      last = dominant;
    }
    return count;
  }

  it("recaler chaque image là où le plan serait de toute façon donne exactement la même lecture", () => {
    for (const text of TEXTS) {
      const free = new LipSync(mika);
      const tracked = new LipSync(mika);
      free.startFromPlan(speechPlan(text), 40);
      tracked.startFromPlan(speechPlan(text), 40);
      let k = 0;
      while (free.isSpeaking) {
        // Le curseur de cette image : le caractère que le plan libre articule (hors silences de prosodie).
        const c = free.currentCharOffset;
        if (c >= 0) expect(tracked.trackChar(c)).toBe(true);
        free.update(STEP_60);
        tracked.update(STEP_60);
        const a = outputs(free);
        const b = outputs(tracked);
        for (const [name, v] of a) expect(b.get(name), `${text}, image ${k}, ${name}`).toBe(v);
        expect(tracked.levelOf("PP")).toBe(free.levelOf("PP"));
        expect(tracked.currentCharOffset).toBe(free.currentCharOffset);
        k++;
      }
      expect(tracked.isSpeaking).toBe(false);
      expect(tracked.resyncs).toBe(0);
    }
  });

  it("un curseur d'affichage régulier (temps × cadence), de 0 à 2 caractères par image, se lit sans heurt", () => {
    const paces: [number, number][] = [
      [15, 60],
      [25, 60],
      [40, 60],
      [40, 30],
      [40, 20],
    ];
    for (const text of TEXTS) {
      for (const [cps, fps] of paces) {
        const ms = 1000 / cps;
        const free = read(text, ms, fps);
        const tracked = read(text, ms, fps, (_, elapsed) => Math.floor(elapsed / ms));
        const label = `${cps} car/s à ${fps} i/s : ${text}`;
        // Ni saut, ni attente, ni silence forcé : la lecture suit le texte d'elle-même.
        expect(tracked.resyncs, label).toBe(0);
        // Ni hoquet ni syllabe avalée : autant d'articulations que la lecture libre. Un nombre fait exception dans un
        // sens : l'affichage montre « 2026 » en quatre caractères quand la bouche doit dire « deux mille vingt-six » —
        // elle se presse pour ne pas perdre le texte, et quelques formes brèves y passent.
        const shapesFree = articulations(free.outputs);
        const shapesTracked = articulations(tracked.outputs);
        const margin = 2 + Math.floor(shapesFree / 10);
        expect(shapesTracked, `${label} : ${shapesTracked} formes pour ${shapesFree}`).toBeLessThanOrEqual(
          shapesFree + margin,
        );
        if (!/[0-9]/.test(text)) {
          expect(shapesTracked, `${label} : ${shapesTracked} formes pour ${shapesFree}`).toBeGreaterThanOrEqual(
            shapesFree - margin,
          );
        }
        // La même bouche, au glissement près : le plan libre s'écarte du texte de quelques caractères, le suivi l'y
        // ramène — c'est ce décalage, et lui seul, qui les distingue.
        let diff = 0;
        let n = 0;
        free.outputs.forEach((o, k) => {
          for (const [name, v] of o) {
            diff += Math.abs(v - (tracked.outputs[k].get(name) ?? 0));
            n++;
          }
        });
        expect(diff / n, `${label} : écart moyen`).toBeLessThan(0.08);
        // Et elle finit avec le texte (à quelques caractères près), même quand le plan libre s'en écartait.
        const textEnd = text.length * ms;
        expect(Math.abs(tracked.ends - textEnd), `${label} : fin ${tracked.ends} pour ${textEnd}`).toBeLessThanOrEqual(
          6 * ms + 1000 / fps,
        );
      }
    }
  });

  it("un curseur qui va deux fois plus vite que le plan est rattrapé sans saut", () => {
    const text = TEXTS[0];
    const ms = 60;
    // Le plan croit à 60 ms par caractère, le texte s'affiche à 30.
    const r = read(text, ms, 60, (_, elapsed) => Math.floor(elapsed / (ms / 2)));
    expect(r.resyncs).toBe(0);
    const textEnd = (text.length * ms) / 2;
    expect(r.ends, `fin ${r.ends} pour ${textEnd}`).toBeLessThan(textEnd + 12 * ms);
    const shapesFree = articulations(read(text, ms).outputs);
    const shapes = articulations(r.outputs);
    expect(Math.abs(shapes - shapesFree), `${shapes} formes pour ${shapesFree}`).toBeLessThanOrEqual(
      2 + Math.floor(shapesFree / 10),
    );
  });

  it("tout afficher d'un coup referme la bouche proprement", () => {
    const text = TEXTS[0];
    const ms = 40;
    const lip = new LipSync(mika);
    lip.startFromPlan(speechPlan(text), ms);
    let elapsed = 0;
    // Un peu plus d'une seconde de lecture suivie, puis la bulle est touchée : le curseur passe à la fin.
    let opened = 0;
    while (elapsed < 1100 || sum(outputs(lip)) < 0.3) {
      lip.trackChar(Math.floor(elapsed / ms));
      lip.update(STEP_60);
      elapsed += 1000 / 60;
      opened = sum(outputs(lip));
    }
    expect(opened).toBeGreaterThanOrEqual(0.3);
    let previous = outputs(lip);
    for (let t = 0; t < 0.6; t += 1 / 60) {
      lip.trackChar(text.length);
      lip.update(STEP_60);
      expect(lip.isSpeaking).toBe(false);
      const now = outputs(lip);
      // Aucune forme nouvelle, aucune qui remonte : la bouche ne fait que se détendre.
      for (const [name, v] of now) expect(v, `${name} remonte`).toBeLessThanOrEqual((previous.get(name) ?? 0) + 1e-6);
      previous = now;
    }
    expect(sum(previous)).toBeLessThan(0.01);
    expect(lip.resyncs).toBe(1);
  });

  it("un saut en avant au milieu du texte y emmène la bouche", () => {
    const text = TEXTS[0];
    const lip = new LipSync(mika);
    lip.startFromPlan(speechPlan(text), 40);
    for (let k = 0; k < 10; k++) {
      lip.trackChar(Math.floor(k / 2));
      lip.update(STEP_60);
    }
    const target = text.indexOf("beaucoup");
    lip.trackChar(target);
    expect(lip.currentCharOffset).toBe(target);
    expect(lip.resyncs).toBe(1);
    expect(lip.isSpeaking).toBe(true);
  });

  it("un curseur qui revient en arrière ranime un plan fini", () => {
    const text = TEXTS[0];
    const lip = new LipSync(mika);
    lip.startFromPlan(speechPlan(text), 40);
    lip.update(30);
    expect(lip.isSpeaking).toBe(false);
    lip.trackChar(text.length); // tout est affiché : rien à faire
    expect(lip.isSpeaking).toBe(false);
    lip.trackChar(2);
    expect(lip.isSpeaking).toBe(true);
    expect(lip.currentCharOffset).toBe(1); // « Bonjour » : le « n » muet appartient au « on », ancré sur le « o »
  });

  it("un texte qui cale : la bouche l'attend fermée, puis reprend où elle en était", () => {
    const text = TEXTS[0];
    const ms = 40;
    const lip = new LipSync(mika);
    lip.startFromPlan(speechPlan(text), ms);
    // Le texte s'affiche normalement 0,5 s, puis cale 1,5 s sur le même caractère.
    let elapsed = 0;
    while (elapsed < 500) {
      lip.trackChar(Math.floor(elapsed / ms));
      lip.update(STEP_60);
      elapsed += 1000 / 60;
    }
    const stalledAt = Math.floor(elapsed / ms);
    let lastOffset = -1;
    for (let t = 0; t < 1500; t += 1000 / 60) {
      lip.trackChar(stalledAt);
      lip.update(STEP_60);
      lastOffset = Math.max(lastOffset, lip.currentCharOffset);
    }
    // Elle n'a pas filé seule jusqu'à la fin de la phrase, ni bégayé en arrière : elle attend, bouche détendue.
    expect(lastOffset - stalledAt, `devance de ${lastOffset - stalledAt}`).toBeLessThanOrEqual(HOLD_CHARS + 6);
    expect(sum(outputs(lip))).toBeLessThan(0.02);
    expect(lip.isSpeaking).toBe(true);
    expect(lip.resyncs).toBe(1);
    const waitingAt = lip.currentCharOffset;
    // Le texte repart : elle reprend, sans revenir en arrière.
    let reopened = 0;
    while (elapsed < 2500) {
      lip.trackChar(stalledAt + Math.floor((elapsed - 500) / ms));
      lip.update(STEP_60);
      elapsed += 1000 / 60;
      expect(lip.currentCharOffset < 0 || lip.currentCharOffset >= waitingAt).toBe(true);
      reopened = Math.max(reopened, sum(outputs(lip)));
    }
    expect(reopened).toBeGreaterThan(0.5);
    expect(lip.resyncs).toBe(1);
  });

  it("stop : la bouche se referme en douceur, pas d'un coup", () => {
    const lip = new LipSync(mika);
    lip.startFromPlan(speech("aaaa"), 60);
    for (let k = 0; k < 12; k++) lip.update(STEP);
    const open = outputs(lip).get("vrc.v_aa")!;
    expect(open).toBeGreaterThan(0.5);
    lip.stop();
    lip.update(1 / 60);
    const after = outputs(lip).get("vrc.v_aa")!;
    expect(after > open * 0.6 && after < open, `${open} → ${after}`).toBe(true);
    for (let k = 0; k < 60; k++) lip.update(1 / 60);
    expect(outputs(lip).get("vrc.v_aa")!).toBeLessThan(0.01);
  });
});
