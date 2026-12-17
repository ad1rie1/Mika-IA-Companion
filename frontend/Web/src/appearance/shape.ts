import type { VRM } from "@pixiv/three-vrm";
import { BufferAttribute, Vector3, type SkinnedMesh } from "three";
import { ZONES, type ProfilMika } from "./profile";
import { bodyShape } from "./shapeBody";
import { faceShape, smile } from "./shapeFace";
import { dressMaterial } from "./shapeFabrics";

/** L'atelier s'applique à la géométrie de repos du VRM libre, déjà séparée par matériau.
 * Les mains, les yeux et la bouche restent la propriété du lecteur d'animations. */
export function createShape(vrm: VRM) {
  const scale = vrm.scene.scale.clone();
  const head = vrm.humanoid.getRawBoneNode("head");
  const headScale = head?.scale.clone();
  const pieces: ReturnType<typeof piece>[] = [];
  vrm.scene.traverse(object => {
    const mesh = object as SkinnedMesh;
    if (!mesh.isSkinnedMesh) return;
    const material = Array.isArray(mesh.material) ? mesh.material[0] : mesh.material;
    if (material.name.includes("_HAIR")) return;
    if (mesh.name.startsWith("Face_(merged)")) pieces.push(piece(mesh, true));
    else if (mesh.name.startsWith("Body_(merged)")) pieces.push(piece(mesh, false));
  });
  let previousFace = "", previousBody = "";
  return {
    apply(profile: ProfilMika) {
      const p = profile.aspect;
      vrm.scene.scale.copy(scale).multiplyScalar(p.taille);
      // L'os réel porte également la frange et les accessoires. La rotation reste pilotée par le VRM.
      if (head && headScale) head.scale.copy(headScale).multiplyScalar(Math.cbrt(profile.tissus[10].volume));
      const cheeks = profile.tissus[10];
      const faceKey = [cheeks.muscle, cheeks.graisse, cheeks.souplesse, p.ovale, p.ouverture, p.ecart, p.nez, p.projectionNez, p.largeurNez,
        p.sourire, p.intensiteSourire, p.inverserSourire].join();
      const bodyKey = JSON.stringify([p.taille, profile.liberte, profile.ecartPoitrine,
        ZONES.map(([, l, r]) => [profile.tissus[l], r && profile.tissus[r]])]);
      const body = previousBody !== bodyKey ? bodyShape(profile) : null;
      const face = previousFace !== faceKey ? faceShape(p, cheeks) : null;
      for (const piece of pieces) piece.apply(profile, face, body);
      previousBody = bodyKey;
      previousFace = faceKey;
    },
    dispose() {
      if (head && headScale) head.scale.copy(headScale);
      vrm.scene.scale.copy(scale);
      for (const piece of pieces) piece.dispose();
    },
  };
}

function piece(mesh: SkinnedMesh, isFace: boolean) {
  const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
  const skirt = materials[0].name.includes("_Bottoms_");
  const geometry = mesh.geometry;
  const position = geometry.getAttribute("position"), normal = geometry.getAttribute("normal");
  const rest = position.clone(), restNormal = normal.clone();
  geometry.setAttribute("mikaBase", rest);
  const shapes = geometry.morphAttributes.position;
  const fun = shapes?.[mesh.morphTargetDictionary?.Fcl_MTH_Fun ?? -1];
  const open = shapes?.[mesh.morphTargetDictionary?.Fcl_MTH_A ?? -1];
  const mouth = fun && open && /_Face(Mouth)?_/.test(materials[0].name)
    ? new BufferAttribute(new Float32Array(rest.count * 3), 3) : null;
  if (mouth) geometry.setAttribute("mikaSmile", mouth);
  const fabrics = materials.map(mat => dressMaterial(mat, !!mouth));
  const point = new Vector3(), n = new Vector3();
  return {
    apply(profile: ProfilMika, face: ReturnType<typeof faceShape> | null, body: ReturnType<typeof bodyShape> | null) {
      for (const f of fabrics) f?.apply(profile.aspect);
      if (isFace ? !face : !body) return;
      if (mouth) smile(profile.aspect, rest, fun, open, mouth);
      for (let i = 0; i < rest.count; i++) {
        point.fromBufferAttribute(rest, i);
        if (isFace && face) {
          face(point, n.fromBufferAttribute(restNormal, i));
          normal.setXYZ(i, n.x, n.y, n.z);
        } else if (body) body(point, skirt);
        position.setXYZ(i, point.x, point.y, point.z);
      }
      position.needsUpdate = true;
      if (isFace) normal.needsUpdate = true;
    },
    dispose() {
      for (const f of fabrics) f?.dispose();
      // Libérer les attributs du programme de l'atelier avant de rendre la géométrie au VRM.
      geometry.dispose();
      geometry.deleteAttribute("mikaBase");
      geometry.deleteAttribute("mikaSmile");
      geometry.setAttribute("position", rest);
      geometry.setAttribute("normal", restNormal);
    },
  };
}
