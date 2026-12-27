/**
 * « Prendre la main » (ADR 0402) : l'onglet de son Chrome en direct dans une fenêtre, d'où qu'elle soit, pour passer
 * elle-même un contrôle ou se connecter. Le protocole : `backend/docs/protocole-moi/navigateur.md` ; la règle des
 * positions et des touches : `hand.ts`.
 *
 * - **À la souris**, la page répond comme si elle était devant : clics, molette, et le clavier une fois qu'on a cliqué
 *   dedans (un champ invisible le reçoit, pour que les accents se composent).
 * - **Au doigt**, un doigt est la souris (glisser compris : certains contrôles se passent ainsi), deux doigts zooment et
 *   déplacent la vue ; un champ écrit dans la page, caché par défaut comme un mot de passe.
 * - Rien de ce qui passe n'est gardé ici. Fermer la fenêtre rend la main.
 */
import { closeWhy, endWords, EVENTS_MAX, held, keyEvent, modifiers, pictureOf, placed, press, queued, siteName, toPage, typed, WHOLE, zoomed, type Size, type View } from "./hand";
import { handFrame, handUrl, type HandEvent, type HandOut, type Holding } from "../../api/browser";
import { tr } from "../../lang/tr";
import { $, h, on } from "../../shell/dom";
import { closeModal, openModal } from "../../shell/float";
import { ico } from "../../shell/icons";
import "../../styles/ecrans/navigateur.css";

/** Bouger de moins que ça (px d'écran) reste un clic. */
const STILL_PX = 6;
/** Un cran de défilement des boutons (px de la page). */
const STEP_PX = 400;
const NOBODY = { tab: 0, url: "", title: "", tabs: [] as Holding["tabs"] };

export interface TakeOptions {
  /** « C'est fait, dis-le à Mika » : ce qu'il faut faire une fois la main rendue. Sans lui, on la rend seulement. */
  told?: () => void;
}

/** Ouvrir la fenêtre sur un onglet (0 : celui qui arrête Mika, sinon son dernier). */
export function takeHand(tab: number, opts: TakeOptions = {}): void {
  new HandWindow(tab, opts);
}

const iconBtn = (act: string, icon: Parameters<typeof ico>[0], label: string) =>
  `<button class="btn icon ghost sm" type="button" data-hand="${act}" title="${label}" aria-label="${label}">${ico(icon)}</button>`;

class HandWindow {
  private readonly el: HTMLElement;
  private readonly stage: HTMLElement;
  private readonly canvas: HTMLCanvasElement;
  private readonly keys: HTMLTextAreaElement;
  private ws: WebSocket | null = null;
  private at: Omit<Holding, "type"> = NOBODY;
  /** L'onglet de l'image qu'on voit : un geste ne vaut que pour lui. */
  private seen = 0;
  private page: Size = { width: 0, height: 0 };
  private view: View = WHOLE;
  private queue: HandEvent[] = [];
  private flushing = 0;
  private readonly fingers = new Map<number, { x: number; y: number }>();
  /** Le geste d'un doigt ou de la souris : où il a commencé, et si la page l'a déjà reçu. */
  private press: { id: number; x: number; y: number; sent: boolean; b: number; n: number } | null = null;
  private readonly resize: ResizeObserver;
  private readonly watch: MutationObserver;

