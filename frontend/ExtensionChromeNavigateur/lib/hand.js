/*
 * La main de la personne sur un onglet, sans navigateur (ADR 0402) : une image de l'onglet telle qu'elle part à Mika, et
 * un geste reçu, tel que Chrome le rejoue dans la page. Pur : chargé dans le service, et par les tests sous Node.
 */
(function (root, factory) {
  const node = typeof module === "object" && module && module.exports;
  const api = factory();
  if (node) module.exports = api;
  else root.MikaHand = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const HEADER = 12;
  const BUTTONS = ["none", "left", "middle", "right"];
  /** Les boutons tenus, tels que Chrome les compte (un masque), par notre numéro. */
  const HELD = [0, 1, 4, 2];

  /** Une image : l'onglet, la largeur et la hauteur de la page (px), son numéro, puis le JPEG. Grand-boutiste. */
  function pack(tab, seq, width, height, base64) {
    const raw = atob(base64);
    const out = new Uint8Array(HEADER + raw.length);
    const view = new DataView(out.buffer);
    view.setUint32(0, tab);
    view.setUint16(4, Math.min(65535, Math.max(1, Math.round(width))));
    view.setUint16(6, Math.min(65535, Math.max(1, Math.round(height))));
    view.setUint32(8, seq);
    for (let i = 0; i < raw.length; i += 1) out[HEADER + i] = raw.charCodeAt(i);
    return out;
  }

  /** Un geste de la personne → la commande de Chrome (`[nom, paramètres]`), ou `null`. */
  function command(e) {
    const at = { x: Number(e.x), y: Number(e.y), modifiers: Number(e.m) || 0 };
    const b = BUTTONS[e.b] ? e.b : 0;
    switch (e.t) {
      case "down": return ["Input.dispatchMouseEvent", { ...at, type: "mousePressed", button: BUTTONS[b || 1],
        buttons: HELD[b || 1], clickCount: Number(e.n) || 1 }];
      case "up": return ["Input.dispatchMouseEvent", { ...at, type: "mouseReleased", button: BUTTONS[b || 1], buttons: 0,
        clickCount: Number(e.n) || 1 }];
      case "move": return ["Input.dispatchMouseEvent", { ...at, type: "mouseMoved", button: BUTTONS[b], buttons: HELD[b] }];
      case "wheel": return ["Input.dispatchMouseEvent", { ...at, type: "mouseWheel", deltaX: Number(e.dx) || 0,
        deltaY: Number(e.dy) || 0 }];
      case "key": {
        const key = { key: String(e.key), code: String(e.code || ""), windowsVirtualKeyCode: Number(e.vk) || 0,
          modifiers: at.modifiers };
        if (!e.down) return ["Input.dispatchKeyEvent", { ...key, type: "keyUp" }];
        return ["Input.dispatchKeyEvent", e.text ? { ...key, type: "keyDown", text: String(e.text), unmodifiedText: String(e.text) }
          : { ...key, type: "rawKeyDown" }];
      }
      case "text": return ["Input.insertText", { text: String(e.text || "") }];
      default: return null;
    }
  }

  return { HEADER: HEADER, pack: pack, command: command };
});
