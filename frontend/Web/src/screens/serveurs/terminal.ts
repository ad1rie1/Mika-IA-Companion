/**
 * Le terminal (`#serveurs/terminal/<machine>[/<k>]`, ADR 0333) : une session SSH par onglet, chacune sur son propre
 * WebSocket (`protocole-moi/serveurs/terminal.md`). La forme est celle de la maquette (`serveurs-terminal.js`) : les
 * onglets, l'en-tête (la machine, le compte, la route, Injecter, la présence de Mika, le plein écran), l'écran — un
 * vrai xterm.js, chargé à part (`xterm.ts`) —, la barre d'état, et le panneau « Mika » qui se replie.
 *
 * Les onglets vivent tant que la page vit : changer d'écran ne ferme rien, l'écran xterm de chaque onglet est gardé et
 * remis en place. Le serveur s'authentifie seul ; Injecter lui fait taper une entrée du coffre — la valeur ne passe
 * jamais par ce navigateur. Les frappes partent telles quelles et ne sont jamais gardées.
 *
 * Écarts à la maquette, voulus par les ADR : une commande sensible n'a jamais « Accorder 30 min » (les choix de la
 * demande le disent) ; seul le propriétaire de la machine décide d'une demande de Mika.
 *
 * Pour une opératrice, le panneau « Mika » est le fil de travail de la machine (ADR 0343, `strandPanel.ts`, dessiné par
 * `strandView.ts`) : elle y parle en mode pro, lit ton écran et tape dans ton shell. Ici, ce que le terminal en montre :
 * la ligne qu'elle tape marquée « Mika » (`typing`), « Mika a lu ton écran » (`read`), « Demander à Mika » sur une
 * sélection, Injecter quand ton shell demande un mot de passe pendant sa commande. Les autres gardent le panneau d'avant.
 */
import { labelled, tr } from "../../lang/tr";
import {
  decideAccord,
  terminalFrame,
  terminalUrl,
  type Accord,
  type AccordDecision,
  type HostKey,
  type InjectEntry,
  type MachineDetail,
  type PanelLine,
  type ServerLevel,
  type TerminalIn,
  type TerminalMika,
  type TerminalOut,
} from "../../api/servers";
import { mikaAvatar } from "../../mika/face";
import { $, h, on } from "../../shell/dom";
import { closeMenu, closeModal, openMenu, openModal, toast, type MenuItem } from "../../shell/float";
import { ico } from "../../shell/icons";
import { confirmModal, copyText, remaining, toastFailure } from "../../shared/kit";
import { parseCommand, STRAND_DESCRIPTION_MAX, STRAND_TITLE_MAX, type StrandCommand } from "../../ui/strands";
import { MAX_MESSAGE_CHARS } from "../chat/composer";
import { sshTypeWords } from "../coffre/view";
import { commandAbove, passwordPrompt, quoteOf, readAtOf, readyStrand, typingOf, type PasswordPrompt, type Quote, type Typing } from "./strand";
import type { MachineThread, StrandPanel, ThreadChange } from "./strandPanel";
import * as chatView from "./strandView";
import type { Screen } from "./xterm";
import { accordCommand, accordVerb, connects, durationWords, hhmm, levelOf, machineHash, sysLine, terminalHash } from "./words";

type HostKeyFrame = Extract<TerminalIn, { type: "host_key" }>;
type ReadyFrame = Extract<TerminalIn, { type: "ready" }>;
type ClosedFrame = Extract<TerminalIn, { type: "closed" }>;

/** Ce que le terminal demande à l'écran : la fiche d'une machine, la connexion sûre, le direct. */
export interface TerminalHost {
  go(hash: string): void;
  /** La fiche d'une machine (lue une fois, gardée). */
  machine(id: number): Promise<MachineDetail | null>;
  /** Faux : http hors du réseau local, le serveur refusera le terminal. `null` : pas encore su. */
  secure(): Promise<boolean>;
  /** La garde des écrans et des commandes, en jours (Paramètres › Serveurs), si elle est lue. */
  keep(): { sessions: number; screens: number } | null;
  /** Les machines où l'on peut ouvrir un terminal (le menu « Nouveau terminal »). */
  connectable(): Array<{ id: number; name: string; key: string; pending: boolean }>;
  /** Une session s'est ouverte ou fermée, une demande a été décidée : relire ce qui en dépend. */
  touched(): void;
  /** Le fil de chaque machine (ADR 0343), pour une opératrice ; `null` : le panneau d'avant. */
  readonly chat: StrandPanel | null;
  /** « Ouvrir dans le Chat » : le Chat en mode pro sur ce fil. */
  openStrand(id: string): void;
}

/** L'étiquette « ✦ Mika » posée au bout de la ligne qu'elle tape : sa largeur, en cellules. */
const TAG_CELLS = 7;
/** Le fond de sa ligne : le rose de la maquette fondu dans le fond du terminal (une décoration ne prend que `#RRGGBB`). */
const HER_LINE_BG = "#1f1921";

let SCREEN_MODULE: Promise<typeof import("./xterm")> | null = null;

function loadXterm(): Promise<typeof import("./xterm")> {
  SCREEN_MODULE ??= import("./xterm");
  return SCREEN_MODULE;
}

/** Une ligne grise de l'écran (pas de la machine : du bastion). */
class Tab {
  readonly id: number;
  ws: WebSocket | null = null;
  phase: "attente" | "cle" | "ouverte" | "fermee" | "echec" = "attente";
  hostKey: HostKeyFrame | null = null;
  ready: ReadyFrame | null = null;
  readyAt = 0;
  closed: ClosedFrame | null = null;
  failure: string | null = null;
  entries: InjectEntry[] | null = null;
  menuFor: HTMLElement | null = null;
  readonly panel = new Map<number, PanelLine & { seen: number }>();
  accords: Accord[] = [];
  deciding = new Set<number>();
  mika: TerminalMika | null = null;
  /** Sa commande dans ton shell (`typing`), l'invite d'un mot de passe pendant qu'elle la tape, sa dernière lecture. */
  typing: Typing | null = null;
  password: PasswordPrompt | null = null;
  readAt = 0;
  /** Le compte de la session est réservé aux personnes ; ceux de la machine qui le sont. */
  peopleOnly = false;
  peopleAccounts = new Set<number>();
  /** Le serveur ne connaît pas le chat du terminal, ou le lien du fil a été refusé : le panneau d'avant. */
  chatOff = false;
  /** Le champ du fil de cet onglet : la citation de son écran, ce qui est tapé (un message porte son terminal). */
  quote: Quote | null = null;
  draft = "";
  /** Injecter depuis la carte du mot de passe : `sent` parti, `done` tapé sans Entrée (jusqu'à la sortie suivante). */
  injecting: "" | "sent" | "done" = "";
  /** La dernière commande dont la ligne est marquée « Mika ». */
  private marked = 0;
  /** « Demander à Mika », posé sur l'écran quand du texte y est sélectionné. */
  readonly ask: HTMLButtonElement;
  pointerY = 0;
  /** Ce que la fiche de la machine en disait à l'ouverture : son adresse, le niveau de Mika (avant `ready`). */
  address = "";
  levelHint: ServerLevel | "" = "";
  screen: Screen | null = null;
  loading = false;
  readonly host: HTMLDivElement;
  private observer: ResizeObserver | null = null;

  constructor(
    id: number,
    readonly machine: number,
    public name: string,
    public key: string,
    public account: number,
    public user: string,
    private readonly owner: Terminals,
  ) {
    this.id = id;
    this.host = document.createElement("div");
    this.host.className = "sv-screen sv-xterm";
    this.ask = document.createElement("button");
    this.ask.type = "button";
    this.ask.className = "svc-ask";
    this.ask.hidden = true;
    this.ask.innerHTML = tr`${mikaAvatar("xs", "on")}Demander à Mika`;
    // la sélection reste : le bouton ne prend pas le focus de l'écran
    this.ask.addEventListener("mousedown", (e) => e.preventDefault());
    this.ask.addEventListener("click", () => this.owner.quote(this));
    this.host.append(this.ask);
    this.host.addEventListener("mousemove", (e) => {
      this.pointerY = e.clientY - this.host.getBoundingClientRect().top;
    }, { capture: true, passive: true });
  }

  /** L'écran xterm : chargé à la première fois que l'onglet paraît, puis la connexion. */
  async attach(): Promise<void> {
    if (this.screen) {
      this.fit();
      return;
    }
    if (this.loading) return;
    this.loading = true;
    try {
      const mod = await loadXterm();
      this.screen = mod.makeScreen();
      this.screen.term.open(this.host);
      this.screen.term.onData((data) => this.send({ type: "input", data }));
      this.screen.term.onResize(({ cols, rows }) => this.send({ type: "resize", cols, rows }));
      this.screen.term.onSelectionChange(() => this.owner.selectionChanged(this));
      this.observer = new ResizeObserver(() => this.fit());
      this.observer.observe(this.host);
      this.fit();
      this.connect();
    } catch (err) {
      this.phase = "echec";
      this.failure = tr("Le terminal n'a pas pu se charger : recharge la page.");
      toastFailure(err);
      this.owner.paint();
    } finally {
      this.loading = false;
    }
  }

  fit(): void {
    if (!this.screen || !this.host.isConnected || this.host.clientWidth < 40 || this.host.clientHeight < 40) return;
    try {
      this.screen.fit.fit();
    } catch {
      // un écran pas encore mesurable : la prochaine taille le refera
    }
  }

