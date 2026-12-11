/**
 * La caresse — jumelle de `Petting.kt` (Android) : les deux doivent rester d'accord (ADR 0354). La main (le pointeur
 * sur le web, le doigt sur le téléphone) qui passe et repasse sur le dessus de sa tête, et ce qu'elle en fait sur le
 * moment : sa tête s'incline sous la main, ses yeux se ferment, ses joues rosissent — ou elle se dérobe, fâchée. Le
 * client réagit seul, sur le moment ; la caresse finie, sa durée part au serveur, et elle le sait (ADR 0369).
 *
 * Quatre morceaux, purs : `handOn` mesure la main depuis sa tête ; `PetSensor` reconnaît la caresse ; `petMood` dit
 * comment elle la prend, d'après l'humeur que montre son visage ; `PetOverlay` en fait un port de tête (de petits
 * deltas par os, comme `overlays.ts`) et dit au visage et au regard ce qu'ils doivent en montrer.
 */
import { AWAKE, type Turn } from "./overlays";
import { DampedSpring } from "./spring";

/** La main, mesurée depuis le milieu du dessus de sa tête, en rayons de tête. */
export interface Hand {
  /** > 0 : vers SA gauche. */
  x: number;
  /** > 0 : vers le haut. */
  y: number;
  /** Ce que la main a parcouru depuis l'image d'avant (rayons) : son chemin à elle, pas celui de la tête dessous. */
  moved: number;
}

/**
 * Ce que le capteur rend : est-elle caressée, de quel côté de sa tête est la main (−1 … 1, > 0 à SA gauche), et, à
 * l'image où une caresse cesse, combien de temps elle a duré (s) : ce qui part au serveur (ADR 0369).
 */
export interface Touch {
  active: boolean;
  side: number;
  ended?: number;
}

/**
 * Le dessus de sa tête sur son image, là où on la caresse : une ellipse, des sourcils au sommet des cheveux. `x`, `y` :
 * son milieu ; `radius` : son demi-axe de côté — dans l'unité de qui mesure (des pixels ici, des largeurs d'image sur
 * Android), x vers la droite, y vers le bas.
 */
export interface HeadSpot {
  x: number;
  y: number;
  radius: number;
}

/** Le milieu de l'ellipse, au-dessus du milieu de ses yeux (m), et son demi-axe de côté (m). */
export const PET_CROWN_UP = 0.095;
export const PET_RADIUS = 0.105;
/** Ce qu'en vaut le demi-axe en hauteur : plus bas, on toucherait ses yeux. */
export const PET_FLAT = 0.6;

/** La main en (`px`, `py`), qui a parcouru `moved` depuis l'image d'avant. À l'écran, sa gauche est à droite. */
export function handOn(head: HeadSpot, px: number, py: number, moved: number): Hand {
  return { x: (px - head.x) / head.radius, y: (head.y - py) / (head.radius * PET_FLAT), moved: moved / head.radius };
}

/** La main est sur sa tête en deçà d'un rayon ; une fois la caresse commencée, la tête bouge dessous : un peu plus. */
export const PET_REACH = 1;
export const PET_KEEP_REACH = 1.4;
/**
 * Le chemin fait sur sa tête (rayons) à partir duquel c'est une caresse : une traversée en ligne droite en fait au
 * plus deux, il faut donc revenir sur ses pas. Sous `PET_STOP`, elle cesse ; `PET_FULL` est ce qu'on en retient au plus.
 */
export const PET_START = 3;
export const PET_STOP = 1.5;
export const PET_FULL = 4.5;
/** La main immobile, ou partie : tout le chemin retenu s'oublie en ce temps (s). */
export const PET_FORGET_S = 0.9;
/** En dessous (rayons/s), la main ne bouge pas : posée sur sa tête, elle ne la caresse pas. */
export const PET_STILL = 0.4;
/** Au-delà en une image, le pointeur a sauté : ce n'est pas un geste. */
export const PET_MAX_STEP = 1.5;
/** Le côté de la main, adouci (s). */
const SIDE_TAU = 0.12;

function clamp(x: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, x));
}

/** Reconnaît une caresse : la main qui va et vient sur sa tête, pas celle qui la traverse ni celle qui s'y pose. */
export class PetSensor {
  private travel = 0;
  private active = false;
  private side = 0;
  /** Depuis quand (s) elle est caressée. */
  private held = 0;

