import { describe, it, expect } from "vitest";
import {
  ackReason,
  applyAck,
  asleepNoteShown,
  bindServerId,
  coerceStatus,
  cursorOf,
  fromAnotherLife,
  keepAcrossLives,
  markAsleep,
  mergeHistory,
  noReplyNote,
  readCache,
  RESTORED_PENDING_REASON,
  restoredStatus,
  OPERATOR_PAGES,
  operatorLinks,
  proMode,
  replyText,
  sortMessages,
  stripProsody,
  withAttachments,
  writeCache,
} from "../chatSync";
import type { StoredMessage } from "../chatSync";
import type { HistoryEntry } from "../../types";

const MAX = 50;

function entry(
  id: number,
  role: string,
  text: string,
  ts = id * 1000
): HistoryEntry {
  return { id, role, text, ts };
}

function local(
  text: string,
  sender: "user" | "vtuber",
  extra: Partial<StoredMessage> = {}
): StoredMessage {
  return { text, sender, ts: Date.now(), ...extra };
}

describe("cursorOf", () => {
  it("is the highest server id actually held", () => {
    expect(
      cursorOf([
        local("a", "user", { id: 4 }),
        local("b", "vtuber", { id: 9 }),
        local("c", "user", { id: 7 }),
      ])
    ).toBe(9);
  });

  it("ignores messages that exist only in this browser", () => {
    // An optimistic bubble has no id yet. Counting it would let the cursor
    // claim delivery of a row the server has not written.
    expect(cursorOf([local("pas encore envoye", "user", { cid: "c1" })])).toBe(0);
  });

  it("is zero on an empty thread rather than undefined", () => {
    expect(cursorOf([])).toBe(0);
  });
});

describe("sortMessages", () => {
  it("orders by server id, not by local timestamp", () => {
    // The two clocks disagree by however long a message sat in the outbox:
    // the bubble is stamped by the browser, its row by the database.
    const history = [
      local("deuxieme", "user", { id: 2, ts: 1_000 }),
      local("premier", "user", { id: 1, ts: 9_999 }),
    ];
    expect(sortMessages(history).map((m) => m.text)).toEqual([
      "premier",
      "deuxieme",
    ]);
  });

  it("puts un-persisted messages last", () => {
    // They have not been written, so by construction they are the newest.
    const history = [
      local("en attente", "user", { cid: "c1", ts: 1 }),
      local("ecrit", "user", { id: 5, ts: 99_999 }),
    ];
    expect(sortMessages(history).map((m) => m.text)).toEqual([
      "ecrit",
      "en attente",
    ]);
  });

  it("places a message that will never have an id where it arrived", () => {
    // A project report is shown in the thread but is not a `Message` row.
    // Treated as un-persisted it meant "newest", so it stayed pinned to the
    // bottom below every reply that came after it, for the whole session.
    const history = [
      local("question", "user", { id: 10 }),
      local("[Projet] fini", "vtuber", { after: 10, ts: 5 }),
      local("reponse plus tard", "vtuber", { id: 11 }),
    ];
    expect(sortMessages(history).map((m) => m.text)).toEqual([
      "question",
      "[Projet] fini",
      "reponse plus tard",
    ]);
  });

  it("still sorts a queued message last, after a local-only one", () => {
    const history = [
      local("pas encore envoye", "user", { cid: "c1", ts: 1 }),
      local("[Projet] fini", "vtuber", { after: 3, ts: 999 }),
    ];
    expect(sortMessages(history).map((m) => m.text)).toEqual([
      "[Projet] fini",
      "pas encore envoye",
    ]);
  });

  it("orders un-persisted messages among themselves by local time", () => {
    const history = [
      local("b", "user", { cid: "c2", ts: 200 }),
      local("a", "user", { cid: "c1", ts: 100 }),
    ];
    expect(sortMessages(history).map((m) => m.text)).toEqual(["a", "b"]);
  });
});

