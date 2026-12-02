/**
 * L'écran « Coffre » (ADR 0329) : tes mots de passe, tes clés d'API et tes notes sécurisées, et ce qu'on te partage. La
 * forme : la maquette validée (`maquette/ecrans/coffre.js`, `coffre.css`) — trois zones comme KeePass, les catégories,
 * la liste, la fiche en onglets Fiche · Partages · Historique ; les données : `protocole-moi/coffre.md` (§ 16) ; le
 * rendu : `view.ts` ; les fenêtres : `form.ts`, `dialogs.ts`.
 *
 * Une valeur ne s'ouvre que par un geste (révéler, copier, le code 2FA) : un `POST` que l'API inscrit à l'historique de
 * l'entrée. Révélée, elle se masque de nouveau après `hide_after_s` (30 s) ; copiée, elle quitte le presse-papier au
 * bout du même délai quand le navigateur le permet (`secrets.ts`). Rien d'une valeur n'est gardé ailleurs qu'en
 * mémoire, le temps de la montrer.
 *
 * Rien ne se relit à intervalles : le direct (ADR 0308, `protocole-moi.md` § 2 bis) dit `coffre` avec les entrées
 * touchées — le résumé, la liste, l'entrée ouverte et son onglet se relisent ; l'écran au second plan, à son retour.
 */
import type { Person } from "../../api/shares";
import { fetchPeople } from "../../api/shares";
import { ApiError } from "../../api/moi";
import {
  cardCode,
  deleteEntry,
  duplicateEntry,
  dropCard,
  dropLink,
  editEntry,
  fetchCard,
  fetchEntries,
  fetchEntry,
  fetchEntryShares,
  fetchHistory,
  fetchVault,
  moveEntry,
  quitShare,
  restoreVersion,
  revealCard,
  revealValue,
  setEntryLevel,
  setFavorite,
  shareEntry,
  totpCode,
  type EntriesPage,
  type EntryShares,
  type HistoryFilter,
  type HistoryLine,
  type HistoryPage,
  type OpenPart,
  type VaultCardSheet,
  type VaultEntry,
  type VaultLevel,
  type VaultShareLevel,
  type VaultSheet,
  type VaultSummary,
} from "../../api/vault";
import { Freshness, live, names, OneAtATime, pageShown, type Changed } from "../../live/live";
import { $, isMobile, on } from "../../shell/dom";
import { closeModal, openMenu, toast, type MenuItem } from "../../shell/float";
import { ico } from "../../shell/icons";
import type { PaletteEntry } from "../../shell/palette";
import type { ScreenContext, ScreenDef, Shell } from "../../shell/shell";
import { Cached, CachedMap, confirmModal, failureText, newNonce, toastFailure } from "../../shared/kit";
import { openCategory, openImport, openShare, openVersions } from "./dialogs";
import { openEntryForm, openGenerator } from "./form";
import { Codes, copyPlain, copySecret, Shown, tick } from "./secrets";
import {
  filterLabel,
  historyMarkup,
  listBody,
  listHead,
  listStrip,
  navMarkup,
  paletteIcon,
  paneEmpty,
  rowKey,
  sharesMarkup,
  sheetMarkup,
  subtitle,
  tabsMarkup,
} from "./view";
import { categoryOfFilter, coffreHash, historyFilterOf, iconOf, ID, isCardRef, levelOf, readRoute, type CoffreRoute, type Filter } from "./words";

/** Une page de la liste ; les suivantes s'ajoutent. */
const PAGE = 200;
const HISTORY_PAGE = 50;
const SEARCH_DELAY_MS = 250;

type Sheet = VaultSheet | VaultCardSheet;

class CoffreScreen {
  private body: HTMLElement | null = null;
  private route: CoffreRoute = readRoute(null);
  private readonly summary = new Cached<VaultSummary>(() => fetchVault(), 30_000);
  private readonly people = new Cached<{ items: Person[] }>(() => fetchPeople(), 300_000);
  /** La liste : la vue, la recherche et le tri qu'elle montre. */
  private page: EntriesPage | null = null;
  private items: VaultEntry[] = [];
  private listFor = "";
  private listLoading = false;
  private listError: unknown = null;
  private listSeq = 0;
  private q = "";
  private sort: "nom" | "change" = "nom";
  private searchTimer = 0;
  private readonly sheets = new CachedMap<VaultSheet>((id) => fetchEntry(Number(id)), 30_000);
  private readonly cards = new CachedMap<VaultCardSheet>((ref) => fetchCard(ref), 30_000);
  private readonly shares = new CachedMap<EntryShares>((id) => fetchEntryShares(Number(id)), 30_000);
  /** L'historique de l'entrée ouverte : son filtre, ce qui est lu. */
  private history: { entry: string; filter: HistoryFilter; page: HistoryPage | null; items: HistoryLine[]; error: unknown; stale: boolean } =
    { entry: "", filter: "", page: null, items: [], error: null, stale: true };
  /** Une lecture de l'historique en vol : un dessin de plus ne la relance pas. */
  private historyBusy = false;
  private historySeq = 0;
  /** Ce qui se montre d'une valeur, et le temps qu'il reste. */
  private readonly shown = new Shown(() => this.paintPane());
  private readonly codes = new Codes();
  private versionsPaint: (() => void) | null = null;
  private readonly reading = new OneAtATime(() => this.reread());
  private readonly fresh = new Freshness(() => this.open() && pageShown(), () => void this.reading.run());