  /** Une image : `hand`, la main sur sa scène, ou `null` (ailleurs, ou pas de main). */
  update(dt: number, hand: Hand | null): Touch {
    const step = dt > 0 && Number.isFinite(dt) ? dt : 0;
    const reach = this.active ? PET_KEEP_REACH : PET_REACH;
    const over = hand !== null && Math.hypot(hand.x, hand.y) <= reach;
    const moved = over && hand.moved > 0 ? Math.min(PET_MAX_STEP, hand.moved) : 0;
    if (step > 0 && moved / step >= PET_STILL) this.travel = Math.min(PET_FULL, this.travel + moved);
    else this.travel = Math.max(0, this.travel - (step * PET_FULL) / PET_FORGET_S);
    let ended: number | undefined;
    if (!this.active && this.travel >= PET_START) {
      this.active = true;
      this.held = 0;
    } else if (this.active && this.travel < PET_STOP) {
      this.active = false;
      ended = this.held;
    } else if (this.active) this.held += step;
    if (over) this.side += (clamp(hand.x, -1, 1) - this.side) * (1 - Math.exp(-step / SIDE_TAU));
    return ended === undefined ? { active: this.active, side: this.side } : { active: false, side: this.side, ended };
  }
}

/** Comment elle prend une caresse. */
export interface PetMood {
  /** 1 : sa tête va vers la main ; −1 : elle s'en écarte. */
  lean: number;
  /** Ce que son visage en montre : les yeux qui se ferment, un sourire doux (0 … 1). */
  face: number;
  /** Ce qui lui monte aux joues (0 … 1). */
  blush: number;
}

/** Elle aime ça. */
export const PET_ENJOYS: PetMood = { lean: 1, face: 1, blush: 1 };
/** Triste, seule, inquiète : elle se laisse faire et s'apaise, sans le grand sourire. */
export const PET_SOOTHED: PetMood = { lean: 1, face: 0.7, blush: 0.3 };
/** Fâchée : elle retire sa tête et regarde ailleurs. */
export const PET_REFUSES: PetMood = { lean: -1, face: 0, blush: 0 };
/** Endormie : elle ne se réveille pas ; sa tête se cale à peine contre la main. */
export const PET_ASLEEP: PetMood = { lean: 0.3, face: 0, blush: 0 };

/** Les humeurs où elle ne veut pas qu'on la touche, passé `PET_REFUSE_FROM` d'intensité ; en dessous, elle s'apaise. */
export const REFUSING: ReadonlySet<string> = new Set(["angry", "frustrated", "disgusted", "jealous"]);
export const PET_REFUSE_FROM = 0.45;
/** Les humeurs qu'une caresse console. */
export const SOOTHED: ReadonlySet<string> = new Set(["sad", "lonely", "anxious", "scared", "melancholic", "nostalgic"]);

/** Comment elle prend une caresse, d'après l'humeur que montre son visage et son sommeil. */
export function petMood(emotion: string, intensity: number, sleepPhase: string): PetMood {
  if (sleepPhase !== AWAKE) return PET_ASLEEP;
  if (REFUSING.has(emotion)) return intensity >= PET_REFUSE_FROM ? PET_REFUSES : PET_SOOTHED;
  return SOOTHED.has(emotion) ? PET_SOOTHED : PET_ENJOYS;
}

/** La caresse arrive et s'en va (s). */
export const PET_RISE_S = 0.35;
export const PET_FALL_S = 0.55;
/** Son humeur change sous la main : la réaction suit, sans sauter (s). */
const MOOD_TAU = 0.4;
/** Sa tête sous la main (rad) : elle s'enfonce, penche vers la main, et son visage la suit un peu. */
export const PET_DIP = 0.1;
export const PET_TILT = 0.07;
export const PET_TURN = 0.05;
/** Ses épaules remontent un peu. */
export const PET_SHRUG = 0.03;
/** Elle se dérobe (rad) : le visage tourné à l'opposé de la main, la tête écartée, le menton levé. */
export const PET_AWAY_TURN = 0.26;
export const PET_AWAY_TILT = 0.06;
export const PET_AWAY_LIFT = -0.04;
/** Ses yeux partent alors plus loin que sa tête (rad). */
export const PET_AWAY_GAZE = 0.3;
/** Le partage du port de tête entre la nuque et la tête. */
export const PET_NECK_SHARE = 0.4;

