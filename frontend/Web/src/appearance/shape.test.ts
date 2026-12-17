import { VRMUtils, type VRM } from "@pixiv/three-vrm";
import { freeModel } from "./shapeFixture";
import type { ShaderMaterial, SkinnedMesh } from "three";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { newProfile, segments, ZONES } from "./profile";
import { createShape } from "./shape";

describe("L'atelier sur le VRM libre", () => {
  let vrm: VRM;
  const meshes = new Map<string, SkinnedMesh>();
  function mesh(part: string) {
    return meshes.get(part)!;
  }
  function shader(part: string) {
    const m = mesh(part).material;
    return (Array.isArray(m) ? m[0] : m) as ShaderMaterial;
  }
  function vertices(part: string, key = "position") {
    return mesh(part).geometry.getAttribute(key).array;
  }
  beforeAll(async () => {
    vrm = await freeModel();
    vrm.scene.traverse(obj => {
      const node = obj as SkinnedMesh;
      if (!node.isSkinnedMesh) return;
      const material = Array.isArray(node.material) ? node.material[0] : node.material;
      meshes.set(material.name.split("_")[3], node);
    });
  });
  afterAll(() => { if (vrm) VRMUtils.deepDispose(vrm.scene); });

  it("applique chaque zone puis retrouve exactement la pose initiale sans cumuler les déformations", () => {
    const shape = createShape(vrm);
    const head = vrm.humanoid.getRawBoneNode("head")!;
    try {
      shape.apply(newProfile());
      const parts = ["Body", "Tops", "Bottoms", "Shoes"];
      const before = parts.map(part => vertices(part).slice());
      const base = head.scale.x;
      for (const zone of ZONES) for (const index of segments(zone, "both")) {
        const p = newProfile();
        p.tissus[index].volume = 1.58;
        shape.apply(p);
        if (index === 10) expect(head.scale.x).toBeGreaterThan(base);
        else expect(parts.some((part, i) => vertices(part).some((n, k) => Math.abs(n - before[i][k]) > .0001)), zone[0]).toBe(true);
      }
      shape.apply(newProfile());
      expect(head.scale.x).toEqual(base);
      for (const [i, part] of parts.entries()) expect(vertices(part)).toEqual(before[i]);
    } finally {
      shape.dispose();
    }
  });

  it("conserve l'animation du visage et le squelette en changeant les expressions et la tenue", () => {
    const p = newProfile();
    const skin = mesh("Face");
    const start = vertices("Face").slice();
    const blink = skin.morphTargetDictionary!.Fcl_EYE_Close;
    const initialShader = shader("Face").vertexShader;
    const shape = createShape(vrm);
    try {
      skin.morphTargetInfluences![blink] = .5;
      const bone = vrm.humanoid.getNormalizedBoneNode("head")!;
      const rotation = bone.quaternion.clone();
      shape.apply(p);
      const positions = vertices("Face").slice(), normals = vertices("Face", "normal").slice();
      Object.assign(p.aspect, { taille: 1.12, sourire: 3, intensiteSourire: 1, nez: 5, ouverture: 1, taches: true });
      shape.apply(p);
      expect(bone.quaternion.equals(rotation)).toBe(true);
      expect(vrm.scene.scale.x).toBeCloseTo(1.12);
      expect(skin.morphTargetInfluences![blink]).toBe(.5);
      expect(vertices("Face")).not.toEqual(positions);
      expect(vertices("Face", "normal")).not.toEqual(normals);
      const smile = vertices("Face", "mikaSmile").slice();
      p.aspect.inverserSourire = true;
      shape.apply(p);
      expect(vertices("Face", "mikaSmile")).not.toEqual(smile);
      expect(shader("Face").vertexShader).toContain("transformed += mikaSmile");
      expect(shader("Face").uniforms.mikaStyle.value).toBe(1);
      expect(shader("Tops").fragmentShader).toContain("material.diffuseColor = pigment(");
      p.aspect.motif = 1;
      p.aspect.jupe = 2;
      shape.apply(p);
      expect(shader("Tops").uniforms.mikaStyle.value).toBe(1);
      expect(shader("Bottoms").uniforms.mikaStyle.value).toBe(2);
      expect(shader("Body").uniforms.mikaStyle.value).toBe(2);
      expect(vertices("Body").every(Number.isFinite)).toBe(true);
      expect(vertices("Face").every(Number.isFinite)).toBe(true);
    } finally {
      skin.morphTargetInfluences![blink] = 0;
      shape.dispose();
    }
    expect(vertices("Face")).toEqual(start);
    expect(shader("Face").vertexShader).toBe(initialShader);
    expect(skin.geometry.hasAttribute("mikaSmile")).toBe(false);
  });
});
