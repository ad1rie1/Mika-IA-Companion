/**
 * Les serveurs dans le chat (ADR 0333 ; la maquette validée `maquette/ecrans/serveurs-ailleurs.js`) : les cartes
 * d'accord du bastion (`bastion.run`, `bastion.sensitive`) arrivent par la trame `approvals` comme toutes les autres
 * et se décident par leurs seuls boutons. La même carte est dans le terminal (une commande qui passe par ta session) :
 * y répondre à un endroit suffit.
 *
 * « Accorder 30 min » (la décision `trente`) laisse passer ses commandes sur la machine une demi-heure ; une commande
 * sensible ne l'offre jamais (ADR 0333) — la carte ne le montre que si sa trame le propose (`choices`). « Tout
 * accepter » ne décide jamais une carte du bastion : seul le propriétaire de la machine, carte par carte.
 *
 * Une commande à taper dans ton shell (`op: "taper"`, le chat du terminal, ADR 0343) a les mots de sa carte du
 * terminal (`strandView.ts::typedCard`) : elle la tape à ton invite, « Taper la commande », jamais « 30 min ».
 */
import { tr } from "../../lang/tr";
import { h } from "../../shell/dom";
import { ico } from "../../shell/icons";
import type { ApprovalCard } from "../../types";
import { acceptRefusal, cardControls, expiryLabel, isExpired, type ApprovalsState } from "../../ui/approvals";

const BASTION_CAPABILITIES = ["bastion.run", "bastion.sensitive"];

export function isBastionCapability(capability: string | undefined): boolean {
  return !!capability && BASTION_CAPABILITIES.includes(capability);
}

/** Le titre que le serveur écrit (« Mika voudrait lancer … sur … ») ; la commande, en code, est dans « Voir exactement
 *  ce qui partira ». */
export function bastionApprovalCard(state: ApprovalsState, card: ApprovalCard, now: number, open: boolean, capability: string,
  choices: readonly string[] = [], op = ""): string {
  const controls = cardControls(state, card, now);
  const refusal = acceptRefusal(card, now);
  const expiry = isExpired(card, now) ? "" : expiryLabel(card, now);
  const sensitive = capability === "bastion.sensitive";
  const typed = op === "taper";
  const thirty = !sensitive && !typed && choices.includes("trente");
  const meta = [
    sensitive ? tr("commande sensible : toujours sur ta carte") : typed ? tr("à taper dans ton shell, à ton invite") : tr("Mika demande ton accord"),
    ...(expiry ? [`<span class="ap-exp">${h(expiry)}</span>`] : []),
    ...(controls.sending ? [tr("envoyé…")] : []),
  ].join(" · ");
  const help = typed
    ? tr`Elle la tape à ton invite, comme si c'était toi, puis lit la sortie sur ton écran. Tu la vois s'écrire dans ton terminal ; l'enregistrement marque ses frappes « Mika ». ${sensitive
      ? tr("C'est une commande sensible : « Tout accepter » ne la laisse jamais passer seule.")
      : tr("« Tout accepter », dans le terminal, laisse partir les suivantes sans carte, sauf les commandes sensibles.")} La même carte est dans ton terminal : y répondre suffit.`
    : sensitive
    ? tr("C'est une commande sensible : elle passe toujours par ta carte, même quand Mika est « Seule » sur la machine et même pendant 30 min accordées.")
    : tr`Elle part par le serveur de Mika, sur son propre canal ; par ta session ouverte, à côté de ton shell, sans rien taper dans le tien. La même carte est dans ton terminal : y répondre suffit.${thirty ? tr(" « Accorder 30 min » laisse passer ses commandes sur cette machine pendant 30 min, sauf les commandes sensibles.") : ""}`;
  return `<div class="approval sv-chat-ap${refusal ? " blocked" : ""}" data-card="${card.id}">
    <div class="ap-line">${ico("shield")}<div class="ap-main"><b>${h(card.title)}</b><span class="ap-meta">${meta}</span>${refusal ? `<span class="ap-meta ap-ko">${h(refusal)}</span>` : ""}</div>
      <button class="btn sm" type="button" data-ap="refuse" data-id="${card.id}"${controls.refuse ? "" : " disabled"}>${tr`Refuser`}</button>${thirty
    ? `<button class="btn sm" type="button" data-ap="trente" data-id="${card.id}"${controls.accept ? "" : " disabled"} title="${tr`Ses commandes sur cette machine passent sans carte pendant 30 min, sauf les commandes sensibles`}">${ico("clock", "sm")}${tr`Accorder 30 min`}</button>` : ""}
      <button class="btn sm primary" type="button" data-ap="accept" data-id="${card.id}"${controls.accept ? "" : " disabled"}${refusal ? ` title="${h(refusal)}"` : ""}>${typed ? tr`${ico("terminal", "sm")}Taper la commande` : tr`${ico("check", "sm")}Accorder`}</button></div>
    <details class="ap-more" data-ap-more="${card.id}"${open ? " open" : ""}><summary>${ico("chev-right", "xs")}${typed ? tr("Voir exactement ce qu'elle tapera") : tr("Voir exactement ce qui partira")}</summary>
      <pre class="ap-raw">${h(card.text || tr("(rien à montrer)"))}</pre>
      <p class="ap-help">${tr`${h(help)} Seuls ces boutons décident : un « oui » tapé dans la conversation ne vaut pas accord.`}</p></details></div>`;
}
