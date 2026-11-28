/**
 * Les apps de la Forge, par l'API par personne (`backend/docs/protocole-moi.md` § 15, ADR 0322) : celles que tu peux
 * ouvrir (les tiennes, puis celles qu'on t'ouvre), l'écran d'une app rendu pour toi, un geste depuis cet écran. Un
 * écran est un JSON de blocs d'un vocabulaire fermé, vérifié par le serveur (le kit,
 * `backend/docs/moteur/plugins/forge/interface.md`) : le client le dessine sans une ligne propre à une app
 * (`screens/apps/`). Ses images sont des adresses de ce serveur, signées pour ton compte. Les instants sont en
 * millisecondes.
 */
import { getJson, MOI, sendJson } from "./moi";

/** Un écran de l'app, tel que la liste le dit ; un écran qui a un `parent` est un écran de détail, hors de la
 *  navigation. */
export interface AppScreenRef {
  key: string;
  label: string;
  icon?: string;
  parent?: string;
  /** Sa famille dans le menu de l'app. */
  group?: string;
}

export type AppNav = "tabs" | "bar" | "menu";
export type AppState = "ok" | "disabled" | "held" | "broken";

export interface AppItem {
  name: string;
  title: string;
  description: string;
  icon: string;
  color: string;
  /** Sa navigation sur un téléphone (l'app Android). */
  nav: AppNav;
  /** L'écran qui s'ouvre. */
  first: string;
  screens: AppScreenRef[];
  /** Elle est à toi. */
  mine: boolean;
  /** Le prénom de qui elle est, quand ce n'est pas toi (vide sinon, ou si on ne le dit pas). */
  owner: string;
  project: { id: number; title: string } | null;
  can: { act: boolean };
  state: AppState;
  /** Pourquoi elle ne s'ouvre pas en ce moment, en mots (vide : elle s'ouvre). */
  why: string;
  version: number;
}

/** Un champ d'une action, tel que le client le montre. */
export interface AppField {
  key: string;
  type: "text" | "textarea" | "int" | "number" | "bool" | "select" | "email" | "url" | "lines" | "date" | string;
  label: string;
  description?: string;
  required?: boolean;
  default?: unknown;
  min?: number;
  max?: number;
  max_length?: number;
  /** Sur un nombre. */
  unit?: string;
  /** Un intertitre du formulaire. */
  group?: string;
  placeholder?: string;
  wide?: boolean;
  /** `[valeur, libellé]`. */
  choices?: [string, string][];
}

export interface AppAction {
  key: string;
  label: string;
  fields: AppField[];
  description?: string;
  /** La question à confirmer avant de l'exécuter. */
  confirm?: string;
  danger?: boolean;
  icon?: string;
  /** Le mot du bouton qui l'envoie. */
  submit?: string;
}

/** Un paramètre de l'écran (un filtre), avec sa valeur vérifiée. */
export interface AppParam {
  key: string;
  label: string;
  kind: "search" | "select" | "int" | "bool" | string;
  choices: [string, string][];
  default: unknown;
  value: unknown;
}

/** Un bloc du kit, décodé et normalisé par le serveur : seuls les champs qu'il déclare (le rendu les lit). */
export type KitBlock = { type: string; span?: number } & Record<string, any>;

/** Un lien : un écran de l'app (avec ses paramètres), une adresse du dehors, ou le chat (son champ prérempli). */
export interface KitHref {
  screen?: string;
  params?: Record<string, unknown>;
  url?: string;
  chat?: string;
}

export interface KitButton {
  label?: string;
  icon?: string;
  hint?: string;
  style?: "primary" | "soft" | "plain" | "danger";
  size?: "sm" | "md";
  href?: KitHref;
  action?: string;
  args?: Record<string, unknown>;
  form?: boolean;
  color?: string;
  tone?: string;
}

export interface KitPage {
  ui: 1;
  blocks: KitBlock[];
  title?: string;
  subtitle?: string;
  back?: { screen: string; params?: Record<string, unknown>; label?: string };
  actions?: KitButton[];
}

export interface AppScreen {
  app: string;
  screen: string;
  page: KitPage;
  params: AppParam[];
  /** Les actions de cet écran ; vide pour qui ne peut que lire. */
  actions: Record<string, AppAction>;
  /** Ce qui a été corrigé dans les paramètres (une valeur inconnue retombe sur le défaut). */
  notes: string[];
  can: { act: boolean };
}

/** Ce que rend un geste : l'écran où l'app t'envoie (`go`), sinon l'écran relu (`screen`, `null` s'il ne se relit
 *  pas). */
export interface AppGesture {
  ok: true;
  message: string;
  tone: string;
  deduped: boolean;
  go: { screen: string; params?: Record<string, unknown> } | null;
  screen: AppScreen | null;
}

const PATH = `${MOI}/apps`;

export async function fetchApps(): Promise<AppItem[]> {
  const got = await getJson<{ items: AppItem[] }>(PATH);
  return got.items;
}

export function screenPath(app: string, screen: string, params: Record<string, string> = {}): string {
  const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "")).toString();
  return `${PATH}/${encodeURIComponent(app)}/${encodeURIComponent(screen)}${q ? `?${q}` : ""}`;
}

export function fetchAppScreen(app: string, screen: string, params: Record<string, string> = {}): Promise<AppScreen> {
  return getJson<AppScreen>(screenPath(app, screen, params));
}

/** Un geste : l'action `action` de l'écran ouvert ; `params` : ceux de l'écran, pour le relire ; `confirmer` : la
 *  personne a dit oui à sa question. `nonce` : la clé de l'envoi (un double clic ne refait rien). */
export function appGesture(
  app: string,
  screen: string,
  action: string,
  body: { values: Record<string, unknown>; params: Record<string, string>; confirmer?: boolean },
  nonce: string,
): Promise<AppGesture> {
  return sendJson<AppGesture>(`${PATH}/${encodeURIComponent(app)}/${encodeURIComponent(screen)}/${encodeURIComponent(action)}`, body, nonce);
}

/** Une image d'un écran : seulement une adresse de ce serveur (`/api/moi/apps/<app>/image?…`) ; tout le reste n'est
 *  pas montré (le client ne joint jamais un tiers). */
export function isServedImage(src: unknown): src is string {
  return typeof src === "string" && src.startsWith(`${PATH}/`) && /^[^\s'"()\\<>]+$/.test(src);
}
