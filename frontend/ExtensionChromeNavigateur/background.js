/*
 * Le service d'arrière-plan de « Mika · Navigateur » (ADR 0402). Il se branche à Mika par une WebSocket (la clé dans le
 * premier message, jamais dans l'adresse) et fait ce qu'elle demande dans le navigateur de la personne : ouvrir une
 * page, la lire, y remplir et y cliquer, fermer un onglet. Protocole : `backend/docs/moteur/navigateur.md`.
 *
 * - **Ses sites** : la personne les règle chez Mika, qui les dit en se branchant ; débranchée, elle ne va nulle part.
 *   Chaque demande le vérifie, avant et après : une page peut mener ailleurs.
 * - **Ses onglets seulement** : ceux qu'elle a ouverts, et ceux que la personne lui prête, dans un groupe à son nom.
 * - **Remplir et cliquer** se fait en deux temps : dire ce que ça toucherait, puis le faire si la page n'a pas changé.
 *   Qui l'accorde, et quand, se décide chez Mika.
 * - **La main de la personne** : elle voit un de ces onglets depuis Mika et y fait ses gestes, pour passer elle-même un
 *   contrôle ou se connecter. Mika ne peut pas le demander. Chrome l'affiche tant que ça dure, avec de quoi l'annuler.
 * - **Coupée**, elle ne fait plus rien ici ; elle le sait.
 *
 * Un service MV3 s'endort : ce qui doit survivre est dans `chrome.storage` (`session` pour les onglets, qui ne valent
 * que pour cette ouverture de Chrome).
 */
/* global importScripts, MikaHand, MikaLanguage, MikaSites */
"use strict";

if (typeof importScripts === "function") importScripts("lib/language.js", "lib/sites.js", "lib/hand.js");

const L = MikaLanguage;
const S = MikaSites;
const H = MikaHand;
const either = L.either;

const RETRY_MIN_MS = 2000, RETRY_MAX_MS = 60000, KEEPALIVE_MS = 20000;
const LOAD_MS = 25000, SETTLE_MS = 6000, STEP_MS = 400;
/** Une page chargée se complète souvent après coup : on la regarde sans bouger tant de fois avant de la croire finie,
 * plus longtemps si elle est presque vide. Toujours plus d'une seconde : derrière les autres onglets, Chrome ne réveille
 * les minuteries d'une page qu'une fois par seconde. */
const STILL = 3, STILL_SHORT = 5, SHORT = 200;
const LOG_MAX = 40, TABS_MAX = 20;
/** Un clic qui ne rend pas la main (ms) : la page attend une réponse dans une boîte de dialogue. */
const PRESS_MS = 8000;

// ── ce qui se garde ──────────────────────────────────────────────────────────

/** Les réglages : l'adresse et la clé, coupée ou non, son nom, sa langue. */
async function settings() {
  const got = await chrome.storage.local.get({ base: "", key: "", paused: false, name: "Mika", language: "" });
  if (got.language) L.set(got.language);
  return got;
}

/** Ses onglets (`{ [id]: { lent } }`), son groupe, ce qu'elle a fait, ce qui l'arrête dans chacun (déjà signalé),
 * l'onglet dont la personne a la main. */
async function session() {
  return chrome.storage.session.get({ tabs: {}, group: 0, log: [], told: {}, held: 0, yielded: false });
}

let writing = Promise.resolve();
/** Relire puis réécrire la session d'un seul tenant : deux demandes à la fois ne s'effacent pas l'une l'autre. */
function change(fn) {
  const done = writing.then(async () => {
    const s = await session();
    const out = await fn(s);
    await chrome.storage.session.set(s);
    return out;
  });
  writing = done.catch(() => { /* la suivante repart */ });
  return done;
}

function note(what, host, title) {
  return change((s) => {
    s.log.unshift({ at: Date.now(), what: what, host: host, title: String(title || "").slice(0, 120) });
    s.log.length = Math.min(s.log.length, LOG_MAX);
  });
}

