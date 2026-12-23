import { describe, expect, it } from "vitest";
import type { Machine, MachineDetail, Relay, ServersSummary, Session, Who } from "../../api/servers";
import { decisionFrame, resultMessageFor, withApprovals, withConnection, EMPTY_APPROVALS } from "../../ui/approvals";
import type { VaultEntry } from "../../api/vault";
import { bastionApprovalCard, isBastionCapability } from "./chat";
import { entryField, fitsMachine, hasLogin, pickCategories, pickEntries, siteHost } from "./pick";
import { footprintWords, insecureKeys, keepWords, keysAside, sensitiveMarkup } from "./settings";
import { accessMarkup, filterMachines, highlight, machinesMarkup, overviewMarkup, procedureDetail, relayWords, sessionsListMarkup, todoMarkup, whoChoices } from "./view";
import {
  accordCommand,
  authorizedKeysLine,
  bytesWords,
  dailyWords,
  machineHash,
  machineRoute,
  marksOf,
  originWords,
  readDaily,
  readRoute,
  routesToSave,
  sessionAtHash,
  sessionHash,
  skipSilence,
  stepsOf,
  sysLine,
  terminalHash,
  terminalWay,
} from "./words";

const ME: Who = { kind: "personne", key: "adrien", name: "Adrien Moreau", me: true };
const LEA: Who = { kind: "personne", key: "lea", name: "Léa Martin" };
const MIKA: Who = { kind: "mika", key: "", name: "" };

const CAN_ALL = { connect: true, edit: true, address: true, accounts: true, people_only: true, host_key: true, procedures: true, delete: true, level: true, sensitive: true, share: true, validate: true, sessions_all: true, decide: true, close_sessions: true };

function machine(over: Partial<Machine> = {}): Machine {
  return {
    id: 1, key: "vps", name: "VPS Hetzner", host: "vps.example.org", port: 22, purpose: "Forgejo et le site", tags: ["prod"],
    routes: [{ route: "serveur", kind: "serveur", label: "par le serveur", via: null }], level: "accord", level_label: "Sur ton accord",
    owner: ME, mine: true, access: "proprietaire", access_label: "à toi", can: CAN_ALL, local: { open: false, by: null, at: 0 },
    host_key: { id: 1, algorithm: "ssh-ed25519", fingerprint: "SHA256:abc", state: "confirmee", state_label: "confirmée", seen: 0, last_seen: 0, decided_by: ME, decided_at: 0 },
    created: 0, updated: 0, accounts: 1, open_sessions: 0, open_by: [], opened: [], last_session: null, procedures: 0, to_validate: 0, procedure_items: [],
    accords: 0, shares: [], my_share: 0, system: "", banner: "", address: "", ...over,
  };
}

function detail(over: Partial<MachineDetail> = {}): MachineDetail {
  const { accounts: _a, procedures: _p, shares: _s, open_sessions: _o, ...base } = machine();
  return {
    ...base, accounts: [], host_keys: [], procedures: [], shares: [], open_sessions: [], jumps: [],
    sensitive: { defaults: [{ key: "rm-rf", label: "rm -rf", why: "efface", removed: false, rule: 0 }, { key: "reboot", label: "reboot", why: "redémarre", removed: true, rule: 7 }], added: [] },
    ...over,
  };
}

function summary(machines: Machine[], over: Partial<ServersSummary> = {}): ServersSummary {
  return { machines, todo: [], open: [], levels: [], shares: [], secure: true, ...over };
}

function session(over: Partial<Session> = {}): Session {
  return {
    id: 10, machine: { id: 1, name: "VPS Hetzner", key: "vps" }, who: ME, for: null, account: 1, user: "deploy",
    route: { route: "serveur", kind: "serveur", label: "par le serveur", via: null }, origin: "terminal", origin_label: "terminal web",
    via_session: 0, started: Date.UTC(2026, 11, 4, 9, 0), ended: Date.UTC(2026, 11, 4, 9, 20), open: false, held: false, mika_cut: false,
    exits: [0], screen: true, commands: 3, closed_by: null, reason: "", ...over,
  };
}

