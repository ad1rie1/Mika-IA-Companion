"use strict";
// La langue de l'extension (ADR 0381) : celle de Mika, celle du navigateur avant sa première réponse. Chaque texte du
// code est dans les deux langues (`either`), chaque texte fixe de la fenêtre aussi ; la fenêtre, rendue en anglais, ne
// dit plus un mot de français. Comment le service, le relais et la page apprennent la langue : leurs propres tests.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const read = (file) => fs.readFileSync(path.join(ROOT, file), "utf8");
const manifest = JSON.parse(read("manifest.json"));
const FILES = ["background.js", "options.js", "content/relay.js", "page/capture.js",
  ...fs.readdirSync(path.join(ROOT, "lib")).map((f) => "lib/" + f)];

/** Ce qui a l'allure du français : un accent, une apostrophe élidée, un petit mot. */
const FRENCH = new RegExp("[àâçéèêëîïôùûÀÉÊ«»]|\\b[dlnscjm]'[a-zà-ÿ]|(?:^|[\\s(])(?:le|la|les|un|une|des|du|de|et|ou|pas|est|"
  + "dans|par|pour|avec|sans|depuis|clé|aucun|aucune|oui|non|jamais|envoi|erreur|onglet|demande|modèle|zone|page Teams|"
  + "image illisible|photo illisible)(?=$|[\\s.,;:)])", "i");

/** Des codes, jamais montrés tels quels : pourquoi un message est écarté, la voie d'un envoi, une demande inconnue. */
const CODES = new Set(["vide", "ancien", "avant l'activation", "exclue", "en pause", "système", "sans conversation",
  "identifiant illisible", "file pleine", "refusé par Mika", "trop gros", "erreur de Mika", "déjà vu", "zone de saisie",
  "demande inconnue"]);

/** La marque d'une pièce jointe dans le texte d'un message : toujours en français dans la page, traduite par le service
 * au moment de partir (`textOf`, `background.js` dit pourquoi). */
const MARK = "[pièce jointe";

/**
 * Les chaînes d'un fichier : `{text, line, call, arg}` — l'appel le plus proche qui les contient, et à quelle place.
 * Un découpage, pas une analyse : les commentaires et les expressions régulières sont passés.
 */
