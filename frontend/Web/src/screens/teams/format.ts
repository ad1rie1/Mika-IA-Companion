/**
 * Les petites formes pures de Teams : l'état d'une réponse de Mika en mots, son mode, les repères de jour du fil, la
 * suite d'un même auteur, une mention mise en valeur, qui a écrit un message, depuis quand (le dernier lot de
 * l'extension, son dernier signe). Sans DOM : tout se teste.
 */
import { many, tr } from "../../lang/tr";
import { h, norm } from "../../shell/dom";
import type { ConversationKind, OwnPending, Reply, ReplyMode, ReplyState, TeamsAccount, TeamsMessage, TeamsReaction, Thread } from "../../api/teams";
import { clock } from "../../shared/dates";
import { ofName } from "../../shared/names";

/** Une réponse encore en chemin (une autre ne se prépare pas dans la même conversation). */
export const UNDER_WAY: ReadonlySet<ReplyState> = new Set<ReplyState>(["attend", "approuve", "en_file", "pose"]);

/** L'adresse d'une de ses réponses dans « Ses brouillons » (`id` : son brouillon) : l'écran l'y montre, surlignée.
 *  Pure : le chat peut y lier sa carte. */
export function replyHash(id: string): string {
  return `#teams/brouillons/${encodeURIComponent(id)}`;
}

// ── Qui a écrit (un compte à toi, ou qu'on te partage) ──────────────────

/** Ce qu'il faut savoir d'un compte pour dire qui y écrit. */
export type AccountWho = Pick<TeamsAccount, "level" | "self_name" | "owner_name">;

/** Le compte est-il à toi (le tien, ou « à toi », commun à ses propriétaires) ? Un compte qu'on ne connaît pas ne
 *  l'est pas : on ne t'attribue jamais un message sans le savoir. */
export function ownAccount(a: Pick<TeamsAccount, "level"> | null | undefined): boolean {
  return a?.level === "proprietaire";
}

/** Sous quel nom part ce qui part de ce compte, en mots : « sous ton nom » sur un compte à toi ; sur un compte qu'on
 *  te partage, sous celui de sa personne (son nom dans Teams, à défaut son propriétaire) — jamais le tien. Un compte
 *  qu'on ne connaît pas (pas encore lu) : « sous le nom du compte ». */
export function sentUnder(a: AccountWho | null | undefined): string {
  if (!a) return tr("sous le nom du compte");
  if (ownAccount(a)) return tr("sous ton nom");
  return tr`sous le nom ${ofName(a.self_name || a.owner_name || tr("son propriétaire"))}`;
}

/** Le fil ouvert n'est plus d'un de tes comptes (relus dans `…/teams/accounts` : retiré, plus partagé) : il se ferme,
 *  la liste reste — plutôt qu'un fil figé qu'aucune relecture ne pourrait plus suivre. Des comptes pas encore lus ne
 *  disent rien. */
export function threadGone(account: string | null | undefined, accounts: readonly Pick<TeamsAccount, "key">[] | null): boolean {
  return !!account && accounts !== null && !accounts.some((a) => a.key === account);
}

/** Ce que dit une réponse qui attend : ton accord, ou celui du propriétaire du compte quand ce n'est pas toi qui
 *  décides (un compte qu'on te partage). */
export function awaits(decides: boolean): string {
  return decides ? tr("attend ton accord") : tr("attend l'accord de son propriétaire");
}

/** Un message de toi : écrit par la personne du compte, sur un compte à toi (à droite, comme dans Teams). Sur un
 *  compte qu'on te partage, la personne du compte est quelqu'un d'autre : son message est à gauche, comme les autres. */
export function fromYou(m: Pick<TeamsMessage, "own">, a: Pick<TeamsAccount, "level"> | null | undefined): boolean {
  return m.own && ownAccount(a);
}

/** Qui a écrit un message, tel qu'on le montre : « Toi » sur un compte à toi ; sur un compte qu'on te partage, la
 *  personne du compte (son nom dans Teams, à défaut son propriétaire) ; sinon son auteur. */
