import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../api/servers", async (original) => ({ ...(await original<typeof import("../../api/servers")>()), bindStrand: vi.fn() }));

import { ApiError } from "../../api/moi";
import { bindStrand } from "../../api/servers";
import type { WebSocketClient } from "../../network/WebSocketClient";
import type { StoredMessage } from "../../ui/chatSync";
import { WorkStrands, type StrandsHost } from "../chat/strands";
import { answered, StrandPanel, type MachineThread, type ThreadChange } from "./strandPanel";

/**
 * Le fil de chaque machine (ADR 0343), contre un faux chat : ce que le panneau envoie (`chat` avec son terminal,
 * `strand_history`, `strand`), les trames qu'on lui fait recevoir, et le lien `POST …/fil` (simulé).
 */
class FakeChat {
  private readonly handlers = new Map<string, Array<(d: unknown) => void>>();
  readonly chats: Array<{ message: string; cid?: string; mode: string; strand?: string; terminal?: number }> = [];
  readonly titles: Array<{ id: string; title: string }> = [];
  readonly asked: Array<{ id: string; before?: number }> = [];
  online = true;

  on(type: string, fn: (d: unknown) => void): void {
    this.handlers.set(type, [...(this.handlers.get(type) ?? []), fn]);
  }

  emit(type: string, d: unknown): void {
    for (const fn of this.handlers.get(type) ?? []) fn(d);
  }

  sendChat(message: string, cid: string | undefined, mode: string, strand?: string, terminal?: number): boolean {
    this.chats.push({ message, cid, mode, strand, ...(terminal !== undefined ? { terminal } : {}) });
    return this.online;
  }

  sendStrand(frame: { id: string; title: string }): boolean {
    if (!this.online) return false;
    this.titles.push({ id: frame.id, title: frame.title });
    return true;
  }

  requestStrandHistory(frame: { id: string; before?: number }): boolean {
    if (!this.online) return false;
    this.asked.push({ id: frame.id, ...(frame.before !== undefined ? { before: frame.before } : {}) });
    return true;
  }
}

const bind = vi.mocked(bindStrand);
let chat: FakeChat;
let panel: StrandPanel;
let changes: Array<[number, ThreadChange]>;

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("window", {
    setTimeout: (...a: Parameters<typeof setTimeout>) => globalThis.setTimeout(...a),
    clearTimeout: (...a: Parameters<typeof clearTimeout>) => globalThis.clearTimeout(...a),
  });
  bind.mockReset();
  bind.mockImplementation(async (_machine, strand) => ({ strand }));
  chat = new FakeChat();
  changes = [];
  panel = new StrandPanel({ changed: (machine, what) => changes.push([machine, what]) });
  panel.bind(chat as unknown as WebSocketClient);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const entry = (id: number, role: string, text: string, strand: string) => ({ id, role, text, ts: id * 1000, mode: "pro", strand });

function history(strand: string, messages: unknown[], more = false): unknown {
  return { type: "history", mode: "strand", strand, messages, last_id: 0, truncated: false, more };
}

/** Un fil lié par le serveur à `ready`, relu. */
async function ready(strand = "sA", messages: unknown[] = []): Promise<MachineThread> {
  const t = panel.of(4, "VPS", "vps");
  await panel.attach(t, strand);
  chat.emit("history", history(strand, messages));
  return t;
}

