/// <reference types="node" />
import { readFileSync } from "node:fs";
import { VRMLoaderPlugin, VRMUtils, type VRM } from "@pixiv/three-vrm";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { vi } from "vitest";

export async function freeModel() {
  // Les textures du GLB sont chargées sans décodeur d'images ni contexte WebGL sous Node.
  vi.stubGlobal("self", globalThis);
  vi.stubGlobal("createImageBitmap", async () => ({ width: 1, height: 1, close() {} }));
  vi.stubGlobal("ProgressEvent", class extends Event {});
  try {
    const file = readFileSync(new URL("../../../Assets/models/mika-libre.vrm", import.meta.url));
    const loader = new GLTFLoader().register(parser => new VRMLoaderPlugin(parser));
    const gltf = await loader.parseAsync(file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength), "");
    const vrm = gltf.userData.vrm as VRM;
    VRMUtils.removeUnnecessaryVertices(gltf.scene);
    VRMUtils.combineSkeletons(gltf.scene);
    return vrm;
  } finally {
    vi.unstubAllGlobals();
  }
}
