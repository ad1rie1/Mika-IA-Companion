/**
 * Le lecteur d'une session (`#serveurs/sessions/<s>[/<seconde>|/t<instant>]`, ADR 0334) : l'écran enregistré
 * (asciicast), rejoué dans un xterm en lecture seule — lecture et pause, la vitesse, sauter les silences, la frise et la
 * liste de ce qui a été repéré (les commandes, celles de Mika en rebond, les injections par leur nom) ; qui, quand,
 * par où, d'où ; « Télécharger (.cast) ». La forme : la maquette validée (`serveurs-terminal.js`, `vueLecteur`).
 *
 * L'écran se lit page par page (`…/ecran`), en entier avant de jouer. Une session encore ouverte se relit jusqu'à ce
 * que son écran a déjà enregistré (ADR 0334 : même celle d'une autre personne, sur ta machine) ; « Relire la suite »
 * reprend le reste. Un écran qui n'est plus gardé (90 jours par défaut) : ses commandes et leurs sorties, masquées.
 */
import { decimal, tr } from "../../lang/tr";
import {
  closeSession,
  fetchScreen,
  fetchSession,
  type CastEvent,
  type Command,
  type ScreenPage,
  type SessionSheet,
} from "../../api/servers";
import { ApiError } from "../../api/moi";
import { mikaAvatar } from "../../mika/face";
import { $, $$, h, on } from "../../shell/dom";
import { toast } from "../../shell/float";
import { ico } from "../../shell/icons";
import { confirmModal, dateWords, dayWords, errorBlock, loadingBlock, personAvatar, toastFailure } from "../../shared/kit";
import type { Screen } from "./xterm";
import { durationWords, hhmm, hhmmss, isHer, machineHash, marksOf, mmss, originWords, routeWords, sessionHash, skipSilence, whoName, type Mark } from "./words";

/** Au plus tant de pages d'écran lues (au plus 5 000 événements chacune, `SCREEN_EVENTS_MAX` du serveur) : au-delà, la fin n'est pas rejouée. */
const MAX_PAGES = 60;
const TICK_MS = 100;

let SCREEN_MODULE: Promise<typeof import("./xterm")> | null = null;

function loadXterm(): Promise<typeof import("./xterm")> {
  SCREEN_MODULE ??= import("./xterm");
  return SCREEN_MODULE;
}

/** Les repères de la frise et de la liste, avec la sorte de la session (ceux d'une session de Mika sont les siens). */
interface Rep extends Mark {
  her: boolean;
}

export interface PlayerHost {
  go(hash: string): void;
  keep(): { sessions: number; screens: number } | null;
  touched(): void;
}

export class Player {
  private body: HTMLElement | null = null;
  private id = 0;
  private sheet: SessionSheet | null = null;
  private error: unknown = null;
  private events: CastEvent[] = [];
  private header: ScreenPage["header"] | null = null;
  private duration = 0;
  private complete = true;
  private stillOpen = false;
  /** Pas d'écran gardé : ses commandes seulement. */
  private noScreen = false;
  private loading = false;
  private seq = 0;
  private t = 0;
  private playing = false;
  private speed = 1;
  private skip = true;
  private timer = 0;
  private screen: Screen | null = null;
  private readonly host: HTMLDivElement;
  /** Jusqu'où l'écran a été écrit : l'événement suivant, et le temps. */
  private written = 0;
  private writtenT = -1;
  private wanted: { at: number | null; atMs: number | null } = { at: null, atMs: null };

  constructor(private readonly owner: PlayerHost) {
    this.host = document.createElement("div");
    this.host.className = "sv-screen sv-xterm sv-replay";
    addEventListener("keydown", (e) => {
      if (e.key !== " " || !this.body?.isConnected || !$(".sv-player", this.body)) return;
      const t = e.target as HTMLElement;
      if (t.closest("input, textarea, button, select, [contenteditable]")) return;
      e.preventDefault();
      this.toggle();
    });
  }

  /** Quitter le lecteur : la lecture s'arrête. */
  leave(): void {
    this.pause();
  }

  render(body: HTMLElement, session: number, at: number | null, atMs: number | null): void {
    this.body = body;
    const fresh = session !== this.id;
    if (fresh) {
      this.pause();
      this.id = session;
      this.sheet = null;
      this.error = null;
      this.events = [];
      this.header = null;
      this.duration = 0;
      this.noScreen = false;
      this.written = 0;
      this.writtenT = -1;
      this.screen?.term.reset();
    }
    if (fresh || at !== this.wanted.at || atMs !== this.wanted.atMs) this.wanted = { at, atMs };
    if (fresh) void this.load();
    this.paint();
  }

