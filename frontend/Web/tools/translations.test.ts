import { readdirSync, readFileSync } from "node:fs";
import ts from "typescript";
import { describe, expect, it } from "vitest";
import { htmlRuns, keysOf, parse, type Asked } from "./phrases";

/**
 * Les traductions de l'interface (ADR 0380) : le français du code est la clé, l'anglais vit dans `src/lang/en/`.
 * - tout texte qui se lit passe par `tr` ; ce qui ressemble à un texte et n'en est pas un est nommé ici, avec sa raison ;
 * - chaque phrase demandée a sa traduction, et aucune traduction ne survit à sa phrase ;
 * - une traduction ne nomme que les valeurs de sa phrase, garde ses balises, et n'écrit jamais `"` : elle entre telle
 *   quelle dans des attributs HTML.
 */
const SRC = new URL("../src/", import.meta.url);
const EN = new URL("lang/en/", SRC);

/** Ni textes ni libellés : l'atelier 3D, ses formes et ses gestes, la langue même. */
const APART = /^(lang|appearance|mika\/avatar)\//;

/** Ce qui a l'air d'un texte et n'en est pas un. */
const CODE = new Map<string, string>([
  ['api.password("', "le début d'un appel, comme Mika l'écrit"],
  ["data:image/svg+xml,", "une adresse"],
  ["-----BEGIN OPENSSH PRIVATE KEY-----", "l'en-tête d'une clé"],
  ["Le direct : un abonné a échoué :", "au journal du navigateur"],
  ["Les âges : un écran a échoué :", "au journal du navigateur"],
  ["Pas de manifeste des mouvements, le corps reste procédural :", "au journal du navigateur"],
  ["VRM indisponible, le portrait reste :", "au journal du navigateur"],
  ["WebGL indisponible, le portrait reste :", "au journal du navigateur"],
  ["Pas de VRM dans ce fichier, le portrait reste.", "au journal du navigateur"],
  ["Mouvement {} indisponible :", "au journal du navigateur"],
  ["VRM {}", "un nom de format et sa part chargée"],
  ["{} key fingerprint is \x1b[33m{}\x1b[0m.\r\n", "la phrase de ssh"],
  ["agenda {} {} {} agenda_list agenda_events agenda_free agenda_create agenda_edit agenda_delete agenda_respond", "ce qu'on cherche, jamais montré"],
  ["av{} mika", "des classes"],
  ["obj {}{}", "des classes"],
  ["ici {}", "des classes"],
  ["Elle y travaille déjà.", "ce que dit le serveur, comparé"],
  ["Mon agenda", "ce que dit le serveur, comparé"],
  ["supprimé", "un geste que dit le serveur"],
  ["répondu", "un geste que dit le serveur"],
  ["acceptée", "un état que dit le serveur"],
  ["refusée", "un état que dit le serveur"],
  ["expirée", "un état que dit le serveur"],
  ["catégorie", "le début d'un titre que dit le serveur"],
  ["téléphone", "un libellé que dit le serveur, comparé"],
  ["désarchiver", "un geste envoyé au serveur"],
  ["échec", "l'état d'un regard, jamais montré"],
  ["hôtel particulier", "un nom dans les données de la carte"],
  ["hôtels particuliers", "un nom dans les données de la carte"],
  ["ancien hôtel", "un nom dans les données de la carte"],
  ["le ", "un article qu'on ôte pour comparer"],
  ["la ", "un article qu'on ôte pour comparer"],
  ["les ", "un article qu'on ôte pour comparer"],
]);

