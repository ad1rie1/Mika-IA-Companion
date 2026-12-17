/**
 * La rubrique « Apps » (ADR 0322) : les apps de la Forge qui ont des écrans pour toi. `#apps` : toutes celles que tu
 * peux ouvrir (les tiennes, puis celles qu'on t'ouvre) ; `#apps/<app>/<écran>[/<paramètres>]` : l'app, sur toute la
 * largeur — son nom et ses écrans dans la barre de titre, ses gestes à droite, puis ce que l'app rend, dessiné par le
 * kit (`blocks.ts`) : aucune ligne de cet écran n'est propre à une app. La forme : la maquette validée
 * (`maquette/ecrans/apps.js`) ; les données : `protocole-moi.md` § 15.
 *
 * Un geste passe par le serveur (l'action déclarée de l'écran, en ton nom) et rend l'écran relu, ou celui où l'app
 * t'envoie. Rien ne se relit à intervalles : le direct (ADR 0308) dit `apps` — avec le nom de l'app, son écran
 * ouvert se relit ; sans, la liste aussi. Une saisie en cours tient : l'écran se redessine quand elle s'arrête, et
 * le panneau d'un formulaire n'est jamais redessiné sous les doigts.
 */
import { tr, trc } from "../../lang/tr";
import { appGesture, fetchAppScreen, fetchApps, type AppItem, type AppScreen } from "../../api/apps";
import { ApiError } from "../../api/moi";
import { $, h, isMobile, on } from "../../shell/dom";
import { openMenu, openModal, toast, type MenuItem } from "../../shell/float";
import { ICONS, type IconName } from "../../shell/icons";
import type { PaletteEntry } from "../../shell/palette";
import { nameTitleButtons, type ScreenContext, type ScreenDef, type Shell } from "../../shell/shell";
import { Freshness, live, names, OneAtATime, pageShown, type Changed } from "../../live/live";
import { Cached, failureText, newNonce } from "../../shared/kit";
import { sheetRoute } from "../projets/routes";
import { entries, isScreenLink, stringParams, type KitCtx, type MenuEntry } from "./kit";
import { appRoute, ID, parseAppRoute, type AppRoute } from "./route";
import { appColor, appMarkup, ASK_APP, homeMarkup, missingMarkup, navScreens, paletteEntries, panelMarkup, rootOf, screenOf, titleGestures, type AppView, type Panel } from "./view";
import { openTabs, reopenTabs, showFieldErrors, wireKit } from "./wire";

export interface AppsHooks {
  /** Ouvrir le chat avec une phrase préremplie (« Demander une app à Mika », un lien `chat` d'une app). */
  ask: (text: string) => void;
}

/** Une icône du sprite, ou celle des apps (un nom qu'un serveur plus récent connaîtrait). */
function iconName(name: string): IconName {
  return Object.prototype.hasOwnProperty.call(ICONS, name) ? (name as IconName) : "apps";
}

/** La clé d'un écran ouvert : l'app, l'écran et ses paramètres. */
function keyOf(r: AppRoute): string {
  return `${r.app}/${r.screen}?${new URLSearchParams(Object.entries(r.params).sort()).toString()}`;
}

class AppsScreen {
  private body: HTMLElement | null = null;
  private route: AppRoute | null = null;
  private readonly list = new Cached<AppItem[]>(() => fetchApps(), 30_000);
  /** L'écran montré, et la route qu'il rend. */
  private shown: AppScreen | null = null;
  private shownKey = "";
  private error = "";
  /** L'app ne tourne pas (le serveur l'a dit : 409). */
  private stopped = false;
  private panel: Panel | null = null;
  private seq = 0;
  /** Un écran relu pendant une saisie : il attend qu'elle s'arrête. */
  private waiting = false;
  /** Le direct : ce qui a changé depuis la dernière relecture (`null` : tout). */
  private changed: Set<string> | null = new Set();
  private readonly reading = new OneAtATime(() => this.reread());
  private readonly fresh = new Freshness(() => this.open() && pageShown(), () => {
    this.changed = null;
    void this.reading.run();
  });

  constructor(
    private readonly shell: Shell,
    private readonly hooks: AppsHooks,
  ) {
    // la palette (Ctrl K) cherche aussi parmi tes apps : une lecture, un peu après le démarrage
    window.setTimeout(() => void this.list.load(), 3500);
    live.onChange("apps", (changed: Changed) => {
      if (changed === null) this.changed = null;
      else if (this.changed) for (const k of changed) this.changed.add(k);
      this.fresh.touch(() => void this.reading.run());
    });
  }

