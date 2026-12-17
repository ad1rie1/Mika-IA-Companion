/* La page de réglages (aussi la fenêtre du bouton de l'extension). Tout passe par le service d'arrière-plan ;
   les textes captés ou écrits par Mika ne sont jamais insérés comme HTML. La clé n'est jamais relue. */
/* global MikaTeamsLanguage, MikaTeamsSignals */
"use strict";

const L = MikaTeamsLanguage;
const either = L.either;
const $ = (id) => document.getElementById(id);

/** La page dans cette langue : ses textes fixes sont déjà là dans les deux (`options.css` montre les siens). */
function speak(code) {
  L.set(code);
  document.documentElement.lang = L.get();
  $("exclude").placeholder = either("RH\nMédecin\nDr Martin", "HR\nDoctor\nDr Martin");
  $("rearm").title = either("Oublie ce qui attend et ne lui envoie que ce qui arrivera désormais",
    "Forgets what is waiting and only sends her what comes in from now on");
}

// celle du navigateur d'abord, puis celle que Mika a dite, si elle l'a dite (ADR 0381)
speak(L.get());
chrome.storage.local.get(["language"]).then((got) => { if (got.language) speak(got.language); })
  .catch(() => { /* celle du navigateur */ });
chrome.storage.onChanged.addListener((changes) => {
  if (changes.language && changes.language.newValue) speak(changes.language.newValue);
});

/** Pourquoi des messages ont été écartés : les codes du service (`lib/signals.js`, `background.js`), en mots. */
function droppedWords(reason) {
  switch (reason) {
    case "ancien": return either("trop anciens (plus de 24 h)", "too old (over 24 h)");
    case "avant l'activation": return either("antérieurs à l'activation", "from before activation");
    case "exclue": return either("conversations exclues", "from excluded conversations");
    case "en pause": return either("écrits pendant une pause", "written during a pause");
    case "système": return either("notifications de Teams", "Teams notifications");
    case "sans conversation": return either("sans conversation connue", "with no known conversation");
    case "identifiant illisible": return either("à l'identifiant illisible", "with an unreadable identifier");
    case "file pleine": return either("file pleine", "queue full");
    case "refusé par Mika": return either("refusés par Mika", "refused by Mika");
    case "trop gros": return either("trop gros pour Mika", "too large for Mika");
    case "erreur de Mika":
      return either("écartés après des erreurs répétées de Mika", "left out after repeated errors from Mika");
    default: return reason;
  }
}

function resultWords(result) {
  switch (result) {
    case "placed": return either("brouillon placé", "draft placed");
    case "sent": return either("envoyé", "sent");
    case "failed": return either("échec", "failed");
    case "uncertain": return either("issue incertaine", "outcome uncertain");
    case "dropped": return either("issue non transmise", "outcome not passed on");
    default: return result;
  }
}

let loaded = false;
/** L'adresse que le service a enregistrée (son origine), pour savoir si le champ en dit une autre. */
let savedBase = "";

function ask(kind, extra) {
  return chrome.runtime.sendMessage(Object.assign({ kind: kind }, extra || {}));
}

function when(ms) {
  if (!ms) return either("jamais", "never");
  const d = new Date(ms);
  const sameDay = new Date().toDateString() === d.toDateString();
  return sameDay ? d.toLocaleTimeString(L.locale(), { hour: "2-digit", minute: "2-digit" })
    : d.toLocaleString(L.locale(), { dateStyle: "short", timeStyle: "short" });
}

function yes(v) {
  return v ? either("oui", "yes") : either("non", "no");
}

/** Le modèle d'envoi par le worker de Teams (ADR 0301) : capté quand, pour quelles conversations. */
function sendTemplateText(at) {
  const t = at || {};
  const latest = Math.max(Number(t.bilateral) || 0, Number(t.group) || 0);
  if (!latest) {
    return either("pas encore : envoie une fois un message à la main dans Teams (le modèle d'envoi se capte alors)",
      "not yet: send one message by hand in Teams (the send template is captured then)");
  }
  const kinds = [t.bilateral ? either("tête-à-tête", "one-to-ones") : "", t.group ? either("groupes", "groups") : ""]
    .filter(Boolean).join(either(" et ", " and "));
  return either("possible pour les tête-à-tête et les groupes (modèle capté le " + when(latest) + " sur des " + kinds
    + ") ; canaux et réunions par la zone de saisie", "possible for one-to-ones and groups (template captured "
    + when(latest) + " from " + kinds + "); channels and meetings through the compose box");
}