/** Pourquoi elle ne peut pas aller sur ce site : la personne ne l'a pas permis (`site`), ou Chrome le refuse à
 * l'extension (`chrome`) ; vide : elle peut. */
async function barred(host) {
  if (!S.covers(link.sites, host)) return "site";
  return (await chrome.permissions.contains({ origins: [S.pattern(host)] })) ? "" : "chrome";
}

// ── la connexion à Mika ──────────────────────────────────────────────────────

/** `sites` : où elle peut aller, tel que Mika vient de le dire ; ça ne vaut que tant qu'on est branché. */
const link = { ws: null, connected: false, error: "", retryMs: RETRY_MIN_MS, timer: 0, alive: 0, sites: S.NOWHERE };

function say(frame) {
  if (link.ws && link.ws.readyState === 1) link.ws.send(JSON.stringify(frame));
}

async function sayState() {
  const { paused } = await settings();
  if (link.connected) say({ type: "state", paused: paused });
}

function unplug() {
  const ws = link.ws;
  clearTimeout(link.timer);
  clearInterval(link.alive);
  Object.assign(link, { ws: null, connected: false, timer: 0, alive: 0, sites: S.NOWHERE });
  letGo().catch(() => { /* rien n'était tenu */ });
  if (ws) {
    ws.onclose = null;
    try { ws.close(1000); } catch (_) { /* déjà fermée */ }
  }
}

/** Ouvrir la connexion s'il le faut ; `again` : la personne vient de le demander, sans attendre ni céder la place. */
async function plug(again) {
  if (again) {
    unplug();
    link.retryMs = RETRY_MIN_MS;
    await change((s) => { s.yielded = false; });
  }
  if (link.ws || link.timer) return;
  const { base, key, paused } = await settings();
  const at = S.server(base);
  if (!key || at.error || (await session()).yielded || link.ws || link.timer) return;
  unwanted.clear(); // les numéros des demandes repartent de un
  const ws = new WebSocket(S.socket(at.origin));
  link.ws = ws;
  ws.onopen = () => {
    ws.send(JSON.stringify({ type: "hello", key: key, version: chrome.runtime.getManifest().version, browser: browserName(),
      paused: paused }));
    // un trafic régulier garde ce service éveillé (Chrome ≥ 116)
    link.alive = setInterval(() => say({ type: "ping" }), KEEPALIVE_MS);
  };
  ws.onmessage = (event) => heard(ws, event.data);
  ws.onerror = () => { /* la fermeture suit */ };
  ws.onclose = (event) => {
    if (link.ws !== ws) return;
    clearInterval(link.alive);
    const why = S.closed(event.code);
    Object.assign(link, { ws: null, connected: false, alive: 0, error: why.words, sites: S.NOWHERE });
    letGo().catch(() => { /* rien n'était tenu */ });
    // refusée, ou remplacée par un autre navigateur : insister ne changerait rien, la personne le redemandera
    if (why.stop) change((s) => { s.yielded = true; }).catch(() => { /* rien */ });
    else {
      link.timer = setTimeout(() => { link.timer = 0; plug(false).catch(() => { /* rien */ }); }, link.retryMs);
      link.retryMs = Math.min(RETRY_MAX_MS, link.retryMs * 2);
    }
  };
}

function browserName() {
  const brands = (navigator.userAgentData && navigator.userAgentData.brands) || [];
  const real = brands.find((b) => !/not.?a.?brand|chromium/i.test(b.brand)) || brands.find((b) => /chromium/i.test(b.brand));
  return real ? real.brand + " " + real.version : "Chrome";
}

