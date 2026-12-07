/**
 * Ce que chaque émotion fait au corps — jumeau de `Gestures.kt` (Android). Le visage, le regard et le port de tête
 * réagissent toujours ; un geste n'est qu'un plus, jamais nécessaire :
 *  - `oneshot` : un geste joué une fois, puis retour à l'attente ;
 *  - `posture` : l'attente est remplacée par une posture (épaules tombantes, regard qui fuit…) tant qu'elle dure ;
 *  - `none` : le visage et la tête portent l'émotion seuls — c'est voulu.
 * Pur.
 */

export type GestureKind = "none" | "oneshot" | "posture";

export interface GestureMapping {
  kind: GestureKind;
  clip: string | null;
  minIntensity: number;
}

export type GestureDecision =
  | { kind: "none"; reason: string }
  | { kind: "oneshot"; clip: string }
  | { kind: "posture"; clip: string };

/** Deux gestes d'humeur ne se suivent pas de plus près. */
export const GESTURE_COOLDOWN_S = 8;
export const DEFAULT_MIN_INTENSITY = 0.6;

/**
 * Marge d'hystérésis des postures : l'humeur du serveur oscille autour de son équilibre après une impulsion, et un
 * seuil sans marge ferait entrer et sortir de la posture à chaque oscillation.
 */
export const VARIANT_HYSTERESIS = 0.08;

/** Deux émotions presque à égalité : le corps reste immobile (l'immobilité se lit ambivalente). */
export const AMBIVALENCE_RATIO = 0.85;

const none = (): GestureMapping => ({ kind: "none", clip: null, minIntensity: DEFAULT_MIN_INTENSITY });
const once = (clip: string, min: number): GestureMapping => ({ kind: "oneshot", clip, minIntensity: min });
const posture = (clip: string, min: number): GestureMapping => ({ kind: "posture", clip, minIntensity: min });

export const EMOTION_GESTURE: Readonly<Record<string, GestureMapping>> = {
  neutral: none(),
  happy: once("gesture_excited", 0.85),
  excited: once("gesture_excited", 0.55),
  love: once("gesture_love", 0.7),
  proud: once("gesture_proud", 0.7),
  grateful: once("gesture_nod", 0.7),
  playful: once("gesture_laugh", 0.75),
  amused: once("gesture_laugh", 0.65),
  hopeful: once("gesture_hopeful", 0.65),
  relieved: once("gesture_sigh", 0.7),
  sad: posture("idle_sad", 0.6),
  angry: once("gesture_angry", 0.65),
  scared: once("gesture_scared", 0.6),
  disgusted: once("gesture_headshake", 0.7),
  frustrated: once("gesture_headshake", 0.65),
  lonely: posture("idle_sad", 0.6),
  anxious: posture("idle_nervous", 0.55),
  bored: posture("idle_bored", 0.5),
  jealous: once("gesture_jealous", 0.65),
  surprised: once("gesture_surprised", 0.55),
  thinking: once("gesture_think", 0.6),
  confused: once("gesture_think", 0.7),
  embarrassed: once("gesture_bashful", 0.6),
  nostalgic: once("gesture_nostalgic", 0.65),
  dreamy: once("gesture_dreamy", 0.65),
  determined: once("gesture_determined", 0.65),
  mischievous: once("gesture_mischievous", 0.65),
  curious: once("gesture_curious", 0.7),
  melancholic: posture("idle_sad", 0.6),
};

/** Les gestes portés par la prosodie (`[SIGH]`, `[LAUGH]`) : hors délai de recharge, pas hors sommeil. */
export const CUE_GESTURE: Readonly<Record<string, string | null>> = {
  sigh: "gesture_sigh",
  laugh: "gesture_laugh",
  breath: null,
};

export interface GestureInput {
  emotion: string;
  intensity: number;
  /** Le mélange, du plus fort au plus faible. */
  blend?: ReadonlyArray<readonly [string, number]>;
  persona?: string | null;
  sleepPhase?: string;
  nowSeconds: number;
  lastOneshotAt: number | null;
  /** L'humeur a dérivé d'elle-même (pas une réponse) : les postures suivent, pas les gestes. */
  ambient?: boolean;
  /** La posture que le corps tient déjà : seule entrée de l'hystérésis. */
  activeVariant?: string | null;
}

/** L'ordre des portes est le contrat : sommeil → voix intérieure → ambivalence → table → dérive → seuil → délai. */
export function decideGesture(input: GestureInput): GestureDecision {
  if ((input.sleepPhase ?? "awake") !== "awake") return { kind: "none", reason: "asleep" };
  if (input.persona === "inner") return { kind: "none", reason: "inner_persona" };
  const blend = input.blend ?? [];
  if (blend.length >= 2 && blend[0][1] > 0 && blend[1][1] >= blend[0][1] * AMBIVALENCE_RATIO) {
    return { kind: "none", reason: "ambivalent" };
  }
  const mapping = EMOTION_GESTURE[input.emotion];
  if (!mapping || mapping.kind === "none" || !mapping.clip) return { kind: "none", reason: "unmapped" };
  if (input.ambient && mapping.kind === "oneshot") return { kind: "none", reason: "ambient_drift" };
  const threshold =
    mapping.kind === "posture" && input.activeVariant === mapping.clip
      ? mapping.minIntensity - VARIANT_HYSTERESIS
      : mapping.minIntensity;
  if (input.intensity < threshold) return { kind: "none", reason: "below_threshold" };
  const last = input.lastOneshotAt;
  if (mapping.kind === "oneshot" && last !== null && input.nowSeconds - last < GESTURE_COOLDOWN_S) {
    return { kind: "none", reason: "cooldown" };
  }
  return mapping.kind === "oneshot" ? { kind: "oneshot", clip: mapping.clip } : { kind: "posture", clip: mapping.clip };
}
