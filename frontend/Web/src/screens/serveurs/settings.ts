/**
 * Paramètres › Serveurs (ADR 0331–0334 ; la maquette validée `maquette/ecrans/serveurs-ailleurs.js`) : ce qui vaut pour
 * toutes tes machines, lu par `GET /api/moi/serveurs/reglages`. Trois sous-onglets :
 *
 * - **Clés SSH** : tes clés du coffre (le nom, le type, l'empreinte, les comptes qui s'en servent) ; copier la clé
 *   publique, l'ouvrir au coffre ; en générer une (Ed25519 ou RSA 4096, une phrase de passe au choix) ou en importer
 *   une. Ni la clé privée ni sa phrase de passe n'y paraissent.
 * - **Commandes sensibles** : la liste de départ, **en lecture** — l'opérateur la règle dans la console — et ce que
 *   chacune de tes machines y ajoute et en retire, chaque machine menant à sa fiche › Accès, où l'on ajoute et retire.
 * - **Garde** : combien de temps sessions, commandes et écrans se gardent, et le réseau local par la route serveur,
 *   **en lecture** (réglés par l'opérateur) ; ce qui ne s'enregistre jamais ; la place que prennent tes machines.
 *
 * La maquette proposait de retirer un motif de la liste de départ et de régler la garde ici : les décisions les ont
 * laissés à l'opérateur (ADR 0334, lot C2).
 */
import { type ServersSettings, type SshKeyLine } from "../../api/servers";
import { h } from "../../shell/dom";
import { toast } from "../../shell/float";
import { ico } from "../../shell/icons";
import { copyText, dateWords } from "../../shared/kit";
import { row, subTabs, type Host, type Page } from "../../shared/settings";
import * as store from "../../shared/store";
import { sshTypeWords } from "../coffre/view";
import { KEY_INSECURE_SAID, openGenerateKey, openImportKey } from "./dialogs";
import { bytesWords, machineHash } from "./words";

const PAGE = "serveurs";

function settings(): ServersSettings | null {
  return store.serversSettings.value;
}

/** Une durée de garde en mots, comme les choix de la console : « 2 ans », « 1 an », « 6 mois », « 90 jours ». */
export function keepWords(days: number): string {
  if (days >= 365 && days % 365 === 0) return days === 365 ? "1 an" : `${days / 365} ans`;
  if (days >= 150 && days % 30 === 0) return `${days / 30} mois`;
  return days === 1 ? "1 jour" : `${days} jours`;
}

/** Une section de la page sans la grille du kit : son corps porte la sienne (la maquette). */
function block(title: string, body: string, sub: string, active: string, aside = ""): string {
  return `<section class="set-sec" data-sous="${sub}"${active === sub ? "" : " hidden"}><div class="set-sec-head"><h2>${h(title)}</h2>${aside ? `<div class="ph-actions">${aside}</div>` : ""}</div>${body}</section>`;
}

/** Le bandeau d'une connexion non sûre : ni import ni phrase de passe d'ici. */
export function insecureKeys(): string {
  return `<div class="sv-alert warn sv-insecure" role="status">${ico("lock", "sm")}<div class="grow"><span class="small">${h(KEY_INSECURE_SAID)} Générer une clé sans phrase de passe reste permis : elle naît sur le serveur.</span></div></div>`;
}

/** Importer et Générer : en http hors du réseau local, « Importer » est coupé — aucune clé privée ne part d'ici (le
 *  coffre la refuserait, mais une fois passée en clair). */
export function keysAside(secure: boolean): string {
  return `<button class="btn sm" type="button" data-act="sv-import"${secure ? "" : ` disabled title="${h(KEY_INSECURE_SAID)}"`}>${ico("upload", "sm")}Importer</button><button class="btn sm primary" type="button" data-act="sv-generate">${ico("plus", "sm")}Générer une clé SSH</button>`;
}

function keyType(k: SshKeyLine): string {
  return sshTypeWords(k.public_key.trim().split(/\s+/)[0] || "");
}

