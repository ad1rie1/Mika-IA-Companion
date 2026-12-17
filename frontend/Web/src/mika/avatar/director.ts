/**
 * Mika dans son coin, de bout en bout — l'équivalent, pour le buste du client web, d'`AvatarController.kt`
 * (Android). Pur : ni three-vrm ni DOM ; `vrm.ts` lui donne ce qui arrive et pose ce qu'il rend.
 *
 * Ce qui arrive (les signaux du store, `store.ts::MikaCue`) :
 *  - son humeur (`feel`) : une réplique peut déclencher un geste, une dérive change seulement la posture
 *    (`gestures.ts`, ADR 0067) ; le visage la montre toujours (`FaceDriver`) ;
 *  - une bulle qu'elle dit (`say`) : sa bouche la prononce au rythme d'une parole posée, sa tête bat les temps
 *    forts, elle prend son souffle avant chaque proposition, un `[LAUGH]` devient un rire (un mouvement), un `[SIGH]`
 *    un soupir (son souffle) quand la parole y arrive ; la bulle suivante l'interrompt (ce qu'on voit est ce qu'elle
 *    dit) ;
 *  - le message qu'on vient d'envoyer (`read`) : elle le lit, les yeux baissés, puis hoche la tête ;
 *  - la frappe de la personne (`listen`) : elle la regarde ;
 *  - « Mika écrit… » (`setReplyPending`) : le regard part en haut et de côté, et si cela dure, la main au menton ;
 *  - les retrouvailles (`greet`) : un coucou ou un hochement ;
 *  - la main sur sa tête (`setHand`) : une caresse, qu'elle prend selon son humeur (`petting.ts`, ADR 0354) ;
 *  - son sommeil et son énergie : les yeux fermés, la tête basse ; fatiguée, des bâillements.
 *
 * Ce qu'il rend, à chaque image (`frame`) : la pose du corps (les mouvements de l'atelier, `null` sans eux), le
 * souffle et la vie à composer dessus (`overlays.ts`), un port de tête à ajouter (tangage > 0 baisse le menton,
 * lacet > 0 tourne vers SA gauche, roulis > 0 penche le haut vers sa droite), ce que la tête doit à son attention
 * (`attention.ts`, que `vrm.ts` mesure), le regard, et les poids des morphoses du visage.
 */
import { AROUSAL as AROUSAL_OF } from "./affect";
import { Animator } from "./animator";
import type { AttentionIntent } from "./attention";
import { BodyMachine, SLEEP_YAWN_CLIP } from "./bodyMachine";
import { EMPTY_MANIFEST, type ClipManifest } from "./clipManifest";
import type { FaceDriver } from "./faceDriver";
import { CUE_GESTURE, decideGesture } from "./gestures";
import { AWAKE, BreathingOverlay, LifeOverlay, lifeNoise, SLEEP_PHASES, type BodyState, type Turn } from "./overlays";
import { baseName, type MotionClip, type Pose } from "./motionClip";
import { PetOverlay, petMood, PetSensor, type Hand } from "./petting";
import { cues as speechCues, plan as speechPlan, type BeatKind, type SpeechBeat, type SpeechCueKind } from "./speechBeats";
import { DampedSpring } from "./spring";
import { charsPerSecond, SPEECH_TAIL_S } from "./utterance";

export interface Mood {
  emotion: string;
  intensity: number;
  blend: ReadonlyArray<{ emotion: string; weight: number }>;
}

export interface HeadOffset {
  pitch: number;
  yaw: number;
  roll: number;
}

export interface Gaze {
  /** 1 : sur la personne (le pointeur) ; 0 : vers `yaw`, `pitch` (rad, dans son repère : lacet vers sa gauche, tangage vers le bas). */
  onViewer: number;
  yaw: number;
  pitch: number;
}

export interface Frame {
  pose: Pose | null;
  /** Le port de tête à ajouter au mouvement, réparti entre le cou et la tête par `vrm.ts`. */
  head: HeadOffset;
  /** Ce que sa tête doit à son regard (`attention.ts`) ; `null` endormie. */
  attention: AttentionIntent | null;
  gaze: Gaze;
  /**
   * Le souffle, la vie du corps (`overlays.ts`) et la caresse (`petting.ts`) : de petits deltas par os, à composer
   * dans l'ordre sur le mouvement.
   */
  body: readonly Turn[];
  /** Le remplissage des poumons, 0 (vides) … 1 (pleins) ; un soupir passe au-delà. */
  breath: number;
  morphs: ReadonlyMap<string, number>;
}