function fillStats(status) {
  const st = status.stats;
  const out = status.outbox.stats;
  const dropped = Object.entries(st.dropped || {}).filter(([, n]) => n > 0)
    .map(([reason, n]) => n + " " + droppedWords(reason)).join(", ");
  const pictures = (p) => (p ? p.sent + either(" (écartées : ", " (left out: ") + p.skipped
    + either(", échecs : ", ", failed: ") + p.failed + ")" : "0");
  const rows = [
    [either("En attente d'envoi", "Waiting to be sent"), String(status.queue) + (status.held
      ? either(" (dont " + status.held + " retenu(s) le temps d'apprendre le nom de leur conversation)",
        " (" + status.held + " held until the name of their conversation is known)") : "")],
    [either("Transmis à Mika", "Passed on to Mika"), either(st.delivered + " message(s), dont " + (st.own || 0)
      + " de toi, en " + (st.posts || 0) + " envoi(s)", st.delivered + " message(s), " + (st.own || 0)
      + " of them yours, in " + (st.posts || 0) + " batch(es)")],
    [either("Dernier envoi", "Last sent"), when(status.lastOkAt)],
    [either("Dernière relève", "Last check"), when(status.lastPollAt)],
    [either("Écrit par Mika", "Written by Mika"), either(out.placed + " brouillon(s) placé(s), " + out.sent
      + " message(s) envoyé(s), " + out.failed + " échec(s)" + (out.uncertain ? ", " + out.uncertain
        + " issue(s) incertaine(s)" : ""), out.placed + " draft(s) placed, " + out.sent + " message(s) sent, "
      + out.failed + " failed" + (out.uncertain ? ", " + out.uncertain + " uncertain" : ""))],
    [either("Captés", "Captured"), st.received + either(" (en direct : ", " (live: ") + (st.bySource.worker || 0)
      + either(", réseau : ", ", network: ") + (st.bySource.network || 0) + either(", base locale : ", ", local database: ")
      + (st.bySource.idb || 0) + ")"],
    [either("Connexion en direct", "Live connection"), liveText(status.live)],
    [either("Envoi sans ouvrir la conversation", "Sending without opening the conversation"),
      sendTemplateText(status.sendTemplates)],
    [either("Images envoyées à Mika", "Images sent to Mika"), pictures(st.images)],
    [either("Photos de profil envoyées à Mika", "Profile photos sent to Mika"), pictures(st.photos)],
    [either("Écartés", "Left out"), dropped || either("aucun", "none")],
    [either("Conversations connues", "Known conversations"), String(status.conversations)],
    [either("Ton identité Teams", "Your Teams identity"), !status.selfFound ? either("pas encore trouvée", "not found yet")
      : status.selfNameFound ? either("connue, avec ton nom", "known, with your name")
        : either("connue, nom pas encore vu", "known, name not seen yet")],
    [either("Actif depuis", "Active since"), when(status.armedAt)],
  ];
  if (status.retryAt > Date.now()) rows.splice(1, 0, [either("Prochain essai", "Next try"), when(status.retryAt)]);
  const dl = $("stats");
  dl.replaceChildren();
  for (const [k, v] of rows) {
    const dt = document.createElement("dt");
    dt.textContent = k;
    const dd = document.createElement("dd");
    dd.textContent = v;
    dl.append(dt, dd);
  }
}

function aConversation() {
  return either("une conversation", "a conversation");
}