/**
 * Ce que la caresse fait de son corps, posé sur le mouvement comme le souffle et la vie : des deltas, jamais un
 * absolu. Tangage > 0 baisse le menton, lacet > 0 tourne vers SA gauche, roulis > 0 penche le haut vers sa droite.
 * Les cibles passent par des ressorts : la tête part et se pose, elle ne saute pas.
 */
export class PetOverlay {
  private value = 0;
  private lean = 1;
  private faceShare = 1;
  private blushShare = 1;
  private dir = 1;
  private readonly pitch = new DampedSpring(9, 0.8);
  private readonly yaw = new DampedSpring(8, 0.8);
  private readonly roll = new DampedSpring(8, 0.8);

  /** Combien elle est caressée, adouci (0 … 1). */
  get level(): number {
    return this.value;
  }

  /** Ce que son visage en montre (0 … 1) : les yeux fermés, le sourire. */
  get face(): number {
    return this.value * this.faceShare;
  }

  /** Ce qui lui monte aux joues (0 … 1). */
  get blush(): number {
    return this.value * this.blushShare;
  }

  /** Combien elle se dérobe (0 … 1). */
  get refusal(): number {
    return this.value * Math.max(0, -this.lean);
  }

  /** Combien elle cesse de suivre la personne des yeux (0 … 1) : ils sont fermés, ou détournés. */
  get absorbed(): number {
    return Math.max(this.face, this.refusal);
  }

  /** Où partent ses yeux quand elle se dérobe (rad, lacet > 0 vers sa gauche). */
  get lookAway(): number {
    return -this.dir * PET_AWAY_GAZE * this.refusal;
  }

  update(dt: number, touch: Touch, mood: PetMood, out: Turn[]): void {
    const step = dt > 0 && Number.isFinite(dt) ? dt : 0;
    if (this.value < 0.01) {
      // au repos, ou à peine commencée : une caresse part de l'humeur du moment, pas du souvenir de la précédente
      this.lean = mood.lean;
      this.faceShare = mood.face;
      this.blushShare = mood.blush;
    } else {
      const k = 1 - Math.exp(-step / MOOD_TAU);
      this.lean += (mood.lean - this.lean) * k;
      this.faceShare += (mood.face - this.faceShare) * k;
      this.blushShare += (mood.blush - this.blushShare) * k;
    }
    const target = touch.active ? 1 : 0;
    this.value += (target - this.value) * (1 - Math.exp(-step / (target > this.value ? PET_RISE_S : PET_FALL_S)));
    if (this.value < 1e-4 && !touch.active) this.value = 0;

    // de quel côté elle se dérobe : à l'opposé de la main, sans hésiter quand la main est au milieu
    if (touch.side > 0.15) this.dir = 1;
    else if (touch.side < -0.15) this.dir = -1;
    const l = this.value;
    const toward = Math.max(0, this.lean);
    const away = Math.max(0, -this.lean);
    const pitch = this.pitch.step(step, l * (toward * PET_DIP + away * PET_AWAY_LIFT));
    const yaw = this.yaw.step(step, l * (toward * PET_TURN * touch.side - away * PET_AWAY_TURN * this.dir));
    const roll = this.roll.step(step, l * (-toward * PET_TILT * touch.side + away * PET_AWAY_TILT * this.dir));
    if (Math.abs(pitch) + Math.abs(yaw) + Math.abs(roll) < 1e-5) return;
    const neck = PET_NECK_SHARE;
    out.push({ bone: "neck", pitch: pitch * neck, yaw: yaw * neck, roll: roll * neck });
    out.push({ bone: "head", pitch: pitch * (1 - neck), yaw: yaw * (1 - neck), roll: roll * (1 - neck) });
    const shrug = l * toward * PET_SHRUG;
    if (shrug > 1e-5) {
      out.push({ bone: "leftShoulder", pitch: 0, yaw: 0, roll: shrug });
      out.push({ bone: "rightShoulder", pitch: 0, yaw: 0, roll: -shrug });
    }
  }
}
