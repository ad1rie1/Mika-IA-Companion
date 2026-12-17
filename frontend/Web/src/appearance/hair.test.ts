import { describe, expect, it } from "vitest";
import { VRMUtils, type MToonMaterial } from "@pixiv/three-vrm";
import { Box3, Color, Mesh, Quaternion, SkinnedMesh, Vector3, type BufferAttribute, type InterleavedBufferAttribute } from "three";
import { createHair } from "./hair";
import { HAIR_COLORS } from "./hairPalette";
import { newProfile } from "./profile";
import { freeModel } from "./shapeFixture";

function bounds(position: BufferAttribute | InterleavedBufferAttribute) {
  const box = new Box3(), point = new Vector3();
  for (let i = 0; i < position.count; i++) box.expandByPoint(point.fromBufferAttribute(position, i));
  return box;
}

function checkGeometry(mesh: Mesh) {
  const geometry = mesh.geometry;
  const position = geometry.getAttribute("position");
  const box = bounds(position);
  expect(Number.isFinite(box.min.lengthSq() + box.max.lengthSq())).toBe(true);
  expect(box.max.x - box.min.x).toBeGreaterThan(0.03);
  expect(geometry.index?.array.every(i => i < position.count)).toBe(true);
  if (mesh instanceof SkinnedMesh) {
    const short = bounds(geometry.morphAttributes.position![0]);
    expect(short.min.y).toBeGreaterThan(box.min.y);
    const weights = geometry.getAttribute("skinWeight"), joints = geometry.getAttribute("skinIndex");
    let balanced = true;
    for (let i = 0; i < position.count; i++) {
      const sum = weights.getX(i) + weights.getY(i) + weights.getZ(i) + weights.getW(i);
      if (Math.abs(sum - 1) > 0.0001) balanced = false;
    }
    expect(balanced).toBe(true);
    expect(joints.array.every(i => i < mesh.skeleton.bones.length)).toBe(true);
  }
}

describe("Coiffures sur le modèle de Mika", () => {
  it("teint seulement la chevelure et le fond de la coupe, puis restitue tous les pigments", async () => {
    const vrm = await freeModel();
    const parts = new Map<MToonMaterial, Color>();
    vrm.scene.traverse(obj => {
      if (!(obj instanceof SkinnedMesh)) return;
      for (const mat of Array.isArray(obj.material) ? obj.material : [obj.material]) {
        parts.set(mat, mat.color.clone());
      }
    });
    const control = createHair(vrm);
    const profile = newProfile();
    try {
      expect(HAIR_COLORS.length).toBe(12);
      for (const [i, color] of HAIR_COLORS.entries()) {
        profile.aspect.cheveux = i;
        control.apply(profile);
        const tinted = [...parts].filter(([mat, before]) => !mat.color.equals(before));
        expect(tinted.map(([m]) => m.name).sort()).toEqual([
          "N00_000_00_HairBack_00_HAIR (Instance)", "N00_000_Hair_00_HAIR (Instance)",
        ]);
        for (const [mat] of tinted) {
          const pigment = new Color(mat.name.includes("HairBack") ? 0x83343c : 0x903a42);
          expect(pigment.multiply(mat.color).getHexString()).toBe(color.slice(1));
        }
      }
    } finally {
      control.dispose();
      for (const [mat, before] of parts) expect(mat.color.equals(before)).toBe(true);
      VRMUtils.deepDispose(vrm.scene);
    }
  });

  it("abaisse la queue sous le chapeau et garde le nœud attaché en le retirant", async () => {
    const vrm = await freeModel();
    const profile = newProfile();
    const control = createHair(vrm);
    profile.aspect.coiffure = 2;
    const anchor = (hat: number) => {
      profile.aspect.parure = hat;
      control.apply(profile);
      const lock = vrm.scene.getObjectByName("Mika · mèches") as SkinnedMesh;
      return lock.skeleton.bones[1].position.y;
    };
    try {
      const high = anchor(3);
      const low = anchor(1);
      expect(low).toBeLessThan(high - 0.1);
      expect(anchor(2)).toBe(low);
      expect(anchor(0)).toBe(high);
      const bow = vrm.scene.getObjectByName("Mika · parure") as Mesh;
      checkGeometry(bow);
      expect(bounds(bow.geometry.getAttribute("position")).max.y).toBeGreaterThan(0.19);
    } finally {
      control.dispose();
      VRMUtils.deepDispose(vrm.scene);
    }
  });

  it("réutilise chaque coiffure quand le curseur de longueur bouge et suit la tête en animation", async () => {
    const vrm = await freeModel();
    const profile = newProfile();
    const hairMesh = vrm.scene.getObjectByName("Hair") as SkinnedMesh;
    const original = hairMesh.geometry;
    const control = createHair(vrm);
    const pivot = vrm.scene.getObjectByName("Mika · attaches")!;
    const head = vrm.humanoid.getNormalizedBoneNode("head")!;
    for (const [style, count] of [0, 0, 1, 2, 1, 1].entries()) {
      profile.aspect.coiffure = style;
      profile.aspect.parure = style < 5 ? style : 2;
      profile.aspect.longueur = 0;
      control.apply(profile);
      const geometry = hairMesh.geometry;
      checkGeometry(hairMesh);
      const locks = pivot.children.filter(o => o instanceof SkinnedMesh);
      expect(locks.length).toBe(count);
      const ornament = pivot.children.find(o => o.name === "Mika · parure") as Mesh | undefined;
      expect(!!ornament).toBe(profile.aspect.parure !== 4);
      if (ornament) checkGeometry(ornament);
      for (const lock of locks) checkGeometry(lock);
      expect(hairMesh.morphTargetInfluences).toEqual([1]);
      profile.aspect.longueur = 1;
      control.apply(profile);
      expect(hairMesh.geometry).toBe(geometry);
      expect(hairMesh.morphTargetInfluences).toEqual([0]);
      for (let i = 0; i < 12; i++) {
        head.quaternion.setFromAxisAngle(new Vector3(0, 1, 0), i * 0.04);
        vrm.update(1 / 60);
        control.update(1 / 60);
        vrm.scene.updateMatrixWorld(true);
      }
      for (const lock of locks) {
        const joint = lock.skeleton.bones[1];
        const angle = joint.quaternion.angleTo(new Quaternion());
        if (style !== 5) expect(angle).toBeGreaterThan(0);
        expect(angle).toBeLessThan(0.3);
        expect(lock.applyBoneTransform(0, new Vector3()).toArray().every(Number.isFinite)).toBe(true);
      }
    }
    control.dispose();
    expect(hairMesh.geometry).toBe(original);
    expect(pivot.parent).toBeNull();
    VRMUtils.deepDispose(vrm.scene);
  });
});
