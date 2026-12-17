/** Format d'échange avec l'atelier Unity (ProfilMika.cs). Les indices suivent le squelette de mika-libre. */
export interface Aspect {
  taille: number; ovale: number; ouverture: number; ecart: number; longueur: number;
  teint: number; iris: number; cheveux: number; parure: number; veste: number; motif: number; jupe: number;
  taches: boolean; ensemble: number; coloris: number; coiffure: number; nez: number; sourire: number;
  projectionNez: number; largeurNez: number; intensiteSourire: number; inverserSourire: boolean;
}
export interface Tissu {
  volume: number; graisse: number; muscle: number; souplesse: number; facteurMasse: number; hauteur: number;
}
export interface ProfilMika {
  tissus: Tissu[]; cheveux: number; liberte: number; ecartPoitrine: number; aspect: Aspect;
}
export interface Wardrobe {
  version: 1;
  revision: number;
  active: ProfilMika | null;
  slots: (ProfilMika | null)[];
}
// Nom, indices gauche et droit (0 si central), graisse, muscle et masse par segment en kg.
export const ZONES = [
  ["Bassin", 1, 0, .44, .42, 6.2], ["Fesses", 115, 116, .47, .44, 1.2], ["Ventre", 2, 0, .43, .39, 6],
  ["Thorax", 4, 0, .2, .55, 9.3], ["Poitrine", 5, 7, .69, .16, .42], ["Cou", 9, 0, .14, .58, 1.05],
  ["Tête", 10, 0, .12, .29, 4.2], ["Bras", 58, 77, .26, .58, 1.57], ["Avant-bras", 59, 78, .18, .68, .90],
  ["Mains", 60, 79, .18, .50, .34], ["Cuisses", 95, 105, .38, .51, 6], ["Mollets", 102, 112, .22, .62, 2.67],
  ["Pieds", 103, 113, .14, .43, .85],
] as const;
export type Zone = (typeof ZONES)[number];
export type Side = "left" | "both" | "right";

export function segments([, left, right]: Zone, side: Side): number[] {
  return !right || side === "left" ? [left] : side === "right" ? [right] : [left, right];
}

export function neutralTissue([, , , graisse, muscle]: Zone): Tissu {
  return { volume: 1, graisse, muscle, souplesse: .62, facteurMasse: 1, hauteur: 0 };
}

/** Même répartition que dans Anatomie.MasseTotale. Les deux zones ajoutées suivent aussi le bassin. */
export function modelMass(p: ProfilMika): number {
  function factor(t: Tissu, zone: Zone) {
    const density = 1 + .09 * (t.muscle - zone[4]) - .10 * (t.graisse - zone[3]);
    return density * t.volume * t.facteurMasse;
  }
  const pelvis = factor(p.tissus[1], ZONES[0]);
  let total = 0;
  for (const zone of ZONES) for (const i of segments(zone, "both")) {
    total += zone[5] * factor(p.tissus[i], zone) * (i === 115 || i === 116 ? pelvis : 1);
  }
  return p.cheveux + total * p.aspect.taille ** 3;
}

export function newProfile(): ProfilMika {
  const tissus: Tissu[] = Array.from({ length: 117 }, () =>
    ({ volume: 0, graisse: 0, muscle: 0, souplesse: 0, facteurMasse: 0, hauteur: 0 }));
  for (const zone of ZONES) for (const i of segments(zone, "both")) tissus[i] = neutralTissue(zone);
  return {
    tissus, cheveux: .16, liberte: 0, ecartPoitrine: 0,
    aspect: { taille: 1, ovale: 1, ouverture: 0, ecart: 0, longueur: .18, teint: 0, iris: 0, cheveux: 0,
      parure: 3, veste: 0, motif: 3, jupe: 3, taches: false, ensemble: 0, coloris: 0, coiffure: 0,
      nez: 0, sourire: 0, projectionNez: 0, largeurNez: 0, intensiteSourire: 0, inverserSourire: false },
  };
}

