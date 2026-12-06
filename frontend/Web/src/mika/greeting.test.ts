import { describe, expect, it } from "vitest";
import { allowedGreeting, greetingAfter } from "./greeting";
import { EMPTY_MIKA, withInnerState, withMood, type MikaState } from "./state";

const at = (y: number, mo: number, d: number, h: number, mi = 0) => new Date(y, mo - 1, d, h, mi).getTime();

function mika(inner: Record<string, unknown> = {}, mood?: { emotion: string; emotion_intensity: number }): MikaState {
  const s = withInnerState(EMPTY_MIKA, { sleep_phase: "awake", person_scope: false, ...inner });
  return mood ? withMood(s, mood) : s;
}

describe("ses retrouvailles, à la mesure de l'absence (greeting.ts, jumeau d'AvatarDirector.greeting)", () => {
  it("jamais vue : un coucou ; revenue tout de suite : rien", () => {
    expect(greetingAfter(null, at(2026, 12, 6, 10))).toBe("wave");
    expect(greetingAfter(at(2026, 12, 6, 10), at(2026, 12, 6, 10, 15))).toBe("none");
  });

  it("une absence de quelques heures dans la même demi-journée : un hochement", () => {
    expect(greetingAfter(at(2026, 12, 6, 14), at(2026, 12, 6, 15))).toBe("nod");
    expect(greetingAfter(at(2026, 12, 6, 13), at(2026, 12, 6, 23, 30))).toBe("nod");
  });

  it("après sa nuit, un coucou ; la nuit compte avec la veille au soir", () => {
    expect(greetingAfter(at(2026, 12, 5, 23), at(2026, 12, 6, 9))).toBe("wave");
    expect(greetingAfter(at(2026, 12, 6, 1), at(2026, 12, 6, 9))).toBe("wave");
    expect(greetingAfter(at(2026, 12, 6, 1), at(2026, 12, 6, 4))).toBe("nod");
  });

  it("une horloge qui recule se lit comme une absence nulle", () => {
    expect(greetingAfter(at(2026, 12, 6, 12), at(2026, 12, 6, 9))).toBe("none");
  });
});

describe("le salut que son humeur permet", () => {
  it("blessée ou fâchée, pas de coucou joyeux : un hochement", () => {
    expect(allowedGreeting("wave", mika({}, { emotion: "angry", emotion_intensity: 0.6 }))).toBe("nod");
    expect(allowedGreeting("wave", mika({}, { emotion: "angry", emotion_intensity: 0.2 }))).toBe("wave");
    expect(allowedGreeting("wave", mika({}, { emotion: "happy", emotion_intensity: 0.9 }))).toBe("wave");
  });

  it("fatiguée, le coucou se réduit au hochement ; endormie, rien", () => {
    expect(allowedGreeting("wave", mika({ energy: 0.2 }))).toBe("nod");
    expect(allowedGreeting("nod", mika({ sleep_phase: "rem" }))).toBe("none");
  });
});