function heard(ws, raw) {
  if (link.ws !== ws) return;
  let said;
  try {
    said = JSON.parse(String(raw));
  } catch (_) {
    return;
  }
  if (said.type === "welcome") {
    Object.assign(link, { connected: true, error: "", retryMs: RETRY_MIN_MS, sites: S.rules(said.sites) });
    L.set(said.language);
    chrome.storage.local.set({ name: String(said.name || "Mika").slice(0, 40), language: L.get() });
    sayState().catch(() => { /* coupée pendant qu'elle se branchait */ });
  } else if (said.type === "sites") {
    link.sites = S.rules(said);
  } else if (said.type === "hand") {
    // un geste fait sur l'onglet d'avant ne tombe pas dans celui qui vient de s'ouvrir
    if (said.tab === hand.tab) for (const e of Array.isArray(said.events) ? said.events : []) gesture(e);
  } else if (said.type === "seen") {
    seen(Number(said.seq));
  } else if (said.type === "go") {
    go(said.how).catch(() => { /* rien derrière */ });
  } else if (said.type === "drop") {
    unwanted.add(said.id);
  } else if (said.type === "do") {
    perform(String(said.action), said.args || {}, () => link.ws === ws && !unwanted.has(said.id)).catch((err) => {
      console.warn("Mika · Navigateur :", err);
      return { ok: false, why: "unreadable" };
    }).then((got) => {
      unwanted.delete(said.id);
      if (link.ws === ws) say(Object.assign({ type: "done", id: said.id }, got));
    });
  }
}

// ── ce qu'elle demande ───────────────────────────────────────────────────────

/** Les demandes que plus personne n'attend. */
const unwanted = new Set();

const no = (why, host, tab) => ({ ok: false, why: why, host: host || "", tab: tab || 0 });

/** `wanted` : quelqu'un attend encore la réponse. */
async function perform(action, args, wanted) {
  if ((await settings()).paused) return no("paused");
  switch (action) {
    case "tabs": return listTabs();
    case "open": return openPage(args);
    case "read": return readTab(Number(args.tab), args);
    case "close": return closeTab(Number(args.tab));
    case "describe": return describe(Number(args.tab), args);
    case "act": return act(Number(args.tab), args, wanted);
    case "hold": return hold(Number(args.tab));
    case "release": return release();
    default: return no("unreadable");
  }
}

/** Un onglet à elle, tel que Chrome le voit maintenant, ou `null`. */
async function mine(id) {
  const entry = (await session()).tabs[id];
  if (!entry) return null;
  try {
    return { tab: await chrome.tabs.get(id), lent: Boolean(entry.lent) };
  } catch (_) {
    return null;
  }
}

function wire(tab, lent) {
  return { tab: tab.id, url: tab.url || "", title: tab.title || "", lent: Boolean(lent) };
}

async function listTabs() {
  const out = [];
  for (const id of Object.keys((await session()).tabs)) {
    const got = await mine(Number(id));
    if (got) out.push(wire(got.tab, got.lent));
  }
  return { ok: true, tabs: out };
}

async function inPage(id, name, args) {
  await chrome.scripting.executeScript({ target: { tabId: id }, files: ["page/snapshot.js", "page/act.js"] });
  const [got] = await chrome.scripting.executeScript({ target: { tabId: id }, args: [name, args || {}],
    func: (n, a) => globalThis.MikaPage[n](a) });
  return got && got.result;
}

const pause = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });

/** Attendre que la page soit là : chargée, puis que son texte cesse de grandir. Une page lente se lit telle quelle. */
async function arrived(id) {
  const limit = Date.now() + LOAD_MS;
  await pause(150); // la navigation commence
  while (Date.now() < limit && (await chrome.tabs.get(id)).status !== "complete") await pause(STEP_MS / 2);
  const settled = Date.now() + SETTLE_MS;
  let before = -1, still = 0;
  while (Date.now() < settled) {
    if (!S.hostOf((await chrome.tabs.get(id)).url)) return; // partie sur un site qu'on ne voit pas
    const now = await inPage(id, "measure").catch(() => null);
    still = now && now.ready === "complete" && now.size === before ? still + 1 : 0;
    if (still >= (now && now.size > SHORT ? STILL : STILL_SHORT)) return;
    before = now ? now.size : -1;
    await pause(STEP_MS);
  }
}

