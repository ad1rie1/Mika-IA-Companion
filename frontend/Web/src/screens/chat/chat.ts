/**
 * Le chat : la conversation avec Mika, et le mode pro d'une opératrice (ADR 0116 : outils en direct, une
 * bulle en Markdown ; ADR 0164 : les fils de travail ; ADR 0064/0170 : les cartes d'accord et « Tout
 * accepter » ; ADR 0113 : 👍/👎 ; ADR 0119 : la bulle de sa position ; ADR 0112 : ses bulles l'une après
 * l'autre).
 *
 * Le comportement tient aux modules purs de `ui/` (`chatSync`, `approvals`, `toolActivity`, `strands`, `verdicts`,
 * `bubbles`, `messageNotes`), que l'app Android a portés ; le rendu, celui de la maquette (`markup.ts`). Le contrat : `backend/docs/protocole-chat.md`. Ce fichier garde les
 * trames, l'état du fil et l'orchestration ; les cartes d'accord sont dans `approvals.ts`, les fils de travail et leurs
 * commandes dans `strands.ts`, le champ et l'envoi dans `composer.ts`.
 *
 * Ses notes de carte (ADR 0196 : `look`, `map`, `trip`) ne passent pas par `ui/messageNotes`, qui ne garde que
 * la bulle 📍 : elles se lisent ici (`map/notes.ts`), se gardent avec le message
 * (`maps`) et se montrent en cartes miniatures (`map/minis.ts`), qui s'ouvrent dans l'écran Carte.
 */
import { many, quoted, tr } from "../../lang/tr";
import { API_BASE } from "../../network/api";
import type { WebSocketClient } from "../../network/WebSocketClient";
import type {
  AckMessage,
  HistoryAttachment,
  HistoryMessage,
  MessageNote,
  SentFile,
  SpeechMessage,
  Verdict,
  VerdictResultMessage,
} from "../../types";
import { BubbleReveal, splitBubbles, spokenBubbles, typingDelayMs } from "../../ui/bubbles";
import {
  applyAck,
  bindServerId,
  cursorOf,
  fromAnotherLife,
  keepAcrossLives,
  markAsleep,
  mergeHistory,
  MAX_STRANDS_CACHED,
  proMode,
  readCache,
  replyText,
  restoredStatus,
  sentFiles,
  threadOf,
  trimThreads,
  userAttachments,
  writeCache,
  type MessageStatus,
  type StoredMessage,
} from "../../ui/chatSync";
import { messageNotes } from "../../ui/messageNotes";
import { strandLabel, strandOf, suggestCommands } from "../../ui/strands";
import { cardKey, isRunning, toolFrame, toolUses, withAnswer, withToolFrame, type WorkCard } from "../../ui/toolActivity";
import { applyVerdict, COMMENT_MAX, nextVerdict, verdictError, verdictFrame } from "../../ui/verdicts";
import { attributionText, miniCard, pendingMini } from "../../map/cards";
import { mapInfo } from "../../map/info";
import { MiniMaps, slotKey } from "../../map/minis";
import { mapNotes, sameMapNotes, type MapNote } from "../../map/notes";
import { sameVaultNotes, VaultChat, vaultNotes, type VaultNote } from "../coffre/chat";
import { dayAndClock } from "../../shared/dates";
import { read, write } from "../../shared/storage";
import { onTheme } from "../../shell/theme";
import { $, h, initials, norm, on } from "../../shell/dom";
import { closeModal, openModal, toast } from "../../shell/float";
import { ico } from "../../shell/icons";
import type { PaletteEntry } from "../../shell/palette";
import type { Account, ScreenContext, ScreenDef, Shell } from "../../shell/shell";
import { SPEECH_TAIL_S, speechSeconds, UTTERANCE_GAP_S } from "../../mika/avatar/utterance";
import type { MikaCue, MikaSnapshot, MikaStore } from "../../mika/store";
import { facetHtml, facetsOf, messageFace, promiseHtml, statusLine, type LinkState } from "../../mika/view";
import { BrowserCards } from "../navigateur/chat";
import { ApprovalCards } from "./approvals";
import { ACCEPTED_TYPES, ChatComposer, MAX_MESSAGE_CHARS } from "./composer";
import { mergeOlder, mergeSeam, oldestLoaded, UNBOUNDED } from "./older";
import { messageFiles } from "../../api/chat";
import { FileBlobs, saveBlob } from "./blobs";
import { localKey, NOT_YET } from "./files";
import { composerMarkup, herFiles, messageKey, threadMarkup, userPieces, type BubbleFile } from "./markup";
import { openFilesPanel, viewerFile } from "./panel";
import { openViewer, type ViewerFile } from "./viewer";
import { WorkStrands } from "./strands";

/**
 * Par fil, ce que garde le cache du navigateur et ce qu'une trame sans contact laisse en mémoire ; hors de ce cas, la
 * mémoire n'a pas de borne (ADR 0215). C'est aussi ce que le serveur rend à l'ouverture : une trame aussi longue peut
 * en laisser de plus anciens.
 */
const MAX_MESSAGES = 50;
/** Sans réponse au bout de ce temps (une trame ignorée au-delà du débit), le bouton redevient cliquable. */
const OLDER_WAIT_MS = 10_000;
/** « Mika écrit… » ne survit pas plus longtemps sans réponse (le tour entier peut attendre longtemps). */
const TYPING_TIMEOUT_MS = 300_000;
/** Le message que la palette montre reste surligné ce temps-là. */
const FOUND_MS = 2400;
/** « Dans la conversation » remonte au plus tant de pages pour trouver le message d'un fichier. */
const SEEK_MAX_PAGES = 40;
/** L'écart entre le haut du champ (et de ses cartes) et le bas des toasts, sur l'écran Chat. */
const TOAST_GAP_PX = 8;
/** Dans la palette, le début d'un message ; ce qu'on y trouve plus loin se montre en passage (`palette.ts::excerpt`). */
const PALETTE_TITLE_CHARS = 70;

/** Le fil gardé par ce navigateur, pour ce compte seulement. */
export const CACHE_PREFIX = "mika2_chat";
const PRO_KEY = "mika2_chat_pro";

/** Un message gardé, et ses notes de carte (ADR 0196) et du coffre (ADR 0329 : le nom d'une entrée et sa référence,
 *  jamais une valeur), qu'il emporte dans le cache du navigateur. */
type Kept = StoredMessage & { maps?: MapNote[]; vault?: VaultNote[] };

/** Les notes de carte d'un message (aucune : `[]`). */
function mapsOf(msg: StoredMessage): MapNote[] {
  return (msg as Kept).maps ?? [];
}

/** Poser (ou retirer) les notes de carte d'un message ; rend vrai si elles ont changé. */
function setMaps(msg: StoredMessage, maps: MapNote[]): boolean {
  if (sameMapNotes(mapsOf(msg), maps)) return false;
  if (maps.length) (msg as Kept).maps = maps;
  else delete (msg as Kept).maps;
  return true;
}

/** Les notes du coffre d'un message (aucune : `[]`). */
function vaultOf(msg: StoredMessage): VaultNote[] {
  return (msg as Kept).vault ?? [];
}

/** Poser (ou retirer) les notes du coffre d'un message ; rend vrai si elles ont changé. */
function setVault(msg: StoredMessage, notes: VaultNote[]): boolean {
  if (sameVaultNotes(vaultOf(msg), notes)) return false;
  if (notes.length) (msg as Kept).vault = notes;
  else delete (msg as Kept).vault;
  return true;
}