describe("mergeHistory", () => {
  it("chaque bulle d'elle garde le visage qu'elle avait en l'écrivant", () => {
    const { history: out } = mergeHistory(
      [],
      [
        { ...entry(1, "assistant", "triste"), emotion: "sad", emotion_intensity: 0.7 },
        { ...entry(2, "assistant", "à peine"), emotion: "happy", emotion_intensity: 0.1 },
        { ...entry(3, "user", "moi"), emotion: "happy", emotion_intensity: 0.9 },
        { ...entry(4, "assistant", "travail", 4000), mode: "pro", emotion: "happy", emotion_intensity: 0.9 },
      ],
      MAX
    );
    expect(out.map((m) => m.face)).toEqual(["sad", "neutral", undefined, undefined]);
  });

  it("une bulle d'un cache d'avant apprend son visage du fil relu", () => {
    const history: StoredMessage[] = [local("deja la", "vtuber", { id: 7 })];
    const { enriched } = mergeHistory(history, [{ ...entry(7, "assistant", "deja la"), emotion: "curious", emotion_intensity: 0.5 }], MAX);
    expect(enriched).toBe(1);
    expect(history[0].face).toBe("curious");
  });

  it("inserts what the client missed", () => {
    const history: StoredMessage[] = [local("ma question", "user", { id: 1 })];
    const { history: out, added } = mergeHistory(
      history,
      [entry(2, "assistant", "la reponse ratee")],
      MAX
    );
    expect(added).toBe(1);
    expect(out.map((m) => m.text)).toEqual(["ma question", "la reponse ratee"]);
  });

  it("does not duplicate a message it already holds", () => {
    const history: StoredMessage[] = [local("deja la", "vtuber", { id: 7 })];
    const { added } = mergeHistory(history, [entry(7, "assistant", "deja la")], MAX);
    expect(added).toBe(0);
    expect(history).toHaveLength(1);
  });

  it("adopts the id of a bubble it painted itself", () => {
    // The reconnect case: a message flushed from the outbox has no id until
    // the server answers, so without adoption every reconnect would paint it
    // a second time.
    const mine = local("envoye pendant la coupure", "user", { cid: "c1" });
    const history = [mine];
    const { added } = mergeHistory(
      history,
      [entry(12, "user", "envoye pendant la coupure")],
      MAX
    );
    expect(added).toBe(0);
    expect(history).toHaveLength(1);
    expect(mine.id).toBe(12);
    expect(mine.status).toBe("sent");
  });

  it("strips prosodic tokens from a replayed reply", () => {
    // They are TTS stage directions. A catch-up must not show what a live
    // frame would have hidden — the same message would read differently
    // depending on whether you were connected when she said it.
    const history: StoredMessage[] = [];
    const { history: out } = mergeHistory(
      history,
      [entry(3, "assistant", "Encore une danse ! [LAUGH] Bravo.")],
      MAX
    );
    expect(out[0].text).toBe("Encore une danse! Bravo.");
  });

  it("leaves a user message untouched", () => {
    // Only Mika emits prosody; mangling what the user typed would be a lie
    // about their own words.
    const history: StoredMessage[] = [];
    const { history: out } = mergeHistory(
      history,
      [entry(3, "user", "regarde [PAUSE:200] ca")],
      MAX
    );
    expect(out[0].text).toBe("regarde [PAUSE:200] ca");
  });

  it("reports whether a reply arrived", () => {
    // The caller uses it to stop the typing indicator: something answered.
    const a = mergeHistory([], [entry(1, "user", "moi")], MAX);
    expect(a.sawReply).toBe(false);
    const b = mergeHistory([], [entry(2, "assistant", "elle")], MAX);
    expect(b.sawReply).toBe(true);
  });

  it("interleaves a missed reply before what was typed after it", () => {
    // Append-only rendering cannot express this: the reply that arrived
    // while the tab was away belongs *before* the messages typed since.
    const history: StoredMessage[] = [
      local("question", "user", { id: 1 }),
      local("tape depuis", "user", { cid: "c9" }),
    ];
    const { history: out } = mergeHistory(
      history,
      [entry(2, "assistant", "la reponse manquee")],
      MAX
    );
    expect(out.map((m) => m.text)).toEqual([
      "question",
      "la reponse manquee",
      "tape depuis",
    ]);
  });

  it("keeps the newest when the thread exceeds the ceiling", () => {
    const history: StoredMessage[] = [];
    const entries = Array.from({ length: 6 }, (_, i) =>
      entry(i + 1, "user", `m${i}`)
    );
    const { history: out } = mergeHistory(history, entries, 3);
    expect(out.map((m) => m.text)).toEqual(["m3", "m4", "m5"]);
  });

  it("ignores rows with no id and empty text", () => {
    const history: StoredMessage[] = [];
    const { added } = mergeHistory(
      history,
      [
        { id: undefined as unknown as number, role: "user", text: "x", ts: 1 },
        entry(4, "assistant", "   "),
      ],
      MAX
    );
    expect(added).toBe(0);
  });

  it("reports an adoption as a change even though nothing appears", () => {
    // The caller persists on `changed`. Counting only `added` left the
    // freshly-attached server ids unsaved — and those ids *are* the cursor,
    // so the next reload asked the server again for what was already shown.
    const mine = local("envoye pendant la coupure", "user", { cid: "c1" });
    const { added, adopted } = mergeHistory(
      [mine],
      [entry(12, "user", "envoye pendant la coupure")],
      MAX
    );
    expect(added).toBe(0);
    expect(adopted).toBe(1);
  });

  it("shows a reloaded message with files as it was sent, never what the files became", () => {
    // G-6 : le serveur envoie ce qui a été tapé et les fichiers par leur nom.
    // Un autre appareil (ou un cache vidé) affiche donc `regarde [note.txt]`
    // — pas le contenu du fichier, ni la note qui le cite (« (cité : … »,
    // `UNTRUSTED_NOTE` côté serveur).
    const { history: out } = mergeHistory(
      [],
      [
        {
          ...entry(5, "user", "regarde"),
          attachments: [{ name: "note.txt", kind: "file" }],
        },
        {
          ...entry(6, "user", ""),
          attachments: [
            { name: "a.png", kind: "image" },
            { name: "b.ogg", kind: "audio" },
          ],
        },
      ],
      MAX
    );
    expect(out.map((m) => m.text)).toEqual([
      "regarde [note.txt]",
      "[a.png, b.ogg]", // rien de tapé : ses fichiers seuls, pas une ligne sautée
    ]);
  });

  it("keeps the display of a message from an older journal", () => {
    // Sans séparation connue, le serveur envoie le texte perçu et aucune
    // pièce jointe : rien n'est ajouté au texte.
    const { history: out } = mergeHistory(
      [],
      [{ ...entry(5, "user", "vieux [fichier « a.txt »]"), attachments: [] }],
      MAX
    );
    expect(out[0].text).toBe("vieux [fichier « a.txt »]");
  });

  it("adopts its own bubble by the same composition", () => {
    // Le reconnect : la bulle peinte à l'envoi (`withAttachments`) et la ligne
    // du serveur se composent pareil, donc se reconnaissent.
    const mine = local(withAttachments("regarde ça", ["photo.png"]), "user", {
      cid: "c1",
      matchText: "regarde ça",
    });
    const { added, adopted } = mergeHistory(
      [mine],
      [{ ...entry(5, "user", "regarde ça"), attachments: [{ name: "photo.png", kind: "image" }] }],
      MAX
    );
    expect(added).toBe(0);
    expect(adopted).toBe(1);
    expect(mine.id).toBe(5);
    expect(mine.text).toBe("regarde ça [photo.png]");
  });

  it("still adopts its bubble when a file did not make it", () => {
    // Le serveur a écarté un fichier (ou nettoyé son nom) : ce qui a été tapé
    // reste l'ancre.
    const mine = local("regarde ça [photo.png, gros.bin]", "user", {
      cid: "c1",
      matchText: "regarde ça",
    });
    const { adopted } = mergeHistory(
      [mine],
      [{ ...entry(5, "user", "regarde ça"), attachments: [{ name: "photo.png", kind: "image" }] }],
      MAX
    );
    expect(adopted).toBe(1);
    expect(mine.id).toBe(5);
  });

  it("no longer adopts a row that merely starts with what was typed", () => {
    // L'ancienne règle de préfixe (le texte tapé, prolongé par ce que les
    // préprocesseurs en avaient tiré) n'a plus de raison d'être, et adoptait
    // « regarde ça, encore » pour « regarde ça ».
    const mine = local("regarde ça [chat.png]", "user", {
      cid: "c1",
      matchText: "regarde ça",
    });
    const { adopted, added } = mergeHistory(
      [mine],
      [entry(5, "user", "regarde ça, encore")],
      MAX
    );
    expect(adopted).toBe(0);
    expect(added).toBe(1);
    expect(mine.id).toBeUndefined();
  });

  it("never lets an attachment-only bubble match any user row", () => {
    // With no caption there is nothing to anchor on, and an empty prefix
    // matches everything. Such a message stays recognisable through its
    // client_msg_id instead; adopting the wrong row is far worse than
    // drawing this one twice.
    const mine = local("[chat.png]", "user", { cid: "c1", matchText: "" });
    const { adopted, added } = mergeHistory(
      [mine],
      [entry(5, "user", "un message sans aucun rapport")],
      MAX
    );
    expect(adopted).toBe(0);
    expect(added).toBe(1);
    expect(mine.id).toBeUndefined();
  });

  it("clears a stale failure when the message turns out to have landed", () => {
    const mine = local("parti quand meme", "user", {
      cid: "c1",
      status: "failed",
      reason: "trop de messages d'affilée",
    });
    mergeHistory([mine], [entry(3, "user", "parti quand meme")], MAX);
    expect(mine.status).toBe("sent");
    expect(mine.reason).toBeUndefined();
  });

  it("binds every bubble of a burst, not only the one the reply names", () => {
    // « salut », « t'as vu le match ? », « allo ? » : une seule réponse règle
    // les trois, et sa trame `speech` ne lie que le dernier (client_msg_id,
    // user_message_id). Les deux premières bulles, sans id, sont « les plus
    // récentes » pour l'ordre (+∞) : sous la réponse, pour toujours. Le
    // serveur envoie leurs lignes juste avant la réponse (`history`
    // `catchup`) ; elles sont adoptées par leur texte et retrouvent leur place.
    const history = [
      local("bonjour", "vtuber", { id: 20 }),
      local("salut", "user", { cid: "r1", status: "sent", ts: 1 }),
      local("t'as vu le match ?", "user", { cid: "r2", status: "sent", ts: 2 }),
      local("allo ?", "user", { cid: "r3", status: "sent", ts: 3 }),
    ];
    // sans le rattrapage : la réponse lie « allo ? », les deux autres tombent sous elle
    const unbound = history.map((m) => ({ ...m }));
    bindServerId(unbound, "r3", 25);
    unbound.push(local("Oui, quel match !", "vtuber", { id: 26 }));
    expect(sortMessages(unbound).map((m) => m.text).slice(-2)).toEqual([
      "salut",
      "t'as vu le match ?",
    ]);
    // avec : les lignes du tour d'abord, puis la réponse
    const result = mergeHistory(
      history,
      [entry(22, "user", "salut"), entry(23, "user", "t'as vu le match ?")],
      MAX
    );
    expect(result.adopted).toBe(2);
    expect(result.sawReply).toBe(false); // « Mika écrit… » attend toujours la réponse
    bindServerId(result.history, "r3", 25);
    result.history.push(local("Oui, quel match !", "vtuber", { id: 26 }));
    expect(sortMessages(result.history).map((m) => m.text)).toEqual([
      "bonjour",
      "salut",
      "t'as vu le match ?",
      "allo ?",
      "Oui, quel match !",
    ]);
  });

  it("tolerates a missing message list", () => {
    // A malformed frame must not take the thread down.
    const history: StoredMessage[] = [local("a", "user", { id: 1 })];
    expect(() =>
      mergeHistory(history, undefined as unknown as HistoryEntry[], MAX)
    ).not.toThrow();
  });
});

