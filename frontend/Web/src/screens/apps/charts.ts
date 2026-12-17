/**
 * Le kit d'interface des apps (ADR 0322), ses chiffres : les courbes (du SVG étiré, traits à épaisseur fixe, les
 * libellés en HTML), les anneaux, l'avancée et le calendrier. Le port de `maquette/ecrans/apps-kit.js`. Pur.
 */
import { locale, percent } from "../../lang/tr";
import { h } from "../../shell/dom";
import { WEEK_LETTERS } from "../../shared/dates";
import { clamp, isColor, link, num, tint, type KitCtx } from "./kit";

interface Series {
  label: string;
  values: number[];
  color?: string;
  dash?: boolean;
}

/** La première série prend la couleur de l'app ; les suivantes, ces teintes. */
const SERIES = ["", "blue", "amber", "fuchsia", "teal", "slate"];

function seriesTint(s: Series, i: number): string {
  if (isColor(s.color)) return ` data-c="${s.color}"`;
  const c = SERIES[i % SERIES.length];
  return c ? ` data-c="${c}"` : "";
}

function bounds(series: readonly { values: number[] }[], zero: boolean | undefined, y: number[] | undefined): [number, number] {
  if (y && y.length === 2) return [y[0], y[1]];
  const all = series.flatMap((s) => s.values).filter((v) => typeof v === "number" && Number.isFinite(v));
  if (!all.length) return [0, 1];
  let lo = Math.min(...all);
  let hi = Math.max(...all);
  if (zero !== false) lo = Math.min(0, lo);
  if (hi === lo) hi = lo + 1;
  const step = Math.pow(10, Math.floor(Math.log10(hi - lo))) / 2;
  return [Math.floor(lo / step) * step, Math.ceil(hi / step) * step];
}

function path(vals: readonly number[], lo: number, hi: number): string {
  const span = hi - lo || 1;
  return vals
    .map((v, i) => `${i ? "L" : "M"}${(vals.length < 2 ? 50 : (i / (vals.length - 1)) * 100).toFixed(2)} ${(100 - ((v - lo) / span) * 100).toFixed(2)}`)
    .join(" ");
}

/** Une petite courbe sans axes (un chiffre, une courbe `spark`). */
export function spark(vals: readonly number[], cls = ""): string {
  if (!vals.length) return "";
  const lo = Math.min(...vals);
  const hi = Math.max(...vals) === lo ? lo + 1 : Math.max(...vals);
  const d = path(vals, lo - (hi - lo) * 0.12, hi + (hi - lo) * 0.12);
  return `<svg class="k-spark${cls ? ` ${cls}` : ""}" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><path class="aire" d="${d} L100 100 L0 100 Z"/><path class="trait" d="${d}"/></svg>`;
}

export function chart(b: Record<string, any>): string {
  const kind: string = b.kind || "line";
  const unit: string = b.unit || "";
  const series: Series[] = Array.isArray(b.series) ? b.series : [];
  if (!series.length) return "";
  const said = (v: number) => `${num(v)}${unit ? ` ${unit}` : ""}`;
  const legend =
    series.length > 1 || b.legend
      ? `<div class="k-legend">${series.map((s, i) => `<span${seriesTint(s, i)}><i${s.dash ? ' class="tirets"' : ""}></i>${h(s.label)}</span>`).join("")}</div>`
      : "";
  const head = b.title || legend ? `<div class="k-chart-head">${b.title ? `<b>${h(b.title)}</b>` : ""}${legend}</div>` : "";
  if (kind === "spark") return `<div class="k-chart spark"${tint(b)}>${spark(series[0].values)}</div>`;
  if (kind === "donut") {
    const total = series.reduce((a, x) => a + (x.values[0] || 0), 0) || 1;
    let acc = 0;
    const arcs = series
      .map((x, i) => {
        const part = ((x.values[0] || 0) / total) * 100;
        const shown = Math.max(0, part - 0.8);
        const arc = `<circle r="15.915" cx="21" cy="21" pathLength="100" stroke-dasharray="${shown.toFixed(2)} ${(100 - shown).toFixed(2)}" stroke-dashoffset="${(-acc).toFixed(2)}"${seriesTint(x, i)}/>`;
        acc += part;
        return arc;
      })
      .join("");
    return `<div class="k-chart donut">${b.title ? `<div class="k-chart-head"><b>${h(b.title)}</b></div>` : ""}<div class="k-donut">
        <div class="k-donut-ring"><svg viewBox="0 0 42 42" aria-hidden="true">${arcs}</svg><div><b>${h(b.center || said(total))}</b>${b.center_label ? `<small>${h(b.center_label)}</small>` : ""}</div></div>
        <ul>${series.map((x, i) => `<li${seriesTint(x, i)}><i></i><span>${h(x.label)}</span><b>${h(said(x.values[0] || 0))}</b><small>${percent((x.values[0] || 0) / total)}</small></li>`).join("")}</ul></div></div>`;
  }
  const labels: string[] = Array.isArray(b.x) ? b.x : [];
  const height = b.height ? ` data-h="${h(b.height)}"` : "";
  if (kind === "bars" || kind === "stack") {
    const n = Math.max(...series.map((s) => s.values.length));
    const sums = Array.from({ length: n }, (_, i) => series.reduce((a, s) => a + (s.values[i] || 0), 0));
    const [lo, hi] = bounds(kind === "stack" ? [{ values: sums }] : series, true, b.y);
    const span = hi - lo || 1;
    const cols = Array.from({ length: n }, (_, i) => {
      const bars = series
        .map((s, k) => `<i${seriesTint(s, k)} style="height:${clamp((((s.values[i] || 0) - lo) / span) * 100, 0, 100).toFixed(1)}%" title="${h(s.label)} : ${h(said(s.values[i] || 0))}"></i>`)
        .join("");
      return `<div class="k-bar${b.mark === i ? " on" : ""}"><div class="k-bar-in${kind === "stack" ? " stack" : ""}">${bars}</div><span>${h(labels[i] ?? "")}</span></div>`;
    }).join("");
    return `<div class="k-chart ${kind}"${height}>${head}<div class="k-plot"><div class="k-yaxis"><span>${h(said(hi))}</span><span>${h(said((hi + lo) / 2))}</span><span>${h(said(lo))}</span></div>
        <div class="k-bars" style="--n:${n}">${cols}</div></div></div>`;
  }
  const [lo, hi] = bounds(series, b.zero, b.y);
  const lines = series
    .map((s, i) => {
      const d = path(s.values, lo, hi);
      return `<g${seriesTint(s, i)}>${kind === "area" && !s.dash ? `<path class="aire" d="${d} L100 100 L0 100 Z"/>` : ""}<path class="trait${s.dash ? " tirets" : ""}" d="${d}"/></g>`;
    })
    .join("");
  const every = Math.max(1, Math.ceil(labels.length / 8));
  const xs = labels.map((l, i) => (i % every === 0 || i === labels.length - 1 ? `<span>${h(l)}</span>` : "")).join("");
  return `<div class="k-chart ${kind === "area" ? "area" : "line"}"${height}>${head}<div class="k-plot"><div class="k-yaxis"><span>${h(said(hi))}</span><span>${h(said((hi + lo) / 2))}</span><span>${h(said(lo))}</span></div>
      <div class="k-lines"><div class="k-lines-in"><svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">${lines}</svg></div>
        <div class="k-xaxis">${xs}</div></div></div></div>`;
}

