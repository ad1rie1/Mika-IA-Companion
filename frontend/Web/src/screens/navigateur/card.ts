/**
 * Dans le Chat, la carte de ce que Mika voudrait faire dans une page de ton navigateur (ADR 0402) : ce qu'elle
 * remplirait et où elle cliquerait, tel que le serveur l'écrit, montré d'emblée — c'est ça qu'on accorde.
 *
 * « Accorder 30 min » (la décision `trente`) laisse passer ses gestes sur ce site une demi-heure ; payer, envoyer,
 * publier, supprimer ou s'engager (`browser.sensitive`) ne l'offre jamais. « Tout accepter » ne décide aucune des deux.
 */
import { tr } from "../../lang/tr";
import { h } from "../../shell/dom";
import { ico } from "../../shell/icons";
import type { ApprovalCard } from "../../types";
import { acceptRefusal, cardControls, expiryLabel, isExpired, type ApprovalsState } from "../../ui/approvals";
import "../../styles/ecrans/navigateur.css";

const SENSITIVE = "browser.sensitive";

export function isBrowserCapability(capability: string | undefined): boolean {
  return capability === "browser.act" || capability === SENSITIVE;
}

export function browserApprovalCard(state: ApprovalsState, card: ApprovalCard, now: number, capability: string, choices: readonly string[] = []): string {
  const controls = cardControls(state, card, now);
  const refusal = acceptRefusal(card, now);
  const expiry = isExpired(card, now) ? "" : expiryLabel(card, now);
  const sensitive = capability === SENSITIVE;
  const thirty = !sensitive && choices.includes("trente");
  const meta = [
    sensitive ? tr("ce geste passe toujours par ta carte") : tr("Mika demande ton accord"),
    ...(expiry ? [`<span class="ap-exp">${h(expiry)}</span>`] : []),
    ...(controls.sending ? [tr("envoyé…")] : []),
  ].join(" · ");
  const accept = controls.accept ? "" : " disabled";
  return `<div class="approval bw-ap${sensitive ? " sensitive" : ""}${refusal ? " blocked" : ""}" data-card="${card.id}">
    <div class="ap-line">${ico(sensitive ? "shield" : "cursor")}<div class="ap-main"><b>${h(card.title)}</b><span class="ap-meta">${meta}</span>${refusal ? `<span class="ap-meta ap-ko">${h(refusal)}</span>` : ""}</div>
      <button class="btn sm" type="button" data-ap="refuse" data-id="${card.id}"${controls.refuse ? "" : " disabled"}>${tr`Refuser`}</button>${thirty
    ? `<button class="btn sm" type="button" data-ap="trente" data-id="${card.id}"${accept} title="${tr`Ses gestes sur ce site passent sans carte pendant 30 min, sauf payer, envoyer, publier, supprimer ou s'engager`}">${ico("clock", "sm")}${tr`Accorder 30 min`}</button>` : ""}
      <button class="btn sm primary" type="button" data-ap="accept" data-id="${card.id}"${accept}${refusal ? ` title="${h(refusal)}"` : ""}>${ico("check", "sm")}${tr`Accorder`}</button></div>
    <pre class="ap-raw">${h(card.text || tr("(rien à montrer)"))}</pre></div>`;
}