/** Le temps de lire un message (s) : un coup d'œil pour trois mots, quelques secondes pour un paragraphe. */
export function readingSeconds(chars: number): number {
  return Math.min(3.5, Math.max(1.1, 0.9 + chars * 0.035));
}

/** Combien de temps après la dernière frappe elle se sait encore écoutée. */
export const LISTENING_HOLD_S = 2.5;
/**
 * « Mika écrit… » au-delà de ceci : la main au menton. Propre au web (ADR 0338) : Android n'en a que le regard. Elle
 * ne vient ni pendant qu'elle lit ton message, ni pendant qu'elle dit une bulle, et se lâche quand la réponse arrive.
 */
export const THINK_GESTURE_AFTER_S = 3;
const THINK_CLIP = "gesture_think";
/** Le seul jeton de voix qui joue un mouvement : `[SIGH]` et `[BREATH]` passent par son souffle, comme sur Android. */
const LAUGH_CLIP = CUE_GESTURE.laugh ?? "gesture_laugh";
/** Au-delà, une réponse qui ne vient pas n'est plus une réflexion (`AttentionDirector.THINKING_MAX_S`). */
export const THINKING_MAX_S = 90;
/** Un salut venu avant ses mouvements se joue encore s'ils arrivent dans ce délai (s). */
const GREETING_FRESH_S = 15;
/** Au-delà, le curseur a sauté (la bulle suivante est venue) : les rires franchis ne partent pas. */
const MAX_CUE_STEP = 20;
const YAWN_MIN_FATIGUE = 0.55;
const YAWN_INTERVAL_S: [number, number] = [120, 300];

const EMPTY_MORPHS: ReadonlyMap<string, number> = new Map();

/**
 * Le port de tête d'une émotion, composé sur ce que le mouvement fait de la tête — jumeau d'`EMOTION_HEAD_POSE`
 * (`HeadEmotionOverlay`, Android). Les autres gardent la tête au repos.
 */
export const EMOTION_HEAD_POSE: Readonly<Record<string, HeadOffset>> = {
  // la curiosité, la réflexion : la tête penchée d'un côté
  curious: { pitch: -0.04, roll: 0.1, yaw: 0 },
  thinking: { pitch: -0.02, roll: 0.08, yaw: 0.03 },
  confused: { pitch: 0, roll: -0.1, yaw: 0 },
  // l'embarras : la tête tourne en bas, ailleurs
  embarrassed: { pitch: 0.08, roll: -0.05, yaw: -0.05 },
  // la fierté : le menton un peu levé
  proud: { pitch: -0.06, roll: 0, yaw: 0 },
  determined: { pitch: -0.03, roll: 0, yaw: 0 },
  // la tristesse : la tête basse
  sad: { pitch: 0.08, roll: 0, yaw: 0 },
  lonely: { pitch: 0.06, roll: 0, yaw: 0 },
  melancholic: { pitch: 0.06, roll: 0.03, yaw: 0 },
  // la surprise : la tête un peu en arrière
  surprised: { pitch: -0.05, roll: 0, yaw: 0 },
  scared: { pitch: -0.03, roll: 0.04, yaw: 0 },
  // la rêverie, l'amour : une inclinaison douce
  dreamy: { pitch: -0.02, roll: 0.05, yaw: 0 },
  love: { pitch: 0, roll: 0.04, yaw: 0 },
  // la malice : une légère inclinaison, avec un regard de côté
  mischievous: { pitch: -0.02, roll: 0.06, yaw: 0.05 },
};
/** Plus lent que le visage : ça se lit naturel (1/s). */
const EMOTION_HEAD_EASE = 2;

/**
 * Les temps forts de la parole sur la tête — jumeaux de `SpeechBodyOverlay` (`BodyOverlays.kt`, Android) : une
 * impulsion dans un ressort, jamais un saut de position. Le pic du hochement par temps fort (rad, > 0 = tête en bas).
 */
