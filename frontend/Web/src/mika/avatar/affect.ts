/**
 * L'humeur dans le corps — jumeau de `Affect.kt` (Android) : la valence et l'arousal de chaque émotion (les P et A
 * des ancres PAD du serveur), qui pèsent le choix d'une attente selon l'humeur qu'un clip déclare, règlent son tempo
 * et la durée où elle est tenue. Pur.
 */
import type { ClipEntry } from "./clipManifest";

export const VALENCE: Readonly<Record<string, number>> = {
  neutral: 0,
  happy: 0.8, excited: 0.7, love: 0.9, proud: 0.7, grateful: 0.7, playful: 0.7, amused: 0.7, hopeful: 0.6, relieved: 0.5,
  sad: -0.7, angry: -0.6, scared: -0.7, disgusted: -0.7, frustrated: -0.5, lonely: -0.7, anxious: -0.5, bored: -0.3,
  jealous: -0.5,
  surprised: 0.1, thinking: 0.1, confused: -0.2, embarrassed: -0.3, nostalgic: 0.2, dreamy: 0.4, determined: 0.4,
  mischievous: 0.5, curious: 0.4, melancholic: -0.5,
};

export const AROUSAL: Readonly<Record<string, number>> = {
  neutral: 0,
  happy: 0.3, excited: 0.9, love: 0.4, proud: 0.3, grateful: 0.1, playful: 0.6, amused: 0.4, hopeful: 0.2, relieved: -0.3,
  sad: -0.3, angry: 0.8, scared: 0.7, disgusted: 0.3, frustrated: 0.6, lonely: -0.4, anxious: 0.6, bored: -0.6,
  jealous: 0.5,
  surprised: 0.8, thinking: 0.1, confused: 0.3, embarrassed: 0.4, nostalgic: -0.2, dreamy: -0.3, determined: 0.5,
  mischievous: 0.5, curious: 0.5, melancholic: -0.5,
};

const AFFINITY_GAIN = 1.5;
const AFFINITY_MIN = 0.15;
const AFFINITY_MAX = 2.5;
const TEMPO_GAIN = 0.12;
const TEMPO_MIN = 0.85;
const TEMPO_MAX = 1.15;
const HOLD_GAIN = 0.35;
const HOLD_MIN = 0.6;
const HOLD_MAX = 1.4;

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** Un clip qui déclare son humeur est favorisé quand elle s'accorde, raréfié sinon — jamais impossible. */
export function clipAffinity(entry: ClipEntry, emotion: string, intensity: number): number {
  const a = entry.arousal ?? 0;
  const v = entry.valence ?? 0;
  if (a === 0 && v === 0) return 1;
  const s = clamp(intensity, 0, 1);
  const match = a * (AROUSAL[emotion] ?? 0) * s + v * (VALENCE[emotion] ?? 0) * s;
  return clamp(1 + AFFINITY_GAIN * match, AFFINITY_MIN, AFFINITY_MAX);
}

export function timeScale(emotion: string, intensity: number): number {
  return clamp(1 + TEMPO_GAIN * (AROUSAL[emotion] ?? 0) * clamp(intensity, 0, 1), TEMPO_MIN, TEMPO_MAX);
}

export function holdScale(emotion: string, intensity: number): number {
  return clamp(1 - HOLD_GAIN * (AROUSAL[emotion] ?? 0) * clamp(intensity, 0, 1), HOLD_MIN, HOLD_MAX);
}
