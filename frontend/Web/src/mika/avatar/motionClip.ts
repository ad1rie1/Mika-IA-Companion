/**
 * Les mouvements de l'atelier (`frontend/Assets/atelier/motions/<nom>.json.gz`, servis sous `/ext/motions/`) —
 * jumeau de `MotionClip.kt` (Android). Pur : three n'y sert qu'à ses quaternions.
 *
 * Un mouvement donne, pour chaque image, l'orientation monde de chaque os humanoïde en repère Blender (Z en haut, le
 * personnage regarde −Y), quaternions écrits (w, x, y, z), et le repos de chaque os. Le VRM normalisé a pour repos
 * une T-pose aux rotations nulles : l'orientation d'un os est donc son changement depuis le repos de l'atelier. On la
 * ramène dans le repère d'un VRM 1.0 (Y en haut, il regarde +Z, sa gauche en +X) : (x, y, z) → (x, z, −y). Un VRM 0.x
 * regarde −Z : `vrm.ts` y passe à la fin, pas ici.
 *
 * Dans le chat, seuls les os du buste sont gardés (hanches, colonne, tête, bras, mains, doigts) : jambes et pieds sont hors du
 * cadre, les yeux sont au regard.
 */
import { Quaternion } from "three";

/** Les os qu'on anime, sous les noms des mouvements (pouces en VRM 0.x : `Proximal`, `Intermediate`, `Distal`). */
export const BODY_BONES: readonly string[] = (() => {
  const sides = ["left", "right"];
  const fingers = ["Thumb", "Index", "Middle", "Ring", "Little"];
  const out = ["hips", "spine", "chest", "upperChest", "neck", "head"];
  for (const s of sides) out.push(`${s}Shoulder`, `${s}UpperArm`, `${s}LowerArm`, `${s}Hand`);
  for (const s of sides) for (const f of fingers) for (const seg of ["Proximal", "Intermediate", "Distal"]) out.push(`${s}${f}${seg}`);
  return out;
})();

const BODY_SET: ReadonlySet<string> = new Set(BODY_BONES);

/** La pose du corps : pour chaque os, son changement d'orientation depuis le repos, en repère monde VRM 1.0. */
export class Pose {
  readonly bones: readonly string[];
  readonly rotations: Quaternion[];
  private readonly index: Map<string, number>;

  constructor(bones: readonly string[] = BODY_BONES) {
    this.bones = bones;
    this.rotations = bones.map(() => new Quaternion());
    this.index = new Map(bones.map((b, i) => [b, i]));
  }

  indexOf(bone: string): number {
    return this.index.get(bone) ?? -1;
  }

  get(bone: string): Quaternion | null {
    const i = this.index.get(bone);
    return i === undefined ? null : this.rotations[i];
  }

  copyFrom(o: Pose): void {
    for (let i = 0; i < this.bones.length; i++) {
      const j = o.indexOf(this.bones[i]);
      if (j >= 0) this.rotations[i].copy(o.rotations[j]);
    }
  }

  /** Fond `o` dans cette pose, à la part `t` (0 : celle-ci, 1 : `o`), os par os. */
  blendTowards(o: Pose, t: number): void {
    for (let i = 0; i < this.bones.length; i++) {
      const j = o.indexOf(this.bones[i]);
      if (j >= 0) this.rotations[i].slerp(o.rotations[j], t);
    }
  }
}

export const MIRROR_SUFFIX = "~m";

export function mirrorBone(bone: string): string {
  if (bone.startsWith("left")) return `right${bone.slice(4)}`;
  if (bone.startsWith("right")) return `left${bone.slice(5)}`;
  return bone;
}

/** Le clip du manifeste dont `name` est issu (lui-même, ou son jumeau en miroir). */
export function baseName(name: string): string {
  return name.endsWith(MIRROR_SUFFIX) ? name.slice(0, -MIRROR_SUFFIX.length) : name;
}

const _a = new Quaternion();
const _b = new Quaternion();

export class MotionClip {
  private constructor(
    readonly name: string,
    readonly fps: number,
    readonly loop: boolean,
    readonly bones: readonly string[],
    /** Par image, 4 nombres (x, y, z, w) par os de `bones`. */
    private readonly frames: readonly Float32Array[],
  ) {}

  get frameCount(): number {
    return this.frames.length;
  }

