/**
 * Où le corps ponctue une phrase — de l'analyse de texte pure. Jumeau de `SpeechBeats.kt` (app Android) : les deux
 * doivent rester d'accord.
 *
 * On ne parle pas avec une tête immobile posée sur une boucle enregistrée : la tête plonge sur les mots qu'on appuie,
 * les sourcils sautent sur l'insistance, une question finit menton levé et tête penchée, une affirmation se pose d'un
 * petit hochement, et chaque proposition commence sur une prise d'air. Ce sont ces temps forts qu'un auditeur lit
 * comme « elle pense ce qu'elle dit » (les gestes de battement de McNeill ; Graf et al. 2002 sur la tête et la
 * prosodie).
 *
 * Il n'y a aucune prosodie à lire (pas de voix) : les temps forts sont placés sur le TEXTE et partent quand le curseur
 * — le caractère que la bulle affiche — les atteint. Les indices sont des positions dans le texte complet de la
 * réplique, le même contrat que le lip-sync.
 *
 * Ce qui est propre au français : l'accent tombe à la FIN d'un groupe rythmique (le dernier mot plein avant une pause
 * porte le battement), et l'accent d'insistance va aux intensifs et aux mots écrits en capitales.
 */

/**
 * La nature d'un temps fort :
 *  - `phrase_start` : premier mot d'une proposition — une prise d'air rapide, la tête se relève un peu ;
 *  - `stress` : un mot plein appuyé — un petit hochement ;
 *  - `emphasis` : l'insistance (un intensif, des MAJUSCULES, un *mot*, une exclamation) — un hochement plus franc,
 *    les sourcils qui sautent ;
 *  - `pause` : virgule, deux-points, point-virgule — la tête se réoriente, une prise d'air ;
 *  - `trail` : « … », la phrase qui traîne — une inclinaison douce ;
 *  - `question` : dernier mot d'une question — le menton levé, la tête penchée, les sourcils tenus levés ;
 *  - `final` : dernier mot d'une affirmation — le hochement qui la ferme.
 */
export type BeatKind = "phrase_start" | "stress" | "emphasis" | "pause" | "trail" | "question" | "final";

/** Départage deux temps forts tombés sur le même caractère : le plus haut l'emporte. */
export const BEAT_RANK: Readonly<Record<BeatKind, number>> = {
  phrase_start: 0,
  pause: 1,
  stress: 2,
  trail: 3,
  final: 4,
  emphasis: 5,
  question: 6,
};

/** Un temps fort : où il tombe (indice de caractère dans le texte COMPLET de la réplique), sa nature, sa force 0…1. */
export interface SpeechBeat {
  at: number;
  kind: BeatKind;
  strength: number;
}

/** Un jeton de prosodie que la voix « jouerait » : un soupir, un rire, une inspiration. */
export type SpeechCueKind = "sigh" | "laugh" | "breath";

/** Un jeton de prosodie et l'indice de son `[` dans le texte complet. */
export interface SpeechCue {
  at: number;
  kind: SpeechCueKind;
}

/** Au moins tant de caractères entre deux accents ; et l'écart au-delà duquel un mot plein en reçoit un quoi qu'il
 * arrive (une longue proposition bouge encore). */
const STRESS_GAP = 10;
const FORCE_GAP = 30;

/** Un mot en lettres sans égard à la casse, sans le drapeau `i` qui ôterait la casse au reste du motif. */
const anyCase = (word: string): string => [...word].map((c) => `[${c.toUpperCase()}${c.toLowerCase()}]`).join("");

/**
 * Les jetons de contrôle que la voix ne dit pas : `[A-Z_]+` en capitales, plus les jetons de la voix sans égard à la
 * casse — un `[sigh]` lu comme un mot recevrait un battement.
 */
const TOKEN = new RegExp(
  `\\[[A-Z_]+(?::[^\\]]*)?\\]|\\[(?:${anyCase("pause")}(?::\\d+)?|${anyCase("sigh")}|${anyCase("laugh")}|${anyCase("breath")})\\]`,
  "g",
);
const CUE = /\[(sigh|laugh|breath)\]/gi;