const FRENCH = /[à-öø-ÿœ]|(?<![\p{L}'’-])(?:le|la|les|de|du|des|un|une|et|ou|pas|ne|ce|cette|ton|ta|tes|son|sa|ses|que|qui|pour|avec|sans|sur|dans|par|est)(?=\s)/iu;

/** Un mot à une espace d'une valeur (« {} ouverts », « vu {} ») se lit presque toujours, même sans allure française ;
 *  les unités (« {} min ») sont celles de toutes les langues. */
const WORDED = /(?:^|[\s(])(?!min\b)\p{L}{3,}\.? \{\}|\{\} \(?(?!min\b)\p{L}{3,}/u;

const files = (readdirSync(SRC, { recursive: true, encoding: "utf8" }) as string[])
  .map((f) => f.split("\\").join("/"))
  .filter((f) => f.endsWith(".ts") && !/\.(test|d)\.ts$/.test(f) && !f.startsWith("lang/"))
  .sort();
const sources = files.map((file) => ({ file, sf: parse(file, readFileSync(new URL(file, SRC), "utf8")) }));

const catalogs = readdirSync(EN).map((file) => ({ file, phrases: JSON.parse(readFileSync(new URL(file, EN), "utf8")) as Record<string, string> }));
const english = new Map(catalogs.flatMap((c) => Object.entries(c.phrases)));

interface Call {
  template: ts.TemplateLiteral | null;
  values: readonly ts.Expression[];
}

/** Un appel de `tr` ou de `trc`, et les expressions qu'il porte ; rien pour tout autre nœud. */
function said(node: ts.Node): Call | null {
  if (ts.isTaggedTemplateExpression(node) && node.tag.getText() === "tr")
    return { template: node.template, values: ts.isTemplateExpression(node.template) ? node.template.templateSpans.map((s) => s.expression) : [] };
  if (ts.isCallExpression(node) && ["tr", "trc"].includes(node.expression.getText()))
    return { template: null, values: node.expression.getText() === "trc" ? node.arguments.slice(2) : [] };
  return null;
}

/** Les textes d'une source qui se lisent sans passer par `tr`. */
function unsaid(file: string, sf: ts.SourceFile): string[] {
  const out: string[] = [];
  const note = (at: number, text: string) => {
    if (!CODE.has(text)) out.push(`${file}:${sf.getLineAndCharacterOfPosition(at).line + 1} ${text.replace(/\s+/g, " ").slice(0, 120)}`);
  };
  const visit = (node: ts.Node): void => {
    if (ts.isImportDeclaration(node) || ts.isTypeNode(node)) return;
    const call = said(node);
    if (call) {
      const key = call.template ? keysOf(parse(file, node.getText())).asked[0]?.key : undefined;
      // une valeur que la traduction laisse tomber n'est qu'une marque du français (« s restent », « lesquels »)
      const kept = (i: number) => key === undefined || (english.get(key) ?? `{${i}}`).includes(`{${i}}`);
      call.values.forEach((value, i) => kept(i) && visit(value));
      return;
    }
    if (ts.isTemplateExpression(node) || ts.isStringLiteralLike(node)) {
      const html = /<\/?[a-z]/.test(node.getText()) || /^["'`]\s*[a-z-]+="/.test(node.getText());
      if (html) for (const run of htmlRuns(node, sf)) note(run.start, run.text);
      else {
        const text = ts.isTemplateExpression(node) ? node.head.text + node.templateSpans.map((s) => `{}${s.literal.text}`).join("") : node.text;
        if (FRENCH.test(text) || (ts.isTemplateExpression(node) && WORDED.test(text) && !text.includes('="'))) note(node.getStart(), text);
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(sf);
  return out;
}

/** Les valeurs que nomme une phrase : `{0}`, `{0#box|boxes}`, `{1?ies|y}`. */
const HOLES = /\{(\d+)(?:[#?][^{}|]*\|[^{}|]*)?\}/g;
const tags = (text: string) => [...text.matchAll(/<(\/?[a-z]+)/g)].map((m) => m[1]).sort().join(" ");

describe("les textes de l'interface", () => {
  it("passent tous par `tr`", () => {
    expect(sources.filter((s) => !APART.test(s.file)).flatMap((s) => unsaid(s.file, s.sf))).toEqual([]);
  });

  it("la garde voit un texte oublié, dans du HTML, un attribut ou une chaîne", () => {
    const seen = (code: string) => unsaid("x.ts", parse("x.ts", code)).length;
    expect(seen("const a = `<b>Envoyer</b>`;")).toBe(1);
    expect(seen('const a = `<i title="Envoyer"></i>`;')).toBe(1);
    expect(seen('const a = n ? "le dernier message" : "";')).toBe(1);
    expect(seen("const a = `${n} ouverts`;")).toBe(1);
    expect(seen("const a = `p2-tag ${tone}`;")).toBe(0);
    expect(seen("const a = tr`Reçu ${n ? \"hier à midi\" : \"\"}`;")).toBe(1);
    expect(seen('const a = `<b class="on">${tr("Envoyer")}</b>`; // le dernier message')).toBe(0);
  });

  it("se lisent dans le code : `tr` ne reçoit que des constantes", () => {
    expect(sources.flatMap((s) => keysOf(s.sf).unread.map((line) => `${s.file}:${line}`))).toEqual([]);
  });
});

describe("le catalogue anglais", () => {
  const asked = new Map<string, Asked & { file: string }>();
  for (const { file, sf } of sources) for (const a of keysOf(sf).asked) asked.set(a.key, { ...a, file });

  it("traduit chaque phrase que le code demande", () => {
    expect([...asked.values()].filter((a) => !english.get(a.key)?.trim()).map((a) => `${a.file}:${a.line} ${a.key}`)).toEqual([]);
  });

  it("ne garde aucune phrase que plus rien ne demande, ni deux fois la même", () => {
    expect([...english.keys()].filter((key) => !asked.has(key))).toEqual([]);
    expect(english.size).toBe(catalogs.reduce((n, c) => n + Object.keys(c.phrases).length, 0));
  });

  it("ne nomme que les valeurs de la phrase, et garde ses balises", () => {
    const wrong = [...english].filter(([key, phrase]) => {
      const holes = asked.get(key)?.holes ?? 0;
      const left = phrase.replace(HOLES, "");
      return [...phrase.matchAll(HOLES)].some((m) => Number(m[1]) >= holes) || (holes > 0 && /[{}]/.test(left)) || tags(key) !== tags(phrase);
    });
    expect(wrong).toEqual([]);
  });

  it("n'écrit ni guillemet droit (il fermerait un attribut), ni guillemets français", () => {
    expect([...english].filter(([, phrase]) => /["«»]/.test(phrase.replace(/<[^>]*>/g, "")))).toEqual([]);
  });
});
