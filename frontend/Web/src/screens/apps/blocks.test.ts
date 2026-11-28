import { describe, expect, it } from "vitest";
import type { AppAction } from "../../api/apps";
import { block, KNOWN_BLOCKS, renderPage, unknownBlock } from "./blocks";
import type { KitCtx } from "./kit";

const NOW = new Date(2026, 10, 28, 10, 24).getTime();
const IMG = "/api/moi/apps/potager/image?u=https%3A%2F%2Fpicsum.photos%2Fseed%2Ftomate%2F600%2F400&s=abc_DEF-12";

const ACTIONS: Record<string, AppAction> = {
  arroser: { key: "arroser", label: "Arroser", icon: "drop", fields: [] },
  noter: { key: "noter", label: "Noter", fields: [{ key: "texte", type: "textarea", label: "Note", required: true }] },
  oublier: { key: "oublier", label: "Oublier", danger: true, confirm: "Tout oublier ?", fields: [] },
  cocher: { key: "cocher", label: "Cocher", fields: [{ key: "id", type: "int", label: "Id", required: true }, { key: "on", type: "bool", label: "Fait" }] },
};

function ctx(over: Partial<KitCtx> = {}): KitCtx {
  return { app: "potager", screen: "accueil", params: {}, actions: ACTIONS, canAct: true, compact: false, now: NOW, ...over };
}

/** Un exemple de chaque bloc, tel que le décodeur du serveur le rend (seuls les champs qu'il déclare). */
const EXAMPLES: Record<string, Record<string, unknown>> = {
  hero: { type: "hero", title: "Le potager", text: "Ce qui pousse.", icon: "leaf", stats: [{ value: 12, label: "plants" }], progress: { value: 3, max: 4, label: "arrosés" },
    actions: [{ label: "Arroser", action: "arroser", style: "primary" }] },
  section: { type: "section", title: "Au jardin", count: 3, items: [{ type: "text", text: "Dedans." }], actions: [{ label: "Noter", action: "noter", form: true }] },
  grid: { type: "grid", columns: 2, items: [{ type: "divider" }, { type: "divider", label: "ou" }] },
  split: { type: "split", main: [{ type: "text", text: "Main" }], side: [{ type: "text", text: "Côté" }] },
  tabs: { type: "tabs", items: [{ key: "a", label: "A", items: [{ type: "text", text: "Un" }] }, { key: "b", label: "B", items: [] }] },
  card: { type: "card", title: "Tomate", subtitle: "Cœur de bœuf", image: IMG, badge: { text: "mûre", tone: "ok" }, href: { screen: "plant", params: { id: 7 } } },
  divider: { type: "divider", label: "Plus tard" },
  text: { type: "text", text: "**Gras** et *italique*, `code`, [un lien](https://exemple.org/a?b=1)\n- un\n- deux" },
  note: { type: "note", tone: "warn", title: "Gel", text: "Rentre les pots." },
  stats: { type: "stats", items: [{ label: "Récolte", value: 1234.5, unit: "g", delta: { text: "+12 %", dir: "up" }, spark: [1, 3, 2, 5] }] },
  facts: { type: "facts", items: [{ label: "Semé", value: { kind: "when", at: NOW - 3 * 3600_000 } }, { label: "Arrosé", value: true }] },
  list: { type: "list", items: [{ title: "Basilic", subtitle: "en pot", lead: { emoji: "🌿" }, badges: [{ text: "aromate" }], check: { action: "cocher", args: { id: 1 }, on: true } }] },
  table: { type: "table", columns: [{ key: "n", label: "Plant" }, { key: "q", label: "Quantité", align: "num" }], rows: [{ cells: ["Tomate", 4] }] },
  timeline: { type: "timeline", items: [{ at: NOW - 60_000 * 5, title: "Arrosé", text: "Tout le carré." }] },
  tags: { type: "tags", items: [{ text: "Tout", on: true, href: { screen: "accueil" } }, { text: "Ajouter", icon: "plus", action: "arroser" }] },
  empty: { type: "empty", title: "Rien à récolter", icon: "basket", action: { label: "Noter", action: "noter" } },
  chart: { type: "chart", kind: "line", x: ["L", "M", "M"], series: [{ label: "Pluie", values: [1, 4, 2] }, { label: "Soleil", values: [3, 2, 5], dash: true }], unit: "mm" },
  progress: { type: "progress", value: 2, max: 5, label: "Semis", style: "steps" },
  calendar: { type: "calendar", month: "2026-11", today: "2026-11-28", days: { "2026-11-03": { level: 2, label: "8" } } },
  image: { type: "image", src: IMG, alt: "Une tomate", caption: "Ce matin" },
  gallery: { type: "gallery", items: [{ src: IMG, title: "Tomate" }] },
  buttons: { type: "buttons", items: [{ label: "Arroser", action: "arroser" }, { label: "Le site", href: { url: "https://exemple.org/" } }] },
  form: { type: "form", action: "noter", layout: "inline" },
};