export const NOD: Readonly<Record<BeatKind, number>> = {
  phrase_start: -0.025,
  stress: 0.045,
  emphasis: 0.075,
  pause: 0.02,
  trail: 0.016,
  question: 0,
  final: 0.055,
};
/** L'éclair de sourcils par temps fort, 0…1. */
export const BROW: Readonly<Partial<Record<BeatKind, number>>> = {
  phrase_start: 0.3,
  stress: 0.35,
  emphasis: 1,
  question: 0.6,
  trail: 0.25,
};
const QUESTION_TILT = 0.075;
const QUESTION_LIFT = -0.035;
const QUESTION_HOLD_S = 1.3;
const TRAIL_TILT = 0.04;
const TRAIL_HOLD_S = 1.2;
const BROW_DECAY = 3.2;
/** Le hochement « j'ai lu » et ses sourcils. */
const ACK_NOD = 0.04;
const ACK_BROW = 0.35;
/** Les temps forts qui viennent avec une prise d'air. */
const CATCH: ReadonlySet<BeatKind> = new Set<BeatKind>(["phrase_start", "pause"]);

interface Speech {
  text: string;
  cps: number;
  /** Le temps écoulé depuis qu'elle a commencé à la dire (s). */
  t: number;
  inner: boolean;
  beats: SpeechBeat[];
  nextBeat: number;
  /** Les jetons de voix (`[LAUGH]`, `[SIGH]`, `[BREATH]`), à leur caractère dans `text`. */
  cues: Array<{ at: number; kind: SpeechCueKind }>;
  /** On ne commence pas à parler les poumons vides : le premier temps fort prend une inspiration, quel qu'il soit. */
  firstBreath: boolean;
  cursor: number;
}

export class AvatarDirector {
  private readonly animator = new Animator();
  private machine: BodyMachine;
  private hasClips = false;
  private clipSource: (name: string) => MotionClip | undefined = () => undefined;

  private clock = 0;
  private lastOneshotAt: number | null = null;
  private sleepPhase = "awake";
  private fatigue = 0;
  private yawnIn: number | null = null;
  private mood: Mood = { emotion: "neutral", intensity: 0, blend: [] };

  private speech: Speech | null = null;
  private readingLeft = 0;
  private lastTypingAt = -Infinity;
  private replyPendingFor: number | null = null;
  private thoughtShown = false;
  /** Un salut demandé avant l'arrivée des mouvements, et quand. */
  private pendingGreeting: { greeting: "wave" | "nod"; at: number } | null = null;

  // le souffle et la vie du corps, posés sur le mouvement
  private readonly breathing: BreathingOverlay;
  private readonly life: LifeOverlay;
  private readonly turns: Turn[] = [];
  private readonly body: BodyState = { phase: AWAKE, arousal: 0, fatigue: 0, speaking: false };

  // la main sur sa tête : la caresse, reconnue puis posée sur le mouvement
  private hand: Hand | null = null;
  private readonly petSensor = new PetSensor();
  private readonly pet = new PetOverlay();
  /** Qui apprend qu'une caresse vient de finir, et sa durée (s) : le chat, qui le dit au serveur (ADR 0369). */
  private petted: ((seconds: number) => void) | null = null;

  // le port de tête : les temps forts de la parole et l'acquiescement, dans des ressorts
  private readonly nodPitch = new DampedSpring(11, 0.5);
  private readonly nodYaw = new DampedSpring(8, 0.6);
  private readonly nodRoll = new DampedSpring(5, 0.75);
  private pitchHold = 0;
  private yawHold = 0;
  private rollHold = 0;
  private holdLeft = 0;
  private holdKind: BeatKind | null = null;
  private questionSide = 1;
  private emphasis = 0;
  private question = 0;
  /** Le mouvement continu de la parole sur la tête : son gain, adouci, et la mesure de la réplique en cours. */
  private talk = 0;
  private talkScale = 1;
  /** Le port de tête qu'elle tient : baissée endormie, penchée en composant. */
  private restPitch = 0;
  private restRoll = 0;
  /** Le port de tête de son émotion, adouci. */
  private moodHead: HeadOffset = { pitch: 0, yaw: 0, roll: 0 };