function fillWaiting(list) {
  const ul = $("waiting");
  ul.replaceChildren();
  for (const item of list) {
    const li = document.createElement("li");
    const text = document.createElement("span");
    const what = item.mode === "send" ? either("À envoyer dans ", "To send in ") : either("Brouillon pour ", "Draft for ");
    let line = what + (item.title || aConversation());
    if (item.expires_at) line += either(" — jusqu'à ", " — until ") + when(item.expires_at);
    if (item.lastReason) line += " (" + item.lastReason + ")";
    text.textContent = line;
    const open = document.createElement("button");
    open.className = "small";
    open.textContent = either("Ouvrir dans Teams", "Open in Teams");
    open.addEventListener("click", () => ask("openDraft", { id: item.id }));
    li.append(text, open);
    ul.append(li);
  }
  $("waitingEmpty").hidden = Boolean(list.length);
}

function fillLog(entries) {
  const log = $("log");
  log.replaceChildren();
  for (const entry of entries) {
    const li = document.createElement("li");
    const time = document.createElement("time");
    time.textContent = when(entry.at);
    const head = document.createElement("strong");
    head.textContent = resultWords(entry.result) + (entry.reason ? either(" : ", ": ") + entry.reason : "")
      + " — " + (entry.title || aConversation());
    li.append(time, head);
    if (entry.text) li.append(document.createElement("br"), document.createTextNode(entry.text));
    log.append(li);
  }
  $("logEmpty").hidden = Boolean(entries.length);
}

function liveText(lv) {
  if (!lv) return "—";
  if (lv.connected) {
    return either("ouverte depuis ", "open since ") + when(lv.since)
      + (lv.lastPushAt ? either(", dernière poussée ", ", last push ") + when(lv.lastPushAt) : "");
  }
  return either("fermée", "closed") + (lv.lastError ? " (" + lv.lastError + ")"
    : either(" — elle s'ouvre quand un onglet Teams l'est", " — it opens when a Teams tab is open"));
}

/** Un chargement sans nouvelles depuis 3 min : l'onglet a été fermé ou rechargé en route (le service le tient
 * pour interrompu et accepte d'en relancer un). */
function stale(h) {
  return Date.now() - (h.lastAt || h.startedAt || 0) > 3 * 60 * 1000;
}

function historyText(h) {
  if (!h) return "";
  const counts = either(h.sent + " envoyé(s) : " + h.accepted + " nouveau(x), " + h.known + " déjà connu(s), " + h.twins
    + " doublon(s) écarté(s)" + (h.dropped ? ", " + h.dropped + " laissé(s) de côté" : ""),
  h.sent + " sent: " + h.accepted + " new, " + h.known + " already known, " + h.twins + " duplicate(s) left out"
    + (h.dropped ? ", " + h.dropped + " set aside" : ""));
  if (h.state === "running" && stale(h)) {
    const since = when(h.lastAt || h.startedAt);
    return either("Interrompu (plus de nouvelles depuis " + since + ") — " + counts
      + ". Relance-le : ce qui est déjà chez Mika n'est pas rangé deux fois.", "Interrupted (no news since " + since
      + ") — " + counts + ". Start it again: what Mika already has isn’t filed twice.");
  }
  if (h.state === "running") {
    return either("En cours : ", "Running: ") + h.done + " / " + (h.total || "?") + " conversation(s) — " + counts;
  }
  if (h.state === "done") return either("Fini ", "Finished ") + when(h.finishedAt) + " — " + counts;
  return either("Arrêté", "Stopped") + (h.error ? either(" : ", ": ") + h.error : "") + " — " + counts;
}