  constructor(private readonly shell: Shell) {
    live.onChange("coffre", (changed) => this.changed(changed));
  }

  def(): ScreenDef {
    return {
      id: ID,
      title: "Coffre",
      icon: "key",
      subtitle: () => {
        const n = this.summary.value?.counts.all;
        return n === undefined ? "" : `${n} entrée${n > 1 ? "s" : ""}`;
      },
      actions: () => `<button class="btn" type="button" data-cf-generate>${ico("refresh", "sm")}<span class="lbl">Générer</span></button>
        <button class="btn" type="button" data-cf-import>${ico("upload", "sm")}<span class="lbl">Importer</span></button>
        <button class="btn primary" type="button" data-cf-new>${ico("plus", "sm")}<span class="lbl">Nouvelle entrée</span></button>`,
      mount: (section) => this.mount(section),
      render: (body, ctx) => this.render(body, ctx),
      search: () => this.searchEntries(),
    };
  }

  // ── Les lectures ───────────────────────────────────────────────────

  private open(): boolean {
    return this.shell.ctx?.screen === ID && !!this.body?.isConnected;
  }

  /** La clé de la liste : la vue, la recherche, le tri. */
  private listKey(): string {
    return JSON.stringify([this.route.filter, this.q.trim(), this.sort]);
  }

  private listQuery(offset: number, limit: number) {
    const filter = this.route.filter;
    const cat = categoryOfFilter(filter);
    return { view: cat !== null ? ("categorie" as const) : (filter as Exclude<Filter, `cat-${number}`>), category: cat ?? undefined, q: this.q.trim(), sort: this.sort, offset, limit };
  }

  /** La liste depuis le début ; `quiet` : une relecture qui garde ce que « Afficher les suivantes » avait ajouté. */
  private async loadList(quiet = false): Promise<void> {
    const seq = ++this.listSeq;
    const key = this.listKey();
    if (!quiet) {
      this.listLoading = true;
      if (key !== this.listFor) {
        this.page = null;
        this.items = [];
      }
      this.paintList();
    }
    try {
      const got = await fetchEntries(this.listQuery(0, PAGE));
      if (seq !== this.listSeq) return;
      this.page = got;
      this.items = got.items;
      this.listFor = key;
      this.listError = null;
    } catch (err) {
      if (seq !== this.listSeq) return;
      this.listError = err;
      if (err instanceof ApiError && err.status === 404) this.shell.go(coffreHash("tout"));
    }
    this.listLoading = false;
    this.paintList();
    if (!this.route.entry && !isMobile()) this.paintPane();
  }

  private async moreItems(): Promise<void> {
    if (!this.page?.more || this.listLoading) return;
    const seq = this.listSeq;
    this.listLoading = true;
    this.paintList();
    try {
      const got = await fetchEntries(this.listQuery(this.items.length, PAGE));
      if (seq !== this.listSeq) return;
      const known = new Set(this.items.map(rowKey));
      this.items = [...this.items, ...got.items.filter((x) => !known.has(rowKey(x)))];
      this.page = { ...got, offset: 0, items: this.items };
    } catch (err) {
      if (seq === this.listSeq) toastFailure(err);
    }
    this.listLoading = false;
    this.paintList();
  }

  private async loadSummary(force = false): Promise<void> {
    const before = this.summary.version;
    await this.summary.load(force);
    if (this.summary.version !== before && this.open()) {
      this.paintNav();
      this.shell.refreshHead();
      this.paintStrip();
    }
  }

  /** L'entrée ouverte : celle de la route, sinon (sur un écran large) la première de la liste. */
  private selected(): string | null {
    if (this.route.entry) return this.route.entry;
    if (isMobile()) return null;
    return this.items[0] ? rowKey(this.items[0]) : null;
  }

