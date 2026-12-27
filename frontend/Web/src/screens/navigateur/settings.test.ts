import { describe, expect, it } from "vitest";
import { BROWSER_EXTENSION_URL, type BrowserState } from "../../api/browser";
import { browserView } from "./settings";

const NOW = 1_800_000_000_000;
const BARE: BrowserState = { plugged: true, owner: true, key: null, browser: null, sites: { all: false, hosts: [] }, stuck: [], extension: { version: "0.1.0" } };
const PLUGGED: BrowserState = {
  ...BARE,
  key: { hint: "mkn_abcd", created_at: NOW - 86_400_000 },
  browser: { version: "0.1.0", browser: "Google Chrome 143", paused: false, since: NOW - 60_000 },
  sites: { all: false, hosts: ["boutique.fr"] },
};
const view = (more: Partial<BrowserState> = {}, from = PLUGGED) => browserView({ ...from, ...more }, NOW);

describe("Paramètres › Navigateur : où en est son Chrome, sa clé, l'extension (ADR 0402)", () => {
  it("sans clé, elle dit par quoi commencer et n'offre pas de la retirer", () => {
    const html = view({}, BARE);
    expect(html).toContain("à brancher");
    expect(html).toContain('data-act="browser-key"');
    expect(html).not.toContain('data-act="browser-revoke"');
    expect(html).toContain("Aucun encore : elle ne peut rien ouvrir.");
  });

  it("branché, il se montre ; la clé, elle, seulement par son début", () => {
    const html = view();
    expect(html).toContain("Google Chrome 143");
    expect(html).toContain("mkn_abcd••••");
    expect(html).toContain('data-act="browser-revoke"');
  });

  it("coupée dans l'extension, ou Chrome fermé : ça se dit", () => {
    expect(view({ browser: { ...PLUGGED.browser!, paused: true } })).toContain("coupée dans l'extension");
    expect(view({ browser: null })).toContain("débranché");
  });

  it("ses sites se règlent même débranché : une liste, ou tous — et ce que « tous » comprend se dit", () => {
    const some = view({ browser: null });
    expect(some).toMatch(/data-all=""\s+aria-pressed="true"/);
    expect(some).toContain('data-act="browser-site-remove" data-host="boutique.fr"');
    expect(some).toContain("data-site-new");
    const all = view({ sites: { all: true, hosts: ["boutique.fr"] } });
    expect(all).toMatch(/data-all="1"\s+aria-pressed="true"/);
    expect(all).toContain("Ta banque, tes mails");
    expect(all).not.toContain("data-site-new");
  });

  it("ce qui arrête Mika se lit en haut", () => {
    expect(view()).not.toContain("bw-stuck");
    expect(view({ stuck: [{ key: "tab:12", kind: "captcha", host: "boutique.fr", tab: 12, title: "Une étape", since: NOW }] })).toContain('data-act="browser-hand" data-tab="12"');
  });

  it("ce que dit l'extension n'entre pas en HTML", () => {
    const html = view({ browser: { ...PLUGGED.browser!, browser: "<img src=x>", version: "<b>" }, sites: { all: false, hosts: ["<i>x</i>"] } });
    expect(html).not.toMatch(/<img|<b>&|<i>x/);
    expect(html).toContain("&lt;img");
  });

  it("l'extension se télécharge quand le serveur l'a, et une plus ancienne se voit", () => {
    expect(view()).toContain(`href="${BROWSER_EXTENSION_URL}"`);
    expect(view()).toContain('download="mika-navigateur-0.1.0.zip"');
    expect(view()).not.toContain("la tienne est la");
    expect(view({ extension: { version: "0.2.0" } })).toContain("la tienne est la 0.1.0");
    expect(view({ extension: null })).toContain("demande-la à ton opérateur");
  });

  it("qui n'en est pas propriétaire apprend que Mika ne s'en sert pas encore avec elle", () => {
    expect(view()).not.toContain("Un opérateur peut te l'ouvrir");
    expect(view({ owner: false })).toContain("Un opérateur peut te l'ouvrir");
    expect(view({ plugged: false })).toContain("n'est pas branché sur ce serveur");
  });
});
