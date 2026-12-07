import { describe, expect, it } from "vitest";
import type { ContactLine, ContactSheet, ContactTiePerson, ContactsPage } from "../../api/contacts";
import { parseRoute } from "../../shell/router";
import { legacyContactsHash, writeToHash, writeToRoute } from "../mail/format";
import {
  contactHash,
  contactItem,
  forgetFactQuestion,
  forgetQuestion,
  idea,
  lineSub,
  listBody,
  listTools,
  mailHash,
  memorySource,
  noteSource,
  phoneHash,
  placeParts,
  privacyNote,
  routeId,
  sheetMarkup,
  sheetPlaceholder,
  teamsHash,
  tiePerson,
  type ListView,
} from "./view";

const NOW = new Date(2026, 10, 22, 15, 0).getTime();
const at = (d: number, h: number, m: number) => new Date(2026, 10, d, h, m).getTime();

function line(extra: Partial<ContactLine> = {}): ContactLine {
  return {
    id: 12, kind: "person", name: "Claire Dubois", title: "Cheffe de projet", department: "", organisation: { id: 3, name: "Lumen Conseil" },
    linked: false, talks: false, members: 0, last: at(22, 13, 40), identifiers: [{ kind: "email", value: "c.dubois@lumen-conseil.fr" }],
    sources: [{ source: "teams", label: "Teams", count: 64 }, { source: "mail", account: "pro", label: "Pro", count: 23 }],
    ...extra,
  };
}

function sheet(extra: Partial<ContactSheet> = {}): ContactSheet {
  return {
    id: 12, kind: "person", name: "Claire Dubois", title: "Cheffe de projet", department: "", organisation: { id: 3, name: "Lumen Conseil" },
    linked: false, talks: false, last: at(22, 13, 40), first: at(1, 9, 0),
    sources: [{ source: "teams", label: "Teams", count: 64 }, { source: "mail", account: "pro", label: "Pro", count: 23 }],
    identifiers: [
      { kind: "email", label: "E-mail", value: "c.dubois@lumen-conseil.fr", name: "", where: ["Pro", "son profil Teams"], generic: false },
      { kind: "teams", label: "Identifiant Teams", value: "8:orgid:7c2e", name: "", where: ["Teams"], generic: false },
    ],
    facts: [{ kind: "title", label: "Poste", value: "Cheffe de projet", from: "son profil Teams" },
      { kind: "organisation", label: "Organisation", value: "Lumen Conseil", id: 3, from: "son adresse e-mail" }],
    places: [
      { source: "teams", conversation: "equipe~19:claire@unq.gbl.spaces", account: "equipe", title: "Claire Dubois", kind: "dm", count: 41, last: at(22, 13, 40) },
      { source: "mail", box: "pro", box_name: "Pro", count: 23, last: at(22, 13, 0), ref: "pro:<m1@lumen>", subject: "Re: Présentation de jeudi" },
    ],
    members: [], members_total: 0,
    write: { address: "c.dubois@lumen-conseil.fr", name: "Claire Dubois" },
    teams: "equipe~19:claire@unq.gbl.spaces", message: "", privacy: "mine", forget: { allowed: true, reason: "" },
    ...extra,
  };
}

function page(items: ContactLine[], extra: Partial<ContactsPage> = {}): ContactsPage {
  return { total: items.length, page: 1, size: 100, counts: { all: 11, person: 8, org: 3 }, items, ...extra };
}

function view(extra: Partial<ListView> = {}): ListView {
  const items = extra.items ?? [line()];
  return { q: "", kind: "", page: page([...items]), items, selected: 12, loading: false, error: "", now: NOW, ...extra };
}

