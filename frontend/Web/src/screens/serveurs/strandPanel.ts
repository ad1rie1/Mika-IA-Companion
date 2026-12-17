/**
 * Le fil de travail de chaque machine (ADR 0343) : ce que le panneau « Mika » du terminal montre et envoie, sur la
 * connexion du chat (`main.ts` la passe à l'écran Serveurs par `bind`, comme au Chat). Rien de neuf côté chat, sauf
 * `terminal` : le message part en mode pro sur le fil (`sendChat(…, "pro", strand, terminal)`) et porte la session du
 * terminal d'où il part — le fil n'a prise que sur elle. Le fil se relit par `strand_history`, se titre par la trame
 * `strand` ; `speech`, `tool`, `ack` et `history` sont filtrés sur le fil de la machine. Le Chat reçoit les mêmes
 * trames et garde le fil dans sa liste.
 *
 * Le fil d'une machine est le même pour tous ses onglets : il est choisi à `ready` (`strand.ts::chooseStrand`), lié à
 * la machine par `POST …/machines/<id>/fil`. Un refus définitif de ce lien (`invisible`, `pro_only`) rend le panneau
 * d'avant ; une autre erreur se dit et se réessaie. Ce qui est à un onglet (sa citation, son brouillon, son état) vit
 * dans `terminal.ts::Tab` ; le dessin est dans `strandView.ts`.
 */
import { locale, tr } from "../../lang/tr";
import { ApiError } from "../../api/moi";
import { bindStrand } from "../../api/servers";
import type { WebSocketClient } from "../../network/WebSocketClient";
import type { AckMessage, HistoryMessage, SpeechMessage, StrandResultMessage } from "../../types";
import {
  applyAck,
  bindServerId,
  fromAnotherLife,
  keepAcrossLives,
  markAsleep,
  mergeHistory,
  nextClientMsgId,
  proMode,
  replyText,
  type StoredMessage,
} from "../../ui/chatSync";
import { cardKey, isRunning, toolFrame, withAnswer, withToolFrame, type WorkCard } from "../../ui/toolActivity";
import { newStrandId, parseStrands, strandOf, unescapeSlash, type StrandInfo } from "../../ui/strands";
import { MAX_MESSAGE_CHARS } from "../chat/composer";
import { mergeOlder, UNBOUNDED } from "../chat/older";
import { chooseStrand, quotedMessage, strandTitle, type Quote } from "./strand";
import type { PanelThread } from "./strandView";

/** « Mika écrit… » s'éteint seul au bout de ce temps, comme dans le Chat. */
const WRITING_MS = 300_000;
/** Une page de messages plus anciens qui n'est pas venue : le bouton redevient cliquable. */
const OLDER_WAIT_MS = 15_000;
/** Une relecture ou un titre partis sans réponse (le chat jette l'excès sans répondre) : redemandés, quelques fois. */
const ANSWER_WAIT_MS = 12_000;
const TRIES = 3;
/** Entre deux trames du panneau (relire, titrer) : le chat en admet douze par dix secondes, toutes sortes comprises. */
const PACE_MS = 1_000;
/** Les refus du lien qui valent pour de bon : le panneau d'avant (`protocole-moi/serveurs.md`). */
const FINAL_REFUSALS = ["invisible", "pro_only"];

/** Ce qui a changé dans un fil : ses bulles et cartes, « Mika écrit… », une page plus ancienne (la lecture ne bouge pas). */
export type ThreadChange = "thread" | "writing" | "older";

/** Le lien du fil à la machine : refusé pour de bon (le panneau d'avant), ou ce qui l'a empêché (vide : lié). */
export interface LinkResult {
  refused: boolean;
  problem: string;
}

/** Le fil d'une machine, tel que cette page le tient. */
export class MachineThread implements PanelThread {
  strand = "";
  /** Le serveur sait ce fil lié à la machine (dit par `ready`, ou `POST …/fil` réussi). */
  bound = false;
  /** Un fil neuf dont le titre et la description restent à poser (la trame `strand`, confirmée par `strand_result`). */
  untitled = false;
  /** Le lien a été refusé pour de bon (Invisible pour elle, pas opératrice) : le panneau d'avant. */
  refused = false;
  messages: StoredMessage[] = [];
  cards: readonly WorkCard[] = [];
  writing = false;
  older: "none" | "more" | "loading" = "none";
  readonly openWork = new Set<string>();
  refusals: number[] = [];
  previous = "";
  /** `strand_history` est demandé ; sa réponse est venue. */
  asked = false;
  loaded = false;
  askTries = 0;
  /** La trame `strand` est partie, sa réponse attendue. */
  titling = false;
  titleTries = 0;
  writingTimer = 0;
  olderTimer = 0;
  askTimer = 0;
  titleTimer = 0;

