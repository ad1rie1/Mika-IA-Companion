/**
 * Les mots des services MCP (ADR 0192), et ce qui s'y calcule sans DOM : leur état, leurs outils servis, le choix
 * d'un outil, le nom et l'adresse d'un service, les en-têtes gardés à redonner quand l'adresse mène ailleurs. Pour
 * la page de leurs réglages (Paramètres › Services MCP : `settings.ts`) et la matrice d'Outils (`matrix.ts`). Les
 * codes sont ceux du moteur (`app/domains/tools/api.py`).
 */
import { tr } from "../../lang/tr";
import type { ServiceTool, ServiceVault, ServiceVaultIn, ToolChoice } from "../../api/mcp";
import type { FormValue } from "../../shared/settings";

// ── Les services MCP (ADR 0192) ──────────────────────────────────────

const STATES: Record<string, [string, string]> = {
  connecte: ["ok", tr("connecté")],
  jamais: ["", tr("jamais joint")],
  erreur: ["danger", tr("erreur")],
  panne: ["danger", tr("en panne")],
  incomplet: ["warn", tr("incomplet")],
  inactif: ["", tr("inactif")],
};

export function stateWords(state: string): [string, string] {
  return STATES[state] ?? ["", state];
}

/** Ses outils servis (lecture ou action), sur combien, et combien attendent qu'on les regarde (jamais choisis, changés). */
export function servedOf(tools: readonly ServiceTool[]): { served: number; total: number; review: number } {
  return {
    served: tools.filter((t) => t.choice === "lecture" || t.choice === "action").length,
    total: tools.length,
    review: tools.filter((t) => t.choice === "" || t.new || t.changed).length,
  };
}

export const CHOICES: readonly [ToolChoice, string][] = [
  ["non", tr("Coupé")],
  ["lecture", tr("Il lit")],
  ["action", tr("Il agit")],
];

/** Le nom d'un service : il entre dans le nom de ses outils (`mcp_<nom>_<outil>`). */
export const SERVICE_NAME = /^[a-z][a-z0-9_]{0,23}$/;

export function serviceNameProblem(name: string): string {
  if (!name) return tr("Un nom court.");
  return SERVICE_NAME.test(name) ? "" : tr("Des minuscules, chiffres et _, en commençant par une lettre (24 au plus).");
}

export function urlProblem(url: string): string {
  if (!url.trim()) return tr("Son adresse.");
  return /^https:\/\/\S+$/i.test(url.trim()) ? "" : tr("Une adresse https://… (l'adresse MCP « streamable HTTP » du service).");
}

/** Où une adresse mène : son schéma, son hôte, son port (celui du schéma s'il n'en dit pas). Illisible : elle-même. */
export function urlOrigin(url: string): string {
  try {
    const u = new URL(url.trim());
    const port = u.port || ({ "https:": "443", "http:": "80" } as Record<string, string>)[u.protocol] || "";
    return `${u.protocol}//${u.hostname.toLowerCase()}:${port}`;
  } catch {
    return url.trim().toLowerCase();
  }
}

/** Ce que dit le champ des en-têtes quand l'adresse mène ailleurs (les mots du serveur, `app/domains/tools/api.py`). */
export const HEADERS_TO_RETYPE = tr("à redonner : l'adresse a changé (ou à retirer)");

/**
 * Les en-têtes gardés d'un service à redonner (ADR 0236) : son adresse mène ailleurs — un autre hôte, schéma ou port
 * que [before] — et ni de nouveaux en-têtes ni leur retrait (`clear_headers`) ne partent : le serveur refuserait (400).
 * Un autre chemin sur le même serveur, ou un service sans en-têtes gardés ([kept] faux), ne redemande rien.
 */
export function headersToRetype(changes: Record<string, FormValue>, kept: boolean, before: string): Record<string, string> {
  if (!kept || !("url" in changes) || String(changes.secret_headers ?? "").trim() || changes.clear_headers === true) return {};
  return urlOrigin(String(changes.url)) === urlOrigin(before) ? {} : { secret_headers: HEADERS_TO_RETYPE };
}

// ── Ce qu'un service prend dans le coffre (ADR 0329) ─────────────────

