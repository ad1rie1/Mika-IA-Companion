/**
 * Le visage de Mika, image par image. Jumeau de `FaceDriver.kt` (app Android) : les deux doivent rester d'accord. Des
 * couches qui composent sans arbitrage parce qu'elles écrivent des groupes disjoints :
 *
 *  - l'émotion : les groupes du modèle (`Smile1`, `Sad1`…) dans leur copie « propre » (sans les symboles manga ni les
 *    morphoses du regard), l'apparition à la vitesse propre de l'émotion, la disparition plus lente, l'émotion
 *    secondaire du mélange à une part de son poids, une respiration de quelques pour cent qui empêche un visage tenu
 *    de se figer, et les paupières lourdes de la fatigue (`Sleepy`). Une bouche que l'émotion ouvre (le rire,
 *    l'émerveillement) ne reste ouverte qu'à son arrivée et tant qu'elle parle : au repos, elle se referme en sourire ;
 *  - la physiologie : rougeur, larmes, pupilles, sur leurs propres horloges, lentes ;
 *  - le clignement : cadence irrégulière modulée par l'émotion, la parole et la fatigue, clignements évoqués par un
 *    saut du regard, yeux fermés pendant le sommeil et frémissement du sommeil paradoxal ;
 *  - les micro-mouvements : dérive continue et asymétrique des formes ARKit du modèle, accents par émotion, sourcils
 *    levés par les temps forts de la parole ;
 *  - la bouche qui parle (`lipSync.ts`) : les visèmes du texte de sa réponse, au rythme où la bulle l'affiche
 *    (`startSpeech`, `seekSpeech`), sous un plafond qui laisse la place à la bouche que l'émotion dessine déjà.
 *  - la caresse (`setTouch`, ADR 0354) : les yeux qui se ferment et le sourire doux d'une tête qu'on caresse, devant
 *    lesquels l'émotion s'efface en partie et le clignement se tait, et la rougeur qui monte.
 *
 * Sort des poids par NOM de morphose (le visage est découpé par matériau : chaque maillage retrouve les siennes).
 * Comme three-vrm, chaque groupe est d'abord borné à 0…1 puis ses liens s'additionnent ; la somme est ensuite bornée à
 * 0…1 (three ne la borne pas, mais un poids au-delà de 1 déforme). Une morphose à 0 est omise.
 *
 * Ce que le web ajoute : un modèle sans les groupes du modèle acheté (le modèle libre du dépôt, tout VRM générique)
 * se replie, émotion par émotion, sur les préréglages standard (`happy`, `sad`…). Et la physiologie, qui écrit des
 * morphoses hors de tout groupe, ne les écrit que si le modèle les porte.
 *
 * `morphNames` : les morphoses que porte le modèle (`VrmFace.morphNames`), pour que la bouche se replie sur les
 * préréglages a/i/u/e/o d'un modèle sans visèmes VRChat et que la physiologie se taise sur un modèle qui n'en a pas
 * les morphoses. Sans elles, toutes sont supposées présentes.
 *
 * Pur : ni three ni DOM ; le hasard (cadence des clignements) est injecté.
 */
import {
  DEFAULT_MS_PER_CHAR,
  LipSync,
  MOUTH_PRESETS,
  articulationFor,
  mouthInvolvement,
  speechPlan,
} from "./lipSync";
import type { Bind, Expression } from "./vrmDocument";
import { vroidFace } from "./vroidFace";

export const NEUTRAL = "neutral";
export const AWAKE = "awake";
const REM = "rem";

/** Les 29 émotions du serveur (`Emotion`, dans `backend/src/mika/vocab/affect.py`). */
export const EMOTION_NAMES: readonly string[] = [
  "neutral",
  "happy", "excited", "love", "proud", "grateful", "playful", "amused", "hopeful", "relieved",
  "sad", "angry", "scared", "disgusted", "frustrated", "lonely", "anxious", "bored", "jealous",
  "surprised", "thinking", "confused", "embarrassed", "nostalgic", "dreamy", "determined", "mischievous",
  "curious", "melancholic",
];
const EMOTION_SET: ReadonlySet<string> = new Set(EMOTION_NAMES);

type Recipe = Readonly<Record<string, number>>;

// --- Émotion ---

/**
 * Recettes du modèle acheté, poids à l'intensité 1. Les noms sont les groupes du modèle (sensibles à la casse), joués
 * dans leur copie propre : les sourcils, paupières et bouche de l'auteur, SANS les symboles qu'il y a joints —
 * `Shocked` dessinait des yeux en spirale et une goutte de sueur à chaque surprise, `Sad1`/`Sad3`/`Angry1`/`LMAO` une
 * larme à toute intensité, `Healthy` (déterminée) des cernes, `BadSmile2` (jalouse) des yeux noirs, `Numbly`
 * (réfléchit) des spirales, `Hau` (confuse) des yeux en ><. La rougeur et les larmes viennent de la physiologie, sur
 * leur propre horloge. Le standard `angry` de ce modèle est vide : la colère passe forcément par ces groupes.
 */
export const EMOTION_RECIPES: Readonly<Record<string, Recipe>> = {
  neutral: {},

  happy: { Smile1: 1.0 },
  excited: { Joy2: 0.9, InWonder: 0.2 },
  love: { Love1: 0.9 },
  proud: { Prond: 0.9 }, // sic — l'auteur du modèle écrit « proud » ainsi
  grateful: { Smile2: 0.8, Relaxy: 0.15 },
  playful: { Smile4: 0.7, Wink1: 0.25 },
  amused: { LMAO: 0.8 },
  hopeful: { Smile3: 0.5, InWonder: 0.35 },
  relieved: { Relaxy: 0.7, Smile2: 0.2 },

  sad: { Sad1: 0.85 },
  angry: { Angry4: 0.7, Angry1: 0.3 },
  scared: { Shocked2: 0.7, Pain: 0.25 },
  disgusted: { Disgust: 0.85 },
  frustrated: { Angry2: 0.6, GiveUp: 0.25 },
  lonely: { Sad3: 0.8 },
  anxious: { Pain: 0.45, Sad1: 0.25 },
  bored: { Boring: 0.85 },
  jealous: { BadSmile2: 0.5, Angry2: 0.35 },

  surprised: { Shocked: 0.9 },
  thinking: { Numbly: 0.35, Interesting: 0.15 },
  confused: { Hau: 0.55 },
  embarrassed: { Shy: 0.85 },
  nostalgic: { Sad2: 0.3, Smile2: 0.35, Relaxy: 0.2 },
  dreamy: { InWonder: 0.55, Relaxy: 0.3 },
  determined: { Healthy: 0.6, Angry4: 0.2 },
  mischievous: { BadSmile1: 0.65, Taunt1: 0.2 },
  curious: { Interesting: 0.75 },
  melancholic: { Sad2: 0.55, Relaxy: 0.2 },
};

/**
 * Le repli d'un modèle qui n'a que les préréglages standard (noms VRM 1.0), poids à l'intensité 1. Les préréglages
 * absents sont ignorés : sur un VRM 0.x sans `surprised`, la joie excitée n'est que joie.
 */