  private connect(): void {
    const term = this.screen?.term;
    if (!term) return;
    term.write(sysLine(tr`Connexion à ${this.name}…`));
    let ws: WebSocket;
    try {
      ws = new WebSocket(terminalUrl());
    } catch {
      this.fail(tr("Le navigateur n'a pas pu joindre le serveur de Mika."));
      return;
    }
    this.ws = ws;
    ws.onopen = () => {
      this.send({ type: "open", machine: this.machine, ...(this.account ? { account: this.account } : {}), cols: term.cols, rows: term.rows });
    };
    ws.onmessage = (e) => {
      const frame = terminalFrame(e.data);
      if (frame) this.frame(frame);
    };
    ws.onclose = (e) => void this.gone(e.code);
  }

  send(frame: TerminalOut): void {
    if (frame.type === "input" && this.phase !== "ouverte") return;
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(frame));
  }

  private frame(f: TerminalIn): void {
    const term = this.screen?.term;
    switch (f.type) {
      case "output":
        // injecté puis Entrée : la sortie qui suit rend la carte du mot de passe à ce que montre l'écran
        if (this.injecting === "done") {
          this.injecting = "";
          this.owner.paintPanel(this);
        }
        // pendant qu'elle tape, la ligne du curseur peut devenir l'invite d'un mot de passe
        if (term && this.typing?.state === "typing") term.write(f.data, () => this.spotPassword());
        else term?.write(f.data);
        return;
      case "host_key":
        this.phase = "cle";
        this.hostKey = f;
        term?.write(sysLine(f.state === "changee"
          ? tr("La clé d'hôte de cette machine a changé depuis celle que tu avais confirmée.")
          : tr("La clé d'hôte de cette machine est inconnue du serveur : c'est la première connexion."), f.state === "changee" ? "bad" : "sys"));
        term?.write(`${f.algorithm} key fingerprint is \x1b[33m${f.fingerprint}\x1b[0m.\r\n`);
        term?.write(sysLine(f.can_confirm ? tr("En attente de ta confirmation…") : tr`Seul·e ${f.owner.name}, son propriétaire, peut la confirmer.`));
        this.owner.paint();
        return;
      case "ready":
        this.phase = "ouverte";
        this.ready = f;
        this.readyAt = Date.now();
        this.mika = f.mika;
        this.account = f.account.id;
        this.user = f.account.user;
        this.peopleOnly = this.peopleAccounts.has(f.account.id);
        term?.write(sysLine(tr`Connecté ${f.via ? tr`par rebond via ${f.via.name}` : tr("par le serveur")} · clé d'hôte vérifiée · compte ${f.account.user}`));
        this.send({ type: "entries" });
        this.fit();
        this.owner.opened(this, readyStrand(f));
        this.owner.paint();
        this.owner.host.touched();
        if (this.owner.isActive(this) && !this.owner.composing()) term?.focus();
        return;
      case "entries":
        this.entries = f.items;
        if (this.menuFor?.isConnected) this.owner.injectMenu(this, this.menuFor);
        this.menuFor = null;
        // la carte du mot de passe nomme l'entrée qu'elle injecterait
        if (this.password) this.owner.paintPanel(this);
        return;
      case "injected":
        // la valeur est tapée sans Entrée : la carte le dit, et n'offre plus d'injecter une seconde fois
        if (this.injecting === "sent" || (this.password && this.typing?.state === "typing")) {
          this.injecting = "done";
          this.owner.paintPanel(this);
        }
        toast(this.owner.chatOn(this)
          ? tr`Injecté : « ${f.name} » · ni ton navigateur, ni l'enregistrement, ni Mika n'ont la valeur`
          : tr`Injecté : « ${f.name} » · l'enregistrement note le nom, jamais la valeur`, { ico: "key", duration: 3600 });
        return;
      case "panel": {
        const before = this.panel.get(f.line.command);
        this.panel.set(f.line.command, { ...f.line, seen: before?.seen ?? Date.now() });
        this.owner.paintPanel(this);
        return;
      }
      case "accords":
        this.accords = f.items;
        for (const id of [...this.deciding]) if (!f.items.some((a) => a.id === id)) this.deciding.delete(id);
        this.owner.paintPanel(this);
        return;
      case "mika":
        this.mika = { level: f.level, level_label: f.level_label, cut: f.cut, ...(typeof f.trust === "boolean" ? { trust: f.trust } : {}) };
        // coupée : ce qu'elle attendait de taper est retiré
        if (f.cut) {
          this.typing = null;
          this.password = null;
          this.injecting = "";
        }
        this.owner.paintPanel(this);
        return;
      case "typing": {
        const typing = typingOf(f);
        if (typing) this.onTyping(typing);
        return;
      }
      case "read": {
        const at = readAtOf(f);
        if (at === null) return;
        this.readAt = at;
        this.owner.paintStatus(this);
        return;
      }
      case "error":
        if (this.injecting === "sent") {
          this.injecting = "";
          this.owner.paintPanel(this);
        }
        if (this.phase === "ouverte") toast(f.message, { ico: "alert", duration: 4200 });
        else this.fail(f.message, f.code);
        return;
      case "closed":
        this.phase = "fermee";
        this.closed = f;
        this.typing = null;
        this.password = null;
        term?.write(`\r\n${sysLine(tr`Session fermée : ${f.reason}${f.by ? tr` (par ${f.by.name})` : ""}${f.exit_status !== null ? tr` · code ${f.exit_status}` : ""}`)}`);
        this.owner.paint();
        this.owner.host.touched();
        return;
    }
  }

  private fail(message: string, code = ""): void {
    this.phase = "echec";
    this.failure = message;
    this.screen?.term.write(sysLine(message, "bad"));
    if (code === "cle_changee" || code === "cle_inconnue") this.owner.host.touched();
    this.owner.paint();
  }

  /** La connexion est tombée : avant `ready`, dire pourquoi (le serveur a refusé avant d'accepter : 403 → 1006). */
  private async gone(code: number): Promise<void> {
    this.ws = null;
    if (this.phase === "fermee" || this.phase === "echec") return;
    if (this.phase === "ouverte") {
      this.phase = "fermee";
      this.typing = null;
      this.password = null;
      this.screen?.term.write(`\r\n${sysLine(tr("La connexion au serveur est tombée : la session s'est fermée."), "warn")}`);
      this.owner.paint();
      this.owner.host.touched();
      return;
    }
    if (code === 4401) {
      this.fail(tr("Ta session a expiré : reconnecte-toi."));
      return;
    }
    if (code === 1008) {
      this.fail(tr("Le serveur a refusé ce navigateur (son origine) : ouvre le client web par son adresse habituelle."));
      return;
    }
    const secure = await this.owner.host.secure();
    if (code === 4403 || !secure) {
      this.fail(tr("Le terminal est refusé sur cette connexion : le serveur ne l'ouvre qu'en https, ou depuis le réseau local (insecure_transport)."));
      return;
    }
    this.fail(tr`Le serveur n'a pas ouvert le terminal${code && code !== 1006 ? tr` (code ${code})` : ""}.`);
  }

  /** Fermer : la session (si elle est ouverte), la connexion, l'écran. */
  dispose(): void {
    if (this.ws) {
      if (this.phase === "ouverte") this.send({ type: "close" });
      const ws = this.ws;
      window.setTimeout(() => ws.close(), this.phase === "ouverte" ? 1500 : 0);
    }
    this.observer?.disconnect();
    this.screen?.term.dispose();
    this.screen = null;
    this.host.remove();
  }

  /** Elle passe par cette session (son rebond, ou sa commande dans ton shell), et n'en est pas coupée. */
  herActive(): boolean {
    return !this.mika?.cut && (this.panel.size > 0 || this.accords.length > 0 || this.typing !== null);
  }

  // ── Sa commande dans ton shell (ADR 0343) ──────────────────────────

  private onTyping(typing: Typing): void {
    this.typing = typing.state === "done" || typing.state === "cancelled" ? null : typing;
    if (typing.state !== "typing") {
      this.password = null;
      this.injecting = "";
    } else this.markHer(typing);
    this.owner.paintPanel(this);
  }

  /**
   * La ligne qu'elle tape : un fond et une barre roses, et l'étiquette « ✦ Mika » au bout de sa commande (des
   * décorations xterm, posées sur la ligne du curseur une fois l'écran à jour). Une fois par commande.
   */
  private markHer(typing: Typing): void {
    const term = this.screen?.term;
    if (!term || (typing.proposal && typing.proposal === this.marked)) return;
    this.marked = typing.proposal;
    term.write("", () => {
      const buf = term.buffer.active;
      if (buf.type !== "normal") return;
      try {
        const marker = term.registerMarker(0);
        const line = term.registerDecoration({ marker, x: 0, width: term.cols, backgroundColor: HER_LINE_BG, layer: "bottom" });
        line?.onRender((el) => el.classList.add("svc-xt-line"));
        const x = Math.max(0, Math.min(buf.cursorX + [...typing.command].length + 2, term.cols - TAG_CELLS));
        const tag = term.registerDecoration({ marker, x, width: TAG_CELLS });
        tag?.onRender((el) => {
          el.classList.add("svc-xt-tag");
          if (!el.childElementCount) el.innerHTML = `${ico("sparkle", "xs")}<span>${tr`Mika`}</span>`;
        });
      } catch {
        // un écran sans l'API des décorations : sa ligne reste sans marque, le reste suit
      }
    });
  }

  /** Pendant sa commande : la ligne du curseur est-elle l'invite d'un mot de passe (`[sudo] password for deploy:`) ? */
  private spotPassword(): void {
    const term = this.screen?.term;
    if (!term || this.typing?.state !== "typing") return;
    const buf = term.buffer.active;
    const prompt = passwordPrompt(buf.getLine(buf.baseY + buf.cursorY)?.translateToString(true) ?? "");
    if (JSON.stringify(prompt) === JSON.stringify(this.password)) return;
    this.password = prompt;
    if (prompt && !this.entries) this.send({ type: "entries" });
    this.owner.paintPanel(this);
  }

  /** Le texte sélectionné à l'écran, et la commande au-dessus (pour la citation). */
  selection(): { text: string; above: string } | null {
    const term = this.screen?.term;
    if (!term?.hasSelection()) return null;
    const text = term.getSelection();
    const pos = term.getSelectionPosition();
    const lines: string[] = [];
    if (pos) {
      const buf = term.buffer.active;
      const from = Math.min(pos.start.y, pos.end.y);
      const to = Math.max(pos.start.y, pos.end.y);
      for (let y = Math.max(0, from - 40); y <= to; y++) lines.push(buf.getLine(y)?.translateToString(true) ?? "");
    }
    return { text, above: commandAbove(lines) };
  }

  hasFocus(): boolean {
    return !!document.activeElement && this.host.contains(document.activeElement);
  }
}

