import { describe, expect, it } from "vitest";
import { ASK_ME } from "./account";
import { ACTION_ROUTES, routeAction } from "./index";
import { openOf, vaultOpenOf } from "./shares";

describe("Téléphones et Compte : un bouton par geste, des mots sans code (F4-15, F4-08)", () => {
  it("une route d'action ouvre la fenêtre que son bouton promet ; un objet ordinaire n'en est pas une", () => {
    expect(routeAction("mcp", "+brancher")).toEqual({ act: "mcp-plug" });
    expect(routeAction("compte", "+mot-de-passe")).toEqual({ act: "password", sub: "securite" });
    expect(routeAction("partages", "+partager")).toEqual({ act: "share-new" });
    expect(routeAction("mcp", "factures")).toBeNull();
    expect(routeAction("mcp", "+inconnu")).toBeNull();
    expect(Object.keys(ACTION_ROUTES).sort()).toEqual(["compte", "mcp", "partages", "serveurs"]);
    expect(ASK_ME).toBe("Qu'est-ce que tu sais de moi ?");
  });
});

describe("Partages : « Ouvrir » mène où se lit ce qu'on te partage (F4-03)", () => {
  it("un service s'ouvre sur sa fiche, celle de Services MCP (« Partagé avec toi »)", () => {
    expect(openOf("mcp", "agenda")).toBe("#parametres/mcp/agenda");
  });

  it("une entrée du coffre s'ouvre dans le Coffre : la sienne sur Partages, celle qu'on te partage dans « Partagées avec moi »", () => {
    expect(openOf("coffre", "entree:12")).toBe("#coffre/recus/12");
    expect(vaultOpenOf("entree:12", true)).toBe("#coffre/tout/12/partages");
    expect(vaultOpenOf("categorie:3", true)).toBe("#coffre/cat-3");
    expect(openOf("coffre", "categorie:3")).toBe("#coffre/recus");
    expect(vaultOpenOf("n'importe:quoi", true)).toBe("#coffre");
  });
});
