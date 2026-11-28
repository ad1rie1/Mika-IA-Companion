/**
 * Les routes de la rubrique Apps : `#apps` (toutes les apps), `#apps/<app>[/<écran>[/<paramètres>]]` (une app, un de
 * ses écrans, ses paramètres en `a=1&b=2`). Le routeur du cadre décode chaque segment une fois : les paramètres sont
 * encodés une fois de plus, pour qu'une valeur qui porte `&`, `=` ou `/` revienne telle quelle. Pur.
 */

export const ID = "apps";

export interface AppRoute {
  app: string;
  screen: string;
  params: Record<string, string>;
}

export function appRoute(app?: string, screen?: string, params: Record<string, string> = {}): string {
  if (!app) return `#${ID}`;
  const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "")).toString();
  return `#${ID}/${encodeURIComponent(app)}${screen ? `/${encodeURIComponent(screen)}` : ""}${screen && q ? `/${encodeURIComponent(q)}` : ""}`;
}

/** Ce que nomme l'objet de la route (`ctx.item`, déjà décodé segment par segment) ; `null` : l'accueil. */
export function parseAppRoute(item: string | null): AppRoute | null {
  if (!item) return null;
  const [app, screen = "", ...rest] = item.split("/");
  if (!app) return null;
  const params: Record<string, string> = {};
  new URLSearchParams(rest.join("/")).forEach((v, k) => {
    params[k] = v;
  });
  return { app, screen, params };
}
