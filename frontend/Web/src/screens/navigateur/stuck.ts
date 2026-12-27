/**
 * Ce qui arrête Mika dans son navigateur (ADR 0402), dans le Chat et dans Paramètres › Navigateur : un contrôle, une
 * connexion à faire (« Prendre la main » : `window.ts`), un site qu'elle n'a pas le droit d'ouvrir (« Autoriser »).
 */
import { allowSite, settleStuck, type BrowserState, type Stuck } from "../../api/browser";
import { tr } from "../../lang/tr";
import { h } from "../../shell/dom";
import { toast } from "../../shell/float";
import { ico } from "../../shell/icons";
import { ago, toastFailure } from "../../shared/kit";
import * as store from "../../shared/store";
import { takeHand } from "./window";

const bare = (host: string) => host.replace(/^www\./, "");

function title(s: Stuck): string {
  const site = bare(s.host);
  if (s.kind === "site") return tr`Mika n'a pas le droit d'aller sur ${site}`;
  return s.kind === "login" ? tr`Mika attend que tu te connectes à ${site}` : tr`Mika est arrêtée par un contrôle sur ${site}`;
}

function card(s: Stuck, now: number): string {
  const key = h(s.key);
  const allow = s.kind === "site";
  const hand = s.tab ? `<button class="btn sm${allow ? "" : " primary"}" type="button" data-act="browser-hand" data-tab="${s.tab}">${ico("cursor", "sm")}${tr`Prendre la main`}</button>` : "";
  return `<div class="approval bw-stuck"><div class="ap-line">${ico(allow ? "lock" : s.kind === "login" ? "user" : "shield")}
    <div class="ap-main"><b>${h(title(s))}</b><span class="ap-meta">${s.title ? `${h(s.title)} · ` : ""}${h(ago(s.since, now))}</span></div>
    ${hand}${allow ? `<button class="btn sm primary" type="button" data-act="browser-allow" data-host="${h(s.host)}">${ico("check", "sm")}${tr`Autoriser ${h(bare(s.host))}`}</button>` : ""}
    <button class="btn icon ghost sm" type="button" data-act="browser-settle" data-key="${key}" title="${tr`Ne plus montrer`}" aria-label="${tr`Ne plus montrer`}">${ico("x")}</button></div></div>`;
}

export function stuckMarkup(state: BrowserState | null, now: number): string {
  return (state?.stuck ?? []).map((s) => card(s, now)).join("");
}

/** Un geste d'une de ces cartes ; faux : ce n'en est pas un. `told` : dire à Mika que c'est passé, là où on lui parle. */
export function stuckAct(name: string, el: HTMLElement, repaint: () => void, told?: () => void): boolean {
  if (name === "browser-hand") {
    takeHand(Number(el.dataset.tab) || 0, { told });
    return true;
  }
  const call = name === "browser-allow" ? () => allowSite(el.dataset.host ?? "") : name === "browser-settle" ? () => settleStuck(el.dataset.key ?? "") : null;
  if (!call) return false;
  el.setAttribute("disabled", "");
  void call()
    .then(async (done) => {
      if (done.message) toast(done.message, { ico: "check" });
      await store.browser.load(true);
      repaint();
    })
    .catch((err: unknown) => {
      el.removeAttribute("disabled");
      toastFailure(err);
    });
  return true;
}
