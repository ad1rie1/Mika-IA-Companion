/*
 * De quoi essayer l'extension dans un vrai Chrome, sans rien toucher de celui de la machine ni sortir sur Internet : un
 * profil jetable, des sites factices servis ici en https (`*.test` mène à cette machine), et une fausse Mika au bout
 * d'une WebSocket. Le pilotage passe par un tube (`--remote-debugging-pipe`), le seul par lequel Chrome accepte encore
 * de charger une extension.
 */
"use strict";

const { execFileSync, spawn } = require("node:child_process");
const crypto = require("node:crypto");
const fs = require("node:fs");
const http = require("node:http");
const https = require("node:https");
const os = require("node:os");
const path = require("node:path");

const ROOT = path.resolve(__dirname, "..");
const CHROME = [process.env.CHROME, "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"]
  .find((p) => p && fs.existsSync(p)) || "";
const pause = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });

async function until(ready, what, limit = 30000) {
  const end = Date.now() + limit;
  for (;;) {
    const got = await ready();
    if (got) return got;
    if (Date.now() > end) throw new Error("pas venu à temps : " + what);
    await pause(50);
  }
}

/** Les sites factices, en https : `pages["boutique.test/chemin"]` → du HTML, ou `{ to }` pour une redirection. */
async function sites(dir, pages) {
  const key = path.join(dir, "cle.pem"), cert = path.join(dir, "cert.pem");
  execFileSync("openssl", ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=test",
    "-keyout", key, "-out", cert], { stdio: "ignore" });
  const asked = [];
  const server = https.createServer({ key: fs.readFileSync(key), cert: fs.readFileSync(cert) }, (req, res) => {
    const at = req.headers.host.split(":")[0] + req.url;
    asked.push(at);
    const page = pages[at];
    if (page && page.to) res.writeHead(302, { location: page.to }).end();
    else if (page) res.writeHead(200, { "content-type": "text/html; charset=utf-8" }).end(page);
    else res.writeHead(404, { "content-type": "text/html" }).end("rien");
  });
  await new Promise((resolve) => { server.listen(0, "127.0.0.1", resolve); });
  return { server: server, port: server.address().port, asked: asked };
}

/** Une fausse Mika : une WebSocket qui note ce qu'elle reçoit (`got`, et les images de `pictures`), dit où l'extension peut
 * aller (`allowed`), et `ask(action, args)` qui attend la réponse. */
