/*
 * Remplir et cliquer, dans un vrai Chrome jetable, sur des sites factices de cette machine (`chrome-fixture.js`). Sauté
 * sans Chrome ni openssl.
 *
 * - décrire dit ce que chaque geste toucherait, et ne touche à rien ;
 * - les gestes accordés se font dans l'ordre, comme une personne les ferait : la page les entend, le clic vient en
 *   dernier, une fois son bouton allumé, et ce qu'il ouvre est à elle ;
 * - une page changée depuis, une demande abandonnée, un onglet que la personne tient : rien ne part ;
 * - un mot de passe ou une carte ne se remplissent pas ; un site pas permis, un contrôle, une connexion l'arrêtent.
 */
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const F = require("./chrome-fixture.js");

const SHOP = "https://boutique.test";
const PAGES = {
  "boutique.test/contact": `<!doctype html><html lang="fr"><title>Nous écrire</title><main><form id="f"><h2>Ton message</h2>
      <label>Nom <input name="nom" value="Léa"></label>
      <label>Le <input name="jour" type="date"></label>
      <label>Sujet <select name="sujet"><option value="">Choisir…</option><option value="r">Retour d'un article</option>
        <option value="l">Livraison</option></select></label>
      <label>Message <textarea name="message" maxlength="200"></textarea></label>
      <label><input type="checkbox" name="copie"> M'en envoyer une copie</label>
      <label>Code <input type="password" name="code"></label>
      <button id="ok" disabled>Envoyer</button> <button type="button" disabled>Fermé</button></form>
      <a href="/note" target="_blank" id="plus">Lire la note</a> <button type="button" onclick="window.open('/note')">Ouvrir à côté</button></main>
    <script>
      window.heard = [];
      for (const type of ["input", "change", "keydown", "click", "submit"]) f.addEventListener(type, (e) => heard.push(type + ":" + (e.target.name || e.target.id)));
      f.message.addEventListener("input", () => { ok.disabled = !f.message.value; });
      f.addEventListener("submit", (e) => { e.preventDefault(); sessionStorage.sent = JSON.stringify(Object.fromEntries(new FormData(f)));
        location.href = "/merci"; });
    </script></html>`,
  "boutique.test/merci": "<!doctype html><title>Merci</title><main><h1>Message envoyé</h1></main>",
  "boutique.test/note": "<!doctype html><title>La note</title><main><p>Une note ouverte à côté.</p></main>",
  "boutique.test/chat": `<!doctype html><title>Discussion</title><main><div id="box" contenteditable="true" title="Écrire un message">brouillon</div>
      <form role="search" action="/note"><input name="q" placeholder="Chercher"></form><p id="said"></p><ul role="listbox"><li role="option" tabindex="0">Général</li></ul></main>
    <script>box.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); said.textContent = "Parti : " + box.innerText; box.innerText = ""; } });</script>`,
  "boutique.test/payer": `<!doctype html><title>Paiement</title><main><form><h2>Règlement</h2><label>Carte <input autocomplete="cc-number"></label>
      <button type="button">Continuer</button></form></main>`,
  "boutique.test/login": `<!doctype html><title>Connexion</title><form><input name="user"><input type="password"><button>Se connecter</button></form>`,
};

let ready = Boolean(F.CHROME);
try {
  execFileSync("openssl", ["version"], { stdio: "ignore" });
} catch (_) {
  ready = false;
}

