/**
 * Son Chrome, où Mika ouvre et lit des pages par l'extension « Mika · Navigateur » (ADR 0402,
 * `backend/docs/protocole-moi/navigateur.md`) : s'il est branché, où elle peut y aller, ce qui l'y arrête, la clé de
 * l'extension ; et la main prise sur un de ses onglets, par une WebSocket à part.
 */
import { API_BASE } from "../network/api";
import { apiUrl, getJson, MOI, sendJson, type Done } from "./moi";
import type { ExtensionKey } from "./settings";

/** Où Mika peut aller : partout, ou sur ces sites (leurs sous-domaines compris). La liste reste gardée sous « partout ». */
export interface Sites {
  all: boolean;
  hosts: string[];
}

/** Ce qui l'arrête, et que seule la personne peut lever. */
export interface Stuck {
  key: string;
  /** `captcha`, `login` : dans un onglet ; `site` : un site pas permis. */
  kind: string;
  host: string;
  /** L'onglet où prendre la main ; 0 : aucun (le site n'a pas été ouvert). */
  tab: number;
  title: string;
  since: number;
}

export interface BrowserState {
  plugged: boolean;
  /** Une de ses propriétaires : Mika ne s'en sert qu'avec elles, sauf si un opérateur l'ouvre à d'autres. */
  owner: boolean;
  key: ExtensionKey | null;
  sites: Sites;
  /** `null` : pas branché en ce moment. */
  browser: { version: string; browser: string; paused: boolean; since: number } | null;
  stuck: Stuck[];
  /** L'extension à télécharger ; `null` : elle n'est pas à côté du serveur. */
  extension: { version: string } | null;
}

const B = `${MOI}/navigateur`;

export function fetchBrowser(): Promise<BrowserState> {
  return getJson(B);
}

/** L'extension du navigateur en zip, derrière la connexion (sa session) : un lien à ouvrir tel quel. */
export const BROWSER_EXTENSION_URL = apiUrl(`${B}/extension`);

/** Une clé neuve pour son navigateur, rendue cette fois seulement ; l'ancienne ne vaut plus. */
export function newBrowserKey(): Promise<Done & { key: string }> {
  return sendJson(`${B}/key`, {});
}

export function revokeBrowserKey(): Promise<Done> {
  return sendJson(`${B}/revoke`, {});
}

/** Où elle peut aller ; un site qui ne se lit pas est refusé (400), rien n'est changé. */
export function saveSites(sites: Sites): Promise<Done & { sites: Sites }> {
  return sendJson(`${B}/sites`, { ...sites });
}

/** Un site de plus, à la suite des autres. */
export function allowSite(host: string): Promise<Done> {
  return sendJson(`${B}/allow`, { host });
}

/** Ne plus montrer ce qui l'arrête. */
export function settleStuck(key: string): Promise<Done> {
  return sendJson(`${B}/settle`, { key });
}

// ── La main sur un onglet ────────────────────────────────────────────

/** L'adresse de sa WebSocket, sur le serveur (pas sur Vite). */
export function handUrl(): string {
  return `${API_BASE.replace(/^http/, "ws")}${B}/main`;
}

/** Un geste dans la page : une position en px de la page ; `m` : Alt 1, Ctrl 2, Méta 4, Maj 8 ; `b` : le bouton (0
 *  aucun, 1 gauche, 2 milieu, 3 droit) ; `n` : le combientième clic. */
export type HandEvent =
  | { t: "down" | "up" | "move"; x: number; y: number; b: number; n: number; m: number }
  | { t: "wheel"; x: number; y: number; dx: number; dy: number; m: number }
  | { t: "key"; down: boolean; key: string; code: string; vk: number; text: string; m: number }
  | { t: "text"; text: string };

export type HandOut =
  | { type: "open" | "look"; tab: number }
  | { type: "hand"; tab: number; events: HandEvent[] }
  | { type: "seen"; seq: number }
  | { type: "go"; how: "back" | "reload" };

/** L'onglet tenu, et les autres. */
export interface Holding {
  type: "holding";
  tab: number;
  url: string;
  title: string;
  tabs: { tab: number; title: string }[];
}

export type HandIn = Holding | { type: "end"; why: string };

/** Une trame de texte de la main ; `null` : une qu'on ne connaît pas. */
export function handFrame(raw: string): HandIn | null {
  let said: unknown;
  try {
    said = JSON.parse(raw);
  } catch {
    return null;
  }
  if (!said || typeof said !== "object") return null;
  const f = said as Record<string, unknown>;
  if (f.type === "end") return { type: "end", why: String(f.why ?? "") };
  if (f.type !== "holding" || typeof f.tab !== "number") return null;
  const tabs = Array.isArray(f.tabs) ? (f.tabs as { tab: number; title: string }[]) : [];
  return { type: "holding", tab: f.tab, url: String(f.url ?? ""), title: String(f.title ?? ""), tabs };
}