describe("les routes de Serveurs", () => {
  it("lisent la fiche, son onglet et sa procédure ; un onglet inconnu retombe sur l'Aperçu", () => {
    expect(readRoute("machines", "3/procedures/9")).toMatchObject({ view: "machines", machine: 3, tab: "procedures", procedure: 9 });
    expect(readRoute("machines", "3/nimporte")).toMatchObject({ machine: 3, tab: "apercu" });
    expect(readRoute(null, null)).toMatchObject({ view: "machines", machine: null });
  });

  it("lisent le lecteur à une seconde, ou à l'instant d'une commande trouvée", () => {
    expect(readRoute("sessions", "12/42")).toMatchObject({ view: "sessions", session: 12, at: 42, atMs: null });
    expect(readRoute("sessions", "12/t1764838800000")).toMatchObject({ session: 12, at: null, atMs: 1764838800000 });
    expect(readRoute("terminal", "4/2")).toMatchObject({ view: "terminal", machine: 4, nth: 2 });
  });

  it("s'écrivent comme elles se lisent", () => {
    expect(machineHash()).toBe("#serveurs/machines");
    expect(machineHash(3)).toBe("#serveurs/machines/3");
    expect(machineHash(3, "acces")).toBe("#serveurs/machines/3/acces");
    expect(machineHash(3, null, 9)).toBe("#serveurs/machines/3/procedures/9");
    expect(sessionHash(12, 41.7)).toBe("#serveurs/sessions/12/41");
    expect(sessionAtHash(12, 5)).toBe("#serveurs/sessions/12/t5");
    expect(terminalHash(4)).toBe("#serveurs/terminal/4");
  });
});

describe("les mots", () => {
  it("une heure fixe se lit et s'écrit en minutes après minuit ; vide : à la demande", () => {
    expect(readDaily("6:30")).toBe(390);
    expect(readDaily("")).toBeNull();
    expect(readDaily("25:00")).toBeUndefined();
    expect(dailyWords(390)).toBe("06:30");
  });

  it("les étapes d'une procédure : une commande par ligne, sans les lignes vides ni les blancs de fin (le retrait reste)", () => {
    expect(stepsOf("apt update\n\n  apt upgrade -y  \n")).toEqual(["apt update", "  apt upgrade -y"]);
  });

  it("la ligne d'authorized_keys garde la clé publique telle quelle", () => {
    expect(authorizedKeysLine("ssh-ed25519 AAAA mika")).toContain("ssh-ed25519 AAAA mika");
  });

  it("la garde se dit en jours, en mois ou en années", () => {
    expect(keepWords(365)).toBe("1 an");
    expect(keepWords(730)).toBe("2 ans");
    expect(keepWords(90)).toBe("90 jours");
    expect(keepWords(180)).toBe("6 mois");
    expect(keepWords(45)).toBe("45 jours");
  });

  it("un poids se dit en base 1024, avec une virgule", () => {
    expect(bytesWords(812)).toBe("812 o");
    expect(bytesWords(1331)).toBe("1,3 Ko");
    expect(bytesWords(41 * 1024 * 1024)).toBe("41 Mo");
  });

  it("la place prise : sessions, écrans, et le poids des deux", () => {
    expect(footprintWords({ sessions: 214, commands: 900, screens: 1, screens_bytes: 40 * 1024 * 1024, rows_bytes: 1024 * 1024 })).toBe("Aujourd'hui : 214 sessions · 1 écran · 41 Mo");
  });

  it("d'où vient une session : un agent à qui ses outils sont prêtés se nomme (ADR 0394)", () => {
    expect(originWords("agent:claude-code")).toBe("agent claude-code");
    expect(originWords("procedure")).toBe("procédure");
  });

  it("la commande d'une demande, sans ce qui l'entoure", () => {
    expect(accordCommand("systemctl restart nginx")).toContain("systemctl restart nginx");
  });
});