  private sheetOf(key: string): Cached<Sheet> {
    return (isCardRef(key) ? this.cards.get(key) : this.sheets.get(key)) as Cached<Sheet>;
  }

  private async loadSheet(key: string, force = false): Promise<void> {
    const cached = this.sheetOf(key);
    const before = cached.version;
    await cached.load(force);
    const x = cached.value;
    // la sienne, partagée : ses destinataires disent les noms de l'étiquette « Partagée avec… » (un serveur qui ne les
    // dit pas : ses partages, relus)
    if (x && x.mine && x.shared && !isCardRef(key) && !("recipients" in x && x.recipients?.length)) {
      await this.shares.get(key).load();
    }
    if (this.open() && this.selected() === key && cached.version !== before) this.paintPane();
  }

  private async loadShares(key: string, force = false): Promise<void> {
    const cached = this.shares.get(key);
    const before = cached.version;
    await cached.load(force);
    if (this.open() && this.selected() === key && cached.version !== before) this.paintPane();
  }

  /** L'historique de l'entrée ouverte, depuis le début (`more` : la page d'après, ajoutée). */
  private async loadHistory(key: string, more = false): Promise<void> {
    const seq = ++this.historySeq;
    if (this.history.entry !== key) this.history = { entry: key, filter: "", page: null, items: [], error: null, stale: true };
    const st = this.history;
    this.historyBusy = true;
    try {
      const offset = more ? st.items.length : 0;
      const limit = more ? HISTORY_PAGE : Math.max(HISTORY_PAGE, Math.min(200, st.items.length));
      const got = await fetchHistory(Number(key), st.filter, offset, limit);
      if (seq !== this.historySeq) return;
      st.items = more ? [...st.items, ...got.items] : got.items;
      st.page = got;
      st.error = null;
      st.stale = false;
    } catch (err) {
      if (seq !== this.historySeq) return;
      st.error = err;
      st.stale = false;
    } finally {
      if (seq === this.historySeq) this.historyBusy = false;
    }
    if (this.open() && this.selected() === key) this.paintPane();
  }

  /** Le direct : le résumé, la liste, l'entrée ouverte et son onglet si elle est nommée (ou tout le coffre). */
  private changed(changed: Changed): void {
    this.summary.invalidate();
    if (changed === null) {
      this.sheets.invalidate();
      this.shares.invalidate();
    } else {
      for (const id of changed) {
        this.sheets.invalidate(id);
        this.shares.invalidate(id);
      }
    }
    // une carte ouverte (son entrée, partagée ou retirée) : relue à chaque fois, elle est seule
    this.cards.invalidate();
    if (changed === null || names(changed, this.history.entry)) this.history.stale = true;
    this.fresh.touch(() => void this.reading.run());
  }

  private async reread(): Promise<void> {
    if (!this.summary.settled) return; // pas encore lu : sa première lecture dira tout
    const key = this.selected();
    const jobs: Promise<unknown>[] = [this.loadSummary(), this.loadList(true)];
    if (key) {
      jobs.push(this.loadSheet(key));
      if (this.route.tab === "partages" && !isCardRef(key)) jobs.push(this.loadShares(key));
      if (this.route.tab === "historique" && !isCardRef(key) && this.history.stale) jobs.push(this.loadHistory(key));
    }
    await Promise.all(jobs);
  }

  // ── Le rendu ───────────────────────────────────────────────────────

  private render(body: HTMLElement, ctx: ScreenContext): void {
    const before = this.route;
    this.body = body;
    this.route = readRoute(ctx.item);
    if (!$(".cf-split", body)) {
      body.innerHTML = `<div class="split cf-split"><aside class="pane cf-nav" data-cf-nav></aside>
        <section class="pane cf-list">${listHead({ summary: this.summary.value, route: this.route, q: this.q })}<div data-cf-strip></div><div class="pane-scroll" data-cf-rows></div></section>
        <section class="pane cf-pane" data-cf-pane></section></div>`;
    }
    const first = !this.summary.settled;
    if (first) {
      this.fresh.fresh();
      void this.loadSummary();
    } else if (!this.fresh.back()) void this.loadSummary();
    if (this.listKey() !== this.listFor || first) void this.loadList();
    if (before.entry !== this.route.entry && this.history.entry !== this.route.entry) this.history.stale = true;
    this.paintNav();
    this.paintStrip();
    this.paintList();
    this.paintPane();
  }