describe("Contacts : les adresses", () => {
  it("une fiche se désigne par son numéro, et rien d'autre", () => {
    expect(contactHash(12)).toBe("#contacts/12");
    expect(routeId("12")).toBe(12);
    for (const bad of [null, "", "0", "abc", "12x", "-3", "1".repeat(16)]) expect(routeId(bad)).toBeNull();
    const screens = new Map([["contacts", { tabs: [] }], ["mail", { tabs: [{ id: "messages" }] }]]);
    expect(parseRoute("#contacts/12", screens)).toEqual({ screen: "contacts", tab: null, item: "12" });
    expect(parseRoute("#contacts", screens)).toEqual({ screen: "contacts", tab: null, item: null });
  });

  it("mène aux écrans Teams, Téléphone et Mail par leurs propres routes", () => {
    expect(teamsHash("equipe~19:a b")).toBe("#teams/discussions/equipe~19%3Aa%20b");
    expect(phoneHash("whatsapp|t1")).toBe("#telephone/messages/whatsapp%7Ct1");
    expect(mailHash("pro:<m1@x>")).toBe("#mail/messages/pro%3A%3Cm1%40x%3E");
    expect(mailHash("")).toBe("#mail/messages");
  });

  it("« Écrire » ouvre le courrier, le destinataire posé ; l'ancien Mail › Contacts mène ici", () => {
    const hash = writeToHash("c.dubois@lumen-conseil.fr", "Claire / Lumen");
    const screens = new Map([["mail", { tabs: [{ id: "messages" }] }]]);
    const route = parseRoute(hash, screens);
    expect(route.tab).toBe("messages");
    expect(writeToRoute(route.item)).toEqual({ address: "c.dubois@lumen-conseil.fr", name: "Claire / Lumen" });
    expect(writeToRoute(parseRoute(writeToHash("a@b.fr"), screens).item)).toEqual({ address: "a@b.fr", name: "" });
    expect(writeToRoute("pro:<m1@x>")).toBeNull();
    expect(writeToRoute("ecrire/")).toBeNull();
    for (const old of ["#mail/contacts", "#mail/contacts/lea%40example.test", "#/mail//contacts"]) expect(legacyContactsHash(old)).toBe("#contacts");
    for (const other of ["#mail", "#mail/messages", "#mail/messages/contacts", "#contacts"]) expect(legacyContactsHash(other)).toBeNull();
  });
});