  private async load(more = false): Promise<void> {
    const seq = ++this.seq;
    this.loading = true;
    if (!more) this.paint();
    try {
      const sheet = await fetchSession(this.id);
      if (seq !== this.seq) return;
      this.sheet = sheet;
      if (sheet.screen) {
        let offset = more ? this.events.length : 0;
        const got: CastEvent[] = more ? [...this.events] : [];
        for (let page = 0; page < MAX_PAGES; page++) {
          let p: ScreenPage;
          try {
            p = await fetchScreen(this.id, offset);
          } catch (err) {
            if (err instanceof ApiError && err.status === 404) {
              this.noScreen = true;
              break;
            }
            throw err;
          }
          if (seq !== this.seq) return;
          this.header = p.header;
          got.push(...p.events);
          this.duration = p.duration;
          this.complete = p.complete;
          this.stillOpen = p.open;
          if (p.next === null || !p.events.length) break;
          offset = p.next;
        }
        this.events = got;
      } else this.noScreen = true;
      this.error = null;
      if (!more) this.place();
    } catch (err) {
      if (seq !== this.seq) return;
      this.error = err;
    }
    this.loading = false;
    this.paint();
  }

  /** Le moment voulu : la seconde de la route, l'instant d'une commande trouvée (un peu avant), sinon la fin. */
  private place(): void {
    const s = this.sheet;
    let t = this.duration;
    if (this.wanted.at !== null) t = this.wanted.at;
    else if (this.wanted.atMs !== null && s) t = (this.wanted.atMs - s.started) / 1000 - 1;
    this.t = Math.max(0, Math.min(this.duration, t));
  }

  // ── Le dessin ──────────────────────────────────────────────────────

  private reps(): Rep[] {
    const her = isHer(this.sheet?.who);
    return marksOf(this.events).map((m) => ({ ...m, her: (her || m.kind === "k") && m.kind !== "i" }));
  }

  private clock(t: number): string {
    return this.sheet ? hhmmss(this.sheet.started + t * 1000) : mmss(t);
  }

  private paint(): void {
    const body = this.body;
    if (!body?.isConnected) return;
    const s = this.sheet;
    if (!s) {
      body.innerHTML = `<div class="sv-player">${this.error ? errorBlock(this.error, tr("Impossible de lire cette session")) : loadingBlock()}</div>`;
      return;
    }
    const reps = this.reps();
    const caption = this.noScreen ? tr`${ico("terminal", "xs")}Ses commandes et leurs sorties, masquées` : `${ico("monitor", "xs")}${tr`L'écran, rejoué`} · <span data-sv-horloge>${h(this.clock(this.t))}</span>`;
    body.innerHTML = `<div class="sv-player">
      <div class="sv-pl-top"><a class="btn sm ghost" href="${sessionHash()}">${ico("chev-left", "sm")}${tr`Sessions`}</a>${this.metaMarkup(s)}</div>
      ${this.stillOpen || s.open ? `<div class="sv-alert sv-pl-open">${ico("history", "sm")}<div class="grow"><b>${tr`Session en cours`}</b><span class="small">${tr`Tu la relis jusqu'à sa dernière minute enregistrée.`}</span></div><button class="btn sm" type="button" data-sv-pl-more>${ico("refresh", "sm")}${tr`Relire la suite`}</button>${s.can_close && !s.who.me ? `<button class="btn sm ghost danger" type="button" data-sv-pl-close>${tr`Fermer sa session`}</button>` : ""}</div>` : ""}
      <div class="sv-pl-main">
        <div class="sv-pl-screen"><div class="sv-pl-cap">${caption}</div>
          ${this.noScreen ? `<div class="sv-screen sv-pl-cmds">${this.commandsMarkup(s)}</div>` : '<div data-sv-replay-slot></div>'}</div>
        <aside class="sv-pl-side"><div class="sv-pl-side-h"><b>${tr`Repéré`}</b><span class="cnt">${this.noScreen ? s.commands.length : reps.length}</span></div>
          <ol class="sv-pl-reps">${this.noScreen ? s.commands.map((c) => `<li><span class="sv-pl-cmdrow k-c${isHer(c.who) ? " her" : ""}"><time>${h(hhmmss(c.at))}</time><span class="sv-rep-ico">${ico("terminal", "xs")}</span><span class="sv-rep-q"><code>${h(c.text)}</code></span></span></li>`).join("")
    : reps.map((r, i) => `<li data-sv-rep="${i}"><button type="button" data-sv-goto="${r.t}" class="k-${r.kind}${r.her ? " her" : ""}">
            <time>${h(this.clock(r.t))}</time><span class="sv-rep-ico">${ico(r.kind === "i" ? "key" : "terminal", "xs")}</span><span class="sv-rep-q">${r.kind === "i" ? tr`injection de « ${h(r.text)} »` : `<code>${h(r.text)}</code>`}</span></button></li>`).join("")}</ol>
          <p class="sv-pl-note small muted">${s.origin === "terminal" ? tr("Les commandes sont repérées dans l'écran, que le shell renvoie. Les frappes ne sont pas enregistrées : un mot de passe tapé à la main n'y est pas.") : tr("Ce qu'elle a lancé, tel quel : une référence au coffre reste une référence, jamais la valeur.")}</p></aside>
      </div>
      ${this.noScreen ? "" : `<div class="sv-pl-bar"><button class="btn sm icon" type="button" data-sv-start title="${tr`Au début`}" aria-label="${tr`Au début`}">${ico("sv-debut", "sm")}</button>
        <button class="btn icon primary sv-pl-play" type="button" data-sv-play title="${tr`Lecture / pause (espace)`}" aria-label="${tr`Lecture / pause`}">${ico(this.playing ? "pause" : "play", "sm")}</button>
        <span class="sv-pl-temps num" data-sv-time>${mmss(this.t)} / ${mmss(this.duration)}</span>
        ${this.friseMarkup(reps)}
        <div class="seg" data-seg="sv-speed" role="group" aria-label="${tr`Vitesse`}">${[0.5, 1, 2, 4].map((v) => `<button type="button" data-v="${v}" aria-pressed="${this.speed === v}">${decimal(String(v))}×</button>`).join("")}</div>
        <label class="row small sv-pl-sil"><span class="switch"><input type="checkbox" data-sv-silences${this.skip ? " checked" : ""}><i></i></span>${tr`Sauter les silences`}</label></div>`}
    </div>`;
    if (this.noScreen) return;
    const slot = $<HTMLElement>("[data-sv-replay-slot]", body);
    slot?.replaceWith(this.host);
    void this.ensureScreen().then(() => {
      this.seek(this.t);
      this.update();
    });
  }