/** Supprimer les fils gardés d'un autre compte (un navigateur partagé). */
export function dropForeignCaches(ownKey: string): void {
  try {
    const doomed: string[] = [];
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (key && key.startsWith(`${CACHE_PREFIX}:`) && key !== ownKey) doomed.push(key);
    }
    for (const key of doomed) localStorage.removeItem(key);
  } catch {
    // stockage fermé : rien de gardé, rien à nettoyer
  }
}

export class ChatScreen {
  private ws: WebSocketClient | null = null;
  private history: StoredMessage[] = [];
  private life = "";
  /** Le fil avec elle a-t-il, au serveur, des messages plus anciens que ce qui est chargé ? (ADR 0215) */
  private moreOlder = false;
  private olderTimer: number | null = null;
  private readonly cacheKey: string;

  private readonly approvalCards: ApprovalCards;
  private readonly browserCards: BrowserCards;
  private readonly strands: WorkStrands;
  private readonly composer: ChatComposer;

  private work: readonly WorkCard[] = [];
  private readonly openWork = new Set<string>();

  private proPreferred: boolean;
  /** Le fil où « Mika écrit… » attend sa réponse (`""` : le fil avec elle) ; `null` : elle n'écrit pas. */
  private typingThread: string | null = null;
  private typingTimer: number | null = null;

  private readonly verdictPending = new Map<number, { verdict?: Verdict; note?: string }>();
  private readonly verdictErrors = new Map<number, string>();

  private link: LinkState = "connecting";
  private search: string | null = null;

  private body: HTMLElement | null = null;
  private mounted: "ordinary" | "pro" | null = null;
  /** Ses cartes miniatures (ADR 0196) : au plus quatre vraies cartes à la fois, les autres en plan dessiné. */
  private readonly minis = new MiniMaps();
  /** Ses cartes du coffre (ADR 0329) : lues à la session, leurs gestes (révéler, copier, le code 2FA). */
  private readonly vault = new VaultChat(() => this.paintThread());
  /** Le fil suit le bas tant qu'on y est : une image qui se charge, une bulle qui arrive le gardent en vue. */
  private stick = true;
  private resize: ResizeObserver | null = null;
  /** La hauteur du champ et de ses cartes : les toasts passent au-dessus (`placeToasts`). */
  private dockWatch: ResizeObserver | null = null;
  /** Le message que la palette a choisi (sa `messageKey`), à montrer au prochain dessin ; puis celui qu'on surligne. */
  private showing: string | null = null;
  private found: string | null = null;
  private foundTimer: number | null = null;
  /** Les octets des fichiers du fil, lus une fois (ADR 0312) : vignettes, visionneuse, « Enregistrer ». */
  private readonly blobs = new FileBlobs();
  /** Le message qu'un fichier désigne et qu'on remonte chercher, page par page (« Dans la conversation »). */
  private seeking: { id: number; pages: number } | null = null;
  /**
   * Sa réponse qui s'écrit bulle par bulle (ADR 0112) : « Mika écrit… » entre deux, sa bouche à chacune. Quand sa VRM
   * dit ses bulles, la suivante attend derrière ses trois points qu'elle ait fini la précédente (ADR 0338, comme
   * Android) : ce qu'on voit est ce qu'elle dit.
   */
  private readonly reveal = new BubbleReveal<StoredMessage>(
    (done) => {
      this.paintThread();
      // la bulle qui paraît, elle la dit ; une réponse finie d'un coup (une autre arrive) n'est pas dite
      const next = this.sayQueue.shift();
      if (next !== undefined && !this.finishing) this.store.cue(next);
      if (done) {
        this.sayQueue = [];
        this.hideTyping();
      } else this.showTyping("");
    },
    undefined,
    (bubble, previous) => {
      const typing = typingDelayMs(bubble);
      if (!this.store.voiced) return typing;
      return Math.max(typing, (speechSeconds(previous) + SPEECH_TAIL_S + UTTERANCE_GAP_S) * 1000);
    },
  );
  /** Les bulles de sa réponse qui restent à dire, à mesure qu'elles paraissent. */
  private sayQueue: MikaCue[] = [];
  /** La réponse en cours se montre d'un coup : ses bulles restantes ne se disent pas. */
  private finishing = false;

  constructor(
    private readonly shell: Shell,
    private readonly store: MikaStore,
    private readonly account: Account,
  ) {
    const who = account.personId || account.username;
    this.cacheKey = `${CACHE_PREFIX}:${who}`;
    dropForeignCaches(this.cacheKey);
    this.proPreferred = read(() => localStorage, PRO_KEY) === "1";
    this.approvalCards = new ApprovalCards({
      ws: () => this.ws,
      body: () => this.body,
      operator: () => this.operator,
    });
    this.strands = new WorkStrands(
      {
        ws: () => this.ws,
        body: () => this.body,
        proMode: () => this.proMode,
        history: () => this.history,
        input: () => this.composer.input(),
        focusInput: () => this.composer.focusInput(),
        paintThread: (toBottom) => this.paintThread(toBottom),
        paintTyping: () => this.paintTyping(),
        refreshHead: () => this.refreshHead(),
      },
      who,
    );
    this.composer = new ChatComposer({
      ws: () => this.ws,
      body: () => this.body,
      proMode: () => this.proMode,
      activeStrand: () => this.strands.activeStrand,
      onScreen: () => this.shell.ctx?.screen === "chat",
      addMessage: (text, opts) => {
        // ce qui restait de sa réponse se montre d'un coup, sans se dire : elle se tait pour te lire
        this.finishing = true;
        this.reveal.finish();
        this.finishing = false;
        this.sayQueue = [];
        this.addMessage(text, "user", opts);
        // elle lit ce qu'on vient de lui écrire, puis hoche la tête
        this.store.cue({ kind: "read", chars: text.length + 12 * (opts?.attachments?.length ?? 0) });
      },
      runCommand: (command) => this.strands.runCommand(command),
      noteOpener: (id, text) => this.strands.noteOpener(id, text),
      showTyping: () => this.showTyping(),
      keepLocal: (cid, pieces) => {
        pieces.forEach((p, i) => {
          if (p.blob) this.blobs.putLocal(localKey(cid, i), p.blob);
        });
      },
    });
    this.browserCards = new BrowserCards(() => this.body, (text) => this.composer.say(text), () => this.shell.ctx?.screen === "chat");
    this.restore();
    store.subscribe((snap) => this.paintMika(snap));
    onTheme((dark) => this.minis.theme(dark));
    document.addEventListener("keydown", (e) => this.composer.focusOnType(e));
    addEventListener("resize", () => this.placeToasts());
  }

  // ── Le compte et les modes ────────────────────────────────────────

  private get operator(): boolean {
    return this.account.operator;
  }

  /** Le prochain message part-il en mode pro ? Seulement pour une opératrice qui l'a choisi. */
  private get proMode(): boolean {
    return this.operator && this.proPreferred;
  }

  /** Le fil que l'écran montre : en mode pro, le fil de travail actif ; sinon le fil avec elle (`""`). */
  private get viewThread(): string {
    return this.proMode ? this.strands.activeStrand : "";
  }