describe("le lien du fil à la machine, à `ready`", () => {
  it("le fil que dit le serveur : rien à lier, il se relit", async () => {
    const t = panel.of(4, "VPS", "vps");
    expect(await panel.attach(t, "sA")).toEqual({ refused: false, problem: "" });
    expect(bind).not.toHaveBeenCalled();
    expect(t.strand).toBe("sA");
    expect(t.bound).toBe(true);
    expect(chat.asked).toEqual([{ id: "sA" }]);
  });

  it("sans fil du serveur : un neuf, lié, titré du nom de la machine (confirmé par `strand_result`)", async () => {
    const t = panel.of(4, "VPS", "vps");
    await panel.attach(t, "");
    expect(bind).toHaveBeenCalledWith(4, t.strand);
    expect(t.bound).toBe(true);
    expect(chat.titles).toEqual([{ id: t.strand, title: "VPS" }]);
    chat.emit("strand_result", { type: "strand_result", id: t.strand, status: "ok" });
    expect(t.untitled).toBe(false);
    // la relecture part après, espacée
    expect(chat.asked).toEqual([]);
    vi.advanceTimersByTime(1000);
    expect(chat.asked).toEqual([{ id: t.strand }]);
  });

  it("sans fil du serveur, celui que la page avait : relié tel quel", async () => {
    const t = await ready("sA");
    bind.mockClear();
    await panel.attach(t, "");
    expect(bind).toHaveBeenCalledWith(4, "sA");
    expect(t.strand).toBe("sA");
  });

  it("un refus définitif (`invisible`) : le panneau d'avant, rien n'est relu", async () => {
    bind.mockRejectedValueOnce(new ApiError(409, "Elle ne voit pas cette machine.", {}, "invisible"));
    const t = panel.of(4, "VPS", "vps");
    expect(await panel.attach(t, "")).toEqual({ refused: true, problem: "Elle ne voit pas cette machine." });
    expect(t.refused).toBe(true);
    vi.advanceTimersByTime(5000);
    expect(chat.asked).toEqual([]);
  });

  it("un autre refus ou une panne : dit, le fil reste ; il se relie à l'envoi, avec le terminal", async () => {
    bind.mockRejectedValueOnce(new ApiError(409, "L'action a échoué.", {}, ""));
    const t = panel.of(4, "VPS", "vps");
    const first = await panel.attach(t, "");
    expect(first.refused).toBe(false);
    expect(first.problem).toContain("L'action a échoué.");
    expect(t.bound).toBe(false);
    bind.mockRejectedValueOnce(new TypeError("fetch failed"));
    expect(await panel.send(t, "redémarre caddy", null, 42)).toContain("le serveur ne répond pas");
    expect(chat.chats).toEqual([]);
    expect(await panel.send(t, "redémarre caddy", null, 42)).toBe("");
    expect(t.bound).toBe(true);
    expect(chat.chats).toEqual([expect.objectContaining({ message: "redémarre caddy", mode: "pro", strand: t.strand, terminal: 42 })]);
  });

  it("un autre appareil a lié un autre fil : le panneau suit, et dit que l'ancien reste dans le Chat", async () => {
    const t = await ready("sA", [entry(1, "user", "q", "sA")]);
    await panel.attach(t, "sB");
    expect(t.strand).toBe("sB");
    expect(t.previous).toBe("sA");
    expect(t.messages).toEqual([]);
  });

  it("« Nouveau fil » : un neuf, lié et titré ; l'ancien reste dans le Chat", async () => {
    const t = await ready("sA", [entry(1, "user", "q", "sA")]);
    await panel.renew(t);
    expect(t.strand).not.toBe("sA");
    expect(bind).toHaveBeenLastCalledWith(4, t.strand);
    expect(t.messages).toEqual([]);
    expect(t.previous).toBe("");
    expect(t.loaded).toBe(true);
    vi.advanceTimersByTime(1000);
    expect(chat.titles.map((x) => x.id)).toContain(t.strand);
  });
});

