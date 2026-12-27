/*
 * Ce que Mika lit d'une page. Injecté à la demande dans un onglet à elle, sur un site autorisé, dans le monde isolé de
 * l'extension : la page ne le voit pas.
 *
 * - Seul ce qui se voit est lu : un texte caché (une consigne glissée pour un assistant) ne l'est pas.
 * - Les liens, boutons et champs portent un repère — « [12→ Voir le produit] » —, le même tant que le document vit.
 * - Un mot de passe, un code reçu, une carte bancaire : le champ se voit, jamais ce qu'il contient.
 * - Ce qui arrête la page (un contrôle anti-robot, une connexion) se dit ; rien ici n'essaie de le passer.
 */
(function (root) {
  "use strict";
  if (root.MikaPage) return; // déjà dans ce document : ses repères restent

  const LABEL_MAX = 160, VALUE_MAX = 200, NODES_MAX = 60000, TEXT_MAX = 400000, OPTIONS_MAX = 40;
  const SKIP = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "IFRAME", "OBJECT", "EMBED", "CANVAS", "VIDEO", "AUDIO",
    "HEAD", "META", "LINK"]);
  const ACTIVE = "a[href],button,input,select,textarea,summary,[contenteditable=''],[contenteditable='true'],[role=button],"
    + "[role=link],[role=checkbox],[role=radio],[role=switch],[role=tab],[role=menuitem],[role=option],[role=combobox],"
    + "[role=textbox],[role=searchbox]";
  const MARK = { link: "→", button: "▸", field: "✎", select: "▾", file: "⇪" };

  const known = new WeakMap(); // élément → repère
  const refs = new Map(); // repère → élément
  let last = 0;

  function refOf(el) {
    let n = known.get(el);
    if (!n) {
      last += 1;
      n = last;
      known.set(el, n);
      refs.set(n, el);
    }
    return n;
  }

  function flat(text, limit) {
    const t = String(text || "").replace(/\s+/g, " ").trim();
    return t.length > limit ? t.slice(0, limit - 1).trimEnd() + "…" : t;
  }

  // ── ce qui se voit ──

  function shown(el, style) {
    if (style.display === "contents") return true;
    if (style.display === "none" || el.getAttribute("aria-hidden") === "true") return false;
    // une case à cocher redessinée est souvent transparente sous son dessin : on juge ce qui l'entoure
    const box = el.tagName === "INPUT" && /^(checkbox|radio|file)$/.test(el.type) && el.parentElement ? el.parentElement : el;
    if (!box.checkVisibility({ opacityProperty: true })) return false;
    // un texte réservé aux lecteurs d'écran, ou caché dans un pixel
    return !(box === el && el.offsetWidth <= 1 && el.offsetHeight <= 1 && style.overflow !== "visible");
  }

  function children(el) {
    const shadow = root.chrome && chrome.dom && el instanceof HTMLElement ? chrome.dom.openOrClosedShadowRoot(el) : el.shadowRoot;
    if (shadow) return shadow.childNodes;
    if (el.tagName === "SLOT") {
      const given = el.assignedNodes({ flatten: true });
      if (given.length) return given;
    }
    return el.childNodes;
  }

  // ── ce sur quoi on agit ──

  function secret(el) {
    if (el.tagName !== "INPUT") return false;
    const auto = String(el.getAttribute("autocomplete") || "").toLowerCase();
    return el.type === "password" || /(^|\s)(cc-|one-time-code|current-password|new-password)/.test(auto)
      || /card.?(number|num|cvc|cvv)|\bcvc\b|\bcvv\b|crypto?gramme|\biban\b|passw|mot.?de.?passe/i.test(el.name + " " + el.id);
  }

  function kindOf(el) {
    const role = String(el.getAttribute("role") || "").toLowerCase();
    if (el.tagName === "INPUT") {
      if (el.type === "hidden") return "";
      if (/^(submit|button|reset|image)$/.test(el.type)) return "button";
      return el.type === "checkbox" || el.type === "radio" || el.type === "file" ? el.type : "field";
    }
    if (el.tagName === "SELECT") return "select";
    if (el.tagName === "TEXTAREA" || el.isContentEditable || /^(textbox|searchbox)$/.test(role)) return "field";
    if (role === "checkbox" || role === "switch") return "checkbox";
    if (role === "radio") return "radio";
    if (el.tagName === "A" && role !== "button") return "link";
    return role === "link" ? "link" : "button";
  }

  function byIds(ids) {
    return String(ids || "").split(/\s+/).map((id) => (id ? document.getElementById(id) : null)).filter(Boolean)
      .map((e) => e.innerText || e.textContent).join(" ");
  }

  /** Le texte d'une étiquette, sans les choix de la liste qu'elle entoure. */
  function worded(label) {
    return Array.from(label.querySelectorAll("select")).reduce((text, s) => text.replace(flat(s.innerText, 20000), " "),
      flat(label.innerText, 20000));
  }

  function labelOf(el, limit) {
    const own = flat(el.getAttribute("aria-label"), limit) || flat(byIds(el.getAttribute("aria-labelledby")), limit);
    if (own) return own;
    if (el.labels && el.labels.length) {
      const text = flat(Array.from(el.labels).map(worded).join(" "), limit);
      if (text) return text;
    }
    if (el.tagName === "INPUT" && /^(submit|button|reset)$/.test(el.type)) return flat(el.value || el.type, limit);
    if (/^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName)) {
      return flat(el.placeholder || el.title || el.alt || el.name || el.id, limit);
    }
    const image = el.querySelector("img[alt]:not([alt='']),[aria-label],svg title");
    return flat(el.isContentEditable ? el.title || el.getAttribute("data-placeholder") : el.innerText, limit)
      || flat(el.title, limit)
      || flat(image && (image.alt || image.getAttribute("aria-label") || image.textContent), limit);
  }

  function checked(el) {
    return el.tagName === "INPUT" ? el.checked : el.getAttribute("aria-checked") === "true";
  }

  function options(el) {
    const all = Array.from(el.options || []);
    const said = all.slice(0, OPTIONS_MAX).map((o) => flat(o.label || o.text, 60)).join(" | ");
    const chosen = Array.from(el.selectedOptions || []).map((o) => flat(o.label || o.text, 60)).join(", ");
    return ' = "' + chosen + '" (' + said + (all.length > OPTIONS_MAX ? " | …" : "") + ")";
  }

  /** Un repère tel qu'elle le lit. */
  function mark(el, kind, label) {
    const n = refOf(el);
    const off = el.disabled || el.getAttribute("aria-disabled") === "true" ? " ✗" : "";
    const said = label ? " " + label.replace(/[[\]]/g, "") : "";
    if (kind === "checkbox") return "[" + n + (checked(el) ? "☑" : "☐") + said + off + "]";
    if (kind === "radio") return "[" + n + (checked(el) ? "◉" : "○") + said + off + "]";
    if (kind === "select") return "[" + n + MARK.select + said + options(el).replace(/[[\]]/g, "") + off + "]";
    if (kind === "field") {
      const value = secret(el) ? "•••" : '"' + flat("value" in el ? el.value : el.innerText, VALUE_MAX).replace(/[[\]]/g, "") + '"';
      return "[" + n + MARK.field + said + " = " + value + (el.required ? " *" : "") + off + "]";
    }
    return "[" + n + MARK[kind] + said + off + "]";
  }

  // ── le texte ──

  /** Le texte d'une page, dans l'ordre : ce qui est posé par-dessus, le contenu principal, puis le reste. */
  function text() {
    const out = [];
    let nodes = 0, size = 0, fresh = true;

    function put(s) {
      if (!s || size > TEXT_MAX) return;
      out.push(s);
      size += s.length;
      fresh = s.endsWith("\n");
    }
    function line() {
      if (!fresh) put("\n");
    }
    function words(raw, pre) {
      const s = pre ? raw : raw.replace(/\s+/g, " ");
      if (s === " " && fresh) return;
      put(fresh && !pre ? s.replace(/^ /, "") : s);
    }

    function walk(node, skip) {
      nodes += 1;
      if (nodes > NODES_MAX || size > TEXT_MAX) return;
      if (node.nodeType === Node.TEXT_NODE) {
        const parent = node.parentElement;
        if (!parent) return words(node.data, false);
        const style = getComputedStyle(parent);
        if (style.visibility === "visible" && parseFloat(style.fontSize) > 1) words(node.data, /^pre/.test(style.whiteSpace));
        return undefined;
      }
      if (node.nodeType !== Node.ELEMENT_NODE || SKIP.has(node.tagName) || (skip && skip.has(node))) return undefined;
      const style = getComputedStyle(node);
      if (!shown(node, style)) return undefined;
      const block = !/^(inline|contents|ruby)/.test(style.display);
      const cell = node.tagName === "TD" || node.tagName === "TH";
      if (block && !cell) line();
      if (/^H[1-6]$/.test(node.tagName)) put("#".repeat(Number(node.tagName[1])) + " ");
      else if (node.tagName === "LI") put("- ");
      if (node.tagName === "IMG") {
        const alt = flat(node.alt, LABEL_MAX);
        if (alt && node.width > 40) words(" (" + alt + ") ", false);
        return undefined;
      }
      if (node.tagName !== "SVG" && node.tagName !== "svg") {
        if (node.matches(ACTIVE) && style.visibility === "visible") {
          const kind = kindOf(node);
          if (!kind) return undefined;
          const plain = !/^(link|button)$/.test(kind);
          const whole = flat(node.innerText, LABEL_MAX + 1);
          // un lien qui porte tout un bloc, ou d'autres repères : son numéro, puis ce qu'il contient
          if (!plain && (whole.length > LABEL_MAX || node.querySelector(ACTIVE))) {
            put(mark(node, kind, flat(node.getAttribute("aria-label"), LABEL_MAX)) + " ");
          } else {
            put(mark(node, kind, labelOf(node, LABEL_MAX)));
            if (block && !cell) line();
            else if (cell) put(" | ");
            return undefined;
          }
        }
        for (const child of children(node)) walk(child, skip);
      }
      if (cell) put(" | ");
      else if (block) line();
      return undefined;
    }

    const body = document.body;
    if (!body) return "";
    const first = [];
    for (const el of document.querySelectorAll("dialog[open],[role=dialog][aria-modal=true],[role=alertdialog]")) {
      if (!first.some((f) => f.contains(el))) first.push(el);
    }
    const main = document.querySelector("main,[role=main]")
      || (document.querySelectorAll("article").length === 1 ? document.querySelector("article") : null);
    if (main && !first.some((f) => f.contains(main))) first.push(main);
    for (const el of first) {
      walk(el, null);
      line();
      if (size) put("· · ·\n");
    }
    walk(body, new Set(first));
    return out.join("").replace(/[ \t]+\n/g, "\n").replace(/\n{3,}/g, "\n\n").replace(/^(?:· · ·\n)+|(?:· · ·\n?)+$/g, "").trim();
  }

  // ── ce qui arrête la page ──

  function big(el, w, h) {
    const box = el.getBoundingClientRect();
    return box.width >= w && box.height >= h && el.checkVisibility({ opacityProperty: true, visibilityProperty: true });
  }

  function wall(said) {
    for (const frame of document.querySelectorAll("iframe[src]")) {
      const src = String(frame.src);
      const check = /^https:\/\/([^/]+\.)?(captcha-delivery\.com|hcaptcha\.com|arkoselabs\.com|challenges\.cloudflare\.com)\//.test(src)
        || (/\/recaptcha\/(api2|enterprise)\/(anchor|bframe)/.test(src) && !/[?&]size=invisible/.test(src));
      if (check && big(frame, 60, 40)) return "captcha";
    }
    const short = said.length < 3000;
    if (document.querySelector("#challenge-form,#challenge-running,#challenge-stage,#px-captcha,.g-recaptcha:not([data-size=invisible])")
      && short) return "captcha";
    if (said.length < 1500 && /just a moment|un instant…|captcha|are you (a )?(human|robot)|verify you are human|not a robot|êtes[- ]vous (un )?(humain|robot)|pas un robot|accès (est )?temporairement (restreint|bloqué)/i
      .test(document.title + " " + said)) return "captcha";
    const asks = Array.from(document.querySelectorAll("input[type=password],input[autocomplete~=username],input[type=email]"))
      .filter((i) => big(i, 20, 8));
    // un mot de passe au milieu d'un vrai formulaire (une inscription) n'arrête pas la page : une connexion n'a guère
    // qu'un identifiant à côté
    const others = Array.from(document.querySelectorAll("input:not([type=password],[type=hidden],[type=checkbox],[type=radio],"
      + "[type=submit],[type=button],[type=search]),textarea,select")).filter((i) => big(i, 20, 8));
    const password = others.length <= 2 && asks.some((i) => i.type === "password");
    const place = /(log-?in|sign-?in|connexion|authenti|identifi|\/auth\b|\/sso\b|account.*(begin|session))/i.test(location.href);
    return asks.length && ((password && short) || (place && (password || short))) ? "login" : "";
  }

  /** Les sites des cadres visibles qu'elle ne lit pas. */
  function frames() {
    const out = new Set();
    for (const frame of document.querySelectorAll("iframe[src]")) {
      try {
        const host = new URL(frame.src).hostname;
        if (host && host !== location.hostname && big(frame, 200, 100)) out.add(host);
      } catch (_) { /* une adresse illisible */ }
    }
    return Array.from(out).slice(0, 10);
  }

  // ── ce qu'on lui demande ──

  function plain(s) {
    return s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  }

  /** Les lignes autour d'un texte cherché, et combien de fois il s'y trouve. */
  function around(said, find, max) {
    const lines = said.split("\n");
    const wanted = plain(find);
    const kept = new Set();
    let found = 0;
    lines.forEach((l, i) => {
      const times = plain(l).split(wanted).length - 1;
      if (!times) return;
      found += times;
      for (let k = Math.max(0, i - 2); k <= Math.min(lines.length - 1, i + 2); k += 1) kept.add(k);
    });
    let out = "", before = -1;
    for (const k of Array.from(kept).sort((a, b) => a - b)) {
      const next = (before >= 0 && k !== before + 1 ? "(…)\n" : "") + lines[k] + "\n";
      if (out.length + next.length > max) break;
      out += next;
      before = k;
    }
    return { text: out.trimEnd(), found: found };
  }

  function read(args) {
    const max = Math.min(Math.max(Number(args.max) || 12000, 500), 24000);
    const said = text();
    const page = { url: location.href, title: flat(document.title, 200), wall: wall(said), frames: frames(), total: said.length };
    if (args.find) {
      const got = around(said, String(args.find), max);
      return Object.assign(page, { text: got.text, found: got.found, start: 0, end: said.length });
    }
    const start = Math.min(Math.max(Number(args.start) || 0, 0), said.length);
    let end = Math.min(start + max, said.length);
    if (end < said.length) { // finir une ligne plutôt que la couper
      const cut = said.lastIndexOf("\n", end);
      if (cut > start + max * 0.7) end = cut + 1;
    }
    return Object.assign(page, { text: said.slice(start, end), start: start, end: end });
  }

  /** L'adresse d'un lien, par son repère. */
  function link(args) {
    const el = refs.get(Number(args.ref));
    if (!el || !el.isConnected) return { why: "ref" };
    const a = el.closest("a[href]");
    return a && /^https?:$/.test(a.protocol) ? { url: a.href } : { why: "no_link" };
  }

  /** De quoi savoir si la page a fini d'arriver. */
  function measure() {
    return { ready: document.readyState, size: document.body ? document.body.innerText.length : 0 };
  }

  root.MikaPage = { read: read, link: link, measure: measure,
    // ce que lit `act.js`, dans le même monde isolé
    parts: { refs: refs, kindOf: kindOf, labelOf: labelOf, secret: secret, checked: checked, flat: flat, plain: plain, big: big } };
})(globalThis);
