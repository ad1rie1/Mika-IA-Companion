/**
 * La bouche articule le français qu'elle dit. Jumeau de `LipSync.kt` (app Android) : les deux doivent rester
 * d'accord.
 *
 * Le texte devient des trames de visèmes (`frenchVisemes.ts`) ; ce fichier fait le rendu : coarticulation, poursuite
 * asymétrique, plafond d'ouverture face à la bouche des autres expressions, sortie vers les morphoses.
 *
 * Il n'y a pas de voix à suivre : la réponse s'affiche dans la bulle, et un curseur exact (le caractère qui apparaît)
 * arrive à CHAQUE image. Y sauter à chaque fois remettrait sans cesse la trame à zéro — plus d'anticipation, une
 * bouche qui hoquette sur chaque lettre. D'où `trackChar` : le plan joue à son rythme tant qu'il reste près du texte
 * (une marge morte de quelques caractères, celle de l'écart naturel entre un affichage régulier et des phonèmes qui
 * n'ont pas tous la même durée), accélère ou ralentit en douceur quand il s'en écarte, et ne saute que sur un vrai
 * saut du curseur.
 *
 * Pur : ni three ni DOM.
 */
import { AROUSAL } from "./affect";
import { VISEMES, frames as visemeFrames, spokenLength, visemeMorph, type Frame, type Viseme } from "./frenchVisemes";
import type { Bind } from "./vrmDocument";

/** Un morceau de la réponse : du texte prononcé (à sa position dans la réponse, −1 sans position), ou un temps sans
 * parole. */
export type PlanSegment = { kind: "speech"; text: string; start: number } | { kind: "silence"; ms: number };

// --- Cadence ---

/** Cadence par défaut, en ms par caractère prononcé. */
export const DEFAULT_MS_PER_CHAR = 60;

/** La cadence suit le débit (multiplicateur d'émotion × persona), bornée comme lui. */
export function msPerCharForRate(rate: number): number {
  const r = Number.isFinite(rate) && rate > 0 ? clamp(rate, 0.5, 2) : 1;
  return DEFAULT_MS_PER_CHAR / r;
}

// --- Articulation ---

export const ARTICULATION_MIN = 0.4;
export const ARTICULATION_MAX = 1.2;
/** Part de la réduction d'articulation subie par les fermetures : une voix lasse ouvre moins la bouche, mais ses
 * « p » ferment toujours les lèvres. */
const CLOSURE_ARTICULATION_SHARE = 0.3;

/**
 * Amplitude de la bouche selon ce qu'elle ressent : une voix excitée articule grand, une voix triste, ennuyée ou
 * fatiguée entrouvre à peine les lèvres. Arousal × intensité, moins la fatigue.
 */
export function articulationFor(emotion: string, intensity: number, fatigue = 0): number {
  const arousal = Object.prototype.hasOwnProperty.call(AROUSAL, emotion) ? AROUSAL[emotion] : 0;
  const a = arousal * (Number.isNaN(intensity) ? 0 : clamp(intensity, 0, 1));
  const f = Number.isNaN(fatigue) ? 0 : clamp(fatigue, 0, 1);
  return clamp(1 + 0.35 * a - 0.25 * f, 0.6, 1.15);
}

// --- Prosodie ---

const PROSODY_TOKEN = /\[(PAUSE(?::(\d+))?|SIGH|LAUGH|BREATH)\]/gi;
/** Durée des effets non verbaux, celle que la voix du web leur réservait. */
export const SIGH_MS = 600;
export const LAUGH_MS = 900;
export const BREATH_MS = 350;
export const DEFAULT_PAUSE_MS = 500;

/**
 * Le découpage d'une réponse : ce qui se prononce (à sa position dans la réponse, blancs de bord retirés), et le temps
 * réservé sans un mot. `[PAUSE:400]` est un silence de 400 ms (50…3000, 500 sans valeur), `[SIGH]`, `[LAUGH]` et
 * `[BREATH]` celui de leur effet. Sans lui, la bouche articulerait les caractères de « [PAUSE:400] ».
 */
