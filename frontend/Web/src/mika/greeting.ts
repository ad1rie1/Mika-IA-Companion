/**
 * Ses retrouvailles — jumeau d'`AvatarDirector.greeting` (Android) : à la mesure de l'absence, et de son humeur.
 * Pur, sauf `watchGreetings` (la visibilité de la page et le stockage local).
 *
 * Moins de 20 min : rien. Moins de 6 h, ou dans la même demi-journée : elle lève les yeux et hoche la tête. Au-delà
 * (après sa nuit, au retour de vacances), ou jamais vue : un coucou de la main. Ainsi, au plus un coucou par
 * demi-journée. Blessée ou fâchée, pas de coucou joyeux ; fatiguée, il se réduit au hochement.
 */
import { emotionCategory } from "./labels";
import type { MikaState } from "./state";

export type Greeting = "none" | "nod" | "wave";

export const NOD_AFTER_MS = 20 * 60_000;
export const WAVE_AFTER_MS = 6 * 3_600_000;
/** Avant cette heure, la nuit compte encore avec la veille au soir. */
export const NIGHT_END_HOUR = 5;
/** Une émotion négative au moins aussi marquée : un hochement, pas un coucou. */
export const COLD_GREETING_INTENSITY = 0.4;
/** L'énergie sous laquelle elle a l'air fatiguée (`view.ts::TIRED_ENERGY`). */
const TIRED_ENERGY = 0.3;

/** La demi-journée d'un instant, en heure locale : la nuit compte avec la veille au soir. */
function halfDay(wallMs: number): string {
  const t = new Date(wallMs - NIGHT_END_HOUR * 3_600_000);
  return `${t.getFullYear()}-${t.getMonth()}-${t.getDate()}-${t.getHours() < 12 - NIGHT_END_HOUR ? "am" : "pm"}`;
}

/** Le salut que vaut l'absence ; une horloge qui recule se lit comme une absence nulle. */
export function greetingAfter(lastSeenMs: number | null, nowMs: number): Greeting {
  if (lastSeenMs === null) return "wave";
  const away = nowMs - lastSeenMs;
  if (away < NOD_AFTER_MS) return "none";
  if (away < WAVE_AFTER_MS || halfDay(lastSeenMs) === halfDay(nowMs)) return "nod";
  return "wave";
}

/** Le salut que son humeur permet : blessée ou fâchée, ou fatiguée, le coucou devient un hochement ; endormie, rien. */
export function allowedGreeting(greeting: Greeting, state: MikaState): Greeting {
  if (state.sleepPhase !== "awake") return "none";
  if (greeting !== "wave") return greeting;
  const mood = state.mood;
  const upset = !!mood && emotionCategory(mood.emotion) === "negative" && mood.intensity >= COLD_GREETING_INTENSITY;
  const tired = state.energy !== null && state.energy < TIRED_ENERGY;
  return upset || tired ? "nod" : "wave";
}

/** Le temps qu'on attend de savoir comment elle va (son humeur, son sommeil) avant de la faire saluer. */
const SETTLE_MS = 2500;

/**
 * Le salut à l'ouverture et à chaque retour sur la page : la dernière fois qu'on l'a vue (`key`, dans le stockage
 * local) dit l'absence ; on attend un peu que l'humeur et le sommeil arrivent du serveur, puis `greet` reçoit ce
 * que son humeur permet. La page cachée note l'heure.
 */
export function watchGreetings(key: string, state: () => MikaState, greet: (g: Exclude<Greeting, "none">) => void): void {
  const read = (): number | null => {
    try {
      const v = Number(localStorage.getItem(key));
      return Number.isFinite(v) && v > 0 ? v : null;
    } catch {
      return null;
    }
  };
  const write = () => {
    try {
      localStorage.setItem(key, String(Date.now()));
    } catch {
      // stockage fermé : chaque ouverture vaudra des retrouvailles
    }
  };
  const arrive = () => {
    const due = greetingAfter(read(), Date.now());
    write();
    if (due === "none") return;
    window.setTimeout(() => {
      if (document.hidden) return;
      const g = allowedGreeting(due, state());
      if (g !== "none") greet(g);
    }, SETTLE_MS);
  };
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) write();
    else arrive();
  });
  addEventListener("pagehide", write);
  if (!document.hidden) arrive();
}