  constructor(private tab: number, private readonly opts: TakeOptions) {
    this.el = openModal({
      title: tr("Prendre la main"),
      head: `${iconBtn("back", "chev-left", tr("Page précédente"))}${iconBtn("reload", "refresh", tr("Recharger la page"))}`,
      body: `<div class="bw-bar"><span class="bw-site" data-site></span><select data-tabs aria-label="${tr`Onglet`}" hidden></select></div>
        <div class="bw-stage" data-stage><canvas data-page></canvas><textarea class="bw-keys" data-keys tabindex="-1" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="${tr`Le clavier de la page`}"></textarea>
          <div class="bw-scroll">${iconBtn("up", "arrow-up", tr("Monter dans la page"))}${iconBtn("down", "arrow-down", tr("Descendre dans la page"))}</div>
          <div class="bw-over" data-over role="status"></div></div>
        <form class="bw-type" data-type><input type="password" data-text autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="${tr`Touche un champ de la page, puis écris ici`}" aria-label="${tr`Écrire dans la page`}">
          ${iconBtn("eye", "eye", tr("Voir ce que j'écris"))}<button class="btn sm" type="submit">${tr`Écrire`}</button>
          <button class="btn sm" type="button" data-hand="enter">${tr`Entrée`}</button><button class="btn sm" type="button" data-hand="erase">${tr`Effacer`}</button></form>`,
      foot: `<span class="small muted grow">${tr`Mika ne voit pas ce que tu fais ici, et rien n'en est gardé.`}</span>${
        opts.told
          ? `<button class="btn" type="button" data-hand="leave">${tr`Rendre la main`}</button><button class="btn primary" type="button" data-hand="told">${ico("check", "sm")}${tr`C'est fait, dis-le à Mika`}</button>`
          : `<button class="btn primary" type="button" data-hand="leave">${ico("check", "sm")}${tr`Rendre la main`}</button>`
      }`,
    });
    this.el.classList.add("bw-hand");
    this.stage = $("[data-stage]", this.el)!;
    this.canvas = $<HTMLCanvasElement>("[data-page]", this.el)!;
    this.keys = $<HTMLTextAreaElement>("[data-keys]", this.el)!;
    this.listen();
    this.resize = new ResizeObserver(() => this.place());
    this.resize.observe(this.stage);
    // la fenêtre se ferme de bien des façons (Échap, le fond, une autre par-dessus) : partie, la main est rendue
    this.watch = new MutationObserver(() => {
      if (!this.el.isConnected) this.stop();
    });
    this.watch.observe($("#modal-root")!, { childList: true });
    this.open();
  }

  // ── La connexion ───────────────────────────────────────────────────

  private open(): void {
    this.say(tr("Je demande l'onglet à ton navigateur…"));
    const ws = new WebSocket(handUrl());
    ws.binaryType = "arraybuffer";
    this.ws = ws;
    let ended = false;
    ws.onopen = () => this.send({ type: "open", tab: this.tab });
    ws.onmessage = (e: MessageEvent<string | ArrayBuffer>) => {
      if (this.ws !== ws) return;
      if (typeof e.data !== "string") {
        void this.show(e.data);
        return;
      }
      const said = handFrame(e.data);
      if (said?.type === "holding") this.holding(said);
      else if (said) {
        ended = true;
        this.over(said.why);
      }
    };
    ws.onclose = (e) => {
      if (this.ws === ws && !ended) this.over(closeWhy(e.code));
    };
  }

  private send(frame: HandOut): void {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(frame));
  }

  private stop(): void {
    this.watch.disconnect();
    this.resize.disconnect();
    const ws = this.ws;
    this.ws = null;
    ws?.close();
  }

  private leave(told: boolean): void {
    this.stop();
    closeModal(this.el);
    if (told) this.opts.told?.();
  }

  /** La main n'est plus là : pourquoi, et de quoi la reprendre. */
  private over(why: string): void {
    const { text, again } = endWords(why);
    this.seen = 0;
    this.say(text, again);
  }

  private say(text: string, again = false): void {
    const over = $("[data-over]", this.el)!;
    over.hidden = !text;
    over.innerHTML = text ? `<p>${h(text)}</p>${again ? `<button class="btn sm" type="button" data-hand="again">${ico("refresh", "sm")}${tr`Reprendre la main`}</button>` : ""}` : "";
  }

  // ── Ce qu'on voit ──────────────────────────────────────────────────

  private holding(said: Holding): void {
    if (said.tab !== this.at.tab) this.view = WHOLE;
    this.at = said;
    this.tab = said.tab;
    $("[data-site]", this.el)!.innerHTML = `${ico("lock", "xs")}<b>${h(siteName(said.url) || said.url)}</b><span>${h(said.title)}</span>`;
    const tabs = $<HTMLSelectElement>("[data-tabs]", this.el)!;
    tabs.hidden = said.tabs.length < 2;
    tabs.innerHTML = said.tabs.map((t) => `<option value="${t.tab}"${t.tab === said.tab ? " selected" : ""}>${h(t.title)}</option>`).join("");
  }

  private async show(raw: ArrayBuffer): Promise<void> {
    const got = pictureOf(raw);
    if (!got) return;
    let image: ImageBitmap;
    try {
      image = await createImageBitmap(new Blob([got.jpeg], { type: "image/jpeg" }));
    } catch {
      this.send({ type: "seen", seq: got.seq });
      return;
    }
    if (this.ws && got.tab === this.at.tab) {
      this.canvas.width = image.width;
      this.canvas.height = image.height;
      this.canvas.getContext("2d")?.drawImage(image, 0, 0);
      this.page = { width: got.width, height: got.height };
      this.seen = got.tab;
      this.say("");
      this.place();
    }
    image.close();
    this.send({ type: "seen", seq: got.seq });
  }

  private get size(): Size {
    return { width: this.stage.clientWidth, height: this.stage.clientHeight };
  }

  private place(): void {
    if (!this.page.width) return;
    this.view = held(this.size, this.page, this.view);
    const at = placed(this.size, this.page, this.view);
    Object.assign(this.canvas.style, { left: `${at.left}px`, top: `${at.top}px`, width: `${this.page.width * at.scale}px`, height: `${this.page.height * at.scale}px` });
  }

  // ── Ce qu'on y fait ────────────────────────────────────────────────

  private act(...events: HandEvent[]): void {
    if (!this.seen) return;
    for (const e of events) this.queue = queued(this.queue, e);
    this.flushing ||= requestAnimationFrame(() => {
      this.flushing = 0;
      for (let i = 0; i < this.queue.length; i += EVENTS_MAX) this.send({ type: "hand", tab: this.seen, events: this.queue.slice(i, i + EVENTS_MAX) });
      this.queue = [];
    });
  }

  private spot(e: { clientX: number; clientY: number }): { x: number; y: number } {
    const box = this.stage.getBoundingClientRect();
    return { x: e.clientX - box.left, y: e.clientY - box.top };
  }

  private mouse(t: "down" | "up" | "move", at: { x: number; y: number }, b: number, n: number, m: number): void {
    const p = toPage(this.size, this.page, this.view, at.x, at.y);
    // relâché à côté de la page, le bouton se relâche quand même, à son bord
    if (p) this.act({ t, ...p, b, n, m });
    else if (t === "up") this.act({ t, x: 0, y: 0, b, n, m });
  }

  private pointer(e: PointerEvent): void {
    if (!this.seen || (e.target as HTMLElement).closest("button")) return;
    const at = this.spot(e);
    const m = modifiers(e);
    if (e.type === "pointerdown") {
      e.preventDefault();
      this.stage.setPointerCapture(e.pointerId);
      this.fingers.set(e.pointerId, at);
      if (this.fingers.size > 1) { // le deuxième doigt : la vue bouge, plus la souris
        if (this.press?.sent) this.mouse("up", at, this.press.b, 1, m);
        this.press = null;
        return;
      }
      const mouse = e.pointerType === "mouse";
      this.press = { id: e.pointerId, ...at, sent: mouse, b: mouse ? e.button + 1 : 1, n: Math.max(1, Math.min(3, e.detail || 1)) };
      if (mouse) {
        this.keys.focus({ preventScroll: true });
        this.mouse("down", at, this.press.b, this.clicks(at), m);
      }
      return;
    }
    if (e.type === "pointermove") {
      const before = this.fingers.get(e.pointerId);
      if (this.fingers.size === 2 && before) {
        this.pinch(e.pointerId, before, at);
        return;
      }
      if (before) this.fingers.set(e.pointerId, at);
      const p = this.press;
      if (!p) {
        if (e.pointerType === "mouse") this.mouse("move", at, 0, 1, m);
        return;
      }
      if (!p.sent) {
        if (Math.hypot(at.x - p.x, at.y - p.y) < STILL_PX) return;
        this.mouse("move", p, 0, 1, m);
        this.mouse("down", p, p.b, 1, m);
        p.sent = true;
      }
      this.mouse("move", at, p.b, 1, m);
      return;
    }
    this.fingers.delete(e.pointerId);
    const p = this.press;
    if (!p || p.id !== e.pointerId) return;
    this.press = null;
    if (!p.sent && e.type === "pointerup") {
      this.mouse("move", p, 0, 1, m);
      this.mouse("down", p, 1, this.clicks(p), m);
    }
    if (p.sent || e.type === "pointerup") this.mouse("up", at, p.b, this.last.n, m);
  }

  /** Le combientième clic au même endroit : deux de suite choisissent un mot. */
  private last = { x: 0, y: 0, at: 0, n: 1 };
  private clicks(p: { x: number; y: number }): number {
    const now = performance.now();
    const again = now - this.last.at < 400 && Math.hypot(p.x - this.last.x, p.y - this.last.y) < STILL_PX;
    this.last = { x: p.x, y: p.y, at: now, n: again ? Math.min(3, this.last.n + 1) : 1 };
    return this.last.n;
  }

  private pinch(id: number, before: { x: number; y: number }, now: { x: number; y: number }): void {
    const other = [...this.fingers].find(([k]) => k !== id)![1];
    const gap = (p: { x: number; y: number }) => Math.hypot(p.x - other.x, p.y - other.y) || 1;
    const middle = { x: (now.x + other.x) / 2, y: (now.y + other.y) / 2 };
    const moved = { ...this.view, x: this.view.x + (now.x - before.x) / 2, y: this.view.y + (now.y - before.y) / 2 };
    this.view = zoomed(this.size, this.page, moved, gap(now) / gap(before), middle.x, middle.y);
    this.fingers.set(id, now);
    this.place();
  }

  private scroll(dx: number, dy: number, at?: { x: number; y: number }, m = 0): void {
    const p = at ? toPage(this.size, this.page, this.view, at.x, at.y) : { x: this.page.width / 2, y: this.page.height / 2 };
    if (p) this.act({ t: "wheel", ...p, dx, dy, m });
  }

  private write(): void {
    const input = $<HTMLInputElement>("[data-text]", this.el)!;
    if (input.value) this.act(...typed(input.value));
    else this.act(...press("Enter")); // la touche « Entrée » du clavier d'un téléphone, sur un champ vide
    input.value = "";
  }

  private listen(): void {
    for (const name of ["pointerdown", "pointermove", "pointerup", "pointercancel"] as const) this.stage.addEventListener(name, (e) => this.pointer(e));
    this.stage.addEventListener("contextmenu", (e) => e.preventDefault());
    this.stage.addEventListener("wheel", (e) => {
      e.preventDefault();
      const px = e.deltaMode === 1 ? 40 : e.deltaMode === 2 ? this.stage.clientHeight : 1;
      this.scroll(e.deltaX * px, e.deltaY * px, this.spot(e), modifiers(e));
    }, { passive: false });
    const key = (down: boolean) => (e: KeyboardEvent) => {
      const event = keyEvent(e, down);
      e.stopPropagation(); // Échap et les raccourcis de Mika sont à la page, tant qu'on y est
      if (!event) return;
      e.preventDefault();
      this.act(event);
    };
    this.keys.addEventListener("keydown", key(true));
    this.keys.addEventListener("keyup", key(false));
    // un accent composé, un caractère choisi dans une palette, un texte collé : du texte
    this.keys.addEventListener("input", (e) => {
      if ((e as InputEvent).isComposing) return;
      this.act(...typed(this.keys.value));
      this.keys.value = "";
    });
    this.keys.addEventListener("compositionend", () => {
      this.act(...typed(this.keys.value));
      this.keys.value = "";
    });
    $<HTMLFormElement>("[data-type]", this.el)!.addEventListener("submit", (e) => {
      e.preventDefault();
      this.write();
    });
    $<HTMLSelectElement>("[data-tabs]", this.el)!.addEventListener("change", (e) => {
      this.send({ type: "look", tab: Number((e.target as HTMLSelectElement).value) });
    });
    on(this.el, "[data-hand]", "click", (_e, b) => this.button(b.dataset.hand ?? "", b));
  }

  private button(name: string, b: HTMLElement): void {
    switch (name) {
      case "back":
      case "reload":
        this.send({ type: "go", how: name });
        break;
      case "up":
      case "down":
        this.scroll(0, name === "up" ? -STEP_PX : STEP_PX);
        break;
      case "enter":
        if ($<HTMLInputElement>("[data-text]", this.el)!.value) this.write();
        this.act(...press("Enter"));
        break;
      case "erase":
        this.act(...press("Backspace"));
        break;
      case "eye": {
        const input = $<HTMLInputElement>("[data-text]", this.el)!;
        input.type = input.type === "password" ? "text" : "password";
        b.setAttribute("aria-pressed", String(input.type === "text"));
        input.focus();
        break;
      }
      case "again":
        this.ws?.close();
        this.open();
        break;
      case "leave":
      case "told":
        this.leave(name === "told");
        break;
    }
  }
}
