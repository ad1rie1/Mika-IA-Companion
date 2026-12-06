import { describe, expect, it, vi } from "vitest";
import { EMPTY_MIKA, withInnerState, withMood, type MikaState } from "./state";
import {
  faceOf,
  facetHtml,
  messageFace,
  facetsOf,
  percent,
  projectHtml,
  promiseHtml,
  startVrmWhenShown,
  statusLine,
  type MediaWatch,
} from "./view";

function mika(inner: object, mood?: object): MikaState {
  const s = withInnerState(EMPTY_MIKA, inner);
  return mood ? withMood(s, mood) : s;
}

describe("statusLine", () => {
  const working = mika({ sleep_phase: "awake" }, { emotion: "curious", emotion_intensity: 0.62 });

  it("dit son humeur — la pastille sans « éveillée »", () => {
    const line = statusLine(working, { link: "connected", typing: false });
    expect(line.full).toBe("éveillée · curieuse");
    expect(line.short).toBe("curieuse");
    expect(line.state).toBe("eveillee");
  });

  it("endormie : « dort », sans rien d'autre", () => {
    const asleep = mika({ sleep_phase: "light_sleep" });
    expect(statusLine(asleep, { link: "connected", typing: false })).toEqual({
      full: "dort",
      short: "dort",
      state: "dort",
    });
    expect(statusLine(mika({ sleep_phase: "rem" }), { link: "connected", typing: false }).short).toBe("dort · rêve");
  });

  it("elle écrit : « en train d'écrire… », avant son humeur", () => {
    const line = statusLine(working, { link: "connected", typing: true });
    expect(line.short).toBe("en train d'écrire… · curieuse");
    expect(line.state).toBe("ecrit");
  });

  it("un problème de lien passe avant tout", () => {
    expect(statusLine(working, { link: "offline", typing: true }).short).toBe("hors ligne");
    expect(statusLine(working, { link: "connecting", typing: false }).full).toBe("connexion…");
    expect(statusLine(working, { link: "unauthorized", typing: false }).short).toBe("session expirée");
  });

  it("une humeur légère ou neutre ne se dit pas ; rien d'autre : « éveillée »", () => {
    const calm = mika({ sleep_phase: "awake" }, { emotion: "happy", emotion_intensity: 0.1 });
    expect(statusLine(calm, { link: "connected", typing: false })).toMatchObject({ full: "éveillée", short: "éveillée" });
  });
});

describe("facetsOf", () => {
  it("le mélange, du plus fort au plus faible, quatre au plus, libellés français", () => {
    const s = mika({}, {
      emotion: "curious",
      emotion_intensity: 0.62,
      emotion_blend: [
        { emotion: "anxious", weight: 0.08 },
        { emotion: "curious", weight: 0.62 },
        { emotion: "thinking", weight: 0.22 },
        { emotion: "happy", weight: 0.41 },
        { emotion: "sad", weight: 0.05 },
        { emotion: "curious", weight: 0.3 },
      ],
    });
    expect(facetsOf(s.mood).map((f) => [f.label, f.value])).toEqual([
      ["Curieuse", 0.62],
      ["Contente", 0.41],
      ["Réfléchit…", 0.22],
      ["Anxieuse", 0.08],
    ]);
  });

  it("sans mélange, l'émotion seule ; sans humeur, rien", () => {
    expect(facetsOf(mika({}, { emotion: "sad", emotion_intensity: 0.5 }).mood)).toEqual([
      { emotion: "sad", label: "Triste", value: 0.5 },
    ]);
    expect(facetsOf(null)).toEqual([]);
    expect(facetsOf(mika({}, { emotion: "neutral", emotion_intensity: 0 }).mood)).toEqual([]);
  });

  it("percent arrondit et borne", () => {
    expect(percent(0.624)).toBe("62 %");
    expect(percent(1.4)).toBe("100 %");
    expect(percent(-1)).toBe("0 %");
  });
});

