/*
 * La main de la personne sur un onglet, dans un vrai Chrome jetable (ADR 0402) : ce que Mika lui montre à distance, et ce
 * qu'elle y fait. Sauté sans Chrome ni openssl.
 *
 * - l'onglet qui arrête Mika se montre sans passer devant ; un clic, un mot, un cadre d'un autre site (là où vivent les
 *   contrôles) répondent ; la page qui change se suit ;
 * - une fenêtre qui s'ouvre de là (une connexion) prend la main, et la rend en se fermant ;
 * - un geste d'avant ne tombe pas dans un autre onglet ; les images s'arrêtent quand personne ne les voit ;
 * - rendue, coupée, l'onglet fermé : Chrome le lâche, et ce qui l'arrêtait est revu.
 */
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const F = require("./chrome-fixture.js");

const SHOP = "https://boutique.test";
const PLACED = "position:absolute;width:200px;height:40px;";
const PAGES = {
  "boutique.test/login": `<!doctype html><title>Connexion</title><body style="margin:0">
    <form onsubmit="event.preventDefault(); location.href='/moi'"><input name="user" style="${PLACED}left:20px;top:20px">
      <input type="password" style="${PLACED}left:20px;top:80px"><button style="${PLACED}left:20px;top:140px">Entrer</button></form>
    <iframe src="https://ailleurs.test/case" style="position:absolute;left:300px;top:20px;width:260px;height:120px;border:0"></iframe>
    <button style="${PLACED}left:20px;top:200px" onclick="open('https://ailleurs.test/compte', 'c', 'width=500,height=400')">Par un compte</button>
    <script>document.title = "Connexion"; let n = 0; setInterval(() => { document.body.style.background = (n += 1) % 2 ? "#eee" : "#fff"; }, 200);</script>`,
  "boutique.test/moi": "<!doctype html><title>Bienvenue</title><main><h1>Mon compte</h1><p>Connectée.</p></main>",
  "ailleurs.test/case": `<!doctype html><body style="margin:0"><button style="${PLACED}left:20px;top:20px"
    onclick="this.textContent = event.isTrusted ? 'passé' : 'faux'">Je ne suis pas un robot</button>`,
  "ailleurs.test/compte": `<!doctype html><title>Ton compte</title><button style="${PLACED}left:20px;top:20px" onclick="window.close()">Oui, c'est moi</button>`,
};

let ready = Boolean(F.CHROME);
try {
  execFileSync("openssl", ["version"], { stdio: "ignore" });
} catch (_) {
  ready = false;
}