export function speechPlan(text: string): PlanSegment[] {
  const out: PlanSegment[] = [];
  const pushSpeech = (from: number, to: number): void => {
    const raw = text.slice(from, to);
    const lead = raw.length - raw.trimStart().length;
    const chunk = raw.trim();
    if (chunk.length > 0) out.push({ kind: "speech", text: chunk, start: from + lead });
  };
  let cursor = 0;
  for (const match of text.matchAll(PROSODY_TOKEN)) {
    const at = match.index ?? 0;
    if (at > cursor) pushSpeech(cursor, at);
    const kind = match[1].toUpperCase();
    let ms: number;
    if (kind.startsWith("PAUSE")) {
      const digits = match[2];
      ms = digits === undefined || digits === "" ? DEFAULT_PAUSE_MS : clamp(Number(digits), 50, 3000);
    } else if (kind === "SIGH") ms = SIGH_MS;
    else if (kind === "LAUGH") ms = LAUGH_MS;
    else ms = BREATH_MS;
    out.push({ kind: "silence", ms });
    cursor = at + match[0].length;
  }
  if (cursor < text.length) pushSpeech(cursor, text.length);
  return out;
}

// --- Visèmes et sortie ---

const VISEME_COUNT = VISEMES.length;
const SIL = 0;

/** Visèmes effectivement pilotés : `sil` est l'absence de tous les autres. */
export const DRIVEN_VISEMES: readonly Viseme[] = VISEMES.filter((v) => v !== "sil");
export const VRC_VISEME_MORPHS: readonly string[] = DRIVEN_VISEMES.map(visemeMorph);

/** Les cinq préréglages de bouche VRM (noms VRM 1.0 / three-vrm ; un VRM 0.x les nomme a, i, u, e, o). */
export const MOUTH_PRESETS: readonly string[] = ["aa", "ih", "ou", "ee", "oh"];

/**
 * Repli sur les préréglages VRM. Une fermeture (`PP`) n'a pas de préréglage : c'est la bouche au repos, que l'attaque
 * rapide de la fermeture rend lisible entre deux voyelles. C'est aussi ce que fait le modèle de Mika : son `vrc.v_pp`
 * d'origine ne déplace aucun sommet, la fermeture y est déjà « les autres visèmes qui s'effacent vite ». Les voyelles
 * plafonnent sous 1 : un préréglage est une forme pleine, et les modèles génériques l'ont souvent généreuse.
 */
export const PRESET_FALLBACK: Readonly<Record<Viseme, Readonly<Record<string, number>>>> = {
  sil: {},
  PP: {},
  FF: { ih: 0.25 },
  TH: { ee: 0.2, aa: 0.1 },
  DD: { ih: 0.3, aa: 0.12 },
  kk: { aa: 0.3, ih: 0.15 },
  CH: { ou: 0.45, ih: 0.15 },
  SS: { ih: 0.35, ee: 0.25 },
  nn: { ih: 0.25, aa: 0.1 },
  RR: { ou: 0.25, aa: 0.15 },
  aa: { aa: 0.8 },
  E: { ee: 0.6, aa: 0.15 },
  ih: { ih: 0.7 },
  oh: { oh: 0.75 },
  ou: { ou: 0.75 },
};

// --- Coarticulation ---
// On ne passe pas d'une forme à l'autre au changement de trame : la bouche prépare la suivante avant de quitter la
// courante, et les muscles ont des vitesses différentes selon le geste.

/** Dernière fraction d'une trame qui glisse déjà vers la suivante… */
const ANTICIPATION = 0.3;
/** …bornée en temps : une pause de 600 ms ne prépare pas le mot suivant pendant 180 ms. */
const ANTICIPATION_MAX_MS = 70;
/** Ouverture conservée à travers un blanc entre deux mots. */
const GAP_OPENNESS = 0.7;
/** Vitesses de poursuite (1/s, lissage exponentiel indépendant de la cadence d'image). Attaque : τ ≈ 21 ms pour une
 * fermeture, 33 ms pour une autre consonne, 42 ms pour une voyelle. */
