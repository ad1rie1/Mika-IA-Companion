/**
 * xterm.js et sa feuille : le morceau que le terminal et le lecteur font venir au premier écran qui en dessine un
 * (import dynamique, comme MapLibre) — rien d'xterm n'alourdit le premier chargement, et les tests (sans DOM) ne
 * l'importent jamais. Les couleurs sont celles de la maquette (`--sv-t-*`, `styles/ecrans/serveurs.css`).
 */
import { FitAddon } from "@xterm/addon-fit";
import { Terminal, type ITheme } from "@xterm/xterm";
import "@xterm/xterm/css/xterm.css";

/** Les couleurs de la maquette : le fond, le texte, la sélection, les huit teintes. */
const THEME: ITheme = {
  background: "#0e1016",
  foreground: "#d9dce6",
  cursor: "#d9dce6",
  cursorAccent: "#0e1016",
  selectionBackground: "#2a3045",
  black: "#272b37",
  red: "#ff7d8c",
  green: "#7fdca6",
  yellow: "#f0c674",
  blue: "#82abff",
  magenta: "#ff8db4",
  cyan: "#6fd3dd",
  white: "#d9dce6",
  brightBlack: "#6d7387",
  brightRed: "#ff9aa6",
  brightGreen: "#9fe8bd",
  brightYellow: "#f5d699",
  brightBlue: "#a3c1ff",
  brightMagenta: "#ffadc9",
  brightCyan: "#95e0e7",
  brightWhite: "#f4f5fa",
};

export interface Screen {
  term: Terminal;
  fit: FitAddon;
}

/** Un écran de terminal : `readOnly` pour le lecteur (il ne prend aucune frappe). */
export function makeScreen(opts: { readOnly?: boolean; cols?: number; rows?: number } = {}): Screen {
  const term = new Terminal({
    theme: THEME,
    fontFamily: 'ui-monospace, "JetBrains Mono", "SF Mono", Menlo, Consolas, monospace',
    fontSize: 13,
    lineHeight: 1.25,
    cursorBlink: !opts.readOnly,
    disableStdin: !!opts.readOnly,
    scrollback: opts.readOnly ? 5000 : 3000,
    // le lecteur rejoue aussi les canaux de Mika (sans terminal : des fins de ligne nues) ; un terminal en a déjà
    convertEol: !!opts.readOnly,
    // les décorations (la ligne qu'elle tape dans ton shell, marquée « Mika », ADR 0343) sont une API « proposée »
    allowProposedApi: !opts.readOnly,
    ...(opts.cols && opts.rows ? { cols: opts.cols, rows: opts.rows } : {}),
  });
  const fit = new FitAddon();
  term.loadAddon(fit);
  return { term, fit };
}