  // le regard
  private gaze: Gaze = { onViewer: 1, yaw: 0, pitch: 0 };
  private aversion: { yaw: number; pitch: number; left: number } | null = null;
  private nextAversion = 4;
  /** Combien elle regarde la personne : moins quand elle lit, rien quand elle dort. */
  private contact = 1;

  constructor(
    private readonly face: FaceDriver | null,
    private readonly random: () => number = Math.random,
  ) {
    this.machine = new BodyMachine(EMPTY_MANIFEST, () => undefined, this.animator, random);
    this.breathing = new BreathingOverlay(random);
    this.life = new LifeOverlay(random);
  }

  /** Le mouvement que le corps joue (son nom, `~m` pour un miroir), ou `null`. */
  get clip(): string | null {
    return this.machine.currentClip;
  }

  /** Les mouvements de l'atelier, arrivés (ils se chargent après le modèle). */
  setClips(manifest: ClipManifest, clips: (name: string) => MotionClip | undefined): void {
    this.clipSource = clips;
    this.machine = new BodyMachine(manifest, clips, this.animator, this.random);
    this.hasClips = true;
    this.machine.setSleepPhase(this.sleepPhase);
    this.machine.setAffect(this.mood.emotion, this.mood.intensity);
    this.machine.start();
    if (this.speech) this.machine.setSpeaking(true);
    // ce qui s'est décidé avant eux : la posture de son humeur, et un salut encore frais
    this.decide(false, false);
    const g = this.pendingGreeting;
    this.pendingGreeting = null;
    if (g && this.clock - g.at < GREETING_FRESH_S) this.greet(g.greeting);
  }

  /** Son humeur ; `said` : avec ce qu'elle vient de dire (un geste est permis), sinon une dérive. */
  feel(mood: Mood | null, said: boolean, inner = false): void {
    const m = mood ?? { emotion: "neutral", intensity: 0, blend: [] };
    this.mood = m;
    const blend = m.blend.map((b) => [b.emotion, b.weight] as const);
    this.face?.setEmotion(m.emotion, m.intensity, blend);
    this.decide(said, inner);
  }

  /** Ce que son humeur fait du corps : une posture, ou — sur une réplique — un geste (`gestures.ts`, ADR 0067). */
  private decide(said: boolean, inner: boolean): void {
    const m = this.mood;
    this.machine.setAffect(m.emotion, m.intensity);
    const decision = decideGesture({
      emotion: m.emotion,
      intensity: m.intensity,
      blend: m.blend.map((b) => [b.emotion, b.weight] as const),
      persona: inner ? "inner" : null,
      sleepPhase: this.sleepPhase,
      nowSeconds: this.clock,
      lastOneshotAt: this.lastOneshotAt,
      ambient: !said,
      activeVariant: this.machine.idleVariant,
    });
    if (decision.kind === "posture") this.machine.setIdleVariant(decision.clip);
    else if (decision.kind === "oneshot") {
      this.machine.setIdleVariant(null);
      if (this.machine.requestGesture(decision.clip)) this.lastOneshotAt = this.clock;
    } else this.machine.setIdleVariant(null);
  }

  setSleepPhase(phase: string): void {
    if (phase === this.sleepPhase) return;
    this.sleepPhase = phase;
    this.machine.setSleepPhase(phase);
    this.face?.setSleepPhase(phase);
    if (phase !== "awake") {
      this.endSpeech();
      this.readingLeft = 0;
    }
  }

  /** L'énergie (0…1) : sous ~0,55 elle se fatigue, et de temps en temps — seule, éveillée — elle bâille. */
  setEnergy(energy: number | null): void {
    if (energy === null) return;
    this.fatigue = Math.min(1, Math.max(0, (0.55 - energy) / 0.4));
    this.face?.setEnergy(energy);
    if (this.fatigue < YAWN_MIN_FATIGUE) this.yawnIn = null;
    else if (this.yawnIn === null) this.yawnIn = this.sampleYawnDelay();
  }

