import { readFileSync } from "node:fs";
import { gunzipSync } from "node:zlib";
import { expect, it } from "vitest";
import { MotionClip, Pose } from "../mika/avatar/motionClip";
import movements from "./movements.json";

it("les 21 mouvements de l’atelier sont jouables, en pied et en buste, sans les prises Mixamo", () => {
  const root = new URL("../../../Assets/", import.meta.url);
  const manifest = JSON.parse(readFileSync(new URL("animations/manifest.json", root), "utf8"));
  expect(Object.keys(movements)).toHaveLength(21);
  for (const name of Object.keys(movements)) {
    const url = new URL("atelier/motions/" + name + ".json.gz", root);
    const raw = JSON.parse(gunzipSync(readFileSync(url)).toString());
    expect(raw.name).toBe(name);
    expect(raw.note).not.toContain("Mixamo");
    expect(manifest.clips[name]).toBeDefined();
    expect(raw.frames[0]).toEqual(raw.frames.at(-1));
    expect(MotionClip.parse(raw)!.bones).not.toContain("leftFoot");
    const clip = MotionClip.parse(raw, true)!;
    expect(clip.bones).toContain("leftFoot");
    const pose = new Pose(clip.bones);
    clip.sample(clip.duration * .51, pose);
    for (const q of pose.rotations) expect(q.length()).toBeCloseTo(1, 4);
  }
});