test("la main sur un onglet, dans un vrai Chrome", { skip: !ready && "ni Chrome ni openssl", timeout: 120000 }, async (t) => {
  const dir = F.scratch();
  const web = await F.sites(dir, PAGES);
  const her = await F.mika(() => 0, { all: false, hosts: ["boutique.test"] });
  const browser = await F.chrome(dir, web.port, ["boutique.test", "ailleurs.test"]);
  t.after(async () => {
    await browser.stop();
    web.server.close();
    her.server.close();
    her.server.closeAllConnections();
    fs.rmSync(dir, { recursive: true, force: true });
  });
  const service = (code) => browser.popup("(async () => (" + code + "))()");
  const inPage = (tab, code) => service(`(await chrome.scripting.executeScript({ target: { tabId: ${tab}, allFrames: true },
    func: () => (${code}) })).map((r) => r.result)`);
  const last = (type) => her.got.filter((m) => m.type === type).pop();
  const tabOf = (picture) => picture.readUInt32BE(0);
  const hand = (tab, ...events) => her.say({ type: "hand", tab: tab, events: events });
  const click = (tab, x, y) => hand(tab, { t: "move", x: x, y: y, b: 0 }, { t: "down", x: x, y: y, b: 1, n: 1 },
    { t: "up", x: x, y: y, b: 1, n: 1 });
  /** L'écran de la personne voit tout de suite ce qui arrive. */
  let watching = true;
  const eyes = setInterval(() => {
    const picture = her.pictures[her.pictures.length - 1];
    if (watching && picture) her.say({ type: "seen", seq: picture.readUInt32BE(8) });
  }, 40);
  t.after(() => clearInterval(eyes));
  const attached = () => service("(await chrome.debugger.getTargets()).filter((x) => x.attached && x.url.startsWith('https:')).map((x) => x.tabId)");

  await browser.popup(`(document.getElementById("base").value = "${her.origin}",
    document.getElementById("key").value = "mkn_cle", document.getElementById("save").click())`);
  await F.until(() => last("state"), "la connexion");
  let tab = 0;

  await t.test("l'onglet qui l'arrête se montre, sans passer devant", async () => {
    assert.equal((await her.ask("hold", { tab: 0 })).why, "tab"); // rien à montrer encore
    const got = await her.ask("open", { url: SHOP + "/login" });
    assert.equal(got.page.wall, "login");
    tab = got.page.tab;
    assert.equal((await her.ask("hold", { tab: 0 })).ok, true);
    const said = last("holding");
    assert.deepEqual([said.tab, said.url, said.title, said.tabs.length], [tab, SHOP + "/login", "Connexion", 1]);
    const picture = await F.until(() => her.pictures[2], "des images");
    assert.equal(tabOf(picture), tab);
    assert.deepEqual([...picture.subarray(12, 14)], [0xff, 0xd8]);
    assert.ok(picture.readUInt16BE(4) > 300 && picture.readUInt16BE(6) > 200);
    assert.equal(await service(`(await chrome.tabs.get(${tab})).active`), false);
  });

  await t.test("un clic et des mots y arrivent, jusque dans le cadre d'un autre site", async () => {
    click(tab, 60, 40);
    hand(tab, { t: "key", down: true, key: "l", code: "KeyL", vk: 76, text: "l" }, { t: "key", key: "l", code: "KeyL", vk: 76 },
      { t: "text", text: "éa" });
    await F.until(async () => (await inPage(tab, "document.querySelector('input') && document.querySelector('input').value"))
      .includes("léa"), "le nom tapé");
    click(tab, 360, 60);
    await F.until(async () => (await inPage(tab, "document.querySelector('button').textContent")).includes("passé"), "la case");
  });

  await t.test("un geste d'avant ne tombe pas dans un autre onglet", async () => {
    hand(tab + 1, { t: "text", text: "secret" });
    await F.pause(200);
    assert.ok(!(await inPage(tab, "[...document.querySelectorAll('input')].map((i) => i.value).join()")).join().includes("secret"));
  });

  await t.test("une fenêtre de connexion prend la main, et la rend en se fermant", async () => {
    click(tab, 60, 220);
    const other = await F.until(() => { const h = last("holding"); return h.tab !== tab && h.title === "Ton compte" && h; }, "la fenêtre");
    await F.until(() => tabOf(her.pictures[her.pictures.length - 1]) === other.tab, "son image");
    click(other.tab, 60, 40);
    await F.until(() => last("holding").tab === tab, "le retour");
    assert.deepEqual(await attached(), [tab]);
  });

  await t.test("personne ne regarde : Chrome attend avant d'en envoyer d'autres", async () => {
    watching = false;
    await F.pause(300);
    const before = her.pictures.length;
    await F.pause(1500); // la page change toutes les 200 ms
    assert.ok(her.pictures.length - before <= 3, String(her.pictures.length - before));
    watching = true;
    await F.until(() => her.pictures.length > before + 4, "la suite");
  });

  await t.test("connectée, la page qui change se suit ; la main rendue, Mika apprend que c'est passé", async () => {
    click(tab, 60, 160);
    await F.until(() => last("holding").title === "Bienvenue", "la page suivante");
    const since = her.got.findIndex((m) => m.type === "holding" && m.title === "Bienvenue");
    await F.until(() => her.got.slice(since).some((m) => m.type === "picture"), "l'image de cette page immobile");
    her.say({ type: "go", how: "back" });
    await F.until(() => last("holding").url === SHOP + "/login", "la page d'avant");
    her.say({ type: "go", how: "reload" });
    await F.until(async () => { // le temps que la page se recharge, un clic peut se perdre
      click(tab, 60, 160);
      await F.pause(200);
      return last("holding").title === "Bienvenue";
    }, "de nouveau");
    assert.equal((await her.ask("release")).ok, true);
    assert.deepEqual(await attached(), []);
    assert.deepEqual([last("wall").tab, last("wall").wall], [tab, ""]);
  });

  await t.test("coupée ou l'onglet fermé, Chrome le lâche et c'est dit", async () => {
    assert.equal((await her.ask("hold", { tab: tab })).ok, true);
    await browser.popup("document.getElementById('paused').click()");
    await F.until(() => last("state").paused, "la pause");
    assert.deepEqual(await attached(), []);
    assert.equal((await her.ask("hold", { tab: tab })).why, "paused");
    await browser.popup("document.getElementById('paused').click()");
    await F.until(async () => (await her.ask("hold", { tab: tab })).ok, "la reprise");
    await service(`await chrome.tabs.remove(${tab})`);
    await F.until(() => last("dropped"), "la perte");
    assert.equal(last("dropped").why, "closed");
    assert.equal((await her.ask("hold", { tab: tab })).why, "tab");
  });
});