export const STANDARD_EMOTION_RECIPES: Readonly<Record<string, Recipe>> = {
  neutral: {},

  happy: { happy: 1.0 },
  excited: { happy: 0.8, surprised: 0.4 },
  love: { happy: 0.7, relaxed: 0.6 },
  proud: { happy: 0.6, relaxed: 0.3 },
  grateful: { happy: 0.7, relaxed: 0.4 },
  playful: { happy: 0.7, surprised: 0.2 },
  amused: { happy: 0.8, surprised: 0.15 },
  hopeful: { happy: 0.4, relaxed: 0.3 },
  relieved: { relaxed: 0.8, happy: 0.3 },

  sad: { sad: 1.0 },
  angry: { angry: 1.0 },
  scared: { surprised: 0.6, sad: 0.4 },
  disgusted: { angry: 0.6, sad: 0.3 },
  frustrated: { angry: 0.7, sad: 0.3 },
  lonely: { sad: 0.7, relaxed: 0.2 },
  anxious: { sad: 0.4, surprised: 0.3 },
  bored: { relaxed: 0.3, neutral: 0.4 },
  jealous: { angry: 0.5, sad: 0.4 },

  surprised: { surprised: 1.0 },
  thinking: { neutral: 0.3, relaxed: 0.2 },
  confused: { surprised: 0.4, sad: 0.25 },
  embarrassed: { happy: 0.3, sad: 0.3, surprised: 0.2 },
  nostalgic: { sad: 0.4, happy: 0.3, relaxed: 0.2 },
  dreamy: { relaxed: 0.7, happy: 0.3 },
  determined: { angry: 0.3, neutral: 0.3 },
  mischievous: { happy: 0.6, surprised: 0.2 },
  curious: { surprised: 0.4, happy: 0.2 },
  melancholic: { sad: 0.6, relaxed: 0.3 },
};

/**
 * Le visage d'une tête qu'on caresse (ADR 0354), à plein : `Relaxy` ferme les yeux et pose un sourire doux, bouche
 * close. Sur un modèle sans ce groupe, le préréglage `relaxed`.
 */
export const TOUCH_RECIPE: Recipe = { Relaxy: 1.0 };
export const STANDARD_TOUCH_RECIPE: Recipe = { relaxed: 0.9 };
/** Ce que l'émotion cède de son visage à la caresse, à plein : des yeux écarquillés ne se ferment pas à moitié. */
export const TOUCH_YIELD = 0.6;
/** Ce qu'une caresse aimée fait monter aux joues. */
export const TOUCH_BLUSH = 0.55;

/** Le préréglage VRM 0.x d'un préréglage d'émotion VRM 1.0 (`surprised` n'en a pas). */
const VRM0_EMOTION_PRESET: Readonly<Record<string, string>> = {
  happy: "joy",
  sad: "sorrow",
  relaxed: "fun",
  angry: "angry",
  neutral: "neutral",
};

/** Clé interne d'un préréglage standard : elle ne peut pas croiser un nom de groupe du modèle acheté. */
const PRESET_KEY = "preset:";

/** D'où vient le dessin d'une émotion : les groupes du modèle acheté, les préréglages standard, ou rien. */
export type RecipeSource = "model" | "presets" | "none";

/** Part d'une émotion secondaire montrée sur le visage, relative à son poids dans le mélange. Un vrai visage est
 * rarement une seule émotion : un sourire à travers la tristesse, l'inquiétude sous un rire. */
export const SECONDARY_SHARE = 0.45;
/** Sous ce rapport de poids, la secondaire est du bruit, pas un sentiment. */
export const SECONDARY_MIN_RATIO = 0.3;

/** Le visage ensommeillé du modèle (paupières lourdes, lèvres entrouvertes), nettoyé, au plus ceci sur un visage
 * éveillé fatigué. */
export const TIRED_GROUP = "Sleepy";
export const TIRED_MAX = 0.32;

/** Respiration d'une expression tenue : quelques pour cent, pour qu'un visage ne soit jamais identique au bit près
 * d'une image à l'autre. */
export const PULSE_AMPLITUDE = 0.05;

/**
 * Vitesse d'apparition par émotion (1/s de l'approche exponentielle). Les expressions n'arrivent pas toutes à la même
 * vitesse : un sursaut en ~100–200 ms, un sourire en ~300–500 ms, la tristesse et la rêverie sur presque une seconde.
 * Et chacune REPART plus lentement qu'elle n'est venue (`OFFSET_RATIO`) — un visage qui revient au neutre aussi vite
 * qu'il s'est allumé est l'un des signes les plus sûrs d'un masque.
 */
export const ONSET_SPEED: Readonly<Record<string, number>> = {
  surprised: 9,
  scared: 8,
  excited: 6,
  angry: 5,
  amused: 5,
  playful: 5,
  disgusted: 4.5,
  frustrated: 4,
  curious: 4,
  happy: 3.5,
  sad: 1.8,
  lonely: 1.8,
  melancholic: 1.6,
  nostalgic: 1.6,
  dreamy: 1.6,
  relieved: 2.2,
  bored: 2.0,
  love: 2.2,
  grateful: 2.5,
  hopeful: 2.5,
};
export const DEFAULT_ONSET_SPEED = 3.0;
export const OFFSET_RATIO = 0.6;
/** Une expression ne s'attarde jamais au-delà de ~0,8 s de constante de temps. */
export const MIN_OFFSET_SPEED = 1.2;

export function onsetSpeedFor(emotion: string): number {
  return own(ONSET_SPEED, emotion) ?? DEFAULT_ONSET_SPEED;
}

export function offsetSpeedFor(emotion: string): number {
  return Math.max(MIN_OFFSET_SPEED, onsetSpeedFor(emotion) * OFFSET_RATIO);
}

/**
 * Les morphoses qui ouvrent la bouche, dans les groupes du modèle acheté : ses bouches de joie (`MouthJoy1`…8, le rire
 * de `LMAO`, l'émerveillement d'`InWonder`) et ses bouches ouvertes (`MouthOpen1`…8, la curiosité d'`Interesting`).
 * Un rire se lit sur un instant ; tenu bouche ouverte de longues minutes de silence, il se lit comme une bouche bée.
 */
export function opensMouth(morph: string): boolean {
  return /^Mouth(Joy|Open|BigOpen)\d*$/.test(morph) || morph === "jawOpen";
}
/** Le sourire bouche fermée qui prend la place d'une bouche de joie qui se referme. */
export const CLOSED_SMILE = "MouthSmile2";
/** Ce qu'une bouche de joie refermée rend en sourire fermé. */
export const CLOSED_SMILE_SHARE = 0.8;
/** Combien de temps (s) une émotion tient la bouche ouverte après son arrivée, ou après la fin de la parole. */
export const OPEN_MOUTH_HOLD_S = 2.5;
/** Les vitesses (1/s) où la bouche de l'émotion se rouvre, et se referme : posément. */
export const OPEN_MOUTH_RISE = 6;
export const OPEN_MOUTH_FALL = 1.2;

/** Ce que le mélange donne de plus fort hors la principale, avec son poids relatif à elle. */
export interface Secondary {
  emotion: string;
  ratio: number;
}

/** La plus forte du mélange hors la principale, avec son poids relatif ; `null` quand rien ne vaut d'être montré.
 * Seule la première candidate compte : sous le seuil, on ne cherche pas plus loin. */
export function secondaryOf(primary: string, blend: ReadonlyArray<readonly [string, number]>): Secondary | null {
  if (blend.length < 2) return null;
  const top = blend.find(([name]) => name === primary)?.[1] ?? blend[0][1];
  if (!(top > 0)) return null;
  for (const [name, weight] of blend) {
    if (name === primary || name === NEUTRAL) continue;
    if (!EMOTION_SET.has(name)) continue;
    const ratio = Math.min(1, weight / top);
    return ratio >= SECONDARY_MIN_RATIO ? { emotion: name, ratio } : null;
  }
  return null;
}

/** Sinus lents et incommensurables : une expression tenue respire au lieu de se figer. */
function pulse(t: number, seed: number): number {
  return (Math.sin(t * 0.43 + seed * 2.1) + Math.sin(t * 0.79 + seed * 4.3) * 0.5) / 1.5;
}

// --- Groupes nettoyés ---

/**
 * Morphoses qui dessinent un SYMBOLE manga au lieu de bouger un visage : larmes et rougeur (à la physiologie, qui
 * leur donne leur horloge lente), gouttes de sueur, ombres, yeux en spirale / cœur / étoile / ><, yeux noirs ou
 * blancs, pupilles en tête d'épingle, reflets géants. Les groupes du modèle les mêlent au vrai mouvement du visage ;
 * on les retire des copies jouées par l'émotion.
 */
