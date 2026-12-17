/*
 * Le service d'arrière-plan, client du plugin Teams de Mika :
 *   - il reçoit ce que les onglets Teams ont capté, décide de ce qui part (nouveau, pas exclu, pas écrit pendant une
 *     pause), le garde en file et l'envoie (`POST /api/teams/inbox`), ses propres messages compris ;
 *   - il relève toutes les 30 s ce qu'elle a écrit (`GET /api/teams/outbox`) : un brouillon est annoncé par une
 *     notification puis placé dans la zone de saisie quand la conversation est ouverte ; un message à envoyer est
 *     d'abord réclamé auprès du serveur (un seul navigateur l'obtient), puis part par un onglet Teams (par le worker de
 *     Teams, le service de chat ou la zone de saisie : ADR 0301) ; chaque issue sûre lui est rendue
 *     (`POST /api/teams/outbox/<id>`), une issue douteuse ne l'est jamais ;
 *   - il garde le modèle d'envoi par le worker de Teams qu'un onglet a capté (sans texte ni conversation), pour que
 *     l'onglet suivant l'ait.
 *
 * Un service d'extension MV3 peut être arrêté à tout moment : tout l'état vit dans `chrome.storage.local`, et chaque
 * lecture-écriture passe par un même verrou pour que deux événements simultanés ne s'écrasent pas. Les appels
 * réseau et les allers-retours avec les onglets se font hors du verrou ; ce qu'ils changent est réécrit dessous,
 * entrée par entrée.
 */
/* global importScripts, MikaTeamsLanguage, MikaTeamsText, MikaTeamsExtract, MikaTeamsSignals, MikaTeamsOutbox */
importScripts("lib/language.js", "lib/text.js", "lib/extract.js", "lib/signals.js", "lib/outbox.js");

const L = MikaTeamsLanguage;
const either = L.either;
const T = MikaTeamsText;
const X = MikaTeamsExtract;
const S = MikaTeamsSignals;
const O = MikaTeamsOutbox;

const TEAMS_TABS = ["https://teams.microsoft.com/*", "https://teams.cloud.microsoft/*", "https://teams.live.com/*"];
const TEAMS_HOME = "https://teams.microsoft.com/";
const QUEUE_MAX = 1000;
const TITLES_MAX = 3000;
const PEOPLE_MAX = 3000; // conversations dont on garde les noms des personnes vues
const PEOPLE_PER_CONVERSATION = 12;
const REQUEST_TIMEOUT_MS = 15000;
const CURSORS_MAX = 3000; // conversations dont on garde le curseur de synchro (ADR 0251)
const FLUSH_SOON_MS = 400; // ce que la page vient de capter part presque aussitôt
// la boîte d'envoi en direct (ADR 0251) : la route, les reprises (de plus en plus espacées), le signe de vie
const LIVE_PATH = "/api/teams/live";
const LIVE_RETRY_MIN_MS = 2000;
const LIVE_RETRY_MAX_MS = 60000;
const LIVE_KEEPALIVE_MS = 20000;
// l'historique : un paquet refusé pour l'instant (429, 5xx, coupure) est retenté quelques fois, dans le temps du
// paquet (sous ce que la page attend : 180 s) ; un chargement sans nouvelles depuis 3 min est tenu pour interrompu
const HISTORY_RETRIES = 4;
const HISTORY_CHUNK_BUDGET_MS = 120000;
const HISTORY_STALE_MS = 3 * 60 * 1000;
const TAB_SEND_TIMEOUT_MS = 60000; // au-delà du relais (45 s) : un onglet figé ne bloque pas la tournée
// le modèle d'envoi par le worker de Teams (ADR 0301) : une commande sans texte ni conversation, bornée
const SEND_TEMPLATE_MAX_CHARS = 64 * 1024;
const SEND_TEMPLATE_KINDS = ["bilateral", "group"];
const RUNTIME_VERSION = 2;
const NOTE_PREFIX = "mika-draft:";
const ICON = "icons/icon-128.png";

const DEFAULT_SETTINGS = { base: "http://127.0.0.1:8001", key: "", paused: false, exclude: "" };

function freshRuntime() {
  return {
    version: RUNTIME_VERSION,
    armedAt: 0, seen: {}, queue: [], titles: {}, people: {}, pauses: [], self: "", selfName: "",
    batchMax: S.LIMITS.maxMessages,
    stats: { received: 0, admitted: 0, delivered: 0, own: 0, posts: 0, dropped: {}, bySource: { network: 0, idb: 0 },
      images: { sent: 0, skipped: 0, failed: 0 }, photos: { sent: 0, skipped: 0, failed: 0 } },
    lastError: "", lastErrorAt: 0, lastOkAt: 0, lastPollAt: 0, retryAt: 0, authFailed: false, failures: 0,
    ackRetryAt: 0, ackFailures: 0, inboxStrike: null,
    outbox: O.freshBox(),
    // conversation → `{w, m, at}` : le plus tard livré que la page y ait lu, la fiche vue (ADR 0251)
    cursors: {},
    // l'historique de la mise en service, s'il a été lancé
    history: null,
    // les profils Teams des personnes (ADR 0298) : identifiant → `{p, d, at}` ; ce qui en est parti, par empreinte
    profiles: {},
    profilesSent: {},
    // la plus récente version vue de chaque message (identifiant → `{r, at}`) : une réaction retirée repart (ADR 0300)
    ranks: {},
    // les photos de profil (ADR 0300) : celles à demander à l'onglet (personne → `{etag, name, at, askedAt, asks,
    // tries}`), et l'empreinte de celles déjà parties (personne → empreinte)
    photosWanted: {},
    photosSent: {},
    // le modèle d'envoi par le worker de Teams (ADR 0301), par sorte de conversation (`bilateral` : un tête-à-tête,
    // `group`) : `{command, open, close, breaks, at}` — ni texte, ni conversation, ni identifiants
    sendTemplates: {},
  };
}

function freshHistory(now, run) {
  return { run: run || "", state: "running", startedAt: now, lastAt: now, finishedAt: 0, done: 0, total: 0, read: 0,
    sent: 0, accepted: 0, known: 0, twins: 0, dropped: 0, error: "" };
}

// ── L'état ─────────────────────────────────────────────────────────────────

let chain = Promise.resolve();
function locked(fn) {
  const run = chain.then(fn, fn);
  chain = run.catch(function () { /* l'erreur appartient à l'appelant */ });
  return run;
}

/** La première version envoyait des signaux d'appareil : sa file, son journal et son jeton n'ont plus cours. */
function migrate(old) {
  return { armedAt: old.armedAt || 0, seen: old.seen || {}, titles: old.titles || {}, self: old.self || "" };
}

/** La langue que Mika a dite (« » : pas encore). */
let keptLanguage = "";

/** Mika dit sa langue avec sa boîte d'envoi (ADR 0381) : retenue, la fenêtre et les onglets la lisent là. */
function learnLanguage(said) {
  if (typeof said !== "string" || !said) return; // un serveur d'avant ne la dit pas
  const code = L.known(said);
  if (code === keptLanguage) return;
  keptLanguage = code;
  L.set(code);
  chrome.storage.local.set({ language: code }).catch(function () { /* redite au prochain relevé */ });
}

async function load() {
  const got = await chrome.storage.local.get(["settings", "runtime", "language"]);
  if (!keptLanguage && got.language) {
    keptLanguage = L.known(got.language);
    L.set(keptLanguage);
  }
  const stored = got.settings || {};
  const settings = {};
  for (const k of Object.keys(DEFAULT_SETTINGS)) settings[k] = stored[k] !== undefined ? stored[k] : DEFAULT_SETTINGS[k];
  let raw = got.runtime || {};
  if (raw.version !== RUNTIME_VERSION) raw = migrate(raw);
  const runtime = Object.assign(freshRuntime(), raw);
  runtime.stats = Object.assign(freshRuntime().stats, runtime.stats || {});
  runtime.outbox = Object.assign(O.freshBox(), runtime.outbox || {});
  runtime.outbox.stats = Object.assign(O.freshBox().stats, runtime.outbox.stats || {});
  if (!runtime.armedAt) runtime.armedAt = Date.now();
  // en pause sans intervalle ouvert (une version d'avant les intervalles) : la pause compte depuis maintenant
  if (settings.paused && !S.pauseOpen(runtime.pauses)) runtime.pauses = S.notePause(runtime.pauses, true, Date.now());
  return { settings: settings, runtime: runtime };
}

function save(state) {
  return chrome.storage.local.set({ settings: state.settings, runtime: state.runtime });
}

/** Lire, changer, écrire, sous le verrou. Rend ce que rend `fn`. */
function mutate(fn) {
  return locked(async function () {
    const state = await load();
    const out = fn(state);
    await save(state);
    return out;
  });
}

function fail(rt, text) {
  rt.lastError = text;
  rt.lastErrorAt = Date.now();
}

/** On peut parler à Mika : une clé, pas de pause, pas de clé refusée, pas d'attente demandée. */
function ready(state, now) {
  const rt = state.runtime;
  return !state.settings.paused && Boolean(state.settings.key) && !rt.authFailed && rt.retryAt <= now;
}

/** On peut lui rendre les issues : même en pause, même pendant une attente de la file — pas après une clé refusée. */
function canAck(state, now) {
  const rt = state.runtime;
  return Boolean(state.settings.key) && !rt.authFailed && (rt.ackRetryAt || 0) <= now;
}

/** On peut écrire dans Teams : pas de pause, une clé acceptée. */
function canWrite(state) {
  return !state.settings.paused && Boolean(state.settings.key) && !state.runtime.authFailed;
}

// ── Ce qu'on sait des conversations ─────────────────────────────────────────

function learnTitles(rt, conversations, now) {
  for (const c of conversations) {
    const prev = rt.titles[c.id] || {};
    rt.titles[c.id] = Object.assign({}, prev,
      { title: c.title || prev.title || "", kind: X.conversationKind(c.id, c.threadType), at: now, known: true });
  }
  const ids = Object.keys(rt.titles);
  if (ids.length > TITLES_MAX) {
    ids.sort(function (a, b) { return rt.titles[a].at - rt.titles[b].at; });
    for (const id of ids.slice(0, ids.length - TITLES_MAX)) delete rt.titles[id];
  }
}