  private metaMarkup(s: SessionSheet): string {
    const now = Date.now();
    const keep = this.owner.keep();
    const end = s.ended || (s.started + this.duration * 1000);
    const kept = this.noScreen
      ? tr`ses commandes, leur code et leur sortie masquée${keep ? tr` : ${keep.sessions} jours` : ""}`
      : keep ? tr`l'écran jusqu'au ${dateWords(s.started + keep.screens * 86_400_000, now)} · les commandes ${keep.sessions >= 365 && keep.sessions % 365 === 0 ? (keep.sessions === 365 ? tr("un an") : tr`${keep.sessions / 365} ans`) : tr`${keep.sessions} jours`}` : tr("l'écran et les commandes");
    const avatar = isHer(s.who) ? mikaAvatar("lg") : personAvatar(s.who.name || "?", "lg");
    const from = s.origin === "pro" ? tr("mode pro") : s.origin === "chat" ? "chat" : originWords(s.origin);
    return `<div class="sv-pl-meta">
      <div class="sv-pl-qui">${avatar}<div><b>${h(whoName(s.who, true))}</b><small>${h(from)}${s.for && !s.for.me ? tr` · pour ${h(whoName(s.for))}` : s.for?.me && isHer(s.who) ? tr(", à ta demande") : ""}</small></div></div>
      <dl class="sv-pl-kv"><div><dt>${tr`Machine`}</dt><dd><a href="${machineHash(s.machine.id)}">${h(s.machine.name)}</a></dd></div>
        <div><dt>${tr`Compte`}</dt><dd><code>${h(s.user)}</code></dd></div><div><dt>${tr`Par où`}</dt><dd>${h(routeWords(s.route))}</dd></div>
        <div><dt>${tr`Quand`}</dt><dd>${h(dayWords(s.started, now))} · ${h(hhmm(s.started))} → ${s.open ? tr("en cours") : h(hhmm(end))}${s.open ? "" : ` · ${h(durationWords(end - s.started))}`}</dd></div>
        <div><dt>${tr`Gardé`}</dt><dd>${h(kept)}</dd></div>${s.closed_by && !s.closed_by.me ? `<div><dt>${tr`Fermée par`}</dt><dd>${h(whoName(s.closed_by))}${s.reason ? ` · ${h(s.reason)}` : ""}</dd></div>` : ""}</dl>
      <div class="sv-pl-act"><button class="btn sm" type="button" data-sv-cast>${ico("download", "sm")}<span class="lbl">${this.noScreen ? tr("Télécharger") : tr("Télécharger (.cast)")}</span></button></div></div>`;
  }