export const SYMBOL_MORPHS: ReadonlySet<string> = new Set([
  "Tear", "Tear2", "TearFlow", "EyeWatery",
  "FaceRed", "FaceRed2", "FaceRed3",
  "FaceSweat", "FaceSweat2", "FaceShadow", "FaceShadow2", "FaceShadow3",
  "FaceSnot", "FaceSnotLong", "FaceSnotBubbles", "FaceSnotBubblesBig", "FaceSnotBubblesSmall",
  "Eye@@", "EyeStar", "EyeHeart", "EyeHeartSmall", "Eye><", "Eye0 0", "Eye0 0VSmall", "Eye0 0USmall",
  "EyeBlack", "EyeWhite", "EyeStare", "EyeHide", "EyeBlackCircles",
  "EyeIrisWhite", "EyeIrisClear", "EyeIrisSmall", "EyeIrisBig",
  "EyePupilBlackLine", "EyePupilCircle", "EyePupilSmall",
  "EyeHighlightHide", "EyeHighlightBig", "EyeHighlightDown", "EyeHighlightStar", "EyeHighlightHeart",
  "Mouth△", "Mouth^", "Mouthω", "Mouth□",
]);

/** Morphoses de direction des yeux : le regard (os, saccades, évitements) décide où ils pointent — une expression qui
 * roule aussi les iris vers le haut (`Shy`, `Disgust`) se battrait avec lui. */
export function isGazeMorph(morph: string): boolean {
  return morph.toLowerCase().startsWith("eyelook");
}

export function isStripped(morph: string): boolean {
  return SYMBOL_MORPHS.has(morph) || isGazeMorph(morph);
}

// --- Physiologie ---

/** Ce que chaque émotion fait monter aux joues. */
export const BLUSH: Readonly<Record<string, number>> = {
  embarrassed: 0.95,
  love: 0.75,
  excited: 0.3,
  amused: 0.3,
  angry: 0.35,
  grateful: 0.25,
  playful: 0.2,
  proud: 0.15,
  jealous: 0.2,
  frustrated: 0.18,
  dreamy: 0.2,
  happy: 0.12,
  hopeful: 0.1,
};

/** La force avec laquelle chaque émotion pousse vers les larmes (le chagrin, ou être ému). */
export const TEARS: Readonly<Record<string, number>> = {
  sad: 1,
  lonely: 0.9,
  melancholic: 0.75,
  nostalgic: 0.45,
  anxious: 0.3,
  scared: 0.35,
  frustrated: 0.2,
  grateful: 0.45,
  relieved: 0.35,
  love: 0.3,
};
/** Sous ceci (poids × intensité), rien ne monte. */
export const TEAR_THRESHOLD = 0.45;
/** Rire aux larmes n'arrive qu'en haut de l'échelle. */
export const LAUGH_TEAR_FROM = 0.82;
/** Fuite de la charge (1/s) : règle à la fois la montée des larmes et la lenteur à sécher. */
export const TEAR_DECAY = 0.08;
const WATERY_FROM = 0.15;
const WATERY_TO = 1.2;
const TEAR_FROM = 1.2;
const TEAR_TO = 3.2;

/** Taille des pupilles : > 0 dilate, < 0 contracte. */
export const PUPIL: Readonly<Record<string, number>> = {
  love: 0.6,
  scared: 0.7,
  excited: 0.5,
  surprised: 0.5,
  curious: 0.45,
  dreamy: 0.3,
  hopeful: 0.25,
  happy: 0.2,
  thinking: 0.15,
  angry: -0.5,
  disgusted: -0.5,
  frustrated: -0.3,
  bored: -0.2,
};

export const BLUSH_RISE_S = 1.6;
export const BLUSH_FALL_S = 9;
export const PUPIL_WIDEN_S = 0.9;
export const PUPIL_NARROW_S = 0.45;

/** Les morphoses brutes de la physiologie (hors de tout groupe). */
export const PHYSIOLOGY_MORPHS: readonly string[] = [
  "FaceRed", "EyeWatery", "Tear",
  "EyeDilationLeft", "EyeDilationRight", "EyeConstrictLeft", "EyeConstrictRight",
];

function clamp(x: number, lo: number, hi: number): number {
  return x < lo ? lo : x > hi ? hi : x;
}

/** La valeur d'une table pour une clé venue du dehors : « constructor » n'est pas une émotion. */
function own<T>(table: Readonly<Record<string, T>>, key: string): T | undefined {
  return Object.prototype.hasOwnProperty.call(table, key) ? table[key] : undefined;
}

function smoothstep(lo: number, hi: number, x: number): number {
  const t = clamp((x - lo) / (hi - lo), 0, 1);
  return t * t * (3 - 2 * t);
}

/** Approche exponentielle avec des constantes de temps distinctes à la montée et à la descente. */
function approach(current: number, target: number, dt: number, riseS: number, fallS: number): number {
  const tau = target > current ? riseS : fallS;
  return current + (target - current) * (1 - Math.exp(-dt / tau));
}

// --- Clignement ---

/** Le préréglage VRM du clignement, et le nom du groupe en repli. */
export const BLINK_PRESET = "blink";
export const BLINK_GROUP = "Blink";

/** Fermeture des yeux visée par phase : l'éveil laisse le cycle de clignement piloter, le sommeil les tient presque
 * clos en continu. */
export const PHASE_EYE_CLOSURE: Readonly<Record<string, number>> = {
  awake: 0,
  light_sleep: 0.85,
  rem: 0.95, // clos, mais les paupières « frémissent »
  deep_sleep: 1.0,
};

export const EASE_SECONDS = 1.2;

/** La durée d'un clignement, en secondes : un vrai se ferme vite et se rouvre plus lentement ; un seul timing pour
 * tous est ce qui fait lire un métronome. */
interface BlinkShape {
  close: number;
  hold: number;
  open: number;
}
const QUICK: BlinkShape = { close: 0.055, hold: 0.02, open: 0.09 };
const SOFT: BlinkShape = { close: 0.13, hold: 0.07, open: 0.2 };

/** Clignements évoqués par le regard : un grand saut s'accompagne d'un clignement environ une fois sur trois (les
 * paupières suivent le saut) ; un petit saut de fixation, jamais. */
export const GAZE_BLINK_MIN_SHIFT = 0.12;
export const GAZE_BLINK_P = 0.35;
/** Pas de clignement évoqué sur les talons d'un autre clignement. */
export const GAZE_BLINK_REFRACTORY_S = 0.6;

/** Les émotions en alerte clignent plus souvent ; celles de basse énergie plus lentement, et préfèrent le clignement
 * long, paupières lourdes. */
export const RESTLESS: ReadonlySet<string> = new Set(["excited", "scared", "anxious", "surprised", "angry", "frustrated"]);
export const HEAVY: ReadonlySet<string> = new Set(["bored", "dreamy", "melancholic", "sad", "lonely", "relieved", "nostalgic"]);

// --- Micro-mouvements ---

/** Bruit organique bon marché : trois sinus incommensurables, qui ne se répètent jamais visiblement. */
function noise(t: number, seed: number): number {
  return (
    (Math.sin(t * 0.37 + seed * 1.7) + Math.sin(t * 0.91 + seed * 3.1) * 0.5 + Math.sin(t * 1.53 + seed * 5.3) * 0.25) /
    1.75
  );
}

/** Un canal de dérive : amplitude, repos autour duquel il module (il reste continu plutôt que de toucher 0 la moitié
 * du temps), vitesse (différente à gauche et à droite) et surcroît en parlant. */
export interface MicroChannel {
  name: string;
  amp: number;
  bias: number;
  rate: number;
  seed: number;
  talkBoost?: number;
}

/** La dérive continue. Les paires gauche/droite ont des vitesses différentes : un visage parfaitement symétrique est
 * le signe le plus sûr d'une marionnette. */