async function openPage(args) {
  let url = String(args.url || "");
  const from = args.tab ? await mine(Number(args.tab)) : null;
  if (args.tab && !from) return no("tab");
  if (args.ref) {
    const at = S.hostOf(from.tab.url), bar = await barred(at);
    if (bar) return no(bar, at);
    const got = await inPage(from.tab.id, "link", { ref: args.ref });
    if (!got || !got.url) return no((got && got.why) || "ref");
    url = got.url.replace(/^http:/, "https:");
  }
  const host = S.hostOf(url);
  if (!host) return no("address");
  const bar = await barred(host);
  if (bar) return no(bar, host);
  let id;
  if (from && !from.lent) {
    id = from.tab.id;
    await chrome.tabs.update(id, { url: url });
  } else { // un onglet prêté garde sa page : le lien s'ouvre à côté
    if (Object.keys((await session()).tabs).length >= TABS_MAX) return no("busy");
    id = await newTab(url);
  }
  await arrived(id);
  return readTab(id, { max: args.max }, "open");
}

async function newTab(url) {
  let tab;
  try {
    const group = await herGroup();
    tab = await chrome.tabs.create({ url: url, active: false, ...(group ? { windowId: group.windowId } : {}) });
  } catch (_) { // aucune fenêtre ouverte
    tab = (await chrome.windows.create({ url: url, focused: false })).tabs[0];
  }
  await take(tab.id, false);
  // Chrome ne décharge pas un onglet qu'elle est en train de lire
  await chrome.tabs.update(tab.id, { autoDiscardable: false }).catch(() => { /* facultatif */ });
  return tab.id;
}

async function herGroup() {
  const { group } = await session();
  return group ? chrome.tabGroups.get(group).catch(() => null) : null;
}

/** Un onglet devient à elle : dans son groupe, où la personne le voit. */
async function take(id, lent) {
  await change((s) => { s.tabs[id] = { lent: lent }; });
  const group = await herGroup();
  const tab = await chrome.tabs.get(id);
  if ((await chrome.windows.get(tab.windowId)).type !== "normal") return; // une fenêtre surgissante n'a pas de groupe
  const same = group && group.windowId === tab.windowId;
  const n = await chrome.tabs.group({ tabIds: [id], ...(same ? { groupId: group.id } : {}) });
  await change((s) => { s.group = n; });
  await chrome.tabGroups.update(n, { title: (await settings()).name, color: "purple" });
}

/** Un onglet n'est plus à elle (il reste ouvert). */
async function give(id) {
  await change((s) => { delete s.tabs[id]; delete s.told[id]; });
  await chrome.tabs.ungroup([id]).catch(() => { /* déjà fermé */ });
}

async function closeTab(id) {
  const got = await mine(id);
  if (!got) return no("tab");
  if (got.lent) await give(id);
  else await chrome.tabs.remove(id);
  await note("close", S.hostOf(got.tab.url), got.tab.title);
  return { ok: true };
}

async function readTab(id, args, what) {
  const got = await mine(id);
  if (!got) return no("tab");
  const host = S.hostOf(got.tab.url), bar = await barred(host);
  if (bar) return away(id, bar, host);
  let page;
  try {
    page = await inPage(id, "read", { start: args.start, max: args.max, find: args.find });
  } catch (_) {
    return no("unreadable");
  }
  // la page a pu mener ailleurs pendant qu'on la lisait : ce qu'on tient dit d'où il vient
  if (!page) return no("unreadable");
  if (!S.covers(link.sites, S.hostOf(page.url))) return away(id, "site", S.hostOf(page.url));
  await stopped(id, page.wall);
  await note(what || "read", S.hostOf(page.url), page.title);
  return { ok: true, page: Object.assign(page, { tab: id, lent: got.lent }) };
}