describe("applyAck", () => {
  it("marks an accepted message as sent", () => {
    const history = [local("coucou", "user", { cid: "c1", status: "pending" })];
    expect(applyAck(history, "c1", "accepted")).toEqual({
      changed: true,
      failed: false,
      settled: false,
    });
    expect(history[0].status).toBe("sent");
  });

  it("keeps a received message sent when its reply will not come", () => {
    // G-1 : la réponse a échoué, mais le message est dans son fil. Le rayer
    // (« refusé — Mika est saturée ») disait qu'il n'était pas parti.
    const history = [local("allo ?", "user", { cid: "c1", status: "pending" })];
    applyAck(history, "c1", "accepted");
    const result = applyAck(history, "c1", "no_reply", undefined, { reason: "no_model" });
    expect(result).toEqual({ changed: true, failed: false, settled: true });
    expect(history[0].status).toBe("sent");
    expect(history[0].reason).toBeUndefined();
    expect(history[0].replyNote).toBe("Mika n'a pas pu répondre — réessaie.");
    // contre-exemple : une vraie saturation (le message n'est pas pris) reste un refus
    const full = [local("encore", "user", { cid: "c2", status: "pending" })];
    expect(applyAck(full, "c2", "overloaded").failed).toBe(true);
    expect(full[0].status).toBe("failed");
  });

  it("gives an operator the cause and a console page, nobody else", () => {
    // G-5 : le serveur n'envoie `detail` et `href` qu'aux connexions
    // opératrices ; le client les rend tels quels, jamais une commande.
    const history = [local("salut", "user", { cid: "c1", status: "sent" })];
    applyAck(history, "c1", "no_reply", undefined, {
      reason: "no_model",
      detail: "aucun modèle ne sert encore à répondre : déclare un fournisseur dans la console",
      href: "/admin/reglages/fournisseurs",
    });
    expect(history[0].replyNote).toContain("aucun modèle");
    expect(history[0].replyHref).toBe("/admin/reglages/fournisseurs");
    // un lien d'ailleurs n'est jamais posé sous une bulle
    const other = [local("salut", "user", { cid: "c2", status: "sent" })];
    applyAck(other, "c2", "no_reply", undefined, { reason: "error", href: "https://ailleurs.test/x" });
    expect(other[0].replyHref).toBeUndefined();
  });

  it("keeps the note of a partial send when the reply then fails", () => {
    // Le premier ack portait les fichiers écartés ; le second ne les efface pas.
    const history = [local("deux photos", "user", { cid: "c1", status: "pending" })];
    applyAck(history, "c1", "accepted", [{ name: "gros.png", reason: "too_large" }]);
    applyAck(history, "c1", "no_reply", undefined, { reason: "timeout" });
    expect(history[0].note).toContain("gros.png");
    expect(history[0].replyNote).toBeDefined();
  });

  it("says a question abandoned as too old differently", () => {
    // « trop tard » n'est pas une panne : la reprise est arrivée des heures après.
    const history = [local("tu es là ?", "user", { cid: "c1", status: "sent" })];
    applyAck(history, "c1", "no_reply", undefined, { reason: "too_late" });
    expect(history[0].replyNote).toContain("à temps");
    // l'ancien statut d'un serveur d'avant `no_reply` se lit pareil
    const legacy = [local("tu es là ?", "user", { cid: "c2", status: "sent" })];
    expect(applyAck(legacy, "c2", "too_late").failed).toBe(false);
    expect(legacy[0].status).toBe("sent");
    expect(legacy[0].replyNote).toBe(noReplyNote("too_late"));
  });

  it("marks a refusal as failed rather than leaving it pending", () => {
    // Pending reads as "on its way". A rate-limited message is not on its
    // way; no reply is ever coming.
    const history = [local("spam", "user", { cid: "c1", status: "pending" })];
    expect(applyAck(history, "c1", "rate_limited").failed).toBe(true);
    expect(history[0].status).toBe("failed");
  });

  it("ignores an ack for a message it does not know", () => {
    const history = [local("coucou", "user", { cid: "c1" })];
    expect(applyAck(history, "inconnu", "accepted").changed).toBe(false);
  });

  it("records why it failed, not just that it did", () => {
    // "Too many messages" and "your files were rejected" are different
    // problems with different fixes; one shrug made them look identical.
    const history = [local("x", "user", { cid: "c1", status: "pending" })];
    applyAck(history, "c1", "attachments_rejected");
    expect(history[0].reason).toContain("pièces jointes");
  });

  it("treats a status it has never heard of as a refusal", () => {
    // A backend that grows a new refusal must not silently read as success
    // on an older client.
    const history = [local("x", "user", { cid: "c1", status: "pending" })];
    expect(applyAck(history, "c1", "quelque_chose_de_neuf").failed).toBe(true);
    expect(history[0].reason).toBe("refusé par le serveur");
  });
});

