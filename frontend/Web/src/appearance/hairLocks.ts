/**
 * Les mèches nouées de Multiverse, en mètres dans la pose de référence de Mika.
 * Pour chaque attache on balaie les brins et leur lien dans un seul maillage.
 * La racine suit la tête, deux articulations transmettent le balancement aux pointes.
 */
import {
  Bone, BufferGeometry, Color, Float32BufferAttribute, MathUtils, type Material,
  Skeleton, SkinnedMesh, Uint16BufferAttribute, Vector3,
} from "three";
import { lengthMorph } from "./hairBase";

const { sin, cos, exp, sqrt, PI } = Math;
const { smoothstep, lerp } = MathUtils;
const tau = PI * 2;
const gold = new Color(0xf8bf64), silk = new Color(0x942738);
type Curve = (t: number, short: boolean) => Vector3;
type Radius = (t: number, short: boolean) => number;
export interface Lock {
  mesh: SkinnedMesh;
  joint: Bone;
  tip: Bone;
  side: number;
}

/** Repère transporté le long du brin, sans retournement au creux des boucles. */
function frame(curve: Curve, t: number, short: boolean, normal: Vector3): Vector3 {
  const d = curve(Math.min(1, t + 0.002), short).sub(curve(Math.max(0, t - 0.002), short)).normalize();
  if (Math.abs(d.dot(normal)) > 0.999) normal.set(0, 0, 1);
  normal.projectOnPlane(d).normalize();
  return d.cross(normal);
}

class Strands {
  private long: number[] = [];
  private short: number[] = [];
  private uv: number[] = [];
  private colors: number[] = [];
  private indices: number[] = [];
  private weights: number[] = [];
  private strands: number[] = [];
  private ties: number[] = [];

  private sweep(steps: number, sides: number, curve: Curve, width: Radius, flat: number, phase: number,
                tint?: Color, start = 0, end = 1): void {
    const triangles = tint ? this.ties : this.strands;
    const u = new Vector3(1, 0, 0), v = u.clone();
    const point = new Vector3();
    for (let i = 0; i <= steps; i++) {
      const row = this.long.length / 3;
      const t = i / steps;
      const a = curve(t, false), b = curve(t, true);
      const e = frame(curve, t, false, u), f = frame(curve, t, true, v);
      const r = width(t, false), s = width(t, true);
      const distance = lerp(start, end, t);
      const mid = smoothstep(distance, 0.025, 0.27), tip = smoothstep(distance, 0.31, 0.68);
      for (let k = 0; k < sides; k++) {
        const angle = k * tau / sides, x = cos(angle), y = sin(angle) * flat;
        point.copy(a).addScaledVector(u, x * r).addScaledVector(e, y * r).toArray(this.long, this.long.length);
        point.copy(b).addScaledVector(v, x * s).addScaledVector(f, y * s).toArray(this.short, this.short.length);
        this.uv.push(0.49 + 0.36 * x, 0.19 + 0.74 * t - 0.075 * sin(phase));
        this.colors.push(tint?.r ?? 1, tint?.g ?? 1, tint?.b ?? 1);
        this.indices.push(0, 1, 2, 0);
        this.weights.push(1 - mid, mid - tip, tip, 0);
        if (i === steps) continue;
        const j = row + k, h = row + (k + 1) % sides;
        triangles.push(j, h, j + sides, h, h + sides, j + sides);
      }
    }
  }

  private tie(p: Vector3, axis: Vector3, radius: number): void {
    const u = new Vector3(1, 0, 0).projectOnPlane(axis).normalize();
    const v = axis.clone().cross(u);
    for (const k of [-1, 0, 1]) {
      this.sweep(36, 8, (t) => p.clone().addScaledVector(axis, k * 0.0048)
        .addScaledVector(u, radius * cos(tau * t)).addScaledVector(v, radius * sin(tau * t)),
        () => k ? 0.0018 : 0.006, 1, 0, k ? gold : silk, 0, 0);
    }
  }

