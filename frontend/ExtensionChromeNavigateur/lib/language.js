/*
 * La langue de l'extension : celle de l'installation de Mika (`MIKA_LANGUAGE`, ADR 0380), qu'elle dit en se branchant
 * (`welcome`). Avant sa première réponse, celle du navigateur en tient lieu.
 *
 * Chaque texte est écrit dans les deux langues côte à côte, par `either`, et choisi au moment de le dire.
 * Chargé dans le service d'arrière-plan, dans la fenêtre, et par les tests sous Node.
 */
(function (root, factory) {
  const node = typeof module === "object" && module && module.exports;
  const api = factory(node ? "fr" : root.navigator && root.navigator.language);
  if (node) module.exports = api;
  else root.MikaLanguage = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function (browser) {
  "use strict";

  let current = !browser || /^fr\b/i.test(String(browser)) ? "fr" : "en";

  function set(code) {
    current = String(code || "").trim().toLowerCase() === "en" ? "en" : "fr";
  }

  function get() {
    return current;
  }

  /** Ce texte dans la langue de l'extension. */
  function either(french, english) {
    return current === "en" ? english : french;
  }

  function locale() {
    return either("fr-FR", "en-GB");
  }

  return { set: set, get: get, either: either, locale: locale };
});