  /** Oublier le fil de ce navigateur (la déconnexion : un navigateur partagé ne le garde pas). */
  forget(): void {
    write(() => localStorage, this.cacheKey, null);
  }

  // ── La connexion ──────────────────────────────────────────────────

  /** Brancher le chat sur une connexion (neuve après une reconnexion du compte). */
  bind(ws: WebSocketClient): void {
    this.ws = ws;
    ws.setCursorProvider(() => cursorOf(this.history));
    ws.on("speech", (d) => this.onSpeech(d));
    ws.on("tool", (d) => this.onTool(d));
    ws.on("ack", (d) => this.onAck(d));
    ws.on("history", (d) => this.onHistory(d));
    ws.on("verdict_result", (d) => this.onVerdictResult(d));
    ws.on("strands", (d) => this.strands.onStrands(d));
    ws.on("strand_result", (d) => this.strands.onStrandResult(d));
    ws.on("approvals", (d) => this.approvalCards.onApprovals(d.items));
    ws.on("approval_result", (d) => this.approvalCards.onApprovalResult(d));
    ws.on("connection", (d) => {
      this.approvalCards.onConnection(d.status);
      if (d.status !== "connected") this.endOlder();
      this.link =
        d.status === "connected" ? "connected" : d.status === "unauthorized" ? "unauthorized" : d.status === "reconnecting" ? "connecting" : "offline";
      this.store.setLink(this.link);
      this.approvalCards.paintApprovals();
      this.refreshHead();
      if (d.status === "unauthorized") this.failPending(tr("session expirée — reconnecte-toi"));
    });
  }

  // ── Le cache ──────────────────────────────────────────────────────

  private restore(): void {
    const cached = readCache(read(() => localStorage, this.cacheKey));
    this.life = cached.life;
    const stored = cached.messages as Array<Partial<StoredMessage> | null>;
    this.history = stored
      .filter(
        (m): m is StoredMessage => !!m && typeof m.text === "string" && (m.sender === "user" || m.sender === "vtuber"),
      )
      .map((m): StoredMessage => {
        // un « en attente » restauré ment : la file qui l'aurait fait partir était dans l'onglet d'avant
        const { status, reason } = restoredStatus(m.status);
        const restored: StoredMessage = reason ? { ...m, status, reason } : { ...m, status };
        restored.mode = proMode(m.mode);
        const tools = toolUses(m.tools);
        restored.tools = tools.length ? tools : undefined;
        const notes = m.sender === "vtuber" ? messageNotes(m.notes) : [];
        restored.notes = notes.length ? notes : undefined;
        setMaps(restored, m.sender === "vtuber" ? mapNotes((m as Partial<Kept>).maps) : []);
        setVault(restored, m.sender === "vtuber" ? vaultNotes((m as Partial<Kept>).vault) : []);
        restored.files = m.sender === "vtuber" ? sentFiles(m.files) : undefined;
        if (!restored.files?.length) delete restored.files;
        restored.attachments = m.sender === "user" ? userAttachments(m.attachments) : undefined;
        if (!restored.attachments?.length) delete restored.attachments;
        restored.strand = strandOf(m.strand);
        if (!restored.strand) delete restored.strand;
        // son visage gardé, s'il est encore un des siens
        restored.face = m.sender === "vtuber" && typeof m.face === "string" ? messageFace(m.face, 1) : undefined;
        if (!restored.face) delete restored.face;
        return restored;
      });
    this.history = trimThreads(this.history, MAX_MESSAGES, MAX_STRANDS_CACHED);
  }

  private persist(): void {
    write(() => localStorage, this.cacheKey, writeCache(this.life, trimThreads(this.history, MAX_MESSAGES, MAX_STRANDS_CACHED)));
  }

  // ── Les trames ────────────────────────────────────────────────────

  private onSpeech(data: SpeechMessage): void {
    const inner = data.voice_persona === "inner";
    // l'humeur d'une réplique peut porter un geste ; celle d'un silence, non ; une pensée ne la change pas (Android)
    if (!inner) this.store.mood(data, typeof data.text === "string" && !!data.text);
    // une réponse qui s'écrivait encore se montre en entier : la suivante arrive
    this.finishing = true;
    this.reveal.finish();
    this.finishing = false;
    this.sayQueue = [];
    const strand = strandOf(data.strand);
    if ((strand ?? "") === this.typingThread) this.hideTyping();
    const pro = proMode(data.mode);
    const userId = typeof data.user_message_id === "number" ? data.user_message_id : null;
    const replyId = typeof data.message_id === "number" ? data.message_id : null;
    if (data.client_msg_id) {
      if (bindServerId(this.history, data.client_msg_id, userId ?? undefined)) this.persist();
      // elle dort : la réponse attend son réveil, une note le dit sous la bulle
      if (!data.text && data.voice_reason === "asleep" && markAsleep(this.history, data.client_msg_id)) {
        this.persist();
        this.paintThread();
      }
    }
    if (typeof data.text !== "string" || !data.text) {
      this.paintThread();
      return;
    }
    // un murmure n'a jamais d'identifiant : il se range après le curseur, pas en bas pour toujours
    if (pro) this.work = withAnswer(this.work, userId, replyId);
    const maps = mapNotes(data.notes);
    // un voyage qu'elle vient de changer : ses miniatures se relisent quand elles reparaissent
    for (const note of maps) this.minis.invalidate(note);
    this.addMessage(data.text, "vtuber", {
      id: replyId ?? undefined,
      localOnly: inner && replyId === null,
      inner,
      files: sentFiles(data.attachments),
      reveal: !inner && !pro,
      mode: pro,
      notes: messageNotes(data.notes),
      maps,
      vault: vaultNotes(data.notes),
      strand,
      face: pro ? undefined : messageFace(data.emotion, data.emotion_intensity),
    });
    if (this.reveal.writing) this.showTyping("");
    if (strand && strand !== this.viewThread) this.strands.noteUnread(strand);
    // elle dit sa première bulle tout de suite, les suivantes quand elles paraissent ; ni une réponse pro, ni une
    // pensée, ni le texte de secours d'un échec (c'est la machine, pas elle) ne se disent
    if (!pro && !inner && data.source !== "error") {
      const said = spokenBubbles(data.text, false);
      const first = said.shift();
      if (first) this.store.cue(first);
      if (this.reveal.writing) this.sayQueue = said;
    }
  }

  private onTool(raw: unknown): void {
    const frame = toolFrame(raw);
    if (!frame) return;
    const key = cardKey(frame);
    this.work = withToolFrame(this.work, frame);
    const card = this.work.find((c) => c.key === key);
    // la carte prend la place de « Mika écrit… »
    if (card && isRunning(card) && (card.strand ?? "") === this.typingThread) this.hideTyping();
    this.paintThread();
  }

  private onAck(data: AckMessage): void {
    const { changed, settled } = applyAck(this.history, data.client_msg_id, data.status, data.rejected_attachments, {
      reason: data.reason,
      detail: data.detail,
      href: data.href,
    });
    if (!changed) return;
    // un refus, ou une réponse qui ne viendra pas : « Mika écrit… » s'en va avec
    if (settled) this.hideTyping();
    this.persist();
    this.paintThread();
  }