const ATTACK_CLOSURE = 48;
const ATTACK_CONSONANT = 30;
const ATTACK_VOWEL = 24;
/** Sous ce niveau, une forme qui s'éteint est éteinte. */
const REST_EPSILON = 1e-4;
/** Retour au repos (fin de phrase, pause) : plus lent que toute attaque, τ ≈ 83 ms — la bouche se détend, elle ne
 * claque pas. */
const RELEASE = 12;
/** Passage d'une forme à une autre : la sortante s'efface à peu près au rythme où l'entrante arrive (τ ≈ 38 ms).
 * Relâcher au rythme du repos ici laissait les lèvres à moitié closes pendant toute la voyelle qui suit un « p ». */
const CROSSFADE = 26;
/** …et plus vite encore quand c'est une fermeture qui arrive (τ ≈ 25 ms) : sans lui, le « a » qui s'éteint garde la
 * bouche ouverte sous le « p », et l'occlusive ne se lit pas. */
const YIELD = 40;
/** Cible totale au-dessus de laquelle une forme sortante est un passage de relais et non un retour au repos. */
const TRANSITION_MIN = 0.15;
/** Poids de forme au-dessus duquel une fermeture « tient » la cible. */
const CLOSURE_DOMINANCE = 0.3;
/** Les gestes qui doivent se voir nets : lèvres closes, lèvre sous les dents, dents serrées. */
const CLOSURES: ReadonlySet<Viseme> = new Set<Viseme>(["PP", "FF", "SS"]);
const VOWEL_VISEMES: ReadonlySet<Viseme> = new Set<Viseme>(["aa", "E", "ih", "oh", "ou"]);
const ATTACK_RATES: readonly number[] = VISEMES.map((v) =>
  CLOSURES.has(v) ? ATTACK_CLOSURE : VOWEL_VISEMES.has(v) ? ATTACK_VOWEL : ATTACK_CONSONANT,
);
const IS_CLOSURE: readonly boolean[] = VISEMES.map((v) => CLOSURES.has(v));

// --- Suivi du texte ---

/** Marge morte autour du caractère affiché, en caractères : l'écart naturel entre un affichage régulier et des
 * phonèmes de durées inégales (une voyelle tient, une lettre muette ne dure rien) reste de quelques caractères, et
 * la lecture ne doit pas en être touchée. */
export const SYNC_SLACK_CHARS = 2;
/** Écart (au-delà de la marge) qui double ou divise par deux la cadence du plan. */
export const WARP_CHARS = 4;
export const WARP_MIN = 0.5;
export const WARP_MAX = 2;
/** Au-delà, le curseur a vraiment sauté : la bouche aussi. */
export const SNAP_CHARS = 16;
/** Une bouche qui devance le texte de plus que ceci l'attend (fermée) au lieu de continuer seule. */
export const HOLD_CHARS = 8;
/** Le texte entier affiché d'un coup : au-delà de cet écart, la bouche se tait au lieu de rattraper. */
export const END_SNAP_CHARS = 8;

// --- Plafond d'ouverture ---
// D'autres couches écrivent sur la même bouche (sourire de l'émotion, micro-mouvements) et les morphoses
// s'additionnent sur les sommets.

/** Somme maximale des visèmes entre eux (deux formes en fondu = une bouche). */
export const MAX_VISEME_SUM = 1.0;
/** Somme maximale visèmes + charge buccale des autres expressions. */
export const MAX_MOUTH_TOTAL = 1.3;
/** Ce que la parole garde au minimum, même sur un visage hilare. */
export const MIN_VISEME_ALLOWANCE = 0.45;
/** Morphoses de bouche reconnues par leur nom (VRChat, ARKit, préréglages japonais). */
const MOUTH_MORPH = /mouth|jaw|lip|tongue|teeth|tooth|^vrc\.v_|^mth|^[あいうえおん]$/i;
/** Celles qui ouvrent la bouche comptent plein ; un sourire, une moue, à 40 %. */
const OPENING_MORPH = /open|jawopen|lowerdown|^あ$|^お$/i;
const SHAPE_MORPH_FACTOR = 0.4;

