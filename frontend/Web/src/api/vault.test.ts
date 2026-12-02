import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "./moi";
import { duplicateEntry, fetchVault, INSECURE, revealValue } from "./vault";

let answer: { status: number; body: unknown } = { status: 200, body: {} };
const urls: string[] = [];

beforeEach(() => {
  urls.length = 0;
  answer = { status: 200, body: {} };
  vi.stubGlobal("document", { cookie: "csrftoken=le-jeton" });
  vi.stubGlobal("fetch", async (url: string) => {
    urls.push(url);
    return new Response(JSON.stringify(answer.body), { status: answer.status, headers: { "Content-Type": "application/json" } });
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("le coffre refusé en clair (protocole-moi/coffre.md)", () => {
  it("un refus garde son code : l'écran reconnaît `insecure_transport` sans lire la phrase", async () => {
    answer = { status: 403, body: { error: "Le coffre ne s'ouvre pas en http hors de ton réseau local.", code: INSECURE } };
    const err = await revealValue(4, { part: "secret" }, "revelee").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(403);
    expect((err as ApiError).code).toBe(INSECURE);
    expect((err as ApiError).message).toContain("http");
    answer = { status: 403, body: { error: "Ce n'est pas à toi." } };
    expect(((await fetchVault().catch((e: unknown) => e)) as ApiError).code).toBe("");
  });

  it("« Dupliquer » : un POST au serveur, rien de la valeur ne passe ici", async () => {
    answer = { status: 200, body: { ok: true, message: "« EDF (copie) » est rangée dans ton coffre.", entry: { id: 9 } } };
    const done = await duplicateEntry(4, "n1");
    expect(done.entry.id).toBe(9);
    expect(urls[0]).toContain("/api/moi/coffre/entrees/4/dupliquer");
  });
});