describe("ackReason", () => {
  it("names the refusals the consumer can actually send", () => {
    expect(ackReason("overloaded")).toContain("saturée");
    expect(ackReason("too_long")).toContain("trop long");
    expect(ackReason("rate_limited")).toContain("messages");
  });

  it("does not call a question abandoned as too old a saturation", () => {
    // Une question reprise au démarrage, des heures plus tard, est abandonnée
    // (« trop tard ») : l'afficher « Mika est saturée » mentait sur la cause.
    expect(noReplyNote("too_late")).toContain("à temps");
    expect(noReplyNote("too_late")).not.toContain("saturée");
  });
});

describe("asleep", () => {
  it("says she is asleep under the bubble until she speaks again", () => {
    // G-10 : la nuit, « Mika écrit… » s'éteignait et la bulle restait là,
    // sans un mot. La note dure tant qu'elle n'a rien dit depuis.
    const history = [
      local("tu dors ?", "user", { id: 4, cid: "n1", status: "sent" }),
    ];
    expect(markAsleep(history, "n1")).toBe(true);
    expect(asleepNoteShown(history, 0)).toBe(true);
    // un murmure n'est pas sa réponse
    history.push(local("hmm…", "vtuber", { after: 4, inner: true }));
    expect(asleepNoteShown(history, 0)).toBe(true);
    // sa réponse au réveil (même arrivée par un rattrapage) la rend caduque
    history.push(local("Bonjour ! Je dormais.", "vtuber", { id: 9 }));
    expect(asleepNoteShown(history, 0)).toBe(false);
  });

  it("is cleared by the frame that answers or settles that message", () => {
    const history = [local("tu dors ?", "user", { cid: "n1", status: "sent" })];
    markAsleep(history, "n1");
    bindServerId(history, "n1", 4);
    expect(history[0].waiting).toBeUndefined();
  });

  it("never shows on a message that was not held for her morning", () => {
    const history = [local("coucou", "user", { id: 1 })];
    expect(asleepNoteShown(history, 0)).toBe(false);
  });
});