export const MICRO_CHANNELS: readonly MicroChannel[] = [
  { name: "BrowInnerUp", amp: 0.07, bias: 0.05, rate: 0.55, seed: 1, talkBoost: 1.5 },
  { name: "BrowOuterUpLeft", amp: 0.06, bias: 0.04, rate: 0.47, seed: 2, talkBoost: 1.4 },
  { name: "BrowOuterUpRight", amp: 0.06, bias: 0.04, rate: 0.53, seed: 3, talkBoost: 1.4 },
  { name: "EyeSquintLeft", amp: 0.05, bias: 0.03, rate: 0.61, seed: 4 },
  { name: "EyeSquintRight", amp: 0.05, bias: 0.03, rate: 0.67, seed: 5 },
  { name: "MouthDimpleLeft", amp: 0.06, bias: 0.05, rate: 0.42, seed: 6, talkBoost: 1.6 },
  { name: "MouthDimpleRight", amp: 0.06, bias: 0.05, rate: 0.38, seed: 7, talkBoost: 1.6 },
  { name: "MouthPressLeft", amp: 0.04, bias: 0.02, rate: 0.35, seed: 8 },
  { name: "MouthPressRight", amp: 0.04, bias: 0.02, rate: 0.31, seed: 9 },
  { name: "MouthShrugUpper", amp: 0.04, bias: 0.03, rate: 0.29, seed: 10 },
  { name: "CheekSquintLeft", amp: 0.035, bias: 0.02, rate: 0.44, seed: 11 },
  { name: "CheekSquintRight", amp: 0.035, bias: 0.02, rate: 0.48, seed: 12 },
];

/**
 * Accents ARKit par émotion, à l'intensité 1, tenus ≤ 0,45 pour se lire comme une nuance sur la forme de l'émotion,
 * pas comme une seconde expression concurrente. Ils font lire l'émotion avant même que la forme principale arrive, et
 * donnent quelque chose à faire à `neutral`.
 */
export const EMOTION_ACCENT: Readonly<Record<string, Recipe>> = {
  // Positives — les joues montent, les sourcils externes se lèvent, les yeux se plissent dans le sourire
  happy: { MouthSmileLeft: 0.3, MouthSmileRight: 0.3, CheekSquintLeft: 0.25, CheekSquintRight: 0.25 },
  excited: { EyeWideLeft: 0.35, EyeWideRight: 0.35, BrowOuterUpLeft: 0.3, BrowOuterUpRight: 0.3, MouthSmileLeft: 0.25, MouthSmileRight: 0.25 },
  love: { CheekSquintLeft: 0.3, CheekSquintRight: 0.3, BrowInnerUp: 0.2, MouthSmileLeft: 0.2, MouthSmileRight: 0.2 },
  proud: { BrowOuterUpLeft: 0.2, BrowOuterUpRight: 0.2, MouthSmileLeft: 0.22, MouthSmileRight: 0.22 },
  grateful: { BrowInnerUp: 0.25, MouthSmileLeft: 0.25, MouthSmileRight: 0.25, CheekSquintLeft: 0.2, CheekSquintRight: 0.2 },
  playful: { MouthSmileLeft: 0.35, MouthSmileRight: 0.15, EyeSquintLeft: 0.2, BrowOuterUpRight: 0.25 },
  amused: { MouthSmileLeft: 0.3, MouthSmileRight: 0.3, CheekSquintLeft: 0.3, CheekSquintRight: 0.3, EyeSquintLeft: 0.25, EyeSquintRight: 0.25 },
  hopeful: { BrowInnerUp: 0.3, BrowOuterUpLeft: 0.2, BrowOuterUpRight: 0.2, MouthSmileLeft: 0.15, MouthSmileRight: 0.15 },
  relieved: { BrowInnerUp: 0.2, MouthShrugUpper: 0.2, EyeSquintLeft: 0.2, EyeSquintRight: 0.2 },

  // Négatives — le sourcil interne est le muscle de la tristesse, le sourcil bas celui de la colère
  sad: { BrowInnerUp: 0.45, MouthFrownLeft: 0.3, MouthFrownRight: 0.3 },
  angry: { BrowDownLeft: 0.45, BrowDownRight: 0.45, NoseSneerLeft: 0.2, NoseSneerRight: 0.2, MouthPressLeft: 0.25, MouthPressRight: 0.25 },
  scared: { BrowInnerUp: 0.4, EyeWideLeft: 0.4, EyeWideRight: 0.4, MouthStretchLeft: 0.2, MouthStretchRight: 0.2 },
  disgusted: { NoseSneerLeft: 0.45, NoseSneerRight: 0.45, BrowDownLeft: 0.25, BrowDownRight: 0.25, MouthFrownLeft: 0.2, MouthFrownRight: 0.2 },
  frustrated: { BrowDownLeft: 0.35, BrowDownRight: 0.35, MouthPressLeft: 0.3, MouthPressRight: 0.3 },
  lonely: { BrowInnerUp: 0.35, MouthFrownLeft: 0.2, MouthFrownRight: 0.2, EyeSquintLeft: 0.15, EyeSquintRight: 0.15 },
  anxious: { BrowInnerUp: 0.4, MouthPressLeft: 0.3, MouthPressRight: 0.3, EyeWideLeft: 0.2, EyeWideRight: 0.2 },
  bored: { BrowDownLeft: 0.15, BrowDownRight: 0.15, EyeSquintLeft: 0.3, EyeSquintRight: 0.3, MouthShrugLower: 0.2 },
  jealous: { BrowDownLeft: 0.3, BrowDownRight: 0.2, MouthPressLeft: 0.3, EyeSquintRight: 0.2 },

  // Complexes — l'asymétrie est ce qui se lit « réfléchit » plutôt que « pose »
  surprised: { BrowInnerUp: 0.45, BrowOuterUpLeft: 0.4, BrowOuterUpRight: 0.4, EyeWideLeft: 0.45, EyeWideRight: 0.45 },
  thinking: { BrowDownLeft: 0.3, BrowInnerUp: 0.2, MouthPressLeft: 0.3, EyeSquintLeft: 0.2 },
  confused: { BrowInnerUp: 0.3, BrowDownRight: 0.3, BrowOuterUpLeft: 0.25, MouthShrugUpper: 0.2 },
  embarrassed: { BrowInnerUp: 0.3, EyeSquintLeft: 0.25, EyeSquintRight: 0.25, MouthShrugUpper: 0.25, CheekSquintLeft: 0.2, CheekSquintRight: 0.2 },
  nostalgic: { BrowInnerUp: 0.3, MouthSmileLeft: 0.15, MouthSmileRight: 0.15, EyeSquintLeft: 0.15, EyeSquintRight: 0.15 },
  dreamy: { BrowOuterUpLeft: 0.2, BrowOuterUpRight: 0.2, EyeSquintLeft: 0.25, EyeSquintRight: 0.25 },
  determined: { BrowDownLeft: 0.3, BrowDownRight: 0.3, MouthPressLeft: 0.25, MouthPressRight: 0.25 },
  mischievous: { MouthSmileLeft: 0.35, EyeSquintLeft: 0.3, BrowDownLeft: 0.2, BrowOuterUpRight: 0.25 },
  curious: { BrowInnerUp: 0.25, BrowOuterUpLeft: 0.3, EyeWideLeft: 0.2, EyeWideRight: 0.2 },
  melancholic: { BrowInnerUp: 0.4, MouthFrownLeft: 0.25, MouthFrownRight: 0.25, EyeSquintLeft: 0.15, EyeSquintRight: 0.15 },
};

/** Réponse des sourcils et paupières aux temps forts de la parole, à emphase = 1 / question = 1. */
export const SPEECH_BROWS: Readonly<Record<string, { emphasis: number; question: number }>> = {
  BrowInnerUp: { emphasis: 0.28, question: 0.22 },
  BrowOuterUpLeft: { emphasis: 0.32, question: 0.3 },
  BrowOuterUpRight: { emphasis: 0.3, question: 0.26 },
  EyeWideLeft: { emphasis: 0.12, question: 0.08 },
  EyeWideRight: { emphasis: 0.12, question: 0.08 },
};

