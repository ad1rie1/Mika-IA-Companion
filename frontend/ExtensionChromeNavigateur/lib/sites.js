/*
 * Les règles sans navigateur de l'extension : quel site couvre une adresse, l'adresse du serveur de Mika. Pur : chargé dans le service d'arrière-plan, dans la fenêtre, et par les tests sous Node.
 */
(function (root, factory) {
  const node = typeof module === "object" && module && module.exports;
  const api = factory(node ? require("./language.js") : root.MikaLanguage);
  if (node) module.exports = api;
  else root.MikaSites = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function (L) {
  "use strict";

  const either = L.either;
  const PATH = "/api/navigateur";

  /** Le site d'une adresse https (`exemple.fr`), ou vide : rien d'autre ne s'ouvre ni ne se lit. */
  function hostOf(address) {
    try {
      const url = new URL(String(address || ""));
      if (url.protocol !== "https:" || url.port || url.username || url.password) return "";
      const host = url.hostname.toLowerCase().replace(/\.$/, "");
      return /^[a-z0-9-]+(\.[a-z0-9-]+)+$/.test(host) && !/^[\d.]+$/.test(host) ? host : "";
    } catch (_) {
      return "";
    }
  }

  const NOWHERE = { all: false, hosts: [] };

  /** Où elle peut aller, tel que Mika le dit (`{ all, hosts }`) ; ce qui ne se lit pas n'ouvre rien. */
  function rules(said) {
    const hosts = said && Array.isArray(said.hosts) ? said.hosts.map((h) => hostOf("https://" + h)).filter(Boolean) : [];
    return { all: Boolean(said) && said.all === true, hosts: hosts };
  }

  /** Peut-elle aller sur ce site : partout, ou lui-même, ou un sous-domaine d'un site permis. */
  function covers(sites, host) {
    return Boolean(host) && (sites.all || sites.hosts.some((h) => host === h || host.endsWith("." + h)));
  }

  /** L'accès que Chrome doit laisser à l'extension pour ce site (la personne peut le restreindre dans ses réglages). */
  function pattern(host) {
    return "https://" + host + "/*";
  }

  function nearby(hostname) {
    const h = hostname.toLowerCase();
    return h === "localhost" || h === "[::1]" || /^127\./.test(h) || /^10\./.test(h) || /^192\.168\./.test(h)
      || /^172\.(1[6-9]|2\d|3[01])\./.test(h) || /^\[f[cd][0-9a-f]{2}:/.test(h) || /^\[fe80:/.test(h);
  }

  /** L'adresse du serveur de Mika : `{ origin }`, ou `{ error }`. En http, seulement sur le réseau local. */
  function server(raw) {
    let url;
    try {
      url = new URL(String(raw || "").trim());
    } catch (_) {
      return { error: either("adresse illisible", "unreadable address") };
    }
    if (url.protocol !== "http:" && url.protocol !== "https:") {
      return { error: either("une adresse http:// ou https://", "it must be an http:// or https:// address") };
    }
    if (url.protocol === "http:" && !nearby(url.hostname)) {
      return { error: either("hors de ton réseau local, seulement une adresse https://",
        "outside your local network, only an https:// address") };
    }
    return { origin: url.origin };
  }

  function socket(origin) {
    return origin.replace(/^http/, "ws") + PATH;
  }

  /** Pourquoi Mika a fermé la connexion, par son code ; `stop` : inutile de réessayer tant que rien ne change. */
  function closed(code) {
    switch (code) {
      case 4401: return { stop: true, words: either("clé refusée", "key refused") };
      case 4403: return { stop: true, words: either("refusée en http : passe par l'adresse en https",
        "refused over http: use the https address") };
      case 4409: return { stop: true, words: either("un autre navigateur a pris la place",
        "another browser has taken over") };
      case 4429: return { stop: false, words: either("trop d'essais, attends une minute",
        "too many attempts, wait a minute") };
      case 1008: return { stop: true, words: either("refusée", "refused") };
      default: return { stop: false, words: either("Mika ne répond pas", "Mika is not answering") };
    }
  }

  return { PATH: PATH, NOWHERE: NOWHERE, hostOf: hostOf, rules: rules, covers: covers, pattern: pattern, server: server, socket: socket, closed: closed };
});
