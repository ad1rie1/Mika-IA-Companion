/**
 * Paramètres › Navigateur (ADR 0402) : son Chrome, où Mika ouvre et lit des pages par l'extension « Mika · Navigateur » —
 * s'il est branché, où elle peut y aller (tous les sites, ou une liste), ce qui l'y arrête (`stuck.ts`) —, la clé de
 * cette extension (montrée une seule fois) et l'extension à télécharger. Un choix de sites vaut tout de suite.
 *
 * Un navigateur qui se branche ou se coupe, ce qui arrête Mika se disent au direct (`navigateur`) : la page se relit
 * d'elle-même.
 */
import { tr } from "../../lang/tr";
import { BROWSER_EXTENSION_URL, newBrowserKey, revokeBrowserKey, saveSites, type BrowserState, type Sites } from "../../api/browser";
import { $, h } from "../../shell/dom";
import { toast } from "../../shell/float";
import { ico } from "../../shell/icons";
import { row, section, serverAddress, showKeyOnce } from "../../shared/settings";
import { ago, confirmModal, copyText, dateWords, toastFailure } from "../../shared/kit";
import type { Host, Page } from "../../shared/settings";
import * as store from "../../shared/store";
import { stuckAct, stuckMarkup } from "./stuck";
import "../../styles/ecrans/navigateur.css";

const TAB = "#parametres/navigateur";

function stateTag(s: BrowserState): string {
  if (!s.browser) return `<span class="tag">${s.key ? tr("débranché") : tr("à brancher")}</span>`;
  if (s.browser.paused) return `<span class="tag warn">${tr`coupée dans l'extension`}</span>`;
  return `<span class="tag ok">${ico("check", "xs")}${tr`branché`}</span>`;
}

/** Ce qui se passe en ce moment, en une phrase. */
function stateWords(s: BrowserState, now: number): string {
  if (!s.key) return tr("Crée ta clé, installe l'extension, puis colle-la dedans : Mika pourra ouvrir des pages dans ton Chrome.");
  if (!s.browser) return tr("Ouvre ton Chrome : l'extension se rebranche d'elle-même. Sans lui, Mika ne peut rien ouvrir.");
  const since = tr`${s.browser.browser || tr("Ton navigateur")}, branché ${ago(s.browser.since, now)}.`;
  return s.browser.paused ? tr`${since} Tu l'as coupée : elle n'y ouvre ni n'y lit rien.` : tr`${since} Elle n'y voit que ses onglets, et ceux que tu lui prêtes.`;
}

function stateCard(s: BrowserState, now: number): string {
  return `<div class="ext-card"><span class="acc-ico c0">${ico("globe")}</span><div class="grow"><div class="row wrap"><b>${tr`Extension « Mika · Navigateur »`}</b>${stateTag(s)}</div>
    <p class="small muted">${h(stateWords(s, now))}</p></div></div>`;
}

/** Où elle peut aller. La liste reste gardée sous « Tous les sites » : y revenir la retrouve. */
function sitesRow(s: BrowserState): string {
  const { all, hosts } = s.sites;
  const pick = (on: boolean, label: string) => `<button type="button" data-act="browser-all" data-all="${on ? 1 : ""}" aria-pressed="${on === all}">${label}</button>`;
  const list = hosts
    .map((x) => `<span class="chip">${h(x)}<button type="button" data-act="browser-site-remove" data-host="${h(x)}" title="${tr`Retirer`}" aria-label="${tr`Retirer ${h(x)}`}">${ico("x", "xs")}</button></span>`)
    .join("");
  const value = all
    ? `<p class="small muted">${tr`Ta banque, tes mails et tout site où tu es connecté compris. Elle y lit seule ; pour remplir ou cliquer, elle attend ton accord.`}</p>`
    : `${list ? `<div class="chips">${list}</div>` : `<p class="small muted">${tr`Aucun encore : elle ne peut rien ouvrir.`}</p>`}
      <div class="bw-add"><input data-site-new placeholder="${tr`exemple.fr`}" aria-label="${tr`Un site à permettre`}" autocomplete="off" autocapitalize="off" spellcheck="false"><button class="btn" type="button" data-act="browser-site-add">${ico("plus", "sm")}${tr`Ajouter`}</button></div>`;
  return row(
    tr("Où elle peut aller"),
    tr("Elle y lit tout ce que tu y vois, connexion comprise. Un site vaut pour ses sous-domaines (« compte.exemple.fr »)."),
    `<div class="bw-sites"><div class="seg" role="group" aria-label="${tr`Où elle peut aller`}">${pick(true, tr("Tous les sites"))}${pick(false, tr("Seulement ceux-ci"))}</div>${value}</div>`,
  );
}