  private onHistory(data: HistoryMessage): void {
    if (data.mode === "strand") {
      // un fil relu : des lignes à fusionner, jamais un curseur ni une autre vie ; le fil avec elle (ADR 0215), ou
      // un fil de travail (ADR 0164)
      if (data.strand === "") this.onOlder(data);
      // un fil relu, peut-être pour le terminal (ADR 0343) : « Mika écrit… » n'en dépend pas
      else this.merge(data.messages ?? [], false, "catchup", false, true);
      return;
    }
    let wiped = false;
    if (fromAnotherLife(this.life, data)) {
      this.history = keepAcrossLives(this.history);
      this.moreOlder = false;
      this.work = [];
      wiped = true;
    }
    if (typeof data.life === "string" && data.life) this.life = data.life;
    this.merge(data.messages ?? [], data.truncated === true, data.mode === "initial" ? "initial" : "catchup", wiped);
  }

  private merge(entries: HistoryMessage["messages"], truncated: boolean, mode: "initial" | "catchup", wiped = false, reread = false): void {
    const before = this.history.length;
    const moreBefore = this.moreOlder;
    // à l'ouverture, ou quand il en manque trop : ce qui est plus vieux qu'une trame qui ne touche rien de chargé ne
    // se recoud pas, le fil avec elle repart de cette trame (ADR 0215)
    const seam = mode === "initial" || truncated;
    const result = seam ? mergeSeam(this.history, entries ?? [], MAX_MESSAGES) : mergeHistory(this.history, entries, UNBOUNDED);
    this.history = result.history;
    if (seam) this.moreOlder = truncated || (entries?.length ?? 0) >= MAX_MESSAGES;
    const mapped = this.mergeMaps(entries);
    const changed = wiped || result.added > 0 || result.adopted > 0 || result.judged > 0 || result.enriched > 0 || mapped > 0;
    if (!changed && this.history.length === before && !truncated && this.moreOlder === moreBefore) return;
    this.persist();
    this.paintThread();
    if (result.sawReply && !reread) this.hideTyping();
  }

  /** Une page de messages anciens du fil avec elle (ADR 0215) : au-dessus de ce qui est lu, sans bouger la lecture. */
  private onOlder(data: HistoryMessage): void {
    const entries = data.messages ?? [];
    this.stopOlderTimer();
    this.moreOlder = data.more === true;
    this.history = mergeOlder(this.history, entries);
    this.mergeMaps(entries);
    const scroller = this.body ? $<HTMLElement>("[data-scroll]", this.body) : null;
    const fromBottom = scroller ? scroller.scrollHeight - scroller.scrollTop : 0;
    this.paintThread();
    if (scroller) scroller.scrollTop = scroller.scrollHeight - fromBottom;
    this.keepSeeking();
  }

  /** « Messages plus anciens » (ADR 0215) : la page d'avant, une à la fois. Rend vrai si une page est en route. */
  private askOlder(): boolean {
    if (this.olderTimer !== null) return true;
    if (!this.moreOlder || !this.ws) return false;
    const before = oldestLoaded(this.history);
    const sent = this.ws.requestStrandHistory({ type: "strand_history", id: "", ...(before !== undefined ? { before } : {}) });
    if (!sent) {
      toast(tr("Hors ligne : réessaie quand la connexion est revenue."), { ico: "alert" });
      return false;
    }
    this.stick = false;  // on lit vers le haut : rien ne redescend tout seul
    this.olderTimer = window.setTimeout(() => {
      // la page n'est pas venue : une recherche de message s'arrête là, sans sauter plus tard tout seul
      this.olderTimer = null;
      this.seeking = null;
      this.paintThread();
    }, OLDER_WAIT_MS);
    this.paintThread();
    return true;
  }

  private stopOlderTimer(): void {
    if (this.olderTimer !== null) window.clearTimeout(this.olderTimer);
    this.olderTimer = null;
  }

  /** La connexion est tombée : la page demandée ne viendra pas, le bouton redevient cliquable. */
  private endOlder(): void {
    this.seeking = null;
    if (this.olderTimer === null) return;
    this.stopOlderTimer();
    this.paintThread();
  }

  /**
   * Ses notes de carte, telles que le fil relu les dit (ADR 0196) : posées sur ses messages (une note oubliée depuis,
   * un voyage supprimé, renommé, changé : la miniature suit). Rend combien de messages ont changé.
   */
  private mergeMaps(entries: HistoryMessage["messages"]): number {
    let changed = 0;
    for (const entry of entries ?? []) {
      if (typeof entry?.id !== "number" || entry.role === "user") continue;
      const shown = this.history.find((m) => m.id === entry.id);
      if (!shown || shown.sender !== "vtuber") continue;
      const maps = mapNotes((entry as { notes?: unknown }).notes);
      const before = mapsOf(shown);
      // ses notes du coffre suivent aussi le fil relu (une carte échue y perd sa référence)
      const vaulted = setVault(shown, vaultNotes((entry as { notes?: unknown }).notes));
      if (!setMaps(shown, maps)) {
        if (vaulted) changed += 1;
        continue;
      }
      for (const note of maps) {
        if (!before.some((b) => b.kind === note.kind && b.ref === note.ref && b.at === note.at)) this.minis.invalidate(note);
      }
      changed += 1;
    }
    return changed;
  }

  private addMessage(
    text: string,
    sender: "user" | "vtuber",
    opts: {
      id?: number;
      cid?: string;
      status?: MessageStatus;
      matchText?: string;
      localOnly?: boolean;
      attachments?: HistoryAttachment[];
      inner?: boolean;
      files?: SentFile[];
      reveal?: boolean;
      mode?: "pro";
      notes?: MessageNote[];
      maps?: MapNote[];
      vault?: VaultNote[];
      strand?: string;
      face?: string;
    } = {},
  ): void {
    const display = sender === "vtuber" ? replyText(text, opts.mode) : text;
    if (!display) return;
    // une réponse peut arriver deux fois (en direct, puis dans le rattrapage d'une reconnexion)
    if (typeof opts.id === "number" && this.history.some((m) => m.id === opts.id)) return;
    const stored: StoredMessage = {
      text: display,
      sender,
      ts: Date.now(),
      id: opts.id,
      cid: opts.cid,
      status: opts.status,
      matchText: opts.matchText,
      after: opts.localOnly ? cursorOf(this.history) : undefined,
      inner: opts.inner || undefined,
      ...(opts.files?.length ? { files: opts.files } : {}),
      ...(opts.attachments?.length ? { attachments: opts.attachments } : {}),
      ...(opts.mode ? { mode: opts.mode } : {}),
      ...(opts.notes?.length ? { notes: opts.notes } : {}),
      ...(opts.maps?.length ? { maps: opts.maps } : {}),
      ...(opts.vault?.length ? { vault: opts.vault } : {}),
      ...(opts.strand ? { strand: opts.strand } : {}),
      ...(sender === "vtuber" && opts.face ? { face: opts.face } : {}),
    };
    this.history.push(stored);
    if (opts.reveal && sender === "vtuber") this.reveal.start(stored, display);
    this.history = trimThreads(this.history, UNBOUNDED, MAX_STRANDS_CACHED);
    this.persist();
    this.paintThread(sender === "user");
  }

  private failPending(reason: string): void {
    let changed = false;
    for (const msg of this.history) {
      if (msg.sender === "user" && msg.status === "pending") {
        msg.status = "failed";
        msg.reason = reason;
        changed = true;
      }
    }
    if (!changed) return;
    this.hideTyping();
    this.persist();
    this.paintThread();
  }

