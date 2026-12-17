/**
 * Le kit d'interface des apps (ADR 0322), ses formulaires : les champs d'une action déclarée au manifeste (le serveur
 * les donne avec l'écran, `actions`), et la barre de filtres que donnent les paramètres de l'écran. Le port de
 * `maquette/ecrans/apps-kit.js`. Pur ; la lecture d'un formulaire envoyé est dans `wire.ts`.
 */
import { tr } from "../../lang/tr";
import type { AppAction, AppField, AppParam } from "../../api/apps";
import { h } from "../../shell/dom";
import { ico } from "../../shell/icons";
import { attrJson, icon } from "./kit";

const INPUT_TYPES: Record<string, string> = { int: "number", number: "number", email: "email", url: "url", date: "date" };

function pairs(choices: readonly (readonly [string, string] | string)[] | undefined): [string, string][] {
  return (choices ?? []).map((c) => (Array.isArray(c) ? [String(c[0]), String(c[1])] : [String(c), String(c)]));
}

export function field(f: AppField, initial: Record<string, unknown> | undefined, inline: boolean): string {
  const raw = initial && initial[f.key] !== undefined && initial[f.key] !== null ? initial[f.key] : f.default ?? "";
  const name = `name="${h(f.key)}"${f.required ? " required" : ""}`;
  const help = f.description ? `<small>${h(f.description)}</small>` : "";
  const choices = pairs(f.choices);
  if (f.type === "bool") {
    // une case ne manque jamais : décochée, elle dit « non » (le serveur et l'app Android l'acceptent)
    return `<label class="k-field bool"><span class="k-switch"><input type="checkbox" name="${h(f.key)}"${raw === true || raw === "true" ? " checked" : ""}><i></i></span><span>${h(f.label)}</span>${help}</label>`;
  }
  let control: string;
  if (f.type === "select" && choices.length <= 4) {
    control = `<div class="k-seg" role="radiogroup">${choices.map(([v, label]) => `<label><input type="radio" name="${h(f.key)}" value="${h(v)}"${String(raw) === v ? " checked" : ""}><span>${h(label)}</span></label>`).join("")}</div>`;
  } else if (f.type === "select") {
    control = `<select ${name}>${f.required ? "" : '<option value=""></option>'}${choices.map(([v, label]) => `<option value="${h(v)}"${String(raw) === v ? " selected" : ""}>${h(label)}</option>`).join("")}</select>`;
  } else if (f.type === "textarea" || f.type === "lines") {
    const text = Array.isArray(raw) ? raw.join("\n") : String(raw);
    const hint = f.placeholder || (f.type === "lines" ? tr("Une ligne par élément") : "");
    control = `<textarea ${name} rows="${f.type === "lines" ? 4 : 3}" placeholder="${h(hint)}"${f.max_length ? ` maxlength="${h(f.max_length)}"` : ""}>${h(text)}</textarea>`;
  } else {
    const type = INPUT_TYPES[f.type] ?? "text";
    const limits = `${f.min !== undefined ? ` min="${h(f.min)}"` : ""}${f.max !== undefined ? ` max="${h(f.max)}"` : ""}${f.type === "number" ? ' step="any"' : ""}${f.max_length ? ` maxlength="${h(f.max_length)}"` : ""}`;
    const input = `<input type="${type}" ${name} value="${h(raw)}" placeholder="${h(f.placeholder || (inline ? f.label : ""))}"${limits}>`;
    control = f.unit ? `<span class="k-unit">${input}<span>${h(f.unit)}</span></span>` : input;
  }
  return `<label class="k-field${f.wide ? " wide" : ""}" data-k-field="${h(f.key)}"><span>${h(f.label)}${f.required ? "<em> *</em>" : ""}</span>${control}${help}</label>`;
}

export interface FormOptions {
  layout?: "stack" | "inline";
  title?: string;
  submit?: string;
  args?: Record<string, unknown>;
  initial?: Record<string, unknown>;
  /** Un bouton « Annuler » (le panneau). */
  cancel?: boolean;
}

export function form(key: string, def: AppAction, opts: FormOptions = {}): string {
  let group = "";
  const fields = (def.fields ?? [])
    // ce que le geste fixe (les args d'un bouton, d'un bloc `form`) ne se montre pas et part tel quel ; `initial`
    // préremplit ce qui se montre (ADR 0322, `forge_help interface`)
    .filter((f) => !(opts.args && opts.args[f.key] !== undefined && opts.args[f.key] !== null))
    .map((f) => {
      const head = f.group && f.group !== group ? `<b class="k-fgroup">${h(f.group)}</b>` : "";
      if (f.group) group = f.group;
      return head + field(f, opts.initial, opts.layout === "inline");
    })
    .join("");
  const confirm = def.confirm ? `<label class="k-field bool confirm" data-k-field="confirmer"><input type="checkbox" name="confirmer" required><span>${h(def.confirm)}</span></label>` : "";
  const submit = `<button type="submit" class="k-btn ${def.danger ? "danger fill" : "primary"}">${def.icon ? icon(def.icon) : ""}<span>${h(opts.submit || def.submit || def.label)}</span></button>`;
  return `<form class="k-form${opts.layout ? ` ${opts.layout}` : ""}" data-k-submit="${h(key)}" data-k-args="${attrJson(opts.args)}" novalidate>
      ${opts.title ? `<b class="k-form-title">${h(opts.title)}</b>` : ""}${fields ? `<div class="k-fields">${fields}</div>` : ""}${confirm}
      <p class="k-form-err" data-k-err hidden></p>
      <div class="k-form-foot">${opts.cancel ? `<button type="button" class="k-btn plain" data-k-close>${tr`Annuler`}</button>` : ""}${submit}</div></form>`;
}