  ponytail(side: number, low: boolean): Vector3 {
    const pair = side !== 0;
    const p = pair ? new Vector3((low ? 0.089 : 0.095) * side, low ? 1.460 : 1.548, -0.079)
      : new Vector3(0, low ? 1.460 : 1.571, low ? -0.140 : -0.127);
    const axis = new Vector3(side * 0.84, low ? -0.5 : 0.48, -1).normalize();
    const radius = pair ? 0.022 : 0.029;
    this.tie(p.clone().addScaledVector(axis, 0.011), axis, radius);
    // Angle d'or pour répartir les racines sur le disque de l'élastique.
    for (let i = 0; i < 30; i++) {
      const a = 2.39996 * i, circle = sqrt((i + 0.5) / 30);
      const length = 0.86 + 0.12 * sin(3.2 * a) + 0.06 * cos(a);
      this.sweep(38, 10, (t, short) => {
        const s = length * t, rise = 1 - exp(-9 * s), wave = sin(7.9 * s);
        const spread = pair ? (short ? 0.059 : 0.077) : -0.020;
        const x = spread * (side || 1) * rise * (1 + 0.15 * wave) + side * 0.020 * sin(11 * s + 0.75) * s;
        const lift = low ? -0.018 : pair ? 0.049 : short ? 0.072 : 0.095;
        const y = lift * rise - s * (short ? 0.247 : 0.478) * (low ? 0.87 : 1);
        const z = -(pair ? 0.064 : 0.085) * rise + (short ? 0.024 : 0.036) * wave * s - (pair ? 0.065 * s : 0);
        const angle = a + 0.94 * t + 0.49 * sin(7 * s + a * 0.35);
        const width = radius * circle * (0.79 + 0.88 * smoothstep(t, 0.01, 0.22) + 0.30 * sin(8 * s) * rise)
          * (1 - 0.31 * smoothstep(t, 0.62, 0.98));
        const dr = width * sin(angle);
        return new Vector3(x - width * cos(angle), y + dr * (1 - rise), z + dr * rise).add(p);
      }, t => radius * (0.18 + 0.17 * smoothstep(t, 0.03, 0.25))
        * (1 - 0.99 * smoothstep(t, 0.56 + 0.13 * cos(a), 1)) * (i > 24 ? 0.46 : 1), 0.85, a);
    }
    return p;
  }

  braid(): Vector3 {
    const p = new Vector3(0, 1.423, -0.113);
    this.tie(new Vector3(0, 1.412, -0.123), new Vector3(0, -1, -0.55).normalize(), 0.025);
    const axis: Curve = (t, short) => new Vector3(-0.018 * sin(t * 4), -t * (short ? 0.224 : 0.395),
      -0.061 * (1 - exp(-6 * t)) - 0.044 * t).add(p);
    // Trois faisceaux en huit, en alternant dessus et dessous à chaque croisement.
    for (let i = 0; i < 3; i++) for (let k = 0; k < 6; k++) {
      const start = i * tau / 3, phase = k * tau / 5;
      this.sweep(90, 8, (t, short) => {
        const a = start + tau * 2.35 * t;
        const r = (1 - 0.57 * t) * (0.6 + 0.4 * smoothstep(t, 0, 0.115));
        const size = k === 5 ? 0 : 0.008;
        return axis(t * 0.84, short).addScaledVector(new Vector3(
          -0.023 * sin(a) - size * cos(phase + a * 0.4), 0, 0.013 * sin(2 * a) + size * sin(phase + a * 0.4)), r);
      }, t => 0.0086 * (1 - 0.57 * t), 1, phase, undefined, 0, 0.84);
    }
    for (let i = 0; i < 14; i++) {
      const a = 2.4 * i;
      this.sweep(18, 8, (t, short) => axis(0.81 + 0.19 * t * (0.94 + 0.13 * sin(a)), short)
        .add(new Vector3(-0.012 * cos(a + t) - 0.012 * t * t, 0, 0.009 * sin(a + t))),
        t => 0.006 * (1 - 0.99 * smoothstep(t, 0.25, 1)), 1, a, undefined, 0.81);
    }
    for (const k of [-1, 0, 1]) {
      this.sweep(36, 8, (t, short) => axis(0.83, short).add(new Vector3(0.016 * cos(t * tau), k * 0.004, 0.015 * sin(t * tau))),
        () => k ? 0.002 : 0.004, 1, 0, k ? gold : silk, 0.83, 0.83);
    }
    return p;
  }