/** Vitesse à laquelle les accents suivent un changement d'émotion. */
export const ACCENT_EASE = 2.5;
/** Amplitude de dérive gardée en dormant — un visage endormi respire encore. */
export const SLEEP_MICRO_SCALE = 0.18;

// --- Parole ---

/** Les préréglages de bouche sous leur nom VRM 0.x : un VRM 0.x appelle a, i, u, e, o ce que VRM 1.0 nomme aa, ih, ou,
 * ee, oh. */
const VRM0_MOUTH_PRESET: Readonly<Record<string, string>> = { aa: "a", ih: "i", ou: "u", ee: "e", oh: "o" };

/**
 * Un groupe résolu en ses liens ; un groupe binaire est tout ou rien, comme `VRMExpression.outputWeight`. `mouth` : ce
 * qu'il fait à la bouche quand il est plein (`mouthInvolvement`) — la parole lui laisse la place.
 */
class Group {
  readonly binds: readonly Bind[];
  readonly binary: boolean;
  readonly mouth: number;
  /** Par lien : 0, il n'ouvre pas la bouche ; 1, il l'ouvre ; 2, il l'ouvre en souriant (une bouche de joie). */
  readonly opening: readonly number[];

  constructor(binds: readonly Bind[], binary: boolean) {
    this.binds = binds;
    this.binary = binary;
    this.mouth = mouthInvolvement(binds);
    this.opening = binds.map((b) => (!opensMouth(b.name) ? 0 : b.name.startsWith("MouthJoy") ? 2 : 1));
  }
}

/** Un préréglage d'émotion standard : par son nom VRM 1.0, sinon par son préréglage VRM 0.x. */
function findStandardPreset(expressions: ReadonlyMap<string, Expression>, name: string): Expression | undefined {
  const vrm0 = VRM0_EMOTION_PRESET[name];
  let fallback: Expression | undefined;
  for (const e of expressions.values()) {
    const preset = e.preset.toLowerCase();
    if (preset === name) return e;
    if (fallback === undefined && vrm0 !== undefined && preset === vrm0) fallback = e;
  }
  return fallback;
}

export class FaceDriver {
  /** Les groupes des recettes et de la fatigue, sans symboles ni regard ; les préréglages standard sous `preset:`. */
  private readonly cleanGroups = new Map<string, Group>();
  /** Recette résolue par émotion : vide quand le modèle n'a pas de quoi la dessiner. */
  private readonly recipes = new Map<string, ReadonlyMap<string, number>>();
  private readonly sources = new Map<string, RecipeSource>();
  /** Le visage de la caresse, résolu comme une émotion : les groupes du modèle, sinon les préréglages. */
  private readonly touchRecipe: ReadonlyMap<string, number>;
  private readonly tiredAvailable: boolean;
  private readonly blinkGroup: Group | null;
  /** Les formes ARKit que le modèle expose, telles quelles. */
  private readonly idleGroups = new Map<string, Group>();
  /** La bouche qui parle : ses propres morphoses (`vrc.v_*`), qu'aucune autre couche n'écrit. */
  private readonly lip: LipSync;
  /** Les préréglages de bouche du repli, par nom VRM 1.0 (`aa`…). */
  private readonly presetGroups = new Map<string, Group>();
  /** Les morphoses de la physiologie que le modèle porte. */
  private readonly physiologyMorphs: ReadonlySet<string>;
  /** Le modèle porte-t-il le sourire fermé (`CLOSED_SMILE`) ? */
  private readonly closedSmile: boolean;
  private readonly composeVroid: ReturnType<typeof vroidFace>;
  private readonly random: () => number;

  // --- Entrées ---

  private emotion = NEUTRAL;
  private intensity = 0.5;
  private blendKey = "";
  private sleepPhase = AWAKE;
  private speaking = false;
  /** Fatigue 0 (fraîche) … 1 (épuisée), tirée de l'énergie du serveur. */
  private fatigue = 0;
  /** Le saut du regard noté depuis la dernière image ; consommé par elle. */
  private gazeShift = 0;
  private speechEmphasis = 0;
  private speechQuestion = 0;
  /** La caresse : ce que le visage en montre, et ce qui monte aux joues (0…1, déjà adoucis par qui la mesure). */
  private touchFace = 0;
  private touchBlush = 0;

  private time = 0;
  /** Ce que les expressions écrites cette image laissent de la bouche intacte (« ou » probabiliste de leurs charges :
   * deux demi-sourires ne comptent pas double). */
  private mouthUntouched = 1;

  // --- Émotion ---

  private readonly targetWeights = new Map<string, number>();
  /** Ce que l'émotion garde de sa bouche ouverte, 0…1 ; et combien de temps encore elle la tient entière (s). */
  private openMouth = 1;
  private openHold = OPEN_MOUTH_HOLD_S;
  private readonly currentWeights = new Map<string, number>();
  /** Paupières lourdes d'un visage fatigué (`Sleepy`), 0…`TIRED_MAX`. */
  private tiredTarget = 0;

  // --- Physiologie ---

  private blush = 0;
  private watery = 0;
  private tear = 0;
  private pupil = 0;
  /** La charge de larmes : monte avec une tristesse forte, se vide lentement. */
  private tearLoad = 0;

  // --- Clignement ---

  private blinkTimer = 0;
  private nextBlinkAt: number;
  private eyeClosure = 0;
  private remFlickerTimer = 0;
  private blinking = false;
  private elapsed = 0;
  private shape: BlinkShape = QUICK;
  /** Un second clignement rapide suit celui-ci (le double clignement humain). */
  private doublePending = false;
  /** Le clignement qui va partir EST ce second temps : il ne se re-tire jamais. */
  private secondBeatArmed = false;
  /** Le poids du groupe de clignement : il ne change que là où le cycle l'écrit, et garde sinon sa dernière valeur,
   * comme une expression three-vrm. */
  private blinkWeight = 0;

  // --- Micro-mouvements ---

  /** Accents adoucis, par forme. */
  private readonly accent = new Map<string, number>();