describe("le lecteur", () => {
  it("les repères : commandes repérées, injections par leur nom, rebonds de Mika ; « exit » n'en est pas un", () => {
    const marks = marksOf([
      [1, "o", "$ "], [2, "m", "commande repérée : uptime"], [3, "m", "injection de NAS root"], [4, "m", "Mika (rebond) : df -h"], [5, "m", "commande repérée : exit"],
    ]);
    expect(marks.map((m) => [m.kind, m.text])).toEqual([["c", "uptime"], ["i", "NAS root"], ["k", "df -h"]]);
  });

  it("sauter les silences : un trou de plus de 2 s se saute jusqu'à 1,5 s avant la suite", () => {
    const events: Array<[number, string, string]> = [[1, "o", "a"], [30, "o", "b"]];
    expect(skipSilence(events, 1)).toBe(28.5);
    expect(skipSilence([[1, "o", "a"], [2, "o", "b"]], 1)).toBe(1);
  });
});

describe("les routes d'une machine", () => {
  const server = { route: "serveur", kind: "serveur", label: "par le serveur", via: null };
  const relay = { route: "relais:3", kind: "relais", label: "par le relais « La maison »", via: { id: 3, name: "La maison" } };
  const jump = { route: "rebond:2", kind: "rebond", label: "rebond", via: { id: 2, name: "NAS" } };

  it("un relais que le formulaire ne montre pas reste, à sa place ; décocher le serveur n'enlève que lui", () => {
    expect(routesToSave({ routes: [relay, server] }, ["serveur"])).toEqual(["relais:3", "serveur"]);
    expect(routesToSave({ routes: [server, relay] }, ["serveur"])).toEqual(["serveur", "relais:3"]);
    expect(routesToSave({ routes: [relay, server] }, [])).toEqual(["relais:3"]);
  });

  it("l'ordre ne bouge pas quand rien ne change ; une route neuve vient après ; une machine neuve prend ce qu'on coche", () => {
    expect(routesToSave({ routes: [jump, server] }, ["serveur", "rebond:2"])).toEqual(["rebond:2", "serveur"]);
    expect(routesToSave({ routes: [server] }, ["serveur", "rebond:2"])).toEqual(["serveur", "rebond:2"]);
    expect(routesToSave(undefined, ["serveur"])).toEqual(["serveur"]);
  });

  it("un relais choisi passe devant le serveur ; un autre prend sa place, décoché il part", () => {
    expect(routesToSave({ routes: [server] }, ["serveur", "relais:3"], true)).toEqual(["relais:3", "serveur"]);
    expect(routesToSave({ routes: [jump, server] }, ["rebond:2", "serveur", "relais:3"], true)).toEqual(["rebond:2", "relais:3", "serveur"]);
    expect(routesToSave({ routes: [relay, server] }, ["serveur", "relais:5"], true)).toEqual(["relais:5", "serveur"]);
    expect(routesToSave({ routes: [relay, server] }, ["serveur"], true)).toEqual(["serveur"]);
    expect(routesToSave({ routes: [server, relay] }, ["serveur", "relais:3"], true)).toEqual(["serveur", "relais:3"]);
    expect(routesToSave(undefined, ["relais:3"], true)).toEqual(["relais:3"]);
    const second = { ...relay, route: "relais:7", via: { id: 7, name: "VPS" } };
    expect(routesToSave({ routes: [relay, second] }, ["relais:5"], true)).toEqual(["relais:7", "relais:5"]);
  });

  it("un terminal dit par où il passe", () => {
    expect(terminalWay(null)).toBe("par le serveur");
    expect(terminalWay({ via: null, relay: { name: "La maison" } })).toBe("par le relais « La maison »");
    expect(terminalWay({ via: { name: "NAS" }, relay: null })).toBe("par rebond via NAS");
  });

  it("sa fiche nomme le relais par où elle passe", () => {
    expect(machineRoute({ routes: [relay, server] })).toBe("par le relais « La maison »");
    expect(machineRoute({ routes: [] })).toBe("par le serveur");
  });
});