  /** Une boucle dure une image de moins : l'atelier la ferme, sa dernière image redit la première. */
  get duration(): number {
    return Math.max(1, this.frames.length - 1) / this.fps;
  }

  /** La pose au temps `t` (s) : bouclée ou bornée, interpolée entre les deux images voisines. */
  sample(t: number, out: Pose, loop: boolean = this.loop): void {
    const n = this.frames.length;
    let pos = t * this.fps;
    if (loop) {
      const period = Math.max(1, n - 1);
      pos %= period;
      if (pos < 0) pos += period;
    } else {
      pos = Math.min(n - 1, Math.max(0, pos));
    }
    const i = Math.min(n - 1, Math.max(0, Math.floor(pos)));
    const j = Math.min(n - 1, i + 1);
    const f = pos - i;
    const a = this.frames[i];
    const b = this.frames[j];
    for (let k = 0; k < this.bones.length; k++) {
      const dst = out.get(this.bones[k]);
      if (!dst) continue;
      const o = 4 * k;
      _a.set(a[o], a[o + 1], a[o + 2], a[o + 3]);
      _b.set(b[o], b[o + 1], b[o + 2], b[o + 3]);
      dst.copy(_a).slerp(_b, f);
    }
  }

  /**
   * Le jumeau en miroir (gauche ↔ droite) : un clip qui revient toujours du même côté se reconnaît. Le plan de
   * symétrie est x = 0 : une rotation (x, y, z, w) devient (x, −y, −z, w), l'os gauche prend celle de l'os droit.
   */
  mirrored(): MotionClip {
    const twin = this.bones.map((b, k) => {
      const j = this.bones.indexOf(mirrorBone(b));
      return j >= 0 ? j : k;
    });
    const frames = this.frames.map((f) => {
      const m = new Float32Array(f.length);
      for (let k = 0; k < this.bones.length; k++) {
        const src = 4 * twin[k];
        const dst = 4 * k;
        m[dst] = f[src];
        m[dst + 1] = -f[src + 1];
        m[dst + 2] = -f[src + 2];
        m[dst + 3] = f[src + 3];
      }
      return m;
    });
    return new MotionClip(this.name + MIRROR_SUFFIX, this.fps, this.loop, this.bones, frames);
  }

  /** Un mouvement lu (le JSON décompressé), ou `null` s'il est illisible. */
  static parse(raw: unknown, fullBody = false): MotionClip | null {
    if (!raw || typeof raw !== "object") return null;
    const o = raw as Record<string, unknown>;
    if (!Array.isArray(o.bones) || !Array.isArray(o.frames) || !o.rest || typeof o.rest !== "object") return null;
    const all = o.bones.map((b) => (typeof b === "string" ? b : ""));
    const rest = o.rest as Record<string, { q?: unknown }>;
    // les os gardés, et leur repos en Blender, inversé une fois
    const kept: Array<{ name: string; column: number; restInv: Quaternion }> = [];
    all.forEach((name, column) => {
      if (!BODY_SET.has(name) && !(fullBody && /^(left|right)(UpperLeg|LowerLeg|Foot|Toes)$/.test(name))) return;
      const q = rest[name]?.q;
      if (!Array.isArray(q) || q.length !== 4 || !q.every((v) => typeof v === "number")) return;
      kept.push({ name, column, restInv: new Quaternion(q[1], q[2], q[3], q[0]).normalize().invert() });
    });
    if (!kept.length) return null;
    const width = 3 + 4 * all.length;
    const frames: Float32Array[] = [];
    const world = new Quaternion();
    for (const row of o.frames) {
      if (!Array.isArray(row) || row.length < width) return null;
      const out = new Float32Array(4 * kept.length);
      kept.forEach((bone, k) => {
        const s = 3 + 4 * bone.column;
        world.set(row[s + 1], row[s + 2], row[s + 3], row[s]);
        world.multiply(bone.restInv).normalize();
        // Blender → VRM 1.0 : (x, y, z) → (x, z, −y)
        out[4 * k] = world.x;
        out[4 * k + 1] = world.z;
        out[4 * k + 2] = -world.y;
        out[4 * k + 3] = world.w;
      });
      frames.push(out);
    }
    if (!frames.length) return null;
    const fps = typeof o.fps === "number" && o.fps > 0 ? o.fps : 30;
    return new MotionClip(
      typeof o.name === "string" ? o.name : "",
      fps,
      o.loop === true,
      kept.map((b) => b.name),
      frames,
    );
  }
}
