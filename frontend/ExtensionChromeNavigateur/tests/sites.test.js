/* Les règles sans navigateur : quel site couvre une adresse, l'adresse du serveur, une image et un geste. */
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const H = require("../lib/hand.js");
const S = require("../lib/sites.js");

test("un site couvre ses sous-domaines, jamais un nom qui lui ressemble", () => {
  const mine = S.rules({ all: false, hosts: ["exemple.fr"] });
  for (const ok of ["exemple.fr", "www.exemple.fr", "a.b.exemple.fr"]) assert.ok(S.covers(mine, ok), ok);
  for (const no of ["", "monexemple.fr", "exemple.fr.pirate.test", "exemple.com", "fr"]) assert.ok(!S.covers(mine, no), no);
  assert.ok(S.covers(S.rules({ all: true }), "exemple.com") && !S.covers(S.rules({ all: true }), ""));
});

test("des sites qui ne se lisent pas n'ouvrent rien", () => {
  for (const raw of [undefined, null, {}, { all: "oui" }, { all: 1, hosts: "exemple.fr" }]) assert.deepEqual(S.rules(raw), S.NOWHERE);
  assert.deepEqual(S.rules({ hosts: ["Exemple.fr", "a b", "", 4, null, "x.fr/y"] }).hosts, ["exemple.fr", "x.fr"]);
});

test("seule une adresse https ordinaire a un site", () => {
  assert.equal(S.hostOf("https://WWW.Exemple.fr/a?b#c"), "www.exemple.fr");
  assert.equal(S.hostOf("https://bücher.exemple"), "xn--bcher-kva.exemple");
  for (const no of ["http://exemple.fr", "https://exemple.fr:8443/", "https://moi:mdp@exemple.fr/", "https://192.168.1.1/",
    "https://localhost/", "https://[::1]/", "file:///etc/passwd", "chrome://settings", "javascript:alert(1)", "", undefined]) {
    assert.equal(S.hostOf(no), "", String(no));
  }
});

test("une image part avec l'onglet, la taille de la page et son numéro", () => {
  const got = Buffer.from(H.pack(70000, 9, 1280.4, 719.6, Buffer.from([0xff, 0xd8, 1, 200]).toString("base64")));
  assert.deepEqual([got.readUInt32BE(0), got.readUInt16BE(4), got.readUInt16BE(6), got.readUInt32BE(8)], [70000, 1280, 720, 9]);
  assert.deepEqual([...got.subarray(H.HEADER)], [0xff, 0xd8, 1, 200]);
});

test("un geste se rejoue tel quel, et rien d'autre ne part à Chrome", () => {
  const at = { x: 10, y: 20, m: 8 };
  assert.deepEqual(H.command({ t: "down", ...at, b: 3, n: 2 }), ["Input.dispatchMouseEvent",
    { x: 10, y: 20, modifiers: 8, type: "mousePressed", button: "right", buttons: 2, clickCount: 2 }]);
  assert.equal(H.command({ t: "up", ...at, b: 1 })[1].buttons, 0);
  assert.deepEqual([0, 1].map((b) => H.command({ t: "move", ...at, b: b })[1].button), ["none", "left"]);
  assert.equal(H.command({ t: "wheel", ...at, dy: 120 })[1].deltaY, 120);
  assert.deepEqual(["a", ""].map((text) => H.command({ t: "key", down: true, key: "a", vk: 65, text: text })[1].type),
    ["keyDown", "rawKeyDown"]);
  assert.equal(H.command({ t: "key", key: "a" })[1].type, "keyUp");
  assert.deepEqual(H.command({ t: "text", text: "é" }), ["Input.insertText", { text: "é" }]);
  for (const other of [{ t: "eval", text: "x" }, { t: "Page.navigate" }, {}]) assert.equal(H.command(other), null);
});

test("le serveur se joint en https, ou en http sur le réseau local", () => {
  assert.equal(S.server(" https://mika.exemple.fr/admin ").origin, "https://mika.exemple.fr");
  for (const near of ["http://127.0.0.1:8001", "http://localhost:8001", "http://192.168.1.22", "http://[::1]:8001"]) {
    assert.equal(S.server(near).origin, near);
  }
  for (const no of ["http://mika.exemple.fr", "http://8.8.8.8", "ftp://a.fr", "mika"]) assert.ok(S.server(no).error, no);
  assert.equal(S.socket("https://mika.exemple.fr"), "wss://mika.exemple.fr/api/navigateur");
});

test("les deux langues ont les mêmes textes fixes, et le manifeste ne demande que le nécessaire", () => {
  const root = path.resolve(__dirname, "..");
  const html = fs.readFileSync(path.join(root, "popup.html"), "utf8").replace(/^<html lang="fr">$/m, "");
  assert.equal((html.match(/lang="fr"/g) || []).length, (html.match(/lang="en"/g) || []).length);
  const manifest = JSON.parse(fs.readFileSync(path.join(root, "manifest.json"), "utf8"));
  assert.deepEqual(manifest.permissions, ["alarms", "debugger", "notifications", "scripting", "storage", "tabGroups", "webNavigation"]);
  assert.deepEqual(manifest.host_permissions, ["https://*/*"]);
  assert.equal(manifest.incognito, "not_allowed");
});