  def(): ScreenDef {
    return {
      id: ID,
      title: tr("Apps"),
      icon: "apps",
      noHead: true,
      mount: (section) => this.mount(section),
      render: (body, ctx) => this.render(body, ctx),
      search: () => this.searchEntries(),
    };
  }

  private open(): boolean {
    return this.shell.ctx?.screen === ID && !!this.body?.isConnected;
  }

  private app(): AppItem | null {
    const r = this.route;
    return r ? this.list.value?.find((a) => a.name === r.app) ?? null : null;
  }

  // ── Les lectures ───────────────────────────────────────────────────

  /** Ce que le direct a dit, relu sans bruit : la liste si elle a changé, l'écran ouvert si son app a écrit. */
  private async reread(): Promise<void> {
    const changed = this.changed;
    this.changed = new Set();
    const whole = changed === null;
    if (whole || !this.route) {
      const before = this.list.version;
      await this.list.load(true);
      if (this.list.version !== before && this.open()) this.paint();
    }
    if (this.route && (whole || names(changed, this.route.app))) await this.loadScreen(true);
  }

  private async loadList(force = false): Promise<void> {
    const before = this.list.version;
    await this.list.load(force);
    if (this.open() && (this.list.version !== before || !this.route)) this.paint();
  }

  /** L'écran de la route, lu pour toi ; `quiet` : une relecture (ce qu'on montrait reste en attendant). */
  private async loadScreen(quiet = false): Promise<void> {
    const r = this.route;
    const a = this.app();
    if (!r || !a) return;
    const screen = screenOf(a, r.screen);
    if (!screen || a.state !== "ok") return;
    const key = keyOf(r);
    const seq = ++this.seq;
    if (!quiet || this.shownKey !== key) {
      this.error = "";
      if (this.shownKey !== key) this.shown = null;
    }
    try {
      const got = await fetchAppScreen(a.name, screen.key, r.params);
      if (seq !== this.seq) return;
      this.shown = got;
      this.shownKey = key;
      this.error = "";
      this.stopped = false;
    } catch (err) {
      if (seq !== this.seq) return;
      if (err instanceof ApiError && err.status === 409) this.stopped = true;
      if (err instanceof ApiError && (err.status === 404 || err.status === 409)) void this.loadList(true);
      if (!quiet || !this.shown) {
        this.shown = null;
        this.shownKey = key;
      }
      this.error = failureText(err);
      if (quiet && this.shown) return; // une relecture refusée : ce qu'on montrait reste
    }
    if (this.open() && keyOf(this.route ?? r) === key) this.paintApp();
  }

  // ── Le rendu ───────────────────────────────────────────────────────

  private render(body: HTMLElement, ctx: ScreenContext): void {
    this.body = body;
    const r = parseAppRoute(ctx.item);
    const before = this.route ? keyOf(this.route) : "";
    this.route = r;
    if (r && !r.screen && this.firstScreen()) return;
    if (!r || keyOf(r) !== before) {
      this.panel = null;
      this.stopped = false;
      this.waiting = false;
    }
    this.paint();
    if (!this.list.settled) {
      this.fresh.fresh();
      void this.loadList().then(() => {
        const a = this.app();
        if (!this.route) return;
        if (a && !this.route.screen) this.firstScreen();
        else if (a) void this.loadScreen();
        else if (this.open()) this.paint();
      });
      return;
    }
    if (this.fresh.back()) return;
    if (r && (keyOf(r) !== this.shownKey || (!this.shown && !this.error))) void this.loadScreen();
  }

  /** `#apps/<app>` : son premier écran, à la place de cette adresse dans l'historique (« Retour » n'y ramène pas). */
  private firstScreen(): boolean {
    const a = this.app();
    if (!a) return false;
    history.replaceState(null, "", appRoute(a.name, a.first));
    this.shell.refresh();
    return true;
  }

  private ctxOf(a: AppItem): KitCtx {
    const r = this.route!;
    const shown = this.shown && this.shownKey === keyOf(r) ? this.shown : null;
    return {
      app: a.name,
      screen: screenOf(a, r.screen)?.key ?? a.first,
      params: r.params,
      actions: shown?.actions ?? {},
      canAct: !!shown?.can.act && a.can.act,
      compact: isMobile(),
      now: Date.now(),
    };
  }

  private view(a: AppItem): AppView {
    const r = this.route!;
    const key = keyOf(r);
    return {
      app: a,
      screen: screenOf(a, r.screen)!,
      shown: this.shownKey === key ? this.shown : null,
      error: this.shownKey === key ? this.error : "",
      stopped: this.stopped || a.state !== "ok",
      panel: this.panel,
      ctx: this.ctxOf(a),
    };
  }