/** Ce qu'une expression fait à la bouche quand elle est pleine : le plus fort de ses liens de bouche, une ouverture
 * comptant plein, une forme (sourire, moue) à 40 %. 0 pour un groupe hors bouche. */
export function mouthInvolvement(binds: readonly Bind[]): number {
  let involvement = 0;
  for (const b of binds) {
    if (!MOUTH_MORPH.test(b.name)) continue;
    const factor = OPENING_MORPH.test(b.name) ? 1 : SHAPE_MORPH_FACTOR;
    involvement = Math.max(involvement, b.weight * factor);
  }
  return involvement > 0.01 ? involvement : 0;
}

function clamp(x: number, lo: number, hi: number): number {
  return x < lo ? lo : x > hi ? hi : x;
}

function smoothstep(x: number): number {
  const t = clamp(x, 0, 1);
  return t * t * (3 - 2 * t);
}

function frameShape(frame: Frame | undefined, out: Float64Array, scale: number): void {
  if (!frame || frame.gap || frame.viseme === "sil") return;
  out[VISEMES.indexOf(frame.viseme)] += frame.weight * scale;
}

interface Route {
  viseme: number;
  out: number;
  factor: number;
}

export class LipSync {
  /** Ce que la bouche écrit : les morphoses `vrc.v_*` du modèle, ou les noms des préréglages de repli (`aa`…). */
  readonly outputNames: readonly string[];
  private readonly routes: readonly Route[];
  private readonly outputValues: Float64Array;
  private readonly rawVisemes: number;
  private readonly presetRoutes: number;

  // --- Plan ---

  private frames: Frame[] = [];
  /** Instant de début de chaque trame dans le plan (ms). */
  private starts: number[] = [];
  private total = 0;
  /** Les trames qui portent un caractère (offset ≥ 0), et leurs offsets — croissants, pour la recherche. */
  private voiced: number[] = [];
  private voicedOffsets: number[] = [];
  /** Le caractère qui suit le dernier texte prononcé : un curseur au-delà a tout affiché. */
  private spokenEnd = 0;
  /** Fin de la dernière trame portant un caractère (ce qui suit n'est que silence de prosodie). */
  private speechEnd = 0;
  private msPerChar = DEFAULT_MS_PER_CHAR;

  /** Où en est le plan (ms) ; avance en temps réel, multiplié par `warp`. */
  private playhead = 0;
  private index = 0;
  private speaking = false;
  /** Cadence de la prochaine avance, posée par `trackChar` et consommée par `update`. */
  private warp = 1;
  /** La bouche attend un texte qui cale : le plan ne bouge plus, la bouche se détend. */
  private held = false;
  /** Le dernier curseur suivi : un curseur qui recule n'est pas un texte qui cale. */
  private lastTracked = Number.NEGATIVE_INFINITY;
  private resyncCount = 0;

  // --- Rendu ---

  /** Niveau lissé de chaque visème (ce que la bouche montre). */
  private readonly level = new Float64Array(VISEME_COUNT);
  private readonly target = new Float64Array(VISEME_COUNT);
  private readonly shapeA = new Float64Array(VISEME_COUNT);
  private readonly shapeB = new Float64Array(VISEME_COUNT);
  private articulation = 1;

  /** `rawMorphs` : les morphoses du modèle ; sans elles, les visèmes `vrc.v_*` sont supposés présents. */
  constructor(rawMorphs?: ReadonlySet<string> | null) {
    const names: string[] = [];
    const indexOf = (name: string): number => {
      const i = names.indexOf(name);
      if (i >= 0) return i;
      names.push(name);
      return names.length - 1;
    };
    const routes: Route[] = [];
    let raw = 0;
    let presets = 0;
    for (const viseme of DRIVEN_VISEMES) {
      const v = VISEMES.indexOf(viseme);
      const morph = visemeMorph(viseme);
      if (!rawMorphs || rawMorphs.has(morph)) {
        routes.push({ viseme: v, out: indexOf(morph), factor: 1 });
        raw++;
        continue;
      }
      for (const [preset, factor] of Object.entries(PRESET_FALLBACK[viseme])) {
        routes.push({ viseme: v, out: indexOf(preset), factor });
        presets++;
      }
    }
    this.routes = routes;
    this.outputNames = names;
    this.outputValues = new Float64Array(names.length);
    this.rawVisemes = raw;
    this.presetRoutes = presets;
  }

