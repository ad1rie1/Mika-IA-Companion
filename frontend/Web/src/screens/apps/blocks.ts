/**
 * Le kit d'interface des apps (ADR 0322), ses blocs : ce qu'un écran rendu par une app de la Forge peut montrer, que
 * le serveur a décodé (`backend/src/mika/plugins/forge/kit.py`, `BLOCK_SHAPES`) et que ce client dessine sans une
 * ligne propre à une app. Le port de `maquette/ecrans/apps-kit.js`.
 *
 *   mise en page   hero · section · grid · split · tabs · card · divider
 *   contenu        text · note · stats · facts · list (rows, cards, compact, feed) · table · timeline · tags · empty
 *   chiffres       chart · progress · calendar (`charts.ts`)
 *   images         image · gallery (servies par ce serveur, jamais chargées du dehors)
 *   gestes         buttons · form (`forms.ts`)
 *
 * Un bloc que ce client ne connaît pas (un serveur plus récent) montre un encadré « mets-le à jour », jamais une page
 * cassée. Quand la place manque (`ctx.compact`), c'est le client qui s'arrange : les gestes d'une ligne passent sous ⋯
 * dès qu'il y en a deux, une table de plus de quatre colonnes devient une fiche par ligne. Pur.
 */
import { percent, tr } from "../../lang/tr";
import type { KitButton, KitPage } from "../../api/apps";
import { h } from "../../shell/dom";
import { ico } from "../../shell/icons";
import { calendar, chart, progress, ring, spark } from "./charts";
import { form } from "./forms";
import { attrJson, avatar, badge, bgImage, button, buttons, clamp, icon, imageUrl, isTone, link, md, meter, num, rowGestures, tile, tint, value, when, type Badge, type KitCtx } from "./kit";
import { appRoute } from "./route";

type Block = Record<string, any>;
type Render = (b: Block, ctx: KitCtx) => string;

export function blocks(items: readonly Block[] | null | undefined, ctx: KitCtx): string {
  return (items ?? []).map((b) => block(b, ctx)).join("");
}

/** L'encadré d'un bloc que ce client ne sait pas montrer. */
export function unknownBlock(type: unknown): string {
  return `<div class="k-note" data-t="muted">${ico("puzzle")}<div><b class="k-note-t">${tr`Bloc « ${h(type)} »`}</b><p>${tr`Cette version du client ne sait pas encore le montrer : mets-la à jour.`}</p></div></div>`;
}

export function block(b: Block, ctx: KitCtx): string {
  const f = b && typeof b.type === "string" && Object.prototype.hasOwnProperty.call(BLOCKS, b.type) ? BLOCKS[b.type] : undefined;
  if (!f) return unknownBlock(b?.type);
  const html = f(b, ctx);
  return b.span ? `<div class="k-span" style="--span:${clamp(b.span, 1, 4)}">${html}</div>` : html;
}

function empty(b: Block, ctx: KitCtx | null): string {
  return `<div class="k-empty${b.compact ? " compact" : ""}"><span class="k-empty-ico">${icon(b.icon || "inbox")}</span><b>${h(b.title)}</b>${b.text ? `<p>${h(b.text)}</p>` : ""}${b.action && ctx ? button(b.action as KitButton, ctx) : ""}</div>`;
}

const TONE_ICON: Record<string, string> = { ok: "check-circle", warn: "alert", danger: "alert", info: "info", accent: "sparkle", muted: "info" };

/** En tête d'une ligne : une case à cocher (une action), une icône, un émoji, une image, un avatar, un rang, un score. */
function lead(it: Block, ctx: KitCtx): string {
  if (it.check) {
    const off = ctx.canAct && ctx.actions[it.check.action] ? "" : " disabled";
    return `<label class="k-check"><input type="checkbox"${it.check.on ? " checked" : ""}${off} data-k-check="${h(it.check.action)}" data-k-args="${attrJson(it.check.args)}"><i>${ico("check", "xs")}</i></label>`;
  }
  const l = it.lead;
  if (!l) return "";
  if (l.image) return `<span class="k-thumb"${bgImage(l.image)}></span>`;
  if (l.emoji) return `<span class="k-emoji">${h(l.emoji)}</span>`;
  if (l.avatar) return avatar(l.avatar);
  if (l.number !== undefined && l.number !== null) return `<span class="k-rank"${tint(l)}>${h(l.number)}</span>`;
  if (l.value !== undefined && l.value !== null) return `<span class="k-score"${tint(l)}><b>${h(l.value)}</b>${l.label ? `<small>${h(l.label)}</small>` : ""}</span>`;
  return l.icon ? tile(l.icon, l) : "";
}