/** Les curseurs de synchro que la page envoie avec son dernier lot : jamais en arrière, les plus vieux oubliés. */
function learnCursors(rt, list, now) {
  for (const c of list) {
    if (!c || typeof c.conv !== "string" || !c.conv) continue;
    const prev = rt.cursors[c.conv];
    rt.cursors[c.conv] = { w: Math.max(Number(c.w) || 0, prev ? Number(prev.w) || 0 : 0), m: String(c.m || ""), at: now };
  }
  const ids = Object.keys(rt.cursors);
  if (ids.length > CURSORS_MAX) {
    ids.sort(function (a, b) { return rt.cursors[a].at - rt.cursors[b].at; });
    for (const id of ids.slice(0, ids.length - CURSORS_MAX)) delete rt.cursors[id];
  }
}

/** Une personne vue écrire dans une conversation (pas soi) : c'est par elle qu'on nomme un tête-à-tête. */
function learnPerson(rt, conv, author, now) {
  const name = S.clean(author, 120);
  if (!conv || !name) return;
  const p = rt.people[conv] || (rt.people[conv] = { names: [], at: now });
  p.at = now;
  if (p.names.indexOf(name) < 0) {
    p.names.push(name);
    if (p.names.length > PEOPLE_PER_CONVERSATION) p.names.shift();
  }
}

function prunePeople(rt) {
  const ids = Object.keys(rt.people);
  if (ids.length <= PEOPLE_MAX) return;
  ids.sort(function (a, b) { return rt.people[a].at - rt.people[b].at; });
  for (const id of ids.slice(0, ids.length - PEOPLE_MAX)) delete rt.people[id];
}

function kindOf(rt, conv) {
  const known = rt.titles[conv];
  return known ? known.kind : X.conversationKind(conv, "");
}

function titleOf(rt, conv) {
  const known = rt.titles[conv];
  return known ? known.title : "";
}

/** Ce qui nomme une conversation, pour les exclusions et la retenue : `{conv, title, kind, people, known}`. */
function describe(rt, conv) {
  const t = rt.titles[conv];
  return { conv: conv, title: t ? t.title || "" : "", kind: kindOf(rt, conv),
    people: rt.people[conv] ? rt.people[conv].names : [], known: Boolean(t && (t.known || t.title)) };
}

/** Un élément de la boîte d'envoi dans une conversation exclue : son nom chez Mika compte aussi. */
function excludedEntry(state, entry) {
  const rt = state.runtime;
  const c = describe(rt, entry.conversation);
  if (entry.title && c.title.toLowerCase() !== String(entry.title).toLowerCase()) {
    c.title = [c.title, entry.title].filter(Boolean).join("\n");
  }
  if (!rt.titles[entry.conversation] && entry.kind) c.kind = entry.kind;
  return S.isExcluded(c, S.exclusions(state.settings.exclude));
}

// ── Ce qui arrive des onglets ────────────────────────────────────────────────

/**
 * Le texte d'un message, tel qu'il part chez Mika. La page marque toujours une pièce jointe en français : la marque
 * entre dans la clé de version du message (`T.versionKey`), qui ne doit pas changer avec la langue — le même message
 * repartirait. Elle se dit donc dans la langue de Mika ici, au moment de partir.
 */
function textOf(m) {
  const mark = /^richtext\/media/i.test(m.type || "") ? /^\[pièce jointe(?: : ([\s\S]*))?\]$/.exec(m.text || "") : null;
  return mark ? either(m.text, mark[1] ? "[attachment: " + mark[1] + "]" : "[attachment]") : m.text;
}

function ingest(state, batch) {
  const rt = state.runtime;
  const settings = state.settings;
  const now = Date.now();
  if (S.isSelfId(batch.self)) rt.self = String(batch.self).toLowerCase();
  // en pause, rien n'est appris des noms de conversation : ils ne partiraient qu'après, avec ce qui a été écrit
  // pendant (l'onglet les redit à la reprise)
  if (!settings.paused) learnTitles(rt, batch.conversations || [], now);
  if (!settings.paused) learnProfiles(rt, batch.profiles || [], now);
  learnCursors(rt, batch.cursors || [], now);
  rt.pauses = S.prunePauses(rt.pauses, now);
  const exclude = S.exclusions(settings.exclude);
  for (const m of batch.messages || []) {
    rt.stats.received++;
    rt.stats.bySource[m.source] = (rt.stats.bySource[m.source] || 0) + 1;
    // son propre nom, tel que Teams l'affiche : c'est lui qui signe ce que Mika envoie en son nom ; les autres
    // noms, gardés ici, servent seulement aux exclusions (même d'un message qui ne part pas : plus d'exclusion, jamais
    // moins)
    if (m.author && S.isOwn(m, rt.self)) rt.selfName = S.clean(m.author, 120);
    else if (m.author) learnPerson(rt, m.conv, m.author, now);
    const c = describe(rt, m.conv);
    const reason = S.admit(m, {
      now: now, armedAt: rt.armedAt, seen: rt.seen, ranks: rt.ranks, paused: settings.paused, pauses: rt.pauses,
      title: c.title, kind: c.kind, people: c.people, exclude: exclude,
    });
    if (reason === "déjà vu") continue;
    // écarté pour de bon (vide, ancien, exclu…) : déjà vu ; écarté faute de conversation, non — Teams diffuse parfois un
    // message qu'on vient d'envoyer sans elle, puis complet : la version complète doit passer (le bug du 2026-11-22)
    if (reason !== "vide" && reason !== "sans conversation") {
      rt.seen[T.versionKey(m)] = m.time;
      S.noteRank(rt.ranks, m);
    }
    if (reason) {
      rt.stats.dropped[reason] = (rt.stats.dropped[reason] || 0) + 1;
      continue;
    }
    // une version plus récente (modifiée, supprimée) remplace celle qui attend encore
    rt.queue = rt.queue.filter(function (q) { return q.id !== m.id; });
    const entry = { id: m.id, conv: m.conv, author: m.author, authorId: m.authorId, time: m.time, text: textOf(m),
      mentions: (m.mentions || []).slice(0, 20), at: now };
    if (m.images > 0) entry.images = Math.min(8, Number(m.images) || 0);
    // ses réactions (ADR 0300), quand la page les a lues ; sa version
    if (Array.isArray(m.reactions)) entry.reactions = m.reactions.slice(0, S.LIMITS.maxReactions);
    // le message qu'il cite (ADR 0305)
    if (m.quote && typeof m.quote === "object") entry.quote = m.quote;
    if (Number(m.version) > 0) entry.version = Number(m.version);
    if (m.deleted) {
      entry.deleted = true;
      entry.text = "";
      entry.mentions = [];
      delete entry.reactions;
    }
    rt.queue.push(entry);
    rt.stats.admitted++;
  }
  prunePeople(rt);
  if (rt.queue.length > QUEUE_MAX) {
    rt.queue.sort(function (a, b) { return a.time - b.time; });
    const over = rt.queue.length - QUEUE_MAX;
    rt.queue.splice(0, over);
    rt.stats.dropped["file pleine"] = (rt.stats.dropped["file pleine"] || 0) + over;
  }
  rt.seen = S.pruneSeen(rt.seen, now);
  rt.ranks = S.pruneRanks(rt.ranks, now);
}

// ── Le serveur ─────────────────────────────────────────────────────────────

/** Chrome a donné l'accès à cette origine (une adresse hors de cette machine : une permission accordée par un clic). */
async function allowed(origin) {
  try {
    return await chrome.permissions.contains({ origins: [origin + "/*"] });
  } catch (_) {
    return false;
  }
}

async function request(settings, method, path, body) {
  const address = S.serverAddress(settings.base);
  if (address.origin && !address.local && !(await allowed(address.origin))) {
    // sans elle, le fetch tombe en « Failed to fetch », qui ne dit rien de la cause
    return { status: 0, data: {}, error: either("Chrome n'a pas donné à l'extension l'accès à " + address.origin
      + " : « Enregistrer » à nouveau dans sa fenêtre, puis « Autoriser »", "Chrome hasn’t given the extension access to "
      + address.origin + ": “Save” again in its window, then “Allow”") };
  }
  const controller = new AbortController();
  const timer = setTimeout(function () { controller.abort(); }, REQUEST_TIMEOUT_MS);
  try {
    const headers = { authorization: "Bearer " + settings.key };
    if (body !== undefined) headers["content-type"] = "application/json";
    const response = await fetch(new URL(path, settings.base).toString(), {
      method: method,
      headers: headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: controller.signal,
      credentials: "omit", // jamais la session d'un navigateur connecté à la console : seule la clé compte
      cache: "no-store",
    });
    let data = {};
    try {
      data = (await response.json()) || {};
    } catch (_) { /* corps vide ou illisible */ }
    learnLanguage(data.language);
    return { status: response.status, data: data, error: String(data.error || ""),
      retryAfter: S.retryAfterSeconds(response.headers.get("retry-after"), Date.now()) };
  } catch (e) {
    const why = e && e.message ? e.message : either("réseau", "network");
    return { status: 0, data: {}, error: e && e.name === "AbortError" ? either("pas de réponse en 15 s", "no answer in 15 s")
      : either("Mika injoignable", "Mika can’t be reached") + " (" + why + ")" };
  } finally {
    clearTimeout(timer);
  }
}

function refusedKey() {
  return either("Clé refusée. Colle la clé Teams de ton compte (dans le chat Web de Mika : Paramètres › Teams).",
    "Key refused. Paste your account’s Teams key (in Mika’s web chat: Settings › Teams).");
}

function noKey() {
  return either("pas de clé Teams valable", "no valid Teams key");
}

function answered(result) {
  return either("Mika a répondu ", "Mika answered ") + result.status;
}