  // ── « Mika écrit… » ───────────────────────────────────────────────

  private showTyping(thread: string = this.viewThread): void {
    this.typingThread = thread;
    if (this.typingTimer !== null) window.clearTimeout(this.typingTimer);
    this.typingTimer = window.setTimeout(() => this.hideTyping(), TYPING_TIMEOUT_MS);
    this.store.setTyping(true);
    this.paintTyping();
  }

  private hideTyping(): void {
    if (this.typingTimer !== null) window.clearTimeout(this.typingTimer);
    this.typingTimer = null;
    this.typingThread = null;
    this.store.setTyping(false);
    this.paintTyping();
  }

  private paintTyping(): void {
    const row = this.body ? $("[data-typing]", this.body) : null;
    if (!row) return;
    const shown = this.typingThread !== null && this.typingThread === this.viewThread;
    if (row.hidden === !shown) return;
    const scroller = row.closest<HTMLElement>("[data-scroll]");
    row.hidden = !shown;
    if (scroller && this.stick) scroller.scrollTop = scroller.scrollHeight;
  }

  // ── Ses réponses jugées (ADR 0113) ────────────────────────────────

  private judge(id: number, verdict: Verdict | "", note?: string): void {
    const msg = this.history.find((m) => m.id === id && m.sender === "vtuber");
    if (!msg || !this.ws) return;
    const comment = verdict ? (note ?? msg.verdictNote ?? "") : "";
    const before = { verdict: msg.verdict, note: msg.verdictNote };
    this.verdictErrors.delete(id);
    if (!this.ws.sendVerdict(verdictFrame(id, verdict, comment))) {
      this.verdictErrors.set(id, tr("Hors ligne : ton avis n'est pas parti."));
      this.paintThread();
      return;
    }
    if (!this.verdictPending.has(id)) this.verdictPending.set(id, before);
    applyVerdict(this.history, id, verdict, comment);
    this.persist();
    this.paintThread();
  }

  private onVerdictResult(data: VerdictResultMessage): void {
    const id = data.message_id;
    const before = this.verdictPending.get(id);
    this.verdictPending.delete(id);
    const error = verdictError(data.status);
    if (error) {
      if (before) applyVerdict(this.history, id, before.verdict ?? "", before.note ?? "");
      this.verdictErrors.set(id, error);
    } else {
      applyVerdict(this.history, id, data.verdict, data.comment ?? "");
      this.verdictErrors.delete(id);
    }
    this.persist();
    this.paintThread();
  }

  private verdictClick(id: number, clicked: Verdict): void {
    const msg = this.history.find((m) => m.id === id && m.sender === "vtuber");
    if (!msg) return;
    const next = nextVerdict(msg.verdict, clicked);
    this.judge(id, next);
    if (next === "ok") toast(tr("Noté : bonne réponse."), { ico: "thumb-up" });
    if (next !== "ko") return;
    // 👎 : on dit d'ordinaire ce qu'elle aurait dû dire
    const el = openModal({
      title: tr("Ce qu'elle aurait dû dire"),
      size: "narrow",
      body: `<p class="text-2 small" style="margin-bottom:8px">${tr`Ta version reste à côté de la sienne, comme exemple (ADR 0113).`}</p>
        <textarea rows="4" maxlength="${COMMENT_MAX}" data-f="note" placeholder="${tr`Ce qu'elle aurait dû répondre, ou pourquoi (facultatif)`}">${h(msg.verdictNote ?? "")}</textarea>`,
      foot: `<span class="grow"></span><button class="btn" type="button" data-close>${tr`Plus tard`}</button><button class="btn primary" type="button" data-ok>${tr`Enregistrer`}</button>`,
    });
    el.querySelector("[data-ok]")!.addEventListener("click", () => {
      const note = el.querySelector<HTMLTextAreaElement>('[data-f="note"]')!.value;
      closeModal();
      this.judge(id, "ko", note);
    });
  }

  // ── L'écran ───────────────────────────────────────────────────────

  private refreshHead(): void {
    if (this.shell.ctx?.screen === "chat") this.shell.refreshHead();
  }

  /** Le mode choisi, retenu par ce navigateur ; un toast le dit. Ne redessine rien. */
  private setPro(pro: boolean): void {
    this.proPreferred = pro;
    write(() => localStorage, PRO_KEY, pro ? "1" : "0");
    this.strands.ensureStrand();
    if (this.proMode) this.strands.askStrandHistory(this.strands.activeStrand);
    toast(
      this.proMode ? tr("Mode pro : sans son caractère, ses outils en direct, tes fils de travail.") : tr("Retour à la conversation avec Mika."),
      { ico: "terminal" },
    );
  }

  private toggleMode(): void {
    this.setPro(!this.proPreferred);
    this.shell.refresh();
    this.composer.focusInput();
  }

  private paintThread(toBottom = false): void {
    const el = this.body ? $("[data-thread]", this.body) : null;
    if (!el) return;
    const scroller = el.closest<HTMLElement>("[data-scroll]");
    if (toBottom) this.stick = true;
    const thread = this.viewThread;
    const query = this.search ? norm(this.search.trim()) : "";
    el.innerHTML = threadMarkup({
      messages: this.history.filter((m) => threadOf(m) === thread),
      cards: this.work.filter((c) => (c.strand ?? "") === thread),
      operator: this.operator,
      pro: this.proMode,
      shown: (m, total) => this.reveal.shown(m, total),
      split: splitBubbles,
      typing: this.typingThread !== null && this.typingThread === thread,
      openWork: this.openWork,
      verdictErrors: this.verdictErrors,
      older: thread !== "" || !this.moreOlder ? "none" : this.olderTimer !== null ? "loading" : "more",
      now: Date.now(),
      api: API_BASE,
      filter: query ? (m) => norm(m.text).includes(query) : undefined,
      mapCards: (m) => this.mapCards(m),
      vaultNotes: (m) => this.vault.notesLine(vaultOf(m)),
      vaultCards: (m) => this.vault.cardsMarkup(vaultOf(m)),
      found: this.found ?? undefined,
      local: (key) => this.blobs.has(key),
    });
    // les vignettes de vos fichiers : celles déjà lues tout de suite, les autres quand elles paraissent
    this.blobs.fill(el);
    // ses cartes miniatures : les vivantes se relogent, les nouvelles s'observent
    this.minis.attach(el);
    if (scroller && this.stick && !query) scroller.scrollTop = scroller.scrollHeight;
  }

  /** Ses cartes miniatures d'un message : ce qu'on en sait déjà, sinon le texte de sa note en attendant. */
  private mapCards(msg: StoredMessage): string {
    const notes = mapsOf(msg);
    if (!notes.length) return "";
    const owner = typeof msg.id === "number" ? String(msg.id) : `t${msg.ts}`;
    const attribution = attributionText(mapInfo.value);
    return notes.map((n) => miniCard(slotKey(owner, n), this.minis.dataOf(n) ?? pendingMini(n), attribution)).join("");
  }

