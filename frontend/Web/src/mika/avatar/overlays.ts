/**
 * Le souffle et la vie du corps — jumeaux de `BreathingOverlay` et `LifeOverlay` (`BodyOverlays.kt`, Android) : les
 * deux doivent rester d'accord. Ce qu'un corps vivant ne cesse jamais de faire, posé SUR le mouvement de l'atelier :
 * sans cela, une attente est une boucle de quelques secondes, et à la troisième l'œil sait quand l'épaule va plonger.
 *
 * Purs : chaque couche ajoute à `out` de petits deltas d'Euler par os, que `vrm.ts` compose dans l'ordre sur la
 * rotation locale de l'os (tangage > 0 baisse le menton, lacet > 0 tourne vers SA gauche, roulis > 0 penche le haut
 * vers sa droite). Jamais une valeur absolue : un absolu ne cohabite pas avec un mouvement. Le hasard est injecté.
 */

/** Un petit delta d'Euler (rad) à composer sur la rotation locale d'un os. */
export interface Turn {
  bone: string;
  pitch: number;
  yaw: number;
  roll: number;
}

/** Ce que les couches lisent du moment. */
export interface BodyState {
  /** « awake », « light_sleep », « rem », « deep_sleep ». */
  phase: string;
  /** L'arousal signé de l'émotion à son intensité, −1 (vidée) … 1 (survoltée) : combien le corps bouge. */
  arousal: number;
  /** 0 (fraîche) … 1 (épuisée) : un souffle plus lent, un corps plus immobile. */
  fatigue: number;
  speaking: boolean;
}

export const AWAKE = "awake";
export const SLEEP_PHASES: ReadonlySet<string> = new Set([AWAKE, "light_sleep", "rem", "deep_sleep"]);

/** Une demande ponctuelle à la respiration : une inspiration rapide avant une proposition, ou un soupir. */
export type BreathRequest = "catch" | "sigh";

function clamp(x: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, x));
}

function smooth(t: number): number {
  const x = clamp(t, 0, 1);
  return x * x * (3 - 2 * x);
}

// ── Le souffle ──────────────────────────────────────────────────────

/** Cycles par seconde au repos, avant l'arousal. ~15/min éveillée. */
export const PHASE_RATE_HZ: Readonly<Record<string, number>> = { awake: 0.25, light_sleep: 0.2, rem: 0.23, deep_sleep: 0.16 };
export const PHASE_DEPTH: Readonly<Record<string, number>> = { awake: 1.0, light_sleep: 1.3, rem: 1.15, deep_sleep: 1.5 };

/** La part du cycle passée à inspirer / où finit l'expiration (le reste est la pause après l'expiration). */
export const INHALE_END = 0.36;
export const EXHALE_END = 0.86;
/** Un souffle augmenté, rare (« soupir physiologique »), par cycle de repos. */
export const DEEP_BREATH_P = 0.07;

/** Les deltas des os à remplissage 1 (rad). */
export const BREATH_SPINE_PITCH = -0.011;
export const BREATH_CHEST_PITCH = -0.016;
export const BREATH_SHOULDER_LIFT = 0.032;
/** La part du tangage du torse que la nuque rend. */
export const NECK_COMPENSATION = 0.5;

/** Le régime de la parole : vitesse d'une prise (1/s), sa durée, jusqu'où elle remplit, et l'expiration en parlant. */
export const CATCH_RATE = 9;
export const CATCH_SECONDS = 0.32;
export const CATCH_FILL = 0.8;
export const SPEECH_EXHALE_RATE = 0.28;
export const SPEECH_FLOOR = 0.12;

/** Un soupir, écrit en clés (temps s, remplissage). */
export const SIGH: ReadonlyArray<readonly [number, number]> = [
  [0, 0],
  [1.0, 1.75],
  [1.3, 1.8],
  [3.2, -0.3],
  [4.0, 0],
];