function fill(status) {
  const s = status.settings;
  savedBase = s.base;
  if (!loaded) {
    $("base").value = s.base;
    $("exclude").value = s.exclude;
    loaded = true;
  }
  $("paused").checked = s.paused;
  $("key").placeholder = status.keySet
    ? either("définie — laisser vide pour la garder", "set — leave empty to keep it") : either("aucune", "none");

  const pill = $("pill");
  let label = either("actif", "active");
  let tone = "ok";
  if (s.paused) { label = either("en pause", "paused"); tone = "warn"; }
  else if (!status.keySet) { label = either("clé manquante", "key missing"); tone = "warn"; }
  else if (status.authFailed) { label = either("clé refusée", "key refused"); tone = "bad"; }
  else if (status.lastError) { label = either("en difficulté", "in trouble"); tone = "bad"; }
  pill.textContent = label;
  pill.className = "pill " + tone;

  fillStats(status);
  const hist = $("historyResult");
  if (status.history) {
    hist.textContent = historyText(status.history);
    hist.className = "note " + (status.history.state === "error" ? "bad-text" : status.history.state === "done" ? "ok-text" : "");
  }
  $("history").disabled = Boolean(status.history && status.history.state === "running" && !stale(status.history));
  fillWaiting(status.outbox.waiting || []);
  fillLog(status.outbox.log || []);

  const err = $("error");
  err.hidden = !status.lastError;
  err.textContent = status.lastError ? status.lastError + " (" + when(status.lastErrorAt) + ")" : "";
}

/** Ce que le service attend de la page pour recharger les onglets Teams après lui (`background.js`). */
const RELOAD_TABS_KEY = "reloadTeamsTabs";
/** La réponse d'un service plus ancien que cette page : il ne connaît pas la demande (un code, jamais montré). */
const OUTDATED = "demande inconnue";

/**
 * Chrome relit cette page sur le disque à chaque ouverture, mais ne recharge le service qu'avec l'extension : après
 * une mise à jour des fichiers, la page est neuve et le service ancien. Les deux versions diffèrent : on le dit.
 */
async function checkVersion() {
  const loaded = chrome.runtime.getManifest().version;
  let onDisk = loaded;
  try {
    const r = await fetch(chrome.runtime.getURL("manifest.json"), { cache: "no-store" });
    onDisk = String((await r.json()).version || loaded);
  } catch (_) { /* rien à comparer */ }
  if (onDisk !== loaded) {
    showStale(either("La version " + onDisk + " de l'extension est sur le disque, mais Chrome fait encore tourner la "
      + loaded + " : certains boutons ne marcheront pas.", "Version " + onDisk + " of the extension is on disk, but Chrome "
      + "is still running " + loaded + ": some buttons won’t work."));
  }
}

function showStale(why) {
  $("staleText").textContent = why + either(" Recharge-la : l'onglet Teams sera rechargé avec elle.",
    " Reload it: the Teams tab will be reloaded with it.");
  $("stale").hidden = false;
}

/** Le service n'a pas reconnu la demande : il est plus ancien que cette page. */
function outdated(result) {
  if (!result || result.error !== OUTDATED) return false;
  showStale(either("Le service de l'extension est plus ancien que cette page.",
    "The extension’s service is older than this page."));
  return true;
}

async function refresh() {
  try {
    fill(await ask("status"));
  } catch (e) {
    $("pill").textContent = either("service arrêté", "service stopped");
  }
}

function say(text, ok) {
  const out = $("testResult");
  out.textContent = text;
  out.className = "note " + (ok ? "ok-text" : "bad-text");
}

function typedBase() {
  return $("base").value.trim() || "http://127.0.0.1:8001";
}

/** Une clé collée, ou une adresse autre que celle enregistrée : ce qu'on voit n'est pas ce que le service a. */
function unsaved() {
  return Boolean($("key").value.trim()) || MikaTeamsSignals.serverAddress(typedBase()).origin !== savedBase;
}