  /** Le fil défile dans son cadre : on suit le bas tant qu'on y est, même quand une image arrive après coup. */
  private followBottom(): void {
    this.resize?.disconnect();
    const scroller = this.body ? $("[data-scroll]", this.body) : null;
    const thread = this.body ? $("[data-thread]", this.body) : null;
    if (!scroller || !thread) return;
    // Seule la personne décroche du bas, en remontant : un fil qui grandit (une image chargée après coup) ne
    // fait jamais reculer le défilement, et ne la décroche donc pas.
    let last = scroller.scrollTop;
    scroller.addEventListener(
      "scroll",
      () => {
        const top = scroller.scrollTop;
        if (scroller.scrollHeight - top - scroller.clientHeight < 80) this.stick = true;
        else if (top < last - 2) this.stick = false;
        last = top;
      },
      { passive: true },
    );
    this.resize = new ResizeObserver(() => {
      if (this.stick && !this.search) scroller.scrollTop = scroller.scrollHeight;
    });
    this.resize.observe(thread);
    this.resize.observe(scroller);
  }

  private paintMika(snap: MikaSnapshot): void {
    const who = this.body ? $("[data-mika-who]", this.body) : null;
    const body = this.body ? $("[data-mika-body]", this.body) : null;
    if (!who || !body) return;
    const s = snap.state;
    const line = statusLine(s, { link: snap.link, typing: snap.typing });
    who.innerHTML = `<b>${tr`Mika`}</b><span>${h(line.full)}</span>`;
    const sections: string[] = [];
    const facets = facetsOf(s.mood);
    sections.push(
      `<section><h4>${tr`Humeur`}</h4>${
        facets.length ? facets.map(facetHtml).join("") : `<p class="muted">${tr`Elle ne laisse rien paraître pour l'instant.`}</p>`
      }</section>`,
    );
    // sa forme courte, voulue : deux pensées en simples paragraphes (la carte « Ce qu'elle fait » en montre trois)
    if (s.ruminations.length) {
      sections.push(`<section><h4>${tr`Elle repense à…`}</h4>${s.ruminations.slice(0, 2).map((r) => `<p>${h(r.summary)}</p>`).join("")}</section>`);
    }
    if (s.commitments.length) {
      sections.push(`<section><h4>${tr`Ce qu'elle t'a promis`}</h4>${s.commitments.slice(0, 5).map(promiseHtml).join("")}</section>`);
    }
    body.innerHTML = `${sections.join("")}<button class="btn sm ghost cm-more" type="button" data-more-state>${ico("sparkle", "sm")}${tr`Tout ce qu'elle fait`}</button>`;
  }

  private ordinarySkeleton(): string {
    return `<div class="chat-split"><div class="chat-wrap"><div class="chat-col">
        <div class="chat-scroll" data-scroll><div class="chat-thread" data-thread></div></div>
        <div class="chat-dock"><div class="bw-zone" data-browser-stuck hidden></div><div class="ap-zone" data-approvals hidden></div>${composerMarkup({ pro: false, operator: this.operator, auto: this.approvalCards.autoAccept }, MAX_MESSAGE_CHARS, ACCEPTED_TYPES)}</div>
      </div></div>
      <aside class="chat-mika" aria-label="${tr`Mika`}">
        <div class="cm-scene" data-mika-scene></div>
        <div class="cm-who" data-mika-who></div>
        <div class="cm-body" data-mika-body></div>
      </aside></div>`;
  }

  private proSkeleton(): string {
    return `<div class="split pro-split">
        <aside class="pane fils-pane" data-strands-pane></aside>
        <section class="pane chat-pro">
          <div class="pane-head strand-head" data-strand-head></div>
          <div class="chat-scroll" data-scroll><div class="chat-thread wide" data-thread></div></div>
          <div class="chat-dock wide"><div class="bw-zone" data-browser-stuck hidden></div><div class="ap-zone" data-approvals hidden></div>${composerMarkup({ pro: true, operator: this.operator, auto: this.approvalCards.autoAccept }, MAX_MESSAGE_CHARS, ACCEPTED_TYPES)}</div>
        </section></div>`;
  }

  private render(body: HTMLElement): void {
    this.body = body;
    const mode = this.proMode ? "pro" : "ordinary";
    if (this.mounted !== mode || !$("[data-thread]", body)) {
      const draft = this.composer.input()?.value ?? "";
      body.innerHTML = mode === "pro" ? this.proSkeleton() : this.ordinarySkeleton();
      this.mounted = mode;
      const input = this.composer.input();
      if (input && draft) {
        input.value = draft;
        this.composer.resizeInput(input);
      }
      this.approvalCards.paintToggle();
      this.composer.paintAttachments();
      this.strands.paintStrands();
      this.paintMika(this.store.current);
      this.approvalCards.paintApprovals();
      this.browserCards.paint(true);
      this.followBottom();
      this.watchDock();
      this.paintThread(true);
      this.composer.applyDraft();
      this.applyShow();
      this.placeToasts();
      return;
    }
    this.paintThread();
    this.browserCards.paint();
    this.composer.applyDraft();
    this.applyShow();
    this.placeToasts();
  }

  // ── Les toasts, au-dessus du champ (Q15) ──────────────────────────

  /** Le champ et ses cartes changent de hauteur (une ligne de plus, une carte qui arrive), ou l'écran se cache. */
  private watchDock(): void {
    this.dockWatch?.disconnect();
    const dock = this.body ? $(".chat-dock", this.body) : null;
    if (!dock) return;
    this.dockWatch = new ResizeObserver(() => this.placeToasts());
    this.dockWatch.observe(dock);
  }

  /**
   * Sur l'écran Chat, les toasts passent au-dessus du champ et de ses cartes, jamais dessus : on ne les cache pas au
   * moment d'écrire ou de décider. La variable `--toast-bottom`, posée sur `#toasts`, que base.css et app.css lisent ;
   * le chat caché, elle s'en va et les toasts reprennent leur place.
   */
  private placeToasts(): void {
    const toasts = document.getElementById("toasts");
    if (!toasts) return;
    const dock = this.body ? $(".chat-dock", this.body) : null;
    if (!dock || !dock.offsetParent) {
      toasts.style.removeProperty("--toast-bottom");
      return;
    }
    const above = Math.max(0, Math.round(innerHeight - dock.getBoundingClientRect().top)) + TOAST_GAP_PX;
    toasts.style.setProperty("--toast-bottom", `${above}px`);
  }

  // ── Les fichiers du fil (ADR 0312) ────────────────────────────────

  /** Ton rond, tel que la barre du haut le dessine. */
  private meAvatar(): string {
    return `<span class="av xs c0">${h(initials(this.account.displayName || this.account.username))}</span>`;
  }

  /** Un fichier d'une bulle, tel que la visionneuse le montre. */
  private shownFile(msg: StoredMessage, f: BubbleFile, index: number, from: "toi" | "mika"): ViewerFile {
    return {
      key: `${messageKey(msg)}:${from}:${index}`,
      name: f.name,
      sorte: f.sorte,
      mime: f.mime ?? "",
      size: f.size,
      from,
      at: msg.ts,
      src: f.src,
      available: !!f.src,
      reason: f.src ? undefined : f.gone ? f.reason ?? "missing" : NOT_YET,
      message: msg.id,
      index,
    };
  }

  /** Les fichiers du fil montré, dans son ordre (les retirés exceptés) : ce que ← et → parcourent. */
  private threadFiles(): ViewerFile[] {
    const thread = this.viewThread;
    const local = (key: string): boolean => this.blobs.has(key);
    const out: ViewerFile[] = [];
    for (const m of this.history) {
      if (threadOf(m) !== thread) continue;
      const files = m.sender === "user" ? userPieces(m, local) : herFiles(m.files ?? []);
      const from = m.sender === "user" ? "toi" : "mika";
      files.forEach((f, i) => {
        if (!f.gone) out.push(this.shownFile(m, f, i, from));
      });
    }
    return out;
  }