/** La forme du souffle de repos sur un cycle, p ∈ [0, 1). */
export function breathWave(p: number): number {
  if (p < INHALE_END) return smooth(p / INHALE_END);
  if (p < EXHALE_END) return 1 - smooth((p - INHALE_END) / (EXHALE_END - INHALE_END));
  return 0;
}

function sampleKeys(keys: ReadonlyArray<readonly [number, number]>, t: number): number {
  for (let i = 1; i < keys.length; i++) {
    const [t1, v1] = keys[i];
    if (t <= t1) {
      const [t0, v0] = keys[i - 1];
      return v0 + (v1 - v0) * smooth((t - t0) / Math.max(1e-6, t1 - t0));
    }
  }
  return keys[keys.length - 1][1];
}

/**
 * Le souffle. Une respiration humaine n'est pas un sinus : l'inspiration est plus rapide que l'expiration et suivie
 * d'une courte pause, deux cycles n'ont jamais la même longueur ni la même profondeur, le rythme s'accélère avec
 * l'arousal et ralentit dans le sommeil, de temps en temps un souffle est plus profond que les autres. En parlant, le
 * régime change tout à fait : une inspiration rapide avant chaque proposition, puis une longue expiration lente qui
 * porte les mots. Un soupir, c'est une grande inspiration et un long relâchement, les épaules qui tombent.
 *
 * Le remplissage (0 = vides, 1 = pleins) soulève la poitrine et la colonne en une légère extension et monte les
 * épaules ; la nuque reprend la moitié du tangage, pour que le visage reste posé sur qui elle regarde.
 */
export class BreathingOverlay {
  private phase: number;
  private cycleScale = 1;
  private depthScale = 1;
  private filled = 0;
  private catchRemaining = 0;
  /** Le temps écoulé dans un soupir, ou −1 hors soupir. */
  private sighTime = -1;
  private wasSpeaking = false;
  private pending: BreathRequest | null = null;

  constructor(private readonly random: () => number = Math.random) {
    this.phase = random();
  }

  /** Le remplissage des poumons, 0 (vides) … 1 (pleins) ; un soupir passe au-delà. */
  get fill(): number {
    return this.filled;
  }

  /** Une demande, consommée à l'image suivante : un soupir l'emporte sur tout, une prise d'air ne l'écrase pas. */
  request(kind: BreathRequest): void {
    if (kind === "sigh" || this.pending === null) this.pending = kind;
  }

