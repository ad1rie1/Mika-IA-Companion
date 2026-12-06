import { describe, expect, it } from "vitest";
import { parseAddresses, splitAddresses } from "./people";

describe("les adresses", () => {
  it("lit un en-tête : noms, guillemets, virgules dans un nom, adresses seules", () => {
    expect(parseAddresses('Claire Dubois <C.Dubois@lumen.fr>, "Dupré, Élodie" <elodie@exemple.fr>; marc@lumen.fr')).toEqual([
      { name: "Claire Dubois", address: "c.dubois@lumen.fr" },
      { name: "Dupré, Élodie", address: "elodie@exemple.fr" },
      { name: "", address: "marc@lumen.fr" },
    ]);
    expect(parseAddresses("pas une adresse")).toEqual([]);
    expect(parseAddresses("")).toEqual([]);
  });
});

describe("une entrée qui n'est pas une adresse", () => {
  it("se garde telle qu'elle est tapée, pour qu'on la dise au lieu de l'écarter", () => {
    expect(splitAddresses("paul@exemple.fr, Paul, Anne <anne>")).toEqual({
      people: [{ name: "", address: "paul@exemple.fr" }],
      bad: ["Paul", "Anne <anne>"],
    });
    expect(splitAddresses("")).toEqual({ people: [], bad: [] });
  });
});
