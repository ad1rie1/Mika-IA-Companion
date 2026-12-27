/* La fenêtre de l'extension (et sa page d'options). Tout passe par le service d'arrière-plan. Les sites où Mika peut aller
   s'y lisent : ils se règlent chez elle. Un titre, une adresse ne s'insèrent jamais comme du HTML. La clé n'est jamais
   relue. */
/* global MikaLanguage, MikaSites */
"use strict";

const L = MikaLanguage;
const S = MikaSites;
const either = L.either;
const $ = (id) => document.getElementById(id);

const ask = (kind, extra) => chrome.runtime.sendMessage(Object.assign({ kind: kind }, extra || {}));

/** L'onglet d'où la fenêtre s'est ouverte. */
let here = null;
let filled = false;
/** Ce que la fenêtre montre déjà. */
let shown = "";

function button(words, act, kind) {
  const b = document.createElement("button");
  b.className = kind || "small";
  b.textContent = words;
  b.addEventListener("click", act);
  return b;
}

function mark(words) {
  const span = document.createElement("span");
  span.className = "pill warn";
  span.textContent = words;
  return span;
}

function rows(list, empty, items) {
  $(list).replaceChildren(...items);
  $(empty).hidden = items.length > 0;
}

function item(...parts) {
  const li = document.createElement("li");
  li.append(...parts);
  return li;
}

function did(what) {
  switch (what) {
    case "open": return either("ouvert", "opened");
    case "read": return either("lu", "read");
    case "act": return either("rempli ou cliqué", "filled in or clicked");
    case "close": return either("fermé", "closed");
    default: return what;
  }
}

function pill(st) {
  const [cls, words] = !st.hasKey || !st.base ? ["warn", either("à brancher", "to connect")]
    : st.paused ? ["warn", either("coupée", "cut off")]
      : st.connected ? ["ok", either("branchée", "connected")]
        : st.trying && !st.error ? ["", either("connexion…", "connecting…")] : ["bad", either("débranchée", "disconnected")];
  $("pill").className = "pill " + cls;
  $("pill").textContent = words;
}

function thisPage(st) {
  const host = here ? S.hostOf(here.url) : "";
  $("here").hidden = !here;
  if (!here) return;
  const allowed = S.covers(st.sites, host);
  const lent = st.tabs.find((t) => t.tab === here.id);
  $("lend").hidden = !allowed || Boolean(lent);
  $("takeBack").hidden = !lent;
  $("hereState").textContent = !host ? either("Cette page ne se lit pas : seulement un site en https.",
    "This page cannot be read: only an https site.")
    : lent ? either("Cet onglet est à elle : elle peut le lire.", "This tab is hers: she can read it.")
      : allowed ? either("Elle peut aller sur " + host + ". Elle n'y voit que ses onglets, et ceux que tu lui prêtes.",
        "She can go to " + host + ". She only sees her own tabs there, and those you lend her.")
        : either("Elle ne peut pas aller sur " + host + ".", "She cannot go to " + host + ".");
}

/** Où elle peut aller, tel que Mika vient de le dire. */
function sitesWords(st) {
  if (!st.connected) return either("Ils se lisent ici une fois branchée.", "They show here once connected.");
  if (st.sites.all) return either("Tous les sites.", "Every site.");
  return st.sites.hosts.join(", ") || either("Aucun encore.", "None yet.");
}

async function render() {
  const st = await ask("status");
  const said = JSON.stringify(st);
  if (!st || !st.sites || said === shown) return; // rien n'a bougé : ce qui a le focus le garde
  shown = said;
  L.set(st.language);
  document.documentElement.lang = L.get();
  pill(st);
  $("error").hidden = !st.error || st.connected || !st.hasKey;
  $("error").textContent = st.error;
  $("paused").checked = st.paused;
  thisPage(st);
  rows("tabs", "tabsEmpty", st.tabs.map((t) => item(
    button(t.title || t.url || either("un site qu'elle ne voit pas", "a site she cannot see"), () => ask("show", { tab: t.tab }), "link"),
    ...(t.tab === st.held ? [mark(either("tu y as la main", "you have taken over"))] : []),
    ...(t.lent ? [button(either("Reprendre", "Take back"), () => ask("takeBack", { tab: t.tab }).then(render))] : []))));
  $("closeAll").hidden = !st.tabs.length;
  $("sites").textContent = sitesWords(st);
  rows("log", "logEmpty", st.log.map((l) => {
    const time = document.createElement("time");
    time.textContent = new Date(l.at).toLocaleTimeString(L.locale(), { hour: "2-digit", minute: "2-digit" });
    return item(time, did(l.what) + " : " + (l.title || l.host) + (l.title && l.host ? " (" + l.host + ")" : ""));
  }));
  if (!filled) {
    filled = true;
    $("base").value = st.base;
    $("key").placeholder = st.hasKey ? "mkn_••••••••" : "";
    $("connection").open = !st.connected;
  }
}

$("lend").addEventListener("click", () => ask("lend", { tab: here.id }).then(render));
$("takeBack").addEventListener("click", () => ask("takeBack", { tab: here.id }).then(render));
$("paused").addEventListener("change", () => ask("pause", { paused: $("paused").checked }).then(render));
$("closeAll").addEventListener("click", () => ask("closeAll").then(render));
$("plug").addEventListener("click", () => ask("plug").then(() => setTimeout(render, 800)));
$("save").addEventListener("click", async () => {
  const got = await ask("save", { base: $("base").value, key: $("key").value });
  $("saved").textContent = got.error || either("Enregistré.", "Saved.");
  $("key").value = "";
  setTimeout(render, 800);
});

chrome.tabs.query({ active: true, currentWindow: true }).then(([tab]) => {
  here = tab && !String(tab.url || "").startsWith(chrome.runtime.getURL("")) ? tab : null;
}).finally(render);
setInterval(render, 2000);