  constructor(
    readonly machine: number,
    public name: string,
    public key: string,
  ) {}
}

export interface StrandPanelHost {
  /** Le fil de cette machine a changé : le repeindre là où il se montre. */
  changed(machine: number, what: ThreadChange): void;
}

/**
 * Sa réponse est-elle arrivée après ton dernier message ? (Une page relue qui apporte d'anciennes réponses n'éteint
 * pas « Mika écrit… ».) Un message à toi encore sans identifiant attend toujours.
 */
export function answered(messages: readonly StoredMessage[]): boolean {
  let mine = -1;
  for (const m of messages) {
    if (m.sender !== "user") continue;
    if (typeof m.id !== "number") return false;
    mine = Math.max(mine, m.id);
  }
  return messages.some((m) => m.sender === "vtuber" && !m.inner && typeof m.id === "number" && m.id > mine);
}

/** Les fils des machines, sur la connexion du chat. */
export class StrandPanel {
  private ws: WebSocketClient | null = null;
  private readonly threads = new Map<number, MachineThread>();
  private strands = new Map<string, StrandInfo>();
  /** L'empreinte de sa vie, dite par le premier `history` : une autre ensuite vide les fils (comme le Chat). */
  private life = "";
  private readonly paced: Array<() => void> = [];
  private pacing = 0;

  constructor(private readonly host: StrandPanelHost) {}

  /** Brancher sur une connexion du chat (neuve après une reconnexion du compte). */
  bind(ws: WebSocketClient): void {
    this.ws = ws;
    ws.on("speech", (d) => this.onSpeech(d));
    ws.on("tool", (d) => this.onTool(d));
    ws.on("ack", (d) => this.onAck(d));
    ws.on("history", (d) => this.onHistory(d));
    ws.on("strands", (d) => {
      this.strands = new Map(parseStrands(d).map((s) => [s.id, s]));
    });
    ws.on("strand_result", (d) => this.onStrandResult(d));
    ws.on("connection", (d) => this.onConnection(d.status));
  }

  /** Le fil de cette machine (créé vide la première fois). */
  of(machine: number, name: string, key: string): MachineThread {
    let t = this.threads.get(machine);
    if (!t) {
      t = new MachineThread(machine, name, key);
      this.threads.set(machine, t);
    }
    t.name = name;
    t.key = key;
    return t;
  }

  get(machine: number): MachineThread | null {
    return this.threads.get(machine) ?? null;
  }

  /** Son titre et sa description, tels que le serveur les dit (sinon ceux d'un fil neuf). */
  info(t: MachineThread): { title: string; description: string } {
    const s = this.strands.get(t.strand);
    return s ? { title: s.title, description: s.description } : strandTitle(t.name, t.key);
  }

  private byStrand(strand: string | undefined): MachineThread | null {
    if (!strand) return null;
    for (const t of this.threads.values()) if (t.strand === strand) return t;
    return null;
  }

  // ── Le fil de la machine ───────────────────────────────────────────

  /**
   * `ready` : le fil que dit le serveur, sinon celui de cette page, sinon un neuf, lié à la machine. `refused` : le
   * lien est refusé pour de bon, l'onglet garde le panneau d'avant ; `problem` : à dire, le lien se refera à l'envoi.
   */
  async attach(t: MachineThread, server: string): Promise<LinkResult> {
    t.refused = false;
    const choice = chooseStrand(server, t.strand, () => newStrandId());
    if (choice.id !== t.strand) this.switchTo(t, choice.id, choice.bind);
    if (!choice.bind) {
      t.bound = true;
      t.untitled = false;
      this.ask(t);
      return { refused: false, problem: "" };
    }
    t.bound = false;
    const linked = await this.link(t);
    if (!linked.refused) this.ask(t);
    return linked;
  }