  private paintNav(): void {
    const nav = this.body && $<HTMLElement>("[data-cf-nav]", this.body);
    if (!nav) return;
    const scroll = $<HTMLElement>(".pane-scroll", nav)?.scrollTop ?? 0;
    nav.innerHTML = this.summary.error && !this.summary.value
      ? `<div class="pane-scroll">${paneEmpty("error", this.summary.error)}</div>`
      : navMarkup(this.summary.value, this.route.filter);
    const next = $<HTMLElement>(".pane-scroll", nav);
    if (next) next.scrollTop = scroll;
    const label = this.body && $<HTMLElement>("[data-cf-filter-label]", this.body);
    if (label) label.textContent = filterLabel(this.route.filter, this.summary.value);
  }

  private paintStrip(): void {
    const strip = this.body && $<HTMLElement>("[data-cf-strip]", this.body);
    if (strip) strip.innerHTML = listStrip({ summary: this.summary.value, route: this.route });
  }

  private paintList(): void {
    const rows = this.body && $<HTMLElement>("[data-cf-rows]", this.body);
    if (!rows) return;
    const top = rows.scrollTop;
    rows.innerHTML = listBody({
      summary: this.summary.value, route: this.route, page: this.listKey() === this.listFor ? this.page : null, items: this.items,
      selected: this.selected(), loading: this.listLoading, error: this.listError, q: this.q.trim(), now: Date.now(),
    });
    rows.scrollTop = top;
  }

  private paintPane(): void {
    const pane = this.body && $<HTMLElement>("[data-cf-pane]", this.body);
    if (!pane || !this.open()) return;
    this.body?.querySelector(".cf-split")?.classList.toggle("lire", !!this.route.entry);
    const key = this.selected();
    const shownKey = pane.dataset.shown ?? "";
    const scroller = $<HTMLElement>(".pane-scroll", pane);
    const here = `${key}|${this.route.tab}`;
    const top = shownKey === here && scroller ? scroller.scrollTop : 0;
    let content: string;
    let sheet: Sheet | null = null;
    if (!key) {
      content = this.page && !this.items.length ? "" : paneEmpty("none");
    } else {
      const cached = this.sheetOf(key);
      sheet = cached.value;
      if (sheet) content = this.tabContent(key, sheet);
      else if (cached.error) content = paneEmpty(cached.error instanceof ApiError && cached.error.status === 404 ? "missing" : "error", cached.error);
      else content = paneEmpty("loading");
      if (!cached.settled) void this.loadSheet(key);
    }
    pane.innerHTML = `${tabsMarkup({ ...this.route, entry: key }, sheet)}<div class="pane-scroll">${content}</div>`;
    pane.dataset.shown = here;
    const next = $<HTMLElement>(".pane-scroll", pane);
    if (next) next.scrollTop = top;
  }

  private tabContent(key: string, x: Sheet): string {
    const now = Date.now();
    const tab = x.access === "carte" ? "fiche" : this.route.tab;
    if (tab === "partages" && "counts" in x) {
      const s = this.shares.get(key);
      if (!s.settled) void this.loadShares(key);
      if (s.value) return sharesMarkup(x, s.value, now, this.summary.value?.card_hours ?? 24);
      return s.error ? paneEmpty("error", s.error) : paneEmpty("loading");
    }
    if (tab === "historique" && "counts" in x) {
      if (this.history.entry !== key || (this.history.stale && !this.historyBusy)) void this.loadHistory(key);
      const st = this.history;
      return historyMarkup(x, st.page, st.items, st.filter, this.shell.user.displayName, now, st.error,
        this.summary.value?.history_days);
    }
    const shares = x.mine && x.shared ? this.shares.get(key).value : null;
    return sheetMarkup({
      route: this.route, entry: x, shares, now, hideAfter: this.hideAfter(),
      shown: (part) => this.shown.get(`${key}|${part}`),
      code: () => this.codes.get(key, Date.now()),
    });
  }

  private hideAfter(): number {
    return this.summary.value?.hide_after_s ?? 30;
  }

  // ── Les gestes ─────────────────────────────────────────────────────

  private current(): { key: string; x: Sheet } | null {
    const key = this.selected();
    const x = key ? this.sheetOf(key).value : null;
    return key && x ? { key, x } : null;
  }