/** Un échec qui arrête tout pour l'instant : clé refusée, ralentir, ou attendre de plus en plus longtemps. */
function trouble(rt, result, now) {
  if (result.status === 401) {
    rt.authFailed = true;
    fail(rt, refusedKey());
    return;
  }
  if (result.status === 429) {
    rt.retryAt = now + result.retryAfter * 1000;
    fail(rt, either("Mika demande de ralentir : reprise dans ", "Mika asks to slow down: resuming in ") + result.retryAfter + " s.");
    return;
  }
  rt.failures++;
  const wait = S.backoffSeconds(rt.failures);
  rt.retryAt = now + wait * 1000;
  fail(rt, troubleText(result) + either(" — nouvel essai dans ", " — trying again in ") + wait + " s.");
}

function troubleText(result) {
  // 403 : Teams désactivé chez Mika, ou l'origine refusée — ce n'est pas la clé
  return result.status === 404 ? noPlugin()
    : result.status === 403 ? either("Mika refuse : ", "Mika refuses: ") + (result.error || teamsOff())
      : result.error || answered(result);
}

function noPlugin() {
  return either("Pas de plugin Teams à cette adresse (mettre à jour Mika)", "No Teams plugin at this address (update Mika)");
}

function teamsOff() {
  return either("Teams est désactivé chez elle", "Teams is turned off on her side");
}

/** Mika a répondu comme prévu : l'attente et l'erreur affichée s'effacent. */
function succeeded(rt) {
  rt.failures = 0;
  rt.lastError = "";
}

// ── L'envoi des messages ─────────────────────────────────────────────────────

/** Ce que le serveur sait d'une conversation : son nom et sa nature, tels qu'on les lui a dits. */
function signature(rt, conv) {
  return kindOf(rt, conv) + "|" + titleOf(rt, conv);
}

function markShared(rt, conv, now) {
  const t = rt.titles[conv] || (rt.titles[conv] = { title: "", kind: X.conversationKind(conv, ""), at: now });
  t.shared = true;
  t.sentSig = signature(rt, conv);
}

/** Les conversations déjà connues de Mika dont on a appris le nom depuis : à lui redire. */
function titleUpdates(rt, exclude) {
  return Object.keys(rt.titles).filter(function (id) {
    const t = rt.titles[id];
    return t.shared && t.sentSig !== signature(rt, id) && t.kind !== "system"
      && !S.isExcluded(describe(rt, id), exclude);
  }).slice(0, S.LIMITS.maxConversations);
}

// ── Les profils (ADR 0298) ──────────────────────────────────────────────────
//
// L'onglet joint aux messages le profil Teams de leurs auteurs et de leurs mentionnés (nom, e-mail, poste,
// entreprise, service, numéros) : Mika en tire son annuaire. Un profil ne part qu'avec un message de cette personne
// (ou qui la mentionne) qui part lui-même — jamais pour une conversation exclue, rien pendant une pause — et une fois,
// tant qu'il ne change pas.

const PROFILES_MAX = 3000;
const PROFILES_SENT_MAX = 6000;

function learnProfiles(rt, list, now) {
  rt.profiles = rt.profiles || {};
  for (const p of (list || []).slice(0, 300)) {
    if (!p || typeof p.id !== "string" || !p.id) continue;
    const wire = S.wireProfile(p);
    rt.profiles[wire.id] = { p: wire, d: T.hash(JSON.stringify(wire)), at: now };
  }
  const ids = Object.keys(rt.profiles);
  if (ids.length > PROFILES_MAX) {
    ids.sort(function (a, b) { return rt.profiles[a].at - rt.profiles[b].at; });
    for (const id of ids.slice(0, ids.length - PROFILES_MAX)) delete rt.profiles[id];
  }
}

/** Le profil à joindre pour cette personne : connu, et pas déjà parti tel quel. */
function profileFor(rt) {
  return function (id) {
    const e = rt.profiles && rt.profiles[id];
    return e && (!rt.profilesSent || rt.profilesSent[id] !== e.d) ? e.p : null;
  };
}

function markProfilesSent(rt, ids) {
  rt.profilesSent = rt.profilesSent || {};
  for (const id of ids || []) {
    const e = rt.profiles && rt.profiles[id];
    if (e) rt.profilesSent[id] = e.d;
  }
  const sent = Object.keys(rt.profilesSent);
  if (sent.length > PROFILES_SENT_MAX) for (const id of sent.slice(0, sent.length - PROFILES_SENT_MAX)) delete rt.profilesSent[id];
}

// ── Les photos de profil (ADR 0300) ─────────────────────────────────────────
//
// Un profil qui vient de partir (donc avec un message qui part : jamais pour une conversation exclue, rien pendant une
// pause) et dont l'empreinte de la photo (`avatar`) n'est pas déjà partie fait demander sa photo à l'onglet Teams, qui
// la télécharge et la passe ici ; elle part à Mika (`POST /api/teams/photo`) une fois par empreinte. Rien n'en est
// gardé ici que l'empreinte.

const PHOTOS_WANTED_MAX = 500;
const PHOTOS_PER_ASK = 20;
const PHOTO_ASK_AGAIN_MS = 5 * 60 * 1000; // une photo demandée sans nouvelles est redemandée après ce temps
const PHOTO_ASKS_MAX = 6; // puis oubliée (un onglet qui n'affiche aucun avatar, Teams personnel)
const PHOTO_TRIES = 3; // les refus de l'instant de Mika (coupure, 429, 5xx)
const PHOTOS_SENT_MAX = 6000;

/** Les profils partis (`ids`) dont la photo est à demander : une empreinte, pas encore partie, pas déjà demandée. */
function wantPhotos(rt, ids, now) {
  rt.photosWanted = rt.photosWanted || {};
  rt.photosSent = rt.photosSent || {};
  for (const id of ids || []) {
    const e = rt.profiles && rt.profiles[id];
    const etag = e && e.p ? e.p.avatar : "";
    if (!etag || rt.photosSent[id] === etag) continue;
    const prev = rt.photosWanted[id];
    if (prev && prev.etag === etag) continue;
    rt.photosWanted[id] = { etag: etag, name: e.p.name || "", at: now, askedAt: 0, asks: 0, tries: 0 };
  }
  const ids2 = Object.keys(rt.photosWanted);
  if (ids2.length > PHOTOS_WANTED_MAX) {
    ids2.sort(function (a, b) { return rt.photosWanted[a].at - rt.photosWanted[b].at; });
    for (const id of ids2.slice(0, ids2.length - PHOTOS_WANTED_MAX)) delete rt.photosWanted[id];
  }
}

function markPhotoSent(rt, person, etag) {
  rt.photosSent = rt.photosSent || {};
  delete rt.photosSent[person]; // la plus récente en dernier : c'est la plus ancienne qui part au-delà du plafond
  rt.photosSent[person] = etag;
  const sent = Object.keys(rt.photosSent);
  if (sent.length > PHOTOS_SENT_MAX) for (const id of sent.slice(0, sent.length - PHOTOS_SENT_MAX)) delete rt.photosSent[id];
}

/** Demander à un onglet Teams les photos qui attendent (20 à la fois) ; rien en pause ni sans clé valable. */
async function askPhotos() {
  // rien à demander (le cas ordinaire) : pas d'écriture de l'état
  if (!Object.keys((await load()).runtime.photosWanted || {}).length) return;
  const items = await mutate(function (state) {
    const rt = state.runtime;
    const now = Date.now();
    if (!ready(state, now)) return [];
    const wanted = rt.photosWanted || {};
    const out = [];
    for (const id of Object.keys(wanted)) {
      const w = wanted[id];
      if (w.asks >= PHOTO_ASKS_MAX) {
        delete wanted[id];
        continue;
      }
      if (out.length >= PHOTOS_PER_ASK || now - (w.askedAt || 0) < PHOTO_ASK_AGAIN_MS) continue;
      w.askedAt = now;
      w.asks = (w.asks || 0) + 1;
      out.push({ person: id, etag: w.etag, name: w.name });
    }
    return out;
  });
  if (!items.length) return;
  for (const tab of await teamsTabs().catch(function () { return []; })) {
    try {
      const answer = await chrome.tabs.sendMessage(tab.id, { kind: "photos", items: items });
      if (answer && answer.ok) return;
    } catch (_) { /* onglet sans script */ }
  }
}

/** Une photo que l'onglet a téléchargée : seulement si elle a été demandée, à cette empreinte, et hors pause. */
async function photoUpload(msg) {
  if (!msg.person || !msg.etag || !msg.type || !msg.data) return { ok: false, error: either("photo illisible", "unreadable photo") };
  const state = await load();
  const s = state.settings;
  if (!s.key || state.runtime.authFailed) return { ok: false, error: noKey() };
  const wanted = (state.runtime.photosWanted || {})[msg.person];
  if (s.paused || !wanted || wanted.etag !== msg.etag) {
    await mutate(function (st) { st.runtime.stats.photos.skipped++; });
    return { ok: true, skipped: true };
  }
  const result = await request(s, "POST", "/api/teams/photo", { person: msg.person, etag: msg.etag, type: msg.type,
    data: msg.data });
  // pour l'instant (coupure, Teams coupé chez Mika, 429, 5xx) : redemandée plus tard ; refusée pour de bon (une personne
  // que Mika ne connaît pas ou plus, une image illisible) : plus pour cette empreinte
  const retry = result.status === 0 || result.status === 403 || result.status === 429 || result.status >= 500;
  await mutate(function (st) {
    const rt = st.runtime;
    const w = (rt.photosWanted || {})[msg.person];
    const same = Boolean(w) && w.etag === msg.etag;
    if (result.status === 401) {
      rt.authFailed = true;
      fail(rt, refusedKey());
    } else if (!retry) {
      markPhotoSent(rt, msg.person, msg.etag);
      if (same) delete rt.photosWanted[msg.person];
    } else if (same) {
      w.tries = (w.tries || 0) + 1;
      w.askedAt = 0; // redemandée au prochain tour
      if (w.tries >= PHOTO_TRIES) delete rt.photosWanted[msg.person];
    }
    rt.stats.photos[result.status === 202 ? "sent" : "failed"]++;
  });
  return result.status === 202 ? { ok: true }
    : { ok: false, retry: retry, error: result.error || answered(result) };
}

/** Les messages de la file retenus le temps d'apprendre le nom de leur conversation. */
function heldMessages(rt, exclude, now) {
  return rt.queue.filter(function (m) { return S.held(m, describe(rt, m.conv), exclude, now); });
}

