/*
 * La langue de l'extension : celle que l'installation de Mika a choisie (`MIKA_LANGUAGE`, ADR 0380 et 0381), jamais
 * celle du navigateur. Mika la dit avec sa boîte d'envoi (`language`), le service d'arrière-plan la retient
 * (`chrome.storage.local`, clé `language`), la fenêtre et les onglets la lisent là. Avant la première réponse de Mika,
 * on ne la sait pas encore : celle du navigateur en tient lieu.
 *
 * Chaque texte est écrit en deux langues côte à côte, par `either`, et choisi au moment de le dire — jamais dans une
 * constante, calculée au chargement du fichier, avant que la langue ne soit apprise. `tests/language.test.js` les garde.
 *
 * Pur : chargé dans la page Teams, dans le service d'arrière-plan, dans la page de réglages, et par les tests sous Node.
 * Le relais a sa propre copie (`content/relay.js` dit pourquoi).
 */
(function (root, factory) {
  const node = typeof module === "object" && module && module.exports && typeof require === "function";
  // sous Node, le français : la langue du poste n'a pas à changer un test
  const api = factory(node ? "fr" : root.navigator && root.navigator.language);
  if (node) module.exports = api;
  else root.MikaTeamsLanguage = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function (browser) {
  "use strict";

  /** La langue d'avant toute réponse de Mika : le français pour un navigateur en français, l'anglais sinon. */
  function guessed(code) {
    return !code || /^fr\b/i.test(String(code)) ? "fr" : "en";
  }

  /** La langue que dit Mika ; une langue que l'extension n'a pas se lit en français. */
  function known(code) {
    return String(code || "").trim().toLowerCase() === "en" ? "en" : "fr";
  }

  let current = guessed(browser);

  function set(code) {
    current = known(code);
  }

  function get() {
    return current;
  }

  /** Ce texte dans la langue de l'extension. */
  function either(french, english) {
    return current === "en" ? english : french;
  }

  /** Les dates et les heures : en anglais, celles du Royaume-Uni, comme le serveur et les autres clients. */
  function locale() {
    return either("fr-FR", "en-GB");
  }

  return { guessed: guessed, known: known, set: set, get: get, either: either, locale: locale };
});
