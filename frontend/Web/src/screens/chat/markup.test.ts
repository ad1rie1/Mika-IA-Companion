import { describe, expect, it } from "vitest";
import type { StoredMessage } from "../../ui/chatSync";
import { splitBubbles } from "../../ui/bubbles";
import { EMPTY_APPROVALS, withApprovals, withConnection } from "../../ui/approvals";
import { toolFrame, withToolFrame, type WorkCard } from "../../ui/toolActivity";
import { messageNotes } from "../../ui/messageNotes";
import { miniCard, pendingMini } from "../../map/cards";
import { slotKey } from "../../map/minis";
import { mapNotes } from "../../map/notes";
import {
  accordToggle,
  approvalsMarkup,
  cardKinds,
  composerMarkup,
  composerPlaceholder,
  elsewhere,
  inlineHtml,
  bubbleFiles,
  herFiles,
  messageKey,
  threadMarkup,
  typedText,
  userMessage,
  userPieces,
  workCard,
  type ThreadView,
} from "./markup";

const NOW = new Date(2026, 10, 4, 14, 20).getTime();
const at = (d: number, h: number, m: number) => new Date(2026, 10, d, h, m).getTime();

function view(messages: StoredMessage[], extra: Partial<ThreadView> = {}): ThreadView {
  return {
    messages,
    cards: [],
    operator: false,
    pro: false,
    shown: (_m, total) => total,
    split: splitBubbles,
    typing: false,
    openWork: new Set(),
    verdictErrors: new Map(),
    older: "none",
    now: NOW,
    api: "http://localhost:8001",
    ...extra,
  };
}

describe("les petites formes", () => {
  it("inlineHtml échappe tout, ne pose que le gras, le code et les blocs", () => {
    expect(inlineHtml('<img src=x onerror="alert(1)"> **oui** `a<b`')).toBe(
      '&lt;img src=x onerror=&quot;alert(1)&quot;&gt; <strong>oui</strong> <code>a&lt;b</code>',
    );
    expect(inlineHtml("ligne 1\nligne 2")).toBe("ligne 1<br>ligne 2");
    expect(inlineHtml("avant\n```js\nlet a = '<x>';\n```\naprès")).toBe(
      'avant<pre class="chat-code"><code>let a = &#39;&lt;x&gt;&#39;;</code></pre>après',
    );
  });

  it("typedText : le texte tapé, sans les noms de ses pièces ; pas de pièce annoncée, rien à retirer", () => {
    const photo = [{ name: "photo.jpg", kind: "image" }, { name: "devis-2026.pdf", kind: "file" }];
    expect(typedText({ text: "regarde ça [photo.jpg, devis-2026.pdf]", attachments: photo })).toBe("regarde ça");
    expect(typedText({ text: "[tableau.jpg]", attachments: [{ name: "tableau.jpg", kind: "image" }] })).toBe("");
    expect(typedText({ text: "ça [a.png]", matchText: "ça", attachments: [{ name: "b.png", kind: "image" }] })).toBe("ça");
    expect(typedText({ text: "je finis par [notes.txt]" })).toBe("je finis par [notes.txt]");
    expect(typedText({ text: "[note.txt] bonjour", attachments: [{ name: "note.txt", kind: "file" }] })).toBe("[note.txt] bonjour");
  });

  it("une bulle : ses pièces viennent d'attachments, jamais du texte qui finit par des crochets", () => {
    const shown = { api: "http://m", operator: false, found: undefined };
    const phantom: StoredMessage = { text: "voir [notes.txt]", sender: "user", ts: NOW };
    const html = userMessage(phantom, false, shown);
    expect(html).not.toContain("msg-file");
    expect(html).toContain("voir [notes.txt]");
    const real = userMessage({ text: "voir [notes.txt]", sender: "user", ts: NOW, attachments: [{ name: "notes.txt", kind: "file" }] }, false, shown);
    expect(real).toContain("msg-file");
    expect(real).toContain(">voir<");
  });

  it("le haut du fil : le bouton « Messages plus anciens », seulement s'il y en a", () => {
    const conversation: StoredMessage[] = [{ text: "salut", sender: "user", ts: NOW, id: 1, status: "sent" }];
    expect(threadMarkup(view(conversation))).not.toContain("data-older");
    const more = threadMarkup(view(conversation, { older: "more" }));
    expect(more).toContain("data-older");
    expect(more).toContain("Messages plus anciens");
    expect(more).not.toContain("tronqué");
    const loading = threadMarkup(view(conversation, { older: "loading" }));
    expect(loading).toContain("data-older disabled");
    expect(loading).toContain("Chargement…");
  });
});