  private mount(section: HTMLElement): void {
    on(section, "[data-cf-generate]", "click", () => openGenerator(this.summary.value));
    on(section, "[data-cf-import]", "click", () => {
      const s = this.summary.value;
      if (s) openImport(s, { done: () => this.afterWrite() });
    });
    on(section, "[data-cf-new]", "click", () => this.newEntry());
    on(section, "[data-cf-row]", "click", () => this.body?.querySelector(".cf-split")?.classList.add("lire"));
    on(section, "[data-cf-back]", "click", () => this.body?.querySelector(".cf-split")?.classList.remove("lire"));
    on(section, "[data-cf-reveal]", "click", (_e, b) => void this.reveal(b.dataset.cfReveal ?? ""));
    on(section, "[data-cf-copy]", "click", (_e, b) => void this.copy(b.dataset.cfCopy ?? ""));
    on(section, "[data-cf-code]", "click", () => void this.showCode());
    on(section, "[data-cf-fav]", "click", () => void this.toggleFavorite());
    on(section, "[data-cf-edit]", "click", (_e, b) => this.edit(b.dataset.cfEdit as "generate" | "totp" | undefined));
    on(section, "[data-cf-plus]", "click", (e, b) => {
      e.stopPropagation();
      this.moreMenu(b);
    });
    on(section, "[data-cf-versions]", "click", () => this.versions());
    on(section, "[data-cf-share]", "click", () => void this.share());
    on(section, "[data-cf-cat-new]", "click", () => void this.category(null));
    on(section, "[data-cf-cat-set]", "click", (_e, b) => void this.category(Number(b.dataset.cfCatSet)));
    on(section, "[data-cf-unshare]", "click", (_e, b) => void this.setShare(b.dataset.cfUnshare ?? "", ""));
    on(section, "[data-cf-dropcard]", "click", (_e, b) => void this.gesture(() => dropCard(b.dataset.cfDropcard ?? ""), "x"));
    on(section, "[data-cf-unlink]", "click", (_e, b) => void this.unlink(Number(b.dataset.cfUnlink), b.dataset.cfUnlinkName ?? ""));
    on(section, "[data-cf-quit]", "click", (_e, b) => void this.quit(Number(b.dataset.cfQuit)));
    on(section, "[data-cf-twin-keep]", "click", () => void this.keepTwin());
    on(section, "[data-cf-hmore]", "click", () => {
      const key = this.selected();
      if (key) void this.loadHistory(key, true);
    });
    on(section, "[data-cf-more-items]", "click", () => void this.moreItems());
    on(section, "[data-retry]", "click", () => {
      void this.loadSummary(true);
      void this.loadList();
      const key = this.selected();
      if (key) void this.loadSheet(key, true);
    });
    on(section, "[data-cf-sort]", "click", (e, b) => {
      e.stopPropagation();
      openMenu(b, [{ header: "Trier" },
        { label: "Par nom", checked: this.sort === "nom", action: () => this.setSort("nom") },
        { label: "Par date de changement", checked: this.sort === "change", action: () => this.setSort("change") }]);
    });
    on(section, "[data-cf-filters]", "click", (e, b) => {
      e.stopPropagation();
      this.filtersMenu(b);
    });
    section.addEventListener("change", (e) => {
      const t = e.target as HTMLSelectElement;
      if (t.dataset.cfShareLevel) void this.setShare(t.dataset.cfShareLevel, t.value as VaultShareLevel);
    });
    section.addEventListener("input", (e) => {
      const t = e.target as HTMLInputElement;
      if (!t.matches("[data-cf-q]")) return;
      window.clearTimeout(this.searchTimer);
      this.q = t.value.slice(0, 120);
      this.searchTimer = window.setTimeout(() => void this.loadList(), SEARCH_DELAY_MS);
    });
    section.addEventListener("mika:seg", (e) => {
      const d = (e as CustomEvent<{ name: string; value: string }>).detail;
      if (d.name === "cf-mika") void this.setLevel(d.value as VaultLevel);
      if (d.name === "cf-histo") {
        const key = this.selected();
        if (!key) return;
        // le dessin lance la lecture (une seule : celle d'un autre filtre en vol ne compte plus)
        this.history = { entry: key, filter: historyFilterOf(d.value), page: null, items: [], error: null, stale: true };
        this.historyBusy = false;
        this.historySeq += 1;
        this.paintPane();
      }
    });
  }

  private setSort(sort: "nom" | "change"): void {
    if (sort === this.sort) return;
    this.sort = sort;
    void this.loadList();
  }

