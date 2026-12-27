/**
 * La main sur un onglet de son navigateur (ADR 0402), sans DOM : lire une image reçue, savoir où un doigt ou la souris
 * tombe dans la page, traduire une touche, zoomer et déplacer la vue, et ce que dit la fin. La fenêtre : `window.ts`.
 */
import type { HandEvent } from "../../api/browser";
import { tr } from "../../lang/tr";

/** L'en-tête d'une image, puis un JPEG (`backend/docs/protocole-moi/navigateur.md`). */
const HEADER = 12;
/** Ce qu'une trame porte de gestes, et ce qu'un texte pèse, au plus. */
export const EVENTS_MAX = 64;
export const TEXT_MAX = 4_000;
export const ZOOM_MAX = 6;

export interface Picture {
  tab: number;
  /** La taille de la page (px CSS), pas celle de l'image. */
  width: number;
  height: number;
  seq: number;
  jpeg: Uint8Array<ArrayBuffer>;
}

export function pictureOf(raw: ArrayBuffer): Picture | null {
  if (raw.byteLength <= HEADER) return null;
  const view = new DataView(raw);
  const width = view.getUint16(4);
  const height = view.getUint16(6);
  if (!width || !height) return null;
  return { tab: view.getUint32(0), width, height, seq: view.getUint32(8), jpeg: new Uint8Array(raw, HEADER) };
}

export interface Size {
  width: number;
  height: number;
}

/** La vue : le zoom (1 : la page tient en entier), et de combien elle est décalée du centre (px d'écran). */
export interface View {
  zoom: number;
  x: number;
  y: number;
}

export const WHOLE: View = { zoom: 1, x: 0, y: 0 };

/** L'échelle qui fait tenir la page en entier. */
export function fit(stage: Size, page: Size): number {
  return Math.min(stage.width / page.width, stage.height / page.height);
}

/** Où la page se dessine dans la scène, et à quelle échelle. */
export function placed(stage: Size, page: Size, view: View): { left: number; top: number; scale: number } {
  const scale = fit(stage, page) * view.zoom;
  return { scale, left: (stage.width - page.width * scale) / 2 + view.x, top: (stage.height - page.height * scale) / 2 + view.y };
}

/** Un point de la scène, dans la page ; `null` : à côté. */
export function toPage(stage: Size, page: Size, view: View, x: number, y: number): { x: number; y: number } | null {
  const at = placed(stage, page, view);
  const px = (x - at.left) / at.scale;
  const py = (y - at.top) / at.scale;
  return px < 0 || py < 0 || px > page.width || py > page.height ? null : { x: Math.round(px * 10) / 10, y: Math.round(py * 10) / 10 };
}

/** La vue ne laisse pas la page sortir de la scène ; une page plus petite qu'elle reste au milieu. */
export function held(stage: Size, page: Size, view: View): View {
  const zoom = Math.min(ZOOM_MAX, Math.max(1, view.zoom));
  const scale = fit(stage, page) * zoom;
  const room = (all: number, seen: number) => Math.max(0, (all * scale - seen) / 2);
  const inside = (v: number, by: number) => Math.min(by, Math.max(-by, v)) || 0;
  return { zoom, x: inside(view.x, room(page.width, stage.width)), y: inside(view.y, room(page.height, stage.height)) };
}

/** Zoomer de `by` autour d'un point de la scène : ce qui était dessous y reste. */
export function zoomed(stage: Size, page: Size, view: View, by: number, x: number, y: number): View {
  const zoom = Math.min(ZOOM_MAX, Math.max(1, view.zoom * by));
  const k = zoom / view.zoom;
  const cx = x - stage.width / 2;
  const cy = y - stage.height / 2;
  return held(stage, page, { zoom, x: cx - (cx - view.x) * k, y: cy - (cy - view.y) * k });
}

export function modifiers(e: { altKey: boolean; ctrlKey: boolean; metaKey: boolean; shiftKey: boolean }): number {
  return (e.altKey ? 1 : 0) | (e.ctrlKey ? 2 : 0) | (e.metaKey ? 4 : 0) | (e.shiftKey ? 8 : 0);
}

/** Les touches que le navigateur de la personne garde : coller passe par le texte collé, le reste est à sa page. */
const KEPT = new Set(["v", "r", "w", "t", "n"]);