  /** « Mika écrit… » : elle compose sa réponse. */
  setReplyPending(pending: boolean): void {
    if (pending && this.replyPendingFor === null) {
      this.replyPendingFor = 0;
      this.thoughtShown = false;
    } else if (!pending) {
      this.replyPendingFor = null;
      this.releaseThought();
    }
  }

  /** La main au menton se lâche : la réponse est là. */
  private releaseThought(): void {
    if (this.machine.currentClip !== null && baseName(this.machine.currentClip) === THINK_CLIP) this.machine.releaseHeld();
  }

  /** Elle compose sa réponse, sans rien dire ni lire, et pas depuis trop longtemps. */
  private get composing(): boolean {
    return this.replyPendingFor !== null && this.replyPendingFor <= THINKING_MAX_S && !this.speech && this.readingLeft <= 0;
  }

  /** Elle dit une bulle : `text` tel qu'il se lit, `raw` avec ses jetons de voix. */
  say(text: string, raw: string, inner: boolean, cps = charsPerSecond(text.length)): void {
    if (this.sleepPhase !== "awake" || !text) return;
    this.endSpeech();
    this.readingLeft = 0;
    this.releaseThought();
    const cues: Speech["cues"] = [];
    if (!inner) {
      // un murmure à elle-même ne joue pas ses jetons ; le jeton est ramené dans le texte qu'on lit : ce qui le
      // précède, sans ses propres jetons
      for (const cue of speechCues(raw)) {
        cues.push({ at: Math.min(text.length, visibleLength(raw.slice(0, cue.at))), kind: cue.kind });
      }
    }
    this.speech = { text, cps, t: 0, inner, beats: speechPlan(text), nextBeat: 0, cues, firstBreath: true, cursor: -1 };
    this.machine.setSpeaking(true);
    this.face?.setSpeaking(true);
    this.face?.startSpeech(text, 1000 / cps);
  }

  /** La personne vient d'envoyer un message : elle se tait pour le lire, puis hoche la tête. */
  read(chars: number): void {
    this.readFor(readingSeconds(chars));
  }

  /** Android transmet la durée déjà calculée à partir de la bulle et de ses pièces jointes. */
  readFor(seconds: number): void {
    if (this.sleepPhase !== "awake") return;
    this.endSpeech();
    this.readingLeft = seconds;
  }

  /** La personne écrit : elle la regarde, sans détourner les yeux. */
  listen(): void {
    this.lastTypingAt = this.clock;
  }

  /** Ses retrouvailles : un coucou de la main, ou un regard et un hochement. */
  greet(greeting: "wave" | "nod"): void {
    if (this.sleepPhase !== "awake") return;
    if (!this.hasClips) {
      // ses mouvements ne sont pas encore là : le salut attend (`setClips`)
      this.pendingGreeting = { greeting, at: this.clock };
      return;
    }
    if (greeting === "wave" && this.machine.requestGesture("gesture_wave")) return;
    if (!this.machine.requestGesture("gesture_nod")) this.acknowledge();
  }

  /**
   * La main sur sa scène, mesurée depuis le dessus de sa tête (`null` : ailleurs). À donner avant chaque image : son
   * chemin (`moved`) est celui fait depuis l'image d'avant.
   */
  setHand(hand: Hand | null): void {
    this.hand = hand;
  }

  /** Qui prévenir quand une caresse finit, avec sa durée (s) : une fois par caresse (ADR 0369). */
  onPetted(fn: ((seconds: number) => void) | null): void {
    this.petted = fn;
  }

  /** Combien elle est caressée en ce moment (0 … 1). */
  get petting(): number {
    return this.pet.level;
  }

