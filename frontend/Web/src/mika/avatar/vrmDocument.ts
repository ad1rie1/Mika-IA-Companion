/**
 * Le visage que déclare un VRM : ses expressions et les noms de ses morphoses, lus dans le JSON du glTF (ce que three
 * donne dans `gltf.parser.json`). Jumeau de `VrmDocument.kt` (app Android) pour la partie visage ; le web lit en plus
 * le VRM 1.0, celui du modèle libre du dépôt.
 *
 * Pur : ni three ni DOM.
 */

/** Un lien d'expression : la morphose `name` (portée par un ou plusieurs maillages : le visage est découpé par
 * matériau), au poids `weight` (0…1). */
export interface Bind {
  name: string;
  weight: number;
}

/** Un groupe d'expression. `preset` : le préréglage VRM (`joy`, `blink`… en 0.x, `happy`, `aa`… en 1.0), `""` ou
 * `unknown` pour un groupe maison. Un groupe binaire est tout ou rien. */
export interface Expression {
  name: string;
  preset: string;
  binds: Bind[];
  binary: boolean;
}

/**
 * `expressions` : un préréglage est rangé sous son préréglage (`blink`, `joy` en 0.x, `happy` en 1.0), un groupe
 * maison sous son nom (`Smile1`). `morphNames` : toutes les morphoses que portent les maillages.
 */
export interface VrmFace {
  version: "0" | "1";
  expressions: Map<string, Expression>;
  morphNames: Set<string>;
}

type Json = Record<string, unknown>;

function obj(v: unknown): Json | null {
  return typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Json) : null;
}

function arr(v: unknown): unknown[] {
  return Array.isArray(v) ? v : [];
}

function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

function int(v: unknown): number | null {
  const n = num(v);
  return n !== null && Number.isInteger(n) ? n : null;
}

function str(v: unknown): string | null {
  return typeof v === "string" ? v : null;
}

function bool(v: unknown): boolean {
  return v === true || v === "true";
}

/** Les noms de morphoses de chaque maillage : `extras.targetNames` du maillage, sinon de sa première primitive (les
 * exportateurs écrivent l'un ou l'autre). */
function meshMorphNames(root: Json): string[][] {
  return arr(root.meshes).map((m) => {
    const mesh = obj(m);
    const fromMesh = obj(mesh?.extras)?.targetNames;
    const fromPrimitive = obj(obj(arr(mesh?.primitives)[0])?.extras)?.targetNames;
    const names = Array.isArray(fromMesh) ? fromMesh : Array.isArray(fromPrimitive) ? fromPrimitive : [];
    return names.map((n) => String(n));
  });
}

/** VRM 0.x : `extensions.VRM.blendShapeMaster.blendShapeGroups`, poids de 0 à 100. */
function readVrm0(vrm: Json, meshes: string[][]): Map<string, Expression> {
  const out = new Map<string, Expression>();
  const groups = arr(obj(vrm.blendShapeMaster)?.blendShapeGroups);
  for (const g of groups) {
    const o = obj(g);
    if (!o) continue;
    const binds: Bind[] = [];
    for (const b of arr(o.binds)) {
      const bo = obj(b);
      if (!bo) continue;
      // `morphName` est écrit par vrm_mobile.py ; un VRM brut n'a que le maillage et l'indice.
      const mesh = int(bo.mesh);
      const index = int(bo.index);
      const name = str(bo.morphName) ?? (mesh !== null && index !== null ? meshes[mesh]?.[index] : undefined);
      if (name === undefined) continue;
      binds.push({ name, weight: (num(bo.weight) ?? 100) / 100 });
    }
    const e: Expression = {
      name: str(o.name) ?? "",
      preset: str(o.presetName) ?? "",
      binds,
      binary: bool(o.isBinary),
    };
    // Un préréglage est rangé sous son préréglage, comme three-vrm : le modèle acheté a deux groupes nommés
    // « Blink », le préréglage (les paupières seules) et un groupe maison qui baisse aussi les sourcils — rangés
    // par nom, le second écraserait le premier.
    const key = e.preset.trim() !== "" && e.preset !== "unknown" ? e.preset.toLowerCase() : e.name;
    out.set(key, e);
  }
  return out;
}

/** VRM 1.0 : `extensions.VRMC_vrm.expressions`, préréglages et groupes maison ; un lien vise un nœud, dont le
 * maillage porte la morphose. */
function readVrm1(vrmc: Json, root: Json, meshes: string[][]): Map<string, Expression> {
  const nodes = arr(root.nodes);
  const expressions = obj(vrmc.expressions);
  const read = (name: string, preset: string, v: unknown): Expression | null => {
    const o = obj(v);
    if (!o) return null;
    const binds: Bind[] = [];
    for (const b of arr(o.morphTargetBinds)) {
      const bo = obj(b);
      if (!bo) continue;
      const node = int(bo.node);
      const index = int(bo.index);
      const mesh = node !== null ? int(obj(nodes[node])?.mesh) : null;
      const morph = mesh !== null && index !== null ? meshes[mesh]?.[index] : undefined;
      if (morph === undefined) continue;
      binds.push({ name: morph, weight: num(bo.weight) ?? 1 });
    }
    return { name, preset, binds, binary: bool(o.isBinary) };
  };
  const out = new Map<string, Expression>();
  for (const [key, v] of Object.entries(obj(expressions?.preset) ?? {})) {
    const e = read(key, key, v);
    if (e) out.set(key, e);
  }
  // Comme three-vrm : un groupe maison qui porte le nom d'un préréglage ne le remplace pas.
  for (const [key, v] of Object.entries(obj(expressions?.custom) ?? {})) {
    if (out.has(key)) continue;
    const e = read(key, "", v);
    if (e) out.set(key, e);
  }
  return out;
}

/** Le visage d'un VRM (0.x ou 1.0) ; `null` si le JSON n'est pas celui d'un VRM. */
export function readVrmFace(gltf: unknown): VrmFace | null {
  const root = obj(gltf);
  const extensions = obj(root?.extensions);
  if (!root || !extensions) return null;
  const meshes = meshMorphNames(root);
  const morphNames = new Set<string>();
  for (const names of meshes) for (const n of names) morphNames.add(n);
  const vrmc = obj(extensions.VRMC_vrm);
  if (vrmc) return { version: "1", expressions: readVrm1(vrmc, root, meshes), morphNames };
  const vrm = obj(extensions.VRM);
  if (vrm) return { version: "0", expressions: readVrm0(vrm, meshes), morphNames };
  return null;
}

const GLB_MAGIC = 0x46546c67; // « glTF »
const CHUNK_JSON = 0x4e4f534a; // « JSON »

/**
 * Le bloc JSON d'un .glb / .vrm, analysé. Il suffit que `bytes` contienne l'en-tête et ce premier bloc : un test peut
 * ne lire que le début d'un fichier de 100 Mo. Lève une erreur sur un fichier qui n'est pas un GLB.
 */
export function glbJson(bytes: ArrayBuffer | Uint8Array): unknown {
  const u8 = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  const view = new DataView(u8.buffer, u8.byteOffset, u8.byteLength);
  if (u8.byteLength < 20 || view.getUint32(0, true) !== GLB_MAGIC) throw new Error("pas un GLB");
  if (view.getUint32(16, true) !== CHUNK_JSON) throw new Error("GLB sans bloc JSON");
  const length = view.getUint32(12, true);
  if (u8.byteLength < 20 + length) throw new Error("bloc JSON tronqué");
  return JSON.parse(new TextDecoder().decode(u8.subarray(20, 20 + length)));
}
