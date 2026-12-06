/**
 * La machine à états du corps — jumeau de `BodyStateMachine.kt` (Android), sur `Animator`.
 *
 * États : attente (un tirage pondéré parmi les clips « idle », chacun tenu un moment), parole (le même tirage parmi
 * les clips « talk »), geste (joué une fois, il rend la main avant sa fin), sommeil. Le tirage tient compte de
 * l'humeur (`affect.ts`) ; chaque choix repart d'une image au hasard, à une vitesse tirée à ±7 %, et un clip sur deux
 * est son jumeau en miroir : la même attente ne revient jamais tout à fait pareille. Une émotion peut remplacer
 * l'attente par une posture (épaules tombantes pour la tristesse…). On s'endort par un bâillement, on se réveille
 * par un étirement. Pur ; le hasard est injecté.
 */
import { holdScale, clipAffinity, timeScale as affectTimeScale } from "./affect";
import type { Animator } from "./animator";
import { byCategory, type ClipManifest } from "./clipManifest";
import { baseName, MIRROR_SUFFIX, type MotionClip } from "./motionClip";

export type BodyState = "idle" | "talking" | "gesture" | "sleeping";

export const FADE_VARIATION = 0.6;
export const FADE_TO_TALKING = 0.4;
export const FADE_TO_IDLE = 0.5;
export const FADE_GESTURE_IN = 0.25;
export const FADE_GESTURE_OUT = 0.45;
export const FADE_GESTURE_INTERRUPT = 0.2;
export const FADE_TO_SLEEP = 1.2;
export const FADE_SLEEP_SWAP = 1.0;
export const FADE_WAKE = 1.0;
export const FADE_START = 0.5;
export const DEFAULT_HOLD_IDLE: [number, number] = [8, 16];
export const DEFAULT_HOLD_TALKING: [number, number] = [4, 9];
export const SPEECH_SETTLE_S = 0.7;
export const SLEEP_YAWN_CLIP = "gesture_yawn";
export const WAKE_STRETCH_CLIP = "gesture_stretch";
const TEMPO_EASE = 2.0;
const BASE_TEMPO_JITTER = 0.07;
const GESTURE_TEMPO_JITTER = 0.1;
const SLEEP_TIMESCALE: Readonly<Record<string, number>> = { light_sleep: 1.0, rem: 0.85, deep_sleep: 0.6 };

export class BodyMachine {
  state: BodyState = "idle";
  private started = false;
  private speaking = false;
  private sleepPhase = "awake";

  private currentName: string | null = null;
  private currentTimeScale = 1;
  private holdTimer = 0;
  private holdDuration = 10;

  private gestureFadeOut = FADE_GESTURE_OUT;
  private gestureHoldRemaining: number | null = null;
  private queuedGesture: string | null = null;
  private sleepAfterGesture = false;

  /** La posture d'émotion en cours, telle qu'elle a été résolue (un clip absent vaut null). */
  idleVariant: string | null = null;

  private affectEmotion = "neutral";
  private affectIntensity = 0.5;
  private tempoTarget = 1;
  private tempo = 1;
  private pickTempo = 1;
  private settleRemaining: number | null = null;

  constructor(
    private readonly manifest: ClipManifest,
    private readonly clips: (name: string) => MotionClip | undefined,
    private readonly animator: Animator,
    private readonly random: () => number = Math.random,
  ) {}

  get currentClip(): string | null {
    return this.currentName;
  }

  start(): void {
    if (this.started) return;
    this.started = true;
    if (this.sleepPhase !== "awake") this.enterSleeping(FADE_START);
    else this.enterBase(this.speaking ? "talking" : "idle", FADE_START);
  }

  update(dt: number): void {
    if (!this.started) return;
    switch (this.state) {
      case "idle":
      case "talking": {
        if (this.settleRemaining !== null) {
          const left = this.settleRemaining - dt;
          this.settleRemaining = left <= 0 ? null : left;
          if (left <= 0 && !this.speaking && this.state === "talking") {
            this.enterBase("idle", FADE_TO_IDLE);
            this.updateTempo(dt);
            return;
          }
        }
        this.holdTimer += dt;
        if (this.holdTimer >= this.holdDuration) this.enterBase(this.state, FADE_VARIATION);
        this.updateTempo(dt);
        return;
      }
      case "gesture":
        this.updateGesture(dt);
        return;
      case "sleeping":
        return;
    }
  }