  /**
   * « visemes » : la bouche n'écrit que les morphoses VRChat ; « presets » : seulement les cinq voyelles VRM ;
   * « mixed » : un jeu VRChat incomplet, complété par les préréglages. Un `vrc.v_pp` absent ne fait pas un jeu
   * incomplet : la fermeture n'a pas de préréglage, rien n'est écrit à sa place.
   */
  get outputMode(): "visemes" | "presets" | "mixed" {
    if (this.rawVisemes === 0) return "presets";
    if (this.presetRoutes === 0) return "visemes";
    return "mixed";
  }

  /** Ruptures imposées par `trackChar` — sauts, attentes, silences de fin (diagnostic et tests : une lecture suivie
   * n'en fait aucune). */
  get resyncs(): number {
    return this.resyncCount;
  }

  /**
   * Amplitude des mouvements de bouche (0,4–1,2 ; 1 = normal). Une voix lasse ou triste articule moins : ~0,6–0,8. Les
   * fermetures n'en subissent qu'une part, pour que les « p » restent des « p ».
   */
  setArticulation(scale: number): void {
    this.articulation = Number.isFinite(scale) ? clamp(scale, ARTICULATION_MIN, ARTICULATION_MAX) : 1;
  }

  /** Chemin sans position : un texte et une durée totale ; les trames portent −1 et refusent un recalage. */
  startTextDriven(text: string, durationMs: number): void {
    const ms = durationMs / Math.max(1, spokenLength(text));
    this.begin(visemeFrames(text, ms, -1), ms, 0);
  }

  /**
   * Joue un plan : chaque silence réservé par un jeton de prosodie devient une trame bouche fermée de sa durée exacte,
   * et seuls les caractères prononcés reçoivent du temps de parole.
   */
  startFromPlan(plan: readonly PlanSegment[], msPerChar: number = DEFAULT_MS_PER_CHAR): void {
    const ms = Number.isFinite(msPerChar) && msPerChar > 0 ? msPerChar : DEFAULT_MS_PER_CHAR;
    const out: Frame[] = [];
    let end = 0;
    for (const segment of plan) {
      if (segment.kind === "silence") {
        out.push({ viseme: "sil", weight: 0, duration: segment.ms, charOffset: -1, gap: false });
      } else {
        out.push(...visemeFrames(segment.text, ms, segment.start));
        if (segment.start >= 0) end = Math.max(end, segment.start + segment.text.length);
      }
    }
    this.begin(out, ms, end);
  }

  private begin(plan: Frame[], ms: number, end: number): void {
    this.frames = plan;
    this.msPerChar = ms;
    this.starts = new Array<number>(plan.length);
    let t = 0;
    for (let k = 0; k < plan.length; k++) {
      this.starts[k] = t;
      t += plan[k].duration;
    }
    this.total = t;
    this.voiced = [];
    for (let k = 0; k < plan.length; k++) if (plan[k].charOffset >= 0) this.voiced.push(k);
    this.voicedOffsets = this.voiced.map((k) => plan[k].charOffset);
    this.spokenEnd = end;
    const last = this.voiced[this.voiced.length - 1];
    this.speechEnd = last === undefined ? 0 : this.starts[last] + plan[last].duration;
    this.playhead = 0;
    this.index = 0;
    this.warp = 1;
    this.held = false;
    this.lastTracked = Number.NEGATIVE_INFINITY;
    // Un plan vide n'a rien à dire : il ne « parle » pas.
    this.speaking = plan.length > 0;
  }

