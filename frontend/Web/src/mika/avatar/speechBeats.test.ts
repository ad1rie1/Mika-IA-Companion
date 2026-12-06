import { describe, expect, it } from "vitest";
import { cues, plan, type BeatKind } from "./speechBeats";

const last = <T>(list: readonly T[]): T => list[list.length - 1];

/** Les temps forts de la parole, extraits de phrases françaises (jumeau de `SpeechBeatsTest.kt`). */

/** Chaque temps fort, avec le mot (ou la ponctuation) sur lequel il tombe. */
const kinds = (text: string): [string, BeatKind][] => plan(text).map((b) => [text.slice(b.at).split(/[\s,]/)[0], b.kind]);

const beatOn = (text: string, word: string, kind: BeatKind): boolean =>
  plan(text).some((b) => b.kind === kind && text.startsWith(word, b.at));

describe("temps forts de la parole", () => {
  it("une question se ferme sur son dernier mot, une affirmation d'un hochement", () => {
    expect(last(kinds("Tu vas bien ?"))).toEqual(["bien", "question"]);
    expect(last(kinds("Je suis rentrée tard."))).toEqual(["tard.", "final"]);
    expect(last(kinds("C'est génial !"))).toEqual(["génial", "emphasis"]);
    expect(last(kinds("Je ne sais pas…"))).toEqual(["pas…", "trail"]);
    expect(last(kinds("Je ne sais pas..."))).toEqual(["pas...", "trail"]);
    // Une espace insécable devant le point d'interrogation, un saut de ligne final : la même question.
    expect(last(kinds("Tu viens ce soir\u00A0?\n"))).toEqual(["soir", "question"]);
  });

  it("la pause tombe sur la virgule même, et l'accent sur le mot qui ferme le groupe", () => {
    const text = "Franchement mardi, demain soir ça me va.";
    const pause = plan(text).find((b) => b.kind === "pause")!;
    expect(text[pause.at]).toBe(",");
    expect(beatOn(text, "mardi", "stress")).toBe(true);
  });

  it("la typographie française : une espace insécable devant le point-virgule ne cache pas la pause", () => {
    const text = "Franchement mardi\u00A0; demain soir ça me va.";
    const pause = plan(text).find((b) => b.kind === "pause")!;
    expect(text[pause.at]).toBe(";");
    expect(beatOn(text, "mardi", "stress")).toBe(true);
  });

  it("elle insiste sur les capitales, les mots entre étoiles et les intensifs", () => {
    const text = "Non mais c'est TROP bien, et vraiment *magique* quoi.";
    const emphasized = plan(text)
      .filter((b) => b.kind === "emphasis")
      .map((b) => {
        const re = /\p{L}+/gu;
        re.lastIndex = b.at;
        return re.exec(text)![0];
      });
    expect(emphasized).toEqual(expect.arrayContaining(["TROP", "vraiment", "magique"]));
    // Le temps fort d'un *mot* tombe sur sa première lettre, pas sur l'étoile.
    const magique = plan(text).find((b) => text.startsWith("magique", b.at))!;
    expect(text[magique.at - 1]).toBe("*");
  });

  it("jamais de temps fort dans un jeton de prosodie, et les indices restent ceux du texte complet", () => {
    const text = "[SIGH] Bon. [PAUSE:400] On y va ?";
    const beats = plan(text);
    for (const b of beats) {
      expect(text.slice(b.at)).not.toMatch(/^[A-Z_]+[:\]]/);
      expect(text[b.at]).toMatch(/^[\p{L},]$/u);
    }
    expect(text.startsWith("va", last(beats).at)).toBe(true);
  });

  it("un jeton en minuscules n'est pas lu comme un mot", () => {
    const text = "[sigh] Bon, [breath] on y va.";
    for (const b of plan(text)) {
      expect(b.at >= 0 && b.at <= 5, `${b.at}`).toBe(false);
      expect(b.at >= 12 && b.at <= 19, `${b.at}`).toBe(false);
    }
  });

  it("un crochet en minuscules qui n'est pas un jeton de la voix reste du texte", () => {
    expect(plan("[note] Bon.").some((b) => b.at === 1)).toBe(true);
  });

  it("une longue proposition bouge encore : jamais plus de 36 caractères sans ponctuation du corps", () => {
    const text =
      "Je me disais que les longues soirées passées à regarder les étoiles depuis le balcon étaient précieuses.";
    const at = plan(text).map((b) => b.at);
    for (let i = 1; i < at.length; i++) expect(at[i] - at[i - 1], `${at[i - 1]} → ${at[i]}`).toBeLessThanOrEqual(36);
    expect(at.length).toBeGreaterThanOrEqual(4);
  });

  it("trié, un seul temps fort par position", () => {
    const beats = plan("Coucou ! Tu sais, j'ai repensé à tout ça. Et toi ?");
    for (let i = 1; i < beats.length; i++) expect(beats[i].at).toBeGreaterThan(beats[i - 1].at);
  });

  it("une proposition commence par une prise d'air ; une phrase d'un mot garde plutôt son battement de fin", () => {
    const text = "Bon. Alors, on y va ? Oui.";
    const starts = plan(text)
      .filter((b) => b.kind === "phrase_start")
      .map((b) => b.at);
    expect(starts).toEqual([text.indexOf("Alors")]);
    // « Bon. » et « Oui. » tiennent en un mot : leur battement de fin l'emporte sur la prise d'air au même caractère.
    expect(beatOn(text, "Bon", "final")).toBe(true);
  });

  it("rien à ponctuer dans un texte vide ou fait de jetons", () => {
    expect(plan("")).toEqual([]);
    expect(plan("   ")).toEqual([]);
    expect(plan("[SIGH] [PAUSE:300]")).toEqual([]);
    expect(plan("…?!")).toEqual([]);
  });

  it("les jetons de prosodie sont repérés à leur crochet, sans égard à la casse ; une pause n'en est pas un", () => {
    const text = "[SIGH] Bon. [breath] On y va [PAUSE:400] ? [Laugh]";
    expect(cues(text)).toEqual([
      { at: 0, kind: "sigh" },
      { at: text.indexOf("[breath]"), kind: "breath" },
      { at: text.indexOf("[Laugh]"), kind: "laugh" },
    ]);
  });
});