  setSpeaking(on: boolean): void {
    if (on === this.speaking) return;
    this.speaking = on;
    if (!this.started || this.state === "sleeping" || this.state === "gesture") return;
    if (on) {
      this.settleRemaining = null;
      if (this.state !== "talking") this.enterBase("talking", FADE_TO_TALKING);
      return;
    }
    this.settleRemaining = SPEECH_SETTLE_S;
  }

  setSleepPhase(phase: string): void {
    if (phase === this.sleepPhase) return;
    const prev = this.sleepPhase;
    this.sleepPhase = phase;
    if (!this.started) return;
    if (phase === "awake") {
      if (this.state === "gesture") {
        this.sleepAfterGesture = false;
        return;
      }
      const stretch = this.variant(WAKE_STRETCH_CLIP);
      if (stretch !== null && !this.speaking) {
        this.sleepAfterGesture = false;
        this.startGesture(stretch, FADE_WAKE);
        return;
      }
      this.enterBase(this.speaking ? "talking" : "idle", FADE_WAKE);
      return;
    }
    this.queuedGesture = null;
    if (prev === "awake" && (this.state === "idle" || this.state === "talking")) {
      const yawn = this.variant(SLEEP_YAWN_CLIP);
      if (yawn !== null && !this.speaking) {
        this.settleRemaining = null;
        this.sleepAfterGesture = true;
        this.startGesture(yawn, this.entry(yawn)?.fadeIn ?? FADE_GESTURE_IN);
        return;
      }
    }
    this.gestureHoldRemaining = null;
    this.sleepAfterGesture = false;
    this.enterSleeping(prev === "awake" ? FADE_TO_SLEEP : FADE_SLEEP_SWAP);
  }

  /** Remplace l'attente par une posture d'émotion ; `null` rend l'attente normale. */
  setIdleVariant(name: string | null): void {
    const resolved = name !== null && this.clips(name) ? name : null;
    if (resolved === this.idleVariant) return;
    this.idleVariant = resolved;
    if (this.started && this.state === "idle") this.enterBase("idle", FADE_VARIATION);
  }

  /** L'humeur : pèse les tirages, règle le tempo et la tenue. Ne provoque jamais de transition à elle seule. */
  setAffect(emotion: string, intensity: number): void {
    this.affectEmotion = emotion;
    this.affectIntensity = Math.min(1, Math.max(0, intensity));
    this.tempoTarget = affectTimeScale(emotion, this.affectIntensity);
  }

  /** Joue un geste (une fois, ou tenu un moment s'il boucle). Faux quand l'état l'interdit (sommeil…). */
  requestGesture(name: string): boolean {
    if (!this.started || this.state === "sleeping") return false;
    const chosen = this.variant(name);
    if (chosen === null) return false;
    if (this.state === "gesture") {
      if (this.currentName !== null && baseName(this.currentName) === name) return true;
      const progressed = this.animator.duration > 0 ? this.animator.time / this.animator.duration : 1;
      if (progressed >= 0.25) this.startGesture(chosen, FADE_GESTURE_INTERRUPT);
      else this.queuedGesture = chosen;
      return true;
    }
    this.settleRemaining = null;
    this.startGesture(chosen, this.entry(chosen)?.fadeIn ?? FADE_GESTURE_IN);
    return true;
  }

  /** Le poids de tirage d'un clip sous l'humeur du moment. */
  poolWeight(name: string): number {
    const e = this.entry(name);
    if (!e) return 1;
    return e.weight * clipAffinity(e, this.affectEmotion, this.affectIntensity);
  }

  // ── interne ───────────────────────────────────────────────────────

  private entry(name: string) {
    return this.manifest.clips.get(baseName(name));
  }

  /** Le clip ou son jumeau en miroir, à pile ou face (sauf `mirror: false`). */
  private variant(name: string): string | null {
    if (!this.clips(name)) return null;
    const twin = name + MIRROR_SUFFIX;
    return this.entry(name)?.mirror !== false && this.clips(twin) && this.random() < 0.5 ? twin : name;
  }

  private updateTempo(dt: number): void {
    this.tempo += (this.tempoTarget - this.tempo) * Math.min(1, dt * TEMPO_EASE);
    this.animator.timeScale = this.currentTimeScale * this.tempo * this.pickTempo;
  }

  private updateGesture(dt: number): void {
    if (this.currentName === null) {
      this.finishGesture();
      return;
    }
    if (this.gestureHoldRemaining !== null) {
      this.gestureHoldRemaining -= dt;
      if (this.gestureHoldRemaining <= 0) this.finishGesture();
      return;
    }
    if (this.animator.remaining <= this.gestureFadeOut || this.animator.finished) this.finishGesture();
  }

