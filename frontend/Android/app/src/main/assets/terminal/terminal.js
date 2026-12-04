/* L'écran du terminal, entre xterm.js et l'app (ADR 0333, 0334). L'app parle à la page par window.mika (write, reset,
 * resize, fit) ; la page lui répond par window.MikaTerm (ready, size, modes, tap), le pont qu'elle pose. Le clavier n'est
 * jamais ici : xterm ne prend aucune frappe (disableStdin), l'app les envoie elle-même au serveur ; un toucher sans
 * glisser le lui dit (tap), elle ouvre le clavier.
 *
 * Les couleurs sont celles du client web (`frontend/Web/src/screens/serveurs/xterm.ts`), donc de la maquette. */
(function () {
  "use strict";
  var host = window.MikaTerm || { ready: function () {}, size: function () {}, modes: function () {}, tap: function () {} };
  var replay = (location.hash || "").indexOf("lecteur") >= 0;
  var FONT = '"Roboto Mono", "Droid Sans Mono", "DejaVu Sans Mono", monospace';
  var SIZE = 13;
  var THEME = {
    background: "#0e1016", foreground: "#d9dce6", cursor: "#d9dce6", cursorAccent: "#0e1016", selectionBackground: "#2a3045",
    black: "#272b37", red: "#ff7d8c", green: "#7fdca6", yellow: "#f0c674", blue: "#82abff", magenta: "#ff8db4", cyan: "#6fd3dd",
    white: "#d9dce6", brightBlack: "#6d7387", brightRed: "#ff9aa6", brightGreen: "#9fe8bd", brightYellow: "#f5d699",
    brightBlue: "#a3c1ff", brightMagenta: "#ffadc9", brightCyan: "#95e0e7", brightWhite: "#f4f5fa"
  };
  if (replay) document.body.className = "lecteur";
  var box = document.getElementById("t");
  var term = new Terminal({
    theme: THEME, fontFamily: FONT, fontSize: SIZE, lineHeight: 1.25, cursorBlink: !replay, disableStdin: true,
    scrollback: replay ? 5000 : 3000, convertEol: replay, allowProposedApi: false
  });
  var fit = new FitAddon.FitAddon();
  term.loadAddon(fit);
  term.open(box);

  var sent = "";
  function report() {
    var k = term.cols + "x" + term.rows;
    if (k === sent) return;
    sent = k;
    host.size(term.cols, term.rows);
  }

  /* Le lecteur : la taille enregistrée, la police réduite pour tenir dans la largeur (6 px au plus petit). */
  function charWidth(px) {
    var s = document.createElement("span");
    s.style.cssText = "position:absolute;visibility:hidden;white-space:pre;font-family:" + FONT + ";font-size:" + px + "px";
    s.textContent = "0000000000000000000000000000000000000000";
    document.body.appendChild(s);
    var w = s.getBoundingClientRect().width / 40;
    s.remove();
    return w || px * 0.6;
  }
  function fitFont() {
    var avail = box.clientWidth - 4;
    if (avail <= 0 || term.cols <= 0) return;
    var px = Math.floor((SIZE * avail) / (term.cols * charWidth(SIZE)) * 10) / 10;
    px = Math.max(6, Math.min(SIZE, px));
    if (term.options.fontSize !== px) term.options.fontSize = px;
  }

  function refit() {
    if (replay) {
      fitFont();
      return;
    }
    try {
      fit.fit();
    } catch (e) {
      return;
    }
    report();
  }

  var appCursor = false;
  function modes() {
    var m = term.modes && term.modes.applicationCursorKeysMode === true;
    if (m !== appCursor) {
      appCursor = m;
      host.modes(m);
    }
  }

  window.mika = {
    write: function (s) {
      term.write(s, modes);
    },
    reset: function () {
      term.reset();
      modes();
    },
    /* Le lecteur seulement : la taille de l'écran enregistré. */
    resize: function (c, r) {
      term.resize(Math.max(2, c | 0), Math.max(2, r | 0));
      fitFont();
    },
    fit: refit,
    bottom: function () {
      term.scrollToBottom();
    }
  };

  /* Faire défiler l'historique au doigt (le terminal vivant) : xterm ne le fait pas sur un écran tactile. */
  if (!replay) {
    var y = null;
    var acc = 0;
    var moved = false;
    box.addEventListener("touchstart", function (e) {
      y = e.touches.length === 1 ? e.touches[0].clientY : null;
      acc = 0;
      moved = false;
    }, { passive: true });
    box.addEventListener("touchmove", function (e) {
      if (y === null || e.touches.length !== 1) return;
      var now = e.touches[0].clientY;
      if (Math.abs(now - y) > 2) moved = true;
      acc += y - now;
      y = now;
      var line = (term.options.fontSize || SIZE) * 1.25;
      var n = acc > 0 ? Math.floor(acc / line) : Math.ceil(acc / line);
      if (n !== 0) {
        term.scrollLines(n);
        acc -= n * line;
      }
      e.preventDefault();
    }, { passive: false });
    /* Un toucher sans glisser : l'app ouvre le clavier. */
    box.addEventListener("touchend", function () {
      if (y !== null && !moved && host.tap) host.tap();
      y = null;
    }, { passive: true });
  }

  window.addEventListener("resize", refit);
  if (window.ResizeObserver) new ResizeObserver(refit).observe(box);
  requestAnimationFrame(function () {
    refit();
    host.ready();
  });
})();