function keyRow(k: SshKeyLine, now: number): string {
  const type = keyType(k);
  return `<div class="sv-key-row"><span class="cf-av" style="--c:var(--cf-ardoise)">${ico("terminal", "sm")}</span>
    <div class="sv-key-main"><div class="row wrap"><b>${h(k.name)}</b>${type ? `<span class="tag">${h(type)}</span>` : ""}${k.has_passphrase ? '<span class="tag">phrase de passe</span>' : ""}</div>
      <span class="mono small text-2 sv-key-fp">${h(k.fingerprint)}</span><small class="muted">rangée le ${h(dateWords(k.created, now))}</small></div>
    <div class="sv-key-use">${k.used_by.length ? k.used_by.map((u) => `<a class="sv-key-m" href="${machineHash(u.machine.id, "acces")}">${ico("server", "xs")}<b>${h(u.machine.name)}</b><span class="muted">${h(u.account.user)}</span></a>`).join("") : '<span class="small muted">aucun compte ne s\'en sert</span>'}</div>
    <div class="sv-key-act"><button class="btn xs" type="button" data-act="sv-copy-pub" data-entry="${k.entry}">${ico("copy", "xs")}Clé publique</button><a class="btn xs ghost" href="#coffre/tout/${k.entry}">${ico("key", "xs")}Coffre</a></div></div>`;
}

function keysMarkup(s: ServersSettings): string {
  const now = Date.now();
  const list = s.ssh_keys.length
    ? `<div class="sv-keys">${s.ssh_keys.map((k) => keyRow(k, now)).join("")}</div>`
    : '<p class="small muted">Aucune clé SSH dans ton coffre. Génère-en une ici, ou en déclarant une machine.</p>';
  return `${list}<p class="small muted sv-p">${ico("lock", "xs")}La clé privée est générée sur le serveur et scellée dans ton coffre ; elle n'en sort jamais. Une clé importée y est rangée de même, puis s'efface de ton navigateur.</p>`;
}

/** La liste de départ, et ce que chacune de tes machines y ajoute ou en retire (`by_machine`). */
export function sensitiveMarkup(s: ServersSettings): string {
  const chips = s.sensitive.map((x) => `<span class="sv-sens-c" title="${h(x.why)}"><code>${h(x.label)}</code><small>${h(x.why)}</small></span>`).join("");
  const added = s.by_machine.length
    ? `<div class="sv-sens-m">${s.by_machine.map((a) => `<div><a href="${machineHash(a.machine.id, "acces")}">${ico("server", "xs")}${h(a.machine.name)}</a>${a.added.map((p) => `<span class="sv-sens-c ici" title="${h(p.why || "ajoutée pour cette machine")}"><code>${h(p.pattern)}</code><small>${h(p.why || "ajoutée")}</small></span>`).join("")}${a.removed.map((r) => `<span class="sv-sens-c off" title="${h(r.why || "retirée de la liste de départ pour cette machine")}"><code>${h(r.label)}</code><small>retirée ici</small></span>`).join("")}</div>`).join("")}</div>`
    : '<span class="small muted">Aucune de tes machines n\'en ajoute ni n\'en retire.</span>';
  return `<div class="set-grid two">${row("Toujours sur ton accord", "Une commande qui en contient un passe par ta carte, même quand Mika est « Seule » sur la machine, et même pendant 30 min accordées. C'est un filet, pas une garantie : la vraie limite est le compte que tu lui donnes.",
    `<div class="sv-sens-l">${chips || '<span class="small muted">La liste de départ est vide.</span>'}</div><p class="small muted sv-p">${ico("lock", "xs")}La liste de départ est réglée par l'opérateur, dans la console. Une machine en ajoute ou en retire dans sa fiche › Accès.</p>`)}
    ${row("Ajoutées ou retirées par machine", "Elles s'ajoutent à la liste, ou s'en retirent, pour une machine seulement, dans sa fiche › Accès.", added)}</div>`;
}

/** La place que prennent tes machines, comme la maquette : « Aujourd'hui : 214 sessions · 38 écrans · 41 Mo ». */
export function footprintWords(f: ServersSettings["footprint"]): string {
  const n = (count: number, one: string, many: string): string => `${count.toLocaleString("fr-FR")} ${count > 1 ? many : one}`;
  return `Aujourd'hui : ${n(f.sessions, "session", "sessions")} · ${n(f.screens, "écran", "écrans")} · ${bytesWords(f.screens_bytes + f.rows_bytes)}`;
}

