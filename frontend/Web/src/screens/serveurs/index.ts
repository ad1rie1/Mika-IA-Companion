/**
 * L'écran « Serveurs » (ADR 0331–0334) : tes machines et celles qu'on te partage, par l'API par personne
 * (`backend/docs/protocole-moi/serveurs.md`). La forme est celle de la maquette validée (`maquette/ecrans/serveurs*.js`,
 * `docs/serveurs.md`) :
 *
 * - **Machines** : la liste, « À voir » (un accord qui attend, une procédure proposée, une clé d'hôte à confirmer), puis
 *   la fiche d'une machine en quatre onglets — Aperçu, Sessions (et la recherche dans les commandes), Procédures, Accès ;
 * - **Sessions** : toutes celles que tu peux relire, et le lecteur (`player.ts`) ;
 * - **Terminal** : un vrai xterm par onglet (`terminal.ts`), sur le WebSocket du terminal ; pour une opératrice, son
 *   panneau « Mika » est le fil de travail de la machine (ADR 0343, `strandPanel.ts`), sur la connexion du chat que
 *   `main.ts` passe par `bind`.
 *
 * Les fenêtres (déclarer une machine, ses comptes, générer ou importer une clé SSH, partager, une procédure) sont dans
 * `dialogs.ts` ; le dessin, pur, dans `view.ts`. Le direct (ADR 0308) : le sujet `serveurs` (des numéros de machine)
 * relit la liste, les demandes et ce que montre la fiche ouverte.
 */
import { many, quoted, tr } from "../../lang/tr";
import {
  closeSession,
  deleteAccount,
  deleteMachine,
  deleteProcedure,
  dropSensitive,
  editMachine,
  fetchAccords,
  fetchMachine,
  fetchProcedure,
  fetchRelays,
  fetchServers,
  fetchSessions,
  forgetHostKey,
  launchProcedure,
  quitMachine,
  removeSensitive,
  searchCommands,
  setMachineLevel,
  shareMachine,
  unshareMachine,
  validateProcedure,
  withdrawProcedure,
  type Accord,
  type CommandsPage,
  type MachineDetail,
  type ProcedureReply,
  type Relay,
  type ServerLevel,
  type ServerShareLevel,
  type ServersSummary,
  type SessionsPage,
} from "../../api/servers";
import { Freshness, live, OneAtATime, pageShown, type Changed } from "../../live/live";
import type { WebSocketClient } from "../../network/WebSocketClient";
import { $, on } from "../../shell/dom";
import { openMenu, toast, type MenuItem } from "../../shell/float";
import { ico } from "../../shell/icons";
import type { PaletteEntry } from "../../shell/palette";
import type { ScreenContext, ScreenDef, Shell } from "../../shell/shell";
import { Cached, CachedMap, confirmModal, copyText, errorBlock, loadingBlock, newNonce, toastFailure } from "../../shared/kit";
import * as store from "../../shared/store";
import { openAccountForm, openGenerateKey, openMachineForm, openProcedureForm, openProcedureHour, openSensitiveAdd, openShare } from "./dialogs";
import { Player } from "./player";
import { StrandPanel } from "./strandPanel";
import { Terminals } from "./terminal";
import {
  accessMarkup,
  ficheHead,
  foundMarkup,
  hostKeyPending,
  machineSessionsMarkup,
  machinesMarkup,
  overviewMarkup,
  proceduresMarkup,
  sessionsListMarkup,
  sessionsPaneMarkup,
  sessionTools,
  shownProcedure,
  sideMarkup,
  whoChoices,
  type MachineFilter,
  type WhoFilter,
} from "./view";
import { ID, levelOf, machineHash, readRoute, relayRoute, routesToSave, sessionHash, terminalHash, type ServersRoute } from "./words";

/** Une page de sessions ; « Plus anciennes » en ajoute une. */
const SESSIONS_PAGE = 100;
/** Les dernières commandes de l'Aperçu. */
const ACTIVITY = 20;
const SEARCH_DELAY_MS = 300;