async function mika(accepts, allowed) {
  const got = [], pictures = [];
  const waiting = new Map();
  let socket = null, last = 0;
  const server = http.createServer((req, res) => res.writeHead(404).end());
  const send = (to, op, data) => {
    const head = data.length < 126 ? Buffer.from([0x80 | op, data.length])
      : Buffer.from([0x80 | op, 126, data.length >> 8, data.length & 255]);
    to.write(Buffer.concat([head, data]));
  };
  server.on("upgrade", (req, to) => {
    const accept = crypto.createHash("sha1").update(req.headers["sec-websocket-key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
      .digest("base64");
    to.write("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + accept
      + "\r\n\r\n");
    let held = Buffer.alloc(0);
    to.on("error", () => { /* coupée */ });
    to.on("data", (chunk) => {
      held = Buffer.concat([held, chunk]);
      for (;;) {
        if (held.length < 2) return;
        let size = held[1] & 127, at = 2;
        if (size === 126) { size = held.readUInt16BE(2); at = 4; }
        else if (size === 127) { size = Number(held.readBigUInt64BE(2)); at = 10; }
        if (held.length < at + 4 + size) return;
        const mask = held.subarray(at, at + 4);
        const data = Buffer.from(held.subarray(at + 4, at + 4 + size).map((b, i) => b ^ mask[i % 4]));
        const op = held[0] & 15;
        held = held.subarray(at + 4 + size);
        if (op === 2) {
          pictures.push(data);
          got.push({ type: "picture", tab: data.readUInt32BE(0) });
        }
        if (op !== 1) continue;
        const said = JSON.parse(data.toString("utf8"));
        got.push(said);
        if (said.type === "hello") {
          const code = accepts(said);
          if (code) { send(to, 8, Buffer.from([code >> 8, code & 255])); to.end(); continue; }
          socket = to;
          send(to, 1, Buffer.from(JSON.stringify({ type: "welcome", name: "Mika", language: "fr", sites: allowed })));
        } else if (said.type === "done" && waiting.has(said.id)) {
          waiting.get(said.id)(said);
          waiting.delete(said.id);
        }
      }
    });
  });
  await new Promise((resolve) => { server.listen(0, "127.0.0.1", resolve); });
  return {
    server: server, got: got, pictures: pictures, say: (frame) => send(socket, 1, Buffer.from(JSON.stringify(frame))), origin: "http://127.0.0.1:" + server.address().port,
    ids: () => Array.from(waiting.keys()),
    ask: (action, args) => new Promise((resolve) => {
      last += 1;
      waiting.set(last, resolve);
      send(socket, 1, Buffer.from(JSON.stringify({ type: "do", id: last, action: action, args: args || {} })));
    }),
  };
}

/** Un Chrome jetable, sans écran, avec l'extension chargée ; `granted` : les seuls sites que Chrome lui laisse (la
 * personne peut restreindre une extension dans les réglages de Chrome) ; `flags` : d'autres options de Chrome. */
async function chrome(dir, port, granted, flags) {
  const copy = path.join(dir, "extension");
  fs.cpSync(ROOT, copy, { recursive: true, filter: (from) => !/(^|\/)(tests|node_modules)$/.test(from) });
  const manifest = JSON.parse(fs.readFileSync(path.join(copy, "manifest.json"), "utf8"));
  manifest.host_permissions = granted.map((h) => "https://*." + h + "/*");
  fs.writeFileSync(path.join(copy, "manifest.json"), JSON.stringify(manifest));
  const child = spawn(CHROME, ["--headless=new", "--no-first-run", "--no-default-browser-check", "--disable-gpu",
    "--user-data-dir=" + path.join(dir, "profil"), "--remote-debugging-pipe", "--enable-unsafe-extension-debugging",
    "--ignore-certificate-errors", "--host-resolver-rules=MAP *.test:443 127.0.0.1:" + port + ", MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
    "--disable-background-networking", "--disable-component-update", "--disable-sync", ...(flags || []), "about:blank"],
  { stdio: ["ignore", "ignore", "ignore", "pipe", "pipe"] });
  const waiting = new Map();
  let last = 0, held = "";
  child.stdio[4].on("data", (chunk) => {
    held += chunk;
    let end;
    while ((end = held.indexOf("\0")) >= 0) {
      const said = JSON.parse(held.slice(0, end));
      held = held.slice(end + 1);
      const then = waiting.get(said.id);
      if (!then) continue;
      waiting.delete(said.id);
      if (said.error) then[1](new Error(said.error.message));
      else then[0](said.result);
    }
  });
  const cdp = (method, params, sessionId) => new Promise((resolve, reject) => {
    last += 1;
    waiting.set(last, [resolve, reject]);
    child.stdio[3].write(JSON.stringify({ id: last, method: method, params: params || {}, ...(sessionId ? { sessionId: sessionId } : {}) }) + "\0");
  });
  const { id } = await cdp("Extensions.loadUnpacked", { path: copy });

  /** Évaluer dans une cible (une page, le service) : la valeur rendue. */
  async function run(targetId, code) {
    const { sessionId } = await cdp("Target.attachToTarget", { targetId: targetId, flatten: true });
    const got = await cdp("Runtime.evaluate", { expression: code, awaitPromise: true, returnByValue: true }, sessionId);
    await cdp("Target.detachFromTarget", { sessionId: sessionId });
    if (got.exceptionDetails) throw new Error(got.exceptionDetails.exception.description || got.exceptionDetails.text);
    return got.result.value;
  }
  const targets = async () => (await cdp("Target.getTargets")).targetInfos;
  const { targetId: popup } = await cdp("Target.createTarget", { url: "chrome-extension://" + id + "/popup.html" });
  // la page blanche d'avant est déjà « complete » : c'est l'adresse de la fenêtre qu'on attend, ses boutons branchés
  await until(() => run(popup, "location.pathname === '/popup.html' && document.readyState === 'complete'"),
    "la fenêtre de l'extension");
  return {
    id: id, cdp: cdp, run: run, targets: targets, popupId: popup,
    popup: (code) => run(popup, code),
    /** La page ouverte à cette adresse, pour y agir comme la personne. */
    page: async (url) => (await until(async () => (await targets()).find((t) => t.type === "page" && t.url === url), url)).targetId,
    async stop() {
      const gone = new Promise((resolve) => { child.once("exit", resolve); });
      await cdp("Browser.close").catch(() => { /* déjà parti */ });
      const timer = setTimeout(() => child.kill("SIGKILL"), 5000);
      await gone;
      clearTimeout(timer);
    },
  };
}

function scratch() {
  return fs.mkdtempSync(path.join(os.tmpdir(), "mika-navigateur-"));
}

module.exports = { CHROME: CHROME, chrome: chrome, mika: mika, scratch: scratch, sites: sites, until: until, pause: pause };