  /** Lier le fil à la machine. Une erreur qui n'est pas un refus définitif laisse `bound` faux, à refaire à l'envoi. */
  private async link(t: MachineThread): Promise<LinkResult> {
    const strand = t.strand;
    try {
      await bindStrand(t.machine, strand);
    } catch (err) {
      if (err instanceof ApiError && FINAL_REFUSALS.includes(err.code)) {
        t.refused = true;
        return { refused: true, problem: err.message };
      }
      const why = err instanceof ApiError ? err.message : tr("le serveur ne répond pas");
      return { refused: false, problem: tr`Le fil n'a pas pu se lier à la machine (${why}) : il se reliera à ton prochain message.` };
    }
    if (t.strand !== strand) return { refused: false, problem: "" };
    t.bound = true;
    this.title(t);
    return { refused: false, problem: "" };
  }

  /** Un fil neuf : son titre (le nom de la machine) et sa description, jusqu'à ce que le serveur dise `ok`. */
  private title(t: MachineThread): void {
    if (!t.untitled || !t.bound || t.titling || !this.ws) return;
    t.titling = true;
    this.pace(() => {
      const ws = this.ws;
      if (!t.untitled || !ws) {
        t.titling = false;
        return;
      }
      const { title, description } = strandTitle(t.name, t.key);
      if (!ws.sendStrand({ type: "strand", id: t.strand, title, description, archived: false })) {
        t.titling = false;
        return;
      }
      window.clearTimeout(t.titleTimer);
      t.titleTimer = window.setTimeout(() => this.titleUnanswered(t), ANSWER_WAIT_MS);
    });
  }

  private titleUnanswered(t: MachineThread): void {
    t.titling = false;
    if (++t.titleTries < TRIES) this.title(t);
  }

  private onStrandResult(d: StrandResultMessage): void {
    const t = this.byStrand(strandOf(d.id));
    if (!t || !t.titling) return;
    window.clearTimeout(t.titleTimer);
    t.titling = false;
    // `failed` se réessaie (au plus quelques fois) ; `invalid` ou `forbidden` ne changeront pas
    if (d.status === "failed" && ++t.titleTries < TRIES) this.title(t);
    else t.untitled = false;
  }

  private switchTo(t: MachineThread, id: string, fresh: boolean): void {
    this.stopWriting(t, false);
    window.clearTimeout(t.olderTimer);
    window.clearTimeout(t.askTimer);
    window.clearTimeout(t.titleTimer);
    // un autre terminal ou appareil a lié un autre fil : l'ancien reste dans le Chat, le panneau le dit
    t.previous = t.strand && t.messages.length ? t.strand : "";
    t.strand = id;
    t.bound = false;
    t.untitled = fresh;
    t.messages = [];
    t.cards = [];
    t.older = "none";
    t.openWork.clear();
    t.refusals = [];
    t.asked = false;
    t.loaded = false;
    t.askTries = 0;
    t.titling = false;
    t.titleTries = 0;
  }

  /** Relire le fil, une fois (redemandé si rien ne vient). */
  private ask(t: MachineThread): void {
    if (!t.strand || t.asked || t.loaded || !this.ws) return;
    t.asked = true;
    this.pace(() => {
      const ws = this.ws;
      if (t.loaded || !ws || !t.strand) return;
      if (!ws.requestStrandHistory({ type: "strand_history", id: t.strand })) {
        t.asked = false;
        return;
      }
      window.clearTimeout(t.askTimer);
      t.askTimer = window.setTimeout(() => this.askUnanswered(t), ANSWER_WAIT_MS);
    });
  }

  private askUnanswered(t: MachineThread): void {
    if (t.loaded) return;
    t.asked = false;
    if (++t.askTries < TRIES) this.ask(t);
  }

  /** Les trames du panneau partent une à une, espacées : beaucoup de terminaux ouverts d'un coup n'en perdent pas. */
  private pace(send: () => void): void {
    this.paced.push(send);
    if (!this.pacing) this.drain();
  }

  private drain(): void {
    const next = this.paced.shift();
    if (!next) {
      this.pacing = 0;
      return;
    }
    next();
    this.pacing = window.setTimeout(() => this.drain(), PACE_MS);
  }

  /** « Nouveau fil pour cette machine » : un fil neuf, lié et titré ; l'ancien reste dans la liste du Chat. */
  async renew(t: MachineThread): Promise<void> {
    const id = newStrandId();
    await bindStrand(t.machine, id);
    this.switchTo(t, id, true);
    t.previous = "";
    t.bound = true;
    t.loaded = true;
    this.title(t);
    this.host.changed(t.machine, "thread");
  }

