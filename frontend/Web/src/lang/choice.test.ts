import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { speak } from "./tr";

const ORIGIN = "https://mika.example";
let kept: Map<string, string>;
/** Le module retient s'il a déjà entendu le serveur : chaque test en prend un neuf. */
let choice: typeof import("./choice");

beforeEach(async () => {
  kept = new Map();
  vi.stubGlobal("localStorage", { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v) });
  vi.resetModules();
  choice = await import("./choice");
});

afterEach(() => {
  vi.unstubAllGlobals();
  speak("fr");
});

const serverSays = (body: unknown) => {
  const asked = vi.fn(async () => new Response(JSON.stringify(body)));
  vi.stubGlobal("fetch", asked);
  return asked;
};

describe("la langue de la page", () => {
  it("la première fois, celle que dit le serveur, puis retenue", async () => {
    const asked = serverSays({ authenticated: false, language: "en" });
    expect(await choice.chosen(ORIGIN)).toBe("en");
    expect(await choice.chosen(ORIGIN)).toBe("en");
    expect(asked).toHaveBeenCalledTimes(1);
  });

  it("un serveur muet ou d'avant parle français", async () => {
    serverSays({ authenticated: false });
    expect(await choice.chosen(ORIGIN)).toBe("fr");
  });

  it("un serveur injoignable laisse la page s'ouvrir en français, sans le retenir", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("réseau"))));
    expect(await choice.chosen(ORIGIN)).toBe("fr");
    expect(kept.size).toBe(0);
  });
});

describe("le serveur a changé de langue", () => {
  it("au démarrage, la page se recharge une fois", () => {
    const reload = vi.fn();
    choice.heard("en", reload);
    expect(kept.get("mika-language")).toBe("en");
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("plus tard, elle attend la prochaine page", () => {
    const reload = vi.fn();
    choice.heard("fr", reload);
    choice.heard("en", reload);
    expect(kept.get("mika-language")).toBe("en");
    expect(reload).not.toHaveBeenCalled();
  });

  it("sans mémoire, jamais de rechargement en boucle", () => {
    vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => { throw new Error("plein"); } });
    const reload = vi.fn();
    choice.heard("en", reload);
    expect(reload).not.toHaveBeenCalled();
  });
});