describe("les trames du chat, filtrées sur le fil de la machine", () => {
  it("`history` : le fil relu entre ; un autre fil, ou le fil avec elle, n'entre pas", async () => {
    const t = await ready("sA", [entry(1, "user", "q", "sA"), entry(2, "assistant", "r", "sA")]);
    expect(t.messages.map((m) => m.text)).toEqual(["q", "r"]);
    expect(t.loaded).toBe(true);
    chat.emit("history", history("sB", [entry(9, "assistant", "ailleurs", "sB")]));
    chat.emit("history", history("", [entry(10, "assistant", "avec elle", "")]));
    expect(t.messages.map((m) => m.text)).toEqual(["q", "r"]);
    // `catchup` porte tout le compte : seules les lignes du fil entrent
    chat.emit("history", { type: "history", mode: "catchup", messages: [entry(11, "assistant", "ici", "sA"), entry(12, "assistant", "là", "sB")], last_id: 12, truncated: false });
    expect(t.messages.map((m) => m.text)).toEqual(["q", "r", "ici"]);
  });

  it("`speech` et `tool` : ceux du fil seulement", async () => {
    const t = await ready("sA");
    chat.emit("speech", { type: "speech", text: "ailleurs", strand: "sB", message_id: 11, mode: "pro" });
    chat.emit("speech", { type: "speech", text: "ici", strand: "sA", message_id: 12, mode: "pro" });
    expect(t.messages.map((m) => m.text)).toEqual(["ici"]);
    const tool = { type: "tool", episode: "e1", phase: "start", call_id: "c1", name: "terminal_read", args: "" };
    chat.emit("tool", { ...tool, strand: "sB" });
    expect(t.cards).toHaveLength(0);
    chat.emit("tool", { ...tool, strand: "sA" });
    expect(t.cards).toHaveLength(1);
  });

  it("l'envoi : en mode pro, sur le fil, avec le terminal de l'onglet (aucun : session fermée) ; `ack` le range", async () => {
    const t = await ready("sA");
    expect(await panel.send(t, "purge les images", null, 42)).toBe("");
    expect(await panel.send(t, "et après ?", null, 0)).toBe("");
    expect(chat.chats[0]).toMatchObject({ mode: "pro", strand: "sA", terminal: 42 });
    expect("terminal" in chat.chats[1]).toBe(false);
    expect(t.writing).toBe(true);
    changes = [];
    chat.emit("ack", { type: "ack", client_msg_id: chat.chats[0].cid, status: "accepted" });
    expect(t.messages[0].status).not.toBe("pending");
    expect(changes).toEqual([[4, "thread"]]);
  });

  it("« Mika écrit… » : une page relue d'anciennes réponses ne l'éteint pas ; sa réponse, si", async () => {
    const t = await ready("sA", [entry(1, "user", "q", "sA"), entry(2, "assistant", "r", "sA")]);
    await panel.send(t, "et maintenant ?", null, 42);
    expect(t.writing).toBe(true);
    // le Chat relit le fil : rien de plus récent que ta question
    chat.emit("history", history("sA", [entry(1, "user", "q", "sA"), entry(2, "assistant", "r", "sA")]));
    expect(t.writing).toBe(true);
    chat.emit("speech", { type: "speech", text: "voilà", strand: "sA", message_id: 4, user_message_id: 3, client_msg_id: chat.chats[0].cid, mode: "pro" });
    expect(t.writing).toBe(false);
  });

  it("sa réponse est-elle venue après ton dernier message ?", () => {
    const m = (sender: "user" | "vtuber", id?: number): StoredMessage => ({ text: "x", sender, ts: 0, ...(id !== undefined ? { id } : {}) });
    expect(answered([m("user", 5), m("vtuber", 4)])).toBe(false);
    expect(answered([m("user", 5), m("vtuber", 6)])).toBe(true);
    // ton message encore sans identifiant : elle n'a pas répondu
    expect(answered([m("vtuber", 6), m("user")])).toBe(false);
  });

  it("une autre vie (`life` change, `reset`) : le fil se vide, puis se relit", async () => {
    chat.emit("history", { type: "history", mode: "initial", messages: [], last_id: 0, truncated: false, life: "L1" });
    const t = await ready("sA", [entry(1, "user", "q", "sA")]);
    expect(t.messages).toHaveLength(1);
    const asked = chat.asked.length;
    chat.emit("history", { type: "history", mode: "catchup", messages: [], last_id: 0, truncated: false, life: "L2" });
    expect(t.messages).toEqual([]);
    expect(t.loaded).toBe(false);
    vi.advanceTimersByTime(1000);
    expect(chat.asked.length).toBe(asked + 1);
    chat.emit("history", history("sA", [entry(1, "user", "q", "sA")]));
    chat.emit("history", { type: "history", mode: "initial", messages: [], last_id: 0, truncated: false, reset: true });
    expect(t.messages).toEqual([]);
  });
});

