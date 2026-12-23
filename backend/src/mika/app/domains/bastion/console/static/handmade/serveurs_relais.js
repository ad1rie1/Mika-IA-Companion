// Les relais de la console (ADR 0392) : prendre un zip sans quitter la page, et recharger ce qui attend. Sans script,
// le zip se télécharge par son bouton, et la page se recharge à la main ; ce qu'un choix montre est dans serveurs_relais.css.
(function () {
  "use strict";
  function ready(fn) {
    if (document.readyState !== "loading") fn(); else document.addEventListener("DOMContentLoaded", fn);
  }

  // Le zip : demandé ici, enregistré par le navigateur, puis la fiche du relais. Refusé, le formulaire part comme sans
  // script : la page du serveur dit pourquoi (un refus n'a rien changé). Sans réponse, on ne recommence pas seul : le
  // relais est peut-être déjà déclaré.
  function take(form) {
    var button = form.querySelector(".rl-actions button"), lost = form.querySelector("[data-zip-lost]");
    button.disabled = true;
    lost.hidden = true;
    fetch(form.action, { method: "POST", body: new FormData(form), credentials: "same-origin" }).then(function (res) {
      var said = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "");
      if (!res.ok || !said) { form.submit(); return null; }
      return res.blob().then(function (blob) {
        var link = document.createElement("a");
        link.href = URL.createObjectURL(blob);
        link.download = said[1];
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(function () { location.assign(res.headers.get("Content-Location")); }, 600);
      });
    }).catch(function () { button.disabled = false; lost.hidden = false; });
  }

  // Ce qui attend (un relais qui va se brancher, une mesure en cours) : la page se relit, et se recharge quand elle dit
  // autre chose. Cachée, elle ne demande rien ; au bout d'un quart d'heure, elle demande moins souvent.
  function watch(value) {
    var began = Date.now();
    function next() { setTimeout(look, Date.now() - began < 900000 ? 3000 : 20000); }
    function look() {
      if (document.hidden) { next(); return; }
      fetch(location.pathname, { credentials: "same-origin", redirect: "error" }).then(function (res) {
        if (!res.ok) throw new Error("illisible");
        return res.text();
      }).then(function (text) {
        var page = new DOMParser().parseFromString(text, "text/html"), now = page.querySelector("[data-watch]");
        if (page.querySelector("[data-tab]") && (!now || now.getAttribute("data-watch") !== value)) location.reload();
        else next();
      }).catch(next);
    }
    next();
  }

  ready(function () {
    document.querySelectorAll("form[data-zip]").forEach(function (form) {
      form.addEventListener("submit", function (ev) { ev.preventDefault(); take(form); });
    });
    var waiting = document.querySelector("[data-watch]");
    if (waiting) watch(waiting.getAttribute("data-watch"));
  });
})();
