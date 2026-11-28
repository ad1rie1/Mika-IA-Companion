import { readFileSync } from "node:fs";
import ts from "typescript";
import { describe, expect, it } from "vitest";

/**
 * Le kit des apps de la Forge (ADR 0322) : ce client dessine ce que le serveur laisse passer, ni moins ni plus. Le
 * serveur tient le vocabulaire (`backend/src/mika/plugins/forge/kit.py`, `BLOCK_SHAPES` et `CELL_SHAPES`) et le jeu
 * d'icônes (`backend/src/mika/ports/forge_kit.py`) ; ce client, la table de ses blocs (`screens/apps/blocks.ts`) et
 * son sprite (`shell/icons.ts`). Le code du client se lit par TypeScript, celui du serveur par ses lignes.
 */
const ROOT = new URL("../../../", import.meta.url);

function read(path: string): string {
  return readFileSync(new URL(path, ROOT), "utf8");
}

/** Les clés de l'objet littéral `name` d'un module du client. */
function objectKeys(path: string, name: string): string[] {
  const src = ts.createSourceFile(path, read(path), ts.ScriptTarget.ES2022, true);
  const out: string[] = [];
  const visit = (node: ts.Node): void => {
    if (ts.isVariableDeclaration(node) && ts.isIdentifier(node.name) && node.name.text === name && node.initializer) {
      let init: ts.Expression = node.initializer;
      while (ts.isAsExpression(init) || ts.isSatisfiesExpression(init)) init = init.expression;
      if (ts.isObjectLiteralExpression(init)) {
        for (const p of init.properties) {
          if (p.name && (ts.isIdentifier(p.name) || ts.isStringLiteral(p.name))) out.push(p.name.text);
        }
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(src);
  return out;
}

/** Les noms d'un tuple de chaînes du serveur (`KIT_ICONS = ("apps", …)`). */
function pythonTuple(text: string, name: string): string[] {
  const at = text.indexOf(`\n${name} = (`);
  expect(at).toBeGreaterThan(0);
  const body = text.slice(at, text.indexOf(")", at));
  return Array.from(body.matchAll(/"([a-z0-9-]+)"/g), (m) => m[1]);
}

/** Les clés d'une table de formes du serveur (`BLOCK_SHAPES: dict[str, Shape] = {` … `}`). */
function pythonShapes(text: string, name: string): string[] {
  const at = text.indexOf(`\n${name}: dict[str, Shape] = {`);
  expect(at).toBeGreaterThan(0);
  const body = text.slice(at, text.indexOf("\n}", at));
  return Array.from(body.matchAll(/^ {4}"([a-z_]+)": Shape\(/gm), (m) => m[1]);
}

describe("le kit des apps : le client et le serveur parlent le même vocabulaire (ADR 0322)", () => {
  it("chaque icône qu'une app peut nommer est dans le sprite du client", () => {
    const server = read("backend/src/mika/ports/forge_kit.py");
    const names = [...pythonTuple(server, "KIT_ICONS"), ...pythonTuple(server, "FRAME_ICONS")];
    expect(names.length).toBeGreaterThan(100);
    const sprite = new Set(objectKeys("frontend/Web/src/shell/icons.ts", "ICONS"));
    expect(names.filter((n) => !sprite.has(n))).toEqual([]);
  });

  it("chaque bloc que le serveur laisse passer, ce client sait le dessiner, et rien d'autre", () => {
    const server = pythonShapes(read("backend/src/mika/plugins/forge/kit.py"), "BLOCK_SHAPES");
    expect(server.length).toBeGreaterThan(20);
    expect(objectKeys("frontend/Web/src/screens/apps/blocks.ts", "BLOCKS").sort()).toEqual([...server].sort());
  });

  it("chaque sorte de cellule a son dessin (le reste montre son texte)", () => {
    const server = pythonShapes(read("backend/src/mika/plugins/forge/kit.py"), "CELL_SHAPES");
    expect(server.length).toBeGreaterThan(5);
    const kit = ts.createSourceFile("kit.ts", read("frontend/Web/src/screens/apps/kit.ts"), ts.ScriptTarget.ES2022, true);
    const cases: string[] = [];
    const visit = (node: ts.Node): void => {
      if (ts.isCaseClause(node) && ts.isStringLiteral(node.expression)) cases.push(node.expression.text);
      ts.forEachChild(node, visit);
    };
    visit(kit);
    // `text` est le cas par défaut : un objet sans sorte connue montre son texte
    expect(server.filter((k) => k !== "text" && !cases.includes(k))).toEqual([]);
  });
});
