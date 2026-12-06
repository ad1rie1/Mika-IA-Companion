import { readdirSync, readFileSync } from "node:fs";
import ts from "typescript";
import { describe, expect, it } from "vitest";

/**
 * Une fenêtre ne ferme que la sienne (`shell/float.ts`) : un geste qui finit (« Enregistrer », « Partager »…) appelle
 * `closeModal(sa fenêtre)`. Sans elle, il fermerait celle qu'on a ouverte depuis par-dessus pendant qu'il attendait le
 * serveur, et ce qu'on y tapait avec. Cette garde lit les sources de `src/` par TypeScript (l'arbre du code, jamais un
 * motif : un commentaire qui nomme `closeModal()` ne compte pas), tests exceptés : tout `closeModal()` sans fenêtre
 * est dans la liste `BARE`, avec sa raison, et chaque exception de la liste sert encore.
 */
const SRC = new URL("../src/", import.meta.url);

/** Les `closeModal()` sans fenêtre admis : `fichier › déclaration qui le contient`. */
const BARE: Record<string, string> = {
  "shell/float.ts › openModal": "une fenêtre neuve remplace celle qui est ouverte : il n'y en a qu'une à la fois",
  "screens/chat/chat.ts › goToFile": "« Dans la conversation » : la fenêtre ouverte se ferme pour montrer le fil",
  "screens/chat/chat.ts › verdictClick": "fermée au clic même, avant toute attente : c'est encore la sienne",
  "screens/chat/strands.ts › editStrand": "fermée au clic même, avant toute attente : c'est encore la sienne",
  "screens/carte/modals.ts › choose": "à corriger : fermée après la réponse du serveur, elle doit nommer sa fenêtre",
  "screens/carte/modals.ts › editTripModal": "à corriger : fermée après la réponse du serveur, elle doit nommer sa fenêtre",
  "screens/carte/modals.ts › submit": "à corriger : fermée après la réponse du serveur, elle doit nommer sa fenêtre",
};

function nameOf(node: ts.Node): string | null {
  if (ts.isConstructorDeclaration(node)) return "constructor";
  if ((ts.isMethodDeclaration(node) || ts.isFunctionDeclaration(node) || ts.isPropertyDeclaration(node) ||
    ts.isPropertyAssignment(node) || ts.isVariableDeclaration(node) || ts.isGetAccessorDeclaration(node)) && node.name &&
    (ts.isIdentifier(node.name) || ts.isStringLiteral(node.name))) return node.name.text;
  return null;
}

/** La déclaration qui contient ce nœud : sa méthode, sa fonction, sa propriété, sa variable. */
function owner(node: ts.Node): string {
  for (let n: ts.Node | undefined = node.parent; n; n = n.parent) {
    const name = nameOf(n);
    if (name) return name;
  }
  return "(module)";
}

/** Les `closeModal()` sans argument d'une source, par `fichier › déclaration`. */
function bareIn(file: string, text: string): string[] {
  const out: string[] = [];
  const source = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true);
  const visit = (n: ts.Node): void => {
    if (ts.isCallExpression(n) && ts.isIdentifier(n.expression) && n.expression.text === "closeModal" && !n.arguments.length) {
      out.push(`${file.split("\\").join("/")} › ${owner(n)}`);
    }
    ts.forEachChild(n, visit);
  };
  visit(source);
  return out;
}

function allCalls(): { bare: string[]; total: number } {
  const bare: string[] = [];
  let total = 0;
  for (const file of readdirSync(SRC, { recursive: true, encoding: "utf8" })) {
    if (!file.endsWith(".ts") || file.endsWith(".test.ts")) continue;
    const text = readFileSync(new URL(file, SRC), "utf8");
    bare.push(...bareIn(file, text));
    const source = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true);
    const count = (n: ts.Node): void => {
      if (ts.isCallExpression(n) && ts.isIdentifier(n.expression) && n.expression.text === "closeModal") total++;
      ts.forEachChild(n, count);
    };
    count(source);
  }
  return { bare, total };
}

describe("une fenêtre ne ferme que la sienne", () => {
  const { bare, total } = allCalls();

  it("la lecture voit bien les appels (sans eux, la garde passerait sur une liste vide)", () => {
    expect(total).toBeGreaterThan(20);
  });

  it("elle ne compte ni un commentaire ni un appel qui nomme sa fenêtre", () => {
    const text = `
      // closeModal() dans un commentaire ne compte pas
      function save(el: HTMLElement) { closeModal(el); }
      class X { done() { closeModal(); } }`;
    expect(bareIn("x.ts", text)).toEqual(["x.ts › done"]);
  });

  it("aucun closeModal() sans fenêtre hors de la liste, et chaque exception de la liste sert encore", () => {
    expect([...new Set(bare)].sort()).toEqual(Object.keys(BARE).sort());
  });
});