/** Enregistrer ce qui est tapé ; rend vrai si le service l'a gardé. */
async function save() {
  const base = typedBase();
  // en http seulement sur cette machine ; ailleurs, https (la même règle que le service d'arrière-plan)
  const address = MikaTeamsSignals.serverAddress(base);
  if (address.error) {
    say(either("Adresse refusée : ", "Address refused: ") + address.error + ".", false);
    return false;
  }
  // Le réglage part au service d'abord, sans attendre : la fenêtre du bouton se ferme parfois quand Chrome affiche sa
  // demande de permission, et la clé collée se perdait avec elle. La demande suit dans le même geste (Chrome l'exige
  // pendant le clic) ; sans la permission, le service le dit à chaque essai, et un nouvel « Enregistrer » la redemande.
  const saving = ask("save", { settings: { base: base, key: $("key").value, exclude: $("exclude").value } });
  let granted = true;
  let why = "";
  if (!address.local) {
    try {
      granted = await chrome.permissions.request({ origins: [address.origin + "/*"] });
    } catch (e) {
      granted = false;
      why = e && e.message ? " (" + e.message + ")" : "";
    }
  }
  let result;
  try {
    result = await saving;
  } catch (e) {
    result = { error: either("le service de l'extension ne répond pas — la recharger dans chrome://extensions",
      "the extension’s service isn’t answering — reload it in chrome://extensions") };
  }
  if (!(result && result.settings)) {
    say(either("Refusé : ", "Refused: ") + ((result && result.error) || either("réglage illisible", "unreadable setting")),
      false);
    return false;
  }
  $("key").value = "";
  loaded = false;
  fill(result);
  if (granted) say(either("Enregistré.", "Saved."), true);
  else say(either("Enregistré, mais Chrome n'a pas donné l'accès à " + address.origin + why
    + " : sans lui, l'extension ne peut pas joindre Mika. « Enregistrer » à nouveau, puis « Autoriser ».",
  "Saved, but Chrome hasn’t given access to " + address.origin + why
    + ": without it, the extension can’t reach Mika. “Save” again, then “Allow”."), false);
  return true;
}

$("save").addEventListener("click", () => { save(); });
$("save2").addEventListener("click", () => { save(); });

$("paused").addEventListener("change", async () => {
  fill(await ask("save", { settings: { paused: $("paused").checked } }));
});

$("test").addEventListener("click", async () => {
  // on teste ce qu'on voit : une clé collée ou une adresse changée s'enregistre d'abord (dans le même clic, que la
  // permission de Chrome exige)
  if (unsaved() && !(await save())) return;
  const out = $("testResult");
  out.textContent = "…";
  out.className = "note";
  let result;
  try {
    result = await ask("test");
  } catch (e) {
    result = { ok: false, text: either("Le service de l'extension ne répond pas : la recharger dans chrome://extensions.",
      "The extension’s service isn’t answering: reload it in chrome://extensions.") };
  }
  say(result.text, result.ok);
});

$("history").addEventListener("click", async () => {
  const out = $("historyResult");
  let result = null;
  try {
    result = await ask("history");
  } catch (_) { /* le service dort ou a été rechargé */ }
  if (!result || !result.ok) {
    out.textContent = outdated(result) ? either(
      "Le service de l'extension n'a pas encore cette fonction : recharge-la (en haut).",
      "The extension’s service doesn’t have this feature yet: reload it (at the top).")
      : (result && result.error)
        || either("Le service de l'extension ne répond pas.", "The extension’s service isn’t answering.");
    out.className = "note bad-text";
    return;
  }
  refresh();
});

$("reload").addEventListener("click", async () => {
  try {
    await chrome.storage.local.set({ [RELOAD_TABS_KEY]: Date.now() });
  } catch (_) { /* les onglets resteront à recharger à la main */ }
  chrome.runtime.reload();
});

$("flush").addEventListener("click", async () => {
  fill(await ask("flush"));
});

$("rearm").addEventListener("click", async () => {
  fill(await ask("rearm"));
});

$("clearLog").addEventListener("click", async () => {
  fill(await ask("clearLog"));
});

/** La ligne du diagnostic sur l'envoi par le worker de Teams (ADR 0301) : possible ou non, et pourquoi. */
function workerSendText(c) {
  const at = c.workerTemplates || {};
  const latest = Math.max(Number(at.bilateral) || 0, Number(at.group) || 0);
  if (c.workerSendPossible) {
    return either("oui (modèle capté le ", "yes (template captured ") + when(latest) + ")";
  }
  if (!latest) {
    return either("non (aucun modèle : envoie une fois un message à la main dans Teams)",
      "no (no template: send one message by hand in Teams)");
  }
  return either("non (modèle capté le " + when(latest) + ", mais le worker de Teams n'a encore rien reçu dans cet onglet)",
    "no (template captured " + when(latest) + ", but the Teams worker hasn’t received anything in this tab yet)");
}

