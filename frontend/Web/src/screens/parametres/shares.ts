/**
 * Paramètres › Partages (ADR 0188) : ce que tu partages — tes boîtes, tes comptes Teams, tes services, tes entrées du
 * coffre, tes machines — avec qui et à quel niveau, ce qu'on te partage, et « Partager… ». Seul le propriétaire
 * partage, et seulement avec une personne qui a un compte (`app/me/sharing.py`).
 */
import { tr } from "../../lang/tr";
import { setShare, type GivenShare, type ShareKind } from "../../api/shares";
import { h } from "../../shell/dom";
import { toast } from "../../shell/float";
import { ico, type IconName } from "../../shell/icons";
import { confirmModal, personAvatar, toastFailure } from "../../shared/kit";
import type { Host, Page } from "../../shared/settings";
import { openShareModal, shareables, shareWords, whatLabel } from "../../shared/sharing";
import * as store from "../../shared/store";

const KIND_ICONS: Record<ShareKind, IconName> = { mail: "mail", teams: "teams", mcp: "server", agenda: "agenda", coffre: "key", serveurs: "server" };

function subOf(kind: ShareKind, key: string): string {
  return shareables().find((s) => s.kind === kind && s.key === key)?.sub ?? "";
}

/** Où s'ouvre un partage du coffre (ADR 0329) : l'entrée dans le Coffre — la tienne sur son onglet Partages, celle
 *  qu'on te partage dans « Partagées avec moi » ; une catégorie, sa vue (la tienne) ou « Partagées avec moi ». */
export function vaultOpenOf(key: string, mine: boolean): string {
  const m = /^(entree|categorie):(\d{1,18})$/.exec(key);
  if (!m) return "#coffre";
  if (m[1] === "entree") return mine ? `#coffre/tout/${m[2]}/partages` : `#coffre/recus/${m[2]}`;
  return mine ? `#coffre/cat-${m[2]}` : "#coffre/recus";
}

/** Où s'ouvre une machine partagée (ADR 0331) : sa fiche dans Serveurs — la tienne sur son onglet Accès, où ses
 *  partages se règlent. */
export function machineOpenOf(key: string, mine: boolean): string {
  const m = /^machine:(\d{1,18})$/.exec(key);
  if (!m) return "#serveurs/machines";
  return mine ? `#serveurs/machines/${m[1]}/acces` : `#serveurs/machines/${m[1]}`;
}

/** Où s'ouvre ce qu'on te partage : une boîte dans Mail, un compte dans Teams, un service sur sa fiche (Paramètres ›
 *  Services MCP, « Partagé avec toi »), une entrée du coffre dans « Partagées avec moi », une machine sur sa fiche. */
export function openOf(kind: ShareKind, key: string): string {
  if (kind === "agenda") return "#agenda/semaine";
  if (kind === "coffre") return vaultOpenOf(key, false);
  if (kind === "serveurs") return machineOpenOf(key, false);
  return kind === "mail" ? "#mail/messages" : kind === "teams" ? "#teams/discussions" : `#parametres/mcp/${encodeURIComponent(key)}`;
}

async function withdraw(s: GivenShare, host: Host): Promise<void> {
  const yes = await confirmModal({
    title: tr("Retirer ce partage"),
    text: tr`${s.name} ne verra plus « ${s.title} » dans son Mika, et Mika ne s'en servira plus pour elle ou lui.`,
    ok: tr("Retirer"),
    danger: true,
  });
  if (!yes) return;
  try {
    const done = await setShare(s.kind, s.key, s.person, "");
    toast(done.message || tr("Partage retiré."), { ico: "x" });
    await host.reload(store.shares, store.boxes, store.teamsAccounts, store.services, store.rights);
  } catch (err) {
    toastFailure(err);
  }
}

// ── La page ──────────────────────────────────────────────────────────