  /** Une image : avance de `dt` secondes. */
  frame(dt: number): Frame {
    this.clock += dt;
    this.updateSpeech(dt);
    this.updateReading(dt);
    this.updateThinking(dt);
    this.updateYawn(dt);
    this.machine.update(dt);
    const pose = this.hasClips && this.machine.currentClip !== null ? this.animator.update(dt) : null;
    const body = this.updateBody(dt);
    const head = this.updateHead(dt);
    const gazeShift = this.updateGaze(dt);
    this.face?.noteGazeShift(gazeShift);
    this.face?.setSpeechBeat(this.emphasis, this.question);
    this.face?.setTouch(this.pet.face, this.pet.blush);
    const morphs = this.face?.update(dt) ?? EMPTY_MORPHS;
    const asleep = this.sleepPhase !== "awake";
    // caressée, elle ne suit plus la personne des yeux : ils se ferment, ou partent à l'opposé de la main
    const free = 1 - this.pet.absorbed;
    const gaze: Gaze = { onViewer: this.gaze.onViewer * free, yaw: this.gaze.yaw + this.pet.lookAway, pitch: this.gaze.pitch };
    const attention = asleep ? null : { contact: this.contact * gaze.onViewer, offset: { yaw: gaze.yaw, pitch: gaze.pitch } };
    return { pose, body, breath: this.breathing.fill, head, attention, gaze, morphs };
  }

  // ── interne ───────────────────────────────────────────────────────

  private get arousal(): number {
    return (AROUSAL_OF[this.mood.emotion] ?? 0) * this.mood.intensity;
  }

  /** Le souffle, la vie, puis la main qui la caresse : ce qui se pose sur ce que joue le mouvement. */
  private updateBody(dt: number): readonly Turn[] {
    const b = this.body;
    b.phase = SLEEP_PHASES.has(this.sleepPhase) ? this.sleepPhase : AWAKE;
    b.arousal = this.arousal;
    b.fatigue = this.fatigue;
    b.speaking = this.speech !== null;
    this.turns.length = 0;
    this.breathing.update(dt, b, this.turns);
    this.life.update(dt, b, this.turns);
    const touch = this.petSensor.update(dt, this.hand);
    this.pet.update(dt, touch, petMood(this.mood.emotion, this.mood.intensity, b.phase), this.turns);
    if (touch.ended !== undefined) this.petted?.(touch.ended);
    return this.turns;
  }

  endSpeech(): void {
    if (!this.speech) return;
    this.speech = null;
    this.face?.stopSpeech();
    this.face?.setSpeaking(false);
    this.machine.setSpeaking(false);
  }

  private updateSpeech(dt: number): void {
    const s = this.speech;
    if (!s) return;
    s.t += dt;
    const cursor = Math.min(s.text.length, Math.floor(s.t * s.cps));
    this.face?.seekSpeech(cursor);
    // les jetons de voix franchis pas à pas : un rire est un mouvement, un soupir et une prise d'air sont son souffle
    if (cursor - s.cursor >= 1 && cursor - s.cursor <= MAX_CUE_STEP) {
      for (const c of s.cues) {
        if (c.at <= s.cursor || c.at > cursor) continue;
        if (c.kind === "laugh") this.machine.requestGesture(LAUGH_CLIP);
        else this.breathing.request(c.kind === "sigh" ? "sigh" : "catch");
      }
    }
    // les temps forts : la tête bat les mots appuyés, se lève sur une question, se pose sur la fin
    while (s.nextBeat < s.beats.length && s.beats[s.nextBeat].at <= cursor) {
      this.beat(s.beats[s.nextBeat], s.inner);
      s.nextBeat += 1;
    }
    s.cursor = cursor;
    if (cursor >= s.text.length && s.t >= s.text.length / s.cps + SPEECH_TAIL_S) this.endSpeech();
  }