function strings(source) {
  const out = [];
  const calls = [];
  let word = ""; // le dernier nom lu, et le dernier signe : de quoi reconnaître un appel et une expression régulière
  let last = "";
  let line = 1;
  for (let i = 0; i < source.length; i++) {
    const c = source[i];
    if (c === "\n") line++;
    if (/\s/.test(c)) continue;
    if (c === "/" && source[i + 1] === "/") {
      while (i + 1 < source.length && source[i + 1] !== "\n") i++;
      continue;
    }
    if (c === "/" && source[i + 1] === "*") {
      const end = source.indexOf("*/", i + 2);
      line += source.slice(i, end).split("\n").length - 1;
      i = end + 1;
      continue;
    }
    if (c === "/" && (/[(,=:[!&|?{};+]/.test(last) || word === "return")) {
      let set = false;
      for (i++; source[i] !== "/" || set; i++) {
        if (source[i] === "\\") i++;
        else if (source[i] === "[") set = true;
        else if (source[i] === "]") set = false;
      }
      last = "/";
      word = "";
      continue;
    }
    if (c === "\"" || c === "'" || c === "`") {
      let text = "";
      for (i++; source[i] !== c; i++) {
        if (source[i] === "\\") i++;
        if (source[i] === "\n") line++;
        text += source[i];
      }
      const inside = calls.filter((x) => x.name === "either" || x.name === "console.warn").at(-1);
      out.push({ text, line, call: inside ? inside.name : "", arg: inside ? inside.arg : 0 });
      last = c;
      word = "";
      continue;
    }
    if (/[\w$.]/.test(c)) {
      const name = /^[\w$.]+/.exec(source.slice(i))[0];
      i += name.length - 1;
      word = name;
      last = name.at(-1);
      continue;
    }
    if (c === "(" || c === "[" || c === "{") calls.push({ name: c === "(" ? word : "", arg: 0 });
    else if (c === ")" || c === "]" || c === "}") calls.pop();
    else if (c === "," && calls.length) calls.at(-1).arg++;
    last = c;
    word = "";
  }
  return out;
}

test("la langue du navigateur d'abord, puis celle de Mika ; une langue inconnue se lit en français", () => {
  const load = (navigator) => {
    const ctx = { navigator };
    ctx.globalThis = ctx;
    vm.createContext(ctx);
    vm.runInContext(read("lib/language.js"), ctx);
    return ctx.MikaTeamsLanguage;
  };
  assert.equal(load({ language: "fr-CA" }).get(), "fr");
  assert.equal(load({ language: "de-DE" }).get(), "en");
  assert.equal(load(undefined).get(), "fr");
  const L = load({ language: "en-US" });
  assert.deepEqual([L.either("oui", "yes"), L.locale()], ["yes", "en-GB"]);
  L.set("fr");
  assert.deepEqual([L.either("oui", "yes"), L.locale()], ["oui", "fr-FR"]);
  assert.deepEqual(["en", " EN ", "es", "", null].map(L.known), ["en", "en", "fr", "fr", "fr"]);
});

test("chaque texte du code est écrit dans les deux langues", () => {
  const alone = [];
  const second = [];
  for (const file of FILES) {
    for (const s of strings(read(file))) {
      if (CODES.has(s.text) || s.text === MARK || s.call === "console.warn") continue;
      if (!/[a-zà-ÿ]{2}/i.test(s.text) || !FRENCH.test(s.text)) continue; // un signe seul n'est pas un texte
      if (s.call !== "either") alone.push(`${file}:${s.line} ${s.text}`);
      else if (s.arg !== 0) second.push(`${file}:${s.line} ${s.text}`);
    }
  }
  assert.deepEqual(alone, [], "un texte français hors d'either");
  assert.deepEqual(second, [], "du français à la place de l'anglais");
});

test("la garde voit un texte français seul, et pas un commentaire ni une expression régulière", () => {
  const found = strings("// le clé\nconst a = /l'\"été/; f(either(\"la clé\", \"the key\"), \"la clé\"); /* le */ g('x');");
  assert.deepEqual(found.map((s) => [s.text, s.call, s.arg]),
    [["la clé", "either", 0], ["the key", "either", 1], ["la clé", "", 0], ["x", "", 0]]);
});

test("la description affichée par Chrome existe dans les deux langues", () => {
  assert.equal(manifest.description, "__MSG_description__");
  const of = (code) => JSON.parse(read(`_locales/${code}/messages.json`));
  assert.deepEqual(Object.keys(of("fr")), Object.keys(of("en")));
  assert.ok(of("fr").description.message.length <= 132 && of("en").description.message.length <= 132);
  assert.ok(of(manifest.default_locale));
});

/** Les textes fixes de la fenêtre : `{lang, text}`, dans l'ordre, la langue de l'élément qui les porte. */
function fixed(html) {
  const body = html.slice(html.indexOf("<main>"), html.indexOf("</main>"));
  const open = [];
  const out = [];
  for (const [, close, tag, rest, text] of body.matchAll(/<(\/?)([a-z0-9]+)([^>]*)>|([^<]+)/g)) {
    if (text !== undefined) {
      if (text.trim()) out.push({ lang: open.map((x) => x.lang).filter(Boolean).at(-1) || "", text: text.trim() });
    } else if (close) open.splice(open.map((x) => x.tag).lastIndexOf(tag));
    else if (tag !== "input") open.push({ tag, lang: (/\blang="(\w+)"/.exec(rest) || [])[1] || "" });
  }
  return out;
}

test("chaque texte fixe de la fenêtre est là dans les deux langues, l'anglais juste après le français", () => {
  const html = read("options.html");
  const texts = fixed(html);
  assert.deepEqual(texts.filter((t) => !t.lang).map((t) => t.text), ["Mika · Teams", "…"]);
  const marks = [...html.matchAll(/<(\w+)[^>]*\blang="(fr|en)"/g)].filter((m) => m[1] !== "html");
  assert.ok(marks.length >= 40);
  marks.forEach((m, i) => assert.equal(m[2], i % 2 ? "en" : "fr", m[0]));
  for (const t of texts.filter((x) => x.lang === "en")) assert.doesNotMatch(t.text, FRENCH);
  assert.match(read("options.css"), /:root\[lang="en"\] \[lang="fr"\] \{ display: none; \}/);
});

/** La fenêtre telle quelle, sur une fausse page : ce que chaque élément montre (`shown`), et de quoi la cliquer. */
function popup({ kept, replies }) {
  const elements = {};
  const shown = new Set();
  const changed = [];
  const element = () => {
    const el = { listeners: {}, hidden: false, value: "", className: "", disabled: false, checked: false,
      addEventListener: (type, fn) => { el.listeners[type] = fn; }, append() {}, replaceChildren() {} };
    for (const name of ["textContent", "placeholder", "title"]) {
      Object.defineProperty(el, name, { get: () => el["_" + name] || "",
        set: (v) => { el["_" + name] = v; shown.add(v); } });
    }
    return el;
  };
  const root = { lang: "fr" };
  const ctx = {
    document: { documentElement: root, getElementById: (id) => (elements[id] = elements[id] || element()),
      createElement: element, createTextNode: () => element() },
    chrome: {
      storage: { local: { get: async () => (kept ? { language: kept } : {}), set: async () => {} },
        onChanged: { addListener: (fn) => changed.push(fn) } },
      runtime: { sendMessage: async (msg) => replies[msg.kind], getManifest: () => ({ version: "0.9.0" }),
        getURL: (p) => p, reload() {} },
      permissions: { request: async () => false },
    },
    fetch: async () => ({ json: async () => ({ version: "0.9.1" }) }), setInterval: () => 0, URL, Date, navigator: { language: "fr" },
  };
  ctx.globalThis = ctx;
  vm.createContext(ctx);
  for (const file of ["lib/language.js", "lib/text.js", "lib/signals.js", "options.js"]) vm.runInContext(read(file), ctx);
  return { root, elements, shown, click: (id) => elements[id].listeners.click(),
    learn: (code) => changed.forEach((fn) => fn({ language: { newValue: code } })) };
}

const NOW = Date.now();
const STATUS = {
  settings: { base: "https://mika.example.org", paused: false, exclude: "" }, keySet: true, queue: 3, held: 1,
  stats: { received: 9, delivered: 5, own: 2, posts: 1, bySource: { worker: 4, network: 3, idb: 2 },
    dropped: Object.fromEntries([...CODES].filter((c) => !["vide", "déjà vu", "zone de saisie", "demande inconnue"].includes(c))
      .map((c) => [c, 1])),
    images: { sent: 1, skipped: 1, failed: 1 }, photos: { sent: 1, skipped: 1, failed: 1 } },
  lastError: "", lastOkAt: NOW, lastPollAt: 0, retryAt: NOW + 60000, armedAt: NOW, conversations: 4, selfFound: true,
  selfNameFound: false, authFailed: false,
  outbox: { waiting: [{ id: "a", mode: "send", title: "", expires_at: NOW }, { id: "b", mode: "draft", title: "Bob" }],
    stats: { placed: 1, sent: 1, failed: 1, uncertain: 1 },
    log: ["placed", "sent", "failed", "uncertain", "dropped"].map((result) => ({ at: NOW, result, title: "", reason: "x" })) },
  live: { connected: true, since: NOW, lastPushAt: NOW }, sendTemplates: { bilateral: NOW, group: NOW },
  history: { state: "running", lastAt: 1, sent: 4, accepted: 2, known: 1, twins: 1, dropped: 1 },
};
const REPORT = { ok: true, tab: "Teams", relayed: { messages: 1, batches: 1, accepted: 1, lost: 1, lastErrorAt: NOW,
  lastError: "Extension context invalidated" },
report: { startedAt: NOW, selfFound: true, network: { responses: 1, frames: 1, messages: 1, errors: 0 },
  worker: { hooked: false, received: 1, kept: 1, messages: 1, errors: 0, commands: 1, templates: 1, templateRefused: 1,
    templateIssue: "x", templateShape: "a.b:s" },
  idb: { available: true, syncs: 1, lastSyncMs: 3, conversations: 1, read: 1, messages: 1, errors: 0 },
  images: { downloaded: 1, sent: 1, skipped: 1, failed: 1 },
  photos: { asked: 1, downloaded: 1, sent: 1, skipped: 1, failed: 1, noAvatarSeen: 2 },
  history: { running: true, done: 1, total: 2, messages: 3, error: "x" }, conversationTitles: 4, profiles: 2, sent: 5,
  compose: { editorFound: true, workerTemplates: { bilateral: NOW }, placed: 1, workerRefused: 1 } } };
const settle = () => new Promise((done) => setImmediate(done));

test("la fenêtre, quand Mika parle anglais, ne montre plus un mot de français", async () => {
  const p = popup({ kept: "en", replies: { status: STATUS, flush: STATUS, diagnose: REPORT, history: { ok: false, error: "demande inconnue" },
    test: { ok: true, text: "x" }, save: { error: "x" } } });
  await settle();
  p.shown.clear(); // la page était en français le temps de lire la langue retenue
  p.learn("en");
  assert.equal(p.root.lang, "en");
  await p.click("save");
  await p.click("history");
  await p.click("diagnose");
  // un état après l'autre : ce qui change d'une fois à l'autre
  for (const more of [{}, { keySet: false }, { authFailed: true }, { lastError: "x", lastErrorAt: NOW }, { selfFound: false },
    { live: { connected: false, lastError: "" }, sendTemplates: {}, history: { ...STATUS.history, state: "done", finishedAt: NOW } },
    { live: null, history: { ...STATUS.history, state: "error", error: "x" } },
    { history: { ...STATUS.history, lastAt: NOW, done: 1, total: 2 } },
    { settings: { ...STATUS.settings, paused: true }, stats: { ...STATUS.stats, dropped: {} } }]) {
    Object.assign(STATUS, more);
    await p.click("flush");
  }
  assert.ok(p.shown.size > 50, "la fenêtre a bien tout dit : " + p.shown.size);
  assert.deepEqual([...p.shown].filter((text) => FRENCH.test(text)), []);
});

test("la fenêtre parle français quand Mika n'a encore rien dit et que le navigateur est en français", async () => {
  const p = popup({ replies: { status: STATUS } });
  await settle();
  assert.equal(p.root.lang, "fr");
  assert.match(p.elements.exclude.placeholder, /Médecin/);
});
