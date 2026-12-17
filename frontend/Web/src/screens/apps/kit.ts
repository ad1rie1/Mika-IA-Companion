/**
 * Le kit d'interface des apps de la Forge (ADR 0322), ses petites pièces : les teintes, les nombres, le Markdown
 * réduit, les liens et les boutons, les pastilles, les jauges, les avatars, les instants et les cellules. Le port de
 * `maquette/ecrans/apps-kit.js` (la maquette validée) ; les noms des champs sont ceux du décodeur du serveur
 * (`backend/src/mika/plugins/forge/kit.py`), qui ne laisse passer que ce qu'il déclare.
 *
 * Tout est pur et rend du HTML où chaque texte venu de l'app passe par `h()` : une app ne pose jamais de balise. Un
 * lien du dehors ne s'ouvre que s'il est http(s), à part, sans référent ; une image ne vient que de ce serveur
 * (`isServedImage`).
 */
import { locale, tr } from "../../lang/tr";
import { isServedImage, type AppAction, type KitButton, type KitHref } from "../../api/apps";
import { apiUrl } from "../../api/moi";
import { h } from "../../shell/dom";
import { ICONS, ico, type IconName } from "../../shell/icons";
import { appRoute } from "./route";

/** Ce que le rendu d'un écran sait de là où il est dessiné. */
export interface KitCtx {
  /** L'app et l'écran ouverts : un lien vers un écran de l'app devient une route du client. */
  app: string;
  screen: string;
  /** Les paramètres de l'écran ouvert (une page d'une liste les garde). */
  params: Record<string, string>;
  /** Les actions de cet écran ; vide pour qui ne peut que lire. */
  actions: Record<string, AppAction>;
  canAct: boolean;
  /** Un téléphone : le client s'arrange de la place qui manque, jamais l'app. */
  compact: boolean;
  now: number;
}

export const COLORS = ["indigo", "blue", "cyan", "teal", "green", "lime", "amber", "orange", "red", "fuchsia", "violet", "slate"] as const;
export const TONES = ["accent", "info", "ok", "warn", "danger", "muted"] as const;

const COLOR_SET = new Set<string>(COLORS);
const TONE_SET = new Set<string>(TONES);

export function isColor(v: unknown): v is string {
  return typeof v === "string" && COLOR_SET.has(v);
}

export function isTone(v: unknown): v is string {
  return typeof v === "string" && TONE_SET.has(v);
}

/** Une icône du jeu commun ; un nom que ce client ne connaît pas (un serveur plus récent) prend `fallback`. */
export function icon(name: unknown, cls?: string, fallback: IconName = "puzzle"): string {
  return ico(typeof name === "string" && Object.prototype.hasOwnProperty.call(ICONS, name) ? (name as IconName) : fallback, cls);
}

/** `h()` d'un JSON, pour un attribut `data-*`. */
export function attrJson(o: unknown): string {
  return h(JSON.stringify(o ?? {}));
}

/** La teinte d'un élément : un ton, ou une des douze couleurs ; sans rien, celle de l'app. */
export function tint(o: { tone?: unknown; color?: unknown } | null | undefined): string {
  const t = o ? (o.tone ?? o.color) : undefined;
  if (isColor(t)) return ` data-c="${t}"`;
  if (isTone(t)) return ` data-t="${t}"`;
  return "";
}

export function num(n: unknown): string {
  return typeof n === "number" ? n.toLocaleString(locale(), { maximumFractionDigits: 2 }) : String(n ?? "");
}

/** Un nombre borné : ce qui n'en est pas un vaut `lo`. */
export function clamp(v: unknown, lo: number, hi: number): number {
  const n = typeof v === "number" && Number.isFinite(v) ? v : lo;
  return Math.max(lo, Math.min(hi, n));
}

/** Une adresse d'image pour `url('…')` : seulement une de ce serveur, sinon rien (un fond neutre). */
export function imageUrl(src: unknown): string {
  return isServedImage(src) ? apiUrl(src) : "";
}

/** Le style d'une image de fond : rien si l'adresse n'est pas de ce serveur. */
export function bgImage(src: unknown, extra = ""): string {
  const u = imageUrl(src);
  return u ? ` style="background-image:url('${h(u)}')${extra}"` : extra ? ` style="${extra.replace(/^;/, "")}"` : "";
}

/** Une adresse du dehors qu'on peut ouvrir : http(s) seulement. */
export function outside(url: unknown): string {
  return typeof url === "string" && /^https?:\/\/[^\s]+$/i.test(url) ? url : "";
}

// ── Un texte : un Markdown réduit (gras, italique, code, liens http(s), listes), toujours échappé ──