  /**
   * `expressions` : les groupes du modèle (`VrmFace.expressions`). `random` : le hasard des clignements, dans [0, 1).
   * `morphNames` : les morphoses du modèle (`VrmFace.morphNames`) ; sans elles, toutes sont supposées présentes.
   */
  constructor(
    expressions: ReadonlyMap<string, Expression>,
    random: () => number = Math.random,
    morphNames?: ReadonlySet<string>,
  ) {
    this.random = random;
    this.composeVroid = vroidFace(morphNames);
    this.nextBlinkAt = 3 + random() * 2;

    const wanted = new Set<string>();
    for (const recipe of Object.values(EMOTION_RECIPES)) for (const g of Object.keys(recipe)) wanted.add(g);
    for (const g of Object.keys(TOUCH_RECIPE)) wanted.add(g);
    wanted.add(TIRED_GROUP);
    for (const name of wanted) {
      const e = expressions.get(name);
      if (e) this.cleanGroups.set(name, new Group(e.binds.filter((b) => !isStripped(b.name)), e.binary));
    }
    // Un préréglage qui, nettoyé, ne bouge rien (le `angry` vide du modèle acheté) ne compte pas comme présent.
    const standard = new Set<string>();
    for (const recipe of Object.values(STANDARD_EMOTION_RECIPES)) for (const p of Object.keys(recipe)) standard.add(p);
    for (const p of Object.keys(STANDARD_TOUCH_RECIPE)) standard.add(p);
    for (const preset of standard) {
      const e = findStandardPreset(expressions, preset);
      const binds = e ? e.binds.filter((b) => !isStripped(b.name)) : [];
      if (e && binds.length > 0) this.cleanGroups.set(PRESET_KEY + preset, new Group(binds, e.binary));
    }
    for (const emotion of EMOTION_NAMES) {
      // Une recette du modèle acheté amputée d'un groupe serait une autre expression que celle que l'auteur a
      // réglée : entière ou pas du tout, et alors les préréglages standard qu'il a.
      const rich = Object.entries(EMOTION_RECIPES[emotion]);
      if (rich.length > 0 && rich.every(([g]) => this.cleanGroups.has(g))) {
        this.recipes.set(emotion, new Map(rich));
        this.sources.set(emotion, "model");
        continue;
      }
      const fallback = new Map<string, number>();
      for (const [preset, w] of Object.entries(STANDARD_EMOTION_RECIPES[emotion])) {
        if (this.cleanGroups.has(PRESET_KEY + preset)) fallback.set(PRESET_KEY + preset, w);
      }
      this.recipes.set(emotion, fallback);
      this.sources.set(emotion, fallback.size > 0 ? "presets" : "none");
    }
    const touch = Object.entries(TOUCH_RECIPE);
    if (touch.every(([g]) => this.cleanGroups.has(g))) this.touchRecipe = new Map(touch);
    else {
      const fallback = new Map<string, number>();
      for (const [preset, w] of Object.entries(STANDARD_TOUCH_RECIPE)) {
        if (this.cleanGroups.has(PRESET_KEY + preset)) fallback.set(PRESET_KEY + preset, w);
      }
      this.touchRecipe = fallback;
    }
    this.tiredAvailable = this.cleanGroups.has(TIRED_GROUP);

    // Le préréglage `blink`, pas le groupe nommé « Blink » : le modèle acheté en a deux, le préréglage et un groupe
    // maison qui baisse aussi les sourcils. Le nom ne vient qu'en repli.
    let blink: Expression | undefined;
    for (const e of expressions.values()) {
      if (e.preset.toLowerCase() === BLINK_PRESET) {
        blink = e;
        break;
      }
    }
    blink ??= expressions.get(BLINK_GROUP);
    this.blinkGroup = blink ? new Group(blink.binds, blink.binary) : null;

    const idleNames = new Set<string>();
    for (const c of MICRO_CHANNELS) idleNames.add(c.name);
    for (const name of Object.keys(SPEECH_BROWS)) idleNames.add(name);
    for (const shapes of Object.values(EMOTION_ACCENT)) for (const name of Object.keys(shapes)) idleNames.add(name);
    for (const name of idleNames) {
      const e = expressions.get(name);
      if (e) this.idleGroups.set(name, new Group(e.binds, e.binary));
    }

    for (const preset of MOUTH_PRESETS) {
      const e = expressions.get(preset) ?? expressions.get(VRM0_MOUTH_PRESET[preset]);
      if (e) this.presetGroups.set(preset, new Group(e.binds, e.binary));
    }

    this.lip = new LipSync(morphNames ?? null);
    this.physiologyMorphs = new Set(morphNames ? PHYSIOLOGY_MORPHS.filter((m) => morphNames.has(m)) : PHYSIOLOGY_MORPHS);
    this.closedSmile = morphNames ? morphNames.has(CLOSED_SMILE) : true;
  }

  /** L'émotion que le visage montre (un nom inconnu est devenu `neutral`). */
  get currentEmotion(): string {
    return this.emotion;
  }

  get currentIntensity(): number {
    return this.intensity;
  }

  /** Sa bouche joue encore le texte d'une réponse. */
  get isSpeechPlaying(): boolean {
    return this.lip.isSpeaking;
  }

  /** D'où vient le dessin d'une émotion sur ce modèle (diagnostic : combien sont rendues par ses propres groupes). */
  recipeSource(emotion: string): RecipeSource {
    return this.sources.get(emotion) ?? "none";
  }

  /** Elle parle : l'appelant le dit (`setSpeaking`), ou sa bouche joue le texte d'une réponse. */
  private get talking(): boolean {
    return this.speaking || this.lip.isSpeaking;
  }

  /**
   * L'émotion d'une réplique ou de la dérive de l'humeur. `blend` est le mélange du serveur (émotion, poids), du plus
   * fort au plus faible : la plus forte autre que la principale se montre à une part de son poids. Un nom hors des 29
   * retombe sur `neutral`.
   */
  setEmotion(emotion: string, intensity = 0.7, blend: ReadonlyArray<readonly [string, number]> = []): void {
    const name = EMOTION_SET.has(emotion) ? emotion : NEUTRAL;
    const clamped = Number.isNaN(intensity) ? 0 : clamp(intensity, 0, 1);
    const secondary = secondaryOf(name, blend);
    const key = secondary ? `${secondary.emotion}:${Math.round(secondary.ratio * 100)}` : "";
    if (name === this.emotion && clamped === this.intensity && key === this.blendKey) return;

    // une émotion qui arrive, ou qui monte, se montre entière : bouche ouverte comprise
    if (name !== this.emotion || clamped > this.intensity) this.openHold = OPEN_MOUTH_HOLD_S;
    this.emotion = name;
    this.intensity = clamped;
    this.blendKey = key;

    // La bouche articule à la mesure de ce qu'elle ressent.
    this.lip.setArticulation(articulationFor(name, clamped, this.fatigue));

    // La secondaire se montre à une part de son poids et fait de la place dans la principale.
    const primaryScale = secondary ? 1 - 0.25 * secondary.ratio : 1;
    this.targetWeights.clear();
    for (const [group, w] of this.recipes.get(name) ?? []) this.targetWeights.set(group, w * clamped * primaryScale);
    if (secondary) {
      const share = clamped * secondary.ratio * SECONDARY_SHARE;
      for (const [group, w] of this.recipes.get(secondary.emotion) ?? []) {
        this.targetWeights.set(group, Math.min(1, (this.targetWeights.get(group) ?? 0) + w * share));
      }
    }
  }

  /** Énergie 0…1 : passé ~0,55 de fatigue, les paupières s'alourdissent — lentement, ce n'est pas une expression — et
   * les clignements ralentissent. La bouche lasse l'est tout de suite, pas qu'à la réplique suivante. */
  setEnergy(energy: number): void {
    if (Number.isNaN(energy)) return;
    this.fatigue = clamp((0.55 - energy) / 0.4, 0, 1);
    this.tiredTarget = TIRED_MAX * this.fatigue;
    this.lip.setArticulation(articulationFor(this.emotion, this.intensity, this.fatigue));
  }

  /** « awake », « light_sleep », « rem », « deep_sleep » ; une phase inconnue vaut l'éveil. */
  setSleepPhase(phase: string): void {
    this.sleepPhase = own(PHASE_EYE_CLOSURE, phase) !== undefined ? phase : AWAKE;
  }

  setSpeaking(on: boolean): void {
    this.speaking = on;
  }

  /** Le saut que les yeux viennent de faire (rad) : un grand saut entraîne parfois un clignement. Plusieurs sauts entre
   * deux images comptent pour le plus grand. */
  noteGazeShift(shift: number): void {
    if (shift > this.gazeShift) this.gazeShift = shift;
  }

  /** Les temps forts de la parole, 0…1 et décroissants : un mot appuyé fait lever les sourcils, une question les tient
   * levés. Publiés par la couche de parole du corps. */
  setSpeechBeat(emphasis: number, question: number): void {
    this.speechEmphasis = Number.isNaN(emphasis) ? 0 : clamp(emphasis, 0, 1);
    this.speechQuestion = Number.isNaN(question) ? 0 : clamp(question, 0, 1);
  }

  /**
   * On lui caresse la tête (ADR 0354) : `face`, ce que son visage en montre (les yeux fermés, un sourire doux), et
   * `blush`, ce qui lui monte aux joues — 0…1, déjà adoucis (`PetOverlay`). Endormie, son visage n'en montre rien :
   * ses yeux sont déjà clos.
   */
  setTouch(face: number, blush: number): void {
    this.touchFace = Number.isNaN(face) ? 0 : clamp(face, 0, 1);
    this.touchBlush = Number.isNaN(blush) ? 0 : clamp(blush, 0, 1);
  }