export function setTissue(profile: ProfilMika, zone: Zone, side: Side, key: keyof Tissu, value: number): void {
  for (const i of segments(zone, side)) {
    const t = profile.tissus[i];
    t[key] = value;
    if (key === "muscle") t.graisse = Math.min(t.graisse, +(1 - value).toFixed(4));
    if (key === "graisse") t.muscle = Math.min(t.muscle, +(1 - value).toFixed(4));
  }
}

/** N'accepte que des valeurs primitives attendues. Un profil de l'ancien squelette peut omettre les deux dernières zones. */
export function importProfile(raw: unknown): ProfilMika {
  const fail = (): never => { throw new Error("Ce fichier ne contient pas un profil Multiverse compatible."); };
  const read = <T extends object>(out: T, source: unknown, limits: Partial<Record<keyof T, readonly [number, number]>>) => {
    if (!source || typeof source !== "object" || Array.isArray(source)) return fail();
    for (const key of Object.keys(out) as (keyof T)[]) {
      if (!Object.prototype.hasOwnProperty.call(source, key)) continue;
      const v = (source as T)[key];
      if (typeof out[key] === "boolean") {
        if (typeof v !== "boolean") return fail();
      } else {
        const [min, max] = limits[key] ?? [0, 1];
        if (typeof v !== "number" || !Number.isFinite(v)) return fail();
        // Unity peut écrire par exemple 1.58000004 pour la borne 1.58f. Comparer les flottants
        // dans leur précision d'origine puis rétablir les bornes attendues par le serveur.
        if (v < min || v > max) {
          const edge = v < min ? min : max;
          if (Number.isInteger(edge) || Math.fround(v) !== Math.fround(edge)) return fail();
          Object.assign(out, { [key]: edge });
          continue;
        }
      }
      out[key] = v;
    }
  };
  if (!raw || typeof raw !== "object") return fail();
  const data = raw as Partial<ProfilMika>;
  if (!Array.isArray(data.tissus) || ![115, 117].includes(data.tissus.length)) return fail();
  const p = newProfile();
  const scalars = { cheveux: p.cheveux, liberte: p.liberte, ecartPoitrine: p.ecartPoitrine };
  read(scalars, data.cheveux === 0 ? { ...data, cheveux: p.cheveux } : data,
    { cheveux: [.05, .40], ecartPoitrine: [-.024, .024] });
  Object.assign(p, scalars);
  const signed = [-1, 1] as const;
  // ProfilMika.Ouvrir utilise l'apparence initiale pour les sauvegardes de morphologie seule.
  if (data.aspect != null && data.aspect.taille !== 0) read(p.aspect, data.aspect, {
    taille: [.88, 1.12], ovale: signed, ouverture: signed, ecart: signed, projectionNez: signed, largeurNez: signed,
    teint: [0, 5], iris: [0, 5], cheveux: [0, 11], parure: [0, 4], veste: [0, 11], motif: [0, 3], jupe: [0, 3],
    ensemble: [0, 3], coloris: [0, 5], coiffure: [0, 5], nez: [0, 5], sourire: [0, 5],
  });
  const a = p.aspect;
  if (![a.teint, a.iris, a.cheveux, a.parure, a.veste, a.motif, a.jupe, a.ensemble, a.coloris,
    a.coiffure, a.nez, a.sourire].every(Number.isInteger)) return fail();
  for (const zone of ZONES) for (const i of segments(zone, "both")) {
    if (i >= data.tissus.length) continue;
    if (!data.tissus[i]?.volume) return fail();
    const t = p.tissus[i];
    read(t, data.tissus[i], { volume: [.68, 1.58], facteurMasse: [0, 2], hauteur: [-.01, .01] });
    if (t.facteurMasse === 0) t.facteurMasse = 1;
    if (t.facteurMasse < .5 || t.muscle + t.graisse > 1.0000001) return fail();
  }
  return p;
}