describe("le kit des apps : chaque bloc se dessine", () => {
  it("le client a un exemple de chaque bloc qu'il sait montrer", () => {
    expect(Object.keys(EXAMPLES).sort()).toEqual([...KNOWN_BLOCKS].sort());
  });

  for (const [type, b] of Object.entries(EXAMPLES)) {
    it(`« ${type} » rend du HTML, sans l'encadré d'un bloc inconnu`, () => {
      const html = block(b as never, ctx());
      expect(html.length).toBeGreaterThan(10);
      expect(html).not.toContain("ne sait pas encore le montrer");
    });
  }

  it("un bloc inconnu (un serveur plus récent) montre l'encadré « mets-la à jour », jamais une page cassée", () => {
    const html = renderPage({ ui: 1, blocks: [{ type: "hologramme" }, { type: "text", text: "Après" }] }, ctx());
    expect(html).toContain(unknownBlock("hologramme"));
    expect(html).toContain("Après");
  });

  it("un bloc posé dans une grille garde sa largeur, bornée", () => {
    expect(block({ type: "divider", span: 9 }, ctx())).toContain("--span:4");
  });
});

describe("le kit des apps : rien de l'app n'est posé en HTML brut", () => {
  it("un texte est échappé partout, et le Markdown réduit seul fait des balises", () => {
    const evil = '<img src=x onerror="alert(1)">';
    for (const b of [
      { type: "hero", title: evil },
      { type: "list", items: [{ title: evil, subtitle: evil, badges: [{ text: evil }] }] },
      { type: "table", columns: [{ key: "a", label: evil }], rows: [{ cells: [evil, { kind: "badge", text: evil }] }] },
      { type: "text", text: `**${evil}**` },
      { type: "note", text: evil, title: evil },
    ]) {
      const html = block(b, ctx());
      expect(html).not.toContain("<img");
      expect(html).toContain("&lt;img");
    }
    const md = block(EXAMPLES.text as never, ctx());
    expect(md).toContain("<b>Gras</b>");
    expect(md).toContain("<i>italique</i>");
    expect(md).toContain("<code>code</code>");
    expect(md).toContain('<a href="https://exemple.org/a?b=1" target="_blank" rel="noreferrer noopener">un lien</a>');
    expect(md).toContain("<ul><li>un</li><li>deux</li></ul>");
  });

  it("un lien du dehors n'est ouvert que s'il est http(s), à part et sans référent", () => {
    const ok = block({ type: "buttons", items: [{ label: "Va", href: { url: "https://exemple.org/" } }] }, ctx());
    expect(ok).toContain('href="https://exemple.org/" target="_blank" rel="noreferrer noopener"');
    const bad = block({ type: "buttons", items: [{ label: "Va", href: { url: "javascript:alert(1)" } }] }, ctx());
    expect(bad).not.toContain("javascript:");
    expect(bad).not.toContain("<a");
  });

  it("une image ne vient que de ce serveur : une adresse d'ailleurs laisse un fond neutre", () => {
    // l'adresse de ce serveur, vue du client (`apiUrl` : le moteur, pas Vite)
    expect(block(EXAMPLES.image as never, ctx())).toMatch(new RegExp(`url\\('[^']*${IMG.replace(/[?]/g, "\\?").replace(/&/g, "&amp;")}'\\)`));
    for (const src of ["https://exemple.org/x.png", "/api/moi/apps/x/image?u=a');background:red;('", "javascript:alert(1)"]) {
      const html = block({ type: "image", src }, ctx());
      expect(html).not.toContain("url(");
    }
  });

  it("une sorte de lien que ce client ne connaît pas ne mène nulle part (pas à l'écran ouvert)", () => {
    const html = block({ type: "buttons", items: [{ label: "Ailleurs", href: { carte: "Lille" } }] }, ctx());
    expect(html).not.toContain("<a");
    expect(html).toContain("Ailleurs");
  });

  it("un lien vers un écran de l'app est une route du client ; vers le chat, il ne fait que préremplir", () => {
    const card = block(EXAMPLES.card as never, ctx());
    expect(card).toContain('href="#apps/potager/plant/id%3D7"');
    const chat = block({ type: "buttons", items: [{ label: "Lui demander", href: { chat: "Que planter ?" } }] }, ctx());
    expect(chat).toContain('data-k-chat="Que planter ?"');
  });
});