  /** Un fichier d'une bulle, dans la visionneuse ; ← et → mènent aux autres fichiers du fil. */
  private openThreadFile(b: HTMLElement): void {
    const list = this.threadFiles();
    const at = list.findIndex((f) => f.key === `${b.dataset.mk}:${b.dataset.from}:${b.dataset.fi}`);
    if (at < 0) return;
    openViewer(list, at, {
      blobs: this.blobs,
      me: this.meAvatar(),
      resolve: (f) => this.resolvePiece(f),
      goTo: (f) => this.goToFile(f),
    });
  }

  /** « Enregistrer » sous un fichier d'une bulle. */
  private saveThreadFile(b: HTMLElement): void {
    const f = this.threadFiles().find((x) => x.key === `${b.dataset.mk}:${b.dataset.from}:${b.dataset.fi}`);
    if (!f?.src) return;
    this.blobs
      .load(f.src)
      .then((blob) => saveBlob(blob, f.name))
      .catch((err: unknown) => toast(err instanceof Error ? err.message : tr("Le fichier n'a pas pu être lu."), { ico: "alert" }));
  }

  /**
   * Une pièce dont le fil n'a pas l'adresse (envoyée d'un autre appareil, ou avant d'avoir été gardée) : le serveur dit
   * ce qu'il en est (`GET /api/moi/chat/fichiers?message=`), et le fil le retient.
   */
  private async resolvePiece(f: ViewerFile): Promise<ViewerFile | null> {
    if (typeof f.message !== "number" || typeof f.index !== "number" || f.from !== "toi") return null;
    let items;
    try {
      items = await messageFiles(f.message, this.viewThread);
    } catch {
      return null;
    }
    const msg = this.history.find((m) => m.id === f.message && m.sender === "user");
    let changed = false;
    for (const item of items) {
      const a = item.from === "toi" ? msg?.attachments?.[item.index] : undefined;
      if (!msg?.attachments || !a || a.name !== item.name) continue;
      if (item.available && item.url && a.url !== item.url) {
        msg.attachments[item.index] = { ...a, id: item.id, url: item.url, mime: item.mime, size: item.size, available: true };
        changed = true;
      } else if (!item.available && a.available !== false) {
        msg.attachments[item.index] = { ...a, available: false };
        changed = true;
      }
    }
    if (changed) {
      this.persist();
      this.paintThread();
    }
    const item = items.find((i) => i.from === "toi" && i.index === f.index);
    return item ? { ...viewerFile(item), key: f.key } : null;
  }

  /** « Dans la conversation » : le message d'un fichier, au milieu du fil ; pas chargé, on remonte jusqu'à lui. */
  private goToFile(f: ViewerFile): void {
    closeModal();
    if (typeof f.message !== "number") return;
    const shown = this.history.find((m) => m.id === f.message);
    if (shown) {
      this.showMessage(shown);
      return;
    }
    // un fil de travail se relit en entier à son ouverture : ce qui n'y est pas n'est plus là
    if (this.viewThread !== "" || !this.moreOlder) {
      toast(tr("Ce message n'est plus dans la conversation chargée."), { ico: "info" });
      return;
    }
    this.seeking = { id: f.message, pages: 0 };
    if (this.shell.ctx?.screen !== "chat") this.shell.go("#chat");
    if (!this.askOlder()) {
      this.seeking = null;
      return;
    }
    toast(tr("Je remonte la conversation jusqu'à ce message…"), { ico: "history" });
  }

  /** Une page plus ancienne est arrivée : le message cherché y est-il ? Sinon la suivante, jusqu'à une borne. */
  private keepSeeking(): void {
    const s = this.seeking;
    if (!s) return;
    const found = this.history.find((m) => m.id === s.id);
    if (found) {
      this.seeking = null;
      this.showMessage(found);
      return;
    }
    s.pages += 1;
    if (!this.moreOlder || s.pages >= SEEK_MAX_PAGES) {
      this.seeking = null;
      toast(tr("Ce message est trop loin dans la conversation pour être chargé ici."), { ico: "info" });
      return;
    }
    if (!this.askOlder()) this.seeking = null;
  }

  // ── La palette mène à un message (F1-05) ──────────────────────────

  /**
   * Montrer un message chargé, choisi dans la palette : son fil, dans le mode qu'il demande (le fil avec elle est caché
   * en mode pro : on en sort, comme « Demander à Mika » depuis la Carte), la recherche du chat fermée ; au dessin
   * suivant, le message au milieu du fil, surligné un instant (`applyShow`).
   */
  private showMessage(m: StoredMessage): void {
    const thread = threadOf(m);
    const pro = thread !== "";
    if (pro) {
      this.strands.adopt(thread);
      this.strands.markRead(thread);
    }
    if (pro !== this.proMode) this.setPro(pro);
    else if (pro) {
      // déjà en mode pro : un autre fil, comme `selectStrand`, sans prendre la main du champ
      this.strands.askStrandHistory(thread);
      this.strands.paintStrands();
      this.paintTyping();
    }
    this.search = null;
    this.showing = messageKey(m);
    this.shell.go("#chat");
  }

  /** Le message choisi dans la palette : au milieu du fil, surligné `FOUND_MS` ; parti entre-temps, un toast le dit. */
  private applyShow(): void {
    const key = this.showing;
    if (key === null || !this.body) return;
    this.showing = null;
    const el = $(`[data-msg="${CSS.escape(key)}"]`, this.body);
    if (!el) {
      toast(tr("Ce message n'est plus dans la conversation chargée."), { ico: "info" });
      return;
    }
    if (this.foundTimer !== null) window.clearTimeout(this.foundTimer);
    this.found = key;
    el.classList.add("found");
    // le fil ne redescend plus de lui-même : on lit ce message
    this.stick = false;
    el.scrollIntoView({ block: "center" });
    this.foundTimer = window.setTimeout(() => {
      this.foundTimer = null;
      this.found = null;
      this.paintThread();
    }, FOUND_MS);
  }

  /**
   * Ouvrir le chat avec une phrase préremplie : elle ne part pas d'elle-même, on la complète et on l'envoie. La Carte
   * s'en sert (« Demander à Mika », « En parler à Mika »), le Téléphone aussi (« Lui en parler dans le chat », depuis un
   * fil). La phrase s'adresse à Mika, dans le fil avec elle, où elle s'aide de ses outils (la carte, le téléphone) : le
   * mode pro, qui cache ce fil, cède la place s'il était choisi.
   */
  prefill(text: string): void {
    if (this.proMode) this.setPro(false);
    this.composer.setDraft(text);
    this.shell.go("#chat");
  }

  /**
   * Une caresse sur sa tête vient de finir (`seconds` : sa durée) : le serveur la lui fait savoir, dans la conversation
   * avec elle, et elle peut y répondre (ADR 0369). Partie seulement si la connexion est là, jamais remise à plus tard.
   */
  petted(seconds: number): void {
    this.ws?.sendGesture({ type: "gesture", gesture: "pet", seconds });
  }

