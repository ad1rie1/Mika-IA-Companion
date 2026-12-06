import { describe, expect, it } from "vitest";
import { notAnAddress } from "./recipients";

describe("une entrée qui n'est pas une adresse se dit", () => {
  it("une ou plusieurs, telles qu'on les a tapées", () => {
    expect(notAnAddress(["Paul"])).toBe("« Paul » n'est pas une adresse.");
    expect(notAnAddress(["Paul", "Anne"])).toBe("« Paul », « Anne » ne sont pas des adresses.");
  });
});