/** Les champs du formulaire qui règlent ce qu'il prend dans le coffre : la source (collé ici, pris dans le coffre),
 *  la sorte (le jeton Bearer, un en-tête nommé), le nom de l'en-tête, l'entrée, et un choix redonné (un compteur). */
export const VAULT_FIELDS = ["vault_src", "vault_kind", "vault_header", "vault_entry", "vault_pick"] as const;
export const VAULT_TO_RETYPE = tr("L'adresse a changé : choisis de nouveau l'entrée de ton coffre (elle ne suit pas un autre serveur), ou passe à « Collé ici ».");
const HEADER_NAME = /^[A-Za-z0-9-]{1,64}$/;

/** Ce que cette page règle : le premier en-tête pris dans le coffre (les autres — le jeton, une variable, réglés depuis
 *  la console — restent tels quels). `-1` : aucun. */
export function managedVault(refs: readonly ServiceVault[] | undefined): number {
  return (refs ?? []).findIndex((r) => r.target.startsWith("entete:"));
}

/** La forme de départ de ce réglage, lue de ce qu'il prend dans le coffre. */
export function vaultFormOf(refs: readonly ServiceVault[] | undefined): { src: "colle" | "coffre"; kind: "bearer" | "header"; header: string; entry: number; name: string; ok: boolean } {
  const i = managedVault(refs);
  if (i < 0) return { src: "colle", kind: "bearer", header: "", entry: 0, name: "", ok: true };
  const r = refs![i];
  const header = r.target.slice("entete:".length);
  const bearer = header.toLowerCase() === "authorization" && r.prefix === "Bearer ";
  return { src: "coffre", kind: bearer ? "bearer" : "header", header: bearer ? "" : header, entry: r.entry, name: r.name, ok: r.ok };
}

/**
 * Ce qui part au serveur pour ce réglage (`values.vault`, la liste entière) — ou ce qui ne va pas, par champ. `null` :
 * rien de ce réglage n'a changé. Collé ici : on n'en prend plus (les autres restent) ; pris dans le coffre : l'entrée
 * choisie, sous le jeton (`Authorization: Bearer …`) ou l'en-tête nommé.
 */
export function vaultChange(refs: readonly ServiceVault[] | undefined, changes: Record<string, FormValue>,
  values: Record<string, FormValue>): { vault: ServiceVaultIn[] } | { errors: Record<string, string> } | null {
  if (!VAULT_FIELDS.some((k) => k in changes)) return null;
  const list = refs ?? [];
  const mine = managedVault(list);
  const others = list.filter((_r, i) => i !== mine).map((r) => ({ target: r.target, entry: r.entry, prefix: r.prefix }));
  if (values.vault_src !== "coffre") return { vault: others };
  const entry = Number(values.vault_entry);
  if (!Number.isSafeInteger(entry) || entry <= 0) return { errors: { vault_entry: tr("Choisis une entrée de ton coffre.") } };
  const bearer = values.vault_kind !== "header";
  const name = bearer ? tr("Authorization") : String(values.vault_header ?? "").trim();
  if (!HEADER_NAME.test(name)) return { errors: { vault_header: tr("Le nom d'un en-tête : des lettres, des chiffres et -.") } };
  const target = `entete:${name}`;
  return { vault: [...others.filter((r) => r.target.toLowerCase() !== target.toLowerCase()), { target, entry, prefix: bearer ? tr("Bearer ") : "" }] };
}

/** Une adresse qui mène ailleurs redemande ce qu'il prend dans le coffre (ADR 0236, comme ses en-têtes gardés) : tant
 *  qu'on n'a ni choisi de nouveau l'entrée ni pris « Collé ici », rien ne part (le serveur refuserait, 400). */
export function vaultToRetype(changes: Record<string, FormValue>, refs: readonly ServiceVault[] | undefined, before: string): Record<string, string> {
  if (!(refs ?? []).length || !("url" in changes) || "vault_pick" in changes || changes.vault_src === "colle") return {};
  return urlOrigin(String(changes.url)) === urlOrigin(before) ? {} : { vault_entry: VAULT_TO_RETYPE };
}
