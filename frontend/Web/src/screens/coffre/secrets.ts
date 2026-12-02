/**
 * Ce que le Coffre montre d'une valeur, et combien de temps (ADR 0329) : une valeur révélée l'est `hide_after_s`
 * secondes (30 par défaut), puis masquée de nouveau ; un code 2FA, le temps qui lui reste ; une valeur copiée quitte
 * le presse-papier au bout du même délai, quand le navigateur le permet. Chaque valeur vient d'un `POST` de l'API, qui
 * l'inscrit à l'historique ; elle ne vit qu'ici, en mémoire, le temps de la montrer — ni stockage du navigateur, ni
 * cache, ni journal de la console.
 *
 * `Shown` et `Codes` sont purs (des minuteries qu'on leur donne) : ils se testent. Le battement d'une seconde qui fait
 * tourner l'anneau du code 2FA (`ticker`) n'est qu'un affichage, sans rien relire ; il ne bat que tant qu'un code se
 * montre.
 */
import type { TotpCode } from "../../api/vault";
import { copyText } from "../../shared/kit";

/** Ce qu'on donne à `Shown` pour compter le temps (le navigateur, ou un test). */
export interface Timers {
  set(run: () => void, ms: number): number;
  clear(id: number): void;
}

const browserTimers: Timers = {
  set: (run, ms) => window.setTimeout(run, ms),
  clear: (id) => window.clearTimeout(id),
};

/** La clé d'une valeur montrée : l'entrée (`12`) ou la carte (`c3`, `e12`), et sa part. */
export function secretKey(ref: string, part: "secret" | "notes" | `field:${number}` | `version:${number}`): string {
  return `${ref}|${part}`;
}

/** Les valeurs révélées, chacune masquée de nouveau après son délai (`onHide` : l'écran se redessine). */
export class Shown {
  private readonly values = new Map<string, { value: string; timer: number }>();

  constructor(
    private readonly onHide: (key: string) => void,
    private readonly timers: Timers = browserTimers,
  ) {}

  /** Montrer `value` `seconds` secondes (au moins une) ; une valeur déjà montrée repart pour un délai entier. */
  show(key: string, value: string, seconds: number): void {
    const before = this.values.get(key);
    if (before) this.timers.clear(before.timer);
    const timer = this.timers.set(() => {
      this.values.delete(key);
      this.onHide(key);
    }, Math.max(1, seconds) * 1000);
    this.values.set(key, { value, timer });
  }

  get(key: string): string | undefined {
    return this.values.get(key)?.value;
  }

  has(key: string): boolean {
    return this.values.has(key);
  }

  /** Masquer tout de suite (le bouton « Masquer », une entrée supprimée). */
  hide(key: string): void {
    const found = this.values.get(key);
    if (!found) return;
    this.timers.clear(found.timer);
    this.values.delete(key);
  }

  /** Tout masquer (la page qu'on quitte, une autre session). */
  hideAll(): void {
    for (const key of [...this.values.keys()]) this.hide(key);
  }

  get size(): number {
    return this.values.size;
  }
}

/** Les codes 2FA montrés, chacun jusqu'à la fin de sa période (le serveur dit les secondes qui lui restent). */
export class Codes {
  private readonly codes = new Map<string, { code: string; until: number; period: number }>();

  set(key: string, got: TotpCode, now: number): void {
    this.codes.set(key, { code: got.code, until: now + Math.max(0, got.remaining) * 1000, period: Math.max(1, got.period || 30) });
  }

  /** Le code et ses secondes, ou `null` : jamais lu, ou échu (il s'oublie). */
  get(key: string, now: number): { code: string; remaining: number; period: number } | null {
    const c = this.codes.get(key);
    if (!c) return null;
    const remaining = Math.ceil((c.until - now) / 1000);
    if (remaining <= 0) {
      this.codes.delete(key);
      return null;
    }
    return { code: c.code, remaining, period: c.period };
  }

  /** Les codes échus s'oublient ; rend vrai si l'un d'eux l'était (l'écran se redessine). */
  sweep(now: number): boolean {
    let gone = false;
    for (const [key, c] of this.codes) {
      if (c.until <= now) {
        this.codes.delete(key);
        gone = true;
      }
    }
    return gone;
  }