  private commandsMarkup(s: SessionSheet): string {
    if (!s.commands.length) return `<p class="sv-l sys">${tr`Aucune commande repérée dans cette session.`}</p>`;
    // dans un terminal, une commande d'elle est tapée dans le shell (ADR 0343) ; « Tout accepter » : sans carte
    const typed = (c: Command) => isHer(c.who) && s.origin === "terminal"
      ? `<span class="tag mika" title="${tr`Tapée par Mika dans ce shell${c.grant === "confiance" ? tr(", en « Tout accepter »") : ""}`}">${ico("sparkle", "xs")}${c.grant === "confiance" ? tr("Tout accepter") : tr("Mika")}</span>` : "";
    return s.commands.map((c) => `<div class="sv-mc"><div class="sv-mc-h"><time>${h(hhmmss(c.at))}</time><code class="ellipsis">${h(c.text)}</code>${typed(c)}${c.grant === "trente" ? `<span class="tag mika" title="${tr`Pendant les 30 min accordées`}">${tr`30 min`}</span>` : ""}${c.exit_status === null ? "" : `<span class="tag ${c.exit_status ? "danger" : "ok"}">${c.exit_status}</span>`}${c.duration_ms ? `<span class="sv-mc-d">${h(durationWords(c.duration_ms))}</span>` : ""}</div>
      ${c.output ? `<pre class="sv-mc-out">${h(c.output)}${c.output_cut ? "\n…" : ""}</pre>` : ""}</div>`).join("");
  }

  private friseMarkup(reps: readonly Rep[]): string {
    const d = this.duration || 1;
    const p = (this.t / d) * 100;
    return `<div class="sv-frise" data-sv-frise title="${tr`Cliquer pour aller à ce moment`}">
      <div class="sv-fr-track" data-sv-track><i class="sv-fr-fait" style="width:${p}%"></i></div>
      ${reps.map((r) => `<button class="sv-fr-m k-${r.kind}${r.her ? " her" : ""}" type="button" style="left:${(r.t / d) * 100}%" data-sv-goto="${r.t}" title="${h(this.clock(r.t))} · ${h(r.kind === "i" ? tr`injection de « ${r.text} »` : r.text)}">${r.kind === "i" ? ico("key", "xs") : ""}</button>`).join("")}
      <i class="sv-fr-tete" style="left:${p}%"></i></div>`;
  }

  /** Ce qui bouge pendant la lecture : la frise, le temps, l'horloge, le bouton, les repères passés. */
  private update(): void {
    const root = this.body && $<HTMLElement>(".sv-player", this.body);
    if (!root) return;
    const d = this.duration || 1;
    const p = `${(this.t / d) * 100}%`;
    const done = $<HTMLElement>(".sv-fr-fait", root);
    if (done) done.style.width = p;
    const head = $<HTMLElement>(".sv-fr-tete", root);
    if (head) head.style.left = p;
    const time = $<HTMLElement>("[data-sv-time]", root);
    if (time) time.textContent = `${mmss(this.t)} / ${mmss(this.duration)}`;
    const clock = $<HTMLElement>("[data-sv-horloge]", root);
    if (clock) clock.textContent = this.clock(this.t);
    const play = $<HTMLElement>("[data-sv-play]", root);
    if (play) play.innerHTML = ico(this.playing ? "pause" : "play", "sm");
    const passed = this.reps().filter((r) => r.t <= this.t + 0.01).length;
    $$<HTMLElement>("[data-sv-rep]", root).forEach((li, i) => {
      li.classList.toggle("passe", i < passed);
      li.classList.toggle("ici", i === passed - 1);
    });
  }

  private async ensureScreen(): Promise<void> {
    if (this.screen) return;
    const mod = await loadXterm();
    if (this.screen) return;
    const hd = this.header;
    this.screen = mod.makeScreen({ readOnly: true, cols: hd?.width || 80, rows: hd?.height || 24 });
    this.screen.term.open(this.host);
  }

  /** L'écran au temps `t` : depuis le début s'il faut revenir en arrière, sinon la suite. */
  private seek(t: number): void {
    const term = this.screen?.term;
    if (!term) return;
    if (t < this.writtenT) {
      term.reset();
      this.written = 0;
      this.writtenT = -1;
    }
    if (this.written === 0 && this.header) term.resize(this.header.width || 80, this.header.height || 24);
    let out = "";
    while (this.written < this.events.length && this.events[this.written][0] <= t + 1e-6) {
      const [, kind, data] = this.events[this.written];
      if (kind === "o") out += data;
      else if (kind === "r") {
        if (out) {
          term.write(out);
          out = "";
        }
        const m = /^(\d{1,4})x(\d{1,4})$/.exec(data);
        if (m) term.resize(Math.max(2, Number(m[1])), Math.max(2, Number(m[2])));
      }
      this.written++;
    }
    if (out) term.write(out);
    this.writtenT = t;
  }