/** Les valeurs des filtres : celle de la route, sinon le défaut déclaré. */
function current(p: AppParam, values: Record<string, string>): string {
  if (values[p.key] !== undefined) return values[p.key];
  const v = p.value ?? p.default;
  return v === null || v === undefined || v === false ? "" : v === true ? "true" : String(v);
}

const ALL = tr("Tout");

/** La barre de filtres d'un écran ; sur un téléphone, une recherche puis des puces sur une rangée qui défile. */
export function filters(params: readonly AppParam[], values: Record<string, string>, compact: boolean, clearHref: string): string {
  if (!params.length) return "";
  if (compact) {
    const texts = params.filter((p) => p.kind !== "select" && p.kind !== "bool" && p.kind !== "int");
    const chips = params
      .filter((p) => !texts.includes(p))
      .map((p) => {
        const cur = current(p, values);
        const on = cur !== "" && cur !== "false";
        if (p.kind === "bool") return `<label class="k-fchip${on ? " on" : ""}"><input type="checkbox" name="${h(p.key)}"${on ? " checked" : ""}>${on ? ico("check", "xs") : ""}<span>${h(p.label)}</span></label>`;
        if (p.kind === "int") return `<label class="k-fchip num${on ? " on" : ""}"><span>${h(p.label)}</span><input type="number" name="${h(p.key)}" value="${h(cur)}" inputmode="numeric"></label>`;
        const choices = pairs(p.choices);
        const said = choices.find(([v]) => v === cur)?.[1];
        return `<label class="k-fchip${on ? " on" : ""}"><span>${h(said || p.label)}</span>${ico("chev-down", "xs")}<select name="${h(p.key)}" aria-label="${h(p.label)}"><option value="">${ALL}</option>${choices.map(([v, label]) => `<option value="${h(v)}"${cur === v ? " selected" : ""}>${h(label)}</option>`).join("")}</select></label>`;
      })
      .join("");
    const active = params.filter((p) => {
      const cur = current(p, values);
      return cur !== "" && cur !== "false" && cur !== String(p.default ?? "");
    }).length;
    const clear = active ? `<a class="k-fchip clear" href="${h(clearHref)}">${ico("x", "xs")}<span>${tr`Effacer${active > 1 ? ` (${active})` : ""}`}</span></a>` : "";
    return `<form class="k-filters compact" data-k-filters>${texts.map((p) => `<label class="k-search">${ico("search", "sm")}<input type="search" name="${h(p.key)}" value="${h(current(p, values))}" placeholder="${h(p.label)}"></label>`).join("")}
        ${chips ? `<div class="k-fchips">${clear}${chips}</div>` : ""}</form>`;
  }
  return `<form class="k-filters" data-k-filters>${params
    .map((p) => {
      const cur = current(p, values);
      const choices = pairs(p.choices);
      if (p.kind === "select" && choices.length <= 5) {
        return `<div class="k-seg" title="${h(p.label)}">${[["", ALL] as [string, string], ...choices].map(([v, label]) => `<label><input type="radio" name="${h(p.key)}" value="${h(v)}"${cur === v ? " checked" : ""}><span>${h(label)}</span></label>`).join("")}</div>`;
      }
      if (p.kind === "select") {
        return `<label class="k-fsel"><span>${h(p.label)}</span><select name="${h(p.key)}"><option value="">${ALL}</option>${choices.map(([v, label]) => `<option value="${h(v)}"${cur === v ? " selected" : ""}>${h(label)}</option>`).join("")}</select></label>`;
      }
      if (p.kind === "bool") {
        const on = cur !== "" && cur !== "false";
        return `<label class="k-fbool"><span class="k-switch"><input type="checkbox" name="${h(p.key)}"${on ? " checked" : ""}><i></i></span><span>${h(p.label)}</span></label>`;
      }
      if (p.kind === "int") return `<label class="k-fnum"><span>${h(p.label)}</span><input type="number" name="${h(p.key)}" value="${h(cur)}" inputmode="numeric"></label>`;
      return `<label class="k-search">${ico("search", "sm")}<input type="search" name="${h(p.key)}" value="${h(cur)}" placeholder="${h(p.label)}"></label>`;
    })
    .join("")}</form>`;
}
