/**
 * La rubrique Apps (ADR 0322), ce qui l'entoure : l'accueil (toutes les apps que tu peux ouvrir), la barre de titre
 * d'une app (son nom, ses écrans, ses gestes), le retour d'un écran de détail, le panneau d'un formulaire, une app qui
 * ne tourne pas. Ce que l'app rend est dessiné par le kit (`blocks.ts`). La forme : `maquette/ecrans/apps.js`. Pur.
 */
import { tr } from "../../lang/tr";
import type { AppAction, AppItem, AppScreen, AppScreenRef, KitButton } from "../../api/apps";
import { h } from "../../shell/dom";
import { ico } from "../../shell/icons";
import { sheetRoute } from "../projets/routes";
import { renderPage } from "./blocks";
import { filters, form } from "./forms";
import { attrJson, icon, isColor, isScreenLink, stringParams, type KitCtx } from "./kit";
import { appRoute } from "./route";

/** Les écrans de sa navigation : ceux qui n'ont pas de parent. */
export function navScreens(a: AppItem): AppScreenRef[] {
  return a.screens.filter((s) => !s.parent);
}

/** L'écran d'une route : celui qu'elle nomme, sinon le premier de l'app. */
export function screenOf(a: AppItem, key: string): AppScreenRef | undefined {
  return a.screens.find((s) => s.key === key) ?? a.screens.find((s) => s.key === a.first) ?? navScreens(a)[0];
}

/** L'onglet allumé : l'écran de la navigation dont celui-ci descend. */
export function rootOf(a: AppItem, key: string): string {
  let at = a.screens.find((s) => s.key === key);
  for (let i = 0; at?.parent && i < a.screens.length; i++) at = a.screens.find((s) => s.key === at!.parent);
  return at && !at.parent ? at.key : navScreens(a)[0]?.key ?? "";
}

/** La couleur de l'app, pour `data-color` (une couleur hors du jeu prend l'indigo de la feuille). */
export function appColor(a: AppItem): string {
  return isColor(a.color) ? a.color : "indigo";
}

const STATE_WORDS: Record<string, string> = { disabled: tr("Éteinte"), held: tr("Mise de côté"), broken: tr("En panne") };

export function stateWords(a: AppItem): string {
  return STATE_WORDS[a.state] ?? "";
}

// ── L'accueil ──

function tileMarkup(a: AppItem): string {
  const screens = navScreens(a).map((s) => h(s.label)).join(" · ");
  const state = a.state === "ok" ? "" : `<span class="tag${a.state === "broken" ? " danger" : ""}"${a.why ? ` title="${h(a.why)}"` : ""}>${ico(a.state === "broken" ? "alert" : "pause")}${h(stateWords(a))}</span>`;
  const who = a.mine
    ? ""
    : `<span class="at-qui">${ico(a.can.act ? "users" : "eye", "xs")}${a.owner ? tr`de ${h(a.owner)} · ` : ""}${a.can.act ? tr("tu peux t'en servir") : tr("lecture seule")}</span>`;
  const project = a.project ? `<span class="tag">${ico("flag")}${h(a.project.title || tr`Projet n° ${a.project.id}`)}</span>` : `<span class="tag">${ico("package")}${tr`Sans projet`}</span>`;
  return `<a class="app-tile k-app" data-color="${appColor(a)}" href="${h(appRoute(a.name, a.first))}">
      <div class="at-top"><span class="k-tile xl solid">${icon(a.icon, "", "apps")}</span><div class="grow"><b>${h(a.title)}</b>
        <span class="at-ecrans">${screens}</span></div></div>
      <p>${h(a.description)}</p>
      <div class="at-foot">${project}${who}<span class="grow"></span>${state}</div></a>`;
}

export const ASK_APP = tr("J'aimerais une app qui ");

function askButton(): string {
  return `<button class="btn mika" type="button" data-apps-demander>${ico("sparkle")}<span class="lbl">${tr`Demander une app à Mika`}</span></button>`;
}