function nextBatch(state) {
  const rt = state.runtime;
  const now = Date.now();
  // une exclusion ajoutée, ou un nom appris après coup, vaut aussi pour ce qui attend
  const exclude = S.exclusions(state.settings.exclude);
  rt.queue = rt.queue.filter(function (m) {
    if (!S.isExcluded(describe(rt, m.conv), exclude)) return true;
    rt.stats.dropped.exclue = (rt.stats.dropped.exclue || 0) + 1;
    return false;
  });
  const held = new Set(heldMessages(rt, exclude, now));
  const list = S.batches(rt.queue.filter(function (m) { return !held.has(m); }), {
    info: function (conv) { return { title: titleOf(rt, conv), kind: kindOf(rt, conv) }; },
    self: { id: S.selfMri(rt.self), name: rt.selfName },
    selfId: rt.self,
    extra: titleUpdates(rt, exclude),
    maxMessages: rt.batchMax,
    profile: profileFor(rt),
  });
  return list[0] || null;
}

/** Ce que la réponse du serveur à un lot change ; rend `true` s'il faut continuer avec le lot suivant. */
function afterInbox(state, batch, result) {
  const rt = state.runtime;
  const now = Date.now();
  const ids = new Set(batch.ids);
  const drop = function (reason) {
    rt.queue = rt.queue.filter(function (m) { return !ids.has(m.id); });
    if (batch.ids.length) rt.stats.dropped[reason] = (rt.stats.dropped[reason] || 0) + batch.ids.length;
    for (const conv of batch.convs) markShared(rt, conv, now); // ne pas redire sans fin ce qui est refusé
  };
  if (result.status === 202) {
    // le serveur écarte lui-même un message illisible, le reste du lot passe
    const refused = Math.max(0, Math.min(batch.ids.length, Number(result.data && result.data.dropped) || 0));
    rt.queue = rt.queue.filter(function (m) { return !ids.has(m.id); });
    rt.stats.delivered += batch.ids.length - refused;
    if (refused) rt.stats.dropped["refusé par Mika"] = (rt.stats.dropped["refusé par Mika"] || 0) + refused;
    rt.stats.own += batch.body.messages.filter(function (m) { return m.own; }).length;
    rt.stats.posts++;
    for (const conv of batch.convs) markShared(rt, conv, now);
    markProfilesSent(rt, batch.profiles);
    wantPhotos(rt, batch.profiles, now);
    rt.batchMax = Math.min(S.LIMITS.maxMessages, (rt.batchMax || 1) * 2);
    rt.lastOkAt = now;
    rt.inboxStrike = null;
    succeeded(rt);
    return true;
  }
  if (result.status === 413) {
    if (batch.ids.length > 1) {
      rt.batchMax = Math.max(1, Math.floor(batch.ids.length / 2));
      return true;
    }
    drop("trop gros");
    fail(rt, either("Un message trop gros pour Mika a été écarté.", "A message too large for Mika was left out."));
    return true;
  }
  if (result.status === 400) {
    // le corps entier est illisible pour le serveur : le redire n'y changerait rien
    drop("refusé par Mika");
    fail(rt, either("Un lot refusé par Mika : ", "A batch refused by Mika: ") + (result.error || "400"));
    return true;
  }
  if (result.status >= 500) {
    rt.inboxStrike = S.serverStrike(rt.inboxStrike, result.status, batch.ids[0] || batch.convs[0] || "");
    if (rt.inboxStrike.count >= S.LIMITS.serverErrorsMax) {
      // le même lot, la même erreur, encore et encore : il bloquerait toute la file
      drop("erreur de Mika");
      console.warn("[Mika · Teams] lot écarté après " + rt.inboxStrike.count + " erreurs " + result.status
        + " de suite (" + batch.ids.length + " message(s))");
      fail(rt, either("Un lot que Mika refusait sans fin (erreur " + result.status + ", " + rt.inboxStrike.count
        + " fois de suite) a été écarté.", "A batch that Mika kept refusing (error " + result.status + ", "
        + rt.inboxStrike.count + " times in a row) was left out."));
      rt.inboxStrike = null;
      return true;
    }
  }
  trouble(rt, result, now);
  return false;
}

let flushing = null;
function flush() {
  if (!flushing) flushing = flushOnce().finally(function () { flushing = null; });
  return flushing;
}

async function flushOnce() {
  let delivered = false;
  for (let round = 0; round < 50; round++) {
    const job = await mutate(function (state) {
      if (!ready(state, Date.now())) return null;
      const batch = nextBatch(state);
      return batch ? { settings: state.settings, batch: batch } : null;
    });
    if (!job) break;
    const result = await request(job.settings, "POST", "/api/teams/inbox", job.batch.body);
    const go = await mutate(function (state) { return afterInbox(state, job.batch, result); });
    if (result.status === 202) delivered = true;
    if (!go) break;
  }
  if (delivered) {
    schedulePoll(1500); // une réponse de Mika suit souvent ce qu'elle vient de lire
    askPhotos().catch(function () { /* l'onglet les aura au prochain tour */ });
  }
  // ce qui reste retenu repart dès que sa retenue prend fin (l'alarme de 30 s le rattrape si le service dort)
  const state = await load();
  const exclude = S.exclusions(state.settings.exclude);
  const held = heldMessages(state.runtime, exclude, Date.now());
  if (held.length && ready(state, Date.now())) {
    const first = Math.min.apply(null, held.map(function (m) { return Number(m.at) || 0; }));
    scheduleFlush(Math.max(1000, first + S.LIMITS.holdMs - Date.now() + 500));
  }
}

let flushTimer = 0;
function scheduleFlush(ms) {
  if (flushTimer) return;
  flushTimer = setTimeout(function () {
    flushTimer = 0;
    flush().catch(function () { /* déjà noté dans l'état */ });
  }, ms);
}

// ── Ce que Mika écrit ───────────────────────────────────────────────────────

function teamsTabs() {
  return chrome.tabs.query({ url: TEAMS_TABS }).then(function (tabs) {
    // un onglet déchargé ou gelé ne répondrait pas
    return tabs.filter(function (t) { return !t.discarded && t.frozen !== true; })
      .sort(function (a, b) { return (b.active ? 1 : 0) - (a.active ? 1 : 0) || (b.lastAccessed || 0) - (a.lastAccessed || 0); });
  });
}

/** Les brouillons que les onglets peuvent placer maintenant (aucun en pause ou sans clé). */
function currentDrafts(state) {
  if (state.settings.paused || !state.settings.key) return [];
  return O.pendingDrafts(state.runtime.outbox, Date.now(), function (e) { return excludedEntry(state, e); });
}

async function pushDrafts(list) {
  for (const tab of await teamsTabs()) {
    chrome.tabs.sendMessage(tab.id, { kind: "drafts", items: list }).catch(function () { /* pas de script */ });
  }
}

async function refreshDrafts() {
  const state = await load();
  const list = currentDrafts(state);
  await pushDrafts(list);
  await syncNotifications(list);
}

/** La pause est levée : les onglets redisent les noms de conversation qu'ils connaissent (non gardés pendant). */
async function resendTitles() {
  for (const tab of await teamsTabs()) {
    chrome.tabs.sendMessage(tab.id, { kind: "resendTitles" }).catch(function () { /* pas de script */ });
  }
}

function notify(entry) {
  const where = entry.kind === "channel"
    ? either("C'est dans un canal : ouvre-le dans Teams, la réponse se placera dans la zone de saisie.",
      "It’s in a channel: open it in Teams, and the reply will go into the compose box.")
    : entry.kind === "meeting"
      ? either("C'est dans la conversation d'une réunion : ouvre-la dans Teams, la réponse s'y placera.",
        "It’s in a meeting’s conversation: open it in Teams, and the reply will go there.")
      : either("Clique pour ouvrir la conversation : la réponse se placera dans la zone de saisie, à toi de l'envoyer.",
        "Click to open the conversation: the reply will go into the compose box, for you to send.");
  chrome.notifications.create(NOTE_PREFIX + entry.id, {
    type: "basic", iconUrl: ICON, title: "Mika · Teams", priority: 1,
    message: either("Mika a préparé une réponse pour ", "Mika has drafted a reply for ")
      + (S.clean(entry.title, 60) || either("une conversation", "a conversation")),
    contextMessage: where,
  }, function () { void chrome.runtime.lastError; });
}

/** Retire les notifications des brouillons qui n'attendent plus (placés, fermés, en pause). */
function syncNotifications(list) {
  const pending = new Set(list.map(function (d) { return NOTE_PREFIX + d.id; }));
  return new Promise(function (resolve) {
    chrome.notifications.getAll(function (all) {
      for (const id of Object.keys(all || {})) {
        if (id.indexOf(NOTE_PREFIX) === 0 && !pending.has(id)) chrome.notifications.clear(id);
      }
      resolve();
    });
  });
}

let acking = null;
let ackAgain = false;
function deliverAcks() {
  if (acking) {
    ackAgain = true;
    return acking;
  }
  acking = (async function () {
    do {
      ackAgain = false;
      await ackLoop();
    } while (ackAgain);
  })().finally(function () { acking = null; });
  return acking;
}