describe("another life", () => {
  // B-1 : le cache d'une autre vie (une sauvegarde plus ancienne restaurée)
  // gardait des identifiants qui ne veulent rien dire ici.
  const oldCache = Array.from({ length: 50 }, (_, i) =>
    local(`ancien ${i}`, i % 2 ? "vtuber" : "user", { id: 1201 + i })
  );
  const rows = [
    entry(17, "user", "salut"),
    entry(23, "assistant", "coucou !"),
    entry(1210, "user", "ça va ?"),
    entry(1300, "assistant", "oui et toi ?"),
  ];

  it("hides what she said when the old cache is merged as is", () => {
    // Le défaut, tel que l'audit l'a reproduit (migr.mjs) : un seul message
    // reste visible, 1210 passe pour connu, 17 et 23 sont coupés.
    const { history: out } = mergeHistory(oldCache.map((m) => ({ ...m })), rows, MAX);
    expect(out.filter((m) => !m.text.startsWith("ancien")).map((m) => m.id)).toEqual([1300]);
  });

  it("drops a cache from another life before merging", () => {
    const cached = readCache(JSON.stringify(oldCache)); // un tableau nu : l'ancien format, vie inconnue
    expect(cached.life).toBe("");
    expect(fromAnotherLife(cached.life, { life: "a1b2c3d4e5f60708" })).toBe(true);
    const kept = keepAcrossLives(cached.messages as StoredMessage[]);
    const { history: out } = mergeHistory(kept, rows, MAX);
    expect(out.map((m) => m.id)).toEqual([17, 23, 1210, 1300]);
    expect(cursorOf(out)).toBe(1300);
  });

  it("drops it when the server says the cursor went past its thread", () => {
    // Une sauvegarde plus ancienne restaurée : même vie, tête plus basse.
    expect(fromAnotherLife("a1", { life: "a1", reset: true })).toBe(true);
    // contre-exemples : la même vie, ou un serveur qui ne donne pas d'empreinte
    expect(fromAnotherLife("a1", { life: "a1", reset: false })).toBe(false);
    expect(fromAnotherLife("a1", {})).toBe(false);
    expect(fromAnotherLife("", { life: "" })).toBe(false);
  });

  it("keeps only what this tab is still sending", () => {
    const history = [
      local("ancien", "user", { id: 1250, status: "sent" }),
      local("restauré", "user", { status: "failed", reason: "x" }),
      local("pensée", "vtuber", { after: 1250, inner: true }),
      local("en partance", "user", { cid: "c9", status: "pending" }),
    ];
    expect(keepAcrossLives(history).map((m) => m.text)).toEqual(["en partance"]);
  });

  it("remembers the life it was cached under", () => {
    const raw = writeCache("a1b2", [local("x", "user", { id: 3 })]);
    const cached = readCache(raw);
    expect(cached.life).toBe("a1b2");
    expect(cached.messages).toHaveLength(1);
    expect(readCache("pas du json")).toEqual({ life: "", messages: [] });
    expect(readCache(null)).toEqual({ life: "", messages: [] });
  });
});

