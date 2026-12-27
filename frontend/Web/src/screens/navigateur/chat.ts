/**
 * Dans le Chat, ce qui arrête Mika dans ton navigateur (ADR 0402) : ses cartes (`stuck.ts`) au-dessus du champ, tenues à
 * jour par le direct. « C'est fait » le lui dit dans la conversation : elle relit alors l'onglet.
 */
import { tr } from "../../lang/tr";
import { Freshness, live, OneAtATime } from "../../live/live";
import { $, on } from "../../shell/dom";
import * as store from "../../shared/store";
import { stuckAct, stuckMarkup } from "./stuck";

export class BrowserCards {
  private painted = "";
  private readonly reading = new OneAtATime(async () => {
    await store.browser.load(true);
    this.paint();
  });
  private readonly fresh: Freshness;

  constructor(private readonly body: () => HTMLElement | null, private readonly say: (text: string) => void, shown: () => boolean) {
    this.fresh = new Freshness(shown, () => void this.reading.run());
    live.onChange("navigateur", () => this.fresh.touch(() => void this.reading.run()));
  }

  mount(section: HTMLElement): void {
    on(section, '[data-act^="browser-"]', "click", (_e, el) => {
      stuckAct(el.dataset.act ?? "", el, () => this.paint(), () => this.say(tr("C'est fait de mon côté dans le navigateur, tu peux continuer.")));
    });
  }

  /** Après chaque dessin du Chat, ou une lecture. `whole` : la zone est neuve. */
  paint(whole = false): void {
    const zone = this.body() ? $("[data-browser-stuck]", this.body()!) : null;
    if (!zone) return;
    if (whole) this.fresh.back();
    const html = stuckMarkup(store.browser.value, Date.now());
    if (!whole && html === this.painted) return;
    this.painted = html;
    zone.innerHTML = html;
    zone.hidden = !html;
  }
}