  update(dt: number, s: BodyState, out: Turn[]): void {
    const awake = s.phase === AWAKE;
    const request = this.pending;
    this.pending = null;
    if (request === "sigh" && awake) this.sighTime = 0;
    else if (request === "catch") this.catchRemaining = CATCH_SECONDS;

    const a = awake ? s.arousal : 0;
    const depth = (PHASE_DEPTH[s.phase] ?? 1) * (1 - 0.15 * a);

    if (this.sighTime >= 0) {
      this.sighTime += dt;
      this.filled = sampleKeys(SIGH, this.sighTime);
      if (this.sighTime >= SIGH[SIGH.length - 1][0]) {
        this.sighTime = -1;
        this.phase = EXHALE_END; // reprendre après le relâchement, dans la pause
      }
    } else if (s.speaking && awake) {
      // le souffle de la parole : une prise rapide, puis les mots emportent l'air lentement ; jamais le cycle du repos
      if (this.catchRemaining > 0) {
        this.catchRemaining -= dt;
        this.filled += (CATCH_FILL * depth - this.filled) * Math.min(1, dt * CATCH_RATE);
      } else {
        this.filled += (SPEECH_FLOOR - this.filled) * Math.min(1, dt * SPEECH_EXHALE_RATE);
      }
      this.wasSpeaking = true;
    } else {
      if (this.wasSpeaking) {
        // retour au souffle de repos d'où la parole a laissé les poumons : on entre dans le cycle par son expiration
        this.wasSpeaking = false;
        this.phase = INHALE_END + (1 - Math.min(1, this.filled)) * (EXHALE_END - INHALE_END) * 0.5;
      }
      const rate = (PHASE_RATE_HZ[s.phase] ?? PHASE_RATE_HZ.awake) * clamp(1 + 0.4 * a, 0.75, 1.5) * (1 - 0.2 * s.fatigue);
      this.phase += (dt * rate) / this.cycleScale;
      if (this.phase >= 1) {
        this.phase -= 1;
        // deux souffles jamais pareils : chaque cycle tire sa longueur et sa profondeur
        this.cycleScale = 0.85 + this.random() * 0.35;
        this.depthScale = awake && this.random() < DEEP_BREATH_P ? 1.7 : 0.8 + this.random() * 0.35;
      }
      const target = breathWave(this.phase) * depth * this.depthScale;
      // adouci plutôt qu'affecté : un passage parole → repos, un changement de phase ne fait jamais sauter la poitrine
      this.filled += (target - this.filled) * Math.min(1, dt * 8);
    }

    const f = this.filled;
    out.push({ bone: "spine", pitch: BREATH_SPINE_PITCH * f, yaw: 0, roll: 0 });
    out.push({ bone: "chest", pitch: BREATH_CHEST_PITCH * f, yaw: 0, roll: 0 });
    out.push({ bone: "neck", pitch: -(BREATH_SPINE_PITCH + BREATH_CHEST_PITCH) * NECK_COMPENSATION * f, yaw: 0, roll: 0 });
    // un roulis positif lève l'épaule gauche (elle pointe vers sa gauche) ; la droite pointe de l'autre côté
    out.push({ bone: "leftShoulder", pitch: 0, yaw: 0, roll: BREATH_SHOULDER_LIFT * f });
    out.push({ bone: "rightShoulder", pitch: 0, yaw: 0, roll: -BREATH_SHOULDER_LIFT * f });
  }
}

// ── La vie entre les images enregistrées ────────────────────────────

/** Trois sinus incommensurables, ramenés à ~[−1, 1] : jamais visiblement périodique. */
export function lifeNoise(t: number, seed: number): number {
  return (
    (Math.sin(t * 6.283 + seed * 1.7) + Math.sin(t * 6.283 * 2.31 + seed * 3.9) * 0.55 + Math.sin(t * 6.283 * 3.73 + seed * 5.3) * 0.3) /
    1.85
  );
}

/** Un canal de bruit : l'os, l'axe (0 tangage, 1 lacet, 2 roulis), l'amplitude (rad) à arousal 0, le rythme (≈ Hz
 * de sa composante la plus lente), et l'amplitude en plus quand elle parle (le haut du corps anime la parole). */
export interface LifeChannel {
  bone: string;
  axis: 0 | 1 | 2;
  amp: number;
  rate: number;
  seed: number;
  talk: number;
}

const channel = (bone: string, axis: 0 | 1 | 2, amp: number, rate: number, seed: number, talk = 1): LifeChannel => ({
  bone,
  axis,
  amp,
  rate,
  seed,
  talk,
});

export const LIFE_CHANNELS: readonly LifeChannel[] = [
  channel("spine", 0, 0.008, 0.11, 1),
  channel("spine", 1, 0.012, 0.07, 2),
  channel("spine", 2, 0.01, 0.09, 3),
  channel("chest", 0, 0.006, 0.13, 4),
  channel("chest", 1, 0.012, 0.1, 5, 1.6),
  channel("chest", 2, 0.007, 0.08, 6),
  channel("neck", 0, 0.012, 0.19, 7, 1.4),
  channel("neck", 1, 0.016, 0.15, 8, 1.3),
  channel("neck", 2, 0.012, 0.13, 9),
  channel("leftShoulder", 2, 0.014, 0.17, 10, 1.5),
  channel("rightShoulder", 2, 0.014, 0.21, 11, 1.5),
  channel("leftUpperArm", 0, 0.014, 0.09, 12),
  channel("leftUpperArm", 2, 0.016, 0.12, 13),
  channel("rightUpperArm", 0, 0.014, 0.1, 14),
  channel("rightUpperArm", 2, 0.016, 0.14, 15),
  channel("leftHand", 0, 0.05, 0.23, 16, 1.6),
  channel("leftHand", 2, 0.04, 0.29, 17),
  channel("rightHand", 0, 0.05, 0.27, 18, 1.6),
  channel("rightHand", 2, 0.04, 0.31, 19),
];

