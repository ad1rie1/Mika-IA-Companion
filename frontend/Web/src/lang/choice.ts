/**
 * Quelle langue parler (ADR 0380) : celle que l'installation a choisie (`MIKA_LANGUAGE`, dite par `whoami`), jamais
 * celle du navigateur. Elle doit être connue avant le premier texte : la dernière entendue se retient ici, et l'on
 * n'attend le serveur que la toute première fois. Si elle a changé depuis, la page se recharge une fois.
 */
import { read, write } from "../shared/storage";
import { language, type Language, type Phrases } from "./tr";

const KEY = "mika-language";
/** Au-delà, la première page s'ouvre sans la réponse du serveur : il la donnera à l'écran de connexion. */
const FIRST_WAIT_MS = 4000;

/** La langue que dit le serveur ; un serveur qui n'en dit rien parle français. */
export function languageOf(said: unknown): Language {
  return said === "en" ? "en" : "fr";
}

/** La dernière langue entendue ; sans stockage (navigation privée), chaque page redemande la sienne. */
function remembered(): Language | null {
  const kept = read(() => localStorage, KEY);
  return kept === null ? null : languageOf(kept);
}

const remember = (to: Language): void => write(() => localStorage, KEY, to);

/** La langue de cette page : la dernière entendue, sinon celle que le serveur dit tout de suite, sinon le français. */
export async function chosen(origin: string): Promise<Language> {
  const kept = remembered();
  if (kept) return kept;
  try {
    const resp = await fetch(`${origin}/auth/whoami`, { credentials: "include", signal: AbortSignal.timeout(FIRST_WAIT_MS) });
    const said = languageOf(((await resp.json()) as { language?: unknown }).language);
    remember(said);
    return said;
  } catch {
    return "fr";
  }
}

export async function phrasesOf(to: Language): Promise<Phrases> {
  return to === "en" ? (await import("./en")).phrases : {};
}

let started = false;

/**
 * Le serveur vient de dire sa langue (chaque `whoami`). Différente de celle de la page : au démarrage, on recharge,
 * rien n'est encore écrit ; plus tard, on la retient pour la prochaine page, un texte en cours ne se perd pas.
 */
export function heard(said: unknown, reload: () => void = () => location.reload()): void {
  const now = languageOf(said);
  const first = !started;
  started = true;
  if (now === language()) return;
  remember(now);
  if (first && remembered() === now) reload(); // non retenue, la page suivante se tromperait encore : jamais de boucle
}
