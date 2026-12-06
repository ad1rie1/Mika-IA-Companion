import { describe, expect, it } from "vitest";
import {
  BubbleReveal,
  splitBubbles,
  spokenBubbles,
  TYPING_MAX_MS,
  TYPING_MIN_MS,
  typingDelayMs,
} from "../bubbles";
import { stripProsody } from "../chatSync";

/** Des minuteurs qu'on avance à la main. */
function manualTimers() {
  const pending = new Map<number, { fn: () => void; ms: number }>();
  let next = 1;
  return {
    pending,
    set(fn: () => void, ms: number) {
      pending.set(next, { fn, ms });
      return next++;
    },
    clear(handle: number) {
      pending.delete(handle);
    },
    /** Déclenche le seul minuteur en attente, et rend son délai. */
    fire(): number {
      const [handle, t] = [...pending.entries()][0];
      pending.delete(handle);
      t.fn();
      return t.ms;
    },
  };
}

describe("splitBubbles", () => {
  it("cuts on a blank line, never on a single line break", () => {
    expect(splitBubbles("c'est quoi comme réunion ?\n\nen tout cas, bon courage")).toEqual([
      "c'est quoi comme réunion ?",
      "en tout cas, bon courage",
    ]);
    expect(splitBubbles("une ligne\nla suite")).toEqual(["une ligne\nla suite"]);
    expect(splitBubbles("  un  \n \n\n  deux ")).toEqual(["un", "deux"]);
  });
});

describe("typingDelayMs", () => {
  it("grows with the bubble and stays bounded", () => {
    expect(typingDelayMs("ok")).toBe(TYPING_MIN_MS);
    expect(typingDelayMs("x".repeat(40))).toBeGreaterThan(typingDelayMs("x".repeat(10)));
    expect(typingDelayMs("x".repeat(500))).toBe(TYPING_MAX_MS);
  });
});

describe("BubbleReveal", () => {
  it("shows the first bubble, then each next one after the time to type it", () => {
    const timers = manualTimers();
    const steps: boolean[] = [];
    const reveal = new BubbleReveal<string>((done) => steps.push(done), timers);
    reveal.start("r1", "c'est quoi comme réunion ?\n\npourquoi elle te donne tellement envie ?\n\nen tout cas, bon courage");
    expect(reveal.shown("r1", 3)).toBe(1);
    expect(reveal.shown("autre", 2)).toBe(2); // une autre réponse : tout
    expect(timers.fire()).toBe(typingDelayMs("pourquoi elle te donne tellement envie ?"));
    expect(reveal.shown("r1", 3)).toBe(2);
    timers.fire();
    expect(reveal.shown("r1", 3)).toBe(3);
    expect(steps).toEqual([false, true]);
    expect(reveal.writing).toBe(false);
    expect(timers.pending.size).toBe(0);
  });

  it("a single bubble does not wait, and a new reply shows what was left at once", () => {
    const timers = manualTimers();
    const steps: boolean[] = [];
    const reveal = new BubbleReveal<string>((done) => steps.push(done), timers);
    reveal.start("r1", "juste ça");
    expect(reveal.writing).toBe(false);
    expect(timers.pending.size).toBe(0);
    reveal.start("r2", "un\n\ndeux");
    reveal.start("r3", "trois");
    expect(reveal.shown("r2", 2)).toBe(2);
    expect(steps).toEqual([true]);
    expect(timers.pending.size).toBe(0);
  });
});

describe("spokenBubbles", () => {
  it("chaque bulle qu'elle dit, lisible et avec ses jetons de voix", () => {
    expect(spokenBubbles("Ah [LAUGH] oui !\n\n[SIGH]\n\nBon, d'accord.", false)).toEqual([
      { kind: "say", text: "Ah oui!", raw: "Ah [LAUGH] oui !", inner: false },
      { kind: "say", text: "Bon, d'accord.", raw: "[SIGH] Bon, d'accord.", inner: false },
    ]);
    expect(spokenBubbles("", true)).toEqual([]);
    expect(spokenBubbles(undefined, false)).toEqual([]);
  });

  it("une bulle dite par bulle montrée, même quand une ligne de jetons seuls coupe le texte", () => {
    for (const raw of ["A\n[LAUGH]\nB", "A\n\n[LAUGH]\n\nB", "un\n\ndeux\n[SIGH]", "[LAUGH]\nAh oui"]) {
      const said = spokenBubbles(raw, false);
      expect(said.map((c) => (c.kind === "say" ? c.text : ""))).toEqual(splitBubbles(stripProsody(raw)));
    }
    expect(spokenBubbles("A\n[LAUGH]\nB", false)[1]).toMatchObject({ raw: "[LAUGH] B" });
    expect(spokenBubbles("un\n\ndeux\n[SIGH]", false)[1]).toMatchObject({ raw: "deux [SIGH]" });
  });
});

describe("BubbleReveal, à son rythme", () => {
  it("la bulle suivante attend le temps qu'on lui donne, connaissant la précédente", () => {
    const timers = manualTimers();
    const seen: Array<[string, string]> = [];
    const reveal = new BubbleReveal<string>(() => {}, timers, (bubble, previous) => {
      seen.push([bubble, previous]);
      return 5000;
    });
    reveal.start("r", "un\n\ndeux");
    expect(timers.fire()).toBe(5000);
    expect(seen).toEqual([["deux", "un"]]);
  });
});