export interface Pressed {
  key: string;
  code: string;
  keyCode: number;
  altKey: boolean;
  ctrlKey: boolean;
  metaKey: boolean;
  shiftKey: boolean;
  isComposing?: boolean;
  getModifierState?(name: string): boolean;
}

/** Une touche du clavier → un geste ; `null` : elle ne part pas (un accent en train de se composer, un raccourci du
 *  navigateur de la personne). */
export function keyEvent(e: Pressed, down: boolean): HandEvent | null {
  if (e.isComposing || e.key === "Dead" || e.key === "Process" || e.key === "Unidentified") return null;
  // AltGr se dit Ctrl + Alt sous Windows : « @ » est une lettre, pas un raccourci
  const letter = e.key.length === 1 && (e.getModifierState?.("AltGraph") || !(e.ctrlKey || e.metaKey || e.altKey));
  if (!letter && (e.ctrlKey || e.metaKey) && KEPT.has(e.key.toLowerCase())) return null;
  const text = !down ? "" : letter ? e.key : e.key === "Enter" ? "\r" : "";
  return { t: "key", down, key: e.key, code: e.code, vk: e.keyCode & 255, text, m: letter ? modifiers({ ...plain, shiftKey: e.shiftKey }) : modifiers(e) };
}

const plain = { altKey: false, ctrlKey: false, metaKey: false, shiftKey: false };

/** Une touche entière, comme un bouton la presse. */
export function press(key: "Enter" | "Tab" | "Backspace"): HandEvent[] {
  const vk = { Enter: 13, Tab: 9, Backspace: 8 }[key];
  const at = { t: "key" as const, key, code: key, vk, m: 0 };
  return [{ ...at, down: true, text: key === "Enter" ? "\r" : "" }, { ...at, down: false, text: "" }];
}

/** Un texte, en morceaux qui tiennent dans une trame. */
export function typed(text: string): HandEvent[] {
  const out: HandEvent[] = [];
  for (let i = 0; i < text.length; i += TEXT_MAX) out.push({ t: "text", text: text.slice(i, i + TEXT_MAX) });
  return out;
}

/** Ajouter un geste à ceux qui attendent de partir : deux passages de suite n'en font qu'un. */
export function queued(events: HandEvent[], e: HandEvent): HandEvent[] {
  const last = events[events.length - 1];
  if (e.t === "move" && last?.t === "move" && last.b === e.b) return [...events.slice(0, -1), e];
  if (e.t === "wheel" && last?.t === "wheel") return [...events.slice(0, -1), { ...e, dx: last.dx + e.dx, dy: last.dy + e.dy }];
  return [...events, e];
}

/** Pourquoi la main n'est plus là, et s'il y a de quoi la reprendre d'ici. */
export function endWords(why: string): { text: string; again: boolean } {
  switch (why) {
    case "away": return { text: tr("Ton navigateur n'est pas branché. Ouvre ton Chrome : l'extension se rebranche d'elle-même."), again: true };
    case "left": return { text: tr("Ton navigateur s'est débranché."), again: true };
    case "paused": return { text: tr("Tu as coupé Mika dans l'extension : l'onglet ne se montre plus."), again: false };
    case "tab": return { text: tr("Mika n'a pas d'onglet ouvert à montrer."), again: false };
    case "taken": return { text: tr("Une autre de tes fenêtres a pris la main."), again: true };
    case "closed": return { text: tr("L'onglet s'est fermé."), again: false };
    case "cancelled": return { text: tr("« Annuler » a été cliqué dans Chrome : l'onglet ne se montre plus."), again: true };
    case "signed_out": return { text: tr("Ta session est finie : reconnecte-toi."), again: false };
    case "insecure": return { text: tr("Refusé sur cette connexion : seulement en https, ou depuis ton réseau local."), again: false };
    case "cut": return { text: tr("La connexion est coupée."), again: true };
    default: return { text: tr("Chrome ne laisse pas montrer cet onglet : ses outils de développement y sont peut-être ouverts."), again: true };
  }
}

/** Le code par lequel la connexion se ferme sans l'avoir dit. */
export function closeWhy(code: number): string {
  return code === 4401 ? "signed_out" : code === 4403 ? "insecure" : "cut";
}

/** Le site d'une adresse, sans son « www. ». */
export function siteName(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
}
