/// <reference types="node" />
// Les types de Node pour ce seul fichier de tests : le projet ne les charge pas (`types` du tsconfig), et ce test lit
// les modèles du dépôt sur le disque.
import { closeSync, existsSync, openSync, readSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { EMOTION_NAMES, EMOTION_RECIPES, FaceDriver, PHYSIOLOGY_MORPHS, SYMBOL_MORPHS, isGazeMorph } from "./faceDriver";
import { glbJson, readVrmFace, type VrmFace } from "./vrmDocument";

/** Le visage déclaré par un VRM : le JSON d'un VRM 0.x et d'un VRM 1.0, puis les deux modèles du dépôt. */

const MODELS = "../../../../Assets/models/";
const LIBRE = fileURLToPath(new URL(`${MODELS}mika-libre.vrm`, import.meta.url));
const PURCHASED = fileURLToPath(new URL(`${MODELS}default.vrm`, import.meta.url));

/** L'en-tête et le bloc JSON d'un GLB, sans lire le reste (le modèle acheté pèse 100 Mo). */
function readGlbHead(path: string): Uint8Array {
  const fd = openSync(path, "r");
  try {
    const head = new Uint8Array(20);
    readSync(fd, head, 0, 20, 0);
    const length = new DataView(head.buffer).getUint32(12, true);
    const out = new Uint8Array(20 + length);
    let read = 0;
    while (read < out.length) {
      const n = readSync(fd, out, read, out.length - read, read);
      if (n <= 0) break;
      read += n;
    }
    return out;
  } finally {
    closeSync(fd);
  }
}

/** Un GLB minimal : l'en-tête, le bloc JSON (complété d'espaces à 4 octets), et un bloc binaire vide. */
function glb(json: unknown): Uint8Array {
  let text = JSON.stringify(json);
  while (text.length % 4 !== 0) text += " ";
  const body = new TextEncoder().encode(text);
  const out = new Uint8Array(20 + body.length + 8);
  const view = new DataView(out.buffer);
  view.setUint32(0, 0x46546c67, true);
  view.setUint32(4, 2, true);
  view.setUint32(8, out.length, true);
  view.setUint32(12, body.length, true);
  view.setUint32(16, 0x4e4f534a, true);
  out.set(body, 20);
  view.setUint32(20 + body.length, 0, true);
  view.setUint32(24 + body.length, 0x004e4942, true);
  return out;
}

const VRM0 = {
  meshes: [
    { extras: { targetNames: ["Smile", "BrowDown", "EyeBlink"] }, primitives: [{}] },
    { primitives: [{ extras: { targetNames: ["vrc.v_aa", "Tear"] } }] },
  ],
  extensions: {
    VRM: {
      blendShapeMaster: {
        blendShapeGroups: [
          { name: "Joy", presetName: "joy", binds: [{ mesh: 0, index: 0, weight: 50 }] },
          { name: "Blink", presetName: "blink", binds: [{ mesh: 0, index: 2, weight: 100 }], isBinary: true },
          { name: "Blink", presetName: "unknown", binds: [{ mesh: 0, index: 1 }, { mesh: 0, index: 2, weight: 100 }] },
          { name: "Sad1", presetName: "unknown", binds: [{ morphName: "Tear", weight: 25 }, { mesh: 1, index: 0 }] },
          { name: "Broken", presetName: "", binds: [{ mesh: 7, index: 0 }, { mesh: 1, index: 9 }, {}] },
        ],
      },
    },
  },
};

const VRM1 = {
  nodes: [{ name: "Root", children: [1] }, { name: "Face", mesh: 0 }, { name: "Body", mesh: 1 }],
  meshes: [{ extras: { targetNames: ["Fcl_ALL_Joy", "Fcl_MTH_A", "Fcl_EYE_Close"] }, primitives: [{}] }, { primitives: [{}] }],
  extensions: {
    VRMC_vrm: {
      expressions: {
        preset: {
          happy: { morphTargetBinds: [{ node: 1, index: 0, weight: 0.8 }] },
          aa: { morphTargetBinds: [{ node: 1, index: 1, weight: 1 }] },
          blink: { morphTargetBinds: [{ node: 1, index: 2, weight: 1 }], isBinary: true },
        },
        custom: {
          Wink: { morphTargetBinds: [{ node: 1, index: 2, weight: 0.5 }, { node: 2, index: 0, weight: 1 }] },
          happy: { morphTargetBinds: [{ node: 1, index: 1, weight: 1 }] },
        },
      },
    },
  },
};

describe("le JSON d'un GLB", () => {
  it("se lit du premier bloc, même quand le fichier s'arrête juste après", () => {
    const bytes = glb(VRM1);
    expect(glbJson(bytes)).toEqual(VRM1);
    expect(glbJson(new Uint8Array(bytes).buffer)).toEqual(VRM1);
    const length = new DataView(bytes.buffer).getUint32(12, true);
    expect(glbJson(bytes.subarray(0, 20 + length))).toEqual(VRM1);
  });

  it("un fichier qui n'est pas un GLB est refusé", () => {
    expect(() => glbJson(new TextEncoder().encode('{"asset":{}}'))).toThrow();
    expect(() => glbJson(glb(VRM1).subarray(0, 30))).toThrow();
  });
});

describe("le visage d'un VRM 0.x", () => {
  const face = readVrmFace(VRM0)!;

  it("range un préréglage sous son préréglage, un groupe maison sous son nom", () => {
    expect(face.version).toBe("0");
    expect([...face.expressions.keys()]).toEqual(["joy", "blink", "Blink", "Sad1", "Broken"]);
    // Les deux « Blink » : le préréglage (les paupières seules) et le groupe maison qui baisse aussi les sourcils.
    expect(face.expressions.get("blink")!.binds).toEqual([{ name: "EyeBlink", weight: 1 }]);
    expect(face.expressions.get("blink")!.binary).toBe(true);
    expect(face.expressions.get("Blink")!.binds.map((b) => b.name)).toEqual(["BrowDown", "EyeBlink"]);
    expect(face.expressions.get("Blink")!.preset).toBe("unknown");
  });

  it("lit les poids de 0 à 100, les liens par nom ou par maillage et indice, et écarte ce qui ne se résout pas", () => {
    expect(face.expressions.get("joy")!.binds).toEqual([{ name: "Smile", weight: 0.5 }]);
    expect(face.expressions.get("Blink")!.binds[0].weight).toBe(1); // sans poids : 100
    expect(face.expressions.get("Sad1")!.binds).toEqual([
      { name: "Tear", weight: 0.25 },
      { name: "vrc.v_aa", weight: 1 },
    ]);
    expect(face.expressions.get("Broken")!.binds).toEqual([]);
  });

  it("prend les noms de morphoses du maillage, ou de sa première primitive", () => {
    expect(face.morphNames).toEqual(new Set(["Smile", "BrowDown", "EyeBlink", "vrc.v_aa", "Tear"]));
  });
});

describe("le visage d'un VRM 1.0", () => {
  const face = readVrmFace(VRM1)!;

  it("lit les préréglages sous leur nom et les groupes maison sous le leur", () => {
    expect(face.version).toBe("1");
    expect([...face.expressions.keys()]).toEqual(["happy", "aa", "blink", "Wink"]);
    expect(face.expressions.get("happy")).toEqual({
      name: "happy",
      preset: "happy",
      binds: [{ name: "Fcl_ALL_Joy", weight: 0.8 }],
      binary: false,
    });
    expect(face.expressions.get("Wink")!.preset).toBe("");
    expect(face.expressions.get("blink")!.binary).toBe(true);
  });

  it("un lien vise un nœud, dont le maillage porte la morphose ; un nœud sans morphose ne donne rien", () => {
    expect(face.expressions.get("aa")!.binds).toEqual([{ name: "Fcl_MTH_A", weight: 1 }]);
    expect(face.expressions.get("Wink")!.binds).toEqual([{ name: "Fcl_EYE_Close", weight: 0.5 }]);
  });

  it("un groupe maison ne remplace pas le préréglage du même nom", () => {
    expect(face.expressions.get("happy")!.binds[0].name).toBe("Fcl_ALL_Joy");
  });
});

describe("ce qui n'est pas un VRM", () => {
  it("rend null", () => {
    expect(readVrmFace(null)).toBeNull();
    expect(readVrmFace("glTF")).toBeNull();
    expect(readVrmFace({ asset: { version: "2.0" } })).toBeNull();
    expect(readVrmFace({ extensions: { KHR_materials_unlit: {} } })).toBeNull();
  });
});

/** Fait tourner le pilote `steps` images de `dt`, sans parole ; rend la dernière. */
function settle(d: FaceDriver, steps: number, dt: number): Map<string, number> {
  let out = new Map<string, number>();
  for (let k = 0; k < steps; k++) out = d.update(dt);
  return out;
}

describe("le modèle libre du dépôt (VRM 1.0)", () => {
  const face: VrmFace = readVrmFace(glbJson(readGlbHead(LIBRE)))!;

  it("porte les préréglages du visage", () => {
    expect(face.version).toBe("1");
    for (const p of ["happy", "angry", "sad", "relaxed", "surprised", "neutral", "aa", "ih", "ou", "ee", "oh", "blink"]) {
      const e = face.expressions.get(p);
      expect(e, p).toBeDefined();
      expect(e!.preset, p).toBe(p);
      expect(e!.binds.length, p).toBeGreaterThan(0);
      for (const b of e!.binds) expect(face.morphNames.has(b.name), `${p} → ${b.name}`).toBe(true);
    }
    expect(face.expressions.get("happy")!.binds).toEqual([{ name: "Fcl_ALL_Joy", weight: 1 }]);
    expect(face.expressions.get("aa")!.binds).toEqual([{ name: "Fcl_MTH_A", weight: 1 }]);
  });

  it("chacune des 28 émotions non neutres y dessine quelque chose, sur ses préréglages", () => {
    for (const emotion of EMOTION_NAMES) {
      // Le hasard repousse le premier clignement au-delà de la mesure : seule l'émotion écrit.
      const d = new FaceDriver(face.expressions, () => 0.99, face.morphNames);
      d.setEmotion(emotion, 1);
      const out = settle(d, 10, 0.1);
      const strongest = Math.max(0, ...out.values());
      if (emotion === "neutral") expect(strongest).toBe(0);
      else {
        expect(d.recipeSource(emotion), emotion).toBe("presets");
        expect(strongest, emotion).toBeGreaterThan(0.05);
      }
      for (const name of out.keys()) expect(face.morphNames.has(name), `${emotion} → ${name}`).toBe(true);
    }
  });

  it("contente, elle garde le regard ouvert et un sourire fermé, même à pleine intensité", () => {
    const d = new FaceDriver(face.expressions, () => .99, face.morphNames);
    d.setEmotion("happy", 1);
    for (const out of [settle(d, 60, 1 / 60), settle(d, 540, 1 / 60)]) {
      expect(out.has("Fcl_ALL_Joy")).toBe(false);
      expect(out.has("Fcl_EYE_Joy")).toBe(false);
      expect(out.has("Fcl_MTH_Joy")).toBe(false);
      expect(out.get("Fcl_EYE_Fun")).toBeLessThanOrEqual(.2);
      expect(out.get("Fcl_MTH_Fun")).toBeGreaterThan(.5);
    }
  });

  it("pendant un sourire, le clignement et les voyelles prennent chacun la place nécessaire", () => {
    const d = new FaceDriver(face.expressions, () => .5, face.morphNames);
    d.setEmotion("love", 1);
    settle(d, 60, 1 / 60);
    d.startSpeech("Ah oui ! Bonjour, je suis Mika.", 75);
    let spoken = 0, closed = 0;
    for (let k = 0; k < 360; k++) {
      const out = d.update(1 / 60);
      const blink = out.get("Fcl_EYE_Close") ?? 0;
      const vowels = [..."AIUEO"].reduce((s, v) => s + (out.get("Fcl_MTH_" + v) ?? 0), 0);
      expect(blink + (out.get("Fcl_EYE_Fun") ?? 0)).toBeLessThanOrEqual(1.00001);
      expect(vowels + (out.get("Fcl_MTH_Fun") ?? 0)).toBeLessThanOrEqual(1.00001);
      spoken = Math.max(spoken, vowels);
      closed = Math.max(closed, blink);
    }
    expect(spoken).toBeGreaterThan(.3);
    expect(closed).toBeGreaterThan(.9);
    expect(d.update(1 / 60).get("Fcl_MTH_Fun")).toBeGreaterThan(.4);
  });

  it("la bouche se referme après la surprise et le sommeil a priorité sur les paupières", () => {
    const d = new FaceDriver(face.expressions, () => .99, face.morphNames);
    d.setEmotion("surprised", 1);
    expect(settle(d, 60, 1 / 60).get("Fcl_MTH_Surprised")).toBeGreaterThan(.25);
    d.setSleepPhase("deep_sleep");
    const asleep = settle(d, 540, 1 / 60);
    expect(asleep.get("Fcl_EYE_Close")).toBe(1);
    expect(asleep.has("Fcl_EYE_Surprised")).toBe(false);
    expect(asleep.get("Fcl_MTH_Surprised") ?? 0).toBeLessThan(.001);
  });

  it("garde le préréglage d'origine si le modèle ne sait pas séparer bouche et yeux", () => {
    const partial = new Set(face.morphNames);
    partial.delete("Fcl_MTH_Fun");
    const d = new FaceDriver(face.expressions, () => .99, partial);
    d.setEmotion("happy", 1);
    expect(settle(d, 60, 1 / 60).get("Fcl_ALL_Joy")).toBeGreaterThan(.9);
  });

  it("elle y parle sur les préréglages de la bouche, et y cligne", () => {
    const d = new FaceDriver(face.expressions, () => 0.5, face.morphNames);
    d.startSpeech("Bonjour, je suis Mika.", 60);
    let mouth = 0;
    let blink = 0;
    for (let k = 0; k < 360; k++) {
      const out = d.update(1 / 60);
      for (const m of ["Fcl_MTH_A", "Fcl_MTH_I", "Fcl_MTH_U", "Fcl_MTH_E", "Fcl_MTH_O"]) mouth = Math.max(mouth, out.get(m) ?? 0);
      blink = Math.max(blink, out.get("Fcl_EYE_Close") ?? 0);
      for (const name of out.keys()) expect(name.startsWith("vrc.v_"), name).toBe(false);
    }
    expect(mouth).toBeGreaterThan(0.3);
    expect(blink).toBeGreaterThan(0.9);
  });
});

describe.skipIf(!existsSync(PURCHASED))("le modèle acheté (VRM 0.x, non versionné)", () => {
  const face = existsSync(PURCHASED) ? readVrmFace(glbJson(readGlbHead(PURCHASED))) : null;

  it("chaque recette se résout entière sur ses propres groupes", () => {
    expect(face?.version).toBe("0");
    const d = new FaceDriver(face!.expressions, () => 0.5, face!.morphNames);
    for (const emotion of EMOTION_NAMES) {
      if (Object.keys(EMOTION_RECIPES[emotion]).length === 0) continue;
      expect(d.recipeSource(emotion), emotion).toBe("model");
    }
  });

  it("aucune émotion n'y écrit un symbole ni le regard : seule la physiologie écrit rougeur et larmes", () => {
    const physiology = new Set(PHYSIOLOGY_MORPHS);
    // Sans les morphoses de la physiologie, tout symbole viendrait d'un groupe mal nettoyé.
    const groupsOnly = new Set([...face!.morphNames].filter((m) => !physiology.has(m)));
    for (const emotion of EMOTION_NAMES) {
      for (const morphNames of [groupsOnly, face!.morphNames]) {
        const d = new FaceDriver(face!.expressions, () => 0.99, morphNames);
        d.setEmotion(emotion, 1);
        for (let k = 0; k < 40; k++) {
          for (const name of d.update(0.1).keys()) {
            expect(isGazeMorph(name), `${emotion} → ${name}`).toBe(false);
            if (SYMBOL_MORPHS.has(name)) expect(physiology.has(name) && morphNames === face!.morphNames, `${emotion} → ${name}`).toBe(true);
          }
        }
      }
    }
  });
});