describe("la route par un relais (ADR 0392)", () => {
  const now = Date.now();
  const bureau: Relay = { id: 3, key: "bureau", name: "Le <bureau>", purpose: "", connected: true, since: now, seen: now, networks: ["10.4.0.0/22"], machines: [] };
  const vps: Relay = { ...bureau, id: 5, key: "vps", name: "VPS", connected: false, since: 0, networks: [] };
  const through = { route: "relais:5", kind: "relais", label: "par le relais « VPS »", via: { id: 5, name: "VPS" } };

  it("sans relais, la ligne n'apparaît pas ; avec, on choisit lequel des siens", () => {
    expect(accessMarkup(detail(), now, [])).not.toContain("sv-relais");
    const html = accessMarkup(detail(), now, [bureau, vps]);
    expect(html).toMatch(/id="sv-r-relais" data-sv-route="relais:3"/);
    expect(html).toContain('<option value="3" selected>Le &lt;bureau&gt;</option><option value="5">VPS (débranché)</option>');
    expect(html).toContain("branché, sur 10.4.0.0/22");
  });

  it("le sien est coché et choisi ; débranché, elle dit depuis quand", () => {
    const html = accessMarkup(detail({ routes: [through] }), now, [bureau, vps]);
    expect(html).toMatch(/id="sv-r-relais" checked data-sv-route="relais:5"/);
    expect(html).toMatch(/débranché, vu aujourd'hui \d\d:\d\d|débranché, vu aujourd&#39;hui \d\d:\d\d/);
    expect(relayWords({ ...vps, seen: 0 }, now)).toMatch(/^jamais branché/);
  });

  it("qui l'a en partage lit par où elle passe, sans rien choisir ; de même tant que ses relais ne sont pas lus", () => {
    const can = { ...CAN_ALL, address: false };
    for (const html of [accessMarkup(detail({ mine: false, owner: LEA, can, routes: [through] }), now, [bureau]), accessMarkup(detail({ routes: [through] }), now, null)]) {
      expect(html).toContain("Par le relais « VPS »");
      expect(html).not.toContain("data-sv-relay");
    }
  });

  it("la liste porte son nom", () => {
    expect(machinesMarkup(summary([machine({ routes: [through] })]), [], "toutes", "", now)).toContain("relais : VPS");
  });
});

describe("la liste des machines", () => {
  it("filtre les tiennes, les partagées, et cherche dans le nom, l'adresse et les étiquettes", () => {
    const list = [machine(), machine({ id: 2, key: "nas", name: "NAS", host: "192.168.1.10", tags: ["maison"], mine: false, owner: LEA, access: "connecter" })];
    expect(filterMachines(list, "miennes", "").map((m) => m.id)).toEqual([1]);
    expect(filterMachines(list, "partagees", "").map((m) => m.id)).toEqual([2]);
    expect(filterMachines(list, "toutes", "maison").map((m) => m.id)).toEqual([2]);
  });

  it("nomme à qui ta machine est partagée, et dit son système quand la connexion l'a dit", () => {
    const share = { id: 1, person: LEA, level: "connecter" as const, level_label: "Se connecter", account: null, created: 0, by: ME };
    const html = machinesMarkup(summary([machine({ shares: [share], system: "Debian 12", address: "203.0.113.10" })]), [], "toutes", "", Date.now());
    expect(html).toContain("partagée à Léa (Se connecter)");
    expect(html).toContain("vps.example.org (203.0.113.10):22 · Debian 12");
    expect(machinesMarkup(summary([machine()]), [], "toutes", "", Date.now())).not.toContain("partagée à");
    expect(filterMachines([machine({ system: "Debian 12" })], "toutes", "debian").map((m) => m.id)).toEqual([1]);
  });

  it("en http hors du réseau local, le bandeau du terminal refusé paraît d'avance", () => {
    expect(machinesMarkup(summary([machine()], { secure: false }), [], "toutes", "", Date.now())).toContain("Le terminal est refusé sur cette connexion");
    expect(machinesMarkup(summary([machine()]), [], "toutes", "", Date.now())).not.toContain("Le terminal est refusé");
  });

  it("aucune machine : la page vide propose de déclarer et de générer une clé", () => {
    const html = machinesMarkup(summary([]), [], "toutes", "", Date.now());
    expect(html).toContain("data-sv-declare");
    expect(html).toContain("data-sv-generate");
  });

  it("« À voir » : une demande qui passe par ta session ouverte mène au terminal", () => {
    const s = summary([machine()], { todo: [{ kind: "accord", machine: 1, machine_name: "VPS Hetzner", id: 5, at: 0 }], open: [{ session: 10, machine: { id: 1, name: "VPS Hetzner" }, user: "deploy", since: 0, mika_cut: false }] });
    const accord = { id: 5, capability: "bastion.run", label: "", op: "run", machine: { id: 1, name: "VPS Hetzner" }, owner: ME, for: ME, text: "df -h", digest: "d", blocked: "", via_session: 10, at: 0, expires: 0, mine: true, choices: ["accept", "trente", "refuse"] };
    const html = todoMarkup(s, [accord], Date.now());
    expect(html).toContain("Ouvrir le terminal");
    expect(html).toContain("<code>df -h</code>");
  });
});

describe("les sessions", () => {
  it("la session ouverte d'une autre personne se relit jusqu'à sa dernière minute (ADR 0334), et son propriétaire peut la fermer", () => {
    const html = sessionsListMarkup([session({ who: LEA, open: true, held: true, ended: 0, exits: [] })], "tous", Date.now(), { withMachine: true, canClose: () => true });
    expect(html).toContain("Relire");
    expect(html).toContain("Jusqu'à sa dernière minute enregistrée");
    expect(html).toContain("data-sv-close-session");
  });

  it("ta session ouverte, tenue par ton terminal, y ramène", () => {
    const html = sessionsListMarkup([session({ open: true, held: true, ended: 0, exits: [] })], "tous", Date.now(), { withMachine: true, canClose: () => true });
    expect(html).toContain("#serveurs/terminal/1");
    expect(html).not.toContain("data-sv-close-session");
  });

  it("le filtre « qui » : sur ta machine, tout le monde, toi, chaque personne vue, Mika ; ailleurs, toi seulement", () => {
    const items = [session(), session({ id: 11, who: LEA }), session({ id: 12, who: MIKA })];
    expect(whoChoices(items, true).map(([k]) => k)).toEqual(["tous", "moi", "lea", "mika"]);
    expect(whoChoices(items, false).map(([k]) => k)).toEqual(["tous", "moi"]);
    expect(sessionsListMarkup(items, "mika", Date.now(), { withMachine: false, canClose: () => false })).not.toContain("Léa");
  });
});

describe("Paramètres › Commandes sensibles", () => {
  it("dit ce que chaque machine ajoute à la liste de départ et ce qu'elle en retire", () => {
    const html = sensitiveMarkup({
      sensitive: [{ key: "reboot", label: "reboot", why: "redémarre" }],
      by_machine: [{ machine: { id: 1, name: "VPS Hetzner", key: "vps" }, added: [{ id: 3, pattern: "systemctl stop", why: "le site" }], removed: [{ id: 7, key: "reboot", label: "reboot", why: "" }] }],
    } as unknown as Parameters<typeof sensitiveMarkup>[0]);
    expect(html).toContain('<span class="sv-sens-c ici" title="le site"><code>systemctl stop</code>');
    expect(html).toContain('<span class="sv-sens-c off"');
    expect(html).toContain("retirée ici");
    expect(html).toContain("#serveurs/machines/1/acces");
  });
});

describe("l'accès d'une machine", () => {
  it("son propriétaire retire une commande de la liste de départ pour cette machine, et la remet", () => {
    const html = accessMarkup(detail(), Date.now());
    expect(html).toContain('data-sv-sens-remove="rm-rf"');
    expect(html).toContain('data-sv-sens-drop="7"');
    expect(html).toContain('href="#parametres/serveurs"');
  });

  it("partagée avec toi : ni réglage de Mika, ni commandes sensibles, mais « Ne plus la recevoir »", () => {
    const can = { ...CAN_ALL, edit: false, accounts: false, level: false, sensitive: false, share: false, delete: false, validate: false, decide: false, close_sessions: false, host_key: false };
    const html = accessMarkup(detail({ mine: false, owner: LEA, access: "connecter", can, my_share: 4 }), Date.now());
    expect(html).not.toContain("data-sv-sens-remove");
    expect(html).not.toContain('data-seg="sv-mika"');
    expect(html).toContain('data-sv-quit="4"');
  });
});

describe("l'hôte confirmé par son propriétaire (ADR 0331)", () => {
  // Administrer : régler les comptes et les procédures — ni l'adresse, ni les routes, ni la clé d'hôte
  const ADMIN = { ...CAN_ALL, address: false, people_only: false, host_key: false, level: false, sensitive: false, share: false, delete: false, validate: false, decide: false, close_sessions: false };
  const shared = (over: Partial<MachineDetail> = {}) => detail({ mine: false, owner: LEA, access: "administrer", can: ADMIN, my_share: 4, ...over });

  it("qui l'administre ne coche ni ne décoche ses routes", () => {
    const html = accessMarkup(shared(), Date.now());
    expect(html).toMatch(/data-sv-route="serveur"[^>]* disabled/);
    expect(html).toContain("seul Léa les change");
    expect(accessMarkup(detail(), Date.now())).not.toMatch(/data-sv-route="serveur"[^>]* disabled/);
  });

  it("une clé d'hôte à confirmer se dit « à confirmer par » son propriétaire, sans bouton pour qui l'administre", () => {
    const pending = { id: 2, algorithm: "ssh-ed25519", fingerprint: "SHA256:new", state: "changee" as const, state_label: "changée", seen: 0, last_seen: 0, decided_by: null, decided_at: 0 };
    const html = accessMarkup(shared({ host_key: pending }), Date.now());
    expect(html).toContain("À confirmer par Léa, son propriétaire");
    expect(html).not.toContain(`data-sv-connect="1">Se connecter`);
    const over = overviewMarkup(shared({ host_key: pending }), [], Date.now());
    expect(over).toContain("tant que Léa, son propriétaire, n'a pas vérifié");
    expect(over).not.toContain("une personne qui l'administre");
  });

  it("« À voir » ne propose pas la clé d'une machine jamais jointe à qui n'en est pas le propriétaire", () => {
    const theirs = machine({ id: 2, mine: false, owner: LEA, access: "administrer", can: ADMIN, host_key: null });
    expect(todoMarkup(summary([theirs]), [], Date.now())).toBe("");
  });
});

describe("le terminal et ce que d'autres ont écrit", () => {
  it("une ligne du serveur n'emporte aucune séquence : un nom de machine ne réécrit pas l'écran", () => {
    const line = sysLine("Connexion à \x1b[2J\x1b[Hclé d'hôte vérifiée\x07\x9b31m…");
    expect(line).toBe("\x1b[3;90mConnexion à [2J[Hclé d'hôte vérifiée31m…\x1b[0m\r\n");
  });
});

describe("chercher dans les commandes", () => {
  it("surligne sans couper une entité ni marquer dans une marque", () => {
    expect(highlight("a && b", "amp")).toBe("a &amp;&amp; b");
    expect(highlight("ls <dir>", "lt")).toBe("ls &lt;dir&gt;");
    expect(highlight("tar -xzf mark.tgz", "mark ar")).toBe("t<mark>ar</mark> -xzf <mark>mark</mark>.tgz");
    expect(highlight("echo <b>", "<b")).toBe("echo <mark>&lt;b</mark>&gt;");
    expect(highlight("rien", "")).toBe("rien");
  });
});

describe("une procédure", () => {
  it("dit le compte sur lequel elle partirait quand elle n'en a pas", () => {
    const p = { id: 5, machine: 1, name: "Mettre à jour", steps: ["apt update"], why: "", state: "proposee" as const, state_label: "proposée", account: null, runs_as: { id: 3, user: "deploy" }, seen: "abc", proposed_by: ME, validated_by: null, validated_at: 0, daily_at: null, created: 0, updated: 0 };
    const html = procedureDetail(detail(), p as never, [], Date.now());
    expect(html).toContain("compte <code>deploy</code> (le premier dont Mika peut se servir)");
    expect(procedureDetail(detail(), { ...p, runs_as: null } as never, [], Date.now())).toContain("aucun compte dont Mika peut se servir");
  });
});

describe("Paramètres › Serveurs sur une connexion non sûre", () => {
  it("« Importer » est coupé : aucune clé privée ne part en clair", () => {
    expect(keysAside(false)).toMatch(/data-act="sv-import" disabled/);
    expect(keysAside(true)).not.toContain("disabled");
    expect(insecureKeys()).toContain("une clé privée ou une phrase de passe ne part pas d&#39;ici");
  });
});

describe("les cartes du chat", () => {
  const card = { id: 3, title: "Mika voudrait lancer df -h sur vps", text: "df -h", digest: "abc", blocked: "", expires_at: null };
  const state = withApprovals(withConnection(EMPTY_APPROVALS, "connected"), [card]);

  it("reconnaissent les capacités du bastion", () => {
    expect(isBastionCapability("bastion.run")).toBe(true);
    expect(isBastionCapability("bastion.sensitive")).toBe(true);
    expect(isBastionCapability("vault.use")).toBe(false);
  });

  it("« Accorder 30 min » seulement si la carte le propose, et jamais sur une commande sensible (ADR 0333)", () => {
    expect(bastionApprovalCard(state, card, Date.now(), false, "bastion.run", ["trente"])).toContain('data-ap="trente"');
    expect(bastionApprovalCard(state, card, Date.now(), false, "bastion.run", [])).not.toContain('data-ap="trente"');
    expect(bastionApprovalCard(state, card, Date.now(), false, "bastion.sensitive", ["trente"])).not.toContain('data-ap="trente"');
  });

  it("la décision « trente » part comme les autres, avec l'empreinte lue, et son sort se dit", () => {
    expect(decisionFrame(state, 3, "trente", Date.now())).toEqual({ type: "approval", id: 3, decision: "trente", digest: "abc" });
    const at = new Date(2026, 11, 4, 14, 20).getTime();
    expect(resultMessageFor("approved", "trente", at)).toContain("30 min sur cette machine, jusqu'à 14:50");
  });
});

describe("l'entrée du coffre d'un compte", () => {
  const entry = (over: Partial<VaultEntry> = {}): VaultEntry => ({
    id: 1, key: "e", kind: "login", kind_label: "Identifiant", name: "SRV mailing", category: 3, category_name: "Serveurs", category_icon: "server",
    category_color: "indigo", login: "root", sites: [], has_totp: false, has_secret: true, has_notes: false, favorite: false, level: "accord",
    level_label: "", level_own: "", strength: "forte", created: 0, updated: 0, changed: 0, revision: 1, versions: 1, health: [], twin: null,
    mine: true, access: "proprietaire", shared: false, owner: "adrien", owner_name: "Adrien Moreau", card: null, ...over,
  });
  const NEAR = { host: "mail.exemple.net", name: "SRV mailing" };
  const ALL = [
    entry({ id: 1 }),
    entry({ id: 2, name: "NAS · pi", kind: "ssh", login: "pi", category: 3, sites: ["192.168.1.20"] }),
    entry({ id: 3, name: "Webmail", login: "compte@example.net", category: 0, category_name: "", sites: ["https://www.exemple.net/login"] }),
    entry({ id: 4, name: "Clé Hetzner", kind: "cle", login: "", mine: false, category: 0, owner_name: "Léa Martin" }),
  ];

  it("lit l'hôte d'un site, quelle que soit sa forme", () => {
    expect(siteHost("https://user@mail.exemple.net:8443/x?y")).toBe("mail.exemple.net");
    expect(siteHost("www.exemple.net")).toBe("exemple.net");
    expect(siteHost("ssh://[2a01:cb05::1]:22")).toBe("2a01:cb05::1");
    expect(siteHost("")).toBe("");
  });

  it("met d'abord ce qui va avec la machine : un site à son adresse ou à son domaine, ou son nom", () => {
    expect(fitsMachine(ALL[0]!, NEAR)).toBe(true);  // son nom
    expect(fitsMachine(ALL[2]!, NEAR)).toBe(true);  // exemple.net couvre mail.exemple.net
    expect(fitsMachine(ALL[1]!, NEAR)).toBe(false);
    expect(fitsMachine(ALL[1]!, { host: "192.168.1.20", name: "" })).toBe(true);
    expect(fitsMachine(entry({ name: "Pi" }), { host: "", name: "Pi" })).toBe(false);  // un nom trop court ne dit rien
    const got = pickEntries(ALL, { q: "", kind: "", category: "" }, NEAR);
    expect(got.near.map((e) => e.id)).toEqual([1, 3]);
    expect(got.rest.map((e) => e.id)).toEqual([2, 4]);
  });

  it("cherche sans accents dans le nom, l'identifiant, les sites, la catégorie et à qui elle est", () => {
    const ids = (q: string) => { const g = pickEntries(ALL, { q, kind: "", category: "" }, { host: "", name: "" }); return [...g.near, ...g.rest].map((e) => e.id); };
    expect(ids("cle")).toEqual([2, 4]);  // « clé SSH », « Clé Hetzner »
    expect(ids("lea")).toEqual([4]);
    expect(ids("192.168")).toEqual([2]);
    expect(ids("serveurs root")).toEqual([1]);
    expect(ids("rien de tel")).toEqual([]);
  });

  it("filtre par sorte et par catégorie, celles qu'on te partage à part", () => {
    expect(pickEntries(ALL, { q: "", kind: "ssh", category: "" }, NEAR).rest.map((e) => e.id)).toEqual([2]);
    const cats = pickCategories(ALL);
    expect(cats.map((c) => [c.key, c.name, c.count])).toEqual([["c3", "Serveurs", 2], ["c0", "Sans catégorie", 1], ["recues", "Partagées avec toi", 1]]);
    const got = pickEntries(ALL, { q: "", kind: "", category: "recues" }, NEAR);
    expect([...got.near, ...got.rest].map((e) => e.id)).toEqual([4]);
  });

  it("ne fait un compte que d'une entrée qui porte un identifiant d'un mot (ADR 0342)", () => {
    expect(hasLogin(entry({ login: " root " }))).toBe(true);
    expect(hasLogin(entry({ login: "" }))).toBe(false);  // une clé sans identifiant : il s'ajoute dans le coffre
    expect(hasLogin(entry({ login: "Adrien Moreau" }))).toBe(false);
  });

  it("le champ montre l'entrée, sa sorte et son identifiant ; avant que le coffre soit lu, ce que dit le serveur", () => {
    const html = entryField([], 7, 'data-a="entry"', "root");
    expect(html).toContain('data-a="entry" value="7"');
    expect(html).toContain("Une entrée du coffre (n° 7)</b><small><code>root</code>");
    expect(entryField(ALL, 2, 'data-a="entry"')).toContain("<b>NAS · pi</b><small><code>pi</code> · clé SSH</small>");
    expect(entryField(ALL, 4, 'data-a="entry"')).toContain("sans identifiant</span> · clé d'API · de Léa Martin");
  });
});