describe("Contacts : la liste", () => {
  it("dit l'organisation, sinon ce qu'on sait de lui, et d'où il vient avec combien", () => {
    const html = contactItem(line(), true, NOW);
    expect(html).toContain('data-cx="12" aria-selected="true"');
    expect(html).toContain("Claire Dubois") ;
    expect(html).toContain('<span class="cx-org">Lumen Conseil</span>');
    expect(html).toContain('title="Teams · 64"') ;
    expect(html).toContain('title="Pro · 23"');
    expect(html).toContain("<time>13:40</time>");
    expect(lineSub(line({ organisation: null }))).toBe("Cheffe de projet");
    expect(lineSub(line({ organisation: null, title: "", identifiers: [] }))).toBe("");
    expect(contactItem(line({ organisation: null, title: "", identifiers: [] }), false, NOW)).not.toContain("cx-org");
    expect(lineSub(line({ organisation: null, title: "", identifiers: [], linked: true, talks: true }))).toBe("parle aussi à Mika");
    // reliée à une personne qui n'a jamais écrit à Mika : elle n'a qu'un compte (relecture, mineur 1)
    expect(lineSub(line({ organisation: null, title: "", identifiers: [], linked: true, talks: false }))).toBe("a un compte");
    expect(lineSub(line({ kind: "org", members: 5 }))).toBe("Organisation · 5 personnes");
    expect(idea({ title: "Développeur", department: "R&D" })).toBe("Développeur · R&D");
  });

  it("une organisation a un avatar carré ; une source vue par un profil seul n'a pas de nombre", () => {
    expect(contactItem(line({ kind: "org" }), false, NOW)).toMatch(/class="av sm sq c\d"/);
    expect(contactItem(line(), false, NOW)).not.toMatch(/ sq /);
    const html = contactItem(line({ sources: [{ source: "teams", label: "Teams", count: 0 }] }), false, NOW);
    expect(html).toContain('title="Teams"');
  });

  it("échappe tout ce qui vient d'ailleurs", () => {
    const evil = '<img src=x onerror="alert(1)">';
    const html = contactItem(line({ name: evil, organisation: { id: 1, name: evil }, sources: [{ source: "mail", label: evil, count: 1 }] }), false, NOW)
      + sheetMarkup(sheet({ name: evil, title: evil, organisation: { id: 1, name: evil },
        identifiers: [{ kind: "email", label: evil, value: evil, name: "", where: [evil], generic: false }],
        facts: [{ kind: "title", label: evil, value: evil, from: evil }],
        places: [{ source: "mail", box: "pro", box_name: evil, count: 1, last: NOW, ref: "x", subject: evil }],
        forget: { allowed: false, reason: evil } }), NOW)
      + listBody(view({ q: evil, items: [] }));
    expect(html).not.toContain("<img");
    expect(html).toContain("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;");
  });

  it("Tous / Personnes / Organisations, avec leurs nombres ; la recherche gardée", () => {
    const html = listTools(view({ q: "clai", kind: "org" }));
    expect(html).toContain('data-cxsorte="" aria-pressed="false">Tous <span class="cnt">11</span>');
    expect(html).toContain('data-cxsorte="person" aria-pressed="false">Personnes <span class="cnt">8</span>');
    expect(html).toContain('data-cxsorte="org" aria-pressed="true">Organisations <span class="cnt">3</span>');
    expect(html).toContain('value="clai"');
    expect(html).toContain('placeholder="Un nom, un e-mail, un numéro…"');
  });

  it("dit pourquoi elle est vide, et propose la suite d'une longue liste", () => {
    expect(listBody(view({ q: "zzz", items: [] }))).toContain("Aucun contact ne correspond à « zzz »");
    expect(listBody(view({ items: [] }))).toContain("Aucun contact");
    expect(listBody(view({ kind: "org", items: [] }))).toContain("Aucune organisation");
    expect(listBody(view({ page: null, items: [] }))).toContain("Chargement");
    expect(listBody(view({ page: null, items: [], error: "Le serveur de Mika ne répond pas." }))).toContain("data-cx-relire");
    const items = [line()];
    expect(listBody(view({ items, page: page(items, { total: 250 }) }))).toContain("Afficher les suivants (249)");
    expect(listBody(view({ items }))).not.toContain("data-cx-plus");
  });
});

