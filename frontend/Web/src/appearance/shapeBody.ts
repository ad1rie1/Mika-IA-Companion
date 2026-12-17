import { MathUtils, Vector3 } from "three";
import { ZONES, type ProfilMika } from "./profile";

const { lerp, smoothstep } = MathUtils;

/** Une influence douce au raccord de deux zones. Les distances sont en mètres, en pose de repos. */
export function band(x: number, a: number, b: number, c: number, d: number): number {
  return smoothstep(x, a, b) * (1 - smoothstep(x, c, d));
}

/**
 * Port de la forme habillée de l'atelier. On déplace les points avant le skinning, avec les mêmes
 * influences sur les différentes pièces du vêtement. En glTF, la gauche de Mika se trouve à +X.
 * Les mesures correspondent à la pose en T de mika-libre.vrm, pas à un squelette VRM quelconque.
 */
export function bodyShape({ tissus, ecartPoitrine, liberte, aspect }: ProfilMika) {
  const scale = new Float64Array(tissus.length);
  for (const [, left, right, fat, muscle] of ZONES) {
    for (const index of right ? [left, right] : [left]) {
      const t = tissus[index];
      // Approximation au repos du banc de contacts. Un tissu souple s'étale un peu sous son poids.
      // Le réglage initial conserve la section et la tension des vêtements de l'atelier.
      const spread = .022 * (t.souplesse - .62) * t.facteurMasse * (.7 + t.graisse);
      scale[index] = Math.sqrt(t.volume) - 1 + spread + .042 * (t.graisse - fat) - .025 * (t.muscle - muscle);
    }
  }
  const hips = .72 * scale[1] + .10 * (scale[95] + scale[105]);
  const belt = .47 * scale[1] + .26 * scale[2] + .11 * (scale[95] + scale[105]);
  const fat = tissus[2].graisse - .43;
  const stomach = ((fat > 0 ? .070 : .024) * fat - .014 * (tissus[2].muscle - .39)) * (1 + .55 * scale[2]);

  // Équilibre statique du tissu et de la tenue, sous la gravité. La course est limitée à 32 mm.
  function drop(i: number): number {
    const t = tissus[i];
    const density = 1 + .09 * (t.muscle - .16) - .10 * (t.graisse - .69);
    const mass = .42 * t.volume * density * t.facteurMasse * aspect.taille ** 3;
    const d = 9.81 * mass / ((194 + 260 * t.muscle) * (1 + 1.35 * (1 - liberte)));
    return d / Math.hypot(1, d / .032);
  }
  const dropLeft = drop(5), dropRight = drop(7);

  return (point: Vector3, skirt: boolean): void => {
    const { x, y, z } = point;
    const ax = Math.abs(x), left = x >= 0;
    if (y < .924) {
      const leg = left ? 95 : 105;
      const dx = x - Math.sign(x) * .07784;
      const dz = z - .00496;
      const ankle = smoothstep(y, .12, .31);
      const knee = smoothstep(y, .435, .637);
      const hip = smoothstep(y, .70, .924);
      const radius = Math.max(.001, Math.hypot(dx, dz));
      const delta = (scale[leg + 7] * ankle * (1 - knee) * Math.max(0, 1 - .017 / radius)
        + scale[leg] * knee * (1 - hip) * Math.max(0, 1 - .022 / radius)) * lerp(1, smoothstep(ax, 0, .034), hip);
      if (skirt) {
        // À la différence des jambes, la jupe traverse l'axe du corps sans couture médiane.
        const expansion = lerp(scale[105], scale[95], smoothstep(x, -.07, .07));
        const ease = (1 - hip) * (.44 * Math.max(0, expansion) + .16 * hips);
        point.x += x * ease;
        point.z += dz * ease;
      } else {
        const foot = scale[leg + 8] * (1 - smoothstep(y, .08, .20));
        point.x += dx * (delta + .7 * foot);
        point.z += dz * (delta + .38 * foot);
        point.y += y * .32 * foot;
      }
      if (y <= .70) return;
    }
    if (ax > .145 && y > 1.205) {
      const arm = left ? 58 : 77;
      const dy = y - 1.3116, dz = z + .0007;
      const distance = Math.max(.001, Math.hypot(dy, dz));
      const elbow = smoothstep(ax, .235, .421), wrist = smoothstep(ax, .48, .57);
      const delta = scale[arm] * smoothstep(ax, .145, .216) * (1 - elbow) * Math.max(0, 1 - .015 / distance)
        + scale[arm + 1] * elbow * (1 - wrist) * Math.max(0, 1 - .014 / distance)
        + scale[arm + 2] * wrist * .5;
      point.y += dy * delta;
      point.z += dz * delta;
      return;
    }
    if (y < 1.17) {
      const waist = smoothstep(y, .94, 1.076);
      const expansion = lerp(lerp(hips, belt, smoothstep(y, .85, .97)), .85 * scale[2], waist)
        * band(y, .70, .924, 1.05, 1.17);
      point.x += x * expansion;
      point.z += (z - .014) * lerp(.82, 1, waist) * expansion;
      if (z < -.005) {
        const rear = band(y, .71, .834, .848, .946) * smoothstep(-z, .005, .068);
        const side = (.71 + .29 * smoothstep(ax, 0, .058)) * (1 - smoothstep(ax, .086, .156));
        const projection = .056 * lerp(scale[116], scale[115], smoothstep(x, -.043, .043)) * 2 * rear * side;
        point.z -= projection;
        point.x += .16 * projection * x / .082;
      }
      const belly = stomach * band(y, .865, .995, .995, 1.13);
      point.z += belly * smoothstep(z, -.039, .103);
      point.x += .25 * belly * smoothstep(z, -.039, .040) * x / .115;
      if (y <= 1.039) return;
    }
    const thorax = .52 * band(y, 1.05, 1.17, 1.235, 1.34) * scale[4];
    point.x += x * thorax;
    point.z += (z - .014) * thorax;
    if (y < 1.287 && z > .023) {
      const side = smoothstep(x, -.035, .035);
      const height = lerp(tissus[7].hauteur, tissus[5].hauteur, side);
      const fall = lerp(dropRight, dropLeft, side);
      const edge = band(y, 1.078, 1.13, 1.195, 1.271) * smoothstep(z, .023, .077) * (1 - smoothstep(ax, .113, .145));
      const front = band(y, 1.117, 1.174, 1.21, 1.274) * smoothstep(z, .064, .128) * (1 - smoothstep(ax, .099, .135));
      const expansion = lerp(scale[7], scale[5], side) * front;
      const lateral = band(y, 1.065, 1.12, 1.218, 1.287) * smoothstep(z, .024, .105) * (1 - smoothstep(ax, .09, .14));
      const u = MathUtils.clamp(x / .024, -1, 1);
      point.x += .35 * x * expansion + .5 * ecartPoitrine * u * (1.5 - .5 * u * u) * lateral;
      point.y += .42 * (y - 1.19) * expansion + edge * (height - .72 * fall);
      point.z += .121 * expansion - .18 * front * fall;
    }
    const neck = scale[9] * band(y, 1.29, 1.347, 1.36, 1.41) * Math.max(0, 1 - .026 / Math.max(.001, Math.hypot(x, z)));
    point.x += x * neck;
    point.z += z * neck;
  };
}