/** Le transfert de poids : l'inclinaison de la colonne (rad), et ce que la poitrine et la nuque rendent pour garder
 * les yeux droits. */
export const SHIFT_LEAN = 0.03;
export const SHIFT_CHEST_BACK = 0.45;
export const SHIFT_NECK_BACK = 0.4;
export const SHIFT_INTERVAL: readonly [number, number] = [6, 17];
export const SHIFT_SECONDS: readonly [number, number] = [1.3, 2.4];

/** La réinstallation : un petit ajustement rapide de la nuque et des épaules. */
export const SETTLE_INTERVAL: readonly [number, number] = [11, 30];
export const SETTLE_SECONDS = 0.55;
export const SETTLE_AMP = 0.035;

const AMP_EASE = 1.5;

interface Settle {
  neckX: number;
  neckY: number;
  neckZ: number;
  shoulders: number;
}
const STILL: Settle = { neckX: 0, neckY: 0, neckZ: 0, shoulders: 0 };

/**
 * La vie entre les images enregistrées. Quelqu'un qui attend n'est jamais en boucle : le torse oscille un peu, la tête
 * dérive et se recentre, les poignets tournent, et toutes les quelques secondes le poids passe d'un côté à l'autre et
 * la posture se réinstalle. Cette couche ajoute exactement cela, sur ce que fait le mouvement :
 *
 *   1. un micro-mouvement continu — par os et par axe, une somme de sinus incommensurables, assez petit pour rester
 *      sous le mouvement ;
 *   2. des transferts de poids — à intervalles irréguliers, le torse penche d'un côté en une seconde ou deux et y
 *      reste, la poitrine et la nuque en reprenant une part pour que la tête reste droite ;
 *   3. des réinstallations — de temps en temps un petit ajustement rapide de la nuque et des épaules, le « tic » qui
 *      signe un corps vivant.
 *
 * L'arousal règle le tout : un corps anxieux ou excité est plus affairé, un triste ou ennuyé plus immobile ; dans le
 * sommeil il n'en reste qu'une trace. Les hanches ne sont pas touchées.
 */
export class LifeOverlay {
  /** Le temps du bruit, tiré au départ : deux sessions ne dérivent pas pareil. */
  private time: number;
  /** Le gain global, adouci — un changement d'humeur règle le corps en ~1 s. */
  private gain = 1;
  private talkGain = 0;

  private lean = 0;
  private leanFrom = 0;
  private leanTo = 0;
  private shiftT = 1;
  private shiftDur = 1.8;
  private nextShift: number;

  private settle: Settle = STILL;
  private settleFrom: Settle = STILL;
  private settleTo: Settle = STILL;
  private settleT = 1;
  private nextSettle: number;

  /** Par os, le delta (tangage, lacet, roulis) de l'image, dans l'ordre d'insertion. */
  private readonly rot = new Map<string, [number, number, number]>();

  constructor(private readonly random: () => number = Math.random) {
    this.time = random() * 1000;
    this.nextShift = this.sample(SHIFT_INTERVAL);
    this.nextSettle = this.sample(SETTLE_INTERVAL);
  }