  /**
   * Recalage franc : sur la première trame qui porte ce caractère ou un suivant ; au-delà du dernier caractère voisé,
   * sur la dernière trame voisée. Avant ou arrière, et ranime un plan fini. Rend false si le plan n'a aucune trame
   * positionnée.
   */
  seekToChar(charIndex: number): boolean {
    if (this.frames.length === 0 || this.voiced.length === 0) return false;
    const p = this.upperBound(charIndex - 1); // première trame voisée d'offset ≥ charIndex
    this.moveTo(this.voiced[p < this.voiced.length ? p : this.voiced.length - 1]);
    return true;
  }

  /**
   * Suivi image par image d'un curseur exact : `charIndex` est le caractère du texte d'origine en train d'apparaître
   * (le nombre de caractères déjà affichés). Le plan n'est touché que s'il s'éloigne du texte :
   *  - dans la marge (`SYNC_SLACK_CHARS` autour du caractère courant), rien — la lecture reste exactement celle du
   *    plan, coarticulation comprise ;
   *  - un peu au-delà, le plan accélère (jusqu'à ×`WARP_MAX`) ou ralentit (jusqu'à ×`WARP_MIN`) : la bouche rattrape
   *    le texte sans saut ;
   *  - un curseur qui saute en avant de plus de `SNAP_CHARS` : saut franc au début du caractère ;
   *  - un curseur qui revient en arrière au-delà de `SNAP_CHARS` : saut arrière, et un plan fini se ranime ;
   *  - un texte qui cale (le plan le devance de plus de `HOLD_CHARS`) : la bouche l'attend, fermée, et reprend où
   *    elle en était quand il la rejoint — sauter en arrière la ferait bégayer la même syllabe en boucle ;
   *  - le texte entier affiché d'un coup alors que la bouche en est loin (`END_SNAP_CHARS`) : elle se tait et se
   *    referme en douceur plutôt que de sauter sur la dernière syllabe.
   * Rend false si le plan n'a aucune trame positionnée (rien à suivre).
   */
  trackChar(charIndex: number): boolean {
    if (this.frames.length === 0 || this.voiced.length === 0) return false;
    const backward = charIndex < this.lastTracked;
    this.lastTracked = charIndex;
    const atEnd = charIndex >= this.spokenEnd;
    let first = 0;
    let lo: number;
    let hi: number;
    if (atEnd) {
      lo = this.speechEnd;
      hi = this.total;
    } else {
      // Le caractère est « dit » par la dernière trame ancrée sur lui ou avant lui (une lettre muette, le « a » de
      // « eau », un jeton de prosodie appartiennent à ce qui les précède) ; son domaine court jusqu'à la première
      // trame ancrée après lui.
      const next = this.upperBound(charIndex);
      const anchor = next - 1;
      first = anchor < 0 ? 0 : this.voiced[this.lowerBound(this.voicedOffsets[anchor])];
      lo = this.starts[first];
      hi = next < this.voiced.length ? this.starts[this.voiced[next]] : this.total;
    }
    const slack = SYNC_SLACK_CHARS * this.msPerChar;
    const at = Math.min(this.playhead, this.total);
    const drift = at < lo - slack ? lo - slack - at : at > hi + slack ? hi + slack - at : 0;
    // Le texte a rejoint une bouche qui l'attendait : elle reprend là où elle s'était arrêtée.
    if (drift >= 0) this.held = false;
    if (drift === 0) return true;
    if (atEnd && drift > END_SNAP_CHARS * this.msPerChar) {
      this.speaking = false;
      this.held = false;
      this.playhead = this.total;
      this.index = this.frames.length;
      this.resyncCount++;
      return true;
    }
    if (drift > SNAP_CHARS * this.msPerChar || (backward && -drift > SNAP_CHARS * this.msPerChar)) {
      this.moveTo(first);
      this.resyncCount++;
      return true;
    }
    if (this.speaking && !this.held && -drift > HOLD_CHARS * this.msPerChar) {
      this.held = true;
      this.resyncCount++;
      return true;
    }
    // Un plan fini un peu tôt n'a plus rien à ralentir : la dernière syllabe est dite.
    if (this.speaking && !this.held) this.warp = clamp(1 + drift / (WARP_CHARS * this.msPerChar), WARP_MIN, WARP_MAX);
    return true;
  }