function keyRow(s: BrowserState, now: number): string {
  const value = s.key
    ? `<code class="key">${h(s.key.hint)}••••••••</code><span class="small muted">${tr`créée le ${h(dateWords(s.key.created_at, now))}`}</span>
       <button class="btn xs" type="button" data-act="browser-key">${ico("key", "xs")}${tr`Nouvelle clé`}</button>
       <button class="btn xs ghost danger" type="button" data-act="browser-revoke">${tr`Retirer la clé`}</button>`
    : `<button class="btn xs primary" type="button" data-act="browser-key">${ico("key", "xs")}${tr`Nouvelle clé`}</button>`;
  return row(tr("Ta clé"), tr("Montrée une fois à sa création ; seule son empreinte est gardée. Un seul navigateur à la fois : le dernier branché garde la place."), value);
}

/** Le zip de l'extension, tel que le serveur l'a à côté de lui, et si celle qui est branchée est plus ancienne. */
function extensionRow(s: BrowserState): string {
  const ext = s.extension;
  const old = ext && s.browser && s.browser.version !== ext.version;
  const value = ext
    ? `<a class="btn xs primary" href="${h(BROWSER_EXTENSION_URL)}" download="mika-navigateur-${h(ext.version)}.zip">${ico("download", "xs")}${tr`Télécharger`}</a>
       <span class="small muted">${tr`version ${h(ext.version)}`}</span>${old ? `<span class="tag warn">${tr`la tienne est la ${h(s.browser!.version || "?")}`}</span>` : ""}`
    : `<span class="small muted">${tr`Elle n'est pas à côté de ce serveur : demande-la à ton opérateur.`}</span>`;
  return row(tr("L'extension"), tr("Chrome, Edge ou Brave : télécharge-la et décompresse-la ; dans chrome://extensions, le mode développeur, puis « Charger l'extension non empaquetée » sur le dossier mika-navigateur. Colle l'adresse et ta clé dans sa fenêtre, puis Enregistrer. Pour la mettre à jour : la décompresser par-dessus, puis la recharger."), value);
}

export function browserView(s: BrowserState, now: number): string {
  const address = serverAddress();
  return `<div class="set-page">
    <p class="lede">${tr`Mika peut ouvrir et lire des pages dans ton Chrome, avec tes connexions, quand tu le lui demandes. Pour y remplir ou y cliquer, elle attend ton accord, sur une carte du Chat. Un contrôle « je ne suis pas un robot » ou un mot de passe à taper restent à toi : elle s'arrête, te le dit, et tu peux prendre la main d'ici ou du Chat, même loin de ton ordinateur.`}</p>
    ${s.plugged ? "" : `<div class="info-line small">${ico("info", "sm")}<span>${tr`Le navigateur n'est pas branché sur ce serveur.`}</span></div>`}
    ${s.owner ? "" : `<div class="info-line small">${ico("info", "sm")}<span>${tr`Mika ne se sert d'un navigateur qu'avec ses propriétaires. Un opérateur peut te l'ouvrir, dans les droits de la console.`}</span></div>`}
    ${stateCard(s, now)}
    ${s.stuck.length ? `<div class="bw-list">${stuckMarkup(s, now)}</div>` : ""}
    ${section(tr("Tes sites"), sitesRow(s), { single: true })}
    ${section(
      tr("Brancher l'extension"),
      keyRow(s, now) +
        row(tr("L'adresse de Mika"), tr("À coller dans la fenêtre de l'extension, avec ta clé."), `<code class="key">${h(address)}</code><button class="btn xs ghost" type="button" data-act="copy" data-copy="${h(address)}">${ico("copy", "xs")}${tr`Copier`}</button>`) +
        extensionRow(s),
    )}
  </div>`;
}

