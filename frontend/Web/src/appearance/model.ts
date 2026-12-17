import type { VRM } from "@pixiv/three-vrm";
import type { ProfilMika } from "./profile";
import { createHair } from "./hair";
import { createShape } from "./shape";

/** Un seul chemin de rendu pour l'aperçu et le chat. Exclusivement sur le rig de mika-libre. */
export function dress(vrm: VRM) {
  const shape = createShape(vrm);
  const hair = createHair(vrm);
  return {
    apply(profile: ProfilMika) {
      shape.apply(profile);
      hair.apply(profile);
      vrm.scene.updateMatrixWorld(true);
    },
    update(dt: number) { hair.update(dt); },
    dispose() { hair.dispose(); shape.dispose(); },
  };
}