export function md(src: unknown): string {
  const line = (s: string) =>
    h(s)
      .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
      .replace(/(^|[^*])\*([^*]+)\*/g, "$1<i>$2</i>")
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noreferrer noopener">$1</a>');
  const out: string[] = [];
  let list: string[] | null = null;
  for (const l of String(src ?? "").split(/\n/)) {
    const m = l.match(/^\s*[-•]\s+(.*)$/);
    if (m) {
      (list ??= []).push(`<li>${line(m[1])}</li>`);
      continue;
    }
    if (list) {
      out.push(`<ul>${list.join("")}</ul>`);
      list = null;
    }
    if (l.trim()) out.push(`<p>${line(l)}</p>`);
  }
  if (list) out.push(`<ul>${list.join("")}</ul>`);
  return out.join("");
}

// ── Liens et boutons ──

/** Un lien de l'app : un de ses écrans (une route du client), le dehors (à part), ou le chat (son champ prérempli,
 *  rien n'est envoyé) ; sans lien, un `span`. */
export function link(href: KitHref | null | undefined, inner: string, ctx: KitCtx, cls = "", attrs = ""): string {
  const c = cls ? ` class="${cls}"` : "";
  if (!href) return `<span${c}${attrs}>${inner}</span>`;
  if (href.url !== undefined) {
    const url = outside(href.url);
    return url ? `<a${c} href="${h(url)}" target="_blank" rel="noreferrer noopener"${attrs}>${inner}</a>` : `<span${c}${attrs}>${inner}</span>`;
  }
  if (href.chat !== undefined) return `<a${c} href="#" data-k-chat="${h(href.chat)}"${attrs}>${inner}</a>`;
  if (!isScreenLink(href)) return `<span${c}${attrs}>${inner}</span>`; // une sorte de lien que ce client ne connaît pas
  return `<a${c} href="${h(appRoute(ctx.app, href.screen || ctx.screen, stringParams(href.params)))}" data-k-go${attrs}>${inner}</a>`;
}

/** Un lien vers un écran de l'app : il nomme un écran, ou des paramètres du même écran — rien d'autre (une sorte de
 *  lien d'un serveur plus récent ne mène pas, par erreur, à l'écran ouvert). */
export function isScreenLink(href: KitHref): boolean {
  return href.url === undefined && href.chat === undefined && (typeof href.screen === "string" || (!!href.params && typeof href.params === "object"));
}

/** Des paramètres en textes, pour une route : ce qui est vide ou faux n'y est pas. */
export function stringParams(params: Record<string, unknown> | null | undefined): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(params ?? {})) {
    if (v === null || v === undefined || v === "" || v === false) continue;
    out[k] = v === true ? "true" : String(v);
  }
  return out;
}

export function button(b: KitButton | null | undefined, ctx: KitCtx, defaultSize?: "sm"): string {
  if (!b) return "";
  if (b.action && !ctx.canAct) return ""; // en lecture seule, un geste n'est pas offert
  const def = b.action ? ctx.actions[b.action] : undefined;
  if (b.action && !def) return "";
  const style = b.style || (def?.danger ? "danger" : "soft");
  const cls = `k-btn ${style}${(b.size || defaultSize) === "sm" ? " sm" : ""}${b.label ? "" : " icon"}`;
  const inner = `${b.icon ? icon(b.icon) : ""}${b.label ? `<span>${h(b.label)}</span>` : ""}`;
  const named = b.hint || def?.label || "";
  const title = b.label ? "" : ` title="${h(named)}" aria-label="${h(named)}"`;
  if (b.href) return link(b.href, inner + (b.href.url ? ico("external", "xs") : ""), ctx, cls, title + tint(b));
  return `<button type="button" class="${cls}"${title}${tint(b)} data-k-act="${h(b.action)}" data-k-args="${attrJson(b.args)}"${b.form ? " data-k-form" : ""}>${inner}</button>`;
}

export function buttons(list: readonly KitButton[] | null | undefined, ctx: KitCtx, size?: "sm"): string {
  return (list ?? []).map((b) => button(b, ctx, size)).join("");
}

/** Un geste rangé sous un menu ⋯ : il garde son nom (celui du bouton, sinon celui de l'action). */
export interface MenuEntry {
  label: string;
  icon: string;
  action: string;
  args: Record<string, unknown>;
  form: boolean;
  href: KitHref | null;
  danger: boolean;
}

export function entries(list: readonly KitButton[] | null | undefined, ctx: KitCtx): MenuEntry[] {
  return (list ?? [])
    .filter((b) => b && (!b.action || (ctx.canAct && !!ctx.actions[b.action])))
    .map((b) => {
      const def = b.action ? ctx.actions[b.action] : undefined;
      return {
        label: b.label || b.hint || def?.label || "",
        icon: b.icon || def?.icon || "",
        action: b.action || "",
        args: b.args ?? {},
        form: !!b.form,
        href: b.href ?? null,
        danger: b.style === "danger" || !!def?.danger,
      };
    });
}