  forget(key: string): void {
    this.codes.delete(key);
  }

  get size(): number {
    return this.codes.size;
  }
}

// ── Le battement de l'anneau ─────────────────────────────────────────

const beats = new Set<() => boolean>();
let beating = 0;

/**
 * Faire battre `beat` chaque seconde tant qu'il rend vrai (un code 2FA se montre encore) : un seul battement pour toute
 * la page, qui s'arrête quand plus personne n'en a besoin. Rien n'y est relu : l'anneau et ses secondes se repeignent.
 */
export function tick(beat: () => boolean): void {
  beats.add(beat);
  start();
}

function start(): void {
  if (beating || typeof window === "undefined") return;
  beating = window.setInterval(() => {
    for (const beat of [...beats]) {
      let again = false;
      try {
        again = beat();
      } catch {
        again = false;
      }
      if (!again) beats.delete(beat);
    }
    if (!beats.size) {
      window.clearInterval(beating);
      beating = 0;
    }
  }, 1000);
}

// ── Le presse-papier ─────────────────────────────────────────────────

/** Combien de temps, au plus, on attend le retour sur la page pour vider le presse-papier (ms). */
const CLEAR_WAIT_MS = 5 * 60_000;
let clearing: { timer: number; until: number } | null = null;
let watching = false;

/** Une copie faite dans la page après la nôtre : le presse-papier n'est plus à nous, on n'y touche plus. */
function watchCopies(): void {
  if (watching || typeof document === "undefined") return;
  watching = true;
  const drop = () => {
    if (clearing) window.clearTimeout(clearing.timer);
    clearing = null;
  };
  document.addEventListener("copy", drop);
  document.addEventListener("cut", drop);
}

async function emptyClipboard(): Promise<void> {
  try {
    if (navigator.clipboard && window.isSecureContext) await navigator.clipboard.writeText("");
  } catch {
    // le navigateur ne le permet pas (la page n'a pas la main) : on n'insiste pas
  }
}

/** Vider le presse-papier dans `seconds` secondes ; si la page n'a pas la main à ce moment, à son retour (dans les
 *  cinq minutes). Rien quand le navigateur ne donne pas le presse-papier (une adresse sans https). */
function forgetLater(seconds: number): void {
  if (typeof window === "undefined" || !window.isSecureContext || !navigator.clipboard) return;
  watchCopies();
  if (clearing) window.clearTimeout(clearing.timer);
  const until = Date.now() + Math.max(1, seconds) * 1000 + CLEAR_WAIT_MS;
  const due = () => {
    if (!clearing) return;
    if (document.hasFocus()) {
      clearing = null;
      void emptyClipboard();
      return;
    }
    const back = () => {
      window.removeEventListener("focus", back);
      if (clearing && Date.now() <= clearing.until) {
        clearing = null;
        void emptyClipboard();
      }
    };
    window.addEventListener("focus", back);
  };
  clearing = { timer: window.setTimeout(due, Math.max(1, seconds) * 1000), until };
}

/**
 * Copier une valeur que l'API rend (`value` : sa promesse), puis l'oublier du presse-papier après `seconds`. Le
 * presse-papier est réservé au geste même (`ClipboardItem` et sa promesse, là où le navigateur le sait : la valeur
 * arrive après le clic) ; sinon, la valeur arrivée, par le chemin ordinaire. Un refus de l'API remonte tel quel.
 */
export async function copySecret(value: Promise<string>, seconds: number): Promise<boolean> {
  let done = false;
  const Item = (globalThis as { ClipboardItem?: typeof ClipboardItem }).ClipboardItem;
  if (Item && window.isSecureContext && navigator.clipboard?.write) {
    try {
      const item = new Item({ "text/plain": value.then((v) => new Blob([v], { type: "text/plain" })) });
      await navigator.clipboard.write([item]);
      done = true;
    } catch {
      done = false;
    }
  }
  if (!done) done = await copyText(await value);
  if (done) forgetLater(seconds);
  return done;
}

/** Copier ce qui n'est pas scellé (un identifiant, un champ en clair, un mot de passe qu'on vient de générer). */
export async function copyPlain(text: string, forgetAfter = 0): Promise<boolean> {
  const done = await copyText(text);
  if (done && forgetAfter > 0) forgetLater(forgetAfter);
  return done;
}