describe("Contacts : la fiche", () => {
  it("sa tête : ce qu'on sait, son organisation, Écrire, Teams ; « parle aussi à Mika » s'il lui parle", () => {
    const html = sheetMarkup(sheet(), NOW);
    expect(html).toContain("<h2>Claire Dubois</h2>");
    expect(html).toContain('<a href="#contacts/3" data-cx-lien="3">Lumen Conseil</a>');
    expect(html).toContain('href="#mail/messages/ecrire/c.dubois%40lumen-conseil.fr/Claire%20Dubois"');
    expect(html).toContain(`href="${teamsHash("equipe~19:claire@unq.gbl.spaces")}"`);
    expect(html).not.toContain("Message</a>");
    expect(html).not.toContain("parle aussi à Mika");
    expect(sheetMarkup(sheet({ linked: true, talks: true }), NOW)).toContain('<span class="tag ok">parle aussi à Mika</span>');
    expect(sheetMarkup(sheet({ linked: true, talks: false }), NOW)).toContain('<span class="tag">a un compte</span>');
    const bare = sheetMarkup(sheet({ write: null, teams: "", message: "whatsapp|t1" }), NOW);
    expect(bare).not.toContain("Écrire</a>");
    expect(bare).not.toContain("Teams</a>");
    expect(bare).toContain("Message</a>");
    expect(bare).toContain('href="#telephone/messages/whatsapp%7Ct1"');
  });

  it("la ligne des faits : chaque source avec son nombre, le dernier échange", () => {
    const html = sheetMarkup(sheet(), NOW);
    expect(html).toContain("Teams · 64");
    expect(html).toContain("Pro · 23");
    expect(html).toContain("dernier échange aujourd&#39;hui 13:40");
  });

  it("ce qui l'identifie dit d'où elle le tient ; un contact du téléphone se dit par son nom, jamais sa clé", () => {
    const html = sheetMarkup(sheet(), NOW);
    expect(html).toContain("<b>c.dubois@lumen-conseil.fr</b><small>Pro, son profil Teams</small>");
    const phone = sheetMarkup(sheet({ identifiers: [{ kind: "phone_app", label: "Contact WhatsApp", value: "", name: "Maman", where: ["ton téléphone"], generic: false }] }), NOW);
    expect(phone).toContain('<span class="muted">Contact WhatsApp</span><span class="cx-val"><b>Maman</b><small>ton téléphone</small>');
    const noName = sheetMarkup(sheet({ identifiers: [{ kind: "phone_app", label: "Contact SMS", value: "", name: "", where: ["ton téléphone"], generic: false }] }), NOW);
    expect(noName).toContain("<b>hors de ton carnet</b>");
    const generic = sheetMarkup(sheet({ kind: "org", identifiers: [{ kind: "email", label: "E-mail", value: "noreply@lumen.fr", name: "", where: ["Pro"], generic: true }] }), NOW);
    expect(generic).toContain("<small>Pro, sans personne derrière</small>");
    expect(sheetMarkup(sheet({ identifiers: [] }), NOW)).toContain("tu lui en as seulement parlé");
  });

  it("ce que Mika a compris de ses messages : chaque fait d'où il vient, une croix pour ceux de tes comptes", () => {
    const evil = "<img src=x onerror=alert(1)>";
    const mine = { kind: "note", id: 41, label: "", value: "Elle prépare la présentation de jeudi.", from: "ses messages dans Teams", sort: "topic", confidence: 0.8, place: "en tête-à-tête", at: NOW, forget: true };
    const shared = { kind: "note", id: 42, label: "", value: evil, from: "ses mails à Atelier", sort: "other", confidence: 0.55, place: "", at: NOW, forget: false };
    const html = sheetMarkup(sheet({ facts: [...sheet().facts, mine, shared] }), NOW);
    expect(html).toContain('<li class="cx-note-fait"><p>Elle prépare la présentation de jeudi.</p><small>d&#39;après ses messages dans Teams · en tête-à-tête · sûre à 80 %</small><button class="btn xs ghost" type="button" data-cx-oublier-fait="41"');
    expect(html).not.toContain('data-cx-oublier-fait="42"'); // un compte qui n'est pas à toi : pas de croix
    expect(html).not.toContain(evil);
    expect(html).toContain("&lt;img src=x onerror=alert(1)&gt;</p><small>d&#39;après ses mails à Atelier · sûre à 55 %</small></li>");
    expect(noteSource({ kind: "note", label: "", value: "x", from: "" })).toBe("");
    expect(forgetFactQuestion(mine)).toContain("« Elle prépare la présentation de jeudi. »");
    expect(forgetFactQuestion(mine)).toContain("ne le réapprendra pas");
  });

  it("ce que sa mémoire garde et que tu lui as confié : d'où, de quand, sans croix ; le reste se compte", () => {
    const evil = "<img src=x onerror=alert(1)>";
    const told = { kind: "memory", sort: "souvenir", label: "", value: "Elle cherche un covoiturage pour samedi.", from: "raconté par toi", at: NOW - 3 * 86_400_000 };
    const read = { kind: "memory", sort: "souvenir", label: "", value: evil, from: "lu dans WhatsApp", at: NOW };
    const html = sheetMarkup(sheet({ facts: [told, read], kept_more: 3 }), NOW);
    expect(html).toContain(`<li class="cx-note-fait"><p>Elle cherche un covoiturage pour samedi.</p><small>raconté par toi · ${memorySource(told, NOW).split(" · ")[1]}</small></li>`);
    expect(html).toContain("&lt;img src=x onerror=alert(1)&gt;</p><small>lu dans WhatsApp · aujourd&#39;hui</small></li>");
    expect(html).not.toContain(evil);
    expect(html).not.toContain("data-cx-oublier-fait"); // elle ne s'oublie pas ligne à ligne depuis l'écran
    expect(html).toContain('<p class="small muted">et 3 autres dans sa mémoire</p>');
    expect(sheetMarkup(sheet({ facts: [told], kept_more: 0 }), NOW)).not.toContain("dans sa mémoire");
    expect(memorySource({ kind: "memory", label: "", value: "x", from: "raconté par toi", at: NOW - 86_400_000 }, NOW)).toBe("raconté par toi · hier");
    expect(memorySource({ kind: "memory", label: "", value: "x", from: "lu sur ton téléphone" }, NOW)).toBe("lu sur ton téléphone");
  });

  it("son entourage : une entrée par phrase qui dit un lien, qui elle relie en tête, sans croix", () => {
    const evil = "<img src=x onerror=alert(1)>";
    const who = (extra: Partial<ContactTiePerson>): ContactTiePerson => ({ you: false, name: "", id: null, kind: "family", label: "famille", status: "active", state: "", ...extra });
    const mother = { id: 501, value: "Maman est votre mère, à Léa et à toi.", from: "raconté par toi", at: NOW - 86_400_000, people: [who({ you: true }), who({ name: "Léa Moreau", id: 31 })] };
    const ex = { id: 502, value: evil, from: "raconté par toi", at: NOW, people: [who({ name: evil, kind: "partner", label: "en couple", status: "ended", state: "fini" })] };
    const html = sheetMarkup(sheet({ ties: [mother, ex], ties_more: 2 }), NOW, "Camille Martin");
    // sous « Ce qui l'identifie », dans la même colonne, avant « Ce que Mika en sait »
    expect(html.indexOf("Ce qui l'identifie")).toBeLessThan(html.indexOf("Son entourage"));
    expect(html.indexOf("Son entourage")).toBeLessThan(html.indexOf("Ce que Mika en sait"));
    // toi : « Toi », tes initiales, pas de fiche à ouvrir ; un de tes contacts ouvre la sienne
    expect(html).toMatch(/<span class="cl-qui"><span class="cl-nom"><span class="av xs c\d" title="Camille Martin">CM<\/span><b>Toi<\/b><\/span><span class="tag">famille<\/span><\/span>/);
    expect(html).toMatch(/<button class="cl-nom" type="button" data-cx="31" title="Sa fiche"><span class="av xs c\d" title="Léa Moreau">LM<\/span><b>Léa Moreau<\/b><\/button><span class="tag">famille<\/span>/);
    expect(html).toContain("</div><p>Maman est votre mère, à Léa et à toi.</p><small>raconté par toi · hier</small></li>");
    // un nom seul (aucune fiche) ne s'ouvre pas ; un lien fini : son état dit, en pointillé ; tout est échappé
    expect(html).not.toContain(evil);
    expect(html).toContain('<b>&lt;img src=x onerror=alert(1)&gt;</b></span><span class="tag cl-pale">en couple · fini</span>');
    expect(html).toContain("&lt;img src=x onerror=alert(1)&gt;</p><small>raconté par toi · aujourd&#39;hui</small></li>");
    expect(html.match(/data-cx="/g)).toHaveLength(1);
    // aucune ne s'oublie d'ici ; le reste se compte ; la note dit d'où elles viennent
    expect(html.slice(html.indexOf("Son entourage"), html.indexOf("Ce que Mika en sait"))).not.toContain("<button class=\"btn");
    expect(html).toContain('<p class="small muted">et 2 autres dans son entourage</p>');
    expect(html).toContain("Seulement ce que tu lui as dit ou montré toi-même de ses proches.");
    expect(sheetMarkup(sheet({ ties: [mother], ties_more: 1 }), NOW)).toContain("et 1 autre dans son entourage");
    expect(tiePerson(who({ you: true }))).toContain('title="Toi">T</span><b>Toi</b>'); // ton nom pas encore lu
  });

  it("son entourage ne paraît que s'il y a quelque chose, et jamais pour une organisation", () => {
    const tie = { id: 501, value: "Claire travaille avec Marc.", from: "raconté par toi", at: NOW, people: [{ you: false, name: "Marc", id: null, kind: "colleague", label: "travail", status: "active", state: "" }] };
    expect(sheetMarkup(sheet(), NOW)).not.toContain("Son entourage"); // un serveur d'avant ne l'envoie pas
    expect(sheetMarkup(sheet({ ties: [], ties_more: 0 }), NOW)).not.toContain("Son entourage");
    expect(sheetMarkup(sheet({ kind: "org", ties: [tie] }), NOW)).not.toContain("Son entourage");
    expect(sheetMarkup(sheet({ ties: [tie] }), NOW)).not.toContain("dans son entourage");
  });

  it("ce que Mika en sait : le poste et l'organisation, d'où ; rien à oublier sans fait tiré de ses messages", () => {
    const html = sheetMarkup(sheet(), NOW);
    expect(html).toContain('<li><p><span class="muted">Poste</span>Cheffe de projet</p><small>d\'après son profil Teams</small></li>');
    expect(html).toContain('<a href="#contacts/3" data-cx-lien="3">Lumen Conseil</a></p><small>d\'après son adresse e-mail</small>');
    expect(html).not.toContain("data-cx-oublier-fait");
    expect(sheetMarkup(sheet({ facts: [] }), NOW)).toContain("Rien de plus que ce qui l'identifie.");
  });

  it("où vous vous croisez : chaque lieu mène à son écran", () => {
    const [teams, mail] = sheet().places.map((p) => placeParts(p, "Claire Dubois", NOW));
    expect(teams).toEqual({ icon: "teams", title: "Claire Dubois", detail: "tête-à-tête · 41 messages", href: "#teams/discussions/equipe~19%3Aclaire%40unq.gbl.spaces" });
    expect(mail).toEqual({ icon: "mail", title: "Re: Présentation de jeudi", detail: "Pro · 23 mails · aujourd'hui 13:00", href: "#mail/messages/pro%3A%3Cm1%40lumen%3E" });
    const group = placeParts({ source: "phone", conversation: "whatsapp|g1", app: "whatsapp", app_name: "WhatsApp", title: "Rando dimanche", group: true, count: 3, last: NOW }, "Julien", NOW);
    expect(group).toEqual({ icon: "chat", title: "Rando dimanche", detail: "WhatsApp · groupe · 3 messages", href: "#telephone/messages/whatsapp%7Cg1" });
    const messenger = placeParts({ source: "phone", conversation: "messenger|t3", app: "messenger", app_name: "Messenger", title: "", group: false, count: 203, last: NOW }, "Elo", NOW);
    expect(messenger).toMatchObject({ icon: "chat", title: "Elo", detail: "Messenger · 203 messages" });
    const sms = placeParts({ source: "phone", conversation: "messages|t2", app: "messages", app_name: "Messages", title: "", group: false, count: 1, last: NOW }, "Maman", NOW);
    expect(sms).toMatchObject({ icon: "phone", title: "Maman", detail: "Messages · 1 message" });
    const empty = placeParts({ source: "mail", box: "perso", box_name: "Perso", count: 8, last: 0, ref: "", subject: "" }, "Léa", NOW);
    expect(empty).toEqual({ icon: "mail", title: "8 mails", detail: "Perso", href: "#mail/messages" });
    expect(sheetMarkup(sheet({ places: [] }), NOW)).not.toContain("Où vous vous croisez");
  });

  it("une organisation : ses personnes parmi tes contacts, et combien d'autres", () => {
    const org = sheet({ kind: "org", name: "Lumen Conseil", organisation: null, title: "", facts: [], members_total: 7,
      members: [{ id: 12, name: "Claire Dubois", title: "Cheffe de projet", department: "", last: NOW, linked: false, talks: false },
        { id: 13, name: "Marc Delmas", title: "", department: "", last: NOW, linked: true, talks: true }] });
    const html = sheetMarkup(org, NOW);
    expect(html).toContain("Ses personnes parmi tes contacts");
    expect(html).toContain('data-cx="12"');
    expect(html).toContain("et 5 autres");
    expect(html).toContain("Organisation · 7 personnes parmi tes contacts");
    expect(html).toMatch(/class="av xl sq c\d"/);
    expect(sheetMarkup(sheet(), NOW)).not.toContain("Ses personnes");
  });

  it("la phrase sur ce qu'elle en sait, et l'oubli : jamais de qui d'autre c'est le contact", () => {
    expect(privacyNote(sheet())).toBe("Ce que Mika sait de Claire Dubois vient de tes comptes et de ce que tu lui as dit : elle n'en parle qu'à toi.");
    expect(privacyNote(sheet({ privacy: "shared" }))).toContain("d'autres que toi peuvent le lire");
    const refused = sheetMarkup(sheet({ forget: { allowed: false, reason: "Ce contact ne vient pas que de tes comptes." } }), NOW);
    expect(refused).toContain('data-cx-oublier title="Ce contact ne vient pas que de tes comptes."');
    expect(sheetMarkup(sheet(), NOW)).toContain("data-cx-oublier>");
    expect(forgetQuestion(sheet())).toContain("Les messages restent dans leurs boîtes.");
    // la fiche ne nomme aucune autre personne : rien qui dise « contact de … »
    expect(sheetMarkup(sheet(), NOW)).not.toMatch(/contact d[e']/i);
  });

  it("pendant sa lecture, introuvable, en échec, ou rien de choisi", () => {
    expect(sheetPlaceholder("loading")).toContain("Chargement");
    expect(sheetPlaceholder("missing")).toContain("Contact introuvable");
    expect(sheetPlaceholder("error", "Le serveur de Mika ne répond pas.")).toContain("data-cx-relire");
    expect(sheetPlaceholder("none")).toContain("Choisis un contact");
    for (const s of ["loading", "missing", "error"] as const) expect(sheetPlaceholder(s)).toContain("data-retour-cx");
  });
});

describe("Mail › Contacts a quitté le courrier (ADR 0298)", () => {
  it("le courrier n'a plus que ses messages ; ses correspondants sont dans Contacts", async () => {
    const { mailScreen } = await import("../mail");
    const def = mailScreen({} as Parameters<typeof mailScreen>[0]);
    expect((def.tabs ?? []).map((t) => t.id)).toEqual(["messages"]);
  });
});

describe("Contacts : la photo de Teams à la place des initiales (ADR 0300)", () => {
  const PHOTO = "/api/moi/teams/photo?account=equipe&person=8%3Aorgid%3A7c2e&v=0a1b2c3d4e5f";
  const img = (html: string) => ((html.match(/<span class="av[^"]* photo"[^>]*>[^<]*<img src="([^"]+)"/) ?? [])[1] ?? "").replace(/&amp;/g, "&");

  it("une ligne, la fiche et les personnes d'une organisation montrent sa photo ; sans photo, ses initiales", () => {
    expect(img(contactItem(line({ photo: PHOTO }), false, NOW))).toContain(PHOTO);
    expect(contactItem(line({ photo: null }), false, NOW)).not.toContain("<img");
    expect(contactItem(line(), false, NOW)).toMatch(/<span class="av sm c\d" title="Claire Dubois">CD<\/span>/);
    expect(img(sheetMarkup(sheet({ photo: PHOTO }), NOW))).toContain(PHOTO);
    const org = sheet({ id: 3, kind: "org", name: "Lumen Conseil", organisation: null, photo: null,
      members: [{ id: 12, name: "Claire Dubois", title: "Cheffe de projet", department: "", last: at(22, 13, 40), linked: false, talks: false, photo: PHOTO },
        { id: 13, name: "Bob Martin", title: "", department: "", last: at(22, 12, 0), linked: false, talks: false, photo: null }],
      members_total: 2 });
    const html = sheetMarkup(org, NOW);
    expect([...html.matchAll(/<img src="([^"]+)"/g)].map((m) => m[1])).toHaveLength(1);
    expect(html).toMatch(/<span class="av xl sq c\d" title="Lumen Conseil">LC<\/span>/);
  });

  it("une organisation garde son carré, même si une photo lui était donnée", () => {
    expect(contactItem(line({ kind: "org", name: "Lumen Conseil", photo: PHOTO }), false, NOW)).not.toContain("<img");
  });
});