/** Un anneau d'avancée (0 à 1), son texte au milieu (déjà échappé). */
export function ring(ratio: number, inner: string, cls = "", o: { tone?: unknown; color?: unknown } | null = null): string {
  const r = clamp(ratio, 0, 1);
  return `<span class="k-ring${cls ? ` ${cls}` : ""}"${tint(o)}><svg viewBox="0 0 42 42" aria-hidden="true"><circle class="fond" r="17" cx="21" cy="21"/><circle class="part" r="17" cx="21" cy="21" pathLength="100" stroke-dasharray="${(r * 100).toFixed(1)} 100"/></svg><span>${inner}</span></span>`;
}

export function progress(b: Record<string, any>): string {
  const max = typeof b.max === "number" && b.max > 0 ? b.max : 1;
  const r = clamp(b.value / max, 0, 1);
  const said: string = b.text || percent(r);
  if (b.style === "ring") {
    return `<div class="k-progress ring"${tint(b)}>${ring(r, `<b>${h(said)}</b>`, "lg")}<div>${b.label ? `<b>${h(b.label)}</b>` : ""}${b.hint ? `<p>${h(b.hint)}</p>` : ""}</div></div>`;
  }
  if (b.style === "steps") {
    const n = Math.min(60, Math.max(1, Math.round(max)));
    const steps = Array.from({ length: n }, (_, i) => `<i class="${i < b.value ? "on" : ""}"></i>`).join("");
    return `<div class="k-progress steps"${tint(b)}><div class="k-prog-t"><span>${h(b.label || "")}</span><b>${h(b.text || `${num(b.value)} / ${num(n)}`)}</b></div><div class="k-steps">${steps}</div></div>`;
  }
  return `<div class="k-progress"${tint(b)}><div class="k-prog-t"><span>${h(b.label || "")}</span><b>${h(said)}</b></div><span class="k-meter wide big"><i><b style="width:${(r * 100).toFixed(1)}%"></b></i></span>${b.hint ? `<p>${h(b.hint)}</p>` : ""}</div>`;
}

export function calendar(b: Record<string, any>, ctx: KitCtx): string {
  const [year, month] = String(b.month || "").split("-").map(Number);
  if (!year || !month) return "";
  const first = (new Date(year, month - 1, 1).getDay() + 6) % 7;
  const days = new Date(year, month, 0).getDate();
  const name = new Date(year, month - 1, 1).toLocaleDateString(locale(), { month: "long", year: "numeric" });
  const known: Record<string, Record<string, any>> = b.days && typeof b.days === "object" ? b.days : {};
  const cells = Array.from({ length: first }, () => '<span class="vide"></span>')
    .concat(
      Array.from({ length: days }, (_, i) => {
        const key = `${b.month}-${String(i + 1).padStart(2, "0")}`;
        const d = known[key] ?? {};
        const inner = `<b>${i + 1}</b>${d.label ? `<small>${h(d.label)}</small>` : ""}`;
        const level = typeof d.level === "number" && d.level > 0 ? ` n${Math.max(1, Math.min(4, d.level))}` : "";
        return link(d.href, inner, ctx, `k-day${level}${key === b.today ? " auj" : ""}`, `${tint(d)}${d.hint ? ` title="${h(d.hint)}"` : ""}`);
      }),
    )
    .join("");
  const legend = Array.isArray(b.legend) && b.legend.length === 2
    ? `<span class="k-cal-leg"><span>${h(b.legend[0])}</span><i class="n1"></i><i class="n2"></i><i class="n3"></i><i class="n4"></i><span>${h(b.legend[1])}</span></span>`
    : "";
  return `<div class="k-calendar"${tint(b)}><div class="k-cal-head"><b>${h(b.title || name.charAt(0).toUpperCase() + name.slice(1))}</b>${legend}</div>
      <div class="k-cal-grid">${WEEK_LETTERS.map((j) => `<em>${j}</em>`).join("")}${cells}</div></div>`;
}