function givenTable(given: readonly GivenShare[]): string {
  if (!given.length) {
    return `<p class="small muted share-none">${tr`Tu ne partages rien pour l'instant. « Partager… » ouvre une de tes boîtes, un de tes comptes Teams ou un de tes services à une personne qui a un compte.`}</p>`;
  }
  return `<table class="tbl"><thead><tr><th>${tr`Quoi`}</th><th>${tr`Avec`}</th><th>${tr`Ce que la personne peut`}</th><th></th></tr></thead><tbody>${given
    .map((s, i) => {
      const sub = subOf(s.kind, s.key);
      return `<tr><td><div class="row">${ico(KIND_ICONS[s.kind], "sm")}<div><b>${h(whatLabel(s.kind, s.title, s.key))}</b>${sub ? `<div class="tiny muted">${h(sub)}</div>` : ""}</div></div></td>
        <td><div class="row">${personAvatar(s.name, "sm")}${h(s.name)}</div></td><td><span class="tag accent">${h(s.level_label || shareWords(s.level))}</span></td>
        <td class="actions">${s.kind === "coffre" || s.kind === "serveurs" ? `<a class="btn xs ghost" href="${h(s.kind === "coffre" ? vaultOpenOf(s.key, true) : machineOpenOf(s.key, true))}">${tr`Ouvrir`}</a> ` : ""}<button class="btn xs" type="button" data-act="share-edit" data-i="${i}">${tr`Modifier`}</button> <button class="btn xs ghost danger" type="button" data-act="share-remove" data-i="${i}">${tr`Retirer`}</button></td></tr>`;
    })
    .join("")}</tbody></table>`;
}

function receivedTable(): string {
  const received = store.shares.value?.received ?? [];
  if (!received.length) return `<p class="small muted share-none">${tr`Personne ne te partage rien pour l'instant.`}</p>`;
  return `<table class="tbl"><thead><tr><th>${tr`Quoi`}</th><th>${tr`De`}</th><th>${tr`Ce que tu peux`}</th><th></th></tr></thead><tbody>${received
    .map((s) => `<tr><td><div class="row">${ico(KIND_ICONS[s.kind], "sm")}<b>${h(whatLabel(s.kind, s.title, s.key))}</b></div></td>
      <td><div class="row">${personAvatar(s.owner_name, "sm")}${h(s.owner_name)}</div></td><td><span class="tag">${h(s.level_label || shareWords(s.level))}</span></td>
      <td class="actions"><a class="btn xs" href="${openOf(s.kind, s.key)}">${tr`Ouvrir`}</a></td></tr>`)
    .join("")}</tbody></table>`;
}

export const sharesPage: Page = {
  id: "partages",
  needs: () => [store.shares],
  extras: () => [store.boxes, store.teamsAccounts, store.services],
  view() {
    const given = store.shares.value?.given ?? [];
    const received = store.shares.value?.received ?? [];
    return `<div class="set-page">
      <p class="lede">${tr`Ce que tu partages apparaît dans le Mika de la personne, à son nom : elle le voit dans son propre Mika. Mika ne lui en dit pas plus que ce que tu ouvres, et tu retires un partage quand tu veux.`}</p>
      <div><h2 class="section-title">${tr`Ce que tu partages`} <span class="cnt">${given.length}</span></h2>${givenTable(given)}</div>
      <div><h2 class="section-title shared-title">${tr`Partagé avec toi`} <span class="cnt">${received.length}</span></h2>${receivedTable()}</div>
    </div>`;
  },
  actions: () => `<button class="btn primary" type="button" data-act="share-new">${ico("user-plus", "sm")}<span class="lbl">${tr`Partager…`}</span></button>`,
  act(name, el, _item, host) {
    const given = store.shares.value?.given ?? [];
    const s = given[Number(el.dataset.i)];
    if (name === "share-new") void openShareModal(host);
    else if (name === "share-edit" && s) void openShareModal(host, { kind: s.kind, key: s.key, person: s.person, level: s.level, title: s.title, name: s.name, levels: s.levels });
    else if (name === "share-remove" && s) void withdraw(s, host);
  },
};
