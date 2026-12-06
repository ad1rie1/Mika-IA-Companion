import { describe, expect, it } from "vitest";
import { frames, phonemes, PHONEMES, spellNumber, spokenLength, type Frame } from "./frenchVisemes";

const last = <T>(list: readonly T[]): T => list[list.length - 1];

/** Le passage graphème → phonème → visème (jumeau de `FrenchVisemesTest.kt`), cas pour cas. */

const phon = (text: string): string => phonemes(text).map((t) => t.ph).join(" ");
const visemes = (f: Frame[]): string[] => f.filter((x) => x.viseme !== "sil").map((x) => x.viseme);
const totalMs = (f: Frame[]): number => f.reduce((s, x) => s + x.duration, 0);
const collapsed = (text: string): number => text.replace(/\s+/g, " ").length;

describe("texte français vers visèmes", () => {
  it("graphème vers phonème", () => {
    const cases: [string, string][] = [
      ["eau", "o"],
      ["oiseau", "w a z o"],
      ["champagne", "S a~ p a J"],
      ["ils mangent", "i l m a~ Z"],
      ["beaucoup", "b o k u"],
      ["qu'est-ce que", "k E s @ k @"],
      ["Mika", "m i k a"],
      ["bonjour tout le monde", "b o~ Z u R t u l @ m o~ d"],
      ["c'est", "s E"],
      ["aujourd'hui", "o Z u R d H i"],
      ["les enfants", "l e a~ f a~"],
      ["fille", "f i j"],
      ["ville", "v i l"],
      ["nation", "n a s j o~"],
      ["question", "k E s t j o~"],
      ["photo", "f o t o"],
      ["garçon", "g a R s o~"],
      ["guitare", "g i t a R"],
      ["taxi", "t a k s i"],
      ["homme", "o m"],
      ["une", "y n"],
      ["bien", "b j e~"],
      ["science", "s j a~ s"],
      ["pain", "p e~"],
      ["loin", "l w e~"],
      ["oui", "w i"],
      ["étaient", "e t E"],
      ["parlent", "p a R l"],
      ["souvent", "s u v a~"],
      ["manger", "m a~ Z e"],
      ["samedi", "s a m d i"],
      ["petit", "p @ t i"],
      ["SMS", "E s E m E s"],
    ];
    for (const [text, expected] of cases) expect(phon(text), text).toBe(expected);
  });

  it("les nombres sont lus en entier, comme une voix les dit", () => {
    expect(spellNumber("42")).toBe("quarante-deux");
    expect(spellNumber("71")).toBe("soixante et onze");
    expect(spellNumber("80")).toBe("quatre-vingts");
    expect(spellNumber("2026")).toBe("deux mille vingt-six");
    expect(spellNumber("0612")).toBe("zéro six un deux");
    expect(phon("42")).toBe("k a R a~ t d 2");
    expect(phon("2026")).toBe("d 2 m i l v e~ s i s");
    expect(phon("21")).toBe("v e~ e e~");
  });

  it("un digramme fait une forme de bouche, pas une par lettre", () => {
    // « eau » est une voyelle ; « qu » n'arrondit jamais les lèvres ; « gn » n'est pas un « g ».
    expect(visemes(frames("eau", 60))).toEqual(["oh"]);
    expect(visemes(frames("qu'est-ce que", 60))).not.toContain("ou");
    expect(visemes(frames("champagne", 60))).toEqual(["CH", "aa", "PP", "aa", "nn"]);
  });

  it("les lettres muettes ne font aucune forme", () => {
    // « ils mangent » finit sur le « g » ; « les » ne siffle pas.
    expect(last(visemes(frames("ils mangent", 60)))).toBe("CH");
    expect(visemes(frames("les", 60))).toEqual(["nn", "E"]);
  });

  it("les bilabiales ferment les lèvres, les labiodentales mordent", () => {
    for (const word of ["papa", "beaucoup", "maman", "bonjour"]) expect(visemes(frames(word, 60))[0], word).toBe("PP");
    expect(visemes(frames("photo", 60))[0]).toBe("FF");
    expect(visemes(frames("vous", 60))[0]).toBe("FF");
    const closure = frames("papa", 60).find((f) => f.viseme === "PP");
    expect(closure?.weight).toBe(1);
  });

  it("les voyelles durent plus que les consonnes", () => {
    const f = frames("papa", 60);
    const pp = f.filter((x) => x.viseme === "PP").map((x) => x.duration);
    const aa = f.filter((x) => x.viseme === "aa").map((x) => x.duration);
    expect(Math.min(...aa)).toBeGreaterThan(Math.max(...pp) * 1.5);
    for (const [ph, p] of Object.entries(PHONEMES)) {
      if (p.vowel && ph !== "@") expect(p.length, ph).toBeGreaterThan(0.85);
      if (!p.vowel) expect(p.length, ph).toBeLessThan(0.7);
    }
  });

  it("chaque trame garde l'index d'ORIGINE de ce qu'elle articule, dans l'ordre", () => {
    const text = "Mika,  tu as vu l'oiseau ? Beaucoup d'eau — vraiment !";
    const start = 120;
    const f = frames(text, 60, start);
    let last = -1;
    for (const x of f) {
      expect(x.charOffset).toBeGreaterThanOrEqual(start);
      expect(x.charOffset).toBeLessThan(start + text.length);
      expect(x.charOffset).toBeGreaterThanOrEqual(last);
      last = x.charOffset;
      const ch = text[x.charOffset - start];
      // Une forme se pose sur une lettre ; une pause sur une ponctuation ; un blanc sur un blanc.
      if (x.viseme !== "sil") expect(ch).toMatch(/^\p{L}$/u);
      else if (x.gap) expect(ch).toMatch(/^[\s«»"()]$/);
      else expect(".,;:!?…—–").toContain(ch);
    }
    // Le « eau » de « oiseau » est une trame, ancrée sur son « e ».
    const oiseau = text.indexOf("oiseau");
    expect(f.find((x) => x.charOffset === start + oiseau + 3)?.viseme).toBe("oh");
    expect(f.some((x) => x.charOffset === start + oiseau + 4)).toBe(false);
    // Sans position, chaque trame le dit.
    expect(frames(text, 60).every((x) => x.charOffset === -1)).toBe(true);
  });

  it("un segment dure msPerChar fois sa longueur, blancs repliés", () => {
    const texts = [
      "bonjour tout le monde",
      "Mika,  tu es là ?",
      "qu'est-ce que tu fais ce soir",
      "  ils mangent des pommes… ",
      "« Hmm » (pff) !",
      "*vraiment* ?",
      "eau",
      "...",
    ];
    for (const text of texts) {
      for (const ms of [30, 60, 75]) expect(totalMs(frames(text, ms, 0)), text).toBeCloseTo(ms * collapsed(text), 6);
      expect(spokenLength(text), text).toBe(collapsed(text));
    }
  });

  it("un nombre dure le temps de sa forme dite", () => {
    // « 2026 » se lit « deux mille vingt-six » : 20 caractères de voix.
    expect(spokenLength("en 2026")).toBe(3 + "deux mille vingt-six".length);
    expect(totalMs(frames("en 2026", 60, 0))).toBeCloseTo(60 * spokenLength("en 2026"), 6);
    const digits = frames("en 2026", 60, 10).filter((x) => x.charOffset >= 13);
    expect(digits.length).toBeGreaterThan(6);
    expect(digits.every((x) => x.charOffset < 17)).toBe(true);
  });

  it("une ponctuation ferme la bouche, un blanc la fait seulement glisser", () => {
    const f = frames("Mika, tu es là ?", 60, 0);
    const comma = f.find((x) => x.charOffset === 4)!;
    expect(comma.viseme).toBe("sil");
    expect(comma.gap).toBe(false);
    const blank = f.find((x) => x.charOffset === 5)!;
    expect(blank.gap).toBe(true);
    expect(blank.duration).toBeLessThan(60);
  });

  it("un astérisque de Markdown ne se dit pas, il glisse comme un blanc", () => {
    const f = frames("*oui*", 60, 0);
    expect(visemes(f)).toEqual(["ou", "ih"]);
    for (const at of [0, 4]) {
      const star = f.find((x) => x.charOffset === at)!;
      expect(star.viseme).toBe("sil");
      expect(star.gap).toBe(true);
    }
  });

  it("un e décomposé reste une lettre, à l'index de sa base", () => {
    // « été » écrit e + accent combinant : une seule lettre, un seul [e].
    const decomposed = "e\u0301te\u0301";
    expect(decomposed.length).toBe(5);
    expect(phon(decomposed)).toBe(phon("été"));
    expect(frames(decomposed, 60, 0).every((x) => x.charOffset !== 1 && x.charOffset !== 4)).toBe(true);
  });

  it("un mot qui porte le nom d'une propriété d'objet se dit comme un autre", () => {
    expect(phon("constructor")).not.toBe("");
    expect(phon("toString hasOwnProperty")).not.toBe("");
  });
});