// ── Les gestes ───────────────────────────────────────────────────────

async function newKey(host: Host): Promise<void> {
  if (store.browser.value?.key) {
    const yes = await confirmModal({
      title: tr("Une clé neuve"),
      text: tr("L'ancienne clé ne vaudra plus : ton navigateur se débranche jusqu'à ce que tu colles la neuve dans l'extension."),
      ok: tr("Créer la clé"),
    });
    if (!yes) return;
  }
  try {
    const done = await newBrowserKey();
    showKeyOnce(done.key, tr("La clé de l'extension « Mika · Navigateur », montrée cette fois seulement :"));
    await host.reload(store.browser);
  } catch (err) {
    toastFailure(err);
  }
}

async function revoke(host: Host): Promise<void> {
  const yes = await confirmModal({
    title: tr("Retirer la clé"),
    text: tr("Ton navigateur se débranche tout de suite : Mika n'y ouvrira ni n'y lira plus rien jusqu'à une clé neuve."),
    ok: tr("Retirer la clé"),
    danger: true,
  });
  if (!yes) return;
  try {
    const done = await revokeBrowserKey();
    toast(done.message || tr("Clé retirée."), { ico: "x" });
    await host.reload(store.browser);
  } catch (err) {
    toastFailure(err);
  }
}

/** Un choix de sites, enregistré tout de suite ; refusé, rien n'est changé. */
async function keepSites(change: (now: Sites) => Sites, host: Host): Promise<boolean> {
  const now = store.browser.value?.sites;
  if (!now) return false;
  try {
    await saveSites(change(now));
    await host.reload(store.browser);
    return true;
  } catch (err) {
    toastFailure(err);
    return false;
  }
}

/** Le site tapé ou collé (une adresse entière convient) : le serveur en garde le nom, ou dit qu'il ne se lit pas. */
async function addSite(input: HTMLInputElement | null, host: Host): Promise<void> {
  const typed = input?.value.trim();
  if (!input || !typed) return;
  if (await keepSites((s) => ({ ...s, hosts: [...s.hosts, typed] }), host)) {
    const next = $<HTMLInputElement>("[data-site-new]");
    if (next) {
      next.value = "";
      next.focus();
    }
  }
}

export const browserPage: Page = {
  id: "navigateur",
  needs: () => [store.browser],
  view: () => browserView(store.browser.value!, Date.now()),
  act(name, el, _item, host) {
    if (stuckAct(name, el, () => host.repaint())) return;
    if (name === "browser-all") void keepSites((s) => ({ ...s, all: !!el.dataset.all }), host);
    else if (name === "browser-site-remove") void keepSites((s) => ({ ...s, hosts: s.hosts.filter((x) => x !== el.dataset.host) }), host);
    else if (name === "browser-site-add") void addSite(el.parentElement?.querySelector("input") ?? null, host);
    else if (name === "browser-key") void newKey(host);
    else if (name === "browser-revoke") void revoke(host);
    else if (name === "copy") void copyText(el.dataset.copy ?? "").then((ok) => toast(ok ? tr("Copié.") : tr("Copie refusée."), { ico: "copy" }));
  },
  after(root, _item, host) {
    $<HTMLInputElement>("[data-site-new]", root)?.addEventListener("keydown", (e) => {
      if (e.key !== "Enter") return;
      e.preventDefault();
      void addSite(e.currentTarget as HTMLInputElement, host);
    });
  },
  search() {
    return [{ group: tr("Paramètres"), title: tr("Extension « Mika · Navigateur »"), sub: tr("Mika dans ton Chrome"), icon: "globe" as const, route: TAB }];
  },
};