/** Rend les issues, la plus ancienne d'abord ; une issue refusée laisse passer les suivantes. */
async function ackLoop() {
  const tried = new Set();
  for (let i = 0; i < 200; i++) {
    const job = await mutate(function (state) {
      const now = Date.now();
      if (!canAck(state, now)) return null;
      const next = O.pendingAcks(state.runtime.outbox, now).find(function (a) { return !tried.has(a.id); });
      return next ? { settings: state.settings, ack: next } : null;
    });
    if (!job) return;
    tried.add(job.ack.id);
    const result = await request(job.settings, "POST", "/api/teams/outbox/" + encodeURIComponent(job.ack.id),
      job.ack.body);
    const go = await mutate(function (state) {
      const rt = state.runtime;
      const now = Date.now();
      const verdict = O.ackResponse(rt.outbox, job.ack.id, job.ack.body.result, result.status, now);
      if (verdict === "done" || verdict === "forget") {
        rt.ackFailures = 0;
        return true;
      }
      if (verdict === "refused") {
        const why = result.error || result.status;
        fail(rt, either("Mika refuse une issue (" + why + ") : elle sera redite plus tard.",
          "Mika refuses an outcome (" + why + "): it will be sent again later."));
        return true;
      }
      if (verdict === "dropped") {
        console.warn("[Mika · Teams] issue " + job.ack.id + " (" + job.ack.body.result + ") abandonnée après "
          + O.ACK_REFUSALS_MAX + " refus (" + result.status + ")");
        fail(rt, either("Une issue refusée " + O.ACK_REFUSALS_MAX + " fois par Mika a été abandonnée (voir le journal).",
          "An outcome refused " + O.ACK_REFUSALS_MAX + " times by Mika was given up (see the log)."));
        return true;
      }
      if (verdict === "auth") {
        trouble(rt, result, now);
        return false;
      }
      if (verdict === "slow") {
        rt.ackRetryAt = now + result.retryAfter * 1000;
        fail(rt, either("Mika demande de ralentir : issues redites dans ",
          "Mika asks to slow down: outcomes sent again in ") + result.retryAfter + " s.");
        return false;
      }
      rt.ackFailures = (rt.ackFailures || 0) + 1;
      const wait = S.backoffSeconds(rt.ackFailures);
      rt.ackRetryAt = now + wait * 1000;
      fail(rt, troubleText(result) + either(" — issues redites dans ", " — outcomes sent again in ") + wait + " s.");
      return false;
    });
    if (!go) return;
  }
}

function withTimeout(promise, ms) {
  let timer = 0;
  return Promise.race([promise, new Promise(function (_, reject) {
    timer = setTimeout(function () { reject(new Error(either("pas de réponse de l'onglet", "no answer from the tab"))); }, ms);
  })]).finally(function () { clearTimeout(timer); });
}

/**
 * Demande aux onglets Teams d'envoyer. Un onglet où rien n'est parti (pas de script, page qui n'a pas commencé, ou
 * qui dit sûrement que rien n'est parti) passe la main au suivant ; la première issue d'une autre nature arrête la
 * tournée — même douteuse : on ne tente jamais un second onglet après un envoi peut-être parti.
 */
async function sendThroughTabs(item) {
  let last = either("aucun onglet Teams ouvert", "no Teams tab open");
  for (const tab of await teamsTabs()) {
    let answer = null;
    let error = null;
    try {
      answer = await withTimeout(chrome.tabs.sendMessage(tab.id, { kind: "send", item: item }), TAB_SEND_TIMEOUT_MS);
    } catch (e) {
      error = e || new Error("error");
    }
    const outcome = O.tabOutcome(answer, error);
    if (outcome.result === "retry") {
      last = outcome.reason || last;
      continue;
    }
    return outcome;
  }
  return { result: "retry", reason: last };
}

/**
 * Un message à envoyer : d'abord réclamé auprès du serveur (sauf si ce navigateur détient déjà la réclamation), puis
 * envoyé par un onglet. L'exclusion est revérifiée juste avant chaque geste.
 */
async function sendOne(id) {
  const step = await mutate(function (state) {
    const rt = state.runtime;
    const box = rt.outbox;
    const now = Date.now();
    const e = box.items[id];
    if (!e || !canWrite(state)) return null;
    const p = O.plan(box, id, { now: now, excluded: excludedEntry(state, e) });
    if (p.do === "fail") {
      O.fail(box, id, p.reason, now);
      return { acks: true };
    }
    if (p.do !== "send") return null;
    if (O.isClaimed(box, id)) return { send: true };
    if (!ready(state, now) || !O.beginClaim(box, id, now)) return null;
    return { claim: true, settings: state.settings };
  });
  if (!step) return;
  if (step.acks) {
    await deliverAcks();
    return;
  }
  if (step.claim) {
    const result = await request(step.settings, "POST", "/api/teams/outbox/" + encodeURIComponent(id),
      { result: "sending" });
    const verdict = await mutate(function (state) {
      const rt = state.runtime;
      const now = Date.now();
      const v = O.claimResponse(rt.outbox, id, result.status, now);
      // rien n'est réclamé : on redemandera, après l'attente qu'impose la panne
      if (v === "retry") trouble(rt, result, now);
      return v;
    });
    if (verdict !== "claimed") return;
  }
  const job = await mutate(function (state) {
    const rt = state.runtime;
    const box = rt.outbox;
    const now = Date.now();
    const e = box.items[id];
    if (!e || !canWrite(state)) return null;
    // dernier regard avant d'écrire : une exclusion ajoutée entre-temps l'emporte (rien n'est parti : échec sûr)
    if (excludedEntry(state, e)) {
      O.fail(box, id, O.REASONS.excluded, now);
      return { acks: true };
    }
    if (!O.beginSend(box, id, now)) return null;
    return { item: { id: e.id, conversation: e.conversation, text: e.text, selfName: rt.selfName,
      quote: e.quote || null } };
  });
  if (!job) return;
  if (job.acks) {
    await deliverAcks();
    return;
  }
  const outcome = await sendThroughTabs(job.item);
  await mutate(function (state) { O.sendOutcome(state.runtime.outbox, id, outcome, Date.now()); });
  if (outcome.result === "sent" || outcome.result === "failed") {
    quickRetries.delete(id);
    await deliverAcks();
  } else if (outcome.result === "retry") {
    retrySoon(id);
  }
}

// Rien n'est parti (l'onglet se charge, la zone de saisie pas encore là, la conversation pas ouverte) : on réessaie
// vite, quelques fois, plutôt que d'attendre le relevé de secours (30 s) — la connexion en direct ne repousse pas un
// envoi qui n'a pas changé.
const SEND_RETRY_MS = 4000;
const SEND_QUICK_RETRIES = 6;
const quickRetries = new Map();

function retrySoon(id) {
  const n = (quickRetries.get(id) || 0) + 1;
  quickRetries.set(id, n);
  if (quickRetries.size > 200) quickRetries.delete(quickRetries.keys().next().value);
  if (n <= SEND_QUICK_RETRIES) schedulePoll(SEND_RETRY_MS);
}

let polling = null;
let pushedItems = null;
/**
 * Relever la boîte d'envoi : par une requête, ou avec la liste que la connexion en direct vient de pousser (`items`).
 * Une poussée qui arrive pendant un relevé est traitée juste après lui, jamais en même temps.
 */
function poll(items) {
  if (items) pushedItems = items;
  if (!polling) {
    polling = (async function () {
      do {
        const pushed = pushedItems;
        pushedItems = null;
        await pollOnce(pushed);
      } while (pushedItems);
    })().finally(function () { polling = null; });
  }
  return polling;
}

async function pollOnce(pushed) {
  // les issues d'abord : même en pause, même pendant une attente de la file, et avant que la liste ne fasse foi
  await deliverAcks();
  const state = await load();
  if (!ready(state, Date.now())) {
    if (state.settings.paused || !state.settings.key) await refreshDrafts();
    return;
  }
  const got = pushed ? { status: 200, data: { items: pushed } }
    : await request(state.settings, "GET", "/api/teams/outbox");
  const plans = await mutate(function (s) {
    const rt = s.runtime;
    const now = Date.now();
    if (got.status !== 200) {
      trouble(rt, got, now);
      return null;
    }
    const items = (Array.isArray(got.data.items) ? got.data.items : []).map(O.normalizeItem).filter(Boolean);
    const box = rt.outbox;
    O.reconcile(box, items, now);
    rt.lastPollAt = now;
    succeeded(rt);
    const out = { notify: [], send: [] };
    for (const id of Object.keys(box.items)) {
      const e = box.items[id];
      const p = O.plan(box, id, { now: now, excluded: excludedEntry(s, e) });
      if (p.do === "fail") O.fail(box, id, p.reason, now);
      else if (p.do === "uncertain") O.sendOutcome(box, id, { result: "uncertain", reason: p.reason }, now);
      else if (p.do === "notify") {
        e.notifiedAt = now;
        out.notify.push({ id: e.id, title: e.title, kind: e.kind });
      } else if (p.do === "send") out.send.push(id);
    }
    out.send.sort(function (a, b) { return (box.items[a].created_at || 0) - (box.items[b].created_at || 0); });
    return out;
  });
  if (!plans) return;
  for (const entry of plans.notify) notify(entry);
  await refreshDrafts();
  await deliverAcks();
  for (const id of plans.send) await sendOne(id);
}

let pollTimer = 0;
function schedulePoll(ms) {
  if (pollTimer) return;
  pollTimer = setTimeout(function () {
    pollTimer = 0;
    poll().catch(function () { /* noté dans l'état */ });
  }, ms);
}

// ── En direct (ADR 0251) ─────────────────────────────────────────────────────
//
// Tant qu'un onglet Teams est ouvert, une WebSocket vers Mika (`/api/teams/live`) : la clé dans le premier message,
// jamais dans l'adresse ; Mika pousse sa boîte d'envoi dès qu'elle change, traitée comme un relevé. Ses signes de vie
// (et les nôtres) gardent ce service éveillé (Chrome ≥ 116). Coupée, elle reprend de plus en plus espacée ; le relevé
// toutes les 30 s reste le filet.

const live = { ws: null, base: "", key: "", connected: false, since: 0, lastPushAt: 0, lastError: "",
  retryMs: LIVE_RETRY_MIN_MS, retryTimer: 0, keepalive: 0 };

/** Pourquoi la connexion s'est fermée, par son code. */
function closeWords(code) {
  switch (code) {
    case 4400: return either("demande illisible", "unreadable request");
    case 4401: return either("clé refusée", "key refused");
    case 4403: return either("refusée (Teams ou ce compte coupés)", "refused (Teams or this account turned off)");
    case 4404: return either("pas de Teams chez Mika", "no Teams on Mika’s side");
    case 4408: return either("présentée trop tard", "introduced itself too late");
    case 4409: return either("remplacée par une connexion plus récente", "replaced by a newer connection");
    case 4429: return either("trop de connexions ou d'échecs", "too many connections or failures");
    case 1006: return either("coupée", "cut off");
    default: return either("fermée (", "closed (") + code + ")";
  }
}