/** Les onglets du terminal, leur dessin et leurs gestes. */
export class Terminals {
  private readonly tabs: Tab[] = [];
  private seq = 0;
  private body: HTMLElement | null = null;
  private activeId = 0;
  panelOpen = true;
  full = false;
  /** L'onglet dont le panneau s'est dessiné en dernier (son défilement se garde d'un dessin à l'autre). */
  private scrolled = 0;
  /** Le fil a changé pendant qu'une sélection y était posée : il se redessine quand elle s'en va. */
  private heldThread = false;

  constructor(readonly host: TerminalHost) {
    document.addEventListener("selectionchange", () => {
      if (!this.heldThread) return;
      const t = this.active();
      const list = this.body ? $<HTMLElement>(".sv-mpanel.svc [data-svc-thread]", this.body) : null;
      if (list && this.selectingIn(list)) return;
      this.heldThread = false;
      if (t && list) this.paintChat(t, "thread");
    });
    addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.full && this.body?.isConnected) {
        this.setFull(false);
      }
    });
    addEventListener("beforeunload", () => {
      for (const t of this.tabs) t.send({ type: "close" });
    });
  }

  count(): number {
    return this.tabs.filter((t) => t.phase === "ouverte" || t.phase === "attente" || t.phase === "cle").length;
  }

  isActive(tab: Tab): boolean {
    return tab.id === this.activeId && !!this.body?.isConnected;
  }

  private nth(tab: Tab): number {
    return this.tabs.filter((t) => t.machine === tab.machine).indexOf(tab) + 1;
  }

  private hashOf(tab: Tab): string {
    return terminalHash(tab.machine, this.nth(tab));
  }

  /** « Se connecter » : l'onglet de cette machine s'il y en a un, sinon un neuf. */
  async connect(machine: number, opts: { fresh?: boolean; account?: number } = {}): Promise<void> {
    if (!opts.fresh) {
      const there = this.tabs.find((t) => t.machine === machine && t.phase !== "fermee" && t.phase !== "echec");
      if (there) {
        this.host.go(this.hashOf(there));
        return;
      }
    }
    const tab = await this.create(machine, opts.account ?? 0);
    if (tab) this.host.go(this.hashOf(tab));
  }

  private async create(machine: number, account: number): Promise<Tab | null> {
    if (!(await this.host.secure())) {
      toast(tr("Le terminal est refusé sur cette connexion : le serveur ne l'ouvre qu'en https, ou depuis le réseau local."), { ico: "lock", duration: 5200 });
      return null;
    }
    const m = await this.host.machine(machine);
    if (!m) {
      toast(tr("Cette machine n'est plus à toi ni partagée avec toi."), { ico: "alert" });
      return null;
    }
    if (!m.can.connect) {
      toast(tr("Tu ne peux pas t'y connecter."), { ico: "alert" });
      return null;
    }
    const usable = m.accounts.filter((a) => a.usable);
    const chosen = usable.find((a) => a.id === account) ?? usable[0];
    const tab = new Tab(++this.seq, m.id, m.name, m.key, chosen?.id ?? 0, chosen?.user ?? "", this);
    tab.address = `${m.host}:${m.port}`;
    tab.levelHint = m.level;
    tab.peopleAccounts = new Set(m.accounts.filter((a) => a.people_only).map((a) => a.id));
    tab.peopleOnly = !!chosen?.people_only;
    this.tabs.push(tab);
    return tab;
  }

  /** L'onglet que la route nomme ; une machine sans onglet en ouvre un (comme la maquette). */
  render(body: HTMLElement, machine: number | null, nth: number): void {
    this.body = body;
    if (machine !== null) {
      const mine = this.tabs.filter((t) => t.machine === machine);
      const tab = mine[nth - 1] ?? mine[0];
      if (!tab) {
        body.innerHTML = `<div class="sv-term"><div class="empty sv-term-wait">${ico("terminal")}<b>${tr`Connexion…`}</b></div></div>`;
        void this.create(machine, 0).then((t) => {
          if (t) this.host.go(this.hashOf(t));
          else this.host.go(terminalHash());
        });
        return;
      }
      if (nth > mine.length) {
        this.host.go(this.hashOf(tab));
        return;
      }
      this.activeId = tab.id;
    } else if (!this.tabs.some((t) => t.id === this.activeId)) {
      this.activeId = this.tabs[0]?.id ?? 0;
    }
    this.paint();
  }

  private active(): Tab | null {
    return this.tabs.find((t) => t.id === this.activeId) ?? null;
  }

  // ── Le dessin ──────────────────────────────────────────────────────

  paint(): void {
    const body = this.body;
    if (!body?.isConnected) return;
    document.body.classList.toggle("sv-plein", this.full && this.tabs.length > 0);
    const tab = this.active();
    if (!tab) {
      body.innerHTML = `<div class="empty">${ico("terminal")}<b>${tr`Aucun terminal ouvert`}</b><p>${tr`Ouvre une machine et « Se connecter » : le serveur de Mika s'y connecte pour toi, tu n'as aucun mot de passe à taper.`}</p><a class="btn primary" href="${machineHash()}">${tr`Les machines`}</a></div>`;
      return;
    }
    const focus = tab.hasFocus();
    // on écrit à Mika : le champ garde le focus d'un dessin à l'autre, l'écran ne le prend pas
    const composing = this.composing();
    const scroll = this.holdScroll(tab);
    body.innerHTML = `<div class="sv-term">${this.tabsMarkup(tab)}${this.headMarkup(tab)}
      <div class="sv-tbody${this.panelOpen ? "" : " replie"}${this.chatOn(tab) ? " svc-on" : ""}"><div class="sv-tmain">${this.bannerMarkup(tab)}<div class="sv-xterm-slot" data-sv-xterm></div>${this.statusMarkup(tab)}</div>${this.panelMarkup(tab)}</div></div>`;
    const slot = $<HTMLElement>("[data-sv-xterm]", body);
    slot?.replaceWith(tab.host);
    this.fillComposer(tab, composing);
    scroll();
    void tab.attach().then(() => {
      if (composing || this.composing()) return;
      if (focus || (tab.phase === "ouverte" && !document.querySelector(".modal-scrim"))) tab.screen?.term.focus();
    });
  }

  /** Le champ du fil a-t-il le focus ? */
  composing(): boolean {
    const el = document.activeElement;
    return el instanceof HTMLTextAreaElement && el.matches("[data-svc-input]");
  }

  /** Le champ du fil : ce qui y était tapé, et le focus s'il l'avait. */
  private fillComposer(t: Tab, focus: boolean): void {
    const input = this.body ? $<HTMLTextAreaElement>("[data-svc-input]", this.body) : null;
    if (!input || !this.threadOf(t)) return;
    if (input.value !== t.draft) input.value = t.draft;
    this.resizeInput(input);
    if (focus && !input.disabled) {
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
    }
  }

  private resizeInput(input: HTMLTextAreaElement): void {
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 160)}px`;
  }

  /**
   * Le défilement du panneau d'un dessin à l'autre : en bas s'il y était (ou si le panneau était celui d'un autre
   * onglet), sinon là où on lisait. Rend de quoi le remettre, une fois le panneau redessiné.
   */
  private holdScroll(tab: Tab): () => void {
    const before = this.body ? $<HTMLElement>("[data-sv-mp-scroll]", this.body) : null;
    const top = before?.scrollTop ?? 0;
    const atBottom = !before || this.scrolled !== tab.id || before.scrollHeight - before.scrollTop - before.clientHeight < 48;
    return () => {
      this.scrolled = tab.id;
      const scroll = this.body ? $<HTMLElement>("[data-sv-mp-scroll]", this.body) : null;
      if (scroll) scroll.scrollTop = atBottom ? scroll.scrollHeight : top;
    };
  }

  /** Une sélection est-elle posée dans ce fil (pour copier sa réponse) ? Il ne se redessine pas dessous. */
  private selectingIn(list: HTMLElement): boolean {
    const sel = document.getSelection();
    return !!sel && !sel.isCollapsed && sel.rangeCount > 0 && list.contains(sel.getRangeAt(0).commonAncestorContainer);
  }

  // ── Le chat du terminal (ADR 0343) ─────────────────────────────────

  /** Cet onglet montre-t-il le fil de la machine (une opératrice, un serveur qui le connaît, pas Invisible) ? */
  chatOn(t: Tab): boolean {
    return !!this.host.chat && !t.chatOff && (t.mika?.level ?? t.levelHint) !== "invisible";
  }

  private threadOf(t: Tab): MachineThread | null {
    return this.chatOn(t) ? this.host.chat?.of(t.machine, t.name, t.key) ?? null : null;
  }

  /** `ready` : le fil de la machine (celui du serveur, sinon un neuf, lié), ou le panneau d'avant. */
  opened(t: Tab, strand: string | null): void {
    const chat = this.host.chat;
    if (!chat) return;
    // un serveur d'avant le chat du terminal ne dit pas `strand`
    t.chatOff = strand === null;
    if (strand === null || !this.chatOn(t)) return;
    const thread = chat.of(t.machine, t.name, t.key);
    void chat.attach(thread, strand).then((linked) => {
      // refusé pour de bon (Invisible pour elle, pas opératrice) : le panneau d'avant ; une panne se dit, et se refait à l'envoi
      if (linked.refused) this.refuse(t.machine);
      else {
        if (linked.problem) toast(linked.problem, { ico: "alert", duration: 4200 });
        const shown = this.active();
        if (shown?.machine === t.machine) this.paintPanel(shown);
      }
    });
  }

  /** Le fil d'une machine a changé (une réponse, une carte « Son travail », « Mika écrit… ») : le repeindre s'il se montre. */
  threadChanged(machine: number, what: ThreadChange): void {
    const t = this.active();
    if (!t || t.machine !== machine || !this.isActive(t) || !this.chatOn(t)) return;
    this.paintChat(t, what);
  }

  /**
   * Le panneau du fil, par morceaux : le champ garde ce qui est tapé et son focus. `all` : l'en-tête, l'état, le fil,
   * le bas et la pastille ; sinon le fil seul (une page plus ancienne ne bouge pas la lecture).
   */
  private paintChat(t: Tab, what: ThreadChange | "all"): void {
    const panel = this.body ? $<HTMLElement>(".sv-mpanel.svc", this.body) : null;
    const thread = this.threadOf(t);
    if (!panel || !thread) {
      this.replacePanel(t);
      return;
    }
    const scroll = $<HTMLElement>("[data-svc-scroll]", panel);
    const fromBottom = scroll ? scroll.scrollHeight - scroll.scrollTop : 0;
    const atBottom = scroll ? fromBottom - scroll.clientHeight < 48 : true;
    const writing = $<HTMLElement>("[data-svc-writing]", panel);
    if (what === "writing" && writing) writing.hidden = !thread.writing;
    else {
      const list = $<HTMLElement>("[data-svc-thread]", panel);
      if (list && this.selectingIn(list)) this.heldThread = true;
      else if (list) list.innerHTML = chatView.threadMarkup(thread, t, Date.now());
    }
    if (what === "all") {
      const head = $<HTMLElement>(".sv-mp-head", panel);
      if (head) head.outerHTML = chatView.headMarkup(t, !!thread.strand);
      const etat = $<HTMLElement>("[data-svc-etat]", panel);
      if (etat) etat.outerHTML = chatView.etatMarkup(t);
      const cards = $<HTMLElement>("[data-svc-cards]", panel);
      if (cards) cards.innerHTML = chatView.dockCardsMarkup(t, this.othersMarkup(t));
      const pill = $<HTMLElement>("[data-svc-pill]", panel);
      if (pill) pill.innerHTML = chatView.trustPill(t);
      const cit = $<HTMLElement>("[data-svc-cit]", panel);
      if (cit) cit.innerHTML = chatView.quoteChip(t.quote);
      const input = $<HTMLTextAreaElement>("[data-svc-input]", panel);
      if (input) {
        input.disabled = !thread.strand;
        input.placeholder = chatView.placeholderOf(t, !!thread.strand);
      }
      const go = $<HTMLButtonElement>("[data-svc-envoyer]", panel);
      if (go) go.disabled = !thread.strand;
    }
    if (!scroll) return;
    if (what === "older") scroll.scrollTop = scroll.scrollHeight - fromBottom;
    else if (atBottom) scroll.scrollTop = scroll.scrollHeight;
  }

  /** Les demandes qui ne sont pas « taper » (son canal, à côté de ton shell) : sous ses cartes, comme avant. */
  private othersMarkup(t: Tab): string {
    return t.accords.filter((a) => !chatView.isTyped(a)).map((a) => this.accordMarkup(t, a)).join("");
  }

  /** La barre d'état seule (« Mika a lu ton écran à… »). */
  paintStatus(t: Tab): void {
    if (!this.isActive(t) || !this.body) return;
    const status = $<HTMLElement>(".sv-tstatus", this.body);
    if (status) status.outerHTML = this.statusMarkup(t);
  }

  /** Du texte sélectionné à l'écran : « Demander à Mika » paraît près du pointeur (le fil de la machine seulement). */
  selectionChanged(t: Tab): void {
    const term = t.screen?.term;
    const on = !!term && this.chatOn(t) && !!this.threadOf(t)?.strand && term.hasSelection() && !!term.getSelection().trim();
    t.ask.hidden = !on;
    if (!on) return;
    const max = Math.max(4, t.host.clientHeight - 34);
    t.ask.style.top = `${Math.round(Math.min(Math.max(t.pointerY - 40, 4), max))}px`;
  }

  /** « Demander à Mika » : la sélection devient la citation du champ ; tu écris ta question à côté. */
  quote(t: Tab): void {
    const thread = this.threadOf(t);
    const sel = t.selection();
    t.ask.hidden = true;
    if (!thread || !sel) return;
    const quote = quoteOf(sel.text, sel.above);
    if (!quote) return;
    t.quote = quote;
    t.screen?.term.clearSelection();
    if (!this.panelOpen) {
      this.panelOpen = true;
      this.paint();
    } else this.paintChat(t, "all");
    const input = this.body ? $<HTMLTextAreaElement>("[data-svc-input]", this.body) : null;
    input?.focus();
  }

  /**
   * Envoyer ce qui est tapé (et la citation) dans le fil de la machine, avec la session de cet onglet : elle n'a prise
   * que sur elle (aucune, la session fermée). Rien n'est parti : le texte et la citation reviennent à cet onglet seul.
   */
  private async sendFrom(t: Tab): Promise<void> {
    const chat = this.host.chat;
    const thread = this.threadOf(t);
    const input = this.body ? $<HTMLTextAreaElement>("[data-svc-input]", this.body) : null;
    if (!chat || !thread || !input) return;
    const typed = input.value;
    const quote = t.quote;
    const command = quote ? null : parseCommand(typed);
    if (command) {
      // une commande inconnue garde ce qui est tapé
      if (command.name !== "unknown") {
        input.value = "";
        t.draft = "";
        this.resizeInput(input);
      }
      this.strandCommand(t, thread, command);
      return;
    }
    if (!typed.trim() && !quote) return;
    input.value = "";
    t.draft = "";
    t.quote = null;
    this.resizeInput(input);
    this.paintQuote(t);
    const problem = await chat.send(thread, typed, quote, t.phase === "ouverte" && t.ready ? t.ready.session : 0);
    if (!problem) return;
    // ce qui a été tapé ou cité entre-temps dans cet onglet l'emporte
    if (!t.draft) t.draft = typed;
    if (!t.quote) t.quote = quote;
    if (thread.refused) this.refuse(t.machine);
    else if (this.active() === t && this.isActive(t)) {
      const again = this.body ? $<HTMLTextAreaElement>("[data-svc-input]", this.body) : null;
      if (again && !again.value) {
        again.value = t.draft;
        this.resizeInput(again);
      }
      this.paintQuote(t);
    }
    toast(problem, { ico: "alert", duration: 4200 });
  }

  /** La citation du champ seule. */
  private paintQuote(t: Tab): void {
    if (!this.isActive(t) || !this.body) return;
    const cit = $<HTMLElement>(".sv-mpanel.svc [data-svc-cit]", this.body);
    if (cit) cit.innerHTML = chatView.quoteChip(t.quote);
  }

  /** Le lien du fil est refusé pour de bon : le panneau d'avant pour tous les onglets de la machine. */
  private refuse(machine: number): void {
    for (const other of this.tabs) if (other.machine === machine) other.chatOff = true;
    const t = this.active();
    if (t?.machine === machine) this.paintPanel(t);
  }

  /** Une commande tapée dans le champ du fil (`/clear`, `/renommer`…), comme dans le Chat. */
  private strandCommand(t: Tab, thread: MachineThread, command: StrandCommand): void {
    const chat = this.host.chat;
    if (!chat) return;
    switch (command.name) {
      case "clear":
        void this.renew(t, thread);
        return;
      case "rename":
      case "describe": {
        if (!command.arg) {
          this.retitle(thread);
          return;
        }
        const now = chat.info(thread);
        const ok = command.name === "rename"
          ? chat.retitle(thread, command.arg.slice(0, STRAND_TITLE_MAX), now.description)
          : chat.retitle(thread, now.title, command.arg.slice(0, STRAND_DESCRIPTION_MAX));
        toast(ok ? tr("Fil réglé") : tr("Hors ligne : le réglage n'est pas parti."), { ico: ok ? "threads" : "alert" });
        return;
      }
      case "help":
        toast(tr("Ici : /clear (un fil neuf pour cette machine), /renommer, /description ; // en tête envoie un seul /."), { ico: "info", duration: 5200 });
        return;
      case "archive":
      case "unarchive":
        toast(tr("Archiver le fil d'une machine se fait dans le Chat."), { ico: "info" });
        return;
      case "unknown":
        toast(tr`Commande inconnue : ${command.typed} — // en tête l'envoie telle quelle.`, { ico: "alert" });
        return;
    }
  }

  /** « Renommer, décrire » : le titre et la description du fil, comme dans le Chat. */
  private retitle(thread: MachineThread): void {
    const chat = this.host.chat;
    if (!chat || !thread.strand) return;
    const info = chat.info(thread);
    const el = openModal({
      title: tr("Le fil"),
      size: "narrow",
      body: `<div class="stack"><label class="field"><span>${tr`Titre`}</span><input data-f="title" maxlength="${STRAND_TITLE_MAX}" value="${h(info.title)}" placeholder="${h(thread.name)}"></label>
        <label class="field"><span>${tr`Petite description`}</span><textarea data-f="description" rows="3" maxlength="${STRAND_DESCRIPTION_MAX}" placeholder="${tr`Ce que Mika doit savoir de ce fil, et rien d'autre.`}">${h(info.description)}</textarea></label></div>`,
      foot: `<span class="grow"></span><button class="btn" type="button" data-close>${tr`Annuler`}</button><button class="btn primary" type="button" data-ok>${tr`Enregistrer`}</button>`,
    });
    el.querySelector("[data-ok]")?.addEventListener("click", () => {
      const title = el.querySelector<HTMLInputElement>('[data-f="title"]')?.value.trim() ?? "";
      const description = el.querySelector<HTMLTextAreaElement>('[data-f="description"]')?.value.trim() ?? "";
      closeModal(el);
      if (!chat.retitle(thread, title, description)) toast(tr("Hors ligne : le réglage n'est pas parti."), { ico: "alert" });
      else toast(tr("Fil réglé"), { ico: "threads" });
    });
  }

  /** « Nouveau fil pour cette machine » : l'ancien reste dans la liste du Chat. */
  private async renew(t: Tab, thread: MachineThread): Promise<void> {
    try {
      await this.host.chat?.renew(thread);
      toast(tr("L'ancien fil reste dans la liste du Chat ; le nouveau devient celui de la machine."), { ico: "plus", duration: 3600 });
      if (this.isActive(t)) this.paintChat(t, "all");
    } catch (err) {
      toastFailure(err);
    }
  }

  /** Le menu ⋮ du fil. */
  private strandMenu(t: Tab, anchor: HTMLElement): void {
    const thread = this.threadOf(t);
    if (!thread?.strand) return;
    const canCut = t.phase === "ouverte" && !!t.mika && !t.mika.cut;
    openMenu(anchor, [
      { header: tr`Le fil de ${t.key}` },
      { label: tr("Ouvrir dans le Chat"), icon: "chat", action: () => this.host.openStrand(thread.strand) },
      { label: tr("Renommer, décrire"), icon: "pen", action: () => this.retitle(thread) },
      { label: tr("Nouveau fil pour cette machine"), icon: "plus", action: () => void this.renew(t, thread) },
      "sep",
      ...(canCut ? [{ label: tr("Couper Mika de ta session"), icon: "sv-ciseaux", action: () => void this.cut(t) } as MenuItem] : []),
    ]);
  }

  /**
   * Le panneau seul (une ligne de Mika, une demande, « Couper Mika ») et la présence de l'en-tête. Un onglet qui ne se
   * montre pas : son point dans la barre des onglets, seul.
   */
  paintPanel(tab: Tab): void {
    if (!this.body?.isConnected) return;
    if (!this.isActive(tab)) {
      const shown = this.active();
      const tabs = shown ? $<HTMLElement>(".sv-ttabs", this.body) : null;
      if (shown && tabs) tabs.outerHTML = this.tabsMarkup(shown);
      return;
    }
    const chat = this.chatOn(tab);
    $<HTMLElement>(".sv-tbody", this.body)?.classList.toggle("svc-on", chat);
    if (chat && this.panelOpen && $(".sv-mpanel.svc", this.body)) this.paintChat(tab, "all");
    else this.replacePanel(tab);
    const presence = $<HTMLElement>("[data-sv-presence]", this.body);
    if (presence) presence.outerHTML = this.presenceMarkup(tab);
    const tabs = $<HTMLElement>(".sv-ttabs", this.body);
    if (tabs) tabs.outerHTML = this.tabsMarkup(tab);
  }

  /** Le panneau entier, redessiné (le champ du fil garde ce qui y est tapé). */
  private replacePanel(tab: Tab): void {
    const panel = this.body ? $<HTMLElement>(".sv-mpanel", this.body) : null;
    if (!panel) return;
    const composing = this.composing();
    const scroll = this.holdScroll(tab);
    panel.outerHTML = this.panelMarkup(tab);
    this.fillComposer(tab, composing);
    scroll();
  }

  private dot(t: Tab): string {
    if (t.phase === "cle") return `<span class="sv-tt-dot warn" title="${tr`Clé d'hôte à confirmer`}"></span>`;
    if (t.phase === "fermee" || t.phase === "echec") return `<span class="sv-tt-dot off" title="${tr`Fermée`}"></span>`;
    if (t.phase === "attente") return `<span class="sv-tt-dot off" title="${tr`Connexion…`}"></span>`;
    if (this.chatOn(t) && t.phase === "ouverte" && !t.mika?.cut) return `<span class="sv-tt-dot mika" title="${tr`Le fil de Mika est ouvert sur cette session`}"></span>`;
    if (t.herActive()) return `<span class="sv-tt-dot mika" title="${tr`Mika passe par cette session`}"></span>`;
    return '<span class="sv-tt-dot ok"></span>';
  }

  private tabsMarkup(active: Tab): string {
    return `<div class="sv-ttabs" role="tablist">${this.tabs.map((t) => {
      const on = t === active;
      // une carte, une attente, un mot de passe dans un autre onglet : il le dit (chaque onglet a son état)
      const n = !on && this.chatOn(t) ? chatView.pendingCount(t) : 0;
      const badge = n ? `<b class="badge mika" title="${tr`Cet onglet attend ton geste`}">${n}</b>` : "";
      return `<a class="sv-ttab${on ? " on" : ""}" role="tab" aria-selected="${on}" href="${this.hashOf(t)}">${this.dot(t)}<b>${h(t.key)}</b><span class="sv-tt-acct">${h(t.user)}</span>${badge}
        <button class="sv-tt-x" type="button" data-sv-term-close="${t.id}" title="${tr`Fermer ce terminal`}">${ico("x", "xs")}</button></a>`;
    }).join("")}<button class="sv-ttab-new" type="button" data-sv-term-new title="${tr`Ouvrir un terminal`}">${ico("plus", "sm")}</button>
      <span class="sv-ttabs-note">${ico("history", "xs")}${tr`Enregistré : l'écran et les commandes, pas tes frappes`}</span></div>`;
  }

  private presenceMarkup(t: Tab): string {
    if (this.chatOn(t)) return chatView.presenceMarkup(t, this.panelOpen);
    const level = t.mika ? levelOf(t.mika.level) : null;
    if (t.mika?.cut) return `<button class="sv-th-mika off" type="button" data-sv-panel data-sv-presence title="${tr`Mika n'a plus cette session`}">${mikaAvatar("xs")}<span>${tr`Mika coupée`}</span></button>`;
    if (t.herActive()) {
      const n = t.accords.length ? `<b class="badge mika">${t.accords.length}</b>` : "";
      return `<button class="sv-th-mika" type="button" data-sv-panel data-sv-presence aria-pressed="${this.panelOpen}" title="${tr`Le panneau de Mika`}">${mikaAvatar("xs", "on")}<span>${tr`Mika · son canal`}</span>${n}</button>`;
    }
    return `<button class="sv-th-mika off" type="button" data-sv-panel data-sv-presence title="${tr`Le panneau de Mika`}">${mikaAvatar("xs")}<span>${tr`Mika${level ? ` · ${h(t.mika?.level_label || level.label)}` : ""}`}</span></button>`;
  }

  private headMarkup(t: Tab): string {
    const via = t.ready?.via;
    const route = via ? tr`par rebond via ${via.name}` : tr("par le serveur");
    return `<div class="sv-thead">
      <a class="sv-th-machine" href="${machineHash(t.machine)}" title="${tr`La fiche de la machine`}">${ico("server", "sm")}<b class="ellipsis">${h(t.name)}</b><code>${h(t.key)}</code></a>
      <button class="sv-th-chip" type="button" data-sv-term-account="${t.id}" title="${tr`Le compte de cette session`}">${ico("user", "xs")}<span>${h(t.user || "compte")}</span>${ico("chev-down", "xs")}</button>
      <span class="sv-th-chip route" title="${tr`La route de cette session.`}">${ico(via ? "link" : "server", "xs")}<span>${h(route)}</span></span>
      <span class="grow"></span>
      <button class="btn sm" type="button" data-sv-inject="${t.id}"${t.phase === "ouverte" ? "" : " disabled"} title="${tr`Le serveur tape une entrée de ton coffre dans la session ; ton navigateur ne la reçoit jamais`}">${ico("key", "sm")}<span class="lbl">${tr`Injecter`}</span>${ico("chev-down", "xs")}</button>
      ${this.presenceMarkup(t)}
      <button class="btn sm icon ghost" type="button" data-sv-full title="${this.full ? tr("Revenir (Échap, hors de l’écran du terminal)") : tr("Plein écran")}">${ico(this.full ? "shrink" : "expand", "sm")}</button></div>`;
  }

  private bannerMarkup(t: Tab): string {
    if (t.phase === "cle" && t.hostKey) {
      const k = t.hostKey;
      const changed = k.state === "changee";
      return `<div class="sv-hostkey${changed ? " changee" : ""}">
        <span class="sv-hk-ico">${ico("sv-empreinte", "lg")}</span>
        <div class="sv-hk-main"><b>${changed ? tr`La clé d'hôte de « ${h(t.name)} » a changé` : tr`Première connexion à « ${h(t.name)} »`}</b>
          <p>${changed
    ? tr`Elle n'est plus celle que tu avais confirmée${k.expected ? ` (<code>${h(k.expected)}</code>)` : ""}. Une machine réinstallée change de clé ; sinon, quelqu'un pourrait se faire passer pour elle. Vérifie sur la machine elle-même avant d'accepter.`
    : `${tr`Le serveur ne connaît pas encore cette machine. Vérifie que c'est bien sa clé d'hôte avant de continuer : sur la machine elle-même, <code>ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub</code> doit afficher la même empreinte.`}`}</p>
          <div class="sv-fp"><span class="tag">${h(k.algorithm)}</span><code>${h(k.fingerprint)}</code><button class="btn xs icon ghost" type="button" data-sv-copy="${h(k.fingerprint)}" data-sv-copy-what="l'empreinte" title="${tr`Copier`}">${ico("copy", "xs")}</button></div>
          <p class="sv-hk-mika">${ico("sparkle", "xs")}${tr`Mika ne confirme jamais une clé d'hôte. Tant que son propriétaire ne l'a pas fait, personne ne peut joindre cette machine ; si la clé change un jour, la connexion est refusée.`}</p></div>
        <div class="sv-hk-act"><button class="btn" type="button" data-sv-term-close="${t.id}">${tr`Annuler`}</button>${k.can_confirm
    ? `<button class="btn primary" type="button" data-sv-hostkey-ok="${t.id}">${ico("check", "sm")}${tr`C'est la bonne, se connecter`}</button>`
    : `<span class="small">${tr`À confirmer par ${h(k.owner.name)}, son propriétaire.`}</span>`}</div></div>`;
    }
    if (t.phase === "echec") {
      return `<div class="sv-tstrip bad">${ico("alert", "sm")}<span class="grow">${h(t.failure ?? tr("Le terminal n'a pas pu s'ouvrir."))}</span><button class="btn sm" type="button" data-sv-term-again="${t.id}">${ico("refresh", "sm")}${tr`Réessayer`}</button></div>`;
    }
    if (t.phase === "fermee") {
      const c = t.closed;
      return `<div class="sv-tstrip">${ico("history", "sm")}<span class="grow">${tr`${c ? labelled(tr("Session fermée"), h(c.reason) + (c.by ? tr` (par ${h(c.by.name)})` : "")) : tr("Session fermée")}. Son enregistrement est dans Sessions.`}</span>
        ${c?.session ? `<a class="btn sm" href="#serveurs/sessions/${c.session}">${ico("play", "sm")}${tr`Rejouer`}</a>` : ""}<button class="btn sm" type="button" data-sv-term-again="${t.id}">${ico("terminal", "sm")}${tr`Se reconnecter`}</button></div>`;
    }
    return "";
  }

  private statusMarkup(t: Tab): string {
    const address = t.address ? `<span>${h(t.address)}</span>` : "";
    if (t.phase === "cle") return `<div class="sv-tstatus">${address}<span>${ico("sv-empreinte", "xs")}${tr`clé d'hôte à confirmer`}</span><span>${tr`rien n'est encore enregistré`}</span></div>`;
    if (t.phase !== "ouverte" || !t.ready) return `<div class="sv-tstatus"><span>${t.phase === "attente" ? tr("connexion…") : tr("hors ligne")}</span></div>`;
    const k: HostKey | null = t.ready.host_key;
    const keep = this.host.keep();
    const kept = keep ? tr`écran gardé ${keep.screens} jours, commandes ${keep.sessions >= 365 && keep.sessions % 365 === 0 ? (keep.sessions === 365 ? tr("un an") : tr`${keep.sessions / 365} ans`) : tr`${keep.sessions} jours`}` : tr("écran et commandes enregistrés");
    const size = t.screen ? `${t.screen.term.cols} × ${t.screen.term.rows}` : "";
    return `<div class="sv-tstatus">${address}<span>${ico("shield-check", "xs")}${tr`clé d'hôte ${h(sshTypeWords(k?.algorithm ?? "").toUpperCase())} vérifiée`}</span>${size ? `<span>${size}</span>` : ""}
      <span>${tr`session depuis ${h(hhmm(t.readyAt))}`}</span><span>${ico("history", "xs")}${h(kept)}</span>${this.chatOn(t) && t.readAt && !t.mika?.cut ? chatView.readMarkup(t.readAt) : ""}</div>`;
  }

  private lineMarkup(l: PanelLine & { seen: number }): string {
    const tag = !l.done ? `<span class="tag accent">${tr`en cours`}</span>`
      : `<span class="tag ${l.exit_status ? "danger" : "ok"}">${l.exit_status ?? 0}</span>`;
    const thirty = l.grant === "trente" ? `<span class="tag mika" title="${tr`Pendant les 30 min accordées`}">${tr`30 min`}</span>` : "";
    return `<div class="sv-mc"><div class="sv-mc-h"><time>${h(hhmm(l.seen))}</time><code class="ellipsis">${h(l.text)}</code>${thirty}${tag}</div>
      ${l.output ? `<pre class="sv-mc-out">${h(l.output)}</pre>` : ""}</div>`;
  }

  private accordMarkup(t: Tab, a: Accord): string {
    // une commande à taper dans ton shell : la même carte que dans le fil
    if (chatView.isTyped(a)) return chatView.typedCard(t, a);
    const sensitive = a.capability === "bastion.sensitive";
    const busy = t.deciding.has(a.id);
    const exp = a.expires ? `<span class="ap-exp">${tr`expire ${h(remaining(a.expires, Date.now()))}`}</span>` : "";
    const buttons = a.mine
      ? `<div class="sv-ap-btns"><button class="btn sm" type="button" data-sv-accord="refuse" data-sv-accord-id="${a.id}" data-sv-tab="${t.id}"${busy ? " disabled" : ""}>${tr`Refuser`}</button>${a.choices.includes("trente")
        ? `<button class="btn sm" type="button" data-sv-accord="trente" data-sv-accord-id="${a.id}" data-sv-tab="${t.id}"${busy ? " disabled" : ""}>${ico("clock", "sm")}${tr`Accorder 30 min`}</button>` : ""}<button class="btn sm primary" type="button" data-sv-accord="accept" data-sv-accord-id="${a.id}" data-sv-tab="${t.id}"${busy ? " disabled" : ""}>${ico("check", "sm")}${tr`Accorder`}</button></div>`
      : `<p class="small muted">${tr`C'est la propriétaire ou le propriétaire de la machine qui décide.`}</p>`;
    const help = sensitive
      ? tr("C'est une commande sensible : elle passe toujours par une carte, même quand Mika est « Seule » et même pendant 30 min accordées.")
      : tr`La commande part sur son canal, à côté de ton shell : elle ne tape pas dans ton terminal.${a.choices.includes("trente") ? tr` « Accorder 30 min » laisse passer ses commandes sur ${h(a.machine.name)} pendant 30 min, sauf les commandes sensibles.` : ""}`;
    return `<div class="approval sv-ap"><div class="ap-line">${ico("shield")}<div class="ap-main"><b>${h(accordVerb(a.op))}</b><code class="sv-ap-cmd">${h(accordCommand(a.text))}</code>
        <span class="ap-meta">${tr`sur ${h(t.key)} · ${sensitive ? tr("commande sensible · ") : ""}${exp}`}</span></div></div>
      ${buttons}
      <details class="ap-more"><summary>${ico("chev-right", "xs")}${tr`Ce que ça fait`}</summary>
        <pre class="ap-raw">${h(a.text)}</pre><p class="ap-help">${tr`${help} La même carte est dans le chat : y répondre suffit.`}</p></details></div>`;
  }

  panelMarkup(t: Tab): string {
    const thread = this.threadOf(t);
    if (thread) return chatView.panelMarkup(t, thread, { open: this.panelOpen, others: this.othersMarkup(t), now: Date.now(), maxLength: MAX_MESSAGE_CHARS });
    const level = t.mika ? levelOf(t.mika.level) : t.levelHint ? levelOf(t.levelHint) : null;
    const active = t.herActive();
    if (!this.panelOpen) {
      return `<aside class="sv-mpanel replie"><button class="sv-mp-rail" type="button" data-sv-panel title="${tr`Ouvrir le panneau de Mika`}">${mikaAvatar("sm", active ? "on" : undefined)}${t.accords.length ? `<b class="badge mika">${t.accords.length}</b>` : ""}<span>${tr`Mika`}</span>${ico("chev-left", "xs")}</button></aside>`;
    }
    const lines = [...t.panel.values()].map((l) => this.lineMarkup(l)).join("");
    let body: string;
    if (t.phase === "fermee" || t.phase === "echec") {
      body = `<div class="sv-mp-vide">${ico("history")}<b>${t.phase === "fermee" ? tr("Session fermée") : tr("Pas de session")}</b><p>${t.phase === "fermee" ? tr("Ce que Mika y a fait en passant par elle est dans son enregistrement, avec le reste.") : tr("La connexion n'a pas abouti : Mika n'a rien pu faire par elle.")}</p></div>${lines}`;
    } else if (!t.mika || t.phase !== "ouverte") {
      body = `<div class="sv-mp-vide">${ico("terminal")}<b>${tr`Pas encore de session`}</b><p>${tr`Une fois la session ouverte, ce que Mika fait sur cette machine en passant par elle s'affichera ici.`}</p></div>${lines}`;
    } else if (!connects(t.mika.level)) {
      body = `<div class="sv-mp-vide">${ico("eye")}<b>${tr`Elle ne travaille pas sur cette machine`}</b><p>${tr`Son niveau ici est « ${h(t.mika.level_label || level?.label || "")} ». ${h(level?.says ?? "")}`}</p><a class="btn sm" href="${machineHash(t.machine, "acces")}">${ico("sliders", "sm")}${tr`Son niveau`}</a></div>`;
    } else if (t.mika.cut) {
      body = `${lines}<div class="sv-mp-coupee">${ico("sv-ciseaux")}<div><b>${tr`Coupée`}</b><p>${tr`Elle n'a plus ta session : ce qu'elle attendait par là est refusé, elle le saura dans le chat.`}</p></div><button class="btn sm" type="button" data-sv-mika-back="${t.id}">${tr`Lui rendre ta session`}</button></div>`;
    } else if (!lines && !t.accords.length) {
      body = `<div class="sv-mp-vide">${ico("terminal")}<b>${tr`Rien pour l'instant`}</b><p>${tr`Son niveau ici est « ${h(t.mika.level_label || level?.label || "")} ». Si elle travaille sur ${h(t.key)} pendant que ce terminal est ouvert, elle passera par ta session, sur son propre canal : ses commandes et leurs sorties s'afficheront ici.`}</p></div>`;
    } else {
      body = `${lines}${t.accords.map((a) => this.accordMarkup(t, a)).join("")}`;
    }
    const sub = t.mika?.cut ? tr("coupée de ta session") : active ? tr("rebond sur ta session · son canal, à côté de ton shell") : tr`sur ${h(t.key)} : ${h(t.mika?.level_label || level?.label || "…")}`;
    const foot = t.phase === "ouverte" && t.mika && connects(t.mika.level) && !t.mika.cut
      ? `<div class="sv-mp-foot"><button class="btn sm danger" type="button" data-sv-mika-cut="${t.id}">${ico("sv-ciseaux", "sm")}${tr`Couper Mika`}</button><span class="small muted">${tr`Elle perd ta session tout de suite ; son rebond tombe aussi quand tu fermes ce terminal.`}</span></div>`
      : "";
    return `<aside class="sv-mpanel"><div class="sv-mp-head">${mikaAvatar("sm", active ? "on" : undefined)}<div class="grow"><b>${tr`Mika`}</b><small>${sub}</small></div>
        <button class="btn icon ghost sm" type="button" data-sv-panel title="${tr`Replier`}">${ico("chev-right", "sm")}</button></div>
      <div class="sv-mp-scroll" data-sv-mp-scroll>${t.mika ? `<p class="sv-mp-niv">${tr`Niveau sur ${h(t.key)} :`} <span class="sv-lvl n-${h(t.mika.level)}">${ico(level?.icon ?? "eye", "xs")}${h(t.mika.level_label || level?.label || "")}</span> · <a href="${machineHash(t.machine, "acces")}">${tr`Voir`}</a></p>` : ""}${body}</div>
      ${foot}</aside>`;
  }

  // ── Les gestes ─────────────────────────────────────────────────────

  private tabOf(raw: string | undefined): Tab | null {
    return this.tabs.find((t) => t.id === Number(raw)) ?? null;
  }

  mount(section: HTMLElement): void {
    on(section, "[data-sv-panel]", "click", () => {
      this.panelOpen = !this.panelOpen;
      this.paint();
    });
    on(section, "[data-sv-full]", "click", () => this.setFull(!this.full));
    on(section, "[data-sv-term-close]", "click", (e, b) => {
      e.preventDefault();
      e.stopPropagation();
      const t = this.tabOf(b.dataset.svTermClose);
      if (t) void this.closeTab(t);
    });
    on(section, "[data-sv-term-new]", "click", (e, b) => {
      e.stopPropagation();
      this.newMenu(b);
    });
    on(section, "[data-sv-term-account]", "click", (e, b) => {
      e.stopPropagation();
      const t = this.tabOf(b.dataset.svTermAccount);
      if (t) void this.accountMenu(t, b);
    });
    on(section, "[data-sv-inject]", "click", (e, b) => {
      e.stopPropagation();
      const t = this.tabOf(b.dataset.svInject);
      if (!t) return;
      if (t.entries) this.injectMenu(t, b);
      else {
        t.menuFor = b;
        t.send({ type: "entries" });
      }
    });
    on(section, "[data-sv-hostkey-ok]", "click", (_e, b) => {
      const t = this.tabOf(b.dataset.svHostkeyOk);
      if (!t?.hostKey) return;
      t.send({ type: "host_key", machine: t.machine, fingerprint: t.hostKey.fingerprint });
      t.screen?.term.write(sysLine(tr("Clé d'hôte confirmée par toi : gardée pour les prochaines connexions.")));
      toast(tr("Clé d'hôte confirmée et gardée : les prochaines connexions la vérifient"), { ico: "shield-check", duration: 3600 });
      t.phase = "attente";
      this.paint();
      this.host.touched();
    });
    on(section, "[data-sv-term-again]", "click", (_e, b) => {
      const t = this.tabOf(b.dataset.svTermAgain);
      if (t) void this.again(t);
    });
    on(section, "[data-sv-mika-cut]", "click", (_e, b) => {
      const t = this.tabOf(b.dataset.svMikaCut);
      if (t) void this.cut(t);
    });
    on(section, "[data-sv-mika-back]", "click", (_e, b) => {
      const t = this.tabOf(b.dataset.svMikaBack);
      if (!t) return;
      t.send({ type: "mika", cut: false });
      toast(tr("Elle peut de nouveau passer par ta session"), { mika: true });
    });
    on(section, "[data-sv-accord]", "click", (_e, b) => {
      const t = this.tabOf(b.dataset.svTab);
      const a = t?.accords.find((x) => x.id === Number(b.dataset.svAccordId));
      if (t && a) void this.decide(t, a, b.dataset.svAccord as AccordDecision);
    });
    this.mountChat(section);
  }

  /** Les gestes du fil de la machine (ADR 0343). */
  private mountChat(section: HTMLElement): void {
    const here = (): [Tab, MachineThread] | null => {
      const t = this.active();
      const thread = t ? this.threadOf(t) : null;
      return t && thread ? [t, thread] : null;
    };
    on(section, "[data-svc-chat]", "click", () => {
      const got = here();
      if (got?.[1].strand) this.host.openStrand(got[1].strand);
    });
    on(section, "[data-svc-menu]", "click", (e, b) => {
      e.stopPropagation();
      const t = this.tabOf(b.dataset.svcMenu);
      if (t) this.strandMenu(t, b);
    });
    on(section, "[data-svc-rendre]", "click", (_e, b) => {
      const t = this.tabOf(b.dataset.svcRendre);
      if (!t) return;
      t.send({ type: "mika", cut: false });
      toast(tr("Elle lit de nouveau ton écran et tape dans ton shell, en « Un par un » : chaque commande attend ta carte."), { mika: true, duration: 3600 });
    });
    on(section, "[data-svc-mode]", "click", (_e, b) => {
      const t = this.tabOf(b.dataset.svcMode);
      if (!t || t.phase !== "ouverte") return;
      const trust = !chatView.trustOn(t);
      t.send({ type: "trust", on: trust });
      toast(trust
        ? tr("Tout accepter : ses commandes partent dans ton shell sans carte, sauf les commandes sensibles. Pour cette session.")
        : tr("Un par un : chaque commande attend ta carte."), { ico: trust ? "bolt" : "shield", duration: 3600 });
    });
    on(section, "[data-svc-annuler]", "click", (_e, b) => {
      const t = this.tabOf(b.dataset.svcAnnuler);
      const proposal = Number(b.dataset.svcProposal);
      if (!t || !proposal) return;
      t.send({ type: "cancel_typing", proposal });
      toast(tr("Sa commande est retirée : rien n'est tapé, elle le saura."), { ico: "x" });
    });
    on(section, "[data-svc-ctrlc]", "click", (_e, b) => {
      const t = this.tabOf(b.dataset.svcCtrlc);
      if (!t) return;
      t.send({ type: "input", data: "\x03" });
      t.screen?.term.focus();
    });
    on(section, "[data-svc-injecter]", "click", (e, b) => {
      e.stopPropagation();
      const t = this.tabOf(b.dataset.svcInjecter);
      if (!t) return;
      const entry = Number(b.dataset.svcEntry);
      if (entry) this.inject(t, entry);
      else if (t.entries) this.injectMenu(t, b);
      else {
        t.menuFor = b;
        t.send({ type: "entries" });
      }
    });
    on(section, "[data-svc-sans-cit]", "click", () => {
      const t = this.active();
      if (!t) return;
      t.quote = null;
      this.paintQuote(t);
    });
    // « Entrée », quand l'écran est masqué par le fil (téléphone) : après Injecter, la commande continue
    on(section, "[data-svc-entree]", "click", (_e, b) => {
      const t = this.tabOf(b.dataset.svcEntree);
      if (t) t.send({ type: "input", data: "\r" });
    });
    on(section, "[data-svc-ancien]", "click", (_e, b) => {
      if (b.dataset.svcAncien) this.host.openStrand(b.dataset.svcAncien);
    });
    on(section, "[data-svc-envoyer]", "click", () => {
      const t = this.active();
      if (t) void this.sendFrom(t);
    });
    on(section, "[data-svc-older]", "click", () => {
      const got = here();
      if (got) this.host.chat?.older(got[1]);
    });
    section.addEventListener("keydown", (e) => {
      const el = e.target;
      if (!(el instanceof HTMLTextAreaElement) || !el.matches("[data-svc-input]")) return;
      if (e.key !== "Enter" || e.shiftKey || e.isComposing) return;
      e.preventDefault();
      const t = this.active();
      if (t) void this.sendFrom(t);
    });
    section.addEventListener("input", (e) => {
      const el = e.target;
      if (!(el instanceof HTMLTextAreaElement) || !el.matches("[data-svc-input]")) return;
      const t = this.active();
      if (t) t.draft = el.value;
      this.resizeInput(el);
    });
    // ses cartes « Son travail » restent dépliées ou repliées d'un dessin à l'autre (`toggle` ne remonte pas : on le capte)
    section.addEventListener("toggle", (e) => {
      const d = e.target;
      const got = here();
      if (!(d instanceof HTMLDetailsElement) || !d.dataset.work || !got || !d.closest(".svc")) return;
      if (d.open) got[1].openWork.add(d.dataset.work);
      else got[1].openWork.delete(d.dataset.work);
    }, true);
  }

  setFull(on: boolean): void {
    this.full = on;
    this.paint();
  }

  /** Quitter l'onglet Terminal : la page reprend ses barres. */
  leave(): void {
    document.body.classList.remove("sv-plein");
  }

  private async closeTab(t: Tab): Promise<void> {
    if (t.phase === "ouverte") {
      const ok = await confirmModal({
        title: tr`Fermer la session sur ${t.key}`,
        text: tr`La session se ferme et son enregistrement s'arrête.${t.herActive() ? tr(" Mika, qui y passe, perd son canal avec elle : ce qu'elle attendait par là est refusé.") : ""}`,
        ok: tr("Fermer"), danger: true,
      });
      if (!ok) return;
      toast(tr`Session fermée · ${durationWords(Date.now() - t.readyAt)} · enregistrée`, { ico: "history" });
    }
    const at = this.tabs.indexOf(t);
    this.tabs.splice(at, 1);
    t.dispose();
    this.host.touched();
    if (t.id === this.activeId) {
      const next = this.tabs[Math.min(at, this.tabs.length - 1)];
      this.activeId = next?.id ?? 0;
      this.host.go(next ? this.hashOf(next) : terminalHash());
    } else this.paint();
  }

  /** Une session fermée ou refusée : un onglet neuf à sa place, sur la même machine et le même compte. */
  private async again(t: Tab): Promise<void> {
    const at = this.tabs.indexOf(t);
    const fresh = await this.create(t.machine, t.account);
    if (!fresh) return;
    this.tabs.splice(this.tabs.indexOf(fresh), 1);
    this.tabs.splice(at, 1, fresh);
    t.dispose();
    this.activeId = fresh.id;
    this.host.go(this.hashOf(fresh));
    this.paint();
  }

  private async cut(t: Tab): Promise<void> {
    const ok = await confirmModal({
      title: tr("Couper Mika"),
      text: this.chatOn(t)
        ? tr("Elle ne lit plus ton écran et ne tape plus rien dans ton shell tant que ce terminal est ouvert ; sa commande en attente est retirée. Le fil reste : vous pouvez continuer à parler. Ce qu'elle a déjà tapé reste dans l'enregistrement.")
        : tr`Elle perd ta session sur ${t.key} tout de suite : ce qu'elle attendait par là est refusé, et elle ne pourra plus y passer tant que ce terminal est ouvert. Ce qu'elle a déjà fait reste dans l'enregistrement.`,
      ok: tr("Couper Mika"), danger: true,
    });
    if (!ok) return;
    t.send({ type: "mika", cut: true });
    toast(tr("Mika coupée de ta session"), { ico: "x" });
  }

  private async decide(t: Tab, a: Accord, decision: AccordDecision): Promise<void> {
    t.deciding.add(a.id);
    this.paintPanel(t);
    try {
      await decideAccord(a.id, decision, a.digest);
      // une commande à taper dans ton shell (ADR 0343) : les mots de la maquette du chat du terminal, et le refus dans le fil
      const typed = chatView.isTyped(a);
      const thread = typed && decision === "refuse" ? this.threadOf(t) : null;
      if (thread) this.host.chat?.noteRefusal(thread, Date.now());
      toast(typed
        ? decision === "refuse" ? tr("Refusé : rien n'est tapé") : tr("Elle la tape à ton invite : regarde ton terminal")
        : {
          accept: tr("Accordé : la commande part sur son canal"),
          trente: tr`Accordé pour 30 min sur ${a.machine.name}, jusqu'à ${hhmm(Date.now() + 30 * 60_000)} (sauf les commandes sensibles)`,
          refuse: tr("Refusé : rien n'est parti"),
        }[decision], { ico: decision === "refuse" ? "x" : typed ? "terminal" : "check", mika: decision !== "refuse" });
      this.host.touched();
    } catch (err) {
      t.deciding.delete(a.id);
      this.paintPanel(t);
      toastFailure(err);
    }
  }

  private newMenu(anchor: HTMLElement): void {
    const list = this.host.connectable();
    const items: MenuItem[] = [{ header: tr("Ouvrir un terminal") },
      ...list.map((m): MenuItem => ({ label: `${m.name} · ${m.key}`, icon: m.pending ? "alert" : "server", action: () => void this.connect(m.id, { fresh: true }) }))];
    if (list.length === 0) items.push({ html: `<p class="sv-inj-aide">${tr`Aucune machine où tu peux te connecter.`}</p>` });
    openMenu(anchor, items, { align: "left" });
  }

  private async accountMenu(t: Tab, anchor: HTMLElement): Promise<void> {
    const m = await this.host.machine(t.machine);
    if (!m || !anchor.isConnected) return;
    const usable = m.accounts.filter((a) => a.usable);
    openMenu(anchor, [{ header: tr("Ouvrir avec le compte") }, ...usable.map((a): MenuItem => ({
      label: `${a.user}${a.people_only ? tr(" · réservé aux personnes") : ""}`, icon: a.entry.kind === "ssh" ? "key" : "lock",
      checked: a.id === t.account,
      action: () => {
        if (a.id === t.account) return;
        toast(tr`Une autre session s'ouvre, en ${a.user} ; celle-ci reste ouverte.`, { ico: "user" });
        void this.connect(t.machine, { fresh: true, account: a.id });
      },
    }))]);
  }

  /** Injecter : les entrées du coffre qu'on peut taper dans la session. La valeur ne passe jamais par le navigateur. */
  injectMenu(t: Tab, anchor: HTMLElement): void {
    const list = t.entries ?? [];
    const item = (e: InjectEntry) => ({ html: `<button class="mi sv-inj-mi" type="button" data-inj="${e.id}" data-inj-q="${h(`${e.name} ${e.login} ${e.owner}`.toLowerCase())}">${ico(e.kind === "cle" ? "key" : "lock")}<span class="sv-inj-n"><b>${h(e.name)}</b><small>${h([e.kind_label, e.login, e.mine ? "" : tr`de ${e.owner}`].filter(Boolean).join(" · "))}</small></span></button>` });
    const mine = list.filter((e) => e.mine);
    const theirs = list.filter((e) => !e.mine);
    const menu = openMenu(anchor, [
      { html: `<p class="sv-inj-aide">${tr`Le serveur tape la valeur dans la session. Ton navigateur ne la reçoit pas ; l'enregistrement note seulement le nom de l'entrée.`}</p>` },
      ...(mine.length ? [{ header: tr("Ton coffre") } as MenuItem, ...mine.map(item)] : []),
      ...(theirs.length ? [{ header: tr("Partagées avec toi") } as MenuItem, ...theirs.map(item)] : []),
      ...(list.length ? [] : [{ html: `<p class="sv-inj-aide">${tr`Aucune entrée à injecter : un identifiant ou une clé d'API de ton coffre.`}</p>` }]),
      ...(list.length > 6 ? ["sep" as const, { html: `<label class="search sv-inj-q">${ico("search", "sm")}<input type="search" placeholder="${tr`Chercher une entrée…`}" data-inj-search></label>` }] : []),
    ]);
    on(menu, "[data-inj]", "click", (_e, b) => {
      closeMenu();
      this.inject(t, Number(b.dataset.inj));
    });
    menu.addEventListener("input", (e) => {
      const q = (e.target as HTMLInputElement).value.toLowerCase().trim();
      for (const b of menu.querySelectorAll<HTMLElement>("[data-inj]")) b.hidden = !!q && !(b.dataset.injQ ?? "").includes(q);
    });
  }

  /**
   * Taper une entrée du coffre dans la session. Pendant sa commande, sous la carte du mot de passe : « Injection… »,
   * puis « appuie sur Entrée » (rien ne s'injecte une seconde fois d'un clic).
   */
  private inject(t: Tab, entry: number): void {
    if (!entry) return;
    t.send({ type: "inject", entry });
    if (t.password && t.typing?.state === "typing" && this.chatOn(t)) {
      t.injecting = "sent";
      this.paintPanel(t);
    }
    t.screen?.term.focus();
  }

  /** Copier l'empreinte vue (le bandeau de la clé d'hôte). */
  static async copy(text: string, what: string): Promise<void> {
    const ok = await copyText(text);
    toast(ok ? tr`Copié : ${what}` : tr("Le navigateur n'a pas permis de copier."), { ico: ok ? "copy" : "alert" });
  }
}
