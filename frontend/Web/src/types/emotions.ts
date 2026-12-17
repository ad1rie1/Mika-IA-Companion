import { tr, trc } from "../lang/tr";

// Single source of truth for the 29 emotions, matching backend
// emotion/types.py::Emotion. Never re-declare EmotionName elsewhere.
export const EMOTION_NAMES = [
  "neutral",
  // Positive
  "happy",
  "excited",
  "love",
  "proud",
  "grateful",
  "playful",
  "amused",
  "hopeful",
  "relieved",
  // Negative
  "sad",
  "angry",
  "scared",
  "disgusted",
  "frustrated",
  "lonely",
  "anxious",
  "bored",
  "jealous",
  // Complex
  "surprised",
  "thinking",
  "confused",
  "embarrassed",
  "nostalgic",
  "dreamy",
  "determined",
  "mischievous",
  "curious",
  "melancholic",
] as const;

export type EmotionName = (typeof EMOTION_NAMES)[number];

const EMOTION_SET: ReadonlySet<string> = new Set(EMOTION_NAMES);

export function isEmotionName(value: unknown): value is EmotionName {
  return typeof value === "string" && EMOTION_SET.has(value);
}

/**
 * Une émotion et sa force (0…1), validées : ce que lit une échelle de
 * l'affect côté client — le moment (la balise de sa réplique) ou le fond
 * (son humeur du jour, `emotion_state.global`).
 */
export interface EmotionReading {
  emotion: EmotionName;
  intensity: number;
}

export type EmotionCategory = "neutral" | "positive" | "negative" | "complex";

export interface EmotionMeta {
  label: string;
  emoji: string;
  category: EmotionCategory;
}

/**
 * Libellés d'affichage des 29 émotions — pendant frontend de
 * ``GestionSysteme/formatting.py::EMOTION_FR``.
 *
 * Le nom stocké reste l'anglais : c'est la valeur de ``emotion/types.py``,
 * celle que le modèle produit dans sa balise ``[EMOTION:...]`` et celle qui
 * circule sur le WebSocket. Elle ne peut donc pas être traduite à la source,
 * seulement au rendu — et à un seul endroit, ici, sinon chaque nouvelle vue
 * refait le choix au hasard. Le type ``Record<EmotionName, …>`` garantit que
 * la table couvre exactement les 29 valeurs.
 */
export const EMOTION_META: Record<EmotionName, EmotionMeta> = {
  neutral: { label: tr("Neutre"), emoji: "😐", category: "neutral" },
  // Positive
  happy: { label: tr("Contente"), emoji: "😊", category: "positive" },
  excited: { label: tr("Excitée !"), emoji: "🤩", category: "positive" },
  // « tendre » : amoureuse ne se dit qu'à la console, et sort du serveur en ``love`` (ADR 0363)
  love: { label: tr("Tendre"), emoji: "🤗", category: "positive" },
  proud: { label: tr("Fière"), emoji: "😌", category: "positive" },
  grateful: { label: tr("Reconnaissante"), emoji: "🙏", category: "positive" },
  playful: { label: tr("Joueuse"), emoji: "😜", category: "positive" },
  amused: { label: tr("Amusée"), emoji: "😄", category: "positive" },
  hopeful: { label: tr("Pleine d'espoir"), emoji: "🌱", category: "positive" },
  relieved: { label: tr("Soulagée"), emoji: "😮‍💨", category: "positive" },
  // Negative
  sad: { label: tr("Triste"), emoji: "😢", category: "negative" },
  angry: { label: tr("En colère"), emoji: "😠", category: "negative" },
  scared: { label: tr("Effrayée"), emoji: "😨", category: "negative" },
  disgusted: { label: tr("Dégoûtée"), emoji: "🤢", category: "negative" },
  frustrated: { label: tr("Frustrée"), emoji: "😤", category: "negative" },
  lonely: { label: trc("émotion", "Seule"), emoji: "🌧️", category: "negative" },
  anxious: { label: tr("Anxieuse"), emoji: "😰", category: "negative" },
  bored: { label: tr("S'ennuie..."), emoji: "🥱", category: "negative" },
  jealous: { label: tr("Jalouse"), emoji: "😒", category: "negative" },
  // Complex
  surprised: { label: tr("Surprise !"), emoji: "😲", category: "complex" },
  thinking: { label: tr("Réfléchit..."), emoji: "🤔", category: "complex" },
  confused: { label: tr("Confuse"), emoji: "😵‍💫", category: "complex" },
  embarrassed: { label: tr("Gênée"), emoji: "😳", category: "complex" },
  nostalgic: { label: tr("Nostalgique"), emoji: "🍂", category: "complex" },
  dreamy: { label: tr("Rêveuse"), emoji: "💭", category: "complex" },
  determined: { label: tr("Déterminée"), emoji: "💪", category: "complex" },
  mischievous: { label: tr("Malicieuse"), emoji: "😏", category: "complex" },
  curious: { label: tr("Curieuse"), emoji: "🧐", category: "complex" },
  melancholic: { label: tr("Mélancolique"), emoji: "🌫️", category: "complex" },
};

/**
 * ``curious`` → ``Curieuse``. Un nom hors des 29 est rendu tel quel.
 *
 * Comme ``formatting.emotion_fr`` côté backend, un nom inconnu n'est **pas**
 * replié sur ``neutral`` : afficher la valeur brute dit « cette émotion n'est
 * pas dans la liste » plutôt que de mentir. La chaîne renvoyée peut donc venir
 * du serveur telle quelle — les appelants qui composent du HTML l'échappent.
 */
export function emotionFr(name: string): string {
  const key = (name || "").trim().toLowerCase();
  return isEmotionName(key) ? EMOTION_META[key].label : name;
}
