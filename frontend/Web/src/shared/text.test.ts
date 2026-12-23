import { afterEach, describe, expect, it } from "vitest";
import { speak } from "../lang/tr";
import { sizeLabel, thousands } from "./text";

afterEach(() => speak("fr"));

describe("les petites formes d'un texte", () => {
  it("sizeLabel", () => {
    expect(sizeLabel(212 * 1024)).toBe("212 Ko");
    expect(sizeLabel(1.8 * 1024 * 1024)).toBe("1,8 Mo");
    expect(sizeLabel(undefined)).toBe("");
    expect(sizeLabel(812)).toBe("812 o");
    speak("en", { "{0} o": "{0} B" });
    expect(sizeLabel(812)).toBe("812 B");
  });

  it("les milliers, séparés d'une espace fine", () => {
    expect(thousands(999)).toBe("999");
    expect(thousands(1234567)).toBe("1\u202f234\u202f567");
  });
});