test("remplir et cliquer", { skip: !ready && "ni Chrome ni openssl", timeout: 120000 }, async (t) => {
  const dir = F.scratch();
  const web = await F.sites(dir, PAGES);
  const her = await F.mika(() => 0, { all: false, hosts: ["boutique.test"] });
  const browser = await F.chrome(dir, web.port, ["boutique.test"], ["--disable-popup-blocking"]);
  t.after(async () => {
    await browser.stop();
    web.server.close();
    her.server.close();
    her.server.closeAllConnections();
    fs.rmSync(dir, { recursive: true, force: true });
  });
  await browser.popup(`(document.getElementById("base").value = "${her.origin}",
    document.getElementById("key").value = "mkn_cle", document.getElementById("save").click())`);
  await F.until(() => her.got.find((m) => m.type === "state"), "la connexion");

  const ref = (page, words) => {
    const found = new RegExp("\\[(\\d+)[^\\w\\s]+ ?" + words).exec(page.text);
    assert.ok(found, words + " dans : " + page.text);
    return Number(found[1]);
  };
  const open = async (path) => (await her.ask("open", { url: SHOP + path })).page;
  const inPage = async (url, code) => browser.run(await browser.page(url), code);
  const describe = (page, steps) => her.ask("describe", { tab: page.tab, steps: steps });
  const act = (page, plan) => her.ask("act", { tab: page.tab, token: plan.token, steps: plan.steps });

  let page = null, steps = [], plan = null;
  await t.test("décrire dit ce que chaque geste toucherait, et ne touche à rien", async () => {
    page = await open("/contact");
    steps = [{ ref: ref(page, "Nom"), do: "fill", value: "Adrien" }, { ref: ref(page, "Le "), do: "fill", value: "2026-12-30" },
      { ref: ref(page, "Sujet"), do: "choose", value: "retour" }, { ref: ref(page, "Message"), do: "fill", value: "Bonjour,\nla taille ne va pas." },
      { ref: ref(page, "M'en envoyer"), do: "check" }, { ref: ref(page, "Envoyer"), do: "click" }];
    const got = await describe(page, steps);
    assert.equal(got.ok, true, JSON.stringify(got));
    plan = got.plan;
    assert.equal(plan.title, "Nous écrire");
    assert.equal(plan.language, "fr");
    assert.equal(plan.pays, false);
    assert.deepEqual(plan.steps.map((s) => [s.kind, s.label, s.now, s.value]), [["field", "Nom", "Léa", "Adrien"],
      ["field", "Le", "", "2026-12-30"], ["select", "Sujet", "Choisir…", "Retour d'un article"],
      ["field", "Message", "", "Bonjour,\nla taille ne va pas."], ["checkbox", "M'en envoyer une copie", "", ""], ["button", "Envoyer", "", ""]]);
    assert.match(plan.steps[5].near, /Ton message/);
    assert.deepEqual(await inPage(SHOP + "/contact", "[heard.length, f.nom.value]"), [0, "Léa"]);
  });

  await t.test("ce qui ne peut pas se faire se dit, et nomme le geste", async () => {
    const why = async (step) => {
      const got = await describe(page, [steps[0], step]);
      return [got.ok, got.why, got.step];
    };
    assert.deepEqual(await why({ ref: ref(page, "Code"), do: "fill", value: "1234" }), [false, "secret", 2]);
    assert.deepEqual(await why({ ref: ref(page, "Sujet"), do: "choose", value: "Remboursement" }), [false, "value", 2]);
    assert.deepEqual(await why({ ref: ref(page, "Le "), do: "fill", value: "demain" }), [false, "value", 2]);
    assert.deepEqual(await why({ ref: ref(page, "Message"), do: "fill", value: "x".repeat(201) }), [false, "value", 2]);
    assert.deepEqual(await why({ ref: ref(page, "Nom"), do: "click" }), [false, "unfit", 2]);
    assert.deepEqual(await why({ ref: 9999, do: "click" }), [false, "ref", 2]);
    assert.deepEqual((await describe(page, [{ ref: ref(page, "Fermé"), do: "click" }])).why, "off");
  });

  await t.test("une page changée depuis, une demande abandonnée : rien ne part", async () => {
    assert.equal((await act(page, { ...plan, token: "autre" })).why, "changed");
    await inPage(SHOP + "/contact", "document.querySelector('#ok').textContent = 'Payer'");
    const got = await act(page, plan);
    assert.deepEqual([got.ok, got.why, got.step], [false, "changed", 6]);
    await inPage(SHOP + "/contact", "document.querySelector('#ok').textContent = 'Envoyer'");
    const late = act(page, plan);
    her.say({ type: "drop", id: Math.max(...her.ids()) });
    assert.equal((await late).ok, false);
    await inPage(SHOP + "/contact", "location.hash = 'plus'");
    assert.equal((await act(page, plan)).why, "changed");
    assert.deepEqual(await inPage(SHOP + "/contact#plus", "[heard.length, f.nom.value]"), [0, "Léa"]);
    await inPage(SHOP + "/contact#plus", "history.replaceState(null, '', '/contact')");
  });

  await t.test("les gestes accordés se font, le clic en dernier, une fois son bouton allumé", async () => {
    const got = await act(page, plan);
    assert.deepEqual([got.ok, got.tab], [true, page.tab], JSON.stringify(got));
    const after = (await her.ask("read", { tab: page.tab })).page;
    assert.equal(after.url, SHOP + "/merci");
    assert.deepEqual(JSON.parse(await inPage(SHOP + "/merci", "sessionStorage.sent")),
      { nom: "Adrien", jour: "2026-12-30", sujet: "r", message: "Bonjour,\nla taille ne va pas.", copie: "on", code: "" });
    assert.match(await browser.popup("document.getElementById('log').textContent"), /rempli ou cliqué : Nous écrire/);
  });

  await t.test("remplir sans cliquer laisse la page là, et elle l'a entendu", async () => {
    page = await open("/contact");
    const got = await describe(page, [{ ref: ref(page, "Nom"), do: "fill", value: "Adrien" }]);
    assert.equal((await act(page, got.plan)).ok, true);
    assert.deepEqual(await inPage(SHOP + "/contact", "[...heard, f.nom.value]"), ["keydown:nom", "input:nom", "change:nom", "Adrien"]);
  });

  await t.test("ce qu'un clic ouvre à côté est à elle ; un lien qui voudrait un onglet neuf s'ouvre dans le sien", async () => {
    let got = await describe(page, [{ ref: ref(page, "Ouvrir à côté"), do: "click" }]);
    let done = await act(page, got.plan);
    assert.equal(done.ok, true, JSON.stringify(done));
    assert.notEqual(done.tab, page.tab);
    assert.match((await her.ask("read", { tab: done.tab })).page.text, /ouverte à côté/);
    got = await describe(page, [{ ref: ref(page, "Lire la note"), do: "click" }]);
    assert.equal(got.plan.steps[0].to, "boutique.test/note");
    done = await act(page, got.plan);
    assert.deepEqual([done.ok, done.tab], [true, page.tab]);
    assert.match((await her.ask("read", { tab: page.tab })).page.text, /ouverte à côté/);
  });

  await t.test("« Entrée » envoie un message, ou lance une recherche", async () => {
    page = await open("/chat");
    const box = ref(page, "Écrire un message");
    let got = await describe(page, [{ ref: box, do: "fill", value: "J'arrive" }, { ref: box, do: "enter" }]);
    assert.deepEqual([got.plan.steps[1].long, got.plan.steps[1].search], [true, false]);
    assert.equal((await act(page, got.plan)).ok, true);
    page = (await her.ask("read", { tab: page.tab })).page;
    assert.match(page.text, /Parti : J'arrive/);
    const find = ref(page, "Chercher");
    got = await describe(page, [{ ref: find, do: "enter" }]);
    assert.deepEqual([got.plan.steps[0].long, got.plan.steps[0].search, got.plan.steps[0].pick], [false, true, false]);
    got = await describe(page, [{ ref: ref(page, "Général"), do: "click" }]);
    assert.deepEqual([got.plan.tab, got.plan.steps[0].pick], [page.tab, true]);
  });

  await t.test("une page de paiement se dit ; une connexion l'arrête ; ce qu'elle ne peut pas voir non plus", async () => {
    page = await open("/payer");
    assert.equal((await describe(page, [{ ref: ref(page, "Continuer"), do: "click" }])).plan.pays, true);
    assert.equal((await describe(page, [{ ref: ref(page, "Carte"), do: "fill", value: "4970" }])).why, "secret");
    page = await open("/login");
    const got = await describe(page, [{ ref: ref(page, "Se connecter"), do: "click" }]);
    assert.deepEqual([got.ok, got.plan, got.page.wall], [true, undefined, "login"]);
    her.say({ type: "sites", all: false, hosts: [] });
    assert.equal((await describe(page, [{ ref: 1, do: "click" }])).why, "site");
    her.say({ type: "sites", all: false, hosts: ["boutique.test"] });
  });

  await t.test("un onglet que la personne tient ne se touche pas", async () => {
    page = await open("/contact");
    const got = await describe(page, [{ ref: ref(page, "Nom"), do: "fill", value: "Adrien" }]);
    assert.equal((await her.ask("hold", { tab: page.tab })).ok, true);
    assert.equal((await act(page, got.plan)).why, "held");
    await her.ask("release", {});
    assert.equal((await act(page, got.plan)).ok, true);
  });
});