  /**
   * Un temps fort : une impulsion dans le ressort de la tête (elle part, culmine et revient d'elle-même), et pour une
   * question ou une fin de phrase suspendue, un port tenu un instant. Un murmure à elle-même ne s'adresse à
   * personne : à peine un battement.
   */
  private beat(b: SpeechBeat, inner: boolean): void {
    const scale = (inner ? 0.35 : 1) * Math.min(1.4, Math.max(0.55, 1 + 0.45 * this.arousal));
    const s = Math.min(1, Math.max(0, b.strength)) * scale;
    this.nodPitch.kick(NOD[b.kind] * s);
    this.emphasis = Math.min(1, Math.max(this.emphasis, (BROW[b.kind] ?? 0) * s));
    const speech = this.speech;
    if (CATCH.has(b.kind) || speech?.firstBreath) this.breathing.request("catch");
    if (speech) speech.firstBreath = false;
    switch (b.kind) {
      case "emphasis":
        this.nodYaw.kick((this.random() < 0.5 ? -1 : 1) * 0.02 * s);
        break;
      case "pause":
        // entre deux idées, on réoriente un peu la tête
        this.yawHold = (this.random() * 2 - 1) * 0.03 * scale;
        break;
      case "question":
        this.questionSide = this.random() < 0.7 ? this.questionSide : -this.questionSide;
        this.rollHold = this.questionSide * QUESTION_TILT * s;
        this.pitchHold = QUESTION_LIFT * s;
        this.holdLeft = QUESTION_HOLD_S;
        this.holdKind = "question";
        break;
      case "trail":
        this.rollHold = (this.random() < 0.5 ? -1 : 1) * TRAIL_TILT * s;
        this.pitchHold = 0.015 * s;
        this.holdLeft = TRAIL_HOLD_S;
        this.holdKind = "trail";
        break;
      case "final":
        this.pitchHold = 0;
        this.rollHold = 0;
        this.holdKind = null;
        break;
      default:
        break;
    }
  }

  private updateReading(dt: number): void {
    if (this.readingLeft <= 0) return;
    this.readingLeft -= dt;
    if (this.readingLeft <= 0) {
      this.readingLeft = 0;
      this.acknowledge();
    }
  }

  /** « J'ai lu » : un petit hochement, les sourcils qui se lèvent. */
  private acknowledge(): void {
    this.nodPitch.kick(ACK_NOD);
    this.emphasis = Math.max(this.emphasis, ACK_BROW);
  }

  private updateThinking(dt: number): void {
    if (this.replyPendingFor === null) return;
    this.replyPendingFor += dt;
    if (!this.thoughtShown && this.composing && this.replyPendingFor >= THINK_GESTURE_AFTER_S && this.machine.state === "idle") {
      this.thoughtShown = this.machine.requestGesture(THINK_CLIP);
    }
  }

  private sampleYawnDelay(): number {
    const [lo, hi] = YAWN_INTERVAL_S;
    return (lo + this.random() * (hi - lo)) / Math.max(0.3, this.fatigue);
  }

  private updateYawn(dt: number): void {
    if (this.yawnIn === null) return;
    if (this.sleepPhase !== "awake" || this.machine.state !== "idle" || !this.clipSource(SLEEP_YAWN_CLIP)) return;
    this.yawnIn -= dt;
    if (this.yawnIn > 0) return;
    this.yawnIn = this.sampleYawnDelay();
    this.machine.requestGesture(SLEEP_YAWN_CLIP);
  }

  private updateHead(dt: number): HeadOffset {
    if (this.holdLeft > 0) {
      this.holdLeft -= dt;
      if (this.holdLeft <= 0) {
        this.pitchHold = 0;
        this.rollHold = 0;
        this.yawHold *= 0.5;
        this.holdKind = null;
      }
    }
    if (!this.speech) this.yawHold += (0 - this.yawHold) * Math.min(1, dt * 0.8);
    // le mouvement continu de la parole : plus rapide et plus petit que la dérive de la vie, seulement tant qu'elle parle
    const speech = this.speech;
    if (speech) this.talkScale = (speech.inner ? 0.35 : 1) * Math.min(1.4, Math.max(0.55, 1 + 0.45 * this.arousal));
    this.talk += ((speech ? 1 : 0) - this.talk) * Math.min(1, dt * 3);
    const k = this.talk * this.talkScale;
    const pitch = this.nodPitch.step(dt, this.pitchHold) + lifeNoise(this.clock * 0.9, 31) * 0.012 * k;
    const yaw = this.nodYaw.step(dt, this.yawHold) + lifeNoise(this.clock * 0.7, 37) * 0.016 * k;
    const roll = this.nodRoll.step(dt, this.rollHold) + lifeNoise(this.clock * 0.6, 41) * 0.01 * k;
    this.question += ((this.holdKind === "question" ? 1 : 0) - this.question) * Math.min(1, dt * 5);
    this.emphasis = Math.max(0, this.emphasis - dt * BROW_DECAY * Math.max(0.2, this.emphasis));
    const asleep = this.sleepPhase !== "awake";
    const reading = this.readingLeft > 0;
    // endormie, la tête tombe ; elle lit ou compose, la tête suit son regard (`attention`) ; en composant, penchée
    this.restPitch += ((asleep ? 0.3 : 0) - this.restPitch) * Math.min(1, dt * 2.5);
    const contactTarget = asleep ? 0 : reading ? 0.25 : 1;
    this.contact += (contactTarget - this.contact) * Math.min(1, dt * 3);
    const tilt = this.composing ? 0.07 : 0;
    this.restRoll += (tilt - this.restRoll) * Math.min(1, dt * 2);
    // le port de son émotion, retenu (ramené à zéro) endormie pour ne pas s'empiler sur la tête qui tombe
    const pose = asleep ? undefined : EMOTION_HEAD_POSE[this.mood.emotion];
    const scale = 0.3 + 0.7 * Math.min(1, Math.max(0, this.mood.intensity));
    const ease = Math.min(1, dt * EMOTION_HEAD_EASE);
    const m = this.moodHead;
    m.pitch += ((pose?.pitch ?? 0) * scale - m.pitch) * ease;
    m.yaw += ((pose?.yaw ?? 0) * scale - m.yaw) * ease;
    m.roll += ((pose?.roll ?? 0) * scale - m.roll) * ease;
    return {
      pitch: this.restPitch + pitch + m.pitch,
      yaw: yaw + m.yaw,
      roll: this.restRoll + roll + m.roll,
    };
  }