  /** « Renommer, décrire » : le réglage entier du fil. Faux : hors ligne, rien n'est parti. */
  retitle(t: MachineThread, title: string, description: string): boolean {
    if (!this.ws || !t.strand) return false;
    const archived = this.strands.get(t.strand)?.archived ?? false;
    const sent = this.ws.sendStrand({ type: "strand", id: t.strand, title, description, archived });
    if (sent) {
      const before = this.strands.get(t.strand);
      this.strands.set(t.strand, { ...(before ?? { id: t.strand, archived: false, count: 0, lastAt: Date.now(), opener: "" }), title, description });
      t.untitled = false;
    }
    return sent;
  }

  /** Une de ses commandes refusée ici : « Refusé à HH:MM : rien n'est tapé dans ton shell », dans le fil. */
  noteRefusal(t: MachineThread, at: number): void {
    t.refusals.push(at);
    this.host.changed(t.machine, "thread");
  }

  // ── L'envoi ────────────────────────────────────────────────────────

  /**
   * Ton message : la citation de ton écran en bloc de code, puis ce que tu as tapé, en mode pro sur le fil de la
   * machine, avec la session du terminal d'où il part (`terminal`, 0 : aucune — une session fermée). Rend ce qui l'a
   * empêché de partir (en mots), ou `""`. Ni la citation ni le brouillon ne sont touchés : ils sont à l'onglet.
   */
  async send(t: MachineThread, typed: string, quote: Quote | null, terminal: number): Promise<string> {
    if (!this.ws || !t.strand) return tr("Le fil s'ouvre avec la session : attends qu'elle soit ouverte.");
    const text = quotedMessage(quote, unescapeSlash(typed));
    if (!text) return "";
    if (text.length > MAX_MESSAGE_CHARS) return tr`Trop long : ${MAX_MESSAGE_CHARS.toLocaleString(locale())} caractères au plus, citation comprise.`;
    if (!t.bound) {
      const linked = await this.link(t);
      if (linked.refused) return tr`Ce fil ne peut pas se lier à la machine : ${linked.problem}`;
      // tant qu'il n'est pas lié, elle n'aurait pas ton terminal : le message attend
      if (!t.bound) return linked.problem || tr("Le fil n'a pas pu se lier à la machine : réessaie dans un instant.");
    }
    const cid = nextClientMsgId();
    t.messages.push({ text, sender: "user", ts: Date.now(), cid, status: "pending", mode: "pro", strand: t.strand });
    if (this.ws.sendChat(text, cid, "pro", t.strand, terminal > 0 ? terminal : undefined)) this.startWriting(t);
    this.host.changed(t.machine, "thread");
    return "";
  }

  /** « Messages plus anciens » : la page d'avant, une à la fois. */
  older(t: MachineThread): void {
    if (t.older !== "more" || !this.ws || !t.strand) return;
    const ids = t.messages.map((m) => m.id).filter((id): id is number => typeof id === "number");
    const before = ids.length ? Math.min(...ids) : undefined;
    if (!this.ws.requestStrandHistory({ type: "strand_history", id: t.strand, ...(before !== undefined ? { before } : {}) })) return;
    t.older = "loading";
    window.clearTimeout(t.olderTimer);
    t.olderTimer = window.setTimeout(() => this.olderLost(t), OLDER_WAIT_MS);
    this.host.changed(t.machine, "thread");
  }

  private olderLost(t: MachineThread): void {
    if (t.older !== "loading") return;
    t.older = "more";
    this.host.changed(t.machine, "thread");
  }

  private startWriting(t: MachineThread): void {
    t.writing = true;
    window.clearTimeout(t.writingTimer);
    t.writingTimer = window.setTimeout(() => this.stopWriting(t), WRITING_MS);
  }

  private stopWriting(t: MachineThread, paint = true): void {
    window.clearTimeout(t.writingTimer);
    if (!t.writing) return;
    t.writing = false;
    if (paint) this.host.changed(t.machine, "writing");
  }

  // ── Les trames du chat ─────────────────────────────────────────────