function liveUrl(base) {
  const url = new URL(LIVE_PATH, base);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  return url.toString();
}

function liveStop(reason) {
  const ws = live.ws;
  live.ws = null;
  live.connected = false;
  if (live.keepalive) clearInterval(live.keepalive);
  live.keepalive = 0;
  if (reason) live.lastError = reason;
  if (ws) {
    try {
      ws.onclose = null;
      ws.close(1000);
    } catch (_) { /* déjà fermée */ }
  }
}

/** Ouvre la connexion s'il le faut (une clé, pas de pause, un onglet Teams, l'accès donné), la ferme sinon. */
async function liveEnsure() {
  const state = await load();
  const s = state.settings;
  const tabs = await teamsTabs().catch(function () { return []; });
  if (!s.key || s.paused || state.runtime.authFailed || !tabs.length || typeof WebSocket !== "function") {
    if (live.ws) liveStop("");
    return;
  }
  const address = S.serverAddress(s.base);
  if (address.error || (!address.local && !(await allowed(address.origin)))) {
    liveStop(either("Chrome n'a pas donné l'accès à ", "Chrome hasn’t given access to ") + (address.origin || s.base));
    return;
  }
  if (live.ws && live.base === s.base && live.key === s.key) return;
  if (live.ws) liveStop("");
  // une autre clé, une autre adresse : la reprise prévue pour l'ancienne n'a plus à attendre
  if (live.retryTimer && (live.base !== s.base || live.key !== s.key)) {
    clearTimeout(live.retryTimer);
    live.retryTimer = 0;
    live.retryMs = LIVE_RETRY_MIN_MS;
  }
  if (!live.retryTimer) liveOpen(s.base, s.key);
}

let liveKickedAt = 0;
/** Relancer la connexion si elle n'est ni ouverte ni en attente de reprise (un onglet Teams vient de parler) ; une
 * fois toutes les 10 s au plus : elle peut être fermée exprès (pause, accès refusé), et chaque essai relit l'état. */
function liveKick() {
  if (live.ws || live.retryTimer || Date.now() - liveKickedAt < 10000) return;
  liveKickedAt = Date.now();
  liveEnsure().catch(function () { /* rien */ });
}

function liveOpen(base, key) {
  let ws;
  try {
    ws = new WebSocket(liveUrl(base));
  } catch (_) {
    live.lastError = either("adresse illisible", "unreadable address");
    return;
  }
  live.ws = ws;
  live.base = base;
  live.key = key;
  ws.onopen = function () {
    if (live.ws !== ws) return;
    ws.send(JSON.stringify({ type: "hello", key: key }));
    live.connected = true;
    live.since = Date.now();
    live.lastError = "";
    // le délai de reprise ne repart à 2 s qu'à la première boîte reçue : Mika accepte chaque connexion avant de la
    // refuser, une ouverture ne prouve donc rien
    live.keepalive = setInterval(function () {
      try {
        ws.send("{\"type\":\"ping\"}");
      } catch (_) { /* la fermeture suit */ }
    }, LIVE_KEEPALIVE_MS);
  };
  ws.onmessage = function (event) {
    if (live.ws !== ws) return;
    let data = null;
    try {
      data = JSON.parse(String(event.data));
    } catch (_) {
      return;
    }
    if (data && data.type === "outbox" && Array.isArray(data.items)) {
      learnLanguage(data.language);
      live.lastPushAt = Date.now();
      live.retryMs = LIVE_RETRY_MIN_MS;
      poll(data.items).catch(function () { /* noté dans l'état */ });
    }
  };
  ws.onclose = function (event) {
    if (live.ws !== ws) return;
    live.ws = null;
    live.connected = false;
    if (live.keepalive) clearInterval(live.keepalive);
    live.keepalive = 0;
    live.lastError = closeWords(event.code);
    // refusée (clé, Teams coupé) : le relevé le dira aussi ; on ne réessaie que bien plus tard
    // remplacée (4409) : une autre connexion de cette clé a pris la place ; revenir vite les ferait se chasser
    const refused = event.code === 4401 || event.code === 4403 || event.code === 4404 || event.code === 4409;
    const wait = refused ? LIVE_RETRY_MAX_MS : live.retryMs;
    live.retryMs = Math.min(LIVE_RETRY_MAX_MS, live.retryMs * 2);
    live.retryTimer = setTimeout(function () {
      live.retryTimer = 0;
      liveEnsure().catch(function () { /* rien */ });
    }, wait);
  };
  ws.onerror = function () { /* la fermeture suit */ };
}

// ── L'historique (le bouton de la mise en service, ADR 0251) ─────────────────
//
// L'onglet Teams lit toute sa base et l'envoie par paquets ; chacun est trié ici (les exclusions et les pauses
// valent toujours ; ni fenêtre de 24 h, ni « avant l'activation », ni « déjà vu ») puis rangé chez Mika, marqué
// historique (déjà lu chez elle), avant que l'onglet n'envoie le suivant. Rien n'en est gardé ici.

function sleep(ms) {
  return new Promise(function (resolve) { setTimeout(resolve, ms); });
}

function noScript() {
  return either("L'onglet Teams n'a pas encore le script : recharge-le.",
    "The Teams tab doesn’t have the script yet: reload it.");
}

async function startHistory() {
  const state = await load();
  if (!state.settings.key) return { ok: false, error: either("Enregistre d'abord ta clé Teams.", "Save your Teams key first.") };
  if (state.settings.paused) return { ok: false, error: either("L'extension est en pause.", "The extension is paused.") };
  const h = state.runtime.history;
  if (h && h.state === "running" && Date.now() - (h.lastAt || h.startedAt) < HISTORY_STALE_MS) {
    return { ok: false, error: either("L'historique est déjà en cours de chargement.",
      "The history is already loading.") };
  }
  const tabs = await teamsTabs();
  if (!tabs.length) {
    return { ok: false, error: either("Ouvre Teams dans un onglet : c'est lui qui lit l'historique.",
      "Open Teams in a tab: that is what reads the history.") };
  }
  // l'état d'abord : l'onglet envoie son premier paquet aussitôt ; un chargement d'avant, encore en route, ne compte
  // plus (ses paquets portent un autre identifiant)
  const run = "h" + Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
  await mutate(function (s) {
    s.runtime.history = freshHistory(Date.now(), run);
    // une mise en service (ou une remise à zéro côté Mika, `mika teams purge`) : les profils repartent avec l'historique,
    // et leurs photos (ADR 0300)
    s.runtime.profilesSent = {};
    s.runtime.photosSent = {};
  });
  for (const tab of tabs) {
    try {
      const answer = await chrome.tabs.sendMessage(tab.id, { kind: "history", run: run });
      if (answer && answer.ok) return { ok: true };
    } catch (_) { /* onglet ouvert avant l'installation : pas de script */ }
  }
  await mutate(function (s) {
    s.runtime.history.state = "error";
    s.runtime.history.error = either("l'onglet Teams n'a pas encore le script : recharge-le",
      "the Teams tab doesn’t have the script yet: reload it");
  });
  return { ok: false, error: noScript() };
}

/** Un paquet d'un chargement qui n'est plus le chargement en cours : ignoré, il ne compte nulle part. */
function staleRun(rt, run) {
  return !rt.history || !run || rt.history.run !== run;
}

/**
 * Poster à Mika des messages de l'historique, en lots bornés (le drapeau compté dans la taille) ; un lot refusé pour
 * sa taille (413) est recoupé en deux ; un refus de l'instant (coupure, 429, 5xx) est retenté tant que le temps du
 * paquet le permet — jamais d'attente après le dernier essai. Les comptes s'ajoutent à `totals`.
 */
async function historyPost(settings, entries, opts, deadline, totals) {
  for (const b of S.batches(entries, opts)) {
    b.body.history = true;
    let result = null;
    for (let attempt = 0; ; attempt++) {
      result = await request(settings, "POST", "/api/teams/inbox", b.body);
      const again = result.status === 0 || result.status === 429 || result.status >= 500;
      if (!again || attempt + 1 >= HISTORY_RETRIES) break;
      const wait = Math.min(60, Math.max(2, result.retryAfter || 3 * (attempt + 1))) * 1000;
      if (Date.now() + wait + REQUEST_TIMEOUT_MS > deadline) break; // pas le temps d'un essai de plus
      await sleep(wait);
    }
    if (result.status === 413 && b.ids.length > 1) {
      const ids = new Set(b.ids);
      const mine = entries.filter(function (e) { return ids.has(e.id); });
      const half = Math.ceil(mine.length / 2);
      for (const part of [mine.slice(0, half), mine.slice(half)]) {
        const r = await historyPost(settings, part, opts, deadline, totals);
        if (!r.ok) return r;
      }
      continue;
    }
    if (result.status !== 202) {
      return { ok: false, status: result.status, error: result.status === 401
        ? either("clé refusée par Mika", "key refused by Mika") : result.status === 0 ? result.error
          : answered(result) + (result.error ? either(" : ", ": ") + result.error : "") };
    }
    const d = result.data || {};
    // les profils vraiment partis (un profil qui ne tenait pas dans ce paquet attend : il n'est pas marqué)
    totals.profiles = (totals.profiles || []).concat(b.profiles || []);
    totals.sent += b.ids.length;
    totals.accepted += Number(d.accepted) || 0;
    totals.known += Number(d.known) || 0;
    totals.twins += Number(d.twins) || 0;
    totals.dropped += Number(d.dropped) || 0;
  }
  return { ok: true };
}

