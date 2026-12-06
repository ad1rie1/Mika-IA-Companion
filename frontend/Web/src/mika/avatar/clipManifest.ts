/**
 * Le manifeste des animations (`frontend/Assets/animations/manifest.json`, servi sous `/ext/animations/`), lu tel
 * quel — jumeau de `ClipManifest.kt` (Android) : une seule source pour les poids des attentes, leurs durées, l'humeur
 * d'un clip (valence, arousal) et les fondus des gestes. Les noms sont ceux des mouvements de l'atelier. Pur.
 */

export interface ClipEntry {
  category: string;
  weight: number;
  hold: [number, number] | null;
  valence: number | null;
  arousal: number | null;
  fadeIn: number | null;
  fadeOut: number | null;
  loop: boolean | null;
  timeScale: number | null;
  /** `false` : pas de jumeau en miroir (un geste qui doit garder sa main). */
  mirror: boolean | null;
}

export interface ClipManifest {
  clips: ReadonlyMap<string, ClipEntry>;
  sleep: ReadonlyMap<string, { clip: string; timeScale: number | null }>;
}

export const EMPTY_MANIFEST: ClipManifest = { clips: new Map(), sleep: new Map() };

function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

function isObject(v: unknown): v is Record<string, unknown> {
  return !!v && typeof v === "object" && !Array.isArray(v);
}

/** Le manifeste lu ; une entrée illisible est écartée seule, un manifeste illisible est vide. */
export function parseClipManifest(raw: unknown): ClipManifest {
  if (!isObject(raw) || !isObject(raw.clips)) return EMPTY_MANIFEST;
  const clips = new Map<string, ClipEntry>();
  for (const [name, value] of Object.entries(raw.clips)) {
    if (!/^[\w.-]+$/.test(name) || !isObject(value)) continue;
    const hold = Array.isArray(value.hold) ? value.hold.map(num) : null;
    clips.set(name, {
      category: typeof value.category === "string" ? value.category : "idle",
      weight: num(value.weight) ?? 1,
      hold: hold && hold[0] !== null ? [hold[0], hold[1] ?? hold[0]] : null,
      valence: num(value.valence),
      arousal: num(value.arousal),
      fadeIn: num(value.fadeIn),
      fadeOut: num(value.fadeOut),
      loop: typeof value.loop === "boolean" ? value.loop : null,
      timeScale: num(value.timeScale),
      mirror: typeof value.mirror === "boolean" ? value.mirror : null,
    });
  }
  const sleep = new Map<string, { clip: string; timeScale: number | null }>();
  if (isObject(raw.sleep)) {
    for (const [phase, value] of Object.entries(raw.sleep)) {
      if (isObject(value) && typeof value.clip === "string") sleep.set(phase, { clip: value.clip, timeScale: num(value.timeScale) });
    }
  }
  return { clips, sleep };
}

/** Les clips d'une catégorie, triés par nom (l'ordre du tirage ne dépend pas de celui du fichier). */
export function byCategory(manifest: ClipManifest, category: string): string[] {
  return [...manifest.clips].filter(([, e]) => e.category === category).map(([n]) => n).sort();
}
