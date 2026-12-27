import { describe, expect, it } from "vitest";
import { handFrame, type HandEvent } from "../../api/browser";
import { closeWhy, endWords, held, keyEvent, pictureOf, placed, press, queued, siteName, TEXT_MAX, toPage, typed, WHOLE, zoomed, ZOOM_MAX, type Pressed } from "./hand";

const STAGE = { width: 1000, height: 500 };
const PAGE = { width: 1280, height: 800 };
const key = (more: Partial<Pressed>): Pressed => ({ key: "a", code: "KeyQ", keyCode: 65, altKey: false, ctrlKey: false, metaKey: false, shiftKey: false, ...more });

describe("la main sur un onglet : l'image, la vue, les gestes (ADR 0402)", () => {
  it("une image se lit avec l'onglet, la taille de la page et son numéro", () => {
    const raw = new ArrayBuffer(14);
    const v = new DataView(raw);
    v.setUint32(0, 70_000), v.setUint16(4, 1280), v.setUint16(6, 720), v.setUint32(8, 9), v.setUint8(12, 0xff), v.setUint8(13, 0xd8);
    expect(pictureOf(raw)).toMatchObject({ tab: 70_000, width: 1280, height: 720, seq: 9 });
    expect([...pictureOf(raw)!.jpeg]).toEqual([0xff, 0xd8]);
    expect(pictureOf(new ArrayBuffer(12))).toBeNull();
    expect(pictureOf(new ArrayBuffer(20))).toBeNull(); // une page sans taille
  });

  it("un point de l'écran tombe au même endroit dans la page, zoomée ou non", () => {
    const at = placed(STAGE, PAGE, WHOLE); // 0,625 : 800 × 500, au milieu
    expect(at).toEqual({ scale: 0.625, left: 100, top: 0 });
    expect(toPage(STAGE, PAGE, WHOLE, 100, 0)).toEqual({ x: 0, y: 0 });
    expect(toPage(STAGE, PAGE, WHOLE, 500, 250)).toEqual({ x: 640, y: 400 });
    expect(toPage(STAGE, PAGE, WHOLE, 40, 250)).toBeNull();
    const view = zoomed(STAGE, PAGE, WHOLE, 3, 300, 200);
    const before = toPage(STAGE, PAGE, WHOLE, 300, 200)!;
    const after = toPage(STAGE, PAGE, view, 300, 200)!;
    expect(Math.abs(before.x - after.x) + Math.abs(before.y - after.y)).toBeLessThan(0.5); // ce qui était sous les doigts y reste
  });

  it("la vue ne perd pas la page, et ne zoome ni en dessous du tout ni sans fin", () => {
    expect(held(STAGE, PAGE, { zoom: 1, x: 900, y: -900 })).toEqual(WHOLE);
    const far = held(STAGE, PAGE, { zoom: 2, x: 9_999, y: -9_999 });
    expect(far).toEqual({ zoom: 2, x: 300, y: -250 });
    expect(zoomed(STAGE, PAGE, WHOLE, 0.1, 0, 0).zoom).toBe(1);
    expect(zoomed(STAGE, PAGE, WHOLE, 100, 0, 0).zoom).toBe(ZOOM_MAX);
  });

  it("une lettre part en lettre, AltGr compris ; un raccourci garde ses touches", () => {
    expect(keyEvent(key({}), true)).toEqual({ t: "key", down: true, key: "a", code: "KeyQ", vk: 65, text: "a", m: 0 });
    expect(keyEvent(key({}), false)).toMatchObject({ down: false, text: "" });
    const at = keyEvent(key({ key: "@", ctrlKey: true, altKey: true, getModifierState: (n) => n === "AltGraph" }), true);
    expect(at).toMatchObject({ key: "@", text: "@", m: 0 });
    expect(keyEvent(key({ ctrlKey: true }), true)).toMatchObject({ text: "", m: 2 });
    expect(keyEvent(key({ key: "Enter", keyCode: 13 }), true)).toMatchObject({ text: "\r" });
    expect(keyEvent(key({ key: "A", shiftKey: true }), true)).toMatchObject({ text: "A", m: 8 });
  });

  it("un accent en cours, coller, ou fermer l'onglet ne partent pas à la page", () => {
    for (const not of [{ key: "Dead" }, { isComposing: true }, { key: "v", ctrlKey: true }, { key: "W", metaKey: true }]) expect(keyEvent(key(not), true)).toBeNull();
  });

  it("un texte long part en morceaux ; une touche entière s'enfonce et se relâche", () => {
    expect(typed("x".repeat(TEXT_MAX + 1)).map((e) => (e.t === "text" ? e.text.length : 0))).toEqual([TEXT_MAX, 1]);
    expect(typed("")).toEqual([]);
    expect(press("Enter").map((e) => e.t === "key" && [e.down, e.text])).toEqual([[true, "\r"], [false, ""]]);
  });

  it("deux passages de souris de suite n'en font qu'un, jamais par-dessus un clic", () => {
    const move = (x: number, b = 0): HandEvent => ({ t: "move", x, y: 0, b, n: 1, m: 0 });
    const down: HandEvent = { t: "down", x: 2, y: 0, b: 1, n: 1, m: 0 };
    expect([move(1), move(2), down, move(3, 1), move(4, 1)].reduce(queued, [])).toEqual([move(2), down, move(4, 1)]);
    const wheel = (dy: number): HandEvent => ({ t: "wheel", x: 0, y: 0, dx: 0, dy, m: 0 });
    expect([wheel(40), wheel(60)].reduce(queued, [])).toEqual([wheel(100)]);
  });

  it("chaque fin a ses mots, et dit si on peut reprendre", () => {
    const whys = ["away", "left", "paused", "tab", "taken", "closed", "cancelled", "signed_out", "insecure", "cut", "failed"];
    expect(new Set(whys.map((w) => endWords(w).text)).size).toBe(whys.length);
    expect(endWords("signed_out").again).toBe(false);
    expect(endWords("jamais vu").text).toBe(endWords("failed").text);
    expect([4401, 4403, 1006].map(closeWhy)).toEqual(["signed_out", "insecure", "cut"]);
  });

  it("une trame qu'on ne connaît pas s'ignore", () => {
    expect(handFrame('{"type":"holding","tab":12,"url":"https://a.fr/","title":"A","tabs":[{"tab":12,"title":"A"}]}')).toMatchObject({ tab: 12, title: "A" });
    expect(handFrame('{"type":"end","why":"left"}')).toEqual({ type: "end", why: "left" });
    for (const raw of ["", "3", "null", '{"type":"holding"}', '{"type":"demain"}']) expect(handFrame(raw)).toBeNull();
    expect(siteName("https://www.boutique.fr/x")).toBe("boutique.fr");
    expect(siteName("about:blank")).toBe("");
  });
});
