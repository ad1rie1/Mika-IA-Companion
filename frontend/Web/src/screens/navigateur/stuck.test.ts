import { describe, expect, it } from "vitest";
import type { BrowserState, Stuck } from "../../api/browser";
import { stuckMarkup } from "./stuck";

const NOW = 1_800_000_000_000;
const stuck = (more: Partial<Stuck>): Stuck => ({ key: "tab:12", kind: "captcha", host: "www.boutique.fr", tab: 12, title: "Une étape", since: NOW - 120_000, ...more });
const cards = (...items: Stuck[]) => stuckMarkup({ stuck: items } as BrowserState, NOW);

describe("ce qui arrête Mika dans ton navigateur (ADR 0402)", () => {
  it("rien : aucune carte", () => {
    expect(stuckMarkup(null, NOW)).toBe("");
    expect(cards()).toBe("");
  });

  it("un contrôle ou une connexion : on prend la main sur l'onglet", () => {
    for (const [kind, words] of [["captcha", "arrêtée par un contrôle sur boutique.fr"], ["login", "te connectes à boutique.fr"]] as const) {
      const html = cards(stuck({ kind }));
      expect(html).toContain(words);
      expect(html).toContain('data-act="browser-hand" data-tab="12"');
      expect(html).not.toContain("browser-allow");
    }
  });

  it("un site pas permis : on l'autorise ; on n'y prend la main que si une page y a mené", () => {
    const never = cards(stuck({ key: "site:banque.fr", kind: "site", host: "banque.fr", tab: 0, title: "" }));
    expect(never).toContain('data-act="browser-allow" data-host="banque.fr"');
    expect(never).not.toContain("browser-hand");
    const led = cards(stuck({ key: "site:connexion.fr", kind: "site", host: "connexion.fr", tab: 12, title: "" }));
    expect(led).toContain("browser-hand");
    expect(led).toContain("browser-allow");
  });

  it("le titre d'une page n'entre pas en HTML", () => {
    expect(cards(stuck({ title: "<img src=x>", key: '"><i>' }))).not.toMatch(/<img|<i>/);
  });
});