  /** Caractère de la trame courante (−1 hors plan ou dans un silence) — tests et diagnostic. */
  get currentCharOffset(): number {
    return this.frames[this.index]?.charOffset ?? -1;
  }

  /** Visème de la trame courante (`sil` hors plan) — tests et diagnostic. */
  get currentViseme(): Viseme {
    return this.frames[this.index]?.viseme ?? "sil";
  }

  /** La bouche se tait : le plan est oublié, et elle revient au repos à la vitesse du relâchement. */
  stop(): void {
    this.speaking = false;
    this.frames = [];
    this.starts = [];
    this.voiced = [];
    this.voicedOffsets = [];
    this.total = 0;
    this.playhead = 0;
    this.index = 0;
    this.warp = 1;
    this.held = false;
  }

  get isSpeaking(): boolean {
    return this.speaking;
  }

  /** Niveau lissé d'un visème, même sans morphose pour l'écrire (la fermeture `PP` de Mika) — tests et diagnostic. */
  levelOf(viseme: Viseme): number {
    return this.level[VISEMES.indexOf(viseme)];
  }

  /** Avance de `dt` secondes : le plan, puis la bouche vers sa forme. */
  update(dt: number): void {
    const step = Number.isFinite(dt) && dt > 0 ? dt : 0;
    this.target.fill(0);
    if (this.speaking && !this.held && this.frames.length > 0) {
      this.playhead += step * 1000 * this.warp;
      while (this.index < this.frames.length && this.playhead >= this.starts[this.index] + this.frames[this.index].duration) {
        this.index++;
      }
      if (this.index < this.frames.length) this.coarticulatedTarget(this.target);
      else this.speaking = false;
    }
    this.warp = 1;
    this.follow(this.target, step);
  }

  /**
   * Les poids à écrire, sous le plafond d'ouverture. `mouthLoad` (0…1) est ce que les autres expressions font déjà à
   * la bouche cette image (`mouthInvolvement`, combinées en « ou » probabiliste) : un « a » plein sur une bouche déjà
   * ouverte par la surprise déforme le visage, la parole n'a alors droit qu'à ce qui reste — jamais moins que
   * `MIN_VISEME_ALLOWANCE` (on parle encore en riant).
   */
  forEachOutput(mouthLoad: number, action: (name: string, weight: number) => void): void {
    const values = this.render(mouthLoad);
    for (let o = 0; o < this.outputNames.length; o++) action(this.outputNames[o], values[o]);
  }

  private render(mouthLoad: number): Float64Array {
    const load = Number.isFinite(mouthLoad) ? clamp(mouthLoad, 0, 1) : 0;
    let sum = 0;
    for (let c = 0; c < VISEME_COUNT; c++) if (c !== SIL) sum += this.level[c];
    const allowance = Math.max(MIN_VISEME_ALLOWANCE, Math.min(MAX_VISEME_SUM, MAX_MOUTH_TOTAL - load));
    const scale = sum > allowance ? allowance / sum : 1;
    this.outputValues.fill(0);
    for (const route of this.routes) this.outputValues[route.out] += this.level[route.viseme] * route.factor * scale;
    for (let o = 0; o < this.outputValues.length; o++) this.outputValues[o] = Math.min(1, this.outputValues[o]);
    return this.outputValues;
  }

  // --- Plan : positions ---

  /** Le plan repart du début de la trame `frame` (la trame est remise à zéro : c'est un saut, pas une lecture). */
  private moveTo(frame: number): void {
    this.index = frame;
    this.playhead = this.starts[frame];
    this.speaking = true;
    this.held = false;
    this.warp = 1;
  }

