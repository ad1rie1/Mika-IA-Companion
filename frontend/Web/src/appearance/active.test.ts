import { expect, it, vi } from "vitest";
import { getJson } from "../api/moi";
import { followActive } from "./active";
import { newProfile } from "./profile";

const events = vi.hoisted(() => ({ sync: () => {}, change: () => {} }));
vi.mock("../api/moi", () => ({ getJson: vi.fn(), MOI: "/api/moi" }));
vi.mock("../live/live", () => ({ live: {
  onChange: (topic: string, handler: () => void) => { if (topic === "settings") events.change = handler; },
  onResync: (handler: () => void) => { events.sync = handler; },
} }));

it("n'applique que le dernier profil, sans effacer le personnage si une lecture échoue", async () => {
  const request = vi.mocked(getJson);
  const apply = vi.fn();
  const active = newProfile();
  let resolve!: (value: unknown) => void;
  request.mockReturnValueOnce(new Promise(done => { resolve = done; }));
  followActive(apply);
  expect(request).toHaveBeenCalledWith("/api/moi/apparence");
  request.mockResolvedValue({ version: 1, active });
  await events.change();
  expect(apply).toHaveBeenCalledWith(active);
  resolve({ version: 1, active: null });
  await events.sync();
  request.mockRejectedValueOnce(Error("hors connexion"));
  await events.sync();
  expect(apply).toHaveBeenCalledTimes(1);
  request.mockResolvedValueOnce({ version: 1, active: null });
  await events.change();
  expect(apply).toHaveBeenLastCalledWith(null);
});
