/**
 * Lire les textes d'interface d'une source, par l'arbre de TypeScript (jamais par un motif : un commentaire ne compte
 * pas) : les clés que `tr` demande (`keysOf`), et les morceaux d'un gabarit HTML qui se lisent à l'écran (`htmlRuns`).
 * La garde (`translations.test.ts`) confronte les deux aux catalogues de `src/lang/`.
 */
import ts from "typescript";
import { contextKey, keyOf } from "../src/lang/tr.ts";

/** Un caractère de la source, ou une expression `${…}` entière. */
interface Unit {
  at: number;
  end: number;
  char: string;
  expr: ts.Expression | null;
}

/** Un morceau qui se lit : un texte entre deux balises, ou la valeur d'un attribut montré. */
export interface Run {
  start: number;
  end: number;
  attr: string;
  text: string;
}

type Html = ts.TemplateExpression | ts.NoSubstitutionTemplateLiteral | ts.StringLiteral;

/** Les attributs qui se lisent ou s'entendent. */
export const SPOKEN_ATTRS: ReadonlySet<string> = new Set(["title", "aria-label", "placeholder", "alt", "aria-description", "label"]);
/** Les balises au fil d'une phrase : la phrase reste entière autour d'elles. */
const INLINE: ReadonlySet<string> = new Set(["b", "i", "em", "strong", "code", "kbd", "a", "q"]);
const LETTERS = /\p{L}/u;

function unitsOf(node: Html, sf: ts.SourceFile): Unit[] {
  const out: Unit[] = [];
  const chars = (from: number, to: number) => {
    for (let at = from; at < to; at += 1) out.push({ at, end: at + 1, char: sf.text[at], expr: null });
  };
  if (!ts.isTemplateExpression(node)) {
    chars(node.getStart(sf) + 1, node.end - 1);
    return out;
  }
  chars(node.head.getStart(sf) + 1, node.head.end - 2);
  let open = node.head.end - 2;
  for (const span of node.templateSpans) {
    const from = span.literal.getStart(sf);
    out.push({ at: open, end: from + 1, char: "", expr: span.expression });
    const last = ts.isTemplateTail(span.literal);
    chars(from + 1, span.literal.end - (last ? 1 : 2));
    open = span.literal.end - 2;
  }
  return out;
}

interface Piece {
  kind: "text" | "open" | "close" | "void" | "attr";
  name: string;
  from: number;
  to: number;
}

const VOID: ReadonlySet<string> = new Set(["br", "img", "input", "hr", "use", "path", "col", "wbr"]);

