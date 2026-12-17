/**
 * La langue de l'interface (ADR 0380) : le français est écrit dans le code et sert de clé, une autre langue vit dans un
 * catalogue (`lang/en/*.json`), lu avant l'application (`start.ts`). En français, `tr` rend le texte tel quel.
 *
 * - `tr("Envoyer")` ; tr`Répondre à ${nom}` : sa clé est « Répondre à {0} ». Une valeur entre telle quelle : dans du
 *   HTML, elle est déjà passée par `h()`.
 * - Les blancs du bord restent ceux du code ; ceux du milieu valent une espace.
 * - Une phrase traduite place ses valeurs où elle veut, et choisit un mot d'après l'une d'elles : `{0}` la valeur,
 *   `{0#box|boxes}` d'après son nombre (1, ou non), `{1?ies|y}` selon qu'elle dit quelque chose ou rien (la marque
 *   d'un pluriel ou d'un accord français, `${n > 1 ? "s" : ""}`).
 * - `trc("itinéraire", "Consignes")` : un mot à deux sens, dont le contexte entre dans la clé (« itinéraire|Consignes ») ;
 *   ses valeurs, s'il en porte, suivent : `trc("boîte partagée", "{0} {1}", nom, personne)`.
 *
 * Une constante de module se calcule à son chargement : la langue est posée avant (`start.ts`), elle ne change pas
 * ensuite. Pur.
 */
export type Language = "fr" | "en";

export type Phrases = Readonly<Record<string, string>>;

let current: Language = "fr";
let catalog: ReadonlyMap<string, string> = new Map();
let seen = new WeakMap<TemplateStringsArray, string>();

/** Poser la langue et ses phrases, avant de charger ce qui en écrit. */
export function speak(language: Language, phrases: Phrases = {}): void {
  current = language;
  catalog = new Map(Object.entries(phrases));
  seen = new WeakMap();
}

export function language(): Language {
  return current;
}

/** La langue des nombres et des dates (`toLocaleString`, `Intl`) : en anglais, le jour avant le mois et 24 heures. */
export function locale(): string {
  return current === "fr" ? "fr-FR" : "en-GB";
}

/** Plusieurs ? En français, zéro est au singulier ; en anglais, tout sauf un est au pluriel. Ne sert qu'à accorder un
 *  mot : une vraie condition (« au moins deux points ») s'écrit `n > 1`. */
export function many(n: number): boolean {
  return current === "fr" ? n > 1 : n !== 1;
}

/** Un nombre décimal déjà écrit avec un point (« 4.8 »), avec le signe de la langue. */
export function decimal(text: string): string {
  return current === "fr" ? text.replace(".", ",") : text;
}

/** Une part de 0 à 1, en pour cent : « 60 % ». */
export function percent(part: number): string {
  return `${Math.round(part * 100)}${current === "fr" ? " " : ""}%`;
}

/** Un nom, un extrait, entre les guillemets de la langue. */
export function quoted(text: string): string {
  return current === "fr" ? `« ${text} »` : `“${text}”`;
}

/** Un mot et ce qu'il annonce : « Étape : en cours ». */
export function labelled(label: string, text: string): string {
  return `${label}${current === "fr" ? " : " : ": "}${text}`;
}

/** Plusieurs propositions en une phrase, au point-virgule. */
export function clauses(parts: readonly string[]): string {
  return parts.join(current === "fr" ? " ; " : "; ");
}

/** La clé d'un texte : ses blancs valent une espace, aucun au bord. */
export function keyOf(text: string): string {
  return text.replace(/\s+/g, " ").trim();
}

/** Le nombre que dit une valeur, espaces des milliers compris (« 1 234 ») ; rien si ce n'en est pas un. */
function numberOf(value: string): number {
  return Number(value.replace(/<[^>]*>|[\s,]/g, "") || "NaN");
}

const HOLE = /\{(\d+)(?:([#?])([^{}|]*)\|([^{}|]*))?\}/g;

/** Une phrase traduite, ses valeurs posées. */
export function fill(phrase: string, values: readonly string[]): string {
  return phrase.replace(HOLE, (_all, index: string, how: string | undefined, yes: string, no: string) => {
    const value = values[Number(index)] ?? "";
    if (!how) return value;
    return (how === "#" ? numberOf(value) === 1 : value.trim() !== "") ? yes : no;
  });
}

function translated(source: string, key: string, values: readonly string[]): string | null {
  const phrase = catalog.get(key);
  if (phrase === undefined) return null;
  const lead = /^\s*/.exec(source)![0];
  const trail = source.length > lead.length ? /\s*$/.exec(source)![0] : "";
  return lead + fill(phrase, values) + trail;
}

/** Un texte de l'interface, dans sa langue ; sans traduction, en français. */
export function tr(text: string | TemplateStringsArray, ...values: unknown[]): string {
  if (typeof text === "string") return current === "fr" ? text : translated(text, keyOf(text), []) ?? text;
  const said = values.map(String);
  const plain = () => text.reduce((out, part, i) => out + said[i - 1] + part);
  if (current === "fr") return plain();
  let source = seen.get(text);
  if (source === undefined) {
    source = text.reduce((out, part, i) => `${out}{${i - 1}}${part}`);
    seen.set(text, source);
  }
  return translated(source, keyOf(source), said) ?? plain();
}

/** Un texte dont le français a deux sens : `context` les départage dans le catalogue, il ne se montre pas. */
export function trc(context: string, text: string, ...values: unknown[]): string {
  const said = values.map(String);
  return (current === "fr" ? null : translated(text, contextKey(context, text), said)) ?? fill(text, said);
}

export function contextKey(context: string, text: string): string {
  return `${context}|${keyOf(text)}`;
}
