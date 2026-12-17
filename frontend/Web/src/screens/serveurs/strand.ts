/**
 * Le chat du terminal (ADR 0343), sans DOM : les trames que le terminal ajoute (`typing`, `read`, `ready.strand`,
 * `mika.trust`, `protocole-moi/serveurs/terminal.md`), le choix du fil de la machine, la citation d'une sélection de
 * l'écran, l'invite d'un mot de passe que son shell montre pendant sa commande, et leurs mots. L'état et les gestes
 * sont dans `strandPanel.ts` et `terminal.ts`, le dessin dans `strandView.ts`.
 */
import { tr } from "../../lang/tr";
import type { InjectEntry, TypingState, TypingWhy } from "../../api/servers";
import { strandOf, STRAND_DESCRIPTION_MAX, STRAND_TITLE_MAX } from "../../ui/strands";

// ── Les trames du terminal ────────────────────────────────────────────

/** Sa commande dans ton shell, telle que la trame `typing` la dit. */
export interface Typing {
  state: TypingState;
  proposal: number;
  command: string;
  why: TypingWhy;
}

const TYPING_STATES: readonly TypingState[] = ["waiting", "typing", "done", "cancelled"];
const TYPING_WHYS: readonly TypingWhy[] = ["busy", "typing", "alt"];
/** Une commande montrée : au plus (le serveur borne les siennes à 4 000). */
const COMMAND_MAX = 4000;

/** Une trame `typing` lisible, ou `null` (un état inconnu, une commande absente). */
export function typingOf(raw: unknown): Typing | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  const state = TYPING_STATES.find((s) => s === r.state);
  if (!state || typeof r.command !== "string") return null;
  const why = TYPING_WHYS.find((w) => w === r.why) ?? "";
  const proposal = typeof r.proposal === "number" && Number.isSafeInteger(r.proposal) ? r.proposal : 0;
  return { state, proposal, command: r.command.slice(0, COMMAND_MAX), why };
}

/** L'instant d'une trame `read` en millisecondes (le serveur le dit en microsecondes), ou `null`. */
export function readAtOf(raw: unknown): number | null {
  const at = raw && typeof raw === "object" ? (raw as { at?: unknown }).at : undefined;
  return typeof at === "number" && Number.isFinite(at) && at > 0 ? Math.floor(at / 1000) : null;
}

/**
 * Le fil que `ready` dit lié à la machine : son identifiant, `""` s'il n'y en a pas, `null` quand le serveur ne connaît
 * pas le chat du terminal (le champ manque) — le panneau d'avant reste alors.
 */
export function readyStrand(raw: unknown): string | null {
  const strand = raw && typeof raw === "object" ? (raw as { strand?: unknown }).strand : undefined;
  if (typeof strand !== "string") return null;
  return strand === "" ? "" : strandOf(strand) ?? "";
}

// ── Le fil de la machine ──────────────────────────────────────────────

/** Le fil à montrer, et s'il faut encore le lier à la machine (`POST …/fil`). */
export interface StrandChoice {
  id: string;
  bind: boolean;
}

/**
 * Le choix du fil à `ready` : celui que le serveur a lié l'emporte ; sinon celui que cette page a déjà choisi pour la
 * machine (un autre onglet, un lien qui a échoué), à lier ; sinon un neuf, à lier.
 */
export function chooseStrand(server: string, known: string, fresh: () => string): StrandChoice {
  const bound = strandOf(server);
  if (bound) return { id: bound, bind: false };
  const mine = strandOf(known);
  if (mine) return { id: mine, bind: true };
  return { id: fresh(), bind: true };
}

/** Le titre et la description d'un fil de machine, posés à sa création (la trame `strand` du chat). */
export function strandTitle(name: string, key: string): { title: string; description: string } {
  return {
    title: (name.trim() || key).slice(0, STRAND_TITLE_MAX),
    description: tr`Le fil de la machine ${key}, depuis son terminal`.slice(0, STRAND_DESCRIPTION_MAX),
  };
}