  private filtersMenu(anchor: HTMLElement): void {
    const s = this.summary.value;
    const go = (f: Filter) => () => this.shell.go(coffreHash(f));
    const items: MenuItem[] = [
      { label: "Tout", icon: "key", checked: this.route.filter === "tout" || undefined, action: go("tout") },
      { label: "Favoris", icon: "star", checked: this.route.filter === "favoris" || undefined, action: go("favoris") },
      "sep",
      { header: "Catégories" },
      ...(s?.categories ?? []).map((c): MenuItem => ({ label: c.name, icon: iconOf(c.icon), checked: this.route.filter === `cat-${c.id}` || undefined, action: go(`cat-${c.id}`) })),
      ...(s?.counts.uncategorized ? [{ label: "Hors catégorie", icon: "folder" as const, action: go("cat-0") }] : []),
      "sep",
      { label: "Partagées avec moi", icon: "users", checked: this.route.filter === "recus" || undefined, action: go("recus") },
      { label: "Que tu partages", icon: "user-plus", checked: this.route.filter === "partages" || undefined, action: go("partages") },
      { label: "À revoir", icon: "shield-check", checked: this.route.filter === "sante" || undefined, action: go("sante") },
    ];
    openMenu(anchor, items, { align: "left" });
  }

  /** Ce qu'on ouvre d'une entrée : la part (sa valeur, ses notes, un champ, une ancienne version). */
  private partOf(part: string): OpenPart | null {
    if (part === "secret" || part === "notes") return { part };
    const f = /^field:(\d+)$/.exec(part);
    if (f) return { part: "field", field: Number(f[1]) };
    const v = /^version:(\d+)$/.exec(part);
    if (v) return { part: "version", version: Number(v[1]) };
    return null;
  }

  private open_(key: string, part: OpenPart, action: "revelee" | "copiee") {
    return isCardRef(key) ? revealCard(key, part, action) : revealValue(Number(key), part, action);
  }

  /** Révéler (30 s), ou masquer tout de suite. */
  private async reveal(part: string): Promise<void> {
    const cur = this.current();
    const p = this.partOf(part);
    if (!cur || !p) return;
    const k = `${cur.key}|${part}`;
    if (this.shown.has(k)) {
      this.shown.hide(k);
      this.paintPane();
      return;
    }
    try {
      const got = await this.open_(cur.key, p, "revelee");
      this.shown.show(k, got.value, got.hide_after_s || this.hideAfter());
      toast(`Révélé · masqué de nouveau dans ${got.hide_after_s || this.hideAfter()} s · inscrit à l'historique`, { ico: "eye" });
      this.paintPane();
    } catch (err) {
      toastFailure(err);
    }
  }

  private async copy(what: string): Promise<void> {
    const cur = this.current();
    if (!cur) return;
    const { key, x } = cur;
    const seconds = this.hideAfter();
    try {
      if (what === "login") {
        const ok = await copyPlain(x.login);
        toast(ok ? "Identifiant copié" : "Le navigateur n'a pas permis de copier.", { ico: ok ? "copy" : "alert" });
        return;
      }
      const plain = /^plain:(\d+)$/.exec(what);
      if (plain) {
        const f = x.fields.find((y) => y.id === Number(plain[1]));
        if (!f) return;
        const ok = await copyPlain(f.value);
        toast(ok ? `« ${f.name} » copié` : "Le navigateur n'a pas permis de copier.", { ico: ok ? "copy" : "alert" });
        return;
      }
      if (what === "code") {
        const code = isCardRef(key) ? cardCode(key) : totpCode(Number(key));
        const ok = await copySecret(code.then((c) => {
          this.codes.set(key, c, Date.now());
          return c.code;
        }), seconds);
        this.watchCode();
        this.paintPane();
        toast(ok ? `Code copié · le presse-papier se vide dans ${seconds} s · inscrit à l'historique` : "Le navigateur n'a pas permis de copier.", { ico: ok ? "copy" : "alert" });
        return;
      }
      const p = this.partOf(what);
      if (!p) return;
      const ok = await copySecret(this.open_(key, p, "copiee").then((got) => got.value), seconds);
      toast(ok ? `Copié · le presse-papier se vide dans ${seconds} s · inscrit à l'historique` : "Le navigateur n'a pas permis de copier.", { ico: ok ? "copy" : "alert" });
    } catch (err) {
      toastFailure(err);
    }
  }

  /** Le code 2FA du moment : demandé au serveur (inscrit à l'historique), montré le temps qui lui reste. */
  private async showCode(): Promise<void> {
    const cur = this.current();
    if (!cur) return;
    try {
      const got = isCardRef(cur.key) ? await cardCode(cur.key) : await totpCode(Number(cur.key));
      this.codes.set(cur.key, got, Date.now());
      this.watchCode();
      this.paintPane();
    } catch (err) {
      toastFailure(err);
    }
  }

