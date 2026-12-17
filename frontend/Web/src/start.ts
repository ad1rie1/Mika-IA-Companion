/**
 * Le tout début : choisir la langue, la poser, puis charger l'application. `main.ts` s'importe après, jamais en tête :
 * ses écrans calculent leurs libellés à leur chargement, dans la langue posée à ce moment-là.
 */
import { chosen, phrasesOf } from "./lang/choice";
import { language, speak, tr } from "./lang/tr";
import { API_BASE } from "./network/origin";
// les styles ne disent rien : ils partent avec la page, l'application les trouve posés
import "./styles/base.css";
import "./styles/chat.css";
import "./styles/ecrans/projets.css";
import "./styles/ecrans/outils.css";
import "./styles/ecrans/mail.css";
import "./styles/ecrans/teams.css";
import "./styles/ecrans/telephone.css";
import "./styles/ecrans/contacts.css";
import "./styles/ecrans/carte.css";
import "./styles/ecrans/parametres.css";
import "./styles/ecrans/agenda.css";
import "./styles/ecrans/apps.css";
import "./styles/ecrans/coffre.css";
import "./styles/ecrans/serveurs.css";
import "./styles/ecrans/serveurs-chat.css";
import "./styles/app.css";

/** Les textes écrits dans `index.html`, en français : la page existe avant l'application. */
function dress(doc: Document): void {
  doc.documentElement.lang = language();
  const say = (selector: string, attribute: string, text: string) => doc.querySelector(selector)?.setAttribute(attribute, text);
  say("#state-card", "aria-label", tr("Ce qu'elle fait"));
  say(".palette", "aria-label", tr("Rechercher partout"));
  say("#palette-q", "aria-label", tr("Rechercher partout"));
  say("#palette-q", "placeholder", tr("Un écran, un réglage, un message, un fil de travail…"));
  doc.querySelector(".palette-input .kbd")!.textContent = tr("Échap");
}

async function start(): Promise<void> {
  const to = await chosen(API_BASE);
  speak(to, await phrasesOf(to));
  dress(document);
  await import("./main");
}

void start();