// ── La citation d'une sélection ───────────────────────────────────────

/** Ce qu'une sélection de ton écran met dans ton message : ses lignes, combien, et la commande qui les a produites. */
export interface Quote {
  text: string;
  lines: number;
  /** La commande au-dessus de la sélection (ou sa première ligne), pour la pastille ; vide s'il n'y en a pas. */
  label: string;
}

/** Une citation : au plus tant de lignes et de caractères (le message entier en a 2 000), les dernières gardées. */
export const QUOTE_MAX_LINES = 60;
export const QUOTE_MAX_CHARS = 1500;
/** La pastille : le début de la commande citée. */
const LABEL_MAX = 48;
/** L'en-tête du bloc de code qui porte la citation dans le message. */
const FENCE = "```console";

/**
 * La citation d'une sélection de l'écran : les fins de ligne nettoyées, les lignes vides des bords retirées, bornée
 * par la fin (ce qui vient de s'afficher compte le plus). `null` : rien à citer.
 */
export function quoteOf(selection: string, label = ""): Quote | null {
  let lines = selection.replace(/\r\n?/g, "\n").split("\n").map((l) => l.replace(/\s+$/, "").replace(/`{3,}/g, "``"));
  while (lines.length && !lines[0].trim()) lines.shift();
  while (lines.length && !lines[lines.length - 1].trim()) lines.pop();
  if (!lines.length) return null;
  if (lines.length > QUOTE_MAX_LINES) lines = lines.slice(-QUOTE_MAX_LINES);
  let text = lines.join("\n");
  if (text.length > QUOTE_MAX_CHARS) {
    text = text.slice(-QUOTE_MAX_CHARS);
    const cut = text.indexOf("\n");
    text = cut >= 0 && cut < text.length - 1 ? text.slice(cut + 1) : text;
  }
  const tag = label.replace(/\s+/g, " ").trim();
  return { text, lines: text.split("\n").length, label: tag.length > LABEL_MAX ? `${tag.slice(0, LABEL_MAX - 1)}…` : tag };
}

/** Le message qui part : la citation en bloc de code, puis ce que tu as tapé. */
export function quotedMessage(quote: Quote | null, text: string): string {
  const typed = text.trim();
  if (!quote) return typed;
  return `${FENCE}\n${quote.text}\n\`\`\`${typed ? `\n${typed}` : ""}`;
}

/** Un message qui commence par une citation de l'écran : combien de lignes, et ce qui la suit. `null` sinon. */
export function readQuote(message: string): { lines: number; body: string; rest: string } | null {
  const m = /^```console\n([\s\S]*?)\n```(?:\n([\s\S]*))?$/.exec(message);
  if (!m) return null;
  return { lines: m[1].split("\n").length, body: m[1], rest: (m[2] ?? "").trim() };
}

/**
 * La commande d'une ligne d'invite (`deploy@vps:~$ podman system df` → `podman system df`), ou `""` si la ligne n'en
 * est pas une. Une heuristique, pour la pastille de la citation seulement.
 */
export function promptCommand(line: string): string {
  const m = /^(?:\S*@\S+(?:\s+\S+)?\s?[$#%>]|\[[^\]]*\]\s?[$#%>]|PS\s[^>]*>|[$#%❯»])\s+(\S.*?)\s*$/u.exec(line);
  return m ? m[1] : "";
}

/** La dernière commande tapée dans ces lignes (du bas vers le haut), ou `""`. */
export function commandAbove(lines: readonly string[]): string {
  for (let i = lines.length - 1; i >= 0; i--) {
    const cmd = promptCommand(lines[i]);
    if (cmd) return cmd;
  }
  return "";
}

// ── Un mot de passe que ton shell demande ─────────────────────────────

/** Ton shell demande un mot de passe : `sudo` ou un autre, pour quel compte s'il le dit, et la ligne telle quelle. */
export interface PasswordPrompt {
  tool: "sudo" | "";
  user: string;
  /** La ligne de l'écran, telle que la machine l'a montrée (hôte compris) : la carte la montre. */
  line: string;
}

/**
 * La ligne du curseur est-elle une invite de mot de passe (`[sudo] password for deploy:`, `Mot de passe :`,
 * `Enter passphrase for key …:`) ? Une ligne qui se termine par deux-points et nomme un mot de passe, rien d'autre.
 */
export function passwordPrompt(line: string): PasswordPrompt | null {
  const text = line.replace(/\s+$/, "");
  if (!text.endsWith(":") || text.length > 160) return null;
  if (!/password|passphrase|mot de passe|phrase de passe/i.test(text)) return null;
  const tool = /^\[sudo\]/i.test(text) ? "sudo" : "";
  const who = /(?:password for|mot de passe de|mot de passe pour)\s+(\S+?)\s*:$/i.exec(text) ?? /^([^@\s]+)(?:@\S+)?'s password:$/i.exec(text);
  return { tool, user: who ? who[1] : "", line: text.trim() };
}

/** Le premier mot d'une commande est-il `sudo` (`sudo systemctl …`, `sudo -S …`) ? */
export function startsWithSudo(command: string): boolean {
  return /^\s*sudo(?:\s|$)/.test(command);
}

/**
 * Le `sudo` de **sa** commande demande ton mot de passe (ADR 0343) : sa commande commence par `sudo` et la ligne est
 * l'invite `[sudo]` pour le compte de la session. Seul ce cas propose Injecter d'un geste ; toute autre invite (un
 * `ssh` vers une autre machine, un `read -p` qui imite `sudo`) se montre telle quelle, avec le menu Injecter.
 */
export function sudoOfHers(command: string, prompt: PasswordPrompt | null, user: string): boolean {
  return !!prompt && prompt.tool === "sudo" && !!user && prompt.user === user && startsWithSudo(command);
}

/**
 * L'entrée à injecter d'un geste : la seule dont l'identifiant est le compte. `null` : il faut choisir (le menu
 * Injecter) — jamais « la seule entrée du coffre », qui peut n'avoir rien à voir.
 */
export function injectChoice(entries: readonly InjectEntry[] | null, user: string): InjectEntry | null {
  if (!entries?.length || !user) return null;
  const same = entries.filter((e) => e.login === user);
  return same.length === 1 ? same[0] : null;
}

// ── Les mots ──────────────────────────────────────────────────────────

/** Le début d'une commande, pour dire ce qu'elle tapera (les trois premiers mots). */
export function commandStart(command: string): string {
  const words = command.trim().split(/\s+/);
  return words.length > 3 ? `${words.slice(0, 3).join(" ")}…` : words.join(" ");
}

/** Pourquoi elle attend ton invite, en mots (sans la commande, que le dessin pose en code). */
export function waitingWhy(why: TypingWhy): { before: string; after: string } {
  switch (why) {
    case "busy":
      return { before: tr("Une commande tourne dans ton shell : elle tapera"), after: tr("dès que tu reprends la main (Ctrl C).") };
    case "typing":
      return { before: tr("Tu as commencé une ligne : elle tapera"), after: tr("dès que ton invite est libre (Entrée, ou efface ta ligne).") };
    case "alt":
      return { before: tr("Un programme plein écran est ouvert : elle tapera"), after: tr("dès que tu en sors.") };
    default:
      return { before: tr("Elle tapera"), after: tr("dès que ton invite est libre.") };
  }
}

/** Ce que dit la pastille « Mika » de l'en-tête quand le fil est là. */
export function presenceWords(key: string, typing: Typing | null, password: PasswordPrompt | null): string {
  if (typing?.state === "waiting") return tr("attend ton invite");
  if (password && typing?.state === "typing") return tr("attend ton mot de passe");
  return tr`fil de ${key}`;
}