  /** Première position de `voicedOffsets` dont l'offset dépasse `offset`. */
  private upperBound(offset: number): number {
    let lo = 0;
    let hi = this.voicedOffsets.length;
    while (lo < hi) {
      const mid = (lo + hi) >>> 1;
      if (this.voicedOffsets[mid] <= offset) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }

  /** Première position de `voicedOffsets` dont l'offset vaut au moins `offset`. */
  private lowerBound(offset: number): number {
    let lo = 0;
    let hi = this.voicedOffsets.length;
    while (lo < hi) {
      const mid = (lo + hi) >>> 1;
      if (this.voicedOffsets[mid] < offset) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }

  // --- Rendu ---

  /**
   * Forme visée maintenant : celle de la trame courante, fondue dans la dernière part de la trame (`ANTICIPATION`,
   * bornée en ms) vers celle de la suivante. Le fondu atteint la suivante pile à la frontière : la cible est continue,
   * et le lissage n'a plus qu'à suivre.
   */
  private coarticulatedTarget(out: Float64Array): void {
    const frame = this.frames[this.index];
    const timer = this.playhead - this.starts[this.index];
    const progress = frame.duration > 0 ? Math.min(1, timer / frame.duration) : 1;

    this.shapeAt(this.index, progress, this.shapeA);
    let blend = 0;
    if (this.index + 1 < this.frames.length) {
      const window = Math.min(ANTICIPATION * frame.duration, ANTICIPATION_MAX_MS);
      const remaining = frame.duration - timer;
      if (window > 0 && remaining < window) blend = smoothstep(1 - remaining / window);
    }
    if (blend > 0) {
      this.shapeAt(this.index + 1, 0, this.shapeB);
      for (let c = 0; c < VISEME_COUNT; c++) out[c] = this.shapeA[c] * (1 - blend) + this.shapeB[c] * blend;
    } else {
      out.set(this.shapeA);
    }
  }

  /** Forme d'une trame à un instant donné. Un blanc entre deux mots glisse de la forme précédente à la suivante sans
   * refermer la bouche ; une pause (`sil`) la referme. */
  private shapeAt(at: number, progress: number, out: Float64Array): void {
    out.fill(0);
    const frame = this.frames[at];
    if (!frame) return;
    if (!frame.gap) {
      frameShape(frame, out, 1);
      return;
    }
    let before = at - 1;
    while (before >= 0 && this.frames[before].gap) before--;
    let after = at + 1;
    while (after < this.frames.length && this.frames[after].gap) after++;
    const t = smoothstep(progress);
    frameShape(this.frames[before], out, (1 - t) * GAP_OPENNESS);
    frameShape(this.frames[after], out, t * GAP_OPENNESS);
  }

  /**
   * Poursuite asymétrique : attaque rapide des fermetures, plus lente des voyelles ; une forme qui sort s'efface au
   * rythme de celle qui entre (vite si c'est une fermeture), et lentement seulement quand la bouche retourne au repos.
   */
  private follow(target: Float64Array, dt: number): void {
    const art = this.articulation;
    const closureArt = 1 - (1 - art) * CLOSURE_ARTICULATION_SHARE;

    let dominant = SIL;
    let wanted = 0;
    for (let c = 0; c < VISEME_COUNT; c++) {
      wanted += target[c];
      if (target[c] > target[dominant]) dominant = c;
    }
    const closing = IS_CLOSURE[dominant] && target[dominant] > CLOSURE_DOMINANCE;
    const handover = wanted > TRANSITION_MIN;

    for (let c = 0; c < VISEME_COUNT; c++) {
      if (c === SIL) continue;
      const goal = target[c] * (IS_CLOSURE[c] ? closureArt : art);
      const current = this.level[c];
      const rate =
        goal > current ? ATTACK_RATES[c] : closing && c !== dominant ? YIELD : handover ? CROSSFADE : RELEASE;
      const next = current + (goal - current) * (1 - Math.exp(-rate * dt));
      // Une approche exponentielle n'atteint jamais zéro : une bouche revenue au repos garderait sinon treize poids
      // infimes pour toujours, que la sortie (qui omet les zéros) traînerait image après image.
      this.level[c] = goal === 0 && next < REST_EPSILON ? 0 : next;
    }
  }
}