export function authorLabel(m: Pick<TeamsMessage, "own" | "author">, a: AccountWho | null | undefined): string {
  if (!m.own) return m.author || "?";
  if (ownAccount(a)) return tr("Toi");
  return a?.self_name || a?.owner_name || m.author || "?";
}

// ── Les réactions (ADR 0300) ─────────────────────────────────────────

/** Qui a posé une réaction, en mots (au survol de sa pastille) : les noms que le compte leur connaît, puis la personne
 *  du compte quand elle en est (« toi » sur un compte à toi ; sur un compte qu'on te partage, sa personne), puis
 *  combien d'autres — le serveur en nomme dix au plus. */
export function reactionWho(r: Pick<TeamsReaction, "count" | "mine" | "names">, a: AccountWho | null | undefined): string {
  const names = r.names.filter(Boolean);
  if (r.mine) names.push(ownAccount(a) ? tr("toi") : a?.self_name || a?.owner_name || tr("la personne du compte"));
  const rest = Math.max(0, r.count - names.length);
  if (!names.length) return tr`${r.count} personne${many(r.count) ? "s" : ""}`;
  return rest ? tr`${names.join(", ")} et ${rest} autre${many(rest) ? "s" : ""}` : names.join(", ");
}

/** Les réactions d'un message, sous sa bulle : chacune son emoji (sa clé quand le serveur ne le connaît pas) et son
 *  compte, la tienne en couleur — sur un compte à toi seulement : sur un compte qu'on te partage, ce n'est pas toi. */
export function reactionsHtml(m: Pick<TeamsMessage, "reactions">, a: AccountWho | null | undefined): string {
  const shown = (m.reactions ?? []).filter((r) => r.count > 0);
  if (!shown.length) return "";
  const yours = ownAccount(a);
  return `<div class="tm-reac">${shown
    .map((r) => `<span${r.mine && yours ? ' class="mine"' : ""} title="${h(reactionWho(r, a))}">${h(r.emoji || r.key)} ${r.count}</span>`)
    .join("")}</div>`;
}

// ── Répondu autrement (ADR 0199) ─────────────────────────────────────

/** Les réponses d'elle que le fil montre en carte : celles en chemin ; et celle à laquelle on a répondu autrement,
 *  tant que rien n'est venu dans le fil depuis (la carte dit qu'elle ne partira pas). `lastAt` : le dernier message
 *  du fil chargé. */
export function threadCards(replies: readonly Reply[], lastAt: number): Reply[] {
  return replies.filter((r) => (r.answered ? Math.max(r.decided_at, r.at) >= lastAt : UNDER_WAY.has(r.state)));
}

