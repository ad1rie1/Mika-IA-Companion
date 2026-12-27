import { describe, expect, it } from "vitest";
import { EMPTY_APPROVALS, resultMessageFor, withApprovals, withConnection } from "../../ui/approvals";
import { approvalsMarkup, cardKinds } from "../chat/markup";

/** La carte de ce que Mika voudrait faire dans une page de son navigateur (ADR 0402). */
const NOW = Date.UTC(2026, 11, 27, 13, 0);
const TEXT = "boutique.test — Nous écrire\n1. Écrire « Adrien <b> » dans « Nom »\n2. Cliquer sur « Suivant »";

function painted(raw: Record<string, unknown>): string {
  const items = [{ id: 7, title: "Mika voudrait remplir et cliquer sur boutique.test", text: TEXT, digest: "ab12", blocked: "", expires_at: NOW + 300_000, ...raw }];
  const state = withApprovals(withConnection(EMPTY_APPROVALS, "connected"), items);
  return approvalsMarkup(state, NOW, { note: null, auto: false, open: new Set(), kinds: cardKinds(items) });
}

describe("sa carte", () => {
  it("montre d'emblée ce qu'elle remplirait et où elle cliquerait, échappé", () => {
    const html = painted({ capability: "browser.act", choices: ["trente"] });
    expect(html).toContain("1. Écrire « Adrien &lt;b&gt; » dans « Nom »");
    expect(html).not.toContain("<details");
    expect(html).toContain('data-ap="refuse" data-id="7"');
    expect(html).toContain('data-ap="trente" data-id="7"');
    expect(html).toContain('data-ap="accept" data-id="7"');
  });

  it("un geste qui engage n'offre jamais 30 min, même si la trame le proposait", () => {
    const html = painted({ capability: "browser.sensitive", choices: ["trente"] });
    expect(html).not.toContain('data-ap="trente"');
    expect(html).toContain("ce geste passe toujours par ta carte");
  });

  it("empêchée, elle dit pourquoi et ne s'accepte pas", () => {
    const html = painted({ capability: "browser.act", blocked: "Débranché." });
    expect(html).toContain("Débranché.");
    expect(html).toMatch(/data-ap="accept" data-id="7" disabled/);
  });

  it("30 min accordées se disent pour ce site, pas pour une machine", () => {
    const at = new Date(2026, 11, 27, 14, 20).getTime();
    expect(resultMessageFor("approved", "trente", at, "browser.act")).toContain("30 min sur ce site, jusqu'à 14:50");
    expect(resultMessageFor("approved", "trente", at, "bastion.run")).toContain("sur cette machine");
  });
});