function keepMarkup(s: ServersSettings): string {
  const value = (text: string) => `<span class="sv-garde-v"><b>${h(text)}</b><small class="muted">réglé par l'opérateur</small></span>`;
  return `<div class="set-grid two">${row("Sessions et commandes", "Qui, quelle machine, quel compte, par où, d'où, quand ; chaque commande, son code et sa sortie masquée.", value(keepWords(s.keep.sessions_days)))}
    ${row("Écrans enregistrés", "Ce qu'a affiché un terminal, pour le relire dans le lecteur. Le plus lourd : il se garde moins longtemps.", value(keepWords(s.keep.screens_days)))}
    ${row("Ce qui ne s'enregistre jamais", "", '<ul class="sv-jamais"><li>tes frappes&nbsp;: un mot de passe tapé à la main n\'y est pas&nbsp;;</li><li>la valeur d\'une injection&nbsp;: seulement le nom de l\'entrée&nbsp;;</li><li>un secret dans une sortie&nbsp;: le masque le remplace par ⟦masqué⟧.</li></ul>')}
    ${row("Où c'est gardé", "Sur ce serveur, avec ses sauvegardes. Quand une personne est oubliée, ses machines et leurs sessions s'effacent.", `<span class="small text-2">${footprintWords(s.footprint)}</span>`)}
    ${s.local ? row("Le réseau local", "Une adresse privée ou locale, jointe par le serveur de Mika (pas par un rebond).", value(s.local.label)) : ""}</div>`;
}

function view(_item: string | null, host: Host): string {
  const s = settings();
  if (!s) return "";
  const active = host.sub(PAGE, "cles");
  const subs = [["cles", `Clés SSH (${s.ssh_keys.length})`], ["sensibles", "Commandes sensibles"], ["garde", "Garde"]] as const;
  const aside = keysAside(s.secure);
  return `<div class="set-page sv-set">
    <p class="lede">Ce qui vaut pour toutes tes machines. Chaque machine se règle dans sa fiche (Serveurs › une machine › Accès) : ses comptes, ses routes, ses partages, ce que Mika peut y faire.</p>
    ${s.secure ? "" : `<div class="sv-strip">${insecureKeys()}</div>`}
    ${subTabs(PAGE, subs, active)}
    ${block("Clés SSH", keysMarkup(s), "cles", active, aside)}
    ${block("Commandes sensibles", sensitiveMarkup(s), "sensibles", active)}
    ${block("Ce que le bastion garde", keepMarkup(s), "garde", active)}
    <p class="small muted sv-p">Plus tard : les relais (« Mika relaie »), une app installée sur un poste pour ouvrir un réseau au serveur.</p>
  </div>`;
}

export const serversPage: Page = {
  id: PAGE,
  needs: () => [store.serversSettings],
  view,
  actions: () => `<a class="btn" href="#serveurs/machines">${ico("server", "sm")}<span class="lbl">Les machines</span></a>`,
  act(name, el, _item, host) {
    const secure = settings()?.secure ?? false;
    if (name === "sv-generate") openGenerateKey({ secure, done: () => void host.reload(store.serversSettings) });
    else if (name === "sv-import") openImportKey({ secure, done: () => void host.reload(store.serversSettings) });
    else if (name === "sv-copy-pub") {
      const k = settings()?.ssh_keys.find((x) => x.entry === Number(el.dataset.entry));
      if (!k) return;
      void copyText(k.public_key).then((ok) => toast(ok ? `Clé publique de « ${k.name} » copiée` : "Le navigateur n'a pas permis de copier.", { ico: ok ? "copy" : "alert" }));
    }
  },
  search: () => [
    { group: "Paramètres", title: "Serveurs", sub: "clés SSH, commandes sensibles, garde", icon: "server", route: "#parametres/serveurs" },
    { group: "Paramètres", title: "Générer une clé SSH", sub: "Serveurs", icon: "terminal", route: "#parametres/serveurs/+generer" },
  ],
};