function row(it: Block, ctx: KitCtx, style: string): string {
  const cards = style === "cards";
  const feed = style === "feed";
  const badges = (it.badges ?? []).map((x: Badge) => badge(x)).join("");
  const main = `<div class="k-row-main"><div class="k-row-t"><b>${h(it.title)}</b>${feed ? "" : badges}</div>
      ${it.subtitle ? `<div class="k-row-s">${h(it.subtitle)}</div>` : ""}${it.text ? `<p>${h(it.text)}</p>` : ""}${feed && badges ? `<div class="k-row-b">${badges}</div>` : ""}${it.meter && cards ? meter(it.meter) : ""}</div>`;
  const side = `${it.meter && !cards ? meter(it.meter) : ""}${it.meta ? `<span class="k-row-meta">${h(it.meta)}</span>` : ""}`;
  const gestures = rowGestures(it.actions, ctx);
  const cls = `k-row${it.check?.on ? " fait" : ""}${it.href ? " lien" : ""}${it.tone ? " tinte" : ""}`;
  if (cards) {
    const img = it.lead?.image ? `<div class="k-cover"${bgImage(it.lead.image)}></div>` : "";
    const inner = `${img}<div class="k-rowc-body">${img ? "" : lead(it, ctx)}${main}</div>`;
    return `<li class="${cls}"${tint(it)}>${it.href ? link(it.href, inner, ctx, "k-row-in") : `<div class="k-row-in">${inner}</div>`}${side || gestures ? `<div class="k-rowc-foot">${side}<span class="k-row-actions">${gestures}</span></div>` : ""}</li>`;
  }
  const inner = `${it.check ? "" : lead(it, ctx)}${main}`;
  return `<li class="${cls}"${tint(it)}>${it.check ? lead(it, ctx) : ""}${it.href ? link(it.href, inner, ctx, "k-row-in") : `<div class="k-row-in">${inner}</div>`}
      ${side ? `<div class="k-row-side">${side}</div>` : ""}${gestures ? `<div class="k-row-actions">${gestures}</div>` : ""}${it.href && !gestures ? ico("chev-right", "k-chev") : ""}</li>`;
}

/** Les pages d'une liste ou d'une table : des liens vers le même écran, son paramètre de page changé. */
function pager(p: Block | undefined, ctx: KitCtx): string {
  if (!p || p.total <= p.per_page) return "";
  const n = Math.ceil(p.total / p.per_page);
  const key: string = p.param || "page";
  const to = (page: number, inner: string, off: boolean) =>
    off
      ? `<span class="k-btn sm plain icon" aria-disabled="true">${inner}</span>`
      : `<a class="k-btn sm plain icon" href="${h(appRoute(ctx.app, ctx.screen, { ...ctx.params, [key]: String(page) }))}">${inner}</a>`;
  return `<div class="k-pager"><span>${tr`${num((p.page - 1) * p.per_page + 1)}–${num(Math.min(p.total, p.page * p.per_page))} sur ${num(p.total)}`}</span>${to(p.page - 1, ico("chev-left"), p.page <= 1)}<b>${p.page} / ${n}</b>${to(p.page + 1, ico("chev-right"), p.page >= n)}</div>`;
}

function isBadgeCell(v: unknown): boolean {
  return !!v && typeof v === "object" && (v as Block).kind === "badge";
}

