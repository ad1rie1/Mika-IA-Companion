/*
 * Ce que Mika fait dans une page, une fois accordé : écrire dans un champ, choisir, cocher, puis cliquer. Injecté après
 * `snapshot.js`, dans le même monde isolé, avec ses repères.
 *
 * - **Décrire, puis faire.** `describe` dit ce que chaque geste toucherait, sans rien toucher : c'est ce que la personne
 *   accorde. `fulfil` ne part que si la page est la même (son jeton : ce document, cette adresse) et chaque élément
 *   aussi ; sinon rien n'est fait.
 * - **Jamais un secret** : un mot de passe, un code reçu, une carte bancaire ne se remplissent pas d'ici.
 * - **Un seul clic, le dernier geste** : `press`, à part, une fois tout le reste en place.
 */
(function (root) {
  "use strict";
  const page = root.MikaPage;
  if (page.describe) return; // déjà dans ce document

  const { refs, kindOf, labelOf, secret, checked, flat, plain, big } = page.parts;
  const LABEL_MAX = 160, NOW_MAX = 200, NEAR_MAX = 600, TRIES = 4, TRY_MS = 500;
  const FITS = { fill: ["field"], enter: ["field"], choose: ["select"], check: ["checkbox", "radio"], uncheck: ["checkbox"],
    click: ["link", "button"] };
  const LAST = new Set(["click", "enter"]);
  /** Les champs dont le navigateur refuse une valeur mal écrite, en la vidant. */
  const TYPED = /^(date|time|month|week|datetime-local|number|range|color)$/;
  /** Un choix dans une liste, un onglet, une case d'un calendrier : pas un bouton. */
  const PICKED = /^(option|tab|treeitem|gridcell)$/i;
  const TILLS = /(^|\.)(stripe\.com|adyen\.com|paypal\.com|braintreegateway\.com|checkout\.com|payplug\.com|mollie\.com|klarna\.com|worldline-solutions\.com|payzen\.eu|systempay\.fr|monetico-services\.com|squareup\.com)$/;

  const born = Array.from(crypto.getRandomValues(new Uint8Array(9)), (b) => b.toString(36).padStart(2, "0")).join("");

  /** Ce document, à cette adresse : l'un ou l'autre changé, le jeton change. */
  function token() {
    let h = 0x811c9dc5;
    for (const c of location.href) h = Math.imul(h ^ c.codePointAt(0), 0x01000193) >>> 0;
    return born + h.toString(36);
  }

  function off(el) {
    return Boolean(el.disabled || el.readOnly || el.getAttribute("aria-disabled") === "true" || el.closest("fieldset:disabled,[inert]"));
  }

  // ── ce que chaque geste toucherait ──

  function choice(el, said) {
    const all = Array.from(el.options || []).filter((o) => !o.disabled);
    const name = (o) => plain(flat(o.label || o.text, 200)), wanted = plain(flat(said, 200));
    const same = all.find((o) => name(o) === wanted) || all.find((o) => o.value === said);
    if (same || !wanted) return same || null;
    const near = all.filter((o) => name(o).includes(wanted));
    return near.length === 1 ? near[0] : null;
  }

  function accepts(el, value) {
    if (el.maxLength > 0 && value.length > el.maxLength) return false;
    if (el.tagName !== "INPUT") return true;
    if (/[\r\n]/.test(value)) return false;
    if (!TYPED.test(el.type) || !value) return true;
    const try_ = document.createElement("input");
    try_.type = el.type;
    try_.value = value;
    return try_.value !== "" && (el.type !== "color" && el.type !== "range" || try_.value === value.toLowerCase());
  }

  /** Le bouton par lequel « Entrée » enverrait ce champ. */
  function sender(el) {
    return el.form ? Array.from(el.form.elements).find((b) => (b.tagName === "BUTTON" && b.type === "submit")
      || (b.tagName === "INPUT" && /^(submit|image)$/.test(b.type))) || null : null;
  }

  function searches(el) {
    return el.type === "search" || /^(searchbox)$/i.test(el.getAttribute("role") || "") || Boolean(el.closest("[role=search],search"))
      || /^(q|query|search|recherche|s|keywords?)$/i.test(el.name || "");
  }

  function around(el) {
    const box = el.closest("form,dialog,[role=dialog],[role=alertdialog],[role=form]") || el.closest("section,article");
    return flat(box ? box.innerText : "", NEAR_MAX);
  }

  /** Ce qu'un geste toucherait, ou pourquoi il ne peut pas (`why`). `later` : d'autres gestes le précèdent, qui peuvent
   * l'allumer. */
  function look(step, later) {
    const el = refs.get(Number(step.ref)), said = String(step.value || "");
    if (!el || !el.isConnected) return { why: "ref" };
    if (secret(el)) return { why: "secret" };
    const kind = kindOf(el);
    if (!(FITS[step.do] || []).includes(kind)) return { why: "unfit" };
    if (off(el) && !(later && LAST.has(step.do) && !el.readOnly)) return { why: "off" };
    const out = { ref: Number(step.ref), do: step.do, kind: kind, label: labelOf(el, LABEL_MAX), value: "", now: "", to: "",
      near: "", send: "", search: false, long: false, pick: PICKED.test(el.getAttribute("role") || "") };
    if (step.do === "fill") {
      if (!accepts(el, said)) return { why: "value" };
      out.value = said;
      out.now = flat("value" in el ? el.value : el.innerText, NOW_MAX);
    } else if (step.do === "choose") {
      const option = choice(el, said);
      if (!option) return { why: "value" };
      out.value = flat(option.label || option.text, NOW_MAX);
      out.now = Array.from(el.selectedOptions).map((o) => flat(o.label || o.text, 60)).join(", ").slice(0, NOW_MAX);
    } else if (step.do === "enter") {
      const button = sender(el);
      out.send = button ? labelOf(button, LABEL_MAX) : "";
      out.search = searches(el);
      out.long = el.tagName === "TEXTAREA" || el.isContentEditable;
      out.near = around(el);
    } else if (step.do === "click") {
      const a = el.closest("a[href]");
      out.to = a && /^https?:$/.test(a.protocol) ? (a.host + a.pathname).slice(0, 300) : "";
      out.near = around(el);
    }
    return out;
  }

  /** La page demande-t-elle de payer : un champ de carte, le cadre d'un prestataire de paiement. */
  function pays() {
    const card = "input[autocomplete~=cc-number],input[name*=cardnumber i],input[id*=cardnumber i],input[id*=card-number i]";
    if (Array.from(document.querySelectorAll(card)).some((i) => big(i, 20, 8))) return true;
    return Array.from(document.querySelectorAll("iframe[src]")).some((f) => {
      try {
        return TILLS.test(new URL(f.src).hostname) && big(f, 40, 20);
      } catch (_) {
        return false;
      }
    });
  }

  function describe(args) {
    const steps = args.steps || [], out = [];
    const wall = page.read({ max: 500 }).wall;
    if (wall) return { wall: wall };
    for (let i = 0; i < steps.length; i += 1) {
      const got = look(steps[i], i > 0);
      if (got.why) return { why: got.why, step: i + 1 };
      out.push(got);
    }
    return { token: token(), url: location.href, title: flat(document.title, 200), language: document.documentElement.lang || "",
      pays: pays(), steps: out };
  }

  // ── le faire ──

  /** Laisser la page réagir à un geste. Une minuterie n'y convient pas : Chrome les freine derrière les autres onglets. */
  function breathe() {
    return new Promise((resolve) => {
      const { port1, port2 } = new MessageChannel();
      port1.onmessage = () => { port1.close(); resolve(); };
      port2.postMessage(0);
    });
  }

  function keyed(el, type, key) {
    const code = key === "Enter" ? 13 : 0;
    return el.dispatchEvent(new KeyboardEvent(type, { key: key, code: key === "Enter" ? "Enter" : "", keyCode: code, which: code,
      bubbles: true, cancelable: true, composed: true }));
  }

  function changed(el, type) {
    el.dispatchEvent(new Event(type, { bubbles: true, composed: true }));
  }

  function write(el, value) {
    el.focus();
    if (!("value" in el)) { // un texte enrichi : comme une frappe, pour que son éditeur la voie
      getSelection().selectAllChildren(el);
      if (value ? !document.execCommand("insertText", false, value) : !document.execCommand("delete")) {
        el.textContent = value;
        changed(el, "input");
      }
      return;
    }
    keyed(el, "keydown", value.slice(-1) || "Backspace");
    el.value = value;
    el.dispatchEvent(new InputEvent("input", { bubbles: true, composed: true, inputType: "insertText", data: value }));
    keyed(el, "keyup", value.slice(-1) || "Backspace");
    changed(el, "change");
  }

  function put(step) {
    const el = refs.get(step.ref);
    if (step.do === "fill") write(el, step.value);
    else if (step.do === "choose") {
      const option = choice(el, step.value);
      el.focus();
      if (el.multiple) option.selected = true;
      else el.selectedIndex = option.index;
      changed(el, "input");
      changed(el, "change");
    } else if (checked(el) !== (step.do === "check")) el.click();
  }

  function same(step, later) {
    const now = look(step, later);
    return now.why ? (now.why === "ref" ? "changed" : now.why)
      : now.kind === step.kind && now.label === step.label && now.to === step.to && now.send === step.send ? "" : "changed";
  }

  /** Tous les gestes sauf le clic. Rien ne part si un seul ne vaut plus ; arrêté en route, `done` dit combien sont faits. */
  async function fulfil(args) {
    const steps = args.steps || [];
    if (args.token !== token()) return { why: "changed" };
    for (let i = 0; i < steps.length; i += 1) {
      const why = same(steps[i], i > 0);
      if (why) return { why: why, step: i + 1 };
    }
    let done = 0;
    for (const step of steps) {
      if (LAST.has(step.do)) break;
      if (same(step, false)) return { why: done ? "partly" : "changed", step: done + 1 };
      put(step);
      done += 1;
      await breathe();
    }
    const last = steps[steps.length - 1];
    if (!last || !LAST.has(last.do)) return { ok: true, press: false };
    // un bouton s'allume souvent une fois le formulaire rempli
    for (let i = 0; i < TRIES && off(refs.get(last.ref)); i += 1) await new Promise((resolve) => { setTimeout(resolve, TRY_MS); });
    if (same(last, false)) return { why: done ? "partly" : "changed", step: steps.length };
    return { ok: true, press: true };
  }

  /** Le clic, ou « Entrée ». */
  function press(step) {
    if (same(step, false)) return { why: "partly" };
    const el = refs.get(step.ref);
    el.scrollIntoView({ block: "center" });
    el.focus();
    if (step.do === "enter") {
      const free = keyed(el, "keydown", "Enter");
      if (free && el.form && !step.long) el.form.requestSubmit(sender(el));
      if (el.isConnected) keyed(el, "keyup", "Enter");
      return { ok: true };
    }
    const at = el.getBoundingClientRect();
    const where = { bubbles: true, cancelable: true, composed: true, view: root, button: 0, detail: 1,
      clientX: at.x + at.width / 2, clientY: at.y + at.height / 2 };
    el.dispatchEvent(new PointerEvent("pointerdown", { ...where, buttons: 1, pointerId: 1, pointerType: "mouse", isPrimary: true }));
    el.dispatchEvent(new MouseEvent("mousedown", { ...where, buttons: 1 }));
    el.dispatchEvent(new PointerEvent("pointerup", { ...where, pointerId: 1, pointerType: "mouse", isPrimary: true }));
    el.dispatchEvent(new MouseEvent("mouseup", where));
    // Chrome bloque un onglet neuf que la personne n'a pas ouvert de sa main : le lien s'ouvre ici plutôt
    const a = el.closest("a[href]"), aside = a && a.target && !/^_(self|top|parent)$/i.test(a.target) ? a.target : "";
    if (aside) a.target = "_self";
    el.click();
    if (aside) a.target = aside;
    return { ok: true };
  }

  Object.assign(page, { describe: describe, fulfil: fulfil, press: press });
})(globalThis);
