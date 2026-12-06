/**
 * Le débit d'une réplique — jumeau d'`Utterance.kt` (Android). Pur et minuscule : le chat le lit pour faire attendre
 * une bulle derrière ses trois points tant qu'elle dit la précédente, sans charger le reste de sa VRM.
 */

/** Le débit d'une parole posée, et celui d'une longue réponse qui accélère (caractères par seconde). */
export const SPEAKING_CPS = 16;
export const MAX_CPS = 34;
/** La durée visée d'une réplique : au-delà, elle accélère jusqu'à `MAX_CPS`. */
const TARGET_SECONDS = 7;
/** Le silence entre deux répliques à la suite (s). */
export const UTTERANCE_GAP_S = 0.35;
/** Le temps qu'une réplique dite jusqu'au bout tient encore la bouche, avant de se fermer (s). */
export const SPEECH_TAIL_S = 0.15;

export function charsPerSecond(length: number): number {
  return Math.min(MAX_CPS, Math.max(SPEAKING_CPS, length / TARGET_SECONDS));
}

/** Le temps de dire `text` (s), tel que la bulle le montre. */
export function speechSeconds(text: string): number {
  return text.length / charsPerSecond(text.length);
}