  private paint(): void {
    const body = this.body;
    if (!body) return;
    if (!this.route) {
      delete body.dataset.appRoute;
      body.innerHTML = homeMarkup(this.list.value, this.list.value ? "" : this.list.error ? failureText(this.list.error) : "");
      this.filterTiles();
      return;
    }
    const a = this.app();
    if (!a) {
      delete body.dataset.appRoute;
      body.innerHTML = this.list.settled ? missingMarkup() : homeMarkup(null, "");
      return;
    }
    this.paintApp(true);
  }

  /** Une saisie en cours dans l'écran (pas le panneau, qui ne se redessine pas) : redessiner la perdrait. */
  private typing(): boolean {
    const el = document.activeElement as HTMLElement | null;
    const corps = this.body && $(".apps-corps", this.body);
    return !!el && !!corps && corps.contains(el) && el.matches("input:not([type=checkbox]):not([type=radio]), textarea, select");
  }

  /** L'app : sa barre de titre et son corps ; le panneau seulement s'il s'ouvre ou se ferme. `whole` : tout
   *  redessiner (une autre route). */
  private paintApp(whole = false): void {
    const body = this.body;
    const a = this.app();
    if (!body || !a || !this.route) return;
    if (!whole && this.typing()) {
      this.waiting = true;
      return;
    }
    this.waiting = false;
    const v = this.view(a);
    const route = `${a.name}/${v.screen.key}`;
    const shell = $<HTMLElement>(".apps-shell.k-app", body);
    const corps = shell && $<HTMLElement>(".apps-corps", shell);
    const same = !!shell && !!corps && body.dataset.appRoute === route && shell.dataset.color === appColor(v.app);
    const top = same && corps ? corps.scrollTop : 0;
    if (!same) {
      body.innerHTML = appMarkup(v);
      body.dataset.appRoute = route;
    } else {
      const fresh = document.createElement("div");
      fresh.innerHTML = appMarkup({ ...v, panel: null });
      $(".apps-head", shell!)?.replaceWith($(".apps-head", fresh)!);
      const pad = $(".apps-corps > .page-pad", shell!)!;
      const tabs = openTabs(pad); // le même écran relu : ses onglets restent ceux qu'on a choisis
      pad.innerHTML = $(".apps-corps > .page-pad", fresh)!.innerHTML;
      reopenTabs(pad, tabs);
      this.paintPanel();
    }
    const next = $<HTMLElement>(".apps-corps", body);
    if (next) next.scrollTop = top;
    const head = $(".apps-head", body);
    if (head) nameTitleButtons(head);
    if (!same && this.panel) this.focusPanel();
  }

  /** Le panneau : ouvert, fermé, ou un autre — jamais redessiné s'il reste le même. */
  private paintPanel(): void {
    const shell = this.body && $<HTMLElement>(".apps-shell.k-app", this.body);
    if (!shell) return;
    const there = $<HTMLElement>(".k-panel", shell);
    const want = this.panel ? `${this.panel.key}:${JSON.stringify(this.panel.args)}` : "";
    if (there && there.dataset.panel === want) return;
    there?.remove();
    shell.classList.toggle("avec-panneau", !!this.panel);
    if (!this.panel) return;
    shell.insertAdjacentHTML("beforeend", panelMarkup(this.panel));
    const added = $<HTMLElement>(".k-panel", shell);
    if (added) added.dataset.panel = want;
    this.focusPanel();
  }

  private focusPanel(): void {
    const first = this.body && $<HTMLElement>(".k-panel input:not([type=checkbox]), .k-panel textarea, .k-panel select", this.body);
    if (first) window.setTimeout(() => first.focus(), 30);
    const there = this.body && $<HTMLElement>(".k-panel", this.body);
    if (there && this.panel) there.dataset.panel = `${this.panel.key}:${JSON.stringify(this.panel.args)}`;
  }

