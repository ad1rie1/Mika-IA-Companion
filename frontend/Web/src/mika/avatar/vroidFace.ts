/**
 * Les préréglages VRoid animent tout le visage d'un coup. En particulier, Joy ferme les deux yeux et
 * ouvre grand la bouche. Pour tenir une humeur pendant la conversation, on sépare les trois régions.
 * Les coefficients portent sur l'intensité de l'émotion, avant le clignement et l'articulation.
 */
function expression(name: string, brows: number, eyes: number, mouth: number, opens = false) {
  // Fun a le sourire fermé et ne plisse que légèrement les paupières.
  const shape = name === "Joy" ? "Fun" : name;
  return {
    all: "Fcl_ALL_" + name, brow: "Fcl_BRW_" + name, eye: "Fcl_EYE_" + shape, lip: "Fcl_MTH_" + shape,
    brows, eyes, mouth, opens,
  };
}

const EXPRESSIONS = [
  expression("Joy", .55, .20, .65),
  expression("Fun", .55, .44, .42),
  expression("Angry", .78, .35, .50),
  expression("Sorrow", .78, .32, .36, true),
  expression("Surprised", .80, .48, .42, true),
];

const VOWELS = ["Fcl_MTH_A", "Fcl_MTH_I", "Fcl_MTH_U", "Fcl_MTH_E", "Fcl_MTH_O"];

/** Un autre modèle, ou une expression sans ses trois formes séparées, garde le préréglage de l'auteur. */
export function vroidFace(names?: ReadonlySet<string>) {
  const parts = EXPRESSIONS.filter(p => names?.has(p.all) && names.has(p.brow) && names.has(p.eye) && names.has(p.lip));
  if (!parts.length) return null;
  return (weights: Map<string, number>, open: number) => {
    let total = 0;
    for (const p of parts) total += weights.get(p.all) ?? 0;
    if (!total) return;
    // Deux humeurs peuvent se croiser. Le clignement et les voyelles ont priorité sur leur propre région.
    const scale = 1 / Math.max(1, total);
    const eyes = Math.max(0, 1 - (weights.get("Fcl_EYE_Close") ?? 0));
    let mouth = 1;
    for (const key of VOWELS) mouth -= weights.get(key) ?? 0;
    mouth = Math.max(0, mouth);
    for (const p of parts) {
      const w = (weights.get(p.all) ?? 0) * scale;
      if (!w) continue;
      weights.delete(p.all);
      weights.set(p.brow, (weights.get(p.brow) ?? 0) + w * p.brows);
      weights.set(p.eye, (weights.get(p.eye) ?? 0) + w * p.eyes * eyes);
      weights.set(p.lip, (weights.get(p.lip) ?? 0) + w * p.mouth * mouth * (p.opens ? open : 1));
    }
  };
}