  private onSpeech(d: SpeechMessage): void {
    const t = this.byStrand(strandOf(d.strand));
    if (!t || d.voice_persona === "inner") return;
    const userId = typeof d.user_message_id === "number" ? d.user_message_id : null;
    const replyId = typeof d.message_id === "number" ? d.message_id : null;
    if (d.client_msg_id) {
      bindServerId(t.messages, d.client_msg_id, userId ?? undefined);
      if (!d.text && d.voice_reason === "asleep") markAsleep(t.messages, d.client_msg_id);
    }
    this.stopWriting(t, false);
    if (typeof d.text === "string" && d.text) {
      const pro = proMode(d.mode);
      if (pro) t.cards = withAnswer(t.cards, userId, replyId);
      const text = replyText(d.text, pro);
      if (text && !(replyId !== null && t.messages.some((m) => m.id === replyId))) {
        t.messages.push({ text, sender: "vtuber", ts: Date.now(), ...(replyId !== null ? { id: replyId } : {}), ...(pro ? { mode: pro } : {}), strand: t.strand });
      }
    }
    this.host.changed(t.machine, "thread");
  }

  private onTool(raw: unknown): void {
    const frame = toolFrame(raw);
    const t = frame ? this.byStrand(frame.strand) : null;
    if (!frame || !t) return;
    t.cards = withToolFrame(t.cards, frame);
    const card = t.cards.find((c) => c.key === cardKey(frame));
    // la carte prend la place de « Mika écrit… »
    if (card && isRunning(card)) this.stopWriting(t, false);
    this.host.changed(t.machine, "thread");
  }

  private onAck(d: AckMessage): void {
    for (const t of this.threads.values()) {
      const r = applyAck(t.messages, d.client_msg_id, d.status, d.rejected_attachments, { reason: d.reason, detail: d.detail, href: d.href });
      if (!r.changed) continue;
      if (r.settled) this.stopWriting(t, false);
      this.host.changed(t.machine, "thread");
      return;
    }
  }

  private onHistory(d: HistoryMessage): void {
    const entries = d.messages ?? [];
    if (d.mode === "strand") {
      const t = this.byStrand(strandOf(d.strand));
      if (!t) return;
      window.clearTimeout(t.askTimer);
      if (t.older === "loading") {
        window.clearTimeout(t.olderTimer);
        t.messages = mergeOlder(t.messages, entries);
        t.older = d.more === true ? "more" : "none";
        this.host.changed(t.machine, "older");
        return;
      }
      t.messages = mergeHistory(t.messages, entries, UNBOUNDED).history;
      t.loaded = true;
      t.older = d.more === true ? "more" : "none";
      if (answered(t.messages)) this.stopWriting(t, false);
      this.host.changed(t.machine, "thread");
      return;
    }
    // une autre vie (une sauvegarde restaurée, `reset`) : ce que montrent les fils est vidé, puis relu
    if (d.reset === true || (this.life && fromAnotherLife(this.life, d))) this.wipe();
    if (typeof d.life === "string" && d.life) this.life = d.life;
    // `initial` et `catchup` portent tout le compte, fils de travail compris
    for (const t of this.threads.values()) {
      if (!t.strand) continue;
      const mine = entries.filter((e) => strandOf(e?.strand) === t.strand);
      if (!mine.length) continue;
      t.messages = mergeHistory(t.messages, mine, UNBOUNDED).history;
      if (answered(t.messages)) this.stopWriting(t, false);
      this.host.changed(t.machine, "thread");
    }
  }

  /** Une autre vie : seuls tes messages encore en partance restent ; chaque fil se relit. */
  private wipe(): void {
    for (const t of this.threads.values()) {
      t.messages = keepAcrossLives(t.messages);
      t.cards = [];
      t.refusals = [];
      t.older = "none";
      t.asked = false;
      t.loaded = false;
      t.askTries = 0;
      this.ask(t);
      this.host.changed(t.machine, "thread");
    }
  }

  private onConnection(status: string): void {
    for (const t of this.threads.values()) {
      if (status === "connected") {
        t.askTries = 0;
        this.title(t);
        this.ask(t);
        continue;
      }
      // la réponse attendue ne viendra pas sur cette connexion : on redemandera à la suivante
      window.clearTimeout(t.askTimer);
      if (!t.loaded) t.asked = false;
      if (t.older === "loading") {
        window.clearTimeout(t.olderTimer);
        t.older = "more";
        this.host.changed(t.machine, "thread");
      }
    }
  }
}