  bun(low: boolean): Vector3 {
    const p = low ? new Vector3(0, 1.441, -0.147) : new Vector3(0, 1.614, -0.099);
    const axis = new Vector3(0, low ? -0.36 : 0.72, -1).normalize();
    const u = new Vector3(-1, 0, 0), v = u.clone().cross(axis);
    this.tie(p.clone().addScaledVector(axis, -0.034), axis, 0.041);
    const curl = (angle: number, r: number, h: number, short: boolean) =>
      new Vector3().addScaledVector(u, r * cos(angle)).addScaledVector(v, r * sin(angle))
        .addScaledVector(axis, h).multiplyScalar(short ? 0.77 : 1.04).add(p);
    for (let i = 0; i < 32; i++) {
      const a = tau * i / 32;
      this.sweep(30, 9, (t, short) => curl(a + 2.6 * t, 0.023 + 0.031 * sin(PI * t) + 0.0025 * cos(5 * a),
        -0.041 * cos(PI * t), short), (_, short) => (short ? 0.008 : 0.011) * (0.85 + 0.14 * sin(a)), 0.86, a, undefined, 0, 0);
    }
    for (let i = 0; i < 6; i++) {
      const a = i * tau / 6;
      this.sweep(35, 10, (t, short) => curl(a + 4 * t, 0.039 - 0.037 * t, 0.041 + 0.005 * sin(PI * t), short),
        (t, short) => (short ? 0.008 : 0.011) * (1 - 0.9 * t), 0.83, a, undefined, 0, 0);
    }
    return p;
  }

  finish(origin: Vector3, side: number, pigment: Material, trim: Material): Lock {
    const geometry = new BufferGeometry();
    geometry.setAttribute("position", new Float32BufferAttribute(this.long, 3));
    geometry.setAttribute("uv", new Float32BufferAttribute(this.uv, 2));
    geometry.setAttribute("color", new Float32BufferAttribute(this.colors, 3));
    geometry.setAttribute("skinIndex", new Uint16BufferAttribute(this.indices, 4));
    geometry.setAttribute("skinWeight", new Float32BufferAttribute(this.weights, 4));
    geometry.setIndex(this.strands.concat(this.ties));
    geometry.addGroup(0, this.strands.length, 0);
    geometry.addGroup(this.strands.length, this.ties.length, 1);
    lengthMorph(geometry, this.short);
    const mesh = new SkinnedMesh(geometry, [pigment, trim]);
    mesh.name = "Mika · mèches";
    mesh.frustumCulled = false;
    const root = new Bone(), joint = new Bone(), tip = new Bone();
    root.add(joint);
    joint.position.copy(origin);
    joint.add(tip);
    tip.position.set(side * 0.035, -0.125, -0.05);
    mesh.add(root);
    mesh.updateMatrixWorld(true);
    mesh.bind(new Skeleton([root, joint, tip]));
    return { mesh, joint, tip, side };
  }
}

export function locks(style: number, low: boolean, pigment: Material, trim: Material): Lock[] {
  if (style < 2) return [];
  return (style === 3 ? [-1, 1] : [0]).map(side => {
    const builder = new Strands();
    const origin = style === 4 ? builder.braid() : style === 5 ? builder.bun(low) : builder.ponytail(side, low);
    return builder.finish(origin, side, pigment, trim);
  });
}