// ── remplir et cliquer ───────────────────────────────────────────────────────

/** Un onglet à elle, sur un site où elle peut agir, que la personne ne tient pas ; sinon le refus. */
async function workable(id) {
  const got = await mine(id);
  if (!got) return no("tab");
  if (hand.tab === id) return no("held");
  const host = S.hostOf(got.tab.url), bar = await barred(host);
  return bar ? away(id, bar, host) : { ok: true, host: host, title: got.tab.title };
}

/** Ce que des gestes toucheraient, sans rien toucher ; une page qui demande un contrôle ou une connexion se lit plutôt. */
async function describe(id, args) {
  const at = await workable(id);
  if (!at.ok) return at;
  const plan = await inPage(id, "describe", { steps: args.steps });
  if (!plan) return no("unreadable");
  if (plan.wall) return readTab(id, { max: args.max });
  if (plan.why) return Object.assign(no(plan.why, at.host, id), { step: plan.step });
  if (S.hostOf(plan.url) !== at.host) return no("changed", at.host, id);
  return { ok: true, tab: id, plan: { ...plan, tab: id } };
}

/** Les onglets où un clic à elle vient de partir → l'onglet qu'il a ouvert (0 : aucun). */
const pressing = new Map();

/** Les gestes accordés, si la page est encore celle qui a été décrite. `tab` : celui où ça mène. */
async function act(id, args, wanted) {
  const at = await workable(id);
  if (!at.ok) return at;
  if (!wanted()) return no("late");
  const steps = args.steps || [];
  const ready = await inPage(id, "fulfil", { token: args.token, steps: steps });
  if (!ready || !ready.ok) return Object.assign(no((ready && ready.why) || "unreadable", at.host, id), { step: ready && ready.step });
  if (!ready.press) {
    await note("act", at.host, at.title);
    return { ok: true, tab: id };
  }
  // l'onglet a pu être pris, ou la demande abandonnée, pendant qu'on remplissait : le clic ne part pas
  if (!wanted() || hand.tab === id) return no("partly", at.host, id);
  pressing.set(id, 0);
  try {
    const pressed = await Promise.race([
      inPage(id, "press", steps[steps.length - 1]).catch(() => ({ ok: true })), // la page est partie avec le clic
      pause(PRESS_MS).then(() => ({ why: "dialog" })),
    ]);
    if (!pressed || pressed.why) return no((pressed && pressed.why) || "unreadable", at.host, id);
    await note("act", at.host, at.title);
    await arrived(id);
    const next = pressing.get(id);
    if (next) await arrived(next);
    return { ok: true, tab: next || id };
  } finally {
    pressing.delete(id);
  }
}

/** Son onglet est sur un site où elle ne va pas (une connexion ailleurs, souvent) : la personne peut y prendre la main. */
async function away(id, why, host) {
  if (why === "site" && !(await session()).told[id]) await change((s) => { s.told[id] = "site"; });
  return no(why, host, id);
}

// ── ce qui attend la personne ────────────────────────────────────────────────

/** Une page qui demande un contrôle ou une connexion : la personne est prévenue, une fois ; passé, l'avis s'efface. */
async function stopped(id, wall) {
  const { name } = await settings();
  const before = (await session()).told[id] || "";
  if (wall === before) return;
  await change((s) => { if (wall) s.told[id] = wall; else delete s.told[id]; });
  if (!wall) {
    chrome.notifications.clear("wall:" + id);
    return;
  }
  chrome.notifications.create("wall:" + id, { type: "basic", iconUrl: "icons/icon-128.png", requireInteraction: true,
    title: wall === "captcha" ? either(name + " est arrêtée par un contrôle", name + " is stopped by a check")
      : either(name + " attend que tu te connectes", name + " is waiting for you to sign in"),
    message: wall === "captcha" ? either("Ouvre l'onglet, passe le contrôle, puis dis-le-lui.",
      "Open the tab, pass the check, then tell her.")
      : either("Ouvre l'onglet, connecte-toi, puis dis-le-lui. Elle ne voit pas ton mot de passe.",
        "Open the tab, sign in, then tell her. She does not see your password.") });
}