  update(dt: number, s: BodyState, out: Turn[]): void {
    this.time += dt;
    const awake = s.phase === AWAKE;
    const a = awake ? s.arousal : 0;
    // plus affairée quand elle est survoltée, plus immobile quand elle est vidée ; une trace dans le sommeil
    const target = awake ? clamp(1 + 0.6 * a, 0.5, 1.6) * (1 - 0.35 * s.fatigue) : 0.15;
    const ease = Math.min(1, dt * AMP_EASE);
    this.gain += (target - this.gain) * ease;
    this.talkGain += ((s.speaking ? 1 : 0) - this.talkGain) * ease;
    // un corps anxieux bouge plus vite, un triste plus lentement
    const tempo = 1 + 0.35 * a;

    for (const r of this.rot.values()) r[0] = r[1] = r[2] = 0;
    for (const c of LIFE_CHANNELS) {
      const talk = 1 + (c.talk - 1) * this.talkGain;
      this.add(c.bone, c.axis, lifeNoise(this.time * c.rate * tempo, c.seed) * c.amp * this.gain * talk);
    }

    if (awake) {
      this.updateShift(dt);
      this.updateSettle(dt, a);
    } else {
      // endormie : l'inclinaison revient au centre, rien de nouveau ne commence
      this.lean += (0 - this.lean) * ease;
      this.nextShift = Math.max(this.nextShift, 2);
    }
    this.add("spine", 2, this.lean);
    this.add("chest", 2, -this.lean * SHIFT_CHEST_BACK);
    this.add("neck", 2, -this.lean * SHIFT_NECK_BACK);

    const st = this.settle;
    this.add("neck", 0, st.neckX);
    this.add("neck", 1, st.neckY);
    this.add("neck", 2, st.neckZ);
    this.add("leftShoulder", 2, st.shoulders);
    this.add("rightShoulder", 2, -st.shoulders);

    for (const [bone, r] of this.rot) out.push({ bone, pitch: r[0], yaw: r[1], roll: r[2] });
  }

  private add(bone: string, axis: 0 | 1 | 2, v: number): void {
    let r = this.rot.get(bone);
    if (!r) {
      r = [0, 0, 0];
      this.rot.set(bone, r);
    }
    r[axis] += v;
  }

  private updateShift(dt: number): void {
    if (this.shiftT < 1) {
      this.shiftT = Math.min(1, this.shiftT + dt / this.shiftDur);
      this.lean = this.leanFrom + (this.leanTo - this.leanFrom) * smooth(this.shiftT);
      return;
    }
    this.nextShift -= dt;
    if (this.nextShift > 0) return;
    // le plus souvent de l'autre côté ; parfois juste vers le milieu
    const side = this.leanTo > 0 ? -1 : this.leanTo < 0 ? 1 : this.random() < 0.5 ? -1 : 1;
    const amount = this.random() < 0.25 ? 0.2 : 0.6 + this.random() * 0.4;
    this.leanFrom = this.lean;
    this.leanTo = side * SHIFT_LEAN * amount;
    this.shiftT = 0;
    this.shiftDur = this.sample(SHIFT_SECONDS);
    this.nextShift = this.sample(SHIFT_INTERVAL);
  }

  private updateSettle(dt: number, arousal: number): void {
    if (this.settleT < 1) {
      this.settleT = Math.min(1, this.settleT + dt / SETTLE_SECONDS);
      const k = smooth(this.settleT);
      const f = this.settleFrom;
      const t = this.settleTo;
      this.settle = {
        neckX: f.neckX + (t.neckX - f.neckX) * k,
        neckY: f.neckY + (t.neckY - f.neckY) * k,
        neckZ: f.neckZ + (t.neckZ - f.neckZ) * k,
        shoulders: f.shoulders + (t.shoulders - f.shoulders) * k,
      };
      return;
    }
    // les humeurs agitées se réinstallent plus souvent
    this.nextSettle -= dt * (1 + Math.max(0, arousal));
    if (this.nextSettle > 0) return;
    const r = (): number => (this.random() * 2 - 1) * SETTLE_AMP;
    this.settleFrom = this.settle;
    this.settleTo = { neckX: r() * 0.6, neckY: r(), neckZ: r() * 0.7, shoulders: r() * 0.5 };
    this.settleT = 0;
    this.nextSettle = this.sample(SETTLE_INTERVAL);
  }

  private sample(range: readonly [number, number]): number {
    return range[0] + this.random() * (range[1] - range[0]);
  }
}
