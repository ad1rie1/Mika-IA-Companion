/**
 * Le catalogue anglais, un fichier par écran (`en/commun.json` : ce que plusieurs écrans disent). Chargé à la demande
 * (`choice.ts`) : en français, il ne part jamais vers le navigateur.
 */
import type { Phrases } from "./tr";

const files = import.meta.glob<Phrases>("./en/*.json", { eager: true, import: "default" });

export const phrases: Phrases = Object.assign({}, ...Object.values(files));