  /** Le regard de l'image ; rend le saut (rad) qu'il vient de faire, pour les clignements qu'il entraîne. */
  private updateGaze(dt: number): number {
    const asleep = this.sleepPhase !== "awake";
    const listening = this.clock - this.lastTypingAt < LISTENING_HOLD_S;
    let target: Gaze;
    if (asleep) target = { onViewer: 0, yaw: 0, pitch: 0.3 };
    else if (this.readingLeft > 0) {
      // elle balaie les lignes du message, sous son visage
      const sweep = Math.sin(this.clock * 2.2) * 0.12;
      target = { onViewer: 0, yaw: sweep, pitch: 0.35 };
    } else if (this.composing) {
      // elle compose : les yeux en haut et de côté, qui reviennent de temps en temps
      const away = Math.floor((this.replyPendingFor ?? 0) / 2.2) % 3 !== 2;
      target = away ? { onViewer: 0, yaw: 0.28, pitch: -0.22 } : { onViewer: 1, yaw: 0, pitch: 0 };
    } else {
      // sur la personne, avec de petits évitements, rares quand elle écoute ou parle
      this.nextAversion -= dt;
      if (this.aversion) {
        this.aversion.left -= dt;
        if (this.aversion.left <= 0) this.aversion = null;
      } else if (this.nextAversion <= 0 && !listening) {
        const side = this.random() < 0.5 ? -1 : 1;
        this.aversion = { yaw: side * (0.15 + this.random() * 0.2), pitch: (this.random() - 0.4) * 0.2, left: 0.6 + this.random() * 0.9 };
        this.nextAversion = (this.speech ? 5 : 3) + this.random() * 5;
      }
      target = this.aversion ? { onViewer: 0, yaw: this.aversion.yaw, pitch: this.aversion.pitch } : { onViewer: 1, yaw: 0, pitch: 0 };
    }
    const before = this.gaze;
    // les yeux sautent vite (une saccade), sauf pour se fermer sur le sommeil
    const k = Math.min(1, dt * (asleep ? 2 : 14));
    this.gaze = {
      onViewer: before.onViewer + (target.onViewer - before.onViewer) * k,
      yaw: before.yaw + (target.yaw - before.yaw) * k,
      pitch: before.pitch + (target.pitch - before.pitch) * k,
    };
    return Math.hypot(this.gaze.yaw - before.yaw, this.gaze.pitch - before.pitch) + Math.abs(this.gaze.onViewer - before.onViewer) * 0.3;
  }
}

/** La longueur d'un texte une fois ses jetons de voix retirés : où tombe un jeton dans la bulle qu'on lit. */
function visibleLength(raw: string): number {
  return raw.replace(/\[[A-Z_]+(?::\d+)?\]/gi, "").replace(/\s+/g, " ").trimStart().length;
}
