/**
 * Le VRM libre garde ses racines, sa frange, la texture et les ressorts des tempes.
 * Géométrie en mètres dans la pose de référence de Mika. Les patrons de Multiverse
 * (MikaCast.cs et Coiffures.cs) ont l'axe X inversé par rapport au VRM.
 */
import { BufferGeometry, Float32BufferAttribute, MathUtils, Vector3, type SkinnedMesh } from "three";

const { sin, cos, sign, abs, max, exp, sqrt } = Math;
const { smoothstep, clamp } = MathUtils;

/** Les deux extrêmes ont la même topologie. La longueur devient un poids GPU. */
export function lengthMorph(geometry: BufferGeometry, short: Float32Array | number[]): void {
  const long = geometry.getAttribute("position");
  const shortPosition = new Float32BufferAttribute(short, 3);
  shortPosition.name = "CoupeCourte";
  geometry.setAttribute("position", shortPosition);
  geometry.computeVertexNormals();
  const shortNormal = geometry.getAttribute("normal").clone();
  geometry.setAttribute("position", long);
  geometry.computeVertexNormals();
  geometry.morphAttributes.position = [shortPosition];
  geometry.morphAttributes.normal = [shortNormal];
  geometry.morphTargetsRelative = false;
  geometry.computeBoundingSphere();
}

function bob(p: Vector3): void {
  const below = max(0, 1.478 - p.y);
  const t = smoothstep(below, 0, 0.36);
  const side = smoothstep(p.z * 24, 0, 1) * smoothstep(below * 8, 0, 1);
  p.x += sign(p.x) * max(0.006, 0.102 - abs(p.x)) * side - p.x * 0.34 * t * (1 - side);
  p.y += below * (0.61 - 0.39 * side);
  p.z += (-0.045 - p.z) * (0.41 * t + 0.23 * side);
}

function comb(point: Vector3, style: number, back: boolean, temple: boolean, short: boolean): void {
  if (style < 2 && short) bob(point);
  if (!style) return;
  const x = -point.x, y = point.y, z = point.z;
  const t = max(0, 1.49 - y);
  if (style === 1) {
    const wave = t * 40 + 5 * x + 9 * z;
    const strength = smoothstep(t, 0, 0.118);
    if (back) {
      const side = x / sqrt(x * x + 0.0006);
      point.x -= strength * (0.021 * side + 0.029 * sin(wave + 1.6 * side));
      point.z -= strength * (0.009 + 0.021 * cos(wave - 0.7 * side));
    } else if (temple) {
      point.x -= strength * sign(x) * (0.014 + 0.013 * sin(wave));
      point.z += strength * 0.011 * cos(wave);
    }
    return;
  }
  if (back) {
    // Ramasser les longueurs sur la nuque pour libérer l'attache.
    const u = 1 - exp(-6.8 * max(0, 1.52 - y));
    const r = 1 - 0.60 * u * u - 0.35 * u ** 3;
    point.y = 1.52 - 0.158 * u + max(0, y - 1.52) + 0.011 * u * u * abs(x) / 0.18;
    point.x *= r;
    point.z = -0.028 + (z + 0.028) * r - 0.024 * u * u;
  } else if (temple) {
    const part = smoothstep(t, 0, 0.102);
    const curl = style === 3 ? 0.009 : style === 4 ? 0.006 : 0.004;
    point.x -= sign(x) * part * (0.008 + curl * sin(t * 47));
    point.y += t * part * (short ? 0.46 : style === 5 ? 0.32 : 0.12);
    point.z -= part * (z + 0.01) * (short ? 0.82 : 0.59);
  }
  const front = smoothstep(z, 0.025, 0.078) * smoothstep(y, 1.41, 1.485) * (1 - smoothstep(y, 1.51, 1.593));
  const split = style === 3 ? 0.003 : style === 4 ? 0.021 : 0.013;
  point.x -= front * split * clamp((x + 0.015) / 0.032, -1, 1);
  point.y += front * (style === 3 ? -0.005 : 0.007);
}

/** Les indices sont recomposés par combineSkeletons. Identifier les chaînes par nom. */
export function hairBase(mesh: SkinnedMesh, source: BufferGeometry, style: number, headIndex: number): BufferGeometry {
  const geometry = source.clone();
  const bones = mesh.skeleton.bones.map((bone) => Number(/^J_Sec_Hair\d+_(\d+)$/.exec(bone.name)?.[1]));
  const position = geometry.getAttribute("position");
  const joints = geometry.getAttribute("skinIndex");
  const weights = geometry.getAttribute("skinWeight");
  const short = new Float32Array(position.count * 3);
  const longPoint = new Vector3(), shortPoint = new Vector3();
  for (let i = 0; i < position.count; i++) {
    const first = joints.getX(i);
    const chain = bones[first === headIndex && weights.getY(i) > 0 ? joints.getY(i) : first];
    const back = chain >= 8 && chain <= 10, temple = chain === 11 || chain === 12;
    if (style >= 2 && back) {
      joints.setXYZW(i, headIndex, 0, 0, 0);
      weights.setXYZW(i, 1, 0, 0, 0);
    }
    longPoint.fromBufferAttribute(position, i);
    shortPoint.copy(longPoint);
    comb(longPoint, style, back, temple, false);
    comb(shortPoint, style, back, temple, true);
    position.setXYZ(i, longPoint.x, longPoint.y, longPoint.z);
    shortPoint.toArray(short, 3 * i);
  }
  lengthMorph(geometry, short);
  return geometry;
}
