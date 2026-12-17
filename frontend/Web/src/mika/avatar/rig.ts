import type { VRMHumanBoneName } from "@pixiv/three-vrm";

/**
 * Les os du buste, sous leur nom three-vrm, et celui du même os dans les mouvements (pouces en VRM 0.x :
 * `Proximal`, `Intermediate`, `Distal` y deviennent `Metacarpal`, `Proximal`, `Distal`).
 */
export const RIG_BONES: ReadonlyArray<readonly [VRMHumanBoneName, string]> = (() => {
  const out: Array<readonly [VRMHumanBoneName, string]> = [];
  const add = (bone: string, clip = bone) => out.push([bone as VRMHumanBoneName, clip]);
  for (const b of ["hips", "spine", "chest", "upperChest", "neck", "head"]) add(b);
  for (const s of ["left", "right"]) {
    for (const b of ["Shoulder", "UpperArm", "LowerArm", "Hand"]) add(`${s}${b}`);
    add(`${s}ThumbMetacarpal`, `${s}ThumbProximal`);
    add(`${s}ThumbProximal`, `${s}ThumbIntermediate`);
    add(`${s}ThumbDistal`, `${s}ThumbDistal`);
    for (const f of ["Index", "Middle", "Ring", "Little"]) {
      for (const seg of ["Proximal", "Intermediate", "Distal"]) add(`${s}${f}${seg}`);
    }
  }
  return out;
})();

/** Le JSON d'un mouvement, compressé ou non (un serveur peut l'avoir décompressé en route). */
export async function fetchJson(url: string): Promise<unknown> {
  const resp = await fetch(url);
  if (!resp.ok) throw new Error(`${url} : ${resp.status}`);
  const bytes = new Uint8Array(await resp.arrayBuffer());
  if (bytes[0] === 0x1f && bytes[1] === 0x8b) {
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
    return JSON.parse(await new Response(stream).text());
  }
  return JSON.parse(new TextDecoder().decode(bytes));
}