async function historyChunk(msg) {
  const deadline = Date.now() + HISTORY_CHUNK_BUDGET_MS;
  const prepared = await mutate(function (s) {
    const rt = s.runtime;
    const now = Date.now();
    if (staleRun(rt, msg.run)) return { refused: either("un autre chargement a pris la place",
      "another loading took its place") };
    const h = rt.history;
    h.lastAt = now;
    if (!s.settings.key || rt.authFailed) return { refused: noKey() };
    if (s.settings.paused) {
      // une pause prise pendant le chargement l'arrête : rien de ce qui reste ne part
      h.state = "error";
      h.error = either("arrêté : l'extension a été mise en pause", "stopped: the extension was paused");
      return { refused: h.error };
    }
    if (S.isSelfId(msg.self)) rt.self = String(msg.self).toLowerCase();
    // les noms et les personnes d'abord : ce sont eux que visent les exclusions
    learnTitles(rt, msg.conversations || [], now);
    learnProfiles(rt, msg.profiles || [], now);
    for (const m of msg.messages || []) {
      if (m.author && S.isOwn(m, rt.self)) rt.selfName = S.clean(m.author, 120);
      else if (m.author) learnPerson(rt, m.conv, m.author, now);
    }
    const exclude = S.exclusions(s.settings.exclude);
    const kept = [];
    for (const m of msg.messages || []) {
      h.read++;
      const c = describe(rt, m.conv);
      // l'historique : ni fenêtre de 24 h, ni « avant l'activation », ni « déjà vu » ; les exclusions et toutes les
      // pauses gardées valent toujours, et une conversation qu'on ne sait pas nommer ne part pas s'il y a des
      // exclusions (le direct la retient le temps de l'apprendre ; ici, rien ne la retient)
      const reason = S.admit(m, { now: now, armedAt: 0, seen: {}, paused: false, pauses: rt.pauses, title: c.title,
        kind: c.kind, people: c.people, exclude: exclude, windowMs: Infinity });
      if (reason || (exclude.length && !S.named(c))) {
        h.dropped++;
        continue;
      }
      const entry = { id: m.id, conv: m.conv, author: m.author, authorId: m.authorId, time: m.time, text: textOf(m),
        mentions: (m.mentions || []).slice(0, 20), deleted: m.deleted === true,
        images: Math.min(8, Number(m.images) || 0) };
      // ses réactions (ADR 0300), quand la page les a lues
      if (Array.isArray(m.reactions) && !entry.deleted) entry.reactions = m.reactions.slice(0, S.LIMITS.maxReactions);
      if (m.quote && typeof m.quote === "object" && !entry.deleted) entry.quote = m.quote;
      kept.push(entry);
    }
    prunePeople(rt);
    const info = {};
    for (const e of kept) info[e.conv] = { title: titleOf(rt, e.conv), kind: kindOf(rt, e.conv) };
    // les profils à joindre, figés ici (le service peut s'endormir entre deux envois du paquet)
    const profiles = {};
    const wanted = profileFor(rt);
    for (const e of kept) {
      for (const id of [e.authorId].concat(e.mentions || [])) {
        const key = String(id || "").toLowerCase();
        const p = key && wanted(key);
        if (p) profiles[key] = p;
      }
    }
    return { settings: s.settings, kept: kept, profiles: profiles, opts: { info: info,
      self: { id: S.selfMri(rt.self), name: rt.selfName }, selfId: rt.self, maxMessages: rt.batchMax,
      maxBytes: S.LIMITS.maxBytes - 64 } };
  });
  if (prepared.refused) return { ok: false, error: prepared.refused };
  const opts = prepared.opts;
  const info = opts.info;
  opts.info = function (conv) { return info[conv] || { title: "", kind: "other" }; };
  opts.profile = function (id) { return prepared.profiles[id] || null; };
  const totals = { sent: 0, accepted: 0, known: 0, twins: 0, dropped: 0 };
  const result = await historyPost(prepared.settings, prepared.kept, opts, deadline, totals);
  await mutate(function (s) {
    if (result.ok) {
      markProfilesSent(s.runtime, totals.profiles || []);
      wantPhotos(s.runtime, totals.profiles || [], Date.now());
    }
    if (staleRun(s.runtime, msg.run)) return;
    const h = s.runtime.history;
    h.lastAt = Date.now();
    h.sent += totals.sent;
    h.accepted += totals.accepted;
    h.known += totals.known;
    h.twins += totals.twins;
    h.dropped += totals.dropped;
    if (!result.ok) h.error = result.error;
    if (result.status === 401) {
      s.runtime.authFailed = true;
      fail(s.runtime, refusedKey());
    }
  });
  if (result.ok) askPhotos().catch(function () { /* l'onglet les aura au prochain tour */ });
  return result.ok ? { ok: true } : { ok: false, error: result.error };
}

// ── Les images (ADR 0258) ───────────────────────────────────────────────────
//
// L'onglet télécharge chaque image d'un message et la passe ici ; elle est triée comme son message (les exclusions,
// les pauses, et en direct la fenêtre de 24 h et l'activation), puis envoyée à Mika une fois son message chez elle.
// Rien n'en est gardé ici. Un refus pour l'instant (son message pas encore arrivé, 429, coupure) : l'onglet retente.

function noteImage(outcome) {
  return mutate(function (state) {
    const st = state.runtime.stats;
    st.images = st.images || { sent: 0, skipped: 0, failed: 0 };
    st.images[outcome] = (st.images[outcome] || 0) + 1;
  }).catch(function () { /* un compte de moins */ });
}

async function imageUpload(msg) {
  if (!msg.conv || !msg.id || !msg.image || !msg.type || !msg.data) return { ok: false, error: either("image illisible", "unreadable image") };
  const state = await load();
  const rt = state.runtime;
  const s = state.settings;
  if (!s.key || rt.authFailed) return { ok: false, error: noKey() };
  const exclude = S.exclusions(s.exclude);
  const c = describe(rt, msg.conv);
  const reason = s.paused ? "en pause" : S.admit(
    { id: msg.id, conv: msg.conv, time: Number(msg.time) || 0, text: "[image]", authorId: msg.authorId },
    { now: Date.now(), armedAt: msg.history ? 0 : rt.armedAt, seen: {}, paused: false, pauses: rt.pauses,
      title: c.title, kind: c.kind, people: c.people, exclude: exclude, windowMs: msg.history ? Infinity : 0 });
  if (reason || (exclude.length && !S.named(c))) {
    await noteImage("skipped");
    return { ok: true, skipped: true };
  }
  // son message d'abord : Mika refuse une image dont le message n'est pas chez elle
  if (rt.queue.some(function (q) { return q.id === msg.id; })) await flush();
  const result = await request(s, "POST", "/api/teams/image", { conv: msg.conv, id: msg.id, image: msg.image,
    position: Number(msg.position) || 0, type: msg.type, data: msg.data });
  if (result.status === 202) {
    await noteImage("sent");
    return { ok: true };
  }
  if (result.status === 401) {
    await mutate(function (st) {
      st.runtime.authFailed = true;
      fail(st.runtime, refusedKey());
    });
  }
  const retry = result.status === 404 || result.status === 429 || result.status === 0 || result.status >= 500;
  if (!retry) await noteImage("failed");
  return { ok: false, retry: retry, error: result.error || answered(result) };
}

/** Montre la conversation d'un brouillon : l'onglet Teams, ouvert sur elle quand c'est possible. */
async function openDraft(id) {
  const state = await load();
  const entry = state.runtime.outbox.items[id];
  const link = entry ? O.deepLink(entry) : "";
  const tabs = await teamsTabs();
  const tab = tabs[0];
  if (!tab) {
    await chrome.tabs.create({ url: link || TEAMS_HOME });
    return;
  }
  let here = "";
  try {
    const answer = await chrome.tabs.sendMessage(tab.id, { kind: "where" });
    here = answer && answer.ok && answer.report ? String(answer.report.conversation || "") : "";
  } catch (_) { /* onglet sans script */ }
  const already = entry && here && here.toLowerCase() === entry.conversation.toLowerCase();
  // déjà ouverte : ne pas recharger Teams pour rien, la réponse se placera dès que l'onglet sera visible
  await chrome.tabs.update(tab.id, link && !already ? { url: link, active: true } : { active: true });
  await chrome.windows.update(tab.windowId, { focused: true });
}

// ── Ce que demande la page de réglages ───────────────────────────────────────

function cleanSettings(input, previous) {
  const s = Object.assign({}, previous);
  if (typeof input.base === "string") {
    const address = S.serverAddress(input.base);
    if (address.error) throw new Error(address.error);
    s.base = address.origin;
  }
  if (typeof input.key === "string" && input.key.trim()) {
    const key = input.key.trim();
    if (!/^mtk_\S{4,300}$/.test(key)) {
      throw new Error(either("une clé Teams commence par mtk_ (dans le chat Web de Mika : Paramètres › Teams)",
        "a Teams key starts with mtk_ (in Mika’s web chat: Settings › Teams)"));
    }
    s.key = key;
  }
  if (input.clearKey) s.key = "";
  if (typeof input.paused === "boolean") s.paused = input.paused;
  if (typeof input.exclude === "string") s.exclude = T.cut(input.exclude, 4000);
  return s;
}

function status(state) {
  const rt = state.runtime;
  const box = rt.outbox;
  const now = Date.now();
  return {
    settings: { base: state.settings.base, paused: state.settings.paused, exclude: state.settings.exclude },
    keySet: Boolean(state.settings.key), queue: rt.queue.length,
    held: heldMessages(rt, S.exclusions(state.settings.exclude), now).length, stats: rt.stats,
    lastError: rt.lastError, lastErrorAt: rt.lastErrorAt, lastOkAt: rt.lastOkAt, lastPollAt: rt.lastPollAt,
    retryAt: rt.retryAt, authFailed: rt.authFailed, armedAt: rt.armedAt,
    conversations: Object.keys(rt.titles).length, selfFound: Boolean(rt.self), selfNameFound: Boolean(rt.selfName),
    outbox: { waiting: O.waiting(box, now), stats: box.stats, log: box.log },
    live: { connected: live.connected, since: live.since, lastPushAt: live.lastPushAt, lastError: live.lastError,
      retryMs: live.retryMs },
    history: rt.history,
    // quand le modèle d'envoi par le worker de Teams a été capté (ADR 0301), par sorte ; 0 : jamais
    sendTemplates: Object.fromEntries(SEND_TEMPLATE_KINDS.map(function (k) {
      const t = rt.sendTemplates && rt.sendTemplates[k];
      return [k, t ? Number(t.at) || 0 : 0];
    })),
  };
}