function plain(text: string): string {
  return String(text || "")
    .normalize("NFKC")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

/** Ce qui est parti diffère de ce qu'elle avait écrit (retouchée ici, ou dans Teams avant l'envoi). */
export function retouched(r: Pick<Reply, "edited" | "sent_text" | "body">): boolean {
  if (r.edited) return true;
  return !!r.sent_text && !!r.body && !plain(r.sent_text).includes(plain(r.body));
}

/** L'état d'une réponse, en mots, et son ton ; `decides` : tu décides sur son compte (sinon elle attend son
 *  propriétaire). Une réponse à laquelle on a répondu autrement n'attend plus rien, même avant que le moteur ne l'ait
 *  refusée, et son refus le dit (ADR 0199). */
export function replyState(r: Pick<Reply, "state" | "edited" | "sent_text" | "body" | "expires" | "answered">, decides = true): [string, string] {
  if (r.answered && r.state === "attend") return ["", tr("répondu autrement")];
  if (r.answered && r.state === "refuse") return ["", tr("refusée · répondu autrement")];
  switch (r.state) {
    case "attend":
      return ["warn", r.expires ? tr`${awaits(decides)} · jusqu'à ${clock(r.expires)}` : awaits(decides)];
    case "approuve":
      return ["info", tr("approuvée, en partance")];
    case "en_file":
      return ["info", tr("en file")];
    case "pose":
      return ["info", tr("posée dans Teams")];
    case "parti":
      return ["ok", retouched(r) ? tr("partie · retouchée") : tr("partie")];
    case "inutilise":
      return ["danger", tr("pas servie")];
    case "refuse":
      return ["", tr("refusée")];
    case "expire":
      return ["", tr("expirée")];
    case "echec":
      return ["danger", tr("échec")];
    default:
      return ["", String(r.state)];
  }
}

/** Ce que dit la carte d'une réponse en chemin, dans sa conversation (comme la maquette) ; `under` : sous quel nom
 *  part ce qui part du compte (`sentUnder`), `decides` : tu décides sur ce compte (sinon son propriétaire). */
export function cardState(r: Pick<Reply, "state" | "expires">, under = tr("sous ton nom"), decides = true): [string, string] {
  switch (r.state) {
    case "attend": {
      const who = decides ? tr("Ton accord : elle part quand tu l'acceptes, ici") : tr("L'accord de son propriétaire : elle part quand il l'accepte");
      return ["warn", r.expires ? tr`${who} · jusqu'à ${clock(r.expires)}` : who];
    }
    case "approuve":
    case "en_file":
      return ["info", tr`En file : l'extension l'envoie dans Teams, ${under}`];
    case "pose":
      return ["info", tr("Posée dans la zone de saisie de Teams : tu l'envoies là-bas")];
    default:
      return ["", ""];
  }
}

/** Comment part ce qu'elle prépare, en mots. */
export function modeLabel(mode: ReplyMode | string): string {
  return ({ brouillon: tr("brouillon"), validation: tr("ton accord"), autonome: tr("seule") } as Record<string, string>)[mode] ?? mode;
}

export function modeTitle(mode: ReplyMode | string): string {
  return (
    ({
      brouillon: tr("Posée dans la zone de saisie de Teams : c'est toi qui l'envoies"),
      validation: tr("Après ton accord : elle part une fois que tu l'as acceptée"),
      autonome: tr("Seule : elle part sans te demander"),
    } as Record<string, string>)[mode] ?? ""
  );
}

export function kindLabel(kind: ConversationKind | string): string {
  return ({ dm: tr("tête-à-tête"), group: tr("groupe"), channel: tr("canal"), meeting: tr("réunion") } as Record<string, string>)[kind] ?? tr("conversation");
}

const WEEKDAYS = [tr("dimanche"), tr("lundi"), tr("mardi"), tr("mercredi"), tr("jeudi"), tr("vendredi"), tr("samedi")];
const MONTHS = [tr("janvier"), tr("février"), tr("mars"), tr("avril"), tr("mai"), tr("juin"), tr("juillet"), tr("août"), tr("septembre"), tr("octobre"), tr("novembre"), tr("décembre")];

function dayKey(ms: number): number {
  const d = new Date(ms);
  return d.getFullYear() * 10_000 + d.getMonth() * 100 + d.getDate();
}

/** « Aujourd'hui », « Hier », sinon « lundi 2 novembre » (l'année si ce n'est pas celle-ci). */
export function dayLabel(ms: number, now: number): string {
  const today = new Date(now);
  if (dayKey(ms) === dayKey(now)) return tr("Aujourd'hui");
  const yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1).getTime();
  if (dayKey(ms) === dayKey(yesterday)) return tr("Hier");
  const d = new Date(ms);
  const label = `${WEEKDAYS[d.getDay()]} ${d.getDate() === 1 ? tr("1er") : d.getDate()} ${MONTHS[d.getMonth()]}`;
  return d.getFullYear() === today.getFullYear() ? label : `${label} ${d.getFullYear()}`;
}

/** Ce qui précède chaque message : un repère de jour quand il change, et s'il continue le même auteur. */
export function threadMarks(messages: readonly Pick<TeamsMessage, "at" | "author_id" | "author" | "own">[], now: number): { day: string; suite: boolean }[] {
  return messages.map((m, i) => {
    const prev = messages[i - 1];
    const newDay = !prev || dayKey(prev.at) !== dayKey(m.at);
    const sameAuthor = !!prev && (prev.author_id || prev.author) === (m.author_id || m.author) && prev.own === m.own;
    return { day: newDay ? dayLabel(m.at, now) : "", suite: !newDay && sameAuthor && m.at - prev.at < 10 * 60_000 };
  });
}