  /**
   * Elle commence à dire `text` — sa réponse telle qu'elle s'affiche, Markdown léger et jetons de prosodie compris :
   * `[PAUSE:ms]`, `[SIGH]`, `[LAUGH]`, `[BREATH]` sont des silences de leur durée (la bouche se ferme), un `*` ne se
   * dit pas (la bouche glisse dessus comme sur un blanc). `msPerChar` : la cadence d'affichage, en ms par caractère. Un
   * nouveau texte remplace le précédent sans que la bouche saute : elle part de sa forme du moment.
   */
  startSpeech(text: string, msPerChar: number): void {
    const ms = Number.isFinite(msPerChar) && msPerChar > 0 ? msPerChar : DEFAULT_MS_PER_CHAR;
    this.lip.startFromPlan(speechPlan(text), ms);
  }

  /**
   * Où en est l'affichage : `cursor` est l'indice, dans le texte passé à `startSpeech`, du caractère qui apparaît (le
   * nombre de caractères déjà affichés). Fait pour être appelé à CHAQUE image : tant que la bouche suit le texte, la
   * lecture n'est pas touchée ; si elle s'en écarte, elle rattrape en douceur ; un vrai saut (toute la réponse
   * affichée d'un coup) la fait taire proprement.
   */
  seekSpeech(cursor: number): void {
    this.lip.trackChar(cursor);
  }

  /** Elle se tait : la bouche se referme en douceur, à la vitesse d'une bouche qui se détend. */
  stopSpeech(): void {
    this.lip.stop();
  }

  /** Avance de `dt` secondes ; rend le poids (0…1) de chaque morphose pilotée cette image. */
  update(dt: number): Map<string, number> {
    // Un pas invalide empoisonnerait l'état pour toujours (un NaN ne se résorbe pas).
    const step = dt > 0 && Number.isFinite(dt) ? dt : 0;
    this.time += step;
    const out = new Map<string, number>();
    this.mouthUntouched = 1;
    const touch = this.sleepPhase === AWAKE ? this.touchFace : 0;
    this.updateEmotion(step, out, 1 - TOUCH_YIELD * touch);
    for (const [name, w] of this.touchRecipe) {
      const group = this.cleanGroups.get(name);
      if (group) this.addGroup(group, w * touch, out);
    }
    this.updatePhysiology(step, out);
    this.updateBlink(step);
    this.gazeShift = 0;
    // les yeux que la caresse ferme ne clignent pas par-dessus
    if (this.blinkGroup) this.addGroup(this.blinkGroup, this.blinkWeight * (1 - touch), out);
    this.updateIdle(step, out);
    this.updateSpeech(step, out);
    this.composeVroid?.(out, this.openMouth);
    for (const [name, v] of out) {
      if (!(v > 0)) out.delete(name);
      else if (v > 1) out.set(name, 1);
    }
    return out;
  }

  // --- Émotion ---

  /** `share` : ce que l'émotion garde de son visage (elle en cède une part à la caresse). */
  private updateEmotion(dt: number, out: Map<string, number>, share: number): void {
    // Apparition à la vitesse de l'émotion, disparition plus lente — par forme, car celle qui part (l'émotion d'avant)
    // et celle qui arrive coexistent.
    const onset = Math.min(1, dt * onsetSpeedFor(this.emotion));
    const offset = Math.min(1, dt * offsetSpeedFor(this.emotion));
    const names = new Set<string>(this.targetWeights.keys());
    for (const name of this.currentWeights.keys()) names.add(name);
    if (this.tiredAvailable && this.tiredTarget > 0) names.add(TIRED_GROUP);

    // la bouche ouverte de l'émotion : entière en parlant et un instant après, refermée au repos
    if (this.talking) this.openHold = OPEN_MOUTH_HOLD_S;
    else this.openHold = Math.max(0, this.openHold - dt);
    const openTarget = this.openHold > 0 ? 1 : 0;
    const openRate = openTarget > this.openMouth ? OPEN_MOUTH_RISE : OPEN_MOUTH_FALL;
    this.openMouth += (openTarget - this.openMouth) * Math.min(1, dt * openRate);

    let seed = 0;
    for (const name of names) {
      seed++;
      const tired = this.tiredAvailable && name === TIRED_GROUP ? this.tiredTarget : 0;
      const target = (this.targetWeights.get(name) ?? 0) + tired;
      const current = this.currentWeights.get(name) ?? 0;
      const lerp = target > current ? onset : offset;
      const value = current + (target - current) * lerp;
      if (target === 0 && value < 0.001) {
        // Tout à fait éteinte : plus suivie (son 0 est l'absence de la sortie).
        this.currentWeights.delete(name);
        continue;
      }
      // On suit la valeur adoucie nette ; la respiration ne teinte que ce qui sort, elle ne s'accumule pas.
      this.currentWeights.set(name, value);
      const shaded = value * share * (1 + pulse(this.time, seed) * PULSE_AMPLITUDE);
      const group = this.cleanGroups.get(name);
      if (group) this.addGroup(group, shaded, out, true, this.openMouth);
    }
  }

  // --- Physiologie ---

  private updatePhysiology(dt: number, out: Map<string, number>): void {
    const i = clamp(this.intensity, 0, 1);
    const emotion = this.emotion;

    const blushTarget = Math.max((own(BLUSH, emotion) ?? 0) * smoothstep(0.2, 0.9, i), TOUCH_BLUSH * this.touchBlush);
    this.blush = approach(this.blush, blushTarget, dt, BLUSH_RISE_S, BLUSH_FALL_S);

    let drive = Math.max(0, (own(TEARS, emotion) ?? 0) * i - TEAR_THRESHOLD);
    if (emotion === "amused" || emotion === "playful") drive = Math.max(drive, (i - LAUGH_TEAR_FROM) * 2.5);
    this.tearLoad = Math.max(0, this.tearLoad + (drive - TEAR_DECAY * this.tearLoad) * dt);
    this.watery = smoothstep(WATERY_FROM, WATERY_TO, this.tearLoad);
    this.tear = smoothstep(TEAR_FROM, TEAR_TO, this.tearLoad) * 0.9;

    const pupilTarget = (own(PUPIL, emotion) ?? 0) * i;
    const pupilTau = pupilTarget > this.pupil ? PUPIL_WIDEN_S : PUPIL_NARROW_S;
    this.pupil = approach(this.pupil, pupilTarget, dt, pupilTau, pupilTau);

    this.addPhysiology("FaceRed", this.blush, out);
    this.addPhysiology("EyeWatery", this.watery * 0.8, out);
    this.addPhysiology("Tear", this.tear, out);
    const dilate = Math.max(0, this.pupil);
    const narrow = Math.max(0, -this.pupil);
    this.addPhysiology("EyeDilationLeft", dilate * 0.6, out);
    this.addPhysiology("EyeDilationRight", dilate * 0.6, out);
    this.addPhysiology("EyeConstrictLeft", narrow * 0.6, out);
    this.addPhysiology("EyeConstrictRight", narrow * 0.6, out);
  }

  private addPhysiology(morph: string, weight: number, out: Map<string, number>): void {
    if (this.physiologyMorphs.has(morph)) this.addRaw(morph, weight, out);
  }

  // --- Clignement ---