describe("le kit des apps : qui ne peut que lire n'a aucun geste", () => {
  const reading = ctx({ canAct: false, actions: {} });

  it("ni boutons d'action, ni formulaire, ni puce qui agit ; les liens restent", () => {
    expect(block(EXAMPLES.buttons as never, reading)).not.toContain("data-k-act");
    expect(block(EXAMPLES.buttons as never, reading)).toContain("exemple.org");
    expect(block(EXAMPLES.form as never, reading)).toBe("");
    expect(block(EXAMPLES.tags as never, reading)).not.toContain("data-k-act");
    expect(block(EXAMPLES.hero as never, reading)).not.toContain("data-k-act");
  });

  it("une case à cocher se voit, éteinte", () => {
    const html = block(EXAMPLES.list as never, reading);
    expect(html).toMatch(/<input type="checkbox" checked disabled data-k-check="cocher"/);
  });

  it("une action que l'écran ne déclare pas n'est pas offerte", () => {
    expect(block({ type: "buttons", items: [{ label: "Raser", action: "raser" }] }, ctx())).toBe("");
  });
});

describe("le kit des apps : quand la place manque, le client s'arrange", () => {
  const phone = ctx({ compact: true });

  it("une table de plus de quatre colonnes devient une fiche par ligne", () => {
    const wide = { type: "table", columns: ["a", "b", "c", "d", "e"].map((k) => ({ key: k, label: k.toUpperCase() })), rows: [{ cells: ["Un", 2, { kind: "badge", text: "ok" }, "x", "y"] }] };
    expect(block(wide, phone)).toContain("k-fiches");
    expect(block(wide, ctx())).toContain("<table");
  });

  it("deux gestes d'une ligne passent sous ⋯", () => {
    const row = { type: "list", items: [{ title: "Tomate", actions: [{ label: "Arroser", action: "arroser" }, { label: "Noter", action: "noter" }] }] };
    expect(block(row, phone)).toContain("data-k-menu");
    expect(block(row, ctx())).not.toContain("data-k-menu");
  });
});

describe("le kit des apps : les chiffres", () => {
  it("un instant est en millisecondes et se dit relatif", () => {
    expect(block(EXAMPLES.facts as never, ctx())).toContain("il y a 3 h");
    expect(block(EXAMPLES.timeline as never, ctx())).toContain("il y a 5 min");
  });

  it("une liste paginée a ses pages, des routes du même écran qui gardent ses paramètres", () => {
    const paged = { type: "list", items: [{ title: "a" }], pagination: { page: 2, total: 45, per_page: 20 } };
    const html = block(paged, ctx({ params: { tri: "nom" } }));
    expect(html).toContain("21–40 sur 45");
    expect(html).toContain('href="#apps/potager/accueil/tri%3Dnom%26page%3D3"');
    expect(html).toContain('href="#apps/potager/accueil/tri%3Dnom%26page%3D1"');
  });

  it("un calendrier pose ses jours sous leur jour de la semaine", () => {
    const html = block(EXAMPLES.calendar as never, ctx());
    expect(html).toContain("Novembre 2026");
    expect(html.match(/class="vide"/g)?.length).toBe(6); // le 1er novembre 2026 est un dimanche
    expect(html).toContain("k-day n2");
    expect(html).toContain("k-day auj");
  });
});
