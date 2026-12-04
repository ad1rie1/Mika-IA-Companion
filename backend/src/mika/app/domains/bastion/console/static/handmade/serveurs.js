// Outils › Serveurs (ADR 0334, lot C2 ; la maquette validée : output/maquette-bastion-console/serveurs.js) : le lecteur
// d'une session enregistrée. Il rejoue l'écran ligne à ligne (lecture, pause, vitesse, sauter les silences) et saute à
// un moment de la frise (une commande, une injection, un redimensionnement). Rien n'est enregistré. Sans script, tout
// l'écran reste affiché, tel qu'il a été enregistré (masqué).
(function () {
  "use strict";
  function ready(fn) {
    if (document.readyState !== "loading") fn(); else document.addEventListener("DOMContentLoaded", fn);
  }
  function mmss(t) {
    t = Math.max(0, Math.round(t));
    var m = Math.floor(t / 60), s = t % 60;
    return (m < 10 ? "0" : "") + m + ":" + (s < 10 ? "0" : "") + s;
  }
  ready(function () {
    document.querySelectorAll("[data-sv-player]").forEach(function (root) {
      var end = parseFloat(root.getAttribute("data-end")) || 0;
      var lines = Array.prototype.slice.call(root.querySelectorAll(".sv-term [data-t]"));
      var events = Array.prototype.slice.call(root.querySelectorAll("[data-sv-jump]"));
      var timeEl = root.querySelector("[data-sv-time]");
      var bar = root.querySelector("[data-sv-progress]");
      var frise = root.querySelector(".sv-frise");
      var play = root.querySelector("[data-sv-play]");
      var skip = root.querySelector("[data-sv-skip]");
      var speeds = root.querySelectorAll("[data-sv-speed]");
      var term = root.querySelector(".sv-term");
      var speed = 1, t = end, timer = null;
      var stamps = lines.map(function (l) { return parseFloat(l.getAttribute("data-t")); }).sort(function (a, b) { return a - b; });

      function draw() {
        lines.forEach(function (l) { l.hidden = parseFloat(l.getAttribute("data-t")) > t + 0.001; });
        var now = null;
        events.forEach(function (ev) {
          var et = parseFloat(ev.getAttribute("data-sv-jump"));
          ev.classList.toggle("past", et <= t + 0.001);
          ev.classList.remove("now");
          if (et <= t + 0.001) now = ev;
        });
        if (now && t < end) now.classList.add("now");
        if (timeEl) timeEl.textContent = mmss(t) + " / " + mmss(end);
        if (bar) bar.setAttribute("width", String(end ? (1000 * Math.min(t, end)) / end : 1000));
        if (term) term.scrollTop = term.scrollHeight;
      }
      function stop() {
        if (timer) { clearInterval(timer); timer = null; }
        if (play) play.textContent = "▶ Lecture";
      }
      function tick() {
        t += 0.1 * speed;
        if (skip && skip.checked) {
          var next = stamps.find(function (s) { return s > t; });
          if (next !== undefined && next - t > 2) t = next - 0.5;
        }
        if (t >= end) { t = end; stop(); }
        draw();
      }
      function go(at) { stop(); t = Math.max(0, Math.min(end, at)); draw(); }

      if (play) play.addEventListener("click", function () {
        if (timer) { stop(); return; }
        if (t >= end) t = 0;
        play.textContent = "⏸ Pause";
        timer = setInterval(tick, 100);
      });
      speeds.forEach(function (a) {
        a.addEventListener("click", function (ev) {
          ev.preventDefault();
          speed = parseFloat(a.getAttribute("data-sv-speed")) || 1;
          speeds.forEach(function (b) { if (b === a) b.setAttribute("aria-current", "true"); else b.removeAttribute("aria-current"); });
        });
      });
      events.forEach(function (ev) {
        ev.addEventListener("click", function () { go(parseFloat(ev.getAttribute("data-sv-jump")) + 0.05); });
        ev.addEventListener("keydown", function (k) {
          if (k.key === "Enter" || k.key === " ") { k.preventDefault(); go(parseFloat(ev.getAttribute("data-sv-jump")) + 0.05); }
        });
      });
      if (frise) frise.addEventListener("click", function (ev) {
        var r = frise.getBoundingClientRect();
        go(((ev.clientX - r.left) / r.width) * end);
      });
      draw();
    });
  });
})();
