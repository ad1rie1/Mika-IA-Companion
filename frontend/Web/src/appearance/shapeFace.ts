import { MathUtils, Vector3, type BufferAttribute, type InterleavedBufferAttribute } from "three";
import type { Aspect, Tissu } from "./profile";
import { band } from "./shapeBody";

type Attribute = BufferAttribute | InterleavedBufferAttribute;
const { smoothstep } = MathUtils;
const bell = (t: number) => Math.exp(-t * t);

/** TraitsVisage.cs. Les distances du nez sont mesurées en mm par rapport à la pointe d'origine. */
function nose(q: Vector3, p: Aspect, out: Vector3): Vector3 {
  const x = q.x * 1000, y = q.y * 1000 - 1430, z = q.z * 1000;
  if (z <= 52 || Math.abs(x) >= 27 || y <= -12 || y >= 52) return out.set(0, 0, 0);
  const fade = band(y, -12, -6, 32, 52) * smoothstep(z, 52, 68) * (1 - smoothstep(Math.abs(x), 17, 27));
  const bridge = bell((y - 14) / 15) * bell(x / 8);
  const point = bell(y / 7) * bell(x / 6);
  const tip = bell(y / 9) * bell(x / 10);
  const peak = bell(y / 4.6) * bell(x / 3.5);
  const wings = bell((y + 2) / 6.7) * bell((Math.abs(x) - 7) / 5);
  const width = x * bell(x / 13) * bell((y - 2) / 12);
  switch (p.nez) {
    case 1: out.set(-.14 * width, .8 * tip, -3.3 * point - 1.6 * tip - .75 * bridge); break;
    case 2: out.set(.26 * width, -.65 * tip, 7.3 * bridge + 2.2 * tip - 1.1 * point); break;
    case 3: out.set(.63 * width, .35 * tip, 4.1 * tip - 1.6 * point - 1.35 * peak + 1.7 * wings); break;
    case 4: out.set(.30 * width, 3.7 * tip, 2.4 * tip - 1.35 * bridge + 1.6 * wings); break;
    case 5: out.set(.34 * width, -2.5 * tip, 10.1 * bridge + 4.3 * tip - 1.35 * point - .65 * peak); break;
    default: out.set(0, 0, 0);
  }
  out.x += p.largeurNez * .33 * width;
  out.z += p.largeurNez * .7 * wings + p.projectionNez * (3.3 * tip + 1.6 * bridge);
  return out.multiplyScalar(.001 * fade);
}

/**
 * Même déformation des contours de l'œil sur tous les matériaux. Les normales d'origine
 * restent lissées aux coutures du visage. Sur l'arête du nez, on transporte la normale
 * par les dérivées locales de la nouvelle surface.
 */
export function faceShape(p: Aspect, head: Tissu) {
  const shift = new Vector3(), sample = new Vector3(), cross = new Vector3();
  const u = new Vector3(), v = new Vector3(), w = new Vector3();
  const fullness = .065 * (head.graisse - .12) - .042 * (head.muscle - .29);
  const relaxation = .004 * (head.souplesse - .62);
  function tangent(q: Vector3, axis: "x" | "y" | "z", out: Vector3) {
    sample.copy(q)[axis] += .0001;
    nose(sample, p, out);
    sample[axis] -= .0002;
    out.sub(nose(sample, p, shift)).multiplyScalar(5000);
    out[axis] += 1;
  }
  return (q: Vector3, normal: Vector3): void => {
    const { x, y, z } = q;
    if (p.nez || p.largeurNez || p.projectionNez) {
      nose(q, p, shift);
      if (shift.lengthSq() > 1e-14) {
        const { x: nx, y: ny, z: nz } = normal;
        tangent(q, "x", u);
        tangent(q, "y", v);
        tangent(q, "z", w);
        normal.crossVectors(v, w).multiplyScalar(nx).addScaledVector(cross.crossVectors(w, u), ny)
          .addScaledVector(cross.crossVectors(u, v), nz).normalize();
        q.add(nose(q, p, shift));
      }
    }
    const cheek = bell((y - 1.42) / .052);
    const dy = (y - 1.463) * bell((y - 1.468) / .038) * MathUtils.clamp((z - .015) * 34, 0, 1);
    q.x += x * cheek * p.ovale * (p.ovale >= 0 ? -.065 : -.049);
    q.y -= p.ovale * (p.ovale >= 0 ? .15 * dy + .003 * cheek : .095 * dy + .0035 * cheek);
    const pad = band(Math.abs(x), .015, .041, .057, .083) * band(y, 1.387, 1.412, 1.424, 1.444)
      * smoothstep(z, .006, .042);
    q.x += x * pad * fullness;
    q.z += .053 * pad * fullness;
    q.y -= pad * relaxation;
    const eye = band(Math.abs(x), .003, .018, .062, .087) * band(y, 1.423, 1.444, 1.484, 1.512)
      * smoothstep(z, .02, .047);
    q.x += p.ecart * .0045 * eye * Math.sign(x);
    q.y += p.ouverture * .17 * eye * (y - 1.463);
  };
}

/** Déplacement au repos. Le shader le retire à mesure que le moteur anime la bouche. */
export function smile(p: Aspect, rest: Attribute, fun: Attribute, open: Attribute, out: BufferAttribute) {
  const strength = p.sourire ? p.intensiteSourire : 0;
  const curve = MathUtils.lerp(.18, [.18, 0, .52, .09, .82, .92][p.sourire], strength);
  const aperture = (p.sourire === 5 ? .48 : p.sourire === 4 ? .16 : 0) * strength;
  const delta = new Vector3(), vowel = new Vector3();
  for (let i = 0; i < rest.count; i++) {
    const side = rest.getX(i) * (p.inverserSourire ? 1 : -1);
    const corner = p.sourire === 3 ? .78 * strength * smoothstep(side, -.013, .020) : 0;
    delta.fromBufferAttribute(fun, i).multiplyScalar(curve + corner);
    delta.addScaledVector(vowel.fromBufferAttribute(open, i), aperture);
    out.setXYZ(i, delta.x, delta.y, delta.z);
  }
  out.needsUpdate = true;
}