describe("les trames du panneau ne se perdent pas", () => {
  it("une relecture sans réponse se redemande, quelques fois", async () => {
    const t = panel.of(4, "VPS", "vps");
    await panel.attach(t, "sA");
    expect(chat.asked).toHaveLength(1);
    vi.advanceTimersByTime(12_000);
    vi.advanceTimersByTime(1000);
    expect(chat.asked).toHaveLength(2);
    vi.advanceTimersByTime(30_000);
    expect(chat.asked).toHaveLength(3);
    vi.advanceTimersByTime(60_000);
    expect(chat.asked).toHaveLength(3);
  });

  it("plusieurs terminaux ouverts d'un coup : les relectures partent espacées", async () => {
    await panel.attach(panel.of(4, "VPS", "vps"), "sA");
    await panel.attach(panel.of(5, "NAS", "nas"), "sB");
    expect(chat.asked).toEqual([{ id: "sA" }]);
    vi.advanceTimersByTime(1000);
    expect(chat.asked).toEqual([{ id: "sA" }, { id: "sB" }]);
  });

  it("la reconnexion : ce qui n'est pas parti se redemande, une page plus ancienne en cours se rend", async () => {
    chat.online = false;
    const t = panel.of(4, "VPS", "vps");
    await panel.attach(t, "sA");
    expect(chat.asked).toEqual([]);
    chat.online = true;
    chat.emit("connection", { status: "connected" });
    vi.advanceTimersByTime(1000);
    expect(chat.asked).toEqual([{ id: "sA" }]);
    chat.emit("history", history("sA", [entry(5, "user", "q", "sA")], true));
    panel.older(t);
    expect(t.older).toBe("loading");
    chat.emit("connection", { status: "disconnected" });
    expect(t.older).toBe("more");
  });

  it("un titre refusé par une panne se réessaie ; sans réponse aussi", async () => {
    const t = panel.of(4, "VPS", "vps");
    await panel.attach(t, "");
    chat.emit("strand_result", { type: "strand_result", id: t.strand, status: "failed" });
    vi.advanceTimersByTime(2000);
    expect(chat.titles).toHaveLength(2);
    vi.advanceTimersByTime(12_000);
    vi.advanceTimersByTime(1000);
    expect(chat.titles).toHaveLength(3);
    expect(t.untitled).toBe(true);
  });
});

describe("le Chat, quand un fil a reçu des messages partis du terminal", () => {
  it("une réponse dans un fil qu'on ne regarde pas : il se relira à son ouverture", () => {
    const asked: string[] = [];
    const ws = { requestStrandHistory: (f: { id: string }) => (asked.push(f.id), true) };
    const host: StrandsHost = {
      ws: () => ws as unknown as WebSocketClient, body: () => null, proMode: () => false, history: () => [], input: () => null,
      focusInput: () => {}, paintThread: () => {}, paintTyping: () => {}, refreshHead: () => {},
    };
    const strands = new WorkStrands(host, "adrien");
    strands.onStrands({ items: [{ id: "sA", title: "VPS", count: 3 }] });
    strands.askStrandHistory("sA");
    strands.askStrandHistory("sA");
    expect(asked).toEqual(["sA"]);
    strands.noteUnread("sA");
    strands.askStrandHistory("sA");
    expect(asked).toEqual(["sA", "sA"]);
  });
});