class ServeursScreen {
  private body: HTMLElement | null = null;
  private route: ServersRoute = readRoute(null, null);
  private readonly summary = new Cached<ServersSummary>(() => fetchServers(), 15_000);
  private readonly accords = new Cached<{ items: Accord[] }>(() => fetchAccords(), 15_000);
  /** Ses relais (ADR 0392), à choisir comme route d'une de ses machines. */
  private readonly relays = new Cached<{ items: Relay[] }>(() => fetchRelays(), 15_000);
  private readonly machines = new CachedMap<MachineDetail>((id) => fetchMachine(Number(id)), 15_000);
  private readonly procedures = new CachedMap<ProcedureReply>((id) => fetchProcedure(Number(id)), 15_000);
  private readonly activity = new CachedMap<CommandsPage>((id) => searchCommands("", { machine: Number(id), limit: ACTIVITY }), 15_000);
  /** Les sessions d'une machine (`<n>|<combien>`), ou toutes (`0|<combien>`). */
  private readonly sessionLists = new CachedMap<SessionsPage>((key) => {
    const [machine, limit] = key.split("|").map(Number);
    return fetchSessions(machine ? { machine, limit } : { limit });
  }, 15_000);
  private sessionsLimit = SESSIONS_PAGE;
  /** Le filtre de la liste des machines et sa recherche (locale). */
  private filter: MachineFilter = "toutes";
  private mq = "";
  /** La recherche dans les commandes, et qui. */
  private q = "";
  private who: WhoFilter = "tous";
  private found: { key: string; page: CommandsPage | null } = { key: "", page: null };
  private searchTimer = 0;
  private searchSeq = 0;
  private readonly terminals: Terminals;
  /** Le fil de chaque machine (ADR 0343) : pour une opératrice seulement, les autres gardent le panneau d'avant. */
  readonly chat: StrandPanel | null;
  private readonly player: Player;
  private readonly reading = new OneAtATime(() => this.reread());
  private readonly fresh = new Freshness(() => this.open() && pageShown(), () => void this.reading.run());