  /** L'anneau du code bat chaque seconde ; un code échu disparaît (on le redemande d'un geste). */
  private watchCode(): void {
    tick(() => {
      const now = Date.now();
      if (this.codes.sweep(now)) this.paintPane();
      if (this.body) {
        for (const ring of Array.from(this.body.querySelectorAll<HTMLElement>("[data-cf-ring]"))) {
          const c = this.codes.get(ring.dataset.cfRing ?? "", now);
          if (!c) continue;
          ring.style.setProperty("--p", (c.remaining / c.period).toFixed(3));
          const b = ring.querySelector("b");
          if (b) b.textContent = String(c.remaining);
        }
      }
      return this.codes.size > 0;
    });
  }

  /** Après une écriture : ce qu'elle a changé se relit (le direct le dira aussi, la relecture suit la sienne). */
  private afterWrite(key?: string): void {
    this.summary.invalidate();
    if (key) {
      this.sheets.invalidate(key);
      this.shares.invalidate(key);
      this.history.stale = true;
    }
    void this.reading.run();
  }

  /** Un geste sur l'entrée ouverte, dit par le serveur. */
  private async gesture(run: () => Promise<{ message: string }>, icon: "check" | "x" | "user-plus" | "trash" = "check"): Promise<boolean> {
    try {
      const done = await run();
      toast(done.message, { ico: icon });
      this.afterWrite(this.selected() ?? undefined);
      return true;
    } catch (err) {
      toastFailure(err);
      return false;
    }
  }

  private async toggleFavorite(): Promise<void> {
    const cur = this.current();
    if (!cur || !cur.x.can.favorite) return;
    await this.gesture(() => setFavorite(cur.x.id, !cur.x.favorite), "check");
  }

  private async setLevel(level: VaultLevel): Promise<void> {
    const cur = this.current();
    if (!cur || !cur.x.can.level || cur.x.level === level) return;
    try {
      await setEntryLevel(cur.x.id, level);
      toast(`Mika : « ${levelOf(level).label} » pour « ${cur.x.name} »`, { mika: true });
      this.afterWrite(cur.key);
    } catch (err) {
      toastFailure(err);
      this.paintPane();
    }
  }

  private newEntry(): void {
    const s = this.summary.value;
    if (!s) return;
    const cat = categoryOfFilter(this.route.filter);
    openEntryForm({
      summary: s, entry: null, category: cat ?? undefined,
      saved: (entry, message) => {
        toast(message, { ico: "check" });
        this.afterWrite();
        this.shell.go(coffreHash(cat !== null ? this.route.filter : "tout", entry.id));
      },
    });
  }

  private edit(focus?: "generate" | "totp"): void {
    const cur = this.current();
    const s = this.summary.value;
    if (!cur || !s || cur.x.access === "carte" || !cur.x.can.edit) return;
    openEntryForm({
      summary: s, entry: cur.x as VaultSheet, focus,
      saved: (_entry, message) => {
        toast(message, { ico: "check" });
        this.afterWrite(cur.key);
      },
    });
  }

  private moreMenu(anchor: HTMLElement): void {
    const cur = this.current();
    if (!cur || cur.x.access === "carte") return;
    const x = cur.x as VaultSheet;
    const items: MenuItem[] = [];
    if (x.can.card || x.can.share) items.push({ label: "Faire passer à quelqu'un", icon: "send", action: () => void this.share() });
    if (x.can.move) items.push({ label: "Déplacer vers…", icon: "folder", action: () => this.moveMenu(anchor, x) });
    if (x.mine) items.push({ label: "Dupliquer", icon: "copy", action: () => void this.duplicate(x) });
    if (x.can.versions && x.versions) items.push({ label: "Versions précédentes", icon: "history", action: () => this.versions() });
    if (x.can.quit) items.push({ label: "Ne plus la recevoir", icon: "x", action: () => this.shell.go(coffreHash(this.route.filter, cur.key, "partages")) });
    if (x.can.delete) items.push("sep", { label: "Supprimer", icon: "trash", danger: true, action: () => void this.remove(x) });
    if (items.length) openMenu(anchor, items);
  }

  private moveMenu(anchor: HTMLElement, x: VaultSheet): void {
    const s = this.summary.value;
    if (!s) return;
    window.setTimeout(() => openMenu(anchor, [
      { header: "Déplacer vers" },
      ...s.categories.map((c): MenuItem => ({ label: c.name, icon: "folder", checked: c.id === x.category || undefined, action: () => void this.gesture(() => moveEntry(x.id, c.id)) })),
      { label: "Hors catégorie", icon: "folder", checked: x.category === 0 || undefined, action: () => void this.gesture(() => moveEntry(x.id, 0)) },
    ]), 0);
  }