export function homeMarkup(apps: readonly AppItem[] | null, error: string): string {
  const head = `<header class="page-head"><div class="ph-title"><h1>${tr`Apps`}</h1><span class="cnt">${apps?.length || ""}</span></div>
      <div class="ph-actions"><label class="search apps-q">${ico("search", "sm")}<input type="search" placeholder="${tr`Chercher une app`}" aria-label="${tr`Chercher une app`}" data-apps-q></label>${askButton()}</div></header>`;
  let body: string;
  if (apps === null) {
    body = error
      ? `<div class="empty">${ico("alert")}<b>${tr`Impossible de lire tes apps`}</b><p>${h(error)}</p><button class="btn sm" type="button" data-apps-relire>${ico("refresh", "sm")}${tr`Réessayer`}</button></div>`
      : `<div class="empty">${ico("refresh")}<p>${tr`Chargement…`}</p></div>`;
  } else if (!apps.length) {
    body = `<div class="empty apps-vide">${ico("apps")}<b>${tr`Pas encore d'app`}</b><p>${tr`Une app est un petit outil que Mika fabrique pour toi : une liste, un suivi, une veille. Dis-lui ce dont tu as besoin, elle l'écrit, l'essaie, et elle apparaît ici.`}</p>${askButton()}</div>`;
  } else {
    const group = (title: string, sub: string, list: readonly AppItem[]) =>
      list.length
        ? `<section class="apps-groupe"><h2 class="section-title">${h(title)}<span class="cnt">${list.length}</span></h2><p class="lede">${h(sub)}</p><div class="apps-grille">${list.map(tileMarkup).join("")}</div></section>`
        : "";
    body =
      group(tr("Tes apps"), tr("Ce que Mika a fabriqué pour toi dans tes projets. Chacune a ses écrans ; tu t'en sers ici, et elle s'en sert aussi quand tu lui parles."), apps.filter((a) => a.mine)) +
      group(tr("Partagées avec toi"), tr("Les apps d'une autre personne, au niveau qu'elle t'a ouvert dans son projet."), apps.filter((a) => !a.mine));
  }
  return `<div class="apps-shell">${head}<div class="page-body scroll"><div class="page-pad apps-home">${body}</div></div></div>`;
}

// ── Une app ──

/** Plus de trois gestes dans la barre de titre : les deux premiers restent, les autres vont sous ⋯. */
export function titleGestures(page: AppScreen | null, ctx: KitCtx): { shown: KitButton[]; more: KitButton[] } {
  const all = (page?.page.actions ?? []).filter((b) => !b.action || (ctx.canAct && !!ctx.actions[b.action]));
  const shown = all.length > 3 ? all.slice(0, 2) : all;
  return { shown, more: all.slice(shown.length) };
}

function titleButton(b: KitButton, ctx: KitCtx): string {
  const cls = `btn${b.style === "primary" ? " primary" : b.style === "danger" ? " danger" : ""}${b.label ? "" : " icon"}`;
  const inner = `${b.icon ? icon(b.icon) : ""}${b.label ? `<span class="lbl">${h(b.label)}</span>` : ""}`;
  const named = b.label ? "" : ` title="${h(b.hint || "")}" aria-label="${h(b.hint || "")}"`;
  if (b.href) {
    if (b.href.url !== undefined) return /^https?:\/\//i.test(b.href.url) ? `<a class="${cls}" href="${h(b.href.url)}" target="_blank" rel="noreferrer noopener"${named}>${inner}</a>` : "";
    if (b.href.chat !== undefined) return `<a class="${cls}" href="#" data-k-chat="${h(b.href.chat)}"${named}>${inner}</a>`;
    if (!isScreenLink(b.href)) return "";
    return `<a class="${cls}" href="${h(appRoute(ctx.app, b.href.screen || ctx.screen, stringParams(b.href.params)))}"${named}>${inner}</a>`;
  }
  return `<button class="${cls}" type="button"${named} data-k-act="${h(b.action)}" data-k-args="${attrJson(b.args)}"${b.form ? " data-k-form" : ""}>${inner}</button>`;
}