  /**
   * Un geste tenu (une boucle, la main au menton) se lâche à l'image suivante : propre au web (ADR 0338), où la
   * réflexion qui l'a fait naître peut finir avant sa tenue.
   */
  releaseHeld(): void {
    if (this.state === "gesture" && this.gestureHoldRemaining !== null) this.gestureHoldRemaining = 0;
  }

  private finishGesture(): void {
    if (this.sleepAfterGesture) {
      this.sleepAfterGesture = false;
      if (this.sleepPhase !== "awake") {
        this.queuedGesture = null;
        this.gestureHoldRemaining = null;
        this.enterSleeping(FADE_TO_SLEEP);
        return;
      }
    }
    const queued = this.queuedGesture;
    this.queuedGesture = null;
    if (queued !== null) {
      this.startGesture(queued, this.entry(queued)?.fadeIn ?? FADE_GESTURE_IN);
      return;
    }
    this.enterBase(this.speaking ? "talking" : "idle", this.gestureFadeOut);
  }

  private startGesture(name: string, fadeIn: number): void {
    this.state = "gesture";
    const e = this.entry(name);
    this.gestureFadeOut = e?.fadeOut ?? FADE_GESTURE_OUT;
    const loops = e?.loop === true;
    this.play(name, fadeIn, !loops, (e?.timeScale ?? 1) * this.jitter(GESTURE_TEMPO_JITTER));
    this.gestureHoldRemaining = loops ? this.sample(e?.hold ?? [3.5, 5.5]) : null;
  }

  private enterBase(target: "idle" | "talking", fade: number): void {
    this.state = target;
    this.gestureHoldRemaining = null;
    this.settleRemaining = null;
    const name = this.pickBaseClip(target);
    if (name === null) return;
    this.pickTempo = this.jitter(BASE_TEMPO_JITTER);
    this.play(name, fade, false, 1, true);
    this.updateTempo(0);
    this.holdTimer = 0;
    const fallback = target === "talking" ? DEFAULT_HOLD_TALKING : DEFAULT_HOLD_IDLE;
    this.holdDuration = this.sample(this.entry(name)?.hold ?? fallback) * holdScale(this.affectEmotion, this.affectIntensity);
  }

  private enterSleeping(fade: number): void {
    if (this.sleepPhase === "awake") return;
    this.state = "sleeping";
    this.settleRemaining = null;
    this.pickTempo = 1;
    const cfg = this.manifest.sleep.get(this.sleepPhase);
    const name =
      (cfg && this.clips(cfg.clip) ? cfg.clip : null) ??
      byCategory(this.manifest, "idle").find((n) => this.clips(n)) ??
      null;
    if (name === null) return;
    this.play(name, fade, false, cfg?.timeScale ?? SLEEP_TIMESCALE[this.sleepPhase] ?? 1);
  }

  private pickBaseClip(target: "idle" | "talking"): string | null {
    if (target === "idle" && this.idleVariant !== null) {
      const v = this.variant(this.idleVariant);
      if (v !== null) return v;
    }
    let pool = byCategory(this.manifest, target === "talking" ? "talk" : "idle");
    if (!pool.length && target === "talking") pool = byCategory(this.manifest, "idle");
    pool = pool.filter((n) => this.clips(n));
    const spontaneous = pool.filter((n) => (this.entry(n)?.weight ?? 1) > 0);
    if (!spontaneous.length) return this.currentName ?? pool[0] ?? null;
    const current = this.currentName !== null ? baseName(this.currentName) : null;
    const others = spontaneous.filter((n) => n !== current);
    const usable = others.length ? others : spontaneous;
    const weights = usable.map((n) => this.poolWeight(n));
    let r = this.random() * weights.reduce((s, w) => s + w, 0);
    for (let i = 0; i < usable.length; i++) {
      r -= weights[i];
      if (r <= 0) return this.variant(usable[i]);
    }
    return this.variant(usable[usable.length - 1]);
  }

  private play(name: string, fade: number, once: boolean, timeScale: number, randomPhase = false): void {
    const clip = this.clips(name);
    if (!clip) return;
    this.currentTimeScale = timeScale;
    const e = this.entry(name);
    const loop = !once && (clip.loop || e?.category !== "gesture" || e?.loop === true);
    const at = randomPhase && loop ? this.random() * clip.duration : 0;
    this.animator.play(clip, fade, at, loop, timeScale);
    this.currentName = name;
  }

  private sample(range: readonly [number, number]): number {
    return range[0] + this.random() * Math.max(0, range[1] - range[0]);
  }

  /** 1 ± amount, centré. */
  private jitter(amount: number): number {
    return 1 + amount * (2 * this.random() - 1);
  }
}