describe("faceOf", () => {
  const all = new Set(["neutral", "sleep", "thinking", "tired", "curious", "sad", "happy"]);

  it("endormie, puis elle écrit, puis son humeur marquée", () => {
    expect(faceOf(mika({ sleep_phase: "deep_sleep" }, { emotion: "happy", emotion_intensity: 0.9 }), true, all)).toEqual({
      portrait: "sleep",
      aura: "nuit",
      asleep: true,
    });
    expect(faceOf(mika({}, { emotion: "happy", emotion_intensity: 0.9 }), true, all).portrait).toBe("thinking");
    expect(faceOf(mika({}, { emotion: "curious", emotion_intensity: 0.6 }), false, all)).toEqual({
      portrait: "curious",
      aura: "crepuscule",
      asleep: false,
    });
    expect(faceOf(mika({}, { emotion: "sad", emotion_intensity: 0.6 }), false, all).aura).toBe("froide");
    expect(faceOf(mika({}, { emotion: "happy", emotion_intensity: 0.6 }), false, all).aura).toBe("chaude");
  });

  it("fatiguée : « tired », sauf une émotion forte", () => {
    expect(faceOf(mika({ energy: 0.2 }, { emotion: "happy", emotion_intensity: 0.3 }), false, all).portrait).toBe("tired");
    expect(faceOf(mika({ energy: 0.2 }, { emotion: "happy", emotion_intensity: 0.7 }), false, all).portrait).toBe("happy");
  });

  it("elle te salue : le portrait qui fait coucou, sauf endormie", () => {
    const waving = new Set([...all, "wave"]);
    expect(faceOf(mika({}, { emotion: "sad", emotion_intensity: 0.6 }), true, waving, true)).toEqual({
      portrait: "wave",
      aura: "chaude",
      asleep: false,
    });
    expect(faceOf(mika({ sleep_phase: "rem" }), false, waving, true).portrait).toBe("sleep");
    expect(faceOf(mika({}), false, all, true).portrait).toBe("neutral");
  });

  it("une humeur légère, ou un portrait absent, montre le neutre", () => {
    expect(faceOf(mika({}, { emotion: "happy", emotion_intensity: 0.1 }), false, all).portrait).toBe("neutral");
    expect(faceOf(mika({}, { emotion: "jealous", emotion_intensity: 0.8 }), false, all).portrait).toBe("neutral");
    // sans manifeste, on ne sait pas ce qui manque : l'humeur telle quelle
    expect(faceOf(mika({}, { emotion: "jealous", emotion_intensity: 0.8 }), false, null).portrait).toBe("jealous");
  });
});

describe("messageFace", () => {
  it("l'émotion d'un message assez marquée, sinon le neutre", () => {
    expect(messageFace("Sad", 0.7)).toBe("sad");
    expect(messageFace("sad", 0.1)).toBe("neutral");
    expect(messageFace("inconnue", 0.9)).toBe("neutral");
    expect(messageFace(undefined, undefined)).toBe("neutral");
  });
});

describe("les lignes de « Ce qu'elle fait » et de sa colonne du chat", () => {
  it("une facette : son nom échappé, sa barre et son nombre bornés de même", () => {
    expect(facetHtml({ emotion: "curious", label: "Curieuse <b>", value: 0.624 })).toBe(
      '<div class="facet"><span>Curieuse &lt;b&gt;</span><span class="bar"><i style="width:62%"></i></span><span class="num">62 %</span></div>',
    );
    expect(facetHtml({ emotion: "happy", label: "Contente", value: 1.4 })).toContain('style="width:100%"');
    expect(facetHtml({ emotion: "happy", label: "Contente", value: 1.4 })).toContain("100 %");
  });

  it("une promesse, échappée", () => {
    const html = promiseHtml("t'envoyer <la liste>");
    expect(html).toContain('<div class="sc-line">');
    expect(html).toContain("<span>t&#39;envoyer &lt;la liste&gt;</span>");
  });

  it("un projet : son statut en mots ; un statut inconnu n'a pas d'étiquette, jamais la clé anglaise", () => {
    expect(projectHtml({ title: "Labo de trading", status: "paused" })).toContain('Labo de trading <span class="tag">en pause</span>');
    expect(projectHtml({ title: "Site de rando", status: "active" })).toContain('<span class="tag">en cours</span>');
    const unknown = projectHtml({ title: "Le <grenier>", status: "archived" });
    expect(unknown).toContain("<span>Le &lt;grenier&gt;</span>");
    expect(unknown).not.toContain("tag");
    expect(unknown).not.toContain("archived");
    expect(projectHtml({ title: "Vide", status: "" })).not.toContain("tag");
  });
});

describe("sa VRM ne se charge que si son coin se voit", () => {
  /** Une requête média qu'on fait changer à la main. */
  function media(narrow: boolean): MediaWatch & { set(narrow: boolean): void; listeners: Set<() => void> } {
    const listeners = new Set<() => void>();
    const m = {
      matches: narrow,
      listeners,
      addEventListener: (_type: "change", fn: () => void) => listeners.add(fn),
      removeEventListener: (_type: "change", fn: () => void) => listeners.delete(fn),
      set(next: boolean) {
        m.matches = next;
        for (const fn of [...listeners]) fn();
      },
    };
    return m;
  }

  it("sur un grand écran, tout de suite", () => {
    const start = vi.fn();
    startVrmWhenShown("", media(false), start);
    expect(start).toHaveBeenCalledTimes(1);
  });

  it("sur un téléphone, rien ; la fenêtre élargie, une seule fois", () => {
    const start = vi.fn();
    const m = media(true);
    startVrmWhenShown("?theme=dark", m, start);
    expect(start).not.toHaveBeenCalled();
    m.set(true);
    expect(start).not.toHaveBeenCalled();
    m.set(false);
    expect(start).toHaveBeenCalledTimes(1);
    m.set(true);
    m.set(false);
    expect(start).toHaveBeenCalledTimes(1);
    expect(m.listeners.size).toBe(0);
  });

  it("?vrm=0 la coupe partout", () => {
    const start = vi.fn();
    const m = media(true);
    startVrmWhenShown("?vrm=0", media(false), start);
    startVrmWhenShown("?vrm=0", m, start);
    m.set(false);
    expect(start).not.toHaveBeenCalled();
  });
});
