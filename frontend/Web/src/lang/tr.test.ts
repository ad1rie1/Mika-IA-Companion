import { afterEach, describe, expect, it } from "vitest";
import { clauses, decimal, fill, keyOf, labelled, locale, many, percent, quoted, speak, tr, trc } from "./tr";

afterEach(() => speak("fr"));

describe("en français, le code dit tout", () => {
  it("rend chaque texte tel quel, ses valeurs à leur place", () => {
    expect(tr("Envoyer")).toBe("Envoyer");
    expect(tr`Répondre à ${"Léa"}`).toBe("Répondre à Léa");
    expect(trc("itinéraire", "Consignes")).toBe("Consignes");
    expect(trc("boîte partagée", "{0} {1}", "Atelier", "de Léa")).toBe("Atelier de Léa");
  });

  it("accorde et ponctue à la française", () => {
    expect([0, 1, 2].map(many)).toEqual([false, false, true]);
    expect(decimal("4.8")).toBe("4,8");
    expect(percent(0.6)).toBe("60 %");
    expect(quoted("Pro")).toBe("« Pro »");
    expect(labelled("Étape", "en cours")).toBe("Étape : en cours");
    expect(clauses(["un", "deux"])).toBe("un ; deux");
    expect(locale()).toBe("fr-FR");
  });
});

describe("en anglais, le catalogue", () => {
  it("traduit par la phrase entière, ses valeurs où elle veut", () => {
    speak("en", { Envoyer: "Send", "{0} de {1}": "{1}'s {0}" });
    expect(tr("Envoyer")).toBe("Send");
    expect(tr`${"agenda"} de ${"Léa"}`).toBe("Léa's agenda");
  });

  it("garde les blancs du bord, et lit ceux du milieu comme une espace", () => {
    speak("en", { "un texte long": "a long text" });
    expect(tr(" un texte\n    long ")).toBe(" a long text ");
    expect(keyOf("  un\n  texte ")).toBe("un texte");
  });

  it("sans traduction, le français plutôt que rien", () => {
    speak("en", {});
    expect(tr("Envoyer")).toBe("Envoyer");
    expect(tr`Répondre à ${"Léa"}`).toBe("Répondre à Léa");
    expect(trc("case", "Seule")).toBe("Seule");
  });

  it("départage un mot à deux sens par son contexte", () => {
    speak("en", { Seule: "On her own", "case|Seule": "Yes" });
    expect([tr("Seule"), trc("case", "Seule")]).toEqual(["On her own", "Yes"]);
  });

  it("une valeur qui ressemble à un trou reste une valeur", () => {
    speak("en", { "« {0} » dans {1}": "“{0}” in {1}" });
    expect(tr`« ${"{1}"} » dans ${"Mail"}`).toBe("“{1}” in Mail");
  });

  it("accorde et ponctue à l'anglaise", () => {
    speak("en");
    expect([0, 1, 2].map(many)).toEqual([true, false, true]);
    expect(decimal("4.8")).toBe("4.8");
    expect(percent(0.6)).toBe("60%");
    expect(quoted("Pro")).toBe("“Pro”");
    expect(labelled("Step", "under way")).toBe("Step: under way");
    expect(clauses(["one", "two"])).toBe("one; two");
    expect(locale()).toBe("en-GB");
  });
});

describe("fill choisit un mot d'après une valeur", () => {
  it("d'après son nombre, espaces des milliers et balises compris", () => {
    const phrase = "{0} {0#box|boxes}";
    expect(fill(phrase, ["0"])).toBe("0 boxes");
    expect(fill(phrase, ["1"])).toBe("1 box");
    expect(fill(phrase, ["1 234"])).toBe("1 234 boxes");
    expect(fill(phrase, ["<b>1</b>"])).toBe("<b>1</b> box");
  });

  it("selon qu'elle dit quelque chose ou rien", () => {
    expect(fill("{0} repl{1?ies|y}", ["2", "s"])).toBe("2 replies");
    expect(fill("{0} repl{1?ies|y}", ["1", ""])).toBe("1 reply");
  });
});