function escapeRegExp(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** Une ligne de séparation d'un tableau en Markdown (`|---|:--:|`). */
const TABLE_RULE = /^\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?$/;

/**
 * Les cellules d'une ligne de tableau : telle que l'extension l'écrit (« a | b », une ligne par rangée), ou en
 * Markdown (« | a | b | ») ; `null` : une ligne de texte.
 */
function tableCells(line: string): string[] | null {
  const t = line.trim();
  const cells = /^\|.+\|$/.test(t) ? t.slice(1, -1).split("|") : t.split(/ \|(?: |$)/);
  return cells.length >= 2 ? cells.map((c) => c.trim()) : null;
}

/** Un tableau : sa première rangée en tête, les rangées plus courtes complétées ; tout est échappé. */
function tableHtml(rows: string[][]): string {
  const width = Math.max(...rows.map((r) => r.length));
  const [head, ...body] = rows.map((r) => [...r, ...Array<string>(width - r.length).fill("")]);
  const cells = (r: string[], tag: string): string => r.map((c) => `<${tag}>${h(c)}</${tag}>`).join("");
  return `<div class="tm-table"><table><thead><tr>${cells(head, "th")}</tr></thead><tbody>${body
    .map((r) => `<tr>${cells(r, "td")}</tr>`).join("")}</tbody></table></div>`;
}

/** Le texte d'un message en morceaux : le texte tel quel, et les tableaux (au moins deux rangées qui se suivent). */
function bodyHtml(text: string): string {
  const lines = text.split("\n");
  const out: string[] = [];
  let prose: string[] = [];
  const flushProse = (): void => {
    while (prose.length && !prose[0].trim()) prose.shift();
    while (prose.length && !prose[prose.length - 1].trim()) prose.pop();
    if (prose.length) out.push(h(prose.join("\n")).replace(/\n/g, "<br>"));
    prose = [];
  };
  for (let i = 0; i < lines.length; ) {
    const rows: string[][] = [];
    let j = i;
    for (; j < lines.length; j += 1) {
      if (rows.length === 1 && TABLE_RULE.test(lines[j].trim())) continue; // la ligne sous la tête
      const cells = tableCells(lines[j]);
      if (!cells) break;
      rows.push(cells);
    }
    if (rows.length >= 2) {
      flushProse();
      out.push(tableHtml(rows));
      i = j;
    } else {
      prose.push(lines[i]);
      i += 1;
    }
  }
  flushProse();
  return out.join("");
}

/** Le texte d'un message, échappé, ses retours à la ligne gardés, ses tableaux en tableaux, et une mention de toi en
 *  valeur (« @Adrien Moreau », « @Adrien »). */
export function messageHtml(text: string, selfName: string, mentioned: boolean): string {
  let out = bodyHtml(text);
  const name = selfName.trim();
  if (mentioned && name) {
    const first = name.split(/\s+/)[0];
    const names = [...new Set([name, first].filter(Boolean))].map((n) => escapeRegExp(h(n)));
    out = out.replace(new RegExp(`@(?:${names.join("|")})`, "g"), (m) => `<span class="tm-at">${m}</span>`);
  }
  return out;
}

// ── Ce que tu as écrit toi-même et qui n'est pas encore dans le fil (ADR 0189) ──

/** Ton envoi depuis cette page, que le moteur n'a pas encore pu dire (`at` : quand il l'a accepté). */
export interface SentHere {
  conversation: string;
  text: string;
  at: number;
}

/** Une bulle de toi qui n'est pas (encore) un message du fil : ce qu'elle dit d'elle-même, et si elle n'est pas
 *  partie. `id` : son brouillon chez le moteur (vide pour un envoi d'ici pas encore relu). */
export interface OwnBubble {
  id: string;
  text: string;
  at: number;
  note: string;
  failed: boolean;
  /** Parti : l'extension l'a envoyé, son message n'est pas encore revenu dans le fil (ADR 0308). */
  sent?: boolean;
}

/** Ce que dit l'état d'un de tes messages en attente ; `failed` : il ne partira pas ; `under` : sous quel nom il part
 *  (`sentUnder` : sur un compte qu'on te partage, celui de sa personne). */
export function pendingNote(state: string, reason = "", under = tr("sous ton nom")): { note: string; failed: boolean; sent?: boolean } {
  switch (state) {
    case "en_file":
      return { note: tr`en file : l'extension l'envoie dans Teams, ${under}`, failed: false };
    case "envoi":
      return { note: tr("en cours d'envoi par l'extension"), failed: false };
    case "pose":
      return { note: tr("posé dans la zone de saisie de Teams : c'est toi qui l'envoies, de là-bas"), failed: false };
    case "parti":
      return { note: tr("parti dans Teams"), failed: false, sent: true };
    case "inutilise":
      return { note: tr("pas parti : l'extension ne l'a pas relevé à temps (Teams web n'était pas ouvert avec elle)"), failed: true };
    case "echec":
      return { note: tr`pas parti : l'envoi a échoué${reason ? ` (${reason})` : ""}`, failed: true };
    default:
      return { note: String(state || tr("en attente")), failed: false };
  }
}

/**
 * Tes envois d'ici qui restent à montrer après une lecture du fil. Un moteur qui dit `pending` connaît tout envoi qu'il
 * a accepté avant que la lecture ne commence (`started`) : sa liste fait foi, l'envoi d'ici s'efface. Un moteur qui ne
 * le dit pas : l'envoi s'efface quand un message de toi au même texte revient dans le fil.
 */
export function stillSentHere(local: readonly SentHere[], t: Pick<Thread, "key" | "messages" | "pending">, started: number): SentHere[] {
  return local.filter((p) => {
    if (p.conversation !== t.key) return true;
    if (Array.isArray(t.pending)) return p.at > started;
    const text = norm(p.text).trim();
    return !t.messages.some((m) => m.own && norm(m.text).trim() === text && m.at >= p.at - 120_000);
  });
}

/** Les bulles de toi au bas du fil : ce que le moteur dit de tes messages en attente, du plus ancien au plus récent,
 *  puis tes envois d'ici qu'il n'a pas encore pu dire ; `under` : sous quel nom ils partent (`sentUnder`). */
export function ownBubbles(pending: readonly OwnPending[] | undefined, local: readonly SentHere[], under = tr("sous ton nom")): OwnBubble[] {
  const fromEngine = [...(pending ?? [])]
    .sort((a, b) => a.at - b.at)
    .map((p) => ({ id: p.id, text: p.body, at: p.at, ...pendingNote(p.state, p.reason ?? "", under) }));
  const here = local.map((p) => ({ id: "", text: p.text, at: p.at, ...pendingNote("en_file", "", under) }));
  return [...fromEngine, ...here];
}

/** Un message de toi qui est ce qu'elle avait préparé (une réponse partie, au même texte). */
export function fromHer(m: Pick<TeamsMessage, "own" | "text">, replies: readonly Pick<Reply, "state" | "sent_text" | "body">[]): boolean {
  if (!m.own) return false;
  const text = plain(m.text);
  return replies.some((r) => r.state === "parti" && !!text && (plain(r.sent_text) === text || plain(r.sent_text).startsWith(text) || plain(r.body) === text));
}

/** Ce qui reste d'une saisie une fois `sent` parti : ce qu'on a tapé après lui (vide s'il n'y a rien d'autre), ou
 *  `null` quand la saisie ne commence plus par lui (on y a tapé autre chose : elle reste telle quelle). */
export function withoutSent(value: string, sent: string): string | null {
  const lead = value.trimStart();
  return sent && lead.startsWith(sent) ? lead.slice(sent.length).trimStart() : null;
}

// ── Depuis quand ──────────────────────────────────────────────────────

/** « à l'instant », « il y a 3 min », « il y a 2 h », « il y a 4 j ». */
export function ago(ms: number, now: number): string {
  if (!ms) return tr("jamais");
  const s = Math.max(0, Math.round((now - ms) / 1000));
  if (s < 45) return tr("à l'instant");
  const min = Math.round(s / 60);
  if (min < 60) return tr`il y a ${min} min`;
  const hours = Math.round(min / 60);
  if (hours < 24) return tr`il y a ${hours} h`;
  return tr`il y a ${Math.round(hours / 24)} j`;
}
