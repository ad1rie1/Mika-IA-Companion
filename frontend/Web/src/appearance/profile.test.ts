import { describe, expect, it } from "vitest";
import { importProfile, modelMass, newProfile, segments, setTissue, ZONES } from "./profile";

describe("échange des profils Multiverse", () => {
  it("retrouve la masse du modèle Unity en conservant la masse des cheveux quand la taille change", () => {
    const p = newProfile();
    expect(modelMass(p)).toBeCloseTo(54.81);
    p.tissus[1].volume = 1.2;
    expect(modelMass(p)).toBeCloseTo(54.81 + 8.6 * .2);
    p.aspect.taille = .9;
    p.cheveux = .35;
    expect(modelMass(p)).toBeCloseTo((54.65 + 8.6 * .2) * .9 ** 3 + .35);
  });

  it("retrouve les 21 zones du mannequin et les 96 entrées réservées", () => {
    const p = newProfile();
    const used = new Set(ZONES.flatMap(z => segments(z, "both")));
    expect(used.size).toBe(21);
    expect(p.tissus.length).toBe(117);
    p.tissus.forEach((v, i) => expect(v.volume).toBe(used.has(i) ? 1 : 0));
    const exported = JSON.parse(JSON.stringify(p));
    expect(importProfile(exported)).toEqual(p);
    expect(importProfile({ ...exported, tissus: exported.tissus.slice(0, 115) })).toEqual(p);
  });

  it("retrouve les réglages initiaux des anciennes sauvegardes et les bornes des flottants Unity", () => {
    const p = newProfile();
    const tissus = p.tissus.slice(0, 115);
    const legacy = { tissus, cheveux: 0, aspect: { taille: 0, nez: 1 } };
    expect(importProfile(legacy)).toEqual(p);
    expect(importProfile({ tissus })).toEqual(p);
    tissus[1].volume = Math.fround(1.58);
    const imported = importProfile({ tissus, cheveux: Math.fround(.4), aspect: { taille: Math.fround(.88) } });
    expect(imported.tissus[1].volume).toBe(1.58);
    expect(imported.cheveux).toBe(.4);
    expect(imported.aspect.taille).toBe(.88);
    tissus[1].volume = 1.580001;
    expect(() => importProfile(legacy)).toThrow(/profil/);
  });

  it("conserve l'asymétrie des bras hors de la valeur liée, sans dépasser 100 %", () => {
    const p = newProfile();
    setTissue(p, ZONES[7], "left", "volume", 1.4);
    setTissue(p, ZONES[7], "both", "muscle", .91);
    expect(p.tissus[58].volume).toBe(1.4);
    expect(p.tissus[77].volume).toBe(1);
    expect(p.tissus[77].graisse).toBe(.09);
    expect(p.tissus[58].graisse).toBe(.09);
    setTissue(p, ZONES[7], "right", "graisse", .65);
    expect(p.tissus[77].muscle).toBe(.35);
    expect(p.tissus[58].muscle).toBe(.91);
    expect(importProfile(p)).toEqual(p);
  });

  it("refuse avant le rendu les profils incomplets ou hors limites", () => {
    const p = newProfile();
    for (const raw of [null, [], { tissus: [] }, { tissus: new Array(117).fill({}) }, { ...p, cheveux: "3" },
      { ...p, aspect: { ...p.aspect, parure: 1.5 } }, { ...p, aspect: { ...p.aspect, coiffure: 12 } },
      { ...p, aspect: { ...p.aspect, taille: Infinity } }, { ...p, ecartPoitrine: .025 }]) {
      expect(() => importProfile(raw)).toThrow(/profil/);
    }
    p.tissus[1].graisse = 1;
    expect(() => importProfile(p)).toThrow(/profil/);
  });
});