  private go(t: number): void {
    this.t = Math.max(0, Math.min(this.duration, t));
    this.seek(this.t);
    this.update();
  }

  private toggle(): void {
    if (this.noScreen || !this.sheet) return;
    if (this.playing) this.pause();
    else {
      if (this.t >= this.duration) this.go(0);
      this.play();
    }
    this.update();
  }

  private play(): void {
    window.clearInterval(this.timer);
    this.playing = true;
    this.timer = window.setInterval(() => {
      if (!this.body?.isConnected || !$(".sv-player", this.body)) {
        this.pause();
        return;
      }
      let t = this.t + (TICK_MS / 1000) * this.speed;
      if (this.skip) t = Math.max(t, skipSilence(this.events, this.t));
      if (t >= this.duration) {
        t = this.duration;
        this.pause();
      }
      this.go(t);
    }, TICK_MS);
  }

  private pause(): void {
    window.clearInterval(this.timer);
    this.timer = 0;
    this.playing = false;
  }

  // ── Les gestes ─────────────────────────────────────────────────────

  mount(section: HTMLElement): void {
    on(section, "[data-sv-play]", "click", () => this.toggle());
    on(section, "[data-sv-start]", "click", () => this.go(0));
    on(section, "[data-sv-goto]", "click", (_e, b) => this.go(Number(b.dataset.svGoto) + 0.05));
    on(section, "[data-sv-track]", "click", (e, b) => {
      const r = b.getBoundingClientRect();
      this.go(Math.max(0, Math.min(1, ((e as MouseEvent).clientX - r.left) / r.width)) * this.duration);
    });
    on(section, "[data-sv-cast]", "click", () => this.download());
    on(section, "[data-sv-pl-more]", "click", () => void this.load(true));
    on(section, "[data-sv-pl-close]", "click", () => void this.closeOther());
    section.addEventListener("change", (e) => {
      const t = e.target as HTMLInputElement;
      if (t.matches("[data-sv-silences]")) this.skip = t.checked;
    });
    section.addEventListener("mika:seg", (e) => {
      const d = (e as CustomEvent<{ name: string; value: string }>).detail;
      if (d.name === "sv-speed") this.speed = Number(d.value) || 1;
    });
  }

  private async closeOther(): Promise<void> {
    const s = this.sheet;
    if (!s) return;
    const who = whoName(s.who);
    const ok = await confirmModal({ title: tr`Fermer la session de ${who}`, text: tr`Son terminal se ferme tout de suite et le lui dit ; son enregistrement s'arrête là. ${who} le verra.`, ok: tr("Fermer sa session"), danger: true });
    if (!ok) return;
    try {
      await closeSession(s.id, tr("fermée par le propriétaire de la machine"));
      toast(tr`La session de ${who} est fermée`, { ico: "x" });
      this.owner.touched();
      void this.load(true);
    } catch (err) {
      toastFailure(err);
    }
  }

  /** L'enregistrement au format asciicast (v2), tel que le serveur l'a gardé : sans aucune valeur injectée ; sans écran,
   *  ses commandes et leurs sorties en texte. */
  private download(): void {
    const s = this.sheet;
    if (!s) return;
    let text: string;
    let name: string;
    if (this.noScreen) {
      text = s.commands.map((c) => `# ${hhmmss(c.at)} · ${whoName(c.who)}${c.exit_status !== null ? tr` · code ${c.exit_status}` : ""}\n$ ${c.text}\n${c.output}${c.output_cut ? "\n…" : ""}\n`).join("\n");
      name = `session-${s.id}.txt`;
    } else {
      const hd = this.header;
      const head = { version: 2, width: hd?.width || 80, height: hd?.height || 24, timestamp: hd?.timestamp ?? Math.floor(s.started / 1000), ...(hd?.title ? { title: hd.title } : {}) };
      text = `${[JSON.stringify(head), ...this.events.map((e) => JSON.stringify(e))].join("\n")}\n`;
      name = `session-${s.id}.cast`;
    }
    const url = URL.createObjectURL(new Blob([text], { type: this.noScreen ? "text/plain" : "application/x-asciicast" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 2000);
  }
}