/**
 * Le modèle d'envoi qu'un onglet a tiré d'un envoi de la page (vérifié par le relais) : gardé par sorte de
 * conversation, le plus récent l'emporte. Rien n'y est jamais écrit d'un message.
 */
async function keepSendTemplate(msg) {
  const t = msg.template;
  if (!t || typeof t !== "object" || !t.command || typeof t.command !== "object"
    || t.command.operationName !== "autoSendMessage") {
    return { ok: false, error: either("modèle d'envoi illisible", "unreadable send template") };
  }
  let size = 0;
  try {
    size = JSON.stringify(t).length;
  } catch (_) {
    size = Infinity;
  }
  if (size > SEND_TEMPLATE_MAX_CHARS) {
    return { ok: false, error: either("modèle d'envoi trop gros", "send template too large") };
  }
  const kind = msg.bilateral === true ? "bilateral" : "group";
  await mutate(function (state) {
    const rt = state.runtime;
    rt.sendTemplates = Object.assign({}, rt.sendTemplates, { [kind]: { command: t.command, open: String(t.open || ""),
      close: String(t.close || ""), breaks: t.breaks === "p" ? "p" : "br", at: Date.now() } });
  });
  return { ok: true };
}

async function testConnection() {
  const state = await load();
  if (!state.settings.key) return { ok: false, text: either("Aucune clé Teams enregistrée.", "No Teams key saved.") };
  const result = await request(state.settings, "GET", "/api/teams/outbox");
  if (result.status === 200) {
    return { ok: true, text: either("Mika répond et accepte la clé.", "Mika answers and accepts the key.") };
  }
  if (result.status === 401) {
    return { ok: false, text: either("Mika répond, mais la clé est refusée.", "Mika answers, but the key is refused.") };
  }
  if (result.status === 403) {
    return { ok: false, text: either("Mika répond, mais refuse : ", "Mika answers, but refuses: ")
      + (result.error || teamsOff()) };
  }
  if (result.status === 404) {
    return { ok: false, text: noPlugin() + "." + (result.error ? " — " + result.error : "") };
  }
  if (result.status === 0) return { ok: false, text: result.error };
  return { ok: false, text: either("Réponse inattendue : ", "Unexpected answer: ") + result.status
    + (result.error ? " — " + result.error : "") };
}

async function diagnose() {
  const tabs = await teamsTabs();
  if (!tabs.length) return { ok: false, error: either("Aucun onglet Teams ouvert.", "No Teams tab open.") };
  for (const tab of tabs) {
    try {
      const answer = await chrome.tabs.sendMessage(tab.id, { kind: "diagnose" });
      if (answer) return Object.assign({ tab: tab.title || "" }, answer);
    } catch (_) { /* onglet ouvert avant l'installation : pas de script */ }
  }
  return { ok: false, error: noScript() };
}

/** Les demandes que peut faire un onglet Teams ; le reste ne vient que des pages de l'extension elle-même. */
const FROM_TABS = new Set(["captured", "pendingDrafts", "claim", "placedResult", "cursors", "historyChunk",
  "historyProgress", "historyDone", "image", "photo", "sendTemplate", "sendTemplates"]);

async function handle(msg) {
  switch (msg && msg.kind) {
    case "captured": {
      await mutate(function (state) { ingest(state, msg); });
      scheduleFlush(FLUSH_SOON_MS);
      liveKick();
      return { ok: true };
    }
    case "cursors": {
      // un onglet Teams s'ouvre : ses curseurs, et la connexion en direct s'il n'y en a pas
      const rt = (await load()).runtime;
      const out = {};
      for (const conv of Object.keys(rt.cursors)) out[conv] = { w: rt.cursors[conv].w, m: rt.cursors[conv].m };
      liveKick();
      return { ok: true, cursors: out };
    }
    case "historyChunk":
      return historyChunk(msg);
    case "historyProgress":
    case "historyDone": {
      await mutate(function (state) {
        if (staleRun(state.runtime, msg.run)) return; // un chargement d'avant
        const h = state.runtime.history;
        h.lastAt = Date.now();
        h.done = Number(msg.done) || 0;
        h.total = Number(msg.total) || 0;
        if (msg.kind === "historyDone") {
          h.state = msg.error || h.error ? "error" : "done";
          if (msg.error) h.error = String(msg.error).slice(0, 200);
          h.finishedAt = Date.now();
        }
      });
      if (msg.kind === "historyDone") scheduleFlush(FLUSH_SOON_MS);
      return { ok: true };
    }
    case "history":
      return startHistory();
    case "image":
      return imageUpload(msg);
    case "photo":
      return photoUpload(msg);
    case "sendTemplate":
      return keepSendTemplate(msg);
    case "sendTemplates":
      return { ok: true, templates: (await load()).runtime.sendTemplates || {} };
    case "pendingDrafts":
      return { items: currentDrafts(await load()) };
    case "claim": {
      // revérifié ici, juste avant que l'onglet n'écrive : pause, clé, exclusion du moment
      const ok = await mutate(function (state) {
        const box = state.runtime.outbox;
        const entry = box.items[msg.id];
        if (!entry || !canWrite(state)) return false;
        return O.claim(box, msg.id, Date.now(), excludedEntry(state, entry));
      });
      return { ok: ok };
    }
    case "placedResult": {
      await mutate(function (state) {
        const box = state.runtime.outbox;
        if (msg.ok === true) O.placed(box, msg.id, Date.now());
        else O.release(box, msg.id);
      });
      // les autres onglets reçoivent la liste à jour, la notification part, Mika apprend que c'est placé
      refreshDrafts().catch(function () { /* rien */ });
      deliverAcks().catch(function () { /* noté dans l'état */ });
      return { ok: true };
    }
    case "status":
      return status(await load());
    case "save": {
      let resumed = false;
      const result = await mutate(function (state) {
        const was = Boolean(state.settings.paused);
        state.settings = cleanSettings(msg.settings || {}, state.settings);
        if (Boolean(state.settings.paused) !== was) {
          state.runtime.pauses = S.notePause(state.runtime.pauses, state.settings.paused, Date.now());
          resumed = was;
        }
        state.runtime.authFailed = false;
        state.runtime.retryAt = 0;
        state.runtime.failures = 0;
        state.runtime.ackRetryAt = 0;
        state.runtime.ackFailures = 0;
        state.runtime.lastError = "";
        return status(state);
      });
      if (resumed) resendTitles().catch(function () { /* rien */ });
      refreshDrafts().catch(function () { /* rien */ });
      // une autre adresse, une autre clé, la pause : la connexion en direct suit (rien ne change pour une exclusion)
      liveEnsure().catch(function () { /* rien */ });
      scheduleFlush(500);
      schedulePoll(800);
      return result;
    }
    case "test":
      return testConnection();
    case "diagnose":
      return diagnose();
    case "flush":
      await mutate(function (state) {
        state.runtime.retryAt = 0;
        state.runtime.failures = 0;
        state.runtime.ackRetryAt = 0;
      });
      await flush();
      await poll();
      return status(await load());
    case "rearm":
      return mutate(function (state) {
        state.runtime.armedAt = Date.now();
        state.runtime.queue = [];
        return status(state);
      });
    case "clearLog":
      return mutate(function (state) {
        state.runtime.outbox.log = [];
        return status(state);
      });
    case "openDraft":
      await openDraft(String(msg.id || ""));
      return { ok: true };
    default:
      return { ok: false, error: "demande inconnue" }; // un code : la page de réglages le compare, et le dit
  }
}

chrome.runtime.onMessage.addListener(function (msg, sender, reply) {
  const ownPage = typeof sender.url === "string" && sender.url.indexOf(chrome.runtime.getURL("")) === 0;
  if (!ownPage && (!msg || !FROM_TABS.has(msg.kind) || !sender.tab)) return false;
  handle(msg).then(reply, function (e) { reply({ ok: false, error: String(e && e.message ? e.message : e) }); });
  return true;
});

chrome.notifications.onClicked.addListener(function (noteId) {
  if (noteId.indexOf(NOTE_PREFIX) !== 0) return;
  openDraft(noteId.slice(NOTE_PREFIX.length)).catch(function () { /* l'onglet a disparu entre-temps */ });
  chrome.notifications.clear(noteId);
});

function tick() {
  liveEnsure().catch(function () { /* rien */ });
  return flush().then(function () { return poll(); }).then(function () { return askPhotos(); })
    .catch(function () { /* noté dans l'état */ });
}

function arm() {
  chrome.alarms.clear("mika-flush"); // l'alarme de la première version
  chrome.alarms.create("mika-tick", { periodInMinutes: 0.5 });
  locked(async function () { await save(await load()); });
}

// le service redémarre (Chrome l'a endormi, ou l'extension a été rechargée) : la connexion en direct reprend
liveEnsure().catch(function () { /* rien */ });

/** Posé par la page de réglages juste avant de recharger l'extension : les onglets Teams suivent. */
const RELOAD_TABS_KEY = "reloadTeamsTabs";
const RELOAD_TABS_FRESH_MS = 60 * 1000;

/**
 * L'extension rechargée depuis sa page de réglages : les onglets Teams gardent sinon les scripts de l'ancienne version,
 * coupés du service, jusqu'à ce qu'on les recharge. Seulement à sa demande, et seulement si elle date de l'instant.
 */
async function reloadTeamsTabs() {
  const got = await chrome.storage.local.get([RELOAD_TABS_KEY]);
  const asked = Number(got[RELOAD_TABS_KEY]) || 0;
  if (!asked) return;
  await chrome.storage.local.remove(RELOAD_TABS_KEY);
  if (Date.now() - asked > RELOAD_TABS_FRESH_MS) return;
  for (const tab of await chrome.tabs.query({ url: TEAMS_TABS })) {
    chrome.tabs.reload(tab.id).catch(function () { /* fermé entre-temps */ });
  }
}

chrome.runtime.onInstalled.addListener(function () {
  arm();
  reloadTeamsTabs().catch(function () { /* les onglets restent à recharger à la main */ });
});
chrome.runtime.onStartup.addListener(arm);
chrome.alarms.onAlarm.addListener(function (alarm) {
  if (alarm.name === "mika-tick") tick();
});