/** Le HTML d'un gabarit en morceaux : textes, balises, valeurs d'attributs (indices dans `units`). */
function piecesOf(units: readonly Unit[]): Piece[] {
  const out: Piece[] = [];
  const char = (i: number) => units[i]?.char ?? "";
  const word = (i: number) => {
    let end = i;
    while (/[\w:.-]/.test(char(end)) && char(end)) end += 1;
    return units.slice(i, end).map((u) => u.char).join("");
  };
  /** Depuis l'intérieur d'une balise, ses attributs jusqu'à `>` ; rend l'indice d'après. */
  const attrs = (from: number): { next: number; closed: boolean } => {
    let i = from;
    while (i < units.length) {
      if (char(i) === ">") return { next: i + 1, closed: char(i - 1) === "/" };
      const name = word(i);
      if (!name) {
        i += 1;
        continue;
      }
      i += name.length;
      if (char(i) !== "=") continue;
      const quote = char(i + 1);
      if (quote !== '"' && quote !== "'") {
        i += 1;
        continue;
      }
      const start = i + 2;
      let end = start;
      while (end < units.length && !(char(end) === quote && char(end - 1) !== "\\")) end += 1;
      out.push({ kind: "attr", name, from: start, to: end });
      i = end + 1;
    }
    return { next: i, closed: false };
  };
  let i = 0;
  const head = units.map((u) => u.char || "\u0001").join("");
  // un bout d'attribut (` title="…"`), ou la fin d'une balise ouverte ailleurs
  if (/^\s*[a-z][\w-]*=["']/.test(head)) i = attrs(0).next;
  while (i < units.length) {
    if (char(i) === "<" && /[a-zA-Z/!]/.test(char(i + 1))) {
      const closing = char(i + 1) === "/";
      const name = word(i + (closing ? 2 : 1)).toLowerCase();
      const at = out.length;
      const done = attrs(i + (closing ? 2 : 1) + name.length);
      const kind = closing ? "close" : done.closed || VOID.has(name) ? "void" : "open";
      out.splice(at, 0, { kind, name, from: i, to: done.next });
      i = done.next;
      continue;
    }
    const from = i;
    while (i < units.length && !(char(i) === "<" && /[a-zA-Z/!]/.test(char(i + 1)))) i += 1;
    out.push({ kind: "text", name: "", from, to: i });
  }
  return out;
}

/** Une expression qui pose une icône, un avatar ou une balise : au bord d'un texte, elle n'en fait pas partie. */
const DRAWN = /<\/?\w|\bico\(|[Aa]vatar|[Mm]arkup|[Bb]adge|[Ii]con\b|[Ii]con\(|[Tt]ag\(|\bcheck|[Hh]tml\b/;

/** Resserrer un texte sur ce qui se lit : sans blancs, séparateurs ni dessin au bord ; rien s'il ne dit rien. */
function tighten(units: readonly Unit[], from: number, to: number, sf: ts.SourceFile): [number, number] | null {
  let a = from;
  let b = to;
  const letters = (i: number) => LETTERS.test(units[i]?.char ?? "");
  for (let moved = true; moved && a < b; ) {
    moved = false;
    const first = units[a];
    const last = units[b - 1];
    if (first.expr ? DRAWN.test(first.expr.getText(sf)) || letters(a + 1) || a + 1 === b : /[\s·|]/.test(first.char)) {
      a += 1;
      moved = true;
    } else if (last.expr ? DRAWN.test(last.expr.getText(sf)) : /[\s·|]/.test(last.char)) {
      b -= 1;
      moved = true;
    }
  }
  return a < b ? [a, b] : null;
}

/** Les textes lisibles d'un gabarit ou d'une chaîne HTML. Une phrase coupée par une balise au fil reste entière. */
export function htmlRuns(node: Html, sf: ts.SourceFile): Run[] {
  const units = unitsOf(node, sf);
  const pieces = piecesOf(units);
  const said = (from: number, to: number) => units.slice(from, to).some((u) => LETTERS.test(u.char));
  const out: Run[] = [];
  const add = (from: number, to: number, attr: string) => {
    const t = tighten(units, from, to, sf);
    if (!t) return;
    const text = units.slice(t[0], t[1]).map((u) => u.char || "\u0001").join("");
    const bare = attr ? text : text.replace(/<[^>]*>/g, " ").replace(/&\w+;/g, " ");
    if (LETTERS.test(bare)) out.push({ start: units[t[0]].at, end: units[t[1] - 1].end, attr, text });
  };
  for (const p of pieces) if (p.kind === "attr" && SPOKEN_ATTRS.has(p.name)) add(p.from, p.to, p.name);
  const flow = pieces.filter((p) => p.kind !== "attr");
  /** La balise qui ferme celle de `i`, s'il n'y a entre elles que du texte et des balises au fil. */
  const closing = (i: number): number => {
    for (let j = i + 1, depth = 0; j < flow.length; j += 1) {
      const p = flow[j];
      if (p.kind === "text") continue;
      if (!INLINE.has(p.name)) return -1;
      if (p.kind === "open") depth += 1;
      else if (p.kind === "close" && depth === 0) return p.name === flow[i].name ? j : -1;
      else if (p.kind === "close") depth -= 1;
    }
    return -1;
  };
  for (let i = 0; i < flow.length; ) {
    const p = flow[i];
    const inline = (k: number) => flow[k]?.kind === "open" && INLINE.has(flow[k].name) && closing(k) >= 0;
    if (p.kind !== "text" && !inline(i)) {
      i += 1;
      continue;
    }
    // la suite la plus longue de textes et de balises au fil refermées, tant qu'un vrai texte les touche
    let end = i;
    let outside = false;
    for (let k = i; k < flow.length; ) {
      if (flow[k].kind === "text") {
        outside ||= said(flow[k].from, flow[k].to);
        end = k;
        k += 1;
      } else if (inline(k)) {
        end = closing(k);
        k = end + 1;
      } else break;
    }
    if (outside && end > i) {
      add(p.from, flow[end].to, "");
      i = end + 1;
    } else {
      if (p.kind === "text") add(p.from, p.to, "");
      i += 1;
    }
  }
  return out.sort((x, y) => x.start - y.start);
}

/** Le texte d'une chaîne, ou d'une somme de chaînes (une phrase coupée pour la largeur du code) ; `null` sinon. */
export function constant(node: ts.Expression): string | null {
  if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) return node.text;
  if (ts.isParenthesizedExpression(node)) return constant(node.expression);
  if (!ts.isBinaryExpression(node) || node.operatorToken.kind !== ts.SyntaxKind.PlusToken) return null;
  const left = constant(node.left);
  const right = left === null ? null : constant(node.right);
  return right === null ? null : left + right;
}

/** Une phrase que le code demande : sa clé, sa ligne, combien de valeurs elle porte. */
export interface Asked {
  key: string;
  line: number;
  holes: number;
}

function named(node: ts.Node, name: string): boolean {
  return ts.isIdentifier(node) && node.text === name;
}

export function parse(file: string, text: string): ts.SourceFile {
  return ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true);
}

/** Les phrases qu'une source demande à `tr` ; `unread` : les appels dont le texte n'est pas une constante. */
export function keysOf(sf: ts.SourceFile): { asked: Asked[]; unread: number[] } {
  const asked: Asked[] = [];
  const unread: number[] = [];
  const line = (n: ts.Node) => sf.getLineAndCharacterOfPosition(n.getStart(sf)).line + 1;
  const visit = (n: ts.Node): void => {
    if (ts.isTaggedTemplateExpression(n) && named(n.tag, "tr")) {
      const body = n.template;
      const text = ts.isNoSubstitutionTemplateLiteral(body)
        ? body.text
        : body.head.text + body.templateSpans.map((s, i) => `{${i}}${s.literal.text}`).join("");
      asked.push({ key: keyOf(text), line: line(n), holes: ts.isNoSubstitutionTemplateLiteral(body) ? 0 : body.templateSpans.length });
    } else if (ts.isCallExpression(n) && named(n.expression, "tr")) {
      const text = n.arguments.length === 1 ? constant(n.arguments[0]) : null;
      if (text === null) unread.push(line(n));
      else asked.push({ key: keyOf(text), line: line(n), holes: 0 });
    } else if (ts.isCallExpression(n) && named(n.expression, "trc")) {
      const [context, text] = n.arguments.slice(0, 2).map(constant);
      if (context == null || text == null) unread.push(line(n));
      else asked.push({ key: contextKey(context, text), line: line(n), holes: n.arguments.length - 2 });
    }
    ts.forEachChild(n, visit);
  };
  visit(sf);
  return { asked, unread };
}