describe("bindServerId", () => {
  it("binds the id the reply reports for the question", () => {
    const history = [local("question", "user", { cid: "c1", status: "pending" })];
    expect(bindServerId(history, "c1", 42)).toBe(true);
    expect(history[0].id).toBe(42);
    expect(history[0].status).toBe("sent");
  });

  it("still confirms delivery when the server sent no id", () => {
    // persist=False turns exist; the message was received either way.
    const history = [local("question", "user", { cid: "c1", status: "pending" })];
    expect(bindServerId(history, "c1", undefined)).toBe(true);
    expect(history[0].id).toBeUndefined();
    expect(history[0].status).toBe("sent");
  });
});

describe("coerceStatus", () => {
  it("keeps the three known states", () => {
    expect(coerceStatus("sent")).toBe("sent");
    expect(coerceStatus("pending")).toBe("pending");
    expect(coerceStatus("failed")).toBe("failed");
  });

  it("drops anything else", () => {
    // A stale cache from an older build would otherwise render a CSS class
    // that does not exist — invisible, and indistinguishable from delivered.
    expect(coerceStatus("delivered")).toBeUndefined();
    expect(coerceStatus(undefined)).toBeUndefined();
    expect(coerceStatus(7)).toBeUndefined();
  });
});

describe("restoredStatus", () => {
  // Une bulle "pending" restaurée depuis le localStorage ne peut plus
  // jamais avancer : l'outbox qui aurait porté ce frame était en mémoire
  // dans l'onglet précédent (network/WebSocketClient), et a disparu avec
  // lui. Sans cette règle elle affichait "en attente d'envoi" pour
  // toujours — un état qu'aucun événement à venir ne pouvait plus changer.
  it("turns a restored pending into a failed refusal", () => {
    expect(restoredStatus("pending")).toEqual({
      status: "failed",
      reason: RESTORED_PENDING_REASON,
    });
  });

  it("leaves a restored sent or failed status untouched", () => {
    expect(restoredStatus("sent")).toEqual({ status: "sent" });
    expect(restoredStatus("failed")).toEqual({ status: "failed" });
  });

  it("drops an unknown cached status like coerceStatus does", () => {
    expect(restoredStatus("delivered")).toEqual({ status: undefined });
    expect(restoredStatus(undefined)).toEqual({ status: undefined });
  });
});