export interface Panel {
  key: string;
  def: AppAction;
  args: Record<string, unknown>;
}

export interface AppView {
  app: AppItem;
  screen: AppScreenRef;
  /** L'écran rendu ; `null` : pas encore lu, ou refusé (`error`). */
  shown: AppScreen | null;
  error: string;
  /** L'app ne tourne pas (409), ou elle est arrêtée selon la liste. */
  stopped: boolean;
  panel: Panel | null;
  ctx: KitCtx;
}

function rightsTag(a: AppItem): string {
  if (a.mine) return "";
  const said = `${a.can.act ? tr("Partagée") : tr("Lecture seule")}${a.owner ? ` · ${a.owner}` : ""}`;
  return `<span class="tag ${a.can.act ? "accent" : ""} apps-droit" title="${a.can.act ? tr("Tu peux t'en servir") : tr("Tu la lis, sans rien y changer")}">${ico(a.can.act ? "users" : "eye")}<span class="lbl">${h(said)}</span></span>`;
}

export function headMarkup(v: AppView): string {
  const a = v.app;
  const nav = navScreens(a);
  const lit = rootOf(a, v.screen.key);
  const tabs = nav
    .map((s) => `<a href="${h(appRoute(a.name, s.key))}"${s.key === lit ? ' aria-current="page"' : ""}>${s.icon ? icon(s.icon, "sm") : ""}${h(s.label)}</a>`)
    .join("");
  const { shown } = titleGestures(v.shown, v.ctx);
  const sub = v.shown?.page.subtitle;
  return `<header class="page-head apps-head">
      <a class="btn icon ghost sm apps-toutes" href="#apps" title="${tr`Toutes les apps`}" aria-label="${tr`Toutes les apps`}">${ico("apps")}</a>
      <button class="apps-nom" type="button" data-apps-changer title="${tr`Les écrans de l'app, et les autres apps`}"><span class="k-tile sm solid">${icon(a.icon, "", "apps")}</span><h1>${h(a.title)}</h1>${ico("chev-down", "sm")}</button>
      ${sub ? `<span class="cnt apps-sous">${h(sub)}</span>` : ""}
      ${nav.length > 1 ? `<nav class="subtabs" aria-label="${tr`Écrans de l'app`}">${tabs}</nav>` : ""}
      <div class="ph-actions">${rightsTag(a)}${shown.map((b) => titleButton(b, v.ctx)).join("")}
        <button class="btn icon ghost" type="button" data-apps-menu title="${tr`Plus`}" aria-label="${tr`Plus`}">${ico("more")}</button></div></header>`;
}

/** Le retour d'un écran de détail : celui que dit la page (avec ses paramètres), sinon son parent. */
export function backOf(v: AppView): { key: string; label: string; params: Record<string, string> } | null {
  const back = v.shown?.page.back;
  const key = back?.screen ?? v.screen.parent;
  if (!key) return null;
  const to = v.app.screens.find((s) => s.key === key);
  if (!to) return null;
  return { key, label: back?.label || to.label, params: stringParams(back?.params) };
}

function stoppedMarkup(v: AppView): string {
  const a = v.app;
  const broken = a.state === "broken";
  const title = broken ? tr`« ${a.title} » est en panne` : tr`« ${a.title} » ne tourne pas en ce moment`;
  const said = v.error || a.why || tr("Elle est arrêtée.");
  const project = a.project && a.mine ? `<a class="btn" href="${h(sheetRoute(a.project.id))}">${ico("flag")}${tr`Voir son projet`}</a>` : "";
  const ask = tr`Où en est l'app « ${a.title} » ?`;
  return `<div class="apps-panne"><div class="k-empty"><span class="k-empty-ico" data-t="${broken ? "danger" : "muted"}">${ico(broken ? "alert" : "pause")}</span><b>${h(title)}</b><p>${h(said)}</p>
      <div class="k-buttons center">${project}<button class="btn mika" type="button" data-apps-chat="${h(ask)}">${ico("sparkle")}${tr`Demander à Mika`}</button></div></div></div>`;
}

export function bodyMarkup(v: AppView): string {
  if (v.stopped) return stoppedMarkup(v);
  if (!v.shown) {
    return v.error
      ? `<div class="empty">${ico("alert")}<b>${tr`Cet écran ne s'est pas ouvert`}</b><p>${h(v.error)}</p><button class="btn sm" type="button" data-apps-relire>${ico("refresh", "sm")}${tr`Réessayer`}</button></div>`
      : `<div class="empty">${ico("refresh")}<p>${tr`Chargement…`}</p></div>`;
  }
  const back = backOf(v);
  const backLink = back ? `<a class="apps-retour" href="${h(appRoute(v.app.name, back.key, back.params))}">${ico("chev-left", "sm")}${h(back.label)}</a>` : "";
  const filterBar = back ? "" : filters(v.shown.params, v.ctx.params, v.ctx.compact, appRoute(v.app.name, v.screen.key));
  const notes = v.shown.notes.length ? `<div class="k-note" data-t="warn">${ico("alert")}<div><p>${v.shown.notes.map((n) => h(n)).join("<br>")}</p></div></div>` : "";
  return `${backLink}${filterBar}${notes}${renderPage(v.shown.page, v.ctx)}`;
}

export function panelMarkup(p: Panel): string {
  return `<aside class="k-panel" role="dialog" aria-label="${h(p.def.label)}"><header><b>${h(p.def.label)}</b><button class="btn icon ghost sm" type="button" data-k-close title="${tr`Fermer`}" aria-label="${tr`Fermer`}">${ico("x")}</button></header>
      <div class="k-panel-body">${p.def.description ? `<p class="muted">${h(p.def.description)}</p>` : ""}${form(p.key, p.def, { args: p.args, cancel: true })}</div></aside>`;
}

export function appMarkup(v: AppView): string {
  return `<div class="apps-shell k-app${v.panel ? " avec-panneau" : ""}" data-color="${appColor(v.app)}">
      ${headMarkup(v)}
      <div class="page-body scroll apps-corps k-body"><div class="page-pad">${bodyMarkup(v)}</div></div>
      ${v.panel ? panelMarkup(v.panel) : ""}</div>`;
}

/** Une app inconnue de la liste (fermée, retirée, jamais ouverte à toi). */
export function missingMarkup(): string {
  return `<div class="apps-shell"><header class="page-head"><a class="btn icon ghost sm apps-toutes" href="#apps" title="${tr`Toutes les apps`}" aria-label="${tr`Toutes les apps`}">${ico("apps")}</a><div class="ph-title"><h1>${tr`Apps`}</h1></div></header>
      <div class="page-body scroll"><div class="page-pad"><div class="empty">${ico("search")}<b>${tr`Cette app n'est pas là`}</b><p>${tr`Elle n'existe plus, ou elle ne t'est pas ouverte.`}</p><a class="btn sm" href="#apps">${ico("apps", "sm")}${tr`Toutes les apps`}</a></div></div></div></div>`;
}

/** Ce que la palette (Ctrl K) trouve : chaque app, et chaque écran de sa navigation. */
export function paletteEntries(apps: readonly AppItem[]): { group: string; title: string; sub: string; icon: string; route: string }[] {
  return apps.flatMap((a) => [
    { group: tr("Apps"), title: a.title, sub: a.description, icon: a.icon, route: appRoute(a.name, a.first) },
    ...navScreens(a).map((s) => ({ group: tr("Apps"), title: `${a.title} · ${s.label}`, sub: tr("Un écran de l'app"), icon: s.icon || a.icon, route: appRoute(a.name, s.key) })),
  ]);
}