/** Revoir un onglet où quelque chose l'arrêtait : passé ou non, Mika l'apprend. */
async function lookAgain(id) {
  const got = (await session()).told[id] ? await mine(id) : null;
  if (!got || (await barred(S.hostOf(got.tab.url)))) return;
  const page = await inPage(id, "read", { max: 1 }).catch(() => null);
  if (!page) return;
  await stopped(id, page.wall);
  say({ type: "wall", tab: id, url: page.url, title: page.title, wall: page.wall });
}

async function lookAgainEverywhere() {
  for (const id of Object.keys((await session()).told)) await lookAgain(Number(id));
}

async function show(id) {
  const tab = await chrome.tabs.update(id, { active: true });
  await chrome.windows.update(tab.windowId, { focused: true });
}

// ── la main de la personne ───────────────────────────────────────────────────

/** L'onglet qu'elle tient (0 : aucun), le numéro de la dernière image, celles que son écran n'a pas encore vues. */
const hand = { tab: 0, seq: 0, unseen: [], from: new Map() };
/** Une image que son écran ne dit pas avoir vue (il l'a sautée, ou le réseau traîne) cesse d'en retenir d'autres (ms). */
const UNSEEN_MS = 3000;
/** Sans première image au bout de ce temps (ms), on la redemande, tant de fois. */
const FILM_MS = 600, FILM_TRIES = 10;
const PICTURE = { format: "jpeg", quality: 60, maxWidth: 1280, maxHeight: 1280 };

const order = (id, name, args) => chrome.debugger.sendCommand({ tabId: id }, name, args || {});

let holding = Promise.resolve();
/** Prendre, changer, lâcher : l'un après l'autre. */
function inTurn(fn) {
  const done = holding.then(fn);
  holding = done.catch(() => { /* la suivante repart */ });
  return done;
}

/** L'onglet qui l'arrête, le dernier ; sinon le dernier qu'elle a. */
async function theOne() {
  const s = await session();
  for (const id of [...Object.keys(s.told).reverse(), ...Object.keys(s.tabs).reverse()]) {
    if (await mine(Number(id))) return Number(id);
  }
  return 0;
}

async function hold(asked) {
  const id = asked || await theOne();
  if (!id || !(await mine(id))) return no("tab");
  try {
    await inTurn(() => grasp(id));
  } catch (err) { // un autre outil tient déjà cet onglet (les outils de développement), ou une page de Chrome
    console.warn("Mika · Navigateur :", err);
    await letGo();
    return no("unreadable");
  }
  return { ok: true };
}

/** Voir l'onglet et pouvoir y agir, sans le mettre devant : la personne n'est pas forcément à cet écran. */
async function grasp(id) {
  if (hand.tab !== id) {
    await loosen();
    await chrome.debugger.attach({ tabId: id }, "1.3");
    hand.tab = id;
    await change((s) => { s.held = id; });
    // sans cela, un onglet de derrière n'envoie pas d'image et n'écoute pas le clavier
    await order(id, "Emulation.setFocusEmulationEnabled", { enabled: true });
  }
  await sayHolding();
  await film();
}

/** Les images de l'onglet tenu partent, la première tout de suite : une page immobile n'en envoie qu'à ce moment-là, et
 * une page qui en remplace une autre peut n'en envoyer aucune. Celle d'un onglet qui vient de s'ouvrir manque parfois :
 * on la redemande. */