describe("stripProsody", () => {
  it("removes stage directions and emotion tags", () => {
    expect(stripProsody("Salut [SIGH] ca va ? [EMOTION:happy:0.8]")).toBe(
      "Salut ca va?"
    );
  });

  it("closes the gap a removed token leaves before punctuation", () => {
    // Note this also eats a *legitimate* French space before ! ? ; :
    // — pre-existing behaviour, asserted here as it is rather than
    // quietly changed: it decides how every bubble reads.
    expect(stripProsody("Ah [PAUSE:400] !")).toBe("Ah!");
  });
});

describe("operatorLinks", () => {
  it("mène une opératrice aux réglages et à sa mémoire en 3D", () => {
    expect(operatorLinks(true)).toEqual([
      { href: "/admin/reglages/apercu", label: "Réglages" },
      { href: "/admin/constellation", label: "Sa mémoire en 3D" },
    ]);
  });

  it("ne garde que des pages de la console", () => {
    for (const { href } of operatorLinks(true)) expect(href).toMatch(/^\/admin\//);
    expect(operatorLinks(true)).toHaveLength(OPERATOR_PAGES.length);
  });

  it("ne mène nulle part pour un autre compte", () => {
    expect(operatorLinks(false)).toEqual([]);
  });
});

describe("le mode pro (ADR 0116)", () => {
  const pro = (id: number, role: string, text: string, extra: Partial<HistoryEntry> = {}): HistoryEntry => ({
    ...entry(id, role, text),
    mode: "pro",
    ...extra,
  });
  const CODE = "Voilà :\n\n```py\ndef f(x) :\n    return x  # [SIGH]\n```";

  it("proMode ne reconnaît que « pro »", () => {
    expect(proMode("pro")).toBe("pro");
    for (const other of ["", "PRO", "travail", undefined, null, 1]) expect(proMode(other)).toBeUndefined();
  });

  it("replyText garde la mise en page d'une réponse pro et ne retire que les balises", () => {
    expect(replyText("a  [EMOTION: joy 0.4]\n\n    retrait ;", "pro")).toBe("a  \n\n    retrait ;");
    expect(replyText("a  [SIGH]  b ;")).toBe(stripProsody("a  [SIGH]  b ;"));
  });

  it("une ligne pro relue porte son mode ; les outils seulement sur sa réponse à elle", () => {
    const tools = [{ name: "email_search", ok: true }, { name: "email_read", ok: false }];
    const { history } = mergeHistory(
      [],
      [pro(1, "user", "trouve le devis", { tools }), pro(2, "assistant", "Voilà le devis", { tools }), entry(3, "assistant", "coucou")],
      MAX
    );
    expect(history.map((m) => [m.id, m.mode, m.tools])).toEqual([
      [1, "pro", undefined],
      [2, "pro", tools],
      [3, undefined, undefined],
    ]);
  });

  it("des outils invalides sont écartés, une liste vide n'est pas gardée", () => {
    const { history } = mergeHistory(
      [],
      [pro(1, "assistant", "a", { tools: [{ name: "", ok: true }] as never }), pro(2, "assistant", "b", { tools: "x" as never })],
      MAX
    );
    expect(history.map((m) => m.tools)).toEqual([undefined, undefined]);
  });

  it("une réponse pro relue garde le retrait de son code", () => {
    const { history } = mergeHistory([], [pro(5, "assistant", CODE)], MAX);
    expect(history[0].text).toBe("Voilà :\n\n```py\ndef f(x) :\n    return x  # \n```");
  });

  it("sa réponse pro reçue en direct (sans id) est reconnue au rattrapage, pas peinte deux fois", () => {
    const live = local(replyText(CODE, "pro"), "vtuber", { mode: "pro" });
    const { history, added, adopted } = mergeHistory([live], [pro(5, "assistant", CODE)], MAX);
    expect([added, adopted]).toEqual([0, 1]);
    expect(history).toHaveLength(1);
    expect(live.id).toBe(5);
  });

  it("une réponse déjà affichée apprend ses outils du fil relu (le direct ne les porte pas)", () => {
    const shown = local("Voilà le devis", "vtuber", { id: 2, mode: "pro" });
    const tools = [{ name: "email_search", ok: true }];
    const first = mergeHistory([shown], [pro(2, "assistant", "Voilà le devis", { tools })], MAX);
    expect(first.enriched).toBe(1);
    expect(shown.tools).toEqual(tools);
    const again = mergeHistory(first.history, [pro(2, "assistant", "Voilà le devis", { tools })], MAX);
    expect(again.enriched).toBe(0);
  });

  it("la marque pro posée à l'envoi est adoptée, et confirmée par le fil", () => {
    const mine = local("trouve le devis", "user", { cid: "c1", status: "pending", mode: "pro" });
    mergeHistory([mine], [pro(1, "user", "trouve le devis")], MAX);
    expect(mine).toMatchObject({ id: 1, mode: "pro", status: "sent" });
    const known = local("autre", "user", { id: 4 });
    const { enriched } = mergeHistory([known], [pro(4, "user", "autre")], MAX);
    expect([enriched, known.mode]).toEqual([1, "pro"]);
  });

  it("une ligne sans mode n'efface pas la marque d'un message déjà affiché", () => {
    const shown = local("trouve le devis", "user", { id: 1, mode: "pro" });
    const { enriched } = mergeHistory([shown], [entry(1, "user", "trouve le devis")], MAX);
    expect([enriched, shown.mode]).toEqual([0, "pro"]);
  });
});

describe("ses petites bulles (ADR 0119)", () => {
  const LYON = { kind: "location", text: "Rue de la République, Lyon", at: 1_790_601_490_000 };
  const noted = (id: number, role: string, text: string, notes: unknown): HistoryEntry => ({
    ...entry(id, role, text),
    notes: notes as HistoryEntry["notes"],
  });

  it("une ligne d'elle relue porte ses bulles ; une ligne de la personne, jamais", () => {
    const { history } = mergeHistory(
      [],
      [noted(1, "user", "tu sais où je suis ?", [LYON]), noted(2, "assistant", "Tu es place Bellecour.", [LYON])],
      MAX
    );
    expect(history.map((m) => [m.id, m.notes])).toEqual([
      [1, undefined],
      [2, [LYON]],
    ]);
  });

  it("des bulles illisibles ne font jamais perdre le message", () => {
    const { history, added } = mergeHistory(
      [],
      [noted(1, "assistant", "a", "x"), noted(2, "assistant", "b", [null, { kind: "weather", text: "pluie", at: 1 }])],
      MAX
    );
    expect(added).toBe(2);
    expect(history.map((m) => [m.text, m.notes])).toEqual([
      ["a", undefined],
      ["b", undefined],
    ]);
  });

  it("sa réponse déjà affichée par la speech garde ses bulles au rattrapage, sans repeindre pour rien", () => {
    const shown = local("Tu es place Bellecour.", "vtuber", { id: 2, notes: [LYON] });
    const { enriched } = mergeHistory([shown], [noted(2, "assistant", "Tu es place Bellecour.", [LYON])], MAX);
    expect([enriched, shown.notes]).toEqual([0, [LYON]]);
  });

  it("une réponse reçue en direct sans id apprend ses bulles en étant reconnue", () => {
    const live = local("Tu es place Bellecour.", "vtuber");
    const { adopted } = mergeHistory([live], [noted(2, "assistant", "Tu es place Bellecour.", [LYON])], MAX);
    expect([adopted, live.id, live.notes]).toEqual([1, 2, [LYON]]);
  });

  it("un lieu oublié depuis quitte aussi l'écran", () => {
    const shown = local("Tu es place Bellecour.", "vtuber", { id: 2, notes: [LYON] });
    const forgotten = mergeHistory([shown], [noted(2, "assistant", "Tu es place Bellecour.", [{ ...LYON, text: "" }])], MAX);
    expect([forgotten.enriched, shown.notes]).toEqual([1, [{ ...LYON, text: "" }]]);
    const gone = mergeHistory(forgotten.history, [entry(2, "assistant", "Tu es place Bellecour.")], MAX);
    expect([gone.enriched, shown.notes]).toEqual([1, undefined]);
  });
});