  private filterTiles(): void {
    const q = this.body && $<HTMLInputElement>("[data-apps-q]", this.body);
    const t = (q?.value ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
    for (const el of Array.from(this.body?.querySelectorAll<HTMLElement>(".app-tile") ?? [])) {
      el.hidden = !!t && !(el.textContent ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().includes(t);
    }
  }

  // ── Les gestes ─────────────────────────────────────────────────────

  private mount(section: HTMLElement): void {
    wireKit(section, {
      act: (action, args, openForm) => this.act(action, args, openForm),
      check: (action, args, onNow, box) => void this.send(action, { ...args, on: onNow }, { box }),
      submit: (action, values, form) => {
        const { confirmer, ...rest } = values;
        void this.send(action, rest, { form, confirmer: confirmer === true });
      },
      close: () => {
        this.panel = null;
        this.paintPanel();
      },
      filter: (values) => {
        const a = this.app();
        if (a && this.route) this.shell.go(appRoute(a.name, screenOf(a, this.route.screen)?.key ?? a.first, values));
      },
      chat: (text) => this.hooks.ask(text),
      menu: (anchor, list) => openMenu(anchor, this.menuItems(list)),
      fields: (action) => this.shown?.actions[action]?.fields ?? [],
    });
    on(section, "[data-apps-changer]", "click", (e, b) => {
      e.stopPropagation();
      this.switcher(b);
    });
    on(section, "[data-apps-menu]", "click", (e, b) => {
      e.stopPropagation();
      this.appMenu(b);
    });
    on(section, "[data-apps-demander]", "click", () => this.hooks.ask(ASK_APP));
    on(section, "[data-apps-chat]", "click", (_e, b) => this.hooks.ask(b.dataset.appsChat ?? ""));
    on(section, "[data-apps-relire]", "click", () => {
      if (this.route && this.app()) void this.loadScreen();
      else void this.loadList(true);
    });
    section.addEventListener("input", (e) => {
      if ((e.target as HTMLElement).matches?.("[data-apps-q]")) this.filterTiles();
    });
    // une saisie qui s'arrête : l'écran relu pendant elle se montre
    section.addEventListener("focusout", () => {
      window.setTimeout(() => {
        if (this.waiting && !this.typing()) this.paintApp();
      }, 0);
    });
  }

  /** Une action : l'exécuter, ou ouvrir son formulaire (demandé, une valeur requise qui manque, une confirmation). */
  private act(action: string, args: Record<string, unknown>, openForm: boolean): void {
    const def = this.shown?.actions[action];
    if (!def) return;
    const lacks = def.fields.some((f) => f.required && f.type !== "bool" && (args[f.key] === undefined || args[f.key] === null || args[f.key] === ""));
    if (openForm || lacks || def.confirm) {
      this.panel = { key: action, def, args };
      this.paintPanel();
      return;
    }
    void this.send(action, args, {});
  }

  /** Un geste envoyé : l'écran relu, ou celui où l'app t'envoie ; un refus se dit sur place (le champ, la case). */
  private async send(action: string, values: Record<string, unknown>, how: { form?: HTMLFormElement; box?: HTMLInputElement; confirmer?: boolean }): Promise<void> {
    const a = this.app();
    const r = this.route;
    if (!a || !r) return;
    const screen = screenOf(a, r.screen)?.key ?? a.first;
    const submit = how.form?.querySelector<HTMLButtonElement>("button[type=submit]");
    if (submit) submit.disabled = true;
    if (how.box) how.box.disabled = true;
    try {
      const got = await appGesture(a.name, screen, action, { values, params: r.params, ...(how.confirmer ? { confirmer: true } : {}) }, newNonce());
      if (got.message) toast(got.message, { ico: got.tone === "danger" ? "alert" : "check" });
      this.panel = null;
      if (got.go) {
        const to = appRoute(a.name, got.go.screen, stringParams(got.go.params));
        if (location.hash === to) void this.loadScreen(true); // l'écran ouvert : relu
        else this.shell.go(to);
        return;
      }
      if (got.screen && this.route && keyOf(this.route) === keyOf(r)) {
        this.shown = got.screen;
        this.shownKey = keyOf(r);
        this.error = "";
        this.seq++; // une relecture partie avant ce geste ne l'écrase pas
        this.paintApp(true);
      } else void this.loadScreen(true);
    } catch (err) {
      if (how.box) {
        how.box.checked = !how.box.checked;
        how.box.closest(".k-row")?.classList.toggle("fait", how.box.checked);
      }
      if (err instanceof ApiError && err.status === 400 && how.form && how.form.isConnected) {
        showFieldErrors(how.form, err.fields, err.message);
      } else toast(failureText(err), { ico: "alert", duration: 5000 });
      if (err instanceof ApiError && [403, 404, 409].includes(err.status)) {
        void this.loadList(true);
        void this.loadScreen(true);
      }
    } finally {
      if (submit) submit.disabled = false;
      if (how.box?.isConnected) how.box.disabled = false;
    }
  }

  private menuItems(list: readonly MenuEntry[]): MenuItem[] {
    return list.map((it) => ({
      label: it.label,
      icon: it.icon ? iconName(it.icon) : undefined,
      danger: it.danger,
      action: () => {
        if (!it.href) this.act(it.action, it.args, it.form);
        else if (it.href.chat !== undefined) this.hooks.ask(it.href.chat);
        else if (it.href.url !== undefined) {
          if (/^https?:\/\//i.test(it.href.url)) window.open(it.href.url, "_blank", "noopener,noreferrer");
        } else if (isScreenLink(it.href)) {
          const a = this.app();
          if (a) this.shell.go(appRoute(a.name, it.href.screen || this.route?.screen || a.first, stringParams(it.href.params)));
        }
      },
    }));
  }

  /** Le nom de l'app : ses écrans (par familles quand elle en déclare), puis les autres apps. */
  private switcher(anchor: HTMLElement): void {
    const a = this.app();
    const apps = this.list.value ?? [];
    const items: MenuItem[] = [];
    if (a) {
      const nav = navScreens(a);
      const lit = this.route ? rootOf(a, this.route.screen || a.first) : "";
      if (nav.length > 1) {
        const groups = [...new Set(nav.map((s) => s.group || ""))].sort((p, q) => (p === "" ? -1 : q === "" ? 1 : 0));
        for (const g of groups) {
          items.push({ header: g || tr("Les écrans de l'app") });
          for (const s of nav.filter((x) => (x.group || "") === g)) {
            items.push({ label: s.label, icon: iconName(s.icon || a.icon), checked: s.key === lit ? true : undefined, action: () => this.shell.go(appRoute(a.name, s.key)) });
          }
        }
        items.push("sep", { header: tr("Changer d'app") });
      }
    }
    for (const o of apps) items.push({ label: o.title, icon: iconName(o.icon), checked: a && o.name === a.name ? true : undefined, action: () => this.shell.go(appRoute(o.name, o.first)) });
    items.push("sep", { label: tr("Toutes les apps"), icon: "apps", action: () => this.shell.go(appRoute()) });
    openMenu(anchor, items, { align: "left" });
  }

  /** ⋯ de la barre de titre : les gestes qui n'y tiennent pas, relire, son projet, la faire changer, à propos. */
  private appMenu(anchor: HTMLElement): void {
    const a = this.app();
    if (!a) return;
    const v = this.view(a);
    const more = entries(titleGestures(v.shown, v.ctx).more, v.ctx);
    const items: MenuItem[] = [];
    if (more.length) items.push({ header: tr("Cet écran") }, ...this.menuItems(more), "sep");
    items.push({
      label: tr("Actualiser"),
      icon: "refresh",
      action: () => {
        void this.loadList(true);
        void this.loadScreen(true);
      },
    });
    items.push("sep");
    if (a.project && a.mine) {
      const p = a.project;
      items.push({ label: tr("Qui peut l'ouvrir"), icon: "users", action: () => this.shell.go(sheetRoute(p.id, "reglages")) });
      items.push({ label: tr`Son projet · ${p.title || `n° ${p.id}`}`, icon: "flag", action: () => this.shell.go(sheetRoute(p.id)) });
    }
    if (a.mine) items.push({ label: tr("Demander à Mika de la modifier"), icon: "sparkle", action: () => this.hooks.ask(tr`Dans l'app « ${a.title} », j'aimerais `) });
    items.push("sep", { label: tr("À propos de cette app"), icon: "info", action: () => this.about(a) });
    openMenu(anchor, items);
  }

  private about(a: AppItem): void {
    openModal({
      title: a.title,
      size: "narrow",
      body: `<p class="lede">${h(a.description)}</p><dl class="kv" style="margin-top:14px">
          <dt>${tr`Écrite par`}</dt><dd>${tr`Mika`}</dd>
          <dt>${tr`Projet`}</dt><dd>${a.project ? h(a.project.title || `n° ${a.project.id}`) : tr("aucun")}</dd>
          <dt>${trc("propriétaire", "À")}</dt><dd>${a.mine ? tr("toi") : h(a.owner || tr("une autre personne"))}</dd>
          <dt>${tr`Tu peux`}</dt><dd>${a.can.act ? tr("la lire et t'en servir") : tr("la lire")}</dd>
          <dt>${tr`Ses données`}</dt><dd>${tr`dans sa base à elle, sur ce serveur`}</dd>
          <dt>${tr`Version`}</dt><dd>${a.version}</dd></dl>`,
    });
  }

  private searchEntries(): PaletteEntry[] {
    return paletteEntries(this.list.value ?? []).map((e) => ({ ...e, icon: iconName(e.icon) }));
  }
}

export function appsScreen(shell: Shell, hooks: AppsHooks): ScreenDef {
  return new AppsScreen(shell, hooks).def();
}
