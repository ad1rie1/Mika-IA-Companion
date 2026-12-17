/** Éditeur de la console, indépendant du serveur Vite et du client du chat. */
import { build } from "vite";
import { readFile, writeFile, copyFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

const web = fileURLToPath(new URL("../", import.meta.url));
const assets = join(web, "../Assets");
const out = join(web, "../../backend/src/mika/inspector/static/dist/appearance");
await build({
  configFile: false, publicDir: false, root: web, base: "./",
  build: {
    target: "es2020", outDir: out, emptyOutDir: true, minify: "esbuild",
    lib: { entry: join(web, "src/appearance/editor.ts"), formats: ["es"], fileName: () => "editor.mjs" },
  },
});
// La console refuse les URL blob: et le code distant. Extraire uniquement les images du modèle libre
// pour que le chargeur glTF les lise sur la même origine, sans changer la politique de sécurité.
const vrm = await readFile(join(assets, "models/mika-libre.vrm"));
const end = 20 + vrm.readUInt32LE(12);
const doc = JSON.parse(vrm.toString("utf8", 20, end));
const bin = vrm.subarray(end + 8);
doc.buffers[0].uri = "avatar.bin";
for (const [i, image] of doc.images.entries()) {
  const view = doc.bufferViews[image.bufferView];
  const start = view.byteOffset ?? 0;
  const extension = { "image/png": "png", "image/jpeg": "jpg", "image/webp": "webp" }[image.mimeType];
  if (!extension || image.uri || !view.byteLength) throw Error("Image du modèle non reconnue");
  image.uri = 'texture-' + i + '.' + extension;
  await writeFile(join(out, image.uri), bin.subarray(start, start + view.byteLength));
  delete image.bufferView;
  bin.fill(0, start, start + view.byteLength);
}
// Retirer les blocs d'images sans toucher aux indices des vues dans les accesseurs.
let offset = 0;
const parts = [];
const kept = new Set(doc.accessors.flatMap(a => [a.bufferView, a.sparse?.indices.bufferView, a.sparse?.values.bufferView]));
for (const [i, view] of doc.bufferViews.entries()) {
  const start = view.byteOffset ?? 0;
  if (!kept.has(i)) {
    view.byteOffset = 0;
    view.byteLength = 4;
    continue;
  }
  const pad = (4 - offset % 4) % 4;
  parts.push(Buffer.alloc(pad), bin.subarray(start, start + view.byteLength));
  view.byteOffset = offset + pad;
  offset += pad + view.byteLength;
}
doc.buffers[0].byteLength = offset;
await writeFile(join(out, "avatar.bin"), Buffer.concat(parts));
await writeFile(join(out, "avatar.gltf"), JSON.stringify(doc));
const actions = JSON.parse(await readFile(join(web, "src/appearance/movements.json"), "utf8"));
for (const name of Object.keys(actions)) {
  if (!/^(idle|talk|gesture)_[a-z_]+$/.test(name)) throw Error("Nom de mouvement invalide");
  const file = name + ".json.gz";
  await copyFile(join(assets, "atelier/motions", file), join(out, file));
}