/** Les gestes d'une ligne : sur un téléphone, deux ou plus se rangent sous ⋯. */
export function rowGestures(list: readonly KitButton[] | null | undefined, ctx: KitCtx): string {
  const l = entries(list, ctx);
  if (!ctx.compact || l.length < 2) return buttons(list, ctx, "sm");
  return `<button type="button" class="k-btn sm plain icon" data-k-menu="${attrJson(l)}" title="${tr`Plus`}" aria-label="${tr`Plus`}">${ico("more")}</button>`;
}

// ── Petites pièces ──

export interface Badge {
  text: string;
  icon?: string;
  color?: string;
  tone?: string;
}

export function badge(b: Badge | null | undefined): string {
  return b ? `<span class="k-badge"${tint(b)}>${b.icon ? icon(b.icon, "xs") : ""}${h(b.text)}</span>` : "";
}

export function tile(name: unknown, o: { tone?: unknown; color?: unknown } | null, cls = ""): string {
  return `<span class="k-tile${cls ? ` ${cls}` : ""}"${tint(o)}>${icon(name)}</span>`;
}

export function meter(m: { ratio: number; text?: string; color?: string; tone?: string }): string {
  const r = clamp(m.ratio, 0, 1);
  return `<span class="k-meter"${tint(m)}><i><b style="width:${(r * 100).toFixed(1)}%"></b></i>${m.text ? `<span>${h(m.text)}</span>` : ""}</span>`;
}

export function kitInitials(name: string): string {
  return String(name)
    .split(/[\s.-]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0].toUpperCase())
    .join("");
}

export function avatar(name: string, cls = ""): string {
  const hue = [...String(name)].reduce((x, c) => (x * 31 + c.charCodeAt(0)) >>> 0, 0) % 6;
  return `<span class="k-av${cls ? ` ${cls}` : ""}" data-h="${hue}">${h(kitInitials(name))}</span>`;
}

/** Un instant (des millisecondes) : relatif (« il y a 3 h »), ou daté. */
export function when(at: number, now: number, relative?: boolean): string {
  const d = new Date(at);
  if (relative === false) return d.toLocaleString(locale(), { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  const min = Math.round((now - d.getTime()) / 60000);
  if (min < 1) return tr("à l'instant");
  if (min < 60) return tr`il y a ${min} min`;
  if (min < 60 * 24) return tr`il y a ${Math.round(min / 60)} h`;
  if (min < 60 * 24 * 7) return tr`il y a ${Math.round(min / 1440)} j`;
  return d.toLocaleDateString(locale(), { day: "numeric", month: "short" });
}

/** Une valeur (d'un fait, d'une cellule de table) : un texte, un nombre, vrai/faux, rien, ou un objet `{kind}`. Une
 *  sorte que ce client ne connaît pas montre son texte, s'il en a un. */
export function value(v: unknown, ctx: KitCtx): string {
  if (v === null || v === undefined || v === "") return '<span class="k-muted">—</span>';
  if (typeof v === "number") return `<span class="k-num">${num(v)}</span>`;
  if (typeof v === "boolean") return v ? ico("check", "sm") : '<span class="k-muted">—</span>';
  if (typeof v !== "object") return h(v);
  const c = v as Record<string, any>;
  switch (c.kind) {
    case "badge":
      return badge(c as Badge);
    case "meter":
      return meter(c as { ratio: number });
    case "when":
      return `<time class="k-muted">${h(when(c.at, ctx.now, c.relative))}</time>`;
    case "link":
      return link(c.href, h(c.text), ctx, "k-link");
    case "icon":
      return `<span class="k-inl"${tint(c)}>${icon(c.icon, "sm")}${c.text ? h(c.text) : ""}</span>`;
    case "avatar":
      return `<span class="k-inl">${avatar(c.text, "xs")}${h(c.text)}</span>`;
    case "num":
      return `<span class="k-num"${tint(c)}>${h(c.text)}</span>`;
    case "mono":
      return `<code>${h(c.text)}</code>`;
    case "muted":
      return `<span class="k-muted">${h(c.text)}</span>`;
    default: {
      const text = typeof c.text === "string" ? c.text : "";
      const tinted = c.tone || c.color ? ' class="k-tinted"' : "";
      return `<span${tint(c)}${tinted}>${c.emphasis ? `<b>${h(text)}</b>` : h(text)}</span>${c.secondary ? `<small class="k-muted"> ${h(c.secondary)}</small>` : ""}`;
    }
  }
}