// Sans le drapeau `m`, `$` ne vaut que la fin du texte, pas celle d'une ligne.
const SENTENCE = /[^.!?…]+(?:[.!?…]+|$)/g;
const WORD = /\*?[\p{L}\p{N}][\p{L}\p{N}'’-]*\*?/gu;
const NON_LETTER = /[^\p{L}]/gu;
const TERMINATOR = /[.!?…]+$/;
const ELISION = /^[dlmtsjcnq][’']/;
// `\s` compte l'espace insécable : le français en met devant « : ; ? ! ».
const AFTER = /^\s*([,;:]|\.\.\.|…)?/;

const STOPWORDS: ReadonlySet<string> = new Set([
  "le", "la", "les", "un", "une", "des", "de", "du", "d", "l", "et", "ou", "mais",
  "donc", "or", "ni", "car", "que", "qu", "qui", "quoi", "je", "j", "tu", "il",
  "elle", "on", "nous", "vous", "ils", "elles", "me", "m", "te", "t", "se", "s",
  "ma", "ta", "sa", "mon", "ton", "son", "mes", "tes", "ses", "notre", "votre",
  "nos", "vos", "leur", "leurs", "ce", "cet", "cette", "ces", "c", "ça", "ca",
  "en", "y", "à", "a", "au", "aux", "dans", "par", "pour", "sur", "avec", "sans",
  "sous", "chez", "ne", "n", "pas", "plus", "est", "es", "suis", "sont", "ai",
  "as", "avait", "était", "être", "avoir", "fait", "faire", "dit", "lui", "moi",
  "toi", "si", "comme", "quand", "alors", "aussi", "bien", "oui", "non", "là",
  "the", "an", "and", "to", "of", "in", "is", "it", "you", "i",
]);

const INTENSIFIERS: ReadonlySet<string> = new Set([
  "très", "vraiment", "trop", "tellement", "super", "jamais", "absolument",
  "carrément", "grave", "hyper", "énormément", "toujours", "rien", "tout",
  "totalement", "complètement", "franchement", "adore", "déteste", "génial",
  "incroyable", "magnifique", "horrible", "énorme",
]);

/** Le plan des temps forts, trié, un seul par caractère (le plus fort l'emporte). */
export function plan(text: string): SpeechBeat[] {
  const masked = maskTokens(text);
  const beats: SpeechBeat[] = [];
  // Les phrases finissent sur . ! ? … (en série, regroupés) ; le terminateur décide du battement qui ferme. Le texte
  // après le dernier terminateur est une phrase aussi.
  for (const m of masked.matchAll(SENTENCE)) {
    if (m[0].trim().length === 0) continue;
    planSentence(m.index ?? 0, m[0], beats);
  }
  const sorted = [...beats].sort((a, b) => a.at - b.at || BEAT_RANK[b.kind] - BEAT_RANK[a.kind]);
  // Un seul temps fort par position : le premier après le tri, donc le plus fort.
  return sorted.filter((b, i) => i === 0 || sorted[i - 1].at !== b.at);
}

/**
 * Les jetons de prosodie de la réplique, dans l'ordre : `[SIGH]`, `[LAUGH]`, `[BREATH]`, sans égard à la casse.
 * `[PAUSE:ms]` n'en est pas un : c'est un silence, pas un geste.
 */
export function cues(text: string): SpeechCue[] {
  return [...text.matchAll(CUE)].map((m) => ({ at: m.index ?? 0, kind: m[1].toLowerCase() as SpeechCueKind }));
}

/**
 * Les jetons que la voix ne dit pas (`[SIGH]`, `[PAUSE:300]`…) deviennent des espaces de même longueur : aucun
 * battement ne tombe dedans, et les indices restent ceux du texte complet.
 */
export function maskTokens(text: string): string {
  return text.replace(TOKEN, (m) => " ".repeat(m.length));
}

interface Word {
  text: string;
  start: number;
  /** Écrit en capitales (≥ 2 lettres) ou entre *étoiles*. */
  shouted: boolean;
}

function planSentence(offset: number, sentence: string, out: SpeechBeat[]): void {
  const words: Word[] = [];
  for (const w of sentence.matchAll(WORD)) {
    const raw = w[0];
    const starred = raw.length > 2 && raw.startsWith("*") && raw.endsWith("*");
    const clean = raw.replace(/\*/g, "");
    const letters = clean.replace(NON_LETTER, "");
    const shouted =
      starred || (letters.length >= 2 && letters === letters.toUpperCase() && letters !== letters.toLowerCase());
    words.push({ text: clean, start: offset + (w.index ?? 0) + (raw.startsWith("*") ? 1 : 0), shouted });
  }
  if (words.length === 0) return;

  const terminator = TERMINATOR.exec(sentence.trimEnd())?.[0] ?? "";
  const exclaim = terminator.includes("!");

  out.push({ at: words[0].start, kind: "phrase_start", strength: 0.6 });

  let lastBeat = words[0].start;
  words.forEach((word, i) => {
    const lower = word.text.toLowerCase().replace(ELISION, "");
    const content = !STOPWORDS.has(lower) && lower.length >= 4;
    const gap = word.start - lastBeat;

    if (word.shouted || INTENSIFIERS.has(lower)) {
      if (gap >= 6 || i === 0) {
        out.push({ at: word.start, kind: "emphasis", strength: word.shouted ? 1 : 0.8 });
        lastBeat = word.start;
      }
      return;
    }

    // Une ponctuation de proposition juste après ce mot : il ferme un groupe rythmique — c'est là que le français met
    // l'accent.
    const end = word.start - offset + word.text.length;
    const rest = sentence.slice(end);
    const after = AFTER.exec(rest)?.[1] ?? "";
    if (after === "," || after === ";" || after === ":") {
      if (content && gap >= 6) {
        out.push({ at: word.start, kind: "stress", strength: 0.75 });
        lastBeat = word.start;
      }
      out.push({ at: offset + end + rest.indexOf(after), kind: "pause", strength: 0.6 });
      return;
    }

    if (content && (gap >= STRESS_GAP || (gap >= FORCE_GAP && lower.length >= 3))) {
      out.push({ at: word.start, kind: "stress", strength: Math.min(1, 0.45 + lower.length * 0.05) });
      lastBeat = word.start;
    }
  });

  // Le battement qui ferme tombe sur le dernier mot : la tête bouge AVEC lui, pas une fois la voix tue.
  const last = words[words.length - 1];
  const kind: BeatKind = terminator.includes("?")
    ? "question"
    : terminator.includes("…") || terminator.startsWith("...")
      ? "trail"
      : exclaim
        ? "emphasis"
        : "final";
  // Ce qui est déjà posé à quelques caractères du battement final ne ferait que le brouiller. Le balayage porte sur
  // tout le plan : une phrase d'un mot juste après une autre efface la fin de la précédente.
  for (let i = out.length - 1; i >= 0; i--) {
    const b = out[i];
    if (b.at >= last.start - 5 && b.at <= last.start + last.text.length && b.kind !== "phrase_start") out.splice(i, 1);
  }
  out.push({ at: last.start, kind, strength: kind === "emphasis" ? 0.9 : 0.8 });
}
