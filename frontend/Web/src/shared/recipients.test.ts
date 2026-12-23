import { describe, expect, it } from "vitest";
import type { Contact } from "../api/mail";
import { notAnAddress, picked } from "./recipients";

describe("une entrée qui n'est pas une adresse se dit", () => {
  it("une ou plusieurs, telles qu'on les a tapées", () => {
    expect(notAnAddress(["Paul"])).toBe("« Paul » n'est pas une adresse.");
    expect(notAnAddress(["Paul", "Anne"])).toBe("« Paul », « Anne » ne sont pas des adresses.");
  });
});

describe("Entrée prend la proposition, ou ce qui est tapé", () => {
  const contact = (name: string, address: string) => ({ name, address, received: 0, sent: 0 }) as Contact;
  const marc = contact("Marc Dupont", "marc@exemple.fr");
  const lea = contact("Léa Moreau", "lea@exemple.fr");

  it("la proposition choisie, quand elle répond à ce qui est tapé", () => {
    expect(picked([marc, lea], 1, "ma", "ma")).toBe(lea);
    expect(picked([], 0, "ma", "ma")).toBeNull();
  });

  it("jamais une proposition d'avant qui ne va plus avec ce qui est tapé", () => {
    expect(picked([marc], 0, "marc", "marcel@exemple.fr")).toBeNull();
    expect(picked([marc], 0, "marc", "marc d")).toBe(marc);
    expect(picked([lea], 0, "le", "lea m")).toBe(lea);
  });
});