describe("threadMarkup", () => {
  const conversation: StoredMessage[] = [
    { text: "hello ça va ?", sender: "user", ts: at(4, 8, 12), id: 10, status: "sent" },
    { text: "salut. ça va\n\nun peu ailleurs", sender: "vtuber", ts: at(4, 8, 14), id: 11 },
    { text: "et toi ?", sender: "user", ts: at(4, 8, 18), id: 12, status: "sent" },
    { text: "pas encore parti", sender: "user", ts: at(4, 8, 19), cid: "c1", status: "pending" },
    { text: "refusé", sender: "user", ts: at(4, 8, 20), cid: "c2", status: "failed", reason: "trop de messages d'affilée" },
  ];

  it("ses bulles une par une, lu avant sa dernière réponse, envoyé après", () => {
    const html = threadMarkup(view(conversation));
    expect(html.match(/class="bubble"/g)?.length).toBe(6);
    expect(html).toContain('<div class="day"><span>Aujourd&#39;hui</span></div>');
    // « hello » est lu (elle a répondu après), « et toi ? » seulement envoyé
    const hello = html.indexOf("hello ça va");
    const toi = html.indexOf("et toi ?");
    expect(html.slice(hello, html.indexOf("</div></div>", hello) + 50)).toContain(" lu");
    expect(html.slice(toi, html.indexOf("msg-meta", toi) + 200)).toContain("envoyé");
    expect(html).toContain("en attente d'envoi");
    expect(html).toContain("refusé — trop de messages d&#39;affilée");
    expect(html).toContain('class="msg-meta ko"');
  });

  it("une réponse qui s'écrit encore ne montre que ses bulles déjà tapées", () => {
    const html = threadMarkup(view(conversation, { shown: (m, total) => (m.id === 11 ? 1 : total) }));
    expect(html).toContain("salut. ça va");
    expect(html).not.toContain("un peu ailleurs");
  });

  it("le texte du serveur est échappé partout", () => {
    const evil: StoredMessage[] = [
      { text: "<script>x()</script>", sender: "user", ts: at(4, 9, 0), id: 1, status: "sent" },
      { text: "<b>gras</b>", sender: "vtuber", ts: at(4, 9, 1), id: 2, notes: [{ kind: "location", text: "<i>Lille</i>", at: at(4, 8, 0) }] },
    ];
    const html = threadMarkup(view(evil));
    expect(html).not.toContain("<script>");
    expect(html).not.toContain("<b>gras");
    expect(html).not.toContain("<i>Lille");
    expect(html).toContain("Mika a regardé où tu es · &lt;i&gt;Lille&lt;/i&gt; · position de 08:00");
  });

  it("une opératrice juge ses réponses ; les autres comptes ne voient rien", () => {
    expect(threadMarkup(view(conversation))).not.toContain("data-verdict");
    const html = threadMarkup(view(conversation, { operator: true }));
    expect(html).toContain('data-verdict="ok" data-mid="11"');
    expect(html).toContain("/admin/parole/11");
  });

  it("une réponse pro forme une seule bulle en Markdown, ses outils relus repliés au-dessus", () => {
    const pro: StoredMessage[] = [
      { text: "compare", sender: "user", ts: at(4, 13, 31), id: 20, status: "sent", mode: "pro", strand: "s1" },
      {
        text: "| Poste | Écart |\n|---|---:|\n| Sol | +290 € |\n\nUne **conclusion**.",
        sender: "vtuber",
        ts: at(4, 13, 32),
        id: 21,
        mode: "pro",
        strand: "s1",
        tools: [{ name: "forge_db_query", ok: true }, { name: "email_draft", ok: false }],
      },
    ];
    const html = threadMarkup(view(pro, { pro: true }));
    expect(html).toContain('class="bubble md"');
    expect(html).toContain("<table>");
    expect(html).toContain("<strong>conclusion</strong>");
    expect(html).toContain("2 outils · 1 échec");
    expect(html).toContain("mode pro");
  });

  it("sa carte de travail se pose après la question, ouverte tant qu'elle travaille", () => {
    let cards: WorkCard[] = [];
    for (const raw of [
      { type: "tool", episode: "e1", reply_to: 20, phase: "start", call_id: "a", name: "memory_search", args: '{"query": "Léa"}', at: 1000 },
      { type: "tool", episode: "e1", reply_to: 20, phase: "end", call_id: "a", name: "memory_search", args: "", ok: true, result: "3 souvenirs", duration_ms: 182, at: 1182 },
      { type: "tool", episode: "e1", reply_to: 20, phase: "start", call_id: "b", name: "email_read", args: "{}", at: 1200 },
    ]) {
      cards = withToolFrame(cards, toolFrame(raw)!);
    }
    const asked: StoredMessage[] = [{ text: "cherche", sender: "user", ts: at(4, 13, 31), id: 20, status: "sent", mode: "pro" }];
    const html = threadMarkup(view(asked, { pro: true, cards }));
    expect(html.indexOf("cherche")).toBeLessThan(html.indexOf("tools-card"));
    expect(html).toContain('class="tools-card live"');
    expect(html).toContain(" open>");
    expect(html).toContain("Au travail… · 2 outils");
    expect(html).toContain("<code>memory_search</code>");
    expect(html).toContain("182 ms");
    expect(html).toContain('<i class="spin"></i>');
    // repliée, elle garde son résumé
    expect(workCard(cards[0], true, false)).toContain("2 outils");
  });

  it("« Mika écrit… » : la ligne est là, cachée ou non", () => {
    expect(threadMarkup(view([]))).toContain("data-typing hidden");
    expect(threadMarkup(view([], { typing: true }))).not.toContain("data-typing hidden");
  });

  it("chaque message porte sa clé (la palette y mène) ; celui qu'elle vient de montrer est surligné", () => {
    const msgs = [
      { text: "le devis ?", sender: "user", ts: at(4, 14, 1), id: 41 },
      { text: "389,50 €", sender: "vtuber", ts: at(4, 14, 2), id: 42 },
      { text: "pas encore accusé", sender: "user", ts: at(4, 14, 3) },
    ] as StoredMessage[];
    expect(msgs.map(messageKey)).toEqual(["41", "42", `t${at(4, 14, 3)}`]);
    const html = threadMarkup(view(msgs, { found: "42" }));
    expect(html).toContain('class="msg me" data-msg="41"');
    expect(html).toContain('class="msg her found" data-msg="42"');
    expect(html).toContain(`data-msg="t${at(4, 14, 3)}"`);
    expect(html.match(/ found"/g)).toHaveLength(1);
    expect(threadMarkup(view(msgs))).not.toContain(" found");
  });

  it("une recherche ne garde que ce qui la contient", () => {
    const html = threadMarkup(view(conversation, { filter: (m) => m.text.includes("toi") }));
    expect(html).toContain("et toi ?");
    expect(html).not.toContain("hello");
  });
});

describe("les fichiers dans les bulles (ADR 0312)", () => {
  const id = "0123456789abcdef0123456789abcdef";
  const msg = (attachments: StoredMessage["attachments"], extra: Partial<StoredMessage> = {}): StoredMessage =>
    ({ text: "tiens", sender: "user", ts: NOW, id: 40, cid: "c9", attachments, ...extra }) as StoredMessage;

  it("ta pièce gardée s'ouvre et s'enregistre par son adresse ; une image en vignette, à lire par le cache", () => {
    const html = userMessage(msg([{ name: "tableau.jpg", kind: "image", id, url: `/files/${id}`, size: 2048, available: true }]), true, view([]));
    expect(html).toContain(`<img data-file="/files/${id}"`);
    expect(html).not.toContain("src=");  // jamais l'adresse du serveur en direct : 60 téléchargements par minute, sans cache
    expect(html).toContain('data-file-open data-mk="40" data-fi="0" data-from="toi"');
    expect(html).toContain("tableau.jpg · 2 Ko");
  });

  it("une pièce qu'on vient d'envoyer se montre par la copie du navigateur, avec « envoi… »", () => {
    const pending = msg([{ name: "note.pdf", kind: "file", mime: "application/pdf", size: 4096 }, { name: "a.png", kind: "image" }],
      { id: undefined, status: "pending" });
    const pieces = userPieces(pending, (key) => key === "local:c9:1");
    expect(pieces.map((p) => [p.sorte, p.src])).toEqual([["pdf", undefined], ["image", "local:c9:1"]]);
    const html = userMessage(pending, false, view([], { local: (key) => key === "local:c9:1" }));
    expect(html).toContain('<img data-file="local:c9:1"');
    expect(html).toContain("envoi…");
    // sans adresse ni copie : la carte s'ouvre quand même (la visionneuse demande au serveur), sans « Enregistrer »
    const pdf = html.slice(html.indexOf("msg-file doc"), html.indexOf("mf-grid") > 0 ? html.indexOf("mf-grid") : html.indexOf("msg-file img"));
    expect(pdf).toContain("data-file-open");
    expect(pdf).not.toContain("data-file-save");
    expect(html).toContain("4 Ko · PDF");
  });

  it("une pièce retirée garde son nom, barré d'un mot, et ne s'ouvre plus", () => {
    const html = userMessage(msg([{ name: "vieux.txt", kind: "file", id, url: `/files/${id}`, available: false }]), true, view([]));
    expect(html).toContain("msg-file gone");
    expect(html).toContain("plus disponible");
    expect(html).not.toContain("data-file-open");
  });

  it("ses fichiers à elle : les mêmes formes ; plusieurs images côte à côte", () => {
    const files = herFiles([
      { id, name: "dessin.png", kind: "image", size: 2048, url: `/files/${id}`, available: true },
      { id, name: "photo.jpg", kind: "image", url: `/files/${id}`, available: true },
    ]);
    const html = bubbleFiles(files, "41", "mika");
    expect(html.startsWith('<div class="mf-grid">')).toBe(true);
    expect(html.match(/data-from="mika"/g)).toHaveLength(2);
    const doc = bubbleFiles(herFiles([{ id, name: "courses.md", kind: "file", mime: "text/markdown", url: `/files/${id}`, available: true }]), "41", "mika");
    expect(doc).toContain("data-file-save");
    expect(doc).toContain("Markdown");
    expect(doc).not.toContain("mf-grid");
    const gone = bubbleFiles(herFiles([{ id, name: "vieux.md", kind: "file", url: `/files/${id}`, available: false }]), "41", "mika");
    expect(gone).toContain("plus disponible");
  });

  it("un nom de fichier est échappé partout", () => {
    const html = bubbleFiles(herFiles([{ id, name: '<img src=x onerror="alert(1)">.png', kind: "image", url: `/files/${id}`, available: true }]), "41", "mika");
    expect(html).not.toContain("<img src=x");
    expect(html).toContain("&lt;img src=x");
  });
});

describe("approvalsMarkup", () => {
  const card = {
    id: 905,
    title: "Appeler « prevision » (meteo) : {\"ville\": \"<Lyon>\"}",
    text: "Service : meteo\nCe qui partira :\n{\"ville\": \"Lyon\"}",
    digest: "3f9c",
    blocked: "",
    expires_at: NOW + 4 * 60_000 - 5000,
  };

  it("la carte, échappée, ses boutons selon la connexion et l'échéance", () => {
    const state = withApprovals(withConnection(EMPTY_APPROVALS, "connected"), [card]);
    const html = approvalsMarkup(state, NOW, { note: null, auto: false, open: new Set() });
    expect(html).toContain("&lt;Lyon&gt;");
    expect(html).toContain("expire dans 4 min");
    expect(html).toMatch(/data-ap="accept" data-id="905">/);
    expect(html).not.toContain("Hors ligne");
  });

  it("hors ligne : les boutons éteints, et on le dit", () => {
    const state = withApprovals(EMPTY_APPROVALS, [card]);
    const html = approvalsMarkup(state, NOW, { note: null, auto: false, open: new Set() });
    expect(html).toContain("Hors ligne");
    expect(html).toMatch(/data-ap="accept" data-id="905" disabled/);
  });

  it("bloquée : seul le refus reste", () => {
    const state = withApprovals(withConnection(EMPTY_APPROVALS, "connected"), [{ ...card, blocked: "l'outil a changé" }]);
    const html = approvalsMarkup(state, NOW, { note: null, auto: false, open: new Set() });
    expect(html).toContain("Ne peut pas partir tel quel — l&#39;outil a changé");
    expect(html).toMatch(/data-ap="accept" data-id="905" disabled/);
    expect(html).toMatch(/data-ap="refuse" data-id="905">/);
  });
});

describe("les cartes qui se décident ailleurs (ADR 0191)", () => {
  it("relève la sorte de chaque carte dans la trame brute", () => {
    const kinds = cardKinds([
      { id: 1, capability: "email.send", draft: "d9" },
      { id: 2, capability: "teams.send", draft: "t3" },
      { id: 3, capability: "mcp.call" },
      { id: "x", capability: "email.send" },
      null,
    ]);
    expect([...kinds.keys()]).toEqual([1, 2, 3]);
    expect(kinds.get(3)).toEqual({ capability: "mcp.call", draft: "" });
    expect(cardKinds("pas une liste").size).toBe(0);
  });

  it("relève le geste d'une carte du bastion (`op`) : une commande à taper dans ton shell (ADR 0343)", () => {
    const kinds = cardKinds([
      { id: 1, capability: "bastion.run", op: "taper" },
      { id: 2, capability: "bastion.run", op: "x".repeat(40) },
      { id: 3, capability: "bastion.run", op: 7 },
    ]);
    expect(kinds.get(1)).toEqual({ capability: "bastion.run", draft: "", op: "taper" });
    expect(kinds.get(2)).toEqual({ capability: "bastion.run", draft: "" });
    expect(kinds.get(3)).toEqual({ capability: "bastion.run", draft: "" });
  });

  it("mène un brouillon de mail à Mail, une réponse Teams à Teams, et garde les autres cartes ici", () => {
    expect(elsewhere({ capability: "email.send", draft: "d 9" })?.href).toBe("#mail/messages/brouillon/d%209");
    expect(elsewhere({ capability: "teams.send", draft: "t3" })?.where).toBe("Teams");
    expect(elsewhere({ capability: "email.send", draft: "" })).toBeNull();
    expect(elsewhere({ capability: "mcp.call", draft: "" })).toBeNull();
    expect(elsewhere(undefined)).toBeNull();
  });

  it("une réponse Teams ouvre son brouillon même, comme un mail ; sans brouillon nommé, la liste", () => {
    expect(elsewhere({ capability: "teams.send", draft: "t 3" })?.href).toBe("#teams/brouillons/t%203");
    expect(elsewhere({ capability: "teams.send", draft: "" })?.href).toBe("#teams/brouillons");
  });

  const linkCard = (id: number, title: string) => ({ id, title, text: "Bonjour", digest: "ab12", blocked: "", expires_at: null });

  it("dessine un lien compact, sans boutons qui décident : « Ouvrir » sur la même ligne, le titre entier en infobulle", () => {
    const state = { ...EMPTY_APPROVALS, connected: true, cards: [linkCard(7, "Répondre à <Claire>")] };
    const html = approvalsMarkup(state, Date.now(), {
      note: null, auto: false, open: new Set(), kinds: new Map([[7, { capability: "email.send", draft: "d9" }]]) });
    expect(html).toContain('href="#mail/messages/brouillon/d9"');
    expect(html).toContain('aria-label="Ouvrir dans Mail"');
    expect(html).toContain('Ouvrir<span class="lbl"> dans Mail</span></a>');
    expect(html).toContain('<b title="Répondre à &lt;Claire&gt;">Répondre à &lt;Claire&gt;</b>');
    expect(html).not.toContain('data-ap="accept"');
    // une seule carte-lien : pas de ligne qui les replie
    expect(html).not.toContain("data-ap-links");
  });

  it("deux cartes-liens ou plus : une ligne qui les replie sur un téléphone, posée avant la première", () => {
    const state = { ...EMPTY_APPROVALS, connected: true, cards: [
      { ...linkCard(5, "Appeler « prevision »"), text: "{}" }, linkCard(7, "Répondre à Claire"), linkCard(8, "Répondre sur Teams à Hugo"), linkCard(9, "Relancer Paul")] };
    const kinds = new Map([
      [5, { capability: "mcp.call", draft: "" }],
      [7, { capability: "email.send", draft: "d7" }],
      [8, { capability: "teams.send", draft: "t8" }],
      [9, { capability: "email.send", draft: "d9" }],
    ]);
    const closed = approvalsMarkup(state, Date.now(), { note: null, auto: false, open: new Set(), kinds });
    expect(closed.match(/data-ap-links/g)).toHaveLength(1);
    expect(closed).toContain("<b>3 brouillons à relire</b><span class=\"ap-meta\">Mail · Teams</span>");
    expect(closed).toContain('aria-expanded="false"');
    // la carte qui se décide ici reste devant ; la ligne précède la première carte-lien
    const at = (needle: string) => closed.indexOf(needle);
    expect(at('data-card="5"')).toBeLessThan(at("data-ap-links"));
    expect(at("data-ap-links")).toBeLessThan(at('data-card="7"'));
    expect(closed.match(/class="approval link"/g)).toHaveLength(3);
    const open = approvalsMarkup(state, Date.now(), { note: null, auto: false, open: new Set(), kinds, linksOpen: true });
    expect(open).toContain('aria-expanded="true"');
  });
});

describe("le champ sur un téléphone", () => {
  it("le bouton des accords garde un mot quand son libellé se cache : « Un par un », « Tout accepter »", () => {
    const one = accordToggle(false).html;
    expect(one).toContain('<span class="lbl">Accords : un par un</span><span class="lbl-short">Un par un</span>');
    // « Tout accepter » se lit à toutes les largeurs : pas de .lbl, que la barre du champ cache sur un téléphone
    expect(accordToggle(true).html).toContain("<span>Tout accepter</span>");
    expect(accordToggle(true).html).not.toContain("lbl");
  });

  it("l'invite du mode pro tient sur une ligne d'un téléphone", () => {
    const pro = composerPlaceholder(true);
    expect(pro.length).toBeLessThanOrEqual(36);
    expect(composerMarkup({ pro: true, operator: true, auto: false }, 2000, "")).toContain(`placeholder="${pro}"`);
    expect(composerPlaceholder(false)).toBe("Écrire à Mika…");
  });
});

describe("ses cartes dans le fil (ADR 0196)", () => {
  // une ligne d'elle, telle que le fil relu la porte : la bulle 📍, un regard, un voyage, une sorte inconnue, une note vidée
  const notes = [
    { kind: "location", text: "rue Nationale, Lille", at: at(4, 14, 10) },
    { kind: "look", text: "Dormir · près de Talloires", at: at(4, 14, 18), ref: "812" },
    { kind: "trip", text: "Les Alpes en cinq jours", at: at(4, 14, 19), ref: "640" },
    { kind: "meteo", text: "Soleil", at: 1, ref: "9" },
    { kind: "map", text: "", at: 0 },
  ];
  const msg = {
    text: "je t'ai fait une première version", sender: "vtuber", ts: at(4, 14, 20), id: 900,
    notes: messageNotes(notes), maps: mapNotes(notes),
  } as StoredMessage;
  const cards = (m: StoredMessage) =>
    mapNotes((m as { maps?: unknown }).maps).map((n) => miniCard(slotKey(String(m.id), n), pendingMini(n), "© OpenStreetMap")).join("");

  it("montre un regard et un voyage en cartes miniatures qui s'ouvrent dans Carte ; la bulle 📍 ne change pas", () => {
    const html = threadMarkup(view([msg], { mapCards: cards }));
    expect(html).toContain("Mika a regardé où tu es · rue Nationale, Lille");
    expect(html).toContain('href="#carte/explorer/regard-812"');
    expect(html).toContain('href="#carte/voyages/640"');
    expect(html).toContain('data-mini="900|trip:640"');
    expect(html.match(/class="msg-map/g)).toHaveLength(2); // ni la sorte inconnue, ni la note vidée
    expect(html.indexOf("msg-map")).toBeGreaterThan(html.indexOf("première version")); // sous ses bulles
  });

  it("attend la fin de ses bulles, comme ses fichiers", () => {
    const html = threadMarkup(view([{ ...msg, text: "un\n\ndeux" } as StoredMessage], { mapCards: cards, shown: () => 1 }));
    expect(html).not.toContain("msg-map");
  });
});