  /** Une copie, faite par le serveur (ses valeurs n'en sortent pas) ; l'écran l'ouvre. */
  private async duplicate(x: VaultSheet): Promise<void> {
    try {
      const done = await duplicateEntry(x.id, newNonce());
      toast(done.message, { ico: "copy" });
      this.afterWrite(String(x.id));
      this.shell.go(coffreHash(this.route.filter, String(done.entry.id)));
    } catch (err) {
      toastFailure(err);
    }
  }

  private async remove(x: VaultSheet): Promise<void> {
    const sure = await confirmModal({
      title: `Supprimer « ${x.name} » ?`,
      text: "Elle part avec ses versions et son historique ; ses partages et ses cartes s'éteignent, et une app qui la demandait reçoit « introuvable ».",
      ok: "Supprimer",
      danger: true,
    });
    if (!sure) return;
    try {
      const done = await deleteEntry(x.id);
      toast(done.message, { ico: "trash" });
      this.shown.hideAll();
      this.afterWrite(String(x.id));
      this.shell.go(coffreHash(this.route.filter));
    } catch (err) {
      toastFailure(err);
    }
  }

  private versions(): void {
    const cur = this.current();
    if (!cur || cur.x.access === "carte") return;
    const x = cur.x as VaultSheet;
    this.versionsPaint = openVersions(x, Date.now(), {
      shown: (v) => this.shown.get(`${cur.key}|version:${v}`),
      reveal: async (v) => {
        const k = `${cur.key}|version:${v}`;
        if (this.shown.has(k)) {
          this.shown.hide(k);
          return;
        }
        try {
          const got = await revealValue(x.id, { part: "version", version: v }, "revelee");
          this.shown.show(k, got.value, got.hide_after_s || this.hideAfter());
        } catch (err) {
          toastFailure(err);
        }
      },
      restore: async (v) => {
        const ok = await this.gesture(() => restoreVersion(x.id, v));
        if (ok) closeModal();
        return ok;
      },
    });
  }

  private async peopleList(): Promise<Person[]> {
    await this.people.load();
    return this.people.value?.items ?? [];
  }

  private async share(): Promise<void> {
    const cur = this.current();
    if (!cur || cur.x.access === "carte" || !cur.x.can.share) return;
    openShare(cur.x as VaultSheet, await this.peopleList(), this.summary.value?.card_hours ?? 24, { changed: () => this.afterWrite(cur.key) });
  }

  private async category(id: number | null): Promise<void> {
    const s = this.summary.value;
    if (!s) return;
    const cat = id === null ? null : s.categories.find((c) => c.id === id) ?? null;
    if (id !== null && !cat) return;
    openCategory(cat, await this.peopleList(), {
      changed: () => this.afterWrite(),
      deleted: (gone) => {
        this.afterWrite();
        if (this.route.filter === `cat-${gone}`) this.shell.go(coffreHash("tout"));
      },
    });
  }

  private async setShare(person: string, level: VaultShareLevel | ""): Promise<void> {
    const cur = this.current();
    if (!cur || !person) return;
    await this.gesture(() => shareEntry(cur.x.id, person, level), level ? "user-plus" : "x");
  }

  private async unlink(link: number, name: string): Promise<void> {
    const cur = this.current();
    if (!cur) return;
    const sure = await confirmModal({
      title: `Retirer « ${name} » ?`,
      text: `« ${name} » ne pourra plus se servir de « ${cur.x.name} » : sa prochaine demande repassera par une carte d'accord.`,
      ok: "Retirer",
      danger: true,
    });
    if (sure) await this.gesture(() => dropLink(cur.x.id, link), "x");
  }

  private async quit(share: number): Promise<void> {
    const cur = this.current();
    if (!cur) return;
    const sure = await confirmModal({
      title: `Ne plus recevoir « ${cur.x.name} » ?`,
      text: `${cur.x.owner_name || "Son propriétaire"} le verra dans son historique ; il pourra te la repartager.`,
      ok: "Ne plus la recevoir",
      danger: true,
    });
    if (!sure) return;
    if (await this.gesture(() => quitShare(share), "x")) this.shell.go(coffreHash(this.route.filter));
  }

  private async keepTwin(): Promise<void> {
    const cur = this.current();
    if (!cur) return;
    await this.gesture(() => editEntry(cur.x.id, { twin: 0 }), "check");
  }

  private searchEntries(): PaletteEntry[] {
    return this.items.slice(0, 80).map((x) => ({
      group: "Coffre",
      title: x.name,
      sub: subtitle(x),
      icon: paletteIcon(x),
      route: coffreHash(x.mine ? "tout" : "recus", rowKey(x)),
    }));
  }
}

export function coffreScreen(shell: Shell): ScreenDef {
  return new CoffreScreen(shell).def();
}