$("diagnose").addEventListener("click", async () => {
  const out = $("diagnostic");
  out.hidden = false;
  out.textContent = "…";
  const result = await ask("diagnose");
  if (!result || !result.ok) {
    out.textContent = (!outdated(result) && result && result.error) || either("Pas de réponse.", "No answer.");
    return;
  }
  const r = result.report;
  const c = r.compose || {};
  const w = r.worker;
  const n = r.network;
  const lines = [
    either("Onglet : ", "Tab: ") + (result.tab || r.url),
    either("Ouvert depuis : ", "Open since: ") + when(r.startedAt),
    either("Identité trouvée (pour reconnaître tes messages) : ", "Identity found (to recognise your messages): ")
      + yes(r.selfFound),
    "",
    either("Réseau : " + n.responses + " réponse(s) lue(s), " + n.frames + " trame(s), " + n.messages + " message(s), "
      + n.errors + " erreur(s)", "Network: " + n.responses + " response(s) read, " + n.frames + " frame(s), " + n.messages
      + " message(s), " + n.errors + " error(s)"),
    either("Worker de Teams : ", "Teams worker: ") + (w ? (w.hooked ? either("écouté", "listened to")
      : either("pas vu (onglet ouvert avant l'extension ?)", "not seen (tab opened before the extension?)"))
      + either(", " + w.received + " réponse(s), " + w.kept + " avec des messages, " + w.messages + " message(s), "
        + w.errors + " erreur(s)", ", " + w.received + " response(s), " + w.kept + " with messages, " + w.messages
        + " message(s), " + w.errors + " error(s)") : "—"),
    either("Commandes de la page au worker : ", "Commands from the page to the worker: ") + (w
      ? either((w.commands || 0) + " vue(s), " + (w.templates || 0) + " envoi(s) de la page lu(s) comme modèle",
        (w.commands || 0) + " seen, " + (w.templates || 0) + " send(s) from the page read as a template")
        + (w.templateRefused ? ", " + w.templateRefused + either(" écarté(s)", " left out")
          + (w.templateIssue ? either(" (le dernier : ", " (the last one: ") + w.templateIssue + ")" : "") : "") : "—"),
    // la forme de la dernière commande écartée (chemins et types, jamais une valeur) : à joindre à un signalement
    ...(w && w.templateShape ? [either("Forme de la commande écartée : ", "Shape of the command left out: ")
      + w.templateShape] : []),
    either("Base locale : ", "Local database: ") + (r.idb.available ? either(r.idb.syncs + " synchro(s), la dernière en "
      + r.idb.lastSyncMs + " ms, " + r.idb.conversations + " conversation(s) suivie(s), " + r.idb.read
      + " relue(s) ciblées, " + r.idb.messages + " message(s), " + r.idb.errors + " erreur(s)", r.idb.syncs
      + " sync(s), the last in " + r.idb.lastSyncMs + " ms, " + r.idb.conversations + " conversation(s) followed, "
      + r.idb.read + " targeted reread(s), " + r.idb.messages + " message(s), " + r.idb.errors + " error(s)")
      : either("indisponible dans ce navigateur", "not available in this browser")),
  ];
  if (r.images) {
    const p = r.images;
    lines.push(either("Images : " + p.downloaded + " téléchargée(s), " + p.sent + " envoyée(s), " + p.skipped
      + " écartée(s), " + p.failed + " échec(s)", "Images: " + p.downloaded + " downloaded, " + p.sent + " sent, "
      + p.skipped + " left out, " + p.failed + " failed"));
  }
  if (r.photos) {
    const p = r.photos;
    lines.push(either("Photos de profil : " + p.asked + " demandée(s), " + p.downloaded + " téléchargée(s), " + p.sent
      + " envoyée(s), " + p.skipped + " écartée(s), " + p.failed + " échec(s)", "Profile photos: " + p.asked
      + " asked for, " + p.downloaded + " downloaded, " + p.sent + " sent, " + p.skipped + " left out, " + p.failed
      + " failed") + (p.noAvatarSeen ? either(" — aucun avatar encore affiché dans l'onglet (" + p.noAvatarSeen
        + " fois)", " — no avatar shown in the tab yet (" + p.noAvatarSeen + " times)") : ""));
  }
  if (r.history && (r.history.running || r.history.total)) {
    const h = r.history;
    lines.push(either("Historique dans cet onglet : ", "History in this tab: ")
      + (h.running ? either("en cours, ", "running, ") : "") + h.done + " / " + h.total + " conversation(s), " + h.messages
      + " message(s)" + (h.error ? " — " + h.error : ""));
  }
  lines.push("", either("Conversations dont le nom est connu : ", "Conversations with a known name: ")
    + r.conversationTitles,
  either("Profils de personnes lus dans Teams : " + (r.profiles || 0) + " (joints aux messages de ces personnes)",
    "Profiles of people read in Teams: " + (r.profiles || 0) + " (attached to these people’s messages)"),
  either("Messages passés à l'extension : ", "Messages passed to the extension: ") + r.sent);
  const rl = result.relayed;
  if (rl) {
    // ce qui sépare « passés à l'extension » de « Captés » : le trajet de l'onglet au service d'arrière-plan
    lines.push(either("Transmis au service : " + rl.messages + " message(s) en " + rl.batches + " lot(s), " + rl.accepted
      + " accepté(s), " + rl.lost + " perdu(s)", "Passed on to the service: " + rl.messages + " message(s) in "
      + rl.batches + " batch(es), " + rl.accepted + " accepted, " + rl.lost + " lost")
      + (rl.lastError ? either(" — dernière erreur (", " — last error (") + when(rl.lastErrorAt) + either(") : ", "): ")
        + rl.lastError + (/invalidated|invalidé/i.test(rl.lastError)
          ? either(" → recharge l'onglet Teams", " → reload the Teams tab") : "") : ""));
  }
  lines.push("",
    either("Zone de saisie trouvée : ", "Compose box found: ") + yes(c.editorFound),
    either("Conversation active connue : ", "Active conversation known: ") + yes(c.activeConversationKnown),
    either("Envoi par le worker de Teams possible : ", "Sending through the Teams worker possible: ") + workerSendText(c),
    either("Envoi par le service de chat possible : ", "Sending through the chat service possible: ")
      + yes(c.chatSendPossible),
    either("Brouillons en attente dans cet onglet : ", "Drafts waiting in this tab: ") + (c.drafts || 0),
    either("Depuis l'ouverture : " + (c.placed || 0) + " brouillon(s) placé(s), " + (c.sentByWorker || 0)
      + " envoi(s) par le worker de Teams, " + (c.sentByService || 0) + " par le service de chat, "
      + (c.sentByComposeBox || 0) + " par la zone de saisie, " + (c.uncertain || 0) + " incertain(s), "
      + (c.errors || 0) + " erreur(s)", "Since it was opened: " + (c.placed || 0) + " draft(s) placed, "
      + (c.sentByWorker || 0) + " sent through the Teams worker, " + (c.sentByService || 0) + " through the chat service, "
      + (c.sentByComposeBox || 0) + " through the compose box, " + (c.uncertain || 0) + " uncertain, " + (c.errors || 0)
      + " error(s)"));
  if (c.workerRefused || c.workerSilent || c.workerLate) {
    lines.push(either("Worker de Teams : " + (c.workerRefused || 0) + " envoi(s) refusé(s) (passés à la voie suivante), "
      + (c.workerSilent || 0) + " sans réponse à temps (issue incertaine), " + (c.workerLate || 0)
      + " réponse(s) arrivée(s) trop tard", "Teams worker: " + (c.workerRefused || 0)
      + " send(s) refused (passed to the next route), " + (c.workerSilent || 0)
      + " with no answer in time (outcome uncertain), " + (c.workerLate || 0) + " answer(s) that came too late"));
  }
  out.textContent = lines.join("\n");
});

checkVersion();
refresh();
setInterval(refresh, 3000);