async function film(tries) {
  const id = hand.tab, before = hand.seq;
  if (!id) return;
  hand.unseen = [];
  await order(id, "Page.stopScreencast");
  await order(id, "Page.startScreencast", PICTURE);
  if (tries === 0) return;
  setTimeout(() => {
    if (hand.tab === id && hand.seq === before) inTurn(() => film((tries || FILM_TRIES) - 1)).catch(() => { /* fermé */ });
  }, FILM_MS);
}

async function loosen() {
  const id = hand.tab;
  Object.assign(hand, { tab: 0, unseen: [] });
  if (!id) return;
  await change((s) => { s.held = 0; });
  await chrome.debugger.detach({ tabId: id }).catch(() => { /* déjà fermé */ });
}

function letGo() {
  hand.from.clear();
  return inTurn(loosen);
}

async function release() {
  await letGo();
  await lookAgainEverywhere();
  return { ok: true };
}

/** Elle ne tient plus rien, sans l'avoir demandé. */
async function dropped(why) {
  await letGo();
  say({ type: "dropped", why: why });
  await lookAgainEverywhere();
}

async function sayHolding() {
  const id = hand.tab;
  const { tabs } = await listTabs();
  const tab = tabs.find((t) => t.tab === id);
  if (tab && hand.tab === id) say({ type: "holding", tab: id, url: tab.url, title: tab.title, tabs: tabs });
}

function gesture(e) {
  const asked = hand.tab && e ? H.command(e) : null;
  if (asked) order(hand.tab, asked[0], asked[1]).catch(() => { /* la page change */ });
}

async function go(how) {
  if (!hand.tab) return;
  if (how === "back") await chrome.tabs.goBack(hand.tab);
  else if (how === "reload") await chrome.tabs.reload(hand.tab);
}

/** Son écran a vu cette image : Chrome peut en envoyer d'autres (deux en route, au plus). */
function seen(seq) {
  const past = hand.unseen.filter((i) => i.seq <= seq);
  hand.unseen = hand.unseen.filter((i) => i.seq > seq);
  for (const i of past) order(hand.tab, "Page.screencastFrameAck", { sessionId: i.of }).catch(() => { /* lâchée */ });
}

chrome.debugger.onEvent.addListener((source, name, said) => {
  if (name !== "Page.screencastFrame" || source.tabId !== hand.tab) return;
  hand.seq += 1;
  const seq = hand.seq, size = said.metadata || {};
  hand.unseen.push({ seq: seq, of: said.sessionId });
  setTimeout(() => seen(seq), UNSEEN_MS);
  if (link.ws && link.ws.readyState === 1) {
    link.ws.send(H.pack(hand.tab, seq, size.deviceWidth, size.deviceHeight, said.data));
  }
});
chrome.debugger.onDetach.addListener((source, why) => {
  if (!hand.tab || source.tabId !== hand.tab) return;
  if (why === "canceled_by_user") dropped("cancelled").catch(() => { /* rien */ });
  else stoppedShort(source.tabId).catch(() => { /* fermé */ });
});

/** Chrome a lâché l'onglet : qu'il se ferme se dit juste après, par `tabs.onRemoved` ; toujours là, il s'est arrêté. */
async function stoppedShort(id) {
  await pause(1000);
  await chrome.tabs.get(id);
  if (hand.tab === id) await dropped("failed");
}

/** Un onglet ouvert depuis un des siens : par un clic à elle, il est à elle ; depuis celui que la personne tient (une
 * fenêtre de connexion), la main passe dessus. */
async function opened(id, from) {
  if (!from || !(pressing.has(from) || from === hand.tab)) return;
  await take(id, false);
  if (pressing.has(from)) {
    pressing.set(from, id);
    return;
  }
  hand.from.set(id, from);
  await inTurn(() => grasp(id));
}

/** Un onglet se ferme : la main revient à celui qui l'avait ouvert, sinon elle est perdue. */
async function closed(id) {
  if (hand.tab !== id) return;
  const from = hand.from.get(id);
  hand.from.delete(id);
  if (from && (await mine(from))) await inTurn(() => grasp(from));
  else await dropped("closed");
}