const BLOCKS: Record<string, Render> = {
  hero: (b, ctx) => {
    const style = b.style || "band";
    const stats = (b.stats ?? []).map((s: Block) => `<div><b>${h(typeof s.value === "number" ? num(s.value) : s.value)}</b><span>${h(s.label)}</span></div>`).join("");
    const p = b.progress;
    const max = p && typeof p.max === "number" && p.max > 0 ? p.max : 1;
    const side = p ? ring(p.value / max, `<b>${h(p.text || percent(p.value / max))}</b>${p.label ? `<small>${h(p.label)}</small>` : ""}`, "xl") : "";
    const img = style === "cover" ? imageUrl(b.image) : "";
    const cover = img ? ` style="--img:url('${h(img)}')"` : "";
    return `<section class="k-hero ${h(style)}"${tint(b)}${cover}>
      <div class="k-hero-main">${b.icon ? tile(b.icon, null, "xl solid") : ""}<div class="k-hero-txt">${b.kicker ? `<small class="k-kicker">${h(b.kicker)}</small>` : ""}
        <h2>${h(b.title)}</h2>${b.text ? `<p>${h(b.text)}</p>` : ""}${b.actions?.length ? `<div class="k-hero-actions">${buttons(b.actions, ctx)}</div>` : ""}</div></div>
      ${stats ? `<div class="k-hero-stats">${stats}</div>` : ""}${side ? `<div class="k-hero-side">${side}</div>` : ""}</section>`;
  },

  section: (b, ctx) => {
    const head = `${b.icon ? tile(b.icon, b, "sm") : ""}<div class="k-sec-t"><h3>${h(b.title)}${b.count !== undefined && b.count !== null ? `<span class="k-cnt">${h(typeof b.count === "number" ? num(b.count) : b.count)}</span>` : ""}</h3>${b.description ? `<p>${h(b.description)}</p>` : ""}</div>`;
    if (b.collapsible) {
      return `<details class="k-section fold"${b.open === false ? "" : " open"}><summary class="k-sec-head">${head}<span class="k-sec-actions">${buttons(b.actions, ctx, "sm")}${ico("chev-down", "pli")}</span></summary><div class="k-stack">${blocks(b.items, ctx)}</div></details>`;
    }
    return `<section class="k-section"><header class="k-sec-head">${head}<span class="k-sec-actions">${buttons(b.actions, ctx, "sm")}</span></header><div class="k-stack">${blocks(b.items, ctx)}</div></section>`;
  },

  grid: (b, ctx) => `<div class="k-grid"${b.columns ? ` data-cols="${clamp(b.columns, 1, 4)}"` : ` data-min="${h(b.min || "md")}"`}>${blocks(b.items, ctx)}</div>`,

  split: (b, ctx) => `<div class="k-split${b.side_first ? " first" : ""}" data-side="${h(b.side_width || "md")}"><div class="k-stack">${blocks(b.main, ctx)}</div><aside class="k-stack">${blocks(b.side, ctx)}</aside></div>`,

  tabs: (b, ctx) => {
    const items: Block[] = b.items ?? [];
    const active = items.some((t) => t.key === b.active) ? b.active : items[0]?.key;
    const nav = items.map((t) => `<button type="button" role="tab" data-k-tab="${h(t.key)}" aria-selected="${t.key === active}">${t.icon ? icon(t.icon, "sm") : ""}${h(t.label)}${t.count !== undefined && t.count !== null ? `<span class="k-cnt">${h(t.count)}</span>` : ""}</button>`).join("");
    const panels = items.map((t) => `<div class="k-tab k-stack" role="tabpanel" data-k-panel="${h(t.key)}"${t.key === active ? "" : " hidden"}>${blocks(t.items, ctx)}</div>`).join("");
    return `<div class="k-tabs ${h(b.style || "line")}"><div class="k-tabs-nav" role="tablist">${nav}</div>
      ${panels}</div>`;
  },

  card: (b, ctx) => {
    const head = b.title || b.icon ? `<header class="k-card-head">${b.icon ? tile(b.icon, null, "sm") : ""}<div><b>${h(b.title || "")}</b>${b.subtitle ? `<small>${h(b.subtitle)}</small>` : ""}</div>${badge(b.badge)}</header>` : "";
    const inner = `${b.image ? `<div class="k-cover"${bgImage(b.image)}></div>` : ""}${head}${b.items?.length ? `<div class="k-card-body k-stack">${blocks(b.items, ctx)}</div>` : ""}`;
    const foot = buttons(b.actions, ctx, "sm");
    const cls = `k-card ${h(b.style || "outline")}${b.href ? " lien" : ""}`;
    const body = b.href ? link(b.href, inner, ctx, "k-card-in") : `<div class="k-card-in">${inner}</div>`;
    return `<article class="${cls}"${tint(b)}>${body}${foot ? `<footer class="k-card-foot">${foot}</footer>` : ""}</article>`;
  },

  divider: (b) => (b.label ? `<div class="k-divider"><span>${h(b.label)}</span></div>` : '<hr class="k-divider">'),

  text: (b) => {
    const style = b.style || "body";
    if (style === "title") return `<h3 class="k-text title">${b.icon ? icon(b.icon) : ""}${h(b.text)}</h3>`;
    return `<div class="k-text ${h(style)}">${md(b.text)}</div>`;
  },

  note: (b, ctx) => {
    const tone = isTone(b.tone) ? b.tone : "info";
    return `<div class="k-note" data-t="${tone}">${icon(b.icon || TONE_ICON[tone] || "info")}<div>${b.title ? `<b class="k-note-t">${h(b.title)}</b>` : ""}${md(b.text)}</div>${b.actions?.length ? `<div class="k-note-actions">${buttons(b.actions, ctx, "sm")}</div>` : ""}</div>`;
  },

  stats: (b, ctx) =>
    `<div class="k-stats${b.style === "inline" ? " inline" : ""}"${b.columns ? ` data-cols="${clamp(b.columns, 1, 6)}"` : ""}>${(b.items ?? [])
      .map((s: Block) => {
        const d = s.delta;
        const dtone = d ? (isTone(d.tone) ? d.tone : d.dir === "up" ? "ok" : d.dir === "down" ? "danger" : "muted") : "";
        const delta = d ? `<span class="k-delta" data-t="${dtone}">${ico(d.dir === "up" ? "trend-up" : d.dir === "down" ? "trend-down" : "minus", "xs")}${h(d.text)}</span>` : "";
        const inner = `<div class="k-stat-top">${s.icon ? tile(s.icon, null, "sm") : ""}<span>${h(s.label)}</span></div>
        <div class="k-stat-val"><b>${typeof s.value === "number" ? num(s.value) : h(s.value)}</b>${s.unit ? `<small>${h(s.unit)}</small>` : ""}${delta}</div>
        ${s.sub ? `<p>${h(s.sub)}</p>` : ""}${s.progress !== undefined && s.progress !== null ? `<span class="k-meter wide"><i><b style="width:${(clamp(s.progress, 0, 1) * 100).toFixed(1)}%"></b></i></span>` : ""}${s.spark?.length ? spark(s.spark) : ""}`;
        return link(s.href, inner, ctx, `k-stat${s.href ? " lien" : ""}${s.spark?.length ? " avec-trace" : ""}`, tint(s));
      })
      .join("")}</div>`,

  facts: (b, ctx) =>
    `<div class="k-facts-wrap">${b.title ? `<b class="k-sub">${h(b.title)}</b>` : ""}<dl class="k-facts" data-cols="${clamp(b.columns || 1, 1, 3)}">${(b.items ?? [])
      .map((f: Block) => `<div><dt>${f.icon ? icon(f.icon, "sm") : ""}${h(f.label)}</dt><dd>${value(f.value, ctx)}${f.hint ? `<small>${h(f.hint)}</small>` : ""}</dd></div>`)
      .join("")}</dl></div>`,

  list: (b, ctx) => {
    const style = b.style || "rows";
    const items: Block[] = b.items ?? [];
    if (!items.length) return empty({ title: b.empty || tr("Rien ici pour le moment"), icon: "inbox", compact: true }, ctx);
    return `<div class="k-list-wrap">${b.title ? `<b class="k-sub">${h(b.title)}</b>` : ""}<ul class="k-list ${h(style)}"${style === "cards" ? ` data-min="${h(b.min || "md")}"` : ""}>${items.map((it) => row(it, ctx, style)).join("")}</ul>${pager(b.pagination, ctx)}</div>`;
  },

  table: (b, ctx) => {
    const cols: Block[] = (b.columns ?? []).map((c: unknown) => (typeof c === "string" ? { key: c, label: c } : c));
    const rows: Block[] = (b.rows ?? []).map((r: unknown) => (Array.isArray(r) ? { cells: r } : r));
    if (!rows.length) return empty({ title: b.empty || tr("Aucune ligne"), icon: "table", compact: true }, null);
    const title = b.title ? `<b class="k-sub">${h(b.title)}</b>` : "";
    if (ctx.compact && cols.length > 4) {
      // sur un téléphone, plus de quatre colonnes ne tiennent pas : la première devient le titre, les autres des paires
      const sheets = rows
        .map((r) => {
          const cells: unknown[] = r.cells ?? [];
          const rest = cols.slice(1).map((c, i): [Block, unknown] => [c, cells[i + 1]]);
          return `<li class="k-fiche${r.tone ? " tinte" : ""}"${tint(r)}><div class="k-fiche-t">${value(cells[0], ctx)}${rest.filter(([, v]) => isBadgeCell(v)).map(([, v]) => badge(v as Badge)).join("")}</div>
          <dl>${rest.filter(([, v]) => !isBadgeCell(v)).map(([c, v]) => `<div><dt>${h(c.label)}</dt><dd>${value(v, ctx)}</dd></div>`).join("")}</dl></li>`;
        })
        .join("");
      return `<div class="k-table-wrap">${title}<ul class="k-list rows k-fiches">${sheets}</ul>${pager(b.pagination, ctx)}</div>`;
    }
    const head = cols.map((c) => `<th class="${c.align === "num" ? "num" : ""}">${h(c.label)}</th>`).join("");
    const body = rows
      .map((r) => `<tr${tint(r)}${r.tone ? ' class="tinte"' : ""}>${(r.cells ?? []).map((c: unknown, i: number) => `<td class="${cols[i]?.align === "num" ? "num" : ""}">${value(c, ctx)}</td>`).join("")}</tr>`)
      .join("");
    return `<div class="k-table-wrap">${title}<div class="k-table-scroll"><table class="k-table${b.dense ? " dense" : ""}"><thead><tr>${head}</tr></thead>
      <tbody>${body}</tbody></table></div>${pager(b.pagination, ctx)}</div>`;
  },

  timeline: (b, ctx) => {
    const items: Block[] = b.items ?? [];
    if (!items.length) return empty({ title: b.empty || tr("Rien encore"), icon: "clock", compact: true }, null);
    return `<div class="k-tl-wrap">${b.title ? `<b class="k-sub">${h(b.title)}</b>` : ""}<ol class="k-timeline">${items
      .map((e) => {
        const inner = `<div class="k-tl-t"><b>${h(e.title)}</b><time>${h(when(e.at, ctx.now))}</time></div>${e.text ? `<p>${h(e.text)}</p>` : ""}${e.meta ? `<small>${h(e.meta)}</small>` : ""}`;
        return `<li${tint(e)}><span class="k-tl-dot">${e.icon ? icon(e.icon, "xs") : ""}</span>${link(e.href, inner, ctx, "k-tl-body")}</li>`;
      })
      .join("")}</ol></div>`;
  },

  /* Une puce : un lien (un filtre vers le même écran), ou une action (ajouter d'un clic). */
  tags: (b, ctx) =>
    `<div class="k-tags">${b.title ? `<span class="k-muted">${h(b.title)}</span>` : ""}${(b.items ?? [])
      .map((t: Block) => {
        const inner = `${t.icon ? icon(t.icon, "xs") : ""}${h(t.text)}${t.count !== undefined && t.count !== null ? `<small>${h(t.count)}</small>` : ""}`;
        const cls = `k-chip${t.on ? " on" : ""}`;
        if (!t.action) return link(t.href, inner, ctx, cls, tint(t));
        return ctx.canAct && ctx.actions[t.action]
          ? `<button type="button" class="${cls} geste"${tint(t)} data-k-act="${h(t.action)}" data-k-args="${attrJson(t.args)}">${inner}</button>`
          : `<span class="${cls}"${tint(t)}>${inner}</span>`;
      })
      .join("")}</div>`,

  empty: (b, ctx) => empty(b, ctx),

  chart: (b) => chart(b),

  progress: (b) => progress(b),

  calendar: (b, ctx) => calendar(b, ctx),

  image: (b, ctx) => {
    const fit = b.fit === "contain" ? ";background-size:contain" : "";
    const img = `<span class="k-img" data-ratio="${h(b.ratio || "wide")}"${bgImage(b.src, fit)} role="img" aria-label="${h(b.alt || "")}"></span>`;
    return `<figure class="k-image">${link(b.href, img, ctx)}${b.caption ? `<figcaption>${h(b.caption)}</figcaption>` : ""}</figure>`;
  },

  gallery: (b, ctx) =>
    `<div class="k-gallery" data-min="${h(b.min || "md")}"${b.columns ? ` data-cols="${clamp(b.columns, 1, 6)}"` : ""}>${(b.items ?? [])
      .map((g: Block) =>
        link(
          g.href,
          `<span class="k-img" data-ratio="${h(b.ratio || "wide")}"${bgImage(g.src)}>${badge(g.badge)}</span>${g.title ? `<b>${h(g.title)}</b>` : ""}${g.subtitle ? `<small>${h(g.subtitle)}</small>` : ""}`,
          ctx,
          `k-shot${g.href ? " lien" : ""}`,
        ),
      )
      .join("")}</div>`,

  buttons: (b, ctx) => {
    const html = buttons(b.items, ctx);
    return html ? `<div class="k-buttons ${h(b.align || "start")}">${html}</div>` : "";
  },

  form: (b, ctx) => {
    const def = ctx.actions[b.action];
    if (!def || !ctx.canAct) return "";
    const layout = b.layout === "inline" ? "inline" : "stack";
    return `<div class="k-form-box${layout === "inline" ? " inline" : ""}">${form(b.action, def, { layout, title: b.title, submit: b.submit, args: b.args, initial: b.initial })}</div>`;
  },
};

/** Les blocs que ce client sait montrer. */
export const KNOWN_BLOCKS = Object.keys(BLOCKS);

/** L'écran entier. */
export function renderPage(page: KitPage, ctx: KitCtx): string {
  return `<div class="k-page k-stack">${blocks(page.blocks, ctx)}</div>`;
}