  private mount(section: HTMLElement): void {
    on(section, "[data-older]", "click", () => this.askOlder());
    on(section, "[data-file-open]", "click", (_e, b) => this.openThreadFile(b));
    on(section, "[data-file-save]", "click", (_e, b) => this.saveThreadFile(b));
    on(section, "[data-head]", "click", (_e, b) => {
      if (b.dataset.head === "fichiers") {
        openFilesPanel({ blobs: this.blobs, me: this.meAvatar(), strand: () => this.viewThread, goTo: (f) => this.goToFile(f) });
      }
      if (b.dataset.head === "chercher") {
        this.search = this.search === null ? "" : null;
        this.shell.refreshHead();
        this.paintThread(true);
        if (this.search !== null) $<HTMLInputElement>("[data-chat-q]", section)?.focus();
      }
    });
    section.addEventListener("input", (e) => {
      const target = e.target as HTMLElement;
      if (target.matches("[data-chat-q]")) {
        this.search = (target as HTMLInputElement).value;
        this.paintThread();
      }
    });
    on(section, "[data-cmp]", "click", (_e, b) => {
      switch (b.dataset.cmp) {
        case "pro":
          this.toggleMode();
          break;
        case "accord":
          this.approvalCards.toggleAuto();
          break;
        case "envoyer":
          this.composer.send();
          break;
        case "emoji":
          this.composer.emojis(b);
          break;
        case "commandes":
          this.strands.commandsMenu(b);
          break;
        case "joindre":
          $<HTMLInputElement>("[data-file]", section)?.click();
          break;
      }
    });
    this.composer.mount(section);
    section.addEventListener("input", (e) => {
      if ((e.target as HTMLElement).matches("[data-chat-input]")) this.store.cue({ kind: "listen" });
    });
    this.approvalCards.mount(section);
    this.browserCards.mount(section);
    this.vault.mount(section);
    this.strands.mount(section);
    // les dépliants restent comme on les a laissés d'un rendu à l'autre (`toggle` ne remonte pas : on le capte)
    section.addEventListener(
      "toggle",
      (e) => {
        const d = e.target as HTMLDetailsElement;
        if (d.dataset.work) {
          if (d.open) this.openWork.add(d.dataset.work);
          else this.openWork.delete(d.dataset.work);
        }
      },
      true,
    );
    on(section, "[data-verdict]", "click", (_e, b) => {
      this.verdictClick(Number(b.dataset.mid), b.dataset.verdict === "ko" ? "ko" : "ok");
    });
    on(section, "[data-more-state]", "click", (e) => {
      e.stopPropagation();
      this.shell.openStateCard();
    });
    section.addEventListener("keydown", (e) => {
      const target = e.target as HTMLElement;
      if (!target.matches("[data-chat-input]")) return;
      const input = target as HTMLTextAreaElement;
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        this.composer.send();
        return;
      }
      if (!this.proMode) return;
      // en mode pro, Tab complète la commande commencée (« /ren » → « /renommer »)
      if (e.key === "Tab") {
        const [first] = suggestCommands(input.value);
        if (first) {
          e.preventDefault();
          this.strands.complete(first.words[0]);
        }
      }
      if (e.key === "/" && !input.value) window.setTimeout(() => this.strands.commandsMenu(), 0);
    });
  }

  private subtitle(): string {
    if (this.proMode) {
      const n = this.strands.allStrands.filter((s) => !s.archived).length;
      return tr`mode pro · ${n} fil${many(n) ? "s" : ""}`;
    }
    if (this.link === "connected") return tr("Mika · en ligne");
    if (this.link === "unauthorized") return tr("Mika · session expirée");
    return this.link === "offline" ? tr("Mika · hors ligne") : tr("Mika · connexion…");
  }

  private actions(): string {
    const search =
      this.search !== null
        ? `<label class="search chat-search">${ico("search", "sm")}<input type="search" data-chat-q placeholder="${tr`Chercher dans la conversation…`}" value="${h(this.search)}" aria-label="${tr`Chercher dans la conversation`}"></label>`
        : "";
    return `${search}<button class="btn icon ghost" type="button" data-head="chercher" title="${this.search !== null ? tr("Fermer la recherche") : tr("Chercher dans la conversation")}"${this.search !== null ? ' aria-pressed="true"' : ""}>${ico(this.search !== null ? "x" : "search")}</button>
      <button class="btn ghost sm" type="button" data-head="fichiers" title="${tr`Les fichiers échangés`}">${ico("clip", "sm")}<span class="lbl">${tr`Fichiers`}</span></button>`;
  }

  /** Un message chargé, dans la palette : son début en titre, tout son texte où chercher ; le choisir y mène. */
  private messageEntry(m: StoredMessage, group: string, where: string, now: number): PaletteEntry {
    const text = m.text.replace(/\s+/g, " ").trim();
    const title = text.length > PALETTE_TITLE_CHARS ? `${text.slice(0, PALETTE_TITLE_CHARS - 1).trimEnd()}…` : text;
    return {
      group,
      title,
      sub: [m.sender === "user" ? tr("Toi") : tr("Mika"), where, dayAndClock(m.ts, now)].filter(Boolean).join(" · "),
      text,
      icon: "chat",
      action: () => this.showMessage(m),
    };
  }

  /**
   * Ce que la palette cherche ici : tous les messages chargés, en entier (sans rien de tapé, elle montre les six plus
   * récents de la conversation) ; pour une opératrice, ses fils de travail, puis leurs messages.
   */
  private searchEntries(): PaletteEntry[] {
    const now = Date.now();
    const loaded = this.history.filter((m) => !m.inner && m.text.trim());
    const out: PaletteEntry[] = loaded
      .filter((m) => threadOf(m) === "")
      .reverse()
      .map((m) => this.messageEntry(m, tr("Conversation"), "", now));
    if (this.operator) {
      for (const s of this.strands.allStrands) {
        out.push({
          group: tr("Fils de travail"),
          title: strandLabel(s),
          sub: s.description,
          icon: "terminal",
          action: () => {
            this.strands.adopt(s.id);
            if (!this.proMode) this.toggleMode();
            else this.strands.selectStrand(s.id);
            this.shell.go("#chat");
          },
        });
      }
      const inStrands = loaded.filter((m) => threadOf(m) !== "").sort((a, b) => b.ts - a.ts);
      for (const m of inStrands) {
        out.push(this.messageEntry(m, tr("Fils de travail"), quoted(strandLabel(this.strands.strandInfo(threadOf(m)))), now));
      }
    }
    return out;
  }

  /** Ouvrir un fil de travail en mode pro (« Ouvrir dans le Chat », depuis le terminal d'une machine, ADR 0343). */
  openStrand(id: string): void {
    if (!this.operator) return;
    // ses messages ont pu partir du terminal, sur cette même connexion : il se relit
    this.strands.stale(id);
    this.strands.adopt(id);
    if (!this.proMode) this.toggleMode();
    else this.strands.selectStrand(id);
    this.shell.go("#chat");
  }

  /** L'écran, pour le cadre. */
  screen(): ScreenDef {
    return {
      id: "chat",
      title: tr("Chat"),
      icon: "chat",
      subtitle: () => this.subtitle(),
      actions: () => this.actions(),
      mount: (section) => this.mount(section),
      render: (body: HTMLElement, _ctx: ScreenContext) => this.render(body),
      search: () => this.searchEntries(),
    };
  }
}