// ── la fenêtre de l'extension ────────────────────────────────────────────────

async function status() {
  const [kept, live] = [await settings(), await session()];
  return { connected: link.connected, trying: Boolean(link.ws || link.timer), error: link.error, yielded: live.yielded,
    base: kept.base, hasKey: Boolean(kept.key), paused: kept.paused, name: kept.name, language: L.get(),
    sites: link.sites, tabs: (await listTabs()).tabs, held: hand.tab, log: live.log };
}

const ASKED = {
  status: status,
  async save(said) {
    const at = S.server(said.base);
    if (at.error) return { error: at.error };
    await chrome.storage.local.set({ base: at.origin, ...(said.key ? { key: String(said.key).trim() } : {}) });
    await plug(true);
    return {};
  },
  async plug() {
    await plug(true);
    return {};
  },
  async pause(said) {
    await chrome.storage.local.set({ paused: Boolean(said.paused) });
    if (said.paused) await letGo();
    await sayState();
    return {};
  },
  async lend(said) {
    await take(Number(said.tab), true);
    return {};
  },
  async takeBack(said) {
    if (hand.tab === Number(said.tab)) await dropped("closed");
    await give(Number(said.tab));
    return {};
  },
  async show(said) {
    await show(Number(said.tab));
    return {};
  },
  async closeAll() {
    for (const t of (await listTabs()).tabs) await (t.lent ? give(t.tab) : chrome.tabs.remove(t.tab));
    return {};
  },
};

chrome.runtime.onMessage.addListener((said, from, answer) => {
  const fn = said && Object.hasOwn(ASKED, said.kind) ? ASKED[said.kind] : null;
  if (!fn || from.id !== chrome.runtime.id || from.tab && !String(from.url).startsWith(chrome.runtime.getURL(""))) return false;
  fn(said).then(answer, (err) => answer({ error: String((err && err.message) || err) }));
  return true;
});

// ── ce qui réveille le service ───────────────────────────────────────────────

// `openerTabId` nomme souvent l'onglet affiché, pas celui qui en ouvre un autre : seul `webNavigation` le dit
chrome.webNavigation.onCreatedNavigationTarget.addListener((said) => {
  opened(said.tabId, said.sourceTabId).catch(() => { /* fermé aussitôt */ });
});
chrome.tabs.onUpdated.addListener((id, now) => {
  if (id === hand.tab && (now.url || now.title || now.status === "complete")) sayHolding().catch(() => { /* rien */ });
  if (now.status !== "complete") return;
  if (id === hand.tab) inTurn(() => film()).catch(() => { /* fermé aussitôt */ });
  lookAgain(id).catch(() => { /* partie ailleurs */ });
});
chrome.tabs.onRemoved.addListener((id) => {
  change((s) => { delete s.tabs[id]; delete s.told[id]; }).then(() => closed(id)).catch(() => { /* rien */ });
  chrome.notifications.clear("wall:" + id);
});
chrome.notifications.onClicked.addListener((id) => {
  if (id.startsWith("wall:")) show(Number(id.slice(5))).catch(() => { /* fermé entre-temps */ });
  chrome.notifications.clear(id);
});
// un contrôle passé sans que la page se recharge se voit au plus tard ici
chrome.alarms.onAlarm.addListener(() => { plug(false).then(lookAgainEverywhere).catch(() => { /* rien */ }); });
chrome.alarms.create("plug", { periodInMinutes: 0.5 });
chrome.runtime.onStartup.addListener(() => { plug(false).catch(() => { /* rien */ }); });
// le service s'est arrêté pendant qu'un onglet était tenu : on le lâche
session().then(({ held }) => held && !hand.tab && chrome.debugger.detach({ tabId: held })).catch(() => { /* déjà lâché */ });
plug(false).catch(() => { /* la fenêtre dira pourquoi */ });
