/** Coiffures du modèle libre. Les ressorts du VRM et les matériaux restent propres à chaque instance. */
import {
  Color, DoubleSide, Euler, Group, type Material, MathUtils, Mesh, MeshStandardMaterial, Quaternion,
  SkinnedMesh, Vector2,
} from "three";
import type { MToonMaterial, VRM } from "@pixiv/three-vrm";
import type { ProfilMika } from "./profile";
import { hairBase } from "./hairBase";
import { locks, type Lock } from "./hairLocks";
import { ornament } from "./hairOrnament";
import { HAIR_COLORS } from "./hairPalette";

/** Neutraliser la teinte auburn de la texture en conservant ses mèches et ses reflets. */
function pigment(material: Material, base: number) {
  const m = material as MToonMaterial;
  const source = new Color(base);
  const lit = m.color.clone(), shade = m.shadeColorFactor?.clone(), shiny = m.emissive?.clone();
  return {
    dye(target: Color) {
      m.color.setRGB(target.r / source.r, target.g / source.g, target.b / source.b);
      m.shadeColorFactor?.copy(m.color).multiplyScalar(0.71);
      m.emissive?.copy(target).multiplyScalar(0.45).addScalar(0.07);
    },
    restore() {
      m.color.copy(lit);
      if (shade) m.shadeColorFactor.copy(shade);
      if (shiny) m.emissive.copy(shiny);
    },
  };
}

export function createHair(vrm: VRM) {
  const head = vrm.humanoid.getRawBoneNode("head");
  const parts: SkinnedMesh[] = [];
  vrm.scene.traverse(node => { if ((node as SkinnedMesh).isSkinnedMesh) parts.push(node as SkinnedMesh); });
  const materials = (mesh: SkinnedMesh): Material[] => Array.isArray(mesh.material) ? mesh.material : [mesh.material];
  const base = parts.find(mesh => materials(mesh).some(m => m.name.includes("_Hair_00_HAIR")));
  if (!head || !base) throw new Error("Cette coiffure nécessite le modèle mika-libre.");
  const index = base.skeleton.bones.findIndex(b => b === head);
  if (index < 0) throw new Error("Squelette de la coiffure incomplet.");
  const hair = materials(base)[0];
  const dyes = [pigment(hair, 0x903a42)];
  for (const mesh of parts) {
    for (const m of materials(mesh)) if (m.name.includes("HairBack_00_HAIR")) dyes.push(pigment(m, 0x83343c));
  }
  const original = base.geometry;
  const springs = Array.from(vrm.springBoneManager?.joints ?? [])
    .filter(j => j.bone.name.startsWith("J_Sec_Hair"))
    .map(j => ({ settings: j.settings, stiffness: j.settings.stiffness, drag: j.settings.dragForce }));

  // Retrouver le repère du modèle au repos même si un profil est appliqué en pleine animation.
  const hairRoot = new Group();
  hairRoot.name = "Mika · attaches";
  hairRoot.applyMatrix4(base.skeleton.boneInverses[index]);
  head.add(hairRoot);
  const trim = new MeshStandardMaterial({ vertexColors: true, roughness: 0.67, metalness: 0.06, side: DoubleSide });
  let currentLocks: Lock[] = [];
  let jewel: Mesh | null = null;
  let style = -1, low = false, accessory = -1, length = 0, mass = 0.16;
  const target = new Vector2(), turn = new Vector2(), speed = new Vector2();
  const orientation = new Quaternion(), previous = new Quaternion(), angles = new Euler();
  let started = false;

  function clearLocks() {
    for (const { mesh } of currentLocks) {
      mesh.removeFromParent();
      mesh.geometry.dispose();
      mesh.skeleton.dispose();
    }
    currentLocks = [];
    started = false;
    turn.set(0, 0);
    speed.set(0, 0);
  }

  return {
    apply(profile: ProfilMika) {
      const p = profile.aspect;
      const isLow = [2, 3, 5].includes(p.coiffure) && [1, 2].includes(p.parure);
      const changeJewel = accessory !== p.parure || (style === 2) !== (p.coiffure === 2);
      if (style !== p.coiffure || low !== isLow) {
        if (style !== p.coiffure) {
          if (base.geometry !== original) base.geometry.dispose();
          base.geometry = hairBase(base, original, p.coiffure, index);
          base.updateMorphTargets();
        }
        style = p.coiffure;
        low = isLow;
        clearLocks();
        currentLocks = locks(style, low, hair, trim);
        for (const { mesh } of currentLocks) hairRoot.add(mesh);
      }
      if (changeJewel) {
        jewel?.removeFromParent();
        jewel?.geometry.dispose();
        accessory = p.parure;
        jewel = accessory < 4 ? new Mesh(ornament(accessory, style === 2), trim) : null;
        if (jewel) {
          jewel.name = "Mika · parure";
          // Les parures ont pour origine l'articulation de la tête au repos.
          jewel.position.setFromMatrixPosition(base.skeleton.boneInverses[index].clone().invert());
          hairRoot.add(jewel);
        }
      }
      mass = profile.cheveux;
      length = p.longueur;
      const tint = new Color(HAIR_COLORS[p.cheveux]);
      for (const dye of dyes) dye.dye(tint);
      base.morphTargetInfluences![0] = 1 - length;
      for (const lock of currentLocks) lock.mesh.morphTargetInfluences![0] = 1 - length;
      // Sur les mèches d'origine, la masse règle l'inertie des ressorts de three-vrm.
      for (const spring of springs) {
        spring.settings.stiffness = spring.stiffness * Math.sqrt(0.16 / mass) * (1.3 - 0.3 * length);
        spring.settings.dragForce = MathUtils.clamp(spring.drag * (1.16 - mass), 0.1, 0.95);
      }
    },
    /** Les mèches ajoutées retardent leur virage en fonction de la masse et de la longueur. */
    update(dt: number) {
      if (!currentLocks.length || style === 5 || !(dt > 0)) return;
      hairRoot.getWorldQuaternion(orientation);
      if (started) {
        angles.setFromQuaternion(previous.invert().multiply(orientation), "YXZ");
        const response = (style === 4 ? 0.043 : 0.067) * (0.55 + 0.45 * length) / dt;
        target.set(-angles.x * response, (angles.y - angles.z) * response).clampScalar(-0.23, 0.23);
      } else {
        target.set(0, 0);
        started = true;
      }
      previous.copy(orientation);
      const k = 86 * 0.16 / mass;
      for (let left = Math.min(0.1, dt); left > 0; left -= 0.01) {
        const step = Math.min(left, 0.01);
        speed.multiplyScalar(1 - 1.5 * Math.sqrt(k) * step).addScaledVector(target, k * step).addScaledVector(turn, -k * step);
        turn.addScaledVector(speed, step);
      }
      for (const { joint, tip, side } of currentLocks) {
        joint.rotation.set(turn.x * 0.62, side * turn.x * 0.15, turn.y * 0.62);
        tip.rotation.set(turn.x * 0.38, 0, turn.y * 0.38);
      }
    },
    dispose() {
      clearLocks();
      jewel?.geometry.dispose();
      hairRoot.removeFromParent();
      trim.dispose();
      if (base.geometry !== original) base.geometry.dispose();
      base.geometry = original;
      base.morphTargetInfluences = undefined;
      base.morphTargetDictionary = undefined;
      for (const dye of dyes) dye.restore();
      for (const spring of springs) {
        spring.settings.stiffness = spring.stiffness;
        spring.settings.dragForce = spring.drag;
      }
    },
  };
}