  private updateBlink(dt: number): void {
    // Vers la fermeture de la phase : l'éveil laisse le cycle piloter, le sommeil tient les yeux presque clos.
    const target = own(PHASE_EYE_CLOSURE, this.sleepPhase) ?? 0;
    const rate = Math.min(1, (dt / EASE_SECONDS) * 4);
    const diff = target - this.eyeClosure;
    this.eyeClosure = Math.abs(diff) < 0.0005 ? target : this.eyeClosure + diff * rate;

    if (this.sleepPhase === AWAKE) {
      // Fermeture résiduelle juste après le réveil : elle redescend avant que le cycle reprenne.
      if (this.eyeClosure > 0.02) {
        this.blinkWeight = this.eyeClosure;
        return;
      }
      this.blinkCycle(dt);
      return;
    }

    let value = this.eyeClosure;
    // Le frémissement attend que les paupières soient vraiment près de la fermeture du sommeil paradoxal : son plancher
    // de 0,7 claquerait sinon les yeux d'un coup sur un passage direct éveil → rem.
    if (this.sleepPhase === REM && this.eyeClosure > 0.75) {
      this.remFlickerTimer += dt;
      value += Math.sin(this.remFlickerTimer * 8) * 0.04;
      value = clamp(value, 0.7, 1);
    }
    this.blinkWeight = value;
  }

  private blinkCycle(dt: number): void {
    if (!this.blinking) {
      this.blinkTimer += dt;
      const gazeEvoked =
        this.gazeShift >= GAZE_BLINK_MIN_SHIFT &&
        this.blinkTimer >= GAZE_BLINK_REFRACTORY_S &&
        this.random() < GAZE_BLINK_P;
      if (this.blinkTimer >= this.nextBlinkAt) this.startBlink(false);
      else if (gazeEvoked) this.startBlink(true);
      else return;
    }

    this.elapsed += dt;
    const s = this.shape;
    const total = s.close + s.hold + s.open;
    let value: number;
    if (this.elapsed < s.close) value = this.elapsed / s.close;
    else if (this.elapsed < s.close + s.hold) value = 1;
    else if (this.elapsed < total) value = 1 - (this.elapsed - s.close - s.hold) / s.open;
    else {
      this.blinking = false;
      this.blinkTimer = 0;
      if (this.doublePending) {
        // Second temps d'un double clignement : un court écart, puis un autre rapide. Le drapeau passe à
        // `secondBeatArmed` plutôt que d'être consommé : startBlink part 70 ms plus tard et doit savoir que ce
        // clignement est le second temps, pas un nouveau tirage.
        this.doublePending = false;
        this.secondBeatArmed = true;
        this.nextBlinkAt = 0.07;
      } else {
        this.nextBlinkAt = this.sampleInterval();
      }
      value = 0;
    }
    this.blinkWeight = clamp(value, 0, 1);
  }

  private startBlink(forcedQuick: boolean): void {
    this.blinking = true;
    this.elapsed = 0;
    this.blinkTimer = 0;
    if (forcedQuick) {
      // Un clignement qui accompagne un saut du regard est rapide et ne se double jamais.
      this.shape = QUICK;
      this.doublePending = false;
      return;
    }
    if (this.secondBeatArmed) {
      // Rapide d'office, et sans nouveau tirage : un lent 70 ms après un rapide se lit comme un accroc, pas comme un
      // tic, et un tirage pourrait armer encore un double.
      this.secondBeatArmed = false;
      this.shape = QUICK;
      return;
    }
    const heavy = HEAVY.has(this.emotion) || this.fatigue > 0.5;
    const roll = this.random();
    if (roll < (heavy ? 0.45 : 0.15)) {
      this.shape = SOFT;
    } else {
      this.shape = QUICK;
      // Doubles seulement sur un rapide, et jamais paupières lourdes.
      this.doublePending = !heavy && roll > 0.85;
    }
  }

  private sampleInterval(): number {
    let base = 2.5 + this.random() * 3;
    if (RESTLESS.has(this.emotion)) base *= 0.65;
    else if (HEAVY.has(this.emotion)) base *= 1.3;
    base *= 1 + 0.3 * this.fatigue; // des paupières fatiguées clignent plus lentement et plus longtemps
    if (this.talking) base *= 0.85; // on cligne davantage en parlant
    return base;
  }

  // --- Micro-mouvements ---

  private updateIdle(dt: number, out: Map<string, number>): void {
    if (this.idleGroups.size === 0) return;
    const asleep = this.sleepPhase !== AWAKE;

    // Les accents vont vers ceux de l'émotion du moment.
    const target = asleep ? undefined : own(EMOTION_ACCENT, this.emotion);
    const scale = 0.35 + this.intensity * 0.65;
    const ease = Math.min(1, dt * ACCENT_EASE);
    const names = new Set<string>(this.accent.keys());
    if (target) for (const name of Object.keys(target)) names.add(name);
    for (const name of names) {
      const want = (target?.[name] ?? 0) * scale;
      const current = this.accent.get(name) ?? 0;
      const next = current + (want - current) * ease;
      if (want === 0 && next < 0.001) this.accent.delete(name);
      else this.accent.set(name, next);
    }

    // Dérive + accent + temps forts, une valeur par forme.
    const values = new Map<string, number>();
    const microScale = asleep ? SLEEP_MICRO_SCALE : 1;
    for (const c of MICRO_CHANNELS) {
      if (!this.idleGroups.has(c.name)) continue;
      const boost = this.talking && c.talkBoost !== undefined ? c.talkBoost : 1;
      values.set(c.name, (c.bias + noise(this.time * c.rate, c.seed) * c.amp * boost) * microScale);
    }
    for (const [name, w] of this.accent) {
      if (!this.idleGroups.has(name)) continue;
      values.set(name, (values.get(name) ?? 0) + w);
    }
    // Ponctuation de la parole : les sourcils montent sur un mot appuyé et restent levés pendant une question.
    if (!asleep) {
      for (const [name, b] of Object.entries(SPEECH_BROWS)) {
        if (!this.idleGroups.has(name)) continue;
        const v = b.emphasis * this.speechEmphasis + b.question * this.speechQuestion;
        if (v > 0.001) values.set(name, (values.get(name) ?? 0) + v);
      }
    }
    for (const [name, v] of values) {
      const group = this.idleGroups.get(name);
      if (group) this.addGroup(group, v, out);
    }
  }

  // --- Parole ---

  /**
   * Les visèmes, écrits en dernier (ils lisent ce que les autres couches font de la bouche cette image) : ses
   * morphoses `vrc.v_*` ne sont écrites par personne d'autre, et leur somme cède la place à la bouche que l'émotion
   * et les micro-mouvements dessinent déjà. Sur un modèle sans visèmes, ce sont les préréglages a/i/u/e/o — qui ne
   * comptent pas dans la charge : c'est la parole elle-même.
   */
  private updateSpeech(dt: number, out: Map<string, number>): void {
    this.lip.update(dt);
    const load = 1 - this.mouthUntouched;
    this.lip.forEachOutput(load, (name, w) => {
      const preset = this.presetGroups.get(name);
      if (preset) this.addGroup(preset, w, out, false);
      else this.addRaw(name, w, out);
    });
  }

  // --- Composition ---

  /** `open` : ce que le groupe garde de ses liens qui ouvrent la bouche ; une bouche de joie refermée sourit. */
  private addGroup(group: Group, weight: number, out: Map<string, number>, countsForMouth = true, open = 1): void {
    let w = clamp(weight, 0, 1);
    if (group.binary) w = w > 0.5 ? 1 : 0;
    if (!(w > 0)) return;
    for (let i = 0; i < group.binds.length; i++) {
      const b = group.binds[i];
      const opening = open < 1 ? group.opening[i] : 0;
      const v = b.weight * w;
      if (opening === 0) {
        out.set(b.name, (out.get(b.name) ?? 0) + v);
        continue;
      }
      out.set(b.name, (out.get(b.name) ?? 0) + v * open);
      if (opening === 2 && this.closedSmile) {
        out.set(CLOSED_SMILE, (out.get(CLOSED_SMILE) ?? 0) + v * (1 - open) * CLOSED_SMILE_SHARE);
      }
    }
    if (countsForMouth && group.mouth > 0 && w > 0.001) this.mouthUntouched *= 1 - Math.min(1, w * group.mouth);
  }

  private addRaw(morph: string, weight: number, out: Map<string, number>): void {
    const w = clamp(weight, 0, 1);
    if (w > 0) out.set(morph, (out.get(morph) ?? 0) + w);
  }
}
