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
 */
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
  type TerminalOut,
} from "../../api/servers";
import { mikaAvatar } from "../../mika/face";
import { $, h, on } from "../../shell/dom";
import { closeMenu, openMenu, toast, type MenuItem } from "../../shell/float";
import { ico } from "../../shell/icons";
import { confirmModal, copyText, remaining, toastFailure } from "../../shared/kit";
import { sshTypeWords } from "../coffre/view";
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
}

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
  mika: { level: ServerLevel; level_label: string; cut: boolean } | null = null;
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
      this.observer = new ResizeObserver(() => this.fit());
      this.observer.observe(this.host);
      this.fit();
      this.connect();
    } catch (err) {
      this.phase = "echec";
      this.failure = "Le terminal n'a pas pu se charger : recharge la page.";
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
    term.write(sysLine(`Connexion à ${this.name}…`));
    let ws: WebSocket;
    try {
      ws = new WebSocket(terminalUrl());
    } catch {
      this.fail("Le navigateur n'a pas pu joindre le serveur de Mika.");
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
        term?.write(f.data);
        return;
      case "host_key":
        this.phase = "cle";
        this.hostKey = f;
        term?.write(sysLine(f.state === "changee"
          ? "La clé d'hôte de cette machine a changé depuis celle que tu avais confirmée."
          : "La clé d'hôte de cette machine est inconnue du serveur : c'est la première connexion.", f.state === "changee" ? "bad" : "sys"));
        term?.write(`${f.algorithm} key fingerprint is \x1b[33m${f.fingerprint}\x1b[0m.\r\n`);
        term?.write(sysLine(f.can_confirm ? "En attente de ta confirmation…" : `Seul·e ${f.owner.name}, son propriétaire, peut la confirmer.`));
        this.owner.paint();
        return;
      case "ready":
        this.phase = "ouverte";
        this.ready = f;
        this.readyAt = Date.now();
        this.mika = f.mika;
        this.account = f.account.id;
        this.user = f.account.user;
        term?.write(sysLine(`Connecté ${f.via ? `par rebond via ${f.via.name}` : "par le serveur"} · clé d'hôte vérifiée · compte ${f.account.user}`));
        this.send({ type: "entries" });
        this.fit();
        this.owner.paint();
        this.owner.host.touched();
        if (this.owner.isActive(this)) term?.focus();
        return;
      case "entries":
        this.entries = f.items;
        if (this.menuFor?.isConnected) this.owner.injectMenu(this, this.menuFor);
        this.menuFor = null;
        return;
      case "injected":
        toast(`Injecté : « ${f.name} » · l'enregistrement note le nom, jamais la valeur`, { ico: "key", duration: 3600 });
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
        this.mika = { level: f.level, level_label: f.level_label, cut: f.cut };
        this.owner.paintPanel(this);
        return;
      case "error":
        if (this.phase === "ouverte") toast(f.message, { ico: "alert", duration: 4200 });
        else this.fail(f.message, f.code);
        return;
      case "closed":
        this.phase = "fermee";
        this.closed = f;
        term?.write(`\r\n${sysLine(`Session fermée : ${f.reason}${f.by ? ` (par ${f.by.name})` : ""}${f.exit_status !== null ? ` · code ${f.exit_status}` : ""}`)}`);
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
      this.screen?.term.write(`\r\n${sysLine("La connexion au serveur est tombée : la session s'est fermée.", "warn")}`);
      this.owner.paint();
      this.owner.host.touched();
      return;
    }
    if (code === 4401) {
      this.fail("Ta session a expiré : reconnecte-toi.");
      return;
    }
    if (code === 1008) {
      this.fail("Le serveur a refusé ce navigateur (son origine) : ouvre le client web par son adresse habituelle.");
      return;
    }
    const secure = await this.owner.host.secure();
    if (code === 4403 || !secure) {
      this.fail("Le terminal est refusé sur cette connexion : le serveur ne l'ouvre qu'en https, ou depuis le réseau local (insecure_transport).");
      return;
    }
    this.fail(`Le serveur n'a pas ouvert le terminal${code && code !== 1006 ? ` (code ${code})` : ""}.`);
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

  /** Elle passe par cette session (son rebond), et n'en est pas coupée. */
  herActive(): boolean {
    return !this.mika?.cut && (this.panel.size > 0 || this.accords.length > 0);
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

  constructor(readonly host: TerminalHost) {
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
      toast("Le terminal est refusé sur cette connexion : le serveur ne l'ouvre qu'en https, ou depuis le réseau local.", { ico: "lock", duration: 5200 });
      return null;
    }
    const m = await this.host.machine(machine);
    if (!m) {
      toast("Cette machine n'est plus à toi ni partagée avec toi.", { ico: "alert" });
      return null;
    }
    if (!m.can.connect) {
      toast("Tu ne peux pas t'y connecter.", { ico: "alert" });
      return null;
    }
    const usable = m.accounts.filter((a) => a.usable);
    const chosen = usable.find((a) => a.id === account) ?? usable[0];
    const tab = new Tab(++this.seq, m.id, m.name, m.key, chosen?.id ?? 0, chosen?.user ?? "", this);
    tab.address = `${m.host}:${m.port}`;
    tab.levelHint = m.level;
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
        body.innerHTML = `<div class="sv-term"><div class="empty sv-term-wait">${ico("terminal")}<b>Connexion…</b></div></div>`;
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
      body.innerHTML = `<div class="empty">${ico("terminal")}<b>Aucun terminal ouvert</b><p>Ouvre une machine et « Se connecter » : le serveur de Mika s'y connecte pour toi, tu n'as aucun mot de passe à taper.</p><a class="btn primary" href="${machineHash()}">Les machines</a></div>`;
      return;
    }
    const focus = tab.hasFocus();
    body.innerHTML = `<div class="sv-term">${this.tabsMarkup(tab)}${this.headMarkup(tab)}
      <div class="sv-tbody${this.panelOpen ? "" : " replie"}"><div class="sv-tmain">${this.bannerMarkup(tab)}<div class="sv-xterm-slot" data-sv-xterm></div>${this.statusMarkup(tab)}</div>${this.panelMarkup(tab)}</div></div>`;
    const slot = $<HTMLElement>("[data-sv-xterm]", body);
    slot?.replaceWith(tab.host);
    void tab.attach().then(() => {
      if (focus || (tab.phase === "ouverte" && !document.querySelector(".modal-scrim"))) tab.screen?.term.focus();
    });
  }

  /** Le panneau seul (une ligne de Mika, une demande, « Couper Mika ») et la présence de l'en-tête. */
  paintPanel(tab: Tab): void {
    if (!this.isActive(tab) || !this.body) return;
    const panel = $<HTMLElement>(".sv-mpanel", this.body);
    if (panel) panel.outerHTML = this.panelMarkup(tab);
    const presence = $<HTMLElement>("[data-sv-presence]", this.body);
    if (presence) presence.outerHTML = this.presenceMarkup(tab);
    const tabs = $<HTMLElement>(".sv-ttabs", this.body);
    if (tabs) tabs.outerHTML = this.tabsMarkup(tab);
    const scroll = $<HTMLElement>("[data-sv-mp-scroll]", this.body);
    if (scroll) scroll.scrollTop = scroll.scrollHeight;
  }

  private dot(t: Tab): string {
    if (t.phase === "cle") return '<span class="sv-tt-dot warn" title="Clé d\'hôte à confirmer"></span>';
    if (t.phase === "fermee" || t.phase === "echec") return '<span class="sv-tt-dot off" title="Fermée"></span>';
    if (t.phase === "attente") return '<span class="sv-tt-dot off" title="Connexion…"></span>';
    if (t.herActive()) return '<span class="sv-tt-dot mika" title="Mika passe par cette session"></span>';
    return '<span class="sv-tt-dot ok"></span>';
  }

  private tabsMarkup(active: Tab): string {
    return `<div class="sv-ttabs" role="tablist">${this.tabs.map((t) => {
      const on = t === active;
      return `<a class="sv-ttab${on ? " on" : ""}" role="tab" aria-selected="${on}" href="${this.hashOf(t)}">${this.dot(t)}<b>${h(t.key)}</b><span class="sv-tt-acct">${h(t.user)}</span>
        <button class="sv-tt-x" type="button" data-sv-term-close="${t.id}" title="Fermer ce terminal">${ico("x", "xs")}</button></a>`;
    }).join("")}<button class="sv-ttab-new" type="button" data-sv-term-new title="Ouvrir un terminal">${ico("plus", "sm")}</button>
      <span class="sv-ttabs-note">${ico("history", "xs")}Enregistré : l'écran et les commandes, pas tes frappes</span></div>`;
  }

  private presenceMarkup(t: Tab): string {
    const level = t.mika ? levelOf(t.mika.level) : null;
    if (t.mika?.cut) return `<button class="sv-th-mika off" type="button" data-sv-panel data-sv-presence title="Mika n'a plus cette session">${mikaAvatar("xs")}<span>Mika coupée</span></button>`;
    if (t.herActive()) {
      const n = t.accords.length ? `<b class="badge mika">${t.accords.length}</b>` : "";
      return `<button class="sv-th-mika" type="button" data-sv-panel data-sv-presence aria-pressed="${this.panelOpen}" title="Le panneau de Mika">${mikaAvatar("xs", "on")}<span>Mika · son canal</span>${n}</button>`;
    }
    return `<button class="sv-th-mika off" type="button" data-sv-panel data-sv-presence title="Le panneau de Mika">${mikaAvatar("xs")}<span>Mika${level ? ` · ${h(t.mika?.level_label || level.label)}` : ""}</span></button>`;
  }

  private headMarkup(t: Tab): string {
    const via = t.ready?.via;
    const route = via ? `par rebond via ${via.name}` : "par le serveur";
    return `<div class="sv-thead">
      <a class="sv-th-machine" href="${machineHash(t.machine)}" title="La fiche de la machine">${ico("server", "sm")}<b class="ellipsis">${h(t.name)}</b><code>${h(t.key)}</code></a>
      <button class="sv-th-chip" type="button" data-sv-term-account="${t.id}" title="Le compte de cette session">${ico("user", "xs")}<span>${h(t.user || "compte")}</span>${ico("chev-down", "xs")}</button>
      <span class="sv-th-chip route" title="La route de cette session.">${ico(via ? "link" : "server", "xs")}<span>${h(route)}</span></span>
      <span class="grow"></span>
      <button class="btn sm" type="button" data-sv-inject="${t.id}"${t.phase === "ouverte" ? "" : " disabled"} title="Le serveur tape une entrée de ton coffre dans la session ; ton navigateur ne la reçoit jamais">${ico("key", "sm")}<span class="lbl">Injecter</span>${ico("chev-down", "xs")}</button>
      ${this.presenceMarkup(t)}
      <button class="btn sm icon ghost" type="button" data-sv-full title="${this.full ? "Revenir (Échap, hors de l’écran du terminal)" : "Plein écran"}">${ico(this.full ? "shrink" : "expand", "sm")}</button></div>`;
  }

  private bannerMarkup(t: Tab): string {
    if (t.phase === "cle" && t.hostKey) {
      const k = t.hostKey;
      const changed = k.state === "changee";
      return `<div class="sv-hostkey${changed ? " changee" : ""}">
        <span class="sv-hk-ico">${ico("sv-empreinte", "lg")}</span>
        <div class="sv-hk-main"><b>${changed ? `La clé d'hôte de « ${h(t.name)} » a changé` : `Première connexion à « ${h(t.name)} »`}</b>
          <p>${changed
    ? `Elle n'est plus celle que tu avais confirmée${k.expected ? ` (<code>${h(k.expected)}</code>)` : ""}. Une machine réinstallée change de clé ; sinon, quelqu'un pourrait se faire passer pour elle. Vérifie sur la machine elle-même avant d'accepter.`
    : "Le serveur ne connaît pas encore cette machine. Vérifie que c'est bien sa clé d'hôte avant de continuer : sur la machine elle-même, <code>ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub</code> doit afficher la même empreinte."}</p>
          <div class="sv-fp"><span class="tag">${h(k.algorithm)}</span><code>${h(k.fingerprint)}</code><button class="btn xs icon ghost" type="button" data-sv-copy="${h(k.fingerprint)}" data-sv-copy-what="l'empreinte" title="Copier">${ico("copy", "xs")}</button></div>
          <p class="sv-hk-mika">${ico("sparkle", "xs")}Mika ne confirme jamais une clé d'hôte. Tant que son propriétaire ne l'a pas fait, personne ne peut joindre cette machine ; si la clé change un jour, la connexion est refusée.</p></div>
        <div class="sv-hk-act"><button class="btn" type="button" data-sv-term-close="${t.id}">Annuler</button>${k.can_confirm
    ? `<button class="btn primary" type="button" data-sv-hostkey-ok="${t.id}">${ico("check", "sm")}C'est la bonne, se connecter</button>`
    : `<span class="small">À confirmer par ${h(k.owner.name)}, son propriétaire.</span>`}</div></div>`;
    }
    if (t.phase === "echec") {
      return `<div class="sv-tstrip bad">${ico("alert", "sm")}<span class="grow">${h(t.failure ?? "Le terminal n'a pas pu s'ouvrir.")}</span><button class="btn sm" type="button" data-sv-term-again="${t.id}">${ico("refresh", "sm")}Réessayer</button></div>`;
    }
    if (t.phase === "fermee") {
      const c = t.closed;
      return `<div class="sv-tstrip">${ico("history", "sm")}<span class="grow">Session fermée${c ? ` : ${h(c.reason)}${c.by ? ` (par ${h(c.by.name)})` : ""}` : ""}. Son enregistrement est dans Sessions.</span>
        ${c?.session ? `<a class="btn sm" href="#serveurs/sessions/${c.session}">${ico("play", "sm")}Rejouer</a>` : ""}<button class="btn sm" type="button" data-sv-term-again="${t.id}">${ico("terminal", "sm")}Se reconnecter</button></div>`;
    }
    return "";
  }

  private statusMarkup(t: Tab): string {
    const address = t.address ? `<span>${h(t.address)}</span>` : "";
    if (t.phase === "cle") return `<div class="sv-tstatus">${address}<span>${ico("sv-empreinte", "xs")}clé d'hôte à confirmer</span><span>rien n'est encore enregistré</span></div>`;
    if (t.phase !== "ouverte" || !t.ready) return `<div class="sv-tstatus"><span>${t.phase === "attente" ? "connexion…" : "hors ligne"}</span></div>`;
    const k: HostKey | null = t.ready.host_key;
    const keep = this.host.keep();
    const kept = keep ? `écran gardé ${keep.screens} jours, commandes ${keep.sessions >= 365 && keep.sessions % 365 === 0 ? (keep.sessions === 365 ? "un an" : `${keep.sessions / 365} ans`) : `${keep.sessions} jours`}` : "écran et commandes enregistrés";
    const size = t.screen ? `${t.screen.term.cols} × ${t.screen.term.rows}` : "";
    return `<div class="sv-tstatus">${address}<span>${ico("shield-check", "xs")}clé d'hôte ${h(sshTypeWords(k?.algorithm ?? "").toUpperCase())} vérifiée</span>${size ? `<span>${size}</span>` : ""}
      <span>session depuis ${h(hhmm(t.readyAt))}</span><span>${ico("history", "xs")}${h(kept)}</span></div>`;
  }

  private lineMarkup(l: PanelLine & { seen: number }): string {
    const tag = !l.done ? '<span class="tag accent">en cours</span>'
      : `<span class="tag ${l.exit_status ? "danger" : "ok"}">${l.exit_status ?? 0}</span>`;
    const thirty = l.grant === "trente" ? '<span class="tag mika" title="Pendant les 30 min accordées">30 min</span>' : "";
    return `<div class="sv-mc"><div class="sv-mc-h"><time>${h(hhmm(l.seen))}</time><code class="ellipsis">${h(l.text)}</code>${thirty}${tag}</div>
      ${l.output ? `<pre class="sv-mc-out">${h(l.output)}</pre>` : ""}</div>`;
  }

  private accordMarkup(t: Tab, a: Accord): string {
    const sensitive = a.capability === "bastion.sensitive";
    const busy = t.deciding.has(a.id);
    const exp = a.expires ? `<span class="ap-exp">expire ${h(remaining(a.expires, Date.now()))}</span>` : "";
    const buttons = a.mine
      ? `<div class="sv-ap-btns"><button class="btn sm" type="button" data-sv-accord="refuse" data-sv-accord-id="${a.id}" data-sv-tab="${t.id}"${busy ? " disabled" : ""}>Refuser</button>${a.choices.includes("trente")
        ? `<button class="btn sm" type="button" data-sv-accord="trente" data-sv-accord-id="${a.id}" data-sv-tab="${t.id}"${busy ? " disabled" : ""}>${ico("clock", "sm")}Accorder 30 min</button>` : ""}<button class="btn sm primary" type="button" data-sv-accord="accept" data-sv-accord-id="${a.id}" data-sv-tab="${t.id}"${busy ? " disabled" : ""}>${ico("check", "sm")}Accorder</button></div>`
      : `<p class="small muted">C'est la propriétaire ou le propriétaire de la machine qui décide.</p>`;
    const help = sensitive
      ? "C'est une commande sensible : elle passe toujours par une carte, même quand Mika est « Seule » et même pendant 30 min accordées."
      : `La commande part sur son canal, à côté de ton shell : elle ne tape pas dans ton terminal.${a.choices.includes("trente") ? ` « Accorder 30 min » laisse passer ses commandes sur ${h(a.machine.name)} pendant 30 min, sauf les commandes sensibles.` : ""}`;
    return `<div class="approval sv-ap"><div class="ap-line">${ico("shield")}<div class="ap-main"><b>${h(accordVerb(a.op))}</b><code class="sv-ap-cmd">${h(accordCommand(a.text))}</code>
        <span class="ap-meta">sur ${h(t.key)} · ${sensitive ? "commande sensible · " : ""}${exp}</span></div></div>
      ${buttons}
      <details class="ap-more"><summary>${ico("chev-right", "xs")}Ce que ça fait</summary>
        <pre class="ap-raw">${h(a.text)}</pre><p class="ap-help">${help} La même carte est dans le chat : y répondre suffit.</p></details></div>`;
  }

  panelMarkup(t: Tab): string {
    const level = t.mika ? levelOf(t.mika.level) : t.levelHint ? levelOf(t.levelHint) : null;
    const active = t.herActive();
    if (!this.panelOpen) {
      return `<aside class="sv-mpanel replie"><button class="sv-mp-rail" type="button" data-sv-panel title="Ouvrir le panneau de Mika">${mikaAvatar("sm", active ? "on" : undefined)}${t.accords.length ? `<b class="badge mika">${t.accords.length}</b>` : ""}<span>Mika</span>${ico("chev-left", "xs")}</button></aside>`;
    }
    const lines = [...t.panel.values()].map((l) => this.lineMarkup(l)).join("");
    let body: string;
    if (t.phase === "fermee" || t.phase === "echec") {
      body = `<div class="sv-mp-vide">${ico("history")}<b>${t.phase === "fermee" ? "Session fermée" : "Pas de session"}</b><p>${t.phase === "fermee" ? "Ce que Mika y a fait en passant par elle est dans son enregistrement, avec le reste." : "La connexion n'a pas abouti : Mika n'a rien pu faire par elle."}</p></div>${lines}`;
    } else if (!t.mika || t.phase !== "ouverte") {
      body = `<div class="sv-mp-vide">${ico("terminal")}<b>Pas encore de session</b><p>Une fois la session ouverte, ce que Mika fait sur cette machine en passant par elle s'affichera ici.</p></div>${lines}`;
    } else if (!connects(t.mika.level)) {
      body = `<div class="sv-mp-vide">${ico("eye")}<b>Elle ne travaille pas sur cette machine</b><p>Son niveau ici est « ${h(t.mika.level_label || level?.label || "")} ». ${h(level?.says ?? "")}</p><a class="btn sm" href="${machineHash(t.machine, "acces")}">${ico("sliders", "sm")}Son niveau</a></div>`;
    } else if (t.mika.cut) {
      body = `${lines}<div class="sv-mp-coupee">${ico("sv-ciseaux")}<div><b>Coupée</b><p>Elle n'a plus ta session : ce qu'elle attendait par là est refusé, elle le saura dans le chat.</p></div><button class="btn sm" type="button" data-sv-mika-back="${t.id}">Lui rendre ta session</button></div>`;
    } else if (!lines && !t.accords.length) {
      body = `<div class="sv-mp-vide">${ico("terminal")}<b>Rien pour l'instant</b><p>Son niveau ici est « ${h(t.mika.level_label || level?.label || "")} ». Si elle travaille sur ${h(t.key)} pendant que ce terminal est ouvert, elle passera par ta session, sur son propre canal : ses commandes et leurs sorties s'afficheront ici.</p></div>`;
    } else {
      body = `${lines}${t.accords.map((a) => this.accordMarkup(t, a)).join("")}`;
    }
    const sub = t.mika?.cut ? "coupée de ta session" : active ? "rebond sur ta session · son canal, à côté de ton shell" : `sur ${h(t.key)} : ${h(t.mika?.level_label || level?.label || "…")}`;
    const foot = t.phase === "ouverte" && t.mika && connects(t.mika.level) && !t.mika.cut
      ? `<div class="sv-mp-foot"><button class="btn sm danger" type="button" data-sv-mika-cut="${t.id}">${ico("sv-ciseaux", "sm")}Couper Mika</button><span class="small muted">Elle perd ta session tout de suite ; son rebond tombe aussi quand tu fermes ce terminal.</span></div>`
      : "";
    return `<aside class="sv-mpanel"><div class="sv-mp-head">${mikaAvatar("sm", active ? "on" : undefined)}<div class="grow"><b>Mika</b><small>${sub}</small></div>
        <button class="btn icon ghost sm" type="button" data-sv-panel title="Replier">${ico("chev-right", "sm")}</button></div>
      <div class="sv-mp-scroll" data-sv-mp-scroll>${t.mika ? `<p class="sv-mp-niv">Niveau sur ${h(t.key)} : <span class="sv-lvl n-${h(t.mika.level)}">${ico(level?.icon ?? "eye", "xs")}${h(t.mika.level_label || level?.label || "")}</span> · <a href="${machineHash(t.machine, "acces")}">Voir</a></p>` : ""}${body}</div>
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
      t.screen?.term.write(sysLine("Clé d'hôte confirmée par toi : gardée pour les prochaines connexions."));
      toast("Clé d'hôte confirmée et gardée : les prochaines connexions la vérifient", { ico: "shield-check", duration: 3600 });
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
      toast("Elle peut de nouveau passer par ta session", { mika: true });
    });
    on(section, "[data-sv-accord]", "click", (_e, b) => {
      const t = this.tabOf(b.dataset.svTab);
      const a = t?.accords.find((x) => x.id === Number(b.dataset.svAccordId));
      if (t && a) void this.decide(t, a, b.dataset.svAccord as AccordDecision);
    });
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
        title: `Fermer la session sur ${t.key}`,
        text: `La session se ferme et son enregistrement s'arrête.${t.herActive() ? " Mika, qui y passe, perd son canal avec elle : ce qu'elle attendait par là est refusé." : ""}`,
        ok: "Fermer", danger: true,
      });
      if (!ok) return;
      toast(`Session fermée · ${durationWords(Date.now() - t.readyAt)} · enregistrée`, { ico: "history" });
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
      title: "Couper Mika",
      text: `Elle perd ta session sur ${t.key} tout de suite : ce qu'elle attendait par là est refusé, et elle ne pourra plus y passer tant que ce terminal est ouvert. Ce qu'elle a déjà fait reste dans l'enregistrement.`,
      ok: "Couper Mika", danger: true,
    });
    if (!ok) return;
    t.send({ type: "mika", cut: true });
    toast("Mika coupée de ta session", { ico: "x" });
  }

  private async decide(t: Tab, a: Accord, decision: AccordDecision): Promise<void> {
    t.deciding.add(a.id);
    this.paintPanel(t);
    try {
      await decideAccord(a.id, decision, a.digest);
      toast({
        accept: "Accordé : la commande part sur son canal",
        trente: `Accordé pour 30 min sur ${a.machine.name}, jusqu'à ${hhmm(Date.now() + 30 * 60_000)} (sauf les commandes sensibles)`,
        refuse: "Refusé : rien n'est parti",
      }[decision], { ico: decision === "refuse" ? "x" : "check", mika: decision !== "refuse" });
      this.host.touched();
    } catch (err) {
      t.deciding.delete(a.id);
      this.paintPanel(t);
      toastFailure(err);
    }
  }

  private newMenu(anchor: HTMLElement): void {
    const list = this.host.connectable();
    const items: MenuItem[] = [{ header: "Ouvrir un terminal" },
      ...list.map((m): MenuItem => ({ label: `${m.name} · ${m.key}`, icon: m.pending ? "alert" : "server", action: () => void this.connect(m.id, { fresh: true }) }))];
    if (list.length === 0) items.push({ html: '<p class="sv-inj-aide">Aucune machine où tu peux te connecter.</p>' });
    openMenu(anchor, items, { align: "left" });
  }

  private async accountMenu(t: Tab, anchor: HTMLElement): Promise<void> {
    const m = await this.host.machine(t.machine);
    if (!m || !anchor.isConnected) return;
    const usable = m.accounts.filter((a) => a.usable);
    openMenu(anchor, [{ header: "Ouvrir avec le compte" }, ...usable.map((a): MenuItem => ({
      label: `${a.user}${a.people_only ? " · réservé aux personnes" : ""}`, icon: a.entry.kind === "ssh" ? "key" : "lock",
      checked: a.id === t.account,
      action: () => {
        if (a.id === t.account) return;
        toast(`Une autre session s'ouvre, en ${a.user} ; celle-ci reste ouverte.`, { ico: "user" });
        void this.connect(t.machine, { fresh: true, account: a.id });
      },
    }))]);
  }

  /** Injecter : les entrées du coffre qu'on peut taper dans la session. La valeur ne passe jamais par le navigateur. */
  injectMenu(t: Tab, anchor: HTMLElement): void {
    const list = t.entries ?? [];
    const item = (e: InjectEntry) => ({ html: `<button class="mi sv-inj-mi" type="button" data-inj="${e.id}" data-inj-q="${h(`${e.name} ${e.login} ${e.owner}`.toLowerCase())}">${ico(e.kind === "cle" ? "key" : "lock")}<span class="sv-inj-n"><b>${h(e.name)}</b><small>${h([e.kind_label, e.login, e.mine ? "" : `de ${e.owner}`].filter(Boolean).join(" · "))}</small></span></button>` });
    const mine = list.filter((e) => e.mine);
    const theirs = list.filter((e) => !e.mine);
    const menu = openMenu(anchor, [
      { html: '<p class="sv-inj-aide">Le serveur tape la valeur dans la session. Ton navigateur ne la reçoit pas ; l\'enregistrement note seulement le nom de l\'entrée.</p>' },
      ...(mine.length ? [{ header: "Ton coffre" } as MenuItem, ...mine.map(item)] : []),
      ...(theirs.length ? [{ header: "Partagées avec toi" } as MenuItem, ...theirs.map(item)] : []),
      ...(list.length ? [] : [{ html: '<p class="sv-inj-aide">Aucune entrée à injecter : un identifiant ou une clé d\'API de ton coffre.</p>' }]),
      ...(list.length > 6 ? ["sep" as const, { html: `<label class="search sv-inj-q">${ico("search", "sm")}<input type="search" placeholder="Chercher une entrée…" data-inj-search></label>` }] : []),
    ]);
    on(menu, "[data-inj]", "click", (_e, b) => {
      closeMenu();
      t.send({ type: "inject", entry: Number(b.dataset.inj) });
      t.screen?.term.focus();
    });
    menu.addEventListener("input", (e) => {
      const q = (e.target as HTMLInputElement).value.toLowerCase().trim();
      for (const b of menu.querySelectorAll<HTMLElement>("[data-inj]")) b.hidden = !!q && !(b.dataset.injQ ?? "").includes(q);
    });
  }

  /** Copier l'empreinte vue (le bandeau de la clé d'hôte). */
  static async copy(text: string, what: string): Promise<void> {
    const ok = await copyText(text);
    toast(ok ? `Copié : ${what}` : "Le navigateur n'a pas permis de copier.", { ico: ok ? "copy" : "alert" });
  }
}