  constructor(
    private readonly shell: Shell,
    hooks: ServeursHooks,
  ) {
    live.onChange("serveurs", (changed) => this.changed(changed));
    this.chat = shell.user.operator ? new StrandPanel({ changed: (machine, what) => this.terminals.threadChanged(machine, what) }) : null;
    this.terminals = new Terminals({
      go: (hash) => this.shell.go(hash),
      machine: async (id) => {
        const c = this.machines.get(String(id));
        await c.load();
        return c.value;
      },
      secure: async () => (await this.summary.load())?.secure ?? true,
      keep: () => this.keep(),
      connectable: () => (this.summary.value?.machines ?? []).filter((m) => m.can.connect).map((m) => ({ id: m.id, name: m.name, key: m.key, pending: hostKeyPending(m) })),
      touched: () => this.touched(),
      chat: this.chat,
      openStrand: (id) => hooks.openStrand(id),
    });
    this.player = new Player({ go: (hash) => this.shell.go(hash), keep: () => this.keep(), touched: () => this.touched() });
    // quitter le terminal en plein écran par l'adresse : la barre du haut revient
    addEventListener("hashchange", () => {
      if (!location.hash.startsWith(`#${ID}/terminal`)) this.terminals.leave();
      if (!/^#serveurs\/sessions\/\d/.test(location.hash)) this.player.leave();
    });
  }

  def(): ScreenDef {
    return {
      id: ID,
      title: tr("Serveurs"),
      icon: "server",
      tabs: [{ id: "machines", title: tr("Machines") }, { id: "sessions", title: tr("Sessions") }, { id: "terminal", title: tr("Terminal") }],
      defaultTab: "machines",
      subtitle: () => this.subtitle(),
      actions: (ctx) => (ctx.tab === "terminal"
        ? `<button class="btn" type="button" data-sv-term-new>${ico("plus", "sm")}<span class="lbl">${tr`Nouveau terminal`}</span></button>`
        : `<button class="btn" type="button" data-sv-generate>${ico("key", "sm")}<span class="lbl">${tr`Générer une clé SSH`}</span></button>
          <button class="btn primary" type="button" data-sv-declare>${ico("plus", "sm")}<span class="lbl">${tr`Déclarer une machine`}</span></button>`),
      mount: (section) => this.mount(section),
      render: (body, ctx) => this.render(body, ctx),
      search: () => this.searchEntries(),
    };
  }

  private subtitle(): string {
    const s = this.summary.value;
    if (!s) return "";
    if (!s.machines.length) return tr("aucune machine");
    const open = s.machines.reduce((n, m) => n + m.opened.length, 0);
    return tr`${s.machines.length} machine${many(s.machines.length) ? "s" : ""}${open ? tr` · ${open} session${many(open) ? "s" : ""} ouverte${many(open) ? "s" : ""}` : ""}`;
  }

  /** La pastille : ce qui attend de toi (« À voir »). */
  private keep(): { sessions: number; screens: number } | null {
    const k = store.serversSettings.value?.keep;
    return k ? { sessions: k.sessions_days, screens: k.screens_days } : null;
  }

  // ── Les lectures ───────────────────────────────────────────────────

  private open(): boolean {
    return this.shell.ctx?.screen === ID && !!this.body?.isConnected;
  }

  private changed(changed: Changed): void {
    this.summary.invalidate();
    this.accords.invalidate();
    this.relays.invalidate();
    if (changed === null) {
      this.machines.invalidate();
      this.activity.invalidate();
    } else {
      for (const id of changed) {
        this.machines.invalidate(id);
        this.activity.invalidate(id);
      }
    }
    this.procedures.invalidate();
    this.sessionLists.invalidate();
    this.found.key = "";
    this.fresh.touch(() => void this.reading.run());
  }

  /** Après un geste d'ici (une session fermée, une demande décidée) : tout ce qui en dépend se relit. */
  private touched(): void {
    this.changed(null);
  }

  private async reread(): Promise<void> {
    await this.ensure(true);
  }

  /** Ce que montre la route : la liste, la fiche ouverte et son onglet, les sessions. */
  private caches(): Array<Cached<unknown>> {
    const r = this.route;
    const out: Array<Cached<unknown>> = [this.summary, this.accords];
    if (r.view === "machines" && r.machine !== null) {
      out.push(this.machines.get(String(r.machine)));
      if (r.tab === "apercu") out.push(this.activity.get(String(r.machine)));
      if (r.tab === "sessions") out.push(this.sessionLists.get(`${r.machine}|${this.sessionsLimit}`));
      if (r.tab === "acces") out.push(this.relays);
    }
    if (r.view === "sessions" && r.session === null) out.push(this.sessionLists.get(`0|${this.sessionsLimit}`));
    return out;
  }

  private async ensure(force = false): Promise<void> {
    const before = this.stamp();
    const settings = store.serversSettings.load();
    await Promise.all(this.caches().map((c) => c.load(force)));
    // la procédure montrée : son historique, une fois la fiche lue
    const p = this.shownProcedureId();
    if (p) await this.procedures.get(String(p)).load(force);
    if (this.q.trim() && this.found.key !== this.searchKey()) await this.search();
    await settings;
    if (!this.open()) return;
    this.shell.refreshHead();
    if (this.stamp() !== before || force) this.repaint();
  }

  private stamp(): string {
    const p = this.shownProcedureId();
    return [...this.caches().map((c) => c.version), p ? this.procedures.get(String(p)).version : 0, store.serversSettings.version].join("|");
  }

  private shownProcedureId(): number | null {
    const r = this.route;
    if (r.view !== "machines" || r.machine === null || r.tab !== "procedures") return null;
    const m = this.machines.get(String(r.machine)).value;
    return m ? shownProcedure(m, r.procedure)?.id ?? null : null;
  }

  private searchKey(): string {
    const r = this.route;
    return `${r.view === "machines" ? r.machine ?? 0 : 0}|${this.q.trim()}`;
  }

  /** La recherche dans les commandes (sur la machine ouverte, ou partout). */
  private async search(): Promise<void> {
    const q = this.q.trim();
    const key = this.searchKey();
    if (!q) {
      this.found = { key: "", page: null };
      return;
    }
    const seq = ++this.searchSeq;
    this.found = { key, page: null };
    const r = this.route;
    try {
      const page = await searchCommands(q, r.view === "machines" && r.machine !== null ? { machine: r.machine, limit: 100 } : { limit: 100 });
      if (seq !== this.searchSeq) return;
      this.found = { key, page };
    } catch (err) {
      if (seq !== this.searchSeq) return;
      this.found = { key, page: { items: [], more: false, offset: 0, q } };
      toastFailure(err);
    }
  }

  // ── Le rendu ───────────────────────────────────────────────────────

  private render(body: HTMLElement, ctx: ScreenContext): void {
    this.body = body;
    const r = readRoute(ctx.tab, ctx.item);
    const was = this.route;
    if (was.view === "terminal" && r.view !== "terminal") this.terminals.leave();
    if (was.view === "sessions" && was.session !== null && !(r.view === "sessions" && r.session !== null)) this.player.leave();
    // une autre machine, une autre vue : la recherche et le filtre « qui » repartent de zéro
    if (r.view !== was.view || r.machine !== was.machine) {
      this.q = "";
      this.who = "tous";
      this.found = { key: "", page: null };
      this.sessionsLimit = SESSIONS_PAGE;
    }
    this.route = r;
    if (!this.fresh.back()) this.fresh.fresh();
    this.repaint();
    void this.ensure();
  }

  private repaint(): void {
    const body = this.body;
    if (!body?.isConnected || !this.open()) return;
    const r = this.route;
    if (r.view === "terminal") {
      this.terminals.render(body, r.machine, r.nth);
      return;
    }
    if (r.view === "sessions" && r.session !== null) {
      this.player.render(body, r.session, r.at, r.atMs);
      return;
    }
    const s = this.summary.value;
    if (!s) {
      body.innerHTML = this.summary.error ? errorBlock(this.summary.error, tr("Impossible de lire tes machines")) : loadingBlock();
      return;
    }
    const focus = this.focused(body);
    const now = Date.now();
    if (r.view === "sessions") body.innerHTML = this.sessionsView(now);
    else if (r.machine !== null) body.innerHTML = this.ficheView(s, r.machine, now);
    else body.innerHTML = machinesMarkup(s, this.accords.value?.items ?? [], this.filter, this.mq, now);
    this.refocus(body, focus);
  }

  /** La saisie qui a le focus (une recherche), pour la lui rendre après le dessin. */
  private focused(body: HTMLElement): { sel: string; pos: number } | null {
    const el = document.activeElement as HTMLInputElement | null;
    if (!el || !body.contains(el)) return null;
    if (el.matches("[data-sv-mq]")) return { sel: "[data-sv-mq]", pos: el.selectionStart ?? el.value.length };
    if (el.matches("[data-sv-q]")) return { sel: "[data-sv-q]", pos: el.selectionStart ?? el.value.length };
    return null;
  }

  private refocus(body: HTMLElement, focus: { sel: string; pos: number } | null): void {
    if (!focus) return;
    const el = $<HTMLInputElement>(focus.sel, body);
    if (!el) return;
    el.focus();
    el.setSelectionRange(focus.pos, focus.pos);
  }

  private sessionsView(now: number): string {
    const c = this.sessionLists.get(`0|${this.sessionsLimit}`);
    const items = c.value?.items ?? [];
    const tools = sessionTools(this.q, this.who, whoChoices(items, true));
    const list = c.value ? this.listOrFound(items, now, true, false) : c.error ? errorBlock(c.error, tr("Impossible de lire les sessions")) : loadingBlock();
    return sessionsPaneMarkup(tools, list, !this.q.trim() && !!c.value?.more, this.keep());
  }

  private listOrFound(items: SessionsPage["items"], now: number, withMachine: boolean, scoped: boolean, never = false): string {
    if (this.q.trim()) return foundMarkup(this.found.key === this.searchKey() ? this.found.page?.items ?? null : null, this.q.trim(), this.who, now, scoped, this.keep());
    const owners = new Set((this.summary.value?.machines ?? []).filter((m) => m.mine || m.can.close_sessions).map((m) => m.id));
    return sessionsListMarkup(items, this.who, now, { withMachine, canClose: (s) => owners.has(s.machine.id), never });
  }

  private ficheView(s: ServersSummary, id: number, now: number): string {
    const c = this.machines.get(String(id));
    const m = c.value;
    if (!m) {
      const inner = c.error ? errorBlock(c.error, tr("Cette machine n'est plus à toi ni partagée avec toi")) : loadingBlock();
      return `<div class="split sv-split">${sideMarkup(s, id)}<section class="pane sv-fiche"><div class="pane-scroll">${inner}</div></section></div>`;
    }
    const r = this.route;
    const lists = this.sessionLists.get(`${id}|${this.sessionsLimit}`);
    const count = lists.value?.items.length ? `${lists.value.items.length}${lists.value.more ? "+" : ""}` : "";
    const mineOpen = s.open.some((o) => o.machine.id === id);
    let inner: string;
    if (r.tab === "sessions") {
      const items = lists.value?.items ?? [];
      const tools = sessionTools(this.q, this.who, whoChoices(items, m.mine));
      const list = lists.value ? this.listOrFound(items, now, false, true, !m.last_session && !m.open_sessions.length) : lists.error ? errorBlock(lists.error) : loadingBlock();
      inner = machineSessionsMarkup(m, tools, list, !this.q.trim() && lists.value?.more === true);
    } else if (r.tab === "procedures") {
      const p = shownProcedure(m, r.procedure);
      const runs = p ? this.procedures.get(String(p.id)).value?.runs ?? null : null;
      inner = proceduresMarkup(m, r.procedure, runs, now);
    } else if (r.tab === "acces") inner = accessMarkup(m, now, this.relays.value?.items ?? null);
    else inner = overviewMarkup(m, this.activity.get(String(id)).value?.items ?? null, now);
    return `<div class="split sv-split">${sideMarkup(s, id)}<section class="pane sv-fiche">${ficheHead(m, r.tab, mineOpen, count)}<div class="pane-scroll" data-sv-fiche>${inner}</div></section></div>`;
  }

  /** La liste seule (la recherche qui revient), sans toucher la saisie. */
  private paintList(): void {
    const body = this.body;
    const slot = body && $<HTMLElement>("[data-sv-slist]", body);
    if (!slot) {
      this.repaint();
      return;
    }
    const r = this.route;
    const now = Date.now();
    if (r.view === "sessions") {
      slot.innerHTML = this.listOrFound(this.sessionLists.get(`0|${this.sessionsLimit}`).value?.items ?? [], now, true, false);
    } else if (r.machine !== null) {
      const m = this.machines.get(String(r.machine)).value;
      slot.innerHTML = this.listOrFound(this.sessionLists.get(`${r.machine}|${this.sessionsLimit}`).value?.items ?? [], now, false, true, !!m && !m.last_session && !m.open_sessions.length);
    }
    const more = body && $<HTMLElement>(".sv-more", body);
    if (more) more.hidden = !!this.q.trim();
  }

  // ── Les gestes ─────────────────────────────────────────────────────

  private machine(): MachineDetail | null {
    const r = this.route;
    return r.machine !== null ? this.machines.get(String(r.machine)).value : null;
  }

  /** Après une écriture : la fiche (rendue par la réponse, s'il y en a une) et la liste. */
  private wrote(m?: MachineDetail): void {
    if (m) this.machines.get(String(m.id)).put(m);
    this.summary.invalidate();
    this.accords.invalidate();
    this.procedures.invalidate();
    if (!m) this.machines.invalidate();
    void this.ensure(true);
  }

  private mount(section: HTMLElement): void {
    this.terminals.mount(section);
    this.player.mount(section);
    on(section, "[data-sv-href]", "click", (e, row) => {
      if ((e.target as Element).closest("a, button, input, label")) return;
      this.shell.go(row.dataset.svHref ?? "");
    });
    section.addEventListener("keydown", (e) => {
      const row = (e.target as Element).closest<HTMLElement>("[data-sv-href]");
      if (row && e.key === "Enter" && e.target === row) this.shell.go(row.dataset.svHref ?? "");
    });
    on(section, "[data-sv-connect]", "click", (_e, b) => void this.terminals.connect(Number(b.dataset.svConnect)));
    on(section, "[data-sv-declare]", "click", () => void this.machineForm(null));
    on(section, "[data-sv-edit]", "click", () => void this.machineForm(this.machine()));
    on(section, "[data-sv-generate]", "click", () => openGenerateKey({ secure: this.summary.value?.secure, done: () => store.serversSettings.invalidate() }));
    on(section, "[data-sv-more]", "click", (_e, b) => this.moreMenu(b));
    on(section, "[data-sv-close-session]", "click", (_e, b) => void this.closeOther(Number(b.dataset.svCloseSession), b.dataset.svWho ?? ""));
    on(section, "[data-sv-try]", "click", (_e, b) => {
      this.q = b.dataset.svTry ?? "";
      const input = $<HTMLInputElement>("[data-sv-q]", section);
      if (input) input.value = this.q;
      this.found = { key: "", page: null };
      this.paintList();
      void this.search().then(() => this.paintList());
    });
    on(section, "[data-sv-more-sessions]", "click", () => {
      this.sessionsLimit += SESSIONS_PAGE;
      void this.ensure();
    });
    // les procédures
    on(section, "[data-sv-proc-new]", "click", () => {
      const m = this.machine();
      if (m) openProcedureForm(m, null, (id) => this.procedureDone(m.id, id));
    });
    on(section, "[data-sv-proc-edit]", "click", (_e, b) => {
      const m = this.machine();
      const p = m?.procedures.find((x) => x.id === Number(b.dataset.svProcEdit));
      if (m && p) openProcedureForm(m, p, (id) => this.procedureDone(m.id, id));
    });
    on(section, "[data-sv-proc-validate]", "click", (_e, b) => void this.validate(Number(b.dataset.svProcValidate), false));
    on(section, "[data-sv-proc-validate-launch]", "click", (_e, b) => void this.validate(Number(b.dataset.svProcValidateLaunch), true));
    on(section, "[data-sv-proc-launch]", "click", (_e, b) => void this.launch(Number(b.dataset.svProcLaunch)));
    on(section, "[data-sv-proc-refuse]", "click", (_e, b) => void this.refuseProcedure(Number(b.dataset.svProcRefuse)));
    on(section, "[data-sv-proc-more]", "click", (_e, b) => this.procedureMenu(b, Number(b.dataset.svProcMore)));
    // l'accès
    on(section, "[data-sv-account-new]", "click", () => {
      const m = this.machine();
      if (m) openAccountForm(m, null, () => this.wrote());
    });
    on(section, "[data-sv-account-edit]", "click", (_e, b) => {
      const m = this.machine();
      const a = m?.accounts.find((x) => x.id === Number(b.dataset.svAccountEdit));
      if (m && a) openAccountForm(m, a, () => this.wrote());
    });
    on(section, "[data-sv-account-drop]", "click", (_e, b) => void this.dropAccount(Number(b.dataset.svAccountDrop), b.dataset.svUser ?? ""));
    on(section, "[data-sv-route]", "change", () => void this.saveRoutes(section));
    // choisir un relais, c'est vouloir passer par lui
    on(section, "[data-sv-relay]", "change", (_e, select) => {
      const box = select.closest(".sv-route")?.querySelector<HTMLInputElement>("[data-sv-route]");
      if (!box) return;
      box.dataset.svRoute = relayRoute(Number((select as HTMLSelectElement).value));
      box.checked = true;
      void this.saveRoutes(section);
    });
    on(section, "[data-sv-copy]", "click", (_e, b) => void copyText(b.dataset.svCopy ?? "").then((ok) => toast(ok ? tr`Copié : ${b.dataset.svCopyWhat ?? ""}` : tr("Le navigateur n'a pas permis de copier."), { ico: ok ? "copy" : "alert" })));
    on(section, "[data-sv-forget-key]", "click", () => void this.forgetKey());
    on(section, "[data-sv-sens-add]", "click", () => {
      const m = this.machine();
      if (m) openSensitiveAdd(m, () => this.wrote());
    });
    on(section, "[data-sv-sens-remove]", "click", (_e, b) => void this.write(() => removeSensitive(this.route.machine ?? 0, b.dataset.svSensRemove ?? ""), tr("Retirée pour cette machine : elle reste dans la liste de départ"), "x"));
    on(section, "[data-sv-sens-drop]", "click", (_e, b) => void this.write(() => dropSensitive(this.route.machine ?? 0, Number(b.dataset.svSensDrop)), "", "check"));
    on(section, "[data-sv-share]", "click", () => {
      const m = this.machine();
      if (m) openShare(m, () => this.wrote());
    });
    on(section, "[data-sv-unshare]", "click", (_e, b) => void this.unshare(Number(b.dataset.svUnshare), b.dataset.svWho ?? ""));
    on(section, "[data-sv-quit]", "click", (_e, b) => void this.quit(Number(b.dataset.svQuit)));
    section.addEventListener("input", (e) => {
      const t = e.target as HTMLInputElement;
      if (t.matches("[data-sv-mq]")) {
        this.mq = t.value;
        this.repaint();
      } else if (t.matches("[data-sv-q]")) {
        this.q = t.value;
        window.clearTimeout(this.searchTimer);
        if (!this.q.trim()) {
          this.found = { key: "", page: null };
          this.paintList();
          return;
        }
        this.searchTimer = window.setTimeout(() => void this.search().then(() => this.paintList()), SEARCH_DELAY_MS);
      }
    });
    section.addEventListener("mika:seg", (e) => {
      const d = (e as CustomEvent<{ name: string; value: string }>).detail;
      const el = e.target as HTMLElement;
      if (d.name === "sv-filtre") {
        this.filter = d.value as MachineFilter;
        this.repaint();
      } else if (d.name === "sv-qui") {
        this.who = d.value;
        this.paintList();
      } else if (d.name === "sv-mika") void this.setLevel(d.value as ServerLevel);
      else if (d.name === "sv-share-level") {
        const seg = el.closest<HTMLElement>("[data-sv-share-id]") ?? el;
        void this.write(() => shareMachine(this.route.machine ?? 0, seg.dataset.svPerson ?? "", d.value as ServerShareLevel, Number(seg.dataset.svAccount) || 0), "", "check");
      }
    });
  }

  /** Une écriture simple : son message (ou celui du serveur), puis tout se relit. */
  private async write(run: () => Promise<{ message?: string; machine?: MachineDetail }>, said: string, icon: "check" | "x"): Promise<void> {
    try {
      const done = await run();
      toast(said || done.message || tr("C'est fait"), { ico: icon });
      this.wrote(done.machine);
    } catch (err) {
      toastFailure(err);
      this.wrote();
    }
  }

  private async machineForm(m: MachineDetail | null): Promise<void> {
    // ses relais d'abord : le formulaire les offre comme route (illisibles, il s'ouvre sans eux et garde le sien)
    const relays = (await this.relays.load())?.items ?? [];
    const s = this.summary.value;
    openMachineForm({
      machine: m ?? undefined,
      owned: (s?.machines ?? []).filter((x) => x.mine && x.id !== m?.id),
      operator: !!store.me.value?.operator,
      localMode: store.serversSettings.value?.local?.mode ?? "operateurs",
      relays,
      secure: s?.secure,
      done: (id) => {
        this.wrote();
        if (!m) this.shell.go(machineHash(id));
      },
    });
    void store.me.load();
  }

  private moreMenu(anchor: HTMLElement): void {
    const m = this.machine();
    if (!m) return;
    const items: MenuItem[] = [];
    if (m.mine) items.push({ label: tr("Partager"), icon: "user-plus", action: () => openShare(m, () => this.wrote()) });
    items.push({ label: tr("Les sessions"), icon: "history", action: () => this.shell.go(machineHash(m.id, "sessions")) });
    if (m.can.connect) items.push({ label: tr("Nouveau terminal"), icon: "terminal", action: () => void this.terminals.connect(m.id, { fresh: true }) });
    items.push({ label: tr("Copier l'adresse"), icon: "copy", action: () => void copyText(`${m.host}:${m.port}`).then((ok) => toast(ok ? tr("Adresse copiée") : tr("Le navigateur n'a pas permis de copier."), { ico: ok ? "copy" : "alert" })) });
    if (m.my_share) items.push("sep", { label: tr("Ne plus la recevoir"), icon: "x", danger: true, action: () => void this.quit(m.my_share) });
    if (m.can.delete) items.push("sep", { label: tr("Retirer cette machine"), icon: "trash", danger: true, action: () => void this.dropMachine(m) });
    openMenu(anchor, items, { align: "right" });
  }

  private async dropMachine(m: MachineDetail): Promise<void> {
    const ok = await confirmModal({ title: tr`Retirer « ${m.name} »`, text: tr("Ses comptes, ses partages, ses procédures, ses sessions et leurs écrans s'effacent ; ses terminaux ouverts se ferment. Les entrées du coffre restent."), ok: tr("Retirer la machine"), danger: true });
    if (!ok) return;
    try {
      await deleteMachine(m.id);
      toast(tr`« ${m.name} » est retirée`, { ico: "trash" });
      this.shell.go(machineHash());
      this.wrote();
    } catch (err) {
      toastFailure(err);
    }
  }

  private async closeOther(session: number, who: string): Promise<void> {
    const ok = await confirmModal({ title: tr`Fermer la session de ${who}`, text: tr`Son terminal se ferme tout de suite et le lui dit ; son enregistrement s'arrête là. ${who} le verra.`, ok: tr("Fermer sa session"), danger: true });
    if (!ok) return;
    try {
      await closeSession(session, tr("fermée par le propriétaire de la machine"));
      toast(tr`La session de ${who} est fermée`, { ico: "x" });
      this.touched();
    } catch (err) {
      toastFailure(err);
    }
  }

  private procedureDone(machine: number, id: number): void {
    this.wrote();
    this.shell.go(machineHash(machine, "procedures", id));
  }

  private async validate(id: number, launch: boolean): Promise<void> {
    // valider porte sur ce qu'on a lu : ses commandes et son compte, tels que la fiche les montre (ADR 0333)
    const p = this.machine()?.procedures.find((x) => x.id === id);
    if (!p) return;
    try {
      await validateProcedure(id, p.seen, launch, launch ? newNonce() : "");
      toast(launch ? tr("Validée et lancée : son enregistrement s'ouvre dans Sessions") : tr("Procédure validée : elle se lance sur un seul accord"), { ico: "check", mika: true });
      this.wrote();
    } catch (err) {
      toastFailure(err);
      this.wrote();
    }
  }

  private async launch(id: number): Promise<void> {
    const p = this.machine()?.procedures.find((x) => x.id === id);
    try {
      await launchProcedure(id, newNonce());
      toast(tr`« ${p?.name ?? tr("La procédure")} » lancée · son enregistrement s'ouvre dans Sessions`, { ico: "play" });
      this.wrote();
    } catch (err) {
      toastFailure(err);
    }
  }

  private async refuseProcedure(id: number): Promise<void> {
    const p = this.machine()?.procedures.find((x) => x.id === id);
    const her = p?.proposed_by?.kind === "mika";
    const ok = await confirmModal({ title: tr`Refuser « ${p?.name ?? tr("cette procédure")} »`, text: her ? tr("Elle s'efface ; Mika le saura, sans insister.") : tr("Elle s'efface."), ok: tr("Refuser"), danger: true });
    if (!ok) return;
    await this.write(() => deleteProcedure(id), her ? tr("Refusée : Mika le saura, sans insister") : tr("Procédure effacée"), "x");
    const m = this.route.machine;
    if (m !== null) this.shell.go(machineHash(m, "procedures"));
  }

  private procedureMenu(anchor: HTMLElement, id: number): void {
    const m = this.machine();
    const p = m?.procedures.find((x) => x.id === id);
    if (!m || !p) return;
    const items: MenuItem[] = [];
    if (m.can.validate && p.state === "validee") {
      items.push({ label: p.daily_at !== null ? tr("Changer son heure") : tr("Chaque jour à une heure"), icon: "clock", action: () => openProcedureHour(p, () => this.wrote()) });
      items.push({ label: tr("Retirer la validation"), icon: "x", action: () => void this.write(() => withdrawProcedure(id), tr("Elle redevient proposée : rien ne part avant une nouvelle validation"), "x") });
    }
    if (m.can.procedures) {
      if (items.length) items.push("sep");
      items.push({ label: tr("Supprimer"), icon: "trash", danger: true, action: () => void this.dropProcedure(m.id, p.id, p.name) });
    }
    if (items.length) openMenu(anchor, items, { align: "right" });
  }

  private async dropProcedure(machine: number, id: number, name: string): Promise<void> {
    const ok = await confirmModal({ title: tr`Supprimer « ${name} »`, text: tr("Elle s'efface ; ses sessions passées restent lisibles."), ok: tr("Supprimer"), danger: true });
    if (!ok) return;
    await this.write(() => deleteProcedure(id), tr("Procédure supprimée"), "x");
    this.shell.go(machineHash(machine, "procedures"));
  }

  private async dropAccount(id: number, user: string): Promise<void> {
    const m = this.machine();
    if (!m) return;
    const ok = await confirmModal({ title: tr`Retirer le compte « ${user} »`, text: tr("Il ne sert plus pour cette machine ; un partage borné à ce compte part avec lui. L'entrée du coffre reste."), ok: tr("Retirer"), danger: true });
    if (!ok) return;
    await this.write(() => deleteAccount(m.id, id), tr`Compte « ${user} » retiré`, "x");
  }

  private async saveRoutes(section: HTMLElement): Promise<void> {
    const m = this.machine();
    if (!m) return;
    const routes = routesToSave(m, [...section.querySelectorAll<HTMLInputElement>("[data-sv-route]")].filter((x) => x.checked).map((x) => x.dataset.svRoute ?? ""), !!$("[data-sv-relay]", section));
    if (!routes.length) {
      toast(tr("Il lui faut au moins une route."), { ico: "alert" });
      this.repaint();
      return;
    }
    await this.write(() => editMachine(m.id, { routes }), tr("Routes enregistrées"), "check");
  }

  private async forgetKey(): Promise<void> {
    const m = this.machine();
    if (!m) return;
    const ok = await confirmModal({ title: tr("Oublier cette clé d'hôte"), text: tr("La prochaine connexion redemandera l'empreinte ; d'ici là, Mika ne peut pas la joindre."), ok: tr("Oublier"), danger: true });
    if (!ok) return;
    await this.write(() => forgetHostKey(m.id), tr("La prochaine connexion redemandera l'empreinte"), "x");
  }

  private async setLevel(level: ServerLevel): Promise<void> {
    const m = this.machine();
    if (!m || m.level === level) return;
    try {
      const done = await setMachineLevel(m.id, level);
      toast(tr`Mika : « ${levelOf(level).label} » sur ${m.key}`, { mika: true });
      this.wrote(done.machine);
    } catch (err) {
      toastFailure(err);
      this.repaint();
    }
  }

  private async unshare(id: number, who: string): Promise<void> {
    const m = this.machine();
    if (!m) return;
    const ok = await confirmModal({ title: tr`Retirer le partage avec ${who}`, text: tr("Ses terminaux ouverts sur cette machine se ferment ; ses sessions passées restent lisibles par toi."), ok: tr("Retirer"), danger: true });
    if (!ok) return;
    await this.write(() => unshareMachine(m.id, id), tr("Partage retiré : ses sessions ouvertes se ferment"), "x");
  }

  private async quit(share: number): Promise<void> {
    const m = this.machine();
    const ok = await confirmModal({ title: tr("Ne plus la recevoir"), text: tr("Elle disparaît de tes machines ; tes terminaux ouverts dessus se ferment."), ok: tr("Ne plus la recevoir"), danger: true });
    if (!ok) return;
    try {
      await quitMachine(share);
      toast(tr`${m ? quoted(m.name) : tr("La machine")} n'est plus partagée avec toi`, { ico: "x" });
      this.shell.go(machineHash());
      this.wrote();
    } catch (err) {
      toastFailure(err);
    }
  }

  // ── La palette ─────────────────────────────────────────────────────

  private searchEntries(): PaletteEntry[] {
    const s = this.summary.value;
    if (!s) void this.summary.load();
    const out: PaletteEntry[] = (s?.machines ?? []).map((m) => ({ group: tr("Serveurs"), title: m.name, sub: `${m.key} · ${m.host}`, icon: "server", route: machineHash(m.id) }));
    out.push({ group: tr("Serveurs"), title: tr("Terminal"), sub: tr("tes sessions ouvertes"), icon: "terminal", route: terminalHash() });
    out.push({ group: tr("Serveurs"), title: tr("Sessions"), sub: tr("les relire, chercher une commande"), icon: "history", route: sessionHash() });
    for (const o of s?.open ?? []) out.push({ group: tr("Sessions"), title: `${o.machine.name} · ${o.user}`, sub: tr("ouverte"), icon: "terminal", route: terminalHash(o.machine.id) });
    return out;
  }
}

/** Ce que l'écran Serveurs demande au reste : ouvrir un fil dans le Chat (« Ouvrir dans le Chat », ADR 0343). */
export interface ServeursHooks {
  openStrand(id: string): void;
}

/** L'écran, et de quoi le brancher sur la connexion du chat (le fil de chaque machine, ADR 0343). */
export function serveursScreen(shell: Shell, hooks: ServeursHooks): { def: ScreenDef; bind(ws: WebSocketClient): void } {
  const screen = new ServeursScreen(shell, hooks);
  return { def: screen.def(), bind: (ws) => screen.chat?.bind(ws) };
}
